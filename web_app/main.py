"""FastAPI application factory for the X Spaces Downloader web UI."""

from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from space_downloader import config as _config  # noqa: F401 — loads .env on import

from .routes import router

BASE = Path(__file__).parent
DOWNLOADS = BASE / "downloads"
DOWNLOADS.mkdir(exist_ok=True)

app = FastAPI(
    title="X Spaces Downloader",
    description="Download, transcribe, and summarise Twitter/X Spaces.",
    docs_url=None,
    redoc_url=None,
)

app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")
app.mount("/downloads", StaticFiles(directory=DOWNLOADS), name="downloads")
app.include_router(router)


def run() -> None:
    """Installed entry point (``space-web``)."""
    import argparse

    import uvicorn

    parser = argparse.ArgumentParser(description="Launch the X Spaces Downloader web UI")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--reload", action="store_true", default=False)
    args = parser.parse_args()
    uvicorn.run("web_app.main:app", host=args.host, port=args.port, reload=args.reload)
