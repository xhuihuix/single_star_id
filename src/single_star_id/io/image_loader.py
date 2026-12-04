"""单帧图像加载、RGB 转灰度策略与 EXIF 焦距解析。"""

from __future__ import annotations

from pathlib import Path
import time
import numpy as np
from PIL import Image, ExifTags

from single_star_id.core.types import FramePacket

SUPPORTED_IMAGE_EXTENSIONS = frozenset({".tif", ".tiff", ".png", ".jpg", ".jpeg"})
GRAY_MODES = ("green", "luminance", "red", "blue")


def _extract_exif_focal_mm(pil_img: Image.Image) -> float | None:
    try:
        exif = pil_img.getexif()
        if not exif:
            return None
        for tag_id, value in exif.items():
            if ExifTags.TAGS.get(tag_id) == "FocalLength":
                if hasattr(value, "numerator") and hasattr(value, "denominator"):
                    return float(value.numerator) / max(float(value.denominator), 1e-12)
                if isinstance(value, tuple) and len(value) == 2 and value[1]:
                    return float(value[0]) / float(value[1])
                return float(value)
    except Exception:
        return None
    return None


def _to_grayscale(arr: np.ndarray, gray_mode: str) -> np.ndarray:
    if arr.ndim == 2:
        return arr.astype(np.float64, copy=False)
    if arr.ndim == 3:
        channels = arr.shape[2]
        if channels == 1:
            return arr[:, :, 0].astype(np.float64, copy=False)
        rgb = arr[:, :, :3].astype(np.float64, copy=False)
        if gray_mode == "green":
            return rgb[:, :, 1]
        if gray_mode == "luminance":
            return 0.299 * rgb[:, :, 0] + 0.587 * rgb[:, :, 1] + 0.114 * rgb[:, :, 2]
        if gray_mode == "red":
            return rgb[:, :, 0]
        if gray_mode == "blue":
            return rgb[:, :, 2]
        raise ValueError(f"Unsupported gray_mode: {gray_mode}")
    raise ValueError(f"Unsupported image ndim={arr.ndim}")


def load_image_file(
    path: str | Path,
    *,
    gray_mode: str = "green",
) -> FramePacket:
    """读取单帧图像（支持 8/16-bit TIFF、PNG、JPG）并返回标准 FramePacket。"""
    if gray_mode not in GRAY_MODES:
        raise ValueError(f"gray_mode must be one of {GRAY_MODES}")
    file_path = Path(path)
    if not file_path.is_file():
        raise FileNotFoundError(f"Image file not found: {file_path}")

    suffix = file_path.suffix.lower()
    if suffix not in SUPPORTED_IMAGE_EXTENSIONS:
        raise ValueError(f"Unsupported image extension: {suffix}")

    exif_focal_mm: float | None = None
    raw_arr: np.ndarray

    if suffix in (".tif", ".tiff"):
        try:
            import tifffile

            raw_arr = tifffile.imread(str(file_path))
        except ImportError:
            with Image.open(file_path) as im:
                exif_focal_mm = _extract_exif_focal_mm(im)
                raw_arr = np.asarray(im)
    else:
        with Image.open(file_path) as im:
            exif_focal_mm = _extract_exif_focal_mm(im)
            raw_arr = np.asarray(im)

    dtype_name = str(raw_arr.dtype)
    gray = np.ascontiguousarray(_to_grayscale(raw_arr, gray_mode), dtype=np.float64)
    mtime_s = float(file_path.stat().st_mtime) if file_path.exists() else time.time()
    return FramePacket(
        image=gray,
        source_path=file_path,
        timestamp_s=mtime_s,
        dtype_name=dtype_name,
        exif_focal_mm=exif_focal_mm,
        gray_mode=gray_mode,
    )
