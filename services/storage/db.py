"""Penyimpanan (Proposal 5.3), skema mengikuti desain data.

Dua backend:
- SQLite (bawaan, untuk menjalankan di laptop).
- Supabase lewat HTTPS: aktif bila SUPABASE_URL dan SUPABASE_SERVICE_KEY diisi (dan DATABASE_URL kosong).
  Query dikirim ke fungsi public.simangga_sql (lihat supabase/setup.sql) lewat port 443, jadi tetap jalan di
  hosting yang memblokir port database, misalnya Hugging Face Spaces.
- PostgreSQL langsung: aktif bila DATABASE_URL (atau SUPABASE_DB_URL) diisi, misalnya Session pooler Supabase
  postgresql://postgres.xxxx:PASSWORD@aws-0-ap-southeast-1.pooler.supabase.com:5432/postgres
Kedua mode Supabase memakai schema "simangga", jadi datanya sama. Kode aplikasi tetap menulis SQL gaya SQLite
(placeholder "?"); kelas di bawah menerjemahkannya untuk Postgres.
"""
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timedelta

from services import config

DATABASE_URL = os.getenv("DATABASE_URL") or os.getenv("SUPABASE_DB_URL")
SUPABASE_URL = (os.getenv("SUPABASE_URL") or "").rstrip("/")
SUPABASE_KEY = os.getenv("SUPABASE_SERVICE_KEY") or os.getenv("SUPABASE_SERVICE_ROLE_KEY") or ""
PG_SCHEMA_NAME = "simangga"

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    user_id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT UNIQUE NOT NULL,
    nama TEXT NOT NULL,
    peran TEXT NOT NULL CHECK (peran IN ('pengguna','admin')),
    password_hash TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    token TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    expires_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS lots (
    lot_id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    nama TEXT NOT NULL,
    lokasi TEXT,
    tanggal TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS scans (
    scan_id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    lot_id INTEGER REFERENCES lots(lot_id) ON DELETE SET NULL,
    waktu TEXT NOT NULL,
    status TEXT NOT NULL,
    kelas_akhir INTEGER,
    kelas_teratas INTEGER,
    kelas_kedua INTEGER,
    p_maks REAL,
    p_kedua REAL,
    margin REAL,
    probs TEXT,
    jumlah_foto INTEGER NOT NULL DEFAULT 0,
    versi_model TEXT,
    tau REAL,
    delta REAL
);
CREATE TABLE IF NOT EXISTS images (
    image_id INTEGER PRIMARY KEY AUTOINCREMENT,
    scan_id INTEGER NOT NULL REFERENCES scans(scan_id) ON DELETE CASCADE,
    path TEXT,
    cam_path TEXT,
    input_path TEXT,
    valid INTEGER NOT NULL,
    alasan TEXT,
    skor_blur REAL,
    skor_cahaya REAL,
    waktu TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS predictions (
    image_id INTEGER PRIMARY KEY REFERENCES images(image_id) ON DELETE CASCADE,
    p_1 REAL, p_2 REAL, p_3 REAL, p_4 REAL, p_5 REAL,
    versi_model TEXT,
    latency_ms REAL,
    ood_score REAL,
    ood INTEGER
);
CREATE TABLE IF NOT EXISTS corrections (
    correction_id INTEGER PRIMARY KEY AUTOINCREMENT,
    scan_id INTEGER NOT NULL REFERENCES scans(scan_id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    jenis TEXT NOT NULL CHECK (jenis IN ('benar','koreksi')),
    kelas_benar INTEGER,
    rating INTEGER,
    catatan TEXT,
    status_tinjauan TEXT NOT NULL DEFAULT 'menunggu',
    ditinjau_oleh INTEGER,
    waktu TEXT NOT NULL,
    waktu_tinjau TEXT,
    dipakai_versi TEXT,
    UNIQUE(scan_id)
);
CREATE TABLE IF NOT EXISTS sus_responses (
    sus_id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    jawaban TEXT NOT NULL,
    skor REAL NOT NULL,
    komentar TEXT,
    waktu TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS jobs (
    job_id INTEGER PRIMARY KEY AUTOINCREMENT,
    jenis TEXT NOT NULL,
    status TEXT NOT NULL,
    pesan TEXT,
    hasil TEXT,
    mulai TEXT NOT NULL,
    selesai TEXT
);
CREATE TABLE IF NOT EXISTS models (
    versi TEXT PRIMARY KEY,
    arsitektur TEXT,
    macro_f1 REAL,
    ece REAL,
    tanggal_latih TEXT,
    aktif INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS audit_logs (
    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
    aktor TEXT,
    jenis_event TEXT NOT NULL,
    metadata TEXT,
    waktu TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_scans_user ON scans(user_id, waktu);
CREATE INDEX IF NOT EXISTS idx_scans_lot ON scans(lot_id);
"""


MIGRATIONS = [("images", "input_path", "TEXT"), ("predictions", "ood_score", "REAL"),
              ("predictions", "ood", "INTEGER"), ("corrections", "dipakai_versi", "TEXT"),
              # 1 = SUS standar (item genap negatif), 2 = SUS versi semua positif
              ("sus_responses", "versi", "INTEGER NOT NULL DEFAULT 1")]


# Skema PostgreSQL (Supabase): sama dengan SCHEMA, dengan tipe Postgres.
PG_SCHEMA = (SCHEMA.replace("INTEGER PRIMARY KEY AUTOINCREMENT", "BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY")
             .replace(" REAL", " DOUBLE PRECISION"))
# kolom id otomatis per tabel, dipakai untuk meniru cursor.lastrowid lewat RETURNING
PK = {"users": "user_id", "lots": "lot_id", "scans": "scan_id", "images": "image_id", "corrections": "correction_id",
      "sus_responses": "sus_id", "jobs": "job_id", "audit_logs": "event_id"}


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def hash_password(pw: str, salt: bytes | None = None) -> str:
    salt = salt or os.urandom(16)
    dk = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt, 200_000)
    return f"pbkdf2${salt.hex()}${dk.hex()}"


def verify_password(pw: str, stored: str) -> bool:
    try:
        _, salt, dk = stored.split("$")
        return hmac.compare_digest(hash_password(pw, bytes.fromhex(salt)).split("$")[2], dk)
    except Exception:
        return False


class Database:
    def __init__(self, path=config.DB_PATH, url: str | None = None, supabase: tuple | None = None):
        self.url = url if url is not None else DATABASE_URL
        if supabase is None and url is None and not self.url and SUPABASE_URL and SUPABASE_KEY:
            supabase = (SUPABASE_URL, SUPABASE_KEY)
        if self.url or supabase:
            self._pg = _PgBackend(self.url) if self.url else _RestBackend(*supabase)
            self._pg.init_schema()
            return
        self._pg = None
        self.path = str(path)
        self._local = threading.local()
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        with self.tx() as c:
            c.executescript(SCHEMA)
            # migrasi ringan untuk database versi sebelumnya
            for table, col, typ in MIGRATIONS:
                cols = {r[1] for r in c.execute(f"PRAGMA table_info({table})")}
                if col not in cols:
                    c.execute(f"ALTER TABLE {table} ADD COLUMN {col} {typ}")

    @property
    def backend(self) -> str:
        return self._pg.name if self._pg else "sqlite"

    def conn(self) -> sqlite3.Connection:
        c = getattr(self._local, "c", None)
        if c is None:
            c = sqlite3.connect(self.path, timeout=10, check_same_thread=False)
            c.row_factory = sqlite3.Row
            c.execute("PRAGMA foreign_keys = ON")
            c.execute("PRAGMA journal_mode = WAL")
            self._local.c = c
        return c

    @contextmanager
    def tx(self):
        if self._pg:
            with self._pg.tx() as c:
                yield c
            return
        c = self.conn()
        try:
            yield c
            c.commit()
        except Exception:
            c.rollback()
            raise

    def q(self, sql, args=()):
        if self._pg:
            return self._pg.q(sql, args)
        return [dict(r) for r in self.conn().execute(sql, args).fetchall()]

    def q1(self, sql, args=()):
        if self._pg:
            rows = self._pg.q(sql, args)
            return rows[0] if rows else None
        r = self.conn().execute(sql, args).fetchone()
        return dict(r) if r else None

    # --- audit (FR-13) ---
    def audit(self, aktor, jenis, meta=None):
        with self.tx() as c:
            c.execute("INSERT INTO audit_logs(aktor, jenis_event, metadata, waktu) VALUES (?,?,?,?)",
                      (str(aktor) if aktor is not None else "sistem", jenis, json.dumps(meta or {}), now()))

    # --- akun ---
    def create_user(self, username, nama, password, peran="pengguna"):
        with self.tx() as c:
            cur = c.execute("INSERT INTO users(username, nama, peran, password_hash, created_at) VALUES (?,?,?,?,?)",
                            (username, nama, peran, hash_password(password), now()))
            return cur.lastrowid

    def ensure_admin(self):
        if not self.q1("SELECT 1 FROM users WHERE peran='admin'"):
            self.create_user(config.DEFAULT_ADMIN_USER, "Administrator", config.DEFAULT_ADMIN_PASS, "admin")

    def new_session(self, user_id):
        token = secrets.token_urlsafe(32)
        exp = (datetime.now() + timedelta(days=config.SESSION_DAYS)).isoformat(timespec="seconds")
        with self.tx() as c:
            c.execute("INSERT INTO sessions VALUES (?,?,?)", (token, user_id, exp))
        return token

    def user_by_token(self, token):
        if not token:
            return None
        return self.q1("""SELECT u.user_id, u.username, u.nama, u.peran FROM sessions s
                          JOIN users u ON u.user_id = s.user_id
                          WHERE s.token=? AND s.expires_at > ?""", (token, now()))

    def end_session(self, token):
        with self.tx() as c:
            c.execute("DELETE FROM sessions WHERE token=?", (token,))


# ----------------------------------------------------------------------------- PostgreSQL / Supabase
_INSERT_RE = re.compile(r"^\s*INSERT\s+INTO\s+(\w+)", re.I)


def pg_sql(sql: str) -> str:
    """Terjemahkan SQL gaya SQLite ke Postgres: placeholder ? -> %s (dan % literal -> %%)."""
    return sql.replace("%", "%%").replace("?", "%s")


class _PgCursor:
    """Meniru bagian sqlite3.Cursor yang dipakai aplikasi: lastrowid, rowcount, fetchone/fetchall."""

    def __init__(self, cur, lastrowid=None):
        self._cur, self.lastrowid, self.rowcount = cur, lastrowid, cur.rowcount

    def fetchone(self):
        return self._cur.fetchone() if self._cur.description else None

    def fetchall(self):
        return self._cur.fetchall() if self._cur.description else []

    def __iter__(self):
        return iter(self.fetchall())


class _PgConn:
    """Pembungkus koneksi di dalam satu transaksi, dengan antarmuka seperti sqlite3.Connection."""

    def __init__(self, conn):
        self._conn = conn

    def execute(self, sql, args=()):
        m = _INSERT_RE.match(sql)
        pk = PK.get(m.group(1).lower()) if m else None
        if pk and "RETURNING" not in sql.upper():
            sql = sql.rstrip().rstrip(";") + f" RETURNING {pk}"
        cur = self._conn.cursor()
        cur.execute(pg_sql(sql), tuple(args))
        last = None
        if pk:
            row = cur.fetchone()
            last = row[pk] if row else None
        return _PgCursor(cur, last)

    def executemany(self, sql, seq):
        cur = self._conn.cursor()
        cur.executemany(pg_sql(sql), [tuple(a) for a in seq])
        return _PgCursor(cur)


class _PgBackend:
    name = "postgres"

    def __init__(self, url: str):
        from psycopg.rows import dict_row
        from psycopg_pool import ConnectionPool

        # prepare_threshold=None: aman untuk pooler Supabase (mode transaction tidak mendukung prepared statement)
        self.pool = ConnectionPool(url, min_size=1, max_size=int(os.getenv("SIMANGGA_DB_POOL", 5)), open=True,
                                   kwargs={"autocommit": True, "row_factory": dict_row, "prepare_threshold": None},
                                   configure=lambda c: c.execute(f"SET search_path TO {PG_SCHEMA_NAME}, public"),
                                   check=ConnectionPool.check_connection, timeout=30)

    def init_schema(self):
        with self.pool.connection() as c:
            with c.transaction():
                c.execute(f"CREATE SCHEMA IF NOT EXISTS {PG_SCHEMA_NAME}")
                c.execute(f"SET search_path TO {PG_SCHEMA_NAME}, public")
                c.execute(PG_SCHEMA)
                for table, col, typ in MIGRATIONS:
                    c.execute(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {col} {typ.replace('REAL', 'DOUBLE PRECISION')}")

    @contextmanager
    def tx(self):
        with self.pool.connection() as c:
            with c.transaction():
                yield _PgConn(c)

    def q(self, sql, args=()):
        with self.pool.connection() as c:
            return [dict(r) for r in c.execute(pg_sql(sql), tuple(args)).fetchall()]


# ----------------------------------------------------------------------------- Supabase lewat HTTPS (RPC)
def sql_literal(v) -> str:
    """Nilai Python -> literal SQL Postgres yang aman (standard_conforming_strings = on)."""
    if v is None:
        return "NULL"
    if hasattr(v, "item") and not isinstance(v, (str, bytes)):  # skalar numpy
        v = v.item()
    if isinstance(v, bool):
        return "1" if v else "0"
    if isinstance(v, int):
        return f"({v})" if v < 0 else str(v)
    if isinstance(v, float):
        if v != v or v in (float("inf"), float("-inf")):
            return f"'{v}'::double precision".replace("inf", "Infinity").replace("nan", "NaN")
        return f"({v!r})" if v < 0 else repr(v)
    s = str(v)
    if "\x00" in s:
        raise ValueError("Teks berisi karakter NUL")
    return "'" + s.replace("'", "''") + "'"


def bind(sql: str, args=()) -> str:
    """Ganti setiap placeholder ? dengan literal (satu lintasan, jadi isi nilai tidak pernah diproses ulang)."""
    parts = sql.split("?")
    args = list(args)
    if len(parts) - 1 != len(args):
        raise ValueError(f"Jumlah parameter tidak cocok: {len(parts) - 1} placeholder, {len(args)} nilai")
    out = [parts[0]]
    for a, rest in zip(args, parts[1:]):
        out.append(sql_literal(a))
        out.append(rest)
    return "".join(out)


class _RestCursor:
    def __init__(self, rows, rowcount, lastrowid=None):
        self._rows, self.rowcount, self.lastrowid = rows, rowcount, lastrowid

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def fetchall(self):
        return self._rows

    def __iter__(self):
        return iter(self._rows)


class _RestConn:
    def __init__(self, backend):
        self.b = backend

    def execute(self, sql, args=()):
        m = _INSERT_RE.match(sql)
        pk = PK.get(m.group(1).lower()) if m else None
        if pk and "RETURNING" not in sql.upper():
            sql = sql.rstrip().rstrip(";") + f" RETURNING {pk}"
        rows, n = self.b.run(bind(sql, args))
        return _RestCursor(rows, n, rows[0][pk] if pk and rows else None)

    def executemany(self, sql, seq):
        n = 0
        for a in seq:
            n += self.execute(sql, a).rowcount or 0
        return _RestCursor([], n)


class _RestBackend:
    """Kirim SQL ke fungsi public.simangga_sql di Supabase lewat REST (HTTPS).
    Catatan: setiap perintah dijalankan sendiri-sendiri (tidak ada transaksi lintas perintah)."""
    name = "supabase"

    def __init__(self, url: str, key: str):
        import httpx

        self.endpoint = f"{url.rstrip('/')}/rest/v1/rpc/simangga_sql"
        headers = {"apikey": key, "Content-Type": "application/json"}
        if not key.startswith("sb_"):  # kunci lama (JWT service_role) juga dikirim sebagai Bearer
            headers["Authorization"] = f"Bearer {key}"
        self.http = httpx.Client(timeout=30, headers=headers)

    def run(self, sql: str):
        for attempt in range(3):
            try:
                r = self.http.post(self.endpoint, json={"q": sql})
                break
            except Exception:  # koneksi putus sesaat: coba lagi
                if attempt == 2:
                    raise
        if r.status_code == 404:
            raise RuntimeError("Fungsi simangga_sql belum ada di Supabase. Jalankan supabase/setup.sql di SQL Editor.")
        if r.status_code >= 400:
            try:
                msg = r.json().get("message", r.text)
            except Exception:
                msg = r.text
            raise RuntimeError(f"Supabase menolak query ({r.status_code}): {msg}")
        d = r.json()
        return d.get("rows") or [], d.get("rowcount", 0)

    def init_schema(self):
        for stmt in PG_SCHEMA.split(";"):
            if stmt.strip():
                self.run(stmt.strip())
        for table, col, typ in MIGRATIONS:
            self.run(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {col} {typ.replace('REAL', 'DOUBLE PRECISION')}")

    @contextmanager
    def tx(self):
        yield _RestConn(self)

    def q(self, sql, args=()):
        return self.run(bind(sql, args))[0]
