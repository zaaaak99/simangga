"""Uji kinerja (Proposal 6.4 & NFR-04): 100 citra berurutan lewat API, ukur latensi P50/P95."""
import os, sys, tempfile, time, csv
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
tmp = tempfile.mkdtemp()
os.environ.setdefault("SIMANGGA_STORAGE_DIR", tmp)
os.environ.setdefault("SIMANGGA_DB", os.path.join(tmp, "perf.db"))

from fastapi.testclient import TestClient  # noqa: E402
from apps.api.main import app  # noqa: E402


def main(n=100):
    c = TestClient(app)
    tok = c.post("/api/v1/auth/login", json={"username": "admin", "password": os.getenv("SIMANGGA_ADMIN_PASS", "admin123")}).json()["token"]
    h = {"Authorization": "Bearer " + tok}
    rows = [r for r in csv.DictReader(open(ROOT / "data/processed/split.csv")) if r["split"] == "test"][:n]
    lat = []
    for r in rows:
        raw = (ROOT / "data/raw" / r["path"]).read_bytes()
        t0 = time.perf_counter()
        resp = c.post("/api/v1/scan", files={"image": ("m.jpg", raw, "image/jpeg")}, headers=h)
        lat.append((time.perf_counter() - t0) * 1000)
        assert resp.status_code == 200
    lat = np.array(lat)
    print(f"{n} permintaan /api/v1/scan berurutan (validasi + segmentasi + klasifikasi + simpan):")
    print(f"  P50 {np.percentile(lat, 50):.0f} ms   P95 {np.percentile(lat, 95):.0f} ms   maks {lat.max():.0f} ms")
    print(f"  Target NFR-04: inferensi < 1000 ms, respons API P95 < 2000 ms -> {'LULUS' if np.percentile(lat, 95) < 2000 else 'GAGAL'}")


if __name__ == "__main__":
    main()
