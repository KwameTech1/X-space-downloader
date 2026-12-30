"""Launch the X Spaces Downloader web UI.

Usage:
    python run_web.py              # http://localhost:8000
    python run_web.py --port 9000
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from space_downloader import config as _config  # noqa: F401 — loads .env
from web_app.main import run

if __name__ == "__main__":
    run()
