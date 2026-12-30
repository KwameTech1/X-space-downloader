"""Tests for transcription helpers that do not require a Whisper model."""

from pathlib import Path

import pytest

from transcription.transcriber import VALID_MODELS, _fmt_ts, transcribe_audio
from web_app.pipeline import allowed_whisper_models, normalize_model


def test_fmt_ts_formats_hours_minutes_seconds():
    assert _fmt_ts(0) == "00:00:00"
    assert _fmt_ts(65) == "00:01:05"
    assert _fmt_ts(3661) == "01:01:01"


def test_transcribe_rejects_missing_file(tmp_path):
    missing = tmp_path / "nope.mp3"
    with pytest.raises(FileNotFoundError):
        transcribe_audio(missing)


def test_transcribe_rejects_unknown_model(tmp_path):
    audio = tmp_path / "clip.mp3"
    audio.write_bytes(b"ID3fake")
    with pytest.raises(ValueError, match="Invalid model"):
        transcribe_audio(audio, model_size="not-a-model")


def test_normalize_model_accepts_default():
    assert normalize_model(None) == "small"
    assert normalize_model("tiny") == "tiny"


def test_normalize_model_rejects_unknown():
    with pytest.raises(ValueError, match="Unsupported Whisper model"):
        normalize_model("gigantic")


def test_allowed_models_are_subset_of_valid():
    assert set(allowed_whisper_models()).issubset(set(VALID_MODELS))
