"""Uji prediksi per kelas lewat jalur aplikasi (validator → praproses → ONNX → decision engine).

Memakai citra data UJI (split.csv) yang tidak pernah dilihat saat pelatihan, dan
mensimulasikan perilaku agen: foto pertama, lalu foto tambahan dari citra lain
kelas yang sama bila agen meminta foto ulang (maks. 3 foto).

    python tests/evaluation/evaluate_per_class.py --version v1.0
"""
import argparse
import csv
import json
import random
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402

from services import config  # noqa: E402
from services.agent.decision import decide  # noqa: E402
from services.vision.model import CLASS_NAMES, load_classifier  # noqa: E402
from services.vision.segment import get_segmenter  # noqa: E402
from services.vision.validator import validate  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--version", default="v1.0")
    ap.add_argument("--data", default=str(ROOT / "data" / "raw"))
    ap.add_argument("--split", default=str(ROOT / "data" / "processed" / "split.csv"))
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    clf = load_classifier(config.MODELS_DIR / a.version)
    rows = [r for r in csv.DictReader(open(a.split)) if r["split"] == "test"]
    by_cls = defaultdict(list)
    for r in rows:
        by_cls[int(r["label"])].append(r["path"])
    rng = random.Random(7)

    single = defaultdict(lambda: {"n": 0, "benar": 0, "invalid": 0})
    agent = defaultdict(lambda: {"n": 0, "diterima": 0, "diterima_benar": 0, "ragu": 0, "ragu_memuat_benar": 0,
                                 "foto": 0, "diterima_foto1": 0})
    cm = np.zeros((5, 5), int)
    lat = []
    cache = {}

    seg = get_segmenter()

    def probs(path):
        """Jalur aplikasi: validator -> segmentasi & RB-05 -> model -> OOD. None bila foto ditolak."""
        if path not in cache:
            v = validate((Path(a.data) / path).read_bytes())
            s = seg.segment(v.image) if v.ok else None
            if not v.ok or s.bbox is None or s.area_frac < 0.03 or not s.single_whole_fruit():
                cache[path] = None
            else:
                r = clf.predict(v.image, s)
                lat.append(r["ms"])
                cache[path] = (r["probs"], r["ood"])
        return cache[path]

    for y, paths in sorted(by_cls.items()):
        for path in paths:
            res = probs(path)
            s = single[y]; s["n"] += 1
            if res is None:
                s["invalid"] += 1; continue
            p, o = res
            pred = int(np.argmax(p)); cm[y, pred] += 1
            s["benar"] += pred == y
            # simulasi agen: foto tambahan diambil dari citra lain kelas yang sama
            plist, oods = [p], [o]
            others = [q for q in paths if q != path]
            d = decide(plist, (getattr(clf, "tau_per_class", None) or clf.tau), clf.delta, config.MAX_PHOTOS, oods)
            while d.status == "PERLU_FOTO_ULANG":
                q = probs(rng.choice(others))
                if q is None:
                    continue
                plist.append(q[0]); oods.append(q[1])
                d = decide(plist, (getattr(clf, "tau_per_class", None) or clf.tau), clf.delta, config.MAX_PHOTOS, oods)
            g = agent[y]; g["n"] += 1; g["foto"] += d.n_photos
            if d.status == "DITERIMA":
                g["diterima"] += 1; g["diterima_benar"] += d.final_class == y
                g["diterima_foto1"] += d.n_photos == 1
            else:
                g["ragu"] += 1; g["ragu_memuat_benar"] += y in (d.top_class, d.second_class)

    print(f"Model {clf.version}  TAU={clf.tau:.2f} DELTA={clf.delta:.2f} T={clf.T:.2f}  citra uji={len(rows)}\n")
    hdr = f"{'Kelas':<15}{'n':>4}{'Akurasi 1 foto':>16}{'Diterima':>10}{'Akurasi diterima':>18}{'Ragu':>6}{'Rata2 foto':>12}"
    print(hdr); print("-" * len(hdr))
    report = []
    for y in range(5):
        s, g = single[y], agent[y]
        acc = s["benar"] / max(1, s["n"] - s["invalid"])
        acc_acc = g["diterima_benar"] / max(1, g["diterima"])
        print(f"{CLASS_NAMES[y]:<15}{s['n']:>4}{acc:>16.1%}{g['diterima'] / g['n']:>10.1%}{acc_acc:>18.1%}{g['ragu']:>6}{g['foto'] / g['n']:>12.2f}")
        report.append({"kelas": CLASS_NAMES[y], "n": s["n"], "ditolak_validator": s["invalid"], "akurasi_1_foto": acc,
                       "persen_diterima": g["diterima"] / g["n"], "akurasi_diterima": acc_acc,
                       "diterima_pada_foto_1": g["diterima_foto1"], "ragu": g["ragu"],
                       "ragu_memuat_kelas_benar": g["ragu_memuat_benar"], "rata_rata_foto": g["foto"] / g["n"]})
    tot_acc = np.trace(cm) / cm.sum()
    acc_all = sum(agent[y]["diterima_benar"] for y in range(5)) / max(1, sum(agent[y]["diterima"] for y in range(5)))
    print(f"\nAkurasi 1 foto keseluruhan : {tot_acc:.1%}")
    print(f"Akurasi hasil DITERIMA agen: {acc_all:.1%}  ({sum(agent[y]['diterima'] for y in range(5))}/{len(rows)} diterima)")
    print(f"Latensi inferensi          : P50 {np.percentile(lat, 50):.1f} ms, P95 {np.percentile(lat, 95):.1f} ms")
    print("\nMatriks kebingungan 1 foto (baris = sebenarnya):")
    for y in range(5):
        print(f"  {CLASS_NAMES[y]:<15}" + "".join(f"{v:>6}" for v in cm[y]))
    if a.out:
        json.dump({"per_kelas": report, "akurasi_1_foto": float(tot_acc), "akurasi_diterima": acc_all,
                   "confusion_matrix": cm.tolist(), "latency_p50": float(np.percentile(lat, 50)),
                   "latency_p95": float(np.percentile(lat, 95))}, open(a.out, "w"), indent=2)
    # Gagal jika ada kelas yang tidak pernah terprediksi benar
    assert all(single[y]["benar"] > 0 for y in range(5)), "Ada kelas yang tidak pernah terprediksi benar"


if __name__ == "__main__":
    main()
