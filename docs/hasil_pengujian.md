# Hasil Pelatihan dan Pengujian SIMANGGA

Model aktif: **v1.4** (lihat bagian "Pembaruan" di akhir dokumen). Angka di bawah ini untuk v1.3. MobileNetV2 transfer learning ImageNet; buah dipisahkan dari latar dengan U²-Net-p, input 224×224. Data dibagi 70/15/15 per citra sumber (315 citra sumber per kelas). Dua varian augmentasi Roboflow dari satu sumber selalu berada di bagian yang sama, sehingga tidak ada kebocoran data.

## Temuan utama: model lama menghafal latar foto

Di dataset, latar foto berbeda per kelas: kelas Sangat Mentah kebanyakan difoto di keramik putih, kelas lain di papan kayu atau granit. Model yang dilatih dari foto utuh (v1.0, v1.1) ikut memakai latar sebagai petunjuk. Untuk membuktikannya, buah yang sama dari data uji dipisahkan dari latarnya lalu ditempel di latar lain:

| Model | Praproses | Macro-F1 uji (latar asli) | Akurasi latar abu | putih | hitam | warna acak |
|---|---|---|---|---|---|---|
| v1.0 | foto utuh | 0.676 | 33.1% | 33.1% | 35.0% | 34.0% |
| v1.1 | foto utuh | 0.854 | 33.3% | 29.6% | 33.1% | 30.2% |
| v1.2 | buah saja + latar acak | 0.640 | 65.0% | 65.2% | 63.3% | 64.6% |
| v1.3 | buah saja + latar acak | 0.694 | 69.4% | 68.5% | 67.1% | 70.6% |

v1.1 tampak terbaik di atas kertas (macro-F1 0,854), tetapi begitu latarnya diganti, akurasinya jatuh ke sekitar 30%. Model menebak "Sangat Mentah" untuk latar putih dengan keyakinan tinggi. Inilah penyebab foto dari internet salah dikenali. Pembanding klasik HSV+SVM juga turun dari macro-F1 0,740 (foto utuh) ke 0,602 (buah saja). Artinya, sebagian besar "akurasi" sebelumnya memang berasal dari latar.

Model v1.2 dan v1.3 hanya melihat kulit buah, sehingga akurasinya stabil di semua latar. Angka di atas kertas memang lebih rendah, tetapi angka inilah yang mencerminkan kemampuan sebenarnya pada foto baru. Aplikasi otomatis memilih model yang lolos uji ketahanan latar.

## Konfigurasi pelatihan

| | v1.0 | v1.1 | v1.2 | v1.3 (aktif) |
|---|---|---|---|---|
| Input | foto utuh | foto utuh | buah saja, latar acak | buah saja, latar acak |
| Augmentasi | flip H, kecerahan/kontras ±15%, zoom | flip H+V, ±5%, zoom | flip H+V, ±5%, zoom, latar acak | sama dengan v1.2 |
| Tahap 1 (backbone beku) | Adam 1e-3, maks 10 epoch | Adam 1e-3, maks 6 | Adam 1e-3, maks 6 | Adam 1e-3, maks 8 |
| Tahap 2 (fine-tuning) | 40 lapisan, 1e-5 | 70 lapisan, 1e-4 | 70 lapisan, 1e-4 | 100 lapisan, 3e-5, maks 35 |
| Early stopping | macro-F1 val, patience 5 | patience 6 | patience 6 | patience 8 |
| Epoch total | 17 | 31 | 31 | 43 |

## Indikator keberhasilan (Proposal 6.7), model v1.3

| Indikator | Target | Hasil | Status |
|---|---|---|---|
| Macro-F1 data uji | ≥ 0,85 | 0.694 | Belum tercapai (lihat catatan) |
| Akurasi toleransi satu kelas | ≥ 95% | 87.3% | Belum tercapai |
| Akurasi data Diterima > akurasi keseluruhan | lebih tinggi | 89.2% vs 69.4% | Tercapai |
| ECE turun setelah kalibrasi | turun | 0.164 → 0.031 (T = 2.18) | Tercapai |
| Waktu inferensi CPU | < 1 detik | P50 6.8 ms (model); API lengkap P95 ±420 ms | Tercapai |
| Ukuran model | ≤ 25 MB | ONNX 8.93 MB, TFLite ±2,6 MB, segmentasi 4,6 MB | Tercapai |
| Pemindaian ≤ 3 langkah | 3 langkah | buka Pindai → unggah/potret → hasil | Tercapai (uji SUS menunggu responden) |
| Tidak ada bypass kritis | 0 | 8 security test lulus | Tercapai |

**Catatan target akurasi.** Target 0,85 pada proposal dibuat sebelum diketahui bahwa latar ikut menentukan kelas. Bila diukur jujur (hanya kulit buah), batas dataset ini sekitar 0,69. Kelas Mengkal dan Matang paling sering tertukar, sesuai Tabel 2 proposal (rata-rata hue antarkelas hanya 58°–67°). Agen menanganinya lewat mekanisme ragu: hasil yang diterima akurat (±90%), sedangkan yang meragukan diminta foto lagi atau ditandai Ragu.

## Ambang keputusan

TAU = 0.75, DELTA = 0.15. Aturannya: dari data validasi yang sudah dikalibrasi, dipilih persentase diterima terbesar dengan akurasi data diterima ≥ 90%. Pada data uji dengan satu foto, 42.3% foto langsung diterima dengan akurasi 89.2%.

