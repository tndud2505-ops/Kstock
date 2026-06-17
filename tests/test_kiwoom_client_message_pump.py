import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import kiwoom_client as kiwoom_client_module


class _DummyQtApp:
    def __init__(self) -> None:
        self.process_events_calls = 0

    def processEvents(self) -> None:
        self.process_events_calls += 1


class _DummyPythonCom:
    def __init__(self) -> None:
        self.pump_calls = 0

    def PumpWaitingMessages(self) -> None:
        self.pump_calls += 1


class KiwoomClientMessagePumpTests(unittest.TestCase):
    def test_process_qt_events_pumps_pythoncom_messages_when_available(self) -> None:
        client = object.__new__(kiwoom_client_module.KiwoomClient)
        app = _DummyQtApp()
        pythoncom_stub = _DummyPythonCom()

        original_qt_app_loader = kiwoom_client_module._ensure_qt_application_main_thread
        original_pythoncom = kiwoom_client_module._pykiwoom_pythoncom
        try:
            kiwoom_client_module._ensure_qt_application_main_thread = lambda: app
            kiwoom_client_module._pykiwoom_pythoncom = pythoncom_stub

            kiwoom_client_module.KiwoomClient._process_qt_events(client)
        finally:
            kiwoom_client_module._ensure_qt_application_main_thread = original_qt_app_loader
            kiwoom_client_module._pykiwoom_pythoncom = original_pythoncom

        self.assertEqual(app.process_events_calls, 1)
        self.assertEqual(pythoncom_stub.pump_calls, 1)


if __name__ == "__main__":
    unittest.main()
