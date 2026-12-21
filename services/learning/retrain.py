"""Pembelajaran offline dari koreksi pengguna (Proposal 6.2 langkah 7, UC-06, RB-06/RB-07).

"Latih ulang cepat" langsung dari aplikasi, tanpa TensorFlow:
  1. Ambil koreksi yang sudah DISETUJUI admin (RB-06).
  2. Hitung fitur GAP foto-foto koreksi memakai backbone model aktif (praproses sama).
  3. Latih ulang kepala klasifikasi (softmax, W & b) pada fitur data latih asli + fitur koreksi
     (bobot koreksi lebih besar), dengan regularisasi agar tidak menjauh dari kepala lama.
  4. Kalibrasi temperature, pilih TAU/DELTA di data validasi, evaluasi di data uji asli.
  5. Perbarui detektor di luar distribusi agar contoh koreksi (mis. varietas baru) dikenali.
  6. Simpan sebagai VERSI BARU. Versi baru tidak aktif otomatis: admin membandingkan metrik
     lalu mengaktifkannya sendiri (RB-07).

Pelatihan ulang penuh (fine-tuning backbone) tetap memakai ml/training/train.py.
"""
import json
import shutil
import threading
import time
import traceback
from pathlib import Path

import numpy as np
from PIL import Image

from services import config
from services.storage import files
from services.storage.db import Database, now
from services.vision.model import CLASS_NAMES, Classifier, ModelRegistry


# ----------------------------------------------------------------------------- metrik
def softmax(z, T=1.0):
    z = z / T
    z = z - z.max(1, keepdims=True)
    e = np.exp(z)
    return e / e.sum(1, keepdims=True)


def fit_temperature(logits, y):
    grid = np.exp(np.linspace(np.log(0.25), np.log(10), 300))
    nll = [-np.mean(np.log(softmax(logits, t)[np.arange(len(y)), y] + 1e-12)) for t in grid]
    return float(grid[int(np.argmin(nll))])


def macro_f1(y, p):
    f = []
    for k in range(5):
        tp = np.sum((p == k) & (y == k)); fp = np.sum((p == k) & (y != k)); fn = np.sum((p != k) & (y == k))
        f.append(0.0 if tp == 0 else 2 * tp / (2 * tp + fp + fn))
    return float(np.mean(f)), [float(v) for v in f]


def ece(p, y, bins=15):
    conf, pred = p.max(1), p.argmax(1)
    e = 0.0
    edges = np.linspace(0, 1, bins + 1)
    for lo, hi in zip(edges[:-1], edges[1:]):
        m = (conf > lo) & (conf <= hi)
        if m.any():
            e += m.mean() * abs((pred[m] == y[m]).mean() - conf[m].mean())
    return float(e)


def accept_mask(p, tau, delta):
    s = np.sort(p, 1)
    return (s[:, -1] >= tau) & ((s[:, -1] - s[:, -2]) >= delta)


def choose_thresholds(p, y, target_acc=0.90, init=(0.70, 0.15)):
    pred = p.argmax(1)
    best = None
    for tau in np.round(np.arange(0.50, 0.96, 0.05), 2):
        for delta in np.round(np.arange(0.05, 0.41, 0.05), 2):
            m = accept_mask(p, tau, delta)
            if not m.any():
                continue
            acc, cov = float((pred[m] == y[m]).mean()), float(m.mean())
            if acc >= target_acc:
                key = (round(cov, 6), -abs(tau - init[0]) - abs(delta - init[1]))
                if best is None or key > best[0]:
                    best = (key, float(tau), float(delta))
    return (best[1], best[2]) if best else init


def decision_stats(p, y, tau, delta):
    pred = p.argmax(1); m = accept_mask(p, tau, delta)
    return {"overall_accuracy": float((pred == y).mean()), "accepted_fraction": float(m.mean()),
            "accepted_accuracy": float((pred[m] == y[m]).mean()) if m.any() else None,
            "uncertain_fraction": float(1 - m.mean()),
            "uncertain_accuracy": float((pred[~m] == y[~m]).mean()) if (~m).any() else None}


def confusion(y, p):
    cm = np.zeros((5, 5), int)
    for a, b in zip(y, p):
        cm[a, b] += 1
    return cm.tolist()


