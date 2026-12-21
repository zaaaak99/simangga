/* SIMANGGA — panel admin, halaman terpisah di /admin (vanilla JS, tanpa build step).
   Utilitas (api, ikon, modal, toast) di common.js; aplikasi pengguna di app.js. */
"use strict";

/* ---------- router ---------- */
function go(path) { if (location.hash !== "#" + path) location.hash = path; else render(); }
window.addEventListener("hashchange", render);

const TABS = [
  { k: "ringkasan", t: "Ringkasan", i: "home" },
  { k: "koreksi", t: "Tinjau koreksi", i: "edit" },
  { k: "model", t: "Model & latih ulang", i: "refresh" },
  { k: "sus", t: "Kuesioner SUS", i: "star" },
  { k: "audit", t: "Log audit", i: "history" },
];

function adminShell(tab, inner, pending = 0) {
  const u = state.user;
  const badge = (k) => (k === "koreksi" && pending ? `<span class="count">${pending}</span>` : "");
  const link = (x) => `<a href="#/${x.k}" class="${tab === x.k ? "on" : ""}">${ic(x.i)}<span>${x.t}</span>${badge(x.k)}</a>`;
  return `
  <div class="shell admin-shell">
    <aside class="side">
      <a class="brand" href="#/"><img src="/assets/logo.svg" alt=""><span>SIMANGGA<small>Panel admin</small></span></a>
      <nav class="nav" aria-label="Navigasi admin">
        ${TABS.map(link).join("")}
        <div class="group">Aplikasi</div>
        <a href="/" target="_blank" rel="noopener">${ic("camera")}<span>Buka aplikasi pengguna</span></a>
      </nav>
      <div class="side-foot">
        <div class="avatar">${esc(u.nama[0].toUpperCase())}</div>
        <div class="who"><b>${esc(u.nama)}</b><span>Admin</span></div>
        <button class="icon-btn" data-logout title="Keluar" aria-label="Keluar">${ic("logout")}</button>
      </div>
    </aside>
    <header class="topbar">
      <a class="brand" href="#/"><img src="/assets/logo.svg" alt="">Admin</a>
      <div><a class="icon-btn" href="/" target="_blank" rel="noopener" aria-label="Buka aplikasi pengguna">${ic("camera")}</a>
      <button class="icon-btn" data-logout aria-label="Keluar">${ic("logout")}</button></div>
    </header>
    <main class="main" id="main">${inner}</main>
    <nav class="tabbar" aria-label="Navigasi admin">
      ${TABS.map((x) => `<a href="#/${x.k}" class="${tab === x.k ? "on" : ""}">${ic(x.i)}${x.t.split(" ")[0]}</a>`).join("")}
    </nav>
  </div>`;
}

document.addEventListener("click", async (e) => {
  if (e.target.closest("[data-logout]")) {
    try { await api("/auth/logout", { method: "POST" }); } catch (_) {}
    state.user = null; go("/login");
  }
  const z = e.target.closest("[data-zoom]");
  if (z) zoom(z.dataset.zoom || z.src);
});

async function render() {
  const path = location.hash.slice(1) || "/";
  if (!state.cfg) { try { state.cfg = await api("/config"); KELAS = state.cfg.kelas; } catch (_) {} }
  if (!state.user && path !== "/login") {
    try { state.user = await api("/auth/me"); } catch (_) { return go("/login"); }
  }
  if (path === "/login") return state.user?.peran === "admin" ? go("/") : pageLogin();
  if (state.user.peran !== "admin") return pageNotAdmin();
  window.scrollTo(0, 0);
  const tab = path.split("/")[1] || "ringkasan";
  return pageAdmin(TABS.some((x) => x.k === tab) ? tab : "ringkasan");
}

