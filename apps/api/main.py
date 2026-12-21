"""API Layanan SIMANGGA (Proposal 4.2 & 5.9) — FastAPI.

Jalankan:  uvicorn apps.api.main:app --host 0.0.0.0 --port 8000
"""
import hmac
import io
import json
import time
import zipfile
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from services import config
from services.agent.controller import AgentController, ScanClosed
from services.report.report import summarize, to_csv, to_pdf
from services.learning.retrain import start_retrain_job
from services.storage import files
from services.storage.db import Database, hash_password, now, verify_password
from services.vision.model import CLASS_NAMES, ModelNotAvailable, ModelRegistry
from services.vision.segment import get_segmenter

app = FastAPI(title="SIMANGGA API", version="1.0",
              description="Sistem Cerdas Pendeteksi Kematangan Buah Mangga")
db = Database()
db.ensure_admin()
try:
    files.ensure_bucket()
except Exception as e:  # Storage tidak wajib: foto tetap tersimpan di disk lokal
    db.audit("sistem", "storage_gagal", {"pesan": repr(e)[:200]})
registry = ModelRegistry()
agent = AgentController(db, registry)
STARTED = time.time()


def model_rank(m: dict) -> tuple:
    """Urutan pilihan otomatis: utamakan model yang memisahkan buah dari latar (tidak menghafal latar),
    lalu akurasi terburuk pada uji ketahanan latar, lalu macro-F1 data uji."""
    rob = m.get("robustness_background") or {}
    worst = min((v["accuracy"] for v in rob.values()), default=0.0)
    return (m.get("preprocess") == "isolate", round(worst, 2), m.get("test_macro_f1") or 0)


def sync_models():
    """Daftarkan versi model di ml/models ke tabel models dan muat versi aktif."""
    avail = registry.available()
    for a in avail:
        m = a["metrics"]
        with db.tx() as c:
            c.execute("""INSERT INTO models(versi, arsitektur, macro_f1, ece, tanggal_latih, aktif) VALUES (?,?,?,?,?,0)
                         ON CONFLICT(versi) DO UPDATE SET arsitektur=excluded.arsitektur, macro_f1=excluded.macro_f1,
                         ece=excluded.ece, tanggal_latih=excluded.tanggal_latih""",
                      (a["version"], m.get("architecture"), m.get("test_macro_f1"), m.get("ece_after"), m.get("trained_at")))
    names = {a["version"] for a in avail}
    active = db.q1("SELECT versi FROM models WHERE aktif=1")
    # urutan percobaan: versi aktif, lalu versi lain dari macro-F1 tertinggi (cadangan, Proposal 6.6)
    order = sorted(avail, key=lambda a: model_rank(a["metrics"]), reverse=True)
    # Peningkatan dari versi lama: model tanpa pemisahan latar (v1.0/v1.1) terbukti menghafal latar,
    # jadi bila tersedia model yang memisahkan buah dari latar, model itu diaktifkan sekali secara otomatis.
    if active and active["versi"] in names and order and order[0]["metrics"].get("preprocess") == "isolate":
        cur = next(a for a in avail if a["version"] == active["versi"])
        if cur["metrics"].get("preprocess") != "isolate":
            db.audit("sistem", "model_diganti_otomatis", {"dari": active["versi"], "ke": order[0]["version"],
                                                          "alasan": "model lama bergantung pada latar foto"})
            active = None
    candidates = ([active["versi"]] if active and active["versi"] in names else []) + \
                 [a["version"] for a in order if not active or a["version"] != active["versi"]]
    for v in candidates:
        try:
            registry.load(v)
        except Exception as e:
            db.audit("sistem", "model_gagal_dimuat", {"versi": v, "pesan": repr(e)[:200]})
            continue
        if not active or active["versi"] != v:
            with db.tx() as c:
                c.execute("UPDATE models SET aktif = CASE WHEN versi = ? THEN 1 ELSE 0 END", (v,))
            db.audit("sistem", "model_diaktifkan", {"versi": v, "otomatis": True})
        break


sync_models()
try:
    get_segmenter()  # muat model segmentasi sekali di awal
except Exception as e:  # tanpa segmenter, pemindaian akan gagal terkontrol
    db.audit("sistem", "segmenter_gagal_dimuat", {"pesan": repr(e)[:200]})


# ----------------------------------------------------------------------------- auth
def _token(request: Request) -> str | None:
    auth = request.headers.get("authorization", "")
    return auth[7:] if auth.lower().startswith("bearer ") else request.cookies.get("simangga_token")


def current_user(request: Request) -> dict:
    u = db.user_by_token(_token(request))
    if not u:
        raise HTTPException(401, "Silakan masuk terlebih dahulu.")
    return u


