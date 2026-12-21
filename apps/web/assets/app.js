/* SIMANGGA — aplikasi pengguna (vanilla JS, tanpa build step). Utilitas di common.js. */
"use strict";

/* ---------- router ---------- */
function go(path) { if (location.hash !== "#" + path) location.hash = path; else render(); }
window.addEventListener("hashchange", render);

const NAV = [
  { p: "/", t: "Beranda", i: "home" },
  { p: "/riwayat", t: "Riwayat", i: "history" },
  { p: "/lot", t: "Lot & laporan", i: "box" },
  { p: "/panduan", t: "Panduan", i: "book" },
  { p: "/akun", t: "Akun & kuesioner", i: "user" },
];

function shell(active, inner) {
  const u = state.user;
  const admin = u.peran === "admin";
  const link = (n) => `<a href="#${n.p}" class="${active === n.p ? "on" : ""}">${ic(n.i)}<span>${n.t}</span></a>`;
  return `
  <div class="shell">
    <aside class="side">
      <a class="brand" href="#/"><img src="/assets/logo.svg" alt=""><span>SIMANGGA<small>Pendeteksi kematangan mangga</small></span></a>
      <div class="strip" aria-hidden="true"><i></i><i></i><i></i><i></i><i></i></div>
      <nav class="nav" aria-label="Navigasi utama">
        <a href="#/pindai" class="cta">${ic("camera")}<span>Pindai mangga</span></a>
        ${NAV.map(link).join("")}
      </nav>
      <div class="side-foot">
        <div class="avatar">${esc(u.nama[0].toUpperCase())}</div>
        <div class="who"><b>${esc(u.nama)}</b><span>${admin ? "Admin" : "Pengguna"}</span></div>
        <button class="icon-btn" data-logout title="Keluar" aria-label="Keluar">${ic("logout")}</button>
      </div>
    </aside>
    <header class="topbar">
      <a class="brand" href="#/"><img src="/assets/logo.svg" alt="">SIMANGGA</a>
      <div><button class="icon-btn" data-logout aria-label="Keluar">${ic("logout")}</button></div>
    </header>
    <main class="main" id="main">${inner}</main>
    <nav class="tabbar" aria-label="Navigasi">
      <a href="#/" class="${active === "/" ? "on" : ""}">${ic("home")}Beranda</a>
      <a href="#/riwayat" class="${active === "/riwayat" ? "on" : ""}">${ic("history")}Riwayat</a>
      <a href="#/pindai" class="scan"><span class="b">${ic("camera")}</span>Pindai</a>
      <a href="#/lot" class="${active === "/lot" ? "on" : ""}">${ic("box")}Lot</a>
      <a href="#/panduan" class="${active === "/panduan" ? "on" : ""}">${ic("book")}Panduan</a>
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
  stopCamera();
  const path = location.hash.slice(1) || "/";
  if (!state.cfg) { try { state.cfg = await api("/config"); KELAS = state.cfg.kelas; } catch (_) {} }
  if (!state.user && path !== "/login") {
    try { state.user = await api("/auth/me"); } catch (_) { return go("/login"); }
  }
  if (path === "/login") return state.user ? go("/") : pageLogin();
  window.scrollTo(0, 0);
  const m = path.match(/^\/scan\/(\d+)$/);
  if (m) return pageScanDetail(+m[1]);
  if (path === "/pindai") return pageScan();
  const ms = path.match(/^\/pindai\/(\d+)$/);
  if (ms) return pageScan(+ms[1]);
  if (path === "/akun") return pageAccount();
  if (path === "/riwayat") return pageHistory();
  if (path === "/lot") return pageLots();
  if (path === "/panduan") return pageGuide();
  if (path.startsWith("/admin")) return state.user.peran === "admin" ? location.assign("/admin") : go("/");
  return pageHome();
}

/* ======================================================================= LOGIN */
function pageLogin() {
  app.innerHTML = `
  <div class="auth">
    <section class="auth-art">
      <a class="brand" href="#/login"><img src="/assets/logo.svg" alt="">SIMANGGA</a>
      <div>
        <h1>Tahu kapan mangga siap, dari satu foto.</h1>
        <p class="lead">Agen cerdas yang menilai lima tingkat kematangan dari kulit buah, meminta foto lain saat belum yakin, dan memberi saran tindak lanjut.</p>
      </div>
      <figure class="specimen-chart">
        <div class="cap"><span>Skala yang dinilai agen</span><span>${KELAS.length} tingkat</span></div>
        <div class="fruit-row" aria-hidden="true"><span></span><span></span><span></span><span></span><span></span></div>
        <div class="strip" aria-hidden="true"><i></i><i></i><i></i><i></i><i></i></div>
        <figcaption class="fruit-labels">${KELAS.map((k, i) => `<span><b>${i + 1}</b>${k}</span>`).join("")}</figcaption>
      </figure>
      <p class="auth-foot">Proyek Agen Cerdas · Informatika, Universitas Bhayangkara Jakarta Raya</p>
    </section>
    <section class="auth-form">
      <form class="auth-card" id="authForm" novalidate>
        <div class="strip" aria-hidden="true"><i></i><i></i><i></i><i></i><i></i></div>
        <div>
          <h2 id="authTitle" style="font-size:28px">Masuk ke akun</h2>
          <p class="muted" style="margin-top:6px" id="authSub">Lanjutkan memilah mangga Anda.</p>
        </div>
        <div class="tabs" role="tablist">
          <button type="button" class="on" data-mode="login">Masuk</button>
          <button type="button" data-mode="register">Daftar</button>
        </div>
        <div class="field" id="fNama" hidden><label for="nama">Nama lengkap</label><input class="input" id="nama" autocomplete="name"></div>
        <div class="field"><label for="username">Nama pengguna</label><input class="input" id="username" autocomplete="username" autocapitalize="none" required></div>
        <div class="field"><label for="password">Kata sandi</label><input class="input" id="password" type="password" autocomplete="current-password" required></div>
        <div class="form-error" id="authErr"></div>
        <button class="btn block" id="authBtn" type="submit">Masuk</button>
        <p class="demo-hint" id="demoHint">Admin? Masuk lewat <a href="/admin">panel admin</a>.</p>
      </form>
    </section>
  </div>`;
  let mode = "login";
  $$(".tabs button").forEach((b) => (b.onclick = () => {
    mode = b.dataset.mode;
    $$(".tabs button").forEach((x) => x.classList.toggle("on", x === b));
    const reg = mode === "register";
    $("#fNama").hidden = !reg;
    $("#authTitle").textContent = reg ? "Buat akun baru" : "Masuk ke akun";
    $("#authSub").textContent = reg ? "Gratis, cukup nama dan kata sandi." : "Lanjutkan memilah mangga Anda.";
    $("#authBtn").textContent = reg ? "Buat akun" : "Masuk";
    $("#password").autocomplete = reg ? "new-password" : "current-password";
    $("#demoHint").hidden = reg;
    $("#authErr").textContent = "";
  }));
  $("#authForm").onsubmit = async (e) => {
    e.preventDefault();
    const body = { username: $("#username").value.trim(), password: $("#password").value };
    if (mode === "register") body.nama = $("#nama").value.trim();
    $("#authBtn").disabled = true;
    try {
      const r = await api("/auth/" + mode, { json: body });
      state.user = r.user;
      toast(mode === "register" ? "Akun dibuat. Selamat datang!" : "Selamat datang, " + r.user.nama);
      go("/");
    } catch (err) {
      $("#authErr").textContent = mode === "register" && /pattern|at least|characters/i.test(err.message)
        ? "Nama pengguna 3–32 huruf/angka, kata sandi minimal 6 karakter, nama minimal 2 huruf." : err.message;
    } finally { $("#authBtn").disabled = false; }
  };
}

/* ======================================================================= BERANDA */
async function pageHome() {
  app.innerHTML = shell("/", `<div class="loading"><div class="spinner dark"></div></div>`);
  const [s, h] = await Promise.all([api("/stats"), api("/history?limit=5")]);
  const maxC = Math.max(1, ...s.per_kelas);
  const diterima = s.per_status.DITERIMA || 0, ragu = s.per_status.RAGU || 0;
  const days = [];
  for (let i = 13; i >= 0; i--) { const d = new Date(Date.now() - i * 864e5); days.push(d.toISOString().slice(0, 10)); }
  const dmap = Object.fromEntries(s.harian.map((x) => [x.d, x.n]));
  const dmax = Math.max(1, ...days.map((d) => dmap[d] || 0));
  const hour = new Date().getHours();
  const greet = hour < 11 ? "Selamat pagi" : hour < 15 ? "Selamat siang" : hour < 19 ? "Selamat sore" : "Selamat malam";
  $("#main").innerHTML = `
    <section class="hero">
      <div>
        <p class="hero-date">${new Date().toLocaleDateString("id-ID", { weekday: "long", day: "numeric", month: "long", year: "numeric" })}</p>
        <h1>${greet}, ${esc(state.user.nama.split(" ")[0])}.</h1>
        <p class="lead">Foto satu mangga utuh dan agen akan menilai tingkat kematangannya. Jika belum yakin, agen meminta foto dari sisi lain, paling banyak ${state.cfg?.maks_foto ?? 3} foto.</p>
        <div class="hero-actions">
          <a class="btn mango" href="#/pindai">${ic("camera")}Pindai mangga</a>
          <a class="btn ghost" href="#/panduan">${ic("book")}Cara memotret yang benar</a>
        </div>
      </div>
      <div class="specimen-card">
        <div class="cap"><span>Skala penilaian</span><span>${KELAS.length} tingkat</span></div>
        <ol class="specimen-list">${KELAS.map((k, i) => `<li><b>${i + 1}</b><i style="background:${COLORS[i]}" aria-hidden="true"></i><span>${k}</span></li>`).join("")}</ol>
        <div class="strip" aria-hidden="true"><i></i><i></i><i></i><i></i><i></i></div>
      </div>
    </section>
    <div class="kpis" style="margin-top:20px">
      <div class="lead"><b>${s.total}</b><span>Total pemindaian</span></div>
      <div><b>${diterima}</b><span>Hasil diterima</span></div>
      <div><b>${ragu}</b><span>Ditandai ragu</span></div>
      <div><b>${s.lot}</b><span>Lot tercatat</span></div>
    </div>
    <div class="grid g2" style="margin-top:20px">
      <section class="panel">
        <div class="panel-head"><h2>Sebaran kematangan</h2><span class="muted small">hasil diterima</span></div>
        ${diterima ? `<div class="chart-bars">${s.per_kelas.map((n, i) => `<div class="c"><b>${n}</b><i style="height:${(n / maxC) * 120}px;background:${COLORS[i]}"></i><span>${KELAS[i]}</span></div>`).join("")}</div>`
          : `<div class="empty" style="padding:30px 10px"><p>Belum ada hasil. Sebaran akan muncul setelah pemindaian pertama.</p></div>`}
        <div style="margin-top:18px"><div class="muted small" style="margin-bottom:6px">Pemindaian 14 hari terakhir</div>
        <div class="spark">${days.map((d) => `<i title="${d}: ${dmap[d] || 0}" style="height:${((dmap[d] || 0) / dmax) * 100}%"></i>`).join("")}</div></div>
      </section>
      <section class="panel">
        <div class="panel-head"><h2>Terakhir dipindai</h2><a href="#/riwayat" class="small">Lihat semua</a></div>
        ${h.items.length ? `<div class="list">${h.items.map(rowHTML).join("")}</div>` : emptyHTML("Belum ada pemindaian", "Mulai dengan memotret satu buah mangga.", true)}
      </section>
    </div>`;
}

function labelOf(r) {
  if (r.status === "DITERIMA") return KELAS[r.kelas_akhir];
  if (r.status === "RAGU") return `Ragu: ${KELAS[r.kelas_teratas]} / ${KELAS[r.kelas_kedua]}`;
  return "Belum selesai";
}
function rowHTML(r, deletable = false) {
  const sw = r.status === "DITERIMA" ? `<span class="swatch" style="background:${COLORS[r.kelas_akhir]}"></span>` : "";
  const del = deletable ? `<button class="icon-btn row-del" type="button" data-del="${r.scan_id}" title="Hapus pemindaian" aria-label="Hapus pemindaian">${ic("trash")}</button>` : "";
  return `<a class="row${deletable ? " has-del" : ""}" href="#/scan/${r.scan_id}">
    ${r.thumb_url ? `<img src="${r.thumb_url}" alt="" loading="lazy">` : `<div class="noimg"></div>`}
    <div><div class="t">${sw}${esc(labelOf(r))}</div>
    <div class="m">${fmtTime(r.waktu)}${r.lot_nama ? " · Lot " + esc(r.lot_nama) : ""}${r.p_maks != null ? " · keyakinan " + pct(r.p_maks) : ""}</div></div>
    <div style="display:grid;gap:4px;justify-items:end"><span class="tag ${r.status}">${STATUS_TEXT[r.status]}</span>
    ${r.feedback ? `<span class="tag fb">${r.feedback === "benar" ? "Dikonfirmasi" : "Dikoreksi"}</span>` : ""}</div>${del}</a>`;
}
function emptyHTML(title, text, cta) {
  return `<div class="empty"><div class="ill"><img src="/assets/logo.svg" alt=""></div><h3>${title}</h3><p>${text}</p>
    ${cta ? `<a class="btn mango" href="#/pindai">${ic("camera")}Pindai mangga</a>` : ""}</div>`;
}

/* ======================================================================= PINDAI */
let stream = null, facing = "environment";
function stopCamera() { if (stream) { stream.getTracks().forEach((t) => t.stop()); stream = null; } }

async function pageScan(resumeId) {
  const lots = await api("/lots").catch(() => []);
  const maks = state.cfg?.maks_foto ?? 3;
  const scan = { id: null, n: 0, done: false, lotId: null };
  let resume = null;
  if (resumeId) { try { resume = await api(`/scan/${resumeId}`); } catch (e) { toast(e.message, true); } }
  app.innerHTML = shell("/pindai", `
    <div class="page-head">
      <div><h1>Pindai mangga</h1><p>Satu foto, satu buah utuh. Agen akan meminta foto sisi lain bila belum yakin.</p></div>
      <div class="steps" id="steps">
        <span class="st on"><b>1</b>Ambil foto</span><span class="sep"></span>
        <span class="st"><b>2</b>Analisis</span><span class="sep"></span>
        <span class="st"><b>3</b>Hasil</span>
      </div>
    </div>
    <div class="scan-wrap">
      <div>
        <div class="stage" id="stage">
          <div class="hint-top"><span class="chip" id="photoCount">Foto 1 dari ${maks}</span>
            <span class="photo-dots chip" id="dots">${Array.from({ length: maks }, () => "<i></i>").join("")}</span></div>
          <div class="stage-empty" id="stageEmpty">
            <div class="big">${ic("camera")}</div>
            <h3>Arahkan kamera ke satu buah mangga</h3>
            <p>Letakkan buah di tempat terang, isi sebagian besar bingkai, dan hindari bayangan tangan.</p>
            <div style="display:flex;gap:10px;flex-wrap:wrap;justify-content:center">
              <button class="btn mango" id="openCam">${ic("camera")}Buka kamera</button>
              <button class="btn ghost on-dark" id="pickFile">${ic("upload")}Unggah foto</button>
            </div>
            <p class="small">atau seret foto ke sini · JPG/PNG maks. ${state.cfg?.maks_unggah_mb ?? 8} MB</p>
          </div>
          <input type="file" id="fileIn" accept="image/jpeg,image/png" hidden>
          <input type="file" id="camIn" accept="image/*" capture="environment" hidden>
        </div>
        <div class="below-stage">
          <div class="field"><label for="lotSel">Masukkan ke lot (opsional)</label>
            <select class="input" id="lotSel"><option value="">Tanpa lot</option>
            ${lots.map((l) => `<option value="${l.lot_id}">${esc(l.nama)}</option>`).join("")}</select></div>
          <a class="btn ghost" href="#/lot" style="align-self:flex-end">${ic("plus")}Lot baru</a>
        </div>
      </div>
      <div class="convo" id="convo" aria-live="polite">
        <div class="msg"><div class="who"><img src="/assets/logo.svg" alt=""></div>
          <div class="bubble">Halo! Kirim foto satu buah mangga. Saya akan menilai kematangannya dari warna dan pola kulit, lalu memberi saran.</div></div>
      </div>
    </div>`);

  const stage = $("#stage");
  const lotPref = sessionStorage.getItem("simangga_lot");
  if (lotPref && lots.some((l) => String(l.lot_id) === lotPref)) $("#lotSel").value = lotPref;
  $("#lotSel").onchange = (e) => sessionStorage.setItem("simangga_lot", e.target.value);

  const setStep = (n) => $$("#steps .st").forEach((s, i) => { s.classList.toggle("on", i === n - 1); s.classList.toggle("done", i < n - 1); });
  const updateDots = () => {
    $$("#dots i").forEach((d, i) => d.classList.toggle("used", i < scan.n));
    $("#photoCount").textContent = scan.done ? `${scan.n} foto dianalisis` : `Foto ${scan.n + 1} dari ${maks}`;
  };
  const pick = () => $("#fileIn").click();
  $("#pickFile").onclick = pick;
  $("#fileIn").onchange = (e) => e.target.files[0] && send(e.target.files[0]);
  $("#camIn").onchange = (e) => e.target.files[0] && send(e.target.files[0]);
  $("#openCam").onclick = openCamera;
  ["dragenter", "dragover"].forEach((ev) => stage.addEventListener(ev, (e) => { e.preventDefault(); stage.classList.add("drag"); }));
  ["dragleave", "drop"].forEach((ev) => stage.addEventListener(ev, (e) => { e.preventDefault(); stage.classList.remove("drag"); }));
  stage.addEventListener("drop", (e) => { const f = e.dataTransfer.files[0]; if (f && !scan.done) send(f); });

  async function openCamera() {
    if (!navigator.mediaDevices?.getUserMedia || !window.isSecureContext) { $("#camIn").click(); return; }
    try {
      stopCamera();
      stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: facing, width: { ideal: 1280 }, height: { ideal: 1280 } }, audio: false });
    } catch (err) { toast("Kamera tidak dapat dibuka. Gunakan unggah foto.", true); $("#camIn").click(); return; }
    $("#stageEmpty").hidden = true;
    stage.insertAdjacentHTML("beforeend", `<video id="vid" autoplay playsinline muted></video><div class="frame"></div>
      <div class="stage-actions" id="camActions">
        <button class="round" id="camClose" aria-label="Tutup kamera">${ic("x")}</button>
        <button class="shutter" id="shutter" aria-label="Ambil foto"></button>
        <button class="round" id="camFlip" aria-label="Ganti kamera">${ic("flip")}</button></div>`);
    $("#vid").srcObject = stream;
    $("#camClose").onclick = resetStage;
    $("#camFlip").onclick = () => { facing = facing === "environment" ? "user" : "environment"; resetStage(); openCamera(); };
    $("#shutter").onclick = () => {
      const v = $("#vid");
      const c = document.createElement("canvas");
      c.width = v.videoWidth; c.height = v.videoHeight;
      c.getContext("2d").drawImage(v, 0, 0);
      c.toBlob((b) => send(new File([b], "kamera.jpg", { type: "image/jpeg" })), "image/jpeg", 0.92);
    };
  }
  function resetStage() {
    stopCamera();
    $$("#vid, .frame, #camActions, .preview, .analyzing", stage).forEach((x) => x.remove());
    $("#stageEmpty").hidden = false;
    $("#fileIn").value = ""; $("#camIn").value = "";
  }

  async function send(file) {
    if (scan.done) return;
    if (!/^image\/(jpeg|png)$/.test(file.type)) { toast("Gunakan foto berformat JPG atau PNG.", true); return; }
    const url = URL.createObjectURL(file);
    const camWasOn = !!stream;
    stopCamera();
    $$("#vid, .frame, #camActions", stage).forEach((x) => x.remove());
    $("#stageEmpty").hidden = true;
    stage.insertAdjacentHTML("beforeend", `<img class="preview" src="${url}" alt="Foto yang dikirim"><div class="analyzing"><div class="scanline"></div><span>Menganalisis kulit buah…</span></div>`);
    setStep(2);
    addMsg(meBubble(url));
    const bubble = $("#convo").lastElementChild;
    const fd = new FormData();
    fd.append("image", file);
    const lot = $("#lotSel").value;
    if (!scan.id && lot) fd.append("lot_id", lot);
    try {
      const r = await api(scan.id ? `/scan/${scan.id}/photo` : "/scan", { method: "POST", body: fd });
      scan.id = r.scan_id; scan.n = r.jumlah_foto; scan.done = r.selesai;
      $("#lotSel").disabled = true;
      const lastPhoto = r.foto[r.foto.length - 1];
      if (lastPhoto) attachDelete(bubble, lastPhoto.image_id, !lastPhoto.valid);
      handle(r, camWasOn);
    } catch (err) {
      addMsg(agentMsg(esc(err.message), "bad"));
      toast(err.message, true);
      resetStage(); setStep(1);
    }
  }

  function handle(r, camWasOn) {
    const a = r.agent || {};
    updateDots();
    if (a.aksi === "TOLAK_FOTO") {
      const last = $$(".msg.me .shot").pop();
      if (last) last.parentElement.classList.add("rej", ...(a.gagal ? ["gagal"] : []));
      addMsg(agentMsg(`${esc(a.pesan)}${tipsHTML(a.tips)}<p class="small muted" style="margin-top:6px">Foto ini tidak dihitung. Silakan kirim ulang.</p>`, "bad"));
      resetStage(); setStep(1);
      if (camWasOn) openCamera();
      return;
    }
    const last = r.foto.filter((f) => f.valid).pop();
    if (a.aksi === "MINTA_FOTO_ULANG") {
      addMsg(agentMsg(`${esc(a.pesan)}${miniProbs(last.probs)}${tipsHTML(a.tips)}`, "warn"));
      resetStage(); setStep(1);
      $("#stageEmpty h3").textContent = "Foto sisi lain dari buah yang sama";
      if (camWasOn) openCamera();
      return;
    }
    addMsg(agentMsg(esc(a.pesan), r.status === "RAGU" ? "warn" : ""));
    showResult(r);
  }
  function showResult(r) {
    setStep(3);
    $(".analyzing", stage)?.remove();
    $$(".result-holder").forEach((x) => x.remove());
    const holder = document.createElement("div");
    holder.className = "result-holder";
    holder.innerHTML = resultHTML(r, true) + `<div style="display:flex;gap:10px;flex-wrap:wrap;margin-top:14px">
      <button class="btn mango" id="nextScan">${ic("camera")}Pindai buah berikutnya</button>
      <a class="btn ghost" href="#/scan/${r.scan_id}">Buka detail</a></div>`;
    $("#convo").appendChild(holder);
    bindResult(holder, r, { onDelete: deletePhoto });
    $("#nextScan").onclick = () => (location.hash === "#/pindai" ? render() : go("/pindai"));
    holder.scrollIntoView({ behavior: "smooth", block: "start" });
  }
  function attachDelete(bubble, imageId, rejected = false) {
    bubble.dataset.img = imageId;
    const b = document.createElement("button");
    b.className = "shot-del"; b.type = "button"; b.title = "Hapus foto ini"; b.setAttribute("aria-label", "Hapus foto ini");
    b.innerHTML = ic("trash");
    b.onclick = () => deletePhoto(imageId, rejected);
    $(".bubble", bubble).appendChild(b);
  }
  async function deletePhoto(imageId, rejected = false) {
    let r;
    try { r = await api(`/scan/${scan.id}/photo/${imageId}`, { method: "DELETE" }); } catch (e) { return toast(e.message, true); }
    // Hapus foto beserta balasan analisis agen untuk foto itu (pesan sampai foto berikutnya).
    const bubble = $(`.msg.me[data-img="${imageId}"]`);
    let el = bubble;
    while (el) {
      const nx = el.nextElementSibling; el.remove();
      el = nx && !nx.classList.contains("me") && !(rejected && nx.classList.contains("result-holder")) ? nx : null;
    }
    if (rejected && !r.scan_dihapus) { toast("Foto dihapus"); return; } // foto ditolak tidak memengaruhi hasil
    $$(".result-holder").forEach((x) => x.remove());
    scan.n = r.jumlah_foto; scan.done = r.selesai;
    toast("Foto dihapus");
    if (r.scan_dihapus) {
      // Tidak ada foto tersisa: pemindaian & hasilnya sudah dihapus di server, mulai dari awal.
      scan.id = null; scan.n = 0; scan.done = false;
      $$("#convo > *").slice(1).forEach((x) => x.remove());
      $("#lotSel").disabled = false;
      updateDots(); resetStage(); setStep(1);
      $("#stageEmpty h3").textContent = "Arahkan kamera ke satu buah mangga";
      if (resumeId) history.replaceState(null, "", "#/pindai");
      return;
    }
    updateDots();
    const a = r.agent || {};
    if (r.selesai) { addMsg(agentMsg(esc(a.pesan), r.status === "RAGU" ? "warn" : "")); showResult(r); return; }
    addMsg(agentMsg(`${esc(a.pesan)}${r.probs && r.jumlah_foto ? miniProbs(r.probs) : ""}${tipsHTML(a.tips)}`, r.jumlah_foto ? "warn" : ""));
    resetStage(); setStep(1);
    if (!r.jumlah_foto) $("#stageEmpty h3").textContent = "Arahkan kamera ke satu buah mangga";
  }
  if (resume) {
    scan.id = resume.scan_id; scan.n = resume.jumlah_foto; scan.done = resume.selesai;
    $("#lotSel").disabled = true;
    resume.foto.filter((f) => f.url).forEach((f) => {
      addMsg(meBubble(f.url));
      const b = $("#convo").lastElementChild;
      if (!f.valid) $(".bubble", b).classList.add("rej");
      attachDelete(b, f.image_id, !f.valid);
    });
    updateDots();
    if (resume.selesai) showResult(resume);
    else addMsg(agentMsg(`Melanjutkan pemindaian #${resume.scan_id}. Kirim foto ${resume.jumlah_foto ? "sisi lain dari buah yang sama" : "buah"} untuk melanjutkan.`));
  }
  function addMsg(html) { $("#convo").insertAdjacentHTML("beforeend", html); $("#convo").lastElementChild.scrollIntoView({ behavior: "smooth", block: "nearest" }); }
}
const meBubble = (url) => `<div class="msg me"><div class="bubble"><img class="shot" src="${url}" alt="Foto Anda" data-zoom="${url}"></div></div>`;
function agentMsg(inner, tone = "") {
  return `<div class="msg ${tone}"><div class="who"><img src="/assets/logo.svg" alt=""></div><div class="bubble">${inner}</div></div>`;
}
const tipsHTML = (t) => (t && t.length ? `<ul>${t.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>` : "");
function miniProbs(p) {
  if (!p) return "";
  return `<div class="mini-probs">${p.map((v, i) => `<span>${KELAS[i]}</span><div class="bar"><i style="width:${v * 100}%;background:${COLORS[i]}"></i></div><span class="num">${pct(v)}</span>`).join("")}</div>`;
}