/* ======================================================================= LOGIN ADMIN */
function pageLogin() {
  app.innerHTML = `
  <div class="auth admin-auth">
    <section class="auth-art">
      <a class="brand" href="#/login"><img src="/assets/logo.svg" alt="">SIMANGGA</a>
      <div>
        <p class="eyebrow">Panel admin</p>
        <h1>Kelola agen, model, dan koreksi pengguna.</h1>
        <p class="lead">Halaman ini khusus admin. Pengguna biasa memindai mangga lewat aplikasi utama.</p>
      </div>
      <a class="small back-link" href="/">← Ke aplikasi pengguna</a>
    </section>
    <section class="auth-form">
      <form class="auth-card" id="authForm" novalidate>
        <div class="strip" aria-hidden="true"><i></i><i></i><i></i><i></i><i></i></div>
        <div>
          <h2 id="authTitle" style="font-size:28px">Masuk sebagai admin</h2>
          <p class="muted" style="margin-top:6px" id="authSub">Gunakan akun yang berperan admin.</p>
        </div>
        <div class="tabs" role="tablist">
          <button type="button" class="on" data-mode="login">Masuk</button>
          <button type="button" data-mode="register">Daftar</button>
        </div>
        <div class="field" id="fNama" hidden><label for="nama">Nama lengkap</label><input class="input" id="nama" autocomplete="name"></div>
        <div class="field"><label for="username">Nama pengguna</label><input class="input" id="username" autocomplete="username" autocapitalize="none" required></div>
        <div class="field"><label for="password">Kata sandi</label><input class="input" id="password" type="password" autocomplete="current-password" required></div>
        <div class="field" id="fKode" hidden><label for="kode">Kode pendaftaran admin</label><input class="input" id="kode" type="text" autocomplete="off" autocapitalize="none" spellcheck="false"></div>
        <div class="form-error" id="authErr"></div>
        <button class="btn block" id="authBtn" type="submit">Masuk</button>
        <p class="demo-hint" id="demoHint">Akun admin bawaan: <b>admin</b> / <b>admin123</b>. Ganti kata sandi ini sebelum aplikasi dipakai orang lain.</p>
        <p class="demo-hint" id="regHint" hidden>Kode pendaftaran didapat dari pengelola aplikasi. Tanpa kode yang benar, akun admin tidak bisa dibuat.</p>
      </form>
    </section>
  </div>`;
  let mode = "login";
  $$(".tabs button").forEach((b) => (b.onclick = () => {
    mode = b.dataset.mode;
    $$(".tabs button").forEach((x) => x.classList.toggle("on", x === b));
    const reg = mode === "register";
    $("#fNama").hidden = !reg;
    $("#fKode").hidden = !reg;
    $("#authTitle").textContent = reg ? "Daftar sebagai admin" : "Masuk sebagai admin";
    $("#authSub").textContent = reg ? "Buat akun admin baru dengan kode pendaftaran." : "Gunakan akun yang berperan admin.";
    $("#authBtn").textContent = reg ? "Buat akun admin" : "Masuk";
    $("#password").autocomplete = reg ? "new-password" : "current-password";
    $("#demoHint").hidden = reg;
    $("#regHint").hidden = !reg;
    $("#authErr").textContent = "";
  }));
  $("#authForm").onsubmit = async (e) => {
    e.preventDefault();
    const body = { username: $("#username").value.trim(), password: $("#password").value };
    if (mode === "register") {
      body.nama = $("#nama").value.trim();
      body.kode = $("#kode").value.trim();
      if (!body.kode) { $("#authErr").textContent = "Isi kode pendaftaran admin."; return; }
    }
    $("#authBtn").disabled = true;
    try {
      const r = await api(mode === "register" ? "/auth/register-admin" : "/auth/login", { json: body });
      if (r.user.peran !== "admin") {
        await api("/auth/logout", { method: "POST" }).catch(() => {});
        $("#authErr").textContent = "Akun ini bukan admin. Gunakan aplikasi pengguna untuk memindai mangga.";
        return;
      }
      state.user = r.user;
      toast((mode === "register" ? "Akun admin dibuat. Selamat datang, " : "Selamat datang, ") + r.user.nama);
      go("/");
    } catch (err) {
      $("#authErr").textContent = mode === "register" && /pattern|at least|characters/i.test(err.message)
        ? "Nama pengguna 3–32 huruf/angka, kata sandi minimal 6 karakter, nama minimal 2 huruf." : err.message;
    } finally { $("#authBtn").disabled = false; }
  };
}

function pageNotAdmin() {
  app.innerHTML = `<div class="auth-form" style="min-height:100vh"><div class="auth-card">
    <h2>Halaman khusus admin</h2>
    <p class="muted">Anda masuk sebagai <b>${esc(state.user.username)}</b>, yang bukan admin.</p>
    <a class="btn" href="/">Ke aplikasi pengguna</a>
    <button class="btn ghost" data-logout>Masuk dengan akun admin</button></div></div>`;
}

