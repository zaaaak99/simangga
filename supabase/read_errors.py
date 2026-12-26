"""Tampilkan catatan error terbaru dari log audit Supabase (untuk diagnosis)."""
import json, os, urllib.request
url = os.environ["SUPABASE_URL"].rstrip("/") + "/rest/v1/rpc/simangga_sql"
key = os.environ["SUPABASE_SERVICE_KEY"].strip()
h = {"apikey": key, "Content-Type": "application/json"}
if not key.startswith("sb_"):
    h["Authorization"] = f"Bearer {key}"


def run(q):
    return json.loads(urllib.request.urlopen(urllib.request.Request(url, json.dumps({"q": q}).encode(), h, method="POST")).read())["rows"]


# Log Actions di repo publik bisa dibaca siapa saja: jangan cetak nama pengguna di sini.
print("== log")
for r in run("select jenis_event, metadata, waktu from simangga.audit_logs where jenis_event in "
             "('error','error_model','foto_ditolak','pemindaian') order by event_id desc limit 25"):
    print("LOG", r["waktu"], r["jenis_event"], r["metadata"][:500])
print("== pemindaian terakhir")
for r in run("select s.scan_id, s.waktu, s.status, s.jumlah_foto, (select count(*) from simangga.images i where i.scan_id=s.scan_id) n_img, "
             "(select max(latency_ms) from simangga.images i where i.scan_id=s.scan_id) ms from simangga.scans s order by s.scan_id desc limit 30"):
    print("SCAN", r["scan_id"], r["waktu"], r["status"], "gambar", r["n_img"], "ms", r["ms"])
