"""单帧星图识别算法统一接口协议。"""

from __future__ import annotations

from typing import Protocol, Sequence
import numpy as np

from single_star_id.core.types import CameraModel, RecognitionResult


class StarRecognizer(Protocol):
    name: str

    def identify(
        self,
        xy_px: np.ndarray,
        camera: CameraModel,
        *,
        active_mask: np.ndarray | None = None,
        pinned_indices: Sequence[int] | None = None,
        detection_s: float = 0.0,
    ) -> RecognitionResult: ...
