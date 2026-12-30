# Demo / self-host image for the FastAPI web UI.
# Whisper model weights are downloaded on first transcription and need disk + RAM.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    WHISPER_DEVICE=cpu \
    MAX_UPLOAD_MB=50 \
    MAX_CONCURRENT_JOBS=1 \
    DEMO_MODE=1

RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY pyproject.toml requirements.txt requirements-ai.txt README.md ./
COPY space_downloader ./space_downloader
COPY transcription ./transcription
COPY analysis ./analysis
COPY web_app ./web_app
COPY run_web.py ./

RUN pip install --upgrade pip \
    && pip install -e ".[web,ai]"

RUN mkdir -p /app/web_app/downloads

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health')"

CMD ["python", "run_web.py", "--host", "0.0.0.0", "--port", "8000"]
