"""Rule Rekomendasi (FR-07, Proposal Tabel 6, RB-04)."""

RECOMMENDATIONS = {
    0: {"judul": "Belum siap dipetik/dikonsumsi",
        "saran": "Buah masih sangat muda. Belum disarankan dipetik atau dikonsumsi sebagai buah matang. "
                 "Dapat dipakai untuk olahan yang memakai mangga muda.",
        "aksi": "Olahan mangga muda", "ikon": "sprout"},
    1: {"judul": "Tunggu / simpan dulu",
        "saran": "Belum matang. Tunggu atau simpan terlebih dahulu pada suhu ruang.",
        "aksi": "Simpan suhu ruang", "ikon": "clock"},
    2: {"judul": "Cocok untuk dikirim",
        "saran": "Mendekati matang. Cocok untuk dikirim atau disimpan sebentar sebelum dijual.",
        "aksi": "Kirim / simpan sebentar", "ikon": "truck"},
    3: {"judul": "Siap dikonsumsi / dijual",
        "saran": "Siap dikonsumsi atau dijual.",
        "aksi": "Jual / konsumsi", "ikon": "check"},
    4: {"judul": "Segera konsumsi / olah",
        "saran": "Sebaiknya segera dikonsumsi atau diolah, tidak cocok disimpan lama.",
        "aksi": "Prioritaskan segera", "ikon": "alert"},
}

DISCLAIMER = ("Saran hanya berdasarkan penampilan kulit buah. SIMANGGA tidak menjamin rasa, "
              "kualitas, maupun keamanan konsumsi.")

UNCERTAIN = {"judul": "Perlu penilaian manual",
             "saran": "Agen belum cukup yakin setelah beberapa foto. Nilai kematangan secara manual "
                      "(warna, aroma, dan kekenyalan buah), lalu kirim koreksi agar agen belajar.",
             "aksi": "Cek manual", "ikon": "help"}


def recommend(cls: int | None) -> dict:
    return RECOMMENDATIONS[cls] if cls is not None else UNCERTAIN
