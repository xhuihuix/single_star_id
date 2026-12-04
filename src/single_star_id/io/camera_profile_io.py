"""相机内参预设 JSON 读写与常用机身默认配置。"""

from __future__ import annotations

import json
import os
from pathlib import Path
from single_star_id.core.types import CameraProfile


def builtin_camera_presets() -> dict[str, CameraProfile]:
    """内置常用实拍与测试相机配置。"""
    return {
        "canon_r10_50mm": CameraProfile(
            name="Canon EOS R10 (RF 50mm f/1.8)",
            width=6000,
            height=4000,
            pixel_size_um=3.72,
            focal_length_mm=50.0,
        ),
        "canon_r10_35mm": CameraProfile(
            name="Canon EOS R10 (RF 35mm f/1.8)",
            width=6000,
            height=4000,
            pixel_size_um=3.72,
            focal_length_mm=35.0,
        ),
        "canon_r10_18mm": CameraProfile(
            name="Canon EOS R10 (RF-S 18-45mm @18mm)",
            width=6000,
            height=4000,
            pixel_size_um=3.72,
            focal_length_mm=18.0,
        ),
    }


def save_camera_profile(profile: CameraProfile, path: str | Path) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = target.with_name(f".{target.name}.{os.getpid()}.tmp")
    payload = json.dumps(profile.to_dict(), ensure_ascii=False, indent=2) + "\n"
    try:
        tmp_path.write_text(payload, encoding="utf-8")
        tmp_path.replace(target)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
    return target


def load_camera_profile(path: str | Path) -> CameraProfile:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Camera profile JSON root must be an object")
    return CameraProfile.from_dict(data)
