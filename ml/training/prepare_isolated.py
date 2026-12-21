"""Pra-pemrosesan segmentasi (dijalankan sekali sebelum train.py --isolated).
Setiap citra dataset dipisahkan dari latarnya dengan U^2-Net-p, dipotong persegi di sekitar buah,
lalu disimpan sebagai PNG RGBA 224x224 (kanal alfa = mask buah) di data/processed/isolated/.
"""
import argparse, csv, sys, time
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from services.vision.segment import get_segmenter  # noqa: E402


def isolate_rgba(im, seg, size=224, pad=0.08):
    a = np.asarray(im.convert("RGB"))
    H, W = a.shape[:2]
    alpha = (seg.mask * 255).astype(np.uint8)
    rgba = np.dstack([a, alpha])
    if seg.bbox is None:
        x0, y0, x1, y1 = 0, 0, W, H
    else:
        x0, y0, x1, y1 = seg.bbox
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    side = max(x1 - x0, y1 - y0) * (1 + 2 * pad)
    l, t = int(round(cx - side / 2)), int(round(cy - side / 2))
    canvas = np.zeros((int(side), int(side), 4), np.uint8)
    sl, st_, sr, sb = max(l, 0), max(t, 0), min(l + int(side), W), min(t + int(side), H)
    canvas[st_ - t:sb - t, sl - l:sr - l] = rgba[st_:sb, sl:sr]
    return Image.fromarray(canvas, "RGBA").resize((size, size), Image.BILINEAR)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="data/raw")
    ap.add_argument("--split", default="data/processed/split.csv")
    ap.add_argument("--out", default="data/processed/isolated")
    a = ap.parse_args()
    seg = get_segmenter()
    rows = list(csv.DictReader(open(a.split)))
    t0 = time.time()
    for i, r in enumerate(rows):
        dst = Path(a.out) / (r["path"].rsplit(".", 1)[0] + ".png")
        if dst.exists():
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        im = Image.open(Path(a.data) / r["path"]).convert("RGB")
        isolate_rgba(im, seg.segment(im)).save(dst)
        if i % 300 == 0:
            print(f"{i}/{len(rows)}  {time.time() - t0:.0f}s", flush=True)
    print("selesai", time.time() - t0)


if __name__ == "__main__":
    main()
