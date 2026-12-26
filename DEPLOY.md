# SIMANGGA online: GitHub Pages + Supabase + APK Android (gratis, tanpa server)

```
HP / browser ──────────────▶ GitHub Pages   (tampilan + model AI ONNX, dijalankan di HP)
     │
     └──── HTTPS ──────────▶ Supabase       (akun, riwayat, lot, koreksi, foto, log)

GitHub Actions: bangun situs → Pages, pasang SQL → Supabase, bangun APK → Releases
```

Model AI (U²-Net, CLIP, ensemble MobileNetV2) berjalan **di perangkat pengguna** memakai ONNX Runtime Web dan
OpenCV.js, jadi tidak perlu server Python. Hasilnya sama dengan versi server: pada 154 foto uji, kelas teratas
sama 154/154 dan status keputusan sama 152/154 (dua sisanya tepat di ambang keyakinan).

| Alamat | Isi |
|---|---|
| `https://<akun>.github.io/<repo>/` | aplikasi pengguna |
| `https://<akun>.github.io/<repo>/admin.html` | panel admin |
| `https://github.com/<akun>/<repo>/releases/latest/download/SIMANGGA.apk` | APK Android |

Akun admin awal: **admin / admin123**. Segera ganti kata sandinya lewat menu Akun.

## Langkah penyiapan (sekali saja)

1. **Supabase**: buat proyek, lalu jalankan [`supabase/setup.sql`](supabase/setup.sql) di *SQL Editor*.
2. **GitHub → Settings → Secrets and variables → Actions → Secrets**:
   - `SUPABASE_URL`: Project URL, misalnya `https://xxxx.supabase.co`
   - `SUPABASE_SERVICE_KEY`: secret key (`sb_secret_...`) atau service_role. Jangan pernah ditaruh di kode.
3. Isi alamat Supabase dan **publishable key** (`sb_publishable_...`) di [`web/src/config.js`](web/src/config.js).
   Kunci publishable memang boleh publik: kunci itu hanya bisa memanggil fungsi `sm_*` yang memeriksa token login.
4. **GitHub → Settings → Pages → Source: GitHub Actions**.
5. Push ke `main`. Workflow yang berjalan:
   - `setup-supabase`: memasang tabel dan fungsi dari [`supabase/web_api.sql`](supabase/web_api.sql)
   - `pages`: membangun dan menerbitkan situs
   - `build-apk`: membangun APK yang membuka alamat GitHub Pages, lalu menerbitkannya di Releases

Ketiganya juga bisa dijalankan manual dari tab **Actions → Run workflow**.

## Catatan

- **Unduhan pertama** sekitar 45 MB, lalu hasil sudah bisa keluar. Model pengenal "mangga atau bukan" (89 MB)
  menyusul di latar belakang; sebelum itu siap, foto hanya dicek dari warna dan bentuk buah.
- **Kecepatan analisis** sekitar 3–6 detik per foto di HP kelas menengah, dan lebih lama di HP lama.
- **Latih ulang** dari panel admin tidak tersedia tanpa server. Unduh *koreksi disetujui (ZIP)*, latih ulang di
  laptop (`ml/training/train.py`), taruh folder versi baru di `ml/models/`, lalu push: situs dan model ikut
  diperbarui otomatis.
- **Foto** disimpan di database Supabase dalam ukuran kecil (maks. 800 px). Paket gratis Supabase (500 MB)
  cukup untuk ribuan pemindaian.
- **Kunci APK**: tanpa secret `ANDROID_KEYSTORE_BASE64`, `ANDROID_KEYSTORE_PASSWORD`, dan `ANDROID_KEY_ALIAS`,
  setiap build APK ditandatangani kunci acak, sehingga pembaruan APK perlu uninstall dulu. Karena isi aplikasi
  diambil dari GitHub Pages, perubahan tampilan atau model tidak memerlukan APK baru.

## Versi server (opsional)

Versi FastAPI asli (`apps/api`) tetap bisa dijalankan di laptop (`run.bat` / `run.sh`) dengan SQLite, atau
dengan Supabase lewat `DATABASE_URL` / `SUPABASE_URL` + `SUPABASE_SERVICE_KEY`. Untuk hosting server perlu
RAM sekitar 1 GB (lihat `Dockerfile`).
