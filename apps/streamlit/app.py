"""SIMANGGA – antarmuka Streamlit (Lampiran A: Frontend Streamlit).

Lapisan UI ini hanya memanggil API Layanan (FastAPI) sesuai arsitektur Proposal 4.1:
UI → API Layanan → Agent Controller → Validator / Model / Decision Engine.

Jalankan API dulu:   uvicorn apps.api.main:app --port 8000
Lalu UI:             streamlit run apps/streamlit/app.py
"""
import os
import time

import requests
import streamlit as st

API = os.getenv("SIMANGGA_API", "http://localhost:8000/api/v1")
KELAS = ["Sangat Mentah", "Mentah", "Mengkal", "Matang", "Sangat Matang"]
WARNA = ["#3f7a34", "#7fa43a", "#c6c13a", "#f2a31b", "#e0621f"]
STATUS = {"DITERIMA": "Diterima", "RAGU": "Ragu", "PERLU_FOTO_ULANG": "Perlu foto ulang", "MENUNGGU_FOTO": "Belum selesai"}
LOGO = os.path.join(os.path.dirname(__file__), "static", "logo.svg")

st.set_page_config(page_title="SIMANGGA – Pendeteksi Kematangan Mangga", page_icon=LOGO, layout="wide")

# ----------------------------------------------------------------------------- gaya
st.markdown("""
<style>
@font-face { font-family: "Bricolage Grotesque"; src: url("app/static/bricolage.woff2") format("woff2"); font-weight: 200 800; }
@font-face { font-family: "Figtree"; src: url("app/static/figtree.woff2") format("woff2"); font-weight: 300 900; }
html, body, .stApp, .stMarkdown, button, input, textarea, select, label, p { font-family: "Figtree", system-ui, sans-serif; }
[data-testid="stIconMaterial"], .material-symbols-rounded { font-family: "Material Symbols Rounded" !important; }
h1, h2, h3, h4 { font-family: "Bricolage Grotesque", system-ui, sans-serif !important; letter-spacing: -.01em; color: #18241c; }
h1 { font-weight: 800 !important; }
[data-testid="stSidebar"] { background: #173d2a; }
[data-testid="stSidebar"] * { color: #dbe7dc; }
[data-testid="stSidebar"] a[aria-current="page"], [data-testid="stSidebarNav"] a:hover { background: rgba(255,255,255,.10); border-radius: 10px; }
[data-testid="stSidebar"] .stButton button { background: transparent; border: 1px solid rgba(255,255,255,.25); color: #fff; }
.block-container { padding-top: 2.2rem; max-width: 1200px; }
.stButton button[kind="primary"] { background: #173d2a; border: 0; border-radius: 999px; padding: .5rem 1.2rem; font-weight: 650; }
.stButton button[kind="secondary"], .stDownloadButton button { border-radius: 999px; font-weight: 600; }
[data-testid="stMetric"] { background: #fff; border: 1px solid #dfe5d8; border-radius: 14px; padding: 14px 16px; }
[data-testid="stMetricValue"] { font-family: "Bricolage Grotesque", sans-serif; font-weight: 700; }
.sm-hero { background:#173d2a; color:#dfeadf; border-radius:24px; padding:26px 28px; margin-bottom:18px; }
.sm-hero h2 { color:#fff !important; margin:0 0 6px; font-size:34px; }
.sm-hero p { color:#b6cbb9; margin:0 0 18px; max-width:56ch; }
.sm-scale { position:relative; padding-top:28px; margin:8px 0 4px; }
.sm-bar { height:14px; border-radius:999px; background:linear-gradient(90deg,#3f7a34,#7fa43a 25%,#c6c13a 50%,#f2a31b 75%,#e0621f); }
.sm-ticks { display:grid; grid-template-columns:repeat(5,1fr); text-align:center; font-size:12.5px; color:#5d6b60; margin-top:6px; }
.sm-ticks b { color:#18241c; }
.sm-hero .sm-ticks { color:#b6cbb9; }
.sm-pin { position:absolute; top:0; transform:translateX(-50%); width:24px; height:24px; border-radius:50%; background:#fff; border:4px solid #173d2a; box-shadow:0 4px 12px rgba(23,61,42,.3); }
.sm-range { position:absolute; top:28px; height:14px; border-radius:999px; box-shadow:0 0 0 3px #173d2a inset; }
.sm-card { background:#fff; border-radius:22px; padding:22px 24px; box-shadow:0 10px 30px -18px rgba(23,61,42,.35); border:1px solid #eef2e9; }
.sm-status { display:inline-block; font-weight:700; font-size:13px; padding:4px 11px; border-radius:999px; }
.sm-DITERIMA { background:#e3f1e6; color:#2f7d4f; } .sm-RAGU { background:#efe9f5; color:#5e4c76; }
.sm-PERLU_FOTO_ULANG, .sm-MENUNGGU_FOTO { background:#fff1d6; color:#b7791f; }
.sm-label { font-family:"Bricolage Grotesque",sans-serif; font-weight:800; font-size:50px; line-height:1; margin:12px 0 6px; letter-spacing:-.03em; }
.sm-prob { display:grid; grid-template-columns:118px 1fr 52px; gap:12px; align-items:center; font-size:14px; margin:6px 0; }
.sm-prob .t { height:10px; border-radius:10px; background:#eef2e9; overflow:hidden; } .sm-prob .t i { display:block; height:100%; border-radius:10px; }
.sm-prob .v { text-align:right; font-variant-numeric:tabular-nums; }
.sm-rec { display:flex; gap:14px; padding:14px 16px; border-radius:16px; background:#f5f7f0; margin:14px 0; }
.sm-rec .dot { width:14px; height:14px; border-radius:50%; margin-top:5px; flex:none; }
.sm-rec p { margin:2px 0 0; color:#5d6b60; font-size:14.5px; }
.sm-muted { color:#5d6b60; font-size:13.5px; }
.sm-mango { display:inline-block; width:12px; height:15px; border-radius:52% 48% 46% 54% / 60% 58% 42% 40%; margin-right:6px; vertical-align:-2px; }
</style>
""", unsafe_allow_html=True)


# ----------------------------------------------------------------------------- API
class ApiError(Exception):
    pass


