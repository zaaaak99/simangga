"""Bangun versi web statis SIMANGGA (GitHub Pages) ke folder web/dist.

    python web/build.py            # butuh numpy; jalankan "npm ci" di folder web/ dulu untuk pustaka JS

Isi dist/:
  index.html, admin.html, assets/   antarmuka dari apps/web (sama dengan versi server), path dibuat relatif
  assets/local/                     engine AI + backend Supabase yang berjalan di perangkat
  vendor/                           onnxruntime-web, OpenCV.js, jsPDF, JSZip
  models/                           ONNX + bobot kepala/OOD/prompt dalam format JSON
  data/dataset_index.json           indeks foto dataset (pencocokan foto dataset berlabel)
"""
import base64
import json
import re
import shutil
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
DIST = WEB / "dist"
MODELS = ROOT / "ml" / "models"
KEEP_METRICS = ["architecture", "pretrained", "transfer_learning", "test_accuracy", "test_macro_f1", "test_per_class_f1",
                "test_off_by_one_accuracy", "ece_before", "ece_after", "temperature", "tau", "delta", "decision",
                "baseline_hsv_svm", "confusion_matrix", "latency_ms_p50", "latency_ms_p95", "model_size_mb", "n_train",
                "n_val", "n_test", "total_epochs", "train_seconds", "trained_at", "preprocess", "robustness_background",
                "ood_rate_test", "retrained_from", "n_corrections", "corrections_accuracy_before",
                "corrections_accuracy_after", "test_accuracy_before", "resnet_comparison", "config"]


def b64(a) -> str:
    return base64.b64encode(np.ascontiguousarray(a, dtype=np.float32).tobytes()).decode()


def export_models(out: Path) -> list[dict]:
    """Setiap versi -> models/<v>/head.json (+ model.onnx bila punya backbone sendiri)."""
    catalog = []
    for d in sorted(MODELS.iterdir()):
        mf = d / "metrics.json"
        if not mf.exists():
            continue
        m = json.loads(mf.read_text())
        od = out / d.name
        od.mkdir(parents=True, exist_ok=True)
        head = {"version": d.name, "T": float(m.get("temperature", 1.0)), "tau": float(m.get("tau", 0.7)),
                "tau_per_class": m.get("tau_per_class"), "delta": float(m.get("delta", 0.15)),
                "preprocess": m.get("preprocess", "center_crop"), "crop": float(m.get("crop", 0.9))}
        if m.get("ensemble"):
            head.update(ensemble=m["ensemble"], tta=bool(m.get("tta", True)), W=b64(np.zeros(1)), b=b64(np.zeros(1)))
        else:
            if not (d / "cam_weights.npz").exists():
                continue
            z = np.load(d / "cam_weights.npz")
            head.update(W=b64(z["W"]), b=b64(z["b"]))
            backbone = m.get("backbone_from") or d.name
            if not (MODELS / backbone / "model.onnx").exists():
                continue
            head["onnx"] = backbone
            if (d / "ood.npz").exists():
                o = np.load(d / "ood.npz")
                head["ood"] = {"mu": b64(o["mu"]), "comp": b64(o["comp"]), "means": b64(o["means"]), "prec": b64(o["prec"]),
                               "thr": float(o["thr"]), "k": int(o["means"].shape[0]), "d": int(o["means"].shape[1])}
            if (d / "model.onnx").exists():
                shutil.copy2(d / "model.onnx", od / "model.onnx")
        (od / "head.json").write_text(json.dumps(head))
        for p in d.glob("*.png"):
            shutil.copy2(p, od / p.name)
        catalog.append({"versi": d.name, "arsitektur": m.get("architecture"), "macro_f1": m.get("test_macro_f1"),
                        "ece": m.get("ece_after"), "tanggal_latih": m.get("trained_at"),
                        "metrics": {k: m.get(k) for k in KEEP_METRICS},
                        "plots": sorted(p.name for p in d.glob("*.png")),
                        "rank": [m.get("preprocess") == "isolate",
                                 round(min((v["accuracy"] for v in (m.get("robustness_background") or {}).values()), default=0.0), 2),
                                 m.get("test_macro_f1") or 0]})
    # ensemble hanya tersedia bila semua anggotanya diekspor
    names = {c["versi"] for c in catalog}
    for c in list(catalog):
        h = json.loads((out / c["versi"] / "head.json").read_text())
        if h.get("ensemble") and not all(v in names for v in h["ensemble"]):
            catalog.remove(c)
    (out / "catalog.json").write_text(json.dumps(catalog))
    return catalog


def export_clip(out: Path):
    src = ROOT / "ml" / "recognizer"
    if not (src / "clip_vision.onnx").exists():
        return
    shutil.copy2(src / "clip_vision.onnx", out / "clip_vision.onnx")
    z = np.load(src / "prompts.npz")
    (out / "clip_prompts.json").write_text(json.dumps({"emb": b64(z["emb"]), "is_mango": [bool(v) for v in z["is_mango"]],
                                                       "label": [str(s) for s in z["label"]]}))


def export_index(out: Path):
    z = np.load(ROOT / "data" / "processed" / "dataset_index.npz")
    out.mkdir(parents=True, exist_ok=True)
    (out / "dataset_index.json").write_text(json.dumps({
        "sha": z["sha"].tolist(), "dhash": base64.b64encode(z["dhash"].tobytes()).decode(),
        "label": [int(v) for v in z["label"]], "name": [str(s) for s in z["name"]]}))


