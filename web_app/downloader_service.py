"""Bridge between the FastAPI web layer and the existing downloader engine.

Each job is tracked by a short UUID and runs as an asyncio task. Blocking
operations (ffmpeg merge, Whisper, Claude) are dispatched to a thread-pool
executor so the server stays responsive.

Progress events are pushed into a per-job ``asyncio.Queue``; the WebSocket
route drains that queue and forwards every message to the browser.
"""

from __future__ import annotations

import asyncio
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any, Dict, Optional

import aiohttp

from space_downloader.audio_merger import check_ffmpeg, merge_segments
from space_downloader.config import MAX_CONCURRENT_JOBS, TWITTER_AUTH_TOKEN, TWITTER_CT0
from space_downloader.hls_parser import get_all_segments, total_duration
from space_downloader.metadata import tag_audio_file
from space_downloader.models import SpaceMetadata
from space_downloader.segment_downloader import download_segments
from space_downloader.twitter_api import TwitterAPIClient
from space_downloader.utils import extract_space_id, format_duration, make_safe_filename

from .pipeline import public_file_url, run_ai_pipeline

DOWNLOADS_DIR = Path(__file__).parent / "downloads"


class JobStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    DONE = "done"
    ERROR = "error"


class JobBusyError(RuntimeError):
    """Raised when the server is already running the maximum number of jobs."""


@dataclass
class DownloadJob:
    job_id: str
    url: str = ""
    source: str = "space"
    transcribe: bool = False
    transcribe_model: str = "small"
    language: Optional[str] = None
    upload_path: Optional[Path] = None
    status: JobStatus = JobStatus.PENDING
    result_file: Optional[Path] = None
    error: Optional[str] = None
    queue: asyncio.Queue = field(default_factory=asyncio.Queue)
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    async def emit(self, event_type: str, data: Any = None) -> None:
        await self.queue.put({"type": event_type, "data": data})


class JobManager:
    def __init__(self) -> None:
        self._jobs: Dict[str, DownloadJob] = {}

    def active_count(self) -> int:
        return sum(
            1
            for job in self._jobs.values()
            if job.status in (JobStatus.PENDING, JobStatus.RUNNING)
        )

    def create(
        self,
        url: str = "",
        transcribe: bool = False,
        transcribe_model: str = "small",
        language: Optional[str] = None,
        source: str = "space",
        upload_path: Optional[Path] = None,
    ) -> DownloadJob:
        if self.active_count() >= MAX_CONCURRENT_JOBS:
            raise JobBusyError(
                f"The server is busy ({MAX_CONCURRENT_JOBS} job(s) already running). "
                "Try again in a few minutes."
            )
        job_id = str(uuid.uuid4())[:8]
        job = DownloadJob(
            job_id=job_id,
            url=url,
            source=source,
            transcribe=transcribe,
            transcribe_model=transcribe_model,
            language=language,
            upload_path=upload_path,
        )
        self._jobs[job_id] = job
        return job

    def get(self, job_id: str) -> Optional[DownloadJob]:
        return self._jobs.get(job_id)


job_manager = JobManager()


async def run_download(job: DownloadJob) -> None:
    """Execute the full download pipeline for *job*, emitting progress events."""
    job.status = JobStatus.RUNNING
    loop = asyncio.get_event_loop()

    try:
        check_ffmpeg()

        space_id = extract_space_id(job.url)
        job_dir = DOWNLOADS_DIR / job.job_id
        seg_dir = job_dir / "segments"
        job_dir.mkdir(parents=True, exist_ok=True)

        await job.emit("stage", {"id": "metadata", "label": "Fetching Space metadata"})
        await job.emit("log", "Fetching Space metadata…")
        async with TwitterAPIClient(
            auth_token=TWITTER_AUTH_TOKEN, ct0=TWITTER_CT0
        ) as client:
            metadata: SpaceMetadata = await client.get_space_metadata(space_id)
            stream_url: str = await client.get_stream_url(metadata.media_key)

        dur_str = format_duration(metadata.duration_seconds) if metadata.duration_seconds else None
        await job.emit(
            "metadata",
            {
                "title": metadata.title,
                "host": f"@{metadata.host_username} ({metadata.host_display_name})",
                "state": metadata.state,
                "duration": dur_str,
            },
        )

        await job.emit("stage", {"id": "playlist", "label": "Parsing HLS playlist"})
        await job.emit("log", "Parsing HLS playlist…")
        async with aiohttp.ClientSession() as session:
            segments = await get_all_segments(session, stream_url)

        total = len(segments)
        dur_total = total_duration(segments)
        await job.emit("log", f"Found {total} segments (~{format_duration(dur_total)})")
        await job.emit("segments_total", total)

        await job.emit("stage", {"id": "download", "label": "Downloading audio segments"})
        await job.emit("log", f"Downloading {total} segments…")
        downloaded = await download_segments(segments, seg_dir)
        await job.emit("log", f"Downloaded {len(downloaded)}/{total} segments")
        await job.emit("download_done", {"downloaded": len(downloaded), "total": total})

        await job.emit("stage", {"id": "merge", "label": "Merging audio"})
        await job.emit("log", "Merging audio… (this may take a few minutes)")
        safe_title = make_safe_filename(metadata.title or f"space_{space_id}")
        output_base = job_dir / safe_title
        output_path: Path = await loop.run_in_executor(
            None,
            lambda: merge_segments(
                downloaded, output_base, output_format="mp3", cleanup_segments=True
            ),
        )

        await job.emit("log", "Embedding metadata tags…")
        try:
            await loop.run_in_executor(
                None, lambda: tag_audio_file(output_path, metadata, "mp3")
            )
        except Exception:
            pass  # tagging failure is non-fatal

        size_mb = round(output_path.stat().st_size / 1_000_000, 1)
        job.result_file = output_path
        job.status = JobStatus.DONE

        await job.emit(
            "done",
            {
                "filename": output_path.name,
                "size_mb": size_mb,
                "url": public_file_url(job.job_id, output_path),
            },
        )

        if job.transcribe:
            await job.emit("stage", {"id": "transcribe", "label": "Transcribing and summarising"})
            await run_ai_pipeline(job, output_path, metadata=metadata)
            if job.error:
                job.status = JobStatus.ERROR
            else:
                job.status = JobStatus.DONE
        else:
            await job.emit("pipeline_complete", {"summarized": False})

    except Exception as exc:
        job.status = JobStatus.ERROR
        job.error = str(exc)
        await job.emit("error", str(exc))


async def run_upload(job: DownloadJob) -> None:
    """Transcribe and summarise a previously saved local audio file."""
    job.status = JobStatus.RUNNING
    try:
        if not job.upload_path or not job.upload_path.exists():
            raise FileNotFoundError("Uploaded audio file is missing.")

        size_mb = round(job.upload_path.stat().st_size / 1_000_000, 1)
        job.result_file = job.upload_path
        await job.emit(
            "metadata",
            {
                "title": job.upload_path.name,
                "host": "Local upload",
                "state": "file",
                "duration": None,
            },
        )
        await job.emit(
            "done",
            {
                "filename": job.upload_path.name,
                "size_mb": size_mb,
                "url": public_file_url(job.job_id, job.upload_path),
            },
        )
        await job.emit("stage", {"id": "transcribe", "label": "Transcribing and summarising"})
        await run_ai_pipeline(job, job.upload_path, metadata=None)
        if job.error:
            job.status = JobStatus.ERROR
        else:
            job.status = JobStatus.DONE
    except Exception as exc:
        job.status = JobStatus.ERROR
        job.error = str(exc)
        await job.emit("error", str(exc))
