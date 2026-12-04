"""后台提取、几何识别工作线程与热文件夹 Qt 监听控制器。"""

from __future__ import annotations

from pathlib import Path
from typing import Sequence
import numpy as np
from PySide6.QtCore import QFileSystemWatcher, QObject, QTimer, Signal, Slot

from single_star_id.algos.geometric import compute_reprojection_summary
from single_star_id.core.types import CameraModel, RectROI, StarCatalog
from single_star_id.detection.extractor import DetectionConfig, extract_stars_in_roi
from single_star_id.io.image_loader import load_image_file
from single_star_id.io.watch_folder import WatchFolderScanner


class DetectionWorker(QObject):
    """在后台线程执行全图或矩形 ROI 星点提取。"""

    finished = Signal(object)
    failed = Signal(str)

    def __init__(self, image: np.ndarray, roi: RectROI | None, cfg: DetectionConfig) -> None:
        super().__init__()
        self._image = image
        self._roi = roi
        self._cfg = cfg

    @Slot()
    def run(self) -> None:
        try:
            res = extract_stars_in_roi(self._image, roi=self._roi, cfg=self._cfg)
            self.finished.emit(res)
        except Exception as exc:  # pragma: no cover
            self.failed.emit(str(exc) or type(exc).__name__)


class GeometricWorker(QObject):
    """在后台线程执行 Triangle / Pyramid 识别与观察性重投影计算。"""

    finished = Signal(object)
    failed = Signal(str)

    def __init__(
        self,
        recognizer,
        xy_px: np.ndarray,
        camera: CameraModel,
        *,
        active_mask: np.ndarray | None = None,
        pinned_indices: Sequence[int] | None = None,
        detection_s: float = 0.0,
        catalog: StarCatalog | None = None,
        reproj_max_mag: float | None = 6.5,
        reproj_radius_px: float = 5.0,
    ) -> None:
        super().__init__()
        self._recognizer = recognizer
        self._xy_px = xy_px
        self._camera = camera
        self._active_mask = active_mask
        self._pinned_indices = None if pinned_indices is None else list(pinned_indices)
        self._detection_s = float(detection_s)
        self._catalog = catalog
        self._reproj_max_mag = reproj_max_mag
        self._reproj_radius_px = float(reproj_radius_px)

    @Slot()
    def run(self) -> None:
        try:
            res = self._recognizer.identify(
                self._xy_px,
                self._camera,
                active_mask=self._active_mask,
                pinned_indices=self._pinned_indices,
                detection_s=self._detection_s,
            )
            if res.accepted and res.R_est is not None and self._catalog is not None:
                res.reprojection = compute_reprojection_summary(
                    res.R_est,
                    self._catalog,
                    self._camera,
                    self._xy_px,
                    active_mask=self._active_mask,
                    max_mag=self._reproj_max_mag,
                    match_radius_px=self._reproj_radius_px,
                )
            self.finished.emit(res)
        except Exception as exc:  # pragma: no cover
            self.failed.emit(str(exc) or type(exc).__name__)


class WatchFolderController(QObject):
    """结合 QFileSystemWatcher 与定时防抖的热文件夹监听控制器。"""

    frame_ready = Signal(object)  # FramePacket
    error_occurred = Signal(str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._watcher = QFileSystemWatcher(self)
        self._watcher.directoryChanged.connect(self._on_dir_changed)
        self._timer = QTimer(self)
        self._timer.setInterval(250)
        self._timer.timeout.connect(self._poll)
        self._scanner: WatchFolderScanner | None = None
        self._gray_mode = "green"

    @property
    def active_folder(self) -> Path | None:
        return None if self._scanner is None else self._scanner.folder

    def set_gray_mode(self, gray_mode: str) -> None:
        self._gray_mode = gray_mode

    def start(self, folder: str | Path, *, gray_mode: str = "green", skip_existing: bool = True) -> None:
        self.stop()
        self._gray_mode = gray_mode
        self._scanner = WatchFolderScanner(folder, skip_existing=skip_existing, stable_delay_s=0.30)
        self._watcher.addPath(str(self._scanner.folder))
        self._timer.start()

    def stop(self) -> None:
        self._timer.stop()
        dirs = self._watcher.directories()
        if dirs:
            self._watcher.removePaths(dirs)
        self._scanner = None

    @Slot(str)
    def _on_dir_changed(self, _path: str) -> None:
        self._poll()

    @Slot()
    def _poll(self) -> None:
        if self._scanner is None:
            return
        try:
            ready_files = self._scanner.poll_ready_files()
        except Exception as exc:
            self.error_occurred.emit(str(exc))
            return
        if not ready_files:
            return
        # 若短时间内写入多张，优先加载最新稳定完成的一帧
        latest = ready_files[-1]
        try:
            packet = load_image_file(latest, gray_mode=self._gray_mode)
            self.frame_ready.emit(packet)
        except Exception as exc:
            self.error_occurred.emit(f"读取 {latest.name} 失败: {exc}")
