"""Tampilkan catatan error terbaru dari log audit Supabase (untuk diagnosis)."""
import json, os, urllib.request
url = os.environ["SUPABASE_URL"].rstrip("/") + "/rest/v1/rpc/simangga_sql"
key = os.environ["SUPABASE_SERVICE_KEY"].strip()
h = {"apikey": key, "Content-Type": "application/json"}
if not key.startswith("sb_"):
    h["Authorization"] = f"Bearer {key}"
q = "select event_id, aktor, jenis_event, metadata, waktu from simangga.audit_logs where jenis_event in ('error','error_model','foto_ditolak') order by event_id desc limit 10"
r = json.loads(urllib.request.urlopen(urllib.request.Request(url, json.dumps({"q": q}).encode(), h, method="POST")).read())
for row in r["rows"]:
    print(row["waktu"], row["jenis_event"], row["metadata"][:600])
