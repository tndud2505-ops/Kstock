import json
import sys
import tempfile
import unittest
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


if __name__ == "__main__":
    unittest.main()