def admin_user(u: dict = Depends(current_user)) -> dict:
    if u["peran"] != "admin":
        raise HTTPException(403, "Fitur ini hanya untuk admin.")
    return u


class LoginIn(BaseModel):
    username: str
    password: str


class RegisterIn(BaseModel):
    username: str = Field(min_length=3, max_length=32, pattern=r"^[a-zA-Z0-9_.]+$")
    nama: str = Field(min_length=2, max_length=60)
    password: str = Field(min_length=6, max_length=128)


def _login_response(user_id: int) -> JSONResponse:
    token = db.new_session(user_id)
    u = db.q1("SELECT user_id, username, nama, peran FROM users WHERE user_id=?", (user_id,))
    r = JSONResponse({"user": u, "token": token})
    r.set_cookie("simangga_token", token, httponly=True, samesite="lax", max_age=config.SESSION_DAYS * 86400)
    return r


@app.post("/api/v1/auth/register")
def register(body: RegisterIn):
    if db.q1("SELECT 1 FROM users WHERE username=?", (body.username,)):
        raise HTTPException(409, "Nama pengguna sudah dipakai.")
    uid = db.create_user(body.username, body.nama, body.password)
    db.audit(body.username, "registrasi")
    return _login_response(uid)


class AdminRegisterIn(RegisterIn):
    kode: str = Field(min_length=1, max_length=128)


@app.post("/api/v1/auth/register-admin")
def register_admin(body: AdminRegisterIn):
    if not hmac.compare_digest(body.kode.strip().encode(), config.ADMIN_REG_CODE.strip().encode()):
        db.audit(body.username, "registrasi_admin_gagal")
        raise HTTPException(403, "Kode pendaftaran admin salah.")
    if db.q1("SELECT 1 FROM users WHERE username=?", (body.username,)):
        raise HTTPException(409, "Nama pengguna sudah dipakai.")
    uid = db.create_user(body.username, body.nama, body.password, "admin")
    db.audit(body.username, "registrasi_admin")
    return _login_response(uid)


@app.post("/api/v1/auth/login")
def login(body: LoginIn):
    u = db.q1("SELECT * FROM users WHERE username=?", (body.username,))
    if not u or not verify_password(body.password, u["password_hash"]):
        db.audit(body.username, "login_gagal")
        raise HTTPException(401, "Nama pengguna atau kata sandi salah.")
    db.audit(u["username"], "login")
    return _login_response(u["user_id"])


@app.post("/api/v1/auth/logout")
def logout(request: Request, u: dict = Depends(current_user)):
    db.end_session(_token(request))
    r = JSONResponse({"ok": True})
    r.delete_cookie("simangga_token")
    return r


class PasswordIn(BaseModel):
    lama: str
    baru: str = Field(min_length=6, max_length=128)


@app.post("/api/v1/auth/password")
def change_password(body: PasswordIn, request: Request, u: dict = Depends(current_user)):
    row = db.q1("SELECT password_hash FROM users WHERE user_id=?", (u["user_id"],))
    if not verify_password(body.lama, row["password_hash"]):
        raise HTTPException(400, "Kata sandi lama salah.")
    with db.tx() as c:
        c.execute("UPDATE users SET password_hash=? WHERE user_id=?", (hash_password(body.baru), u["user_id"]))
        c.execute("DELETE FROM sessions WHERE user_id=? AND token != ?", (u["user_id"], _token(request)))
    db.audit(u["username"], "ganti_kata_sandi")
    return {"ok": True}


@app.get("/api/v1/auth/me")
def me(u: dict = Depends(current_user)):
    return u


# ----------------------------------------------------------------------------- scan
def _own_scan(scan_id: int, u: dict) -> dict:
    s = db.q1("SELECT * FROM scans WHERE scan_id=?", (scan_id,))
    if not s or (s["user_id"] != u["user_id"] and u["peran"] != "admin"):
        raise HTTPException(404, "Pemindaian tidak ditemukan.")
    return s


async def _read_upload(f: UploadFile) -> bytes:
    raw = await f.read(int(config.MAX_UPLOAD_MB * 1024 * 1024) + 1)
    if not raw:
        raise HTTPException(400, "Berkas kosong.")
    return raw


def _run_agent(scan_id: int, u: dict, raw: bytes) -> dict:
    try:
        return agent.add_photo(scan_id, u, raw)
    except ModelNotAvailable as e:
        db.audit(u["username"], "error_model", {"pesan": str(e)})
        raise HTTPException(503, str(e))
    except ScanClosed as e:
        raise HTTPException(409, str(e))
    except Exception as e:  # NFR-07: gagal terkontrol
        db.audit(u["username"], "error", {"scan_id": scan_id, "pesan": repr(e)[:300]})
        raise HTTPException(500, "Terjadi gangguan saat menganalisis foto. Silakan coba lagi.")


