"""Membuat versi model gabungan (ensemble) + test-time augmentation dan mengevaluasinya.

    python ml/training/build_ensemble.py --members v1.2 v1.3 --version v1.4

Anggota memakai praproses "isolate". Probabilitas terkalibrasi tiap anggota pada 4 tampilan
(asli, flip horizontal, flip vertikal, rotasi 180) dirata-rata, lalu temperature ensemble
dipasang di data validasi. Versi baru hanya berisi metrics.json + grafik (bobot dipakai dari anggota).
"""
import argparse, csv, json, sys, time
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(Path(__file__).parent))
from evaluate_utils import CLASS_NAMES, ece_score, choose_thresholds, decision_stats, save_plots  # noqa: E402
from sklearn.metrics import f1_score, confusion_matrix, accuracy_score, classification_report  # noqa: E402


def composite(x, bg=128):
    a = x[..., 3:4].astype(np.float32) / 255
    return (x[..., :3] * a + np.array(bg, np.float32) * (1 - a)).round().astype(np.uint8)


def load(split, iso):
    X, y = [], []
    for r in csv.DictReader(open(ROOT / "data/processed/split.csv")):
        if r["split"] == split:
            X.append(np.asarray(Image.open(Path(iso) / (r["path"].rsplit(".", 1)[0] + ".png")).convert("RGBA").resize((224, 224))))
            y.append(int(r["label"]))
    return np.stack(X), np.array(y)


def member_probs(v, X):
    import onnxruntime as ort
    d = ROOT / "ml/models" / v
    s = ort.InferenceSession(str(d / "model.onnx")); names = [o.name for o in s.get_outputs()]
    H = np.load(d / "cam_weights.npz"); T = json.load(open(d / "metrics.json"))["temperature"]
    out = []
    for V in (X, X[:, :, ::-1], X[:, ::-1], X[:, ::-1, ::-1]):
        f = np.concatenate([dict(zip(names, s.run(None, {"image": V[i:i + 32].astype("float32")})))["features"].mean((1, 2))
                            for i in range(0, len(V), 32)])
        z = (f @ H["W"] + H["b"]) / T
        e = np.exp(z - z.max(1, keepdims=True)); out.append(e / e.sum(1, keepdims=True))
    return out


def ens(members, X):
    return np.mean([p for v in members for p in member_probs(v, X)], axis=0)


def temper(p, T):
    z = np.log(p + 1e-12) / T
    e = np.exp(z - z.max(1, keepdims=True)); return e / e.sum(1, keepdims=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--members", nargs="+", default=["v1.2", "v1.3"])
    ap.add_argument("--version", default="v1.4")
    ap.add_argument("--isolated", default=str(ROOT / "data/processed/isolated"))
    a = ap.parse_args()
    out = ROOT / "ml/models" / a.version; out.mkdir(parents=True, exist_ok=True)
    xv, yv = load("val", a.isolated); xt, yt = load("test", a.isolated)
    pv, pt_raw = ens(a.members, composite(xv)), ens(a.members, composite(xt))
    grid = np.exp(np.linspace(np.log(0.25), np.log(4), 300))
    T = float(grid[np.argmin([-np.mean(np.log(temper(pv, t)[np.arange(len(yv)), yv] + 1e-12)) for t in grid])])
    pvc, pt = temper(pv, T), temper(pt_raw, T)
    tau, delta, curve = choose_thresholds(pvc, yv)
    pred = pt.argmax(1)
    rng = np.random.default_rng(0)
    robust = {}
    for k, bg in [("abu-abu", 128), ("putih", (250, 250, 250)), ("hitam", (5, 5, 5)), ("warna acak", None)]:
        Xb = composite(xt, bg) if bg is not None else np.stack([composite(x[None], rng.uniform(0, 255, 3))[0] for x in xt])
        pb = temper(ens(a.members, Xb), T)
        robust[k] = {"accuracy": float((pb.argmax(1) == yt).mean()), "mean_conf": float(pb.max(1).mean()), "ood_rate": None}
    # latensi lewat kelas aplikasi
    from services.vision.model import EnsembleClassifier
    main_m = json.load(open(ROOT / "ml/models" / a.members[-1] / "metrics.json"))
    m = {"version": a.version, "ensemble": a.members, "tta": True, "retrain_base": a.members[-1],
         "architecture": "Ensemble MobileNetV2 (" + " + ".join(a.members) + ") + TTA 4 tampilan",
         "preprocess": "isolate", "pretrained": "imagenet", "transfer_learning": True, "classes": CLASS_NAMES,
         "input_size": 224, "temperature": T, "tau": tau, "delta": delta,
         "threshold_policy": "persentase diterima terbesar dengan akurasi data diterima >= 90% (validasi)",
         "n_train": main_m["n_train"], "n_val": int(len(yv)), "n_test": int(len(yt)), "total_epochs": 0,
         "test_accuracy": float(accuracy_score(yt, pred)), "test_macro_f1": float(f1_score(yt, pred, average="macro")),
         "test_per_class_f1": [float(v) for v in f1_score(yt, pred, average=None)],
         "test_off_by_one_accuracy": float(np.mean(np.abs(pred - yt) <= 1)),
         "ece_before": float(ece_score(pt_raw, yt)), "ece_after": float(ece_score(pt, yt)),
         "confusion_matrix": confusion_matrix(yt, pred, labels=range(5)).tolist(),
         "decision": decision_stats(pt, yt, tau, delta), "baseline_hsv_svm": main_m.get("baseline_hsv_svm"),
         "resnet_comparison": main_m.get("resnet_comparison"), "robustness_background": robust,
         "ood_rate_test": main_m.get("ood_rate_test"), "threshold_curve": curve, "history": [],
         "classification_report": classification_report(yt, pred, target_names=CLASS_NAMES, output_dict=True),
         "model_size_mb": round(sum(json.load(open(ROOT / "ml/models" / v / "metrics.json")).get("model_size_mb", 0) for v in a.members), 2),
         "trained_at": time.strftime("%Y-%m-%d %H:%M")}
    (out / "metrics.json").write_text(json.dumps(m, indent=2))
    clf = EnsembleClassifier(out)
    ims = [Image.fromarray(composite(x[None])[0]) for x in xt[:30]]
    ts = []
    for im in ims:
        x0 = time.perf_counter(); clf.main.mode = "center_crop"; clf.predict(im); ts.append((time.perf_counter() - x0) * 1000)
    m["latency_ms_p50"], m["latency_ms_p95"] = float(np.percentile(ts, 50)), float(np.percentile(ts, 95))
    (out / "metrics.json").write_text(json.dumps(m, indent=2))
    save_plots(m, pt_raw, pt, yt, out)
    print(json.dumps({k: m[k] for k in ["test_accuracy", "test_macro_f1", "test_off_by_one_accuracy", "ece_before",
                                        "ece_after", "temperature", "tau", "delta", "latency_ms_p50"]}, indent=1))
    print("keputusan", m["decision"]); print("latar", {k: round(v["accuracy"], 3) for k, v in robust.items()})


if __name__ == "__main__":
    main()
