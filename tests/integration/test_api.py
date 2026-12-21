"""Integration test API + database + model (Proposal 6.4), termasuk security test.
Memakai model di ml/models; dilewati jika belum ada model."""
import os
import random
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
tmp = tempfile.mkdtemp()
os.environ["SIMANGGA_STORAGE_DIR"] = tmp
os.environ["SIMANGGA_DB"] = os.path.join(tmp, "test.db")

models_dir = Path(os.environ.get("SIMANGGA_MODELS_DIR", ROOT / "ml" / "models"))
if not any((d / "metrics.json").exists() for d in models_dir.glob("*")):
    pytest.skip("Belum ada model terlatih di ml/models", allow_module_level=True)

from fastapi.testclient import TestClient  # noqa: E402
from apps.api.main import app  # noqa: E402
from services import config  # noqa: E402

c = TestClient(app)
DATA = ROOT / "data" / "raw"
FIELD = ROOT / "data" / "field_test" / "harus_ditolak"
need_data = pytest.mark.skipif(not any(DATA.glob("*/*.jpg")), reason="dataset tidak tersedia")


def sample(cls_folder, k=0):
    files = sorted((DATA / cls_folder).glob("*.jpg"))
    random.Random(k).shuffle(files)
    return files[0].read_bytes()


def login(u="tester", p="rahasia123"):
    r = c.post("/api/v1/auth/register", json={"username": u, "nama": "Penguji", "password": p})
    if r.status_code == 409:
        r = c.post("/api/v1/auth/login", json={"username": u, "password": p})
    assert r.status_code == 200, r.text
    return {"Authorization": "Bearer " + r.json()["token"]}


def admin():
    return {"Authorization": "Bearer " + c.post("/api/v1/auth/login", json={"username": "admin", "password": "admin123"}).json()["token"]}


def scan(h, raw, **data):
    return c.post("/api/v1/scan", files={"image": ("m.jpg", raw, "image/jpeg")}, data=data, headers=h)


def test_health():
    assert c.get("/api/v1/health").json()["status"] == "ok"


def test_butuh_login():
    assert c.get("/api/v1/history").status_code == 401


@need_data
def test_alur_pindai_lengkap():
    h = login()
    lot = c.post("/api/v1/lots", json={"nama": "Lot uji"}, headers=h).json()
    r = scan(h, sample("5_SangatMatang"), lot_id=lot["lot_id"])
    assert r.status_code == 200, r.text
    s = r.json()
    assert len(s["probs"]) == 5 and abs(sum(s["probs"]) - 1) < 1e-3
    n, k = 1, 1
    while not s["selesai"]:
        s = c.post(f"/api/v1/scan/{s['scan_id']}/photo", files={"image": ("m.jpg", sample("5_SangatMatang", k), "image/jpeg")}, headers=h).json()
        k += 1
        n = s["jumlah_foto"]
        assert n <= 3
    f0 = s["foto"][0]
    for kind in ("", "/cam", "/input"):
        assert c.get(f"/api/v1/images/{f0['image_id']}{kind}", headers=h).status_code == 200
    fb = c.post(f"/api/v1/scan/{s['scan_id']}/correction", json={"jenis": "koreksi", "kelas_benar": 4, "rating": 5}, headers=h)
    assert fb.status_code == 200 and fb.json()["feedback"]["status_tinjauan"] == "menunggu"
    assert c.get(f"/api/v1/lots/{lot['lot_id']}/report?format=pdf", headers=h).content[:4] == b"%PDF"
    assert b"Lot uji" in c.get(f"/api/v1/lots/{lot['lot_id']}/report?format=csv", headers=h).content


@need_data
def test_hapus_foto_terakhir_menghapus_pemindaian():
    h = login()
    s = scan(h, sample("1_SangatMentah", 3)).json()
    sid, img = s["scan_id"], s["foto"][-1]["image_id"]
    r = c.delete(f"/api/v1/scan/{sid}/photo/{img}", headers=h)
    assert r.status_code == 200
    v = r.json()
    assert v["scan_dihapus"] and v["jumlah_foto"] == 0
    assert c.get(f"/api/v1/images/{img}", headers=h).status_code == 404
    assert c.get(f"/api/v1/scan/{sid}", headers=h).status_code == 404
    assert all(x["scan_id"] != sid for x in c.get("/api/v1/history", headers=h).json()["items"])


@pytest.mark.skipif(not FIELD.exists(), reason="foto uji web tidak tersedia")
def test_rb05_foto_banyak_buah_ditolak():
    h = login()
    for f in sorted(FIELD.glob("*.jpg")):
        v = scan(h, f.read_bytes()).json()
        assert v["agent"]["aksi"] == "TOLAK_FOTO", f.name
        assert v["jumlah_foto"] == 0


def test_tolak_berkas_bukan_citra():
    h = login()
    r = scan(h, b"%PDF-1.4 bukan gambar")
    assert r.status_code == 200 and r.json()["agent"]["aksi"] == "TOLAK_FOTO" and r.json()["jumlah_foto"] == 0


# ---------------------------------------------------------------- security test (Proposal 6.4)
def test_hanya_admin():
    h = login()
    for m, url in [("get", "/api/v1/audit"), ("get", "/api/v1/admin/corrections"), ("post", "/api/v1/models/retrain"),
                   ("get", "/api/v1/admin/sus"), ("post", "/api/v1/models/v1.1/activate")]:
        assert getattr(c, m)(url, headers=h).status_code == 403, url


