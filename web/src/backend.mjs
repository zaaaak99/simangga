/* SIMANGGA — "server" yang berjalan di perangkat.
 * Menggantikan API FastAPI (apps/api/main.py): rute /api/v1/... dijawab di sini.
 * Data disimpan di Supabase lewat fungsi public.sm_* (supabase/web_api.sql); model AI berjalan lokal (engine.mjs).
 */
import { decide, retakeHint, CLASS_NAMES, CONFIG, DITERIMA, PERLU_FOTO_ULANG, RAGU } from "./engine.mjs";

const CFG = window.SIMANGGA_CONFIG || {};
const TOKEN_KEY = "simangga_token";
const OPEN = new Set(["MENUNGGU_FOTO", PERLU_FOTO_ULANG]);

const RECOMMENDATIONS = {
  0: { judul: "Belum siap dipetik/dikonsumsi", saran: "Buah masih sangat muda. Belum disarankan dipetik atau dikonsumsi sebagai buah matang. Dapat dipakai untuk olahan yang memakai mangga muda.", aksi: "Olahan mangga muda", ikon: "sprout" },
  1: { judul: "Tunggu / simpan dulu", saran: "Belum matang. Tunggu atau simpan terlebih dahulu pada suhu ruang.", aksi: "Simpan suhu ruang", ikon: "clock" },
  2: { judul: "Cocok untuk dikirim", saran: "Mendekati matang. Cocok untuk dikirim atau disimpan sebentar sebelum dijual.", aksi: "Kirim / simpan sebentar", ikon: "truck" },
  3: { judul: "Siap dikonsumsi / dijual", saran: "Siap dikonsumsi atau dijual.", aksi: "Jual / konsumsi", ikon: "check" },
  4: { judul: "Segera konsumsi / olah", saran: "Sebaiknya segera dikonsumsi atau diolah, tidak cocok disimpan lama.", aksi: "Prioritaskan segera", ikon: "alert" },
};
const UNCERTAIN = { judul: "Perlu penilaian manual", saran: "Agen belum cukup yakin setelah beberapa foto. Nilai kematangan secara manual (warna, aroma, dan kekenyalan buah), lalu kirim koreksi agar agen belajar.", aksi: "Cek manual", ikon: "help" };
const DISCLAIMER = "Saran hanya berdasarkan penampilan kulit buah. SIMANGGA tidak menjamin rasa, kualitas, maupun keamanan konsumsi.";
const SUS_ITEMS = [
  "Saya rasa saya akan sering menggunakan aplikasi ini.", "Saya merasa aplikasi ini sederhana dan tidak rumit.",
  "Saya merasa aplikasi ini mudah digunakan.", "Saya rasa saya bisa memakai aplikasi ini tanpa bantuan orang teknis.",
  "Saya merasa fitur-fitur aplikasi ini terpadu dengan baik.", "Saya merasa aplikasi ini konsisten dari satu halaman ke halaman lain.",
  "Saya rasa kebanyakan orang akan cepat belajar memakai aplikasi ini.", "Saya merasa aplikasi ini nyaman dan praktis untuk dipakai.",
  "Saya merasa yakin saat menggunakan aplikasi ini.", "Saya bisa langsung memakai aplikasi ini tanpa perlu banyak belajar dulu.",
];
const STATUS_LABEL = { DITERIMA: "Diterima", RAGU: "Ragu", PERLU_FOTO_ULANG: "Belum selesai", MENUNGGU_FOTO: "Belum selesai" };

class ApiError extends Error { constructor(status, msg) { super(msg); this.status = status; } }

/* ------------------------------------------------------------------ Supabase RPC */
const token = () => { try { return localStorage.getItem(TOKEN_KEY); } catch { return null; } };
const setToken = (t) => { try { t ? localStorage.setItem(TOKEN_KEY, t) : localStorage.removeItem(TOKEN_KEY); } catch {} };

async function rpc(fn, params = {}) {
  if (!CFG.supabaseUrl || !CFG.supabaseKey) throw new ApiError(500, "Alamat Supabase belum diatur (assets/local/config.js).");
  let r, text;
  const ac = new AbortController(), timer = setTimeout(() => ac.abort(), fn === "sm_image_add" ? 90000 : 30000);
  try {
    r = await fetch(`${CFG.supabaseUrl}/rest/v1/rpc/${fn}`, { signal: ac.signal,
      method: "POST", headers: { apikey: CFG.supabaseKey, "Content-Type": "application/json" }, body: JSON.stringify(params) });
    text = await r.text();
  } catch { throw new ApiError(0, "Tidak dapat terhubung ke server data. Periksa koneksi internet."); }
  finally { clearTimeout(timer); }
  const data = text ? JSON.parse(text) : null;
  if (!r.ok) {
    const m = /^(\d{3}):(.*)$/s.exec((data && data.message) || "");
    if (m) throw new ApiError(+m[1], m[2]);
    if (r.status === 404 && data?.code === "PGRST202") throw new ApiError(503, "Database Supabase belum disiapkan (fungsi sm_* belum ada). Jalankan workflow setup-supabase.");
    throw new ApiError(r.status, (data && data.message) || "Permintaan gagal (" + r.status + ")");
  }
  return data;
}
const tok = () => ({ p_token: token() });

