"""单帧星点提取（13x13 局部方环背景估计 + 矩形 ROI 局部裁剪加速）。"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path
import time
import numpy as np

from single_star_id.core.types import RectROI, StarDetections

_RING_HALF = 6


@dataclass(frozen=True)
class DetectionConfig:
    """星点提取参数。"""

    threshold_snr: float = 4.0
    min_area_px: int = 2

    def __post_init__(self) -> None:
        if not np.isfinite(self.threshold_snr) or self.threshold_snr <= 0:
            raise ValueError("threshold_snr must be positive and finite")
        if not isinstance(self.min_area_px, (int, np.integer)) or self.min_area_px < 1:
            raise ValueError("min_area_px must be an integer >= 1")


@dataclass(frozen=True)
class SingleFrameDetectionResult:
    """单帧（全图或矩形 ROI 内）星点提取结果。"""

    image_shape: tuple[int, int]
    roi: RectROI | None
    threshold_snr: float
    min_area_px: int
    detections: StarDetections
    elapsed_s: float

    @property
    def count(self) -> int:
        return int(self.detections.xy_px.shape[0])


def detect_stars(
    image: np.ndarray,
    valid_mask: np.ndarray | None = None,
    *,
    cfg: DetectionConfig | None = None,
) -> StarDetections:
    """用 13x13 方环估计局部背景与噪声，返回按峰值 SNR 降序排列的星点候选。"""
    from scipy import ndimage

    dcfg = DetectionConfig() if cfg is None else cfg
    arr = np.asarray(image, dtype=np.float64)
    valid = np.isfinite(arr)
    if valid_mask is not None:
        valid &= valid_mask

    ring = np.ones((13, 13), dtype=np.float64)
    ring[2:-2, 2:-2] = 0.0
    signal = np.where(valid, arr, 0.0)
    # The binary mask contributes at most 88 samples to each ring.
    count = ndimage.correlate(valid, ring, output=np.uint8, mode="constant")
    valid &= count >= ring.sum() / 2.0
    np.maximum(count, 1, out=count)
    background = ndimage.correlate(signal, ring, mode="constant")
    np.divide(background, count, out=background)
    variance = ndimage.correlate(signal**2, ring, mode="constant")
    np.divide(variance, count, out=variance)
    del count

    np.subtract(signal, background, out=signal)
    np.square(background, out=background)
    np.subtract(variance, background, out=variance)
    del background
    np.maximum(variance, 1e-12, out=variance)
    np.sqrt(variance, out=variance)
    snr = np.divide(signal, variance, out=variance)
    del variance

    mask = valid
    mask &= snr >= dcfg.threshold_snr
    labels, num_labels = ndimage.label(mask, structure=np.ones((3, 3), dtype=np.int32))
    if num_labels == 0:
        return StarDetections(np.empty((0, 2)), np.empty(0), np.empty(0, dtype=np.int64))

    foreground = labels[mask]
    areas = np.bincount(foreground, minlength=num_labels + 1)
    indices = np.flatnonzero(areas >= dcfg.min_area_px)
    if indices.size == 0:
        return StarDetections(np.empty((0, 2)), np.empty(0), np.empty(0, dtype=np.int64))

    # Boolean indexing and flatnonzero both visit the foreground in row order.
    positions = np.flatnonzero(mask)
    weights = signal[mask]
    peaks = np.full(num_labels + 1, -np.inf)
    np.maximum.at(peaks, foreground, snr[mask])
    del labels, signal, snr

    width = mask.shape[1]
    total_weight = np.bincount(foreground, weights=weights, minlength=num_labels + 1)[indices]
    x = np.bincount(foreground, weights=weights * (positions % width), minlength=num_labels + 1)[indices]
    y = np.bincount(foreground, weights=weights * (positions // width), minlength=num_labels + 1)[indices]
    xy = np.column_stack((x / total_weight, y / total_weight))
    peak_snr = peaks[indices]
    order = np.argsort(-peak_snr, kind="stable")
    return StarDetections(
        xy_px=np.ascontiguousarray(xy[order], dtype=np.float64),
        peak_snr=np.ascontiguousarray(peak_snr[order], dtype=np.float64),
        area_px=np.ascontiguousarray(areas[indices[order]], dtype=np.int64),
    )


def extract_stars_in_roi(
    image: np.ndarray,
    *,
    roi: RectROI | None = None,
    cfg: DetectionConfig | None = None,
) -> SingleFrameDetectionResult:
    """在全图或矩形 ROI 内提取星点；ROI 模式只裁剪局部子图以加速大图处理。"""
    dcfg = DetectionConfig() if cfg is None else cfg
    arr = np.asarray(image, dtype=np.float64)
    if arr.ndim != 2:
        raise ValueError("image must be a 2D array")
    h, w = arr.shape
    t0 = time.perf_counter()

    if roi is None:
        detections = detect_stars(arr, cfg=dcfg)
        return SingleFrameDetectionResult(
            image_shape=(h, w),
            roi=None,
            threshold_snr=dcfg.threshold_snr,
            min_area_px=dcfg.min_area_px,
            detections=detections,
            elapsed_s=time.perf_counter() - t0,
        )

    clamped = roi.clamp(w, h)
    if clamped is None:
        empty = StarDetections(np.empty((0, 2)), np.empty(0), np.empty(0, dtype=np.int64))
        return SingleFrameDetectionResult(
            image_shape=(h, w),
            roi=roi,
            threshold_snr=dcfg.threshold_snr,
            min_area_px=dcfg.min_area_px,
            detections=empty,
            elapsed_s=time.perf_counter() - t0,
        )

    rx0 = int(clamped.x0)
    ry0 = int(clamped.y0)
    rx1 = rx0 + int(clamped.width)
    ry1 = ry0 + int(clamped.height)

    px0 = max(0, rx0 - _RING_HALF)
    py0 = max(0, ry0 - _RING_HALF)
    px1 = min(w, rx1 + _RING_HALF)
    py1 = min(h, ry1 + _RING_HALF)

    patch = arr[py0:py1, px0:px1]
    mask = np.zeros(patch.shape, dtype=bool)
    mask[ry0 - py0 : ry1 - py0, rx0 - px0 : rx1 - px0] = True

    local_det = detect_stars(patch, valid_mask=mask, cfg=dcfg)
    if local_det.xy_px.shape[0] > 0:
        global_xy = local_det.xy_px + np.array([float(px0), float(py0)], dtype=np.float64)
    else:
        global_xy = local_det.xy_px

    detections = StarDetections(
        xy_px=global_xy,
        peak_snr=local_det.peak_snr,
        area_px=local_det.area_px,
    )
    return SingleFrameDetectionResult(
        image_shape=(h, w),
        roi=clamped,
        threshold_snr=dcfg.threshold_snr,
        min_area_px=dcfg.min_area_px,
        detections=detections,
        elapsed_s=time.perf_counter() - t0,
    )


def write_detections_csv(
    result: SingleFrameDetectionResult,
    path: str | Path,
    states: list[str] | None = None,
) -> None:
    """导出星点提取结果 CSV（编号 1-based，像素坐标 0-based）。"""
    with Path(path).open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow([
            "rank", "state", "x_px", "y_px", "peak_snr", "area_px",
            "threshold_snr", "min_area_px",
        ])
        det = result.detections
        for idx, (xy, peak, area) in enumerate(
            zip(det.xy_px, det.peak_snr, det.area_px, strict=True)
        ):
            state_str = "active" if states is None else states[idx]
            writer.writerow([
                idx + 1, state_str, float(xy[0]), float(xy[1]),
                float(peak), int(area), result.threshold_snr, result.min_area_px,
            ])