/* ---------- kartu hasil (dipakai di halaman pindai & detail) ---------- */
function resultHTML(r, canDelete = false) {
  const p = r.probs;
  const ragu = r.status === "RAGU";
  const pos = (expectedIndex(p) / 4) * 100;
  const a = Math.min(r.kelas_teratas, r.kelas_kedua), b = Math.max(r.kelas_teratas, r.kelas_kedua);
  const range = ragu ? `<div class="scale-range" style="left:${a * 20 + 1}%;width:${(b - a + 1) * 20 - 2}%"></div>` : "";
  const rec = r.rekomendasi;
  const recColor = ragu ? "var(--ragu)" : COLORS[r.kelas_akhir];
  const order = p.map((v, i) => [v, i]).sort((x, y) => y[0] - x[0]);
  return `
  <article class="result" data-scan="${r.scan_id}">
    <div class="result-top">
      <span class="status ${r.status}">${ragu ? ic("help", 'width="16" height="16"') : ic("check", 'width="16" height="16"')}${STATUS_TEXT[r.status]}</span>
      <div class="result-label ${ragu ? "ragu" : ""}" style="${ragu ? "" : `color:${TEXT_HEX[r.kelas_akhir]}`}">${esc(r.label)}</div>
      <p class="result-sub">${ragu ? `Dua kemungkinan teratas: ${KELAS[order[0][1]]} ${pct(order[0][0])} dan ${KELAS[order[1][1]]} ${pct(order[1][0])}.`
        : `Keyakinan ${pct(r.p_maks)} dari ${r.jumlah_foto} foto.`}</p>
      <div class="scale" style="margin-top:12px">
        <div class="scale-pin" style="left:${ragu ? 0 : 50}%" data-pin="${pos}"><i></i></div>
        <div class="scale-bar"></div>${range}
        <div class="scale-ticks">${KELAS.map((k, i) => `<span class="${(!ragu && i === r.kelas_akhir) || (ragu && i >= a && i <= b) ? "on" : ""}">${k}</span>`).join("")}</div>
      </div>
    </div>
    <div class="result-body">
      <div class="rec"><div class="ic" style="background:${recColor}">${ic(rec.ikon)}</div>
        <div><h3>${esc(rec.judul)}</h3><p>${esc(rec.saran)}</p></div></div>
      <div>
        <div class="panel-head" style="margin-bottom:10px"><h3>Probabilitas tiap tingkat</h3>
          <span class="muted small">${r.jumlah_foto > 1 ? `rata-rata ${r.jumlah_foto} foto` : "1 foto"}</span></div>
        <div class="probs">${p.map((v, i) => `<div class="prob ${i === r.kelas_teratas ? "top" : ""}"><span>${KELAS[i]}</span>
          <div class="bar"><i style="width:0;background:${COLORS[i]}" data-w="${v * 100}"></i></div><span class="v">${pct(v, 1)}</span></div>`).join("")}</div>
      </div>
      <div>
        <div class="panel-head" style="margin-bottom:10px"><h3>Foto yang dianalisis</h3>
          <div class="seg" role="group" aria-label="Tampilan foto">
            <button type="button" class="on" data-view="url">Foto asli</button>
            ${r.foto.some((f) => f.input_url) ? `<button type="button" data-view="input_url">Yang dilihat model</button>` : ""}
            <button type="button" data-view="cam_url">Area penentu</button></div></div>
        <div class="photos">${r.foto.filter((f) => f.valid).map((f, i) => `<figure>
          <img src="${f.url}" data-url="${f.url}" data-input_url="${f.input_url || f.url}" data-cam_url="${f.cam_url}" alt="Foto ${i + 1}" data-zoom="${f.url}">
          ${canDelete ? `<button class="photo-del" type="button" data-del="${f.image_id}" title="Hapus foto ini" aria-label="Hapus foto ${i + 1}">${ic("trash")}</button>` : ""}
          <figcaption>Foto ${i + 1} · ${KELAS[f.probs.indexOf(Math.max(...f.probs))]}${f.ood ? " · beda dari data latih" : ""}</figcaption></figure>`).join("")}</div>
        <p class="small muted" style="margin-top:8px" data-view-note></p>
        ${r.foto.some((f) => f.ood) ? `<p class="small" style="margin-top:6px;color:var(--warn)">Sebagian foto berbeda dari foto-foto data latih (latar, cahaya, atau varietas), jadi agen lebih berhati-hati memberi hasil pasti.</p>` : ""}
      </div>
      <div class="metrics-line"><span>p1 <b>${pct(r.p_maks, 1)}</b> (ambang ${pct(r.tau)})</span><span>margin <b>${pct(r.margin, 1)}</b> (ambang ${pct(r.delta)})</span>
        <span>model <b>${esc(r.versi_model)}</b></span>${r.lot_nama ? `<span>lot <b>${esc(r.lot_nama)}</b></span>` : ""}</div>
      <p class="disclaimer">${esc(r.disclaimer)}</p>
    </div>
    <div class="feedback" data-fb></div>
  </article>`;
}
const VIEW_NOTE = {
  url: "",
  input_url: "Model hanya melihat kulit buah: latar dan tangan dihapus otomatis sebelum klasifikasi.",
  cam_url: "Warna merah–kuning menandai bagian kulit yang paling memengaruhi keputusan model (Grad-CAM).",
};
function bindResult(root, r, opts = {}) {
  requestAnimationFrame(() => setTimeout(() => {
    $$("[data-w]", root).forEach((b) => (b.style.width = b.dataset.w + "%"));
    const pin = $("[data-pin]", root);
    if (pin) pin.style.left = pin.dataset.pin + "%";
  }, 60));
  $$("[data-view]", root).forEach((b) => (b.onclick = () => {
    $$("[data-view]", root).forEach((x) => x.classList.toggle("on", x === b));
    $$(".photos img", root).forEach((im) => { const s = im.dataset[b.dataset.view]; im.src = s; im.dataset.zoom = s; });
    $("[data-view-note]", root).textContent = VIEW_NOTE[b.dataset.view];
  }));
  $$("[data-del]", root).forEach((b) => (b.onclick = async () => {
    if (!(await confirmBox("Hapus foto ini?", "Agen akan menilai ulang dari foto yang tersisa. Umpan balik untuk pemindaian ini ikut dihapus.", "Hapus foto"))) return;
    opts.onDelete ? opts.onDelete(+b.dataset.del) : null;
  }));
  renderFeedback($("[data-fb]", root), r);
}