def call(method, path, **kw):
    h = kw.pop("headers", {})
    if st.session_state.get("token"):
        h["Authorization"] = "Bearer " + st.session_state.token
    try:
        r = requests.request(method, API + path, headers=h, timeout=60, **kw)
    except requests.ConnectionError:
        raise ApiError("API SIMANGGA belum berjalan. Jalankan dulu: uvicorn apps.api.main:app --port 8000")
    if r.status_code == 401 and not path.startswith("/auth/"):
        st.session_state.pop("token", None); st.session_state.pop("user", None)
        raise ApiError("Sesi berakhir, silakan masuk kembali.")
    if not r.ok:
        try:
            d = r.json().get("detail")
            d = ", ".join(x.get("msg", "") for x in d) if isinstance(d, list) else d
        except Exception:
            d = r.text[:200]
        raise ApiError(d or f"Permintaan gagal ({r.status_code})")
    return r.json() if "json" in r.headers.get("content-type", "") else r.content


def safe(fn, *a, **kw):
    try:
        return fn(*a, **kw)
    except ApiError as e:
        st.error(str(e))
        st.stop()


@st.cache_data(ttl=600, show_spinner=False)
def image_bytes(url, token):
    r = requests.get(API.rsplit("/api/v1", 1)[0] + url, headers={"Authorization": "Bearer " + token}, timeout=30)
    return r.content if r.ok else None


def lazy(path, **params):
    """Unduhan ditunda (dijalankan di luar konteks skrip), jadi token ditangkap di sini."""
    token = st.session_state.token

    def run():
        r = requests.get(API + path, params=params, headers={"Authorization": "Bearer " + token}, timeout=60)
        r.raise_for_status()
        return r.content
    return run


def img(url):
    return image_bytes(url, st.session_state.token) if url else None


def pct(v, d=0):
    return "–" if v is None else f"{v * 100:.{d}f}%"


def label_of(r):
    if r["status"] == "DITERIMA":
        return KELAS[r["kelas_akhir"]]
    if r["status"] == "RAGU":
        return f"Ragu: {KELAS[r['kelas_teratas']]} / {KELAS[r['kelas_kedua']]}"
    return "Belum selesai"


def scale_html(pin=None, rng=None, on=(), dark=False):
    s = '<div class="sm-scale">'
    if pin is not None:
        s += f'<div class="sm-pin" style="left:{pin}%"></div>'
    s += '<div class="sm-bar"></div>'
    if rng:
        a, b = rng
        s += f'<div class="sm-range" style="left:{a * 20 + 1}%;width:{(b - a + 1) * 20 - 2}%"></div>'
    s += '<div class="sm-ticks">' + "".join(f"<b>{k}</b>" if i in on else f"<span>{k}</span>" for i, k in enumerate(KELAS)) + "</div></div>"
    return s


# ----------------------------------------------------------------------------- login
def page_login():
    left, right = st.columns([1.1, 1], gap="large")
    with left:
        st.markdown(f"""<div class="sm-hero" style="min-height:440px">
            <h2 style="font-size:46px;line-height:1.05">Tahu kapan mangga siap, dari satu foto.</h2>
            <p>Agen cerdas yang menilai lima tingkat kematangan dari kulit buah, meminta foto lain saat belum yakin,
            dan memberi saran tindak lanjut.</p>{scale_html()}
            <p style="margin-top:40px;font-size:13px;color:#86a38d">Proyek Agen Cerdas – Informatika, Universitas Bhayangkara Jakarta Raya</p></div>""",
                    unsafe_allow_html=True)
    with right:
        st.markdown("### Masuk ke SIMANGGA")
        t1, t2 = st.tabs(["Masuk", "Daftar"])
        with t1:
            with st.form("login"):
                u = st.text_input("Nama pengguna")
                p = st.text_input("Kata sandi", type="password")
                if st.form_submit_button("Masuk", type="primary", use_container_width=True):
                    try:
                        r = call("POST", "/auth/login", json={"username": u.strip(), "password": p})
                        st.session_state.token, st.session_state.user = r["token"], r["user"]
                        st.rerun()
                    except ApiError as e:
                        st.error(str(e))
            st.caption("Akun admin bawaan: **admin / admin123**. Ganti sebelum dipakai orang lain.")
        with t2:
            with st.form("register"):
                n = st.text_input("Nama lengkap")
                u = st.text_input("Nama pengguna", help="3–32 huruf, angka, titik, atau garis bawah")
                p = st.text_input("Kata sandi", type="password", help="Minimal 6 karakter")
                if st.form_submit_button("Buat akun", type="primary", use_container_width=True):
                    try:
                        r = call("POST", "/auth/register", json={"username": u.strip(), "nama": n.strip(), "password": p})
                        st.session_state.token, st.session_state.user = r["token"], r["user"]
                        st.rerun()
                    except ApiError as e:
                        st.error("Nama pengguna 3–32 huruf/angka, kata sandi minimal 6 karakter, nama minimal 2 huruf."
                                 if "pattern" in str(e) or "least" in str(e) else str(e))


# ----------------------------------------------------------------------------- beranda
def page_home():
    s = safe(call, "GET", "/stats")
    h = safe(call, "GET", "/history", params={"limit": 6})
    nama = st.session_state.user["nama"].split(" ")[0]
    st.markdown(f"""<div class="sm-hero"><h2>Halo, {nama}.</h2>
        <p>Foto satu mangga utuh dan agen akan menilai tingkat kematangannya. Jika belum yakin, agen meminta foto
        dari sisi lain, paling banyak 3 foto.</p>{scale_html()}</div>""", unsafe_allow_html=True)
    if st.button("📷  Pindai mangga", type="primary"):
        st.switch_page(PAGES["pindai"])
    c = st.columns(4)
    c[0].metric("Total pemindaian", s["total"])
    c[1].metric("Hasil diterima", s["per_status"].get("DITERIMA", 0))
    c[2].metric("Ditandai ragu", s["per_status"].get("RAGU", 0))
    c[3].metric("Lot tercatat", s["lot"])
    a, b = st.columns(2, gap="large")
    with a:
        st.subheader("Sebaran kematangan")
        if sum(s["per_kelas"]):
            import pandas as pd
            df = pd.DataFrame({"Tingkat": KELAS, "Jumlah": s["per_kelas"], "warna": WARNA})
            st.bar_chart(df, x="Tingkat", y="Jumlah", color="warna", horizontal=False, height=260)
        else:
            st.info("Belum ada hasil. Sebaran akan muncul setelah pemindaian pertama.")
    with b:
        st.subheader("Terakhir dipindai")
        if not h["items"]:
            st.info("Belum ada pemindaian. Mulai dengan memotret satu buah mangga.")
        for r in h["items"]:
            history_row(r)


