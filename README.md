# SIMANGGA – Sistem Cerdas Pendeteksi Kematangan Buah Mangga

Prototipe agen cerdas sesuai proposal Kelompok 4 (Informatika, Universitas Bhayangkara Jakarta Raya).
Agen menerima foto satu buah mangga, memeriksa kelayakan foto, mengklasifikasikan lima tingkat
kematangan dengan CNN MobileNetV2 (transfer learning), menilai keyakinan, meminta foto sisi lain
bila ragu (maks. 3 foto), memberi saran tindakan, dan menerima umpan balik/koreksi pengguna.

## Online: GitHub Pages + Supabase + APK Android

Versi online berjalan tanpa server. Model AI dijalankan langsung di HP, tampilan disajikan GitHub Pages, dan
data disimpan di Supabase. Panduan lengkap ada di **[DEPLOY.md](DEPLOY.md)**.

- Aplikasi: `https://<akun>.github.io/<repo>/` (panel admin: `admin.html`)
- APK: `https://github.com/<akun>/<repo>/releases/latest/download/SIMANGGA.apk`

## Menjalankan aplikasi

Butuh Python 3.10 atau lebih baru. Model hasil pelatihan sudah ada di `ml/models/v1.0/`.

```bash
# Linux / macOS
./run.sh
# Windows
run.bat
```

Lalu buka http://localhost:8000. Akun admin bawaan: **admin / admin123**. Ganti kata sandinya lewat
environment variable `SIMANGGA_ADMIN_PASS` sebelum database pertama dibuat. Pengguna biasa bisa
mendaftar sendiri dari halaman masuk.

Cara manual: `pip install -r requirements.txt` lalu `uvicorn apps.api.main:app --host 0.0.0.0 --port 8000`.

**Kamera di ponsel:** browser hanya mengizinkan kamera langsung (live preview) di `localhost` atau
HTTPS. Jika membuka dari ponsel lewat IP laptop (misalnya `http://192.168.1.5:8000`), tombol
*Buka kamera* otomatis memakai kamera bawaan ponsel lewat pemilih berkas, jadi tetap bisa memotret.
Untuk live preview di ponsel, jalankan di belakang HTTPS (misalnya ngrok atau Cloudflare Tunnel).

