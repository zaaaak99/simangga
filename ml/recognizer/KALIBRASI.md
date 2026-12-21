# Kalibrasi pengenal "mangga / bukan mangga"

Model: CLIP ViT-B/32 (Radford et al., 2021), ONNX dari `Xenova/clip-vit-base-patch32`.
- `clip_vision.onnx`: `onnx/vision_model_quantized.onnx` (dipakai saat aplikasi berjalan).
- `prompts.npz`: embedding 128 kalimat ("a photo of ...": 12 kalimat mangga, 116 pembanding),
  dihitung dengan `ml/training/build_recognizer.py` memakai **text_model.onnx fp32**.
  Model teks terkuantisasi tidak dipakai karena merusak embedding (wajah terbaca sebagai jambu).

Skor = jumlah peluang kalimat "mangga" (softmax, skala 100), dirata-rata dari 3 tampilan:
foto utuh (potong tengah), foto utuh (kanvas persegi), dan potongan buah hasil segmentasi.
Foto ditolak sebagai "bukan mangga" bila skor < **0,10** (`MANGO_MIN` di `services/vision/recognizer.py`).

## Hasil pada ambang 0,10 (15 Des 2026)

| Kelompok | n | Hasil |
|---|---|---|
| Foto dataset mangga (1/3 dari `data/raw`) | 1.050 | 2 salah tolak (0,19%) |
| Mangga unggahan pengguna & `data/field_test` | 7 | 0 salah tolak (skor terendah 0,64) |
| Foto wajah/selfie (`asdegg/Selfie_and_Official_ID_Photo_Dataset`) | 25 | 0% lolos |
| Foto benda acak (Imagenette val) | 400 | 1,2% lolos |
| Buah lain (Fruits-360, 100 px latar putih) | 29 | 45% lolos |

Catatan:
- Buah lain yang mirip (apel, belimbing, jeruk) masih bisa lolos: CLIP zero-shot belum cukup
  membedakan buah sejenis. Foto 100 px di atas juga akan ditolak validator (resolusi minimum).
- Cek warna kulit (`services/vision/segment.py`, `MANGO_COLOR_MIN`) tetap berjalan sebagai lapis kedua.
- Untuk menutup celah buah lain secara tuntas, latih kepala klasifikasi biner di atas embedding
  CLIP dengan contoh foto buah lain dari kondisi lapangan.