def history_row(r):
    with st.container(border=True):
        c1, c2, c3 = st.columns([1, 4, 1.4], vertical_alignment="center")
        im = img(r.get("thumb_url"))
        if im:
            c1.image(im, width=64)
        sw = f'<span class="sm-mango" style="background:{WARNA[r["kelas_akhir"]]}"></span>' if r["status"] == "DITERIMA" else ""
        c2.markdown(f"{sw}**{label_of(r)}**<br><span class='sm-muted'>{r['waktu'].replace('T', ' ')[:16]}"
                    f"{' – lot ' + r['lot_nama'] if r.get('lot_nama') else ''}"
                    f"{' – keyakinan ' + pct(r['p_maks']) if r.get('p_maks') is not None else ''}</span>", unsafe_allow_html=True)
        c3.markdown(f'<span class="sm-status sm-{r["status"]}">{STATUS[r["status"]]}</span>', unsafe_allow_html=True)
        if c3.button("Detail", key=f"d{r['scan_id']}"):
            st.session_state.detail_id = r["scan_id"]
            st.switch_page(PAGES["riwayat"])


# ----------------------------------------------------------------------------- hasil
def result_card(r, key):
    p = r["probs"]
    ragu = r["status"] == "RAGU"
    order = sorted(range(5), key=lambda i: -p[i])
    exp_idx = sum(v * i for i, v in enumerate(p)) / 4 * 100
    a, b = sorted([r["kelas_teratas"], r["kelas_kedua"]])
    on = range(a, b + 1) if ragu else [r["kelas_akhir"]]
    color = "#5e4c76" if ragu else ("#8f8a17" if r["kelas_akhir"] == 2 else WARNA[r["kelas_akhir"]])
    sub = (f"Dua kemungkinan teratas: {KELAS[order[0]]} {pct(p[order[0]])} dan {KELAS[order[1]]} {pct(p[order[1]])}."
           if ragu else f"Keyakinan {pct(r['p_maks'])} dari {r['jumlah_foto']} foto.")
    rec = r["rekomendasi"]
    probs = "".join(f'<div class="sm-prob"><span style="{"font-weight:700" if i == r["kelas_teratas"] else ""}">{KELAS[i]}</span>'
                    f'<div class="t"><i style="width:{v * 100}%;background:{WARNA[i]}"></i></div><span class="v">{pct(v, 1)}</span></div>'
                    for i, v in enumerate(p))
    st.markdown(f"""<div class="sm-card">
        <span class="sm-status sm-{r['status']}">{STATUS[r['status']]}</span>
        <div class="sm-label" style="color:{color};{'font-size:34px' if ragu else ''}">{r['label']}</div>
        <div class="sm-muted" style="font-size:15px">{sub}</div>
        {scale_html(None if ragu else exp_idx, (a, b) if ragu else None, on)}
        <div class="sm-rec"><span class="dot" style="background:{'#8a7a9e' if ragu else WARNA[r['kelas_akhir']]}"></span>
          <div><b>{rec['judul']}</b><p>{rec['saran']}</p></div></div>
        <b>Probabilitas tiap tingkat</b> <span class="sm-muted">({'rata-rata ' + str(r['jumlah_foto']) + ' foto' if r['jumlah_foto'] > 1 else '1 foto'})</span>
        {probs}
        <p class="sm-muted" style="margin-top:12px">p1 <b>{pct(r['p_maks'], 1)}</b> (ambang {pct(r['tau'])}) – margin <b>{pct(r['margin'], 1)}</b>
        (ambang {pct(r['delta'])}) – model <b>{r['versi_model']}</b></p>
        <p class="sm-muted" style="font-size:12.5px">{r['disclaimer']}</p></div>""", unsafe_allow_html=True)

    fotos = [f for f in r["foto"] if f["valid"]]
    opts = {"Foto asli": "url", "Yang dilihat model": "input_url", "Area penentu (Grad-CAM)": "cam_url"}
    if not any(f.get("input_url") for f in fotos):
        opts.pop("Yang dilihat model")
    view = st.segmented_control("Tampilan foto", list(opts), default="Foto asli", key=f"view{key}")
    note = {"input_url": "Model hanya melihat kulit buah: latar dan tangan dihapus otomatis sebelum klasifikasi.",
            "cam_url": "Warna merah–kuning menandai bagian kulit yang paling memengaruhi keputusan model."}.get(opts.get(view or "Foto asli"))
    if note:
        st.caption(note)
    if any(f.get("ood") for f in fotos):
        st.warning("Sebagian foto berbeda dari foto-foto data latih (latar, cahaya, atau varietas), jadi agen lebih berhati-hati.")
    cols = st.columns(max(3, len(fotos)))
    for i, f in enumerate(fotos):
        im = img(f.get(opts.get(view or "Foto asli")) or f["url"])
        if im:
            cols[i].image(im, caption=f"Foto {i + 1} – {KELAS[f['probs'].index(max(f['probs']))]}"
                          + (" – beda dari data latih" if f.get("ood") else ""), use_container_width=True)
        if cols[i].button("🗑 Hapus foto ini", key=f"del{key}{f['image_id']}", use_container_width=True):
            delete_photo(r["scan_id"], f["image_id"])
    feedback_box(r, key)


def delete_photo(scan_id, image_id):
    """Hapus satu foto; agen menilai ulang dari foto tersisa (atau meminta foto baru)."""
    try:
        r = call("DELETE", f"/scan/{scan_id}/photo/{image_id}")
    except ApiError as e:
        st.error(str(e)); return
    if st.session_state.get("scan") and st.session_state.scan["scan_id"] == scan_id:
        if r.get("scan_dihapus"):  # foto terakhir: pemindaian & hasilnya sudah dihapus di server
            reset_scan()
            st.toast("Foto dihapus", icon="🗑")
            st.rerun()
        st.session_state.scan = r
        # Buang foto itu beserta balasan analisis agen sesudahnya (sampai foto berikutnya).
        chat, skip = [], False
        for c in st.session_state.chat:
            if c[0] == "me":
                skip = len(c) > 3 and c[3] == image_id
            if not skip:
                chat.append(c)
        st.session_state.chat = chat
        st.session_state.chat.append(("agent", r["agent"]["pesan"], "warn" if r["jumlah_foto"] else ""))
        st.session_state.upkey += 1
    elif r.get("scan_dihapus"):
        st.session_state.pop("detail_id", None)
    st.toast("Foto dihapus", icon="🗑")
    st.rerun()


