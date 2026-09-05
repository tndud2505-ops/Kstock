from __future__ import annotations

import json
import hashlib
import os
import tempfile
import unittest
from argparse import Namespace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from domains.anomaly.premarket_readiness import write_anomaly_premarket_receipt
from domains.anomaly.rest_snapshot_application import (
    CALCULATION_VERSION,
    RISK_POLICY_VERSION,
    SOURCE_API_IDS,
)
from scripts import run_linux_autotrade_scheduler as scheduler_module
from scripts.market_data_lifecycle import latest_completed_session_date


KST = timezone(timedelta(hours=9))
REQUIRED_STAGES = (
    "rest_daily_core",
    "rest_scan_core",
    "rest_anomaly_core",
    "longterm_research",
    "public_static_export",
    "public_source_quality",
    "public_release_receipt_write",
    "public_web_build",
    "public_bundle_quality",
    "public_release_receipt_dist_verify",
)


def _args(root: Path) -> Namespace:
    return Namespace(
        project_root=root,
        trading_api_base="http://trading-api:8200",
        rest_env_file=root / "kiwoom.rest.env",
        pipeline_env_file=root / "public_pipeline.env",
        status_path=root / "tmp" / "linux_orchestrator.last.json",
        deployment_mode="production",
        pipeline_at="06:20",
        post_close_at="16:20",
        post_close_reconcile_at="19:00",
        autotrade_start_at="08:40",
        autotrade_start_window_end="15:45",
        preclose_prepare_at="13:50",
        preclose_rerank_at="14:40",
        preclose_submit_deadline="15:15",
        pipeline_max_age_minutes=240.0,
        pipeline_retry_seconds=900,
        autotrade_retry_seconds=120,
        poll_seconds=30,
        skip_deploy=True,
    )


def _ready_account_refresh() -> dict:
    return {
        "ok": True,
        "data": {
            "connected": True,
            "server_mode": "real",
            "auth_status": "ready",
            "financial_snapshot_ready": True,
            "resolved_account_no": "1234567890",
        },
    }