# ----------------------------------------------------------------------------- kepala & OOD
def train_head(X, y, w, W0, b0, lam=1e-3, lr=0.05, iters=600):
    """Regresi softmax dengan regularisasi L2 menuju kepala lama (W0, b0). Full-batch Adam."""
    W, b = W0.copy(), b0.copy()
    Y = np.eye(5)[y]
    mW = np.zeros_like(W); vW = np.zeros_like(W); mb = np.zeros_like(b); vb = np.zeros_like(b)
    wsum = w.sum()
    for t in range(1, iters + 1):
        P = softmax(X @ W + b)
        G = (P - Y) * w[:, None] / wsum
        gW = X.T @ G + lam * (W - W0)
        gb = G.sum(0)
        for g, m_, v_, prm in ((gW, mW, vW, W), (gb, mb, vb, b)):
            m_[:] = 0.9 * m_ + 0.1 * g
            v_[:] = 0.999 * v_ + 0.001 * g * g
            prm -= lr * (m_ / (1 - 0.9 ** t)) / (np.sqrt(v_ / (1 - 0.999 ** t)) + 1e-8)
    return W.astype(np.float32), b.astype(np.float32)


def refit_ood(base: dict, X, y, Xval, shrink=0.1):
    z = (X - base["mu"]) @ base["comp"].T
    means = np.stack([z[y == k].mean(0) if np.any(y == k) else base["means"][k] for k in range(5)])
    r = z - means[y]
    S = np.cov(r, rowvar=False)
    S = (1 - shrink) * S + shrink * np.trace(S) / S.shape[0] * np.eye(S.shape[0])
    o = {"mu": base["mu"], "comp": base["comp"], "means": means.astype(np.float32),
         "prec": np.linalg.inv(S).astype(np.float32)}
    zv = (Xval - o["mu"]) @ o["comp"].T
    dv = zv[:, None, :] - o["means"][None]
    sv = np.sqrt(np.einsum("nkd,de,nke->nk", dv, o["prec"], dv).min(1))
    o["thr"] = np.float32(np.percentile(sv, 99))
    return o


# ----------------------------------------------------------------------------- job
def _resolve_root_version(models_dir: Path, version: str) -> str:
    m = json.loads((models_dir / version / "metrics.json").read_text())
    return m.get("backbone_from") or version


def retrain_from_corrections(db: Database, registry: ModelRegistry, base_version: str, job_id: int,
                             corr_weight: float = 5.0) -> dict:
    models_dir = registry.root
    base = Classifier(models_dir / base_version)
    root_v = _resolve_root_version(models_dir, base_version)
    emb_path = models_dir / root_v / "embeddings.npz"
    if not emb_path.exists():
        raise RuntimeError(f"Versi {root_v} tidak memiliki embeddings.npz. Latih ulang cepat butuh model v1.2 ke atas.")
    E = np.load(emb_path)
    Xtr, ytr = E["ftr"].astype(np.float32), E["ytr"].astype(int)
    Xva, yva = E["fva"].astype(np.float32), E["yva"].astype(int)
    Xte, yte = E["fte"].astype(np.float32), E["yte"].astype(int)

    rows = db.q("""SELECT c.correction_id, c.kelas_benar, i.path FROM corrections c
                   JOIN images i ON i.scan_id = c.scan_id
                   WHERE c.status_tinjauan='disetujui' AND i.valid=1 AND i.path IS NOT NULL""")
    if not rows:
        raise RuntimeError("Belum ada koreksi yang disetujui admin.")
    Xc, yc, used = [], [], set()
    for r in rows:
        f = files.local_path(r["path"])
        if not f.exists():
            continue
        im = Image.open(f).convert("RGB")
        fmap = base.features(base.model_input(im))
        Xc.append(fmap.mean(axis=(0, 1))); yc.append(int(r["kelas_benar"])); used.add(r["correction_id"])
    if not Xc:
        raise RuntimeError("Foto koreksi tidak ditemukan di penyimpanan.")
    Xc, yc = np.array(Xc, np.float32), np.array(yc)

    X = np.concatenate([Xtr, Xc]); y = np.concatenate([ytr, yc])
    w = np.concatenate([np.ones(len(ytr)), np.full(len(yc), corr_weight)])
    W, b = train_head(X, y, w, base.W, base.b)

    T = fit_temperature(Xva @ W + b, yva)
    pv = softmax(Xva @ W + b, T); pt_raw = softmax(Xte @ W + b); pt = softmax(Xte @ W + b, T)
    tau, delta = choose_thresholds(pv, yva)
    pred = pt.argmax(1)
    f1, per = macro_f1(yte, pred)
    old_pred = softmax(Xte @ base.W + base.b, base.T).argmax(1)
    pc = softmax(Xc @ W + b, T).argmax(1)
    pc_old = softmax(Xc @ base.W + base.b, base.T).argmax(1)

    # nama versi baru
    n = 1
    while (models_dir / f"{root_v}-r{n}").exists():
        n += 1
    new_v = f"{root_v}-r{n}"
    out = models_dir / new_v
    out.mkdir(parents=True)
    np.savez(out / "cam_weights.npz", W=W, b=b)
    ood = refit_ood(base.ood, np.concatenate([Xtr, Xc]), y, Xva) if base.ood else None
    if ood:
        np.savez(out / "ood.npz", **ood)
    m = dict(base.metrics)
    for k in ("history", "threshold_curve", "classification_report", "robustness_background"):
        m.pop(k, None)
    m.update({
        "version": new_v, "backbone_from": root_v, "retrained_from": base_version,
        "architecture": base.metrics.get("architecture", "MobileNetV2") + " + kepala dilatih ulang dari koreksi",
        "n_corrections": int(len(yc)), "correction_weight": corr_weight,
        "corrections_accuracy_before": float((pc_old == yc).mean()),
        "corrections_accuracy_after": float((pc == yc).mean()),
        "temperature": T, "tau": tau, "delta": delta,
        "test_accuracy": float((pred == yte).mean()), "test_macro_f1": f1, "test_per_class_f1": per,
        "test_off_by_one_accuracy": float(np.mean(np.abs(pred - yte) <= 1)),
        "test_accuracy_before": float((old_pred == yte).mean()),
        "ece_before": ece(pt_raw, yte), "ece_after": ece(pt, yte),
        "confusion_matrix": confusion(yte, pred), "decision": decision_stats(pt, yte, tau, delta),
        "ood_threshold": float(ood["thr"]) if ood else None,
        "trained_at": time.strftime("%Y-%m-%d %H:%M"), "total_epochs": 0,
    })
    (out / "metrics.json").write_text(json.dumps(m, indent=2))
    with db.tx() as c:
        c.executemany("UPDATE corrections SET dipakai_versi=? WHERE correction_id=?", [(new_v, i) for i in used])
    return {"versi": new_v, "n_koreksi": int(len(yc)), "macro_f1": f1, "macro_f1_sebelum": base.metrics.get("test_macro_f1"),
            "akurasi_koreksi_sebelum": m["corrections_accuracy_before"], "akurasi_koreksi_sesudah": m["corrections_accuracy_after"]}