def feedback_box(r, key):
    st.markdown("---")
    f = r.get("feedback")
    edit = st.session_state.get(f"edit{key}", False)
    if f and not edit:
        what = "Anda mengonfirmasi hasil ini benar." if f["jenis"] == "benar" else f"Anda mengoreksi menjadi **{KELAS[f['kelas_benar']]}**."
        st.success(f"Terima kasih. {what} Status tinjauan admin: **{f['status_tinjauan']}**.")
        if st.button("Ubah umpan balik", key=f"ub{key}"):
            st.session_state[f"edit{key}"] = True; st.rerun()
        return
    if r["status"] == "DITERIMA" and not st.session_state.get(f"koreksi{key}") and not edit:
        st.markdown("**Apakah hasil ini sesuai?**  \n<span class='sm-muted'>Umpan balik ditinjau admin lalu dipakai untuk melatih ulang agen.</span>",
                    unsafe_allow_html=True)
        c1, c2, _ = st.columns([1.2, 1.4, 2.4])
        if c1.button("✓ Ya, sesuai", type="primary", key=f"ok{key}"):
            send_feedback(r, key, {"jenis": "benar"})
        if c2.button("✎ Tidak, koreksi", key=f"no{key}"):
            st.session_state[f"koreksi{key}"] = True; st.rerun()
        return
    st.markdown("**" + ("Bantu agen: menurut Anda, tingkat kematangannya apa?" if r["status"] == "RAGU"
                        else "Pilih tingkat kematangan yang benar") + "**")
    with st.form(f"fb{key}"):
        k = st.radio("Tingkat kematangan", KELAS, horizontal=True, index=None, label_visibility="collapsed")
        st.caption("Seberapa membantu agen ini?")
        stars = st.feedback("stars", key=f"st{key}")
        note = st.text_area("Catatan (opsional)", placeholder="Misalnya: aroma sudah harum, kulit agak lembek.", max_chars=500)
        if st.form_submit_button("Kirim koreksi", type="primary"):
            if k is None:
                st.warning("Pilih salah satu tingkat kematangan.")
            else:
                ki = KELAS.index(k)
                jenis = "benar" if r["status"] == "DITERIMA" and ki == r["kelas_akhir"] else "koreksi"
                send_feedback(r, key, {"jenis": jenis, "kelas_benar": ki, "rating": (stars + 1) if stars is not None else None,
                                       "catatan": note.strip() or None})


def send_feedback(r, key, body):
    try:
        nr = call("POST", f"/scan/{r['scan_id']}/correction", json=body)
        r.update(nr)
        for k in (f"edit{key}", f"koreksi{key}"):
            st.session_state.pop(k, None)
        st.toast("Hasil dikonfirmasi" if body["jenis"] == "benar" else "Koreksi terkirim", icon="✅")
        st.rerun()
    except ApiError as e:
        st.error(str(e))


# ----------------------------------------------------------------------------- pindai
def reset_scan():
    st.session_state.scan = None
    st.session_state.chat = [("agent", "Halo! Kirim foto satu buah mangga. Saya akan menilai kematangannya dari warna "
                                       "dan pola kulit, lalu memberi saran.", "")]
    st.session_state.upkey = st.session_state.get("upkey", 0) + 1


def page_scan():
    if "chat" not in st.session_state:
        reset_scan()
    scan = st.session_state.scan
    done = bool(scan and scan["selesai"])
    n = scan["jumlah_foto"] if scan else 0
    st.title("Pindai mangga")
    st.caption("Satu foto, satu buah utuh. Agen akan meminta foto sisi lain bila belum yakin (maks. 3 foto).")
    step = 3 if done else 1
    st.markdown(" → ".join(f"**{i}. {t}**" if i == step else f"<span class='sm-muted'>{i}. {t}</span>"
                           for i, t in enumerate(["Ambil foto", "Analisis", "Hasil"], 1)), unsafe_allow_html=True)

    left, right = st.columns([1, 1.05], gap="large")
    with left:
        lots = safe(call, "GET", "/lots")
        opts = {"Tanpa lot": None} | {l["nama"]: l["lot_id"] for l in lots}
        lot_name = st.selectbox("Masukkan ke lot (opsional)", list(opts), disabled=scan is not None)
        if not done:
            st.markdown(f"**Foto {n + 1} dari 3**" + (" – foto sisi lain dari buah yang sama" if n else ""))
            t_up, t_cam = st.tabs(["Unggah foto", "Kamera"])
            k = st.session_state.upkey
            with t_up:
                up = st.file_uploader("Pilih foto JPG/PNG", type=["jpg", "jpeg", "png"], key=f"up{k}")
            with t_cam:
                cam = st.camera_input("Arahkan kamera ke satu buah mangga", key=f"cam{k}")
            f = up or cam
            if f is not None:
                data = f.getvalue()
                me_entry = ["me", "", data, None]
                st.session_state.chat.append(me_entry)
                with st.spinner("Menganalisis kulit buah…"):
                    try:
                        files = {"image": (f.name or "foto.jpg", data, f.type or "image/jpeg")}
                        if scan is None:
                            r = call("POST", "/scan", files=files, data={"lot_id": opts[lot_name]} if opts[lot_name] else {})
                        else:
                            r = call("POST", f"/scan/{scan['scan_id']}/photo", files=files)
                        st.session_state.scan = r
                        if r["foto"] and r["foto"][-1]["valid"]:
                            me_entry[3] = r["foto"][-1]["image_id"]
                        a = r.get("agent", {})
                        tone = {"TOLAK_FOTO": "bad", "MINTA_FOTO_ULANG": "warn", "TANDAI_RAGU": "warn"}.get(a.get("aksi"), "")
                        msg = a.get("pesan", "")
                        if a.get("tips"):
                            msg += "\n\n" + "\n".join("- " + t for t in a["tips"])
                        if a.get("aksi") == "TOLAK_FOTO":
                            msg += "\n\n_Foto ini tidak dihitung. Silakan kirim ulang._"
                        st.session_state.chat.append(("agent", msg, tone))
                    except ApiError as e:
                        st.session_state.chat.append(("agent", str(e), "bad"))
                st.session_state.upkey += 1
                st.rerun()
            with st.expander("Tips memotret"):
                st.markdown("- Satu buah utuh di tengah, isi 60–80% foto\n- Cahaya siang yang merata, tanpa lampu kilat\n"
                            "- Hindari bayangan tangan dan latar yang terlalu gelap")
        else:
            st.success(f"Selesai: {scan['jumlah_foto']} foto dianalisis.")
            if st.button("📷  Pindai buah berikutnya", type="primary"):
                reset_scan(); st.rerun()
    with right:
        for i, entry in enumerate(st.session_state.chat):
            role, text, extra = entry[0], entry[1], entry[2]
            if role == "me":
                with st.chat_message("user", avatar="🧑‍🌾"):
                    st.image(extra, width=150)
                    if len(entry) > 3 and entry[3] and not done:
                        if st.button("🗑 Hapus foto ini", key=f"cdel{i}"):
                            delete_photo(scan["scan_id"], entry[3])
            else:
                with st.chat_message("assistant", avatar=LOGO):
                    if extra == "bad":
                        st.error(text)
                    elif extra == "warn":
                        st.warning(text)
                    else:
                        st.markdown(text)
        if scan and not done and scan.get("probs"):
            with st.chat_message("assistant", avatar=LOGO):
                st.markdown("".join(f'<div class="sm-prob"><span>{KELAS[i]}</span><div class="t"><i style="width:{v * 100}%;'
                                    f'background:{WARNA[i]}"></i></div><span class="v">{pct(v)}</span></div>'
                                    for i, v in enumerate(scan["probs"])), unsafe_allow_html=True)
        if done:
            result_card(scan, f"s{scan['scan_id']}")


