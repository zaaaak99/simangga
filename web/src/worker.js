/* SIMANGGA — pekerja AI (Web Worker). Semua unduhan model dan perhitungan berat ada di sini, jadi tampilan tidak pernah beku.
 * Pesan masuk : {id, cmd:"init"|"warmup"|"analyze", ...}
 * Pesan keluar: {id, ok, result|error} | {type:"stage", stage, text} | {type:"download", got, total}
 */
/* global importScripts, SimanggaEngine */
const CACHE = "simangga-model-v2";
const STALL_MS = 20000, TRIES = 4; // tidak ada data selama 20 detik -> sambung ulang dari posisi terakhir
const CLIP = "models/clip_vision.onnx"; // pengenal mangga/bukan, 89 MB: diunduh di latar belakang, tidak pernah ditunggu
const SEG = 4 * 1024 * 1024;            // berkas besar disimpan per potongan 4 MB, jadi lanjut walau tab ditutup
let BASE = "", FILES = {}, lite = false, clipReady = false;
const dl = {}; // path -> {got, total}, hanya unduhan jaringan
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let lastPost = 0;
function reportDownload(force) {
  const now = Date.now(); if (!force && now - lastPost < 200) return; lastPost = now;
  const v = Object.values(dl); if (!v.length) return;
  postMessage({ type: "download", got: v.reduce((a, x) => a + x.got, 0), total: v.reduce((a, x) => a + x.total, 0) });
}
const stage = (s, text) => postMessage({ type: "stage", stage: s, text });

/** Unduh byte start..start+out.length ke out. ranged=false: seluruh berkas. */
async function fetchInto(url, path, start, out, ranged, onGot) {
  const size = out.length, resumable = ranged || /\.onnx$/.test(path); // js/wasm/json dikirim terkompresi: tidak bisa disambung
  let got = 0, err = null;
  for (let t = 0; t < TRIES; t++) {
    if (t) await sleep(800 * t);
    if (!resumable) got = 0;
    const ac = new AbortController(); let timer;
    const arm = () => { clearTimeout(timer); timer = setTimeout(() => ac.abort(), STALL_MS); };
    try {
      arm();
      const headers = ranged || got ? { Range: `bytes=${start + got}-${start + size - 1}` } : {};
      const r = await fetch(url, { signal: ac.signal, cache: t || ranged ? "no-store" : "default", headers });
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      if (r.status !== 206) {
        if (ranged) { ac.abort(); throw Object.assign(new Error("tanpa range"), { noRange: true }); }
        got = 0; // server mengirim ulang dari awal
      }
      const rd = r.body.getReader();
      for (;;) {
        arm();
        const { done, value } = await rd.read();
        if (done) break;
        if (got + value.length > size) { got = 0; throw new Error("ukuran berkas tidak cocok"); }
        out.set(value, got); got += value.length; onGot(got);
      }
      if (got === size) return;
      throw new Error(`terputus di ${got}/${size}`);
    } catch (e) {
      if (e.noRange) throw e;
      err = e.name === "AbortError" ? new Error(`tersendat di ${got}/${size}`) : e;
    } finally { clearTimeout(timer); }
  }
  throw new Error(`Unduhan ${path} gagal: ${err && err.message}`);
}
async function cached(cache, key, size) {
  try {
    const hit = await cache?.match(key); if (!hit) return null;
    const b = await hit.arrayBuffer(); if (b.byteLength === size) return b;
    await cache.delete(key);
  } catch { /* abaikan */ }
  return null;
}
async function load(path) {
  const f = FILES[path]; if (!f) throw new Error("Berkas tidak dikenal: " + path);
  const url = `${BASE}${path}?h=${f[1]}`, size = f[0], show = path !== CLIP;
  let cache = null;
  try { cache = await caches.open(CACHE); } catch { /* mode privat: tanpa cache */ }
  const put = async (k, b) => { try { await cache?.put(k, new Response(b)); } catch { /* penyimpanan penuh */ } };
  const whole = await cached(cache, url, size); if (whole) return whole;
  const track = (got) => { if (show) { dl[path] = { got, total: size }; reportDownload(got === size); } };
  track(0);
  const out = new Uint8Array(size);
  try {
    if (size > 4 * SEG) {
      try {
        for (let o = 0; o < size; o += SEG) {
          const part = out.subarray(o, Math.min(o + SEG, size)), key = `${url}&part=${o}`;
          const hit = await cached(cache, key, part.length);
          if (hit) part.set(new Uint8Array(hit));
          else { await fetchInto(url, path, o, part, true, (g) => track(o + g)); await put(key, part); }
        }
        return out.buffer;
      } catch (e) { if (!e.noRange) throw e; }
    }
    await fetchInto(url, path, 0, out, false, track);
    await put(url, out);
    return out.buffer;
  } catch (e) { delete dl[path]; throw e; }
}
const SIMD = new Uint8Array([0, 97, 115, 109, 1, 0, 0, 0, 1, 5, 1, 96, 0, 1, 123, 3, 2, 1, 0, 10, 10, 1, 8, 0, 65, 0, 253, 15, 253, 98, 11]);

