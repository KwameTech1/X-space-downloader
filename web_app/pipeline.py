"""Shared transcription → clean → summarise pipeline used by download and upload jobs."""

from __future__ import annotations

import asyncio
import os
from pathlib import Path
from typing import Any, Optional

from space_downloader.config import DEMO_MODE, DEMO_WHISPER_MODELS, WHISPER_DEVICE, WHISPER_MODELS
from transcription.transcriber import DEFAULT_MODEL, VALID_MODELS


def allowed_whisper_models() -> tuple[str, ...]:
    if DEMO_MODE:
        return DEMO_WHISPER_MODELS
    return WHISPER_MODELS


def normalize_model(model: Optional[str]) -> str:
    value = (model or DEFAULT_MODEL).strip() or DEFAULT_MODEL
    allowed = allowed_whisper_models()
    if value not in VALID_MODELS or value not in allowed:
        raise ValueError(
            f"Unsupported Whisper model {value!r}. Choose one of: {', '.join(allowed)}"
        )
    return value


def public_file_url(job_id: str, path: Path) -> str:
    return f"/downloads/{job_id}/{path.name}"


async def run_ai_pipeline(
    job: Any,
    audio_path: Path,
    metadata: Any = None,
) -> None:
    """Transcribe *audio_path* and optionally clean + summarise it.

    Emits WebSocket events on *job*. Failures after a successful transcript
    are reported as warnings so the user still keeps earlier outputs.
    """
    from analysis.summarizer import summarize_transcript
    from transcription.transcriber import transcribe_audio
    from transcription.transcript_cleaner import clean_transcript

    loop = asyncio.get_event_loop()

    await job.emit("log", f"Transcribing with Whisper '{job.transcribe_model}'…")
    await job.emit("transcribe_start", None)
    try:
        transcript_path: Path = await loop.run_in_executor(
            None,
            lambda: transcribe_audio(
                audio_path,
                model_size=job.transcribe_model,
                language=job.language,
                device=WHISPER_DEVICE,
            ),
        )
        await job.emit("log", f"Transcript ready: {transcript_path.name}")
        await job.emit(
            "transcript_done",
            {
                "filename": transcript_path.name,
                "url": public_file_url(job.job_id, transcript_path),
            },
        )
    except Exception as exc:
        job.error = str(exc)
        await job.emit("error", f"Transcription failed: {exc}")
        return

    has_key = bool(os.environ.get("ANTHROPIC_API_KEY"))
    if not has_key:
        await job.emit(
            "log",
            "Set ANTHROPIC_API_KEY to enable transcript cleaning and summary.",
        )
        await job.emit("pipeline_complete", {"summarized": False})
        return

    await job.emit("log", "Cleaning transcript…")
    clean_path = transcript_path
    try:
        clean_path = await loop.run_in_executor(
            None, lambda: clean_transcript(transcript_path)
        )
        await job.emit("log", f"Clean transcript ready: {clean_path.name}")
        await job.emit(
            "clean_done",
            {
                "filename": clean_path.name,
                "url": public_file_url(job.job_id, clean_path),
            },
        )
    except Exception as exc:
        await job.emit("log", f"Transcript cleaning failed: {exc}")
        clean_path = transcript_path

    await job.emit("log", "Generating summary…")
    try:
        summary_path: Path = await loop.run_in_executor(
            None, lambda: summarize_transcript(clean_path, metadata=metadata)
        )
        await job.emit("log", f"Summary ready: {summary_path.name}")
        await job.emit(
            "summary_done",
            {
                "filename": summary_path.name,
                "url": public_file_url(job.job_id, summary_path),
            },
        )
        await job.emit("pipeline_complete", {"summarized": True})
    except Exception as exc:
        await job.emit("log", f"Summarization failed: {exc}")
        await job.emit("pipeline_complete", {"summarized": False})
