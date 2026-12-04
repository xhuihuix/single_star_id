"""Offscreen integration tests for the SingleStarID window and its Qt workers."""

import os
from itertools import combinations
from threading import Event
from time import monotonic

import numpy as np
import pytest
import tifffile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")
pg = pytest.importorskip("pyqtgraph")

from PySide6.QtCore import QPointF, QSettings, Qt
from PySide6.QtTest import QSignalSpy, QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

from single_star_id.core import (
    CameraProfile,
    RectROI,
    StarCatalog,
    StarState,
    build_pair_angle_index,
    camera_model_from_profile,
    pixels_to_unit_rays,
)
from single_star_id.gui import main_window, workers
from single_star_id.gui.main_window import SingleStarIDMainWindow


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def make_window(app, tmp_path, monkeypatch):
    warnings = []
    windows = []
    monkeypatch.setattr(QMessageBox, "warning", lambda _parent, title, msg: warnings.append((title, msg)))
    monkeypatch.setattr(main_window, "default_presets_dir", lambda: tmp_path / "presets")
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)

    def create():
        window = SingleStarIDMainWindow(settings)
        window.show()
        window.apply_startup_parameters()
        QTest.qWait(30)
        windows.append(window)
        return window

    yield create
    for window in reversed(windows):
        window.close()
        wait_until(lambda: not window.isVisible(), "window shutdown")
    app.processEvents()
    assert warnings == []


@pytest.fixture
def window(make_window):
    return make_window()


@pytest.fixture
def star_frame(tmp_path):
    camera = CameraProfile(name="Test camera", width=240, height=180, focal_length_mm=1.86)
    xy = np.array([[50, 44], [144, 34], [82, 107], [174, 94], [117, 72]])
    false_xy = np.array([198, 144])
    # The last catalog star is visible in reprojection but absent from the image.
    rays = pixels_to_unit_rays(xy, camera_model_from_profile(camera))
    catalog = StarCatalog(np.arange(101, 106), np.array([1., 2., 3., 4., 6.]), rays)
    yy, xx = np.indices((camera.height, camera.width))
    image = np.random.default_rng(7).normal(1000, 2, size=xx.shape)
    for x, y in [*xy[:-1], false_xy]:
        image += 400 * np.exp(-((xx - x) ** 2 + (yy - y) ** 2) / (2 * 0.8**2))
    path = tmp_path / "stars.tif"
    tifffile.imwrite(path, image.astype("uint16"))
    return path, camera, catalog, xy, false_xy


def wait_until(predicate, description, timeout_s=5):
    deadline = monotonic() + timeout_s
    while not predicate():
        assert monotonic() < deadline, f"Timed out waiting for {description}"
        QTest.qWait(15)


def extract(window):
    window._btn_extract.click()
    assert not window._btn_extract.isEnabled()
    wait_until(lambda: window._btn_extract.isEnabled(), "detection worker")
    assert window._detection is not None


def click_star(window, xy, modifiers=Qt.KeyboardModifier.NoModifier):
    scene_point = window._plot.vb.mapViewToScene(QPointF(*map(float, xy)))
    pixel = window._glw.mapFromScene(scene_point)
    QTest.mouseClick(window._glw.viewport(), Qt.MouseButton.LeftButton, modifiers, pixel)


def nearest_detection(window, xy):
    distances = np.linalg.norm(window._detection.detections.xy_px - xy, axis=1)
    index = int(distances.argmin())
    assert distances[index] < 0.2
    return index


def test_startup_and_preset_restoration(make_window, tmp_path, monkeypatch, star_frame):
    window = make_window()
    assert window._splitter.count() == 3
    assert [window._tabs.tabText(i) for i in range(window._tabs.count())] == [
        "识别总览", "星点列表", "匹配明细",
    ]
    assert window._algo_combo.currentText() == "Triangle"
    assert window._star_model.rowCount() == window._pair_model.rowCount() == 0

    window._algo_combo.setCurrentText("Pyramid")
    window._snr_spin.setValue(6.5)
    window._chk_use_roi.setChecked(True)
    window._roi_item.setPos([21, 14])
    window._roi_item.setSize([100, 80])
    window._chk_show_reproj.setChecked(False)
    preset = tmp_path / "presets" / "test.json"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args: (str(preset), ""))
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args: (str(preset), ""))
    window._save_preset_dialog()
    assert preset.is_file()

    window._restore_default_parameters()
    assert window._algo_combo.currentText() == "Triangle"
    assert not window._chk_use_roi.isChecked()
    window._load_preset_dialog()
    assert window._current_roi() == RectROI(21, 14, 100, 80)
    window.close()

    reopened = make_window()
    assert reopened._algo_combo.currentText() == "Pyramid"
    assert reopened._snr_spin.value() == 6.5
    assert reopened._current_roi() == RectROI(21, 14, 100, 80)
    assert not reopened._chk_show_reproj.isChecked()
    reopened.load_image_from_path(star_frame[0])
    assert reopened._current_roi() == RectROI(21, 14, 100, 80)
    reopened._startup_actions["ask"].trigger()
    reopened.close()

    questions = []

    def decline(_parent, title, *_args):
        questions.append(title)
        return QMessageBox.StandardButton.No

    monkeypatch.setattr(QMessageBox, "question", decline)
    with_defaults = make_window()
    assert questions == ["恢复启动参数"]
    assert with_defaults._algo_combo.currentText() == "Triangle"
    assert with_defaults._current_roi() is None


