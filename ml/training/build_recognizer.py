"""Bangun embedding teks untuk pengenal "mangga / bukan mangga" (services/vision/recognizer.py).

Pengenal memakai CLIP ViT-B/32 (Radford et al., 2021) secara zero-shot: foto dibandingkan dengan
kalimat "a photo of a mango" dan puluhan kalimat pembanding (benda, hewan, orang, buah lain).
Saat aplikasi berjalan hanya model penglihatan (ml/recognizer/clip_vision.onnx) yang dipakai;
embedding teks dihitung sekali di sini lalu disimpan ke ml/recognizer/prompts.npz.

Tokenisasi BPE ditulis langsung di sini (tanpa pustaka tambahan). Unduh dari https://huggingface.co/Xenova/clip-vit-base-patch32 :
    onnx/vision_model_quantized.onnx  -> ml/recognizer/clip_vision.onnx
    onnx/text_model.onnx (fp32)       -> --text-model
    tokenizer.json                    -> --tokenizer
PENTING: pakai text_model.onnx (fp32), BUKAN text_model_quantized.onnx. Versi terkuantisasi merusak
embedding teks (kemiripan "a human face" vs "a guava" 0,94 alih-alih 0,68), sehingga wajah dikira buah.

    python -m ml.training.build_recognizer --text-model text_model.onnx --tokenizer tokenizer.json
"""
import argparse
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "ml" / "recognizer" / "prompts.npz"

MANGO = [
    "a mango", "a mango fruit", "a green mango", "a ripe yellow mango", "an unripe green mango",
    "an overripe mango", "a ripe orange mango", "a mango on a table", "a mango on the floor",
    "a mango hanging on a tree", "a mango held in a hand", "a close-up of mango skin",
]
# Kalimat pembanding: benda yang sering ada di sekitar pengguna, termasuk buah/sayur yang mirip mangga.
OTHER = [
    # buah & sayur lain
    "an avocado", "a guava", "a papaya", "an orange", "a lime", "a lemon", "an apple", "a green apple",
    "a pear", "a banana", "a potato", "a sweet potato", "an egg", "a tomato", "a coconut", "a kiwi fruit",
    "a peach", "a durian", "a jackfruit", "a watermelon", "a melon", "a cucumber", "an eggplant",
    "a chili pepper", "an onion", "a starfruit", "a pineapple", "a grape", "a strawberry", "a dragon fruit",
    "a rambutan", "a mangosteen", "a salak fruit", "a carrot", "a cabbage",
    # benda
    "a piece of paper", "a notebook page with handwriting", "a book", "a document", "a mobile phone",
    "a laptop", "a computer keyboard", "a computer screen", "a cup", "a plastic bottle", "a bag", "a shoe",
    "a ball", "a toy", "a pen", "money", "a key", "a remote control", "a plastic bag", "a cardboard box",
    "a piece of cloth", "a pillow", "a chair", "a table", "a bed", "a car", "a motorcycle", "a house",
    "a room interior", "a tiled floor", "a wall", "a stone", "a piece of wood",
    # makhluk hidup & pemandangan
    "a person", "a human face", "a hand", "fingers", "a cat", "a dog", "a bird", "a fish", "a chicken",
    "an insect", "a potted plant", "green leaves", "a flower", "a tree", "grass", "the sky", "a landscape",
    # makanan
    "a plate of food", "a bowl of rice", "bread", "a cake", "a drink", "fried food", "noodles",
    # lain-lain
    "a cartoon", "a drawing", "text", "a screenshot", "a blank image", "a blurry photo",
    # kategori umum (menurunkan lolosnya benda acak; diuji tanpa memakai nama kelas data uji)
    "a tool", "a machine", "a power tool", "a musical instrument", "a vehicle", "a building", "a shop",
    "a kitchen appliance", "an electronic device", "a gadget", "sports equipment", "a tree with leaves",
    "a forest", "a garden", "a field", "a street", "a crowd of people", "a vegetable",
]


class ClipBPE:
    """Tokenizer BPE CLIP minimal (cukup untuk kalimat bahasa Inggris sederhana), membaca tokenizer.json."""

    def __init__(self, path: str):
        import json
        m = json.loads(Path(path).read_text(encoding="utf-8"))["model"]
        self.vocab = m["vocab"]
        merges = [tuple(x.split()) if isinstance(x, str) else tuple(x) for x in m["merges"]]
        self.rank = {p: i for i, p in enumerate(merges)}
        self.bos, self.eos = self.vocab["<|startoftext|>"], self.vocab["<|endoftext|>"]

    def _bpe(self, word: str) -> list[str]:
        parts = list(word[:-1]) + [word[-1] + "</w>"]
        while len(parts) > 1:
            pairs = [(self.rank.get((parts[i], parts[i + 1]), 1 << 30), i) for i in range(len(parts) - 1)]
            r, i = min(pairs)
            if r == 1 << 30:
                break
            parts = parts[:i] + [parts[i] + parts[i + 1]] + parts[i + 2:]
        return parts

    def encode(self, text: str, length: int = 77) -> list[int]:
        import re
        words = re.findall(r"[a-z]+|[0-9]|[^\sa-z0-9]+", text.lower())
        ids = [self.bos] + [self.vocab[t] for w in words for t in self._bpe(w)] + [self.eos]
        return (ids + [self.eos] * length)[:length]


def main():
    import onnxruntime as ort

    ap = argparse.ArgumentParser()
    ap.add_argument("--text-model", required=True)
    ap.add_argument("--tokenizer", required=True)
    ap.add_argument("--out", default=str(OUT))
    a = ap.parse_args()

    tok = ClipBPE(a.tokenizer)
    sess = ort.InferenceSession(a.text_model, providers=["CPUExecutionProvider"])
    texts = [f"a photo of {p}." for p in MANGO + OTHER]
    ids = np.array([tok.encode(t) for t in texts], dtype=np.int64)
    emb = sess.run(None, {"input_ids": ids})[0].astype(np.float32)
    emb /= np.linalg.norm(emb, axis=1, keepdims=True)
    is_mango = np.array([1] * len(MANGO) + [0] * len(OTHER), dtype=np.int8)
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(a.out, emb=emb, is_mango=is_mango, label=np.array(MANGO + OTHER))
    print(f"{len(texts)} kalimat -> {a.out}")


if __name__ == "__main__":
    main()