def _write_pipeline_artifacts(root: Path, status_path: Path, finished_at: datetime) -> dict:
    stages = {name: {"exit_code": 0} for name in REQUIRED_STAGES}
    payload = {
        "ok": True,
        "status": "ok",
        "finished_at": finished_at.isoformat(),
        "stages": stages,
    }
    status_path.parent.mkdir(parents=True, exist_ok=True)
    status_path.write_text(json.dumps(payload), encoding="utf-8")
    scan_path = root / "cache" / "latest_scan.json"
    scan_path.parent.mkdir(parents=True, exist_ok=True)
    active_codes = ["005930"]
    scan_path.write_text(
        json.dumps({"scanned_at": finished_at.isoformat(), "items": [{"code": code} for code in active_codes]}),
        encoding="utf-8",
    )
    canonical_path = root / "public-web" / "public" / "data" / "scan-snapshot.json"
    canonical_path.parent.mkdir(parents=True, exist_ok=True)
    canonical_path.write_text(
        json.dumps({"rows": [{"code": code} for code in active_codes]}),
        encoding="utf-8",
    )
    fingerprint = hashlib.sha256("\n".join(sorted(active_codes)).encode("ascii")).hexdigest()
    snapshot_id = "test-anomaly-v3"
    policy_version = RISK_POLICY_VERSION
    code = active_codes[0]
    completed_session = datetime.strptime(
        latest_completed_session_date(finished_at), "%Y%m%d"
    ).date().isoformat()
    snapshot = {
        "as_of_date": completed_session,
        "collected_at": finished_at.isoformat(),
        "source_note": "test fixture",
        "source": "kiwoom_rest",
        "source_api_ids": list(SOURCE_API_IDS),
        "freshness_status": "fresh",
        "calculation_version": CALCULATION_VERSION,
        "universe_count": len(active_codes),
        "collected_count": len(active_codes),
        "excluded_count": 0,
        "snapshot_id": snapshot_id,
        "universe_fingerprint": fingerprint,
    }
    public_anomaly = {
        "snapshot": snapshot,
        "loan_pressure": [
            {
                "code": code,
                "name": "Test stock",
                "loan_balance": 1000,
                "loan_change_5d_pct": 5.0,
                "status": "observed",
                "summary_line": "Verified test lending observation",
                "risk_policy_version": policy_version,
                "net_short_component_status": "not_collected",
            }
        ],
        "short_pressure": [
            {
                "code": code,
                "name": "Test stock",
                "short_trade_qty": 100,
                "short_trade_qty_5d": 500,
                "short_trade_qty_20d": 2000,
                "short_trade_ratio": 4.0,
                "short_trade_ratio_5d": 3.5,
                "short_trade_ratio_20d": 3.0,
                "short_trade_value_krw": None,
                "short_trade_value_ratio": None,
                "short_trade_value_40d_avg_krw": None,
                "short_trade_value_40d_multiple": None,
                "short_avg_price_krw": None,
                "status": "observed",
                "summary_line": "Verified test short-sale observation",
                "risk_policy_version": policy_version,
                "net_short_component_status": "not_collected",
            }
        ],
        "risk_pressure": [
            {
                "code": code,
                "name": "Test stock",
                "anomaly_risk_score": 25.0,
                "anomaly_risk_coverage_ratio": 1.0,
                "anomaly_risk_confidence": "observed",
                "short_component_status": "observed",
                "short_trade_ratio": 4.0,
                "short_trade_ratio_5d": 3.5,
                "short_trade_ratio_20d": 3.0,
                "short_trade_qty": 100,
                "short_trade_qty_5d": 500,
                "short_trade_qty_20d": 2000,
                "short_trade_value_krw": None,
                "short_trade_value_ratio": None,
                "short_trade_value_40d_avg_krw": None,
                "short_trade_value_40d_multiple": None,
                "short_avg_price_krw": None,
                "net_short_balance_ratio": None,
                "net_short_balance_change_5d_pct": None,
                "net_short_component_status": "not_collected",
                "loan_component_status": "observed",
                "loan_balance": 1000,
                "loan_change_5d_pct": 5.0,
                "risk_policy_version": policy_version,
                "status": "observed",
                "summary_line": "Verified test observation",
            }
        ],
    }
    scoring_anomaly = {
        "snapshot": {
            **snapshot,
            "scoring_row_count": len(active_codes),
            "loan_collected_count": len(active_codes),
        },
        "rows": [
            {
                "code": code,
                "name": "Test stock",
                "risk_policy_version": policy_version,
                "short_component_status": "observed",
                "loan_component_status": "observed",
                "net_short_component_status": "not_collected",
                "short_trade_ratio": 4.0,
                "short_trade_ratio_5d": 3.5,
                "short_trade_ratio_20d": 3.0,
                "short_trade_qty": 100,
                "short_trade_qty_5d": 500,
                "short_trade_qty_20d": 2000,
                "short_trade_value_krw": None,
                "short_trade_value_ratio": None,
                "short_trade_value_40d_avg_krw": None,
                "short_trade_value_40d_multiple": None,
                "short_avg_price_krw": None,
                "net_short_balance_ratio": None,
                "net_short_balance_change_5d_pct": None,
                "net_short_as_of_date": None,
                "loan_balance": 1000,
                "loan_change_5d_pct": 5.0,
                "anomaly_risk_score": 25.0,
                "anomaly_risk_coverage_ratio": 1.0,
                "anomaly_risk_confidence": "observed",
                "history": [],
            }
        ],
    }
    (root / "cache" / "public_anomaly_summary.json").write_text(json.dumps(public_anomaly), encoding="utf-8")
    (root / "cache" / "anomaly_scoring_latest.json").write_text(json.dumps(scoring_anomaly), encoding="utf-8")
    write_anomaly_premarket_receipt(
        root,
        active_codes=active_codes,
        now=finished_at,
    )
    return payload