let enginePromise = null;
function engine() {
  return (enginePromise ||= (async () => {
    stage("unduh-mesin", "Menyiapkan mesin AI…");
    const wasm = WebAssembly.validate(SIMD) ? "ort-wasm-simd.wasm" : "ort-wasm.wasm";
    const [cvJs, wasmBin] = await Promise.all([load("vendor/opencv.js"), load("vendor/" + wasm)]);
    stage("mulai-mesin", "Menyalakan mesin AI…");
    const cvUrl = URL.createObjectURL(new Blob([cvJs], { type: "text/javascript" }));
    importScripts(cvUrl); URL.revokeObjectURL(cvUrl);
    const cv = self.cv;
    if (!cv.Mat) await new Promise((res, rej) => { cv.onRuntimeInitialized = () => res(); cv.onAbort = () => rej(new Error("OpenCV gagal menyala")); });
    const ort = self.ort;
    ort.env.wasm.numThreads = 1; ort.env.wasm.proxy = false;
    ort.env.wasm.wasmPaths = { [wasm]: URL.createObjectURL(new Blob([wasmBin], { type: "application/wasm" })) };
    return { E: SimanggaEngine.createEngine({ cv, ort, load, onStage: stage }) }; // dibungkus: jangan mengembalikan objek ber-"then"
  })().catch((e) => { enginePromise = null; throw e; }));
}

const CMD = {
  async init(m) {
    BASE = m.base; FILES = m.files; lite = m.lite;
    importScripts(`${BASE}vendor/ort.wasm.min.js?h=${FILES["vendor/ort.wasm.min.js"][1]}`, `${BASE}assets/local/engine.js${m.v}`);
    try { for (const k of await caches.keys()) if (k.startsWith("simangga-model-") && k !== CACHE) await caches.delete(k); } catch { /* abaikan */ }
  },
  async warmup(m) {
    const { E } = await engine();
    const clf = await E.classifier(m.version);
    await E.session("models/u2netp.onnx");
    for (const mm of clf.members) await E.session(`models/${mm.onnx}/model.onnx`);
  },
  /** Siapkan pengenal di latar belakang; analisis memakainya hanya bila sudah siap. */
  async recognizer() {
    if (lite || clipReady) return;
    const { E } = await engine();
    await E.session(CLIP); clipReady = true;
  },
  async analyze(m) {
    const { E } = await engine();
    const a = await E.analyze({ ...m.args, recognizer: clipReady });
    delete a.clf;
    return a;
  },
};
onmessage = async ({ data: m }) => {
  try { postMessage({ id: m.id, ok: true, result: await CMD[m.cmd](m) }); }
  catch (e) { postMessage({ id: m.id, ok: false, error: String((e && e.message) || e) }); }
};
