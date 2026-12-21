"""Tahap 1 pipeline (Proposal 5.4 langkah 1-3).
Memeriksa dataset, menentukan ID citra sumber dari nama berkas Roboflow,
lalu membagi 70/15/15 berstrata per kelas tanpa kebocoran varian augmentasi."""
import argparse, csv, random, re
from collections import defaultdict
from pathlib import Path
from PIL import Image

CLASSES = ["1_SangatMentah", "2_Mentah", "3_Mengkal", "4_Matang", "5_SangatMatang"]

def source_id(name: str) -> str:
    # "Matang-73-_jpg.rf.5f50....jpg" -> "Matang-73"
    base = name.split(".rf.")[0]
    base = re.sub(r"_(jpg|jpeg|png)$", "", base, flags=re.I)
    return base.rstrip("-_ ")

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="data/raw")
    ap.add_argument("--out", default="data/processed/split.csv")
    ap.add_argument("--seed", type=int, default=42)
    a = ap.parse_args()
    rng = random.Random(a.seed)
    rows, bad = [], []
    for ci, cls in enumerate(CLASSES):
        groups = defaultdict(list)
        for p in sorted((Path(a.data) / cls).glob("*")):
            if p.suffix.lower() not in {".jpg", ".jpeg", ".png"}:
                continue
            try:
                with Image.open(p) as im:
                    im.verify()
            except Exception:
                bad.append(str(p)); continue
            groups[source_id(p.name)].append(p)
        ids = sorted(groups); rng.shuffle(ids)
        n = len(ids); n_tr = round(n * .70); n_va = round(n * .15)
        for i, sid in enumerate(ids):
            split = "train" if i < n_tr else "val" if i < n_tr + n_va else "test"
            for p in groups[sid]:
                rows.append([str(p.relative_to(a.data)), ci, cls, f"{cls}/{sid}", split])
        print(f"{cls}: {sum(len(v) for v in groups.values())} citra, {n} citra sumber")
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    with open(a.out, "w", newline="") as f:
        w = csv.writer(f); w.writerow(["path", "label", "class", "source_id", "split"]); w.writerows(rows)
    for s in ("train", "val", "test"):
        print(s, sum(r[4] == s for r in rows))
    print("berkas rusak:", len(bad))

if __name__ == "__main__":
    main()
