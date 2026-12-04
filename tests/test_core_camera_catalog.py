"""Core camera, geometry, and catalog unit tests."""

from __future__ import annotations

import unittest
import numpy as np

from single_star_id.core import (
    CameraModel,
    CameraProfile,
    build_pair_angle_index,
    camera_model_from_profile,
    exp_so3,
    generate_synthetic_catalog,
    pixels_to_unit_rays,
    project_unit_rays,
    rotation_to_ra_dec_roll_deg,
    solve_wahba,
)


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