/* ======================================================================= PANEL */
async function pageAdmin(tab) {
  app.innerHTML = adminShell(tab, `<div class="loading"><div class="spinner dark"></div></div>`);
  const ov = await api("/admin/overview");
  const t = TABS.find((x) => x.k === tab);
  app.innerHTML = adminShell(tab, `
    <div class="page-head"><div><h1>${t.t}</h1><p>Pantau agen, tinjau koreksi pengguna, dan kelola versi model.</p></div></div>
    <div id="adm"><div class="loading"><div class="spinner dark"></div></div></div>`, ov.koreksi_menunggu);
  const el = $("#adm");
  if (tab === "koreksi") return adminCorrections(el);
  if (tab === "model") return adminModels(el);
  if (tab === "audit") return adminAudit(el);
  if (tab === "sus") return adminSus(el);
  const st = ov.per_status, tot = Object.values(st).reduce((a, b) => a + b, 0);
  el.innerHTML = `
    <div class="grid g4">
      <div class="stat"><b>${tot}</b><span>Pemindaian (semua pengguna)</span></div>
      <div class="stat"><b>${tot ? pct((st.DITERIMA || 0) / tot) : "–"}</b><span>Persentase diterima</span></div>
      <div class="stat"><b>${ov.latency_p50 ?? "–"}<small style="font-size:16px"> ms</small></b><span>Latensi inferensi P50 (P95 ${ov.latency_p95 ?? "–"} ms)</span></div>
      <div class="stat"><b>${ov.pengguna}</b><span>Akun terdaftar</span></div>
    </div>
    <div class="grid g3" style="margin-top:18px">
      <div class="panel flat"><h3>Status hasil</h3><table class="t" style="margin-top:8px">${["DITERIMA", "RAGU", "PERLU_FOTO_ULANG", "MENUNGGU_FOTO"].map((s) => `<tr><td><span class="tag ${s}">${STATUS_TEXT[s]}</span></td><td class="num" style="text-align:right">${st[s] || 0}</td></tr>`).join("")}</table></div>
      <div class="panel flat"><h3>Umpan balik</h3><table class="t" style="margin-top:8px">
        <tr><td>Dikonfirmasi benar</td><td class="num" style="text-align:right">${ov.umpan_balik.benar || 0}</td></tr>
        <tr><td>Dikoreksi</td><td class="num" style="text-align:right">${ov.umpan_balik.koreksi || 0}</td></tr>
        <tr><td>Menunggu tinjauan</td><td class="num" style="text-align:right">${ov.koreksi_menunggu}</td></tr></table></div>
      <div class="panel flat"><h3>Validator & model</h3><table class="t" style="margin-top:8px">
        <tr><td>Foto ditolak validator</td><td class="num" style="text-align:right">${ov.foto_ditolak}</td></tr>
        <tr><td>Model aktif</td><td style="text-align:right"><b>${esc(ov.model_aktif || "–")}</b></td></tr></table></div>
    </div>`;
}