# ----------------------------------------------------------------------------- riwayat
def page_history():
    if st.session_state.get("detail_id"):
        sid = st.session_state.detail_id
        if st.button("← Kembali ke riwayat"):
            st.session_state.detail_id = None; st.rerun()
        r = safe(call, "GET", f"/scan/{sid}")
        st.title(f"Pemindaian #{sid}")
        st.caption(r["waktu"].replace("T", " ") + (f" – lot {r['lot_nama']}" if r.get("lot_nama") else ""))
        if r["selesai"]:
            result_card(r, f"h{sid}")
        else:
            st.warning(f"Pemindaian belum selesai: {r['jumlah_foto']} dari {r['maks_foto']} foto sudah dianalisis.")
            if st.button("📷 Lanjutkan pemindaian ini", type="primary"):
                st.session_state.scan = r
                st.session_state.chat = [("agent", f"Melanjutkan pemindaian #{sid}. Kirim foto berikutnya.", "")]
                st.session_state.upkey = st.session_state.get("upkey", 0) + 1
                st.session_state.detail_id = None
                st.switch_page(PAGES["pindai"])
        rej = [f for f in r["foto"] if not f["valid"]]
        if rej:
            st.caption(f"{len(rej)} foto ditolak validator: " + "; ".join(" ".join(f["alasan"]) for f in rej))
        with st.popover("🗑 Hapus pemindaian"):
            st.write("Foto dan hasil analisis akan dihapus permanen dari server.")
            if st.button("Ya, hapus", type="primary"):
                safe(call, "DELETE", f"/scan/{sid}")
                st.session_state.detail_id = None
                st.toast("Pemindaian dihapus"); st.rerun()
        return
    st.title("Riwayat pemindaian")
    lots = safe(call, "GET", "/lots")
    c = st.columns(5)
    rng = c[0].date_input("Rentang tanggal", value=(), format="DD/MM/YYYY")
    lot = c[1].selectbox("Lot", ["Semua lot"] + [l["nama"] for l in lots])
    stat = c[2].selectbox("Status", ["Semua status", "Diterima", "Ragu", "Perlu foto ulang"])
    kel = c[3].selectbox("Kematangan", ["Semua"] + KELAS)
    page = c[4].number_input("Halaman", min_value=1, value=1)
    q = {"limit": 20, "offset": (page - 1) * 20}
    if len(rng) == 2:
        q["dari"], q["sampai"] = rng[0].isoformat(), rng[1].isoformat()
    if lot != "Semua lot":
        q["lot_id"] = next(l["lot_id"] for l in lots if l["nama"] == lot)
    if stat != "Semua status":
        q["status"] = {v: k for k, v in STATUS.items()}[stat]
    if kel != "Semua":
        q["kelas"] = KELAS.index(kel)
    d = safe(call, "GET", "/history", params=q)
    st.caption(f"{d['total']} pemindaian ditemukan")
    if not d["items"]:
        st.info("Belum ada pemindaian yang cocok.")
    for r in d["items"]:
        history_row(r)


# ----------------------------------------------------------------------------- lot
def page_lots():
    st.title("Lot & laporan")
    st.caption("Kelompokkan buah per panen, kiriman, atau keranjang, lalu unduh ringkasannya.")
    with st.expander("➕ Buat lot baru", expanded=False):
        with st.form("lot", clear_on_submit=True):
            nama = st.text_input("Nama lot", placeholder="Panen kebun A, 14 Des")
            lok = st.text_input("Lokasi (opsional)", placeholder="Gudang Bekasi")
            if st.form_submit_button("Buat lot", type="primary"):
                if not nama.strip():
                    st.warning("Isi nama lot.")
                else:
                    safe(call, "POST", "/lots", json={"nama": nama.strip(), "lokasi": lok.strip() or None})
                    st.toast("Lot dibuat"); st.rerun()
    lots = safe(call, "GET", "/lots")
    if not lots:
        st.info("Belum ada lot. Buat lot, lalu pilih lot itu saat memindai.")
    cols = st.columns(2, gap="medium")
    for i, l in enumerate(lots):
        s = l["ringkasan"]; tot = max(1, s["total"])
        parts = [(s["per_kelas"][k], WARNA[j]) for j, k in enumerate(KELAS)] + [(s["ragu"], "#8a7a9e"), (s["belum_selesai"], "#dfe5d8")]
        bar = "".join(f'<i style="display:block;height:100%;width:{n / tot * 100}%;background:{c}"></i>' for n, c in parts if n)
        legend = " &nbsp; ".join(f'<span class="sm-mango" style="background:{WARNA[j]}"></span>{k} {s["per_kelas"][k]}' for j, k in enumerate(KELAS))
        with cols[i % 2].container(border=True):
            st.markdown(f"### {l['nama']}\n<span class='sm-muted'>{l.get('lokasi') or 'Tanpa lokasi'} – dibuat {l['tanggal'][:10]}</span>",
                        unsafe_allow_html=True)
            st.markdown(f"**{s['total']} buah** <span class='sm-muted'>– {s['ragu']} ragu</span>"
                        f'<div style="display:flex;height:12px;border-radius:999px;overflow:hidden;background:#eef2e9;margin:6px 0 8px">{bar}</div>'
                        f"<span class='sm-muted' style='font-size:12.5px'>{legend}</span>", unsafe_allow_html=True)
            b1, b2, b3 = st.columns(3)
            safe_name = "".join(ch if ch.isalnum() else "_" for ch in l["nama"])[:40]
            b1.download_button("PDF", data=lazy(f"/lots/{l['lot_id']}/report", format="pdf"),
                               file_name=f"laporan_{safe_name}.pdf", mime="application/pdf", key=f"pdf{l['lot_id']}", use_container_width=True)
            b2.download_button("CSV", data=lazy(f"/lots/{l['lot_id']}/report", format="csv"),
                               file_name=f"laporan_{safe_name}.csv", mime="text/csv", key=f"csv{l['lot_id']}", use_container_width=True)
            with b3.popover("Hapus", use_container_width=True):
                st.write("Riwayat pemindaian di dalamnya tetap tersimpan tanpa lot.")
                if st.button("Ya, hapus lot", key=f"del{l['lot_id']}", type="primary"):
                    safe(call, "DELETE", f"/lots/{l['lot_id']}"); st.rerun()


