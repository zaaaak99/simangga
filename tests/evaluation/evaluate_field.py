"""Uji foto baru di luar dataset (Proposal 5.5 "Uji foto baru", 6.4 "Uji model ... foto baru").

Letakkan foto di data/field_test/<folder>/:
  1_SangatMentah ... 5_SangatMatang  foto satu buah utuh dengan label yang diketahui
  harus_ditolak                      foto yang seharusnya ditolak (banyak buah, buah terbelah, bukan mangga)
  tanpa_label                        foto apa saja, hanya dicatat hasilnya

Setiap foto dilewatkan ke jalur agen yang sama dengan aplikasi (validator -> segmentasi & RB-05 ->
model -> deteksi di luar distribusi -> decision engine untuk 1 foto).

    python tests/evaluation/evaluate_field.py
"""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from services import config  # noqa: E402
from services.agent.decision import decide  # noqa: E402
from services.vision.model import CLASS_NAMES, ModelRegistry, load_classifier  # noqa: E402
from services.vision.segment import get_segmenter  # noqa: E402
from services.vision.validator import validate  # noqa: E402

FOLDERS = ["1_SangatMentah", "2_Mentah", "3_Mengkal", "4_Matang", "5_SangatMatang"]


def analyze(clf, seg, raw):
    v = validate(raw)
    if not v.ok:
        return "DITOLAK", " ".join(v.reasons), None
    s = seg.segment(v.image)
    if s.bbox is None or s.area_frac < 0.03:
        return "DITOLAK", "buah tidak terdeteksi", None
    if not s.single_whole_fruit():
        return "DITOLAK", f"bukan satu buah utuh (elips {s.ellipse_iou:.2f}, soliditas {s.solidity:.2f})", None
    r = clf.predict(v.image, s)
    d = decide([r["probs"]], (getattr(clf, "tau_per_class", None) or clf.tau), clf.delta, 1, [r["ood"]])
    note = f"{CLASS_NAMES[d.top_class]} {d.p1:.0%}" + (" [beda dari data latih]" if r["ood"] else "")
    return ("DITERIMA" if d.status == "DITERIMA" else "RAGU"), note, d.top_class


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--version", default=None, help="default: versi dengan macro-F1 tertinggi")
    ap.add_argument("--dir", default=str(ROOT / "data" / "field_test"))
    a = ap.parse_args()
    v = a.version or max(ModelRegistry().available(), key=lambda x: x["metrics"].get("test_macro_f1") or 0)["version"]
    clf, seg = load_classifier(config.MODELS_DIR / v), get_segmenter()
    print(f"Model {v}\n")
    tot = {"benar": 0, "label": 0, "tolak_ok": 0, "tolak_n": 0}
    for folder in sorted(Path(a.dir).iterdir()):
        if not folder.is_dir():
            continue
        files = sorted(f for f in folder.iterdir() if f.suffix.lower() in {".jpg", ".jpeg", ".png"})
        if not files:
            continue
        print(f"[{folder.name}]")
        for f in files:
            status, note, top = analyze(clf, seg, f.read_bytes())
            mark = ""
            if folder.name in FOLDERS:
                y = FOLDERS.index(folder.name); tot["label"] += 1
                ok = status == "DITERIMA" and top == y
                tot["benar"] += ok
                mark = "✓" if ok else ("~" if status != "DITERIMA" else "✗")
            elif folder.name == "harus_ditolak":
                tot["tolak_n"] += 1; ok = status != "DITERIMA"; tot["tolak_ok"] += ok
                mark = "✓" if ok else "✗"
            print(f"  {mark:1} {f.name:<34} {status:<9} {note}")
        print()
    if tot["label"]:
        print(f"Foto berlabel diterima & benar: {tot['benar']}/{tot['label']}")
    if tot["tolak_n"]:
        print(f"Foto yang seharusnya tidak diberi hasil pasti: {tot['tolak_ok']}/{tot['tolak_n']} ditangani benar")


if __name__ == "__main__":
    main()
