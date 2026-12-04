"""Triangle / Pyramid geometric recognition tests (including excluded & pinned stars)."""

from __future__ import annotations

import unittest
import numpy as np

from single_star_id.algos import (
    GeometricConfig,
    PyramidRecognizer,
    TriangleRecognizer,
    compute_reprojection_summary,
)
from single_star_id.core import (
    CameraModel,
    build_pair_angle_index,
    exp_so3,
    generate_synthetic_catalog,
    project_unit_rays,
)


class TestGeometricAlgorithms(unittest.TestCase):
    def setUp(self) -> None:
        self.catalog = generate_synthetic_catalog(num_stars=2500, min_mag=1.0, max_mag=6.5, seed=11)
        self.pair_index = build_pair_angle_index(self.catalog, max_mag=5.5, max_angle_deg=30.0)
        self.camera = CameraModel.pinhole(width=1280, height=960, focal_length_px=2200.0)
        self.R_true = exp_so3(np.array([0.45, -0.25, 0.7]))

        bright = self.catalog.mags <= 5.5
        xy, on_sensor, _ = project_unit_rays(self.catalog.dirs_icrf[bright] @ self.R_true.T, self.camera)
        self.true_ids = self.catalog.ids[bright][on_sensor]
        self.true_xy = xy[on_sensor]
        self.assertGreaterEqual(len(self.true_xy), 5)

    def test_triangle_and_pyramid_with_false_stars_excluded(self) -> None:
        # Prepend two false stars before real stars
        false_stars = np.array([[120.0, 150.0], [980.0, 740.0]])
        all_xy = np.vstack([false_stars, self.true_xy])
        active_mask = np.ones(len(all_xy), dtype=bool)
        active_mask[:2] = False  # user excluded the two false stars

        cfg = GeometricConfig(angle_tolerance_deg=0.02, max_stars=30)
        for cls in (TriangleRecognizer, PyramidRecognizer):
            res = cls(self.pair_index, cfg=cfg).identify(all_xy, self.camera, active_mask=active_mask)
            self.assertTrue(res.accepted, f"{cls.name} failed: {res.diagnostics}")
            matched_det = res.diagnostics["matched_detection_indices"]
            self.assertTrue(np.all(matched_det >= 2))
            self.assertLess(np.linalg.norm(res.R_est - self.R_true), 1e-6)

            reproj = compute_reprojection_summary(
                res.R_est, self.catalog, self.camera, all_xy, active_mask=active_mask, max_mag=5.5
            )
            self.assertGreaterEqual(reproj.inlier_count, len(self.true_xy))
            self.assertLess(reproj.rms_px, 1e-3)

    def test_pinned_exact_stars_triangle(self) -> None:
        # Pin 3 specific stars (indices 1, 2, 4 in true_xy)
        pinned = [1, 2, 4]
        cfg = GeometricConfig(angle_tolerance_deg=0.02)
        res = TriangleRecognizer(self.pair_index, cfg=cfg).identify(
            self.true_xy, self.camera, pinned_indices=pinned
        )
        self.assertTrue(res.accepted)
        self.assertEqual(res.diagnostics["patterns_total"], 1)
        self.assertEqual(res.diagnostics["patterns_tested"], 1)
        self.assertEqual(res.diagnostics["matched_detection_indices"].tolist(), pinned)
        self.assertEqual(set(res.matched_star_ids.tolist()), set(self.true_ids[pinned].tolist()))

    def test_pinned_partial_stars_pyramid(self) -> None:
        # Pin 2 stars for Pyramid (4-star pattern): every tested tuple must include [0, 3]
        pinned = [0, 3]
        cfg = GeometricConfig(angle_tolerance_deg=0.02, max_stars=10)
        res = PyramidRecognizer(self.pair_index, cfg=cfg).identify(
            self.true_xy, self.camera, pinned_indices=pinned
        )
        self.assertTrue(res.accepted)
        matched = set(res.diagnostics["matched_detection_indices"].tolist())
        self.assertTrue({0, 3}.issubset(matched))


if __name__ == "__main__":
    unittest.main()
