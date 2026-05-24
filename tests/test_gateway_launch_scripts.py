from __future__ import annotations

import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DESKTOP_DEVELOP = Path.home() / "OneDrive" / "Desktop" / "DEVELOP"


class GatewayLaunchScriptContractTests(unittest.TestCase):
    def _read(self, path: Path) -> str:
        self.assertTrue(path.exists(), f"missing file: {path}")
        return path.read_text(encoding="utf-8")

    def test_split_bat_entrypoints_launch_app_mode_wrappers(self):
        gateway = self._read(ROOT / "start_gateway_login_server.bat")
        trading = self._read(ROOT / "start_trading_server.bat")

        self.assertIn("launch_gateway_login_app.ps1", gateway)
        self.assertIn("launch_trading_center_app.ps1", trading)
        self.assertIn("-ShowErrorDialog", gateway)
        self.assertIn("-ShowErrorDialog", trading)
        self.assertIn("KIWOM_SESSION_GATEWAY_URL=http://127.0.0.1:18765", trading)

    def test_desktop_bat_copies_point_to_current_workspace(self):
        gateway = self._read(DESKTOP_DEVELOP / "Stock_Trading_Gateway_Login.bat")
        trading = self._read(DESKTOP_DEVELOP / "Stock_Trading_Trading_Server.bat")

        self.assertIn(r"PROJECT_ROOT=C:\DeVelop\Stock_Trading", gateway)
        self.assertIn(r"PROJECT_ROOT=C:\DeVelop\Stock_Trading", trading)
        self.assertIn("launch_gateway_login_app.ps1", gateway)
        self.assertIn("launch_trading_center_app.ps1", trading)

    def test_gateway_start_refuses_duplicate_or_unsafe_live_order_start(self):
        content = self._read(ROOT / "scripts" / "start_kiwoom_session_gateway.ps1")

        self.assertIn("FileShare]::None", content)
        self.assertIn("Refusing to start a duplicate Gateway", content)
        self.assertIn("already running without live order submit enabled", content)
        self.assertIn("KIWOM_GATEWAY_MAX_ORDER_QTY", content)
        self.assertIn("KIWOM_GATEWAY_MAX_ORDER_VALUE", content)
        self.assertIn("Refusing to arm Gateway live orders without hard caps", content)
        self.assertIn("--enable-live-orders", content)
        self.assertIn("--max-order-qty", content)
        self.assertIn("--max-order-value", content)

    def test_strategy_runtime_restart_wrapper_delegates_to_gateway_restart_proof(self):
        content = self._read(ROOT / "scripts" / "verify_strategy_runtime_restart.ps1")

        self.assertIn("verify_gateway_restart_preserves_session.ps1", content)
        self.assertIn("-MockGateway", content)


if __name__ == "__main__":
    unittest.main()
