/* SIMANGGA engine — pipeline AI yang berjalan di perangkat (browser/WebView).
 *
 * Port langsung dari services/vision/*.py dan services/agent/decision.py:
 *   validator  -> validate()        (ukuran, blur Laplacian, kecerahan)
 *   reference  -> DatasetIndex      (foto dataset: SHA-256 identik / dHash mirip)
 *   segment    -> segment()         (U²-Net-p, RB-05 satu buah utuh, warna kulit mangga)
 *   recognizer -> recognize()       (CLIP zero-shot mangga / bukan mangga)
 *   model      -> predict()         (ensemble + TTA, temperature, OOD Mahalanobis, CAM)
 *   decision   -> decide()
 *
 * Citra dipertukarkan sebagai {data: Uint8Array RGB, width, height}.
 * Dependensi disuntikkan: cv (OpenCV.js), ort (onnxruntime-web), load(path) -> ArrayBuffer.
 */

export const CLASS_NAMES = ["Sangat Mentah", "Mentah", "Mengkal", "Matang", "Sangat Matang"];
export const CONFIG = {
  MAX_PHOTOS: 3, DEFAULT_TAU: 0.7, DEFAULT_DELTA: 0.15, MAX_UPLOAD_MB: 8, MIN_SIDE_PX: 120,
  BLUR_MIN_VAR: 20.0, BRIGHT_MIN: 45.0, BRIGHT_MAX: 220.0, WORK_MAX_SIDE: 1024,
};
const IMG = 224;
const BG = 128;
const ELLIPSE_IOU_MIN = 0.88, SOLIDITY_MIN = 0.94, EDGE_MAX = 0.09, EDGE_SMOOTH = 0.03;
const MANGO_COLOR_MIN = 0.10;
const CLIP_MEAN = [0.48145466, 0.4578275, 0.40821073], CLIP_STD = [0.26862954, 0.26130258, 0.27577711];
const U2_MEAN = [0.485, 0.456, 0.406], U2_STD = [0.229, 0.224, 0.225];
const MANGO_MIN = 0.10, LOGIT_SCALE = 100.0, MAX_HAMMING = 20;

export const DITERIMA = "DITERIMA", PERLU_FOTO_ULANG = "PERLU_FOTO_ULANG", RAGU = "RAGU";

/* ------------------------------------------------------------------ util numerik */
export function b64ToF32(b64) {
  const bin = typeof atob === "function" ? atob(b64) : Buffer.from(b64, "base64").toString("binary");
  const u8 = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) u8[i] = bin.charCodeAt(i);
  return new Float32Array(u8.buffer);
}
export function b64ToU8(b64) {
  const bin = typeof atob === "function" ? atob(b64) : Buffer.from(b64, "base64").toString("binary");
  const u8 = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) u8[i] = bin.charCodeAt(i);
  return u8;
}
function softmax(z) {
  const m = Math.max(...z);
  const e = z.map((v) => Math.exp(v - m));
  const s = e.reduce((a, b) => a + b, 0);
  return e.map((v) => v / s);
}
const argmax = (a) => a.reduce((bi, v, i, arr) => (v > arr[bi] ? i : bi), 0);

/* ------------------------------------------------------------------ keputusan (decision.py) */
export function decide(probList, tau, delta, maxPhotos = 3, oodFlags = []) {
  const m = probList.length;
  const p = [0, 1, 2, 3, 4].map((k) => probList.reduce((a, r) => a + r[k], 0) / m);
  const order = [0, 1, 2, 3, 4].sort((a, b) => p[b] - p[a]);
  const tauUsed = Array.isArray(tau) ? Number(tau[order[0]]) : Number(tau);
  const p1 = p[order[0]], p2 = p[order[1]], margin = p1 - p2;
  const nOod = oodFlags.filter(Boolean).length;
  const confident = p1 >= tauUsed && margin >= delta;
  const inDist = nOod < m / 2;
  let status, final = null;
  if (confident && inDist) { status = DITERIMA; final = order[0]; }
  else if (m < maxPhotos) status = PERLU_FOTO_ULANG;
  else status = RAGU;
  return { status, probs: p, top_class: order[0], second_class: order[1], p1, p2, margin, n_photos: m,
           final_class: final, ood_blocked: confident && !inDist, tau_used: tauUsed };
}
export function retakeHint(n, ood = false) {
  if (ood) return "Foto ini berbeda dari foto-foto yang saya pelajari (latar, cahaya, sudut, atau varietas). " +
    "Coba foto langsung buahnya di tempat terang, dekat, dan memenuhi bingkai.";
  const h = ["Putar buah dan foto dari sisi lain. Pastikan seluruh buah terlihat jelas.",
    "Coba sisi berlawanan dengan cahaya yang merata, dan dekatkan kamera ke buah."];
  return h[Math.min(n - 1, h.length - 1)];
}

