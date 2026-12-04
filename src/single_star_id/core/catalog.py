"""星表与星对角距索引加载、构建与合成星表生成。"""

from __future__ import annotations

from pathlib import Path
import numpy as np
import scipy.io
from .types import StarCatalog, StarPairIndex


def load_mat_catalog(path: str | Path) -> StarCatalog:
    """加载 MATLAB 星表（如 hip_vmag7.5_vi_blackbody_700_1100nm.mat）。"""
    mat = scipy.io.loadmat(str(path), squeeze_me=True, struct_as_record=False)
    cat = mat["catalog"]
    ids = np.asarray(cat.id, dtype=np.int64).ravel()
    mags = np.asarray(cat.mag, dtype=np.float64).ravel()
    dirs = np.asarray(cat.dir_icrf, dtype=np.float64)

    order = np.argsort(mags, kind="mergesort")
    dirs_sorted = dirs[order]
    dirs_sorted /= np.linalg.norm(dirs_sorted, axis=1, keepdims=True)
    return StarCatalog(ids=ids[order], mags=mags[order], dirs_icrf=dirs_sorted)


def load_mat_pair_index(path: str | Path) -> StarPairIndex:
    """加载 MATLAB 预构建星对角距索引（1-based 索引自动转为 0-based）。"""
    mat = scipy.io.loadmat(str(path), squeeze_me=True, struct_as_record=False)
    idx = mat["pair_angle_index"]
    angles = np.asarray(idx.pair_angle_rad, dtype=np.float64).ravel()
    pairs = np.asarray(idx.pair_star_idx, dtype=np.int32) - 1
    star_ids = np.asarray(idx.star_id, dtype=np.int64).ravel()
    star_dirs = np.asarray(idx.star_dir_icrf, dtype=np.float64)
    max_mag = float(idx.build_params.catalog_max_mag)
    max_angle = float(idx.build_params.max_pair_angle_rad)

    order = np.argsort(angles, kind="mergesort")
    return StarPairIndex(
        angles_rad=angles[order],
        pair_indices=pairs[order],
        star_ids=star_ids,
        star_dirs=star_dirs,
        max_mag=max_mag,
        max_angle_rad=max_angle,
    )


def build_pair_angle_index(
    catalog: StarCatalog,
    max_mag: float = 5.5,
    max_angle_deg: float = 30.0,
) -> StarPairIndex:
    """从星表构建按角距升序排列的无序星对索引。"""
    mask = catalog.mags <= max_mag
    star_ids = catalog.ids[mask]
    star_dirs = catalog.dirs_icrf[mask]
    max_angle_rad = float(np.deg2rad(max_angle_deg))
    cos_thresh = np.cos(max_angle_rad)

    n = star_dirs.shape[0]
    pair_i_list: list[np.ndarray] = []
    pair_j_list: list[np.ndarray] = []
    angle_list: list[np.ndarray] = []

    for i in range(n - 1):
        dots = star_dirs[i + 1 :] @ star_dirs[i]
        hits = np.flatnonzero(dots >= cos_thresh)
        if hits.size == 0:
            continue
        j_idx = i + 1 + hits
        cross_norm = np.linalg.norm(np.cross(star_dirs[i], star_dirs[j_idx]), axis=1)
        angles = np.arctan2(cross_norm, dots[hits])
        valid = angles <= max_angle_rad
        if np.any(valid):
            pair_i_list.append(np.full(int(np.sum(valid)), i, dtype=np.int32))
            pair_j_list.append(j_idx[valid].astype(np.int32))
            angle_list.append(angles[valid])

    if not angle_list:
        return StarPairIndex(
            angles_rad=np.empty(0, dtype=np.float64),
            pair_indices=np.empty((0, 2), dtype=np.int32),
            star_ids=star_ids,
            star_dirs=star_dirs,
            max_mag=max_mag,
            max_angle_rad=max_angle_rad,
        )

    angles_all = np.concatenate(angle_list)
    pairs_all = np.column_stack([np.concatenate(pair_i_list), np.concatenate(pair_j_list)])
    order = np.argsort(angles_all, kind="mergesort")
    return StarPairIndex(
        angles_rad=angles_all[order],
        pair_indices=pairs_all[order],
        star_ids=star_ids,
        star_dirs=star_dirs,
        max_mag=max_mag,
        max_angle_rad=max_angle_rad,
    )


def generate_synthetic_catalog(
    num_stars: int = 4000,
    min_mag: float = 0.5,
    max_mag: float = 7.5,
    seed: int = 0,
) -> StarCatalog:
    """生成均匀全天球合成星表（用于无外部星表时的快速测试）。"""
    rng = np.random.default_rng(seed)
    vecs = rng.normal(size=(num_stars, 3))
    vecs /= np.linalg.norm(vecs, axis=1, keepdims=True)
    u = rng.uniform(0.0, 1.0, size=num_stars)
    alpha = 0.45 * np.log(10.0)
    mags = np.log(np.exp(alpha * min_mag) + u * (np.exp(alpha * max_mag) - np.exp(alpha * min_mag))) / alpha
    ids = np.arange(1, num_stars + 1, dtype=np.int64)
    order = np.argsort(mags, kind="mergesort")
    return StarCatalog(ids=ids[order], mags=mags[order], dirs_icrf=vecs[order])