API_SHIM = """async function api(path, opt = {}) {
  await window.LocalAPIReady;
  try { return await window.LocalAPI.request(path, opt); }
  catch (e) {
    if (e.status === 401 && !path.startsWith("/auth/")) { state.user = null; go("/login"); throw new Error("Sesi berakhir, silakan masuk kembali."); }
    throw e;
  }
}"""


def copy_ui():
    src = ROOT / "apps" / "web"
    shutil.copytree(src / "assets", DIST / "assets")
    local = ['<script src="assets/local/config.js?v=__V__"></script>', '<script src="vendor/jspdf.umd.min.js?v=__V__"></script>',
             '<script src="vendor/jszip.min.js?v=__V__"></script>',
             '<script type="module" src="assets/local/backend.mjs?v=__V__"></script>']
    for name in ["index.html", "admin.html"]:
        html = (src / name).read_text()
        html = html.replace('href="/assets/', 'href="assets/').replace('src="/assets/', 'src="assets/')
        html = html.replace('<script src="assets/common.js', "\n".join(local) + '\n<script src="assets/common.js')
        (DIST / name).write_text(html)
    common = DIST / "assets" / "common.js"
    c = common.read_text()
    a, b = c.index("async function api("), c.index("\nfunction modal(")
    c = c[:a] + API_SHIM + c[b:]
    common.write_text(c)
    for js in (DIST / "assets").glob("*.js"):
        s = js.read_text()
        s = s.replace('src="/api/v1/models/${esc(m.versi)}/plots/${p}"', 'src="models/${esc(m.versi)}/${p}"')
        s = s.replace('href="/admin"', 'href="admin.html"').replace('location.assign("/admin")', 'location.assign("admin.html")')
        s = s.replace('"/assets/', '"assets/')
        s = s.replace('href="/"', 'href="./"').replace('href="/#/', 'href="./#/')
        js.write_text(s)
    for css in (DIST / "assets").glob("*.css"):
        css.write_text(css.read_text().replace("url(/assets/", "url("))
    local_dir = DIST / "assets" / "local"
    shutil.copytree(WEB / "src", local_dir)
    # engine untuk Web Worker klasik (importScripts): modul yang sama tanpa "export"
    eng = (local_dir / "engine.mjs").read_text()
    names = re.findall(r"^export (?:async )?(?:function|const) (\w+)", eng, re.M)
    (local_dir / "engine.js").write_text("self.SimanggaEngine = (() => {\n" + re.sub(r"^export ", "", eng, flags=re.M)
                                         + "\nreturn { " + ", ".join(names) + " };\n})();\n")
    # versi untuk membatalkan cache
    import hashlib, time
    v = hashlib.sha1(str(time.time()).encode()).hexdigest()[:8]
    be = local_dir / "backend.mjs"
    be.write_text(be.read_text().replace('"./engine.mjs"', f'"./engine.mjs?v={v}"'))
    for f in list(DIST.glob("*.html")):
        f.write_text(f.read_text().replace("__V__", v))
    (DIST / ".nojekyll").write_text("")
    (DIST / "404.html").write_text('<meta http-equiv="refresh" content="0;url=./">')


def copy_vendor():
    nm = WEB / "node_modules"
    vd = DIST / "vendor"
    vd.mkdir(parents=True, exist_ok=True)
    files = {nm / "onnxruntime-web/dist/ort.wasm.min.js": "ort.wasm.min.js",
             # versi 1.18: berkas WASM tanpa thread/shared memory (iPhone Safari menolak shared memory 4 GB)
             nm / "onnxruntime-web/dist/ort-wasm-simd.wasm": "ort-wasm-simd.wasm",
             nm / "onnxruntime-web/dist/ort-wasm.wasm": "ort-wasm.wasm",
             nm / "@techstark/opencv-js/dist/opencv.js": "opencv.js",
             nm / "jspdf/dist/jspdf.umd.min.js": "jspdf.umd.min.js",
             nm / "jszip/dist/jszip.min.js": "jszip.min.js"}
    for s, d in files.items():
        if not s.exists():
            sys.exit(f"Pustaka tidak ditemukan: {s}. Jalankan 'npm ci' di folder web/.")
        shutil.copy2(s, vd / d)


if __name__ == "__main__":
    if DIST.exists():
        shutil.rmtree(DIST)
    DIST.mkdir(parents=True)
    copy_ui()
    copy_vendor()
    (DIST / "models").mkdir()
    shutil.copy2(ROOT / "ml" / "segmentation" / "u2netp.onnx", DIST / "models" / "u2netp.onnx")
    cat = export_models(DIST / "models")
    export_clip(DIST / "models")
    export_index(DIST / "data")
    # ukuran dan hash berkas besar: untuk progres, deteksi unduhan rusak, dan pembaruan cache
    import hashlib
    big = [f for d in ("models", "data", "vendor") for f in (DIST / d).rglob("*") if f.is_file() and f.suffix != ".png"]
    (DIST / "files.json").write_text(json.dumps({f.relative_to(DIST).as_posix(): [
        f.stat().st_size, hashlib.sha256(f.read_bytes()).hexdigest()[:10]] for f in big}))
    total = sum(f.stat().st_size for f in DIST.rglob("*") if f.is_file())
    print(f"Selesai: {len(cat)} versi model, {total / 1e6:.0f} MB -> {DIST}")
