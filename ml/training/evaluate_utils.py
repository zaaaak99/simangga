"""Utilitas evaluasi (Proposal 5.5 & 5.6): kalibrasi, ECE, ambang keputusan, grafik, baseline."""
import numpy as np

CLASS_NAMES = ["Sangat Mentah", "Mentah", "Mengkal", "Matang", "Sangat Matang"]


def softmax(logits, T=1.0):
    z = logits / T
    z = z - z.max(1, keepdims=True)
    e = np.exp(z)
    return e / e.sum(1, keepdims=True)


def nll(logits, y, T):
    p = softmax(logits, T)
    return -np.mean(np.log(p[np.arange(len(y)), y] + 1e-12))


def fit_temperature(logits, y):
    """Temperature scaling (Guo et al., 2017): cari T yang meminimalkan NLL validasi."""
    grid = np.exp(np.linspace(np.log(0.25), np.log(10), 400))
    return float(grid[np.argmin([nll(logits, y, t) for t in grid])])


def ece_score(p, y, bins=15):
    conf, pred = p.max(1), p.argmax(1)
    edges = np.linspace(0, 1, bins + 1); e = 0.0
    for lo, hi in zip(edges[:-1], edges[1:]):
        m = (conf > lo) & (conf <= hi)
        if m.any():
            e += m.mean() * abs((pred[m] == y[m]).mean() - conf[m].mean())
    return float(e)


def accept_mask(p, tau, delta):
    s = np.sort(p, 1)
    return (s[:, -1] >= tau) & ((s[:, -1] - s[:, -2]) >= delta)


def choose_thresholds(p, y, target_acc=0.90, init=(0.70, 0.15)):
    """Pilih TAU/DELTA dari data validasi (Proposal 5.6): cakupan (persentase diterima) terbesar
    dengan syarat akurasi data diterima >= target_acc (90%). Bila seri, pilih yang paling dekat
    dengan nilai awal proposal (TAU 0,70; DELTA 0,15)."""
    pred = p.argmax(1); curve = []
    for tau in np.round(np.arange(0.50, 0.96, 0.05), 2):
        for delta in np.round(np.arange(0.05, 0.41, 0.05), 2):
            m = accept_mask(p, tau, delta)
            cov = float(m.mean()); acc = float((pred[m] == y[m]).mean()) if m.any() else 0.0
            curve.append({"tau": float(tau), "delta": float(delta), "coverage": cov, "accepted_acc": acc})
    ok = [c for c in curve if c["accepted_acc"] >= target_acc]
    if not ok:
        return init[0], init[1], curve
    best = max(ok, key=lambda c: (round(c["coverage"], 6), -abs(c["tau"] - init[0]) - abs(c["delta"] - init[1])))
    return best["tau"], best["delta"], curve


def decision_stats(p, y, tau, delta):
    pred = p.argmax(1); m = accept_mask(p, tau, delta)
    return {
        "overall_accuracy": float((pred == y).mean()),
        "accepted_fraction": float(m.mean()),
        "accepted_accuracy": float((pred[m] == y[m]).mean()) if m.any() else None,
        "uncertain_fraction": float(1 - m.mean()),
        "uncertain_accuracy": float((pred[~m] == y[~m]).mean()) if (~m).any() else None,
    }


def hsv_svm_baseline(xtr, ytr, xte, yte):
    """Pembanding klasik (Tabel 5): histogram HSV + SVM."""
    import cv2
    from sklearn.svm import SVC
    from sklearn.preprocessing import StandardScaler
    from sklearn.pipeline import make_pipeline
    from sklearn.metrics import accuracy_score, f1_score

    def feats(X):
        out = []
        for im in X:
            hsv = cv2.cvtColor(im, cv2.COLOR_RGB2HSV)
            h = cv2.calcHist([hsv], [0, 1, 2], None, [16, 4, 4], [0, 180, 0, 256, 0, 256]).ravel()
            out.append(h / (h.sum() + 1e-9))
        return np.array(out)

    clf = make_pipeline(StandardScaler(), SVC(C=10, gamma="scale"))
    clf.fit(feats(xtr), ytr)
    pr = clf.predict(feats(xte))
    return {"method": "Histogram HSV (16x4x4) + SVM RBF",
            "accuracy": float(accuracy_score(yte, pr)), "macro_f1": float(f1_score(yte, pr, average="macro"))}