function renderFeedback(box, r) {
  const f = r.feedback;
  if (f) {
    const what = f.jenis === "benar" ? "Anda mengonfirmasi hasil ini benar." : `Anda mengoreksi menjadi <b>${KELAS[f.kelas_benar]}</b>.`;
    const st = { menunggu: "Menunggu tinjauan admin sebelum dipakai melatih ulang model.", disetujui: "Disetujui admin dan masuk data pelatihan ulang.", ditolak: "Ditinjau admin dan tidak dipakai." }[f.status_tinjauan];
    box.innerHTML = `<div class="fb-done">${ic("check")}<div>Terima kasih. ${what}<div class="small" style="font-weight:500">${st}</div></div></div>
      <button class="btn ghost small" style="justify-self:start" data-edit>${ic("edit")}Ubah umpan balik</button>`;
    $("[data-edit]", box).onclick = () => renderFeedbackForm(box, r, r.status === "RAGU" || f.jenis === "koreksi");
    return;
  }
  if (r.status === "RAGU") return renderFeedbackForm(box, r, true);
  box.innerHTML = `<h3>Apakah hasil ini sesuai?</h3>
    <p class="muted small">Umpan balik Anda ditinjau admin lalu dipakai untuk melatih ulang agen.</p>
    <div class="fb-actions"><button class="btn" data-ok>${ic("check")}Ya, sesuai</button>
    <button class="btn ghost" data-no>${ic("edit")}Tidak, koreksi</button></div>`;
  $("[data-ok]", box).onclick = () => sendFeedback(box, r, { jenis: "benar" });
  $("[data-no]", box).onclick = () => renderFeedbackForm(box, r, true);
}
function renderFeedbackForm(box, r, koreksi) {
  let kelas = r.feedback?.kelas_benar ?? null, rating = r.feedback?.rating ?? null;
  box.innerHTML = `<h3>${r.status === "RAGU" ? "Bantu agen: menurut Anda, tingkat kematangannya apa?" : "Pilih tingkat kematangan yang benar"}</h3>
    <div class="class-pick">${KELAS.map((k, i) => `<button type="button" data-k="${i}" class="${kelas === i ? "on" : ""}">${mango(i)}${k}</button>`).join("")}</div>
    <div style="display:flex;gap:14px;align-items:center;flex-wrap:wrap"><span class="small muted">Seberapa membantu agen ini?</span>
      <div class="stars">${[1, 2, 3, 4, 5].map((n) => `<button type="button" data-s="${n}" aria-label="${n} bintang" class="${rating >= n ? "on" : ""}">${ic("star")}</button>`).join("")}</div></div>
    <textarea class="input" data-note placeholder="Catatan (opsional), misalnya: aroma sudah harum, kulit agak lembek." maxlength="500">${esc(r.feedback?.catatan || "")}</textarea>
    <div class="fb-actions"><button class="btn" data-send>Kirim koreksi</button>${r.status === "DITERIMA" ? `<button class="btn ghost" data-cancel>Batal</button>` : ""}</div>`;
  $$("[data-k]", box).forEach((b) => (b.onclick = () => { kelas = +b.dataset.k; $$("[data-k]", box).forEach((x) => x.classList.toggle("on", x === b)); }));
  $$("[data-s]", box).forEach((b) => (b.onclick = () => { rating = +b.dataset.s; $$("[data-s]", box).forEach((x) => x.classList.toggle("on", +x.dataset.s <= rating)); }));
  $("[data-cancel]", box)?.addEventListener("click", () => renderFeedback(box, r));
  $("[data-send]", box).onclick = () => {
    if (kelas == null) return toast("Pilih salah satu tingkat kematangan.", true);
    const jenis = r.status === "DITERIMA" && kelas === r.kelas_akhir ? "benar" : "koreksi";
    sendFeedback(box, r, { jenis, kelas_benar: kelas, rating, catatan: $("[data-note]", box).value.trim() || null });
  };
}
async function sendFeedback(box, r, body) {
  try {
    const nr = await api(`/scan/${r.scan_id}/correction`, { json: body });
    Object.assign(r, nr);
    toast(body.jenis === "benar" ? "Hasil dikonfirmasi" : "Koreksi terkirim");
    renderFeedback(box, r);
  } catch (e) { toast(e.message, true); }
}

