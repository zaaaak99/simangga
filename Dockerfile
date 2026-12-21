# Image server SIMANGGA. Dipakai untuk Hugging Face Spaces (lihat .github/workflows/deploy-hf.yml),
# Render, atau docker compose. Port diambil dari $PORT (bawaan 7860, port standar Hugging Face Spaces).
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 TZ=Asia/Jakarta \
    PORT=7860 SIMANGGA_STORAGE_DIR=/app/storage
RUN apt-get update && apt-get install -y --no-install-recommends tzdata libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

# Hugging Face Spaces menjalankan kontainer sebagai user id 1000
RUN useradd -m -u 1000 app
WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY --chown=app:app apps ./apps
COPY --chown=app:app services ./services
COPY --chown=app:app ml ./ml
COPY --chown=app:app data/processed ./data/processed
RUN mkdir -p /app/storage/uploads && chown -R app:app /app
USER app

EXPOSE 7860
CMD ["sh", "-c", "uvicorn apps.api.main:app --host 0.0.0.0 --port ${PORT:-7860} --proxy-headers --forwarded-allow-ips='*'"]