@app.post("/api/v1/scan")
async def create_scan(image: UploadFile = File(...), lot_id: int | None = Form(None), u: dict = Depends(current_user)):
    if registry.active is None:
        raise HTTPException(503, "Belum ada model aktif. Latih model terlebih dahulu (lihat README).")
    if lot_id is not None and not db.q1("SELECT 1 FROM lots WHERE lot_id=? AND user_id=?", (lot_id, u["user_id"])):
        raise HTTPException(404, "Lot tidak ditemukan.")
    raw = await _read_upload(image)
    scan_id = agent.start_scan(u, lot_id)
    return _run_agent(scan_id, u, raw)


@app.post("/api/v1/scan/{scan_id}/photo")
async def add_photo(scan_id: int, image: UploadFile = File(...), u: dict = Depends(current_user)):
    _own_scan(scan_id, u)
    raw = await _read_upload(image)
    return _run_agent(scan_id, u, raw)


@app.get("/api/v1/scan/{scan_id}")
def get_scan(scan_id: int, u: dict = Depends(current_user)):
    _own_scan(scan_id, u)
    return agent.view(scan_id)


@app.delete("/api/v1/scan/{scan_id}")
def delete_scan(scan_id: int, u: dict = Depends(current_user)):
    """NFR-09: foto dapat dihapus pemiliknya."""
    _own_scan(scan_id, u)
    _purge_scan(scan_id, u)
    return {"ok": True}


def _purge_scan(scan_id: int, u: dict) -> None:
    """Hapus pemindaian beserta semua foto dan hasil analisisnya."""
    for r in db.q("SELECT path, cam_path, input_path FROM images WHERE scan_id=?", (scan_id,)):
        for p in (r["path"], r["cam_path"], r["input_path"]):
            if p:
                files.delete(p)
    with db.tx() as c:
        c.execute("DELETE FROM scans WHERE scan_id=?", (scan_id,))
    db.audit(u["username"], "pemindaian_dihapus", {"scan_id": scan_id})


@app.delete("/api/v1/scan/{scan_id}/photo/{image_id}")
def delete_photo(scan_id: int, image_id: int, u: dict = Depends(current_user)):
    """Hapus satu foto dari pemindaian (mis. salah foto) lalu agen memutuskan ulang dari foto tersisa."""
    _own_scan(scan_id, u)
    try:
        view = agent.delete_photo(scan_id, image_id, u)
    except KeyError as e:
        raise HTTPException(404, str(e))
    except ModelNotAvailable as e:
        raise HTTPException(503, str(e))
    # Foto valid terakhir dihapus: tidak ada lagi yang dianalisis, jadi pemindaian dan hasilnya ikut dihapus.
    if not db.q1("SELECT 1 FROM images WHERE scan_id=? AND valid=1", (scan_id,)):
        _purge_scan(scan_id, u)
        return {"scan_id": scan_id, "scan_dihapus": True, "jumlah_foto": 0, "selesai": False}
    view["scan_dihapus"] = False
    return view


class CorrectionIn(BaseModel):
    jenis: str = Field(pattern="^(benar|koreksi)$")
    kelas_benar: int | None = Field(None, ge=0, le=4)
    rating: int | None = Field(None, ge=1, le=5)
    catatan: str | None = Field(None, max_length=500)


@app.post("/api/v1/scan/{scan_id}/correction")
def correction(scan_id: int, body: CorrectionIn, u: dict = Depends(current_user)):
    s = _own_scan(scan_id, u)
    if s["status"] not in ("DITERIMA", "RAGU"):
        raise HTTPException(409, "Umpan balik bisa diberikan setelah hasil keluar.")
    kelas = body.kelas_benar
    if body.jenis == "benar":
        if s["status"] != "DITERIMA":
            raise HTTPException(400, "Untuk hasil Ragu, pilih kelas yang benar.")
        kelas = s["kelas_akhir"]
    elif kelas is None:
        raise HTTPException(400, "Pilih kelas yang benar.")
    with db.tx() as c:
        c.execute("""INSERT INTO corrections(scan_id, user_id, jenis, kelas_benar, rating, catatan, waktu)
                     VALUES (?,?,?,?,?,?,?)
                     ON CONFLICT(scan_id) DO UPDATE SET jenis=excluded.jenis, kelas_benar=excluded.kelas_benar,
                     rating=excluded.rating, catatan=excluded.catatan, waktu=excluded.waktu,
                     status_tinjauan='menunggu', ditinjau_oleh=NULL, waktu_tinjau=NULL""",
                  (scan_id, u["user_id"], body.jenis, kelas, body.rating, body.catatan, now()))
    db.audit(u["username"], "umpan_balik", {"scan_id": scan_id, "jenis": body.jenis, "kelas_benar": kelas})
    return agent.view(scan_id)