async function adminCorrections(el) {
  let status = "menunggu";
  const load = async () => {
    const d = await api("/admin/corrections?status=" + status);
    el.innerHTML = `
      <div class="filters" style="justify-content:space-between">
        <div class="field"><label for="cSt">Status tinjauan</label><select class="input" id="cSt">
          ${["menunggu", "disetujui", "ditolak", "semua"].map((s) => `<option ${s === status ? "selected" : ""}>${s}</option>`).join("")}</select></div>
        <a class="btn ghost" href="/api/v1/admin/corrections/export">${ic("download")}Unduh koreksi disetujui (ZIP per kelas)</a>
      </div>
      ${d.items.length ? `<div class="table-wrap panel flat" style="padding:6px 12px"><table class="t"><thead><tr><th>Foto</th><th>Hasil agen</th><th>Menurut pengguna</th><th>Catatan</th><th>Pengguna</th><th>Status</th><th></th></tr></thead><tbody>
        ${d.items.map((c) => `<tr>
          <td>${c.thumb_url ? `<img src="${c.thumb_url}" data-zoom="${c.thumb_url}" style="width:52px;height:52px;border-radius:10px;object-fit:cover;cursor:zoom-in" alt="">` : ""}</td>
          <td>${c.scan_status === "DITERIMA" ? KELAS[c.kelas_akhir] : `Ragu (${KELAS[c.kelas_teratas]})`}<div class="small muted">${pct(c.p_maks)}</div></td>
          <td><b>${KELAS[c.kelas_benar]}</b><div class="small muted">${c.jenis === "benar" ? "konfirmasi" : "koreksi"}${c.rating ? " · " + c.rating + "★" : ""}</div></td>
          <td class="small" style="max-width:220px">${esc(c.catatan || "–")}</td>
          <td class="small">${esc(c.username)}<div class="muted">${fmtTime(c.waktu)}</div></td>
          <td><span class="tag ${c.status_tinjauan}">${c.status_tinjauan}</span></td>
          <td style="white-space:nowrap">${c.status_tinjauan === "menunggu" ? `<button class="btn small" data-rv="${c.correction_id}" data-k="disetujui">Setujui</button>
            <button class="btn danger small" data-rv="${c.correction_id}" data-k="ditolak">Tolak</button>` : `<a class="small" href="/#/scan/${c.scan_id}" target="_blank" rel="noopener">Lihat</a>`}</td></tr>`).join("")}
        </tbody></table></div>` : `<div class="empty"><h3>Tidak ada koreksi ${status === "semua" ? "" : status}</h3><p>Koreksi dari pengguna akan muncul di sini untuk ditinjau sebelum dipakai melatih ulang model.</p></div>`}`;
    $("#cSt").onchange = (e) => { status = e.target.value; load(); };
    $$("[data-rv]", el).forEach((b) => (b.onclick = async () => {
      await api(`/admin/corrections/${b.dataset.rv}/review`, { json: { keputusan: b.dataset.k } });
      toast(b.dataset.k === "disetujui" ? "Koreksi disetujui" : "Koreksi ditolak"); load();
    }));
  };
  load();
}

