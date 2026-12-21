"""Pelatihan model SIMANGGA (Proposal 5.4 & Tabel 5).

MobileNetV2 (bobot ImageNet) + GAP + Dropout 0.2 + Dense 5 softmax.
Tahap 1: backbone dibekukan, Adam 1e-3, maks 10 epoch.
Tahap 2: lapisan atas dibuka, Adam 1e-5, maks 20 epoch.
Early stopping: macro-F1 validasi tidak naik selama 5 epoch.
Setelah itu: temperature scaling, penentuan TAU/DELTA, evaluasi data uji,
baseline HSV+SVM, dan ekspor ONNX (logits + feature map untuk CAM).

Contoh (Google Colab / laptop dengan internet):
    python ml/training/train.py --version v1.0                      # foto utuh (v1.0, v1.1)
    python ml/training/prepare_isolated.py                          # sekali: pisahkan buah dari latar
    python ml/training/train.py --isolated --version v1.2           # buah saja + latar acak (v1.2)
"""
import argparse, csv, json, os, time
from pathlib import Path

os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")
import numpy as np
import tensorflow as tf
import keras
from keras import layers
from PIL import Image
from sklearn.metrics import f1_score



IMG = 224
CROP = 0.9  # potong tengah 90% untuk membuang sebagian sudut hitam hasil rotasi


def load_image(path):
    im = Image.open(path).convert("RGB")
    w, h = im.size
    cw, ch = int(w * CROP), int(h * CROP)
    l, t = (w - cw) // 2, (h - ch) // 2
    im = im.crop((l, t, l + cw, t + ch)).resize((IMG, IMG), Image.BILINEAR)
    return np.asarray(im, dtype=np.uint8)


def load_split(data_dir, split_csv, isolated=None):
    """isolated=None: foto utuh (potong tengah). isolated=<folder>: PNG RGBA hasil prepare_isolated.py."""
    out = {"train": ([], []), "val": ([], []), "test": ([], [])}
    with open(split_csv) as f:
        for r in csv.DictReader(f):
            x, y = out[r["split"]]
            if isolated:
                p = Path(isolated) / (r["path"].rsplit(".", 1)[0] + ".png")
                x.append(np.asarray(Image.open(p).convert("RGBA").resize((IMG, IMG)), dtype=np.uint8))
            else:
                x.append(load_image(Path(data_dir) / r["path"]))
            y.append(int(r["label"]))
    return {k: (np.stack(v[0]), np.array(v[1])) for k, v in out.items()}


BG_GRAY = 128


def composite(x, bg=BG_GRAY):
    """RGBA -> RGB di atas latar warna tetap (dipakai untuk validasi, uji, dan inferensi)."""
    a = x[..., 3:4].astype(np.float32) / 255
    bg = np.broadcast_to(np.array(bg, np.float32), x[..., :3].shape)
    return (x[..., :3] * a + bg * (1 - a)).round().astype(np.uint8)


def _random_bg(a, b):
    """Latar acak per gambar: abu-abu netral, warna polos acak, atau warna + derau."""
    a = tf.cast(a, tf.float32)
    rgb, al = a[..., :3], a[..., 3:] / 255.0
    n = tf.shape(a)[0]
    color = tf.random.uniform([n, 1, 1, 3], 0, 255)
    use_gray = tf.cast(tf.random.uniform([n, 1, 1, 1]) < 0.3, tf.float32)
    color = use_gray * BG_GRAY + (1 - use_gray) * color
    noise = tf.random.normal(tf.shape(rgb)) * tf.random.uniform([n, 1, 1, 1], 0, 25)
    bg = tf.clip_by_value(color + noise, 0, 255)
    return rgb * al + bg * (1 - al), b


def ds(x, y=None, batch=32, shuffle=False, random_bg=False):
    d = tf.data.Dataset.from_tensor_slices((x, y) if y is not None else x)
    if shuffle:
        d = d.shuffle(len(x), seed=42, reshuffle_each_iteration=True)
    if random_bg:
        return d.batch(batch).map(_random_bg, num_parallel_calls=2).prefetch(2)
    f = (lambda a, b: (tf.cast(a, tf.float32), b)) if y is not None else (lambda a: tf.cast(a, tf.float32))
    return d.batch(batch).map(f, num_parallel_calls=2).prefetch(2)


def build_model(weights, dropout=0.2, alpha=1.0, bright=0.05):
    inp = keras.Input((IMG, IMG, 3), name="image")  # piksel 0..255
    # Augmentasi ringan: warna adalah petunjuk utama kematangan, jadi perubahan
    # kecerahan/kontras dijaga kecil agar tidak mengaburkan perbedaan antarkelas.
    aug_layers = [layers.RandomFlip("horizontal_and_vertical"), layers.RandomZoom((-0.1, 0.0))]
    if bright > 0:
        aug_layers += [layers.RandomBrightness(bright, value_range=(0, 255)), layers.RandomContrast(bright)]
    aug = keras.Sequential(aug_layers, name="augmentasi")
    x = aug(inp)
    x = layers.Rescaling(1 / 127.5, offset=-1, name="normalisasi")(x)  # preprocessing MobileNetV2
    base = keras.applications.MobileNetV2(include_top=False, weights=weights,
                                          input_shape=(IMG, IMG, 3), alpha=alpha)
    feat = base(x)
    x = layers.GlobalAveragePooling2D(name="gap")(feat)
    x = layers.Dropout(dropout)(x)
    logits = layers.Dense(5, name="logits")(x)
    return keras.Model(inp, logits), base