# ----------------------------------------------------------------------------- gambar
IMAGE_COLS = {"path", "cam_path", "input_path"}


def _image_file(image_id: int, u: dict, col: str) -> FileResponse:
    assert col in IMAGE_COLS
    r = db.q1(f"SELECT i.{col} AS f, s.user_id FROM images i JOIN scans s ON s.scan_id=i.scan_id WHERE i.image_id=?", (image_id,))
    if not r or not r["f"] or (r["user_id"] != u["user_id"] and u["peran"] != "admin"):
        raise HTTPException(404, "Gambar tidak ditemukan.")
    f = files.local_path(r["f"])
    if not f.exists():
        raise HTTPException(404, "Gambar tidak ditemukan.")
    return FileResponse(f, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})


@app.get("/api/v1/images/{image_id}")
def image(image_id: int, u: dict = Depends(current_user)):
    return _image_file(image_id, u, "path")


@app.get("/api/v1/images/{image_id}/cam")
def image_cam(image_id: int, u: dict = Depends(current_user)):
    return _image_file(image_id, u, "cam_path")


@app.get("/api/v1/images/{image_id}/input")
def image_input(image_id: int, u: dict = Depends(current_user)):
    """Citra yang benar-benar dilihat model (buah setelah latar dihapus)."""
    return _image_file(image_id, u, "input_path")


# ----------------------------------------------------------------------------- riwayat & lot
@app.get("/api/v1/history")
def history(u: dict = Depends(current_user), dari: str | None = None, sampai: str | None = None,
            lot_id: int | None = None, status: str | None = None, kelas: int | None = None,
            limit: int = 50, offset: int = 0):
    where, args = ["s.user_id = ?"], [u["user_id"]]
    if dari:
        where.append("s.waktu >= ?"); args.append(dari)
    if sampai:
        where.append("s.waktu <= ?"); args.append(sampai + "T23:59:59")
    if lot_id:
        where.append("s.lot_id = ?"); args.append(lot_id)
    if status:
        where.append("s.status = ?"); args.append(status)
    if kelas is not None:
        where.append("s.kelas_akhir = ?"); args.append(kelas)
    w = " AND ".join(where)
    total = db.q1(f"SELECT COUNT(*) n FROM scans s WHERE {w}", args)["n"]
    rows = db.q(f"""SELECT s.scan_id, s.waktu, s.status, s.kelas_akhir, s.kelas_teratas, s.kelas_kedua, s.p_maks,
                           s.jumlah_foto, s.versi_model, s.lot_id, l.nama lot_nama,
                           (SELECT image_id FROM images i WHERE i.scan_id=s.scan_id AND i.valid=1 ORDER BY image_id LIMIT 1) thumb,
                           (SELECT jenis FROM corrections c WHERE c.scan_id=s.scan_id) feedback
                    FROM scans s LEFT JOIN lots l ON l.lot_id=s.lot_id WHERE {w}
                    ORDER BY s.waktu DESC, s.scan_id DESC LIMIT ? OFFSET ?""", args + [min(limit, 200), offset])
    for r in rows:
        r["thumb_url"] = f"/api/v1/images/{r['thumb']}" if r["thumb"] else None
    return {"total": total, "items": rows, "kelas": CLASS_NAMES}


@app.get("/api/v1/stats")
def stats(u: dict = Depends(current_user)):
    rows = db.q("SELECT status, kelas_akhir FROM scans WHERE user_id=?", (u["user_id"],))
    by_status = Counter(r["status"] for r in rows)
    by_class = Counter(r["kelas_akhir"] for r in rows if r["status"] == "DITERIMA")
    since = (date.today() - timedelta(days=13)).isoformat()
    recent = db.q("""SELECT substr(waktu,1,10) d, COUNT(*) n FROM scans WHERE user_id=? AND waktu >= ?
                     GROUP BY substr(waktu,1,10) ORDER BY d""", (u["user_id"], since))
    return {"total": len(rows), "per_status": by_status, "per_kelas": [by_class.get(i, 0) for i in range(5)],
            "harian": recent, "lot": db.q1("SELECT COUNT(*) n FROM lots WHERE user_id=?", (u["user_id"],))["n"],
            "kelas": CLASS_NAMES}