/* ======================================================================= DETAIL */
async function pageScanDetail(id) {
  app.innerHTML = shell("/riwayat", `<div class="loading"><div class="spinner dark"></div></div>`);
  let r;
  try { r = await api(`/scan/${id}`); } catch (e) { $("#main").innerHTML = emptyHTML("Pemindaian tidak ditemukan", esc(e.message), false); return; }
  const rejected = r.foto.filter((f) => !f.valid);
  $("#main").innerHTML = `
    <div class="page-head"><div><a href="#/riwayat" class="small">Kembali ke riwayat</a><h1 style="margin-top:6px">Pemindaian #${r.scan_id}</h1>
      <p>${fmtTime(r.waktu)}${r.lot_nama ? " · Lot " + esc(r.lot_nama) : ""}</p></div>
      <button class="btn danger" id="del">${ic("trash")}Hapus pemindaian</button></div>
    <div style="max-width:760px">
      ${r.selesai ? resultHTML(r, true) : `<div class="panel"><span class="status ${r.status}" style="display:inline-flex;padding:5px 11px;border-radius:999px;font-weight:700;font-size:13px">${STATUS_TEXT[r.status]}</span>
        <p style="margin-top:12px">Pemindaian ini belum selesai: ${r.jumlah_foto} dari ${r.maks_foto} foto sudah dianalisis dan agen masih menunggu foto${r.jumlah_foto ? " sisi lain" : ""}.</p>
        ${r.probs ? miniProbs(r.probs) : ""}
        <a class="btn mango" style="margin-top:14px" href="#/pindai/${r.scan_id}">${ic("camera")}Lanjutkan pemindaian ini</a></div>`}
      ${rejected.length ? `<p class="small muted" style="margin-top:14px">${rejected.length} foto ditolak validator: ${rejected.map((f) => esc(f.alasan.join(" "))).join("; ")}</p>` : ""}
    </div>`;
  if (r.selesai) bindResult($(".result"), r, { onDelete: async (imageId) => {
    let d;
    try { d = await api(`/scan/${id}/photo/${imageId}`, { method: "DELETE" }); } catch (e) { return toast(e.message, true); }
    if (d.scan_dihapus) { toast("Foto terakhir dihapus, pemindaian ikut dihapus"); return go("/riwayat"); }
    toast("Foto dihapus"); pageScanDetail(id);
  } });
  $("#del").onclick = async () => {
    if (!(await confirmBox("Hapus pemindaian?", "Foto dan hasil analisis akan dihapus permanen dari server.", "Hapus"))) return;
    await api(`/scan/${id}`, { method: "DELETE" });
    toast("Pemindaian dihapus"); go("/riwayat");
  };
}

