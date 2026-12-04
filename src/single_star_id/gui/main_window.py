"""SingleStarID 主窗口：单帧/热文件夹输入 -> 矩形 ROI 提取 -> 手动筛选/锁定星点 -> Triangle/Pyramid 识别。"""

from __future__ import annotations

from dataclasses import replace
from itertools import combinations
from pathlib import Path
import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import QModelIndex, QSettings, Qt, QThread, Slot
from PySide6.QtGui import QActionGroup
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QSplitter,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from single_star_id.algos import (
    GeometricConfig,
    PyramidRecognizer,
    TriangleRecognizer,
)
from single_star_id.core import (
    CameraProfile,
    FramePacket,
    RecognitionResult,
    RectROI,
    StarCatalog,
    StarPairIndex,
    StarState,
    angular_separation,
    build_pair_angle_index,
    camera_model_from_profile,
    generate_synthetic_catalog,
    load_mat_catalog,
    load_mat_pair_index,
    pixels_to_unit_rays,
    rotation_to_ra_dec_roll_deg,
)
from single_star_id.detection import (
    DetectionConfig,
    SingleFrameDetectionResult,
    StarSelectionManager,
    write_detections_csv,
)
from single_star_id.io import load_image_file
from single_star_id.io.image_loader import GRAY_MODES
from .camera_dialog import CameraProfileDialog
from .param_store import (
    ALGORITHMS,
    InputOptions,
    ParameterSnapshot,
    ViewOptions,
    default_parameter_snapshot,
    load_preset,
    save_preset,
    snapshot_from_json,
    snapshot_to_json,
)
from .paths import default_presets_dir
from .view_helpers import (
    DetailModel,
    auto_contrast,
    make_table,
    pixel_readout,
    reset_image_view,
    set_frame_image,
)
from .workers import DetectionWorker, GeometricWorker, WatchFolderController

_STARTUP_MODES = (
    ("ask", "每次询问"),
    ("last", "上次参数"),
    ("default", "默认参数"),
)


