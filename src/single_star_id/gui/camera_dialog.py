"""相机内参配置对话框（支持常用预设、EXIF 焦距参考与 JSON 导入导出）。"""

from __future__ import annotations

from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
)

from single_star_id.core.camera import camera_model_from_profile
from single_star_id.core.types import CameraProfile
from single_star_id.io.camera_profile_io import (
    builtin_camera_presets,
    load_camera_profile,
    save_camera_profile,
)


class CameraProfileDialog(QDialog):
    """编辑 CameraProfile 参数的模态对话框。"""

    def __init__(
        self,
        profile: CameraProfile,
        *,
        image_shape: tuple[int, int] | None = None,
        exif_focal_mm: float | None = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("相机内参与镜头配置")
        self.resize(460, 440)
        self._presets = builtin_camera_presets()
        self._image_shape = image_shape
        self._exif_focal_mm = exif_focal_mm

        layout = QVBoxLayout(self)

        preset_row = QHBoxLayout()
        self._preset_combo = QComboBox()
        self._preset_combo.addItem("选择内置预设...", None)
        for key, item in self._presets.items():
            self._preset_combo.addItem(item.name, key)
        self._preset_combo.currentIndexChanged.connect(self._on_preset_selected)
        preset_row.addWidget(self._preset_combo, 1)

        btn_load = QPushButton("加载 JSON...")
        btn_load.clicked.connect(self._load_json)
        btn_save = QPushButton("保存 JSON...")
        btn_save.clicked.connect(self._save_json)
        preset_row.addWidget(btn_load)
        preset_row.addWidget(btn_save)
        layout.addLayout(preset_row)

        form = QFormLayout()
        self._name_edit = QLineEdit(profile.name)
        form.addRow("配置名称", self._name_edit)

        self._width_spin = QSpinBox()
        self._width_spin.setRange(16, 20000)
        self._width_spin.setValue(profile.width)
        self._height_spin = QSpinBox()
        self._height_spin.setRange(16, 20000)
        self._height_spin.setValue(profile.height)
        form.addRow("传感器宽度 [px]", self._width_spin)
        form.addRow("传感器高度 [px]", self._height_spin)

        if image_shape is not None:
            btn_match_img = QPushButton(f"匹配当前图像分辨率 ({image_shape[1]}×{image_shape[0]})")
            btn_match_img.clicked.connect(self._apply_image_shape)
            form.addRow("", btn_match_img)

        self._pitch_spin = QDoubleSpinBox()
        self._pitch_spin.setRange(0.1, 100.0)
        self._pitch_spin.setDecimals(3)
        self._pitch_spin.setValue(profile.pixel_size_um)
        form.addRow("像元尺寸 [µm]", self._pitch_spin)

        self._focal_spin = QDoubleSpinBox()
        self._focal_spin.setRange(1.0, 5000.0)
        self._focal_spin.setDecimals(2)
        self._focal_spin.setValue(profile.focal_length_mm)
        form.addRow("焦距 [mm]", self._focal_spin)

        if exif_focal_mm is not None:
            btn_exif = QPushButton(f"使用当前照片 EXIF 焦距 ({exif_focal_mm:.2f} mm)")
            btn_exif.clicked.connect(lambda: self._focal_spin.setValue(float(exif_focal_mm)))
            form.addRow("", btn_exif)

        self._ep1_spin = QDoubleSpinBox()
        self._ep1_spin.setRange(-10.0, 10.0)
        self._ep1_spin.setDecimals(6)
        self._ep1_spin.setValue(profile.ep1)
        self._ep2_spin = QDoubleSpinBox()
        self._ep2_spin.setRange(-10.0, 10.0)
        self._ep2_spin.setDecimals(6)
        self._ep2_spin.setValue(profile.ep2)
        self._eq1_spin = QDoubleSpinBox()
        self._eq1_spin.setRange(-10.0, 10.0)
        self._eq1_spin.setDecimals(6)
        self._eq1_spin.setValue(profile.eq1)
        self._eq2_spin = QDoubleSpinBox()
        self._eq2_spin.setRange(-10.0, 10.0)
        self._eq2_spin.setDecimals(6)
        self._eq2_spin.setValue(profile.eq2)
        form.addRow("畸变 ep1", self._ep1_spin)
        form.addRow("畸变 ep2", self._ep2_spin)
        form.addRow("畸变 eq1", self._eq1_spin)
        form.addRow("畸变 eq2", self._eq2_spin)

        layout.addLayout(form)

        self._fov_label = QLabel()
        layout.addWidget(self._fov_label)
        for w in (self._width_spin, self._height_spin, self._pitch_spin, self._focal_spin):
            w.valueChanged.connect(self._update_fov_label)
        self._update_fov_label()

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _apply_image_shape(self) -> None:
        if self._image_shape is None:
            return
        h, w = self._image_shape
        self._width_spin.setValue(int(w))
        self._height_spin.setValue(int(h))

    def _on_preset_selected(self, idx: int) -> None:
        key = self._preset_combo.itemData(idx)
        if key and key in self._presets:
            self._apply_profile(self._presets[key])

    def _apply_profile(self, profile: CameraProfile) -> None:
        self._name_edit.setText(profile.name)
        self._width_spin.setValue(profile.width)
        self._height_spin.setValue(profile.height)
        self._pitch_spin.setValue(profile.pixel_size_um)
        self._focal_spin.setValue(profile.focal_length_mm)
        self._ep1_spin.setValue(profile.ep1)
        self._ep2_spin.setValue(profile.ep2)
        self._eq1_spin.setValue(profile.eq1)
        self._eq2_spin.setValue(profile.eq2)

    def build_profile(self) -> CameraProfile:
        return CameraProfile(
            name=self._name_edit.text().strip() or "Custom Camera",
            width=int(self._width_spin.value()),
            height=int(self._height_spin.value()),
            pixel_size_um=float(self._pitch_spin.value()),
            focal_length_mm=float(self._focal_spin.value()),
            ep1=float(self._ep1_spin.value()),
            ep2=float(self._ep2_spin.value()),
            eq1=float(self._eq1_spin.value()),
            eq2=float(self._eq2_spin.value()),
        )

    def _update_fov_label(self) -> None:
        try:
            cam = camera_model_from_profile(self.build_profile())
            self._fov_label.setText(
                f"等效焦距: {cam.focal_length_px:.1f} px | 对角视场: {cam.fov_diagonal_deg:.2f}°"
            )
        except Exception as exc:
            self._fov_label.setText(f"参数无效: {exc}")

    def _load_json(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "加载相机配置", "", "JSON (*.json)")
        if not path:
            return
        try:
            self._apply_profile(load_camera_profile(path))
        except Exception as exc:
            QMessageBox.warning(self, "加载失败", str(exc))

    def _save_json(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "保存相机配置", "camera_profile.json", "JSON (*.json)")
        if not path:
            return
        try:
            save_camera_profile(self.build_profile(), path)
        except Exception as exc:
            QMessageBox.warning(self, "保存失败", str(exc))