def test_rect_roi_extracts_only_inside_and_invalidates_on_change(window, star_frame):
    path, _, _, xy, _ = star_frame
    window.load_image_from_path(path)
    assert window._img_item.axisOrder == "row-major"
    rect = window._img_item.mapRectToParent(window._img_item.boundingRect())
    assert rect.getRect() == pytest.approx((-0.5, -0.5, 240, 180))
    assert "uint16" in window._image_info_label.text()

    window._snr_spin.setValue(6)
    window._chk_use_roi.click()
    window._roi_item.setPos([25, 18])
    window._roi_item.setSize([136, 55])
    assert isinstance(window._roi_item, pg.RectROI)
    assert window._roi_item.isVisible()
    assert window._current_roi() == RectROI(25, 18, 136, 55)
    extract(window)
    assert window._star_model.rowCount() == 2
    for point in xy[:2]:
        nearest_detection(window, point)

    window._roi_item.setSize([155, 100])
    assert window._star_model.rowCount() == 0
    extract(window)
    assert window._star_model.rowCount() == 4
    for point in xy[:4]:
        nearest_detection(window, point)
    window._roi_item.setSize([0, 100])
    window._btn_one_click.click()
    assert "宽高须大于零" in window.statusBar().currentMessage()
    assert window._thread is None
    assert not window._pending_auto_identify
    window._btn_reset_roi.click()
    extract(window)


def test_scatter_click_toggles_states_and_resets(window, star_frame):
    path, _, _, xy, false_xy = star_frame
    window.load_image_from_path(path)
    window._snr_spin.setValue(6)
    extract(window)
    false_index = nearest_detection(window, false_xy)
    index = nearest_detection(window, xy[0])

    click_star(window, false_xy)
    assert window._selection.get_state(false_index) == StarState.EXCLUDED
    assert window._star_model.index(false_index, 1).data() == "剔除"
    assert window._star_table.currentIndex().row() == false_index
    assert len(window._excluded_scatter.points()) == 1
    click_star(window, false_xy)
    assert window._selection.get_state(false_index) == StarState.ACTIVE

    click_star(window, xy[0], Qt.KeyboardModifier.ControlModifier)
    assert window._selection.get_state(index) == StarState.PINNED
    assert window._star_model.index(index, 1).data() == "锁定"
    assert len(window._pinned_scatter.points()) == 1
    click_star(window, xy[0], Qt.KeyboardModifier.ControlModifier)
    assert window._selection.get_state(index) == StarState.ACTIVE
    window._click_mode_combo.setCurrentIndex(window._click_mode_combo.findData("pin"))
    click_star(window, xy[0])
    assert window._selection.get_state(index) == StarState.PINNED
    status = window._star_model.index(index, 1)
    assert status.data(Qt.ItemDataRole.CheckStateRole) == Qt.CheckState.Checked
    window._star_table.setCurrentIndex(status)
    QTest.keyClick(window._star_table, Qt.Key.Key_Space)
    assert window._selection.get_state(index) == StarState.EXCLUDED
    assert window._star_model.index(index, 1).data(Qt.ItemDataRole.CheckStateRole) == Qt.CheckState.Unchecked
    extract(window)
    assert window._selection.counts_summary() == (5, 0, 0)


