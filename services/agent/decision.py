"""Decision Engine (FR-05, FR-06, Proposal 5.6 & RB-02/RB-03).

Aturan proposal:
    p1 >= TAU dan p1 - p2 >= DELTA            -> DITERIMA
    selain itu, jika jumlah_foto < MAX_PHOTOS -> PERLU_FOTO_ULANG
    selain itu                                -> RAGU (dua kelas teratas)

Tambahan (penanganan "foto bukan mangga / di luar kondisi data latih", Proposal Tabel 3 & 6.3):
hasil hanya boleh DITERIMA bila lebih dari separuh foto berada di dalam distribusi data latih.
"""
from dataclasses import dataclass

import numpy as np

DITERIMA = "DITERIMA"
PERLU_FOTO_ULANG = "PERLU_FOTO_ULANG"
RAGU = "RAGU"


@dataclass
class Decision:
    status: str
    probs: list[float]          # probabilitas gabungan (rata-rata semua foto)
    top_class: int
    second_class: int
    p1: float
    p2: float
    margin: float
    n_photos: int
    final_class: int | None     # None bila RAGU / foto ulang
    ood_blocked: bool = False   # keyakinan cukup tetapi foto di luar distribusi data latih
    tau_used: float = 0.0       # ambang TAU yang berlaku untuk kelas teratas


def aggregate(prob_list: list[list[float]]) -> np.ndarray:
    """p_k = (1/m) * jumlah(p_k dari tiap foto)."""
    return np.mean(np.asarray(prob_list, dtype=float), axis=0)


def decide(prob_list: list[list[float]], tau, delta: float, max_photos: int = 3,
           ood_flags: list[bool] | None = None) -> Decision:
    """tau boleh satu angka atau daftar 5 angka (ambang per kelas teratas): kelas yang sering
    tertukar dengan tetangganya diminta keyakinan lebih tinggi sebelum diterima."""
    p = aggregate(prob_list)
    order = np.argsort(p)[::-1]
    tau = float(tau[int(order[0])]) if isinstance(tau, (list, tuple, np.ndarray)) else float(tau)
    p1, p2 = float(p[order[0]]), float(p[order[1]])
    margin = p1 - p2
    m = len(prob_list)
    n_ood = sum(bool(f) for f in (ood_flags or []))
    confident = p1 >= tau and margin >= delta
    in_dist = n_ood < m / 2
    if confident and in_dist:
        status, final = DITERIMA, int(order[0])
    elif m < max_photos:
        status, final = PERLU_FOTO_ULANG, None
    else:
        status, final = RAGU, None
    return Decision(status, [float(v) for v in p], int(order[0]), int(order[1]), p1, p2, margin, m, final,
                    ood_blocked=confident and not in_dist, tau_used=tau)


def retake_hint(n_photos: int, ood: bool = False) -> str:
    if ood:
        return ("Foto ini berbeda dari foto-foto yang saya pelajari (latar, cahaya, sudut, atau varietas). "
                "Coba foto langsung buahnya di tempat terang, dekat, dan memenuhi bingkai.")
    hints = [
        "Putar buah dan foto dari sisi lain. Pastikan seluruh buah terlihat jelas.",
        "Coba sisi berlawanan dengan cahaya yang merata, dan dekatkan kamera ke buah.",
    ]
    return hints[min(n_photos - 1, len(hints) - 1)]
