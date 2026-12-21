"""Pra-pemrosesan (FR-03), Model Klasifikasi CNN (FR-04), deteksi di luar distribusi, dan Grad-CAM (FR-10).

Model disimpan sebagai ONNX di ml/models/<versi>/ beserta:
  metrics.json      metrik evaluasi + konfigurasi (temperature, TAU, DELTA, mode praproses)
  cam_weights.npz   bobot kepala klasifikasi (W, b). Logit dihitung dari fitur GAP x W + b,
                    sehingga versi hasil "latih ulang cepat" cukup mengganti file ini.
  ood.npz           parameter detektor di luar distribusi (Mahalanobis pada fitur GAP).

Mode praproses:
  center_crop  potong tengah foto utuh (v1.0, v1.1)
  isolate      pisahkan buah dari latar dengan U^2-Net-p lalu tempel di latar abu-abu (v1.2+)

Peta aktivasi: kepala model berupa Global Average Pooling + Dense, sehingga Grad-CAM
(Selvaraju et al., 2017) untuk kelas c tepat sama (hingga faktor skala) dengan
sum_k W[k, c] * A_k, yaitu bobot kelas dikali feature map terakhir.
"""
import io
import json
import threading
import time
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from services import config

CLASS_NAMES = ["Sangat Mentah", "Mentah", "Mengkal", "Matang", "Sangat Matang"]
IMG = 224


def center_crop(im: Image.Image, crop: float = 0.9) -> Image.Image:
    w, h = im.size
    side = int(min(w, h) * crop)
    l, t = (w - side) // 2, (h - side) // 2
    return im.crop((l, t, l + side, t + side))


class ModelNotAvailable(RuntimeError):
    pass


class Classifier:
    def __init__(self, version_dir: Path):
        import onnxruntime as ort
        self.dir = Path(version_dir)
        self.version = self.dir.name
        self.metrics = json.loads((self.dir / "metrics.json").read_text())
        onnx_path = self.dir / "model.onnx"
        if not onnx_path.exists() and self.metrics.get("backbone_from"):
            onnx_path = self.dir.parent / self.metrics["backbone_from"] / "model.onnx"
        self.onnx_path = onnx_path
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 2
        self.sess = ort.InferenceSession(str(onnx_path), opts, providers=["CPUExecutionProvider"])
        self.out_names = [o.name for o in self.sess.get_outputs()]
        head = np.load(self.dir / "cam_weights.npz")
        self.W, self.b = head["W"].astype(np.float32), head["b"].astype(np.float32)
        self.T = float(self.metrics.get("temperature", 1.0))
        self.tau = float(self.metrics.get("tau", config.DEFAULT_TAU))
        self.tau_per_class = self.metrics.get("tau_per_class")
        self.delta = float(self.metrics.get("delta", config.DEFAULT_DELTA))
        self.crop = float(self.metrics.get("crop", 0.9))
        self.mode = self.metrics.get("preprocess", "center_crop")
        self.ood = dict(np.load(self.dir / "ood.npz")) if (self.dir / "ood.npz").exists() else None
        self.lock = threading.Lock()

    def model_input(self, im: Image.Image, seg=None) -> Image.Image:
        if self.mode == "isolate":
            from services.vision.segment import get_segmenter, isolate
            seg = seg or get_segmenter().segment(im)
            return isolate(im, seg).resize((IMG, IMG), Image.BILINEAR)
        return center_crop(im, self.crop).resize((IMG, IMG), Image.BILINEAR)

    def features(self, x_img: Image.Image):
        x = np.asarray(x_img, dtype=np.float32)[None]
        with self.lock:
            outs = self.sess.run(None, {"image": x})
        return dict(zip(self.out_names, outs))["features"][0]

    def ood_score(self, gap: np.ndarray) -> float | None:
        if self.ood is None:
            return None
        z = (gap - self.ood["mu"]) @ self.ood["comp"].T
        diff = z[None] - self.ood["means"]
        return float(np.sqrt(np.einsum("kd,de,ke->k", diff, self.ood["prec"], diff).min()))

    def predict(self, im: Image.Image, seg=None) -> dict:
        t0 = time.perf_counter()
        x_img = self.model_input(im, seg)
        fmap = self.features(x_img)
        gap = fmap.mean(axis=(0, 1))
        logits = (gap @ self.W + self.b) / self.T
        p = np.exp(logits - logits.max()); p /= p.sum()
        score = self.ood_score(gap)
        ms = (time.perf_counter() - t0) * 1000
        return {"probs": [float(v) for v in p], "fmap": fmap, "input": x_img, "ms": ms,
                "ood_score": score, "ood": bool(score is not None and score > float(self.ood["thr"]))}

    def cam_overlay(self, x_img: Image.Image, fmap: np.ndarray, cls: int) -> bytes:
        cam = np.maximum(fmap @ self.W[:, cls], 0)
        cam = cam / (cam.max() + 1e-8)
        base = np.asarray(x_img.resize((448, 448)))
        heat = cv2.resize((cam * 255).astype(np.uint8), (448, 448), interpolation=cv2.INTER_CUBIC)
        heat = cv2.applyColorMap(heat, cv2.COLORMAP_TURBO)[:, :, ::-1]
        mix = cv2.addWeighted(base, 0.55, heat, 0.45, 0)
        buf = io.BytesIO()
        Image.fromarray(mix).save(buf, "JPEG", quality=88)
        return buf.getvalue()


