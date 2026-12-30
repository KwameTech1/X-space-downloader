# X Spaces Downloader

Download a Twitter/X Space replay, transcribe it locally with Whisper, and turn the conversation into a structured summary with Claude.

This is a Python CLI plus a FastAPI web app. Audio stays on your machine during transcription. Claude is used only for optional transcript cleaning and summarisation.

**Repository:** [https://github.com/KwameTech1/X-space-downloader](https://github.com/KwameTech1/X-space-downloader)

## Demo

The web UI is a dark single-page app: paste a Space URL or upload a local audio file, then watch download → transcribe → summarise progress in real time.

![Web UI home screen](docs/screenshots/web-home.png)

![Upload audio tab](docs/screenshots/web-upload.png)

![Validation error state](docs/screenshots/web-error.png)

![Failed job progress and error state](docs/screenshots/web-failed-job.png)

## What it does

1. **Download** — resolve a Space URL, fetch metadata, pull the HLS audio segments, and merge them with ffmpeg.
2. **Transcribe** — run [faster-whisper](https://github.com/SYSTRAN/faster-whisper) locally. No speech-to-text API key is required.
3. **Summarise** — optionally clean the transcript with Claude Haiku and write a structured summary with Claude Sonnet (`TITLE`, `SUMMARY`, `KEY TOPICS`, `KEY INSIGHTS`, `NOTABLE QUOTES`).

You can also skip the downloader and upload an existing MP3/WAV/M4A file for transcription and summarisation.

## Features

- Async parallel HLS downloads with retry and resume
- Corrupt-segment detection before merge
- Output formats: MP3, M4A, WAV, AAC
- ID3 / MP4 metadata tagging (title, host, date, source URL)
- CLI with Rich progress, plus `info` and `list-segments`
- FastAPI web UI with WebSocket progress, stage indicators, and error banners
- Local file upload for transcription
- Whisper model selector (`tiny` → `large-v3`)
- `.env` based secrets (`ANTHROPIC_API_KEY`, optional Twitter cookies)
- Docker image and demo limits for a hosted instance

## Architecture

```
Space URL ──► twitter_api ──► HLS playlist ──► segment download ──► ffmpeg merge
                                                                      │
Local audio ──────────────────────────────────────────────────────────┤
                                                                      ▼
                                                         faster-whisper transcript
                                                                      │
                                                         Claude clean + summary
```

| Layer | Role |
|---|---|
| `space_downloader/` | URL parsing, Twitter GraphQL/guest-token client, HLS parser, async downloader, ffmpeg merge, CLI |
| `transcription/` | Local Whisper transcription and Claude transcript cleaning |
| `analysis/` | Structured Claude summaries |
| `web_app/` | FastAPI routes, job queue, WebSocket progress, HTML/CSS/JS UI |

Blocking work (ffmpeg, Whisper, Claude) runs in a thread-pool executor so the web server stays responsive.

## Requirements

- Python 3.9+
- [ffmpeg](https://ffmpeg.org/download.html) on your `PATH`
- Optional: NVIDIA GPU if you set `WHISPER_DEVICE=cuda`
- Optional: Anthropic API key for cleaning and summaries

## Setup

```bash
git clone https://github.com/KwameTech1/X-space-downloader.git
cd X-space-downloader
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate

# CLI + web UI
pip install -e ".[web]"

# Add local Whisper + Claude
pip install -e ".[web,ai]"

# Development / tests
pip install -e ".[dev]"
```

`faster-whisper` is a heavy extra: it pulls CTranslate2 and downloads model weights on first use. Keep it optional if you only need the downloader.

Copy the example env file and fill in secrets. Do not commit `.env`.

```bash
cp .env.example .env
```

| Variable | Purpose |
|---|---|
| `ANTHROPIC_API_KEY` | Enables transcript cleaning and summaries |
| `TWITTER_AUTH_TOKEN` / `TWITTER_CT0` | Optional cookies for Spaces that return 401 |
| `WHISPER_DEVICE` | `cpu` (default) or `cuda` |
| `MAX_UPLOAD_MB` | Upload size cap for the web UI |
| `MAX_CONCURRENT_JOBS` | How many web jobs may run at once |
| `DEMO_MODE` | Set to `1` to limit Whisper models on a public demo |

Most public, ended Spaces work without Twitter cookies. If you get a 401:

1. Log in to [x.com](https://x.com)
2. DevTools → Application → Cookies → `https://x.com`
3. Copy `auth_token` and `ct0` into `.env`

## CLI usage

```bash
# Download a Space
space-downloader download https://x.com/i/spaces/1LyxBxyzABC

# Download, transcribe, and summarise
space-downloader download https://x.com/i/spaces/1LyxBxyzABC --transcribe --transcribe-model small

# Transcribe a local file
space-downloader transcribe ./interview.mp3 --model small

# Metadata only
space-downloader info https://x.com/i/spaces/1LyxBxyzABC

# Inspect HLS segments
space-downloader list-segments https://x.com/i/spaces/1LyxBxyzABC
```

| Option | Default | Description |
|---|---|---|
| `--format` / `-f` | `mp3` | `mp3`, `m4a`, `wav`, `aac` |
| `--output` / `-o` | from title | Output path without extension |
| `--concurrency` / `-c` | `8` | Parallel segment downloads |
| `--transcribe` / `-t` | off | Run Whisper after download |
| `--transcribe-model` | `small` | Whisper model size |
| `--language` / `-l` | auto | ISO-639-1 language code |
| `--auth-token` / `--ct0` | from env | Twitter session cookies |

## Web UI

```bash
python run_web.py
# or: space-web
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000).

- **Space URL** — download the replay; optionally transcribe and summarise
- **Upload audio** — send a local file through Whisper and Claude
- Progress arrives over WebSockets, with stage chips for metadata, download, merge, transcribe, and summarise
- Errors stay on the page in a banner (invalid URL, missing Whisper, busy server, failed job)

## Tests

```bash
pip install -e ".[dev]"
pytest tests/ -v
```

GitHub Actions runs the same suite on Python 3.11 and 3.12.

## Docker / hosted demo

```bash
docker build -t x-space-downloader .
docker run --rm -p 8000:8000 -e ANTHROPIC_API_KEY x-space-downloader
```

A public demo needs an Anthropic key, CPU/RAM for Whisper, ffmpeg, and abuse limits (upload size, concurrent jobs, model caps). See [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md). This repository does not deploy the app anywhere.

## Project structure

```
space_downloader/     CLI and download engine
transcription/        Whisper + transcript cleaning
analysis/             Claude summaries
web_app/              FastAPI UI
tests/                Unit tests
docs/                 Screenshots and deployment notes
```

## Troubleshooting

| Error | Cause | Fix |
|---|---|---|
| `ffmpeg not found` | ffmpeg is not installed | Install ffmpeg and add it to `PATH` |
| `401 Unauthorized` | Space needs a logged-in session | Set `TWITTER_AUTH_TOKEN` and `TWITTER_CT0` |
| `404 Not Found` | Space missing or expired | Check the URL |
| `Replay unavailable` | Host disabled replays | The audio cannot be fetched |
| `Space is live` | Space is still running | Wait until it ends |
| Transcription import error | `faster-whisper` missing | `pip install -e ".[ai]"` |
| Cleaning/summary skipped | No Anthropic key | Set `ANTHROPIC_API_KEY` in `.env` |

## License

MIT