/* ------------------------------------------------------------------ mesin AI (berjalan di worker.js) */
const V = new URL(import.meta.url).search;
const LITE_KEY = "simangga_lite", BUSY_KEY = "simangga_busy";
const store = { get: (k) => { try { return JSON.parse(localStorage.getItem(k)); } catch { return null; } },
                set: (k, v) => { try { v == null ? localStorage.removeItem(k) : localStorage.setItem(k, JSON.stringify(v)); } catch {} } };
/* Mode ringan: tanpa model pengenal 89 MB, untuk HP bermemori kecil. Berlaku 7 hari lalu dicoba lengkap lagi. */
const isLite = () => Date.now() - (store.get(LITE_KEY) || 0) < 7 * 864e5;
const CLIP_STAGE = "siapkan:models/clip_vision.onnx";
const COMPUTE_LIMIT = 90000;  // satu tahap hitung tanpa kabar selama ini dianggap macet
class StuckError extends Error {}

let W = null; // {worker, pending, stage, beat, text}
function showStatus(text) { const el = document.querySelector(".analyzing span"); if (el && text) el.textContent = text; }
const isDownload = (w) => w.dl && w.dl.got < w.dl.total;
function killWorker(err) {
  const w = W; W = null; if (!w) return;
  clearInterval(w.timer); w.worker.terminate();
  for (const p of w.pending.values()) p.rej(err);
}
let filesPromise = null;
const files = () => (filesPromise ||= fetch("files.json" + V).then((r) => r.json()).catch((e) => { filesPromise = null; throw e; }));
async function worker() {
  const list = await files();
  if (W) return W;
  const w = W = { worker: new Worker(new URL("./worker.js" + V, import.meta.url)), pending: new Map(), stage: "mulai", beat: Date.now(), text: "Menyiapkan mesin AI…", dl: null, seq: 0 };
  w.worker.onmessage = ({ data: m }) => {
    w.beat = Date.now();
    if (m.type === "stage") { w.stage = m.stage; w.text = m.text; if (!isDownload(w) && w.stage !== CLIP_STAGE) showStatus(w.text); if (w.busy || w.stage === CLIP_STAGE) store.set(BUSY_KEY, { t: Date.now(), stage: w.stage }); }
    else if (m.type === "download") {
      w.dl = m;
      const mb = (n) => (n / 1e6).toFixed(0);
      w.dlText = `Mengunduh model AI (sekali saja)… ${mb(m.got)} dari ${mb(m.total)} MB`;
      showStatus(isDownload(w) ? w.dlText : w.text);
    } else if (m.id === "rec") {
      if (!m.ok) w.rec = false; // dicoba lagi pada pindai berikutnya
      if (!w.busy) store.set(BUSY_KEY, null);
    } else { const p = w.pending.get(m.id); w.pending.delete(m.id); p && (m.ok ? p.res(m.result) : p.rej(new Error(m.error))); }
  };
  w.worker.onerror = (e) => { e.preventDefault?.(); if (W === w) killWorker(new StuckError("worker mati: " + (e.message || "tanpa pesan"))); };
  // unduhan punya batas waktu sendiri di worker (20 detik x 4 percobaan), jadi yang dipantau di sini tahap hitung
  // bila layar dikunci atau tab ditinggal, waktu jeda tidak dihitung
  let tick = Date.now();
  w.timer = setInterval(() => { const gap = Date.now() - tick; tick = Date.now(); if (gap > 6000) w.beat += gap; if (w.pending.size && Date.now() - w.beat > (isDownload(w) || w.stage === "unduh-mesin" ? 180000 : COMPUTE_LIMIT)) { if (w.stage === CLIP_STAGE) store.set(LITE_KEY, Date.now()); killWorker(new StuckError("macet di tahap " + w.stage)); } }, 2000);
  call(w, "init", { base: new URL("./", location.href).href.replace(/[^/]*$/, ""), files: list, lite: isLite(), v: V }).catch((e) => { if (W === w) killWorker(e); });
  return w;
}
function call(w, cmd, data, transfer = []) {
  return new Promise((res, rej) => { const id = ++w.seq; if (!w.pending.size) w.beat = Date.now(); w.pending.set(id, { res, rej }); w.worker.postMessage({ id, cmd, ...data }, transfer); });
}
const logError = (pesan, extra = {}) => rpc("sm_log", { ...tok(), p_jenis: "error", p_meta: { pesan: String(pesan).slice(0, 300), ringan: isLite(), ua: navigator.userAgent.slice(0, 160), ...extra } }).catch(() => {});

/** Unduh pengenal mangga/bukan (89 MB) di latar belakang, setelah model utama siap. Gagal pun tidak apa-apa. */
function loadRecognizer(w) {
  const c = navigator.connection;
  if (w.rec || isLite() || (c && (c.saveData || /2g/.test(c.effectiveType || "")))) return;
  w.rec = true;
  // unduhan ini tidak dihitung sebagai "macet": pemantauan hanya berlaku saat model sedang disiapkan
  w.worker.postMessage({ id: "rec", cmd: "recognizer" });
}