class LotIn(BaseModel):
    nama: str = Field(min_length=1, max_length=80)
    lokasi: str | None = Field(None, max_length=120)


@app.get("/api/v1/lots")
def lots(u: dict = Depends(current_user)):
    rows = db.q("""SELECT l.*, COUNT(s.scan_id) jumlah,
                   SUM(CASE WHEN s.status='DITERIMA' THEN 1 ELSE 0 END) diterima,
                   SUM(CASE WHEN s.status='RAGU' THEN 1 ELSE 0 END) ragu
                   FROM lots l LEFT JOIN scans s ON s.lot_id=l.lot_id WHERE l.user_id=?
                   GROUP BY l.lot_id ORDER BY l.tanggal DESC""", (u["user_id"],))
    for r in rows:
        r["ringkasan"] = summarize(db.q("SELECT * FROM scans WHERE lot_id=?", (r["lot_id"],)))
    return rows


@app.post("/api/v1/lots")
def create_lot(body: LotIn, u: dict = Depends(current_user)):
    with db.tx() as c:
        cur = c.execute("INSERT INTO lots(user_id, nama, lokasi, tanggal) VALUES (?,?,?,?)",
                        (u["user_id"], body.nama, body.lokasi, now()))
    db.audit(u["username"], "lot_dibuat", {"lot_id": cur.lastrowid, "nama": body.nama})
    return db.q1("SELECT * FROM lots WHERE lot_id=?", (cur.lastrowid,))


@app.delete("/api/v1/lots/{lot_id}")
def delete_lot(lot_id: int, u: dict = Depends(current_user)):
    if not db.q1("SELECT 1 FROM lots WHERE lot_id=? AND user_id=?", (lot_id, u["user_id"])):
        raise HTTPException(404, "Lot tidak ditemukan.")
    with db.tx() as c:
        c.execute("DELETE FROM lots WHERE lot_id=?", (lot_id,))
    db.audit(u["username"], "lot_dihapus", {"lot_id": lot_id})
    return {"ok": True}