# ----------------------------------------------------------------------------- panduan
def page_guide():
    cfg = safe(call, "GET", "/config")
    st.title("Panduan")
    c = st.columns(3)
    for col, (t, d) in zip(c, [("1. Satu buah utuh", "Letakkan satu mangga di tengah bingkai, isi sekitar 60–80% foto."),
                               ("2. Cahaya merata", "Gunakan cahaya siang tidak langsung. Hindari lampu kilat dan bayangan tangan."),
                               ("3. Sisi lain jika diminta", "Saat agen ragu, putar buah dan foto sisi lainnya. Hasil semua foto digabung.")]):
        with col.container(border=True):
            st.markdown(f"**{t}**\n\n<span class='sm-muted'>{d}</span>", unsafe_allow_html=True)
    a, b = st.columns(2, gap="large")
    ciri = ["Hijau tua merata, keras.", "Hijau mulai terang, sedikit bintik, masih keras.", "Peralihan hijau ke kekuningan, mulai kenyal.",
            "Kuning kehijauan sampai kuning, harum, kenyal.", "Kuning tua/jingga, banyak bintik cokelat, lembek."]
    sar = ["Olahan mangga muda", "Simpan suhu ruang", "Kirim / simpan sebentar", "Jual / konsumsi", "Segera konsumsi / olah"]
    with a:
        st.subheader("Lima tingkat kematangan")
        for i, k in enumerate(KELAS):
            st.markdown(f'<span class="sm-mango" style="background:{WARNA[i]}"></span>**{k}** – <span class="sm-muted">{ciri[i]} Saran: {sar[i]}.</span>',
                        unsafe_allow_html=True)
    with b:
        st.subheader("Cara agen memutuskan")
        st.markdown(f"Model CNN MobileNetV2 menghitung probabilitas kelima tingkat. Hasil **diterima** bila probabilitas tertinggi "
                    f"≥ **{pct(cfg['tau'])}** dan selisih dengan tingkat kedua ≥ **{pct(cfg['delta'])}**. Jika belum, agen meminta foto "
                    f"sisi lain hingga **{cfg['maks_foto']} foto**; bila tetap belum yakin, hasil ditandai **Ragu**. Foto buram, "
                    f"terlalu gelap, atau terlalu terang ditolak dan tidak dihitung.\n\n"
                    "Sebelum dinilai, buah dipisahkan otomatis dari latar dan tangan. Foto berisi lebih dari satu buah atau buah "
                    "terbelah ditolak (RB-05). Foto yang sangat berbeda dari data latih tidak diberi hasil pasti.\n\n"
                    "**Batasan:** model dilatih dari mangga berkulit hijau (tipe harum manis/gadung). Untuk varietas berkulit "
                    f"kuning/merah, hasil bisa kurang tepat; kirim koreksi agar agen dilatih ulang.\n\nModel aktif: **{cfg['model_aktif']}**")


# ----------------------------------------------------------------------------- akun & SUS
def page_account():
    st.title("Akun & kuesioner")
    a, b = st.columns([1.3, 1], gap="large")
    with a:
        st.subheader("Kuesioner kemudahan penggunaan (SUS)")
        d = safe(call, "GET", "/sus/items")
        st.caption("Skala 1 = sangat tidak setuju, 5 = sangat setuju." + (f" Skor Anda sebelumnya: **{d['terakhir']['skor']}**." if d["terakhir"] else ""))
        if "sus_done" in st.session_state:
            st.success(f"Terima kasih! Skor SUS Anda **{st.session_state.pop('sus_done')}** dari 100. Formulir sudah dikosongkan.")
        with st.form("sus"):
            ans = [st.radio(f"{i + 1}. {q}", [1, 2, 3, 4, 5], index=None, horizontal=True, key=f"sus{i}") for i, q in enumerate(d["items"])]
            kom = st.text_area("Komentar (opsional)", max_chars=1000, key="sus_kom")
            if st.form_submit_button("Kirim kuesioner", type="primary"):
                if None in ans:
                    st.warning(f"Pernyataan nomor {ans.index(None) + 1} belum dijawab.")
                else:
                    r = safe(call, "POST", "/sus", json={"jawaban": ans, "komentar": kom.strip() or None})
                    # Kosongkan jawaban setelah terkirim (jawaban yang belum lengkap tetap dipertahankan).
                    for k in [f"sus{i}" for i in range(len(ans))] + ["sus_kom"]:
                        st.session_state.pop(k, None)
                    st.session_state.sus_done = r["skor"]
                    st.rerun()
    with b:
        st.subheader("Ubah kata sandi")
        with st.form("pw", clear_on_submit=True):
            old = st.text_input("Kata sandi lama", type="password")
            new = st.text_input("Kata sandi baru", type="password")
            new2 = st.text_input("Ulangi kata sandi baru", type="password")
            if st.form_submit_button("Simpan kata sandi", type="primary"):
                if new != new2:
                    st.warning("Kata sandi baru tidak sama.")
                elif len(new) < 6:
                    st.warning("Kata sandi baru minimal 6 karakter.")
                else:
                    try:
                        call("POST", "/auth/password", json={"lama": old, "baru": new}); st.success("Kata sandi diganti.")
                    except ApiError as e:
                        st.error(str(e))


