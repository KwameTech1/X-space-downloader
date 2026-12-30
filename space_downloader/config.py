"""Runtime configuration loaded from environment variables and an optional .env file."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(_ROOT / ".env")


def env_flag(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    try:
        return int(raw)
    except ValueError:
        return default


ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "").strip()
TWITTER_AUTH_TOKEN = os.environ.get("TWITTER_AUTH_TOKEN") or None
TWITTER_CT0 = os.environ.get("TWITTER_CT0") or None
WHISPER_DEVICE = os.environ.get("WHISPER_DEVICE", "cpu").strip() or "cpu"
MAX_UPLOAD_MB = env_int("MAX_UPLOAD_MB", 200)
MAX_CONCURRENT_JOBS = env_int("MAX_CONCURRENT_JOBS", 2)
DEMO_MODE = env_flag("DEMO_MODE", False)

ALLOWED_AUDIO_EXTENSIONS = {
    ".mp3",
    ".m4a",
    ".wav",
    ".aac",
    ".ogg",
    ".flac",
    ".webm",
    ".mp4",
}

WHISPER_MODELS = ("tiny", "base", "small", "medium", "large-v2", "large-v3")
DEMO_WHISPER_MODELS = ("tiny", "base", "small")