async function adminModels(el) {
  const d = await api("/models");
  if (!d.models.length) { el.innerHTML = `<div class="empty"><h3>Belum ada model</h3><p>Latih model dengan <code>python ml/training/train.py</code>, lalu tekan Pindai ulang folder model.</p><button class="btn" id="rs">Pindai ulang folder model</button></div>`; $("#rs").onclick = async () => { await api("/models/rescan", { method: "POST" }); adminModels(el); }; return; }
  const jobs = await api("/jobs").catch(() => []);
  const lastJob = jobs[0];
  const retrainPanel = `<section class="panel" style="margin-bottom:18px">
    <div class="panel-head" style="margin:0"><div><h2>Latih ulang dari koreksi</h2>
      <p class="small muted" style="margin-top:4px">Memakai koreksi yang sudah Anda setujui. Hasilnya versi baru yang tidak aktif otomatis; bandingkan metriknya lalu aktifkan bila lebih baik.</p></div>
      <button class="btn" id="retrain">${ic("refresh")}Latih ulang sekarang</button></div>
    <div id="jobBox">${lastJob ? jobHTML(lastJob) : ""}</div></section>`;
  const sorted = d.models.slice().sort((a, b) => (b.aktif - a.aktif) || a.versi.localeCompare(b.versi));
  el.innerHTML = retrainPanel + sorted.map((m) => {
    const x = m.metrics, cm = x.confusion_matrix || [], mx = Math.max(1, ...cm.flat());
    const dec = x.decision || {};
    return `<section class="panel model-card" style="margin-bottom:18px">
      <div class="panel-head" style="margin:0"><div><h2>${esc(m.versi)} ${m.aktif ? '<span class="tag DITERIMA" style="vertical-align:middle">Aktif</span>' : ""}</h2>
        <p class="small muted">${esc(x.architecture || "")}${x.transfer_learning ? " · transfer learning ImageNet" : ""} · dilatih ${esc(x.trained_at || "–")} · ${x.total_epochs} epoch</p></div>
        ${m.aktif ? "" : `<button class="btn" data-act="${esc(m.versi)}">Aktifkan versi ini</button>`}</div>
      <div class="grid g4">
        <div class="stat"><b>${(x.test_macro_f1 ?? 0).toFixed(3)}</b><span>Macro-F1 uji (target ≥ 0,85)</span></div>
        <div class="stat"><b>${pct(x.test_off_by_one_accuracy, 1)}</b><span>Akurasi toleransi 1 kelas (target ≥ 95%)</span></div>
        <div class="stat"><b>${pct(dec.accepted_accuracy, 1)}</b><span>Akurasi data diterima vs ${pct(dec.overall_accuracy, 1)} keseluruhan</span></div>
        <div class="stat"><b>${(x.latency_ms_p50 ?? 0).toFixed(0)}<small style="font-size:16px"> ms</small></b><span>Inferensi CPU P50 · ${x.model_size_mb} MB</span></div>
      </div>
      <div class="grid g2">
        <div><h3 style="margin-bottom:10px">Matriks kebingungan (data uji, ${x.n_test} citra)</h3>
          <div class="cm"><div></div>${KELAS.map((k) => `<div class="h">${k}</div>`).join("")}
          ${cm.map((row, i) => `<div class="rh">${KELAS[i]}</div>${row.map((v, j) => `<div style="background:${i === j ? `rgba(47,125,79,${0.12 + (v / mx) * 0.75})` : v ? `rgba(224,98,31,${0.08 + (v / mx) * 0.6})` : "var(--line-2)"};color:${v / mx > 0.5 ? "#fff" : "inherit"}">${v}</div>`).join("")}`).join("")}</div>
          <p class="small muted" style="margin-top:6px">Baris = sebenarnya, kolom = prediksi.</p></div>
        <div><h3 style="margin-bottom:10px">Ringkasan evaluasi</h3><table class="t">
          <tr><td>Akurasi uji</td><td class="num">${pct(x.test_accuracy, 1)}</td></tr>
          <tr><td>ECE sebelum → sesudah kalibrasi</td><td class="num">${(x.ece_before ?? 0).toFixed(3)} → ${(x.ece_after ?? 0).toFixed(3)} (T = ${(x.temperature ?? 1).toFixed(2)})</td></tr>
          <tr><td>Ambang TAU / DELTA</td><td class="num">${pct(x.tau)} / ${pct(x.delta)}</td></tr>
          <tr><td>Data uji diterima agen</td><td class="num">${pct(dec.accepted_fraction, 1)}</td></tr>
          <tr><td>Baseline HSV + SVM</td><td class="num">akurasi ${pct(x.baseline_hsv_svm?.accuracy, 1)}, F1 ${(x.baseline_hsv_svm?.macro_f1 ?? 0).toFixed(3)}</td></tr>
          <tr><td>Data latih / validasi / uji</td><td class="num">${x.n_train} / ${x.n_val} / ${x.n_test}</td></tr>
          <tr><td>F1 per kelas</td><td class="num small">${(x.test_per_class_f1 || []).map((v, i) => `${KELAS[i]} ${v.toFixed(2)}`).join("<br>")}</td></tr>
        </table></div>
      </div>
      ${x.robustness_background && Object.keys(x.robustness_background).length ? `<div><h3 style="margin-bottom:6px">Uji ketahanan latar (data uji, buah sama di latar berbeda)</h3>
        <table class="t"><tr><th>Latar</th><th>Akurasi</th><th>Keyakinan rata-rata</th><th>Ditandai beda dari data latih</th></tr>
        ${Object.entries(x.robustness_background).map(([k, v]) => `<tr><td>${k}</td><td class="num">${pct(v.accuracy, 1)}</td><td class="num">${pct(v.mean_conf)}</td><td class="num">${pct(v.ood_rate, 1)}</td></tr>`).join("")}</table></div>` : ""}
      ${x.retrained_from ? `<p class="small muted">Dilatih ulang dari <b>${esc(x.retrained_from)}</b> memakai ${x.n_corrections} koreksi. Akurasi pada foto koreksi: ${pct(x.corrections_accuracy_before)} → <b>${pct(x.corrections_accuracy_after)}</b>. Akurasi data uji asli: ${pct(x.test_accuracy_before, 1)} → <b>${pct(x.test_accuracy, 1)}</b>.</p>` : ""}
      ${x.resnet_comparison ? `<div><h3 style="margin-bottom:6px">Perbandingan arsitektur (backbone beku + kepala linear, data sama)</h3><table class="t"><tr><th>Model</th><th>Akurasi uji</th><th>Macro-F1</th><th>Parameter</th></tr>
        ${x.resnet_comparison.map((c) => `<tr><td>${esc(c.model)}</td><td class="num">${pct(c.accuracy, 1)}</td><td class="num">${c.macro_f1.toFixed(3)}</td><td class="num">${c.params}</td></tr>`).join("")}</table></div>` : ""}
      ${m.plots.length ? `<div><h3 style="margin-bottom:10px">Grafik</h3><div class="plots">${m.plots.map((p) => `<img src="/api/v1/models/${esc(m.versi)}/plots/${p}" data-zoom alt="${esc(p)}" loading="lazy">`).join("")}</div></div>` : ""}
    </section>`;
  }).join("") + `<button class="btn ghost" id="rs">Pindai ulang folder model</button>`;
  $$("[data-act]", el).forEach((b) => (b.onclick = async () => {
    if (!(await confirmBox("Aktifkan model " + b.dataset.act + "?", "Semua pemindaian baru akan memakai versi ini. Pergantian tercatat di log audit.", "Aktifkan", false))) return;
    await api(`/models/${b.dataset.act}/activate`, { method: "POST" }); state.cfg = null; toast("Model diaktifkan"); adminModels(el);
  }));
  $("#rs").onclick = async () => { await api("/models/rescan", { method: "POST" }); toast("Folder model dipindai ulang"); adminModels(el); };
  const poll = async (id) => {
    const j = await api(`/jobs/${id}`).catch(() => null);
    if (!j || !document.body.contains(el)) return;
    $("#jobBox").innerHTML = jobHTML(j);
    if (j.status === "berjalan") setTimeout(() => poll(id), 2000);
    else { toast(j.status === "selesai" ? j.pesan : "Latih ulang gagal: " + j.pesan, j.status !== "selesai"); setTimeout(() => adminModels(el), 600); }
  };
  if (lastJob && lastJob.status === "berjalan") poll(lastJob.job_id);
  $("#retrain").onclick = async () => {
    try { const r = await api("/models/retrain", { method: "POST" }); toast("Latih ulang dimulai"); poll(r.job_id); }
    catch (e) { toast(e.message, true); }
  };
}