class LinuxAutotradeDayCycleTests(unittest.TestCase):
    def test_close_to_next_morning_rehearsal_stays_order_free_and_requires_fresh_morning_run(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            today_close = datetime(2026, 7, 20, 16, 20, tzinfo=KST)
            tomorrow_morning = datetime(2026, 7, 21, 6, 20, tzinfo=KST)
            tomorrow_start = datetime(2026, 7, 21, 8, 40, tzinfo=KST)
            args = _args(root)
            scheduler = scheduler_module.LinuxAutotradeScheduler(args)
            scheduler.started_at = today_close.replace(hour=15, minute=30)
            pipeline_events: list[str] = []
            api_calls: list[tuple[str, str]] = []

            def fake_pipeline(**kwargs):
                status_path = Path(kwargs["status_path"])
                event = status_path.name.removeprefix("linux_pipeline_").removesuffix(".last.json")
                pipeline_events.append(event)
                finished_at = today_close if event == "post_close" else tomorrow_morning
                payload = _write_pipeline_artifacts(root, status_path, finished_at)
                return True, payload

            def fake_http(method: str, url: str, **_kwargs):
                api_calls.append((method, url))
                if url.endswith("/health"):
                    return {"ok": True}
                if url.endswith("/api/account/refresh"):
                    return _ready_account_refresh()
                raise AssertionError(f"unexpected private API request: {method} {url}")

            with mock.patch.dict(
                os.environ,
                {
                    "KIWOM_LINUX_SCHEDULER_CATCH_UP": "0",
                    "KIWOM_LINUX_AUTOTRADE_ENABLED": "1",
                    "KIWOM_LINUX_AUTOTRADE_CONFIRM_LIVE": "0",
                },
                clear=False,
            ), mock.patch.object(scheduler_module, "_run_pipeline", side_effect=fake_pipeline), mock.patch.object(
                scheduler_module, "_http_json", side_effect=fake_http
            ):
                close_payload = scheduler.run_once(today_close)
                self.assertEqual(close_payload["last_pipeline"]["event"], "post_close")
                self.assertEqual(close_payload["last_account_refresh"]["action"], "refreshed")
                self.assertEqual(close_payload["last_autotrade"]["action"], "outside_start_window")

                morning_payload = scheduler.run_once(tomorrow_morning)
                self.assertEqual(morning_payload["last_pipeline"]["event"], "morning")
                self.assertEqual(morning_payload["last_autotrade"]["action"], "outside_start_window")

                start_payload = scheduler.run_once(tomorrow_start)
                self.assertEqual(start_payload["last_autotrade"]["action"], "blocked_by_confirmation")

            self.assertEqual(pipeline_events, ["post_close", "morning"])
            self.assertNotIn("/api/autotrade/start", [url for _, url in api_calls])

    def test_rehearsal_reaches_private_start_gate_without_submitting_an_order(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            now = datetime(2026, 7, 21, 9, 0, tzinfo=KST)
            args = _args(root)
            _write_pipeline_artifacts(root, root / "tmp" / "linux_pipeline_morning.last.json", now)
            scheduler = scheduler_module.LinuxAutotradeScheduler(args)
            api_calls: list[tuple[str, str, dict | None]] = []

            def fake_http(method: str, url: str, *, payload=None, **_kwargs):
                api_calls.append((method, url, payload))
                if url.endswith("/health"):
                    return {"ok": True}
                if url.endswith("/api/gateway/status"):
                    return {
                        "data": {
                            "connected": True,
                            "live_orders_enabled": True,
                            "capabilities": {"buy_submit": True},
                        }
                    }
                if url.endswith("/api/autotrade/control-state"):
                    return {"data": {"is_engine_active": False}}
                if url.endswith("/api/account/refresh"):
                    return _ready_account_refresh()
                if url.endswith("/api/autotrade/start"):
                    return {"data": {"engine_state": "STARTING", "rehearsal": True}}
                raise AssertionError(url)

            with mock.patch.dict(
                os.environ,
                {
                    "KIWOM_LINUX_AUTOTRADE_ENABLED": "1",
                    "KIWOM_LINUX_AUTOTRADE_CONFIRM_LIVE": "1",
                },
                clear=False,
            ), mock.patch.object(scheduler_module, "_http_json", side_effect=fake_http):
                scheduler._autotrade_tick(now)

            self.assertEqual(scheduler.runtime_status["last_autotrade"]["action"], "started")
            self.assertEqual(
                [url for _, url, _ in api_calls],
                [
                    "http://trading-api:8200/health",
                    "http://trading-api:8200/api/gateway/status",
                    "http://trading-api:8200/api/autotrade/control-state",
                    "http://trading-api:8200/api/account/refresh",
                    "http://trading-api:8200/api/autotrade/start",
                ],
            )
            self.assertNotIn("/api/order", [url for _, url, _ in api_calls])
            self.assertNotIn("/api/orders", [url for _, url, _ in api_calls])


if __name__ == "__main__":
    unittest.main()