## Uji per kelas melalui jalur aplikasi (v1.3)

Jalurnya validator → segmentasi & RB-05 → model → deteksi di luar distribusi → decision engine. Bila agen minta foto ulang, foto tambahan diambil dari citra uji lain di kelas yang sama.

| Kelas | n | Akurasi 1 foto | Akhirnya diterima | Akurasi diterima | Ragu | Rata-rata foto |
|---|---|---|---|---|---|---|
| Sangat Mentah | 96 | 63.5% | 45.8% | 86.4% | 52 | 2.14 |
| Mentah | 96 | 75.0% | 62.5% | 96.7% | 36 | 1.89 |
| Mengkal | 96 | 68.8% | 29.2% | 89.3% | 68 | 2.47 |
| Matang | 96 | 52.1% | 32.3% | 67.7% | 65 | 2.36 |
| Sangat Matang | 96 | 89.6% | 76.0% | 97.3% | 23 | 1.69 |

Akurasi hasil DITERIMA keseluruhan: **90.3%**.

## Pembanding arsitektur

Backbone dibekukan, fitur diambil dari citra buah yang sama, kepala regresi logistik. Keras tidak menyediakan ResNet-18, jadi dipakai ResNet50V2.

| Model | Akurasi uji | Macro-F1 | Parameter | ms/citra CPU |
|---|---|---|---|---|
| MobileNetV2 beku + regresi logistik | 51.5% | 0.517 | 2.3 juta | 18.6 |
| ResNet50V2 beku + regresi logistik | 55.8% | 0.563 | 23.6 juta | 64.1 |
| MobileNetV2 fine-tuning (v1.3, dipakai aplikasi) | 69.4% | 0.694 | 2.3 juta | 6.8 |
| Histogram HSV + SVM (pembanding klasik) | 60.4% | 0.602 | – | – |

## Pengujian lain (Proposal 6.4)

| Jenis uji | Hasil |
|---|---|
| Unit test (validator, praproses, decision engine, rule, segmentasi, SUS, HTTPS) | 22 lulus |
| Integration + security test (API, database, model, akses silang pengguna, path traversal, unggahan besar, hak admin, latih ulang) | 13 lulus |
| Coverage modul inti | validator 93%, model 90%, segmentasi 96%, decision engine 97%, rule 100%, controller 90% (total 81%) |
| Uji kinerja 100 citra berurutan lewat API | P50 332 ms, P95 420 ms (target < 2 detik) |
| RB-05 di dataset (salah tolak foto 1 buah) | 0 dari 3.150 |
| RB-05 mangga dengan daun menempel | diterima sebagai satu buah (daun diabaikan) |
| RB-05 pada foto web berisi banyak buah / buah terbelah | 3 dari 3 ditolak |
| Deteksi di luar distribusi, salah tandai di data uji | 0.6% |
| Usability (SUS) | Kuesioner tersedia di aplikasi; menunggu responden |
| Uji foto baru di lapangan | Skrip `tests/evaluation/evaluate_field.py`; menunggu foto lapangan |

Grafik pendukung ada di `ml/models/v1.3/`: `kurva_pelatihan.png`, `matriks_kebingungan.png`, `diagram_reliabilitas.png`, `kurva_ambang.png`.

## Keterbatasan

- Semua mangga di dataset bervarietas kulit hijau (tipe harum manis/gadung), yang tetap hijau-kekuningan saat matang. Varietas berkulit kuning/merah belum dikenal model. Perbaikannya lewat pengumpulan data dan fitur koreksi + latih ulang.
- Pengujian masih memakai data dari dataset yang sama. Uji lapangan dengan foto sendiri tetap diperlukan.
- Model tidak memiliki kelas "bukan mangga". Penanganannya lewat RB-05, ambang keyakinan, dan detektor di luar distribusi.

## Pembaruan: model aktif v1.4 (ensemble + TTA + ambang per kelas)

v1.4 menggabungkan v1.2 dan v1.3, masing-masing pada 4 tampilan foto (asli, flip horizontal, flip vertikal, rotasi 180°), lalu dikalibrasi ulang.
Ambangnya TAU 0,70 dan DELTA 0,15, sesuai nilai awal proposal. Khusus bila kelas teratas Mengkal, TAU dinaikkan ke 0,85 karena jawaban "Mengkal" paling sering salah (buah Matang terbaca Mengkal).

| Metrik (data uji) | v1.3 | v1.4 |
|---|---|---|
| Akurasi 1 foto | 69,4% | 75,4% |
| Macro-F1 | 0,694 | 0,752 |
| Toleransi 1 kelas | 87,3% | 90,6% |
| Akurasi latar putih / hitam / acak | 68,5 / 67,1 / 70,6% | 73,3 / 72,7 / 74,0% |
| Akurasi hasil DITERIMA (jalur aplikasi, maks. 3 foto) | 90,3% | 94,4% |
| Akurasi DITERIMA kelas Matang | 67,7% | 82,9% |
| Latensi inferensi CPU | ±16 ms | ±80 ms |

Catatan: foto dari bagian latih dataset dikenali hampir selalu benar (±98%). Untuk buah yang belum pernah dilihat, akurasi satu foto ±75%. Kelas Matang dan Mengkal paling sering tertukar karena warna kulitnya sangat mirip (Tabel 2 proposal); agen menanganinya dengan meminta foto lain atau menandai Ragu.
