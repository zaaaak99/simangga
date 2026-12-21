#!/usr/bin/env bash
# Menjalankan SIMANGGA di http://localhost:8000
set -e
cd "$(dirname "$0")"
if [ ! -d .venv ]; then
  python3 -m venv .venv
  ./.venv/bin/pip install -r requirements.txt
fi
exec ./.venv/bin/uvicorn apps.api.main:app --host 0.0.0.0 --port 8000