def start_retrain_job(db: Database, registry: ModelRegistry, actor: str, on_done=None) -> int:
    if registry.active is None:
        raise RuntimeError("Belum ada model aktif.")
    running = db.q1("SELECT job_id FROM jobs WHERE jenis='latih_ulang' AND status='berjalan'")
    if running:
        return running["job_id"]
    base_v = registry.active.metrics.get("retrain_base") or registry.active.version
    root_v = _resolve_root_version(registry.root, base_v)
    if not (registry.root / root_v / "embeddings.npz").exists():
        raise RuntimeError(f"Model aktif ({base_v}) belum mendukung latih ulang cepat. Aktifkan model v1.2 ke atas.")
    if not db.q1("SELECT 1 FROM corrections WHERE status_tinjauan='disetujui'"):
        raise RuntimeError("Belum ada koreksi yang disetujui admin.")
    with db.tx() as c:
        job_id = c.execute("INSERT INTO jobs(jenis, status, pesan, mulai) VALUES ('latih_ulang','berjalan',?,?)",
                           (f"Melatih ulang dari {base_v}", now())).lastrowid
    db.audit(actor, "latih_ulang_mulai", {"job_id": job_id, "dasar": base_v})

    def run():
        try:
            res = retrain_from_corrections(db, registry, base_v, job_id)
            if on_done:  # daftarkan versi baru dulu, baru tandai selesai (agar daftar model sudah memuatnya)
                on_done()
            with db.tx() as c:
                c.execute("UPDATE jobs SET status='selesai', hasil=?, pesan=?, selesai=? WHERE job_id=?",
                          (json.dumps(res), f"Versi {res['versi']} siap ditinjau", now(), job_id))
            db.audit(actor, "latih_ulang_selesai", res)
        except Exception as e:
            traceback.print_exc()
            with db.tx() as c:
                c.execute("UPDATE jobs SET status='gagal', pesan=?, selesai=? WHERE job_id=?", (str(e)[:300], now(), job_id))
            db.audit(actor, "latih_ulang_gagal", {"pesan": str(e)[:300]})

    threading.Thread(target=run, daemon=True).start()
    return job_id
