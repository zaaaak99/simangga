"""Konfigurasi terpusat SIMANGGA. Semua nilai bisa diganti lewat environment variable."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

MODELS_DIR = Path(os.getenv("SIMANGGA_MODELS_DIR", ROOT / "ml" / "models"))
STORAGE_DIR = Path(os.getenv("SIMANGGA_STORAGE_DIR", ROOT / "storage"))
UPLOAD_DIR = STORAGE_DIR / "uploads"
DB_PATH = Path(os.getenv("SIMANGGA_DB", STORAGE_DIR / "simangga.db"))
WEB_DIR = ROOT / "apps" / "web"

# Agen (Proposal 5.6). TAU/DELTA default diambil dari metrics.json model aktif bila ada.
MAX_PHOTOS = int(os.getenv("SIMANGGA_MAX_PHOTOS", 3))
DEFAULT_TAU = float(os.getenv("SIMANGGA_TAU", 0.70))
DEFAULT_DELTA = float(os.getenv("SIMANGGA_DELTA", 0.15))

# Validator citra (FR-02). Ambang blur/cahaya dikalibrasi dari sebaran dataset
# (varians Laplacian persentil 0 = 26,5; kecerahan persentil 0-100 = 58-185).
MAX_UPLOAD_MB = float(os.getenv("SIMANGGA_MAX_UPLOAD_MB", 8))
MIN_SIDE_PX = 120
BLUR_MIN_VAR = 20.0
BRIGHT_MIN = 45.0
BRIGHT_MAX = 220.0
ALLOWED_FORMATS = {"JPEG", "PNG"}

SESSION_DAYS = 7
DEFAULT_ADMIN_USER = os.getenv("SIMANGGA_ADMIN_USER", "admin")
DEFAULT_ADMIN_PASS = os.getenv("SIMANGGA_ADMIN_PASS", "admin123")
# Kode yang wajib diisi untuk mendaftar akun admin baru dari halaman /admin.
# Ganti lewat variabel lingkungan SIMANGGA_KODE_ADMIN sebelum aplikasi dipakai orang lain.
ADMIN_REG_CODE = os.getenv("SIMANGGA_KODE_ADMIN", "simangga-admin")
