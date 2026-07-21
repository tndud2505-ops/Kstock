import unittest
from datetime import datetime, timedelta, timezone
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "arm_kiwoom_rest_live_pilot.py"
SPEC = spec_from_file_location("rest_live_pilot_arm_cli", SCRIPT)
if SPEC is None or SPEC.loader is None:
    raise RuntimeError(f"Unable to load {SCRIPT}")
MODULE = module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class RestLivePilotArmCliContractTests(unittest.TestCase):
    def test_wrong_confirmation_is_rejected_before_runtime_checks(self) -> None:
        with self.assertRaisesRegex(RuntimeError, "exact --confirm text"):
            MODULE._validate_runtime(
                symbol="005930",
                confirm="yes",
                now=datetime(2026, 7, 16, 10, 0, tzinfo=timezone(timedelta(hours=9))),
            )

    def test_live_flag_must_be_enabled_before_arm_creation(self) -> None:
        with mock.patch.dict("os.environ", {"KIWOOM_REST_TRADING_LIVE_ORDERS": "0"}, clear=True):
            with self.assertRaisesRegex(RuntimeError, "is not enabled"):
                MODULE._validate_runtime(
                    symbol="005930",
                    confirm=MODULE.CONFIRM_TEXT,
                    now=datetime(2026, 7, 16, 10, 0, tzinfo=timezone(timedelta(hours=9))),
                )

    def test_script_does_not_import_or_call_order_adapter(self) -> None:
        text = SCRIPT.read_text(encoding="utf-8")

        self.assertNotIn("submit_stock_order", text)
        self.assertNotIn("KiwoomRestExecutionAdapter", text)
        self.assertIn("RestLivePilotArmStore", text)
        self.assertIn("explicitly start real autotrade with confirm_live=true", text)
        self.assertIn("restarted runtime remains STOPPED", text)


if __name__ == "__main__":
    unittest.main()
