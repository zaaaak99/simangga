"""Validator Citra (FR-01, FR-02): format, ukuran, ketajaman, dan pencahayaan."""
import io
from dataclasses import dataclass, field

import cv2
import numpy as np
from PIL import Image, ImageOps

from services import config


@dataclass
class ValidationResult:
    ok: bool
    image: Image.Image | None = None
    reasons: list[str] = field(default_factory=list)
    tips: list[str] = field(default_factory=list)
    blur_score: float | None = None
    brightness: float | None = None


def validate(raw: bytes) -> ValidationResult:
    if len(raw) > config.MAX_UPLOAD_MB * 1024 * 1024:
        return ValidationResult(False, reasons=[f"Ukuran berkas melebihi {config.MAX_UPLOAD_MB:.0f} MB."],
                                tips=["Kecilkan resolusi foto atau gunakan kamera bawaan aplikasi."])
    try:
        im = Image.open(io.BytesIO(raw))
        fmt = im.format
        im.verify()
        im = Image.open(io.BytesIO(raw))
        im = ImageOps.exif_transpose(im).convert("RGB")
    except Exception:
        return ValidationResult(False, reasons=["Berkas bukan citra yang dapat dibaca."],
                                tips=["Unggah foto berformat JPG atau PNG."])
    if fmt not in config.ALLOWED_FORMATS:
        return ValidationResult(False, reasons=[f"Format {fmt} tidak didukung."],
                                tips=["Unggah foto berformat JPG atau PNG."])

    w, h = im.size
    reasons, tips = [], []
    if min(w, h) < config.MIN_SIDE_PX:
        reasons.append(f"Resolusi terlalu kecil ({w}×{h} piksel).")
        tips.append(f"Gunakan foto minimal {config.MIN_SIDE_PX} piksel di sisi terpendek.")

    # Ukur di skala yang sama dengan dataset (300 px) agar ambang konsisten
    g = cv2.cvtColor(np.asarray(im.resize((300, 300))), cv2.COLOR_RGB2GRAY)
    blur = float(cv2.Laplacian(g, cv2.CV_64F).var())
    bright = float(g.mean())
    if blur < config.BLUR_MIN_VAR:
        reasons.append("Foto terlihat buram.")
        tips.append("Pegang ponsel dengan stabil dan ketuk layar untuk fokus pada buah.")
    if bright < config.BRIGHT_MIN:
        reasons.append("Foto terlalu gelap.")
        tips.append("Pindah ke tempat yang lebih terang atau dekat jendela.")
    elif bright > config.BRIGHT_MAX:
        reasons.append("Foto terlalu terang / silau.")
        tips.append("Hindari cahaya matahari langsung atau lampu kilat.")

    return ValidationResult(not reasons, im if not reasons else None, reasons, tips, round(blur, 1), round(bright, 1))
