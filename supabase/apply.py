"""Pasang supabase/web_api.sql ke proyek Supabase lewat fungsi simangga_sql (HTTPS).

Dipanggil workflow .github/workflows/setup-supabase.yml. Butuh SUPABASE_URL dan SUPABASE_SERVICE_KEY.
Prasyarat sekali saja: supabase/setup.sql sudah dijalankan di SQL Editor (membuat fungsi simangga_sql).
"""
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

url = os.environ["SUPABASE_URL"].rstrip("/") + "/rest/v1/rpc/simangga_sql"
key = os.environ["SUPABASE_SERVICE_KEY"].strip()
headers = {"apikey": key, "Content-Type": "application/json"}
if not key.startswith("sb_"):
    headers["Authorization"] = f"Bearer {key}"

sql = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).with_name("web_api.sql")).read_text()
chunks = [c.strip() for c in sql.split("\n-- ;;\n") if c.strip() and not all(
    l.strip().startswith("--") or not l.strip() for l in c.strip().splitlines())]
for i, q in enumerate(chunks, 1):
    req = urllib.request.Request(url, json.dumps({"q": q}).encode(), headers, method="POST")
    try:
        urllib.request.urlopen(req, timeout=60).read()
    except urllib.error.HTTPError as e:
        body = e.read().decode(errors="replace")
        first = next((l for l in q.splitlines() if l.strip() and not l.strip().startswith("--")), q[:80])
        sys.exit(f"Gagal pada perintah {i}/{len(chunks)} ({first[:80]}): HTTP {e.code} {body}")
print(f"Selesai: {len(chunks)} perintah SQL dipasang di Supabase.")
