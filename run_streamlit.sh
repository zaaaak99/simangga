#!/usr/bin/env bash
# SIMANGGA versi Streamlit: menjalankan API di latar lalu UI Streamlit
set -e
cd "$(dirname "$0")"
[ -d .venv ] || python3 -m venv .venv
./.venv/bin/pip install -q -r requirements-streamlit.txt
./.venv/bin/uvicorn apps.api.main:app --host 0.0.0.0 --port 8000 &
API_PID=$!
trap "kill $API_PID" EXIT
sleep 4
./.venv/bin/streamlit run apps/streamlit/app.py