# ----------------------------------------------------------------------------- admin
def page_admin():
    st.title("Panel admin")
    ov = safe(call, "GET", "/admin/overview")
    t = st.tabs(["Ringkasan", f"Tinjau koreksi ({ov['koreksi_menunggu']})", "Model & latih ulang", "Kuesioner SUS", "Log audit"])
    with t[0]:
        st_ = ov["per_status"]; tot = sum(st_.values())
        c = st.columns(4)
        c[0].metric("Pemindaian (semua pengguna)", tot)
        c[1].metric("Persentase diterima", pct(st_.get("DITERIMA", 0) / tot) if tot else "–")
        c[2].metric("Latensi P50 / P95", f"{ov['latency_p50'] or '–'} / {ov['latency_p95'] or '–'} ms")
        c[3].metric("Akun terdaftar", ov["pengguna"])
        c = st.columns(3)
        c[0].dataframe({"Status": [STATUS[s] for s in STATUS], "Jumlah": [st_.get(s, 0) for s in STATUS]}, hide_index=True, use_container_width=True)
        c[1].dataframe({"Umpan balik": ["Dikonfirmasi benar", "Dikoreksi", "Menunggu tinjauan"],
                        "Jumlah": [ov["umpan_balik"].get("benar", 0), ov["umpan_balik"].get("koreksi", 0), ov["koreksi_menunggu"]]},
                       hide_index=True, use_container_width=True)
        c[2].dataframe({"Item": ["Foto ditolak validator", "Model aktif"], "Nilai": [str(ov["foto_ditolak"]), ov["model_aktif"] or "–"]},
                       hide_index=True, use_container_width=True)
    with t[1]:
        a, b = st.columns([1, 2])
        status = a.selectbox("Status tinjauan", ["menunggu", "disetujui", "ditolak", "semua"])
        b.download_button("⬇ Unduh koreksi disetujui (ZIP per kelas)", data=lazy("/admin/corrections/export"),
                          file_name="koreksi_tertinjau.zip", mime="application/zip")
        d = safe(call, "GET", "/admin/corrections", params={"status": status})
        if not d["items"]:
            st.info("Tidak ada koreksi pada status ini.")
        for c in d["items"]:
            with st.container(border=True):
                x = st.columns([1, 2, 2, 2, 2], vertical_alignment="center")
                im = img(c.get("thumb_url"))
                if im:
                    x[0].image(im, width=70)
                hasil = KELAS[c["kelas_akhir"]] if c["scan_status"] == "DITERIMA" else f"Ragu ({KELAS[c['kelas_teratas']]})"
                x[1].markdown(f"Hasil agen: **{hasil}**<br><span class='sm-muted'>{pct(c['p_maks'])}</span>", unsafe_allow_html=True)
                x[2].markdown(f"Pengguna: **{KELAS[c['kelas_benar']]}**<br><span class='sm-muted'>{c['jenis']}"
                              f"{' – ' + '★' * c['rating'] if c.get('rating') else ''}</span>", unsafe_allow_html=True)
                x[3].markdown(f"<span class='sm-muted'>{c['username']}<br>{c.get('catatan') or ''}</span>", unsafe_allow_html=True)
                if c["status_tinjauan"] == "menunggu":
                    if x[4].button("Setujui", key=f"ap{c['correction_id']}", type="primary"):
                        safe(call, "POST", f"/admin/corrections/{c['correction_id']}/review", json={"keputusan": "disetujui"}); st.rerun()
                    if x[4].button("Tolak", key=f"rj{c['correction_id']}"):
                        safe(call, "POST", f"/admin/corrections/{c['correction_id']}/review", json={"keputusan": "ditolak"}); st.rerun()
                else:
                    x[4].markdown(f"**{c['status_tinjauan']}**")
    with t[2]:
        with st.container(border=True):
            st.markdown("**Latih ulang dari koreksi**  \n<span class='sm-muted'>Memakai koreksi yang sudah disetujui. Hasilnya versi baru "
                        "yang tidak aktif otomatis; bandingkan metriknya lalu aktifkan bila lebih baik.</span>", unsafe_allow_html=True)
            jobs = safe(call, "GET", "/jobs")
            if st.button("🔁 Latih ulang sekarang", type="primary"):
                try:
                    call("POST", "/models/retrain"); st.toast("Latih ulang dimulai"); time.sleep(1); st.rerun()
                except ApiError as e:
                    st.error(str(e))
            if jobs:
                j = jobs[0]; h = j.get("hasil")
                msg = f"**{j['pesan']}** – status {j['status']}"
                if h:
                    msg += (f" – {h['n_koreksi']} koreksi – macro-F1 uji {h['macro_f1_sebelum']:.3f} → {h['macro_f1']:.3f}"
                            f" – akurasi foto koreksi {pct(h['akurasi_koreksi_sebelum'])} → {pct(h['akurasi_koreksi_sesudah'])}")
                (st.info if j["status"] == "berjalan" else st.success if j["status"] == "selesai" else st.error)(msg)
                if j["status"] == "berjalan":
                    time.sleep(2); st.rerun()
        d = safe(call, "GET", "/models")
        for m in sorted(d["models"], key=lambda m: (not m["aktif"], m["versi"])):
            x = m["metrics"]; dec = x.get("decision") or {}
            with st.container(border=True):
                h1, h2 = st.columns([4, 1])
                h1.subheader(f"{m['versi']}{'  ✅ aktif' if m['aktif'] else ''}")
                h1.caption(f"{x.get('architecture')} – transfer learning ImageNet – {x.get('total_epochs')} epoch")
                if not m["aktif"] and h2.button("Aktifkan", key=f"act{m['versi']}", type="primary"):
                    safe(call, "POST", f"/models/{m['versi']}/activate"); st.toast("Model diaktifkan"); st.rerun()
                c = st.columns(4)
                c[0].metric("Macro-F1 uji (≥ 0,85)", f"{x['test_macro_f1']:.3f}")
                c[1].metric("Toleransi 1 kelas (≥ 95%)", pct(x["test_off_by_one_accuracy"], 1))
                c[2].metric(f"Akurasi diterima (vs {pct(dec.get('overall_accuracy'), 1)} semua)", pct(dec.get("accepted_accuracy"), 1))
                c[3].metric(f"Inferensi CPU P50 ({x.get('model_size_mb') or '–'} MB)", f"{x['latency_ms_p50']:.0f} ms" if x.get("latency_ms_p50") else "–")
                import pandas as pd
                cm = pd.DataFrame(x["confusion_matrix"], index=KELAS, columns=["S.Mentah", "Mentah", "Mengkal", "Matang", "S.Matang"])
                l, r_ = st.columns(2)
                l.markdown("**Matriks kebingungan** (baris = sebenarnya)")
                l.dataframe(cm.style.background_gradient(cmap="Greens"), use_container_width=True)
                r_.markdown("**Ringkasan evaluasi**")
                r_.dataframe({"Metrik": ["Akurasi uji", "ECE sebelum → sesudah", "TAU / DELTA", "Data uji diterima", "Baseline HSV+SVM (F1)"],
                              "Nilai": [pct(x["test_accuracy"], 1), f"{x['ece_before']:.3f} → {x['ece_after']:.3f} (T={x['temperature']:.2f})",
                                        f"{pct(x['tau'])} / {pct(x['delta'])}", pct(dec.get("accepted_fraction"), 1),
                                        f"{x['baseline_hsv_svm']['macro_f1']:.3f}" if x.get("baseline_hsv_svm") else "–"]}, hide_index=True, use_container_width=True)
                if x.get("robustness_background"):
                    st.markdown("**Uji ketahanan latar** (buah yang sama di latar berbeda)")
                    st.dataframe([{"Latar": k, "Akurasi": pct(v["accuracy"], 1), "Keyakinan rata-rata": pct(v["mean_conf"]),
                                   "Ditandai beda dari data latih": pct(v["ood_rate"], 1)} for k, v in x["robustness_background"].items()],
                                 hide_index=True, use_container_width=True)
                if x.get("retrained_from"):
                    st.caption(f"Dilatih ulang dari {x['retrained_from']} memakai {x['n_corrections']} koreksi. Akurasi foto koreksi "
                               f"{pct(x['corrections_accuracy_before'])} → {pct(x['corrections_accuracy_after'])}; akurasi uji asli "
                               f"{pct(x['test_accuracy_before'], 1)} → {pct(x['test_accuracy'], 1)}.")
                if x.get("resnet_comparison"):
                    st.markdown("**Perbandingan arsitektur** (backbone beku + kepala linear, data sama)")
                    st.dataframe([{"Model": c_["model"], "Akurasi uji": pct(c_["accuracy"], 1), "Macro-F1": f"{c_['macro_f1']:.3f}",
                                   "Parameter": c_["params"]} for c_ in x["resnet_comparison"]], hide_index=True, use_container_width=True)
                if m["plots"]:
                    pc = st.columns(len(m["plots"]))
                    for col, p in zip(pc, m["plots"]):
                        im = img(f"/api/v1/models/{m['versi']}/plots/{p}")
                        if im:
                            col.image(im, caption=p.replace(".png", "").replace("_", " "), use_container_width=True)
        if st.button("Pindai ulang folder model"):
            safe(call, "POST", "/models/rescan"); st.rerun()
    with t[3]:
        d = safe(call, "GET", "/admin/sus")
        c = st.columns(2)
        c[0].metric("Rata-rata skor SUS (target ≥ 70)", d["rata_rata"] if d["rata_rata"] is not None else "–")
        c[1].metric("Responden", d["n"])
        if d["n"]:
            st.dataframe({"Pernyataan": [f"{i + 1}. {q}" for i, q in enumerate(d["items"])], "Rata-rata": d["per_item"]},
                         hide_index=True, use_container_width=True)
            st.dataframe([{"Waktu": r["waktu"].replace("T", " "), "Pengguna": r["username"], "Skor": r["skor"], "Komentar": r["komentar"] or ""}
                          for r in d["respon"]], hide_index=True, use_container_width=True)
        else:
            st.info("Belum ada responden. Minta calon pengguna mengisi kuesioner di menu Akun & kuesioner.")
    with t[4]:
        rows = safe(call, "GET", "/audit", params={"limit": 200})
        st.dataframe([{"Waktu": r["waktu"].replace("T", " "), "Aktor": r["aktor"], "Event": r["jenis_event"],
                       "Detail": "" if r["metadata"] == "{}" else r["metadata"]} for r in rows],
                     hide_index=True, use_container_width=True, height=520)


