"""Launch SingleStarID GUI."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from single_star_id.gui.app import launch_gui  # noqa: E402


if __name__ == "__main__":
    raise SystemExit(launch_gui())