function jobHTML(j) {
  const h = j.hasil;
  const icon = j.status === "berjalan" ? '<div class="spinner dark"></div>' : ic(j.status === "selesai" ? "check" : "alert", 'width="22" height="22"');
  return `<div class="job" style="margin-top:14px">${icon}<div><b>${esc(j.pesan || "")}</b>
    <div class="small muted">Status: ${j.status} · mulai ${fmtTime(j.mulai)}${h ? ` · ${h.n_koreksi} koreksi · macro-F1 uji ${(h.macro_f1_sebelum ?? 0).toFixed(3)} → ${h.macro_f1.toFixed(3)} · akurasi foto koreksi ${pct(h.akurasi_koreksi_sebelum)} → ${pct(h.akurasi_koreksi_sesudah)}` : ""}</div></div></div>`;
}

async function adminSus(el) {
  const d = await api("/admin/sus");
  el.innerHTML = `
    <div class="grid g3"><div class="stat"><b>${d.rata_rata ?? "–"}</b><span>Rata-rata skor SUS (target ≥ ${d.target})</span></div>
      <div class="stat"><b>${d.n}</b><span>Responden</span></div>
      <div class="stat"><b>${d.rata_rata == null ? "–" : d.rata_rata >= 80.3 ? "A" : d.rata_rata >= 68 ? "B–C" : d.rata_rata >= 51 ? "D" : "F"}</b><span>Peringkat (Sauro, 2011)</span></div></div>
    ${d.n ? `<div class="panel flat" style="margin-top:18px"><h3>Rata-rata jawaban per pernyataan</h3><p class="small muted">Skala 1–5, makin tinggi makin baik. Semua pernyataan bernada positif.</p><table class="t" style="margin-top:8px">
      ${d.items.map((q, i) => `<tr><td>${i + 1}. ${esc(q)}</td><td class="num" style="text-align:right">${d.per_item[i]}</td></tr>`).join("")}</table></div>
      <div class="panel flat" style="margin-top:18px"><div class="panel-head" style="margin-bottom:0"><h3>Respons</h3>
        <button class="btn danger" type="button" id="susClear">${ic("trash")}Hapus semua respons</button></div>
      <table class="t" style="margin-top:8px"><tr><th>Waktu</th><th>Pengguna</th><th>Skor</th><th>Komentar</th><th><span class="sr">Aksi</span></th></tr>
      ${d.respon.map((r) => `<tr><td class="small">${fmtTime(r.waktu)}</td><td>${esc(r.username)}</td><td class="num">${r.skor}</td><td class="small">${esc(r.komentar || "")}</td>
        <td style="text-align:right"><button class="icon-btn row-del" type="button" data-sus="${r.sus_id}" title="Hapus respons ini" aria-label="Hapus respons ${esc(r.username)} ${fmtTime(r.waktu)}">${ic("trash")}</button></td></tr>`).join("")}</table></div>`
      : `<div class="empty"><h3>Belum ada responden</h3><p>Minta calon pengguna mengisi kuesioner di menu Akun & kuesioner setelah mencoba memindai.</p></div>`}`;
  $$("[data-sus]", el).forEach((b) => (b.onclick = async () => {
    if (!(await confirmBox("Hapus respons ini?", "Skor rata-rata SUS akan dihitung ulang tanpa respons ini. Tindakan ini tidak bisa dibatalkan.", "Hapus"))) return;
    try { await api(`/admin/sus/${b.dataset.sus}`, { method: "DELETE" }); toast("Respons dihapus"); adminSus(el); }
    catch (e) { toast(e.message, true); }
  }));
  const clr = $("#susClear", el);
  if (clr) clr.onclick = async () => {
    if (!(await confirmBox("Hapus semua respons kuesioner?", `${d.n} respons akan dihapus dan skor rata-rata SUS kembali kosong. Tindakan ini tidak bisa dibatalkan.`, "Hapus semua"))) return;
    try { const r = await api("/admin/sus", { method: "DELETE" }); toast(r.dihapus + " respons dihapus"); adminSus(el); }
    catch (e) { toast(e.message, true); }
  };
}

