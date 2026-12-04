"""矩形 ROI 星点提取、三态交互筛选管理与 CSV 导出。"""

from .extractor import (
    DetectionConfig,
    SingleFrameDetectionResult,
    detect_stars,
    extract_stars_in_roi,
    write_detections_csv,
)
from .star_selection import StarSelectionManager

__all__ = [
    "DetectionConfig",
    "SingleFrameDetectionResult",
    "StarSelectionManager",
    "detect_stars",
    "extract_stars_in_roi",
    "write_detections_csv",
]
