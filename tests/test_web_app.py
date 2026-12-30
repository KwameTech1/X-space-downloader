"""Tests for the FastAPI web UI routes."""

from io import BytesIO

import pytest
from fastapi.testclient import TestClient

from web_app.downloader_service import JobBusyError, job_manager
from web_app.main import app


@pytest.fixture
def client():
    return TestClient(app)


def test_index_renders(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "X Spaces Downloader" in response.text
    assert "Upload audio" in response.text


def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert "ffmpeg" in body
    assert "whisper" in body


def test_config_lists_models(client):
    response = client.get("/api/config")
    assert response.status_code == 200
    body = response.json()
    assert "small" in body["models"] or "tiny" in body["models"]
    assert body["max_upload_mb"] >= 1


def test_download_requires_url(client):
    response = client.post("/api/download", json={"url": ""})
    assert response.status_code == 400


def test_download_rejects_invalid_url(client):
    response = client.post("/api/download", json={"url": "https://x.com/someone"})
    assert response.status_code == 400


def test_download_rejects_unknown_model(client):
    response = client.post(
        "/api/download",
        json={
            "url": "https://x.com/i/spaces/1LyxBxyzABC",
            "transcribe": False,
            "transcribe_model": "gigantic",
        },
    )
    assert response.status_code == 400


def test_upload_rejects_unsupported_type(client):
    response = client.post(
        "/api/upload",
        files={"file": ("notes.txt", BytesIO(b"hello"), "text/plain")},
        data={"transcribe_model": "small"},
    )
    assert response.status_code == 400
    assert "Unsupported file type" in response.json()["detail"]


def test_upload_requires_whisper(client, monkeypatch):
    monkeypatch.setattr("web_app.routes._whisper_available", lambda: False)
    response = client.post(
        "/api/upload",
        files={"file": ("clip.mp3", BytesIO(b"ID3fakeaudio"), "audio/mpeg")},
        data={"transcribe_model": "tiny"},
    )
    assert response.status_code == 400
    assert "faster-whisper" in response.json()["detail"]


def test_job_not_found(client):
    response = client.get("/api/jobs/missing")
    assert response.status_code == 404


def test_job_manager_enforces_concurrency(monkeypatch):
    monkeypatch.setattr("web_app.downloader_service.MAX_CONCURRENT_JOBS", 1)
    job_manager.create(url="https://x.com/i/spaces/1LyxBxyzABC")
    with pytest.raises(JobBusyError):
        job_manager.create(url="https://x.com/i/spaces/1LyxBxyzABC")
