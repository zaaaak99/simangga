# Panduan online: GitHub + Supabase + APK Android

Hasil akhirnya:

- **Server** SIMANGGA berjalan gratis di Hugging Face Spaces, otomatis diperbarui setiap kali kode di-push ke GitHub.
- **Database** (akun, riwayat, lot, koreksi, log) dan **foto** tersimpan di Supabase, jadi tidak hilang saat server restart.
- **APK Android** dibangun otomatis oleh GitHub dan bisa diunduh dari satu link tetap:

  `https://github.com/<akun-github>/<nama-repo>/releases/latest/download/SIMANGGA.apk`

```
Ponsel (APK)  ──HTTPS──▶  Hugging Face Space (FastAPI + model ONNX)  ──HTTPS──▶  Supabase (Postgres + Storage)
                                 ▲  deploy otomatis
GitHub repo  ──GitHub Actions────┘  + build APK → Releases
```

Kenapa bukan GitHub Pages saja? GitHub Pages hanya bisa menyajikan halaman statis, sedangkan SIMANGGA butuh
server Python untuk menjalankan model. Jadi GitHub dipakai untuk kode, build APK, dan link unduhan, sedangkan
servernya di Hugging Face (gratis, RAM 16 GB, cukup untuk model CLIP dan U²-Net).

Waktu yang dibutuhkan: sekitar 30 menit. Semua langkah lewat browser.

---

## 1. Supabase (database + foto)

1. Daftar/masuk di <https://supabase.com> → **New project**. Pilih region **Southeast Asia (Singapore)**,
   buat kata sandi database (simpan baik-baik), lalu tunggu proyek selesai dibuat.
2. Buka menu **SQL Editor** → **New query**. Salin seluruh isi berkas [`supabase/setup.sql`](supabase/setup.sql),
   tempel, lalu klik **Run**. Harus muncul "Success. No rows returned".
