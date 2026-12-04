"""Web 后端 FastAPI 接口与端到端识别回归测试。"""

from __future__ import annotations

import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

import numpy as np
import pytest
from PIL import Image, TiffImagePlugin
from fastapi.testclient import TestClient

from single_star_id.core import (
    CameraProfile,
    camera_model_from_profile,
    exp_so3,
    project_unit_rays,
)
from single_star_id.server import WebSession, create_app


def _make_synthetic_star_image(session: WebSession, path: Path) -> None:
    """用会话内置星表生成一张可被 Triangle/Pyramid 识别的合成星图 PNG。"""
    cam_prof = CameraProfile(
        name="TestCam",
        width=640,
        height=480,
        pixel_size_um=12.0,
        focal_length_mm=15.0,
    )
    session.update_config({"camera": cam_prof.to_dict()})
    cam = camera_model_from_profile(cam_prof)
    R_true = exp_so3(np.array([0.2, -0.35, 0.15], dtype=np.float64))

    mask = session.catalog.mags <= session.pair_index.max_mag
    dirs_cam = session.catalog.dirs_icrf[mask] @ R_true.T
    xy, valid, _ = project_unit_rays(dirs_cam, cam)
    pts = xy[valid]
    pts = pts[(pts[:, 0] > 12) & (pts[:, 0] < 628) & (pts[:, 1] > 12) & (pts[:, 1] < 468)]

    img = np.full((480, 640), 20.0, dtype=np.float64)
    yy, xx = np.mgrid[0:480, 0:640]
    for sx, sy in pts[:12]:
        img += 200.0 * np.exp(-((xx - sx) ** 2 + (yy - sy) ** 2) / (2.0 * 1.1**2))

    Image.fromarray(np.clip(img, 0, 255).astype(np.uint8), mode="L").save(path)


