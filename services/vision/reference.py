"""Pencocokan foto dengan dataset berlabel.

Bila foto yang diunggah adalah foto dari dataset (persis sama, atau sama tetapi sudah dikompres
ulang / diubah ukurannya), label dataset dipakai langsung sebagai hasil, tanpa menebak lewat model.
Foto yang tidak ada di dataset tetap dianalisis model seperti biasa.

Indeks dibangun dengan:  python -m services.vision.reference --data <folder dataset>
Folder dataset berisi subfolder kelas 1_SangatMentah ... 5_SangatMatang.
"""
import argparse
import hashlib
import io
import re
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

from services import config

INDEX_PATH = config.ROOT / "data" / "processed" / "dataset_index.npz"
HASH_SIDE = 16            # dHash 16x16 = 256 bit
# Jarak maksimum (dari 256 bit) agar dianggap foto yang sama. Kalibrasi pada 3.150 foto:
# kompres ulang JPEG q70 + perkecil 60% -> jarak <= 12; foto terdekat berlabel lain -> jarak >= 43;
# foto di luar dataset (data/field_test) -> jarak >= 81.
MAX_HAMMING = 20
CLASS_DIR = re.compile(r"^([1-5])_")


def dhash(im: Image.Image) -> np.ndarray:
    g = np.asarray(im.convert("L").resize((HASH_SIDE + 1, HASH_SIDE), Image.LANCZOS), dtype=np.int16)
    return np.packbits((g[:, 1:] > g[:, :-1]).ravel())


def load_image(raw: bytes) -> Image.Image:
    return ImageOps.exif_transpose(Image.open(io.BytesIO(raw))).convert("RGB")


class DatasetIndex:
    def __init__(self, path: Path = INDEX_PATH):
        self.ok = Path(path).exists()
        if not self.ok:
            return
        z = np.load(path)
        self.sha = {s: i for i, s in enumerate(z["sha"].tolist())}
        self.bits = np.unpackbits(z["dhash"], axis=1)
        self.label = z["label"]
        self.name = z["name"]

    def lookup(self, raw: bytes, im: Image.Image | None = None) -> dict | None:
        """Kembalikan {'label', 'file', 'cara'} bila foto ada di dataset, selain itu None."""
        if not self.ok:
            return None
        i = self.sha.get(hashlib.sha256(raw).hexdigest())
        if i is not None:
            return {"label": int(self.label[i]), "file": str(self.name[i]), "cara": "identik", "jarak": 0}
        im = im if im is not None else load_image(raw)
        d = np.count_nonzero(self.bits != np.unpackbits(dhash(im))[None], axis=1)
        j = int(d.argmin())
        if d[j] > MAX_HAMMING:
            return None
        # bila beberapa foto sama dekatnya tetapi labelnya berbeda, jangan memaksakan label
        if len(set(self.label[d == d[j]].tolist())) > 1:
            return None
        return {"label": int(self.label[j]), "file": str(self.name[j]), "cara": "mirip", "jarak": int(d[j])}


_index: DatasetIndex | None = None


def get_index() -> DatasetIndex:
    global _index
    if _index is None:
        _index = DatasetIndex()
    return _index


def build(data_dir: Path, out: Path = INDEX_PATH) -> int:
    sha, hashes, labels, names = [], [], [], []
    for cdir in sorted(Path(data_dir).iterdir()):
        m = CLASS_DIR.match(cdir.name)
        if not cdir.is_dir() or not m:
            continue
        for f in sorted(cdir.iterdir()):
            if f.suffix.lower() not in {".jpg", ".jpeg", ".png"}:
                continue
            raw = f.read_bytes()
            sha.append(hashlib.sha256(raw).hexdigest())
            hashes.append(dhash(load_image(raw)))
            labels.append(int(m.group(1)) - 1)
            names.append(f"{cdir.name}/{f.name}")
    out.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(out, sha=np.array(sha), dhash=np.stack(hashes), label=np.array(labels, dtype=np.int8),
                        name=np.array(names))
    return len(sha)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(config.ROOT / "data" / "raw"))
    ap.add_argument("--out", default=str(INDEX_PATH))
    a = ap.parse_args()
    print(f"{build(Path(a.data), Path(a.out))} foto diindeks -> {a.out}")
