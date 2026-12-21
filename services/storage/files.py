"""Penyimpanan berkas foto (folder storage/uploads), opsional dicadangkan ke Supabase Storage.

Server gratis (Hugging Face Spaces, Render, dsb.) menghapus disk lokal setiap kali server dimulai ulang.
Bila SUPABASE_URL dan SUPABASE_SERVICE_KEY diisi, setiap foto juga diunggah ke bucket Supabase Storage
(bawaan: "simangga-uploads"), dan foto yang tidak ada di disk lokal diunduh lagi dari sana saat dibutuhkan.
Tanpa variabel itu, perilakunya sama seperti sebelumnya (hanya disk lokal).
"""
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from services import config

SUPABASE_URL = (os.getenv("SUPABASE_URL") or "").rstrip("/")
SUPABASE_KEY = os.getenv("SUPABASE_SERVICE_KEY") or os.getenv("SUPABASE_SERVICE_ROLE_KEY") or ""
BUCKET = os.getenv("SUPABASE_BUCKET", "simangga-uploads")
TIMEOUT = 30


def remote_enabled() -> bool:
    return bool(SUPABASE_URL and SUPABASE_KEY)


def _req(method: str, path: str, data: bytes | None = None, headers: dict | None = None):
    h = {"apikey": SUPABASE_KEY, **(headers or {})}
    if not SUPABASE_KEY.startswith("sb_"):  # kunci baru sb_secret_... hanya lewat header apikey
        h["Authorization"] = f"Bearer {SUPABASE_KEY}"
    req = urllib.request.Request(f"{SUPABASE_URL}/storage/v1/{path}", data=data, method=method, headers=h)
    return urllib.request.urlopen(req, timeout=TIMEOUT)


def ensure_bucket() -> None:
    """Buat bucket privat bila belum ada (dipanggil sekali saat aplikasi mulai)."""
    if not remote_enabled():
        return
    body = json.dumps({"id": BUCKET, "name": BUCKET, "public": False}).encode()
    try:
        _req("POST", "bucket", body, {"Content-Type": "application/json"}).close()
    except urllib.error.HTTPError as e:
        if e.code not in (400, 409):  # 400/409 = bucket sudah ada
            raise


def _obj(name: str) -> str:
    return f"object/{BUCKET}/{urllib.parse.quote(name)}"


def local_path(name: str) -> Path:
    """Path lokal sebuah foto; bila tidak ada di disk, coba unduh dari Supabase Storage."""
    p = config.UPLOAD_DIR / name
    if not p.exists() and remote_enabled():
        try:
            with _req("GET", _obj(name)) as r:
                data = r.read()
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(data)
        except (urllib.error.URLError, OSError):
            pass
    return p


def push(path: Path) -> bool:
    """Unggah berkas lokal ke Supabase Storage (bila diaktifkan). Gagal unggah tidak menggagalkan pemindaian:
    foto tetap ada di disk lokal."""
    if not remote_enabled():
        return False
    ctype = "image/jpeg" if path.suffix.lower() in (".jpg", ".jpeg") else "application/octet-stream"
    try:
        _req("POST", _obj(path.name), path.read_bytes(), {"Content-Type": ctype, "x-upsert": "true"}).close()
        return True
    except (urllib.error.URLError, OSError):
        return False


def delete(name: str) -> None:
    (config.UPLOAD_DIR / name).unlink(missing_ok=True)
    if remote_enabled():
        try:
            body = json.dumps({"prefixes": [name]}).encode()
            _req("DELETE", f"object/{BUCKET}", body, {"Content-Type": "application/json"}).close()
        except (urllib.error.URLError, OSError):
            pass
