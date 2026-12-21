@echo off
REM Menjalankan SIMANGGA di http://localhost:8000
cd /d %~dp0
if not exist .venv (
  py -m venv .venv 2>nul || python -m venv .venv
  .venv\Scripts\pip install -r requirements.txt
)
REM Kode yang wajib diisi saat mendaftar akun admin di /admin (tab Daftar). Ganti sesuai keinginan.
set SIMANGGA_KODE_ADMIN=simangga-admin
.venv\Scripts\uvicorn apps.api.main:app --host 0.0.0.0 --port 8000