class SingleStarIDMainWindow(QMainWindow):
    """单帧几何星图识别主窗口。"""

    def __init__(self, settings: QSettings | None = None) -> None:
        super().__init__()
        self._settings = settings
        self._suspend_invalidation = False
        self.setWindowTitle("SingleStarID · 单帧几何星图识别")
        self.resize(1460, 900)

        self._camera_profile = CameraProfile()
        self._catalog: StarCatalog = generate_synthetic_catalog(num_stars=4000, seed=0)
        self._catalog_kind = "synthetic"
        self._catalog_path: str | None = None
        self._index_path: str | None = None
        self._pair_index: StarPairIndex = build_pair_angle_index(
            self._catalog, max_mag=5.5, max_angle_deg=30.0
        )

        self._packet: FramePacket | None = None
        self._detection: SingleFrameDetectionResult | None = None
        self._selection = StarSelectionManager(0)
        self._result: RecognitionResult | None = None
        self._selected_star_idx: int | None = None

        self._thread: QThread | None = None
        self._worker: DetectionWorker | GeometricWorker | None = None
        self._pending_auto_identify = False
        self._pending_watch_packet: FramePacket | None = None
        self._close_pending = False
        self._roi_positioned = False
        self._text_items: list[pg.TextItem] = []

        self._watch_ctrl = WatchFolderController(self)
        self._watch_ctrl.frame_ready.connect(self._on_watch_frame_ready)
        self._watch_ctrl.error_occurred.connect(
            lambda msg: self.statusBar().showMessage(f"热文件夹异常: {msg}", 6000)
        )

        self._build_ui()
        self._build_menus()
        self._restore_ui_state()
        self._refresh_camera_label()
        self._refresh_catalog_label()
        self._refresh_selection_summary()

    # ------------------------------------------------------------------ UI 构建
    def _build_ui(self) -> None:
        splitter = QSplitter(Qt.Orientation.Horizontal, self)
        self._splitter = splitter
        self.setCentralWidget(splitter)

        # --- 左侧控制栏 ---
        left_scroll = QScrollArea()
        left_scroll.setWidgetResizable(True)
        left_scroll.setMinimumWidth(310)
        left_panel = QWidget()
        left_layout = QVBoxLayout(left_panel)
        left_scroll.setWidget(left_panel)
        splitter.addWidget(left_scroll)

        # 1. 输入源与相机
        input_group = QGroupBox("1. 图像输入与相机")
        input_layout = QVBoxLayout(input_group)

        btn_row = QHBoxLayout()
        self._btn_open_img = QPushButton("打开单帧图像...")
        self._btn_open_img.clicked.connect(self._open_single_image)
        self._btn_watch_dir = QPushButton("热文件夹监听...")
        self._btn_watch_dir.clicked.connect(self._toggle_watch_folder)
        btn_row.addWidget(self._btn_open_img)
        btn_row.addWidget(self._btn_watch_dir)
        input_layout.addLayout(btn_row)

        self._watch_status_label = QLabel("输入模式：单帧 / 未开启监听")
        self._watch_status_label.setWordWrap(True)
        input_layout.addWidget(self._watch_status_label)

        in_form = QFormLayout()
        self._gray_combo = QComboBox()
        for gm in GRAY_MODES:
            self._gray_combo.addItem(gm)
        self._gray_combo.currentTextChanged.connect(self._on_gray_mode_changed)
        in_form.addRow("RGB 转灰度", self._gray_combo)
        input_layout.addLayout(in_form)

        self._chk_auto_extract = QCheckBox("热文件夹新图到达自动提取")
        self._chk_auto_extract.setChecked(True)
        self._chk_auto_identify = QCheckBox("提取后自动识别")
        self._chk_auto_identify.setChecked(False)
        input_layout.addWidget(self._chk_auto_extract)
        input_layout.addWidget(self._chk_auto_identify)

        cam_row = QHBoxLayout()
        self._btn_camera = QPushButton("相机内参配置...")
        self._btn_camera.clicked.connect(self._open_camera_dialog)
        cam_row.addWidget(self._btn_camera)
        input_layout.addLayout(cam_row)

        self._camera_label = QLabel()
        self._camera_label.setWordWrap(True)
        input_layout.addWidget(self._camera_label)
        left_layout.addWidget(input_group)

        # 2. 星表与算法
        cat_group = QGroupBox("2. 星表与几何算法")
        cat_layout = QVBoxLayout(cat_group)
        cat_form = QFormLayout()

        self._algo_combo = QComboBox()
        self._algo_combo.addItems(list(ALGORITHMS))
        self._algo_combo.currentTextChanged.connect(lambda: self._invalidate_recognition())
        cat_form.addRow("识别算法", self._algo_combo)

        self._idx_mag_spin = QDoubleSpinBox()
        self._idx_mag_spin.setRange(2.0, 9.0)
        self._idx_mag_spin.setSingleStep(0.5)
        self._idx_mag_spin.setValue(5.5)
        cat_form.addRow("索引星等上限", self._idx_mag_spin)

        self._idx_angle_spin = QDoubleSpinBox()
        self._idx_angle_spin.setRange(5.0, 90.0)
        self._idx_angle_spin.setSingleStep(1.0)
        self._idx_angle_spin.setValue(30.0)
        cat_form.addRow("索引最大角距 [deg]", self._idx_angle_spin)
        cat_layout.addLayout(cat_form)

        cat_btn_row = QHBoxLayout()
        self._btn_load_cat = QPushButton("加载星表(.mat)...")
        self._btn_load_cat.clicked.connect(self._load_mat_catalog_dialog)
        self._btn_load_idx = QPushButton("加载索引...")
        self._btn_load_idx.clicked.connect(self._load_mat_index_dialog)
        self._btn_rebuild_idx = QPushButton("重建索引")
        self._btn_rebuild_idx.clicked.connect(self._rebuild_pair_index)
        cat_btn_row.addWidget(self._btn_load_cat)
        cat_btn_row.addWidget(self._btn_load_idx)
        cat_btn_row.addWidget(self._btn_rebuild_idx)
        cat_layout.addLayout(cat_btn_row)

        self._catalog_label = QLabel()
        self._catalog_label.setWordWrap(True)
        cat_layout.addWidget(self._catalog_label)
        left_layout.addWidget(cat_group)

        # 3. 阶段 1 · ROI 与星点提取
        det_group = QGroupBox("3. 阶段 1 · 矩形 ROI 与星点提取")
        det_layout = QVBoxLayout(det_group)

        roi_row = QHBoxLayout()
        self._chk_use_roi = QCheckBox("启用矩形 ROI")
        self._chk_use_roi.setChecked(False)
        self._chk_use_roi.toggled.connect(self._on_roi_toggled)
        self._btn_reset_roi = QPushButton("重置 ROI 位置")
        self._btn_reset_roi.clicked.connect(self._reset_roi_box)
        roi_row.addWidget(self._chk_use_roi)
        roi_row.addWidget(self._btn_reset_roi)
        det_layout.addLayout(roi_row)

        det_form = QFormLayout()
        self._snr_spin = QDoubleSpinBox()
        self._snr_spin.setRange(1.0, 50.0)
        self._snr_spin.setSingleStep(0.5)
        self._snr_spin.setValue(4.0)
        self._snr_spin.valueChanged.connect(lambda: self._invalidate_detection())
        det_form.addRow("SNR 阈值", self._snr_spin)

        self._min_area_spin = QSpinBox()
        self._min_area_spin.setRange(1, 100)
        self._min_area_spin.setValue(2)
        self._min_area_spin.valueChanged.connect(lambda: self._invalidate_detection())
        det_form.addRow("最小连通面积 [px]", self._min_area_spin)
        det_layout.addLayout(det_form)

        det_btn_row = QHBoxLayout()
        self._btn_extract = QPushButton("提取星点")
        self._btn_extract.clicked.connect(self._run_detection)
        self._btn_export_csv = QPushButton("导出 CSV...")
        self._btn_export_csv.clicked.connect(self._export_csv)
        det_btn_row.addWidget(self._btn_extract)
        det_btn_row.addWidget(self._btn_export_csv)
        det_layout.addLayout(det_btn_row)
        left_layout.addWidget(det_group)

        # 4. 阶段 2 · 手动筛选与几何识别
        id_group = QGroupBox("4. 阶段 2 · 星点筛选与识别")
        id_layout = QVBoxLayout(id_group)

        self._selection_summary_label = QLabel()
        self._selection_summary_label.setWordWrap(True)
        id_layout.addWidget(self._selection_summary_label)

        mode_form = QFormLayout()
        self._click_mode_combo = QComboBox()
        self._click_mode_combo.addItem("点击剔除假星 (Ctrl+点锁定)", "exclude")
        self._click_mode_combo.addItem("点击锁定指定星点", "pin")
        self._click_mode_combo.addItem("仅选中高亮", "inspect")
        mode_form.addRow("图像点击模式", self._click_mode_combo)

        self._tol_spin = QDoubleSpinBox()
        self._tol_spin.setRange(0.001, 2.0)
        self._tol_spin.setDecimals(4)
        self._tol_spin.setSingleStep(0.005)
        self._tol_spin.setValue(0.03)
        self._tol_spin.valueChanged.connect(lambda: self._invalidate_recognition())
        mode_form.addRow("角距容差 [deg]", self._tol_spin)

        self._max_stars_spin = QSpinBox()
        self._max_stars_spin.setRange(0, 500)
        self._max_stars_spin.setValue(50)
        self._max_stars_spin.setSpecialValueText("不限")
        self._max_stars_spin.valueChanged.connect(lambda: self._invalidate_recognition())
        mode_form.addRow("最大输入星数", self._max_stars_spin)

        self._max_patterns_spin = QSpinBox()
        self._max_patterns_spin.setRange(0, 1000000)
        self._max_patterns_spin.setValue(0)
        self._max_patterns_spin.setSpecialValueText("不限")
        self._max_patterns_spin.valueChanged.connect(lambda: self._invalidate_recognition())
        mode_form.addRow("最大组合数", self._max_patterns_spin)
        id_layout.addLayout(mode_form)

        sel_btn_row = QHBoxLayout()
        self._btn_reset_sel = QPushButton("重置星点状态")
        self._btn_reset_sel.clicked.connect(self._reset_star_selection)
        self._btn_identify = QPushButton("开始识别")
        self._btn_identify.clicked.connect(self._run_identification)
        self._btn_one_click = QPushButton("一键提取+识别")
        self._btn_one_click.clicked.connect(self._run_one_click)
        sel_btn_row.addWidget(self._btn_reset_sel)
        sel_btn_row.addWidget(self._btn_identify)
        sel_btn_row.addWidget(self._btn_one_click)
        id_layout.addLayout(sel_btn_row)
        left_layout.addWidget(id_group)
        left_layout.addStretch(1)

        # --- 中央图像画布 ---
        center_widget = QWidget()
        center_layout = QVBoxLayout(center_widget)
        splitter.addWidget(center_widget)

        self._glw = pg.GraphicsLayoutWidget()
        self._plot = self._glw.addPlot(row=0, col=0)
        self._plot.setAspectLocked(True)
        self._plot.invertY(True)
        self._plot.setLabel("bottom", "X [px]")
        self._plot.setLabel("left", "Y [px]")

        self._img_item = pg.ImageItem(axisOrder="row-major")
        self._plot.addItem(self._img_item)

        self._hist = pg.HistogramLUTItem()
        self._hist.setImageItem(self._img_item)
        self._glw.addItem(self._hist, row=0, col=1)

        # 矩形 ROI 控件
        self._roi_item = pg.RectROI(
            [100, 100], [300, 200],
            pen=pg.mkPen("#38bdf8", width=2, style=Qt.PenStyle.DashLine),
            hoverPen=pg.mkPen("#7dd3fc", width=2.5),
            removable=False,
        )
        self._roi_item.setVisible(False)
        self._plot.addItem(self._roi_item)
        self._roi_item.sigRegionChangeFinished.connect(self._on_roi_changed)

        # 叠加散点与连线图层
        self._active_scatter = pg.ScatterPlotItem(
            size=13, pen=pg.mkPen("#facc15", width=1.6), brush=None, symbol="o"
        )
        self._excluded_scatter = pg.ScatterPlotItem(
            size=11, pen=pg.mkPen("#ef4444", width=1.8), brush=None, symbol="x"
        )
        self._pinned_scatter = pg.ScatterPlotItem(
            size=15, pen=pg.mkPen("#22d3ee", width=2.0), brush=None, symbol="d"
        )
        self._selected_scatter = pg.ScatterPlotItem(
            size=18, pen=pg.mkPen("#ec4899", width=2.0), brush=None, symbol="s"
        )
        self._reproj_scatter = pg.ScatterPlotItem(
            size=14, pen=pg.mkPen("#4ade80", width=1.5), brush=None, symbol="o"
        )
        self._matched_lines = pg.PlotDataItem(pen=pg.mkPen("#fb923c", width=2.0))
        # Display-only scatter layers must let clicks reach the star state layers.
        self._selected_scatter.setEnabled(False)
        self._reproj_scatter.setEnabled(False)

        for item in (
            self._matched_lines,
            self._reproj_scatter,
            self._active_scatter,
            self._excluded_scatter,
            self._pinned_scatter,
            self._selected_scatter,
        ):
            self._plot.addItem(item)

        self._active_scatter.sigClicked.connect(self._on_scatter_clicked)
        self._excluded_scatter.sigClicked.connect(self._on_scatter_clicked)
        self._pinned_scatter.sigClicked.connect(self._on_scatter_clicked)
        self._plot.scene().sigMouseMoved.connect(self._on_mouse_moved)

        center_layout.addWidget(self._glw, 1)

        # 底部工具栏与进度条
        toolbar = QHBoxLayout()
        btn_reset_view = QPushButton("整图复位")
        btn_reset_view.clicked.connect(self._reset_view)
        btn_auto_contrast = QPushButton("自动对比度")
        btn_auto_contrast.clicked.connect(self._auto_contrast_now)
        toolbar.addWidget(btn_reset_view)
        toolbar.addWidget(btn_auto_contrast)

        self._chk_show_roi = QCheckBox("ROI 框")
        self._chk_show_roi.setChecked(True)
        self._chk_show_det = QCheckBox("提取星点")
        self._chk_show_det.setChecked(True)
        self._chk_show_lines = QCheckBox("匹配连线")
        self._chk_show_lines.setChecked(True)
        self._chk_show_reproj = QCheckBox("全视场重投影")
        self._chk_show_reproj.setChecked(True)
        self._chk_show_labels = QCheckBox("编号/星号标签")
        self._chk_show_labels.setChecked(False)
        for chk in (
            self._chk_show_roi,
            self._chk_show_det,
            self._chk_show_lines,
            self._chk_show_reproj,
            self._chk_show_labels,
        ):
            chk.toggled.connect(self._refresh_overlays)
            toolbar.addWidget(chk)
        toolbar.addStretch(1)
        center_layout.addLayout(toolbar)

        status_row = QHBoxLayout()
        self._image_info_label = QLabel("未加载图像")
        self._pixel_label = QLabel("鼠标像素读数：—")
        self._progress = QProgressBar()
        self._progress.setMaximumWidth(180)
        self._progress.setVisible(False)
        status_row.addWidget(self._image_info_label, 1)
        status_row.addWidget(self._pixel_label, 1)
        status_row.addWidget(self._progress)
        center_layout.addLayout(status_row)

        # --- 右侧结果明细 ---
        self._tabs = QTabWidget()
        self._tabs.setMinimumWidth(340)
        splitter.addWidget(self._tabs)

        self._overview_text = QTextEdit()
        self._overview_text.setReadOnly(True)
        self._tabs.addTab(self._overview_text, "识别总览")

        self._star_model = DetailModel(
            ["#", "状态", "x [px]", "y [px]", "SNR", "面积", "HIP 星号"],
            check_column=1,
            on_toggle=self._toggle_star_from_table,
        )
        self._star_table = make_table(self._star_model)
        self._star_table.clicked.connect(self._on_star_table_clicked)
        self._star_table.doubleClicked.connect(self._on_star_table_double_clicked)
        self._tabs.addTab(self._star_table, "星点列表")

        self._pair_model = DetailModel(["星对", "HIP 星对", "观测角距 [°]", "星表角距 [°]", "残差 [″]"])
        self._pair_table = make_table(self._pair_model)
        pair_page = QWidget()
        pair_layout = QVBoxLayout(pair_page)
        self._fit_label = QLabel("拟合角误差：—")
        pair_layout.addWidget(self._fit_label)
        pair_layout.addWidget(self._pair_table)
        self._tabs.addTab(pair_page, "匹配明细")

        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setStretchFactor(2, 0)

    def _build_menus(self) -> None:
        menu = self.menuBar().addMenu("参数(&P)")
        act_load = menu.addAction("加载预设...")
        act_load.setShortcut("Ctrl+O")
        act_load.triggered.connect(self._load_preset_dialog)

        act_save = menu.addAction("保存预设...")
        act_save.setShortcut("Ctrl+S")
        act_save.triggered.connect(self._save_preset_dialog)

        act_default = menu.addAction("恢复默认参数")
        act_default.triggered.connect(self._restore_default_parameters)

        menu.addSeparator()
        startup_menu = menu.addMenu("启动行为")
        self._startup_group = QActionGroup(self)
        self._startup_actions = {}
        for mode, label in _STARTUP_MODES:
            act = startup_menu.addAction(label)
            act.setCheckable(True)
            act.setData(mode)
            act.triggered.connect(lambda _chk, m=mode: self._set_startup_mode(m))
            self._startup_group.addAction(act)
            self._startup_actions[mode] = act

    # ------------------------------------------------------------------ 输入与相机
    def _open_single_image(self) -> None:
        start_dir = ""
        if self._settings is not None:
            start_dir = str(self._settings.value("io/last_dir", ""))
        path, _ = QFileDialog.getOpenFileName(
            self,
            "打开星图图像",
            start_dir,
            "Images (*.tif *.tiff *.png *.jpg *.jpeg);;All Files (*)",
        )
        if not path:
            return
        if self._settings is not None:
            self._settings.setValue("io/last_dir", str(Path(path).parent))
        self.load_image_from_path(path)

    def load_image_from_path(self, path: str | Path) -> None:
        try:
            packet = load_image_file(path, gray_mode=self._gray_combo.currentText())
        except Exception as exc:
            QMessageBox.warning(self, "图像加载失败", str(exc))
            return
        self._apply_frame_packet(packet)

    def _apply_frame_packet(self, packet: FramePacket, *, reset_view: bool = True) -> None:
        self._packet = packet
        self._invalidate_detection()

        h, w = packet.shape
        set_frame_image(self._img_item, packet.image)
        auto_contrast(self._hist, packet.image)
        if reset_view:
            reset_image_view(self._plot, packet.image)
        if not self._roi_positioned:
            self._reset_roi_box()
            self._roi_positioned = False

        name = packet.source_path.name if packet.source_path else "内存图像"
        exif_str = f" | EXIF={packet.exif_focal_mm:.1f}mm" if packet.exif_focal_mm else ""
        self._image_info_label.setText(
            f"{name} | {w}×{h} | {packet.dtype_name} ({packet.gray_mode}){exif_str}"
        )

    def _toggle_watch_folder(self) -> None:
        if self._watch_ctrl.active_folder is not None:
            self._watch_ctrl.stop()
            self._pending_watch_packet = None
            self._btn_watch_dir.setText("热文件夹监听...")
            self._watch_status_label.setText("输入模式：监听已停止")
            return

        start_dir = ""
        if self._settings is not None:
            start_dir = str(self._settings.value("io/last_watch_dir", ""))
        folder = QFileDialog.getExistingDirectory(self, "选择热文件夹目录", start_dir)
        if not folder:
            return
        if self._settings is not None:
            self._settings.setValue("io/last_watch_dir", folder)
        self._watch_ctrl.start(folder, gray_mode=self._gray_combo.currentText(), skip_existing=True)
        self._btn_watch_dir.setText("停止监听")
        self._watch_status_label.setText(f"正在监听：{folder}")

    @Slot(object)
    def _on_watch_frame_ready(self, packet: FramePacket) -> None:
        if self._thread is not None:
            self._pending_watch_packet = packet
            self.statusBar().showMessage("后台任务运行中，暂缓刷新新帧", 3000)
            return
        first_frame = self._packet is None
        self._apply_frame_packet(packet, reset_view=first_frame)
        self.statusBar().showMessage(f"热文件夹已加载新帧: {packet.source_path.name}", 4000)
        if self._chk_auto_extract.isChecked():
            self._pending_auto_identify = self._chk_auto_identify.isChecked()
            self._run_detection()

    def _on_gray_mode_changed(self, mode: str) -> None:
        self._watch_ctrl.set_gray_mode(mode)
        if self._packet is not None and self._packet.source_path is not None and self._packet.source_path.is_file():
            self.load_image_from_path(self._packet.source_path)

    def _open_camera_dialog(self) -> None:
        dlg = CameraProfileDialog(
            self._camera_profile,
            image_shape=None if self._packet is None else self._packet.shape,
            exif_focal_mm=None if self._packet is None else self._packet.exif_focal_mm,
            parent=self,
        )
        if dlg.exec():
            self._camera_profile = dlg.build_profile()
            self._refresh_camera_label()
            self._invalidate_recognition()

    def _refresh_camera_label(self) -> None:
        cam = camera_model_from_profile(self._camera_profile)
        self._camera_label.setText(
            f"当前：{self._camera_profile.name}\n"
            f"{cam.width}×{cam.height} | f={self._camera_profile.focal_length_mm:.1f}mm "
            f"({cam.focal_length_px:.0f}px) | 对角视场 {cam.fov_diagonal_deg:.1f}°"
        )

    # ------------------------------------------------------------------ 星表与索引
    def _load_mat_catalog_dialog(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "加载 .mat 星表", "", "MAT Files (*.mat)")
        if not path:
            return
        try:
            self._catalog = load_mat_catalog(path)
            self._catalog_kind = "mat"
            self._catalog_path = path
            self._rebuild_pair_index()
        except Exception as exc:
            QMessageBox.warning(self, "星表加载失败", str(exc))

    def _load_mat_index_dialog(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "加载预构建星对索引 (.mat)", "", "MAT Files (*.mat)")
        if not path:
            return
        try:
            self._pair_index = load_mat_pair_index(path)
            self._index_path = path
            self._refresh_catalog_label()
            self._invalidate_recognition()
        except Exception as exc:
            QMessageBox.warning(self, "索引加载失败", str(exc))

    def _rebuild_pair_index(self) -> None:
        self._pair_index = build_pair_angle_index(
            self._catalog,
            max_mag=float(self._idx_mag_spin.value()),
            max_angle_deg=float(self._idx_angle_spin.value()),
        )
        self._index_path = None
        self._refresh_catalog_label()
        self._invalidate_recognition()

    def _refresh_catalog_label(self) -> None:
        idx = self._pair_index
        src = "合成星表" if self._catalog_kind == "synthetic" else Path(self._catalog_path or "").name
        self._catalog_label.setText(
            f"星表：{src} ({len(self._catalog.ids)} 星)\n"
            f"索引：{len(idx.star_ids)} 星 | {len(idx.angles_rad)} 星对 | "
            f"≤{idx.max_mag:.1f} 等 | ≤{np.rad2deg(idx.max_angle_rad):.1f}°"
        )

    # ------------------------------------------------------------------ ROI 与提取
    def _on_roi_toggled(self, checked: bool) -> None:
        self._roi_item.setVisible(checked and self._chk_show_roi.isChecked())
        self._invalidate_detection()

    def _on_roi_changed(self) -> None:
        self._roi_positioned = True
        if self._chk_use_roi.isChecked():
            self._invalidate_detection()

    def _reset_roi_box(self) -> None:
        if self._packet is None:
            self._roi_item.setPos([50, 50], finish=False)
            self._roi_item.setSize([200, 150])
            return
        h, w = self._packet.shape
        self._roi_item.setPos([w * 0.15, h * 0.10], finish=False)
        self._roi_item.setSize([w * 0.70, h * 0.65])

    def _roi_geometry(self) -> RectROI:
        pos = self._roi_item.pos()
        size = self._roi_item.size()
        return RectROI(float(pos.x()), float(pos.y()), float(size.x()), float(size.y()))

    def _current_roi(self) -> RectROI | None:
        return self._roi_geometry() if self._chk_use_roi.isChecked() else None

    def _run_detection(self) -> None:
        if self._thread is not None:
            return
        if self._packet is None:
            self._pending_auto_identify = False
            QMessageBox.information(self, "提示", "请先打开星图或开启热文件夹监听。")
            return

        cfg = DetectionConfig(
            threshold_snr=float(self._snr_spin.value()),
            min_area_px=int(self._min_area_spin.value()),
        )
        try:
            roi = self._current_roi()
        except ValueError:
            self._pending_auto_identify = False
            self.statusBar().showMessage("矩形 ROI 宽高须大于零，请调整或重置 ROI。", 5000)
            return
        self._invalidate_detection()
        self._set_busy(True, "正在提取星点...")
        self._start_worker(DetectionWorker(self._packet.image, roi, cfg), self._on_detection_finished)

    @Slot(object)
    def _on_detection_finished(self, result: SingleFrameDetectionResult) -> None:
        if not self._finish_worker():
            return
        self._detection = result
        self._selection = StarSelectionManager.from_detections(result.detections)
        self._result = None
        self._selected_star_idx = None
        self._refresh_selection_summary()
        self._refresh_star_table()
        self._refresh_overlays()
        self._refresh_overview()
        self._tabs.setCurrentIndex(1)
        self.statusBar().showMessage(
            f"提取完成：共 {result.count} 颗候选星（耗时 {result.elapsed_s * 1000:.1f} ms）", 5000
        )
        if self._pending_auto_identify:
            self._pending_auto_identify = False
            self._run_identification()
        self._load_pending_watch_frame()

    def _export_csv(self) -> None:
        if self._detection is None:
            QMessageBox.information(self, "提示", "请先提取星点。")
            return
        path, _ = QFileDialog.getSaveFileName(self, "导出星点 CSV", "detections.csv", "CSV (*.csv)")
        if not path:
            return
        write_detections_csv(
            self._detection,
            path,
            states=[s.value for s in self._selection.states],
        )
        self.statusBar().showMessage(f"已导出：{path}", 4000)

    # ------------------------------------------------------------------ 手动点选与识别
    @Slot(object, object, object)
    def _on_scatter_clicked(self, _plot_item, points, event) -> None:
        if not points or self._detection is None or self._thread is not None:
            return
        idx = int(points[0].data())
        self._selected_star_idx = idx
        mods = event.modifiers()
        mode = self._click_mode_combo.currentData()

        if mods & Qt.KeyboardModifier.ControlModifier or mode == "pin":
            self._selection.toggle_pin(idx)
        elif mode == "exclude":
            self._selection.toggle_exclude(idx)
        else:
            self._refresh_overlays()
            self._star_table.selectRow(idx)
            return

        self._invalidate_recognition()
        self._refresh_selection_summary()
        self._star_table.selectRow(idx)

    def _reset_star_selection(self) -> None:
        self._selection.reset_all()
        self._invalidate_recognition()
        self._refresh_selection_summary()

    def _toggle_star_from_table(self, index: int) -> None:
        self._selected_star_idx = index
        self._selection.toggle_exclude(index)
        self._invalidate_recognition()
        self._refresh_selection_summary()
        self._star_table.selectRow(index)

    def _refresh_selection_summary(self) -> None:
        a, p, e = self._selection.counts_summary()
        self._selection_summary_label.setText(
            f"可用: {a} | 锁定: {p} | 已剔除: {e}（总计 {self._selection.count}）"
        )

    def _run_one_click(self) -> None:
        self._pending_auto_identify = True
        self._run_detection()

    def _run_identification(self) -> None:
        if self._thread is not None:
            return
        if self._detection is None:
            QMessageBox.information(self, "提示", "请先执行阶段 1 提取星点。")
            return

        cfg = GeometricConfig(
            angle_tolerance_deg=float(self._tol_spin.value()),
            max_stars=int(self._max_stars_spin.value()),
            max_patterns=int(self._max_patterns_spin.value()),
        )
        algo = self._algo_combo.currentText()
        cls = TriangleRecognizer if algo == "Triangle" else PyramidRecognizer
        recognizer = cls(self._pair_index, cfg=cfg)
        camera = camera_model_from_profile(self._camera_profile)

        self._set_busy(True, f"正在运行 {algo} 识别...")
        worker = GeometricWorker(
            recognizer,
            self._detection.detections.xy_px,
            camera,
            active_mask=self._selection.active_mask(),
            pinned_indices=self._selection.pinned_indices(),
            detection_s=self._detection.elapsed_s,
            catalog=self._catalog,
            reproj_max_mag=6.5,
            reproj_radius_px=5.0,
        )
        self._start_worker(worker, self._on_identification_finished)

    @Slot(object)
    def _on_identification_finished(self, result: RecognitionResult) -> None:
        if not self._finish_worker():
            return
        self._result = result
        self._refresh_overlays()
        self._refresh_star_table()
        self._refresh_pair_table()
        self._refresh_overview()
        self._tabs.setCurrentIndex(0)
        msg = (
            f"{result.algo_name} 识别成功"
            if result.accepted
            else f"{result.algo_name} 未识别 ({result.diagnostics.get('termination', '')})"
        )
        self.statusBar().showMessage(msg, 5000)
        self._load_pending_watch_frame()

    def _start_worker(self, worker: DetectionWorker | GeometricWorker, on_finished) -> None:
        thread = QThread(self)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.finished.connect(on_finished)
        worker.failed.connect(self._on_worker_failed)
        worker.finished.connect(thread.quit, Qt.ConnectionType.DirectConnection)
        worker.failed.connect(thread.quit, Qt.ConnectionType.DirectConnection)
        thread.finished.connect(worker.deleteLater)
        thread.finished.connect(thread.deleteLater)
        self._thread = thread
        self._worker = worker
        thread.start()

    def _finish_worker(self) -> bool:
        self._thread.wait()
        self._thread = None
        self._worker = None
        self._set_busy(False)
        if self._close_pending:
            self._close_pending = False
            self.close()
            return False
        return True

    def _load_pending_watch_frame(self) -> None:
        if self._thread is None and self._pending_watch_packet is not None:
            packet = self._pending_watch_packet
            self._pending_watch_packet = None
            self._on_watch_frame_ready(packet)

    @Slot(str)
    def _on_worker_failed(self, error_msg: str) -> None:
        self._pending_auto_identify = False
        if self._finish_worker():
            QMessageBox.warning(self, "执行失败", error_msg)
            self._load_pending_watch_frame()

    # ------------------------------------------------------------------ 视图与明细刷新
    def _invalidate_detection(self) -> None:
        if self._suspend_invalidation:
            return
        self._detection = None
        self._selection = StarSelectionManager(0)
        self._result = None
        self._selected_star_idx = None
        self._refresh_selection_summary()
        self._refresh_star_table()
        self._refresh_pair_table()
        self._refresh_overlays()
        self._refresh_overview()

    def _invalidate_recognition(self) -> None:
        if self._suspend_invalidation:
            return
        self._result = None
        self._refresh_star_table()
        self._refresh_pair_table()
        self._refresh_overlays()
        self._refresh_overview()

    def _clear_text_items(self) -> None:
        for item in self._text_items:
            self._plot.removeItem(item)
        self._text_items.clear()

    def _refresh_overlays(self) -> None:
        self._clear_text_items()
        self._roi_item.setVisible(self._chk_use_roi.isChecked() and self._chk_show_roi.isChecked())

        if self._detection is None or not self._chk_show_det.isChecked():
            for sc in (
                self._active_scatter,
                self._excluded_scatter,
                self._pinned_scatter,
                self._selected_scatter,
            ):
                sc.setData([], [])
        else:
            xy = self._detection.detections.xy_px
            states = self._selection.states
            active_spots, excl_spots, pin_spots = [], [], []
            for idx, (pt, st) in enumerate(zip(xy, states)):
                spot = {"pos": (float(pt[0]), float(pt[1])), "data": idx}
                if st == StarState.ACTIVE:
                    active_spots.append(spot)
                elif st == StarState.EXCLUDED:
                    excl_spots.append(spot)
                else:
                    pin_spots.append(spot)
            self._active_scatter.setData(active_spots)
            self._excluded_scatter.setData(excl_spots)
            self._pinned_scatter.setData(pin_spots)

            if self._selected_star_idx is not None and 0 <= self._selected_star_idx < len(xy):
                sx, sy = xy[self._selected_star_idx]
                self._selected_scatter.setData([float(sx)], [float(sy)])
            else:
                self._selected_scatter.setData([], [])

            if self._chk_show_labels.isChecked():
                matched_map = self._matched_star_map()
                for idx in range(min(len(xy), 200)):
                    hip = matched_map.get(idx)
                    txt = f"#{idx + 1} (HIP {hip})" if hip is not None else f"#{idx + 1}"
                    ti = pg.TextItem(txt, color="#fef08a", anchor=(0, 1))
                    ti.setPos(float(xy[idx, 0]), float(xy[idx, 1]))
                    self._plot.addItem(ti)
                    self._text_items.append(ti)

        # 匹配连线
        if (
            self._result is not None
            and self._result.accepted
            and self._detection is not None
            and self._chk_show_lines.isChecked()
        ):
            idxs = self._result.diagnostics.get("matched_detection_indices", [])
            xy = self._detection.detections.xy_px
            xs, ys = [], []
            for i, j in combinations(idxs, 2):
                xs.extend([float(xy[i, 0]), float(xy[j, 0]), np.nan])
                ys.extend([float(xy[i, 1]), float(xy[j, 1]), np.nan])
            self._matched_lines.setData(xs, ys)
        else:
            self._matched_lines.setData([], [])

        # 全视场重投影
        if (
            self._result is not None
            and self._result.accepted
            and self._result.reprojection is not None
            and self._chk_show_reproj.isChecked()
        ):
            rp = self._result.reprojection
            if rp.xy_proj_px.shape[0] > 0:
                self._reproj_scatter.setData(rp.xy_proj_px[:, 0], rp.xy_proj_px[:, 1])
            else:
                self._reproj_scatter.setData([], [])
        else:
            self._reproj_scatter.setData([], [])

    def _matched_star_map(self) -> dict[int, int]:
        if self._result is None or not self._result.accepted or self._result.matched_star_ids is None:
            return {}
        idxs = self._result.diagnostics.get("matched_detection_indices", [])
        return {int(d): int(s) for d, s in zip(idxs, self._result.matched_star_ids)}

    def _refresh_star_table(self) -> None:
        if self._detection is None:
            self._star_model.replace(0)
            return
        det = self._detection.detections
        states = self._selection.states
        matched_map = self._matched_star_map()
        state_zh = {
            StarState.ACTIVE: "可用",
            StarState.EXCLUDED: "剔除",
            StarState.PINNED: "锁定",
        }

        def get_row(r: int):
            hip = matched_map.get(r)
            return [
                r + 1,
                state_zh[states[r]],
                f"{det.xy_px[r, 0]:.2f}",
                f"{det.xy_px[r, 1]:.2f}",
                f"{det.peak_snr[r]:.2f}",
                int(det.area_px[r]),
                "—" if hip is None else str(hip),
            ]

        self._star_model.replace(
            len(det.xy_px), get_row, is_checked=lambda row: states[row] != StarState.EXCLUDED
        )

    def _refresh_pair_table(self) -> None:
        if (
            self._result is None
            or not self._result.accepted
            or self._result.matched_star_ids is None
            or self._detection is None
        ):
            self._pair_model.replace(0)
            self._fit_label.setText("拟合角误差：—")
            return
        idxs = self._result.diagnostics["matched_detection_indices"]
        fit_arcsec = self._result.diagnostics["matched_residuals_deg"] * 3600.0
        fit_rms = float(np.sqrt(np.mean(fit_arcsec**2)))
        self._fit_label.setText(f"拟合角误差：RMS {fit_rms:.2f}″ | 最大 {np.max(fit_arcsec):.2f}″")
        sids = self._result.matched_star_ids
        camera = camera_model_from_profile(self._camera_profile)
        rays = pixels_to_unit_rays(self._detection.detections.xy_px[idxs], camera)
        id_to_dir = {
            int(sid): d
            for sid, d in zip(self._pair_index.star_ids, self._pair_index.star_dirs)
        }
        rows = []
        for (a, i), (b, j) in combinations(enumerate(idxs), 2):
            ang_obs = float(np.rad2deg(angular_separation(rays[a], rays[b])))
            da, db = id_to_dir[int(sids[a])], id_to_dir[int(sids[b])]
            ang_cat = float(np.rad2deg(angular_separation(da, db)))
            res_arcsec = (ang_obs - ang_cat) * 3600.0
            rows.append([
                f"#{int(i) + 1} - #{int(j) + 1}",
                f"{int(sids[a])} - {int(sids[b])}",
                f"{ang_obs:.5f}",
                f"{ang_cat:.5f}",
                f"{res_arcsec:+.2f}",
            ])
        self._pair_model.replace(len(rows), lambda r: rows[r])

    def _refresh_overview(self) -> None:
        lines: list[str] = []
        if self._packet is not None:
            lines.append(f"图像尺寸：{self._packet.shape[1]} × {self._packet.shape[0]}")
        if self._detection is not None:
            lines.append(
                f"提取星点：{self._detection.count} 颗（耗时 {self._detection.elapsed_s * 1000:.1f} ms）"
            )
        if self._result is None:
            lines.append("\n尚未运行几何识别。")
            self._overview_text.setPlainText("\n".join(lines))
            return

        res = self._result
        diag = res.diagnostics
        lines.append("")
        lines.append(f"算法：{res.algo_name}")
        lines.append(f"状态：{'识别成功' if res.accepted else '未识别'}（{diag.get('termination', '')}）")
        lines.append(
            f"输入可用星：{diag.get('input_count', 0)}（锁定 {diag.get('pinned_count', 0)}，已剔除 {diag.get('excluded_count', 0)}）"
        )
        lines.append(
            f"测试组合数：{diag.get('patterns_tested', 0)} / {diag.get('patterns_total', 0)} "
            f"| 歧义跳过：{diag.get('ambiguous_patterns', 0)}"
        )
        lines.append(f"匹配耗时：{res.timings_s.get('match_s', 0.0) * 1000:.2f} ms")

        if res.accepted and res.R_est is not None:
            ra, dec, roll = rotation_to_ra_dec_roll_deg(res.R_est)
            lines.append("")
            lines.append(f"光轴指向 (ICRF)：RA = {ra:.4f}°, Dec = {dec:.4f}°, Roll = {roll:.4f}°")
            if res.matched_star_ids is not None:
                lines.append("匹配种子星 HIP：" + ", ".join(str(int(s)) for s in res.matched_star_ids))
            if res.reprojection is not None:
                rp = res.reprojection
                rms_txt = "—" if rp.rms_px is None else f"{rp.rms_px:.2f} px"
                lines.append(
                    f"观察性全视场重投影：视场内星表星 {len(rp.star_ids)} 颗 | "
                    f"匹配内点 {rp.inlier_count} 颗 (≤{rp.match_radius_px:.1f}px) | RMS={rms_txt}"
                )

        self._overview_text.setPlainText("\n".join(lines))

    @Slot(QModelIndex)
    def _on_star_table_clicked(self, index: QModelIndex) -> None:
        if not index.isValid():
            return
        self._selected_star_idx = int(index.row())
        self._refresh_overlays()

    @Slot(QModelIndex)
    def _on_star_table_double_clicked(self, index: QModelIndex) -> None:
        if not index.isValid() or self._detection is None:
            return
        r = int(index.row())
        x, y = self._detection.detections.xy_px[r]
        self._plot.setRange(xRange=(x - 40, x + 40), yRange=(y - 40, y + 40), padding=0)

    def _on_mouse_moved(self, pos) -> None:
        if self._packet is None or not self._plot.sceneBoundingRect().contains(pos):
            return
        pt = self._plot.vb.mapSceneToView(pos)
        self._pixel_label.setText(pixel_readout(self._packet.image, pt))

    def _reset_view(self) -> None:
        if self._packet is not None:
            reset_image_view(self._plot, self._packet.image)

    def _auto_contrast_now(self) -> None:
        if self._packet is not None:
            auto_contrast(self._hist, self._packet.image)

    def _set_busy(self, busy: bool, text: str = "") -> None:
        self._progress.setVisible(busy)
        self._progress.setRange(0, 0 if busy else 1)
        self.menuBar().setEnabled(not busy)
        self._roi_item.setEnabled(not busy)
        for widget in (
            self._btn_open_img,
            self._btn_camera,
            self._algo_combo,
            self._btn_load_cat,
            self._btn_load_idx,
            self._btn_rebuild_idx,
            self._btn_extract,
            self._btn_identify,
            self._btn_one_click,
            self._chk_use_roi,
            self._btn_reset_roi,
            self._snr_spin,
            self._min_area_spin,
            self._tol_spin,
            self._max_stars_spin,
            self._max_patterns_spin,
            self._btn_reset_sel,
            self._star_table,
        ):
            widget.setEnabled(not busy)
        if text:
            self.statusBar().showMessage(text)

    # ------------------------------------------------------------------ 参数快照与预设
    def _capture_snapshot(self, name: str = "last") -> ParameterSnapshot:
        try:
            roi = self._roi_geometry() if self._roi_positioned else None
        except ValueError:
            roi = None
        return ParameterSnapshot(
            name=name,
            algorithm=self._algo_combo.currentText(),
            use_roi=self._chk_use_roi.isChecked(),
            roi=roi,
            camera=self._camera_profile,
            detection=DetectionConfig(
                threshold_snr=float(self._snr_spin.value()),
                min_area_px=int(self._min_area_spin.value()),
            ),
            geometric=GeometricConfig(
                angle_tolerance_deg=float(self._tol_spin.value()),
                max_stars=int(self._max_stars_spin.value()),
                max_patterns=int(self._max_patterns_spin.value()),
            ),
            input_opts=InputOptions(
                gray_mode=self._gray_combo.currentText(),
                auto_extract_on_watch=self._chk_auto_extract.isChecked(),
                auto_identify_on_watch=self._chk_auto_identify.isChecked(),
            ),
            view=ViewOptions(
                show_roi=self._chk_show_roi.isChecked(),
                show_detections=self._chk_show_det.isChecked(),
                show_matched_lines=self._chk_show_lines.isChecked(),
                show_reprojection=self._chk_show_reproj.isChecked(),
                show_labels=self._chk_show_labels.isChecked(),
            ),
        )

    def _apply_snapshot(self, snap: ParameterSnapshot) -> None:
        self._suspend_invalidation = True
        try:
            self._camera_profile = snap.camera
            self._algo_combo.setCurrentText(snap.algorithm)
            self._chk_use_roi.setChecked(snap.use_roi)
            if snap.roi is None:
                self._reset_roi_box()
                self._roi_positioned = False
            else:
                self._roi_item.setPos([snap.roi.x0, snap.roi.y0], finish=False)
                self._roi_item.setSize([snap.roi.width, snap.roi.height])
                self._roi_positioned = True
            self._snr_spin.setValue(snap.detection.threshold_snr)
            self._min_area_spin.setValue(snap.detection.min_area_px)
            self._tol_spin.setValue(snap.geometric.angle_tolerance_deg)
            self._max_stars_spin.setValue(snap.geometric.max_stars)
            self._max_patterns_spin.setValue(snap.geometric.max_patterns)
            self._gray_combo.setCurrentText(snap.input_opts.gray_mode)
            self._chk_auto_extract.setChecked(snap.input_opts.auto_extract_on_watch)
            self._chk_auto_identify.setChecked(snap.input_opts.auto_identify_on_watch)
            self._chk_show_roi.setChecked(snap.view.show_roi)
            self._chk_show_det.setChecked(snap.view.show_detections)
            self._chk_show_lines.setChecked(snap.view.show_matched_lines)
            self._chk_show_reproj.setChecked(snap.view.show_reprojection)
            self._chk_show_labels.setChecked(snap.view.show_labels)
        finally:
            self._suspend_invalidation = False
        self._refresh_camera_label()
        self._invalidate_detection()

    def _load_preset_dialog(self) -> None:
        presets_dir = default_presets_dir()
        presets_dir.mkdir(parents=True, exist_ok=True)
        path, _ = QFileDialog.getOpenFileName(self, "加载参数预设", str(presets_dir), "JSON (*.json)")
        if not path:
            return
        try:
            self._apply_snapshot(load_preset(path))
            self.statusBar().showMessage(f"已加载预设：{Path(path).name}", 4000)
        except Exception as exc:
            QMessageBox.warning(self, "预设加载失败", str(exc))

    def _save_preset_dialog(self) -> None:
        presets_dir = default_presets_dir()
        presets_dir.mkdir(parents=True, exist_ok=True)
        path, _ = QFileDialog.getSaveFileName(
            self, "保存参数预设", str(presets_dir / "preset.json"), "JSON (*.json)"
        )
        if not path:
            return
        try:
            save_preset(self._capture_snapshot(Path(path).stem), path)
            self.statusBar().showMessage(f"已保存预设：{Path(path).name}", 4000)
        except Exception as exc:
            QMessageBox.warning(self, "预设保存失败", str(exc))

    def _restore_default_parameters(self) -> None:
        self._apply_snapshot(default_parameter_snapshot())

    def _set_startup_mode(self, mode: str) -> None:
        if self._settings is not None:
            self._settings.setValue("startup/mode", mode)

    def _restore_ui_state(self) -> None:
        if self._settings is None:
            return
        geom = self._settings.value("ui/window_geometry")
        if geom is not None:
            self.restoreGeometry(geom)
        sizes = self._settings.value("ui/splitter_sizes")
        if sizes:
            self._splitter.setSizes([int(x) for x in sizes])
        mode = str(self._settings.value("startup/mode", "last"))
        if mode in self._startup_actions:
            self._startup_actions[mode].setChecked(True)

    def apply_startup_parameters(self) -> None:
        if self._settings is None:
            return
        mode = str(self._settings.value("startup/mode", "last"))
        raw = self._settings.value("params/last")
        if mode == "ask" and raw:
            answer = QMessageBox.question(
                self, "恢复启动参数", "是否恢复上次使用的参数？",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.Yes,
            )
            mode = "last" if answer == QMessageBox.StandardButton.Yes else "default"
        if mode == "last" and raw:
            try:
                self._apply_snapshot(snapshot_from_json(str(raw)))
            except Exception as exc:
                self.statusBar().showMessage(f"上次参数恢复失败：{exc}", 5000)

    def closeEvent(self, event) -> None:
        self._watch_ctrl.stop()
        self._pending_watch_packet = None
        if self._thread is not None:
            self._close_pending = True
            event.ignore()
            return
        if self._settings is not None:
            self._settings.setValue("ui/window_geometry", self.saveGeometry())
            self._settings.setValue("ui/splitter_sizes", self._splitter.sizes())
            self._settings.setValue("params/last", snapshot_to_json(self._capture_snapshot("last")))
        super().closeEvent(event)
