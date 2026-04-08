from __future__ import annotations

import sys

from PyQt5.QtWidgets import QApplication

from .main_window import MainWindow
from style import apply_common_qt_style


def run_qt_app() -> int:
    app = QApplication(sys.argv)
    apply_common_qt_style(app)
    w = MainWindow()
    w.show()
    return app.exec_()
