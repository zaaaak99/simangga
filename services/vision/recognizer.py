"""Pengenal "mangga / bukan mangga" (Validator, RB: foto bukan mangga ditolak).

Memakai CLIP ViT-B/32 (Radford et al., 2021; ONNX terkuantisasi dari Xenova/clip-vit-base-patch32)
secara zero-shot: embedding foto dibandingkan dengan embedding kalimat "a photo of a mango" dan
puluhan kalimat pembanding (benda, hewan, orang, buah lain). Embedding teks sudah dihitung oleh
ml/training/build_recognizer.py, sehingga saat aplikasi berjalan hanya model penglihatan yang dipakai.

Bila berkas model tidak ada, pengenal dilewati (aplikasi tetap berjalan dengan cek warna saja).
"""
from dataclasses import dataclass
from pathlib import Path
import threading

import numpy as np
from PIL import Image

DIR = Path(__file__).resolve().parents[2] / "ml" / "recognizer"
VISION = DIR / "clip_vision.onnx"
PROMPTS = DIR / "prompts.npz"
LOGIT_SCALE = 100.0
_MEAN = np.array([0.48145466, 0.4578275, 0.40821073], np.float32)
_STD = np.array([0.26862954, 0.26130258, 0.27577711], np.float32)
# Ambang peluang "mangga" (rata-rata 3 tampilan). Kalibrasi lengkap: ml/recognizer/KALIBRASI.md
MANGO_MIN = 0.10


@dataclass
class Recognition:
    p_mango: float        # jumlah peluang semua kalimat "mangga"
    top_label: str        # kalimat dengan peluang tertinggi (untuk log)

    @property
    def is_mango(self) -> bool:
        return self.p_mango >= MANGO_MIN


def _square(im: Image.Image, side: int = 224) -> Image.Image:
    """Tempel foto di kanvas persegi (tanpa memotong objek), lalu ubah ukuran."""
    im = im.convert("RGB")
    w, h = im.size
    s = max(w, h)
    canvas = Image.new("RGB", (s, s), (128, 128, 128))
    canvas.paste(im, ((s - w) // 2, (s - h) // 2))
    return canvas.resize((side, side), Image.BICUBIC)


def _center(im: Image.Image, side: int = 224) -> Image.Image:
    """Praproses standar CLIP: sisi terpendek 224 lalu potong tengah."""
    im = im.convert("RGB")
    w, h = im.size
    k = side / min(w, h)
    im = im.resize((max(side, round(w * k)), max(side, round(h * k))), Image.BICUBIC)
    w, h = im.size
    l, t = (w - side) // 2, (h - side) // 2
    return im.crop((l, t, l + side, t + side))


class Recognizer:
    def __init__(self, vision: Path = VISION, prompts: Path = PROMPTS):
        import onnxruntime as ort
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 2
        self.sess = ort.InferenceSession(str(vision), opts, providers=["CPUExecutionProvider"])
        z = np.load(prompts)
        self.text, self.is_mango, self.label = z["emb"], z["is_mango"].astype(bool), z["label"]
        self.lock = threading.Lock()

    def _embed(self, ims: list[Image.Image]) -> np.ndarray:
        x = np.stack([(np.asarray(i, np.float32) / 255.0 - _MEAN) / _STD for i in ims]).transpose(0, 3, 1, 2)
        with self.lock:
            e = self.sess.run(None, {"pixel_values": x.astype(np.float32)})[0]
        return e / np.linalg.norm(e, axis=1, keepdims=True)

    def recognize(self, im: Image.Image, crop: Image.Image | None = None) -> Recognition:
        """Nilai foto utuh (potong tengah & tanpa potong) dan potongan buah hasil segmentasi, lalu
        peluang mangga dirata-rata. Rata-rata lebih tahan salah-terima daripada nilai tertinggi:
        satu tampilan yang kebetulan mirip mangga (mis. potongan wajah) tidak langsung meloloskan foto."""
        views = [_center(im), _square(im), _square(crop if crop is not None else im)]
        logits = LOGIT_SCALE * self._embed(views) @ self.text.T
        p = np.exp(logits - logits.max(axis=1, keepdims=True))
        p /= p.sum(axis=1, keepdims=True)
        pm = p[:, self.is_mango].sum(axis=1)
        return Recognition(float(pm.mean()), str(self.label[int(p.mean(axis=0).argmax())]))


_default: Recognizer | None = None
_failed = False


def get_recognizer() -> Recognizer | None:
    global _default, _failed
    if _default is None and not _failed:
        if VISION.exists() and PROMPTS.exists():
            try:
                _default = Recognizer()
            except Exception:
                _failed = True
        else:
            _failed = True
    return _default