/** Analisis dengan pengaman: bila macet atau kehabisan memori, ulangi sekali dalam mode ringan. */
async function analyzeSafe(args) {
  for (let attempt = 0; ; attempt++) {
    let w = null;
    try {
      w = await worker(); w.busy = true;
      showStatus(isDownload(w) ? w.dlText : w.text);
      const a = await call(w, "analyze", { args });
      loadRecognizer(w);
      return a;
    } catch (e) {
      const stage = w?.stage, net = /Unduhan|fetch|network|Load failed/i.test(e.message);
      logError(e.message, { tahap: stage, percobaan: attempt + 1 });
      if (net) throw new ApiError(0, "Unduhan model AI terputus. Periksa koneksi internet, lalu kirim fotonya lagi. Unduhan yang sudah selesai tidak diulang.");
      if (attempt) throw new ApiError(500, "HP ini belum berhasil menjalankan analisis. Tutup tab dan aplikasi lain, lalu coba lagi, atau pakai Chrome/Safari versi terbaru.");
      killWorker(e); store.set(LITE_KEY, Date.now());
      showStatus("Mencoba lagi dengan mode ringan…");
    } finally { if (w) w.busy = false; store.set(BUSY_KEY, null); }
  }
}
/* Halaman dimuat ulang paksa oleh browser (memori habis) saat menghitung: pakai mode ringan mulai sekarang. */
{
  const b = store.get(BUSY_KEY); store.set(BUSY_KEY, null);
  if (b && Date.now() - b.t < 120000 && b.stage !== "unduh-mesin" && token()) { store.set(LITE_KEY, Date.now()); logError("halaman tertutup saat analisis", { tahap: b.stage }); }
}

/* ------------------------------------------------------------------ katalog model */
let catalogPromise = null;
const catalog = () => (catalogPromise ||= fetch("models/catalog.json").then((r) => r.json()));
async function activeVersion() {
  const [cat, cfg] = await Promise.all([catalog(), rpc("sm_config").catch(() => ({}))]);
  if (cfg.model_aktif && cat.some((c) => c.versi === cfg.model_aktif)) return cfg.model_aktif;
  const cmp = (a, b) => { for (let i = 0; i < 3; i++) { const x = +a.rank[i], y = +b.rank[i]; if (x !== y) return y - x; } return 0; };
  return [...cat].sort(cmp)[0]?.versi || null;
}
const heads = {};
async function headOf(ver) {
  if (!heads[ver]) heads[ver] = fetch(`models/${ver}/head.json`).then((r) => r.json());
  return heads[ver];
}

