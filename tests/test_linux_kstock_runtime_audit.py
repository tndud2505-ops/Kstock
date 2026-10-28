from __future__ import annotations

import json
import os
import shlex
import shutil
import sqlite3
import subprocess
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from scripts.audit_linux_kstock_runtime import (
    KST,
    _git_summary,
    _journal_summary,
    _pipeline_status_paths,
    _pipeline_summary,
    _runtime_profile_parity,
    _strategy_runtime_phase,
    build_report,
)


class LinuxKstockRuntimeAuditTests(unittest.TestCase):
    def test_profile_parity_reports_rollback_leftover_and_accepts_applied_profile(self) -> None:
        now = datetime(2026, 10, 26, 12, 40, tzinfo=timezone.utc)
        # October 26 after rollback: today's expectation from an earlier
        # prepare, an older active profile and no consumer application.
        leftover = _runtime_profile_parity(
            {
                "runtime_parameter_profile_fingerprint": "5789" * 16,
                "runtime_parameter_consumer_profile_fingerprint": None,
                "premarket_expected_runtime_profile_fingerprint": "4ccd" * 16,
                "premarket_expected_runtime_profile_session_date": "2026-10-26",
                "premarket_parameter_policy_status": "profile_fingerprint_mismatch",
            },
            now,
        )
        self.assertEqual(
            leftover["mismatch_reasons"],
            [
                "consumer_differs_from_active",
                "active_differs_from_expected",
                "policy_status_profile_fingerprint_mismatch",
            ],
        )
        applied = _runtime_profile_parity(
            {
                "runtime_parameter_profile_fingerprint": "c89d" * 16,
                "runtime_parameter_consumer_profile_fingerprint": "c89d" * 16,
                "premarket_expected_runtime_profile_fingerprint": "c89d" * 16,
                "premarket_expected_runtime_profile_session_date": "2026-10-26",
                "premarket_parameter_policy_status": "ready",
            },
            now,
        )
        self.assertEqual(applied["mismatch_reasons"], [])
        # Before the next premarket apply, yesterday's expectation is history.
        overnight = _runtime_profile_parity(
            {
                "runtime_parameter_profile_fingerprint": "c89d" * 16,
                "runtime_parameter_consumer_profile_fingerprint": "c89d" * 16,
                "premarket_expected_runtime_profile_fingerprint": "4ccd" * 16,
                "premarket_expected_runtime_profile_session_date": "2026-10-25",
                "premarket_parameter_policy_status": "ready",
            },
            now,
        )
        self.assertEqual(overnight["mismatch_reasons"], [])
        self.assertFalse(_runtime_profile_parity({}, now)["available"])

    def test_cache_publication_does_not_replace_collection_health(self) -> None:
        for collection_status in ("ok", "failed", None):
            with self.subTest(collection_status=collection_status):
                temporary, root = self._root()
                self.addCleanup(temporary.cleanup)
                cached = {
                    "status": "failed", "ok": False,
                    "started_at": "2026-07-22T10:30:00+09:00",
                    "failed_stage": "public_deploy",
                    "error": "canonical source authentication failed",
                }
                (root / "tmp" / "real_kstock_harness.deploy_cached.last.json").write_text(
                    json.dumps(cached), encoding="utf-8"
                )
                if collection_status is not None:
                    (root / "tmp" / "real_kstock_harness.post_close.last.json").write_text(
                        json.dumps({
                            "status": collection_status, "ok": collection_status == "ok",
                            "started_at": "2026-07-22T09:00:00+09:00",
                        }), encoding="utf-8"
                    )
                if collection_status == "failed":
                    (root / "tmp" / "linux_pipeline_startup.last.json").write_text(
                        json.dumps({
                            "status": "ok", "ok": True,
                            "started_at": "2026-07-21T09:00:00+09:00",
                        }), encoding="utf-8"
                    )

                def fetch(url: str, timeout: int):
                    del url, timeout
                    raise OSError("unreachable")

                _, report = build_report(
                    project_root=root, public_api_base="http://public",
                    trading_api_base="http://trading", public_origin="https://site",
                    max_public_age_hours=96, fetch=fetch,
                    now=datetime(2026, 7, 22, 2, 0, tzinfo=timezone.utc),
                )
                pipeline = report["pipeline"]
                self.assertEqual(pipeline["latest"]["event"], "deploy_cached")
                self.assertEqual(pipeline["latest_cache_publication"]["error"], cached["error"])
                self.assertIn("cache_publication_failed", report["warnings"])
                self.assertEqual(
                    "pipeline_not_healthy_or_recovering" in report["critical_failures"],
                    collection_status != "ok",
                )
                if collection_status is None:
                    self.assertIsNone(pipeline["latest_collection"])
                else:
                    self.assertEqual(pipeline["latest_collection"]["status"], collection_status)

    def test_pipeline_discovery_includes_canonical_harness_receipts(self) -> None:
        temporary, root = self._root()
        self.addCleanup(temporary.cleanup)
        failed_path = root / "tmp" / "linux_pipeline_startup.last.json"
        success_path = root / "tmp" / "real_kstock_harness.post_close.last.json"
        audit_path = root / "tmp" / "real_kstock_harness.audit.last.json"
        failed_path.write_text(
            json.dumps(
                {
                    "status": "failed",
                    "ok": False,
                    "started_at": "2026-09-04T09:30:00+09:00",
                }
            ),
            encoding="utf-8",
        )
        success_path.write_text(
            json.dumps(
                {
                    "status": "ok",
                    "ok": True,
                    "started_at": "2026-09-04T10:22:00+09:00",
                }
            ),
            encoding="utf-8",
        )
        audit_path.write_text(json.dumps({"status": "failed"}), encoding="utf-8")

        paths = _pipeline_status_paths(root / "tmp")
        summaries = [
            _pipeline_summary(path, datetime(2026, 9, 4, 4, 0, tzinfo=timezone.utc))
            for path in paths
        ]
        summaries.sort(key=lambda item: str(item.get("started_at") or ""), reverse=True)

        self.assertEqual([path.name for path in paths], [failed_path.name, success_path.name])
        self.assertEqual(summaries[0]["event"], "post_close")
        self.assertTrue(summaries[0]["ok"])

    def test_strategy_runtime_phase_scopes_intraday_inputs_to_order_windows(self) -> None:
        live_phase = _strategy_runtime_phase(
            datetime(2026, 7, 23, 10, 0, tzinfo=KST)
        )
        afterhours_phase = _strategy_runtime_phase(
            datetime(2026, 7, 23, 17, 30, tzinfo=KST)
        )

        self.assertTrue(live_phase["candidate_weights_required_now"])
        self.assertTrue(live_phase["ctx_feed_required_now"])
        self.assertTrue(live_phase["execution_monitoring_required_now"])
        self.assertFalse(afterhours_phase["candidate_weights_required_now"])
        self.assertFalse(afterhours_phase["ctx_feed_required_now"])
        self.assertFalse(afterhours_phase["execution_monitoring_required_now"])

    def _root(self) -> tuple[tempfile.TemporaryDirectory, Path]:
        temporary = tempfile.TemporaryDirectory()
        root = Path(temporary.name)
        (root / "tmp").mkdir()
        (root / "cache").mkdir()
        (root / "cache" / "longterm_engine_state.json").write_text(
            json.dumps(
                {
                    "engine_state": "STOPPED",
                    "is_active": False,
                    "last_close_cycle_at": None,
                }
            ),
            encoding="utf-8",
        )
        (root / "public-web" / "public" / "data").mkdir(parents=True)
        return temporary, root

    def test_preclose_freshness_requirement_ends_at_execution_deadline(self) -> None:
        from domains.execution.preclose_rerank_contract import build_preclose_rerank_decision

        temporary, root = self._root()
        self.addCleanup(temporary.cleanup)

        def fetch(url: str, timeout: int):
            del timeout
            if url.endswith("/api/strategy/health"):
                return {"ok": True, "data": {
                    "engine_state": "RUNNING", "mode": "real",
                    "snapshot_source_kind": "morning",
                    "candidate_snapshot_scanned_at": "2026-10-21T07:00:00+09:00",
                }}
            return {"ok": True, "data": {}}

        for hour, minute, required in ((14, 39, False), (14, 40, True),
                                       (15, 14, True), (15, 15, False),
                                       (15, 17, False), (15, 20, False)):
            with self.subTest(hour=hour, minute=minute):
                now = datetime(2026, 10, 21, hour, minute, tzinfo=KST)
                _, report = build_report(
                    project_root=root, public_api_base="http://public",
                    trading_api_base="http://trading", public_origin="https://site",
                    max_public_age_hours=96, require_live_orders=True,
                    fetch=fetch, now=now,
                )
                self.assertEqual(report["strategy_runtime"]["preclose"]["required_now"], required)
                self.assertEqual("preclose_snapshot_not_fresh" in report["critical_failures"], required)
                decision = build_preclose_rerank_decision(
                    candidates=[], snapshot_scanned_at=now.isoformat(), now=now,
                    weights={}, scoring_version="test", runtime_commit="test",
                )
                self.assertEqual("outside_preclose_submit_window" in decision["blockers"], not required)

    def _write_trading_scheduler(
        self,
        root: Path,
        *,
        now: str,
        autotrade_enabled: bool = True,
        live_confirmation_enabled: bool = True,
        next_events: dict[str, str] | None = None,
        last_autotrade: dict | None = None,
    ) -> None:
        (root / "tmp" / "linux_trading_orchestrator.last.json").write_text(
            json.dumps(
                {
                    "scheduler": "linux_trading_scheduler",
                    "status": "running",
                    "ok": True,
                    "started_at": now,
                    "now": now,
                    "autotrade_enabled": autotrade_enabled,
                    "live_confirmation_enabled": live_confirmation_enabled,
                    "longterm_scheduler_enabled": True,
                    "longterm_live_execution_enabled": False,
                    "longterm_live_confirmation_enabled": False,
                    "pause_path": str(root / "tmp" / "linux_autotrade.paused"),
                    "last_autotrade": last_autotrade,
                    "next_events": next_events
                    or {
                        "premarket_weights": now,
                        "longterm_open": now,
                        "preclose_prepare": now,
                        "preclose_rerank": now,
                        "longterm_close": now,
                        "preclose_outcome": now,
                    },
                }
            ),
            encoding="utf-8",
        )

    def test_report_combines_scheduler_pipeline_autotrade_and_site(self) -> None:
        temporary, root = self._root()
        self.addCleanup(temporary.cleanup)
        (root / "tmp" / "linux_orchestrator.last.json").write_text(
            json.dumps(
                {
                    "status": "running",
                    "ok": True,
                    "started_at": "2026-07-22T00:00:00+09:00",
                    "now": "2026-07-22T06:20:00+09:00",
                    "heartbeat_at": "2026-07-22T11:00:00+09:00",
                    "pipeline_attempts": {"startup": "2026-07-22T00:00:00+09:00"},
                    "next_events": {
                        "post_close_pipeline": "2026-07-22T16:20:00+09:00",
                    },
                    "last_partitioned_research": {
                        "ok": False,
                        "status": "failed",
                        "selected_count": 0,
                        "orders_authorized": False,
                    },
                }
            ),
            encoding="utf-8",
        )
        self._write_trading_scheduler(
            root,
            now="2026-07-22T11:00:00+09:00",
            last_autotrade={
                "action": "start_blocked",
                "at": "2026-07-22T10:50:00+09:00",
                "reason": "transient readiness race before guarded start",
            },
        )
        (root / "cache" / "autotrade_state.json").write_text(
            json.dumps(
                {
                    "engine_state": "READY",
                    "mode": "real",
                    "last_cycle_at": "2026-07-22T10:59:00+09:00",
                    "last_cycle_status": "OK",
                    "context_feed_status": "LIVE",
                    "candidate_score_weights_applied_at": "2026-07-22T08:39:00+09:00",
                    "last_candidate_weight_optimization_status": "ok",
                    "last_live_sync_status": "ok",
                }
            ),
            encoding="utf-8",
        )
        (root / "tmp" / "linux_pipeline_startup.last.json").write_text(
            json.dumps(
                {
                    "status": "ok",
                    "ok": True,
                    "started_at": "2026-07-22T00:00:00+09:00",
                    "finished_at": "2026-07-22T01:00:00+09:00",
                    "stages": {
                        "public_deploy": {
                            "exit_code": 0,
                            "finished_at": "2026-07-22T01:00:00+09:00",
                        }
                    },
                }
            ),
            encoding="utf-8",
        )
        (root / "public-web" / "public" / "data" / "manifest.json").write_text(
            json.dumps(
                {
                    "generated_at": "2026-07-22T01:00:00+09:00",
                    "scan_snapshot_scanned_at": "2026-07-22T00:30:00+09:00",
                    "deployment_contract": {"total_stock_count": 937},
                }
            ),
            encoding="utf-8",
        )

        fetched_urls: list[str] = []

        def fetch(url: str, timeout: int):
            del timeout
            fetched_urls.append(url)
            if url == "http://public/health":
                return {"ok": True}
            if url == "http://trading/health":
                raise OSError("trading health timed out")
            if url.endswith("/api/gateway/status"):
                return {
                    "ok": True,
                    "data": {
                        "connected": True,
                        "primary_connected": True,
                        "server_mode": "real",
                        "resolved_account_no": "masked-test-account",
                        "account_resolved": True,
                        "password_configured": True,
                        "financial_snapshot_ready": True,
                        "live_orders_enabled": True,
                        "last_live_sync_at": "2026-07-22T10:55:00+09:00",
                        "capabilities": {"buy_submit": True, "order_submit": True},
                        "last_gateway_error": None,
                    },
                }
            if url.endswith("/api/strategy/health"):
                raise OSError("strategy health timed out")
            if url.endswith("/api/autotrade/control-state"):
                raise OSError("control state timed out")
            if url.endswith("/api/longterm/state"):
                return {
                    "ok": True,
                    "data": {
                        "engine_state": "STOPPED",
                        "is_active": False,
                        "last_close_cycle_at": "2026-07-21T18:05:00+09:00",
                    },
                }
            if url.endswith("/data/scan-snapshot.json"):
                return {"snapshot": {"scanned_at": "2026-07-22T00:30:00+09:00"}, "rows": [{"code": "005930"}]}
            raise AssertionError(url)

        exit_code, report = build_report(
            project_root=root,
            public_api_base="http://public",
            trading_api_base="http://trading",
            public_origin="https://site",
            max_public_age_hours=96,
            require_live_orders=True,
            fetch=fetch,
            now=datetime(2026, 7, 22, 2, 0, tzinfo=timezone.utc),
            environment={
                "KIWOOM_REST_TRADING_COMMIT_HASH": "abc123",
                "KIWOOM_REST_TRADING_LIVE_ORDERS": "1",
            },
            git_probe=lambda _root: {
                "available": True,
                "head_commit": "abc123",
                "generated_public_data": [],
                "ignored_non_runtime": [],
                "execution_critical": [],
            },
            journal_probe=lambda _root, _environment, _now: {
                "available": True,
                "intent_count": 1,
                "submitted_count": 1,
                "status_counts": {"SUBMITTED": 1},
                "session_counts_available": True,
                "session_intent_count": 1,
                "session_submitted_count": 1,
                "session_status_counts": {"SUBMITTED": 1},
            },
        )

        self.assertEqual(exit_code, 0)
        self.assertEqual(report["verdict"], "ok")
        self.assertEqual(report["pipeline"]["latest"]["completed_stages"], ["public_deploy"])
        self.assertEqual(report["autotrade"]["engine_state"], "READY")
        self.assertEqual(report["public_site"]["row_count"], 1)
        self.assertTrue(report["safety"]["audit_is_read_only"])
        self.assertTrue(report["readiness"]["ready"])
        self.assertTrue(report["readiness"]["live_order_ready"])
        self.assertTrue(report["services"]["trading_api"]["fallback_contract_ok"])
        self.assertFalse(report["services"]["trading_api"]["direct_health_ok"])
        self.assertTrue(
            report["scheduler"]["public_pipeline_scheduler"]["heartbeat_fresh"]
        )
        self.assertEqual(
            report["scheduler"]["public_pipeline_scheduler"]
            ["last_partitioned_research"]["selected_count"],
            0,
        )
        self.assertFalse(
            report["scheduler"]["public_pipeline_scheduler"]
            ["last_partitioned_research"]["ok"]
        )
        self.assertNotIn("partitioned_research_last_run_failed", report["warnings"])
        self.assertTrue(report["autotrade"]["passive_live_ready"])
        self.assertNotIn(
            "live_retry_not_fenced_during_failure",
            report["critical_failures"],
        )
        self.assertEqual(
            report["services"]["autotrade_state"]["source"],
            "fresh_persisted_autotrade_state",
        )
        self.assertEqual(
            report["services"]["autotrade_state"]["strategy_health_error"],
            "strategy health timed out",
        )
        self.assertEqual(
            report["services"]["autotrade_state"]["control_state_error"],
            "control state timed out",
        )
        self.assertFalse(report["trade_evidence"]["broker_fill_proven"])
        self.assertTrue(report["trade_evidence"]["order_submission_proven"])
        self.assertEqual(
            fetched_urls,
            [
                "http://public/health",
                "http://trading/health",
                "http://trading/api/strategy/health",
                "http://trading/api/autotrade/control-state",
                "http://trading/api/gateway/status",
                "https://site/data/scan-snapshot.json",
            ],
        )

    def test_strict_report_fails_on_stalled_transient_engine_state(self) -> None:
        temporary, root = self._root()
        self.addCleanup(temporary.cleanup)

        def fetch(url: str, timeout: int):
            del timeout
            if url in {"http://public/health", "http://trading/health"}:
                return {"ok": True}
            if url.endswith("/api/strategy/health"):
                return {
                    "ok": True,
                    "data": {
                        "engine_state": "PRICE_WARMUP",
                        "mode": "real",
                        "is_engine_active": True,
                        "cycle_stalled": True,
                        "cycle_stalled_reason": (
                            "Autotrade cycle appears stalled in PRICE_WARMUP for 1229 seconds."
                        ),
                        "cycle_stalled_for_seconds": 1229,
                    },
                }
            if url.endswith("/api/gateway/status"):
                return {
                    "ok": True,
                    "data": {
                        "connected": True,
                        "account_resolved": True,
                        "financial_snapshot_ready": True,
                    },
                }
            return {"scanned_at": "2026-07-22T10:59:00+09:00", "rows": [{"code": "005930"}]}

        exit_code, report = build_report(
            project_root=root,
            public_api_base="http://public",
            trading_api_base="http://trading",
            public_origin="https://site",
            max_public_age_hours=96,
            require_live_orders=True,
            fetch=fetch,
            now=datetime(2026, 7, 22, 2, 0, tzinfo=timezone.utc),
        )

        self.assertEqual(exit_code, 1)
        self.assertIn("autotrade_cycle_stalled", report["critical_failures"])
        self.assertNotIn("autotrade_engine_state_unknown", report["warnings"])
        self.assertTrue(report["autotrade"]["cycle_stalled"])
        self.assertEqual(report["autotrade"]["cycle_stalled_for_seconds"], 1229)
        self.assertIn("PRICE_WARMUP", report["autotrade"]["cycle_stalled_reason"])

    def test_report_fails_when_services_and_site_are_unavailable(self) -> None:
        temporary, root = self._root()
        self.addCleanup(temporary.cleanup)

        def fetch(url: str, timeout: int):
            del url, timeout
            raise OSError("unreachable")

        exit_code, report = build_report(
            project_root=root,
            public_api_base="http://public",
            trading_api_base="http://trading",
            public_origin="https://site",
            max_public_age_hours=96,
            fetch=fetch,
            now=datetime(2026, 7, 22, 2, 0, tzinfo=timezone.utc),
        )

        self.assertEqual(exit_code, 1)
        self.assertEqual(report["verdict"], "failed")
        self.assertIn("scheduler_not_running", report["critical_failures"])
        self.assertIn("public_site_snapshot_unavailable", report["critical_failures"])

    def test_public_site_read_retries_a_transient_timeout(self) -> None:
        from scripts import audit_linux_kstock_runtime as audit

        calls: list[int] = []

        def flaky(url: str, timeout: int):
            calls.append(timeout)
            if len(calls) < 3:
                raise OSError("The read operation timed out")
            return {"snapshot": {"scanned_at": "2026-10-28T06:39:01+09:00"}, "rows": [{"code": "005930"}]}

        payload, error, attempts = audit._fetch_public_site(
            flaky, "https://site/data/scan-snapshot.json", sleep=lambda _: None
        )
        self.assertIsNone(error)
        self.assertEqual((attempts, len(payload["rows"])), (3, 1))
        self.assertEqual(calls, [30, 45, 60])

        payload, error, attempts = audit._fetch_public_site(
            lambda url, timeout: {"rows": []}, "https://site/data/scan-snapshot.json", sleep=lambda _: None
        )
        self.assertIsNone(payload)
        self.assertEqual((error, attempts), ("public scan snapshot has no rows", 3))

    def test_quote_freshness_reports_stale_rejections_and_out_of_range_decisions(self) -> None:
        import tempfile
        from scripts import audit_linux_kstock_runtime as audit

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "cache" / "runtime-events").mkdir(parents=True)
            (root / "public-web" / "public" / "data" / "stocks").mkdir(parents=True)
            events = [
                {"ts": "2026-10-27T09:00:02+09:00", "module": "kiwoom_rest_quote", "event": "stale_quote_rejected",
                 "payload": {"code": "143240", "status": "not_traded_today"}},
                {"ts": "2026-10-27T09:01:02+09:00", "module": "kiwoom_rest_quote", "event": "quote_recovered_after_stale",
                 "payload": {"code": "143240", "status": "today_traded"}},
                {"ts": "2026-10-27T09:00:03+09:00", "module": "kiwoom_rest_quote", "event": "stale_quote_rejected",
                 "payload": {"code": "205500", "status": "not_traded_today"}},
            ]
            (root / "cache" / "runtime-events" / "2026-10-27.jsonl").write_text(
                "\n".join(json.dumps(item) for item in events) + "\n", encoding="utf-8")
            (root / "cache" / "orders.json").write_text(json.dumps({"orders": [
                {"code": "143240", "action": "SELL", "price": 15200.0, "reason": "stop_loss", "ts": "2026-10-27T09:00:37+09:00"},
                {"code": "035600", "action": "BUY", "price": 9000.0, "ts": "2026-10-27T10:00:00+09:00"},
                {"code": "052300", "action": "SELL", "price": None, "ts": "2026-10-27T09:01:19+09:00"},
            ]}), encoding="utf-8")
            for code, low, high in (("143240", 15370, 15900), ("035600", 8800, 9100)):
                (root / "public-web" / "public" / "data" / "stocks" / f"{code}-chart.json").write_text(json.dumps(
                    {"candles": [{"date": "20261027", "open": low, "high": high, "low": low, "close": high}]}), encoding="utf-8")
            now = datetime(2026, 10, 27, 18, 0, tzinfo=audit.KST)
            summary = audit._quote_freshness_report(root, now)
            findings = audit._decision_price_range_findings(root, now)
        self.assertEqual((summary["rejected_count"], summary["recovered_count"], summary["unrecovered_codes"]), (2, 1, ["205500"]))
        self.assertEqual([(f["code"], f["price"], f["session_low"]) for f in findings], [("143240", 15200.0, 15370.0)])

    def test_live_order_requirement_turns_unconfirmed_flag_into_failure(self) -> None:
        temporary, root = self._root()
        self.addCleanup(temporary.cleanup)
        (root / "tmp" / "linux_orchestrator.last.json").write_text(
            json.dumps(
                {
                    "status": "running",
                    "ok": True,
                    "started_at": "2026-07-22T00:00:00+09:00",
                    "now": "2026-07-22T11:00:00+09:00",
                    "active_event": "startup",
                    "active_pipeline_started_at": "2026-07-22T00:00:00+09:00",
                }
            ),
            encoding="utf-8",
        )
        self._write_trading_scheduler(
            root,
            now="2026-07-22T11:00:00+09:00",
            live_confirmation_enabled=False,
        )
        (root / "tmp" / "linux_pipeline_startup.last.json").write_text(
            json.dumps({"status": "running", "ok": False, "started_at": "2026-07-22T00:00:00+09:00"}),
            encoding="utf-8",
        )

        def fetch(url: str, timeout: int):
            del timeout
            if url in {"http://public/health", "http://trading/health"}:
                return {"ok": True}
            if url.endswith("/api/strategy/health"):
                return {"ok": True, "data": {"engine_state": "STOPPED", "mode": "real"}}
            if url.endswith("/api/gateway/status"):
                return {
                    "ok": True,
                    "data": {
                        "connected": True,
                        "account_resolved": True,
                        "financial_snapshot_ready": True,
                    },
                }
            if url.endswith("/api/longterm/state"):
                return {"ok": True, "data": {"engine_state": "STOPPED", "is_active": False}}
            return {"scanned_at": "2026-07-22T00:30:00+09:00", "rows": [{"code": "005930"}]}

        exit_code, report = build_report(
            project_root=root,
            public_api_base="http://public",
            trading_api_base="http://trading",
            public_origin="https://site",
            max_public_age_hours=96,
            require_live_orders=True,
            fetch=fetch,
            now=datetime(2026, 7, 22, 2, 0, tzinfo=timezone.utc),
        )

        self.assertEqual(exit_code, 1)
        self.assertIn("live_orders_not_confirmed", report["critical_failures"])
        self.assertIn("autotrade_not_startable", report["critical_failures"])
        self.assertIn("passive_live_readiness_not_confirmed", report["critical_failures"])

    def test_green_service_health_does_not_hide_auth_or_state_endpoint_failure(self) -> None:
        temporary, root = self._root()
        self.addCleanup(temporary.cleanup)
        (root / "tmp" / "linux_orchestrator.last.json").write_text(
            json.dumps(
                {
                    "status": "running",
                    "ok": True,
                    "started_at": "2026-07-23T00:00:00+09:00",
                    "now": "2026-07-23T10:00:00+09:00",
                    "active_event": "startup",
                    "active_pipeline_started_at": "2026-07-23T00:00:00+09:00",
                }
            ),
            encoding="utf-8",
        )
        self._write_trading_scheduler(
            root,
            now="2026-07-23T10:00:00+09:00",
            last_autotrade={
                "action": "start_blocked",
                "at": "2026-07-23T09:59:00+09:00",
                "reason": "invalid JSON response from http://trading-api:8200/api/autotrade/state: HTTP Error 500",
            },
        )
        (root / "tmp" / "linux_pipeline_startup.last.json").write_text(
            json.dumps({"status": "running", "ok": True, "started_at": "2026-07-23T00:00:00+09:00"}),
            encoding="utf-8",
        )

        def fetch(url: str, timeout: int):
            del timeout
            if url in {"http://public/health", "http://trading/health"}:
                return {"ok": True}
            if url.endswith("/api/gateway/status") or url.endswith("/api/strategy/health"):
                raise OSError("HTTP 500: 8005 Token invalid")
            if url.endswith("/api/longterm/state"):
                return {"ok": True, "data": {"engine_state": "STOPPED", "is_active": False}}
            return {"scanned_at": "2026-07-23T09:01:00+09:00", "rows": [{"code": "005930"}]}

        exit_code, report = build_report(
            project_root=root,
            public_api_base="http://public",
            trading_api_base="http://trading",
            public_origin="https://site",
            max_public_age_hours=96,
            require_live_orders=True,
            fetch=fetch,
            now=datetime(2026, 7, 23, 1, 0, tzinfo=timezone.utc),
            environment={"KIWOOM_REST_TRADING_COMMIT_HASH": "abc123"},
            git_probe=lambda _root: {
                "available": True,
                "head_commit": "abc123",
                "generated_public_data": [],
                "ignored_non_runtime": [],
                "execution_critical": [],
            },
            journal_probe=lambda _root, _environment, _now: {
                "available": True,
                "intent_count": 0,
                "submitted_count": 0,
                "status_counts": {},
                "session_counts_available": True,
                "session_intent_count": 0,
                "session_submitted_count": 0,
                "session_status_counts": {},
            },
        )

        self.assertEqual(exit_code, 1)
        self.assertTrue(report["services"]["public_api"]["ok"])
        self.assertTrue(report["services"]["trading_api"]["ok"])
        self.assertIn("account_auth_state_unavailable", report["critical_failures"])
        self.assertIn("autotrade_state_unavailable", report["critical_failures"])
        self.assertIn("live_retry_not_fenced_during_failure", report["critical_failures"])
        self.assertFalse(report["pause"]["pause_file_exists"])
        self.assertFalse(report["services"]["autotrade_state"]["direct_state_endpoint_probed"])
        self.assertIn(
            "HTTP Error 500",
            report["services"]["autotrade_state"]["last_direct_endpoint_failure"]["reason"],
        )

    def test_current_strategy_health_failure_is_not_masked_by_persisted_state(self) -> None:
        temporary, root = self._root()
        self.addCleanup(temporary.cleanup)
        (root / "cache" / "autotrade_state.json").write_text(
            json.dumps(
                {
                    "engine_state": "RUNNING",
                    "mode": "real",
                    "last_live_sync_at": "2026-07-23T09:59:00+09:00",
                }
            ),
            encoding="utf-8",
        )
        (root / "tmp" / "linux_orchestrator.last.json").write_text(
            json.dumps(
                {
                    "status": "running",
                    "ok": True,
                    "now": "2026-07-23T10:00:00+09:00",
                    "active_event": "startup",
                    "active_pipeline_started_at": "2026-07-23T09:59:00+09:00",
                }
            ),
            encoding="utf-8",
        )
        self._write_trading_scheduler(root, now="2026-07-23T10:00:00+09:00")
        (root / "tmp" / "linux_pipeline_startup.last.json").write_text(
            json.dumps(
                {
                    "status": "running",
                    "ok": True,
                    "started_at": "2026-07-23T09:59:00+09:00",
                }
            ),
            encoding="utf-8",
        )

        def fetch(url: str, timeout: int):
            del timeout
            if url in {"http://public/health", "http://trading/health"}:
                return {"ok": True}
            if url.endswith("/api/strategy/health"):
                raise OSError("current strategy health failed")
            if url.endswith("/api/gateway/status"):
                return {
                    "ok": True,
                    "data": {
                        "connected": True,
                        "account_resolved": True,
                        "financial_snapshot_ready": True,
                    },
                }
            return {
                "scanned_at": "2026-07-23T09:59:00+09:00",
                "rows": [{"code": "005930"}],
            }

        exit_code, report = build_report(
            project_root=root,
            public_api_base="http://public",
            trading_api_base="http://trading",
            public_origin="https://site",
            max_public_age_hours=96,
            fetch=fetch,
            now=datetime(2026, 7, 23, 1, 0, tzinfo=timezone.utc),
        )

        self.assertEqual(exit_code, 1)
        self.assertIn("autotrade_state_unavailable", report["critical_failures"])
        self.assertFalse(report["services"]["autotrade_state"]["ok"])
        self.assertTrue(
            report["services"]["autotrade_state"]["persisted_state_used_for_diagnostics"]
        )
        self.assertIn("current strategy health failed", report["services"]["autotrade_state"]["error"])

    def test_stale_scheduler_heartbeat_is_not_reported_as_running(self) -> None:
        temporary, root = self._root()
        self.addCleanup(temporary.cleanup)
        (root / "tmp" / "linux_orchestrator.last.json").write_text(
            json.dumps(
                {
                    "status": "running",
                    "ok": True,
                    "now": "2026-07-23T09:00:00+09:00",
                    "active_event": "startup",
                    "active_pipeline_started_at": "2026-07-23T09:59:00+09:00",
                }
            ),
            encoding="utf-8",
        )
        self._write_trading_scheduler(root, now="2026-07-23T10:00:00+09:00")
        (root / "tmp" / "linux_pipeline_startup.last.json").write_text(
            json.dumps(
                {
                    "status": "running",
                    "ok": True,
                    "started_at": "2026-07-23T09:59:00+09:00",
                }
            ),
            encoding="utf-8",
        )

        def fetch(url: str, timeout: int):
            del timeout
            if url in {"http://public/health", "http://trading/health"}:
                return {"ok": True}
            if url.endswith("/api/strategy/health"):
                return {"ok": True, "data": {"engine_state": "STOPPED", "mode": "real"}}
            if url.endswith("/api/gateway/status"):
                return {
                    "ok": True,
                    "data": {
                        "connected": True,
                        "account_resolved": True,
                        "financial_snapshot_ready": True,
                    },
                }
            return {
                "scanned_at": "2026-07-23T09:59:00+09:00",
                "rows": [{"code": "005930"}],
            }

        exit_code, report = build_report(
            project_root=root,
            public_api_base="http://public",
            trading_api_base="http://trading",
            public_origin="https://site",
            max_public_age_hours=96,
            fetch=fetch,
            now=datetime(2026, 7, 23, 1, 0, tzinfo=timezone.utc),
        )

        self.assertEqual(exit_code, 1)
        self.assertIn("scheduler_heartbeat_stale", report["critical_failures"])
        self.assertFalse(
            report["scheduler"]["public_pipeline_scheduler"]["heartbeat_fresh"]
        )

    def test_report_exposes_stale_monitoring_commit_dirty_weights_ctx_and_scheduler_gaps(self) -> None:
        temporary, root = self._root()
        self.addCleanup(temporary.cleanup)
        (root / "tmp" / "linux_orchestrator.last.json").write_text(
            json.dumps(
                {
                    "status": "running",
                    "ok": True,
                    "started_at": "2026-07-23T00:00:00+09:00",
                    "now": "2026-07-23T10:00:00+09:00",
                    "active_event": "startup",
                    "active_pipeline_started_at": "2026-07-23T00:00:00+09:00",
                    "next_events": {"post_close_pipeline": "2026-07-23T16:20:00+09:00"},
                }
            ),
            encoding="utf-8",
        )
        self._write_trading_scheduler(
            root,
            now="2026-07-23T10:00:00+09:00",
            next_events={"preclose_prepare": "2026-07-23T13:50:00+09:00"},
        )
        (root / "tmp" / "linux_pipeline_startup.last.json").write_text(
            json.dumps(
                {
                    "status": "running",
                    "ok": True,
                    "started_at": "2026-07-23T00:00:00+09:00",
                }
            ),
            encoding="utf-8",
        )

        def fetch(url: str, timeout: int):
            del timeout
            if url in {"http://public/health", "http://trading/health"}:
                return {"ok": True}
            if url.endswith("/api/gateway/status"):
                return {
                    "ok": True,
                    "data": {
                        "connected": True,
                        "account_resolved": True,
                        "financial_snapshot_ready": True,
                    },
                }
            if url.endswith("/api/strategy/health"):
                return {
                    "ok": True,
                    "data": {
                        "engine_state": "STOPPED",
                        "mode": "real",
                        "live_ready": False,
                        "last_live_sync_status": "ok",
                        "last_live_sync_at": "2026-07-23T00:19:49+09:00",
                        "last_cycle_at": "2026-07-23T00:20:51+09:00",
                        "live_positions_count": 3,
                        "context_brake_enabled": False,
                        "context_feed_status": "OFF",
                        "candidate_score_weights_applied_at": "2026-07-22T08:40:00+09:00",
                        "last_candidate_weight_optimization_status": "ok",
                        "candidate_snapshot_scanned_at": "2026-07-22T15:00:00+09:00",
                        "snapshot_source_kind": "preclose_intraday",
                    },
                }
            if url.endswith("/api/longterm/state"):
                return {
                    "ok": True,
                    "data": {
                        "engine_state": "STOPPED",
                        "is_active": False,
                        "last_close_cycle_at": None,
                    },
                }
            return {"scanned_at": "2026-07-23T09:01:00+09:00", "rows": [{"code": "005930"}]}

        exit_code, report = build_report(
            project_root=root,
            public_api_base="http://public",
            trading_api_base="http://trading",
            public_origin="https://site",
            max_public_age_hours=96,
            require_live_orders=True,
            fetch=fetch,
            now=datetime(2026, 7, 23, 1, 0, tzinfo=timezone.utc),
            environment={"KIWOOM_REST_TRADING_COMMIT_HASH": "approved"},
            git_probe=lambda _root: {
                "available": True,
                "head_commit": "deployed",
                "generated_public_data": ["public-web/public/data/manifest.json"],
                "ignored_non_runtime": ["docs/note.md"],
                "execution_critical": ["domains/execution/runtime.py"],
            },
            journal_probe=lambda _root, _environment, _now: {
                "available": True,
                "intent_count": 0,
                "submitted_count": 0,
                "status_counts": {},
                "session_counts_available": True,
                "session_intent_count": 0,
                "session_submitted_count": 0,
                "session_status_counts": {},
            },
        )

        self.assertEqual(exit_code, 1)
        self.assertIn("execution_commit_mismatch", report["critical_failures"])
        self.assertIn("execution_worktree_dirty", report["critical_failures"])
        self.assertIn("live_sync_stale", report["critical_failures"])
        self.assertIn("position_monitoring_not_active", report["critical_failures"])
        self.assertIn("candidate_weights_not_fresh_today", report["critical_failures"])
        self.assertIn("ctx_brake_disabled", report["critical_failures"])
        self.assertEqual(
            report["execution_identity"]["worktree"]["generated_public_data"],
            ["public-web/public/data/manifest.json"],
        )
        self.assertEqual(report["position_monitoring"]["known_position_count"], 3)
        self.assertFalse(report["longterm"]["close_cycle_scheduled"])
        self.assertFalse(report["longterm"]["next_session_orders_scheduled"])
        self.assertFalse(report["trade_evidence"]["order_submission_proven"])

    def test_audit_harness_does_not_start_or_recreate_compose_services(self) -> None:
        root = Path(__file__).resolve().parents[1]
        powershell = (root / "scripts" / "run_real_kstock_harness.ps1").read_text(encoding="utf-8")
        ps_audit = powershell.split('if ($Event -eq "audit")', 1)[1].split(
            'if ($Event -eq "open_check")',
            1,
        )[0]
        self.assertIn("docker compose exec", ps_audit)
        self.assertIn("summarize_linux_kstock_audit.py", ps_audit)
        self.assertIn("Out-Null", ps_audit)
        self.assertNotIn("docker compose up", ps_audit)

        shell = (root / "scripts" / "run_real_kstock_harness.sh").read_text(encoding="utf-8")
        sh_audit = shell.split('if [[ "$EVENT" == "audit" ]]', 1)[1].split(
            'if [[ "$EVENT" == "open_check" ]]',
            1,
        )[0]
        self.assertIn("docker compose exec", sh_audit)
        self.assertIn("summarize_linux_kstock_audit.py", sh_audit)
        self.assertIn('>"$LOG_PATH" 2>&1', sh_audit)
        self.assertNotIn("docker compose up", sh_audit)

    def test_non_audit_harness_refuses_unresolved_image_tag_restore(self) -> None:
        root = Path(__file__).resolve().parents[1]
        shell = (root / "scripts" / "run_real_kstock_harness.sh").read_text(
            encoding="utf-8"
        )
        runtime_lock = shell.index("aws_runtime_recreation.lock")
        marker_guard = shell.index('if [[ -e "$prebuild_tag_restore_marker" ]]')
        first_compose_recreation = min(
            shell.index("docker compose up"),
            shell.index('docker compose "${compose_file_args[@]}"'),
        )
        self.assertLess(marker_guard, first_compose_recreation)
        self.assertLess(runtime_lock, marker_guard)
        self.assertIn('flock -n "$runtime_recreation_lock_fd"', shell)
        self.assertIn("KSTOCK_RUNTIME_RECREATION_LOCK_FD", shell)
        self.assertIn(
            "KSTOCK harness refused: prior service image-tag restoration is unresolved.",
            shell,
        )

    def test_pipeline_harness_is_quiet_by_default_and_bounds_failure_output(self) -> None:
        root = Path(__file__).resolve().parents[1]
        shell = (root / "scripts" / "run_real_kstock_harness.sh").read_text(encoding="utf-8")

        self.assertIn('KSTOCK_HARNESS_VERBOSE:-0', shell)
        self.assertIn('>>"$LOG_PATH" 2>&1', shell)
        self.assertIn('tail -n 80 "$LOG_PATH" | tail -c 32768', shell)
        self.assertNotIn('docker compose "${compose_file_args[@]}" "${pipeline_args[@]}" 2>&1 | tee -a "$LOG_PATH"\ntest', shell)

    def test_cached_deploy_harness_has_an_external_data_api_zero_path(self) -> None:
        root = Path(__file__).resolve().parents[1]
        powershell = (root / "scripts" / "run_real_kstock_harness.ps1").read_text(encoding="utf-8")
        shell = (root / "scripts" / "run_real_kstock_harness.sh").read_text(encoding="utf-8")

        self.assertIn('"deploy_cached"', powershell)
        self.assertIn('$cacheOnly = $Event -eq "deploy_cached"', powershell)
        self.assertIn('$composeFileArgs = @("-f", "compose.public-release.yaml")', powershell)
        self.assertIn('$pipelineArgs[$serviceIndex] = "public-release"', powershell)
        self.assertIn('$pipelineArgs += "--reuse-current-cache"', powershell)
        self.assertIn('docker compose @composeFileArgs @pipelineArgs', powershell)
        self.assertIn('if (-not $cacheOnly)', powershell)
        self.assertIn('"run", "--rm", "--no-deps"', powershell)
        self.assertNotIn('"run", "--no-build", "--rm", "--no-deps"', powershell)
        self.assertNotIn('"run", "--build", "--rm", "--no-deps"', powershell)

        self.assertIn('"deploy_cached"', shell)
        self.assertIn('if [[ "$EVENT" == "deploy_cached" ]]', shell)
        self.assertIn('compose_file_args=(-f compose.public-release.yaml)', shell)
        self.assertIn('pipeline_args[$index]="public-release"', shell)
        self.assertIn('pipeline_args+=(--reuse-current-cache)', shell)
        self.assertIn('docker compose "${compose_file_args[@]}" "${pipeline_args[@]}"', shell)
        self.assertIn('if [[ "$CACHE_ONLY" == "false" ]]', shell)
        self.assertIn("run --rm --no-deps", shell)
        self.assertNotIn("run --no-build --rm --no-deps", shell)
        self.assertNotIn("run --build --rm --no-deps", shell)

    def test_real_harness_propagates_post_close_event_to_pipeline(self) -> None:
        root = Path(__file__).resolve().parents[1]
        powershell = (root / "scripts" / "run_real_kstock_harness.ps1").read_text(
            encoding="utf-8"
        )
        shell = (root / "scripts" / "run_real_kstock_harness.sh").read_text(
            encoding="utf-8"
        )

        self.assertIn('$pipelineEvent = if ($cacheOnly) { "manual" } else { $Event }', powershell)
        self.assertIn('"--event", $pipelineEvent', powershell)
        self.assertIn('PIPELINE_EVENT="$EVENT"', shell)
        self.assertIn(
            'if [[ "$CACHE_ONLY" == "true" ]]; then PIPELINE_EVENT="manual"; fi',
            shell,
        )
        self.assertIn('--event "$PIPELINE_EVENT"', shell)
        self.assertIn('elif [[ "$EVENT" == "startup" ]]; then', shell)
        self.assertIn('STATUS_PATH="/app/tmp/linux_pipeline_startup.last.json"', shell)

    def test_real_harness_rebinds_shared_network_services_if_public_api_changes(self) -> None:
        root = Path(__file__).resolve().parents[1]
        shell = (root / "scripts" / "run_real_kstock_harness.sh").read_text(
            encoding="utf-8"
        )

        self.assertIn("public_api_before=", shell)
        self.assertIn("public_api_after=", shell)
        self.assertIn("aws_runtime_recreation.lock", shell)
        self.assertIn(
            "--force-recreate --no-deps --wait morning-pipeline",
            shell,
        )

    def test_real_harness_keeps_one_runtime_lock_through_stubbed_morning_run(self) -> None:
        bash = (
            str(Path(os.environ.get("SystemRoot", r"C:\Windows")) / "Sysnative" / "bash.exe")
            if os.name == "nt"
            else shutil.which("bash")
        )
        if not bash:
            self.skipTest("bash is unavailable")

        def bash_path(path: Path) -> str:
            resolved = path.resolve()
            if os.name != "nt":
                return resolved.as_posix()
            drive = resolved.drive.rstrip(":").lower()
            return f"/mnt/{drive}{resolved.as_posix()[2:]}"

        def write_stub(path: Path, body: str) -> None:
            path.write_bytes(("#!/usr/bin/env bash\nset -euo pipefail\n" + body).encode("utf-8"))
            path.chmod(0o755)

        with tempfile.TemporaryDirectory() as temporary:
            project_root = Path(temporary) / "project"
            scripts_dir = project_root / "scripts"
            bin_dir = project_root / "bin"
            scripts_dir.mkdir(parents=True)
            bin_dir.mkdir()
            shutil.copy2(
                Path(__file__).resolve().parents[1]
                / "scripts"
                / "run_real_kstock_harness.sh",
                scripts_dir / "run_real_kstock_harness.sh",
            )
            rest_env = project_root / "kiwoom.rest.env"
            rest_env.write_text(
                "KIWOOM_REST_APP_KEY=test-key\nKIWOOM_REST_APP_SECRET=test-secret\n",
                encoding="utf-8",
            )
            (project_root / "public_pipeline.env").write_text(
                "KIWOM_REST_EXPECTED_OUTBOUND_IP=127.0.0.1\n",
                encoding="utf-8",
            )
            write_stub(bin_dir / "python3", "exit 0\n")
            write_stub(
                bin_dir / "docker",
                'exec 9>"$KSTOCK_TEST_LOCK_PATH"\n'
                'if flock -n 9; then echo "runtime lock was released early" >&2; exit 42; fi\n'
                'if [[ "$*" == "compose ps -q public-api" ]]; then echo public-api-id; fi\n'
                'printf "%s\\n" "$*" >> "$KSTOCK_TEST_DOCKER_LOG"\n',
            )
            lock_path = project_root / "tmp" / "aws_runtime_recreation.lock"
            docker_log = project_root / "docker.calls.log"
            harness_log = project_root / "harness.log"
            shell_env = {
                "PATH": (
                    f"{bash_path(bin_dir)}:/usr/local/sbin:/usr/local/bin:"
                    "/usr/sbin:/usr/bin:/sbin:/bin"
                ),
                "KSTOCK_HARNESS_LOG_PATH": bash_path(harness_log),
                "KSTOCK_KIWOOM_REST_ENV_FILE": bash_path(rest_env),
                "KSTOCK_RUNTIME_ENV_FILE": bash_path(project_root / "runtime.env"),
                "KSTOCK_TEST_DOCKER_LOG": bash_path(docker_log),
                "KSTOCK_TEST_LOCK_PATH": bash_path(lock_path),
            }
            exports = "; ".join(
                f"export {key}={shlex.quote(value)}" for key, value in shell_env.items()
            )
            command = (
                f"{exports}; exec /bin/bash "
                f"{shlex.quote(bash_path(scripts_dir / 'run_real_kstock_harness.sh'))} morning"
            )

            completed = subprocess.run(
                [bash, "-c", command],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )

            self.assertEqual(completed.returncode, 0, completed.stderr)
            calls = docker_log.read_text(encoding="utf-8").splitlines()
            self.assertIn("compose up -d --wait public-api", calls)
            self.assertTrue(
                any("scripts/run_linux_morning_pipeline.py" in call for call in calls),
                calls,
            )

    def test_public_release_compose_is_cache_only_and_standalone(self) -> None:
        root = Path(__file__).resolve().parents[1]
        compose = (root / "compose.public-release.yaml").read_text(encoding="utf-8")

        self.assertIn("services:\n  public-release:\n", compose)
        self.assertIn("image: kstock-morning-pipeline:latest", compose)
        self.assertIn("pull_policy: never", compose)
        self.assertNotIn("build:", compose)
        self.assertIn("- scripts.run_linux_morning_pipeline", compose)
        self.assertIn("- --reuse-current-cache", compose)
        self.assertNotIn("public-api", compose)
        self.assertNotIn("depends_on:", compose)
        self.assertNotIn("network_mode:", compose)
        self.assertNotIn("secrets:", compose)
        self.assertNotIn("kiwoom.rest.env", compose)
        self.assertNotIn("/run/secrets", compose)
        self.assertNotIn("KIWOOM_REST_APP_KEY", compose)
        self.assertNotIn("KIWOOM_REST_APP_SECRET", compose)
        self.assertNotIn("KSTOCK_KIWOOM_REST_ENV_FILE", compose)

    def test_git_probe_separates_generated_docs_and_execution_critical_changes(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        paths = [
            root / "public-web" / "public" / "data" / "snapshot.json",
            root / "docs" / "note.md",
            root / "scripts" / "runtime.py",
            root / "deployment" / "index.html",
            root / "domains" / "execution" / "runtime.py",
            root / "domains" / "market_data" / "provider.py",
            root / "platform" / "persistence" / "snapshot.py",
            root / "shared" / "models" / "order.py",
        ]
        for path in paths:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("original\n", encoding="utf-8")
        subprocess.run(["git", "init", "-q"], cwd=root, check=True)
        subprocess.run(["git", "add", "."], cwd=root, check=True)
        subprocess.run(
            [
                "git",
                "-c",
                "user.name=KSTOCK Test",
                "-c",
                "user.email=kstock-test@example.invalid",
                "commit",
                "-qm",
                "fixture",
            ],
            cwd=root,
            check=True,
        )
        for path in paths:
            path.write_text("changed\n", encoding="utf-8")

        result = _git_summary(root)

        self.assertTrue(result["available"])
        self.assertEqual(result["generated_public_data"], ["public-web/public/data/snapshot.json"])
        self.assertEqual(result["ignored_non_runtime"], ["docs/note.md"])
        self.assertEqual(result["site_or_operator_surface"], ["deployment/index.html"])
        self.assertEqual(
            result["execution_critical"],
            [
                "domains/execution/runtime.py",
                "domains/market_data/provider.py",
                "platform/persistence/snapshot.py",
                "shared/models/order.py",
            ],
        )
        self.assertEqual(result["other_source_changes"], ["scripts/runtime.py"])

    def test_git_probe_ignores_stale_read_only_index_stat_for_equal_content(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        tracked = root / "domains" / "execution" / "runtime.py"
        tracked.parent.mkdir(parents=True)
        tracked.write_text("value = 1\n", encoding="utf-8")
        subprocess.run(["git", "init", "-q"], cwd=root, check=True)
        subprocess.run(["git", "add", "."], cwd=root, check=True)
        subprocess.run(
            [
                "git",
                "-c",
                "user.name=KSTOCK Test",
                "-c",
                "user.email=kstock-test@example.invalid",
                "commit",
                "-qm",
                "fixture",
            ],
            cwd=root,
            check=True,
        )
        original_stat = tracked.stat()
        os.utime(
            tracked,
            (original_stat.st_atime + 120, original_stat.st_mtime + 120),
        )
        index_path = root / ".git" / "index"
        original_index_mode = index_path.stat().st_mode
        os.chmod(index_path, original_index_mode & ~0o222)
        try:
            result = _git_summary(root)
        finally:
            os.chmod(index_path, original_index_mode)

        self.assertTrue(result["available"])
        self.assertEqual(result["execution_critical"], [])
        self.assertEqual(result["other_source_changes"], [])

    def test_journal_probe_reads_counts_without_order_details(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        journal_path = root / "cache" / "rest_live_orders.sqlite3"
        journal_path.parent.mkdir(parents=True)
        connection = sqlite3.connect(journal_path)
        try:
            connection.execute(
                """
                CREATE TABLE rest_pilot_order_intents (
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            connection.executemany(
                """
                INSERT INTO rest_pilot_order_intents(status, created_at, updated_at)
                VALUES (?, ?, ?)
                """,
                [
                    ("SUBMITTED", "2026-07-22T09:00:00+09:00", "2026-07-22T09:00:01+09:00"),
                    ("REJECTED", "2026-07-23T09:00:00+09:00", "2026-07-23T09:00:01+09:00"),
                    ("SUBMITTED", "2026-07-23T09:01:00+09:00", "2026-07-23T09:01:01+09:00"),
                ],
            )
            connection.commit()
        finally:
            connection.close()

        result = _journal_summary(
            root,
            {"KIWOOM_REST_TRADING_ORDER_JOURNAL_PATH": str(journal_path)},
            datetime(2026, 7, 23, 10, 0, tzinfo=timezone.utc),
        )

        self.assertTrue(result["available"])
        self.assertEqual(result["intent_count"], 3)
        self.assertEqual(result["submitted_count"], 2)
        self.assertEqual(result["status_counts"], {"REJECTED": 1, "SUBMITTED": 2})
        self.assertEqual(result["session_intent_count"], 2)
        self.assertEqual(result["session_submitted_count"], 1)
        self.assertEqual(result["session_status_counts"], {"REJECTED": 1, "SUBMITTED": 1})



    def test_private_scope_downgrades_public_lane_failures(self) -> None:
        temporary, root = self._root()
        self.addCleanup(temporary.cleanup)

        def fetch(url: str, timeout: int):
            del url, timeout
            raise OSError("unreachable")

        _, report = build_report(
            project_root=root,
            public_api_base="http://public",
            trading_api_base="http://trading",
            public_origin="https://site",
            max_public_age_hours=96,
            audit_scope="private",
            fetch=fetch,
            now=datetime(2026, 7, 22, 2, 0, tzinfo=timezone.utc),
        )

        for finding in (
            "scheduler_not_running",
            "public_api_unhealthy",
            "pipeline_not_healthy_or_recovering",
            "public_site_snapshot_unavailable",
        ):
            self.assertNotIn(finding, report["critical_failures"])
            self.assertIn(finding, report["warnings"])
        self.assertEqual(report["audit_scope"], "private")


if __name__ == "__main__":
    unittest.main()
