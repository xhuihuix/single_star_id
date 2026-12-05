"""星表与星对角距索引加载、构建与合成星表生成。"""

from __future__ import annotations

import json
import math
import os
from pathlib import Path
import struct
from typing import Any, BinaryIO

import numpy as np
from .types import StarCatalog, StarPairIndex


_PREFIX = struct.Struct("<8sQ")
_ALIGNMENT = 64
_FORMATS = {b"SCAT0001": "star_catalog", b"SIDX0001": "star_pair_index"}
_DTYPES = {
    "int32": np.dtype("<i4"),
    "int64": np.dtype("<i8"),
    "float32": np.dtype("<f4"),
    "float64": np.dtype("<f8"),
}
_CATALOG_FIELDS = {"id": "int64", "mag": "float64", "dir_icrf": "float64"}
_INDEX_FIELDS = {
    "pair_angle_rad": "float64",
    "pair_star_idx": "int32",
    "star_id": "int64",
    "star_dir_icrf": "float64",
}


def _read_binary_header(
    file: BinaryIO, file_size: int, expected_magic: bytes | None = None
) -> dict[str, Any]:
    prefix = file.read(_PREFIX.size)
    if len(prefix) != _PREFIX.size:
        raise ValueError("Truncated binary catalog prefix")
    magic, header_size = _PREFIX.unpack(prefix)
    if magic not in _FORMATS or (expected_magic is not None and magic != expected_magic):
        raise ValueError(f"Invalid binary catalog magic: {magic!r}")
    if header_size > file_size - _PREFIX.size:
        raise ValueError("Truncated binary catalog JSON header")
    header = json.loads(file.read(header_size).decode("utf-8"))
    if not isinstance(header, dict) or header.get("format") != _FORMATS[magic]:
        raise ValueError(f"Invalid binary catalog format for {magic!r}")
    if header.get("version", 1) != 1 or header.get("endianness", "little") != "little":
        raise ValueError("Expected a v1 little-endian binary catalog")
    return header


def _pair_build_params(header: dict[str, Any]) -> tuple[float, float]:
    params = header.get("build_params")
    if not isinstance(params, dict) or type(params.get("index_base")) is not int or params["index_base"] != 0:
        raise ValueError("Binary pair index requires build_params.index_base = 0")
    max_mag = params.get("catalog_max_mag")
    max_angle = params.get("max_pair_angle_rad")
    if any(type(value) not in (int, float) or not math.isfinite(value) for value in (max_mag, max_angle)):
        raise ValueError("Invalid binary pair index magnitude or angle")
    return float(max_mag), float(max_angle)


def inspect_catalog_header(path: str | Path) -> dict[str, Any]:
    """读取并解析 .scat/.sidx 的文件头，不读取填充或张量数据。"""
    with Path(path).open("rb", buffering=0) as file:
        header = _read_binary_header(file, os.fstat(file.fileno()).st_size)
    if header["format"] == "star_pair_index":
        _pair_build_params(header)
    return header


def _tensor_layout(
    header: dict[str, Any], data_start: int, file_size: int, fields: dict[str, str]
) -> dict[str, tuple[np.dtype, tuple[int, ...], int, int]]:
    tensors = header.get("tensors")
    if not isinstance(tensors, dict):
        raise ValueError("Missing binary catalog tensors")
    layout = {}
    spans = []
    for name, spec in tensors.items():
        if not isinstance(spec, dict):
            raise ValueError(f"Invalid tensor descriptor: {name}")
        dtype_name = spec.get("dtype")
        if not isinstance(dtype_name, str) or dtype_name not in _DTYPES:
            raise ValueError(f"Invalid tensor dtype: {name}")
        dtype = _DTYPES[dtype_name]
        shape = spec.get("shape")
        if not isinstance(shape, list) or any(type(dim) is not int or dim < 0 for dim in shape):
            raise ValueError(f"Invalid tensor shape: {name}")
        offset, nbytes = spec.get("offset"), spec.get("nbytes")
        if type(nbytes) is not int or nbytes != math.prod(shape) * dtype.itemsize:
            raise ValueError(f"Invalid tensor nbytes: {name}")
        if type(offset) is not int or offset < data_start or offset % _ALIGNMENT or offset + nbytes > file_size:
            raise ValueError(f"Invalid tensor offset or truncated data: {name}")
        if nbytes:
            spans.append((offset, offset + nbytes))
        layout[name] = (dtype, tuple(shape), offset, nbytes)

    end = data_start
    for start, stop in sorted(spans):
        if start < end:
            raise ValueError("Overlapping binary catalog tensors")
        end = stop
    if max((offset + nbytes for _, _, offset, nbytes in layout.values()), default=end) != file_size:
        raise ValueError("Binary catalog file length does not match tensor layout")

    for name, dtype_name in fields.items():
        if name not in layout or layout[name][0] != _DTYPES[dtype_name]:
            raise ValueError(f"Missing tensor or incorrect dtype: {name}")
    return layout


def _load_binary(
    path: str | Path, magic: bytes, fields: dict[str, str], mmap: bool
) -> tuple[dict[str, Any], dict[str, np.ndarray]]:
    with Path(path).open("rb") as file:
        file_size = os.fstat(file.fileno()).st_size
        header = _read_binary_header(file, file_size, magic)
        data_start = (file.tell() + _ALIGNMENT - 1) // _ALIGNMENT * _ALIGNMENT
        layout = _tensor_layout(header, data_start, file_size, fields)
        arrays = {}
        for name in fields:
            dtype, shape, offset, nbytes = layout[name]
            if mmap and nbytes:
                arrays[name] = np.memmap(file, dtype=dtype, mode="r", offset=offset, shape=shape)
            else:
                file.seek(offset)
                data = file.read(nbytes)
                if len(data) != nbytes:
                    raise ValueError(f"Truncated binary catalog tensor: {name}")
                arrays[name] = np.frombuffer(data, dtype=dtype).reshape(shape)
    return header, arrays


def load_binary_catalog(path: str | Path, *, mmap: bool = True) -> StarCatalog:
    """加载保留原始星等顺序和归一化方向的 v1 二进制星表。"""
    _, arrays = _load_binary(path, b"SCAT0001", _CATALOG_FIELDS, mmap)
    ids, mags, dirs = (arrays[name] for name in _CATALOG_FIELDS)
    if ids.ndim != 1 or mags.shape != ids.shape or dirs.shape != (ids.size, 3):
        raise ValueError("Invalid binary star catalog tensor shapes")
    return StarCatalog(ids=ids, mags=mags, dirs_icrf=dirs)


def load_binary_pair_index(path: str | Path, *, mmap: bool = True) -> StarPairIndex:
    """加载已排序且使用 0-based 索引的 v1 二进制星对角距库。"""
    header, arrays = _load_binary(path, b"SIDX0001", _INDEX_FIELDS, mmap)
    angles, pairs, ids, dirs = (arrays[name] for name in _INDEX_FIELDS)
    if angles.ndim != 1 or pairs.shape != (angles.size, 2) or ids.ndim != 1 or dirs.shape != (ids.size, 3):
        raise ValueError("Invalid binary pair index tensor shapes")
    max_mag, max_angle = _pair_build_params(header)
    return StarPairIndex(angles, pairs, ids, dirs, max_mag, max_angle)


def load_mat_catalog(path: str | Path) -> StarCatalog:
    """加载 MATLAB 星表（如 hip_vmag7.5_vi_blackbody_700_1100nm.mat）。"""
    import scipy.io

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
    import scipy.io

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