def save_plots(metrics, p_raw, p_cal, y, out):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plt.rcParams.update({"font.size": 10, "axes.spines.top": False, "axes.spines.right": False})
    green, amber = "#2f7d4f", "#e0a526"

    # Kurva pelatihan
    h = metrics["history"]
    if h:
        ep = np.arange(1, len(h) + 1)
        fig, ax = plt.subplots(1, 2, figsize=(10, 3.6))
        ax[0].plot(ep, [r.get("loss") for r in h], color=green, label="latih")
        ax[0].plot(ep, [r.get("val_loss") for r in h], color=amber, label="validasi")
        ax[0].set_title("Loss"); ax[0].set_xlabel("Epoch"); ax[0].legend(frameon=False)
        ax[1].plot(ep, [r.get("accuracy") for r in h], color=green, label="akurasi latih")
        ax[1].plot(ep, [r.get("val_accuracy") for r in h], color=amber, label="akurasi validasi")
        ax[1].plot(ep, [r.get("val_macro_f1") for r in h], color="#1f4e79", ls="--", label="macro-F1 validasi")
        ax[1].set_title("Akurasi & Macro-F1"); ax[1].set_xlabel("Epoch"); ax[1].legend(frameon=False)
        if metrics.get("stage1_epochs"):
            for a in ax:
                a.axvline(metrics["stage1_epochs"] + .5, color="#999", ls=":", lw=1)
        fig.tight_layout(); fig.savefig(out / "kurva_pelatihan.png", dpi=150); plt.close(fig)

    # Matriks kebingungan
    cm = np.array(metrics["confusion_matrix"])
    fig, ax = plt.subplots(figsize=(5.6, 4.8))
    ax.imshow(cm, cmap="Greens")
    ax.set_xticks(range(5), CLASS_NAMES, rotation=30, ha="right"); ax.set_yticks(range(5), CLASS_NAMES)
    for i in range(5):
        for j in range(5):
            ax.text(j, i, cm[i, j], ha="center", va="center", color="white" if cm[i, j] > cm.max() / 2 else "#222")
    ax.set_xlabel("Prediksi"); ax.set_ylabel("Sebenarnya"); ax.set_title("Matriks Kebingungan (Data Uji)")
    fig.tight_layout(); fig.savefig(out / "matriks_kebingungan.png", dpi=150); plt.close(fig)

    # Diagram reliabilitas
    fig, ax = plt.subplots(figsize=(5, 4.4))
    for p, lab, c in ((p_raw, f"Sebelum (ECE {metrics['ece_before']:.3f})", amber),
                      (p_cal, f"Sesudah T={metrics['temperature']:.2f} (ECE {metrics['ece_after']:.3f})", green)):
        conf, pred = p.max(1), p.argmax(1); edges = np.linspace(0, 1, 11); xs, ys = [], []
        for lo, hi in zip(edges[:-1], edges[1:]):
            m = (conf > lo) & (conf <= hi)
            if m.sum() >= 3:
                xs.append(conf[m].mean()); ys.append((pred[m] == y[m]).mean())
        ax.plot(xs, ys, "o-", color=c, label=lab)
    ax.plot([0, 1], [0, 1], ":", color="#888"); ax.set_xlabel("Keyakinan"); ax.set_ylabel("Akurasi")
    ax.set_title("Diagram Reliabilitas"); ax.legend(frameon=False, fontsize=8)
    fig.tight_layout(); fig.savefig(out / "diagram_reliabilitas.png", dpi=150); plt.close(fig)

    # Kurva cakupan vs akurasi untuk DELTA terpilih
    cur = [c for c in metrics["threshold_curve"] if abs(c["delta"] - metrics["delta"]) < 1e-6]
    fig, ax = plt.subplots(figsize=(5, 4))
    ax.plot([c["coverage"] for c in cur], [c["accepted_acc"] for c in cur], "o-", color=green)
    for c in cur:
        ax.annotate(f"{c['tau']:.2f}", (c["coverage"], c["accepted_acc"]), fontsize=7, xytext=(3, 3), textcoords="offset points")
    ax.set_xlabel("Persentase diterima (validasi)"); ax.set_ylabel("Akurasi data diterima")
    ax.set_title(f"Pemilihan TAU (DELTA = {metrics['delta']:.2f})")
    fig.tight_layout(); fig.savefig(out / "kurva_ambang.png", dpi=150); plt.close(fig)