3. Buka **Project Settings → API** (atau **Data API**/**API Keys**) dan catat dua nilai:
   - **Project URL**, misalnya `https://abcdxyz.supabase.co` → nanti jadi `SUPABASE_URL`
   - kunci **service_role** (klik *Reveal*) → nanti jadi `SUPABASE_SERVICE_KEY`

   ⚠️ Kunci service_role adalah kunci rahasia. Jangan ditulis di kode, README, atau dikirim ke grup chat.
   Simpan hanya di *Secrets* GitHub (langkah 3).

Tabel-tabel dibuat otomatis oleh aplikasi saat server pertama kali berjalan (di schema `simangga`,
tidak terbuka ke API publik Supabase). Bucket foto `simangga-uploads` juga dibuat otomatis dan bersifat privat.

## 2. Unggah kode ke GitHub

1. Buat repo baru di <https://github.com/new>, misalnya `simangga`. Boleh *Public* atau *Private*
   (untuk link unduh APK yang bisa dibuka semua orang, pilih **Public**).
2. Dari folder `simangga` di laptop (Git sudah terpasang):

   ```bash
   git init
   git add .
   git commit -m "SIMANGGA: Supabase + APK"
   git branch -M main
   git remote add origin https://github.com/<akun-github>/simangga.git
   git push -u origin main
   ```

   Folder `.venv`, `storage/`, dan `data/raw/` tidak ikut diunggah (sudah diatur di `.gitignore`).
   Berkas `ml/recognizer/clip_vision.onnx` berukuran 89 MB; GitHub akan menampilkan peringatan
   "large file" tetapi tetap menerimanya (batasnya 100 MB per berkas).

Push pertama ini akan menjalankan tiga workflow di tab **Actions**. *deploy-server* dan *build-apk* akan
berhenti dengan peringatan karena pengaturannya belum diisi. Itu normal; lanjutkan ke langkah 3.

## 3. Hugging Face (server) dan pengaturan GitHub

1. Daftar/masuk di <https://huggingface.co>. Buka **Settings → Access Tokens → Create new token**,
   pilih tipe **Write**, lalu salin tokennya.
2. Di repo GitHub: **Settings → Secrets and variables → Actions**.

   Tab **Secrets** → *New repository secret*, isi satu per satu:

   | Nama | Isi |
   |---|---|
   | `HF_TOKEN` | token Hugging Face (Write) |
   | `SUPABASE_URL` | Project URL Supabase |
   | `SUPABASE_SERVICE_KEY` | kunci service_role Supabase |
   | `SIMANGGA_ADMIN_PASS` | kata sandi akun `admin` (ganti dari `admin123`!) |
   | `SIMANGGA_KODE_ADMIN` | kode rahasia untuk mendaftar admin baru |

   Tab **Variables** → *New repository variable*:

   | Nama | Isi |
   |---|---|
   | `HF_SPACE` | `<akun-hf>/simangga`, misalnya `budi123/simangga` |
   | `SIMANGGA_URL` | `https://<akun-hf>-simangga.hf.space`, misalnya `https://budi123-simangga.hf.space` |

   Alamat `SIMANGGA_URL` memakai huruf kecil, dan titik atau garis bawah di nama akun diganti tanda minus.

3. Tab **Actions** → **deploy-server** → **Run workflow**. Setelah hijau, server dibangun di Hugging Face
   (5–10 menit pertama kali). Cek di `https://<akun-hf>-simangga.hf.space/api/v1/health`; hasil yang benar:

   ```json
   {"status":"ok","model_aktif":"v1.4","database":"supabase","penyimpanan_foto":"supabase", ...}
   ```

   Kalau `database` masih `sqlite`, berarti secret Supabase belum terisi. Kalau error *simangga_sql belum ada*,
   ulangi langkah 1.2.

## 4. APK Android

1. Tab **Actions** → **build-apk** → **Run workflow** (sekitar 5 menit).
2. Setelah hijau, APK ada di halaman **Releases** repo, dan link tetapnya:

   `https://github.com/<akun-github>/simangga/releases/latest/download/SIMANGGA.apk`

   Bagikan link ini. Di ponsel: buka link → unduh → buka berkasnya → izinkan *Pasang aplikasi dari sumber ini*.
   Android 7.0 ke atas.

APK ini membuka server SIMANGGA di dalam aplikasi (WebView): kamera langsung, ambil foto/galeri, dan unduhan
laporan PDF/CSV sudah ditangani. Karena isinya dari server, perubahan tampilan atau model cukup di-push ke GitHub
(server ikut diperbarui), tanpa perlu memasang APK baru. APK hanya dibangun ulang otomatis bila folder `android/`
berubah, atau bila Anda menjalankan *build-apk* secara manual.

### Kunci APK (opsional, disarankan)

Tanpa kunci sendiri, setiap build ditandatangani kunci acak, sehingga untuk memasang versi APK yang lebih baru
pengguna harus meng-uninstall versi lama dulu. Agar bisa langsung diperbarui, buat kunci sekali saja
(`keytool` ada di JDK/Android Studio):

```bash
keytool -genkeypair -v -keystore simangga.jks -alias simangga -keyalg RSA -keysize 2048 -validity 10000
# Linux/macOS:
base64 -w0 simangga.jks > simangga.jks.txt
# Windows (PowerShell):
[Convert]::ToBase64String([IO.File]::ReadAllBytes("simangga.jks")) > simangga.jks.txt
```

Lalu tambahkan secrets `ANDROID_KEYSTORE_BASE64` (isi `simangga.jks.txt`), `ANDROID_KEYSTORE_PASSWORD`, dan
`ANDROID_KEY_ALIAS` (`simangga`). Simpan `simangga.jks` di tempat aman dan **jangan** di-commit ke repo.

---

## Menjalankan di laptop dengan database Supabase yang sama

Tanpa pengaturan apa pun, `run.bat` / `run.sh` tetap memakai SQLite lokal seperti sebelumnya. Untuk memakai
Supabase dari laptop, isi environment variable sebelum menjalankan:

```bat
set SUPABASE_URL=https://abcdxyz.supabase.co
set SUPABASE_SERVICE_KEY=eyJ...
run.bat
```

Alternatif: koneksi Postgres langsung lewat `DATABASE_URL` (Supabase → **Connect** → *Session pooler*), misalnya
`postgresql://postgres.abcdxyz:PASSWORD@aws-0-ap-southeast-1.pooler.supabase.com:5432/postgres`.
Mode ini lebih cepat, tetapi tidak bisa dipakai di Hugging Face Spaces karena port database diblokir di sana.
Kedua mode menulis ke tabel yang sama (schema `simangga`).

## Batasan versi gratis

- Space Hugging Face gratis "tidur" setelah sekitar 48 jam tanpa pengunjung. Saat dibuka lagi, tunggu 1–2 menit
  sampai bangun (APK menampilkan halaman tunggu dari Hugging Face).
- Proyek Supabase gratis dijeda setelah 7 hari tanpa aktivitas. Buka dashboard Supabase lalu klik *Restore*.
- Model hasil **Latih ulang sekarang** disimpan di disk server, yang terhapus saat Space restart atau di-deploy
  ulang. Data koreksinya aman di Supabase, jadi latih ulang bisa diulang kapan saja. Untuk menyimpan versi model
  baru secara permanen, unduh foldernya, taruh di `ml/models/`, lalu push ke GitHub.

## Ringkasan pengaturan

| Variabel | Tempat | Fungsi |
|---|---|---|
| `SUPABASE_URL`, `SUPABASE_SERVICE_KEY` | Secret GitHub → Space | database + foto di Supabase lewat HTTPS |
| `DATABASE_URL` | hanya di laptop/hosting lain | koneksi Postgres langsung (opsional) |
| `SIMANGGA_ADMIN_PASS`, `SIMANGGA_KODE_ADMIN` | Secret GitHub → Space | keamanan akun admin |
| `HF_TOKEN` (secret), `HF_SPACE` (variable) | GitHub | deploy server |
| `SIMANGGA_URL` (variable) | GitHub | alamat yang dibuka APK |
| `ANDROID_KEYSTORE_*` (secret, opsional) | GitHub | kunci tanda tangan APK |
