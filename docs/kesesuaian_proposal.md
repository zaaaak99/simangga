# Kesesuaian Aplikasi dengan Proposal SIMANGGA

Status: ✅ sesuai · ⚠️ sesuai dengan penyesuaian (dijelaskan) · ⏳ butuh data/responden dari tim

## Persyaratan fungsional (Bab 2)

| ID | Persyaratan | Status | Implementasi |
|---|---|---|---|
| FR-01 | Akuisisi citra kamera/unggahan JPG/PNG | ✅ | Halaman *Pindai* (kamera langsung, kamera ponsel, unggah, seret-lepas); format lain ditolak |
| FR-02 | Validasi ukuran, blur, cahaya | ✅ | `services/vision/validator.py`. Ambang dikalibrasi dari dataset, ditambah deteksi objek buah |
| FR-03 | Pra-pemrosesan 224×224 + normalisasi | ✅ | Buah dipisahkan dari latar (U²-Net-p) → 224×224 → normalisasi MobileNetV2 |
| FR-04 | 5 probabilitas + versi model | ✅ | Setiap hasil memuat 5 probabilitas dan versi model |
| FR-05 | Penilaian keyakinan (p1 & margin) | ✅ | `services/agent/decision.py`: DITERIMA / PERLU_FOTO_ULANG / RAGU |
| FR-06 | Agregasi maks. 3 foto | ✅ | Rata-rata probabilitas, jumlah foto ditampilkan |
| FR-07 | Saran tindakan | ✅ | Tabel 6 proposal, `services/recommender/rules.py` |
| FR-08 | Riwayat & lot, filter tanggal/lot | ✅ | Halaman *Riwayat* (filter tanggal, lot, status, kelas) dan *Lot & laporan* |
| FR-09 | Laporan CSV/PDF per lot, tanggal & versi model | ✅ | Tombol PDF/CSV di setiap lot |
| FR-10 | Grad-CAM | ✅ | Tampilan *Area penentu*. Untuk kepala GAP+Dense, Grad-CAM sama dengan CAM. Ada juga tampilan *Yang dilihat model* |
| FR-11 | Koreksi, dipakai setelah ditinjau admin | ✅ | Kartu hasil (benar/koreksi + rating + catatan), *Panel admin → Tinjau koreksi* |
| FR-12 | Pilih versi model aktif + metrik | ✅ | *Panel admin → Model & latih ulang* (metrik, grafik, uji latar, aktivasi) |
| FR-13 | Audit log | ✅ | *Panel admin → Log audit* (pemindaian, foto ditolak/dihapus, koreksi, ganti model, login, error) |

## Use case (2.1)

| UC | Status | Catatan |
|---|---|---|
| UC-01 Pindai satu buah | ✅ | |
| UC-02 Pindai satu lot | ✅ | Pilih lot sebelum memindai, ringkasan per lot |
| UC-03 Ulang foto | ✅ | Agen meminta sisi lain; foto yang salah bisa **dihapus** lalu diganti |
| UC-04 Koreksi hasil | ✅ | |
| UC-05 Riwayat & laporan | ✅ | |
| UC-06 Kelola model (tinjau → latih ulang → evaluasi → aktifkan) | ✅ | Tombol *Latih ulang sekarang* membuat versi baru dari koreksi yang disetujui. Admin membandingkan lalu mengaktifkan. Latih ulang penuh lewat `ml/training/train.py` |

## Aturan bisnis (2.2)

| RB | Status | Implementasi |
|---|---|---|
| RB-01 hasil selalu dengan probabilitas | ✅ | |
| RB-02 tidak pasti bila p1/margin di bawah ambang | ✅ | Ditambah: foto di luar distribusi data latih juga tidak boleh menghasilkan hasil pasti |
| RB-03 foto ulang maks. 2 kali, lalu Ragu | ✅ | Maks. 3 foto total; Ragu menampilkan dua kelas teratas |
| RB-04 saran bukan jaminan | ✅ | Disclaimer di hasil, panduan, dan laporan PDF |
| RB-05 satu pemindaian satu buah | ✅ | Segmentasi; daun/tangkai diabaikan; bentuk badan buah + tekstur dalam objek. Foto banyak buah atau buah terbelah ditolak, 0 salah tolak di dataset |
| RB-06 koreksi ditinjau admin dulu | ✅ | Hanya koreksi "disetujui" yang dipakai latih ulang |
| RB-07 ganti model hanya admin, tercatat | ✅ | Versi hasil latih ulang tidak aktif otomatis |

## Persyaratan non-fungsional (Bab 3)

