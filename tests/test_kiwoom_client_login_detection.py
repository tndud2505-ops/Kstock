import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import kiwoom_client as kiwoom_client_module


class KiwoomClientLoginDetectionTests(unittest.TestCase):
    def test_find_best_login_dialog_ignores_unrelated_dialog_without_login_controls(self) -> None:
        original_enum_top_windows = kiwoom_client_module._enum_top_windows
        original_is_interactive_window = kiwoom_client_module._is_interactive_window
        original_safe_window_text = kiwoom_client_module._safe_window_text
        original_safe_class_name = kiwoom_client_module._safe_class_name
        original_dialog_controls = kiwoom_client_module._dialog_controls
        try:
            kiwoom_client_module._enum_top_windows = lambda: [101]
            kiwoom_client_module._is_interactive_window = lambda hwnd: True
            kiwoom_client_module._safe_window_text = lambda hwnd: "AnyDesk"
            kiwoom_client_module._safe_class_name = lambda hwnd: "#32770"
            kiwoom_client_module._dialog_controls = lambda hwnd: [
                {"hwnd": 1001, "class_name": "Static", "text": "Remote Desk", "control_id": 200, "enabled": True},
                {"hwnd": 1002, "class_name": "Button", "text": "OK", "control_id": 1, "enabled": True},
            ]

            hwnd, controls, candidates = kiwoom_client_module._find_best_login_dialog()
        finally:
            kiwoom_client_module._enum_top_windows = original_enum_top_windows
            kiwoom_client_module._is_interactive_window = original_is_interactive_window
            kiwoom_client_module._safe_window_text = original_safe_window_text
            kiwoom_client_module._safe_class_name = original_safe_class_name
            kiwoom_client_module._dialog_controls = original_dialog_controls

        self.assertIsNone(hwnd)
        self.assertEqual(controls, [])
        self.assertEqual(candidates, [])

    def test_find_best_login_dialog_prefers_window_with_login_controls(self) -> None:
        original_enum_top_windows = kiwoom_client_module._enum_top_windows
        original_is_interactive_window = kiwoom_client_module._is_interactive_window
        original_safe_window_text = kiwoom_client_module._safe_window_text
        original_safe_class_name = kiwoom_client_module._safe_class_name
        original_dialog_controls = kiwoom_client_module._dialog_controls
        try:
            kiwoom_client_module._enum_top_windows = lambda: [101, 202]
            kiwoom_client_module._is_interactive_window = lambda hwnd: True
            kiwoom_client_module._safe_window_text = lambda hwnd: "AnyDesk" if hwnd == 101 else "Open API Login"
            kiwoom_client_module._safe_class_name = lambda hwnd: "#32770"
            kiwoom_client_module._dialog_controls = lambda hwnd: (
                [
                    {"hwnd": 1001, "class_name": "Static", "text": "Remote Desk", "control_id": 200, "enabled": True},
                    {"hwnd": 1002, "class_name": "Button", "text": "OK", "control_id": 1, "enabled": True},
                ]
                if hwnd == 101
                else [
                    {"hwnd": 2001, "class_name": "Edit", "text": "", "control_id": 0x3E8, "enabled": True},
                    {"hwnd": 2002, "class_name": "Edit", "text": "", "control_id": 0x3E9, "enabled": True},
                    {"hwnd": 2003, "class_name": "Button", "text": "Login", "control_id": 1, "enabled": True},
                ]
            )

            hwnd, controls, candidates = kiwoom_client_module._find_best_login_dialog()
        finally:
            kiwoom_client_module._enum_top_windows = original_enum_top_windows
            kiwoom_client_module._is_interactive_window = original_is_interactive_window
            kiwoom_client_module._safe_window_text = original_safe_window_text
            kiwoom_client_module._safe_class_name = original_safe_class_name
            kiwoom_client_module._dialog_controls = original_dialog_controls

        self.assertEqual(hwnd, 202)
        self.assertEqual(len(controls), 3)
        self.assertEqual(candidates[0]["title"], "Open API Login")


if __name__ == "__main__":
    unittest.main()
