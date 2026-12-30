# Hosting a demo

This project can run as a local app or as a small hosted demo. It is **not** deployed by this repository.

## What a public demo needs

| Requirement | Why |
|---|---|
| `ANTHROPIC_API_KEY` | Transcript cleaning and summaries call Claude. Without it, download + Whisper still work. |
| CPU (or GPU) and RAM for Whisper | `tiny`/`base`/`small` can run on CPU. A 2-hour Space with `small` often needs several GB of RAM and tens of minutes. |
| Disk for models and job output | faster-whisper downloads CTranslate2 weights on first use. Job audio and transcripts land in `web_app/downloads/`. |
| ffmpeg | Required to merge HLS segments and for Whisper to decode most audio formats. |
| Abuse limits | A public URL can be used to burn Anthropic credits, fill disk, or pin CPU. |

## Suggested demo limits

The Docker image defaults to:

- `DEMO_MODE=1` — Whisper models limited to `tiny`, `base`, and `small`
- `MAX_CONCURRENT_JOBS=1`
- `MAX_UPLOAD_MB=50`

Also consider:

- Put the app behind HTTPS and a reverse proxy
- Rate-limit by IP at the proxy
- Cap Space duration if you add that check later
- Rotate or budget the Anthropic key
- Delete `web_app/downloads/` on a timer
- Do not expose Twitter cookies on a public demo

## Run with Docker

```bash
docker build -t x-space-downloader .
docker run --rm -p 8000:8000 \
  -e ANTHROPIC_API_KEY \
  -e DEMO_MODE=1 \
  x-space-downloader
```

Open http://localhost:8000.

## Hosting options

1. **Local / portfolio screenshot demo** — `python run_web.py` on your machine. Best quality, no abuse risk.
2. **Single VM (Fly.io, Railway, Render, a VPS)** — use the Dockerfile. Pick a plan with enough RAM for Whisper `tiny` or `base`. Expect cold starts while models download.
3. **GPU host** — set `WHISPER_DEVICE=cuda` on a CUDA image if you need `medium` or `large-v3`.

Serverless platforms are a poor fit: jobs are long-running, Whisper is heavy, and WebSocket progress needs a sticky process.
