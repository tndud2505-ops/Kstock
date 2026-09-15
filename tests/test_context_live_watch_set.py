import sys
import unittest
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

_WEB_SHELL_SERVICE_PATH = ROOT / "platform" / "api" / "web_shell_service.py"
_WEB_SHELL_SERVICE_SPEC = spec_from_file_location("kiwom_web_shell_service_live_context", _WEB_SHELL_SERVICE_PATH)
if _WEB_SHELL_SERVICE_SPEC is None or _WEB_SHELL_SERVICE_SPEC.loader is None:
    raise RuntimeError(f"Unable to load WebShellService from {_WEB_SHELL_SERVICE_PATH}")
_WEB_SHELL_SERVICE_MODULE = module_from_spec(_WEB_SHELL_SERVICE_SPEC)
_WEB_SHELL_SERVICE_SPEC.loader.exec_module(_WEB_SHELL_SERVICE_MODULE)
WebShellService = _WEB_SHELL_SERVICE_MODULE.WebShellService


def _candidate(code: str, group: str, total: float, rs: float, setup: str = "pullback") -> dict:
    return {
        "code": code,
        "name": code,
        "group_key": group,
        "total_score": total,
        "rs_score": rs,
        "quality_score": total - 3.0,
        "trade_setup": setup,
        "execution_status": "wait",
    }


class ContextLiveWatchSetTests(unittest.TestCase):
    def test_context_live_watch_set_default_cap_stays_small_for_live_polling(self) -> None:
        service = object.__new__(WebShellService)
        candidates = [
            _candidate(f"{100000 + index:06d}", f"group-{index % 12}", 95.0 - index * 0.1, 90.0 - index * 0.1)
            for index in range(64)
        ]

        watch_set = WebShellService._build_context_live_watch_set(
            service,
            candidates=candidates,
            positions=[{"code": f"{200000 + index:06d}"} for index in range(8)],
            pending_orders=[{"code": f"{300000 + index:06d}"} for index in range(4)],
            market_proxy_codes=["069500", "229200"],
        )

        self.assertEqual(watch_set["limit"], 48)
        self.assertEqual(watch_set["count"], 48)
        self.assertEqual(watch_set["codes"][:4], ["200000", "200001", "200002", "200003"])

    def test_context_live_watch_set_prioritizes_executable_supported_setups(self) -> None:
        service = object.__new__(WebShellService)
        unsupported = _candidate("100000", "group-a", 99.0, 99.0, setup="none")
        executable = _candidate("100001", "group-b", 60.0, 55.0, setup="rebound")
        executable["execution_status"] = "now"

        watch_set = WebShellService._build_context_live_watch_set(
            service,
            candidates=[unsupported, executable],
            positions=[],
            pending_orders=[],
            market_proxy_codes=["069500"],
            limit=2,
        )

        self.assertEqual(watch_set["codes"], ["069500", "100001"])

    def test_context_live_watch_set_uses_bounded_priority_universe(self) -> None:
        service = object.__new__(WebShellService)
        candidates = [
            _candidate("000660", "semiconductor", 82.0, 91.0),
            _candidate("042700", "semiconductor", 78.0, 74.0),
            _candidate("039030", "semiconductor", 72.0, 70.0),
            _candidate("035420", "internet", 79.0, 88.0),
            _candidate("035720", "internet", 71.0, 72.0),
            _candidate("051910", "battery", 75.0, 81.0),
        ]

        watch_set = WebShellService._build_context_live_watch_set(
            service,
            candidates=candidates,
            positions=[{"code": "008060"}],
            pending_orders=[{"code": "010770"}],
            market_proxy_codes=["069500"],
            limit=8,
            per_group_sample=2,
        )

        self.assertLessEqual(watch_set["count"], 8)
        self.assertEqual(watch_set["mode"], "LIMITED")
        self.assertEqual(watch_set["source"], "positions_pending_candidates_group_samples_market")
        self.assertEqual(watch_set["codes"][:2], ["008060", "010770"])
        self.assertIn("000660", watch_set["codes"])
        self.assertIn("042700", watch_set["codes"])
        self.assertIn("035420", watch_set["codes"])
        self.assertIn("069500", watch_set["codes"])
        self.assertEqual(watch_set["categories"]["008060"], "position")
        self.assertEqual(watch_set["categories"]["010770"], "pending_order")
        self.assertEqual(watch_set["categories"]["069500"], "market_proxy")

    def test_context_feed_status_reports_live_limited_stale_and_off(self) -> None:
        service = object.__new__(WebShellService)
        watch_set = {"codes": ["008060", "000660", "069500"]}

        live = WebShellService._context_feed_status(
            service,
            watch_set=watch_set,
            price_sources={"008060": "live", "000660": "live", "069500": "live"},
            snapshot_age_minutes=2.0,
            allow_live_prices=True,
        )
        limited = WebShellService._context_feed_status(
            service,
            watch_set=watch_set,
            price_sources={"008060": "live", "000660": "snapshot", "069500": "live"},
            snapshot_age_minutes=2.0,
            allow_live_prices=True,
        )
        stale = WebShellService._context_feed_status(
            service,
            watch_set=watch_set,
            price_sources={"008060": "snapshot"},
            snapshot_age_minutes=240.0,
            allow_live_prices=False,
        )
        off = WebShellService._context_feed_status(
            service,
            watch_set={"codes": []},
            price_sources={},
            snapshot_age_minutes=None,
            allow_live_prices=False,
        )

        self.assertEqual(live["status"], "LIVE")
        self.assertEqual(live["live_count"], 3)
        self.assertEqual(limited["status"], "LIMITED")
        self.assertEqual(limited["live_count"], 2)
        self.assertEqual(stale["status"], "STALE")
        self.assertEqual(off["status"], "OFF")

    def test_context_feed_status_is_ready_when_only_optional_candidate_quote_is_missing(self) -> None:
        service = object.__new__(WebShellService)
        candidate_codes = [f"{100000 + index:06d}" for index in range(20)]
        watch_set = {
            "codes": ["008060", "069500", *candidate_codes],
            "categories": {
                "008060": "position",
                "069500": "market_proxy",
                **{code: "candidate" for code in candidate_codes},
            },
        }
        price_sources = {
            "008060": "live",
            "069500": "live",
            **{code: "live" for code in candidate_codes[:-1]},
        }

        ready = WebShellService._context_feed_status(
            service,
            watch_set=watch_set,
            price_sources=price_sources,
            snapshot_age_minutes=2.0,
            allow_live_prices=True,
        )

        self.assertEqual(ready["status"], "READY")
        self.assertEqual(ready["required_count"], 2)
        self.assertEqual(ready["required_live_count"], 2)
        self.assertEqual(ready["required_missing_count"], 0)
        self.assertEqual(ready["optional_missing_count"], 1)
        self.assertEqual(ready["optional_live_coverage_pct"], 95.0)
        self.assertEqual(ready["optional_live_coverage_min_pct"], 95.0)

    def test_context_feed_status_stays_limited_when_position_quote_is_missing(self) -> None:
        service = object.__new__(WebShellService)
        watch_set = {
            "codes": ["008060", "069500", "000660"],
            "categories": {
                "008060": "position",
                "069500": "market_proxy",
                "000660": "candidate",
            },
        }

        limited = WebShellService._context_feed_status(
            service,
            watch_set=watch_set,
            price_sources={"069500": "live", "000660": "live"},
            snapshot_age_minutes=2.0,
            allow_live_prices=True,
        )

        self.assertEqual(limited["status"], "LIMITED")
        self.assertEqual(limited["required_missing_count"], 1)


if __name__ == "__main__":
    unittest.main()
