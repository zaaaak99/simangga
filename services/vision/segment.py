"""Segmentasi buah (Validator + Pra-pemrosesan).

Memakai U^2-Net-p (Qin et al., 2020), model salient-object-detection ringan (4,6 MB, ONNX), untuk
memisahkan buah dari latar. Tujuannya:
  1. Model klasifikasi hanya melihat kulit buah, bukan latar. Dataset memiliki latar yang
     berbeda per kelas (lantai keramik, papan kayu, granit), sehingga tanpa segmentasi model
     bisa "menghafal" latar dan salah besar pada foto dengan latar lain.
  2. RB-05: mendeteksi foto berisi lebih dari satu buah, atau tanpa objek yang jelas.
"""
from dataclasses import dataclass
from pathlib import Path
import threading

import cv2
import numpy as np
from PIL import Image

MODEL_PATH = Path(__file__).resolve().parents[2] / "ml" / "segmentation" / "u2netp.onnx"
BG_GRAY = (128, 128, 128)
ELLIPSE_IOU_MIN = 0.88
SOLIDITY_MIN = 0.94
EDGE_MAX = 0.09      # di atas maksimum dataset (0,069): pasti tumpukan / banyak buah
EDGE_SMOOTH = 0.03   # kulit mulus (persentil 95 dataset 0,030)
_MEAN = np.array([0.485, 0.456, 0.406], np.float32)
_STD = np.array([0.229, 0.224, 0.225], np.float32)


@dataclass
class Segmentation:
    mask: np.ndarray          # float32 0..1, ukuran sama dengan citra
    bbox: tuple | None        # (x0, y0, x1, y1) objek utama
    area_frac: float          # luas objek utama / luas citra
    n_objects: int            # jumlah objek besar (untuk RB-05)
    ellipse_iou: float = 1.0  # kecocokan bentuk badan buah dengan elips (buah utuh ~ elips)
    solidity: float = 1.0     # luas / luas convex hull (tumpukan atau buah terbelah < 1)
    edge_density: float = 0.0 # kerapatan garis tepi di dalam objek (tumpukan buah = banyak batas antarbuah)
    fruit_mask: np.ndarray | None = None  # mask tanpa daun/tangkai, dipakai untuk klasifikasi

    def shape_ok(self) -> bool:
        return self.ellipse_iou >= ELLIPSE_IOU_MIN and self.solidity >= SOLIDITY_MIN

    def single_whole_fruit(self) -> bool:
        """RB-05: satu buah utuh. Daun & tangkai diabaikan (opening morfologi) sebelum bentuk dinilai.
        Ditolak bila: >= 2 badan buah; tekstur dalam objek sangat rapat (tumpukan); bentuk jauh dari elips;
        atau bentuk tidak elips DAN bertekstur (tumpukan/buah terbelah). Ambang dari 3.150 foto dataset:
        ellipse IoU >= 0,91, soliditas >= 0,98, kerapatan tepi <= 0,069 (maksimum)."""
        if self.n_objects >= 2 or self.edge_density > EDGE_MAX:
            return False
        if self.ellipse_iou < 0.80 or self.solidity < 0.85:
            return False
        return self.shape_ok() or self.edge_density <= EDGE_SMOOTH


class Segmenter:
    def __init__(self, path: Path = MODEL_PATH):
        import onnxruntime as ort
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 2
        self.sess = ort.InferenceSession(str(path), opts, providers=["CPUExecutionProvider"])
        self.inp = self.sess.get_inputs()[0].name
        self.lock = threading.Lock()

    def saliency(self, im: Image.Image) -> np.ndarray:
        x = np.asarray(im.convert("RGB").resize((320, 320), Image.BILINEAR), np.float32)
        x = x / max(x.max(), 1e-6)
        x = ((x - _MEAN) / _STD).transpose(2, 0, 1)[None]
        with self.lock:
            d = self.sess.run(None, {self.inp: x})[0][0, 0]
        d = (d - d.min()) / (d.max() - d.min() + 1e-8)
        return cv2.resize(d, im.size, interpolation=cv2.INTER_LINEAR)

    def segment(self, im: Image.Image) -> Segmentation:
        m = self.saliency(im)
        binm = (m > 0.5).astype(np.uint8)
        n, lab, stats, _ = cv2.connectedComponentsWithStats(binm, 8)
        H, W = binm.shape
        if n <= 1:
            return Segmentation(m, None, 0.0, 0)
        areas = stats[1:, cv2.CC_STAT_AREA]
        order = np.argsort(areas)[::-1]
        main = order[0] + 1
        big = [a for a in areas if a >= 0.35 * areas.max() and a >= 0.03 * H * W]
        x, y, w, h = stats[main, :4]
        comp = (lab == main).astype(np.uint8)
        body, n_bodies = fruit_body(comp)
        iou, sol = shape_stats(body)
        ed = edge_density(np.asarray(im.convert("RGB")), comp)
        grow = max(3, int(0.03 * max(w, h)))
        body_d = cv2.dilate(body, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * grow + 1, 2 * grow + 1)))
        fm = m * body_d.astype(np.float32)
        bx, by, bw, bh = cv2.boundingRect(body)
        return Segmentation(m, (int(bx), int(by), int(bx + bw), int(by + bh)), float(areas.max() / (H * W)),
                            max(len(big), n_bodies), iou, sol, ed, fm)


