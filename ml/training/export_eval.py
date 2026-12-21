"""Tahap evaluasi & ekspor (Proposal 5.4 langkah 7-9 dan 5.5).
Dijalankan otomatis oleh train.py; bisa juga dijalankan ulang:
    python ml/training/export_eval.py --dir ml/models/v1.0
"""
import argparse, json, os, time
from pathlib import Path

os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")
import numpy as np
from sklearn.metrics import f1_score, accuracy_score, confusion_matrix, classification_report

from evaluate_utils import (CLASS_NAMES, ece_score, fit_temperature, softmax,
                            choose_thresholds, decision_stats, save_plots, hsv_svm_baseline)
from train import IMG, CROP, load_split, composite


def export_onnx(keras_path, out_path):
    """Model inferensi tanpa augmentasi: output logits + feature map 7x7xC (untuk CAM / FR-10)."""
    import tensorflow as tf, keras, tf2onnx
    from keras import layers
    model = keras.models.load_model(keras_path)
    base = next(l for l in model.layers if l.name.startswith("mobilenetv2"))
    dense = model.get_layer("logits")
    inp = keras.Input((IMG, IMG, 3), name="image")
    x = layers.Rescaling(1 / 127.5, offset=-1)(inp)
    feat = base(x, training=False)
    logits = dense(layers.GlobalAveragePooling2D()(feat))
    infer = keras.Model(inp, [logits, feat])
    spec = (tf.TensorSpec((None, IMG, IMG, 3), tf.float32, name="image"),)

    @tf.function(input_signature=spec)
    def fn(image):
        lo, fe = infer(image, training=False)
        return {"logits": tf.identity(lo), "features": tf.identity(fe)}

    tf2onnx.convert.from_function(fn, input_signature=spec, opset=17, output_path=str(out_path))
    W, b = dense.get_weights()
    return W, b


def export_tflite(keras_path, out_path):
    """Proposal 5.4 langkah 9: konversi juga ke TFLite (untuk perangkat edge, mis. Raspberry Pi)."""
    try:
        import tensorflow as tf, keras
        from keras import layers
        model = keras.models.load_model(keras_path)
        base = next(l for l in model.layers if l.name.startswith("mobilenetv2"))
        inp = keras.Input((IMG, IMG, 3), name="image")
        x = layers.Rescaling(1 / 127.5, offset=-1)(inp)
        lo = model.get_layer("logits")(layers.GlobalAveragePooling2D()(base(x, training=False)))
        conv = tf.lite.TFLiteConverter.from_keras_model(keras.Model(inp, lo))
        conv.optimizations = [tf.lite.Optimize.DEFAULT]
        Path(out_path).write_bytes(conv.convert())
    except Exception as e:  # TFLite opsional; ONNX tetap dipakai aplikasi
        print("Ekspor TFLite dilewati:", e)


def fit_ood(feats, y, dim=64):
    from sklearn.covariance import LedoitWolf
    mu = feats.mean(0)
    _, _, vt = np.linalg.svd(feats - mu, full_matrices=False)
    comp = vt[:dim]
    z = (feats - mu) @ comp.T
    means = np.stack([z[y == k].mean(0) for k in range(5)])
    cov = LedoitWolf().fit(z - means[y]).covariance_
    return {"mu": mu.astype(np.float32), "comp": comp.astype(np.float32),
            "means": means.astype(np.float32), "prec": np.linalg.inv(cov).astype(np.float32)}


