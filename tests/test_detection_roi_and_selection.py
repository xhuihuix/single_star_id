"""Detection with rectangular ROI cropping and 3-state star selection tests."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
import numpy as np

from single_star_id.core import RectROI, StarState
from single_star_id.detection import (
    DetectionConfig,
    StarSelectionManager,
    extract_stars_in_roi,
    write_detections_csv,
)


def _add_gaussian_star(img: np.ndarray, x0: float, y0: float, amp: float, sigma: float = 0.8) -> None:
    h, w = img.shape
    yy, xx = np.mgrid[0:h, 0:w]
    img += amp * np.exp(-0.5 * (((xx - x0) ** 2 + (yy - y0) ** 2) / (sigma**2)))


class TestDetectionROIAndSelection(unittest.TestCase):
    def test_rect_roi_excludes_foreground_and_preserves_coords(self) -> None:
        rng = np.random.default_rng(7)
        img = rng.normal(100.0, 2.0, size=(200, 240))
        # Sky stars inside upper ROI
        _add_gaussian_star(img, 80.3, 50.7, 250.0)
        _add_gaussian_star(img, 140.2, 70.4, 180.0)
        # Bright building lights in bottom foreground (outside ROI)
        img[155:185, 40:200] = 2000.0

        roi = RectROI(x0=20.0, y0=10.0, width=180.0, height=110.0)
        res = extract_stars_in_roi(img, roi=roi, cfg=DetectionConfig(threshold_snr=5.0, min_area_px=2))
        self.assertEqual(res.count, 2)
        xy = res.detections.xy_px
        self.assertLess(abs(xy[0, 0] - 80.3), 0.2)
        self.assertLess(abs(xy[0, 1] - 50.7), 0.2)
        self.assertLess(abs(xy[1, 0] - 140.2), 0.2)
        self.assertLess(abs(xy[1, 1] - 70.4), 0.2)

    def test_star_selection_three_states_and_csv(self) -> None:
        img = np.random.default_rng(1).normal(50.0, 1.5, size=(100, 100))
        _add_gaussian_star(img, 25.0, 25.0, 200.0)
        _add_gaussian_star(img, 55.0, 55.0, 150.0)
        _add_gaussian_star(img, 75.0, 35.0, 100.0)

        res = extract_stars_in_roi(img, cfg=DetectionConfig(threshold_snr=4.0, min_area_px=2))
        self.assertEqual(res.count, 3)

        sel = StarSelectionManager.from_detections(res.detections)
        self.assertEqual(sel.counts_summary(), (3, 0, 0))

        # Exclude index 0 (false star)
        sel.toggle_exclude(0)
        self.assertEqual(sel.get_state(0), StarState.EXCLUDED)
        # Pin index 1 and 2
        sel.toggle_pin(1)
        sel.toggle_pin(2)
        self.assertEqual(sel.counts_summary(), (0, 2, 1))
        self.assertEqual(sel.pinned_indices(), [1, 2])
        self.assertEqual(sel.active_mask().tolist(), [False, True, True])

        with tempfile.TemporaryDirectory() as tmp:
            csv_path = Path(tmp) / "det.csv"
            write_detections_csv(res, csv_path, states=[s.value for s in sel.states])
            text = csv_path.read_text(encoding="utf-8-sig")
            self.assertIn("excluded", text)
            self.assertIn("pinned", text)

        sel.reset_all()
        self.assertEqual(sel.counts_summary(), (3, 0, 0))


if __name__ == "__main__":
    unittest.main()
