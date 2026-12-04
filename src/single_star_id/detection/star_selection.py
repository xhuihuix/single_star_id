"""星点三态交互筛选管理器（ACTIVE / EXCLUDED / PINNED）。"""

from __future__ import annotations

import numpy as np
from single_star_id.core.types import StarDetections, StarState


class StarSelectionManager:
    """管理提取后星点的可用、剔除与锁定状态。"""

    def __init__(self, count: int = 0) -> None:
        self._states: list[StarState] = [StarState.ACTIVE] * max(0, int(count))

    @classmethod
    def from_detections(cls, detections: StarDetections | None) -> "StarSelectionManager":
        count = 0 if detections is None else int(detections.xy_px.shape[0])
        return cls(count)

    @property
    def count(self) -> int:
        return len(self._states)

    @property
    def states(self) -> list[StarState]:
        return list(self._states)

    def get_state(self, index: int) -> StarState:
        return self._states[index]

    def set_state(self, index: int, state: StarState) -> None:
        self._states[index] = StarState(state)

    def toggle_exclude(self, index: int) -> StarState:
        """在 ACTIVE/PINNED 与 EXCLUDED 之间切换（对应左键点掉假星）。"""
        cur = self._states[index]
        nxt = StarState.ACTIVE if cur == StarState.EXCLUDED else StarState.EXCLUDED
        self._states[index] = nxt
        return nxt

    def toggle_pin(self, index: int) -> StarState:
        """在 PINNED 与 ACTIVE 之间切换（对应 Ctrl+左键指定识别星点）。"""
        cur = self._states[index]
        nxt = StarState.ACTIVE if cur == StarState.PINNED else StarState.PINNED
        self._states[index] = nxt
        return nxt

    def reset_all(self) -> None:
        self._states = [StarState.ACTIVE] * len(self._states)

    def active_mask(self) -> np.ndarray:
        """返回布尔掩码：ACTIVE 与 PINNED 均为 True，EXCLUDED 为 False。"""
        return np.array([s != StarState.EXCLUDED for s in self._states], dtype=bool)

    def pinned_indices(self) -> list[int]:
        return [i for i, s in enumerate(self._states) if s == StarState.PINNED]

    def counts_summary(self) -> tuple[int, int, int]:
        """返回 (active_count, pinned_count, excluded_count)。"""
        active = sum(1 for s in self._states if s == StarState.ACTIVE)
        pinned = sum(1 for s in self._states if s == StarState.PINNED)
        excluded = sum(1 for s in self._states if s == StarState.EXCLUDED)
        return active, pinned, excluded