def ood_score(o, feats):
    z = (feats - o["mu"]) @ o["comp"].T
    diff = z[:, None, :] - o["means"][None]
    return np.sqrt(np.einsum("nkd,de,nke->nk", diff, o["prec"], diff).min(1))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="data/raw")
    ap.add_argument("--split", default="data/processed/split.csv")
    ap.add_argument("--dir", required=True)
    a = ap.parse_args()
    out = Path(a.dir)
    info = json.load(open(out / "train_info.json"))
    L = np.load(out / "logits.npz")
    lv, yva, lt, yte = L["lv"], L["yva"], L["lt"], L["yte"]

    T = fit_temperature(lv, yva)
    pv, pt_raw, pt = softmax(lv, T), softmax(lt), softmax(lt, T)
    tau, delta, curve = choose_thresholds(pv, yva)
    pred = pt.argmax(1)

    iso = info.get("isolated_dir") if info.get("preprocess") == "isolate" else None
    d = load_split(a.data, a.split, iso)
    if iso:
        d_rgba = d
        d = {k: (composite(x), y) for k, (x, y) in d.items()}
    baseline = hsv_svm_baseline(d["train"][0], d["train"][1], d["test"][0], d["test"][1])

    W, b = export_onnx(out / "model.keras", out / "model.onnx")
    np.savez(out / "cam_weights.npz", W=W, b=b)
    export_tflite(out / "model.keras", out / "model.tflite")

    import onnxruntime as ort
    sess = ort.InferenceSession(str(out / "model.onnx"))
    names = [o.name for o in sess.get_outputs()]

    def run(x):
        lo, fe = [], []
        for i in range(0, len(x), 32):
            o = dict(zip(names, sess.run(None, {"image": x[i:i + 32].astype("float32")})))
            lo.append(o["logits"]); fe.append(o["features"].mean(axis=(1, 2)))
        return np.concatenate(lo), np.concatenate(fe)

    # Deteksi di luar distribusi (OOD): jarak Mahalanobis pada fitur GAP (Lee et al., 2018)
    _, ftr = run(d["train"][0]); _, fva = run(d["val"][0]); _, fte = run(d["test"][0])
    ood = fit_ood(ftr, d["train"][1])
    sva, ste = ood_score(ood, fva), ood_score(ood, fte)
    ood["thr"] = np.float32(np.percentile(sva, 99))
    np.savez(out / "ood.npz", **ood)
    # fitur GAP disimpan untuk "latih ulang cepat" dari koreksi di aplikasi (services/learning/retrain.py)
    np.savez_compressed(out / "embeddings.npz", ftr=ftr.astype(np.float16), ytr=d["train"][1],
                        fva=fva.astype(np.float16), yva=yva, fte=fte.astype(np.float16), yte=yte)

    # Uji ketahanan terhadap latar: buah yang sama di atas latar berbeda
    robust = {}
    rob_dir = iso or ("data/processed/isolated" if Path("data/processed/isolated").exists() else None)
    if rob_dir:
        if not iso:
            d_rgba = load_split(a.data, a.split, rob_dir)
        xr = d_rgba["test"][0]
        rng = np.random.default_rng(0)
        variants = {"abu-abu": composite(xr), "putih": composite(xr, (250, 250, 250)), "hitam": composite(xr, (5, 5, 5)),
                    "warna acak": np.stack([composite(x[None], rng.uniform(0, 255, 3))[0] for x in xr])}
        for k, xv in variants.items():
            lo, fv = run(xv)
            pv = softmax(lo, T)
            robust[k] = {"accuracy": float((pv.argmax(1) == yte).mean()), "mean_conf": float(pv.max(1).mean()),
                         "ood_rate": float((ood_score(ood, fv) > ood["thr"]).mean())}
        del d_rgba
    xte = d["test"][0][:64].astype("float32"); del d
    for _ in range(3):
        sess.run(None, {"image": xte[:1]})
    ts = []
    for i in range(50):
        s = time.perf_counter(); sess.run(None, {"image": xte[i:i + 1]}); ts.append((time.perf_counter() - s) * 1000)
    onnx_logits = sess.run(None, {"image": xte[:16]})[names.index("logits")]

    pretrained = info["pretrained"] != "none"
    m = {
        "version": info["version"],
        "architecture": "MobileNetV2" + ("" if info.get("alpha", 1.0) == 1.0 else f" (alpha {info['alpha']})"),
        "pretrained": info["pretrained"],
        "transfer_learning": pretrained,
        "classes": CLASS_NAMES, "input_size": IMG, "crop": CROP,
        "n_train": info["n_train"], "n_val": info["n_val"], "n_test": info["n_test"],
        "stage1_epochs": info["stage1_epochs"], "total_epochs": len(info["history"]),
        "train_seconds": info["train_seconds"],
        "temperature": float(T), "tau": float(tau), "delta": float(delta),
        "test_accuracy": float(accuracy_score(yte, pred)),
        "test_macro_f1": float(f1_score(yte, pred, average="macro")),
        "test_per_class_f1": [float(v) for v in f1_score(yte, pred, average=None, zero_division=0)],
        "test_off_by_one_accuracy": float(np.mean(np.abs(pred - yte) <= 1)),
        "ece_before": float(ece_score(pt_raw, yte)), "ece_after": float(ece_score(pt, yte)),
        "confusion_matrix": confusion_matrix(yte, pred, labels=range(5)).tolist(),
        "decision": decision_stats(pt, yte, tau, delta),
        "baseline_hsv_svm": baseline,
        "latency_ms_p50": float(np.percentile(ts, 50)), "latency_ms_p95": float(np.percentile(ts, 95)),
        "model_size_mb": round((out / "model.onnx").stat().st_size / 1e6, 2),
        "onnx_max_abs_diff": float(np.abs(onnx_logits - lt[:16]).max()),
        "preprocess": info.get("preprocess", "center_crop"),
        "config": info.get("config"),
        "ood_threshold": float(ood["thr"]), "ood_rate_val": float((sva > ood["thr"]).mean()),
        "ood_rate_test": float((ste > ood["thr"]).mean()),
        "robustness_background": robust,
        "classification_report": classification_report(yte, pred, target_names=CLASS_NAMES, output_dict=True, zero_division=0),
        "threshold_curve": curve, "history": info["history"],
        "trained_at": time.strftime("%Y-%m-%d %H:%M"),
    }
    with open(out / "metrics.json", "w") as f:
        json.dump(m, f, indent=2)
    save_plots(m, pt_raw, pt, yte, out)
    keys = ["test_accuracy", "test_macro_f1", "test_off_by_one_accuracy", "ece_before", "ece_after",
            "temperature", "tau", "delta", "latency_ms_p50", "model_size_mb", "onnx_max_abs_diff"]
    print(json.dumps({k: m[k] for k in keys}, indent=2))
    print("keputusan:", m["decision"]); print("baseline:", baseline)


if __name__ == "__main__":
    main()
