import json
import sys
import tempfile
import unittest
import unittest.mock
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts import today_real_trade_check


class TodayRealTradeCheckTests(unittest.TestCase):
    def test_candidate_summary_prefers_explicit_actionable_field(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            cache_dir = Path(temp_dir)
            (cache_dir / "positions.json").write_text(json.dumps({"positions": []}), encoding="utf-8")
            (cache_dir / "orders.json").write_text(json.dumps({"orders": []}), encoding="utf-8")

            report = today_real_trade_check.build_report(
                base_url="http://example.test",
                cache_dir=cache_dir,
                http_request=lambda method, path, timeout: {
                    "/health": {"ok": True},
                    "/api/account/prepare": {"ok": True},
                    "/api/account/auth-status": {
                        "connected": True,
                        "server_mode": "real",
                        "auth_status": "ready",
                        "resolved_account_no": "1234567890",
                        "password_configured": True,
                    },
                    "/api/autotrade/state": {
                        "mode": "real",
                        "engine_state": "STOPPED",
                        "start_available": True,
                        "live_trading_available": True,
                        "readiness": {"live_ready": True, "live_blockers": []},
                    },
                    "/api/autotrade/candidates?limit=100": {
                        "ok": True,
                        "data": [
                            {
                                "code": "111111",
                                "runtime_execution_status": "now",
                                "preflight_ready": True,
                                "actionable": False,
                                "watch_level": "NONE",
                                "preflight_blockers": ["Operator preflight override blocked the buy."],
                            }
                        ],
                    },
                }[path],
            )

        self.assertTrue(report.trade_available)
        self.assertEqual(report.candidate_summary["runtime_now"], 1)
        self.assertEqual(report.candidate_summary["preflight_ready"], 1)
        self.assertEqual(report.candidate_summary["actionable"], 0)
        self.assertIn("No actionable autotrade candidates right now.", report.warnings[0])

    def test_summarizes_candidate_actionability_without_blocking_readiness(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            cache_dir = Path(temp_dir)
            (cache_dir / "positions.json").write_text(json.dumps({"positions": []}), encoding="utf-8")
            (cache_dir / "orders.json").write_text(json.dumps({"orders": []}), encoding="utf-8")

            report = today_real_trade_check.build_report(
                base_url="http://example.test",
                cache_dir=cache_dir,
                http_request=lambda method, path, timeout: {
                    "/health": {"ok": True},
                    "/api/account/prepare": {"ok": True},
                    "/api/account/auth-status": {
                        "connected": True,
                        "server_mode": "real",
                        "auth_status": "ready",
                        "resolved_account_no": "1234567890",
                        "password_configured": True,
                    },
                    "/api/autotrade/state": {
                        "mode": "real",
                        "engine_state": "STOPPED",
                        "start_available": True,
                        "live_trading_available": True,
                        "readiness": {"live_ready": True, "live_blockers": []},
                    },
                    "/api/autotrade/candidates?limit=100": {
                        "ok": True,
                        "data": [
                            {
                                "code": "111111",
                                "runtime_execution_status": "now",
                                "preflight_ready": True,
                                "watch_level": "NONE",
                                "preflight_blockers": [],
                            },
                            {
                                "code": "222222",
                                "runtime_execution_status": "wait",
                                "preflight_ready": False,
                                "watch_level": "WATCH_EXIT",
                                "preflight_blockers": ["Live quote is required for real trading."],
                            },
                        ],
                    },
                }[path],
            )

        self.assertTrue(report.trade_available)
        self.assertEqual(report.candidate_summary["total"], 2)
        self.assertEqual(report.candidate_summary["runtime_now"], 1)
        self.assertEqual(report.candidate_summary["preflight_ready"], 1)
        self.assertEqual(report.candidate_summary["actionable"], 1)
        self.assertEqual(report.candidate_summary["watch_exit"], 1)
        self.assertEqual(
            report.candidate_summary["top_preflight_blockers"],
            {"Live quote is required for real trading.": 1},
        )

    def test_specific_live_readiness_blocker_is_not_duplicated_by_generic_flag(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            cache_dir = Path(temp_dir)
            (cache_dir / "positions.json").write_text(json.dumps({"positions": []}), encoding="utf-8")
            (cache_dir / "orders.json").write_text(json.dumps({"orders": []}), encoding="utf-8")

            report = today_real_trade_check.build_report(
                base_url="http://example.test",
                cache_dir=cache_dir,
                http_request=lambda method, path, timeout: {
                    "/health": {"ok": True},
                    "/api/account/prepare": {"ok": True},
                    "/api/account/auth-status": {
                        "connected": True,
                        "server_mode": "real",
                        "auth_status": "ready",
                        "resolved_account_no": "1234567890",
                        "password_configured": True,
                    },
                    "/api/autotrade/state": {
                        "mode": "real",
                        "engine_state": "STOPPED",
                        "start_available": False,
                        "start_reason": "Kiwoom primary order/API session is not connected.",
                        "live_trading_available": False,
                        "live_trading_reason": "Kiwoom primary order/API session is not connected.",
                        "readiness": {
                            "live_ready": False,
                            "live_blockers": ["Kiwoom primary order/API session is not connected."],
                        },
                    },
                    "/api/autotrade/candidates?limit=100": {"ok": True, "data": []},
                }[path],
            )

        self.assertFalse(report.trade_available)
        self.assertIn("Kiwoom primary order/API session is not connected.", report.blockers)
        self.assertNotIn("readiness.live_ready=false", report.blockers)

    def test_blocks_when_latest_start_scan_refresh_failed_from_provider_overload(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            cache_dir = Path(temp_dir)
            (cache_dir / "positions.json").write_text(json.dumps({"positions": []}), encoding="utf-8")
            (cache_dir / "orders.json").write_text(json.dumps({"orders": []}), encoding="utf-8")

            report = today_real_trade_check.build_report(
                base_url="http://example.test",
                cache_dir=cache_dir,
                http_request=lambda method, path, timeout: {
                    "/health": {"ok": True},
                    "/api/account/prepare": {"ok": True},
                    "/api/account/auth-status": {
                        "connected": True,
                        "server_mode": "real",
                        "auth_status": "ready",
                        "resolved_account_no": "1234567890",
                        "password_configured": True,
                    },
                    "/api/autotrade/state": {
                        "mode": "real",
                        "engine_state": "STOPPED",
                        "start_available": True,
                        "live_trading_available": True,
                        "readiness": {"live_ready": True, "live_blockers": []},
                        "last_start_scan_refresh_status": "failed",
                        "last_start_scan_refresh_result": {
                            "reason": "start_scan_refresh_failed",
                            "error": "Scan aborted after repeated provider overload errors: get_daily_failed:gateway_request_queue_full",
                            "scan_diagnostics": {
                                "provider_overload_events": 3,
                                "current_interval_ms": 2800,
                                "abort_reason": "Scan aborted after repeated provider overload errors: get_daily_failed:gateway_request_queue_full",
                            },
                        },
                    },
                    "/api/autotrade/candidates?limit=100": {"ok": True, "data": []},
                }[path],
            )

        self.assertFalse(report.trade_available)
        self.assertTrue(
            any("Latest start scan refresh failed due to provider overload/backpressure." in blocker for blocker in report.blockers)
        )
        self.assertEqual(report.harness_summary["last_scan_provider_overload_events"], 3)

    def test_warns_when_latest_start_scan_refresh_recovered_after_provider_overload(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            cache_dir = Path(temp_dir)
            (cache_dir / "positions.json").write_text(json.dumps({"positions": []}), encoding="utf-8")
            (cache_dir / "orders.json").write_text(json.dumps({"orders": []}), encoding="utf-8")

            report = today_real_trade_check.build_report(
                base_url="http://example.test",
                cache_dir=cache_dir,
                http_request=lambda method, path, timeout: {
                    "/health": {"ok": True},
                    "/api/account/prepare": {"ok": True},
                    "/api/account/auth-status": {
                        "connected": True,
                        "server_mode": "real",
                        "auth_status": "ready",
                        "resolved_account_no": "1234567890",
                        "password_configured": True,
                    },
                    "/api/autotrade/state": {
                        "mode": "real",
                        "engine_state": "RUNNING",
                        "is_engine_active": True,
                        "start_available": True,
                        "live_trading_available": True,
                        "readiness": {"live_ready": True, "live_blockers": []},
                        "last_start_scan_refresh_status": "ok",
                        "last_start_scan_refresh_result": {
                            "reason": "start_scan_refresh_done",
                            "scan_diagnostics": {
                                "provider_overload_events": 1,
                                "current_interval_ms": 700,
                                "abort_reason": None,
                                "last_provider_overload_error": "get_daily_failed:timed out",
                            },
                        },
                    },
                    "/api/autotrade/candidates?limit=100": {"ok": True, "data": []},
                }[path],
            )

        self.assertTrue(report.trade_available)
        self.assertTrue(
            any("Latest start scan refresh hit provider overload/backpressure 1 time(s)," in warning for warning in report.warnings)
        )

    def test_blocks_when_position_risk_levels_are_missing(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            cache_dir = Path(temp_dir)
            (cache_dir / "positions.json").write_text(
                json.dumps(
                    {
                        "positions": {
                            "108320": {
                                "code": "108320",
                                "name": "LX세미콘",
                                "group_key": "semiconductor",
                                "qty": 1,
                                "status": "OPEN",
                                "stop_loss": None,
                                "target_1": None,
                                "target_2": None,
                            }
                        }
                    }
                ),
                encoding="utf-8",
            )
            (cache_dir / "orders.json").write_text(json.dumps({"orders": []}), encoding="utf-8")

            report = today_real_trade_check.build_report(
                base_url="http://example.test",
                cache_dir=cache_dir,
                http_request=lambda method, path, timeout: {
                    "/health": {"ok": True},
                    "/api/account/prepare": {"ok": True, "connected": True},
                    "/api/account/auth-status": {
                        "connected": True,
                        "server_mode": "real",
                        "auth_status": "ready",
                        "resolved_account_no": "1234567890",
                        "password_configured": True,
                    },
                    "/api/autotrade/state": {
                        "ok": True,
                        "data": {
                            "mode": "real",
                            "engine_state": "STOPPED",
                            "start_available": True,
                            "live_trading_available": True,
                            "readiness": {"live_ready": True, "live_blockers": []},
                        },
                    },
                }[path],
            )

        self.assertFalse(report.trade_available)
        self.assertIn("OPEN 포지션 108320(LX세미콘)의 stop_loss/target_1/target_2 값이 없습니다.", report.blockers)

    def test_warns_when_manual_position_risk_levels_are_missing(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            cache_dir = Path(temp_dir)
            (cache_dir / "positions.json").write_text(
                json.dumps(
                    {
                        "positions": {
                            "217270": {
                                "code": "217270",
                                "name": "넵튠",
                                "qty": 1,
                                "status": "OPEN",
                                "stop_loss": None,
                                "target_1": None,
                                "target_2": None,
                            }
                        }
                    }
                ),
                encoding="utf-8",
            )
            (cache_dir / "orders.json").write_text(json.dumps({"orders": []}), encoding="utf-8")

            report = today_real_trade_check.build_report(
                base_url="http://example.test",
                cache_dir=cache_dir,
                http_request=lambda method, path, timeout: {
                    "/health": {"ok": True},
                    "/api/account/prepare": {"ok": True, "connected": True},
                    "/api/account/auth-status": {
                        "connected": True,
                        "server_mode": "real",
                        "auth_status": "ready",
                        "resolved_account_no": "1234567890",
                        "password_configured": True,
                    },
                    "/api/autotrade/state": {
                        "ok": True,
                        "data": {
                            "mode": "real",
                            "engine_state": "RUNNING",
                            "is_engine_active": True,
                            "start_available": False,
                            "live_trading_available": True,
                            "readiness": {"live_ready": True, "live_blockers": []},
                        },
                    },
                }[path],
            )

        self.assertTrue(report.trade_available)
        self.assertEqual(report.blockers, [])
        self.assertIn(
            "수동/기존 보유로 판단되어 자동매도 기준 없이 감시만 합니다: OPEN 포지션 217270(넵튠)의 stop_loss/target_1/target_2 값이 없습니다.",
            report.warnings,
        )

    def test_warns_instead_of_blocking_when_snapshot_refresh_due_but_real_scan_is_fresh(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            cache_dir = Path(temp_dir)
            (cache_dir / "positions.json").write_text(json.dumps({"positions": []}), encoding="utf-8")
            (cache_dir / "orders.json").write_text(json.dumps({"orders": []}), encoding="utf-8")

            report = today_real_trade_check.build_report(
                base_url="http://example.test",
                cache_dir=cache_dir,
                http_request=lambda method, path, timeout: {
                    "/health": {"ok": True},
                    "/api/account/prepare": {"ok": True},
                    "/api/account/auth-status": {
                        "connected": True,
                        "server_mode": "real",
                        "auth_status": "ready",
                        "resolved_account_no": "1234567890",
                        "password_configured": True,
                    },
                    "/api/autotrade/state": {
                        "mode": "real",
                        "engine_state": "RUNNING",
                        "is_engine_active": True,
                        "start_available": False,
                        "snapshot_refresh_due": True,
                        "real_scan_fresh": True,
                        "live_trading_available": True,
                        "readiness": {"live_ready": True, "live_blockers": []},
                    },
                }[path],
            )

        self.assertTrue(report.trade_available)
        self.assertEqual(report.blockers, [])
        self.assertIn("후보 캐시는 운영상 재구성 대상이지만, 실거래 freshness 기준은 통과했습니다.", report.warnings)

    def test_summarizes_real_order_statuses_without_blocking_filled_orders(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            cache_dir = Path(temp_dir)
            (cache_dir / "positions.json").write_text(json.dumps({"positions": []}), encoding="utf-8")
            (cache_dir / "orders.json").write_text(
                json.dumps(
                    {
                        "orders": [
                            {
                                "code": "108320",
                                "action": "BUY",
                                "status": "FILLED",
                                "broker_mode": "real",
                                "fill_pending": False,
                                "remaining_qty": 0,
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )

            report = today_real_trade_check.build_report(
                base_url="http://example.test",
                cache_dir=cache_dir,
                http_request=lambda method, path, timeout: {
                    "/health": {"ok": True},
                    "/api/account/prepare": {"ok": True},
                    "/api/account/auth-status": {
                        "connected": True,
                        "server_mode": "real",
                        "auth_status": "ready",
                        "resolved_account_no": "1234567890",
                        "password_configured": True,
                    },
                    "/api/autotrade/state": {
                        "mode": "real",
                        "engine_state": "STOPPED",
                        "start_available": True,
                        "live_trading_available": True,
                        "readiness": {"live_ready": True, "live_blockers": []},
                    },
                }[path],
            )

        self.assertTrue(report.trade_available)
        self.assertEqual(report.order_summary["real_total"], 1)
        self.assertEqual(report.order_summary["filled"], 1)
        self.assertEqual(report.blockers, [])

    def test_blocks_premarket_when_live_working_orders_remain(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            cache_dir = Path(temp_dir)
            (cache_dir / "positions.json").write_text(json.dumps({"positions": []}), encoding="utf-8")
            (cache_dir / "orders.json").write_text(
                json.dumps(
                    {
                        "orders": [
                            {
                                "code": "008060",
                                "action": "BUY",
                                "status": "SUBMITTED",
                                "broker_mode": "real",
                                "fill_pending": True,
                                "remaining_qty": 3,
                                "order_no": "100001",
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )

            report = today_real_trade_check.build_report(
                base_url="http://example.test",
                cache_dir=cache_dir,
                http_request=lambda method, path, timeout: {
                    "/health": {"ok": True},
                    "/api/account/prepare": {"ok": True},
                    "/api/account/auth-status": {
                        "connected": True,
                        "server_mode": "real",
                        "auth_status": "ready",
                        "resolved_account_no": "1234567890",
                        "password_configured": True,
                    },
                    "/api/autotrade/state": {
                        "mode": "real",
                        "engine_state": "STOPPED",
                        "start_available": True,
                        "live_trading_available": True,
                        "working_live_orders_count": 1,
                        "readiness": {"live_ready": True, "live_blockers": []},
                    },
                }[path],
            )

        self.assertFalse(report.trade_available)
        self.assertIn("Live working orders remain. Cancel or reconcile them before premarket readiness.", report.blockers)
        self.assertIn(
            "REAL working order remains: 008060 BUY order_no=100001 remaining_qty=3. Use explicit live cancel if this order should not stay open.",
            report.blockers,
        )

    def test_expired_partial_order_with_remaining_qty_does_not_block_as_working_order(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            cache_dir = Path(temp_dir)
            (cache_dir / "positions.json").write_text(json.dumps({"positions": []}), encoding="utf-8")
            (cache_dir / "orders.json").write_text(
                json.dumps(
                    {
                        "orders": [
                            {
                                "code": "473490",
                                "action": "BUY",
                                "status": "EXPIRED",
                                "normalized_status": "EXPIRED",
                                "broker_mode": "real",
                                "fill_pending": False,
                                "remaining_qty": 33,
                                "order_no": "0604546",
                                "terminal_reconciled_reason": "missing_from_live_open_orders",
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )

            report = today_real_trade_check.build_report(
                base_url="http://example.test",
                cache_dir=cache_dir,
                http_request=lambda method, path, timeout: {
                    "/health": {"ok": True},
                    "/api/account/prepare": {"ok": True},
                    "/api/account/auth-status": {
                        "connected": True,
                        "server_mode": "real",
                        "auth_status": "ready",
                        "resolved_account_no": "1234567890",
                        "password_configured": True,
                    },
                    "/api/autotrade/state": {
                        "mode": "real",
                        "engine_state": "STOPPED",
                        "start_available": True,
                        "live_trading_available": True,
                        "working_live_orders_count": 0,
                        "live_open_orders_count": 0,
                        "pending_orders_count": 0,
                        "readiness": {"live_ready": True, "live_blockers": []},
                    },
                }[path],
            )

        self.assertTrue(report.trade_available)
        self.assertEqual(report.order_summary["pending"], 0)
        self.assertEqual(report.order_summary["rejected_or_failed"], 1)
        self.assertEqual(report.blockers, [])
        self.assertIn("실주문 473490 BUY 상태 확인 필요: EXPIRED", report.warnings)

    def test_splits_compound_backend_blocker_reasons(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            cache_dir = Path(temp_dir)
            (cache_dir / "positions.json").write_text(json.dumps({"positions": []}), encoding="utf-8")
            (cache_dir / "orders.json").write_text(json.dumps({"orders": []}), encoding="utf-8")

            report = today_real_trade_check.build_report(
                base_url="http://example.test",
                cache_dir=cache_dir,
                http_request=lambda method, path, timeout: {
                    "/health": {"ok": True},
                    "/api/account/prepare": {"ok": True},
                    "/api/account/auth-status": {
                        "connected": False,
                        "server_mode": "unknown",
                        "auth_status": "disconnected",
                    },
                    "/api/autotrade/state": {
                        "mode": "real",
                        "engine_state": "STOPPED",
                        "start_available": False,
                        "start_reason": "Kiwoom login is required.; A live server session is required for real trading.",
                        "live_trading_available": False,
                        "readiness": {
                            "live_ready": False,
                            "live_blockers": [
                                "Kiwoom login is required.; A live server session is required for real trading."
                            ],
                        },
                    },
                }[path],
            )

        self.assertIn("Kiwoom login is required.", report.blockers)
        self.assertIn("A live server session is required for real trading.", report.blockers)
        self.assertNotIn("Kiwoom login is required.; A live server session is required for real trading.", report.blockers)

    def test_blocks_when_runtime_workspace_signature_does_not_match_local_source(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            cache_dir = Path(temp_dir)
            (cache_dir / "positions.json").write_text(json.dumps({"positions": []}), encoding="utf-8")
            (cache_dir / "orders.json").write_text(json.dumps({"orders": []}), encoding="utf-8")

            report = today_real_trade_check.build_report(
                base_url="http://example.test",
                cache_dir=cache_dir,
                http_request=lambda method, path, timeout: {
                    "/health": {"ok": True},
                    "/api/account/prepare": {"ok": True},
                    "/api/account/auth-status": {
                        "connected": True,
                        "server_mode": "real",
                        "auth_status": "ready",
                        "resolved_account_no": "1234567890",
                        "password_configured": True,
                    },
                    "/api/autotrade/state": {
                        "mode": "real",
                        "engine_state": "STOPPED",
                        "start_available": True,
                        "live_trading_available": True,
                        "readiness": {"live_ready": True, "live_blockers": []},
                    },
                    "/api/autotrade/candidates?limit=100": {"ok": True, "data": []},
                    "/__workspace_signature": {
                        "owner": "kiwoom-workspace-api",
                        "signature_version": "old-runtime",
                        "wrapper_sha256": "deadbeef",
                        "platform_api_sha256": "badc0de",
                    },
                }[path],
            )

        self.assertFalse(report.trade_available)
        self.assertTrue(
            any("Running API signature version does not match local source" in blocker for blocker in report.blockers)
        )
        self.assertIn(
            "Running API runtime source hashes do not match the local workspace source.",
            report.blockers,
        )

    def test_harness_summary_reports_missing_startup_launcher_and_loop_log(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            cache_dir = Path(temp_dir)
            (cache_dir / "scripts").mkdir(exist_ok=True)
            (cache_dir / "tmp").mkdir(exist_ok=True)
            (cache_dir / "positions.json").write_text(json.dumps({"positions": []}), encoding="utf-8")
            (cache_dir / "orders.json").write_text(json.dumps({"orders": []}), encoding="utf-8")

            with (
                unittest.mock.patch.object(today_real_trade_check, "PROJECT_ROOT", cache_dir),
                unittest.mock.patch.object(today_real_trade_check, "_startup_launcher_path", return_value=Path(temp_dir) / "missing.cmd"),
                unittest.mock.patch.object(
                    today_real_trade_check,
                    "_scheduled_task_snapshot",
                    return_value={"exists": False, "state": None, "probe_ok": True},
                ),
            ):
                report = today_real_trade_check.build_report(
                    base_url="http://example.test",
                    cache_dir=cache_dir,
                    http_request=lambda method, path, timeout: {
                        "/health": {"ok": True},
                        "/api/account/prepare": {"ok": True},
                        "/api/account/auth-status": {
                            "connected": True,
                            "server_mode": "real",
                            "auth_status": "ready",
                            "resolved_account_no": "1234567890",
                            "password_configured": True,
                        },
                        "/api/autotrade/state": {
                            "mode": "real",
                            "engine_state": "STOPPED",
                            "start_available": True,
                            "live_trading_available": True,
                            "readiness": {"live_ready": True, "live_blockers": []},
                        },
                        "/api/autotrade/candidates?limit=100": {"ok": True, "data": []},
                        "/__workspace_signature": {
                            "owner": "kiwoom-workspace-api",
                            "signature_version": today_real_trade_check._expected_workspace_signature_metadata()["signature_version"],
                            "wrapper_sha256": today_real_trade_check._expected_workspace_signature_metadata()["wrapper_sha256"],
                            "platform_api_sha256": today_real_trade_check._expected_workspace_signature_metadata()["platform_api_sha256"],
                            "web_shell_service_sha256": today_real_trade_check._expected_workspace_signature_metadata()["web_shell_service_sha256"],
                        },
                    }[path],
                )

        self.assertFalse(report.trade_available)
        self.assertFalse(report.harness_summary["startup_launcher_exists"])
        self.assertFalse(report.harness_summary["owner_loop_log_exists"])
        self.assertIn("Startup launcher is missing", " ".join(report.blockers))
        self.assertIn("Owner loop log is missing for today", " ".join(report.blockers))

    def test_render_report_includes_harness_summary_lines(self) -> None:
        report = today_real_trade_check.TradeReadinessReport(
            trade_available=False,
            endpoint_checks=[
                today_real_trade_check.EndpointCheck(
                    name="health",
                    ok=True,
                    summary="ok=True",
                    data={},
                )
            ],
            blockers=["runtime mismatch"],
            warnings=["owner loop retrying"],
            position_summary={"total": 1, "open": 1, "missing_risk": 0},
            order_summary={"real_total": 2, "filled": 1, "pending": 0, "rejected_or_failed": 1},
            candidate_summary={
                "total": 3,
                "runtime_now": 1,
                "preflight_ready": 0,
                "actionable": 0,
                "watch_exit": 1,
                "watch_tight": 0,
            },
            harness_summary={
                "startup_launcher_exists": True,
                "startup_launcher_bootstrap_ok": True,
                "pause_marker_exists": False,
                "owner_loop_log_exists": True,
                "owner_loop_log_recent": False,
                "owner_loop_log_age_minutes": 23.5,
                "owner_loop_process_count": 1,
                "owner_loop_process_is_stale": True,
                "watchdog_marker_exists": True,
                "prelive_marker_exists": False,
                "prelive_output_exists": True,
                "morning_auto_arm_done_count": 2,
                "morning_watchdog_engine_started_count": 2,
                "morning_watchdog_safe_start_ok_count": 2,
                "longterm_scripts_ready": True,
                "longterm_next_session_orders_output_exists": True,
                "longterm_close_refresh_output_exists": True,
            },
        )

        rendered = today_real_trade_check.render_report(report)

        self.assertIn("Harness checks:", rendered)
        self.assertIn("- startup launcher: present=True bootstrap_ok=True pause_marker=False", rendered)
        self.assertIn("- owner loop: present=True recent=False age_minutes=23.5", rendered)
        self.assertIn("- owner loop process: count=1 stale=True", rendered)
        self.assertIn("- morning markers: watchdog=True prelive=False prelive_output=True", rendered)
        self.assertIn("- recovery evidence: auto_arm_done=2 watchdog_started=2 safe_start_ok=2", rendered)
        self.assertIn("- long-term close refresh: scripts_ready=True artifact_exists=True", rendered)

    def test_harness_summary_warns_when_after_close_marker_is_missing(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            scripts_dir = root / "scripts"
            tmp_dir = root / "tmp"
            output_dir = root / "output"
            scripts_dir.mkdir(parents=True, exist_ok=True)
            tmp_dir.mkdir(parents=True, exist_ok=True)
            output_dir.mkdir(parents=True, exist_ok=True)

            for name in (
                "ensure_longterm_engine.py",
                "ensure_longterm_engine.ps1",
                "run_longterm_next_session_orders.py",
                "run_longterm_next_session_orders.ps1",
                "run_longterm_close_refresh.py",
                "run_longterm_close_refresh.ps1",
                "run_longterm_issue_weekly_sync.ps1",
            ):
                (scripts_dir / name).write_text("", encoding="utf-8")

            (output_dir / "longterm_close_refresh_latest.json").write_text("{}", encoding="utf-8")
            (output_dir / "pre_live_full_verification_latest.json").write_text("{}", encoding="utf-8")
            (tmp_dir / "run_kiwoom_auto_prepare_forever_2026-06-29.log").write_text("ok", encoding="utf-8")

            startup_path = root / "KIWOM_Auto_Prepare_Forever.cmd"
            startup_path.write_text(
                r'start "" powershell.exe -File "C:\DeVelop\Stock_Trading\scripts\start_kiwoom_auto_prepare_session.ps1"',
                encoding="utf-8",
            )

            with (
                unittest.mock.patch.object(today_real_trade_check, "_startup_launcher_path", return_value=startup_path),
                unittest.mock.patch.object(
                    today_real_trade_check,
                    "_owner_loop_process_snapshot",
                    return_value={
                        "process_count": 1,
                        "newest_process_id": 1234,
                        "newest_process_started_at": "2026-06-29T18:00:00",
                        "script_last_modified_at": "2026-06-29T18:10:00",
                        "running_process_is_stale": False,
                    },
                ),
                unittest.mock.patch.object(
                    today_real_trade_check,
                    "_scheduled_task_snapshot",
                    return_value={"exists": True, "state": "Ready", "probe_ok": True},
                ),
            ):
                summary, blockers, warnings = today_real_trade_check.inspect_automation_harness(
                    project_root=root,
                    now=datetime(2026, 6, 29, 18, 40, 0),
                )

        self.assertEqual(blockers, [])
        self.assertFalse(summary["longterm_close_refresh_marker_exists"])
        self.assertIn("owner-loop marker is missing", " ".join(warnings))
        self.assertIn("09:15 real autostart watchdog marker is missing", " ".join(warnings))
        self.assertIn("09:19 pre-live full verification marker is missing", " ".join(warnings))
        self.assertIn("pre-live verification artifact exists without a 09:19 opening-chain marker", " ".join(warnings))

    def test_harness_summary_warns_when_running_owner_loop_predates_script(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            scripts_dir = root / "scripts"
            tmp_dir = root / "tmp"
            output_dir = root / "output"
            scripts_dir.mkdir(parents=True, exist_ok=True)
            tmp_dir.mkdir(parents=True, exist_ok=True)
            output_dir.mkdir(parents=True, exist_ok=True)

            for name in (
                "ensure_longterm_engine.py",
                "ensure_longterm_engine.ps1",
                "run_longterm_next_session_orders.py",
                "run_longterm_next_session_orders.ps1",
                "run_longterm_close_refresh.py",
                "run_longterm_close_refresh.ps1",
                "run_longterm_issue_weekly_sync.ps1",
            ):
                (scripts_dir / name).write_text("", encoding="utf-8")

            (tmp_dir / "run_kiwoom_auto_prepare_forever_2026-06-29.log").write_text("ok", encoding="utf-8")
            startup_path = root / "KIWOM_Auto_Prepare_Forever.cmd"
            startup_path.write_text(
                r'start "" powershell.exe -File "C:\DeVelop\Stock_Trading\scripts\start_kiwoom_auto_prepare_session.ps1"',
                encoding="utf-8",
            )

            with (
                unittest.mock.patch.object(today_real_trade_check, "_startup_launcher_path", return_value=startup_path),
                unittest.mock.patch.object(
                    today_real_trade_check,
                    "_owner_loop_process_snapshot",
                    return_value={
                        "process_count": 1,
                        "newest_process_id": 26748,
                        "newest_process_started_at": "2026-06-29T18:54:28",
                        "script_last_modified_at": "2026-06-29T19:36:54",
                        "running_process_is_stale": True,
                    },
                ),
                unittest.mock.patch.object(
                    today_real_trade_check,
                    "_scheduled_task_snapshot",
                    return_value={"exists": True, "state": "Ready", "probe_ok": True},
                ),
            ):
                summary, blockers, warnings = today_real_trade_check.inspect_automation_harness(
                    project_root=root,
                    now=datetime(2026, 6, 29, 19, 40, 0),
                )

        self.assertEqual(blockers, [])
        self.assertEqual(summary["owner_loop_process_count"], 1)
        self.assertTrue(summary["owner_loop_process_is_stale"])
        self.assertIn("predates the current run_kiwoom_auto_prepare_forever.ps1 file", " ".join(warnings))

    def test_harness_summary_notes_when_current_loop_started_after_morning_and_close_windows(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            scripts_dir = root / "scripts"
            tmp_dir = root / "tmp"
            output_dir = root / "output"
            scripts_dir.mkdir(parents=True, exist_ok=True)
            tmp_dir.mkdir(parents=True, exist_ok=True)
            output_dir.mkdir(parents=True, exist_ok=True)

            for name in (
                "ensure_longterm_engine.py",
                "ensure_longterm_engine.ps1",
                "run_longterm_next_session_orders.py",
                "run_longterm_next_session_orders.ps1",
                "run_longterm_close_refresh.py",
                "run_longterm_close_refresh.ps1",
                "run_longterm_issue_weekly_sync.ps1",
            ):
                (scripts_dir / name).write_text("", encoding="utf-8")

            (output_dir / "longterm_close_refresh_latest.json").write_text("{}", encoding="utf-8")
            (output_dir / "pre_live_full_verification_latest.json").write_text("{}", encoding="utf-8")
            (tmp_dir / "run_kiwoom_auto_prepare_forever_2026-06-29.log").write_text("ok", encoding="utf-8")

            startup_path = root / "KIWOM_Auto_Prepare_Forever.cmd"
            startup_path.write_text(
                r'start "" powershell.exe -File "C:\DeVelop\Stock_Trading\scripts\start_kiwoom_auto_prepare_session.ps1"',
                encoding="utf-8",
            )

            with (
                unittest.mock.patch.object(today_real_trade_check, "_startup_launcher_path", return_value=startup_path),
                unittest.mock.patch.object(
                    today_real_trade_check,
                    "_owner_loop_process_snapshot",
                    return_value={
                        "process_count": 1,
                        "newest_process_id": 5716,
                        "newest_process_started_at": "2026-06-29T21:40:55",
                        "script_last_modified_at": "2026-06-29T21:39:18",
                        "running_process_is_stale": False,
                    },
                ),
                unittest.mock.patch.object(
                    today_real_trade_check,
                    "_scheduled_task_snapshot",
                    return_value={"exists": True, "state": "Ready", "probe_ok": True},
                ),
            ):
                summary, blockers, warnings = today_real_trade_check.inspect_automation_harness(
                    project_root=root,
                    now=datetime(2026, 6, 29, 21, 50, 0),
                )

        self.assertEqual(blockers, [])
        self.assertTrue(summary["owner_loop_started_after_watchdog_window"])
        self.assertTrue(summary["owner_loop_started_after_prelive_window"])
        self.assertTrue(summary["owner_loop_started_after_longterm_window"])
        joined = " ".join(warnings)
        self.assertIn("started after the watchdog window", joined)
        self.assertIn("started after the pre-live window", joined)
        self.assertIn("started after the 18:05 close-refresh window", joined)

    def test_morning_autostart_evidence_ignores_after_hours_noise(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            log_path = root / "cache" / "debug" / "morning_autostart.jsonl"
            log_path.parent.mkdir(parents=True, exist_ok=True)
            log_path.write_text(
                "\n".join(
                    [
                        json.dumps(
                            {
                                "ts": "2026-06-29T09:16:00+09:00",
                                "event": "conditional_real_start_auto_arm_done",
                                "details": {},
                            },
                            ensure_ascii=False,
                        ),
                        json.dumps(
                            {
                                "ts": "2026-06-29T09:16:30+09:00",
                                "event": "watchdog_safe_start_result",
                                "details": {"exit_code": 0},
                            },
                            ensure_ascii=False,
                        ),
                        json.dumps(
                            {
                                "ts": "2026-06-29T09:17:00+09:00",
                                "event": "watchdog_engine_started",
                                "details": {},
                            },
                            ensure_ascii=False,
                        ),
                        json.dumps(
                            {
                                "ts": "2026-06-29T21:43:32+09:00",
                                "event": "conditional_real_start_auto_arm_done",
                                "details": {},
                            },
                            ensure_ascii=False,
                        ),
                    ]
                ),
                encoding="utf-8",
            )

            snapshot = today_real_trade_check._morning_autostart_evidence_snapshot(
                root,
                datetime(2026, 6, 29, 21, 55, 0),
            )

        self.assertEqual(snapshot["auto_arm_done_count"], 1)
        self.assertEqual(snapshot["watchdog_safe_start_ok_count"], 1)
        self.assertEqual(snapshot["watchdog_engine_started_count"], 1)
        self.assertEqual(snapshot["last_event_ts"], "2026-06-29T09:17:00+09:00")

    def test_harness_summary_warns_when_elevated_logon_task_is_missing(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            scripts_dir = root / "scripts"
            tmp_dir = root / "tmp"
            output_dir = root / "output"
            scripts_dir.mkdir(parents=True, exist_ok=True)
            tmp_dir.mkdir(parents=True, exist_ok=True)
            output_dir.mkdir(parents=True, exist_ok=True)

            for name in (
                "ensure_longterm_engine.py",
                "ensure_longterm_engine.ps1",
                "run_longterm_next_session_orders.py",
                "run_longterm_next_session_orders.ps1",
                "run_longterm_close_refresh.py",
                "run_longterm_close_refresh.ps1",
                "run_longterm_issue_weekly_sync.ps1",
            ):
                (scripts_dir / name).write_text("", encoding="utf-8")

            (tmp_dir / "run_kiwoom_auto_prepare_forever_2026-06-29.log").write_text("ok", encoding="utf-8")
            startup_path = root / "KIWOM_Auto_Prepare_Forever.cmd"
            startup_path.write_text(
                r'start "" powershell.exe -File "C:\DeVelop\Stock_Trading\scripts\start_kiwoom_auto_prepare_session.ps1"',
                encoding="utf-8",
            )

            with (
                unittest.mock.patch.object(today_real_trade_check, "_startup_launcher_path", return_value=startup_path),
                unittest.mock.patch.object(
                    today_real_trade_check,
                    "_owner_loop_process_snapshot",
                    return_value={
                        "process_count": 1,
                        "newest_process_id": 1234,
                        "newest_process_started_at": "2026-06-29T08:45:00",
                        "script_last_modified_at": "2026-06-29T08:40:00",
                        "running_process_is_stale": False,
                    },
                ),
                unittest.mock.patch.object(
                    today_real_trade_check,
                    "_scheduled_task_snapshot",
                    return_value={"exists": False, "state": None, "probe_ok": True},
                ),
            ):
                summary, blockers, warnings = today_real_trade_check.inspect_automation_harness(
                    project_root=root,
                    now=datetime(2026, 6, 29, 9, 20, 0),
                )

        self.assertEqual(blockers, [])
        self.assertTrue(summary["startup_launcher_exists"])
        self.assertFalse(summary["elevated_task_exists"])
        self.assertIn("elevated logon task 'KIWOM Auto Prepare Elevated' is missing", " ".join(warnings))



    def test_operational_order_summary_skips_full_history_file(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            cache_dir = Path(temp_dir)
            (cache_dir / "positions.json").write_text(json.dumps({"positions": []}), encoding="utf-8")
            (cache_dir / "orders.json").write_text("{must not be read", encoding="utf-8")
            report = today_real_trade_check.build_report(
                base_url="http://example.test",
                cache_dir=cache_dir,
                http_request=lambda method, path, timeout: {
                    "/health": {"ok": True},
                    "/api/account/prepare": {"ok": True},
                    "/api/account/auth-status": {
                        "connected": True,
                        "server_mode": "real",
                        "auth_status": "ready",
                        "resolved_account_no": "masked",
                        "password_configured": True,
                    },
                    "/api/autotrade/state": {
                        "mode": "real",
                        "engine_state": "STOPPED",
                        "start_available": True,
                        "live_trading_available": True,
                        "readiness": {"live_ready": True, "live_blockers": []},
                        "operational_order_summary": {
                            "record_total": 4,
                            "broker_order_total": 1,
                            "filled": 1,
                            "pending": 0,
                            "rejected_or_failed": 0,
                            "blocked_attempts": 3,
                        },
                    },
                }[path],
            )
        self.assertTrue(report.trade_available)
        self.assertEqual(report.order_summary["real_total"], 1)
        self.assertEqual(report.order_summary["blocked_attempts"], 3)
        self.assertFalse(any("orders.json" in warning for warning in report.warnings))

    def test_blocked_intents_are_not_reported_as_filled_broker_orders(self) -> None:
        summary, blockers, warnings = today_real_trade_check.inspect_orders(
            [
                {"broker_mode": "real", "status": "PREVIEW_BLOCKED"},
                {"broker_mode": "real", "status": "LIVE_SUBMIT_BLOCKED"},
                {
                    "broker_mode": "real",
                    "status": "ORDER_NOT_AUTHORIZED",
                    "attempt_count": 3,
                },
                {"broker_mode": "real", "status": "FILLED", "filled_qty": 1},
            ]
        )
        self.assertEqual(summary["real_total"], 1)
        self.assertEqual(summary["filled"], 1)
        self.assertEqual(summary["blocked_attempts"], 5)
        self.assertEqual(blockers, [])
        self.assertEqual(warnings, [])


if __name__ == "__main__":
    unittest.main()