/* ------------------------------------------------------------------ engine */
export function createEngine({ cv, ort, load, base = "", onStage = () => {} }) {
  const sessions = {};
  const json = async (p) => JSON.parse(new TextDecoder().decode(await load(base + p)));

  async function session(path) {
    if (!sessions[path]) {
      sessions[path] = (async () => {
        const buf = new Uint8Array(await load(base + path));
        onStage("siapkan:" + path, "Menyiapkan model AI…");
        return ort.InferenceSession.create(buf, { executionProviders: ["wasm"], graphOptimizationLevel: "all" });
      })().catch((e) => { delete sessions[path]; throw e; }); // jangan simpan kegagalan: percobaan berikutnya harus bisa mengulang
    }
    return sessions[path];
  }

  /* --- konversi Mat <-> citra RGB --- */
  const toMat = (im) => cv.matFromArray(im.height, im.width, cv.CV_8UC3, im.data);
  const fromMat = (m) => ({ data: new Uint8Array(m.data), width: m.cols, height: m.rows });

  /* --- resample persis seperti Pillow (separable, filter dilebarkan saat memperkecil, bulat ke uint8 per pass) --- */
  const FILTERS = {
    bilinear: { support: 1, f: (x) => { x = Math.abs(x); return x < 1 ? 1 - x : 0; } },
    bicubic: { support: 2, f: (x) => { const a = -0.5; x = Math.abs(x); if (x < 1) return ((a + 2) * x - (a + 3)) * x * x + 1; if (x < 2) return (((x - 5) * x + 8) * x - 4) * a; return 0; } },
    lanczos: { support: 3, f: (x) => { const sinc = (t) => { if (t === 0) return 1; t *= Math.PI; return Math.sin(t) / t; }; return x > -3 && x < 3 ? sinc(x) * sinc(x / 3) : 0; } },
  };
  function coeffs(inSize, outSize, flt) {
    const scale = inSize / outSize, fs = Math.max(scale, 1), support = flt.support * fs;
    const res = [];
    for (let x = 0; x < outSize; x++) {
      const center = (x + 0.5) * scale;
      let xmin = Math.max(Math.trunc(center - support + 0.5), 0), xmax = Math.min(Math.trunc(center + support + 0.5), inSize);
      const w = []; let tot = 0;
      for (let i = xmin; i < xmax; i++) { const v = flt.f((i - center + 0.5) / fs); w.push(v); tot += v; }
      res.push({ xmin, w: w.map((v) => (tot ? v / tot : 0)) });
    }
    return res;
  }
  /** Resize RGB (ch=3) atau abu-abu (ch=1) seperti PIL Image.resize. */
  function pilResize(im, W2, H2, filter = "bilinear", ch = 3) {
    const flt = FILTERS[filter], { width: W, height: H, data } = im;
    const clip = (v) => (v < 0 ? 0 : v > 255 ? 255 : Math.round(v));
    let tmp = data, tw = W;
    if (W2 !== W) {
      const cx = coeffs(W, W2, flt); tmp = new Uint8Array(W2 * H * ch); tw = W2;
      for (let y = 0; y < H; y++) for (let x = 0; x < W2; x++) {
        const { xmin, w } = cx[x];
        for (let c = 0; c < ch; c++) { let s = 0; for (let k = 0; k < w.length; k++) s += data[(y * W + xmin + k) * ch + c] * w[k]; tmp[(y * W2 + x) * ch + c] = clip(s); }
      }
    }
    if (H2 === H) return { data: tmp, width: tw, height: H };
    const cy = coeffs(H, H2, flt), out = new Uint8Array(tw * H2 * ch);
    for (let y = 0; y < H2; y++) {
      const { xmin, w } = cy[y];
      for (let x = 0; x < tw; x++) for (let c = 0; c < ch; c++) { let s = 0; for (let k = 0; k < w.length; k++) s += tmp[((xmin + k) * tw + x) * ch + c] * w[k]; out[(y * tw + x) * ch + c] = clip(s); }
    }
    return { data: out, width: tw, height: H2 };
  }
  /** Abu-abu seperti PIL convert("L"). */
  function pilGray(im) {
    const n = im.width * im.height, g = new Uint8Array(n);
    for (let i = 0; i < n; i++) g[i] = (im.data[i * 3] * 19595 + im.data[i * 3 + 1] * 38470 + im.data[i * 3 + 2] * 7471 + 0x8000) >> 16;
    return { data: g, width: im.width, height: im.height };
  }

  /** Resize cepat dengan OpenCV (dipakai bila Python juga memakai OpenCV, atau untuk perkecil awal). */
  function resizeMat(src, w, h, up = cv.INTER_LINEAR) {
    const dst = new cv.Mat();
    const down = w < src.cols || h < src.rows;
    cv.resize(src, dst, new cv.Size(w, h), 0, 0, down ? cv.INTER_AREA : up);
    return dst;
  }
  function resizeIm(im, w, h, up) {
    const s = toMat(im); const d = resizeMat(s, w, h, up); const out = fromMat(d); s.delete(); d.delete(); return out;
  }
  /** Perkecil foto besar ke sisi terpanjang maksimum (kerja lebih cepat di HP). */
  function workImage(im, maxSide = CONFIG.WORK_MAX_SIDE) {
    const s = maxSide / Math.max(im.width, im.height);
    if (s >= 1) return im;
    return resizeIm(im, Math.max(1, Math.round(im.width * s)), Math.max(1, Math.round(im.height * s)));
  }

  /* ---------------------------------------------------------------- validator.py */
  function validate(im, origW, origH, nbytes) {
    if (nbytes > CONFIG.MAX_UPLOAD_MB * 1024 * 1024)
      return { ok: false, reasons: [`Ukuran berkas melebihi ${CONFIG.MAX_UPLOAD_MB} MB.`],
               tips: ["Kecilkan resolusi foto atau gunakan kamera bawaan aplikasi."], blur: null, bright: null };
    const reasons = [], tips = [];
    if (Math.min(origW, origH) < CONFIG.MIN_SIDE_PX) {
      reasons.push(`Resolusi terlalu kecil (${origW}×${origH} piksel).`);
      tips.push(`Gunakan foto minimal ${CONFIG.MIN_SIDE_PX} piksel di sisi terpendek.`);
    }
    const r = toMat(pilResize(im, 300, 300, "bicubic")), g = new cv.Mat(), lap = new cv.Mat(), m = new cv.Mat();
    cv.cvtColor(r, g, cv.COLOR_RGB2GRAY);
    cv.Laplacian(g, lap, cv.CV_64F);
    const mean = new cv.Mat(), std = new cv.Mat();
    cv.meanStdDev(lap, mean, std);
    const blur = std.data64F[0] ** 2;
    const bright = cv.mean(g)[0];
    [m, r, g, lap, mean, std].forEach((x) => x.delete());
    if (blur < CONFIG.BLUR_MIN_VAR) { reasons.push("Foto terlihat buram."); tips.push("Pegang ponsel dengan stabil dan ketuk layar untuk fokus pada buah."); }
    if (bright < CONFIG.BRIGHT_MIN) { reasons.push("Foto terlalu gelap."); tips.push("Pindah ke tempat yang lebih terang atau dekat jendela."); }
    else if (bright > CONFIG.BRIGHT_MAX) { reasons.push("Foto terlalu terang / silau."); tips.push("Hindari cahaya matahari langsung atau lampu kilat."); }
    return { ok: !reasons.length, reasons, tips, blur: Math.round(blur * 10) / 10, bright: Math.round(bright * 10) / 10 };
  }

  /* ---------------------------------------------------------------- reference.py */
  let index = null;
  async function datasetIndex() {
    if (!index) index = (async () => {
      const z = await json("data/dataset_index.json");
      const bits = b64ToU8(z.dhash); // n x 32 byte
      return { sha: new Map(z.sha.map((s, i) => [s, i])), bits, label: z.label, name: z.name, n: z.label.length };
    })();
    return index;
  }
  function dhash(im) {
    const r = pilResize(pilGray(im), 17, 16, "lanczos", 1).data;
    const out = new Uint8Array(32);
    let bit = 0;
    for (let y = 0; y < 16; y++) for (let x = 0; x < 16; x++, bit++) {
      if (r[y * 17 + x + 1] > r[y * 17 + x]) out[bit >> 3] |= 0x80 >> (bit & 7);
    }
    return out;
  }
  const POP = new Uint8Array(256).map((_, i) => { let c = 0, v = i; while (v) { c += v & 1; v >>= 1; } return c; });
  async function lookup(shaHex, im) {
    const ix = await datasetIndex();
    const i = ix.sha.get(shaHex);
    if (i !== undefined) return { label: ix.label[i], file: ix.name[i], cara: "identik", jarak: 0 };
    const h = dhash(im);
    let best = 1e9; const d = new Int32Array(ix.n);
    for (let j = 0; j < ix.n; j++) {
      let s = 0;
      for (let k = 0; k < 32; k++) s += POP[ix.bits[j * 32 + k] ^ h[k]];
      d[j] = s; if (s < best) best = s;
    }
    if (best > MAX_HAMMING) return null;
    const labels = new Set(); let j0 = -1;
    for (let j = 0; j < ix.n; j++) if (d[j] === best) { labels.add(ix.label[j]); if (j0 < 0) j0 = j; }
    if (labels.size > 1) return null;
    return { label: ix.label[j0], file: ix.name[j0], cara: "mirip", jarak: best };
  }

  /* ---------------------------------------------------------------- segment.py */
  /** Opening dengan cakram jari-jari r memakai distance transform (setara kernel elips, O(N)). */
  function openDisk(bin, r) {
    const dt = new cv.Mat(); cv.distanceTransform(bin, dt, cv.DIST_L2, 5);
    const er = new cv.Mat(bin.rows, bin.cols, cv.CV_8UC1);
    // penting: .data/.data32F milik Mat membuat view baru setiap dibaca, jadi ambil sekali sebelum loop
    { const a = dt.data32F, o = er.data; for (let i = 0; i < a.length; i++) o[i] = a[i] > r ? 0 : 1; } // 0 = anggota erosi
    const dt2 = new cv.Mat(); cv.distanceTransform(er, dt2, cv.DIST_L2, 5);
    const out = new cv.Mat(bin.rows, bin.cols, cv.CV_8UC1);
    { const a = dt2.data32F, o = out.data; for (let i = 0; i < a.length; i++) o[i] = a[i] <= r ? 1 : 0; }
    dt.delete(); er.delete(); dt2.delete();
    return out;
  }
  function dilateDisk(bin, r) {
    const inv = new cv.Mat(bin.rows, bin.cols, cv.CV_8UC1);
    { const a = bin.data, o = inv.data; for (let i = 0; i < a.length; i++) o[i] = a[i] ? 0 : 1; }
    const dt = new cv.Mat(); cv.distanceTransform(inv, dt, cv.DIST_L2, 5);
    const out = new cv.Mat(bin.rows, bin.cols, cv.CV_8UC1);
    { const a = dt.data32F, o = out.data; for (let i = 0; i < a.length; i++) o[i] = a[i] <= r ? 1 : 0; }
    inv.delete(); dt.delete();
    return out;
  }
  function components(bin) {
    const lab = new cv.Mat(), st = new cv.Mat(), ce = new cv.Mat();
    const n = cv.connectedComponentsWithStats(bin, lab, st, ce, 8, cv.CV_32S);
    const stats = [];
    for (let i = 0; i < n; i++) stats.push([0, 1, 2, 3, 4].map((k) => st.intAt(i, k)));
    st.delete(); ce.delete();
    return { n, lab, stats };
  }
  function labelMask(lab, id) {
    const out = new cv.Mat(lab.rows, lab.cols, cv.CV_8UC1);
    const L = lab.data32S, o = out.data;
    for (let i = 0; i < L.length; i++) o[i] = L[i] === id ? 1 : 0;
    return out;
  }
  function fruitBody(comp) {
    const dt = new cv.Mat(); cv.distanceTransform(comp, dt, cv.DIST_L2, 5);
    let mx = 0; for (const v of dt.data32F) if (v > mx) mx = v;
    dt.delete();
    const r = Math.max(1, Math.trunc(0.4 * mx));
    const op = openDisk(comp, r);
    const { n, lab, stats } = components(op);
    op.delete();
    if (n <= 1) { lab.delete(); return { body: comp.clone(), nBodies: 1 }; }
    const areas = stats.slice(1).map((s) => s[4]);
    const amax = Math.max(...areas);
    const big = areas.filter((a) => a >= 0.35 * amax).length;
    const body = labelMask(lab, 1 + argmax(areas));
    lab.delete();
    return { body, nBodies: big };
  }
  function shapeStats(comp) {
    const cnts = new cv.MatVector(), hier = new cv.Mat();
    cv.findContours(comp, cnts, hier, cv.RETR_EXTERNAL, cv.CHAIN_APPROX_NONE);
    let best = -1, bestA = -1;
    for (let i = 0; i < cnts.size(); i++) { const a = cv.contourArea(cnts.get(i)); if (a > bestA) { bestA = a; best = i; } }
    let iou = 0, sol = 0;
    if (best >= 0) {
      const c = cnts.get(best);
      if (c.rows >= 5) {
        const el = cv.Mat.zeros(comp.rows, comp.cols, cv.CV_8UC1);
        cv.ellipse1(el, cv.fitEllipse(c), new cv.Scalar(1), -1);
        let inter = 0, uni = 0;
        const A = comp.data, B = el.data;
        for (let i = 0; i < B.length; i++) { const a = A[i], b = B[i]; inter += a & b; uni += a | b; }
        iou = inter / (uni + 1e-9);
        const hull = new cv.Mat(); cv.convexHull(c, hull, false, true);
        sol = cv.contourArea(c) / (cv.contourArea(hull) + 1e-9);
        hull.delete(); el.delete();
      }
    }
    cnts.delete(); hier.delete();
    return { iou, sol };
  }
  function bboxOf(bin) {
    let x0 = 1e9, y0 = 1e9, x1 = -1, y1 = -1;
    const W = bin.cols, B = bin.data;
    for (let i = 0; i < B.length; i++) if (B[i]) {
      const y = (i / W) | 0, x = i - y * W;
      if (x < x0) x0 = x; if (x > x1) x1 = x; if (y < y0) y0 = y; if (y > y1) y1 = y;
    }
    return x1 < 0 ? null : [x0, y0, x1 + 1, y1 + 1];
  }
  function edgeDensity(im, comp) {
    const bb = bboxOf(comp); if (!bb) return 0;
    const [x0, y0, x1, y1] = bb;
    const rect = new cv.Rect(x0, y0, x1 - x0, y1 - y0);
    const m = toMat(im), roi = m.roi(rect), g = new cv.Mat();
    cv.cvtColor(roi, g, cv.COLOR_RGB2GRAY);
    const s = 256 / Math.max(g.rows, g.cols);
    const gw = Math.round(g.cols * s), gh = Math.round(g.rows * s);
    const gr = new cv.Mat(); cv.resize(g, gr, new cv.Size(gw, gh), 0, 0, cv.INTER_LINEAR);
    const mroi = comp.roi(rect), mr = new cv.Mat(); cv.resize(mroi, mr, new cv.Size(gw, gh), 0, 0, cv.INTER_NEAREST);
    const me = new cv.Mat(); cv.erode(mr, me, cv.Mat.ones(9, 9, cv.CV_8U));
    const bl = new cv.Mat(), e = new cv.Mat();
    cv.GaussianBlur(gr, bl, new cv.Size(5, 5), 0); cv.Canny(bl, e, 60, 150);
    let n = 0, k = 0;
    const M = me.data, Ed = e.data;
    for (let i = 0; i < M.length; i++) if (M[i]) { n++; if (Ed[i]) k++; }
    [m, roi, g, gr, mroi, mr, me, bl, e].forEach((x) => x.delete());
    return n ? k / n : 0;
  }

  async function saliency(im) {
    const sess = await session("models/u2netp.onnx");
    const r = pilResize(im, 320, 320, "bilinear");
    let mx = 1e-6; for (const v of r.data) if (v > mx) mx = v;
    const N = 320 * 320, x = new Float32Array(3 * N);
    for (let i = 0; i < N; i++) for (let c = 0; c < 3; c++) x[c * N + i] = (r.data[i * 3 + c] / mx - U2_MEAN[c]) / U2_STD[c];
    const out = await sess.run({ [sess.inputNames[0]]: new ort.Tensor("float32", x, [1, 3, 320, 320]) });
    const d = out[sess.outputNames[0]].data;
    let lo = Infinity, hi = -Infinity; for (const v of d) { if (v < lo) lo = v; if (v > hi) hi = v; }
    const small = cv.matFromArray(320, 320, cv.CV_32FC1, Array.from(d, (v) => (v - lo) / (hi - lo + 1e-8)));
    const full = new cv.Mat(); cv.resize(small, full, new cv.Size(im.width, im.height), 0, 0, cv.INTER_LINEAR);
    small.delete();
    return full; // CV_32F 0..1
  }

  async function segment(im) {
    const m = await saliency(im);
    const H = im.height, W = im.width;
    const binm = new cv.Mat(H, W, cv.CV_8UC1);
    { const a = m.data32F, o = binm.data; for (let i = 0; i < a.length; i++) o[i] = a[i] > 0.5 ? 1 : 0; }
    const { n, lab, stats } = components(binm);
    binm.delete();
    if (n <= 1) { lab.delete(); return { mask: m, fruitMask: null, bbox: null, area_frac: 0, n_objects: 0, ellipse_iou: 1, solidity: 1, edge_density: 0 }; }
    const areas = stats.slice(1).map((s) => s[4]);
    const amax = Math.max(...areas);
    const main = argmax(areas) + 1;
    const big = areas.filter((a) => a >= 0.35 * amax && a >= 0.03 * H * W).length;
    const [, , w, h] = stats[main];
    const comp = labelMask(lab, main);
    lab.delete();
    const { body, nBodies } = fruitBody(comp);
    const { iou, sol } = shapeStats(body);
    const ed = edgeDensity(im, comp);
    const grow = Math.max(3, Math.trunc(0.03 * Math.max(w, h)));
    const bodyD = dilateDisk(body, grow);
    const fm = new cv.Mat(H, W, cv.CV_32FC1);
    { const a = m.data32F, b = bodyD.data, o = fm.data32F; for (let i = 0; i < o.length; i++) o[i] = a[i] * b[i]; }
    const bbox = bboxOf(body);
    comp.delete(); body.delete(); bodyD.delete();
    return { mask: m, fruitMask: fm, bbox, area_frac: amax / (H * W), n_objects: Math.max(big, nBodies),
             ellipse_iou: iou, solidity: sol, edge_density: ed };
  }
  function freeSeg(seg) { if (seg) { seg.mask?.delete(); seg.fruitMask?.delete(); } }
  function singleWholeFruit(s) {
    if (s.n_objects >= 2 || s.edge_density > EDGE_MAX) return false;
    if (s.ellipse_iou < 0.80 || s.solidity < 0.85) return false;
    return (s.ellipse_iou >= ELLIPSE_IOU_MIN && s.solidity >= SOLIDITY_MIN) || s.edge_density <= EDGE_SMOOTH;
  }
  function mangoColorFraction(im, seg) {
    if (!seg.bbox) return 0;
    const m = toMat(im), hsv = new cv.Mat(); cv.cvtColor(m, hsv, cv.COLOR_RGB2HSV);
    // diambil setelah alokasi: bila memori WASM membesar, view lama menjadi kosong
    const mk = (seg.fruitMask || seg.mask).data32F, HS = hsv.data;
    let n = 0, ok = 0;
    for (let i = 0; i < mk.length; i++) if (mk[i] > 0.5) {
      n++;
      const h = HS[i * 3], s = HS[i * 3 + 1], v = HS[i * 3 + 2];
      if (s >= 50 && v >= 40 && (h <= 95 || h >= 165)) ok++;
    }
    m.delete(); hsv.delete();
    return n ? ok / n : 0;
  }
  function isolate(im, seg, pad = 0.08) {
    if (!seg.bbox) return im;
    const W = im.width, H = im.height;
    const mk = (seg.fruitMask || seg.mask).data32F;
    const [x0, y0, x1, y1] = seg.bbox;
    const cx = (x0 + x1) / 2, cy = (y0 + y1) / 2;
    const side = Math.max(x1 - x0, y1 - y0) * (1 + 2 * pad);
    const l = Math.round(cx - side / 2), t = Math.round(cy - side / 2), S = Math.trunc(side);
    const out = new Uint8Array(S * S * 3).fill(BG);
    for (let y = Math.max(t, 0); y < Math.min(t + S, H); y++) for (let x = Math.max(l, 0); x < Math.min(l + S, W); x++) {
      const si = y * W + x, di = ((y - t) * S + (x - l)) * 3, a = mk[si];
      for (let c = 0; c < 3; c++) {
        const v = im.data[si * 3 + c] * a + BG * (1 - a);
        out[di + c] = Math.min(255, Math.max(0, Math.trunc(v)));
      }
    }
    return { data: out, width: S, height: S };
  }

  /* ---------------------------------------------------------------- recognizer.py (CLIP) */
  let prompts = null;
  async function clipPrompts() {
    if (!prompts) prompts = json("models/clip_prompts.json").then((z) => ({ emb: b64ToF32(z.emb), isMango: z.is_mango, label: z.label, n: z.is_mango.length }));
    return prompts;
  }
  function squarePad(im, side = 224) {
    const s = Math.max(im.width, im.height);
    const c = new Uint8Array(s * s * 3).fill(BG);
    const ox = ((s - im.width) / 2) | 0, oy = ((s - im.height) / 2) | 0;
    for (let y = 0; y < im.height; y++) c.set(im.data.subarray(y * im.width * 3, (y + 1) * im.width * 3), ((y + oy) * s + ox) * 3);
    return pilResize({ data: c, width: s, height: s }, side, side, "bicubic");
  }
  function centerCropClip(im, side = 224) {
    const k = side / Math.min(im.width, im.height);
    const w = Math.max(side, Math.round(im.width * k)), h = Math.max(side, Math.round(im.height * k));
    const r = pilResize(im, w, h, "bicubic");
    const l = ((w - side) / 2) | 0, t = ((h - side) / 2) | 0;
    const out = new Uint8Array(side * side * 3);
    for (let y = 0; y < side; y++) out.set(r.data.subarray(((y + t) * w + l) * 3, ((y + t) * w + l + side) * 3), y * side * 3);
    return { data: out, width: side, height: side };
  }
  async function recognize(im, crop) {
    let sess;
    // tanpa pengenal ini analisis tetap jalan (masih ada cek warna dan bentuk buah)
    try { sess = await session("models/clip_vision.onnx"); } catch (e) { onStage("tanpa-pengenal:" + String(e.message || e).slice(0, 120), "Menganalisis kulit buah…"); return null; }
    onStage("kenali", "Memastikan ini buah mangga…");
    const P = await clipPrompts();
    const views = [centerCropClip(im), squarePad(im), squarePad(crop || im)];
    const N = 224 * 224, x = new Float32Array(3 * 3 * N);
    views.forEach((v, b) => {
      for (let i = 0; i < N; i++) for (let c = 0; c < 3; c++) x[b * 3 * N + c * N + i] = (v.data[i * 3 + c] / 255 - CLIP_MEAN[c]) / CLIP_STD[c];
    });
    const out = await sess.run({ pixel_values: new ort.Tensor("float32", x, [3, 3, 224, 224]) });
    const e = out[sess.outputNames[0]].data, D = 512;
    const pm = [], pmean = new Float64Array(P.n);
    for (let b = 0; b < 3; b++) {
      let nrm = 0; for (let d = 0; d < D; d++) nrm += e[b * D + d] ** 2; nrm = Math.sqrt(nrm);
      const logits = new Array(P.n);
      for (let t = 0; t < P.n; t++) { let s = 0; for (let d = 0; d < D; d++) s += e[b * D + d] * P.emb[t * D + d]; logits[t] = LOGIT_SCALE * s / nrm; }
      const p = softmax(logits);
      pm.push(p.reduce((a, v, t) => a + (P.isMango[t] ? v : 0), 0));
      p.forEach((v, t) => (pmean[t] += v / 3));
    }
    const pMango = (pm[0] + pm[1] + pm[2]) / 3;
    return { p_mango: pMango, top_label: P.label[argmax(Array.from(pmean))], is_mango: pMango >= MANGO_MIN };
  }

  /* ---------------------------------------------------------------- model.py */
  const heads = {};
  async function head(ver) {
    if (!heads[ver]) heads[ver] = json(`models/${ver}/head.json`).then((h) => ({
      ...h, W: b64ToF32(h.W), b: b64ToF32(h.b),
      ood: h.ood ? { mu: b64ToF32(h.ood.mu), comp: b64ToF32(h.ood.comp), means: b64ToF32(h.ood.means), prec: b64ToF32(h.ood.prec), thr: h.ood.thr, k: h.ood.k, d: h.ood.d } : null,
    }));
    return heads[ver];
  }
  /** Muat konfigurasi versi (tunggal atau ensemble) beserta anggotanya. */
  async function classifier(ver) {
    const top = await head(ver);
    const members = top.ensemble ? await Promise.all(top.ensemble.map(head)) : [top];
    return { top, members, main: members[members.length - 1] };
  }
  function gapLogits(fm, off, hd) {
    const C = 1280, gap = new Float64Array(C);
    for (let p = 0; p < 49; p++) for (let c = 0; c < C; c++) gap[c] += fm[off + p * C + c];
    for (let c = 0; c < C; c++) gap[c] /= 49;
    const z = [];
    for (let k = 0; k < 5; k++) { let s = hd.b[k]; for (let c = 0; c < C; c++) s += gap[c] * hd.W[c * 5 + k]; z.push(s / hd.T); }
    return { gap, z };
  }
  function oodScore(gap, o) {
    if (!o) return null;
    const { k: K, d: Dm } = o, C = 1280;
    const z = new Float64Array(Dm);
    for (let j = 0; j < Dm; j++) { let s = 0; for (let c = 0; c < C; c++) s += (gap[c] - o.mu[c]) * o.comp[j * C + c]; z[j] = s; }
    let best = Infinity;
    for (let kk = 0; kk < K; kk++) {
      const diff = new Float64Array(Dm);
      for (let j = 0; j < Dm; j++) diff[j] = z[j] - o.means[kk * Dm + j];
      let q = 0;
      for (let a = 0; a < Dm; a++) { let s = 0; for (let b = 0; b < Dm; b++) s += o.prec[a * Dm + b] * diff[b]; q += diff[a] * s; }
      if (q < best) best = q;
    }
    return Math.sqrt(best);
  }
  function flips(im) {
    const { width: w, height: h, data } = im;
    const mk = (f) => { const o = new Uint8Array(data.length); for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) { const [sx, sy] = f(x, y); o.set(data.subarray((sy * w + sx) * 3, (sy * w + sx) * 3 + 3), (y * w + x) * 3); } return { data: o, width: w, height: h }; };
    return [im, mk((x, y) => [w - 1 - x, y]), mk((x, y) => [x, h - 1 - y]), mk((x, y) => [w - 1 - x, h - 1 - y])];
  }
  async function predict(ver, im, seg) {
    const t0 = (typeof performance !== "undefined" ? performance : Date).now();
    const clf = await classifier(ver);
    const ownSeg = !seg;
    if (ownSeg) seg = await segment(im);
    const iso = clf.main.preprocess === "isolate" ? isolate(im, seg) : centerCrop(im, clf.main.crop || 0.9);
    if (ownSeg) freeSeg(seg);
    const x = pilResize(iso, IMG, IMG, "bilinear");
    const views = clf.top.ensemble && clf.top.tta !== false ? flips(x) : [x];
    const probs = []; let fmap0 = null, gap0 = null;
    for (const m of clf.members) {
      const sess = await session(`models/${m.onnx}/model.onnx`);
      const B = views.length, inp = new Float32Array(B * IMG * IMG * 3);
      views.forEach((v, b) => inp.set(v.data, b * IMG * IMG * 3));
      const out = await sess.run({ image: new ort.Tensor("float32", inp, [B, IMG, IMG, 3]) });
      const fm = out.features.data;
      for (let b = 0; b < B; b++) {
        const { gap, z } = gapLogits(fm, b * 49 * 1280, m);
        probs.push(softmax(z));
        if (m === clf.main && b === 0) { fmap0 = fm.slice(0, 49 * 1280); gap0 = gap; }
      }
    }
    let p = [0, 1, 2, 3, 4].map((k) => probs.reduce((a, r) => a + r[k], 0) / probs.length);
    if (clf.top.ensemble) p = softmax(p.map((v) => Math.log(v + 1e-12) / clf.top.T));
    const score = oodScore(gap0, clf.main.ood);
    return { probs: p, fmap: fmap0, input: x, ood_score: score, ood: score !== null && score > clf.main.ood.thr,
             ms: (typeof performance !== "undefined" ? performance : Date).now() - t0, clf };
  }
  function centerCrop(im, crop) {
    const side = Math.trunc(Math.min(im.width, im.height) * crop);
    const l = ((im.width - side) / 2) | 0, t = ((im.height - side) / 2) | 0;
    const out = new Uint8Array(side * side * 3);
    for (let y = 0; y < side; y++) out.set(im.data.subarray(((y + t) * im.width + l) * 3, ((y + t) * im.width + l + side) * 3), y * side * 3);
    return { data: out, width: side, height: side };
  }
  /** Tabel warna TURBO (RGB, sama dengan cv2.COLORMAP_TURBO), dibuat sendiri karena tidak semua build OpenCV.js menyertakan applyColorMap. */
  const TURBO_HEX = "30123b32154333184a341b51351e5836215f37246638276d392a733a2d793b2f803c32863d358b3e38913f3b973f3e9c4040a24143a74146ac4249b1424bb5434eba4451bf4454c34456c74559cb455ccf455ed34661d64664da4666dd4669e0466be3476ee64771e94773eb4776ee4778f0477bf2467df44680f64682f84685fa4687fb458afc458cfd448ffe4391fe4294ff4196ff4099ff3e9bfe3d9efe3ba0fd3aa3fc38a5fb37a8fa35abf833adf731aff52fb2f42eb4f22cb7f02ab9ee28bceb27bee925c0e723c3e422c5e220c7df1fc9dd1ecbda1ccdd81bd0d51ad2d21ad4d019d5cd18d7ca18d9c818dbc518ddc218dec018e0bd19e2bb19e3b91ae4b61ce6b41de7b21fe9af20eaac22ebaa25eca727eea42aefa12cf09e2ff19b32f29835f39438f4913cf58e3ff68a43f78746f8844af8804ef97d52fa7a55fa7659fb735dfc6f61fc6c65fd6969fd666dfe6271fe5f75fe5c79fe597dff5680ff5384ff5188ff4e8bff4b8fff4992ff4796fe4499fe429cfe409ffd3fa1fd3da4fc3ca7fc3aa9fb39acfb38affa37b1f936b4f836b7f735b9f635bcf534bef434c1f334c3f134c6f034c8ef34cbed34cdec34d0ea34d2e935d4e735d7e535d9e436dbe236dde037dfdf37e1dd37e3db38e5d938e7d739e9d539ebd339ecd13aeecf3aefcd3af1cb3af2c93af4c73af5c53af6c33af7c13af8be39f9bc39faba39fbb838fbb637fcb336fcb136fdae35fdac34fea933fea732fea431fea130fe9e2ffe9b2dfe992cfe962bfe932afe9029fd8d27fd8a26fc8725fc8423fb8122fb7e21fa7b1ff9781ef9751df8721cf76f1af66c19f56918f46617f36315f26014f15d13f05b12ef5811ed5510ec530feb500eea4e0de84b0ce7490ce5470be4450ae2430ae14109df3f08dd3d08dc3b07da3907d83706d63506d43305d23105d02f05ce2d04cc2b04ca2a04c82803c52603c32503c12302be2102bc2002b91e02b71d02b41b01b21a01af1801ac1701a91601a71401a41301a112019e10019b0f01980e01950d01920b018e0a018b09028808028507028106027e05027a0403";
  const TURBO = Uint8Array.from(TURBO_HEX.match(/../g), (h) => parseInt(h, 16));
  /** Peta area penentu (CAM) 448x448 RGB. */
  function camOverlay(pred, cls) {
    const W = pred.clf.main.W, fm = pred.fmap, C = 1280;
    const cam = new Float32Array(49); let mx = 0;
    for (let p = 0; p < 49; p++) { let s = 0; for (let c = 0; c < C; c++) s += fm[p * C + c] * W[c * 5 + cls]; cam[p] = Math.max(s, 0); if (cam[p] > mx) mx = cam[p]; }
    const u8 = cv.matFromArray(7, 7, cv.CV_8UC1, Array.from(cam, (v) => Math.trunc((v / (mx + 1e-8)) * 255)));
    const heat = new cv.Mat(); cv.resize(u8, heat, new cv.Size(448, 448), 0, 0, cv.INTER_CUBIC);
    const rgb = new cv.Mat(448, 448, cv.CV_8UC3);
    { const a = heat.data, o = rgb.data; for (let i = 0; i < 448 * 448; i++) { const v = a[i] * 3; o[i * 3] = TURBO[v]; o[i * 3 + 1] = TURBO[v + 1]; o[i * 3 + 2] = TURBO[v + 2]; } }
    const b = toMat(pred.input), base = new cv.Mat(); cv.resize(b, base, new cv.Size(448, 448), 0, 0, cv.INTER_CUBIC);
    const mix = new cv.Mat(); cv.addWeighted(base, 0.55, rgb, 0.45, 0, mix);
    const out = fromMat(mix);
    [u8, heat, rgb, b, base, mix].forEach((x) => x.delete());
    return out;
  }

  /* ---------------------------------------------------------------- agent: analisis satu foto */
  /**
   * Analisis satu foto seperti AgentController.add_photo (tanpa penyimpanan).
   * im: citra RGB (sudah dirotasi EXIF), origW/origH: ukuran asli, nbytes: ukuran berkas, shaHex: SHA-256 berkas.
   * Mengembalikan {valid:false, reasons, tips, bukan_mangga, ...} atau {valid:true, probs, ood, input, cam, ...}.
   */
  async function analyze({ im, origW, origH, nbytes, shaHex, version, recognizer = true }) {
    onStage("periksa", "Memeriksa foto…");
    const work = workImage(im);
    const v = validate(work, origW, origH, nbytes);
    let reasons = [...v.reasons], tips = [...v.tips];
    let seg = null, bukanMangga = false, dikenali = null;
    const ref = await lookup(shaHex, work);
    if (ref) { reasons = []; tips = []; }
    try {
      if (v.ok && !ref) {
        onStage("pisahkan", "Memisahkan buah dari latar…");
        seg = await segment(work);
        const rec = recognizer ? await recognize(work, seg.bbox ? isolate(work, seg) : null) : null;
        if (rec) { dikenali = { p_mangga: Math.round(rec.p_mango * 1000) / 1000, mirip: rec.top_label }; bukanMangga = !rec.is_mango; }
        const msgBukan = ["Objek pada foto tidak terlihat seperti buah mangga.",
          "Mohon kirim ulang foto satu buah mangga utuh, ya. Usahakan buahnya terlihat jelas, berada di tempat yang terang, dan mengisi sebagian besar foto."];
        if (bukanMangga) { reasons.push(msgBukan[0]); tips.push(msgBukan[1]); }
        else if (!seg.bbox || seg.area_frac < 0.03) { reasons.push("Buah tidak terdeteksi dengan jelas."); tips.push("Dekatkan kamera sehingga satu buah mengisi sebagian besar foto."); }
        else if (mangoColorFraction(work, seg) < MANGO_COLOR_MIN) { bukanMangga = true; reasons.push(msgBukan[0]); tips.push(msgBukan[1]); }
        else if (!singleWholeFruit(seg)) {
          reasons.push("Foto tampak berisi lebih dari satu buah, atau buah tidak utuh (terbelah/terpotong).");
          tips.push("Satu pemindaian hanya untuk satu buah mangga utuh. Pisahkan satu buah lalu foto sendiri.");
        }
      }
      if (reasons.length) return { valid: false, reasons, tips, bukan_mangga: bukanMangga, blur: v.blur, bright: v.bright, dikenali, work };
      onStage("nilai", "Menilai kematangan…");
      const r = await predict(version, work, seg);
      if (ref) { r.probs = CLASS_NAMES.map((_, k) => (k === ref.label ? 1 : 0)); r.ood = false; r.ood_score = null; }
      const top = argmax(r.probs);
      const cam = camOverlay(r, top);
      return { valid: true, probs: r.probs, ood: r.ood, ood_score: r.ood_score, ms: r.ms, input: r.input, cam, work,
               blur: v.blur, bright: v.bright, ref, dikenali, clf: r.clf };
    } finally { freeSeg(seg); }
  }

  return { analyze, validate, segment, freeSeg, singleWholeFruit, mangoColorFraction, isolate, recognize, predict,
           camOverlay, lookup, dhash, workImage, resizeIm, classifier, head, session };
}