/* ======================================================================= RIWAYAT */
async function pageHistory() {
  const lots = await api("/lots").catch(() => []);
  const f = JSON.parse(sessionStorage.getItem("simangga_hf") || "{}");
  app.innerHTML = shell("/riwayat", `
    <div class="page-head"><div><h1>Riwayat pemindaian</h1><p>Saring berdasarkan tanggal, lot, status, atau tingkat kematangan.</p></div></div>
    <form class="filters" id="flt">
      <div class="field"><label for="fDari">Dari</label><input class="input" type="date" id="fDari" value="${f.dari || ""}"></div>
      <div class="field"><label for="fSampai">Sampai</label><input class="input" type="date" id="fSampai" value="${f.sampai || ""}"></div>
      <div class="field"><label for="fLot">Lot</label><select class="input" id="fLot"><option value="">Semua lot</option>
        ${lots.map((l) => `<option value="${l.lot_id}" ${f.lot_id == l.lot_id ? "selected" : ""}>${esc(l.nama)}</option>`).join("")}</select></div>
      <div class="field"><label for="fStatus">Status</label><select class="input" id="fStatus"><option value="">Semua status</option>
        ${["DITERIMA", "RAGU", "PERLU_FOTO_ULANG"].map((s) => `<option value="${s}" ${f.status === s ? "selected" : ""}>${STATUS_TEXT[s]}</option>`).join("")}</select></div>
      <div class="field"><label for="fKelas">Kematangan</label><select class="input" id="fKelas"><option value="">Semua</option>
        ${KELAS.map((k, i) => `<option value="${i}" ${f.kelas === String(i) ? "selected" : ""}>${k}</option>`).join("")}</select></div>
      <button class="btn ghost" type="reset" id="fReset">Atur ulang</button>
    </form>
    <div class="date-presets" id="presets">
      <span class="small muted">Rentang cepat:</span>
      <button type="button" class="chip-btn" data-days="0">Hari ini</button>
      <button type="button" class="chip-btn" data-days="1">Kemarin</button>
      <button type="button" class="chip-btn" data-days="7">7 hari terakhir</button>
      <button type="button" class="chip-btn" data-days="30">30 hari terakhir</button>
      <button type="button" class="chip-btn" data-days="all">Semua waktu</button>
    </div>
    <p class="hist-summary" id="histSum" aria-live="polite"></p>
    <div id="hist"></div>`);
  let offset = 0;
  // Tanggal lokal (YYYY-MM-DD); toISOString() memakai UTC sehingga bisa mundur sehari.
  const ymd = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  const fmtDay = (s) => new Date(s + "T00:00:00").toLocaleDateString("id-ID", { day: "numeric", month: "short", year: "numeric" });
  const linkDates = () => {
    // "Sampai" tidak boleh sebelum "Dari", dan sebaliknya.
    $("#fSampai").min = $("#fDari").value || "";
    $("#fDari").max = $("#fSampai").value || "";
  };
  const markPreset = () => {
    const dari = $("#fDari").value, sampai = $("#fSampai").value, today = new Date();
    $$("#presets .chip-btn").forEach((b) => {
      const v = b.dataset.days;
      let on;
      if (v === "all") on = !dari && !sampai;
      else {
        const from = new Date(today); from.setDate(today.getDate() - (v === "0" ? 0 : v === "1" ? 1 : +v - 1));
        const to = v === "1" ? from : today;
        on = dari === ymd(from) && sampai === ymd(to);
      }
      b.classList.toggle("on", on);
    });
  };
  const rangeText = (dari, sampai) => {
    if (dari && sampai) return dari === sampai ? `pada ${fmtDay(dari)}` : `${fmtDay(dari)} – ${fmtDay(sampai)}`;
    if (dari) return `sejak ${fmtDay(dari)}`;
    if (sampai) return `sampai ${fmtDay(sampai)}`;
    return "semua waktu";
  };
  const load = async () => {
    if ($("#fDari").value && $("#fSampai").value && $("#fDari").value > $("#fSampai").value) {
      [$("#fDari").value, $("#fSampai").value] = [$("#fSampai").value, $("#fDari").value];
      toast("Tanggal \"Dari\" dan \"Sampai\" ditukar agar rentangnya benar.");
    }
    linkDates(); markPreset();
    const q = { dari: $("#fDari").value, sampai: $("#fSampai").value, lot_id: $("#fLot").value, status: $("#fStatus").value, kelas: $("#fKelas").value };
    sessionStorage.setItem("simangga_hf", JSON.stringify(q));
    const qs = new URLSearchParams(Object.entries(q).filter(([, v]) => v !== "")); qs.set("limit", 20); qs.set("offset", offset);
    $("#hist").style.opacity = ".5";
    let d;
    try { d = await api("/history?" + qs); } catch (e) { $("#hist").style.opacity = ""; return toast(e.message, true); }
    $("#hist").style.opacity = "";
    $("#histSum").innerHTML = `Menampilkan <b>${d.total}</b> pemindaian · ${rangeText(q.dari, q.sampai)}`;
    $("#hist").innerHTML = d.items.length
      ? `<div class="list">${d.items.map((r) => rowHTML(r, true)).join("")}</div>
        <div class="pager"><span>${offset + 1}–${offset + d.items.length} dari ${d.total}</span>
        <span style="display:flex;gap:8px"><button class="btn ghost small" id="prev" ${offset ? "" : "disabled"}>Sebelumnya</button>
        <button class="btn ghost small" id="next" ${offset + 20 < d.total ? "" : "disabled"}>Berikutnya</button></span></div>`
      : emptyHTML(Object.values(q).some(Boolean) ? "Tidak ada yang cocok" : "Belum ada pemindaian",
          Object.values(q).some(Boolean) ? (q.dari || q.sampai ? `Tidak ada pemindaian ${rangeText(q.dari, q.sampai)}. Coba pilih tanggal lain atau atur ulang filter.` : "Ubah atau atur ulang filter.")
            : "Riwayat akan muncul setelah Anda memindai mangga.", !Object.values(q).some(Boolean));
    $("#prev")?.addEventListener("click", () => { offset -= 20; load(); });
    $("#next")?.addEventListener("click", () => { offset += 20; load(); });
  };
  $("#hist").addEventListener("click", async (e) => {
    const b = e.target.closest("[data-del]");
    if (!b) return;
    e.preventDefault(); e.stopPropagation();
    if (!(await confirmBox("Hapus pemindaian?", "Foto dan hasil analisis akan dihapus permanen dari server.", "Hapus"))) return;
    try { await api(`/scan/${b.dataset.del}`, { method: "DELETE" }); } catch (err) { return toast(err.message, true); }
    toast("Pemindaian dihapus");
    if (offset && $$("#hist .row").length === 1) offset = Math.max(0, offset - 20);
    load();
  });
  $("#flt").onchange = (e) => {
    // Pilih "Dari" = lihat satu hari itu; "Sampai" ikut ke tanggal yang sama, lalu bisa diubah untuk rentang lebih panjang.
    if (e.target.id === "fDari" && e.target.value) $("#fSampai").value = e.target.value;
    offset = 0; load();
  };
  $("#fReset").onclick = () => setTimeout(() => { offset = 0; load(); });
  $("#presets").addEventListener("click", (e) => {
    const b = e.target.closest("[data-days]");
    if (!b) return;
    const v = b.dataset.days, today = new Date();
    if (v === "all") { $("#fDari").value = ""; $("#fSampai").value = ""; }
    else {
      const from = new Date(today);
      from.setDate(today.getDate() - (v === "0" ? 0 : v === "1" ? 1 : +v - 1));
      $("#fDari").value = ymd(from);
      $("#fSampai").value = ymd(v === "1" ? from : today);
    }
    offset = 0; load();
  });
  load();
}