# ----------------------------------------------------------------------------- navigasi
def logout():
    try:
        call("POST", "/auth/logout")
    except ApiError:
        pass
    for k in ("token", "user", "scan", "chat", "detail_id"):
        st.session_state.pop(k, None)
    st.rerun()


if not st.session_state.get("token"):
    st.navigation([st.Page(page_login, title="Masuk", icon="🔑")], position="hidden").run()
else:
    PAGES = {
        "beranda": st.Page(page_home, title="Beranda", icon="🏠", default=True, url_path="beranda"),
        "pindai": st.Page(page_scan, title="Pindai mangga", icon="📷", url_path="pindai"),
        "riwayat": st.Page(page_history, title="Riwayat", icon="🕘", url_path="riwayat"),
        "lot": st.Page(page_lots, title="Lot & laporan", icon="📦", url_path="lot"),
        "panduan": st.Page(page_guide, title="Panduan", icon="📖", url_path="panduan"),
        "akun": st.Page(page_account, title="Akun & kuesioner", icon="👤", url_path="akun"),
    }
    nav = {"Menu": list(PAGES.values())}
    if st.session_state.user["peran"] == "admin":
        PAGES["admin"] = st.Page(page_admin, title="Panel admin", icon="🛡️", url_path="admin")
        nav["Admin"] = [PAGES["admin"]]
    with st.sidebar:
        st.logo(LOGO, size="large")
    pg = st.navigation(nav)
    with st.sidebar:
        st.markdown("---")
        st.markdown(f"**{st.session_state.user['nama']}**  \n<span style='font-size:12px'>"
                    f"{'Admin' if st.session_state.user['peran'] == 'admin' else 'Pengguna'}</span>", unsafe_allow_html=True)
        if st.button("Keluar", use_container_width=True):
            logout()
    pg.run()