/* ------------------------------------------------------------------ citra */
const SIG = { jpeg: [0xff, 0xd8, 0xff], png: [0x89, 0x50, 0x4e, 0x47] };
function sniff(u8) {
  for (const [k, s] of Object.entries(SIG)) if (s.every((b, i) => u8[i] === b)) return k;
  return null;
}
async function decodeFile(file) {
  const bmp = await createImageBitmap(file, { imageOrientation: "from-image" });
  // foto 12–48 MP dikecilkan saat dibaca: hemat memori, dan Safari menolak kanvas di atas 16 MP
  const k = Math.min(1, 2560 / Math.max(bmp.width, bmp.height)), origW = bmp.width, origH = bmp.height;
  const c = document.createElement("canvas"); c.width = Math.round(origW * k); c.height = Math.round(origH * k);
  const g = c.getContext("2d", { willReadFrequently: true }); g.imageSmoothingQuality = "high"; g.drawImage(bmp, 0, 0, c.width, c.height); bmp.close?.();
  const rgba = g.getImageData(0, 0, c.width, c.height).data, n = c.width * c.height, rgb = new Uint8Array(n * 3);
  for (let i = 0; i < n; i++) { rgb[i * 3] = rgba[i * 4]; rgb[i * 3 + 1] = rgba[i * 4 + 1]; rgb[i * 3 + 2] = rgba[i * 4 + 2]; }
  const out = { data: rgb, width: c.width, height: c.height, origW, origH };
  c.width = c.height = 0;
  return out;
}
function toJpeg(im, maxSide, q) {
  let { width: w, height: h } = im;
  const c = document.createElement("canvas"); c.width = w; c.height = h;
  const g = c.getContext("2d"), id = g.createImageData(w, h);
  for (let i = 0; i < w * h; i++) { id.data[i * 4] = im.data[i * 3]; id.data[i * 4 + 1] = im.data[i * 3 + 1]; id.data[i * 4 + 2] = im.data[i * 3 + 2]; id.data[i * 4 + 3] = 255; }
  g.putImageData(id, 0, 0);
  const s = Math.min(1, maxSide / Math.max(w, h));
  if (s < 1) {
    const c2 = document.createElement("canvas"); c2.width = Math.round(w * s); c2.height = Math.round(h * s);
    const g2 = c2.getContext("2d"); g2.imageSmoothingQuality = "high"; g2.drawImage(c, 0, 0, c2.width, c2.height);
    return c2.toDataURL("image/jpeg", q);
  }
  return c.toDataURL("image/jpeg", q);
}
async function sha256Hex(buf) {
  const h = await crypto.subtle.digest("SHA-256", buf);
  return [...new Uint8Array(h)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

/* ------------------------------------------------------------------ tampilan pemindaian (controller.view) */
function view(d) {
  const s = d.scan;
  const foto = d.images.map((r) => ({
    image_id: r.image_id, valid: !!r.valid, waktu: r.waktu, alasan: r.alasan ? JSON.parse(r.alasan) : [],
    skor_blur: r.skor_blur, skor_cahaya: r.skor_cahaya, url: r.img || null, cam_url: r.cam || null, input_url: r.inp || null,
    ood: r.ood == null ? null : !!r.ood, probs: r.p_1 != null ? [r.p_1, r.p_2, r.p_3, r.p_4, r.p_5] : null, latency_ms: r.latency_ms,
  }));
  const status = s.status, final = s.kelas_akhir;
  const rec = status === DITERIMA || status === RAGU ? (final != null ? RECOMMENDATIONS[final] : UNCERTAIN) : null;
  let label = null;
  if (status === DITERIMA) label = CLASS_NAMES[final];
  else if (status === RAGU) {
    const [a, b] = [s.kelas_teratas, s.kelas_kedua].sort((x, y) => x - y);
    label = b - a === 1 ? `Ragu (${CLASS_NAMES[a]} – ${CLASS_NAMES[b]})` : "Ragu";
  }
  return {
    scan_id: s.scan_id, waktu: s.waktu, status, lot_id: s.lot_id, lot_nama: s.lot_nama, label, kelas_akhir: final,
    kelas_teratas: s.kelas_teratas, kelas_kedua: s.kelas_kedua, probs: s.probs ? JSON.parse(s.probs) : null,
    p_maks: s.p_maks, margin: s.margin, jumlah_foto: s.jumlah_foto, maks_foto: CONFIG.MAX_PHOTOS, versi_model: s.versi_model,
    tau: s.tau, delta: s.delta, kelas: CLASS_NAMES, rekomendasi: rec, disclaimer: rec ? DISCLAIMER : null,
    foto, feedback: d.feedback, selesai: !OPEN.has(status),
  };
}
const getScan = async (id) => rpc("sm_scan_get", { ...tok(), p_scan: +id });

function agentMessage(d, lastOod) {
  const top = CLASS_NAMES[d.top_class], sec = CLASS_NAMES[d.second_class], pc = (v) => Math.round(v * 100) + "%";
  if (d.status === DITERIMA) return { aksi: "TAMPILKAN_HASIL", pesan: `Saya yakin buah ini ${top} (${pc(d.p1)})${d.n_photos > 1 ? ` dari ${d.n_photos} foto` : ""}.` };
  if (d.status === PERLU_FOTO_ULANG) {
    const pesan = d.ood_blocked || lastOod
      ? `Model condong ke ${top} (${pc(d.p1)}), tetapi foto ini berbeda dari foto-foto yang saya pelajari, jadi saya belum berani memastikan. Boleh kirim foto lain? (foto ${d.n_photos + 1} dari maks. ${CONFIG.MAX_PHOTOS})`
      : `Saya belum cukup yakin: antara ${top} (${pc(d.p1)}) dan ${sec} (${pc(d.p2)}). Boleh kirim foto dari sisi lain? (foto ${d.n_photos + 1} dari maks. ${CONFIG.MAX_PHOTOS})`;
    return { aksi: "MINTA_FOTO_ULANG", pesan, tips: [retakeHint(d.n_photos, d.ood_blocked || lastOod)] };
  }
  const pesan = d.ood_blocked
    ? `Setelah ${d.n_photos} foto, foto-foto ini tetap berbeda dari data yang saya pelajari (kemungkinan latar, cahaya, atau varietas lain). Hasil ditandai Ragu; dugaan terdekat ${top}.`
    : `Setelah ${d.n_photos} foto saya masih ragu antara ${top} dan ${sec}. Hasil ditandai Ragu dan disarankan penilaian manual.`;
  return { aksi: "TANDAI_RAGU", pesan };
}

/** Putuskan ulang dari semua foto valid lalu simpan status scan (controller._decide). */
async function redecide(scanId, ver) {
  const d0 = await getScan(scanId);
  const valid = d0.images.filter((i) => i.valid && i.p_1 != null);
  if (!valid.length) {
    await rpc("sm_scan_set", { ...tok(), p_scan: scanId, p: { status: "MENUNGGU_FOTO", jumlah_foto: 0 } });
    return null;
  }
  const h = await headOf(ver);
  const d = decide(valid.map((i) => [i.p_1, i.p_2, i.p_3, i.p_4, i.p_5]), h.tau_per_class || h.tau, h.delta, CONFIG.MAX_PHOTOS, valid.map((i) => !!i.ood));
  await rpc("sm_scan_set", { ...tok(), p_scan: scanId, p: {
    status: d.status, kelas_akhir: d.final_class, kelas_teratas: d.top_class, kelas_kedua: d.second_class, p_maks: d.p1, p_kedua: d.p2,
    margin: d.margin, probs: JSON.stringify(d.probs), jumlah_foto: d.n_photos, versi_model: ver, tau: d.tau_used, delta: h.delta } });
  return d;
}

async function addPhoto(scanId, file, lotId) {
  const ver = await activeVersion();
  if (!ver) throw new ApiError(503, "Belum ada model aktif.");
  const me = await rpc("sm_me", tok());
  const buf = await file.arrayBuffer();
  const u8 = new Uint8Array(buf);
  let im = null, reasons = [], tips = [];
  const fmt = sniff(u8);
  if (buf.byteLength > CONFIG.MAX_UPLOAD_MB * 1024 * 1024) { reasons = [`Ukuran berkas melebihi ${CONFIG.MAX_UPLOAD_MB} MB.`]; tips = ["Kecilkan resolusi foto atau gunakan kamera bawaan aplikasi."]; }
  else if (!fmt) { reasons = ["Berkas bukan citra yang dapat dibaca."]; tips = ["Unggah foto berformat JPG atau PNG."]; }
  else { try { im = await decodeFile(file); } catch { reasons = ["Berkas bukan citra yang dapat dibaca."]; tips = ["Unggah foto berformat JPG atau PNG."]; } }
  if (scanId) {
    const cur = await getScan(scanId);
    if (!OPEN.has(cur.scan.status)) throw new ApiError(409, "Pemindaian ini sudah selesai. Hapus salah satu foto untuk menggantinya, atau mulai pemindaian baru untuk buah lain.");
  }
  let a;
  if (im) {
    const { origW, origH, ...px } = im;
    a = await analyzeSafe({ im: px, origW, origH, nbytes: buf.byteLength, shaHex: await sha256Hex(buf), version: ver });
    showStatus("Menyimpan hasil…");
  } else a = { valid: false, reasons, tips, bukan_mangga: false, blur: null, bright: null };
  // baru dibuat setelah analisis selesai, supaya kegagalan tidak meninggalkan pemindaian kosong di riwayat
  if (!scanId) scanId = await rpc("sm_scan_create", { ...tok(), p_lot: lotId ? +lotId : null });

  if (!a.valid) {
    await rpc("sm_image_add", { ...tok(), p_scan: scanId, p: { valid: 0, alasan: JSON.stringify(a.reasons), skor_blur: a.blur, skor_cahaya: a.bright } });
    rpc("sm_log", { ...tok(), p_jenis: "foto_ditolak", p_meta: { scan_id: scanId, alasan: a.reasons, pengenal: a.dikenali || null } }).catch(() => {});
    const v = view(await getScan(scanId));
    v.agent = { aksi: "TOLAK_FOTO", tips: a.tips, gagal: a.bukan_mangga,
      pesan: a.bukan_mangga ? "Mohon maaf, analisis gagal. Sepertinya foto yang dikirim bukan buah mangga, sehingga sistem belum dapat menilai tingkat kematangannya."
                            : "Foto belum layak dianalisis. " + a.reasons.join(" ") };
    return v;
  }
  const p = a.probs;
  await rpc("sm_image_add", { ...tok(), p_scan: scanId, p: {
    valid: 1, skor_blur: a.blur, skor_cahaya: a.bright, p_1: p[0], p_2: p[1], p_3: p[2], p_4: p[3], p_5: p[4],
    versi_model: ver, latency_ms: Math.round(a.ms * 100) / 100, ood_score: a.ood_score, ood: a.ood ? 1 : 0,
    img: toJpeg(a.work, 800, 0.85), inp: toJpeg(a.input, 224, 0.9), cam: toJpeg(a.cam, 448, 0.85), thumb: toJpeg(a.work, 200, 0.8) } });
  const d = await redecide(scanId, ver);
  rpc("sm_log", { ...tok(), p_jenis: "pemindaian", p_meta: { scan_id: scanId, status: d.status, foto_ke: d.n_photos, p1: Math.round(d.p1 * 1000) / 1000,
    ood: a.ood, latency_ms: Math.round(a.ms), dataset: a.ref || null, perangkat: true } }).catch(() => {});
  const v = view(await getScan(scanId));
  v.agent = agentMessage(d, a.ood);
  if (a.ref && d.status === DITERIMA && d.n_photos === 1)
    v.agent.pesan = `Foto ini ada di dataset berlabel ${CLASS_NAMES[a.ref.label]}, jadi buah ini ${CLASS_NAMES[a.ref.label]}.`;
  void me;
  return v;
}

async function deletePhoto(scanId, imageId) {
  const r = await rpc("sm_image_delete", { ...tok(), p_scan: scanId, p_image: imageId });
  if (!r.valid_tersisa) {
    await rpc("sm_scan_delete", { ...tok(), p_scan: scanId });
    return { scan_id: scanId, scan_dihapus: true, jumlah_foto: 0, selesai: false };
  }
  const ver = (await getScan(scanId)).scan.versi_model || (await activeVersion());
  const d = await redecide(scanId, ver);
  rpc("sm_log", { ...tok(), p_jenis: "foto_dihapus", p_meta: { scan_id: scanId, image_id: imageId, status_baru: d ? d.status : "MENUNGGU_FOTO" } }).catch(() => {});
  const v = view(await getScan(scanId));
  if (!d) v.agent = { aksi: "MINTA_FOTO", pesan: "Foto dihapus. Silakan kirim foto buah yang baru." };
  else { v.agent = agentMessage(d, false); v.agent.pesan = "Foto dihapus. " + v.agent.pesan; }
  v.scan_dihapus = false;
  return v;
}

/* ------------------------------------------------------------------ laporan */
function summarize(scans) {
  const per = Object.fromEntries(CLASS_NAMES.map((c) => [c, 0])); let ragu = 0, belum = 0;
  for (const s of scans) { if (s.status === DITERIMA) per[CLASS_NAMES[s.kelas_akhir]]++; else if (s.status === RAGU) ragu++; else belum++; }
  return { per_kelas: per, ragu, belum_selesai: belum, total: scans.length };
}
const kelasText = (s) => s.status === DITERIMA ? CLASS_NAMES[s.kelas_akhir] : s.status === RAGU ? `Ragu (${CLASS_NAMES[s.kelas_teratas]} / ${CLASS_NAMES[s.kelas_kedua]})` : "-";
const nowStr = () => { const d = new Date(), z = (n) => String(n).padStart(2, "0"); return `${d.getFullYear()}-${z(d.getMonth() + 1)}-${z(d.getDate())} ${z(d.getHours())}:${z(d.getMinutes())}`; };

function reportCsv(lot, scans) {
  const sm = summarize(scans), versi = [...new Set(scans.map((s) => s.versi_model).filter(Boolean))].sort().join(", ") || "-";
  const q = (v) => { const s = String(v ?? ""); return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s; };
  const rows = [["Laporan Lot SIMANGGA"], ["Lot", lot.nama], ["Lokasi", lot.lokasi || "-"], ["Dibuat", nowStr()], ["Versi model", versi], [], ["Ringkasan"],
    ...Object.entries(sm.per_kelas), ["Ragu", sm.ragu], ["Belum selesai", sm.belum_selesai], ["Total", sm.total], [],
    ["scan_id", "waktu", "status", "kelas", "keyakinan", "margin", "jumlah_foto", "versi_model"],
    ...scans.map((s) => [s.scan_id, s.waktu, STATUS_LABEL[s.status] || s.status, kelasText(s), s.p_maks != null ? s.p_maks.toFixed(3) : "",
      s.margin != null ? s.margin.toFixed(3) : "", s.jumlah_foto, s.versi_model || ""])];
  return new Blob(["\ufeff" + rows.map((r) => r.map(q).join(",")).join("\r\n") + "\r\n"], { type: "text/csv" });
}

function reportPdf(lot, scans, owner) {
  const { jsPDF } = window.jspdf;
  const doc = new jsPDF({ unit: "mm", format: "a4" });
  const green = [31, 92, 58], light = [238, 245, 239], L = 20, Wd = 170;
  let y = 22;
  const sm = summarize(scans), versi = [...new Set(scans.map((s) => s.versi_model).filter(Boolean))].sort().join(", ") || "-";
  doc.setProperties({ title: `Laporan Lot ${lot.nama}`, author: "SIMANGGA" });
  doc.setFont("helvetica", "bold").setFontSize(20).setTextColor(...green).text("Laporan Lot SIMANGGA", L, y);
  y += 6; doc.setFont("helvetica", "normal").setFontSize(10).setTextColor(91, 107, 96).text("Sistem Cerdas Pendeteksi Kematangan Buah Mangga", L, y);
  y += 9; doc.setTextColor(20, 20, 20);
  for (const [k, v] of [["Nama lot", lot.nama], ["Lokasi", lot.lokasi || "-"], ["Pemilik", owner], ["Tanggal lot", (lot.tanggal || "").slice(0, 10)], ["Dibuat", nowStr()], ["Versi model", versi]]) {
    doc.setFont("helvetica", "bold").text(k, L, y); doc.setFont("helvetica", "normal").text(String(v), L + 40, y); y += 6;
  }
  const table = (head, rows, widths, opt = {}) => {
    const rowH = opt.rowH || 7;
    const drawRow = (cells, fill, bold, color) => {
      if (y + rowH > 280) { doc.addPage(); y = 20; drawRow(head, green, true, [255, 255, 255]); }
      if (fill) { doc.setFillColor(...fill); doc.rect(L, y - 5, widths.reduce((a, b) => a + b, 0), rowH, "F"); }
      doc.setFont("helvetica", bold ? "bold" : "normal").setTextColor(...(color || [20, 20, 20]));
      let x = L; cells.forEach((c, i) => { const t = doc.splitTextToSize(String(c), widths[i] - 3)[0]; doc.text(t, x + 1.5, y); x += widths[i]; });
      y += rowH;
    };
    drawRow(head, green, true, [255, 255, 255]);
    rows.forEach((r, i) => drawRow(r, opt.fill ? opt.fill(r, i) : i % 2 ? light : null, opt.bold ? opt.bold(r, i) : false));
  };
  y += 6; doc.setFont("helvetica", "bold").setFontSize(10).text("Ringkasan per tingkat kematangan", L, y); y += 7;
  const pc = (v) => (sm.total ? ((v / sm.total) * 100).toFixed(1) : "0.0") + "%";
  const r1 = [...Object.entries(sm.per_kelas), ["Ragu", sm.ragu], ["Belum selesai", sm.belum_selesai]].map(([k, v]) => [k, v, pc(v)]);
  r1.push(["Total", sm.total, sm.total ? "100%" : "0%"]);
  doc.setFontSize(10);
  table(["Tingkat", "Jumlah buah", "Persentase"], r1, [70, 40, 40], { fill: (r, i) => (r[0] === "Ragu" ? [255, 244, 220] : i % 2 ? light : null), bold: (r) => r[0] === "Total" });
  y += 6; doc.setFont("helvetica", "bold").setTextColor(20, 20, 20).text("Rincian pemindaian", L, y); y += 7;
  doc.setFontSize(8.5);
  table(["ID", "Waktu", "Status", "Hasil", "Keyakinan", "Foto"], scans.map((s) => [s.scan_id, (s.waktu || "").replace("T", " ").slice(0, 16),
    STATUS_LABEL[s.status] || s.status, kelasText(s), s.p_maks != null ? Math.round(s.p_maks * 100) + "%" : "-", s.jumlah_foto]), [13, 33, 26, 56, 22, 14], { rowH: 6 });
  y += 6; if (y > 270) { doc.addPage(); y = 20; }
  doc.setFont("helvetica", "normal").setFontSize(8.5).setTextColor(122, 106, 58)
    .text(doc.splitTextToSize("Catatan: saran dan klasifikasi hanya berdasarkan penampilan kulit buah. SIMANGGA tidak menjamin rasa, kualitas, maupun keamanan konsumsi. Hasil berstatus Ragu perlu dinilai manual.", Wd), L, y);
  return doc.output("blob");
}

async function saveBlob(blob, name) {
  if (window.SimanggaAndroid?.saveFile) {
    const b64 = await new Promise((res) => { const fr = new FileReader(); fr.onload = () => res(String(fr.result).split(",")[1]); fr.readAsDataURL(blob); });
    window.SimanggaAndroid.saveFile(name, blob.type || "application/octet-stream", b64);
    return;
  }
  const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = name;
  document.body.appendChild(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 30000);
}

async function download(path) {
  const u = new URL(path, location.origin);
  let m;
  if ((m = /^\/api\/v1\/lots\/(\d+)\/report$/.exec(u.pathname))) {
    const fmt = u.searchParams.get("format") || "pdf";
    const r = await rpc("sm_lot_report", { ...tok(), p_lot: +m[1] });
    const safe = r.lot.nama.replace(/[^\p{L}\p{N}]/gu, "_").slice(0, 40);
    rpc("sm_log", { ...tok(), p_jenis: "laporan_diunduh", p_meta: { lot_id: +m[1], format: fmt } }).catch(() => {});
    if (fmt === "csv") return saveBlob(reportCsv(r.lot, r.scans), `laporan_${safe}.csv`);
    return saveBlob(reportPdf(r.lot, r.scans, r.owner), `laporan_${safe}.pdf`);
  }
  if (u.pathname === "/api/v1/admin/corrections/export") {
    const rows = await rpc("sm_admin_export", tok());
    const folders = ["1_SangatMentah", "2_Mentah", "3_Mengkal", "4_Matang", "5_SangatMatang"];
    const zip = new window.JSZip();
    for (const r of rows) zip.file(`koreksi/${folders[r.kelas_benar]}/koreksi-${r.correction_id}-${r.image_id}.jpg`, r.img.split(",")[1], { base64: true });
    return saveBlob(await zip.generateAsync({ type: "blob" }), "koreksi_tertinjau.zip");
  }
  throw new ApiError(404, "Unduhan tidak dikenal.");
}
document.addEventListener("click", (e) => {
  const a = e.target.closest && e.target.closest('a[href^="/api/v1/"]');
  if (!a) return;
  e.preventDefault();
  const t = document.querySelector("#toast");
  download(a.getAttribute("href")).catch((err) => { if (t) { t.textContent = err.message; t.className = "show err"; setTimeout(() => (t.className = ""), 3500); } });
}, true);

/* ------------------------------------------------------------------ router */
const susItem = (v, i, versi) => (versi === 1 && i % 2 === 1 ? 6 - v : v);
const pctl = (ls, q) => (ls.length ? Math.round(ls[Math.min(ls.length - 1, Math.trunc(q * ls.length))] * 10) / 10 : null);

async function request(path, opt = {}) {
  const method = (opt.method || (opt.json !== undefined ? "POST" : "GET")).toUpperCase();
  const u = new URL("/api/v1" + path, location.origin), p = u.pathname.slice(7), q = u.searchParams, body = opt.json || {};
  const T = tok();
  let m;
  const route = `${method} ${p}`;

  // ---- akun
  if (route === "POST /auth/login" || route === "POST /auth/register" || route === "POST /auth/register-admin") {
    const r = route.endsWith("login") ? await rpc("sm_login", { p_username: body.username, p_password: body.password })
      : await rpc("sm_register", { p_username: body.username, p_nama: body.nama, p_password: body.password, p_kode: route.endsWith("admin") ? (body.kode || "").trim() : null });
    setToken(r.token);
    return r;
  }
  if (route === "POST /auth/logout") { await rpc("sm_logout", T).catch(() => {}); setToken(null); return { ok: true }; }
  if (route === "GET /auth/me") { if (!T.p_token) throw new ApiError(401, "Silakan masuk terlebih dahulu."); return rpc("sm_me", T); }
  if (route === "POST /auth/password") return rpc("sm_password", { ...T, p_lama: body.lama, p_baru: body.baru });
  if (route === "GET /config") {
    const ver = await activeVersion(), h = ver ? await headOf(ver) : null;
    return { kelas: CLASS_NAMES, maks_foto: CONFIG.MAX_PHOTOS, maks_unggah_mb: CONFIG.MAX_UPLOAD_MB,
             tau: h ? h.tau : CONFIG.DEFAULT_TAU, delta: h ? h.delta : CONFIG.DEFAULT_DELTA, model_aktif: ver };
  }

  // ---- pemindaian
  if (route === "POST /scan") return addPhoto(null, opt.body.get("image"), opt.body.get("lot_id"));
  if ((m = /^POST \/scan\/(\d+)\/photo$/.exec(route))) return addPhoto(+m[1], opt.body.get("image"));
  if ((m = /^GET \/scan\/(\d+)$/.exec(route))) return view(await getScan(+m[1]));
  if ((m = /^DELETE \/scan\/(\d+)$/.exec(route))) return rpc("sm_scan_delete", { ...T, p_scan: +m[1] });
  if ((m = /^DELETE \/scan\/(\d+)\/photo\/(\d+)$/.exec(route))) return deletePhoto(+m[1], +m[2]);
  if ((m = /^POST \/scan\/(\d+)\/correction$/.exec(route))) {
    await rpc("sm_correction", { ...T, p_scan: +m[1], p_jenis: body.jenis, p_kelas: body.kelas_benar ?? null, p_rating: body.rating ?? null, p_catatan: body.catatan ?? null });
    return view(await getScan(+m[1]));
  }

  // ---- riwayat, statistik, lot
  if (route === "GET /history") {
    const f = {}; for (const k of ["dari", "sampai", "lot_id", "status", "kelas", "limit", "offset"]) if (q.get(k)) f[k] = q.get(k);
    const r = await rpc("sm_history", { ...T, p: f });
    return { ...r, kelas: CLASS_NAMES };
  }
  if (route === "GET /stats") return { ...(await rpc("sm_stats", T)), kelas: CLASS_NAMES };
  if (route === "GET /lots") return (await rpc("sm_lots", T)).map((l) => { const { scans, ...rest } = l; return { ...rest, ringkasan: summarize(scans) }; });
  if (route === "POST /lots") return rpc("sm_lot_create", { ...T, p_nama: body.nama, p_lokasi: body.lokasi ?? null });
  if ((m = /^DELETE \/lots\/(\d+)$/.exec(route))) return rpc("sm_lot_delete", { ...T, p_lot: +m[1] });

  // ---- kuesioner
  if (route === "GET /sus/items") return { items: SUS_ITEMS, terakhir: await rpc("sm_sus_last", T) };
  if (route === "POST /sus") return rpc("sm_sus_submit", { ...T, p_jawaban: body.jawaban, p_komentar: body.komentar ?? null });

  // ---- admin
  if (route === "GET /admin/overview") {
    const r = await rpc("sm_admin_overview", T);
    const ls = (r.latensi || []).slice().sort((a, b) => a - b);
    return { per_status: r.per_status, latency_p50: pctl(ls, 0.5), latency_p95: pctl(ls, 0.95), pengguna: r.pengguna, foto_ditolak: r.foto_ditolak,
             umpan_balik: r.umpan_balik, koreksi_menunggu: r.koreksi_menunggu, model_aktif: await activeVersion() };
  }
  if (route === "GET /admin/corrections") return { items: await rpc("sm_admin_corrections", { ...T, p_status: q.get("status") || "menunggu" }), kelas: CLASS_NAMES };
  if ((m = /^POST \/admin\/corrections\/(\d+)\/review$/.exec(route))) return rpc("sm_admin_review", { ...T, p_cid: +m[1], p_keputusan: body.keputusan });
  if (route === "GET /admin/sus") {
    const rows = (await rpc("sm_admin_sus", T)).map((r) => ({ ...r, jawaban: JSON.parse(r.jawaban) }));
    const sk = rows.map((r) => r.skor);
    return { n: rows.length, rata_rata: sk.length ? Math.round((sk.reduce((a, b) => a + b, 0) / sk.length) * 10) / 10 : null, target: 70,
             per_item: rows.length ? SUS_ITEMS.map((_, i) => Math.round((rows.reduce((a, r) => a + susItem(r.jawaban[i], i, r.versi), 0) / rows.length) * 100) / 100) : [],
             items: SUS_ITEMS, respon: rows };
  }
  if ((m = /^DELETE \/admin\/sus\/(\d+)$/.exec(route))) return rpc("sm_sus_delete", { ...T, p_id: +m[1] });
  if (route === "DELETE /admin/sus") return rpc("sm_sus_delete", { ...T, p_id: null });
  if (route === "GET /audit") return rpc("sm_audit", { ...T, p_limit: +(q.get("limit") || 100), p_jenis: q.get("jenis") });
  if ((m = /^DELETE \/audit\/(\d+)$/.exec(route))) return rpc("sm_audit_delete", { ...T, p_id: +m[1] });
  if (route === "DELETE /audit") return rpc("sm_audit_delete", { ...T, p_id: null });

  // ---- model
  if (route === "GET /models") {
    await rpc("sm_me", T);
    const [cat, act] = await Promise.all([catalog(), activeVersion()]);
    return { models: cat.map((c) => ({ versi: c.versi, arsitektur: c.arsitektur, macro_f1: c.macro_f1, ece: c.ece, tanggal_latih: c.tanggal_latih,
             aktif: c.versi === act ? 1 : 0, metrics: c.metrics, plots: c.plots })), kelas: CLASS_NAMES };
  }
  if (route === "POST /models/rescan") return { ok: true };
  if ((m = /^POST \/models\/([^/]+)\/activate$/.exec(route))) {
    const v = decodeURIComponent(m[1]);
    if (!(await catalog()).some((c) => c.versi === v)) throw new ApiError(404, `Versi model ${v} tidak ditemukan`);
    return rpc("sm_set_model", { ...T, p_versi: v });
  }
  if (route === "POST /models/retrain")
    throw new ApiError(400, "Latih ulang tidak tersedia di versi tanpa server. Unduh koreksi disetujui (ZIP), latih ulang di laptop dengan ml/training/train.py, lalu push model barunya ke GitHub.");
  if (route === "GET /jobs") return [];
  if (route === "GET /health") return { status: "ok", model_aktif: await activeVersion(), mode: "perangkat" };

  throw new ApiError(404, "Endpoint tidak ditemukan.");
}

/* Muat model di latar belakang setelah masuk, agar pemindaian pertama tidak menunggu lama (hanya di Wi-Fi/tanpa hemat data). */
function warmup() {
  if (/admin\.html$/.test(location.pathname)) return;
  const c = navigator.connection;
  if (c && (c.saveData || /2g/.test(c.effectiveType || ""))) return;
  setTimeout(async () => {
    try { const ver = await activeVersion(); if (ver) { const w = await worker(); await call(w, "warmup", { version: ver }); loadRecognizer(w); } } catch {}
  }, 1500);
}
if (token()) warmup();

window.LocalAPI = { request: async (path, opt) => { const r = await request(path, opt); if (path === "/auth/login" || path.startsWith("/auth/register")) warmup(); return r; }, ApiError };
window.__resolveLocalAPI?.();
