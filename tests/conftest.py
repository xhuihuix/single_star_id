"""Shared on-disk fixtures for the v1 binary catalog format."""

import json
import struct

import numpy as np
import pytest


@pytest.fixture
def write_binary():
    def write(path, magic, fields, **metadata):
        arrays = {name: np.asarray(value, dtype=dtype) for name, (value, dtype) in fields.items()}
        header = {
            "format": "star_catalog" if magic == b"SCAT0001" else "star_pair_index",
            **metadata,
            "tensors": {
                name: {"dtype": array.dtype.name, "shape": list(array.shape), "offset": 0, "nbytes": array.nbytes}
                for name, array in arrays.items()
            },
        }
        data_start = 0
        while True:
            end = data_start
            for spec in header["tensors"].values():
                spec["offset"] = (end + 63) // 64 * 64
                end = spec["offset"] + spec["nbytes"]
            encoded = json.dumps(header, ensure_ascii=False).encode("utf-8")
            aligned_end = (16 + len(encoded) + 63) // 64 * 64
            if aligned_end == data_start:
                break
            data_start = aligned_end
        with path.open("wb") as file:
            file.write(struct.pack("<8sQ", magic, len(encoded)))
            file.write(encoded)
            for name, spec in header["tensors"].items():
                file.write(bytes(spec["offset"] - file.tell()))
                file.write(arrays[name].tobytes(order="C"))
        return header

    return write


@pytest.fixture
def binary_catalog_files(tmp_path, write_binary):
    directory = tmp_path / "catalogs"
    directory.mkdir()
    catalog = directory / "test.scat"
    index = directory / "test_pairs_mag5.sidx"
    ids = [42, 17, 100]
    dirs = [[1, 0, 0], [0.8, 0.6, 0], [0, 0, 1]]
    write_binary(catalog, b"SCAT0001", {
        "id": (ids, "<i8"),
        "mag": ([1.2, 4.0, 7.0], "<f8"),
        "dir_icrf": (dirs, "<f8"),
        "bv": ([0.1, 0.2, 0.3], "<f4"),
    }, source_catalog="测试星表")
    write_binary(index, b"SIDX0001", {
        "pair_angle_rad": ([np.arccos(0.8)], "<f8"),
        "pair_star_idx": ([[0, 1]], "<i4"),
        "star_id": (ids[:2], "<i8"),
        "star_dir_icrf": (dirs[:2], "<f8"),
    }, build_params={"catalog_max_mag": 5.0, "max_pair_angle_rad": 0.9, "index_base": 0})
    return catalog, index
