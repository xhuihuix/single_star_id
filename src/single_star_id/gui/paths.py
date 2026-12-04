"""GUI 预设与配置路径辅助函数。"""

from __future__ import annotations

from pathlib import Path


def project_root() -> Path:
    return Path(__file__).resolve().parents[3]


def default_presets_dir() -> Path:
    return project_root() / "presets"
