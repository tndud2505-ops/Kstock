from __future__ import annotations

import os
import sys
import struct
import warnings

warnings.filterwarnings("ignore", message="sipPyTypeDict", category=DeprecationWarning)
warnings.filterwarnings("ignore", message="Glyph.*missing from current font", category=UserWarning)
#sksms52e
#tndud250
#Sksms52ek!

# Python 비트 체크 (Kiwoom OpenAPI+는 32비트만 지원)
if struct.calcsize("P") * 8 != 32:
    print("=" * 70)
    print("❌ ERROR: Kiwoom requires 32-bit Python!")
    print("=" * 70)
    print(f"Current Python: {struct.calcsize('P')*8}-bit")
    print("\n해결방법:")
    print("1. 32비트 Python 3.11을 설치해야 합니다.")
    print("2. 새 가상환경을 32비트 Python으로 생성하세요.")
    print("\n명령어:")
    print("  py -3.11 -m venv .venv")
    print("  .venv\\Scripts\\Activate.ps1")
    print("  pip install PyQt5 pykiwoom pandas")
    print("=" * 70)
    sys.exit(1)

print(f"[OK] Python {struct.calcsize('P')*8}-bit 환경 확인")

# pykiwoom 내부 TR 스펝 로그 억제
# pykiwoom 내부 TR 수신 로그 억제
import logging as _logging
_logging.getLogger("pykiwoom").setLevel(_logging.WARNING)
_logging.getLogger("matplotlib").setLevel(_logging.WARNING)


def _set_qt_plugin_path() -> None:
    try:
        import PyQt5

        qt5_plugins = os.path.join(os.path.dirname(PyQt5.__file__), "Qt5", "plugins")
        if os.path.isdir(qt5_plugins):
            os.environ.setdefault(
                "QT_QPA_PLATFORM_PLUGIN_PATH",
                os.path.join(qt5_plugins, "platforms"),
            )
            os.environ.setdefault("QT_PLUGIN_PATH", qt5_plugins)
    except Exception:
        pass


_set_qt_plugin_path()

from PyQt5.QtWidgets import QApplication

from style import apply_common_qt_style
from ui.main_window import MainWindow


def main() -> int:
    app = QApplication(sys.argv)
    apply_common_qt_style(app)
    w = MainWindow()
    w.show()
    return app.exec_()


if __name__ == "__main__":
    raise SystemExit(main())
