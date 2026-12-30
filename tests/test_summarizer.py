"""Tests for Claude summariser / cleaner guards."""

import pytest

from analysis.summarizer import summarize_transcript
from transcription.transcript_cleaner import clean_transcript


def test_summarize_requires_api_key(tmp_path, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    transcript = tmp_path / "space_transcript.txt"
    transcript.write_text("Hello from the Space.", encoding="utf-8")
    with pytest.raises((EnvironmentError, ImportError)):
        summarize_transcript(transcript)


def test_clean_requires_api_key(tmp_path, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    transcript = tmp_path / "space_transcript.txt"
    transcript.write_text("Hello from the Space.", encoding="utf-8")
    with pytest.raises((EnvironmentError, ImportError)):
        clean_transcript(transcript)
