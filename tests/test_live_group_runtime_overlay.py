import sys
import unittest
from datetime import datetime, timedelta, timezone
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

_WEB_SHELL_SERVICE_PATH = ROOT / "platform" / "api" / "web_shell_service.py"
_WEB_SHELL_SERVICE_SPEC = spec_from_file_location("kiwom_web_shell_service_live_group_overlay", _WEB_SHELL_SERVICE_PATH)
if _WEB_SHELL_SERVICE_SPEC is None or _WEB_SHELL_SERVICE_SPEC.loader is None:
    raise RuntimeError(f"Unable to load WebShellService from {_WEB_SHELL_SERVICE_PATH}")
_WEB_SHELL_SERVICE_MODULE = module_from_spec(_WEB_SHELL_SERVICE_SPEC)
_WEB_SHELL_SERVICE_SPEC.loader.exec_module(_WEB_SHELL_SERVICE_MODULE)
WebShellService = _WEB_SHELL_SERVICE_MODULE.WebShellService

_KST = timezone(timedelta(hours=9))


def _candidate(
    code: str,
    group: str,
    *,
    rs: float,
    total: float,
    setup: str,
    entry_min: float = 100.0,
    entry_max: float = 102.0,
    current_price: float = 101.0,
) -> dict:
    return {
        "code": code,
        "name": code,
        "group_key": group,
        "total_score": total,
        "rs_score": rs,
        "quality_score": total - 4.0,
        "trade_setup": setup,
        "execution_status": "wait",
        "entry_min": entry_min,
        "entry_max": entry_max,
        "effective_current_price": current_price,
        "current_price": current_price,
        "suggested_position_pct": 12.0,
    }


class LiveGroupRuntimeOverlayTests(unittest.TestCase):
    def _service(self) -> WebShellService:
        service = object.__new__(WebShellService)
        service._context_live_price_history = {}
        return service

    def test_build_live_group_context_detects_group_breakdown_from_live_history(self) -> None:
        service = self._service()
        started_at = datetime(2026, 5, 19, 9, 5, tzinfo=_KST)
        now = started_at + timedelta(minutes=3)
        candidates = [
            _candidate("000660", "semiconductor", rs=95.0, total=84.0, setup="breakout"),
            _candidate("042700", "semiconductor", rs=72.0, total=79.0, setup="breakout"),
        ]
        watch_set = {
            "codes": ["000660", "042700", "069500"],
            "market_proxy_codes": ["069500"],
        }

        WebShellService._record_context_live_prices(
            service,
            price_map={"000660": 100.0, "042700": 100.0, "069500": 100.0},
            price_sources={"000660": "live", "042700": "live", "069500": "live"},
            recorded_at=started_at,
        )
        WebShellService._record_context_live_prices(
            service,
            price_map={"000660": 98.4, "042700": 98.9, "069500": 100.1},
            price_sources={"000660": "live", "042700": "live", "069500": "live"},
            recorded_at=now,
        )

        context = WebShellService._build_live_group_context(
            service,
            candidates=candidates,
            positions=[],
            pending_orders=[],
            watch_set=watch_set,
            price_sources={"000660": "live", "042700": "live", "069500": "live"},
            recorded_at=now,
        )

        group = context["groups"]["semiconductor"]
        self.assertEqual(group["signal"], "GROUP_BREAKDOWN")
        self.assertGreaterEqual(group["breakdown_score"], 65.0)
        self.assertLess(group["leader_relative_pct"], 0.0)
        self.assertLess(context["returns_by_code"]["042700"], 0.0)

    def test_group_breakdown_blocks_breakout_runtime_entry(self) -> None:
        service = self._service()
        payload = _candidate("042700", "semiconductor", rs=72.0, total=79.0, setup="breakout")
        overlay = WebShellService._apply_live_group_overlay(
            service,
            payload,
            live_group_context={
                "groups": {
                    "semiconductor": {
                        "signal": "GROUP_BREAKDOWN",
                        "breakdown_score": 78.0,
                        "surge_score": 0.0,
                        "leader_code": "000660",
                        "leader_return_pct": -1.6,
                        "market_return_pct": 0.1,
                        "leader_relative_pct": -1.7,
                        "live_count": 2,
                        "down_ratio": 1.0,
                        "alignment_ratio": 1.0,
                    }
                },
                "returns_by_code": {"042700": -1.1},
            },
        )

        runtime_status = WebShellService._runtime_execution_status(service, overlay)

        self.assertEqual(overlay["group_live_signal"], "GROUP_BREAKDOWN")
        self.assertTrue(overlay["group_live_block"])
        self.assertLess(overlay["runtime_total_score"], payload["total_score"])
        self.assertLessEqual(float(overlay["suggested_position_pct"] or 0.0), 4.0)
        self.assertEqual(runtime_status, "wait")

    def test_group_surge_adds_small_boost_without_forcing_entry(self) -> None:
        service = self._service()
        payload = _candidate(
            "042700",
            "semiconductor",
            rs=72.0,
            total=79.0,
            setup="breakout",
            entry_min=100.0,
            entry_max=102.0,
            current_price=98.5,
        )
        overlay = WebShellService._apply_live_group_overlay(
            service,
            payload,
            live_group_context={
                "groups": {
                    "semiconductor": {
                        "signal": "GROUP_SURGE",
                        "breakdown_score": 0.0,
                        "surge_score": 74.0,
                        "leader_code": "000660",
                        "leader_return_pct": 1.4,
                        "market_return_pct": 0.2,
                        "leader_relative_pct": 1.2,
                        "live_count": 2,
                        "up_ratio": 1.0,
                        "alignment_ratio": 1.0,
                    }
                },
                "returns_by_code": {"042700": 0.8},
            },
        )

        runtime_status = WebShellService._runtime_execution_status(service, overlay)

        self.assertEqual(overlay["group_live_signal"], "GROUP_SURGE")
        self.assertFalse(overlay["group_live_block"])
        self.assertGreater(overlay["runtime_total_score"], payload["total_score"])
        self.assertEqual(float(overlay["suggested_position_pct"] or 0.0), 12.0)
        self.assertEqual(runtime_status, "wait")


if __name__ == "__main__":
    unittest.main()
