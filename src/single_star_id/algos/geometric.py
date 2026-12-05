"""Triangle / Pyramid 单帧几何识别（支持星点过滤、手动锁定与观察性全视场重投影）。"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from itertools import combinations
from math import comb
import time
from typing import Sequence
import numpy as np

from single_star_id.core.camera import pixels_to_unit_rays, project_unit_rays
from single_star_id.core.geometry import angular_separation, solve_wahba
from single_star_id.core.types import (
    CameraModel,
    RecognitionResult,
    ReprojectionSummary,
    StarCatalog,
    StarPairIndex,
)


@dataclass(frozen=True)
class GeometricConfig:
    """几何识别配置参数。"""

    angle_tolerance_deg: float = 0.03
    max_stars: int = 50       # 0 = 不限制参与搜索的星点数
    max_patterns: int = 0     # 0 = 不限制尝试的观测组合数

    def __post_init__(self) -> None:
        if not np.isfinite(self.angle_tolerance_deg) or self.angle_tolerance_deg <= 0:
            raise ValueError("angle_tolerance_deg must be positive and finite")
        for name in ("max_stars", "max_patterns"):
            val = getattr(self, name)
            if not isinstance(val, (int, np.integer)) or val < 0:
                raise ValueError(f"{name} must be an integer >= 0")


class _GeometricRecognizer:
    pattern_size = 3
    name = "Triangle"

    def __init__(self, pair_index: StarPairIndex, *, cfg: GeometricConfig | None = None) -> None:
        self.pair_index = pair_index
        self.cfg = cfg or GeometricConfig()

    def identify(
        self,
        xy_px: np.ndarray,
        camera: CameraModel,
        *,
        active_mask: np.ndarray | None = None,
        pinned_indices: Sequence[int] | None = None,
        detection_s: float = 0.0,
    ) -> RecognitionResult:
        t0 = time.perf_counter()
        xy = np.asarray(xy_px, dtype=np.float64)
        if xy.ndim != 2 or xy.shape[1] != 2 or not np.all(np.isfinite(xy)):
            raise ValueError("xy_px must be finite (N, 2) coordinates")

        total_det = int(xy.shape[0])
        if active_mask is None:
            mask = np.ones(total_det, dtype=bool)
        else:
            mask = np.asarray(active_mask, dtype=bool)
            if mask.shape != (total_det,):
                raise ValueError("active_mask must have shape (N,)")

        pinned: list[int] = []
        seen_pin: set[int] = set()
        if pinned_indices is not None:
            for idx_raw in pinned_indices:
                idx_val = int(idx_raw)
                if not 0 <= idx_val < total_det:
                    raise IndexError(f"pinned index out of range: {idx_val}")
                if idx_val not in seen_pin:
                    seen_pin.add(idx_val)
                    pinned.append(idx_val)

        active_pool = [i for i in range(total_det) if mask[i] and i not in seen_pin]
        if self.cfg.max_stars > 0:
            active_pool = active_pool[: max(0, self.cfg.max_stars - len(pinned))]

        m = self.pattern_size
        if len(pinned) >= m:
            candidate_total = comb(len(pinned), m)
            effective_input = len(pinned)
        elif len(pinned) > 0:
            need = m - len(pinned)
            candidate_total = comb(len(active_pool), need) if len(active_pool) >= need else 0
            effective_input = len(pinned) + len(active_pool)
        else:
            candidate_total = comb(len(active_pool), m) if len(active_pool) >= m else 0
            effective_input = len(active_pool)

        idx = self.pair_index
        tol = float(np.deg2rad(self.cfg.angle_tolerance_deg))
        diag: dict = dict(
            detected_count=total_det,
            input_count=effective_input,
            pinned_count=len(pinned),
            excluded_count=int(np.sum(~mask)),
            pattern_size=m,
            patterns_tested=0,
            ambiguous_patterns=0,
            patterns_total=candidate_total,
            max_patterns=self.cfg.max_patterns,
            index_max_mag=idx.max_mag,
            index_max_angle_deg=float(np.rad2deg(idx.max_angle_rad)),
            index_limited_patterns=0,
            termination="insufficient_points",
            matched_detection_indices=np.empty(0, dtype=int),
            matched_residuals_deg=np.empty(0, dtype=np.float64),
            max_pair_residual_deg=None,
        )

        def finish(R: np.ndarray | None = None, stars: np.ndarray | None = None) -> RecognitionResult:
            dt = time.perf_counter() - t0
            return RecognitionResult(
                algo_name=self.name,
                accepted=R is not None,
                R_est=R,
                matched_star_ids=None if stars is None else idx.star_ids[stars].copy(),
                timings_s=dict(detection_s=float(detection_s), match_s=dt, total_s=float(detection_s) + dt),
                diagnostics=diag,
            )

        if candidate_total == 0:
            return finish()

        rays = pixels_to_unit_rays(xy, camera)
        # Keep the mapped storage and avoid constructing a memmap for each row.
        pair_indices = np.asarray(idx.pair_indices)

        @lru_cache(maxsize=4096)
        def edge(i: int, j: int) -> tuple[float, int, int]:
            angle = float(angular_separation(rays[i], rays[j]))
            lo = int(np.searchsorted(idx.angles_rad, angle - tol, side="left"))
            hi = int(np.searchsorted(idx.angles_rad, angle + tol, side="right"))
            return angle, lo, hi

        @lru_cache(maxsize=128)
        def neighbors(i: int, j: int) -> dict[int, set[int]]:
            _, lo, hi = edge(i, j)
            adj: dict[int, set[int]] = {}
            for a, b in pair_indices[lo:hi]:
                ia, ib = int(a), int(b)
                adj.setdefault(ia, set()).add(ib)
                adj.setdefault(ib, set()).add(ia)
            return adj

        def assignments(pattern: tuple[int, ...]):
            edges = list(combinations(pattern, 2))
            bounds = {p: edge(min(p), max(p)) for p in edges}
            if any(a - tol > idx.max_angle_rad for a, _, _ in bounds.values()):
                diag["index_limited_patterns"] += 1
                return
            if any(hi == lo for _, lo, hi in bounds.values()):
                return
            p, q = min(edges, key=lambda e: bounds[e][2] - bounds[e][1])
            order = [p, q] + [i for i in pattern if i not in (p, q)]
            _, lo, hi = bounds[(p, q)]
            maps = {
                (a, b): neighbors(min(a, b), max(a, b))
                for a, b in combinations(order, 2)
                if (a, b) != (p, q)
            }

            def extend(stars: list[int]):
                if len(stars) == m:
                    yield np.asarray([stars[order.index(i)] for i in pattern], dtype=int)
                    return
                nxt = order[len(stars)]
                sets = [maps[(o, nxt)].get(s, set()) for o, s in zip(order, stars)]
                for s in sorted(set.intersection(*sets).difference(stars)):
                    yield from extend(stars + [s])

            for a, b in pair_indices[lo:hi]:
                yield from extend([int(a), int(b)])
                yield from extend([int(b), int(a)])

        def iter_patterns():
            if len(pinned) >= m:
                yield from combinations(pinned, m)
            elif len(pinned) > 0:
                need = m - len(pinned)
                for extra in combinations(active_pool, need):
                    yield tuple(pinned) + extra
            else:
                for last in range(m - 1, len(active_pool)):
                    for prefix in combinations(range(last), m - 1):
                        yield tuple(active_pool[i] for i in (*prefix, last))

        for pattern in iter_patterns():
            if self.cfg.max_patterns and diag["patterns_tested"] >= self.cfg.max_patterns:
                diag["termination"] = "pattern_limit"
                return finish()

            diag["patterns_tested"] += 1
            b = rays[list(pattern)]
            if any(edge(min(i, j), max(i, j))[0] <= 1e-8 for i, j in combinations(pattern, 2)):
                continue

            unique = None
            for stars in assignments(pattern):
                r = idx.star_dirs[stars]
                R = solve_wahba(b, r)
                residuals = angular_separation(b, r @ R.T)
                if np.any(residuals > tol):
                    continue
                if unique is not None:
                    diag["ambiguous_patterns"] += 1
                    unique = None
                    break
                unique = (R, stars, residuals)

            if unique is not None:
                R, stars, residuals = unique
                diag["termination"] = "unique_pattern"
                diag["matched_detection_indices"] = np.array(pattern, dtype=int)
                diag["matched_residuals_deg"] = np.rad2deg(residuals)
                diag["max_pair_residual_deg"] = float(
                    np.rad2deg(
                        max(
                            abs(
                                float(angular_separation(b[i], b[j]))
                                - float(angular_separation(idx.star_dirs[stars[i]], idx.star_dirs[stars[j]]))
                            )
                            for i, j in combinations(range(m), 2)
                        )
                    )
                )
                return finish(R, stars)

        diag["termination"] = "no_unique_pattern"
        return finish()


class TriangleRecognizer(_GeometricRecognizer):
    """三星三角形几何识别算法（3 条角距约束）。"""

    pattern_size = 3
    name = "Triangle"


class PyramidRecognizer(_GeometricRecognizer):
    """四星金字塔几何识别算法（6 条角距约束）。"""

    pattern_size = 4
    name = "Pyramid"


def compute_reprojection_summary(
    R_est: np.ndarray,
    catalog: StarCatalog,
    camera: CameraModel,
    xy_px: np.ndarray,
    *,
    active_mask: np.ndarray | None = None,
    max_mag: float | None = None,
    match_radius_px: float = 5.0,
) -> ReprojectionSummary:
    """观察性全视场重投影：将星表恒星投影到图像并与检测点做最近邻匹配统计。"""
    from scipy.spatial.distance import cdist

    if max_mag is not None:
        cat_mask = catalog.mags <= float(max_mag)
        cat_ids = catalog.ids[cat_mask]
        cat_mags = catalog.mags[cat_mask]
        cat_dirs = catalog.dirs_icrf[cat_mask]
    else:
        cat_ids = catalog.ids
        cat_mags = catalog.mags
        cat_dirs = catalog.dirs_icrf

    xy_proj, on_sensor, _ = project_unit_rays(cat_dirs @ R_est.T, camera)
    fov_ids = cat_ids[on_sensor]
    fov_mags = cat_mags[on_sensor]
    fov_xy = xy_proj[on_sensor]

    det_xy = np.asarray(xy_px, dtype=np.float64)
    if det_xy.size == 0 or fov_xy.size == 0:
        return ReprojectionSummary(
            star_ids=fov_ids,
            mags=fov_mags,
            xy_proj_px=fov_xy,
            inlier_det_indices=np.empty(0, dtype=np.int64),
            inlier_star_ids=np.empty(0, dtype=np.int64),
            inlier_errors_px=np.empty(0, dtype=np.float64),
            match_radius_px=float(match_radius_px),
        )

    if active_mask is None:
        det_indices = np.arange(det_xy.shape[0], dtype=np.int64)
    else:
        det_indices = np.flatnonzero(np.asarray(active_mask, dtype=bool))

    if det_indices.size == 0:
        return ReprojectionSummary(
            star_ids=fov_ids,
            mags=fov_mags,
            xy_proj_px=fov_xy,
            inlier_det_indices=np.empty(0, dtype=np.int64),
            inlier_star_ids=np.empty(0, dtype=np.int64),
            inlier_errors_px=np.empty(0, dtype=np.float64),
            match_radius_px=float(match_radius_px),
        )

    dists = cdist(det_xy[det_indices], fov_xy)
    row_idx, col_idx = np.nonzero(dists <= float(match_radius_px))
    order = np.argsort(dists[row_idx, col_idx], kind="stable")

    used_det: set[int] = set()
    used_cat: set[int] = set()
    matched_det: list[int] = []
    matched_star: list[int] = []
    matched_err: list[float] = []

    for k in order:
        r, c = int(row_idx[k]), int(col_idx[k])
        if r in used_det or c in used_cat:
            continue
        used_det.add(r)
        used_cat.add(c)
        matched_det.append(int(det_indices[r]))
        matched_star.append(int(fov_ids[c]))
        matched_err.append(float(dists[r, c]))

    return ReprojectionSummary(
        star_ids=fov_ids,
        mags=fov_mags,
        xy_proj_px=fov_xy,
        inlier_det_indices=np.asarray(matched_det, dtype=np.int64),
        inlier_star_ids=np.asarray(matched_star, dtype=np.int64),
        inlier_errors_px=np.asarray(matched_err, dtype=np.float64),
        match_radius_px=float(match_radius_px),
    )
