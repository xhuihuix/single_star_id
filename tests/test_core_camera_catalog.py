"""Core camera, geometry, and catalog unit tests."""

from __future__ import annotations

import struct
import subprocess
import sys
import unittest
import numpy as np
import pytest

from single_star_id.core import (
    CameraModel,
    CameraProfile,
    build_pair_angle_index,
    camera_model_from_profile,
    exp_so3,
    generate_synthetic_catalog,
    inspect_catalog_header,
    load_binary_catalog,
    load_binary_pair_index,
    pixels_to_unit_rays,
    project_unit_rays,
    rotation_to_ra_dec_roll_deg,
    solve_wahba,
)


@pytest.mark.parametrize("mmap", [True, False])
def test_binary_catalog_and_index_roundtrip(binary_catalog_files, mmap):
    catalog_path, index_path = binary_catalog_files
    header = inspect_catalog_header(catalog_path)
    assert header["format"] == "star_catalog"
    assert header["source_catalog"] == "测试星表"
    assert inspect_catalog_header(index_path)["build_params"]["index_base"] == 0
    catalog = load_binary_catalog(catalog_path, mmap=mmap)
    index = load_binary_pair_index(index_path, mmap=mmap)
    for array in (catalog.ids, catalog.mags, catalog.dirs_icrf, index.angles_rad,
                  index.pair_indices, index.star_ids, index.star_dirs):
        assert isinstance(array, np.memmap) == mmap
        assert array.flags.c_contiguous
        assert not array.flags.writeable
    np.testing.assert_array_equal(catalog.ids, [42, 17, 100])
    np.testing.assert_array_equal(catalog.mags, [1.2, 4.0, 7.0])
    np.testing.assert_array_equal(catalog.dirs_icrf, [[1, 0, 0], [0.8, 0.6, 0], [0, 0, 1]])
    np.testing.assert_array_equal(index.angles_rad, [np.arccos(0.8)])
    assert index.pair_indices.dtype == np.dtype("<i4")
    np.testing.assert_array_equal(index.pair_indices, [[0, 1]])
    np.testing.assert_array_equal(index.star_ids[index.pair_indices], [[42, 17]])
    np.testing.assert_array_equal(index.star_dirs, catalog.dirs_icrf[:2])
    assert index.max_mag == 5.0
    assert index.max_angle_rad == 0.9


def test_binary_load_without_scipy(binary_catalog_files):
    subprocess.run(
        [sys.executable, "-c", """
import sys
sys.modules['scipy'] = None
from single_star_id.core import load_binary_catalog, load_binary_pair_index
load_binary_catalog(sys.argv[1])
load_binary_pair_index(sys.argv[2])
""", *map(str, binary_catalog_files)],
        check=True,
    )


@pytest.mark.parametrize("mmap", [True, False])
def test_invalid_binary_layout_and_magic(binary_catalog_files, tmp_path, mmap):
    catalog_path, index_path = binary_catalog_files
    damaged = tmp_path / "damaged.scat"
    original = catalog_path.read_bytes()
    _, length = struct.unpack_from("<8sQ", original)
    for data, error in (
        (b"BAD00001" + original[8:], "magic"),
        (original[:20], "JSON header"),
        (original[:-1], "truncated data"),
        (original + b"\0", "file length"),
        (original[:16] + original[16:16 + length].replace(b'"nbytes": 24', b'"nbytes": 23', 1)
         + original[16 + length:], "nbytes"),
    ):
        damaged.write_bytes(data)
        with pytest.raises(ValueError, match=error):
            load_binary_catalog(damaged, mmap=mmap)

    # Header inspection still succeeds when only the data region is truncated.
    damaged.write_bytes(original[:16 + length])
    assert inspect_catalog_header(damaged)["format"] == "star_catalog"
    with pytest.raises(ValueError, match="magic"):
        load_binary_pair_index(catalog_path)
    with pytest.raises(ValueError, match="magic"):
        load_binary_catalog(index_path)
    invalid_index = tmp_path / "invalid.sidx"
    invalid_index.write_bytes(index_path.read_bytes().replace(b'"index_base": 0', b'"index_base": 1', 1))
    with pytest.raises(ValueError, match="index_base"):
        load_binary_pair_index(invalid_index, mmap=mmap)


class TestCoreCameraAndCatalog(unittest.TestCase):
    def test_camera_profile_conversion(self) -> None:
        prof = CameraProfile(name="R10", width=6000, height=4000, pixel_size_um=3.72, focal_length_mm=50.0)
        cam = camera_model_from_profile(prof)
        self.assertEqual(cam.width, 6000)
        self.assertEqual(cam.height, 4000)
        self.assertAlmostEqual(cam.focal_length_px, 50_000.0 / 3.72, places=4)
        self.assertGreater(cam.fov_diagonal_deg, 25.0)

    def test_projection_backprojection_roundtrip(self) -> None:
        cam = CameraModel(
            width=1280,
            height=960,
            focal_length_m=0.05,
            pixel_size_x_m=3.72e-6,
            pixel_size_y_m=3.72e-6,
            cx_px=639.5,
            cy_px=479.5,
            eq1=-0.05,
            ep1=0.001,
        )
        xy = np.array([[639.5, 479.5], [300.0, 220.0], [1000.0, 800.0]])
        rays = pixels_to_unit_rays(xy, cam)
        xy_re, on_sensor, in_front = project_unit_rays(rays, cam)
        self.assertTrue(np.all(in_front))
        self.assertTrue(np.all(on_sensor))
        self.assertLess(np.max(np.abs(xy_re - xy)), 0.05)

    def test_wahba_and_ra_dec_roll(self) -> None:
        R_true = exp_so3(np.array([0.3, -0.4, 0.2]))
        icrf = np.array([[0.2, 0.1, 0.97], [-0.3, 0.4, 0.86], [0.1, -0.5, 0.86]])
        icrf /= np.linalg.norm(icrf, axis=1, keepdims=True)
        cam = icrf @ R_true.T
        R_est = solve_wahba(cam, icrf)
        self.assertLess(np.max(np.abs(R_est - R_true)), 1e-12)
        ra, dec, roll = rotation_to_ra_dec_roll_deg(R_est)
        self.assertTrue(0.0 <= ra < 360.0)
        self.assertTrue(-90.0 <= dec <= 90.0)
        self.assertTrue(-180.0 <= roll <= 180.0)

    def test_synthetic_catalog_and_pair_index(self) -> None:
        cat = generate_synthetic_catalog(num_stars=300, max_mag=6.0, seed=42)
        idx = build_pair_angle_index(cat, max_mag=5.5, max_angle_deg=25.0)
        self.assertTrue(np.all(np.diff(cat.mags) >= 0))
        self.assertTrue(np.all(np.diff(idx.angles_rad) >= 0))
        self.assertLessEqual(float(np.max(idx.angles_rad)), np.deg2rad(25.0) + 1e-9)


if __name__ == "__main__":
    unittest.main()