class MacroF1EarlyStop(keras.callbacks.Callback):
    def __init__(self, xv, yv, patience=5, log=None):
        super().__init__(); self.xv, self.yv, self.patience = xv, yv, patience
        self.best, self.wait, self.best_w, self.log = -1, 0, None, log if log is not None else []

    def on_epoch_end(self, epoch, logs=None):
        pred = self.model.predict(ds(self.xv, batch=64), verbose=0).argmax(1)
        f1 = f1_score(self.yv, pred, average="macro")
        logs = logs or {}
        self.log.append({**{k: float(v) for k, v in logs.items()}, "val_macro_f1": float(f1)})
        print(f"  val_macro_f1={f1:.4f}")
        if f1 > self.best:
            self.best, self.wait, self.best_w = f1, 0, self.model.get_weights()
        else:
            self.wait += 1
            if self.wait >= self.patience:
                self.model.stop_training = True

    def on_train_end(self, logs=None):
        if self.best_w is not None:
            self.model.set_weights(self.best_w)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="data/raw")
    ap.add_argument("--split", default="data/processed/split.csv")
    ap.add_argument("--out", default="ml/models")
    ap.add_argument("--version", default="v1.0")
    ap.add_argument("--weights", default="imagenet", help="'imagenet' atau 'none'")
    ap.add_argument("--epochs1", type=int, default=6)
    ap.add_argument("--epochs2", type=int, default=25)
    ap.add_argument("--unfreeze", type=int, default=70, help="jumlah lapisan atas backbone yang dibuka")
    ap.add_argument("--batch", type=int, default=32)
    ap.add_argument("--lr2", type=float, default=1e-4, help="laju belajar tahap 2")
    ap.add_argument("--bright", type=float, default=0.05, help="kekuatan augmentasi kecerahan/kontras")
    ap.add_argument("--patience", type=int, default=6)
    ap.add_argument("--isolated", nargs="?", const="data/processed/isolated", default=None,
                    help="latih dari buah yang sudah dipisahkan dari latar (folder hasil prepare_isolated.py)")
    ap.add_argument("--alpha", type=float, default=1.0, help="lebar MobileNetV2 (1.0 = standar)")
    a = ap.parse_args()
    keras.utils.set_random_seed(42)
    out = Path(a.out) / a.version; out.mkdir(parents=True, exist_ok=True)

    t0 = time.time()
    d = load_split(a.data, a.split, a.isolated)
    (xtr, ytr), (xva, yva), (xte, yte) = d["train"], d["val"], d["test"]
    if a.isolated:  # validasi & uji memakai latar abu-abu netral, sama seperti saat inferensi
        xva, xte = composite(xva), composite(xte)
    # tetap uint8 di memori; dikonversi ke float per batch lewat tf.data
    print(f"data: latih {len(ytr)}, validasi {len(yva)}, uji {len(yte)}  ({time.time()-t0:.0f}s)")

    weights = None if a.weights.lower() == "none" else a.weights
    model, base = build_model(weights, alpha=a.alpha, bright=a.bright)
    loss = keras.losses.SparseCategoricalCrossentropy(from_logits=True)
    history = []

    # ---- Tahap 1 ----
    if weights is not None:
        base.trainable = False
        model.compile(keras.optimizers.Adam(1e-3), loss, metrics=["accuracy"])
        print("Tahap 1: backbone dibekukan")
        cb = MacroF1EarlyStop(xva, yva, a.patience, history)
        model.fit(ds(xtr, ytr, a.batch, True, random_bg=bool(a.isolated)), validation_data=ds(xva, yva, 64), epochs=a.epochs1, callbacks=[cb], verbose=2)
        stage1_epochs = len(history)
        # ---- Tahap 2 ----
        base.trainable = True
        for l in base.layers[:-a.unfreeze]:
            l.trainable = False
        for l in base.layers:
            if isinstance(l, layers.BatchNormalization):
                l.trainable = False
        lr2 = a.lr2
    else:
        stage1_epochs = 0
        base.trainable = True
        lr2 = 1e-3  # tanpa bobot ImageNet seluruh jaringan dilatih dari awal
    model.compile(keras.optimizers.Adam(lr2), loss, metrics=["accuracy"])
    print("Tahap 2: fine-tuning")
    cb = MacroF1EarlyStop(xva, yva, a.patience, history)
    model.fit(ds(xtr, ytr, a.batch, True, random_bg=bool(a.isolated)), validation_data=ds(xva, yva, 64), epochs=a.epochs2, callbacks=[cb], verbose=2)
    train_time = time.time() - t0

    # ---- Simpan model & logits, lalu evaluasi/ekspor di proses terpisah (hemat memori) ----
    lv = model.predict(ds(xva, batch=64), verbose=0)
    lt = model.predict(ds(xte, batch=64), verbose=0)
    model.save(out / "model.keras")
    np.savez(out / "logits.npz", lv=lv, yva=yva, lt=lt, yte=yte)
    info = {"version": a.version, "pretrained": weights or "none", "alpha": a.alpha,
            "preprocess": "isolate" if a.isolated else "center_crop", "isolated_dir": a.isolated,
            "config": {"lr2": a.lr2, "unfreeze": a.unfreeze, "bright": a.bright, "epochs1": a.epochs1,
                       "epochs2": a.epochs2, "patience": a.patience, "batch": a.batch},
            "stage1_epochs": stage1_epochs, "train_seconds": round(train_time), "history": history,
            "n_train": int(len(ytr)), "n_val": int(len(yva)), "n_test": int(len(yte))}
    with open(out / "train_info.json", "w") as f:
        json.dump(info, f, indent=2)
    del xtr, xva, xte, model, base, d
    import sys
    script = str(Path(__file__).with_name("export_eval.py"))
    print("Lanjut ke evaluasi & ekspor ONNX ...", flush=True)
    os.execv(sys.executable, [sys.executable, script, "--data", a.data, "--split", a.split, "--dir", str(out)])

if __name__ == "__main__":
    main()