| ID | Status | Hasil |
|---|---|---|
| NFR-01 Macro-F1 ≥ 0,85 | ⚠️ | 0,694 (v1.3, jujur tanpa latar). v1.1 = 0,854 tetapi terbukti menghafal latar. Lihat `hasil_pengujian.md` |
| NFR-02 Toleransi 1 kelas ≥ 95% | ⚠️ | 87,3%. Hasil berstatus Diterima: ±90% tepat |
| NFR-03 Kalibrasi (ECE, diagram reliabilitas) | ✅ | ECE 0,164 → 0,031 |
| NFR-04 Inferensi < 1 detik, API P95 < 2 detik | ✅ | Model ±7 ms; API lengkap P95 420 ms |
| NFR-05 Model ≤ 25 MB | ✅ | ONNX 8,9 MB, TFLite ±2,6 MB |
| NFR-06 Ketersediaan | ✅ | `/api/v1/health`, Docker |
| NFR-07 Keandalan | ✅ | Error terkontrol, versi model cadangan bila model aktif gagal dimuat |
| NFR-08 Usability ≤ 3 langkah, SUS | ✅ / ⏳ | Kuesioner SUS ada di aplikasi; butuh responden |
| NFR-09 HTTPS, akses admin, hapus foto | ✅ | `python -m apps.api.serve_https`; peran admin; hapus foto & pemindaian |
| NFR-10 Modular, API terdokumentasi | ✅ | `/docs` (OpenAPI), struktur Lampiran B |
| NFR-11 Observability | ✅ | Panel admin: status, latensi P50/P95, foto ditolak, umpan balik |

## Keamanan & privasi (3.1)

Peran Pengguna/Admin ✅ · foto dapat dihapus pemilik ✅ · HTTPS ✅ · pemeriksaan tipe & ukuran unggahan ✅ ·
model hanya diganti admin dan disimpan dengan versi + metrik ✅ · audit ✅ · ganti kata sandi ✅

## Desain (Bab 4–5)

| Bagian | Status |
|---|---|
| 4.1 Arsitektur berlapis, Agent Controller | ✅ UI (web & Streamlit) → API → Agent Controller → Validator / Segmentasi / Model / Decision Engine |
| 4.2 Modul | ✅ Semua modul ada di `services/`, ditambah segmentasi dan latih ulang |
| 4.4 Deployment | ✅ CPU tanpa GPU, SQLite, folder lokal, HTTPS, Docker, CI (GitHub Actions) |
| 5.3 Desain data | ✅ Semua tabel (users, lots, scans, images, predictions, corrections, models, audit_logs), ditambah sessions, sus_responses, jobs |
| 5.4 Pipeline data | ✅ Cek berkas, ID sumber, split 70/15/15 tanpa kebocoran, 2 tahap, macro-F1 val, temperature scaling, ONNX + TFLite |
| 5.5 Rencana evaluasi | ✅ / ⏳ Semua metrik ada; uji foto baru menunggu foto lapangan |
| 5.6–5.8 Aturan, algoritma, pseudocode | ✅ |
| 5.9 Desain API | ✅ Semua endpoint, ditambah hapus foto, latih ulang, SUS, ganti sandi |
| Tabel 5 pembanding | ✅ HSV+SVM dan ResNet50V2 (ResNet-18 tidak tersedia di Keras) |

## Komponen & pengujian agen (Bab 6)

| Bagian | Status |
|---|---|
| 6.1 Komponen (sensor, validator, memori sesi, model, decision, rekomendasi, eksekutor, pembelajaran, auditor) | ✅ |
| 6.2 Observe → Check → Perceive → Decide → Act → Record → Learn (offline) | ✅ |
| 6.3 Situasi: yakin, buram/gelap, ragu, kelas bertetangga, batas tercapai, bukan mangga/banyak buah, bukan citra, model gagal, banyak koreksi | ✅ Semua ditangani |
| 6.4 Unit, model, toleransi, kalibrasi, decision, integration, kinerja, security, usability | ✅ / ⏳ Usability butuh responden |
| 6.6 Mitigasi risiko | ✅ Pembagian per sumber, uji latar, temperature scaling, disclaimer, cek unggahan, model cadangan |

## Perubahan dari proposal (untuk Daftar Perubahan versi 1.1)

1. Ditambahkan pemisahan buah dari latar (U²-Net-p). Alasannya, latar foto berbeda per kelas dan model dari foto utuh terbukti menghafal latar.
2. Konfigurasi pelatihan disesuaikan (Tabel 5): laju belajar tahap 2 3e-5, 100 lapisan dibuka, latar acak saat latih.
3. Ambang TAU/DELTA dipilih dari validasi dengan aturan akurasi diterima ≥ 90% (TAU 0,75; DELTA 0,15).
4. Ditambahkan deteksi di luar distribusi (Mahalanobis) untuk penanganan foto yang berbeda dari data latih.
5. Pembanding ResNet-18 diganti ResNet50V2.
6. Frontend tersedia dalam dua bentuk: Streamlit (sesuai Lampiran A) dan web HTML/JS.
