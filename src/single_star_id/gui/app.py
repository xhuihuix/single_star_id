"""SingleStarID Qt 应用启动入口。"""

from __future__ import annotations

import sys


def launch_gui() -> int:
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication
    import pyqtgraph as pg

    from .main_window import SingleStarIDMainWindow

    pg.setConfigOptions(imageAxisOrder="row-major", antialias=True)
    app = QApplication.instance() or QApplication(sys.argv)
    app.setOrganizationName("SingleStarID")
    app.setApplicationName("SingleStarID")
    settings = QSettings("SingleStarID", "SingleStarID")
    window = SingleStarIDMainWindow(settings=settings)
    window.show()
    window.apply_startup_parameters()
    return app.exec()