def test_tidak_bisa_akses_pemindaian_orang_lain():
    h1, h2 = login("pemilik", "rahasia123"), login("penyusup", "rahasia123")
    if not any(DATA.glob("*/*.jpg")):
        pytest.skip("dataset tidak tersedia")
    s = scan(h1, sample("2_Mentah")).json()
    assert c.get(f"/api/v1/scan/{s['scan_id']}", headers=h2).status_code == 404
    assert c.get(f"/api/v1/images/{s['foto'][0]['image_id']}", headers=h2).status_code == 404
    assert c.delete(f"/api/v1/scan/{s['scan_id']}", headers=h2).status_code == 404


def test_path_traversal_ditolak():
    h = login()
    assert c.get("/api/v1/models/v1.1/plots/..%2F..%2F..%2Fservices%2Fconfig.py", headers=h).status_code == 404
    assert c.get("/api/v1/models/../plots/x.png", headers=h).status_code in (404, 405)


def test_unggahan_terlalu_besar_ditolak():
    h = login()
    r = scan(h, b"\xff\xd8" + b"0" * (9 * 1024 * 1024))
    assert r.status_code == 200 and r.json()["agent"]["aksi"] == "TOLAK_FOTO"


def test_ganti_kata_sandi():
    h = login("gantisandi", "lama1234")
    assert c.post("/api/v1/auth/password", json={"lama": "salah", "baru": "baru1234"}, headers=h).status_code == 400
    assert c.post("/api/v1/auth/password", json={"lama": "lama1234", "baru": "baru1234"}, headers=h).status_code == 200
    assert c.post("/api/v1/auth/login", json={"username": "gantisandi", "password": "baru1234"}).status_code == 200


def test_sus():
    h = login()
    # SUS versi 2 (semua pernyataan positif): setiap item (skor-1), jumlah x 2,5 -> (3+1)*5*2,5 = 50
    assert c.post("/api/v1/sus", json={"jawaban": [4, 2, 4, 2, 4, 2, 4, 2, 4, 2]}, headers=h).json()["skor"] == 50
    d = c.get("/api/v1/admin/sus", headers=admin()).json()
    assert d["n"] >= 1 and d["rata_rata"] is not None


@need_data
def test_tinjau_koreksi_dan_latih_ulang():
    import time
    ha = admin()
    items = c.get("/api/v1/admin/corrections", headers=ha).json()["items"]
    assert items
    for it in items:
        assert c.post(f"/api/v1/admin/corrections/{it['correction_id']}/review", json={"keputusan": "disetujui"}, headers=ha).status_code == 200
    z = c.get("/api/v1/admin/corrections/export", headers=ha)
    assert z.status_code == 200 and z.content[:2] == b"PK"
    r = c.post("/api/v1/models/retrain", headers=ha)
    if r.status_code == 400 and "embeddings" in r.text:
        pytest.skip("model aktif belum mendukung latih ulang cepat")
    job = r.json()["job_id"]
    for _ in range(120):
        j = c.get(f"/api/v1/jobs/{job}", headers=ha).json()
        if j["status"] != "berjalan":
            break
        time.sleep(0.5)
    assert j["status"] == "selesai", j
    new_v = j["hasil"]["versi"]
    try:
        assert any(m["versi"] == new_v for m in c.get("/api/v1/models", headers=ha).json()["models"])
    finally:
        import shutil
        shutil.rmtree(models_dir / new_v, ignore_errors=True)


def test_registrasi_admin_butuh_kode():
    akun = {"username": "admin_kedua", "nama": "Admin Kedua", "password": "rahasia123"}
    r = c.post("/api/v1/auth/register-admin", json={**akun, "kode": "kode-salah"})
    assert r.status_code == 403
    r = c.post("/api/v1/auth/register-admin", json={**akun, "kode": config.ADMIN_REG_CODE})
    assert r.status_code == 200 and r.json()["user"]["peran"] == "admin"
    h = {"Authorization": "Bearer " + r.json()["token"]}
    assert c.get("/api/v1/admin/overview", headers=h).status_code == 200
    # pendaftaran biasa tetap menghasilkan pengguna, bukan admin
    assert c.get("/api/v1/admin/overview", headers=login("pengguna_biasa")).status_code == 403


def test_admin_hapus_sus_dan_log_audit():
    adm = c.post("/api/v1/auth/login", json={"username": config.DEFAULT_ADMIN_USER, "password": config.DEFAULT_ADMIN_PASS}).json()["token"]
    ha = {"Authorization": "Bearer " + adm}
    hu = login("responden_sus")
    c.post("/api/v1/sus", json={"jawaban": [5] * 10, "komentar": "uji"}, headers=hu)
    sid = c.get("/api/v1/admin/sus", headers=ha).json()["respon"][0]["sus_id"]
    assert c.delete(f"/api/v1/admin/sus/{sid}", headers=hu).status_code == 403
    assert c.delete(f"/api/v1/admin/sus/{sid}", headers=ha).status_code == 200
    assert c.delete(f"/api/v1/admin/sus/{sid}", headers=ha).status_code == 404
    assert c.delete("/api/v1/admin/sus", headers=ha).status_code == 200
    assert c.get("/api/v1/admin/sus", headers=ha).json()["n"] == 0
    ev = c.get("/api/v1/audit", headers=ha).json()[0]["event_id"]
    assert c.delete(f"/api/v1/audit/{ev}", headers=hu).status_code == 403
    assert c.delete(f"/api/v1/audit/{ev}", headers=ha).status_code == 200
    assert c.delete("/api/v1/audit", headers=ha).status_code == 200
    sisa = c.get("/api/v1/audit", headers=ha).json()
    assert [r["jenis_event"] for r in sisa] == ["log_audit_dikosongkan"]
