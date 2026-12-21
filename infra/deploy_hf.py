"""Unggah server SIMANGGA ke Hugging Face Space (dipanggil oleh .github/workflows/deploy-hf.yml)."""
import os
import re

from huggingface_hub import HfApi

space = os.environ["HF_SPACE"].strip()
api = HfApi(token=os.environ["HF_TOKEN"])
api.create_repo(space, repo_type="space", space_sdk="docker", exist_ok=True)

# Teruskan konfigurasi rahasia ke Space (hanya yang diisi). DATABASE_URL sengaja tidak dipakai:
# Hugging Face Spaces memblokir port database, jadi Supabase diakses lewat HTTPS (SUPABASE_URL + kunci).
for key in ["SUPABASE_URL", "SUPABASE_SERVICE_KEY", "SIMANGGA_ADMIN_PASS", "SIMANGGA_KODE_ADMIN"]:
    if os.getenv(key):
        api.add_space_secret(space, key, os.environ[key])

# README khusus Space (Hugging Face membaca konfigurasi dari front matter README)
readme = """---
title: SIMANGGA
emoji: 🥭
colorFrom: yellow
colorTo: green
sdk: docker
app_port: 7860
pinned: false
---
Server SIMANGGA (deteksi kematangan mangga). Kode sumber ada di GitHub.
"""
api.upload_folder(
    repo_id=space, repo_type="space", folder_path=".",
    allow_patterns=["Dockerfile", ".dockerignore", "requirements.txt", "apps/**", "services/**",
                    "ml/models/**", "ml/segmentation/**", "ml/recognizer/**", "data/processed/**"],
    ignore_patterns=["**/__pycache__/**", "**/*.pyc"],
    delete_patterns=["apps/**", "services/**", "ml/**"],
    commit_message=f"Deploy dari GitHub {os.getenv('GITHUB_SHA', '')[:7]}",
)
api.upload_file(path_or_fileobj=readme.encode(), path_in_repo="README.md", repo_id=space, repo_type="space",
                commit_message="README Space")

owner, name = space.split("/")
url = f"https://{re.sub(r'[^a-z0-9]+', '-', (owner + '-' + name).lower()).strip('-')}.hf.space"
print(f"Selesai. Server akan aktif dalam beberapa menit di: {url}")
summary = os.getenv("GITHUB_STEP_SUMMARY")
if summary:
    with open(summary, "a") as f:
        f.write(f"### Server SIMANGGA\n\nAlamat: {url}\n\nIsi variable `SIMANGGA_URL` dengan alamat ini untuk build APK.\n")