/* ======================================================================= LOT */
async function pageLots() {
  app.innerHTML = shell("/lot", `
    <div class="page-head"><div><h1>Lot & laporan</h1><p>Kelompokkan buah per panen, kiriman, atau keranjang, lalu unduh ringkasannya.</p></div>
      <button class="btn" id="newLot">${ic("plus")}Lot baru</button></div>
    <div id="lots"><div class="loading"><div class="spinner dark"></div></div></div>`);
  $("#newLot").onclick = newLot;
  const lots = await api("/lots");
  if (!lots.length) {
    $("#lots").innerHTML = `<div class="empty"><div class="ill"><img src="/assets/logo.svg" alt=""></div><h3>Belum ada lot</h3>
      <p>Buat lot, misalnya "Panen kebun A, 14 Des", lalu pilih lot itu saat memindai.</p><button class="btn" id="newLot2">${ic("plus")}Buat lot pertama</button></div>`;
    $("#newLot2").onclick = newLot;
    return;
  }
  $("#lots").innerHTML = `<div class="lots">${lots.map((l) => {
    const s = l.ringkasan, tot = Math.max(1, s.total);
    const parts = KELAS.map((k, i) => [s.per_kelas[k], COLORS[i]]).concat([[s.ragu, "var(--ragu)"], [s.belum_selesai, "var(--line)"]]);
    return `<article class="lot">
      <div class="lot-head"><div><h3>${esc(l.nama)}</h3><p class="small muted">${esc(l.lokasi || "Tanpa lokasi")} · dibuat ${fmtTime(l.tanggal)}</p></div>
        <button class="icon-btn" data-del="${l.lot_id}" aria-label="Hapus lot">${ic("trash")}</button></div>
      <div><div style="display:flex;justify-content:space-between;margin-bottom:6px"><b class="num">${s.total} buah</b><span class="small muted">${s.ragu} ragu</span></div>
        <div class="stack">${parts.map(([n, c]) => (n ? `<i style="width:${(n / tot) * 100}%;background:${c}"></i>` : "")).join("")}</div></div>
      <div class="legend">${KELAS.map((k, i) => `<span><i class="swatch" style="background:${COLORS[i]}"></i>${k} ${s.per_kelas[k]}</span>`).join("")}</div>
      <div class="lot-actions">
        <a class="btn small" href="/api/v1/lots/${l.lot_id}/report?format=pdf">${ic("download")}PDF</a>
        <a class="btn ghost small" href="/api/v1/lots/${l.lot_id}/report?format=csv">${ic("download")}CSV</a>
        <button class="btn ghost small" data-scan="${l.lot_id}">${ic("camera")}Pindai ke lot ini</button>
      </div></article>`;
  }).join("")}</div>`;
  $$("[data-scan]").forEach((b) => (b.onclick = () => { sessionStorage.setItem("simangga_lot", b.dataset.scan); go("/pindai"); }));
  $$("[data-del]").forEach((b) => (b.onclick = async () => {
    if (!(await confirmBox("Hapus lot?", "Lot dihapus, tetapi riwayat pemindaian di dalamnya tetap tersimpan tanpa lot.", "Hapus lot"))) return;
    await api(`/lots/${b.dataset.del}`, { method: "DELETE" }); toast("Lot dihapus"); pageLots();
  }));
}
function newLot() {
  const m = modal(`<h2>Lot baru</h2>
    <div class="field"><label for="lNama">Nama lot</label><input class="input" id="lNama" maxlength="80" placeholder="Panen kebun A, 14 Des"></div>
    <div class="field"><label for="lLok">Lokasi (opsional)</label><input class="input" id="lLok" maxlength="120" placeholder="Gudang Bekasi"></div>
    <div style="display:flex;gap:10px;justify-content:flex-end"><button class="btn ghost" data-close>Batal</button><button class="btn" id="lSave">Buat lot</button></div>`);
  $("#lNama", m.el).focus();
  $("#lSave", m.el).onclick = async () => {
    const nama = $("#lNama", m.el).value.trim();
    if (!nama) return toast("Isi nama lot.", true);
    const l = await api("/lots", { json: { nama, lokasi: $("#lLok", m.el).value.trim() || null } });
    sessionStorage.setItem("simangga_lot", l.lot_id);
    m.close(); toast("Lot dibuat"); location.hash === "#/lot" ? pageLots() : go("/lot");
  };
}

