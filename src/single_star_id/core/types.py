"""SingleStarID 全局数据契约（无真值耦合）。"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any
import numpy as np


@dataclass(frozen=True)
class CameraModel:
    """针孔 + 可选 Brown-Conrady (ep_eq) 畸变相机模型（0-based 像素中心坐标）。"""

    width: int
    height: int
    focal_length_m: float
    pixel_size_x_m: float
    pixel_size_y_m: float
    cx_px: float
    cy_px: float
    ep1: float = 0.0
    ep2: float = 0.0
    eq1: float = 0.0
    eq2: float = 0.0

    @property
    def fx_px(self) -> float:
        return self.focal_length_m / self.pixel_size_x_m

    @property
    def fy_px(self) -> float:
        return self.focal_length_m / self.pixel_size_y_m

    @property
    def focal_length_px(self) -> float:
        return 0.5 * (self.fx_px + self.fy_px)

    @property
    def fov_diagonal_deg(self) -> float:
        half_diag_m = 0.5 * float(
            np.hypot(self.width * self.pixel_size_x_m, self.height * self.pixel_size_y_m)
        )
        return float(np.rad2deg(2.0 * np.arctan2(half_diag_m, self.focal_length_m)))

    @classmethod
    def pinhole(
        cls,
        width: int = 1280,
        height: int = 960,
        focal_length_px: float = 2000.0,
        pixel_size_m: float = 3.72e-6,
    ) -> "CameraModel":
        return cls(
            width=int(width),
            height=int(height),
            focal_length_m=float(focal_length_px) * float(pixel_size_m),
            pixel_size_x_m=float(pixel_size_m),
            pixel_size_y_m=float(pixel_size_m),
            cx_px=(width - 1) / 2.0,
            cy_px=(height - 1) / 2.0,
        )


@dataclass(frozen=True)
class CameraProfile:
    """面向实拍相机的内参配置文件（物理焦距/像元尺寸 + 可选畸变）。"""

    name: str = "Canon EOS R10 (50mm)"
    width: int = 6000
    height: int = 4000
    pixel_size_um: float = 3.72
    focal_length_mm: float = 50.0
    cx_px: float | None = None
    cy_px: float | None = None
    ep1: float = 0.0
    ep2: float = 0.0
    eq1: float = 0.0
    eq2: float = 0.0

    def __post_init__(self) -> None:
        if self.width < 16 or self.height < 16:
            raise ValueError("width and height must be >= 16")
        if not np.isfinite(self.pixel_size_um) or self.pixel_size_um <= 0:
            raise ValueError("pixel_size_um must be positive and finite")
        if not np.isfinite(self.focal_length_mm) or self.focal_length_mm <= 0:
            raise ValueError("focal_length_mm must be positive and finite")

    def resolved_cx(self) -> float:
        return (self.width - 1) / 2.0 if self.cx_px is None else float(self.cx_px)

    def resolved_cy(self) -> float:
        return (self.height - 1) / 2.0 if self.cy_px is None else float(self.cy_px)

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "width": int(self.width),
            "height": int(self.height),
            "pixel_size_um": float(self.pixel_size_um),
            "focal_length_mm": float(self.focal_length_mm),
            "cx_px": self.cx_px,
            "cy_px": self.cy_px,
            "ep1": float(self.ep1),
            "ep2": float(self.ep2),
            "eq1": float(self.eq1),
            "eq2": float(self.eq2),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "CameraProfile":
        return cls(
            name=str(data.get("name", "Custom Camera")),
            width=int(data["width"]),
            height=int(data["height"]),
            pixel_size_um=float(data["pixel_size_um"]),
            focal_length_mm=float(data["focal_length_mm"]),
            cx_px=None if data.get("cx_px") is None else float(data["cx_px"]),
            cy_px=None if data.get("cy_px") is None else float(data["cy_px"]),
            ep1=float(data.get("ep1", 0.0)),
            ep2=float(data.get("ep2", 0.0)),
            eq1=float(data.get("eq1", 0.0)),
            eq2=float(data.get("eq2", 0.0)),
        )


@dataclass(frozen=True)
class RectROI:
    """0-based 像素坐标下的矩形感兴趣区域。"""

    x0: float
    y0: float
    width: float
    height: float

    def __post_init__(self) -> None:
        if not all(np.isfinite(v) for v in (self.x0, self.y0, self.width, self.height)):
            raise ValueError("ROI coordinates must be finite")
        if self.width <= 0 or self.height <= 0:
            raise ValueError("ROI width and height must be positive")

    def clamp(self, img_width: int, img_height: int) -> "RectROI | None":
        x_start = max(0, int(np.floor(self.x0 + 0.5)))
        y_start = max(0, int(np.floor(self.y0 + 0.5)))
        x_end = min(int(img_width), int(np.ceil(self.x0 + self.width + 0.5)))
        y_end = min(int(img_height), int(np.ceil(self.y0 + self.height + 0.5)))
        if x_end <= x_start or y_end <= y_start:
            return None
        return RectROI(float(x_start), float(y_start), float(x_end - x_start), float(y_end - y_start))


@dataclass(frozen=True)
class FramePacket:
    """单帧输入图像数据包（来自单帧文件或热文件夹监听）。"""

    image: np.ndarray  # (H, W) float64
    source_path: Path | None = None
    timestamp_s: float = 0.0
    dtype_name: str = "float64"
    exif_focal_mm: float | None = None
    gray_mode: str = "green"

    @property
    def shape(self) -> tuple[int, int]:
        return int(self.image.shape[0]), int(self.image.shape[1])


@dataclass(frozen=True)
class StarCatalog:
    """星表数据结构（按星等 mags 升序排列）。"""

    ids: np.ndarray        # (N,) int64
    mags: np.ndarray       # (N,) float64
    dirs_icrf: np.ndarray  # (N, 3) float64


@dataclass(frozen=True)
class StarPairIndex:
    """按角距升序排列的无序星对索引（供两星角距二分检索）。"""

    angles_rad: np.ndarray    # (P,) float64
    pair_indices: np.ndarray  # (P, 2) int32
    star_ids: np.ndarray      # (N_idx,) int64
    star_dirs: np.ndarray     # (N_idx, 3) float64
    max_mag: float
    max_angle_rad: float


class StarState(str, Enum):
    """提取星点的交互三态。"""

    ACTIVE = "active"
    EXCLUDED = "excluded"
    PINNED = "pinned"


@dataclass(frozen=True)
class StarDetections:
    """单帧星点提取结果（按 peak_snr 降序排列）。"""

    xy_px: np.ndarray     # (N, 2) float64
    peak_snr: np.ndarray  # (N,) float64
    area_px: np.ndarray   # (N,) int64


@dataclass(frozen=True)
class ReprojectionSummary:
    """观察性全视场重投影统计（仅用于可视化核验，不作为算法门限）。"""

    star_ids: np.ndarray           # (M,) int64 落入视场的星表星号
    mags: np.ndarray               # (M,) float64
    xy_proj_px: np.ndarray         # (M, 2) float64
    inlier_det_indices: np.ndarray # (K,) int64 匹配到的检测索引
    inlier_star_ids: np.ndarray    # (K,) int64 匹配到的星号
    inlier_errors_px: np.ndarray   # (K,) float64 像素残差
    match_radius_px: float

    @property
    def inlier_count(self) -> int:
        return int(self.inlier_det_indices.size)

    @property
    def rms_px(self) -> float | None:
        if self.inlier_errors_px.size == 0:
            return None
        return float(np.sqrt(np.mean(self.inlier_errors_px ** 2)))


@dataclass
class RecognitionResult:
    """几何识别算法统一标准化输出。"""

    algo_name: str
    accepted: bool
    R_est: np.ndarray | None = None
    matched_star_ids: np.ndarray | None = None
    timings_s: dict[str, float] = field(default_factory=dict)
    diagnostics: dict[str, Any] = field(default_factory=dict)
    reprojection: ReprojectionSummary | None = None
