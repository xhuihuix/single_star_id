"""IO image loader, camera profile JSON, and watch-folder scanner tests."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
import numpy as np
from PIL import Image

from single_star_id.io import (
    WatchFolderScanner,
    builtin_camera_presets,
    load_camera_profile,
    load_image_file,
    save_camera_profile,
)


class TestIOAndWatchFolder(unittest.TestCase):
    def test_load_rgb_and_gray_png_tiff(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            rgb = np.zeros((32, 48, 3), dtype=np.uint8)
            rgb[10, 20] = [10, 200, 30]
            png_path = tmp_dir / "sample.png"
            Image.fromarray(rgb, mode="RGB").save(png_path)

            pkt_g = load_image_file(png_path, gray_mode="green")
            self.assertEqual(pkt_g.shape, (32, 48))
            self.assertAlmostEqual(pkt_g.image[10, 20], 200.0)

            pkt_y = load_image_file(png_path, gray_mode="luminance")
            self.assertAlmostEqual(pkt_y.image[10, 20], 0.299 * 10 + 0.587 * 200 + 0.114 * 30, places=3)

            gray16 = np.full((24, 32), 1234, dtype=np.uint16)
            tif_path = tmp_dir / "sample.tiff"
            Image.fromarray(gray16).save(tif_path)
            pkt_t = load_image_file(tif_path)
            self.assertEqual(pkt_t.shape, (24, 32))
            self.assertAlmostEqual(pkt_t.image[5, 5], 1234.0)

    def test_watch_folder_stability_debounce(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            watch_dir = Path(tmp)
            old_file = watch_dir / "old.png"
            Image.fromarray(np.zeros((16, 16), dtype=np.uint8)).save(old_file)

            scanner = WatchFolderScanner(watch_dir, skip_existing=True, stable_delay_s=0.3)
            self.assertEqual(scanner.poll_ready_files(now=10.0), [])

            new_file = watch_dir / "new_shot.png"
            Image.fromarray(np.full((16, 16), 50, dtype=np.uint8)).save(new_file)
            # First poll records initial size/mtime, not ready yet
            self.assertEqual(scanner.poll_ready_files(now=10.1), [])
            # Before delay expires, still pending
            self.assertEqual(scanner.poll_ready_files(now=10.25), [])
            # After stable delay, returns ready file once
            ready = scanner.poll_ready_files(now=10.45)
            self.assertEqual(ready, [new_file])
            # Subsequent poll does not duplicate
            self.assertEqual(scanner.poll_ready_files(now=11.0), [])

    def test_camera_profile_json_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "cam.json"
            prof = builtin_camera_presets()["canon_r10_50mm"]
            save_camera_profile(prof, path)
            loaded = load_camera_profile(path)
            self.assertEqual(loaded, prof)

    def test_watch_orders_ready_files_and_rechecks_recreated_pending_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            scanner = WatchFolderScanner(folder, skip_existing=False, stable_delay_s=0.5)
            earlier = folder / "Z.TIFF"
            first_tie = folder / "a.png"
            second_tie = folder / "b.png"
            rewritten = folder / "recreated.jpg"
            for path, mtime in ((earlier, 90), (first_tie, 100), (second_tie, 100), (rewritten, 110)):
                path.write_bytes(b"image")
                os.utime(path, (mtime, mtime))
            (folder / "directory.tif").mkdir()
            (folder / "ignored.txt").write_text("text")

            self.assertEqual(scanner.poll_ready_files(now=0.0), [])
            rewritten.unlink()
            self.assertEqual(scanner.poll_ready_files(now=0.25), [])
            rewritten.write_bytes(b"image")
            os.utime(rewritten, (110, 110))

            self.assertEqual(scanner.poll_ready_files(now=0.5), [earlier, first_tie, second_tie])
            self.assertEqual(scanner.poll_ready_files(now=1.0), [rewritten])
            self.assertEqual(scanner.poll_ready_files(now=1.5), [])


if __name__ == "__main__":
    unittest.main()
