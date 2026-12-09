# Universal Dockerfile for Hugging Face Spaces (default port 7860) and Render ($PORT)
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=7860 \
    SCRAPE_COOLDOWN_SECONDS=300

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app.py pyproject.toml ./
COPY src ./src
COPY sql ./sql
COPY web ./web
COPY data/sentiment_golden_set.json ./data/sentiment_golden_set.json
COPY data/seed_btc_pulse.db ./data/seed_btc_pulse.db

# Ensure writable data directory for non-root Hugging Face Spaces UID 1000
RUN mkdir -p /app/data && chmod -R 777 /app/data

EXPOSE 7860

CMD ["sh", "-c", "python -c 'from src.db import ensure_seed_db, init_db; ensure_seed_db(); init_db()' && exec gunicorn --bind 0.0.0.0:${PORT:-7860} --workers 1 --threads 8 --timeout 120 'src.app:create_app()'"]
