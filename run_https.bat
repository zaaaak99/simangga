@echo off
REM SIMANGGA lewat HTTPS (kamera langsung di ponsel). Buka alamat https yang tercetak.
cd /d %~dp0
if not exist .venv (
  py -m venv .venv 2>nul || python -m venv .venv
)
call .venv\Scripts\activate
pip install -q -r requirements.txt
python -m apps.api.serve_https
