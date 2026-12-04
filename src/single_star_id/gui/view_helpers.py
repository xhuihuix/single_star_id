"""图像几何显示与只读表格辅助函数（继承 star_id 规范）。"""

from __future__ import annotations

import numpy as np
from PySide6.QtCore import QAbstractTableModel, QModelIndex, QRectF, Qt
from PySide6.QtWidgets import QAbstractItemView, QHeaderView, QTableView


def set_frame_image(item, img: np.ndarray) -> None:
    h, w = img.shape
    item.setImage(img, autoLevels=False)
    item.setRect(QRectF(-0.5, -0.5, w, h))


def reset_image_view(plot, img: np.ndarray) -> None:
    h, w = img.shape
    plot.setRange(xRange=(-0.5, w - 0.5), yRange=(-0.5, h - 0.5), padding=0)


def auto_contrast(hist, img: np.ndarray) -> None:
    stride = max(1, int(np.ceil(np.sqrt(img.size / 500_000))))
    sample = img[::stride, ::stride]
    sample = sample[np.isfinite(sample)]
    lo, hi = np.percentile(sample, [2, 99.8]) if sample.size else (0.0, 1.0)
    hist.setLevels(float(lo), float(hi if hi > lo else lo + 1.0))


def pixel_readout(img: np.ndarray | None, pt) -> str:
    if img is None:
        return "鼠标像素读数：—"
    ix, iy = int(np.floor(pt.x() + 0.5)), int(np.floor(pt.y() + 0.5))
    h, w = img.shape
    if 0 <= ix < w and 0 <= iy < h:
        invalid = not np.isfinite(img[iy, ix])
        return f"x={pt.x():.2f}, y={pt.y():.2f} | 像素[{iy}, {ix}] DN={img[iy, ix]:.6g}" + (
            "（无效）" if invalid else ""
        )
    return "鼠标像素读数：—"


def make_table(model: QAbstractTableModel) -> QTableView:
    table = QTableView()
    table.setModel(model)
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    table.setAlternatingRowColors(True)
    table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
    table.verticalHeader().hide()
    return table


class DetailModel(QAbstractTableModel):
    """支持可选状态复选框的虚拟表格模型。"""

    def __init__(self, headers: list[str], parent=None, *, check_column=None, on_toggle=None) -> None:
        super().__init__(parent)
        self.headers = headers
        self.count = 0
        self.get_row = None
        self.is_checked = None
        self.check_column = check_column
        self.on_toggle = on_toggle

    def replace(self, count: int = 0, get_row=None, *, is_checked=None) -> None:
        self.beginResetModel()
        self.count, self.get_row = count, get_row
        self.is_checked = is_checked
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else self.count

    def columnCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.headers)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or not 0 <= index.row() < self.count:
            return None
        if role == Qt.ItemDataRole.DisplayRole:
            return str(self.get_row(index.row())[index.column()])
        if role == Qt.ItemDataRole.CheckStateRole and index.column() == self.check_column:
            return Qt.CheckState.Checked if self.is_checked(index.row()) else Qt.CheckState.Unchecked
        if role == Qt.ItemDataRole.TextAlignmentRole:
            return int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        return None

    def flags(self, index):
        flags = super().flags(index)
        if index.isValid() and index.column() == self.check_column:
            flags |= Qt.ItemFlag.ItemIsUserCheckable
        return flags

    def setData(self, index, value, role=Qt.ItemDataRole.EditRole):
        if (
            role != Qt.ItemDataRole.CheckStateRole
            or not index.isValid()
            or index.column() != self.check_column
        ):
            return False
        checked = Qt.CheckState(value) == Qt.CheckState.Checked
        if checked != self.is_checked(index.row()):
            self.on_toggle(index.row())
        return True

    def headerData(self, section: int, orientation, role=Qt.ItemDataRole.DisplayRole):
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            return self.headers[section]
        return super().headerData(section, orientation, role)