/* ======================================================================= PANDUAN */
function pageGuide() {
  const ciri = [
    "Kulit hijau tua merata, keras, belum ada semburat kuning.",
    "Hijau mulai terang, sedikit bintik, buah masih keras.",
    "Peralihan hijau ke kekuningan, mulai sedikit kenyal.",
    "Kuning kehijauan sampai kuning, harum, kenyal saat ditekan.",
    "Kuning tua/jingga, bintik cokelat banyak, lembek.",
  ];
  const sar = ["Olahan mangga muda", "Simpan suhu ruang", "Kirim / simpan sebentar", "Jual / konsumsi", "Segera konsumsi / olah"];
  app.innerHTML = shell("/panduan", `
    <div class="page-head"><div><h1>Panduan memotret</h1><p>Foto yang baik membuat agen lebih cepat yakin dan jarang meminta foto ulang.</p></div></div>
    <ol class="guide-steps" style="padding:0;margin:0 0 26px">
      <li><h3>Satu buah utuh</h3><p class="muted" style="margin-top:6px">Letakkan satu mangga di tengah bingkai, isi sekitar 60–80% foto. Foto berisi banyak buah dapat membuat hasil ragu.</p></li>
      <li><h3>Cahaya merata</h3><p class="muted" style="margin-top:6px">Gunakan cahaya siang yang tidak langsung. Hindari lampu kilat, bayangan tangan, dan latar yang terlalu gelap.</p></li>
      <li><h3>Sisi lain jika diminta</h3><p class="muted" style="margin-top:6px">Saat agen belum yakin, putar buah dan foto sisi lainnya. Hasil dari semua foto digabung dengan rata-rata probabilitas.</p></li>
    </ol>
    <div class="grid g2">
      <section class="panel"><h2 style="margin-bottom:6px">Lima tingkat kematangan</h2><p class="muted small">Ciri umum dan saran tindakan. Ciri pada varietas tertentu bisa berbeda.</p>
        <div class="ripeness-table">${KELAS.map((k, i) => `<div>${mango(i)}<b>${k}</b><p class="muted small">${ciri[i]} <br><span style="color:var(--ink)">Saran: ${sar[i]}</span></p></div>`).join("")}</div>
      </section>
      <section class="panel"><h2 style="margin-bottom:10px">Cara agen memutuskan</h2>
        <p class="muted">Model CNN (MobileNetV2) menghitung probabilitas kelima tingkat. Hasil <b>diterima</b> jika probabilitas tertinggi minimal <b>${pct(state.cfg?.tau)}</b> dan selisihnya dengan tingkat kedua minimal <b>${pct(state.cfg?.delta)}</b>.</p>
        <p class="muted" style="margin-top:10px">Jika belum memenuhi, agen meminta foto sisi lain hingga total <b>${state.cfg?.maks_foto ?? 3} foto</b>. Bila masih belum yakin, hasil ditandai <b>Ragu</b> beserta dua kemungkinan teratas, dan Anda diminta menilai manual.</p>
        <p class="muted" style="margin-top:10px">Sebelum dinilai, buah dipisahkan otomatis dari latar dan tangan, sehingga model hanya melihat kulit buah. Foto yang buram, terlalu gelap/terang, berisi lebih dari satu buah, atau buahnya terbelah ditolak dan tidak dihitung sebagai percobaan.</p>
        <p class="muted" style="margin-top:10px">Bila foto sangat berbeda dari foto-foto yang dipelajari model (latar, cahaya, atau varietas lain), agen tidak memberi hasil pasti dan meminta foto lain.</p>
        <p class="muted" style="margin-top:10px"><b>Batasan:</b> model dilatih dari mangga berkulit hijau (tipe harum manis/gadung) yang tetap hijau-kekuningan saat matang. Untuk varietas berkulit kuning/merah, hasil bisa kurang tepat. Kirim koreksi agar admin bisa melatih ulang agen.</p>
        <p class="disclaimer" style="margin-top:14px">Saran hanya berdasarkan penampilan kulit buah. SIMANGGA tidak menjamin rasa, kualitas, maupun keamanan konsumsi.</p>
        <p class="small muted" style="margin-top:14px">Model aktif: <b>${esc(state.cfg?.model_aktif || "belum ada")}</b></p>
      </section>
    </div>`);
}

