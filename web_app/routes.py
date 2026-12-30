"""HTTP and WebSocket routes for the web UI."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from space_downloader.audio_merger import check_ffmpeg
from space_downloader.config import (
    ALLOWED_AUDIO_EXTENSIONS,
    DEMO_MODE,
    MAX_UPLOAD_MB,
)
from space_downloader.exceptions import FFmpegNotFoundError
from space_downloader.utils import extract_space_id, make_safe_filename
from transcription.transcriber import VALID_MODELS

from .downloader_service import (
    DOWNLOADS_DIR,
    JobBusyError,
    JobStatus,
    job_manager,
    run_download,
    run_upload,
)
from .pipeline import allowed_whisper_models, normalize_model

router = APIRouter()
templates = Jinja2Templates(directory=Path(__file__).parent / "templates")

_UPLOAD_CHUNK = 1024 * 1024


def _whisper_available() -> bool:
    try:
        import faster_whisper  # noqa: F401
        return True
    except ImportError:
        return False


def _anthropic_configured() -> bool:
    import os

    return bool(os.environ.get("ANTHROPIC_API_KEY"))


@router.get("/", response_class=HTMLResponse)
async def index(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(
        request,
        "index.html",
        {
            "demo_mode": DEMO_MODE,
            "models": allowed_whisper_models(),
            "max_upload_mb": MAX_UPLOAD_MB,
        },
    )


@router.get("/health")
async def health() -> dict:
    ffmpeg_ok = True
    try:
        check_ffmpeg()
    except FFmpegNotFoundError:
        ffmpeg_ok = False
    return {
        "status": "ok",
        "ffmpeg": ffmpeg_ok,
        "whisper": _whisper_available(),
        "anthropic": _anthropic_configured(),
        "demo_mode": DEMO_MODE,
    }


@router.get("/api/config")
async def api_config() -> dict:
    return {
        "models": list(allowed_whisper_models()),
        "default_model": "tiny" if DEMO_MODE else "small",
        "max_upload_mb": MAX_UPLOAD_MB,
        "whisper": _whisper_available(),
        "anthropic": _anthropic_configured(),
        "demo_mode": DEMO_MODE,
        "allowed_extensions": sorted(ALLOWED_AUDIO_EXTENSIONS),
    }


@router.post("/api/download")
async def start_download(payload: dict) -> dict:
    url = (payload.get("url") or "").strip()
    if not url:
        raise HTTPException(status_code=400, detail="URL is required")
    try:
        extract_space_id(url)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    transcribe = bool(payload.get("transcribe", False))
    try:
        model = normalize_model(payload.get("transcribe_model"))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if transcribe and not _whisper_available():
        raise HTTPException(
            status_code=400,
            detail="faster-whisper is not installed. Install with: pip install -e \".[ai]\"",
        )

    try:
        job = job_manager.create(
            url=url,
            transcribe=transcribe,
            transcribe_model=model,
            language=payload.get("language") or None,
            source="space",
        )
    except JobBusyError as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc

    asyncio.create_task(run_download(job))
    return {"job_id": job.job_id}


@router.post("/api/upload")
async def start_upload(
    file: UploadFile = File(...),
    transcribe_model: str = Form("small"),
    language: Optional[str] = Form(None),
) -> dict:
    filename = file.filename or "upload.mp3"
    suffix = Path(filename).suffix.lower()
    if suffix not in ALLOWED_AUDIO_EXTENSIONS:
        allowed = ", ".join(sorted(ALLOWED_AUDIO_EXTENSIONS))
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type {suffix or '(none)'}. Allowed: {allowed}",
        )

    try:
        model = normalize_model(transcribe_model)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if not _whisper_available():
        raise HTTPException(
            status_code=400,
            detail="faster-whisper is not installed. Install with: pip install -e \".[ai]\"",
        )

    try:
        job = job_manager.create(
            url="",
            transcribe=True,
            transcribe_model=model,
            language=language or None,
            source="upload",
        )
    except JobBusyError as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc

    job_dir = DOWNLOADS_DIR / job.job_id
    job_dir.mkdir(parents=True, exist_ok=True)
    safe_name = make_safe_filename(Path(filename).stem) + suffix
    dest = job_dir / safe_name

    max_bytes = MAX_UPLOAD_MB * 1024 * 1024
    written = 0
    try:
        with dest.open("wb") as out:
            while True:
                chunk = await file.read(_UPLOAD_CHUNK)
                if not chunk:
                    break
                written += len(chunk)
                if written > max_bytes:
                    raise HTTPException(
                        status_code=413,
                        detail=f"File is larger than the {MAX_UPLOAD_MB} MB limit.",
                    )
                out.write(chunk)
        if written == 0:
            raise HTTPException(status_code=400, detail="Uploaded file is empty.")
    except HTTPException as exc:
        dest.unlink(missing_ok=True)
        job.status = JobStatus.ERROR
        job.error = str(exc.detail)
        raise
    finally:
        await file.close()

    job.upload_path = dest
    asyncio.create_task(run_upload(job))
    return {"job_id": job.job_id}


@router.websocket("/ws/{job_id}")
async def ws_progress(websocket: WebSocket, job_id: str) -> None:
    """Stream progress events to the browser until the job finishes."""
    await websocket.accept()
    job = job_manager.get(job_id)
    if not job:
        await websocket.send_json({"type": "error", "data": "Job not found"})
        await websocket.close()
        return

    try:
        while True:
            try:
                msg = await asyncio.wait_for(job.queue.get(), timeout=300)
            except asyncio.TimeoutError:
                await websocket.send_json({"type": "ping"})
                continue

            await websocket.send_json(msg)
            if msg["type"] in {"error", "pipeline_complete"}:
                break
    except WebSocketDisconnect:
        pass
    finally:
        await websocket.close()


@router.get("/api/jobs/{job_id}")
async def get_job(job_id: str) -> dict:
    job = job_manager.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    return {
        "job_id": job.job_id,
        "status": job.status,
        "error": job.error,
        "source": job.source,
        "file_url": (
            f"/downloads/{job.job_id}/{job.result_file.name}"
            if job.result_file
            else None
        ),
    }


# Re-export for tests that assert model lists.
__all__ = ["router", "VALID_MODELS"]