def test_triangle_then_pyramid_updates_overlays_and_tabs(window, star_frame):
    path, camera, catalog, xy, false_xy = star_frame
    window._camera_profile = camera
    window._catalog = catalog
    window._pair_index = build_pair_angle_index(catalog, max_mag=5.5, max_angle_deg=30)
    window.load_image_from_path(path)
    window._snr_spin.setValue(6)
    extract(window)
    false_index = nearest_detection(window, false_xy)
    pinned = nearest_detection(window, xy[0])
    click_star(window, false_xy)
    click_star(window, xy[0], Qt.KeyboardModifier.ControlModifier)

    for algorithm, seed_count, edge_count in (("Triangle", 3, 3), ("Pyramid", 4, 6)):
        window._algo_combo.setCurrentText(algorithm)
        assert window._pair_model.rowCount() == 0
        assert len(window._reproj_scatter.points()) == 0
        window._btn_identify.click()
        assert not window._btn_identify.isEnabled()
        wait_until(lambda: window._btn_identify.isEnabled(), f"{algorithm} recognition worker")

        result = window._result
        assert result is not None and result.accepted
        matches = result.diagnostics["matched_detection_indices"]
        assert len(matches) == seed_count and pinned in matches and false_index not in matches
        assert window._tabs.currentIndex() == 0
        overview = window._overview_text.toPlainText()
        for value in (algorithm, "识别成功", "RA =", "匹配内点 4 颗"):
            assert value in overview
        assert window._star_model.rowCount() == 5
        assert window._star_model.index(false_index, 6).data() == "—"
        assert window._star_model.index(pinned, 6).data() == "101"
        assert window._pair_model.rowCount() == edge_count
        assert abs(float(window._pair_model.index(0, 4).data())) < 108
        assert "RMS" in window._fit_label.text()

        line_x, line_y = window._matched_lines.getData()
        line_points = np.column_stack((line_x, line_y)).reshape(edge_count, 3, 2)
        assert np.isnan(line_points[:, 2]).all()
        observed = window._detection.detections.xy_px[matches]
        np.testing.assert_allclose(line_points[:, :2], list(combinations(observed, 2)))
        assert window._matched_lines.opts["pen"].color().name() == "#fb923c"
        spots = window._reproj_scatter.points()
        np.testing.assert_allclose([[p.pos().x(), p.pos().y()] for p in spots], xy, atol=0.2)
        assert spots[0].pen().color().name() == "#4ade80"
    extract(window)
    assert window._pair_model.rowCount() == 0
    assert "RMS" not in window._fit_label.text()


def test_watch_folder_waits_for_stable_tiff_then_auto_extracts(window, star_frame, tmp_path, monkeypatch):
    source, _, _, xy, false_xy = star_frame
    folder = tmp_path / "watch"
    folder.mkdir()
    payload = source.read_bytes()
    (folder / "existing.tif").write_bytes(payload)
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *args: str(folder))
    window._snr_spin.setValue(6)
    ready = QSignalSpy(window._watch_ctrl.frame_ready)
    errors = QSignalSpy(window._watch_ctrl.error_occurred)
    window._btn_watch_dir.click()
    assert window._watch_ctrl.active_folder == folder

    target = folder / "incoming.tif"
    with target.open("wb") as stream:
        stream.write(payload[:16])
        stream.flush()
        QTest.qWait(100)
        assert ready.count() == errors.count() == 0
        assert window._packet is None
        stream.write(payload[16:])

    wait_until(lambda: window._detection is not None, "hot-folder auto extraction")
    assert ready.count() == 1 and errors.count() == 0
    assert window._packet.source_path == target
    assert window._star_model.rowCount() == 5
    for point in [*xy[:-1], false_xy]:
        nearest_detection(window, point)
    window._btn_watch_dir.click()
    assert window._watch_ctrl.active_folder is None


def test_watch_folder_loads_frame_received_during_extraction(window, star_frame, tmp_path, monkeypatch):
    source = star_frame[0]
    started, release = Event(), Event()
    run_detection = workers.extract_stars_in_roi

    def hold_extraction(*args, **kwargs):
        started.set()
        if not release.wait(timeout=10):
            raise TimeoutError("Test did not release extraction worker")
        return run_detection(*args, **kwargs)

    monkeypatch.setattr(workers, "extract_stars_in_roi", hold_extraction)
    folder = tmp_path / "watch"
    folder.mkdir()
    window._watch_ctrl.start(folder)
    window._snr_spin.setValue(6)
    window.load_image_from_path(source)
    window._btn_extract.click()
    try:
        wait_until(started.is_set, "held detection worker")
        target = folder / "newer.tif"
        target.write_bytes(source.read_bytes())
        wait_until(lambda: window._pending_watch_packet is not None, "queued file from watcher")
        assert window._packet.source_path == source
    finally:
        release.set()

    wait_until(
        lambda: window._packet.source_path == target and window._detection is not None,
        "auto extraction of the queued frame",
    )
    assert window._star_model.rowCount() == 5


def test_close_during_extraction_waits_for_worker(window, star_frame):
    window.load_image_from_path(star_frame[0])
    window._btn_extract.click()
    assert not window.close()
    wait_until(lambda: not window.isVisible(), "deferred window close")
    assert window._thread is None
