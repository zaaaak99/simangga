/* SIMANGGA — pekerja AI (Web Worker). Semua unduhan model dan perhitungan berat ada di sini, jadi tampilan tidak pernah beku.
 * Pesan masuk : {id, cmd:"init"|"warmup"|"analyze", ...}
 * Pesan keluar: {id, ok, result|error} | {type:"stage", stage, text} | {type:"download", got, total}
 */
/* global importScripts, SimanggaEngine */
const CACHE = "simangga-model-v2";
const STALL_MS = 20000, TRIES = 4; // tidak ada data selama 20 detik -> sambung ulang dari posisi terakhir
let BASE = "", FILES = {}, lite = false;
const dl = {}; // path -> {got, total}, hanya unduhan jaringan
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let lastPost = 0;
function reportDownload(force) {
  const now = Date.now(); if (!force && now - lastPost < 200) return; lastPost = now;
  const v = Object.values(dl); if (!v.length) return;
  postMessage({ type: "download", got: v.reduce((a, x) => a + x.got, 0), total: v.reduce((a, x) => a + x.total, 0) });
}
const stage = (s, text) => postMessage({ type: "stage", stage: s, text });

async function fetchChunks(url, path, size, out) {
  let got = 0, err = null;
  for (let t = 0; t < TRIES; t++) {
    if (t) await sleep(800 * t);
    const ac = new AbortController(); let timer;
    const arm = () => { clearTimeout(timer); timer = setTimeout(() => ac.abort(), STALL_MS); };
    try {
      arm();
      const r = await fetch(url, { signal: ac.signal, cache: "no-store", headers: got ? { Range: `bytes=${got}-` } : {} });
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      if (got && r.status !== 206) got = 0; // server mengirim ulang dari awal
      const rd = r.body.getReader();
      for (;;) {
        arm();
        const { done, value } = await rd.read();
        if (done) break;
        if (got + value.length > size) throw new Error("ukuran berkas tidak cocok");
        out.set(value, got); got += value.length;
        dl[path] = { got, total: size }; reportDownload();
      }
      if (got === size) { reportDownload(true); return; }
      throw new Error(`terputus di ${got}/${size}`);
    } catch (e) {
      err = e.name === "AbortError" ? new Error(`tersendat di ${got}/${size}`) : e;
      if (/tidak cocok/.test(err.message)) got = 0;
      // berkas teks dikirim terkompresi, posisi byte-nya tidak bisa disambung
      if (/\.(js|json|wasm)$/.test(path)) got = 0;
    } finally { clearTimeout(timer); }
  }
  delete dl[path];
  throw new Error(`Unduhan ${path} gagal: ${err && err.message}`);
}
async function load(path) {
  const f = FILES[path]; if (!f) throw new Error("Berkas tidak dikenal: " + path);
  const url = `${BASE}${path}?h=${f[1]}`;
  let cache = null;
  try {
    cache = await caches.open(CACHE);
    const hit = await cache.match(url);
    if (hit) { const b = await hit.arrayBuffer(); if (b.byteLength === f[0]) return b; await cache.delete(url); }
  } catch { /* mode privat: tanpa cache */ }
  dl[path] = { got: 0, total: f[0] };
  const out = new Uint8Array(f[0]);
  await fetchChunks(url, path, f[0], out);
  try { await cache?.put(url, new Response(out)); } catch { /* penyimpanan penuh */ }
  return out.buffer;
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
    if (!lite) await E.session("models/clip_vision.onnx");
  },
  async analyze(m) {
    const { E } = await engine();
    const a = await E.analyze({ ...m.args, recognizer: !lite });
    delete a.clf;
    return a;
  },
};
onmessage = async ({ data: m }) => {
  try { postMessage({ id: m.id, ok: true, result: await CMD[m.cmd](m) }); }
  catch (e) { postMessage({ id: m.id, ok: false, error: String((e && e.message) || e) }); }
};