def fruit_body(comp: np.ndarray) -> tuple[np.ndarray, int]:
    """Buang struktur tipis (daun, tangkai) dengan opening berjari-jari 0,4 x jari-jari terbesar objek.
    Mengembalikan badan buah terbesar dan jumlah badan besar (dua buah bersentuhan -> 2)."""
    dt = cv2.distanceTransform(comp, cv2.DIST_L2, 5)
    r = max(1, int(0.4 * dt.max()))
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1))
    op = cv2.morphologyEx(comp, cv2.MORPH_OPEN, k)
    n, lab, st, _ = cv2.connectedComponentsWithStats(op, 8)
    if n <= 1:
        return comp, 1
    areas = st[1:, cv2.CC_STAT_AREA]
    big = int(sum(a >= 0.35 * areas.max() for a in areas))
    return (lab == 1 + int(np.argmax(areas))).astype(np.uint8), big


def edge_density(rgb: np.ndarray, comp: np.ndarray) -> float:
    ys, xs = np.where(comp)
    g = cv2.cvtColor(rgb[ys.min():ys.max() + 1, xs.min():xs.max() + 1], cv2.COLOR_RGB2GRAY)
    mm = comp[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    s = 256 / max(g.shape)
    g = cv2.resize(g, None, fx=s, fy=s)
    mm = cv2.erode(cv2.resize(mm, (g.shape[1], g.shape[0]), interpolation=cv2.INTER_NEAREST), np.ones((9, 9), np.uint8))
    if not mm.any():
        return 0.0
    e = cv2.Canny(cv2.GaussianBlur(g, (5, 5), 0), 60, 150) > 0
    return float(e[mm > 0].mean())


# Porsi piksel objek yang berwarna kulit mangga (hijau-kuning-jingga-merah, cukup jenuh).
# Kalibrasi: 1.050 foto dataset -> minimum 0,66 (persentil 1: 0,76); mangga berkulit pudar/berserbuk
# dari unggahan pengguna 0,25; kertas putih 0,007. Ambang 0,10 memberi jarak aman ke kedua sisi.
MANGO_COLOR_MIN = 0.10


def mango_color_fraction(im: Image.Image, seg: Segmentation) -> float:
    """Porsi piksel objek utama yang warnanya mungkin kulit mangga. Benda putih/abu-abu/hitam
    (kertas, kain, dinding) atau biru/ungu bernilai rendah."""
    if seg.bbox is None:
        return 0.0
    m = (seg.fruit_mask if seg.fruit_mask is not None else seg.mask) > 0.5
    if not m.any():
        return 0.0
    hsv = cv2.cvtColor(np.asarray(im.convert("RGB")), cv2.COLOR_RGB2HSV)
    h, s, v = hsv[..., 0][m], hsv[..., 1][m], hsv[..., 2][m]
    ok = (s >= 50) & (v >= 40) & ((h <= 95) | (h >= 165))  # hue OpenCV 0-180
    return float(ok.mean())


def looks_like_mango(im: Image.Image, seg: Segmentation) -> bool:
    return mango_color_fraction(im, seg) >= MANGO_COLOR_MIN


def shape_stats(comp: np.ndarray) -> tuple[float, float]:
    cnts, _ = cv2.findContours(comp, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    c = max(cnts, key=cv2.contourArea)
    if len(c) < 5:
        return 0.0, 0.0
    el = np.zeros_like(comp)
    cv2.ellipse(el, cv2.fitEllipse(c), 1, -1)
    iou = float((comp & el).sum() / ((comp | el).sum() + 1e-9))
    sol = float(cv2.contourArea(c) / (cv2.contourArea(cv2.convexHull(c)) + 1e-9))
    return iou, sol


def isolate(im: Image.Image, seg: Segmentation, bg=BG_GRAY, pad: float = 0.08) -> Image.Image:
    """Potong persegi di sekitar buah dan ganti latar dengan warna netral."""
    a = np.asarray(im.convert("RGB"), np.float32)
    H, W = a.shape[:2]
    if seg.bbox is None:
        return im.convert("RGB")
    m = (seg.fruit_mask if seg.fruit_mask is not None else seg.mask)[..., None]
    out = a * m + np.array(bg, np.float32) * (1 - m)
    x0, y0, x1, y1 = seg.bbox
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    side = max(x1 - x0, y1 - y0) * (1 + 2 * pad)
    l, t = int(round(cx - side / 2)), int(round(cy - side / 2))
    r, b = l + int(side), t + int(side)
    canvas = np.full((int(side), int(side), 3), bg, np.float32)
    sl, st_, sr, sb = max(l, 0), max(t, 0), min(r, W), min(b, H)
    canvas[st_ - t:sb - t, sl - l:sr - l] = out[st_:sb, sl:sr]
    return Image.fromarray(canvas.clip(0, 255).astype(np.uint8))


_default = None


def get_segmenter() -> Segmenter:
    global _default
    if _default is None:
        _default = Segmenter()
    return _default