@app.get("/api/v1/lots/{lot_id}/report")
def lot_report(lot_id: int, format: str = "pdf", u: dict = Depends(current_user)):
    lot = db.q1("SELECT * FROM lots WHERE lot_id=?", (lot_id,))
    if not lot or (lot["user_id"] != u["user_id"] and u["peran"] != "admin"):
        raise HTTPException(404, "Lot tidak ditemukan.")
    scans = db.q("SELECT * FROM scans WHERE lot_id=? ORDER BY waktu", (lot_id,))
    safe = "".join(ch if ch.isalnum() else "_" for ch in lot["nama"])[:40]
    db.audit(u["username"], "laporan_diunduh", {"lot_id": lot_id, "format": format})
    if format == "csv":
        return Response(to_csv(lot, scans), media_type="text/csv",
                        headers={"Content-Disposition": f'attachment; filename="laporan_{safe}.csv"'})
    return Response(to_pdf(lot, scans, u["nama"]), media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="laporan_{safe}.pdf"'})


# ----------------------------------------------------------------------------- model (FR-12)
@app.get("/api/v1/models")
def models(u: dict = Depends(current_user)):
    rows = db.q("SELECT * FROM models ORDER BY versi")
    avail = {a["version"]: a["metrics"] for a in registry.available()}
    out = []
    for r in rows:
        m = avail.get(r["versi"])
        if m is None:
            continue
        keep = {k: m.get(k) for k in ["architecture", "pretrained", "transfer_learning", "test_accuracy", "test_macro_f1",
                                      "test_per_class_f1", "test_off_by_one_accuracy", "ece_before", "ece_after",
                                      "temperature", "tau", "delta", "decision", "baseline_hsv_svm", "confusion_matrix",
                                      "latency_ms_p50", "latency_ms_p95", "model_size_mb", "n_train", "n_val", "n_test",
                                      "total_epochs", "train_seconds", "trained_at", "preprocess",
                                      "robustness_background", "ood_rate_test", "retrained_from", "n_corrections",
                                      "corrections_accuracy_before", "corrections_accuracy_after", "test_accuracy_before",
                                      "resnet_comparison", "config"]}
        plots = [p.name for p in (config.MODELS_DIR / r["versi"]).glob("*.png")]
        out.append({**r, "metrics": keep, "plots": sorted(plots)})
    return {"models": out, "kelas": CLASS_NAMES}


@app.get("/api/v1/models/{versi}/plots/{name}")
def model_plot(versi: str, name: str, u: dict = Depends(current_user)):
    p = (config.MODELS_DIR / versi / name).resolve()
    if p.suffix != ".png" or config.MODELS_DIR.resolve() not in p.parents or not p.exists():
        raise HTTPException(404)
    return FileResponse(p, media_type="image/png")


@app.post("/api/v1/models/{versi}/activate")
def activate(versi: str, u: dict = Depends(admin_user)):
    try:
        registry.load(versi)
    except ModelNotAvailable as e:
        raise HTTPException(404, str(e))
    with db.tx() as c:
        c.execute("UPDATE models SET aktif = CASE WHEN versi = ? THEN 1 ELSE 0 END", (versi,))
    db.audit(u["username"], "model_diaktifkan", {"versi": versi})
    return {"ok": True, "aktif": versi}


@app.post("/api/v1/models/rescan")
def rescan_models(u: dict = Depends(admin_user)):
    sync_models()
    return {"ok": True}


# ----------------------------------------------------------------------------- admin
@app.get("/api/v1/admin/corrections")
def list_corrections(status: str = "menunggu", u: dict = Depends(admin_user)):
    rows = db.q("""SELECT c.*, s.kelas_akhir, s.kelas_teratas, s.status scan_status, s.p_maks, us.username,
                   (SELECT image_id FROM images i WHERE i.scan_id=s.scan_id AND i.valid=1 ORDER BY image_id LIMIT 1) thumb
                   FROM corrections c JOIN scans s ON s.scan_id=c.scan_id JOIN users us ON us.user_id=c.user_id
                   WHERE (? = 'semua' OR c.status_tinjauan = ?) ORDER BY c.waktu DESC""", (status, status))
    for r in rows:
        r["thumb_url"] = f"/api/v1/images/{r['thumb']}" if r["thumb"] else None
    return {"items": rows, "kelas": CLASS_NAMES}


class ReviewIn(BaseModel):
    keputusan: str = Field(pattern="^(disetujui|ditolak)$")


@app.post("/api/v1/admin/corrections/{cid}/review")
def review(cid: int, body: ReviewIn, u: dict = Depends(admin_user)):
    if not db.q1("SELECT 1 FROM corrections WHERE correction_id=?", (cid,)):
        raise HTTPException(404)
    with db.tx() as c:
        c.execute("UPDATE corrections SET status_tinjauan=?, ditinjau_oleh=?, waktu_tinjau=? WHERE correction_id=?",
                  (body.keputusan, u["user_id"], now(), cid))
    db.audit(u["username"], "koreksi_ditinjau", {"correction_id": cid, "keputusan": body.keputusan})
    return {"ok": True}


@app.get("/api/v1/admin/corrections/export")
def export_corrections(u: dict = Depends(admin_user)):
    """RB-06 / 6.2 Learn (offline): hanya koreksi yang disetujui, disusun per folder kelas untuk pelatihan ulang."""
    folders = ["1_SangatMentah", "2_Mentah", "3_Mengkal", "4_Matang", "5_SangatMatang"]
    rows = db.q("""SELECT c.correction_id, c.kelas_benar, i.path FROM corrections c JOIN images i ON i.scan_id=c.scan_id
                   WHERE c.status_tinjauan='disetujui' AND i.valid=1 AND i.path IS NOT NULL""")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for r in rows:
            f = files.local_path(r["path"])
            if f.exists():
                z.write(f, f"koreksi/{folders[r['kelas_benar']]}/koreksi-{r['correction_id']}-{r['path']}")
    db.audit(u["username"], "ekspor_koreksi", {"jumlah": len(rows)})
    buf.seek(0)
    return StreamingResponse(buf, media_type="application/zip",
                             headers={"Content-Disposition": 'attachment; filename="koreksi_tertinjau.zip"'})


@app.get("/api/v1/admin/overview")
def admin_overview(u: dict = Depends(admin_user)):
    st = db.q("SELECT status, COUNT(*) n FROM scans GROUP BY status")
    lat = db.q("SELECT latency_ms FROM predictions ORDER BY image_id DESC LIMIT 500")
    ls = sorted(r["latency_ms"] for r in lat if r["latency_ms"] is not None)
    pct = (lambda q: round(ls[min(len(ls) - 1, int(q * len(ls)))], 1) if ls else None)
    fb = db.q("SELECT jenis, COUNT(*) n FROM corrections GROUP BY jenis")
    rej = db.q1("SELECT COUNT(*) n FROM images WHERE valid=0")["n"]
    return {"per_status": {r["status"]: r["n"] for r in st},
            "latency_p50": pct(.5), "latency_p95": pct(.95),
            "pengguna": db.q1("SELECT COUNT(*) n FROM users")["n"],
            "foto_ditolak": rej, "umpan_balik": {r["jenis"]: r["n"] for r in fb},
            "koreksi_menunggu": db.q1("SELECT COUNT(*) n FROM corrections WHERE status_tinjauan='menunggu'")["n"],
            "model_aktif": registry.active.version if registry.active else None}


@app.get("/api/v1/audit")
def audit(u: dict = Depends(admin_user), limit: int = 100, jenis: str | None = None):
    if jenis:
        return db.q("SELECT * FROM audit_logs WHERE jenis_event=? ORDER BY event_id DESC LIMIT ?", (jenis, min(limit, 500)))
    return db.q("SELECT * FROM audit_logs ORDER BY event_id DESC LIMIT ?", (min(limit, 500),))


@app.delete("/api/v1/audit/{event_id}")
def delete_audit(event_id: int, u: dict = Depends(admin_user)):
    with db.tx() as c:
        n = c.execute("DELETE FROM audit_logs WHERE event_id=?", (event_id,)).rowcount
    if not n:
        raise HTTPException(404, "Catatan log tidak ditemukan.")
    return {"ok": True}


@app.delete("/api/v1/audit")
def clear_audit(u: dict = Depends(admin_user)):
    with db.tx() as c:
        n = c.execute("DELETE FROM audit_logs").rowcount
    # satu catatan sengaja disisakan agar tetap terlihat siapa yang mengosongkan log dan kapan
    db.audit(u["username"], "log_audit_dikosongkan", {"jumlah": n})
    return {"dihapus": n}


# ----------------------------------------------------------------------------- latih ulang (UC-06)
@app.post("/api/v1/models/retrain")
def retrain(u: dict = Depends(admin_user)):
    try:
        job = start_retrain_job(db, registry, u["username"], on_done=sync_models)
    except RuntimeError as e:
        raise HTTPException(400, str(e))
    return {"job_id": job}


@app.get("/api/v1/jobs/{job_id}")
def job(job_id: int, u: dict = Depends(admin_user)):
    j = db.q1("SELECT * FROM jobs WHERE job_id=?", (job_id,))
    if not j:
        raise HTTPException(404)
    j["hasil"] = json.loads(j["hasil"]) if j["hasil"] else None
    return j


@app.get("/api/v1/jobs")
def jobs(u: dict = Depends(admin_user)):
    rows = db.q("SELECT * FROM jobs ORDER BY job_id DESC LIMIT 10")
    for j in rows:
        j["hasil"] = json.loads(j["hasil"]) if j["hasil"] else None
    return rows


# ----------------------------------------------------------------------------- usability (SUS, Proposal 6.4)
SUS_ITEMS = [
    "Saya rasa saya akan sering menggunakan aplikasi ini.",
    "Saya merasa aplikasi ini sederhana dan tidak rumit.",
    "Saya merasa aplikasi ini mudah digunakan.",
    "Saya rasa saya bisa memakai aplikasi ini tanpa bantuan orang teknis.",
    "Saya merasa fitur-fitur aplikasi ini terpadu dengan baik.",
    "Saya merasa aplikasi ini konsisten dari satu halaman ke halaman lain.",
    "Saya rasa kebanyakan orang akan cepat belajar memakai aplikasi ini.",
    "Saya merasa aplikasi ini nyaman dan praktis untuk dipakai.",
    "Saya merasa yakin saat menggunakan aplikasi ini.",
    "Saya bisa langsung memakai aplikasi ini tanpa perlu banyak belajar dulu.",
]
SUS_VERSI = 2  # SUS versi semua positif (Sauro & Lewis, 2011); respons lama (versi 1) memakai item genap negatif


class SusIn(BaseModel):
    jawaban: list[int] = Field(min_length=10, max_length=10)
    komentar: str | None = Field(None, max_length=1000)


def sus_score(j: list[int], versi: int = SUS_VERSI) -> float:
    """Skor SUS 0–100.
    Versi 2 (semua pernyataan positif, Sauro & Lewis 2011): setiap item (skor-1), jumlah x 2,5.
    Versi 1 (SUS standar, Brooke 1996): item ganjil (skor-1), item genap (5-skor), jumlah x 2,5."""
    return sum(_sus_item(v, i, versi) - 1 for i, v in enumerate(j)) * 2.5


def _sus_item(v: int, i: int, versi: int) -> int:
    """Jawaban dalam arah positif (5 = paling baik), agar respons versi 1 dan 2 bisa dibandingkan."""
    return 6 - v if versi == 1 and i % 2 == 1 else v


@app.get("/api/v1/sus/items")
def sus_items(u: dict = Depends(current_user)):
    mine = db.q1("SELECT skor, waktu FROM sus_responses WHERE user_id=? ORDER BY sus_id DESC LIMIT 1", (u["user_id"],))
    return {"items": SUS_ITEMS, "terakhir": mine}


@app.post("/api/v1/sus")
def sus_submit(body: SusIn, u: dict = Depends(current_user)):
    if any(v < 1 or v > 5 for v in body.jawaban):
        raise HTTPException(400, "Setiap jawaban bernilai 1–5.")
    skor = sus_score(body.jawaban)
    with db.tx() as c:
        c.execute("INSERT INTO sus_responses(user_id, jawaban, skor, komentar, waktu, versi) VALUES (?,?,?,?,?,?)",
                  (u["user_id"], json.dumps(body.jawaban), skor, body.komentar, now(), SUS_VERSI))
    db.audit(u["username"], "kuesioner_sus", {"skor": skor})
    return {"skor": skor}


@app.get("/api/v1/admin/sus")
def sus_summary(u: dict = Depends(admin_user)):
    rows = db.q("""SELECT s.*, us.username FROM sus_responses s JOIN users us ON us.user_id=s.user_id
                   ORDER BY s.sus_id DESC""")
    for r in rows:
        r["jawaban"] = json.loads(r["jawaban"])
    sk = [r["skor"] for r in rows]
    # rata-rata per item dalam arah positif (5 = paling baik); respons versi 1 dibalik di item genap
    per_item = [round(sum(_sus_item(r["jawaban"][i], i, r["versi"]) for r in rows) / len(rows), 2)
                for i in range(10)] if rows else []
    return {"n": len(rows), "rata_rata": round(sum(sk) / len(sk), 1) if sk else None, "target": 70,
            "per_item": per_item, "items": SUS_ITEMS, "respon": rows}


@app.delete("/api/v1/admin/sus/{sus_id}")
def delete_sus(sus_id: int, u: dict = Depends(admin_user)):
    with db.tx() as c:
        n = c.execute("DELETE FROM sus_responses WHERE sus_id=?", (sus_id,)).rowcount
    if not n:
        raise HTTPException(404, "Respons kuesioner tidak ditemukan.")
    db.audit(u["username"], "sus_dihapus", {"sus_id": sus_id})
    return {"ok": True}


@app.delete("/api/v1/admin/sus")
def clear_sus(u: dict = Depends(admin_user)):
    with db.tx() as c:
        n = c.execute("DELETE FROM sus_responses").rowcount
    db.audit(u["username"], "sus_dikosongkan", {"jumlah": n})
    return {"dihapus": n}


# ----------------------------------------------------------------------------- health & config
@app.get("/api/v1/health")
def health():
    return {"status": "ok", "model_aktif": registry.active.version if registry.active else None,
            "database": db.backend, "penyimpanan_foto": "supabase" if files.remote_enabled() else "lokal",
            "uptime_detik": round(time.time() - STARTED)}


@app.get("/api/v1/config")
def public_config():
    c = registry.active
    return {"kelas": CLASS_NAMES, "maks_foto": config.MAX_PHOTOS, "maks_unggah_mb": config.MAX_UPLOAD_MB,
            "tau": c.tau if c else config.DEFAULT_TAU, "delta": c.delta if c else config.DEFAULT_DELTA,
            "model_aktif": c.version if c else None}


# ----------------------------------------------------------------------------- UI statis
@app.exception_handler(HTTPException)
async def http_err(request: Request, exc: HTTPException):
    return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)