/* ======================================================================= AKUN & SUS */
async function pageAccount() {
  const sus = await api("/sus/items");
  const ans = Array(10).fill(null);
  app.innerHTML = shell("/akun", `
    <div class="page-head"><div><h1>Akun & kuesioner</h1><p>Ubah kata sandi, dan bantu tim menilai kemudahan aplikasi lewat kuesioner SUS.</p></div></div>
    <div class="grid g2" style="align-items:start">
      <section class="panel">
        <h2>Kuesioner kemudahan penggunaan (SUS)</h2>
        <p class="muted small" style="margin-top:6px">10 pernyataan, skala 1 (sangat tidak setuju) sampai 5 (sangat setuju). Sekitar 2 menit.
          <span id="susPrev">${sus.terakhir ? `Skor Anda sebelumnya: <b>${sus.terakhir.skor}</b>.` : ""}</span></p>
        <div id="susList">${sus.items.map((q, i) => `<div class="sus-q"><b>${i + 1}. ${esc(q)}</b>
          <div class="likert" data-q="${i}"><small>Sangat tidak setuju</small>${[1, 2, 3, 4, 5].map((v) => `<button type="button" data-v="${v}">${v}</button>`).join("")}<small>Sangat setuju</small></div></div>`).join("")}</div>
        <div class="field" style="margin-top:14px"><label for="susKom">Komentar (opsional)</label><textarea class="input" id="susKom" maxlength="1000" placeholder="Apa yang paling membantu atau membingungkan?"></textarea></div>
        <button class="btn" id="susSend" style="margin-top:14px">Kirim kuesioner</button>
        <div id="susRes"></div>
      </section>
      <section class="panel">
        <h2>Ubah kata sandi</h2>
        <form id="pwForm" style="display:grid;gap:12px;margin-top:12px">
          <div class="field"><label for="pwOld">Kata sandi lama</label><input class="input" type="password" id="pwOld" autocomplete="current-password"></div>
          <div class="field"><label for="pwNew">Kata sandi baru</label><input class="input" type="password" id="pwNew" autocomplete="new-password" minlength="6"></div>
          <div class="field"><label for="pwNew2">Ulangi kata sandi baru</label><input class="input" type="password" id="pwNew2" autocomplete="new-password"></div>
          <button class="btn" type="submit" style="justify-self:start">Simpan kata sandi</button>
        </form>
        <p class="small muted" style="margin-top:14px">Masuk sebagai <b>${esc(state.user.username)}</b> (${state.user.peran}). Sesi di perangkat lain akan dikeluarkan setelah kata sandi diganti.</p>
      </section>
    </div>`);
  $$(".likert").forEach((row) => $$("button", row).forEach((b) => (b.onclick = () => {
    ans[+row.dataset.q] = +b.dataset.v;
    $$("button", row).forEach((x) => x.classList.toggle("on", x === b));
  })));
  $("#susSend").onclick = async () => {
    const miss = ans.findIndex((v) => v == null);
    if (miss >= 0) return toast(`Pernyataan nomor ${miss + 1} belum dijawab.`, true);
    const btn = $("#susSend");
    btn.disabled = true;
    try {
      const r = await api("/sus", { json: { jawaban: ans, komentar: $("#susKom").value.trim() || null } });
      // Kosongkan formulir setelah terkirim agar siap diisi lagi.
      ans.fill(null);
      $$(".likert button.on").forEach((x) => x.classList.remove("on"));
      $("#susKom").value = "";
      $("#susPrev").innerHTML = `Skor Anda sebelumnya: <b>${r.skor}</b>.`;
      $("#susRes").innerHTML = `<div class="fb-done" style="margin-top:14px">${ic("check")}<div>Terima kasih! Skor SUS Anda <b>${r.skor}</b> dari 100. Jawaban sudah tersimpan dan formulir dikosongkan.</div></div>`;
      toast("Kuesioner terkirim");
      $("#susRes").scrollIntoView({ behavior: "smooth", block: "center" });
    } catch (e) { toast(e.message, true); }
    finally { btn.disabled = false; }
  };
  $("#pwForm").onsubmit = async (e) => {
    e.preventDefault();
    if ($("#pwNew").value !== $("#pwNew2").value) return toast("Kata sandi baru tidak sama.", true);
    if ($("#pwNew").value.length < 6) return toast("Kata sandi baru minimal 6 karakter.", true);
    try { await api("/auth/password", { json: { lama: $("#pwOld").value, baru: $("#pwNew").value } }); toast("Kata sandi diganti"); e.target.reset(); }
    catch (err) { toast(err.message, true); }
  };
}

render();