Docker: `docker compose -f infra/docker/docker-compose.yml up --build` (lalu buka http://localhost:8000).

## Versi Streamlit (Lampiran A)

Antarmuka Streamlit ada di `apps/streamlit/app.py`. Fiturnya sama dengan antarmuka web, dan UI ini memanggil API FastAPI
(UI → API → Agent Controller), jadi API harus berjalan lebih dulu.

```bat
:: Windows, cara singkat: double-click run_streamlit.bat
:: Cara manual (dua jendela CMD, keduanya di folder simangga dengan .venv aktif):
pip install -r requirements-streamlit.txt
uvicorn apps.api.main:app --port 8000          :: jendela 1
streamlit run apps\streamlit\app.py             :: jendela 2 -> http://localhost:8501
```

Catatan: login Streamlit tersimpan per tab browser, jadi me-refresh halaman membuat Anda keluar.

## HTTPS & kamera di ponsel (NFR-09)

```bat
python -m apps.api.serve_https      :: atau double-click run_https.bat
```

Perintah ini membuat sertifikat self-signed untuk localhost dan IP laptop, lalu menampilkan alamat
`https://<ip>:8443`. Buka alamat itu di ponsel (WiFi yang sama). Di peringatan sertifikat pilih
*Advanced → Proceed*. Dengan HTTPS, kamera langsung (live preview) bisa dipakai di ponsel.

## Alur agen (Proposal 5.6–5.8)

1. **Observe/Check** – validator menolak berkas bukan JPG/PNG, resolusi < 120 px, foto buram
   (varians Laplacian < 20), terlalu gelap (< 45) atau terlalu terang (> 220). Lalu buah dipisahkan
   dari latar dengan U²-Net-p (`ml/segmentation/u2netp.onnx`, 4,6 MB):
   - Tidak ada objek jelas → ditolak.
   - **RB-05:** lebih dari satu buah atau buah tidak utuh (terbelah) → ditolak. Daun dan tangkai
     diabaikan dulu (opening morfologi), lalu dinilai bentuk badan buah (kecocokan elips dan soliditas)
     serta kerapatan garis tepi di dalam objek (tumpukan buah punya banyak batas antarbuah). Di
     dataset, aturan ini salah menolak 0 dari 3.150 foto.

   Foto yang ditolak **tidak dihitung** sebagai percobaan.
2. **Perceive** – buah (tanpa latar dan tangan) ditempel di latar abu-abu, diubah ke 224×224,
   diinferensi dengan ONNX, lalu dikalibrasi dengan temperature scaling. Fitur GAP juga dinilai oleh
   **detektor di luar distribusi** (jarak Mahalanobis). Foto yang sangat berbeda dari data latih
   tidak boleh menghasilkan hasil pasti.
3. **Decide** – `p1 ≥ TAU` dan `p1 − p2 ≥ DELTA` → **DITERIMA**; jika belum dan jumlah foto < 3 →
   **PERLU_FOTO_ULANG**; jika sudah 3 foto → **RAGU** (menampilkan dua kelas teratas).
   Probabilitas beberapa foto digabung dengan rata-rata. TAU/DELTA diambil dari `metrics.json`
   (dipilih di data validasi setelah kalibrasi).
4. **Act** – hasil, probabilitas 5 kelas, saran (Tabel 6), dan peta area penentu (CAM, FR-10).
5. **Record** – riwayat, lot, dan log audit. Foto yang salah bisa **dihapus** dari pemindaian
   (ikon tempat sampah); agen lalu menilai ulang dari foto yang tersisa atau meminta foto baru.
6. **Learn (offline)** – pengguna mengonfirmasi atau mengoreksi hasil, lalu admin meninjau koreksi
   (RB-06). Di *Panel admin → Model & latih ulang*, tombol **Latih ulang sekarang** melatih ulang
   kepala klasifikasi dari data latih ditambah koreksi yang disetujui (tanpa TensorFlow, sekitar
   1 menit). Hasilnya versi baru, misalnya `v1.2-r1`, yang baru aktif setelah admin mengaktifkannya
   (RB-07). Koreksi juga bisa diunduh sebagai ZIP per kelas untuk pelatihan ulang penuh.

## Kenapa ada v1.0, v1.1, v1.2 (penting untuk laporan)

Latar foto di dataset berbeda per kelas: kelas sangat mentah kebanyakan di keramik putih, kelas lain
di papan kayu atau granit. v1.0/v1.1 dilatih dari foto utuh, sehingga ikut menghafal latar. Ketika
buah yang sama ditempel di latar putih, akurasi v1.1 turun dari ~87% ke ~37% dan hampir semuanya
ditebak "Sangat Mentah" dengan yakin. Foto dari internet salah karena hal ini.

v1.2 ke atas dilatih hanya dari kulit buah (latar dihapus, latar acak saat training). Akurasinya
lebih rendah di atas kertas, tetapi **stabil di semua latar** dan keyakinannya jujur. Aplikasi
otomatis memilih model yang lolos uji ketahanan latar. Detail angka ada di `docs/hasil_pengujian.md`.

## Fitur vs persyaratan fungsional

| ID | Fitur | Lokasi |
|---|---|---|
| FR-01/02 | Unggah/kamera, validasi citra | `services/vision/validator.py`, halaman *Pindai* |
| FR-03/04 | Praproses & klasifikasi 5 kelas | `services/vision/model.py` |
| FR-05/06 | Decision engine & agregasi ≤ 3 foto | `services/agent/decision.py`, `controller.py` |
| FR-07 | Saran tindakan | `services/recommender/rules.py` |
| FR-08/09 | Riwayat, lot, laporan CSV/PDF | halaman *Riwayat* dan *Lot & laporan* |
| FR-10 | Peta area penentu (CAM) | sakelar *Tampilkan area penentu* pada hasil |
| FR-11 | Koreksi/umpan balik + tinjauan admin | kartu hasil, *Panel admin → Tinjau koreksi* |
| FR-12 | Registry & aktivasi versi model | *Panel admin → Model* |
| FR-13 | Log audit | *Panel admin → Log audit* |

API mengikuti Proposal 5.9 (`/api/v1/scan`, `/scan/{id}/photo`, `/scan/{id}/correction`,
`/history`, `/lots/{id}/report`, `/models`, `/models/{versi}/activate`, `/health`, `/audit`).
Dokumentasi interaktif: http://localhost:8000/docs.

## Pelatihan ulang penuh

```bash
pip install -r requirements-train.txt
# letakkan dataset di data/raw/1_SangatMentah ... data/raw/5_SangatMatang
python ml/training/prepare_split.py            # split 70/15/15 per citra sumber (tanpa kebocoran)
python ml/training/prepare_isolated.py         # pisahkan buah dari latar (sekali, ~15 menit di CPU)
python ml/training/train.py --isolated --version v1.4   # latih, kalibrasi, OOD, uji latar, ONNX + TFLite
python ml/training/compare_backbones.py --version v1.4  # pembanding ResNet50V2
python tests/evaluation/evaluate_per_class.py --version v1.4
```

Hasilnya ada di `ml/models/v1.4/` (`model.onnx`, `model.tflite`, `metrics.json`, `ood.npz`,
`embeddings.npz`, dan grafik). Setelah itu buka
*Panel admin → Model → Pindai ulang folder model → Aktifkan*. Pelatihan di CPU memakan waktu
sekitar 30–40 menit; di Google Colab dengan GPU jauh lebih cepat.

## Pengujian (Proposal 6.4)

```bash
pip install pytest pytest-cov httpx
python -m pytest --cov=services --cov=apps/api        # unit + integration + security test, dengan coverage
python tests/evaluation/evaluate_per_class.py         # uji model per kelas lewat jalur agen
python tests/evaluation/evaluate_field.py             # uji foto baru di data/field_test/
python tests/evaluation/performance.py                # uji kinerja 100 citra (NFR-04)
```

Untuk uji foto baru, taruh foto kalian di `data/field_test/1_SangatMentah/` …
`5_SangatMatang/`. Foto yang seharusnya ditolak (banyak buah, buah terbelah) taruh di
`data/field_test/harus_ditolak/`. Kuesioner SUS untuk usability test ada di menu
*Akun & kuesioner*, dan rekapnya di *Panel admin → Kuesioner SUS*.

## Struktur direktori (Lampiran B)

```
apps/api/        FastAPI (routing, autentikasi, unggahan)
apps/web/        antarmuka web (HTML/CSS/JS tanpa build step, font tersimpan lokal)
services/agent/  agent controller & decision engine
services/vision/ validator, praproses, model ONNX, CAM
services/recommender/  rule saran tindakan
services/report/ laporan CSV/PDF
services/storage/ database (SQLite lokal atau Supabase/PostgreSQL) & penyimpanan foto
ml/training/     split, segmentasi, pelatihan, evaluasi, ekspor, pembanding
ml/segmentation/ model U²-Net-p untuk memisahkan buah dari latar
services/learning/ latih ulang cepat dari koreksi (UC-06)
ml/models/       versi model + metrik + grafik
tests/           unit, integration, evaluation
infra/           docker compose
web/             versi web tanpa server (engine AI JavaScript + backend Supabase, build GitHub Pages)
android/         aplikasi Android (WebView) yang dibangun GitHub Actions
supabase/        setup.sql untuk Supabase
Dockerfile       image server (Hugging Face Spaces / Docker)
storage/         database & foto unggahan (dibuat otomatis)
```