class TestWebServer(unittest.TestCase):
    def setUp(self) -> None:
        self.session = WebSession()
        self.app = create_app(self.session)
        self.client = TestClient(self.app)

    def test_index_and_initial_state(self) -> None:
        r_html = self.client.get("/")
        self.assertEqual(r_html.status_code, 200)
        self.assertIn("SingleStarID", r_html.text)

        r_state = self.client.get("/api/state")
        self.assertEqual(r_state.status_code, 200)
        data = r_state.json()
        self.assertIsNone(data["frame"])
        self.assertGreater(data["catalog_info"]["index_pairs"], 0)

    def test_upload_jpeg_reads_focal_length_from_exif_sub_ifd(self) -> None:
        image = Image.new("RGB", (8, 6))
        exif = Image.Exif()
        exif[34665] = {37386: TiffImagePlugin.IFDRational(185, 10)}
        jpeg = io.BytesIO()
        image.save(jpeg, format="JPEG", exif=exif)

        response = self.client.post(
            "/api/frame/upload",
            files={"file": ("camera.jpg", jpeg.getvalue(), "image/jpeg")},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["frame"]["exif_focal_mm"], 18.5)

    def test_tiff_preview_stretch_preserves_original_16_bit_pixels(self) -> None:
        pixels = np.arange(100, dtype=np.uint16).reshape(10, 10) * 600 + 1024
        tiff = io.BytesIO()
        Image.fromarray(pixels).save(tiff, format="TIFF")
        response = self.client.post(
            "/api/frame/upload",
            files={"file": ("frame.tiff", tiff.getvalue(), "image/tiff")},
        )
        self.assertEqual(response.status_code, 200)
        frame = response.json()["frame"]
        self.assertEqual(frame["dtype"], "uint16")
        url = f"/api/frame/{frame['frame_id']}"

        pixel = self.client.get(f"{url}/pixel", params={"x": -0.5, "y": -0.5})
        self.assertEqual(pixel.json(), {"inside": True, "ix": 0, "iy": 0, "dn": 1024.0})

        histogram = self.client.get(f"{url}/histogram").json()
        lo, hi = np.percentile(pixels, [2.0, 99.8])
        self.assertAlmostEqual(histogram["p2"], lo)
        self.assertAlmostEqual(histogram["p998"], hi)

        preview = self.client.get(f"{url}/preview.png")
        with Image.open(io.BytesIO(preview.content)) as png:
            self.assertEqual(png.mode, "L")
            expected = np.rint(np.clip((pixels - lo) / (hi - lo), 0, 1) * 255)
            np.testing.assert_array_equal(np.asarray(png), expected)

    def test_watch_folder_pushes_auto_identified_frame(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir, self.client as client:
            img_path = Path(tmpdir) / "source.png"
            _make_synthetic_star_image(self.session, img_path)
            self.session.update_config({
                "input_opts": {"auto_extract_on_watch": True, "auto_identify_on_watch": True},
            })
            with client.websocket_connect("/ws/events") as socket:
                response = client.post("/api/watch/start", json={"folder": tmpdir})
                self.assertEqual(response.status_code, 200)
                img_path.rename(Path(tmpdir) / "arrived.png")
                event = socket.receive_json()
                self.assertEqual(event["type"], "watch_frame")
                state = event["state"]
                self.assertEqual(state["frame"]["source_name"], "arrived.png")
                self.assertGreaterEqual(state["detection"]["count"], 4)
                self.assertTrue(state["recognition"]["accepted"])
                self.assertTrue(self.session.watch_active)
        self.assertFalse(self.session.watch_active)

    def test_locked_watch_keeps_current_frame_available_until_requested(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir, self.client as client:
            folder = Path(tmpdir)
            current = folder / "current.png"
            Image.new("L", (32, 32), 41).save(current)
            state = client.post("/api/frame/open", json={"path": str(current)}).json()
            fid = state["frame"]["frame_id"]

            with client.websocket_connect("/ws/events") as socket:
                self.assertEqual(client.post("/api/watch/start", json={"folder": tmpdir}).status_code, 200)
                locked = client.post("/api/watch/lock", json={"locked": True}).json()
                self.assertTrue(locked["watch"]["locked"])
                arriving = folder / "arriving.tmp"
                Image.new("L", (32, 32), 87).save(arriving, format="PNG")
                arriving.rename(folder / "arriving.png")
                self.assertEqual(socket.receive_json()["type"], "watch_pending")

                state = client.get("/api/state").json()
                self.assertEqual(state["frame"]["frame_id"], fid)
                self.assertTrue(state["watch"]["pending"])
                pixel = client.get(f"/api/frame/{fid}/pixel", params={"x": 1, "y": 1})
                self.assertEqual(pixel.json()["dn"], 41)

                latest = client.post("/api/watch/latest").json()
                self.assertEqual(latest["frame"]["source_name"], "arriving.png")
                self.assertTrue(latest["watch"]["locked"])
                self.assertFalse(latest["watch"]["pending"])
                self.assertFalse(client.post("/api/watch/stop").json()["watch"]["locked"])

    def test_end_to_end_frame_detect_select_identify_and_presets(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            img_path = Path(tmpdir) / "star_test.png"
            _make_synthetic_star_image(self.session, img_path)

            # 1. 打开图像
            r_open = self.client.post("/api/frame/open", json={"path": str(img_path)})
            self.assertEqual(r_open.status_code, 200)
            state = r_open.json()
            fid = state["frame"]["frame_id"]
            self.assertEqual(state["frame"]["width"], 640)
            self.assertEqual(state["frame"]["height"], 480)

            # 2. 获取二进制 PNG 预览、直方图与像素值
            r_png = self.client.get(f"/api/frame/{fid}/preview.png")
            self.assertEqual(r_png.status_code, 200)
            self.assertEqual(r_png.headers["content-type"], "image/png")
            self.assertTrue(r_png.content.startswith(b"\x89PNG"))

            r_hist = self.client.get(f"/api/frame/{fid}/histogram")
            self.assertEqual(r_hist.status_code, 200)
            self.assertEqual(len(r_hist.json()["counts"]), 128)

            r_pix = self.client.get(f"/api/frame/{fid}/pixel", params={"x": 10.0, "y": 10.0})
            self.assertEqual(r_pix.status_code, 200)
            self.assertTrue(r_pix.json()["inside"])

            # 3. 提取星点
            r_det = self.client.post("/api/detect", json={"detection": {"threshold_snr": 4.0, "min_area_px": 2}})
            self.assertEqual(r_det.status_code, 200)
            det_state = r_det.json()
            self.assertGreaterEqual(det_state["detection"]["count"], 4)

            # 4. 三态切换与 CSV 导出
            r_pin = self.client.post("/api/stars/state", json={"index": 0, "action": "toggle_pin"})
            self.assertEqual(r_pin.status_code, 200)
            self.assertEqual(r_pin.json()["stars"][0]["state"], "pinned")

            r_csv = self.client.get("/api/stars/export_csv")
            self.assertEqual(r_csv.status_code, 200)
            self.assertIn("peak_snr", r_csv.text)

            # 5. Triangle 识别与重投影
            r_tri = self.client.post("/api/identify", json={"algorithm": "Triangle"})
            self.assertEqual(r_tri.status_code, 200)
            rec = r_tri.json()["recognition"]
            self.assertTrue(rec["accepted"])
            self.assertIsNotNone(rec["ra_dec_roll"])
            self.assertGreaterEqual(len(rec["pair_details"]), 3)
            self.assertGreaterEqual(rec["reprojection"]["inlier_count"], 4)

            # 6. 预设导出与导入
            r_exp = self.client.get("/api/presets/export")
            self.assertEqual(r_exp.status_code, 200)
            preset = r_exp.json()
            r_imp = self.client.post("/api/presets/import", json=preset)
            self.assertEqual(r_imp.status_code, 200)

    def test_gray_mode_switch_reloads_current_frame(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            img_path = Path(tmpdir) / "rgb.png"
            Image.new("RGB", (4, 4), (10, 200, 30)).save(img_path)

            opened = self.client.post("/api/frame/open", json={"path": str(img_path)}).json()
            fid = opened["frame"]["frame_id"]
            revision = opened["frame"]["revision"]
            green = self.client.get(f"/api/frame/{fid}/pixel", params={"x": 1, "y": 1}).json()
            self.assertEqual(green["dn"], 200.0)

            switched = self.client.post(
                "/api/config", json={"input_opts": {"gray_mode": "red"}}
            ).json()
            self.assertEqual(switched["config"]["input_opts"]["gray_mode"], "red")
            self.assertEqual(switched["frame"]["gray_mode"], "red")
            self.assertGreater(switched["frame"]["revision"], revision)
            red = self.client.get(f"/api/frame/{fid}/pixel", params={"x": 1, "y": 1}).json()
            self.assertEqual(red["dn"], 10.0)

    def test_camera_focal_input_accepts_calibrated_decimals(self) -> None:
        r = self.client.post(
            "/api/config", json={"camera": {"focal_length_mm": 18.59044}}
        )
        self.assertEqual(r.status_code, 200)
        self.assertAlmostEqual(r.json()["config"]["camera"]["focal_length_mm"], 18.59044)

    def test_invalid_camera_parameters_return_400(self) -> None:
        r = self.client.post("/api/config", json={"camera": {"width": 4}})
        self.assertEqual(r.status_code, 400)
        self.assertIn("相机参数无效", r.json()["detail"])

    def test_catalog_index_angle_persists_in_state(self) -> None:
        r = self.client.post(
            "/api/catalog/load",
            json={
                "kind": "synthetic",
                "synthetic_stars": 500,
                "index_max_mag": 5.5,
                "index_max_angle_deg": 42.5,
            },
        )
        self.assertEqual(r.status_code, 200)
        state = r.json()
        self.assertEqual(state["config"]["catalog"]["index_max_angle_deg"], 42.5)
        self.assertAlmostEqual(state["catalog_info"]["max_angle_deg"], 42.5)

    def test_settings_persist_across_session_restart(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            settings_path = Path(tmpdir) / "settings.json"
            first = WebSession(settings_path=settings_path)
            first.update_config({
                "camera": {"focal_length_mm": 18.59044},
                "algorithm": "Pyramid",
                "detection": {"threshold_snr": 3.25, "min_area_px": 3},
                "input_opts": {"gray_mode": "red"},
            })
            first.load_catalog({
                "kind": "synthetic",
                "synthetic_stars": 500,
                "index_max_mag": 5.5,
                "index_max_angle_deg": 32.5,
            })

            second = WebSession(settings_path=settings_path)
            self.assertAlmostEqual(second.snapshot.camera.focal_length_mm, 18.59044)
            self.assertEqual(second.snapshot.algorithm, "Pyramid")
            self.assertEqual(second.snapshot.detection.threshold_snr, 3.25)
            self.assertEqual(second.snapshot.input_opts.gray_mode, "red")
            self.assertEqual(second.snapshot.catalog.index_max_angle_deg, 32.5)
            self.assertEqual(int(second.catalog.ids.size), 500)

    def test_recognition_marked_stale_after_camera_change(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            img_path = Path(tmpdir) / "star_test.png"
            _make_synthetic_star_image(self.session, img_path)
            self.client.post("/api/frame/open", json={"path": str(img_path)})
            self.client.post("/api/detect", json={})
            identified = self.client.post("/api/identify", json={}).json()
            self.assertIsNotNone(identified["recognition"])
            self.assertFalse(identified["stale"]["recognition"])

            changed = self.client.post(
                "/api/config", json={"camera": {"focal_length_mm": 20.0}}
            ).json()
            self.assertTrue(changed["stale"]["recognition"])
            self.assertIsNotNone(changed["recognition"])

            rerun = self.client.post("/api/identify", json={}).json()
            self.assertFalse(rerun["stale"]["recognition"])


@pytest.mark.parametrize("cancelled", [False, True], ids=["selected", "cancelled"])
def test_pick_folder(monkeypatch, tmp_path, cancelled):
    import tkinter
    from tkinter import filedialog

    folder = str(tmp_path / "相机热文件夹")
    root = Mock()
    choose = Mock(return_value="" if cancelled else folder)
    monkeypatch.setattr(tkinter, "Tk", Mock(return_value=root))
    monkeypatch.setattr(filedialog, "askdirectory", choose)

    with TestClient(create_app(WebSession())) as client:
        response = client.post("/api/system/pick_folder")

    assert response.status_code == 200
    assert response.json() == {"folder": None if cancelled else folder, "cancelled": cancelled}
    choose.assert_called_once()
    root.destroy.assert_called_once()


if __name__ == "__main__":
    unittest.main()
