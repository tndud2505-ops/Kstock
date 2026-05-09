from __future__ import annotations

import sys

from PyQt5.QtCore import QTimer
from PyQt5.QtWidgets import QApplication
from pykiwoom.kiwoom import Kiwoom


def main() -> int:
    app = QApplication(sys.argv)
    kiwoom = Kiwoom()
    kiwoom.CommConnect(block=False)
    print("Kiwoom login window requested.")

    heartbeat = QTimer()

    def check_connected() -> None:
        state = int(kiwoom.GetConnectState())
        print(f"connect_state={state}")
        if state == 1:
            print("Kiwoom connected.")
            heartbeat.stop()

    heartbeat.timeout.connect(check_connected)
    heartbeat.start(1000)
    return app.exec_()


if __name__ == "__main__":
    raise SystemExit(main())
