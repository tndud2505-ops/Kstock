import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class RestLivePilotLaunchContractTests(unittest.TestCase):
    def test_launcher_uses_rest_provider_without_starting_gateway(self) -> None:
        text = (ROOT / "scripts" / "launch_kiwoom_rest_api.ps1").read_text(encoding="utf-8")

        self.assertIn('$env:KIWOM_EXECUTION_PROVIDER = "kiwoom_rest_live_pilot"', text)
        self.assertIn("Remove-Item Env:\\KIWOM_SESSION_GATEWAY_URL", text)
        self.assertNotIn("start_kiwoom_session_gateway.ps1", text)
        self.assertIn("-WindowStyle Hidden", text)
        self.assertIn("-AllowConfiguredLiveOrders", text)
        self.assertIn("KIWOOM_REST_TRADING_USE_MARKET_DATA_CREDENTIALS", text)
        self.assertIn('Join-Path $ProjectRoot ".env"', text)
        self.assertIn("KSTOCK_KIWOOM_REST_ENV_FILE", text)
        self.assertNotIn('Import-KeyValueEnvFile -Path (Join-Path $ProjectRoot "kiwoom.rest.env")', text)
        self.assertIn("existing live-orders mode does not match", text)
        self.assertIn("[bool]$existingStatus.live_orders_enabled -ne $liveOrdersEnabled", text)
        self.assertNotIn("KIWOOM_REST_TRADING_APP_SECRET=", text)

    def test_execution_env_example_is_disarmed_and_separates_trading_keys(self) -> None:
        text = (ROOT / "kiwoom.rest.execution.env.example").read_text(encoding="utf-8")

        self.assertIn("KIWOOM_REST_TRADING_APP_KEY=", text)
        self.assertIn("KIWOOM_REST_TRADING_APP_SECRET=", text)
        self.assertIn("KIWOOM_REST_TRADING_LIVE_ORDERS=0", text)
        self.assertIn("KIWOOM_REST_PILOT_ARM_NONCE=", text)
        self.assertNotIn("KIWOOM_REST_APP_SECRET=", text)


if __name__ == "__main__":
    unittest.main()
