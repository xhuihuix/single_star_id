"""Launch SingleStarID Web Server & Browser UI."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from single_star_id.server.app import launch_web  # noqa: E402


if __name__ == "__main__":
    raise SystemExit(launch_web())