class _FreshStatic(StaticFiles):
    """JS/CSS selalu divalidasi ulang (ETag) agar perubahan langsung terpakai tanpa hard refresh."""
    async def get_response(self, path, scope):
        r = await super().get_response(path, scope)
        if path.endswith((".js", ".css", ".html")):
            r.headers["Cache-Control"] = "no-cache"
        return r


app.mount("/assets", _FreshStatic(directory=config.WEB_DIR / "assets"), name="assets")


@app.get("/admin", include_in_schema=False)
@app.get("/admin/{rest:path}", include_in_schema=False)
def admin_spa(rest: str = ""):
    """Panel admin: halaman terpisah dari aplikasi pengguna (login & navigasi sendiri)."""
    return FileResponse(config.WEB_DIR / "admin.html", headers={"Cache-Control": "no-cache"})


@app.get("/{full_path:path}", include_in_schema=False)
def spa(full_path: str):
    if full_path.startswith("api/"):
        raise HTTPException(404, "Endpoint tidak ditemukan.")
    f = config.WEB_DIR / full_path
    if full_path and f.is_file() and config.WEB_DIR.resolve() in f.resolve().parents:
        return FileResponse(f)
    return FileResponse(config.WEB_DIR / "index.html", headers={"Cache-Control": "no-cache"})
