"""Shared pytest fixtures."""

import pytest

from web_app.downloader_service import job_manager


@pytest.fixture(autouse=True)
def _reset_jobs():
    job_manager._jobs.clear()
    yield
    job_manager._jobs.clear()
