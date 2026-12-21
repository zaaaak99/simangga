@echo off
REM SIMANGGA versi Streamlit: menjalankan API (jendela terpisah) lalu UI Streamlit
cd /d %~dp0
if not exist .venv (
  py -m venv .venv 2>nul || python -m venv .venv
)
call .venv\Scripts\activate
pip install -q -r requirements-streamlit.txt
start "SIMANGGA API" cmd /k ".venv\Scripts\uvicorn apps.api.main:app --host 0.0.0.0 --port 8000"
timeout /t 5 >nul
streamlit run apps\streamlit\app.py