async function adminAudit(el) {
  const rows = await api("/audit?limit=200");
  el.innerHTML = `<div class="panel-head"><span class="muted small">${rows.length} catatan terbaru (maksimal 200 ditampilkan)</span>
      ${rows.length ? `<button class="btn danger" type="button" id="auditClear">${ic("trash")}Kosongkan log</button>` : ""}</div>
    ${rows.length ? `<div class="table-wrap panel flat" style="padding:6px 12px"><table class="t"><thead><tr><th>Waktu</th><th>Aktor</th><th>Event</th><th>Detail</th><th><span class="sr">Aksi</span></th></tr></thead><tbody>
    ${rows.map((r) => `<tr><td class="small" style="white-space:nowrap">${fmtTime(r.waktu)}</td><td>${esc(r.aktor)}</td><td><code>${esc(r.jenis_event)}</code></td>
      <td class="small muted" style="word-break:break-word">${esc(r.metadata === "{}" ? "" : r.metadata)}</td>
      <td style="text-align:right"><button class="icon-btn row-del" type="button" data-ev="${r.event_id}" title="Hapus catatan ini" aria-label="Hapus catatan ${esc(r.jenis_event)} ${fmtTime(r.waktu)}">${ic("trash")}</button></td></tr>`).join("")}</tbody></table></div>`
      : `<div class="empty"><h3>Log audit kosong</h3><p>Catatan baru akan muncul saat ada aktivitas login, pemindaian, atau perubahan oleh admin.</p></div>`}`;
  $$("[data-ev]", el).forEach((b) => (b.onclick = async () => {
    if (!(await confirmBox("Hapus catatan log ini?", "Catatan yang dihapus tidak bisa dikembalikan.", "Hapus"))) return;
    try { await api(`/audit/${b.dataset.ev}`, { method: "DELETE" }); b.closest("tr").remove(); toast("Catatan dihapus"); }
    catch (e) { toast(e.message, true); }
  }));
  const clr = $("#auditClear", el);
  if (clr) clr.onclick = async () => {
    if (!(await confirmBox("Kosongkan seluruh log audit?", "Semua catatan dihapus, bukan hanya yang tampil. Satu catatan baru disisakan untuk mencatat siapa yang mengosongkan log dan kapan.", "Kosongkan log"))) return;
    try { const r = await api("/audit", { method: "DELETE" }); toast(r.dihapus + " catatan dihapus"); adminAudit(el); }
    catch (e) { toast(e.message, true); }
  };
}

render();