class EnsembleClassifier:
    """Gabungan beberapa versi model + test-time augmentation (flip horizontal/vertikal).
    Probabilitas terkalibrasi tiap anggota & tiap flip dirata-rata, lalu dikalibrasi ulang dengan
    temperature ensemble. Grad-CAM dan detektor di luar distribusi memakai anggota utama."""

    def __init__(self, version_dir: Path):
        self.dir = Path(version_dir)
        self.version = self.dir.name
        self.metrics = json.loads((self.dir / "metrics.json").read_text())
        self.members = [Classifier(self.dir.parent / v) for v in self.metrics["ensemble"]]
        self.main = self.members[-1]
        self.T = float(self.metrics.get("temperature", 1.0))
        self.tau = float(self.metrics.get("tau", config.DEFAULT_TAU))
        self.tau_per_class = self.metrics.get("tau_per_class")
        self.delta = float(self.metrics.get("delta", config.DEFAULT_DELTA))
        self.mode = self.main.mode
        self.tta = bool(self.metrics.get("tta", True))
        self.W, self.b, self.ood = self.main.W, self.main.b, self.main.ood
        self.onnx_path = self.main.onnx_path

    def model_input(self, im, seg=None):
        return self.main.model_input(im, seg)

    def features(self, x_img):
        return self.main.features(x_img)

    def predict(self, im: Image.Image, seg=None) -> dict:
        t0 = time.perf_counter()
        x_img = self.main.model_input(im, seg)
        views = [x_img]
        if self.tta:
            views += [x_img.transpose(Image.FLIP_LEFT_RIGHT), x_img.transpose(Image.FLIP_TOP_BOTTOM),
                      x_img.transpose(Image.ROTATE_180)]
        probs, fmap0 = [], None
        for m in self.members:
            for i, v in enumerate(views):
                fmap = m.features(v)
                if m is self.main and i == 0:
                    fmap0 = fmap
                z = (fmap.mean(axis=(0, 1)) @ m.W + m.b) / m.T
                e = np.exp(z - z.max()); probs.append(e / e.sum())
        p = np.mean(probs, axis=0)
        z = np.log(p + 1e-12) / self.T
        p = np.exp(z - z.max()); p /= p.sum()
        score = self.main.ood_score(fmap0.mean(axis=(0, 1)))
        return {"probs": [float(v) for v in p], "fmap": fmap0, "input": x_img, "ms": (time.perf_counter() - t0) * 1000,
                "ood_score": score, "ood": bool(score is not None and score > float(self.main.ood["thr"]))}

    def cam_overlay(self, x_img, fmap, cls):
        return self.main.cam_overlay(x_img, fmap, cls)


def load_classifier(version_dir: Path):
    m = json.loads((Path(version_dir) / "metrics.json").read_text())
    return EnsembleClassifier(version_dir) if m.get("ensemble") else Classifier(version_dir)


class ModelRegistry:
    """Registry versi model (FR-12). Versi = folder di ml/models berisi metrics.json + cam_weights.npz
    + model.onnx (atau backbone_from yang menunjuk versi lain untuk hasil latih ulang cepat)."""

    def __init__(self, root: Path = config.MODELS_DIR):
        self.root = Path(root)
        self.active: Classifier | None = None

    def available(self) -> list[dict]:
        out = []
        if not self.root.exists():
            return out
        for d in sorted(self.root.iterdir()):
            if (d / "metrics.json").exists():
                m = json.loads((d / "metrics.json").read_text())
                if m.get("ensemble"):
                    if all((self.root / v / "metrics.json").exists() for v in m["ensemble"]):
                        out.append({"version": d.name, "metrics": m})
                    continue
                if not (d / "cam_weights.npz").exists():
                    continue
                if (d / "model.onnx").exists() or (m.get("backbone_from") and (self.root / m["backbone_from"] / "model.onnx").exists()):
                    out.append({"version": d.name, "metrics": m})
        return out

    def load(self, version: str) -> Classifier:
        d = self.root / version
        if not (d / "metrics.json").exists():
            raise ModelNotAvailable(f"Versi model {version} tidak ditemukan")
        self.active = load_classifier(d)
        return self.active

    def get(self):
        if self.active is None:
            raise ModelNotAvailable("Belum ada model aktif. Latih model terlebih dahulu (lihat README).")
        return self.active
