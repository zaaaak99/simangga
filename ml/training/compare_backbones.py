"""Pembanding arsitektur (Proposal Tabel 5: "ResNet-18 sebagai pembanding opsional").

Keras tidak menyediakan ResNet-18, jadi dipakai ResNet50V2 (keluarga ResNet terdekat yang tersedia
dengan bobot ImageNet). Perbandingan dibuat adil: backbone dibekukan, fitur GAP diambil dari citra
yang sama (buah dipisahkan dari latar, latar abu-abu), lalu kepala regresi logistik dilatih pada
data latih dan dievaluasi pada data uji. Baris model final (fine-tuning) diambil dari metrics.json.

    python ml/training/compare_backbones.py --version v1.2
"""
import argparse, json, os, time
from pathlib import Path

os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")
import numpy as np
import keras
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, f1_score
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline

from train import load_split, composite


def feats(name, X):
    if name == "MobileNetV2":
        m = keras.applications.MobileNetV2(include_top=False, weights="imagenet", pooling="avg", input_shape=(224, 224, 3))
        pre = keras.applications.mobilenet_v2.preprocess_input
    else:
        m = keras.applications.ResNet50V2(include_top=False, weights="imagenet", pooling="avg", input_shape=(224, 224, 3))
        pre = keras.applications.resnet_v2.preprocess_input
    t0 = time.time()
    out = np.concatenate([m.predict(pre(X[i:i + 32].astype("float32")), verbose=0) for i in range(0, len(X), 32)])
    return out, m.count_params(), (time.time() - t0) / len(X) * 1000


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--version", default="v1.2")
    ap.add_argument("--isolated", default="data/processed/isolated")
    a = ap.parse_args()
    d = load_split("data/raw", "data/processed/split.csv", a.isolated)
    d = {k: (composite(x), y) for k, (x, y) in d.items()}
    rows = []
    for name in ["MobileNetV2", "ResNet50V2"]:
        ftr, params, ms = feats(name, d["train"][0])
        fte, _, _ = feats(name, d["test"][0])
        clf = make_pipeline(StandardScaler(), LogisticRegression(C=0.5, max_iter=3000)).fit(ftr, d["train"][1])
        p = clf.predict(fte)
        rows.append({"model": f"{name} beku + regresi logistik", "accuracy": float(accuracy_score(d["test"][1], p)),
                     "macro_f1": float(f1_score(d["test"][1], p, average="macro")), "params": f"{params / 1e6:.1f} juta",
                     "ms_per_citra_cpu": round(ms, 1)})
        print(rows[-1])
    mp = Path("ml/models") / a.version / "metrics.json"
    m = json.loads(mp.read_text())
    rows.append({"model": f"MobileNetV2 fine-tuning ({a.version}, dipakai aplikasi)", "accuracy": m["test_accuracy"],
                 "macro_f1": m["test_macro_f1"], "params": "2.3 juta", "ms_per_citra_cpu": round(m.get("latency_ms_p50", 0), 1)})
    m["resnet_comparison"] = rows
    mp.write_text(json.dumps(m, indent=2))


if __name__ == "__main__":
    main()
