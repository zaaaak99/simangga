"""Unit test modul inti (Proposal 6.4): decision engine, validator, rule rekomendasi."""
import io

import numpy as np
from PIL import Image

from services.agent.decision import DITERIMA, PERLU_FOTO_ULANG, RAGU, aggregate, decide
from services.recommender.rules import recommend
from services.vision.validator import validate

TAU, DELTA = 0.70, 0.15


def jpeg(arr):
    b = io.BytesIO(); Image.fromarray(arr.astype("uint8")).save(b, "JPEG"); return b.getvalue()


def textured(mean=130):
    rng = np.random.default_rng(0)
    return np.clip(rng.normal(mean, 40, (300, 300, 3)), 0, 255)


def test_diterima_jika_yakin():
    d = decide([[0.02, 0.03, 0.05, 0.85, 0.05]], TAU, DELTA)
    assert d.status == DITERIMA and d.final_class == 3


def test_minta_foto_ulang_jika_ragu():
    d = decide([[0.05, 0.05, 0.45, 0.40, 0.05]], TAU, DELTA)
    assert d.status == PERLU_FOTO_ULANG and d.final_class is None


def test_margin_kecil_tidak_diterima():
    # p1 >= TAU tetapi selisih dengan p2 < DELTA -> tidak boleh dianggap pasti (RB-02)
    d = decide([[0.0, 0.0, 0.25, 0.72, 0.03]], 0.70, 0.50)
    assert d.status == PERLU_FOTO_ULANG


def test_ragu_setelah_tiga_foto():
    p = [0.05, 0.05, 0.45, 0.40, 0.05]
    d = decide([p, p, p], TAU, DELTA, max_photos=3)
    assert d.status == RAGU and {d.top_class, d.second_class} == {2, 3}


def test_agregasi_rata_rata():
    a = aggregate([[1, 0, 0, 0, 0], [0, 1, 0, 0, 0]])
    assert np.allclose(a, [0.5, 0.5, 0, 0, 0])


def test_foto_kedua_bisa_meyakinkan():
    d = decide([[0.05, 0.05, 0.30, 0.55, 0.05], [0.0, 0.0, 0.0, 0.99, 0.01]], TAU, DELTA)
    assert d.status == DITERIMA and d.final_class == 3


def test_rekomendasi_tersedia_untuk_semua_kelas():
    for k in range(5):
        assert recommend(k)["saran"]
    assert "manual" in recommend(None)["saran"]


def test_validator_menolak_bukan_citra():
    assert not validate(b"bukan gambar").ok


def test_validator_menolak_gelap():
    r = validate(jpeg(textured(15)))
    assert not r.ok and any("gelap" in x for x in r.reasons)


def test_validator_menolak_buram():
    r = validate(jpeg(np.full((300, 300, 3), 128)))
    assert not r.ok and any("buram" in x for x in r.reasons)


def test_validator_menerima_foto_layak():
    assert validate(jpeg(textured(130))).ok


def test_validator_menolak_terlalu_kecil():
    r = validate(jpeg(textured(130)[:60, :60]))
    assert not r.ok


# ---------------------------------------------------------------- tambahan: OOD, bentuk buah (RB-05), SUS
import cv2  # noqa: E402

from services.vision.segment import shape_stats  # noqa: E402


def test_ood_mencegah_hasil_pasti():
    d = decide([[0.97, 0.01, 0.01, 0.005, 0.005]], TAU, DELTA, ood_flags=[True])
    assert d.status == PERLU_FOTO_ULANG and d.ood_blocked


def test_ood_minoritas_tidak_menghalangi():
    p = [0.97, 0.01, 0.01, 0.005, 0.005]
    d = decide([p, p, p], TAU, DELTA, ood_flags=[True, False, False])
    assert d.status == DITERIMA


def test_ood_tetap_ragu_setelah_batas():
    p = [0.97, 0.01, 0.01, 0.005, 0.005]
    d = decide([p, p, p], TAU, DELTA, ood_flags=[True, True, False])
    assert d.status == RAGU and d.ood_blocked


def _mask_ellipse(n=1):
    m = np.zeros((300, 300), np.uint8)
    if n == 1:
        cv2.ellipse(m, (150, 150), (70, 100), 15, 0, 360, 1, -1)
    else:  # dua buah bersentuhan
        cv2.ellipse(m, (110, 150), (50, 80), 0, 0, 360, 1, -1)
        cv2.ellipse(m, (195, 150), (50, 80), 0, 0, 360, 1, -1)
    return m


def test_bentuk_satu_buah_utuh():
    iou, sol = shape_stats(_mask_ellipse(1))
    assert iou > 0.95 and sol > 0.98


def test_bentuk_dua_buah_bersentuhan_ditolak():
    from services.vision.segment import ELLIPSE_IOU_MIN, SOLIDITY_MIN
    iou, sol = shape_stats(_mask_ellipse(2))
    assert iou < ELLIPSE_IOU_MIN or sol < SOLIDITY_MIN


def test_skor_sus():
    from apps.api.main import sus_score
    # versi 2 (semua pernyataan positif): 5 semua = 100
    assert sus_score([5] * 10) == 100
    assert sus_score([1] * 10) == 0
    assert sus_score([3] * 10) == 50
    # versi 1 (SUS standar, item genap negatif) tetap dihitung benar untuk respons lama
    assert sus_score([5, 1, 5, 1, 5, 1, 5, 1, 5, 1], versi=1) == 100
    assert sus_score([1, 5, 1, 5, 1, 5, 1, 5, 1, 5], versi=1) == 0
    assert sus_score([3] * 10, versi=1) == 50


def test_sertifikat_https_dibuat(tmp_path, monkeypatch):
    from services import config
    monkeypatch.setattr(config, "STORAGE_DIR", tmp_path)
    from apps.api.serve_https import ensure_cert
    cert, key, ips = ensure_cert()
    assert cert.read_bytes().startswith(b"-----BEGIN CERTIFICATE") and "127.0.0.1" in ips
    assert ensure_cert()[0] == cert  # dipakai ulang, tidak dibuat lagi


def test_buah_berdaun_tetap_satu_buah():
    """Daun/tangkai menempel tidak boleh membuat satu buah ditolak (RB-05)."""
    from services.vision.segment import Segmentation, fruit_body, edge_density
    m = _mask_ellipse(1)
    leaf = np.zeros_like(m)
    cv2.ellipse(leaf, (210, 55), (55, 14), -35, 0, 360, 1, -1)  # daun tipis di ujung buah
    comp = np.maximum(m, leaf)
    body, nb = fruit_body(comp)
    iou, sol = shape_stats(body)
    rgb = np.full((300, 300, 3), 120, np.uint8)
    s = Segmentation(None, (0, 0, 1, 1), 0.3, nb, iou, sol, edge_density(rgb, comp))
    assert s.single_whole_fruit()


def test_tumpukan_bertekstur_ditolak():
    from services.vision.segment import Segmentation
    assert not Segmentation(None, (0, 0, 1, 1), 0.7, 1, 0.87, 0.94, 0.17).single_whole_fruit()


def test_ambang_per_kelas():
    taus = [0.70, 0.70, 0.85, 0.70, 0.70]
    mengkal = [0.02, 0.05, 0.80, 0.10, 0.03]   # 80% Mengkal: belum cukup (butuh 85%)
    matang = [0.02, 0.03, 0.10, 0.80, 0.05]    # 80% Matang: cukup (butuh 70%)
    assert decide([mengkal], taus, DELTA).status == PERLU_FOTO_ULANG
    d = decide([matang], taus, DELTA)
    assert d.status == DITERIMA and d.tau_used == 0.70
