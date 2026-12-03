from __future__ import annotations

import json
import os
import tempfile
import threading
import unittest
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from scripts import run_linux_trading_scheduler as scheduler_module
from scripts import run_trading_parameter_harness as harness_module
from domains.risk.premarket_parameter_policy import (
    build_premarket_parameter_policy,
    load_premarket_parameter_config,
)
from domains.execution.execution_cost_learning import build_execution_cost_report
from domains.strategy_parameters.operator_canary import build_operator_canary_promotion_report
from domains.strategy_parameters.profile_search import build_default_shortterm_profile
from domains.strategy_parameters.promotion_policy import canonical_fingerprint


KST = timezone(timedelta(hours=9))


def _scheduler(root: Path) -> scheduler_module.LinuxTradingScheduler:
    args = scheduler_module.parse_args(
        [
            "--project-root",
            str(root),
            "--status-path",
            str(root / "tmp" / "linux_trading_orchestrator.last.json"),
        ]
    )
    scheduler = scheduler_module.LinuxTradingScheduler(args)
    scheduler.delegate._autotrade_tick = lambda now: None
    return scheduler


def _postclose_receipt(scheduler, now, *, status="ok", started="16:20", finished="17:50"):
    scheduler_module.base._write_json_atomic(
        scheduler.root / "tmp/linux_pipeline_post_close.last.json",
        {"event": "post_close", "status": status, "ok": status == "ok",
         "started_at": scheduler_module.base._kst_clock(now, started).isoformat(),
         "finished_at": scheduler_module.base._kst_clock(now, finished).isoformat(),
         "failed_stage": "public_static_export" if status == "failed" else None})


def _run_and_finish_evening(scheduler, now):
    scheduler.run_once(now)
    if scheduler._evening_thread is not None:
        scheduler._evening_thread.join(timeout=5)
        assert not scheduler._evening_thread.is_alive()
    return scheduler._status_payload(now)


def test_evening_pipeline_contention_and_reconcile_queue_do_not_consume_attempts(tmp_path):
    scheduler = _scheduler(tmp_path)
    now = datetime(2026, 11, 27, 22, 10, tzinfo=KST)
    session = now.replace(hour=0, minute=0)
    _postclose_receipt(scheduler, now, started="20:05", finished="21:10")
    transition = tmp_path / "tmp/prebuild_image_tag_restore.required"
    transition.write_text("status=source_transition_in_progress\n", encoding="utf-8")
    with mock.patch.object(scheduler, "_evening_pipeline_slot") as slot:
        scheduler._run_evening_research(lambda: now)
        slot.assert_not_called()
    transition.unlink()
    assert scheduler._evening_window(now) is not None
    scheduler._marker("post_close", now).write_text("2026-11-27T21:10:00+09:00\n")
    scheduler._marker("post_close_reconcile", now).write_text("attempted_at=2026-11-27T21:15:00+09:00\n")
    scheduler_module.base._write_json_atomic(tmp_path / "cache/premarket_data_ready.json",
        {"schema_version": 2, "status": "ready", "trading_session_ready": False, "session_lag": 1})
    try:
        import fcntl
    except ImportError:
        fcntl = None
    path = tmp_path / "tmp/linux_morning_pipeline.lock"
    if fcntl is None:
        path = path.with_name(path.name + ".windows")
    path.write_text("24680\n")
    owner = path.open("r+")
    if fcntl is not None:
        fcntl.flock(owner.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    try:
        with mock.patch.object(scheduler, "_run_evening_evaluation") as worker:
            scheduler._run_evening_research(lambda: now)
        worker.assert_not_called()
        assert scheduler.runtime_status["event_attempts"] == {}
        assert path.read_text() == "24680\n"
    finally:
        owner.close()
        if fcntl is None:
            path.unlink()
    # A prematurely written reconcile marker and an unlocked fd still have
    # only the first receipt. The queued retry has priority until terminal.
    scheduler._run_evening_research(lambda: now)
    assert scheduler.runtime_status["event_attempts"] == {}
    assert scheduler._evening_publication_pending(now, session)
    _postclose_receipt(scheduler, now, status="failed", started="21:15", finished="22:01")
    assert not scheduler._evening_publication_pending(now, session)
    scheduler._marker("post_close_reconcile", now).write_text("reused_collection_at=2026-11-27T21:15:00+09:00\n")
    assert not scheduler._evening_publication_pending(now, session)
    scheduler._marker("post_close_reconcile", now).write_text("2026-11-27T22:02:00+09:00\n")
    assert not scheduler._evening_publication_pending(now, session)
    scheduler_module.base._write_json_atomic(tmp_path / "tmp/linux_orchestrator.last.json",
        {"active_event": "post_close", "active_pipeline_started_at": now.isoformat()})
    assert scheduler._evening_publication_pending(now, session)


def test_evening_fresh_clock_keeps_polling_then_resumes_friday_on_saturday(tmp_path):
    scheduler = _scheduler(tmp_path)
    friday = datetime(2026, 11, 27, 23, 15, tzinfo=KST)
    clock = [friday]
    scheduler.now = lambda: clock[0]
    _postclose_receipt(scheduler, friday, status="failed", started="20:19", finished="22:01")
    scheduler._marker("post_close", friday).write_text("2026-11-27T20:13:00+09:00\n")
    scheduler._marker("post_close_reconcile", friday).write_text("attempted_at=2026-11-27T20:19:00+09:00\n")
    started, release = threading.Event(), threading.Event()
    calls = []

    def evaluate(event, **kwargs):
        calls.append((event, kwargs["session"], kwargs["now"], kwargs["deadline"]))
        if event == "preclose_outcome":
            started.set()
            assert release.wait(5)
            clock[0] = friday.replace(hour=23, minute=31)
        scheduler._marker(event, kwargs["session"]).write_text("completed")
        return {"ok": True, "status": "complete"}

    with mock.patch.dict(os.environ, {"KIWOM_LONGTERM_SCHEDULER_ENABLED": "0", "KIWOM_LINUX_AUTOTRADE_ENABLED": "0"}), mock.patch.object(
            scheduler, "_run_evening_evaluation", side_effect=evaluate), mock.patch.object(scheduler.delegate, "_autotrade_tick") as private:
        scheduler.run_once()
        assert started.wait(3)
        scheduler.run_once()  # Normal private polling continues during research.
        assert private.call_count == 2 and len(calls) == 1
        release.set()
        scheduler._evening_thread.join(timeout=5)
        assert not scheduler._evening_thread.is_alive()
        assert [row[0] for row in calls] == ["preclose_outcome"]
        assert not scheduler._marker("paper_50m", friday).exists()

        restarted = _scheduler(tmp_path)
        saturday = datetime(2026, 11, 28, 0, 10, tzinfo=KST)
        # Friday publication failed, but Saturday has no scheduled publisher.
        assert not restarted._evening_publication_pending(saturday, friday)
        restarted.args.once = True
        restarted.now = lambda: saturday
        with mock.patch.object(restarted, "_run_evening_evaluation", side_effect=evaluate):
            payload = restarted.run_once()
        assert restarted._evening_thread is None
        assert payload["last_paper_50m"]["status"] == "complete"
        assert [row[0] for row in calls] == ["preclose_outcome", "paper_50m"]
        assert calls[-1][1].date() == friday.date() and calls[-1][2] == saturday
        assert calls[-1][3] == saturday.replace(hour=23, minute=30)
        assert not restarted._marker("paper_50m", saturday).exists()
        with mock.patch.object(restarted, "_evening_pipeline_slot") as slot:
            restarted._evening_research_tick(lambda: saturday)
        slot.assert_not_called()  # No research due: do not compete for the lock.
        assert restarted._evening_window(datetime(2026, 11, 29, 1, tzinfo=KST)) is None
        assert restarted._evening_window(datetime(2026, 11, 30, 5, 40, tzinfo=KST)) is None
        dawn = datetime(2026, 11, 30, 5, 0, tzinfo=KST)
        assert restarted._evening_window(dawn)[1] == dawn.replace(hour=5, minute=40)
        with mock.patch.dict(os.environ, {"KIWOM_KRX_MARKET_CLOSED_DATES": "20261130"}):
            holiday = datetime(2026, 11, 30, 12, tzinfo=KST)
            assert restarted._evening_window(holiday)[0].date() == friday.date()


def test_evening_worker_real_execution_failure_evidence_and_timeout(tmp_path):
    from scripts import _evening_research_worker as worker
    from domains.execution import entry_performance
    scheduler = _scheduler(tmp_path)
    now = datetime(2026, 11, 28, 0, 10, tzinfo=KST)
    session = datetime(2026, 11, 27, tzinfo=KST)
    # Real subprocess and SQLite update, with no candidates/orders/positions.
    with scheduler._evening_pipeline_slot() as handle:
        result = scheduler._run_evening_evaluation("preclose_outcome", now=now,
            session=session, deadline=now + timedelta(minutes=1), handle=handle)
    assert result["ok"], result
    assert scheduler._marker("preclose_outcome", session).exists()
    with mock.patch.object(entry_performance, "update_entry_outcomes", side_effect=ValueError("bad evidence")):
        result = worker.evaluate(root=tmp_path, journal_root=scheduler.research_journal_root,
            event="preclose_outcome", session="20261127")
    assert result["response"]["entry_evidence_outcomes"] == {"ok": False, "error": "ValueError"}
    child = mock.MagicMock(returncode=1)
    child.communicate.return_value = (json.dumps(result), "")
    with scheduler._evening_pipeline_slot() as handle, mock.patch.object(scheduler_module.subprocess, "Popen", return_value=child):
        failed = scheduler._run_evening_evaluation("preclose_outcome", now=now,
            session=session, deadline=now + timedelta(hours=2), handle=handle)
    assert failed["response"]["entry_evidence_outcomes"]["error"] == "ValueError"
    assert child.communicate.call_args.kwargs["timeout"] > 3600
    child = mock.MagicMock(returncode=-9)
    child.communicate.side_effect = [scheduler_module.subprocess.TimeoutExpired("worker", 1),
                                    scheduler_module.subprocess.TimeoutExpired("worker", 3), ("", "")]
    with scheduler._evening_pipeline_slot() as handle, mock.patch.object(scheduler_module.subprocess, "Popen", return_value=child):
        result = scheduler._run_evening_evaluation("paper_50m", now=now,
            session=session, deadline=now + timedelta(seconds=11), handle=handle)
    assert result["status"] == "timed_out"
    child.terminate.assert_called_once()
    child.kill.assert_called_once()
    assert not scheduler._marker("paper_50m", session).exists()


def test_restart_preserves_longterm_failure_evidence_and_retry_cooldown(tmp_path: Path) -> None:
    now = datetime.now(KST)
    path = tmp_path / "tmp" / "linux_trading_orchestrator.last.json"
    path.parent.mkdir(parents=True)
    receipt = {"ok": False, "at": (now - timedelta(seconds=10)).isoformat(),
               "status": "failed", "reason": "longterm_profile_changed_since_plan"}
    attempted = (now - timedelta(seconds=2)).isoformat()
    path.write_text(json.dumps({"scheduler": "linux_trading_scheduler",
        "last_longterm_open": receipt, "event_attempts": {"longterm_open": attempted}}), encoding="utf-8")
    restarted = _scheduler(tmp_path)
    assert restarted.runtime_status["last_longterm_open"] == receipt
    assert restarted.runtime_status["event_attempts"]["longterm_open"] == attempted
    assert not restarted._retry_due("longterm_open", now)
    assert not restarted._marker("longterm_open", now).exists()


def _account_prepare_response() -> dict:
    return {
        "data": {
            "connected": True,
            "server_mode": "real",
            "auth_status": "ready",
            "financial_snapshot_ready": True,
            "resolved_account_no": "1234567890",
            "account_queries_complete": True,
            "prepare_completed": True,
        }
    }


def _gateway_ready_response() -> dict:
    return {
        "data": {
            "connected": True,
            "account_resolved": True,
            "financial_snapshot_ready": True,
        }
    }


def _restart_reconnect_http(gateway_connected: bool, engine_active: bool, calls: list[str]):
    def fake_http(method, url, payload=None, timeout_seconds=None):
        calls.append(f"{method} {url}")
        if url.endswith("/api/gateway/status"):
            return {"data": {"connected": gateway_connected, "last_gateway_error": None}}
        if url.endswith("/api/autotrade/control-state"):
            return {"data": {"engine_state": "PAUSED" if engine_active else "STOPPED",
                             "is_engine_active": engine_active}}
        if url.endswith("/api/account/prepare"):
            return _account_prepare_response()
        raise AssertionError(url)
    return fake_http


def test_restart_reconnect_prepares_idle_disconnected_gateway_once_per_cooldown(tmp_path: Path) -> None:
    # 2026-11-02 00:17: after a host reboot the API stayed disconnected until
    # the next weekday 08:20, so the scheduler healthcheck failed overnight.
    scheduler = _scheduler(tmp_path)
    calls: list[str] = []
    night = datetime(2026, 11, 2, 0, 20, tzinfo=KST)
    with mock.patch.dict(os.environ, {"KIWOM_LINUX_AUTOTRADE_ENABLED": "1"}, clear=False), \
            mock.patch.object(scheduler_module.base, "_http_json", side_effect=_restart_reconnect_http(False, False, calls)):
        scheduler._restart_account_reconnect_tick(night)
        assert calls[-1].startswith("POST ") and calls[-1].endswith("/api/account/prepare")
        assert scheduler.runtime_status["last_restart_account_reconnect"]["action"] == "reconnected"
        calls.clear()
        scheduler._restart_account_reconnect_tick(night + timedelta(minutes=5))
        assert calls == []
        scheduler._restart_account_reconnect_tick(night + timedelta(minutes=16))
        assert any(call.endswith("/api/account/prepare") for call in calls)


def test_restart_reconnect_leaves_connected_active_paused_or_premarket_runtime_alone(tmp_path: Path) -> None:
    night = datetime(2026, 11, 2, 0, 20, tzinfo=KST)
    with mock.patch.dict(os.environ, {"KIWOM_LINUX_AUTOTRADE_ENABLED": "1"}, clear=False):
        for connected, active in ((True, False), (False, True)):
            scheduler = _scheduler(tmp_path / f"{connected}-{active}")
            calls: list[str] = []
            with mock.patch.object(scheduler_module.base, "_http_json",
                                   side_effect=_restart_reconnect_http(connected, active, calls)):
                scheduler._restart_account_reconnect_tick(night)
            assert not any(call.endswith("/api/account/prepare") for call in calls)
            assert "last_restart_account_reconnect" not in scheduler.runtime_status

        scheduler = _scheduler(tmp_path / "window")
        calls = []
        with mock.patch.object(scheduler_module.base, "_http_json",
                               side_effect=_restart_reconnect_http(False, False, calls)):
            scheduler._restart_account_reconnect_tick(datetime(2026, 11, 2, 10, 0, tzinfo=KST))
        assert calls == []

        scheduler = _scheduler(tmp_path / "paused")
        scheduler.delegate.pause_path.parent.mkdir(parents=True, exist_ok=True)
        scheduler.delegate.pause_path.write_text("deploy\n", encoding="utf-8")
        calls = []
        with mock.patch.object(scheduler_module.base, "_http_json",
                               side_effect=_restart_reconnect_http(False, False, calls)):
            scheduler._restart_account_reconnect_tick(night)
        assert calls == []


def test_run_once_invokes_restart_reconnect_and_records_it(tmp_path: Path) -> None:
    scheduler = _scheduler(tmp_path)
    sunday_night = datetime(2026, 11, 1, 23, 30, tzinfo=KST)
    with mock.patch.object(scheduler, "_restart_account_reconnect_tick") as tick:
        scheduler.run_once(sunday_night)
    tick.assert_called_once_with(sunday_night)


def _exact_recent_report() -> dict:
    target_weights = {
        "rs": 40.0,
        "pattern": 40.0,
        "quality": 20.0,
    }

    def evaluate(rows, profile, **_kwargs):
        selected = profile["outer_weights"] == target_weights
        return {
            "profile_id": profile["profile_id"],
            "objective": 10.0 if selected else 1.0,
            "cumulative_return_pct": 3.0 if selected else 1.0,
            "max_drawdown_pct": -2.0,
            "trade_count": len(rows),
        }

    with mock.patch.object(
        harness_module,
        "evaluate_shortterm_profile",
        side_effect=evaluate,
    ):
        report = harness_module.run_harness(
            {
                "shortterm_observations": [
                    {"session": f"2026-session-{index:03d}"}
                    for index in range(1, 64)
                ]
            }
        )
    if report.get("status") != "selected":
        raise AssertionError("exact recent-window fixture was not selected")
    return report


def _internal_canary_report(*, source_base_file_fingerprint: str = "d" * 64) -> dict:
    config = load_premarket_parameter_config()
    profile = build_default_shortterm_profile(config)
    profile["outer_weights"] = {"rs": 40.0, "pattern": 40.0, "quality": 20.0}
    profile["profile_id"] = "internal-canary-fixture"
    selected_fingerprint = canonical_fingerprint(
        {
            key: value
            for key, value in profile.items()
            if key not in {"profile_id", "mutation_paths", "search_kind"}
        }
    )
    base_identity = {
        "base_id": "a" * 64,
        "canonical_payload_sha256": "b" * 64,
        "universe_count": 946,
        "membership_fingerprint": "c" * 64,
    }
    lock = {
        "consensus_profile": profile,
        "consensus_profile_fingerprint": selected_fingerprint,
        "consensus_fold_count": 2,
        "base_identity": base_identity,
        "source_base_file_fingerprint": source_base_file_fingerprint,
    }
    lock["development_lock_fingerprint"] = canonical_fingerprint(lock)
    oos = {
        "sealed_oos_opened": True,
        "development_lock_fingerprint": lock["development_lock_fingerprint"],
        "base_identity": deepcopy(base_identity),
        "selected_profile_fingerprint": selected_fingerprint,
        "selected_result": {
            "cumulative_return_pct": -11.0,
            "objective": -29.0,
            "max_drawdown_pct": -18.7,
        },
        "baseline_result": {
            "cumulative_return_pct": -22.0,
            "objective": -48.0,
            "max_drawdown_pct": -19.5,
        },
    }
    oos["artifact_fingerprint"] = canonical_fingerprint(oos)
    cost = build_execution_cost_report([], generated_at="2026-08-09T20:45:00+09:00")
    promotion = build_operator_canary_promotion_report(
        development_lock=lock,
        sealed_oos_report=oos,
        execution_cost_report=cost,
        policy={
            "schema_version": "internal-parameter-canary-policy-v2",
            "enabled": True,
            "approval_id": "user-approved-2026-08-10-internal-weights-canary",
            "approved_at": "2026-08-10T18:30:00+09:00",
            "approved_scope": "weekly_internal_weights_strict_relative_winner_canary",
            "allow_non_positive_research_result": True,
            "require_strict_baseline_improvement": True,
            "maximum_positions": 4,
            "maximum_new_buys_per_day": 1,
            "maximum_new_buys_per_cycle": 1,
            "maximum_absolute_drawdown_pct": 20.0,
        },
    )
    return {
        "schema_version": "weekly-internal-parameter-canary-v2",
        "generated_at": "2026-08-09T21:00:00+09:00",
        "development_lock": lock,
        "sealed_oos_report": oos,
        "execution_cost_report": cost,
        **promotion,
    }


class LinuxTradingSchedulerTests(unittest.TestCase):
    def test_ledger_policy_uses_turnover_cap_instead_of_soft_ramp_pace(self) -> None:
        policy, blockers = scheduler_module.LinuxTradingScheduler._ledger_policy(
            effective={
                "shortterm_profile": {"maximum_positions": 4},
                "allocation": {
                    "daily_new_buy_hard_krw": 800_000,
                    "effective_ramp_daily_buy_cap_krw": 233_333,
                    "rolling_5_session_buy_cap_krw": 2_000_000,
                    "rolling_20_session_buy_cap_krw": 3_200_000,
                },
            }
        )

        self.assertEqual(blockers, [])
        self.assertEqual(policy["daily_committed_buy_cap"], 800_000)

    def test_internal_canary_worker_environment_excludes_broker_credentials(self) -> None:
        with mock.patch.dict(
            os.environ,
            {
                "PATH": "fixture-path",
                "KIWOM_REST_APP_SECRET": "broker-secret",
                "KIWOM_PUBLIC_R2_SECRET_ACCESS_KEY": "r2-secret",
                "CLOUDFLARE_API_TOKEN": "pages-secret",
            },
            clear=True,
        ):
            environment = scheduler_module.LinuxTradingScheduler._weekly_parameter_worker_environment()
        self.assertEqual(environment["PATH"], "fixture-path")
        self.assertNotIn("KIWOM_REST_APP_SECRET", environment)
        self.assertNotIn("KIWOM_PUBLIC_R2_SECRET_ACCESS_KEY", environment)
        self.assertNotIn("CLOUDFLARE_API_TOKEN", environment)
        self.assertEqual(environment["KIWOM_LINUX_AUTOTRADE_ENABLED"], "0")

    def test_weekly_internal_canary_tick_is_idempotent(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))
            sunday = datetime(2026, 8, 9, 21, 0, tzinfo=KST)
            result = {
                "ok": True,
                "status": "auto_live_ready",
                "orders_authorized": False,
                "broker_credentials_inherited": False,
            }
            with mock.patch.object(
                scheduler,
                "_run_internal_canary_subprocess",
                return_value=result,
            ) as worker:
                scheduler._weekly_internal_canary_tick(sunday)
                scheduler._weekly_internal_canary_tick(sunday + timedelta(minutes=1))
            worker.assert_called_once()
            self.assertTrue(scheduler._marker("weekly_internal_canary", sunday).is_file())

    def test_weekly_internal_canary_defers_while_partitioned_research_is_active(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            scheduler = _scheduler(root)
            sunday = datetime(2026, 8, 16, 21, 0, tzinfo=KST)
            lock = root / "tmp" / "partitioned_research.active.lock"
            lock.parent.mkdir(parents=True, exist_ok=True)
            lock.write_text("active\n", encoding="utf-8")

            with mock.patch.object(
                scheduler,
                "_run_internal_canary_subprocess",
                side_effect=AssertionError("canary must not overlap partitioned research"),
            ):
                scheduler._weekly_internal_canary_tick(sunday)

            result = scheduler.runtime_status["last_weekly_internal_canary"]
            self.assertEqual(
                result["status"],
                "deferred_partitioned_research_active",
            )
            self.assertFalse(result["orders_authorized"])
            self.assertFalse(
                scheduler._marker("weekly_internal_canary", sunday).exists()
            )

    def test_internal_canary_resource_preflight_blocks_before_process_launch(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))
            sunday = datetime(2026, 8, 9, 21, 0, tzinfo=KST)
            with mock.patch.object(
                scheduler,
                "_available_memory_mib",
                return_value=400.0,
            ), mock.patch.object(scheduler_module.subprocess, "Popen") as popen:
                result = scheduler._run_internal_canary_subprocess(
                    now=sunday,
                    timeout_seconds=60,
                )
            self.assertEqual(result["status"], "resource_preflight_failed")
            self.assertFalse(result["orders_authorized"])
            popen.assert_not_called()

    def test_premarket_prefers_fresh_internal_operator_canary(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))
            scheduler.shortterm_base_path.parent.mkdir(parents=True, exist_ok=True)
            scheduler.shortterm_base_path.write_text("{}", encoding="utf-8")
            base_fingerprint = scheduler_module.shared_file_fingerprint(
                scheduler.shortterm_base_path
            )
            scheduler.internal_canary_report_path.parent.mkdir(parents=True, exist_ok=True)
            scheduler.internal_canary_report_path.write_text(
                json.dumps(
                    _internal_canary_report(
                        source_base_file_fingerprint=str(base_fingerprint)
                    )
                ),
                encoding="utf-8",
            )
            monday = datetime(2026, 8, 10, 8, 20, tzinfo=KST)
            result = scheduler._prepare_premarket_runtime_profile(monday)
            active = json.loads(scheduler.active_profile_path.read_text(encoding="utf-8"))
            self.assertEqual(result["parameter_refresh_mode"], "weekly_internal_operator_canary")
            self.assertEqual(active["lanes"]["shortterm"]["profile"]["maximum_positions"], 4)
            self.assertEqual(active["lanes"]["shortterm"]["profile"]["maximum_new_buys_per_day"], 1)

    def test_premarket_rejects_internal_canary_from_a_different_current_base(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))
            scheduler.shortterm_base_path.parent.mkdir(parents=True, exist_ok=True)
            scheduler.shortterm_base_path.write_text("current", encoding="utf-8")
            scheduler.internal_canary_report_path.parent.mkdir(parents=True, exist_ok=True)
            scheduler.internal_canary_report_path.write_text(
                json.dumps(_internal_canary_report()),
                encoding="utf-8",
            )

            monday = datetime(2026, 8, 10, 8, 20, tzinfo=KST)

            self.assertIsNone(scheduler._reusable_internal_canary_report(now=monday))

    def test_premarket_rejects_a_stale_v1_internal_canary_contract(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))
            report = _internal_canary_report()
            report["schema_version"] = "weekly-internal-parameter-canary-v1"
            scheduler.internal_canary_report_path.parent.mkdir(parents=True, exist_ok=True)
            scheduler.internal_canary_report_path.write_text(
                json.dumps(report),
                encoding="utf-8",
            )

            monday = datetime(2026, 8, 10, 8, 20, tzinfo=KST)

            self.assertIsNone(scheduler._reusable_internal_canary_report(now=monday))

    def test_execution_cost_learning_tick_writes_no_evidence_floor(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))
            monday = datetime(2026, 8, 10, 20, 45, tzinfo=KST)
            scheduler._execution_cost_learning_tick(monday)
            report = json.loads(scheduler.execution_cost_report_path.read_text(encoding="utf-8"))
            self.assertEqual(report["status"], "no_evidence")
            self.assertEqual(report["effective_round_trip_cost_bps"], 40.0)
            self.assertFalse(report["orders_authorized"])

    def test_restart_restores_premarket_result_evidence(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            status_path = root / "tmp" / "linux_trading_orchestrator.last.json"
            status_path.parent.mkdir(parents=True)
            prior_result = {
                "ok": True,
                "at": "2026-08-05T08:20:00+09:00",
                "status": "ready",
                "profile_fingerprint": "a" * 64,
            }
            status_path.write_text(
                json.dumps(
                    {
                        "scheduler": "linux_trading_scheduler",
                        "status": "running",
                        "last_premarket_weights": prior_result,
                    }
                ),
                encoding="utf-8",
            )

            scheduler = _scheduler(root)

            self.assertEqual(
                scheduler.runtime_status["last_premarket_weights"],
                prior_result,
            )

    def test_weekly_cache_builds_fresh_input_before_running_harness(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))
            scheduler.shortterm_base_path.parent.mkdir(parents=True, exist_ok=True)
            scheduler.shortterm_base_path.write_text("{}", encoding="utf-8")
            built_payload = {
                "status": "needs_evidence",
                "shortterm_observations": [],
                "longterm_observations": [],
                "builder_evidence": {
                    "observation_counts": {"shortterm": 0, "longterm": 0},
                    "blockers": [{"code": "fixture_incomplete"}],
                    "shortterm_observations_embedded": False,
                },
            }

            def fake_build(**kwargs):
                output = Path(kwargs["output_path"])
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_text(json.dumps(built_payload), encoding="utf-8")
                return built_payload

            with mock.patch.object(
                scheduler_module,
                "build_and_write_trading_parameter_harness_input",
                side_effect=fake_build,
            ) as builder, mock.patch.object(
                scheduler_module,
                "run_harness",
                return_value=scheduler._rejected_harness_report(
                    now=datetime(2026, 7, 19, 7, 0, tzinfo=KST),
                    reason="fixture_incomplete",
                    simulation_status="needs_evidence",
                ),
            ) as harness:
                result = scheduler.prepare_weekly_parameter_cache(
                    datetime(2026, 7, 19, 7, 0, tzinfo=KST),
                    force=True,
                )

            builder.assert_called_once()
            harness.assert_called_once()
            self.assertEqual(
                harness.call_args.kwargs["shortterm_base_path"],
                scheduler.shortterm_base_path,
            )
            self.assertEqual(result["input_builder"]["status"], "needs_evidence")
            self.assertEqual(result["input_builder"]["blocker_count"], 1)
            report = json.loads(
                scheduler.harness_report_path.read_text(encoding="utf-8")
            )
            self.assertEqual(
                report["scheduler_input_builder"]["status"],
                "needs_evidence",
            )

    def test_weekly_cache_reuses_matching_report_before_rebuilding_input(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))
            now = datetime(2026, 7, 19, 7, 0, tzinfo=KST)
            scheduler.harness_input_path.parent.mkdir(parents=True, exist_ok=True)
            scheduler.harness_input_path.write_text("{}", encoding="utf-8")
            scheduler.shortterm_base_path.write_text("{}", encoding="utf-8")
            report = scheduler._rejected_harness_report(
                now=now,
                reason="fixture_reusable",
                simulation_status="needs_evidence",
            )
            report["scheduler_weekly_search_date"] = now.date().isoformat()
            report["scheduler_inputs"] = scheduler._current_scheduler_inputs()
            scheduler.harness_report_path.write_text(
                json.dumps(report),
                encoding="utf-8",
            )
            scheduler.promotion_artifact_path.write_text(
                json.dumps(report["promotion_artifact"]),
                encoding="utf-8",
            )

            with mock.patch.object(
                scheduler_module,
                "build_and_write_trading_parameter_harness_input",
            ) as builder, mock.patch.object(
                scheduler_module,
                "run_harness",
            ) as harness:
                result = scheduler.prepare_weekly_parameter_cache(
                    now,
                    force=False,
                )

            self.assertEqual(result["status"], "reused")
            self.assertEqual(result["weekly_search_date"], "2026-07-19")
            self.assertFalse(result["optimizer_executed"])
            builder.assert_not_called()
            harness.assert_not_called()

    def test_recent_unsealed_report_retains_fallback_without_rerunning_optimizer(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))
            report_date = datetime(2026, 8, 8, 7, 0, tzinfo=KST)
            sunday = datetime(2026, 8, 9, 7, 0, tzinfo=KST)
            scheduler.harness_input_path.parent.mkdir(parents=True, exist_ok=True)
            scheduler.harness_input_path.write_text("{}", encoding="utf-8")
            scheduler.shortterm_base_path.write_text("{}", encoding="utf-8")
            report = _exact_recent_report()
            exact_fields = {
                "exact_profile_set_required",
                "expected_profile_count",
                "evaluated_profile_count",
                "expected_profile_set_fingerprint",
                "evaluated_profile_set_fingerprint",
                "evaluation_ledger_fingerprint",
            }
            legacy_contract = {
                key: value
                for key, value in report["selection_contract"].items()
                if key not in exact_fields
            }
            report["selection_contract"] = deepcopy(legacy_contract)
            report["automatic_promotion"]["selection_contract"] = deepcopy(
                legacy_contract
            )
            promotion = report["promotion_artifact"]
            promotion["selection_contract"] = deepcopy(legacy_contract)
            promotion.pop("artifact_fingerprint")
            promotion["artifact_fingerprint"] = (
                scheduler_module.canonical_fingerprint(promotion)
            )
            report["scheduler_weekly_search_date"] = (
                report_date.date().isoformat()
            )
            report["scheduler_inputs"] = scheduler._current_scheduler_inputs()
            scheduler.harness_report_path.write_text(
                json.dumps(report),
                encoding="utf-8",
            )
            scheduler.promotion_artifact_path.write_text(
                json.dumps(promotion),
                encoding="utf-8",
            )

            with mock.patch.object(
                scheduler_module,
                "build_and_write_trading_parameter_harness_input",
            ) as builder, mock.patch.object(
                scheduler_module,
                "run_harness",
            ) as optimizer:
                result = scheduler.prepare_weekly_parameter_cache(
                    sunday,
                    force=False,
                )

            builder.assert_not_called()
            optimizer.assert_not_called()
            self.assertEqual(
                result["status"],
                "recent_unsealed_report_retained_fallback",
            )
            self.assertFalse(result["optimizer_executed"])
            self.assertFalse(result["live_apply_allowed"])
            self.assertEqual(
                result["fallback_reason"],
                "recent_report_missing_exact_profile_ledger",
            )

    def test_corrupted_new_profile_contract_does_not_suppress_optimizer(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))
            sunday = datetime(2026, 8, 9, 7, 0, tzinfo=KST)
            scheduler.harness_input_path.parent.mkdir(parents=True, exist_ok=True)
            scheduler.harness_input_path.write_text("{}", encoding="utf-8")
            scheduler.shortterm_base_path.write_text("{}", encoding="utf-8")
            report = _exact_recent_report()
            report["selection_contract"]["evaluated_profile_count"] = 35
            report["automatic_promotion"]["selection_contract"] = deepcopy(
                report["selection_contract"]
            )
            promotion = report["promotion_artifact"]
            promotion["selection_contract"] = deepcopy(
                report["selection_contract"]
            )
            promotion.pop("artifact_fingerprint")
            promotion["artifact_fingerprint"] = (
                scheduler_module.canonical_fingerprint(promotion)
            )
            report["scheduler_weekly_search_date"] = sunday.date().isoformat()
            report["scheduler_inputs"] = scheduler._current_scheduler_inputs()
            scheduler.harness_report_path.write_text(
                json.dumps(report),
                encoding="utf-8",
            )
            scheduler.promotion_artifact_path.write_text(
                json.dumps(promotion),
                encoding="utf-8",
            )
            rejected = scheduler._rejected_harness_report(
                now=sunday,
                reason="replacement_run",
                simulation_status="failed",
            )
            builder_result = {
                "status": "ready",
                "builder_evidence": {
                    "observation_counts": {"shortterm": 63, "longterm": 0},
                    "blockers": [],
                    "shortterm_observations_embedded": True,
                },
            }

            with mock.patch.object(
                scheduler_module,
                "build_and_write_trading_parameter_harness_input",
                return_value=builder_result,
            ) as builder, mock.patch.object(
                scheduler_module,
                "run_harness",
                return_value=rejected,
            ) as optimizer:
                result = scheduler.prepare_weekly_parameter_cache(
                    sunday,
                    force=False,
                )

            builder.assert_called_once()
            optimizer.assert_called_once()
            self.assertTrue(result["optimizer_executed"])
            self.assertNotEqual(
                result["status"],
                "recent_unsealed_report_retained_fallback",
            )

    def test_complete_relative_winner_can_create_last_promoted_profile(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            scheduler = _scheduler(root)
            sunday = datetime(2026, 8, 9, 7, 0, tzinfo=KST)
            scheduler.harness_input_path.parent.mkdir(parents=True, exist_ok=True)
            scheduler.harness_input_path.write_text("{}", encoding="utf-8")
            scheduler.shortterm_base_path.write_text("{}", encoding="utf-8")
            scheduler_inputs = scheduler._current_scheduler_inputs()
            promoted = _exact_recent_report()
            promoted["scheduler_weekly_search_date"] = sunday.date().isoformat()
            promoted["scheduler_inputs"] = scheduler_inputs
            self.assertTrue(
                scheduler._persist_last_promoted_report(
                    report=promoted,
                    now=sunday,
                )
            )
            self.assertTrue(scheduler.last_promoted_envelope_path.exists())

    def test_last_promoted_profile_expires_at_seven_days(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))
            promoted_at = datetime(2026, 8, 23, 7, 0, tzinfo=KST)
            report = _exact_recent_report()
            report["scheduler_weekly_search_date"] = (
                promoted_at.date().isoformat()
            )
            self.assertTrue(
                scheduler._persist_last_promoted_report(
                    report=report,
                    now=promoted_at,
                )
            )

            self.assertIsNotNone(
                scheduler._last_promoted_weekly_report(
                    now=promoted_at + timedelta(days=6),
                )
            )
            self.assertIsNone(
                scheduler._last_promoted_weekly_report(
                    now=promoted_at + timedelta(days=7),
                )
            )

    def test_same_session_catchup_replaces_resealed_stale_promoted_profile(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))
            promoted_at = datetime(2026, 8, 23, 7, 0, tzinfo=KST)
            now = promoted_at + timedelta(days=12, hours=2)
            report = _exact_recent_report()
            report["scheduler_weekly_search_date"] = (
                promoted_at.date().isoformat()
            )
            self.assertTrue(
                scheduler._persist_last_promoted_report(
                    report=report,
                    now=promoted_at,
                )
            )
            stale_profile = scheduler_module.build_runtime_profile_from_harness(
                report,
                session_date=now.date(),
                generated_at=now,
                source_report=str(scheduler.last_promoted_envelope_path),
            )
            stale_profile["parameter_refresh_mode"] = (
                "same_session_last_promoted_retained"
            )
            stale_profile["weekly_search_date"] = promoted_at.date().isoformat()
            scheduler_module.write_runtime_profile_atomic(
                stale_profile,
                path=scheduler.active_profile_path,
            )

            prepared = scheduler._prepare_safe_same_session_catchup_profile(now)

            self.assertEqual(
                prepared["parameter_refresh_mode"],
                "same_session_safe_fallback",
            )
            self.assertTrue(prepared["fallback_used"])
            self.assertNotEqual(
                prepared["profile_fingerprint"],
                stale_profile["profile_fingerprint"],
            )

    def test_weekly_harness_persists_complete_relative_winner(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))
            sunday = datetime(2026, 8, 9, 7, 0, tzinfo=KST)
            scheduler.harness_input_path.parent.mkdir(parents=True, exist_ok=True)
            scheduler.harness_input_path.write_text("{}", encoding="utf-8")
            scheduler.shortterm_base_path.write_text("{}", encoding="utf-8")
            successful = _exact_recent_report()
            builder_result = {
                "status": "ready",
                "builder_evidence": {
                    "observation_counts": {"shortterm": 63, "longterm": 0},
                    "blockers": [],
                    "shortterm_observations_embedded": True,
                },
            }

            with mock.patch.object(
                scheduler_module,
                "build_and_write_trading_parameter_harness_input",
                return_value=builder_result,
            ), mock.patch.object(
                scheduler_module,
                "run_harness",
                return_value=deepcopy(successful),
            ):
                first = scheduler.prepare_weekly_parameter_cache(
                    sunday,
                    force=True,
                )

            self.assertTrue(first["last_promoted_saved"])
            self.assertTrue(scheduler.last_promoted_envelope_path.exists())
            rejected = scheduler._rejected_harness_report(
                now=sunday + timedelta(days=7),
                reason="next_learning_failed",
                simulation_status="failed",
            )

            with mock.patch.object(
                scheduler_module,
                "build_and_write_trading_parameter_harness_input",
                return_value=builder_result,
            ), mock.patch.object(
                scheduler_module,
                "run_harness",
                return_value=rejected,
            ):
                second = scheduler.prepare_weekly_parameter_cache(
                    sunday + timedelta(days=7),
                    force=True,
                )

            self.assertFalse(second["last_promoted_saved"])
            self.assertTrue(scheduler.last_promoted_envelope_path.exists())

    def test_relative_winner_write_failure_remains_fail_closed(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))
            first_time = datetime(2026, 8, 9, 7, 0, tzinfo=KST)
            report = _exact_recent_report()
            report["scheduler_weekly_search_date"] = (
                first_time.date().isoformat()
            )
            with mock.patch.object(
                scheduler_module,
                "write_json_atomic",
                side_effect=OSError("injected envelope write failure"),
            ) as writer:
                replaced = scheduler._persist_last_promoted_report(
                    report=deepcopy(report),
                    now=first_time + timedelta(days=7),
                )

            self.assertFalse(replaced)
            writer.assert_called_once()
            self.assertFalse(scheduler.last_promoted_envelope_path.exists())

    def test_sunday_weekly_tick_allows_recent_cache_reuse(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))
            sunday = datetime(2026, 7, 19, 7, 0, tzinfo=KST)
            marker = scheduler._marker("weekly_parameter_cache", sunday)

            def seal_receipt(*, now, result):
                self.assertEqual(now, sunday)
                self.assertEqual(result["status"], "reused")
                self.assertFalse(marker.exists())
                return {
                    "ok": True,
                    "status": "reused",
                    "at": sunday.isoformat(timespec="seconds"),
                    "optimizer_executed": False,
                    "receipt_fingerprint": "a" * 64,
                }

            with mock.patch.object(
                scheduler,
                "_run_weekly_parameter_cache_subprocess",
                return_value={
                    "ok": True,
                    "status": "reused",
                    "optimizer_executed": False,
                    "orders_authorized": False,
                },
            ) as worker:
                with mock.patch.object(
                    scheduler,
                    "_write_weekly_parameter_cache_receipt",
                    side_effect=seal_receipt,
                ) as write_receipt:
                    scheduler._weekly_parameter_cache_tick(sunday)

            worker.assert_called_once_with(timeout_seconds=18000.0)
            write_receipt.assert_called_once()
            self.assertEqual(
                scheduler.runtime_status["last_weekly_parameter_cache"]["status"],
                "reused",
            )
            self.assertFalse(
                scheduler.runtime_status["last_weekly_parameter_cache"][
                    "optimizer_executed"
                ]
            )
            self.assertTrue(
                marker.is_file()
            )

    def test_weekly_cache_receipt_survives_scheduler_restart(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            scheduler = _scheduler(root)
            sunday = datetime(2026, 7, 19, 7, 0, tzinfo=KST)
            scheduler.harness_input_path.parent.mkdir(parents=True, exist_ok=True)
            scheduler.harness_input_path.write_text("{}", encoding="utf-8")
            scheduler.shortterm_base_path.write_text("{}", encoding="utf-8")
            report = scheduler._rejected_harness_report(
                now=sunday,
                reason="fixture_reusable",
                simulation_status="needs_evidence",
            )
            report["scheduler_weekly_search_date"] = "2026-07-19"
            scheduler.harness_report_path.write_text(
                json.dumps(report),
                encoding="utf-8",
            )
            scheduler.promotion_artifact_path.write_text(
                json.dumps(report["promotion_artifact"]),
                encoding="utf-8",
            )
            receipt = scheduler._write_weekly_parameter_cache_receipt(
                now=sunday,
                result={
                    "ok": True,
                    "status": "reused",
                    "weekly_search_date": "2026-07-19",
                    "optimizer_executed": False,
                },
            )

            restarted = _scheduler(root)

            restored = restarted.runtime_status[
                "last_weekly_parameter_cache"
            ]
            self.assertEqual(
                restored["receipt_fingerprint"],
                receipt["receipt_fingerprint"],
            )
            self.assertTrue(restored["restored_from_receipt"])
            self.assertTrue(restored["artifacts_current_match"])
            self.assertEqual(restored["changed_artifacts"], [])
            self.assertEqual(set(restored["artifacts"]), {
                "harness_input",
                "shortterm_base",
                "harness_report",
                "promotion_artifact",
                "active_profile",
                "last_promoted_envelope",
            })

            scheduler.harness_input_path.write_text(
                '{"changed": true}',
                encoding="utf-8",
            )
            changed_restart = _scheduler(root)
            changed = changed_restart.runtime_status[
                "last_weekly_parameter_cache"
            ]
            self.assertTrue(changed["restored_from_receipt"])
            self.assertFalse(changed["artifacts_current_match"])
            self.assertEqual(changed["changed_artifacts"], ["harness_input"])

    def test_weekly_cache_receipt_write_failure_never_creates_marker(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))
            sunday = datetime(2026, 7, 19, 7, 0, tzinfo=KST)
            marker = scheduler._marker("weekly_parameter_cache", sunday)

            with mock.patch.object(
                scheduler,
                "_run_weekly_parameter_cache_subprocess",
                return_value={"ok": True, "status": "reused"},
            ), mock.patch.object(
                scheduler,
                "_write_weekly_parameter_cache_receipt",
                side_effect=OSError("receipt disk failure"),
            ):
                scheduler._weekly_parameter_cache_tick(sunday)

            self.assertFalse(marker.exists())
            self.assertEqual(
                scheduler.runtime_status["last_weekly_parameter_cache"][
                    "status"
                ],
                "failed",
            )
            self.assertIn(
                "receipt disk failure",
                scheduler.runtime_status["last_weekly_parameter_cache"][
                    "reason"
                ],
            )

    def test_weekly_cache_never_reuses_old_input_after_builder_failure(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))
            scheduler.harness_input_path.parent.mkdir(parents=True, exist_ok=True)
            scheduler.harness_input_path.write_text(
                json.dumps({"shortterm_observations": [{"session": "old"}]}),
                encoding="utf-8",
            )

            with mock.patch.object(
                scheduler_module,
                "build_and_write_trading_parameter_harness_input",
                side_effect=RuntimeError("builder failed"),
            ), mock.patch.object(scheduler_module, "run_harness") as harness:
                result = scheduler.prepare_weekly_parameter_cache(
                    datetime(2026, 7, 19, 7, 0, tzinfo=KST),
                    force=True,
                )

            harness.assert_not_called()
            self.assertFalse(result["ok"])
            self.assertEqual(result["status"], "failed")
            self.assertEqual(result["simulation_status"], "failed_input_build")
            self.assertEqual(result["input_builder"]["status"], "failed")
            report = json.loads(
                scheduler.harness_report_path.read_text(encoding="utf-8")
            )
            self.assertFalse(report["live_apply_allowed"])
            self.assertEqual(
                report["promotion_blockers"][0]["code"],
                "parameter_harness_input_build_failed",
            )

    def test_weekly_tick_retries_when_input_builder_failed(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))
            now = datetime(2026, 7, 19, 7, 0, tzinfo=KST)
            marker = scheduler._marker("weekly_parameter_cache", now)
            with mock.patch.object(
                scheduler,
                "_run_weekly_parameter_cache_subprocess",
                return_value={"ok": False, "status": "failed"},
            ):
                scheduler._weekly_parameter_cache_tick(now)

            self.assertFalse(marker.exists())
            self.assertEqual(
                scheduler.runtime_status["last_weekly_parameter_cache"]["status"],
                "failed",
            )

    def test_weekly_cache_reports_failure_when_harness_raises(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))
            built_payload = {
                "status": "needs_evidence",
                "shortterm_observations": [],
                "longterm_observations": [],
                "builder_evidence": {
                    "observation_counts": {"shortterm": 0, "longterm": 0},
                    "blockers": [],
                    "shortterm_observations_embedded": True,
                },
            }

            def fake_build(**kwargs):
                output = Path(kwargs["output_path"])
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_text(json.dumps(built_payload), encoding="utf-8")
                return built_payload

            with mock.patch.object(
                scheduler_module,
                "build_and_write_trading_parameter_harness_input",
                side_effect=fake_build,
            ), mock.patch.object(
                scheduler_module,
                "run_harness",
                side_effect=RuntimeError("harness failed"),
            ):
                result = scheduler.prepare_weekly_parameter_cache(
                    datetime(2026, 7, 19, 7, 0, tzinfo=KST),
                    force=True,
                )

            self.assertFalse(result["ok"])
            self.assertEqual(result["status"], "failed")
            self.assertEqual(result["simulation_status"], "failed")
            report = json.loads(
                scheduler.harness_report_path.read_text(encoding="utf-8")
            )
            self.assertFalse(report["live_apply_allowed"])
            self.assertEqual(
                report["promotion_blockers"][0]["code"],
                "parameter_harness_execution_failed",
            )

    def test_weekly_cache_reports_failure_without_promotion_artifact(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))
            built_payload = {
                "status": "needs_evidence",
                "shortterm_observations": [],
                "longterm_observations": [],
                "builder_evidence": {
                    "observation_counts": {"shortterm": 0, "longterm": 0},
                    "blockers": [],
                    "shortterm_observations_embedded": True,
                },
            }

            def fake_build(**kwargs):
                output = Path(kwargs["output_path"])
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_text(json.dumps(built_payload), encoding="utf-8")
                return built_payload

            with mock.patch.object(
                scheduler_module,
                "build_and_write_trading_parameter_harness_input",
                side_effect=fake_build,
            ), mock.patch.object(
                scheduler_module,
                "run_harness",
                return_value={"status": "validated"},
            ):
                result = scheduler.prepare_weekly_parameter_cache(
                    datetime(2026, 7, 19, 7, 0, tzinfo=KST),
                    force=True,
                )

            self.assertFalse(result["ok"])
            self.assertEqual(result["status"], "failed")
            self.assertEqual(result["simulation_status"], "failed_contract")

    def test_autotrade_observation_is_published_before_blocking_profile_apply(self) -> None:
        for ready in (True, False):
            with self.subTest(ready=ready), tempfile.TemporaryDirectory() as temp_dir:
                scheduler = _scheduler(Path(temp_dir))
                current = datetime(2026, 10, 1, 10, 0, tzinfo=KST)
                scheduler.now = lambda: current
                scheduler.delegate.runtime_status["last_autotrade"] = {
                    "action": "paused", "at": current.isoformat(),
                }
                observed = {
                    "action": "already_active", "at": current.isoformat(),
                    "trading_data_ready": ready,
                }

                def observe(_now):
                    scheduler.delegate.runtime_status["last_autotrade"] = observed

                def blocked_apply(_now):
                    persisted = json.loads(
                        scheduler.args.status_path.read_text(encoding="utf-8")
                    )
                    self.assertEqual(persisted["last_autotrade"], observed)
                    self.assertEqual(persisted["status"], "running")
                    self.assertEqual(persisted["heartbeat_at"], current.isoformat())
                    raise RuntimeError("profile application is still pending")

                with mock.patch.object(scheduler, "_weekly_parameter_cache_tick"), \
                     mock.patch.object(scheduler, "_weekly_parameter_catchup_tick"), \
                     mock.patch.object(scheduler, "_weekly_internal_canary_tick"), \
                     mock.patch.object(scheduler, "_prepare_safe_same_session_catchup_profile"), \
                     mock.patch.object(scheduler, "_premarket_buy_gate_status", return_value={}), \
                     mock.patch.object(scheduler.delegate, "_autotrade_tick", side_effect=observe), \
                     mock.patch.object(scheduler, "_premarket_weights_tick", side_effect=blocked_apply):
                    with self.assertRaisesRegex(RuntimeError, "profile application is still pending"):
                        scheduler.run_once(current)

    def test_heartbeat_refresh_preserves_runtime_evidence_during_long_event(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))
            scheduler.now = lambda: datetime(2026, 7, 20, 13, 55, tzinfo=KST)
            capture = {"ok": True, "response": {
                "review_id": "saved-review", "review_snapshot_fingerprint": "sealed-review",
                "candidate_count": 1, "candidates": [{"code": "000020", "evidence": "full"}],
            }}
            scheduler.args.status_path.parent.mkdir(parents=True, exist_ok=True)
            scheduler.args.status_path.write_text(
                json.dumps(
                    {
                        "scheduler": "linux_trading_scheduler",
                        "status": "running",
                        "last_preclose": {"phase": "prepare", "status": "running"},
                        "last_longterm_review_capture": capture,
                        "last_longterm_close": {"review_capture": capture},
                    }
                ),
                encoding="utf-8",
            )

            payload = scheduler._refresh_heartbeat()

            self.assertEqual(payload["heartbeat_at"], "2026-07-20T13:55:00+09:00")
            self.assertEqual(payload["last_preclose"]["phase"], "prepare")
            persisted = json.loads(scheduler.args.status_path.read_text(encoding="utf-8"))
            self.assertEqual(persisted["last_preclose"]["status"], "running")
            for review in [persisted["last_longterm_review_capture"],
                           persisted["last_longterm_close"]["review_capture"]]:
                self.assertNotIn("candidates", review["response"])
                self.assertEqual(review["response"]["candidate_count"], 1)
                self.assertEqual(review["response"]["review_snapshot_fingerprint"], "sealed-review")
            # Simulate a queued status write acquiring the lock after another
            # heartbeat has completed. It must publish the acquisition time.
            later = datetime(2026, 7, 20, 13, 56, tzinfo=KST)
            queued_lock = mock.MagicMock()
            queued_lock.__enter__.side_effect = lambda: setattr(scheduler, "now", lambda: later)
            with mock.patch.object(scheduler, "_status_lock", queued_lock):
                written = scheduler._write_status({"last_longterm_review_capture": capture})
            self.assertEqual(written["heartbeat_at"], later.isoformat(timespec="seconds"))
            self.assertNotIn("candidates", written["last_longterm_review_capture"]["response"])
            self.assertEqual(capture["response"]["candidates"][0]["evidence"], "full")
            unidentified = {"response": {"candidates": ["not-yet-persisted"]}}
            self.assertEqual(scheduler._compact_status_reviews({
                "last_longterm_review_capture": unidentified,
            })["last_longterm_review_capture"], unidentified)

    def test_status_payload_keeps_authority_flags_available_before_long_event_finishes(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))
            current = datetime(2026, 7, 20, 13, 50, tzinfo=KST)
            scheduler.delegate.runtime_status["last_account_refresh"] = {
                "action": "refreshed",
                "at": current.isoformat(),
            }

            with mock.patch.dict(
                os.environ,
                {
                    "KIWOM_LINUX_AUTOTRADE_ENABLED": "1",
                    "KIWOM_LINUX_AUTOTRADE_CONFIRM_LIVE": "0",
                    "KIWOM_LONGTERM_LIVE_EXECUTION_ENABLED": "0",
                    "KIWOM_LONGTERM_CONFIRM_LIVE": "0",
                },
                clear=False,
            ):
                payload = scheduler._status_payload(current)

            self.assertTrue(payload["autotrade_enabled"])
            self.assertFalse(payload["live_confirmation_enabled"])
            self.assertFalse(payload["longterm_live_execution_enabled"])
            self.assertEqual(payload["last_account_refresh"]["action"], "refreshed")
            self.assertEqual(
                payload["next_events"]["preclose_prepare"],
                "2026-07-21T13:50:00+09:00",
            )

    def test_premarket_weights_run_independently_before_autotrade_start(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))
            calls: list[str] = []

            def fake_http(method: str, url: str, **_kwargs):
                calls.append(f"{method} {url}")
                if url.endswith("/health"):
                    return {"ok": True}
                if url.endswith("/api/account/prepare"):
                    return {
                        "data": {
                            "connected": True,
                            "server_mode": "real",
                            "auth_status": "ready",
                            "financial_snapshot_ready": True,
                            "resolved_account_no": "1234567890",
                            "account_queries_complete": True,
                            "prepare_completed": True,
                        }
                    }
                self.assertTrue(scheduler.active_profile_path.is_file())
                profile = json.loads(
                    scheduler.active_profile_path.read_text(encoding="utf-8")
                )
                return {
                    "data": {
                        "ok": True,
                        "status": "ready",
                        "profile_fingerprint": profile["profile_fingerprint"],
                        "runtime_parameter_profile_fingerprint": profile[
                            "profile_fingerprint"
                        ],
                        "consumer_profile_fingerprint": profile[
                            "profile_fingerprint"
                        ],
                    }
                }

            with mock.patch.dict(
                os.environ,
                {"KIWOM_LINUX_AUTOTRADE_ENABLED": "1"},
                clear=False,
            ), mock.patch.object(scheduler_module.base, "_http_json", side_effect=fake_http):
                payload = scheduler.run_once(datetime(2026, 7, 20, 8, 20, tzinfo=KST))

            self.assertTrue(payload["last_premarket_weights"]["ok"])
            self.assertEqual(
                calls,
                [
                    "GET http://trading-api:8200/health",
                    "POST http://trading-api:8200/api/account/prepare",
                    "POST http://trading-api:8200/api/autotrade/premarket/weights",
                ],
            )
            self.assertEqual(
                payload["last_premarket_weights"][
                    "automatic_simulation_status"
                ],
                "skipped_no_reusable_weekly_cache",
            )
            self.assertTrue(payload["last_premarket_weights"]["fallback_used"])
            self.assertEqual(
                len(payload["last_premarket_weights"]["profile_fingerprint"]),
                64,
            )
            self.assertFalse(scheduler.harness_report_path.exists())
            self.assertFalse(scheduler.promotion_artifact_path.exists())

    def test_account_prepare_runs_behind_pause_inside_existing_premarket_event(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))
            scheduler.delegate.pause_path.parent.mkdir(parents=True, exist_ok=True)
            scheduler.delegate.pause_path.write_text("aws_stage_only\n", encoding="utf-8")
            calls: list[str] = []

            def fake_http(method: str, url: str, **_kwargs):
                calls.append(f"{method} {url}")
                if url.endswith("/health"):
                    return {"ok": True}
                if url.endswith("/api/account/prepare"):
                    return {
                        "data": {
                            "connected": True,
                            "server_mode": "real",
                            "auth_status": "ready",
                            "financial_snapshot_ready": True,
                            "resolved_account_no": "1234567890",
                            "account_queries_complete": True,
                            "prepare_completed": True,
                        }
                    }
                if url.endswith("/api/autotrade/premarket/weights"):
                    profile = json.loads(
                        scheduler.active_profile_path.read_text(encoding="utf-8")
                    )
                    return {
                        "data": {
                            "ok": True,
                            "status": "ready",
                            "profile_fingerprint": profile["profile_fingerprint"],
                            "runtime_parameter_profile_fingerprint": profile[
                                "profile_fingerprint"
                            ],
                            "consumer_profile_fingerprint": profile[
                                "profile_fingerprint"
                            ],
                        }
                    }
                raise AssertionError(url)

            with mock.patch.dict(
                os.environ,
                {"KIWOM_LINUX_AUTOTRADE_ENABLED": "1"},
                clear=False,
            ), mock.patch.object(
                scheduler_module.base,
                "_http_json",
                side_effect=fake_http,
            ):
                payload = scheduler.run_once(
                    datetime(2026, 7, 20, 8, 20, tzinfo=KST)
                )

            self.assertEqual(
                calls,
                [
                    "GET http://trading-api:8200/health",
                    "POST http://trading-api:8200/api/account/prepare",
                    "POST http://trading-api:8200/api/autotrade/premarket/weights",
                ],
            )
            self.assertEqual(payload["last_account_refresh"]["action"], "refreshed")
            self.assertTrue(payload["last_premarket_weights"]["ok"])
            self.assertTrue(
                scheduler_module.base._account_refresh_marker_path(
                    scheduler.root,
                    datetime(2026, 7, 20, 8, 20, tzinfo=KST),
                ).is_file()
            )

    def test_premarket_weights_retry_until_staged_weights_are_applied(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))
            marker = scheduler._marker("premarket_weights", datetime(2026, 7, 20, 8, 20, tzinfo=KST))
            statuses = iter(("staged", "ready"))

            def fake_http(*_args, **_kwargs):
                url = str(_args[1])
                if url.endswith("/health"):
                    return {"ok": True}
                if url.endswith("/api/account/prepare"):
                    return _account_prepare_response()
                if url.endswith("/api/gateway/status"):
                    return _gateway_ready_response()
                if url.endswith("/api/autotrade/state"):
                    return {
                        "data": {
                            "last_live_sync_status": "OK",
                            "last_live_sync_at": "2026-07-20T08:20:00+09:00",
                        }
                    }
                profile = json.loads(
                    scheduler.active_profile_path.read_text(encoding="utf-8")
                )
                weights = profile["lanes"]["shortterm"]["profile"][
                    "outer_weights"
                ]
                status = next(statuses)
                return {
                    "data": {
                        "ok": True,
                        "status": status,
                        "selected_weights": weights,
                        "profile_fingerprint": profile["profile_fingerprint"],
                        "runtime_parameter_profile_fingerprint": profile[
                            "profile_fingerprint"
                        ],
                        "consumer_profile_fingerprint": (
                            profile["profile_fingerprint"]
                            if status == "ready"
                            else None
                        ),
                    }
                }

            with mock.patch.dict(
                os.environ,
                {"KIWOM_LINUX_AUTOTRADE_ENABLED": "1"},
                clear=False,
            ), mock.patch.object(
                scheduler_module.base,
                "_http_json",
                side_effect=fake_http,
            ):
                staged = scheduler.run_once(datetime(2026, 7, 20, 8, 20, tzinfo=KST))
                marker_after_staged = marker.is_file()
                applied = scheduler.run_once(datetime(2026, 7, 20, 8, 22, tzinfo=KST))
                marker_after_ready = marker.is_file()

            self.assertFalse(staged["last_premarket_weights"]["ok"])
            self.assertEqual(staged["last_premarket_weights"]["status"], "staged")
            self.assertFalse(marker_after_staged)
            self.assertTrue(applied["last_premarket_weights"]["ok"])
            self.assertEqual(applied["last_premarket_weights"]["status"], "ready")
            self.assertTrue(marker_after_ready)
            self.assertFalse(
                staged["last_premarket_weights"]["runtime_profile"]["reused"]
            )
            self.assertTrue(
                applied["last_premarket_weights"]["runtime_profile"]["reused"]
            )

    def test_public_export_fallback_profile_is_reused_at_premarket(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))
            now = datetime(2026, 7, 20, 8, 20, tzinfo=KST)
            profile = scheduler_module.build_checked_in_runtime_profile(
                session_date=now.date(),
                generated_at=now - timedelta(hours=2),
                fallback_reasons=[
                    "weekly_parameter_cache_missing_stale_or_changed"
                ],
            )
            profile["parameter_refresh_mode"] = "premarket_safe_fallback"
            profile["weekly_search_date"] = ""
            scheduler_module.write_runtime_profile_atomic(
                profile,
                path=scheduler.active_profile_path,
            )

            prepared = scheduler._prepare_premarket_runtime_profile(now)
            persisted = json.loads(
                scheduler.active_profile_path.read_text(encoding="utf-8")
            )

            self.assertTrue(prepared["reused"])
            self.assertEqual(
                prepared["profile_fingerprint"],
                profile["profile_fingerprint"],
            )
            self.assertEqual(
                persisted["profile_fingerprint"],
                profile["profile_fingerprint"],
            )

    def test_stale_daily_marker_reapplies_current_runtime_profile(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))
            now = datetime(2026, 7, 20, 8, 20, tzinfo=KST)
            marker = scheduler._marker("premarket_weights", now)
            marker.parent.mkdir(parents=True, exist_ok=True)
            marker.write_text("prior deployment\n", encoding="utf-8")
            calls: list[str] = []

            def fake_http(method: str, url: str, **_kwargs):
                calls.append(f"{method} {url}")
                if url.endswith("/health"):
                    return {"ok": True}
                if url.endswith("/api/account/prepare"):
                    return _account_prepare_response()
                profile = json.loads(
                    scheduler.active_profile_path.read_text(encoding="utf-8")
                )
                weights = profile["lanes"]["shortterm"]["profile"][
                    "outer_weights"
                ]
                return {
                    "data": {
                        "ok": True,
                        "status": "ready",
                        "selected_weights": weights,
                        "runtime_parameter_profile_fingerprint": profile[
                            "profile_fingerprint"
                        ],
                        "consumer_profile_fingerprint": profile[
                            "profile_fingerprint"
                        ],
                    }
                }

            with mock.patch.dict(
                os.environ,
                {"KIWOM_LINUX_AUTOTRADE_ENABLED": "1"},
                clear=False,
            ), mock.patch.object(
                scheduler_module.base,
                "_http_json",
                side_effect=fake_http,
            ):
                scheduler._premarket_weights_tick(now)
                first_calls = list(calls)
                scheduler._premarket_weights_tick(now)

            self.assertEqual(len(calls), len(first_calls))
            self.assertIn(
                "POST http://trading-api:8200/api/autotrade/premarket/weights",
                first_calls,
            )
            self.assertTrue(scheduler._premarket_marker_matches_runtime(now))
            self.assertNotEqual(
                marker.read_text(encoding="utf-8"),
                "prior deployment\n",
            )

    def test_premarket_never_runs_expensive_harness_when_weekly_cache_is_missing(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))
            scheduler.harness_input_path.parent.mkdir(
                parents=True,
                exist_ok=True,
            )
            harness_payload = {
                "shortterm_observations": [],
                "longterm_observations": [],
            }
            scheduler.harness_input_path.write_text(
                json.dumps(harness_payload),
                encoding="utf-8",
            )
            now = datetime(2026, 7, 20, 8, 20, tzinfo=KST)

            def fake_http(_method: str, url: str, **_kwargs):
                if url.endswith("/health"):
                    return {"ok": True}
                if url.endswith("/api/account/prepare"):
                    return _account_prepare_response()
                return {
                    "data": {
                        "ok": True,
                        "status": "ready",
                        "profile_fingerprint": json.loads(
                            scheduler.active_profile_path.read_text(
                                encoding="utf-8"
                            )
                        )["profile_fingerprint"],
                        "runtime_parameter_profile_fingerprint": json.loads(
                            scheduler.active_profile_path.read_text(
                                encoding="utf-8"
                            )
                        )["profile_fingerprint"],
                        "consumer_profile_fingerprint": json.loads(
                            scheduler.active_profile_path.read_text(
                                encoding="utf-8"
                            )
                        )["profile_fingerprint"],
                    }
                }

            with mock.patch.dict(
                os.environ,
                {"KIWOM_LINUX_AUTOTRADE_ENABLED": "1"},
                clear=False,
            ), mock.patch.object(
                scheduler_module,
                "run_harness",
            ) as run_harness, mock.patch.object(
                scheduler_module.base,
                "_http_json",
                side_effect=fake_http,
            ):
                payload = scheduler.run_once(now)

            run_harness.assert_not_called()
            result = payload["last_premarket_weights"]
            self.assertTrue(result["ok"])
            self.assertEqual(result["profile_status"], "fallback_applied")
            self.assertTrue(result["fallback_used"])
            self.assertIn(
                "weekly_parameter_cache_missing_stale_or_changed",
                result["fallback_reasons"],
            )
            self.assertEqual(
                result["parameter_refresh_mode"],
                "premarket_safe_fallback",
            )
            persisted = json.loads(
                scheduler.active_profile_path.read_text(encoding="utf-8")
            )
            self.assertEqual(
                persisted["profile_fingerprint"],
                result["profile_fingerprint"],
            )

    def test_invalid_weekly_input_is_not_parsed_on_market_start_path(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))
            scheduler.harness_input_path.parent.mkdir(
                parents=True,
                exist_ok=True,
            )
            scheduler.harness_input_path.write_text(
                "{invalid-json",
                encoding="utf-8",
            )
            now = datetime(2026, 7, 20, 8, 20, tzinfo=KST)
            marker = scheduler._marker("premarket_weights", now)

            def fake_http(method: str, url: str, **_kwargs):
                if url.endswith("/health"):
                    return {"ok": True}
                if url.endswith("/api/account/prepare"):
                    return _account_prepare_response()
                self.assertTrue(scheduler.active_profile_path.is_file())
                profile = json.loads(
                    scheduler.active_profile_path.read_text(encoding="utf-8")
                )
                return {
                    "data": {
                        "ok": True,
                        "status": "ready",
                        "profile_fingerprint": profile["profile_fingerprint"],
                        "runtime_parameter_profile_fingerprint": profile[
                            "profile_fingerprint"
                        ],
                        "consumer_profile_fingerprint": profile[
                            "profile_fingerprint"
                        ],
                    }
                }

            with mock.patch.dict(
                os.environ,
                {"KIWOM_LINUX_AUTOTRADE_ENABLED": "1"},
                clear=False,
            ), mock.patch.object(
                scheduler_module.base,
                "_http_json",
                side_effect=fake_http,
            ):
                payload = scheduler.run_once(now)

            result = payload["last_premarket_weights"]
            self.assertTrue(result["ok"])
            self.assertEqual(
                result["automatic_simulation_status"],
                "skipped_no_reusable_weekly_cache",
            )
            self.assertEqual(result["profile_status"], "fallback_applied")
            self.assertIn(
                "weekly_parameter_cache_missing_stale_or_changed",
                result["fallback_reasons"],
            )
            self.assertTrue(marker.is_file())

    def test_missed_premarket_window_applies_safe_fallback_before_autotrade_start(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))
            now = datetime(2026, 7, 20, 8, 41, tzinfo=KST)
            events: list[str] = []

            def fake_http(*_args, **_kwargs):
                url = str(_args[1])
                if url.endswith("/health"):
                    return {"ok": True}
                if url.endswith("/api/account/prepare"):
                    return _account_prepare_response()
                events.append("profile_applied")
                profile = json.loads(
                    scheduler.active_profile_path.read_text(encoding="utf-8")
                )
                return {
                    "data": {
                        "ok": True,
                        "status": "ready",
                        "profile_fingerprint": profile["profile_fingerprint"],
                        "runtime_parameter_profile_fingerprint": profile[
                            "profile_fingerprint"
                        ],
                        "consumer_profile_fingerprint": profile[
                            "profile_fingerprint"
                        ],
                    }
                }

            with mock.patch.dict(
                os.environ,
                {"KIWOM_LINUX_AUTOTRADE_ENABLED": "1"},
                clear=False,
            ), mock.patch.object(
                scheduler_module,
                "run_harness",
            ) as run_harness, mock.patch.object(
                scheduler_module.base,
                "_http_json",
                side_effect=fake_http,
            ), mock.patch.object(
                scheduler.delegate,
                "_autotrade_tick",
                side_effect=lambda _now: events.append("autotrade_start"),
            ):
                payload = scheduler.run_once(now)

            result = payload["last_premarket_weights"]
            self.assertEqual(events, ["autotrade_start", "profile_applied"])
            self.assertTrue(result["ok"])
            self.assertEqual(
                result["automatic_simulation_status"],
                "skipped_missed_window",
            )
            self.assertEqual(result["profile_status"], "fallback_applied")
            self.assertEqual(
                result["parameter_refresh_mode"],
                "same_session_safe_fallback",
            )
            self.assertIn(
                "premarket_event_missed_safe_fallback",
                result["fallback_reasons"],
            )
            self.assertTrue(scheduler._marker("premarket_weights", now).is_file())
            run_harness.assert_not_called()

    def test_restart_after_0820_reuses_exact_current_session_profile_before_autotrade(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            prepared_at = datetime(2026, 7, 20, 8, 20, tzinfo=KST)
            restart_at = datetime(2026, 7, 20, 8, 50, tzinfo=KST)
            first_scheduler = _scheduler(root)
            profile = scheduler_module.build_checked_in_runtime_profile(
                session_date=prepared_at.date(),
                generated_at=prepared_at,
                fallback_reasons=[
                    "weekly_parameter_cache_missing_stale_or_changed"
                ],
            )
            profile["parameter_refresh_mode"] = "premarket_safe_fallback"
            profile["weekly_search_date"] = ""
            scheduler_module.write_runtime_profile_atomic(
                profile,
                path=first_scheduler.active_profile_path,
            )
            expected_fingerprint = profile["profile_fingerprint"]

            scheduler = _scheduler(root)
            events: list[str] = []

            def fake_http(method: str, url: str, **kwargs):
                if url.endswith("/health"):
                    return {"ok": True}
                if url.endswith("/api/account/prepare"):
                    return _account_prepare_response()
                self.assertTrue(url.endswith("/api/autotrade/premarket/weights"))
                self.assertEqual(
                    kwargs["payload"],
                    {"prepared_profile_fingerprint": expected_fingerprint},
                )
                events.append("profile_applied")
                persisted = json.loads(
                    scheduler.active_profile_path.read_text(encoding="utf-8")
                )
                self.assertEqual(
                    persisted["profile_fingerprint"],
                    expected_fingerprint,
                )
                return {
                    "data": {
                        "ok": True,
                        "status": "ready",
                        "selected_weights": persisted["lanes"]["shortterm"][
                            "profile"
                        ]["outer_weights"],
                        "runtime_parameter_profile_fingerprint": (
                            expected_fingerprint
                        ),
                        "consumer_profile_fingerprint": expected_fingerprint,
                    }
                }

            with mock.patch.dict(
                os.environ,
                {"KIWOM_LINUX_AUTOTRADE_ENABLED": "1"},
                clear=False,
            ), mock.patch.object(
                scheduler_module.base,
                "_http_json",
                side_effect=fake_http,
            ), mock.patch.object(
                scheduler.delegate,
                "_autotrade_tick",
                side_effect=lambda _now: events.append("autotrade_tick"),
            ):
                payload = scheduler.run_once(restart_at)

            self.assertEqual(events, ["autotrade_tick", "profile_applied"])
            result = payload["last_premarket_weights"]
            self.assertTrue(result["ok"])
            self.assertTrue(result["runtime_profile"]["reused"])
            self.assertEqual(result["profile_fingerprint"], expected_fingerprint)
            self.assertEqual(
                json.loads(
                    scheduler.active_profile_path.read_text(encoding="utf-8")
                )["profile_fingerprint"],
                expected_fingerprint,
            )
            self.assertTrue(payload["premarket_buy_gate"]["ready"])
            self.assertFalse(
                payload["premarket_buy_gate"]["new_buys_fail_closed"]
            )

    def test_restart_reuses_sealed_fallback_when_weekly_evidence_appears_later(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))
            prepared_at = datetime(2026, 7, 20, 8, 20, tzinfo=KST)
            restart_at = datetime(2026, 7, 20, 8, 50, tzinfo=KST)
            profile = scheduler_module.build_checked_in_runtime_profile(
                session_date=prepared_at.date(),
                generated_at=prepared_at,
                fallback_reasons=[
                    "weekly_parameter_cache_missing_stale_or_changed"
                ],
            )
            profile["parameter_refresh_mode"] = "premarket_safe_fallback"
            profile["weekly_search_date"] = ""
            scheduler_module.write_runtime_profile_atomic(
                profile,
                path=scheduler.active_profile_path,
            )

            with mock.patch.object(
                scheduler,
                "_reusable_weekly_report",
                return_value={"status": "promoted", "appeared_after_seal": True},
            ):
                prepared = scheduler._prepare_premarket_runtime_profile(restart_at)

            self.assertTrue(prepared["reused"])
            self.assertEqual(
                prepared["profile_fingerprint"],
                profile["profile_fingerprint"],
            )
            self.assertEqual(
                json.loads(
                    scheduler.active_profile_path.read_text(encoding="utf-8")
                )["profile_fingerprint"],
                profile["profile_fingerprint"],
            )

    def test_premarket_apply_timeout_does_not_cross_start_or_buy_boundary(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))

            before_monitoring = datetime(
                2026, 7, 20, 8, 39, 59, 900_000, tzinfo=KST
            )
            before_buy = datetime(
                2026, 7, 20, 9, 14, 59, 900_000, tzinfo=KST
            )

            self.assertEqual(
                scheduler._premarket_apply_timeout_seconds(before_monitoring),
                0.0,
            )
            self.assertEqual(
                scheduler._premarket_apply_timeout_seconds(before_buy),
                0.0,
            )

    def test_after_0840_monitoring_runs_before_profile_apply_attempt(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))
            now = datetime(2026, 7, 20, 8, 41, tzinfo=KST)
            events: list[str] = []

            def fake_http(_method: str, url: str, **_kwargs):
                if url.endswith("/health"):
                    return {"ok": True}
                if url.endswith("/api/account/prepare"):
                    return _account_prepare_response()
                self.assertTrue(url.endswith("/api/autotrade/premarket/weights"))
                events.append("profile_apply_started")
                raise TimeoutError("hung profile apply")

            with mock.patch.dict(
                os.environ,
                {"KIWOM_LINUX_AUTOTRADE_ENABLED": "1"},
                clear=False,
            ), mock.patch.object(
                scheduler_module.base,
                "_http_json",
                side_effect=fake_http,
            ), mock.patch.object(
                scheduler.delegate,
                "_autotrade_tick",
                side_effect=lambda _now: events.append("monitoring_tick"),
            ):
                payload = scheduler.run_once(now)

            self.assertEqual(
                events,
                ["monitoring_tick", "profile_apply_started"],
            )
            self.assertFalse(payload["last_premarket_weights"]["ok"])
            self.assertTrue(
                payload["premarket_buy_gate"]["new_buys_fail_closed"]
            )

    def test_after_0915_monitoring_runs_before_profile_apply_attempt(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))
            now = datetime(2026, 7, 20, 9, 16, tzinfo=KST)
            events: list[str] = []

            def fake_http(_method: str, url: str, **_kwargs):
                if url.endswith("/health"):
                    return {"ok": True}
                if url.endswith("/api/account/prepare"):
                    return _account_prepare_response()
                self.assertTrue(url.endswith("/api/autotrade/premarket/weights"))
                events.append("profile_apply_started")
                raise TimeoutError("hung profile apply")

            scheduler.now = lambda: now
            with mock.patch.dict(
                os.environ,
                {"KIWOM_LINUX_AUTOTRADE_ENABLED": "1"},
                clear=False,
            ), mock.patch.object(
                scheduler_module.base,
                "_http_json",
                side_effect=fake_http,
            ), mock.patch.object(
                scheduler.delegate,
                "_autotrade_tick",
                side_effect=lambda _now: events.append("monitoring_tick"),
            ):
                scheduler.run_once(now)

            self.assertEqual(
                events,
                ["monitoring_tick", "profile_apply_started"],
            )

    def test_profile_apply_budget_uses_fresh_clock_after_account_prepare(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))
            tick_at = datetime(2026, 7, 20, 8, 39, 50, tzinfo=KST)
            transport_at = datetime(
                2026, 7, 20, 8, 39, 59, 900_000, tzinfo=KST
            )
            weight_calls: list[str] = []

            def fake_http(_method: str, url: str, **_kwargs):
                if url.endswith("/health"):
                    return {"ok": True}
                if url.endswith("/api/account/prepare"):
                    return _account_prepare_response()
                weight_calls.append(url)
                raise AssertionError("weight call must be skipped without budget")

            scheduler.now = lambda: transport_at
            with mock.patch.dict(
                os.environ,
                {"KIWOM_LINUX_AUTOTRADE_ENABLED": "1"},
                clear=False,
            ), mock.patch.object(
                scheduler_module.base,
                "_http_json",
                side_effect=fake_http,
            ):
                scheduler._premarket_weights_tick(tick_at)

            self.assertEqual(weight_calls, [])
            self.assertFalse(scheduler.runtime_status["last_premarket_weights"]["ok"])
            self.assertIn(
                "no safe premarket profile apply budget",
                scheduler.runtime_status["last_premarket_weights"]["reason"],
            )

    def test_ready_consumer_cannot_mask_active_runtime_fingerprint_mismatch(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))
            now = datetime(2026, 7, 20, 8, 20, tzinfo=KST)

            def fake_http(_method: str, url: str, **_kwargs):
                if url.endswith("/health"):
                    return {"ok": True}
                if url.endswith("/api/account/prepare"):
                    return _account_prepare_response()
                profile = json.loads(
                    scheduler.active_profile_path.read_text(encoding="utf-8")
                )
                prepared = profile["profile_fingerprint"]
                return {
                    "data": {
                        "ok": True,
                        "status": "ready",
                        "selected_weights": profile["lanes"]["shortterm"][
                            "profile"
                        ]["outer_weights"],
                        "runtime_parameter_profile_fingerprint": "f" * 64,
                        "consumer_profile_fingerprint": prepared,
                    }
                }

            with mock.patch.dict(
                os.environ,
                {"KIWOM_LINUX_AUTOTRADE_ENABLED": "1"},
                clear=False,
            ), mock.patch.object(
                scheduler_module.base,
                "_http_json",
                side_effect=fake_http,
            ):
                payload = scheduler.run_once(now)

            self.assertFalse(payload["last_premarket_weights"]["ok"])
            self.assertFalse(scheduler._marker("premarket_weights", now).exists())

    def test_0914_fingerprint_mismatch_keeps_buy_gate_closed_without_stopping_monitoring(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))
            now = datetime(2026, 7, 20, 9, 14, tzinfo=KST)
            weights_timeouts: list[float] = []
            events: list[str] = []

            def fake_http(_method: str, url: str, **kwargs):
                if url.endswith("/health"):
                    return {"ok": True}
                if url.endswith("/api/account/prepare"):
                    return _account_prepare_response()
                self.assertTrue(url.endswith("/api/autotrade/premarket/weights"))
                prepared_fingerprint = json.loads(
                    scheduler.active_profile_path.read_text(encoding="utf-8")
                )["profile_fingerprint"]
                self.assertEqual(
                    kwargs["payload"],
                    {"prepared_profile_fingerprint": prepared_fingerprint},
                )
                weights_timeouts.append(float(kwargs["timeout_seconds"]))
                events.append("profile_rejected")
                return {
                    "data": {
                        "ok": True,
                        "status": "ready",
                        "runtime_parameter_profile_fingerprint": "f" * 64,
                        "consumer_profile_fingerprint": "f" * 64,
                    }
                }

            with mock.patch.dict(
                os.environ,
                {"KIWOM_LINUX_AUTOTRADE_ENABLED": "1"},
                clear=False,
            ), mock.patch.object(
                scheduler_module.base,
                "_http_json",
                side_effect=fake_http,
            ), mock.patch.object(
                scheduler.delegate,
                "_autotrade_tick",
                side_effect=lambda _now: events.append("monitoring_tick"),
            ):
                payload = scheduler.run_once(now)

            self.assertEqual(events, ["monitoring_tick", "profile_rejected"])
            self.assertEqual(len(weights_timeouts), 1)
            self.assertLessEqual(
                weights_timeouts[0],
                float(scheduler.args.retry_seconds),
            )
            self.assertFalse(payload["last_premarket_weights"]["ok"])
            self.assertFalse(
                scheduler._marker("premarket_weights", now).exists()
            )
            self.assertFalse(payload["premarket_buy_gate"]["ready"])
            self.assertTrue(
                payload["premarket_buy_gate"]["new_buys_fail_closed"]
            )
            self.assertTrue(
                payload["premarket_buy_gate"]["monitoring_and_sells_allowed"]
            )

    def test_ready_api_fingerprint_mismatch_does_not_create_premarket_marker(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))
            now = datetime(2026, 7, 20, 8, 20, tzinfo=KST)

            def fake_http(_method: str, url: str, **_kwargs):
                if url.endswith("/health"):
                    return {"ok": True}
                if url.endswith("/api/account/prepare"):
                    return _account_prepare_response()
                return {
                    "data": {
                        "ok": True,
                        "status": "ready",
                        "profile_fingerprint": "f" * 64,
                        "consumer_profile_fingerprint": "f" * 64,
                    }
                }

            with mock.patch.dict(
                os.environ,
                {"KIWOM_LINUX_AUTOTRADE_ENABLED": "1"},
                clear=False,
            ), mock.patch.object(
                scheduler_module.base,
                "_http_json",
                side_effect=fake_http,
            ):
                payload = scheduler.run_once(now)

            result = payload["last_premarket_weights"]
            self.assertFalse(result["ok"])
            self.assertEqual(result["status"], "failed")
            self.assertIn("fingerprint", result["reason"])
            self.assertFalse(scheduler._marker("premarket_weights", now).exists())

    def test_weekly_precompute_is_reused_daily_then_expires_after_seven_days(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            sunday = datetime(2026, 7, 19, 7, 0, tzinfo=KST)
            monday = datetime(2026, 7, 20, 8, 20, tzinfo=KST)
            cache = _scheduler(root).prepare_weekly_parameter_cache(
                sunday,
                force=True,
            )
            first = _scheduler(root)._prepare_premarket_runtime_profile(monday)
            tuesday = _scheduler(root)._prepare_premarket_runtime_profile(
                monday + timedelta(days=1)
            )
            next_monday = _scheduler(
                root
            )._prepare_premarket_runtime_profile(
                sunday + timedelta(days=7)
            )

            self.assertEqual(cache["status"], "computed")
            self.assertEqual(
                first["parameter_refresh_mode"],
                "premarket_safe_fallback",
            )
            self.assertEqual(
                tuesday["parameter_refresh_mode"],
                "premarket_safe_fallback",
            )
            self.assertEqual(tuesday["weekly_search_date"], "")
            self.assertEqual(
                next_monday["parameter_refresh_mode"],
                "premarket_safe_fallback",
            )
            self.assertEqual(next_monday["weekly_search_date"], "")
            active = json.loads(
                (root / "cache" / "active_trading_parameter_profile.json")
                .read_text(encoding="utf-8")
            )
            self.assertEqual(active["session_date"], "2026-07-26")

    def test_evidence_change_uses_immediate_fallback_until_next_precompute(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            monday = datetime(2026, 7, 20, 8, 20, tzinfo=KST)
            first_scheduler = _scheduler(root)
            first_scheduler.prepare_weekly_parameter_cache(
                monday,
                force=True,
            )
            input_path = (
                root / "cache" / "trading_parameter_harness_input.json"
            )
            input_path.write_text(
                json.dumps(
                    {
                        "shortterm_observations": [],
                        "longterm_observations": [],
                    }
                ),
                encoding="utf-8",
            )
            wednesday = monday + timedelta(days=2)
            scheduler = _scheduler(root)
            with mock.patch.object(
                scheduler_module,
                "run_harness",
            ) as run_harness:
                result = scheduler._prepare_premarket_runtime_profile(
                    wednesday
                )

            run_harness.assert_not_called()
            self.assertEqual(
                result["parameter_refresh_mode"],
                "premarket_safe_fallback",
            )
            self.assertEqual(result["weekly_search_date"], "")

    def test_weekly_precompute_runs_harness_without_trading_api_calls(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))
            scheduler.harness_input_path.parent.mkdir(parents=True, exist_ok=True)
            harness_payload = {
                "shortterm_observations": [],
                "longterm_observations": [],
            }
            scheduler.harness_input_path.write_text(
                json.dumps(harness_payload),
                encoding="utf-8",
            )
            now = datetime(2026, 7, 19, 7, 0, tzinfo=KST)
            rejected = scheduler._rejected_harness_report(
                now=now,
                reason="test_insufficient_evidence",
                simulation_status="needs_evidence",
            )

            with mock.patch.object(
                scheduler_module,
                "build_and_write_trading_parameter_harness_input",
                return_value={
                    **harness_payload,
                    "status": "needs_evidence",
                    "builder_evidence": {
                        "observation_counts": {
                            "shortterm": 0,
                            "longterm": 0,
                        },
                        "blockers": [],
                    },
                },
            ), mock.patch.object(
                scheduler_module,
                "run_harness",
                return_value=rejected,
            ) as run_harness, mock.patch.object(
                scheduler_module.base,
                "_http_json",
            ) as http_json:
                result = scheduler.prepare_weekly_parameter_cache(
                    now,
                    force=True,
                )

            run_harness.assert_called_once_with(
                harness_payload,
                shortterm_base_path=None,
            )
            http_json.assert_not_called()
            self.assertEqual(result["status"], "computed")
            self.assertTrue(scheduler.harness_report_path.is_file())
            self.assertTrue(scheduler.promotion_artifact_path.is_file())

    def test_sunday_scheduler_automatically_precomputes_weekly_cache(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))
            sunday = datetime(2026, 7, 19, 7, 0, tzinfo=KST)
            child_result = {
                "ok": True,
                "status": "computed",
                "weekly_search_date": "2026-07-19",
                "simulation_status": "selected",
                "input_builder": {"status": "needs_evidence"},
                "harness_report_path": str(scheduler.harness_report_path),
                "promotion_artifact_path": str(
                    scheduler.promotion_artifact_path
                ),
            }
            process = mock.MagicMock()
            process.communicate.return_value = (json.dumps(child_result), "")
            process.returncode = 0

            secret_environment = {
                "KIWOOM_REST_APP_KEY": "broker-key",
                "KIWOM_REST_APP_SECRET": "broker-secret",
                "KIWOM_REST_ACCOUNT_NO": "12345678",
                "CLOUDFLARE_API_TOKEN": "cloudflare-secret",
                "AWS_ACCESS_KEY_ID": "aws-key",
                "AWS_SECRET_ACCESS_KEY": "aws-secret",
            }
            with mock.patch.dict(
                os.environ,
                secret_environment,
                clear=False,
            ), mock.patch.object(
                scheduler_module,
                "build_and_write_trading_parameter_harness_input",
            ) as input_builder, mock.patch.object(
                scheduler_module,
                "run_harness",
            ) as run_harness, mock.patch.object(
                scheduler_module.base,
                "_http_json",
            ) as http_json, mock.patch.object(
                scheduler,
                "_write_weekly_parameter_cache_receipt",
                side_effect=lambda **kwargs: {
                    **kwargs["result"],
                    "receipt_fingerprint": "a" * 64,
                },
            ) as write_receipt, mock.patch.object(
                scheduler_module.subprocess,
                "Popen",
                return_value=process,
            ) as popen:
                payload = scheduler.run_once(sunday)

            input_builder.assert_not_called()
            run_harness.assert_not_called()
            http_json.assert_not_called()
            popen.assert_called_once()
            write_receipt.assert_called_once()
            process.communicate.assert_called_once_with(timeout=18000.0)
            command = popen.call_args.args[0]
            self.assertIn("--prepare-weekly-parameter-cache", command)
            child_environment = popen.call_args.kwargs["env"]
            for name in secret_environment:
                self.assertNotIn(name, child_environment)
            self.assertEqual(
                child_environment["KIWOM_LINUX_AUTOTRADE_ENABLED"],
                "0",
            )
            self.assertEqual(
                child_environment["KIWOM_LONGTERM_LIVE_EXECUTION_ENABLED"],
                "0",
            )
            self.assertEqual(
                payload["last_weekly_parameter_cache"]["status"],
                "computed",
            )
            self.assertTrue(
                payload["last_weekly_parameter_cache"]["subprocess"]
            )
            self.assertFalse(
                payload["last_weekly_parameter_cache"]["orders_authorized"]
            )
            self.assertTrue(
                scheduler._marker("weekly_parameter_cache", sunday).is_file()
            )

    def test_sunday_weekly_subprocess_requires_zero_exit_and_valid_json(self) -> None:
        for stdout, return_code, expected_reason in (
            (
                json.dumps({"ok": True, "status": "computed"}),
                2,
                "harness subprocess exited 2",
            ),
            ("not-json", 0, "harness subprocess result is invalid JSON"),
        ):
            with self.subTest(return_code=return_code, stdout=stdout):
                with tempfile.TemporaryDirectory() as temp_dir:
                    scheduler = _scheduler(Path(temp_dir))
                    sunday = datetime(2026, 7, 19, 7, 0, tzinfo=KST)
                    process = mock.MagicMock()
                    process.communicate.return_value = (stdout, "")
                    process.returncode = return_code

                    with mock.patch.object(
                        scheduler_module.subprocess,
                        "Popen",
                        return_value=process,
                    ):
                        scheduler._weekly_parameter_cache_tick(sunday)

                    result = scheduler.runtime_status[
                        "last_weekly_parameter_cache"
                    ]
                    self.assertFalse(result["ok"])
                    self.assertEqual(result["status"], "failed")
                    self.assertEqual(result["reason"], expected_reason)
                    self.assertFalse(
                        scheduler._marker(
                            "weekly_parameter_cache",
                            sunday,
                        ).exists()
                    )

    def test_sunday_weekly_subprocess_timeout_terminates_then_kills(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))
            sunday = datetime(2026, 7, 19, 7, 0, tzinfo=KST)
            process = mock.MagicMock()
            process.communicate.side_effect = [
                scheduler_module.subprocess.TimeoutExpired("harness", 60),
                scheduler_module.subprocess.TimeoutExpired("harness", 10),
                ("", ""),
            ]

            with mock.patch.object(
                scheduler_module.subprocess,
                "Popen",
                return_value=process,
            ):
                scheduler._weekly_parameter_cache_tick(sunday)

            process.terminate.assert_called_once()
            process.kill.assert_called_once()
            self.assertEqual(process.communicate.call_count, 3)
            result = scheduler.runtime_status["last_weekly_parameter_cache"]
            self.assertFalse(result["ok"])
            self.assertTrue(result["timed_out"])
            self.assertEqual(result["reason"], "harness subprocess timed out")
            self.assertFalse(
                scheduler._marker("weekly_parameter_cache", sunday).exists()
            )

    def test_weekly_parameter_worker_exit_code_reflects_result(self) -> None:
        worker = mock.MagicMock()
        with mock.patch.object(
            scheduler_module,
            "LinuxTradingScheduler",
            return_value=worker,
        ), mock.patch("builtins.print"):
            worker.prepare_weekly_parameter_cache.return_value = {
                "ok": True,
                "status": "computed",
            }
            self.assertEqual(
                scheduler_module.main(["--prepare-weekly-parameter-cache"]),
                0,
            )
            worker.prepare_weekly_parameter_cache.return_value = {
                "ok": False,
                "status": "failed",
            }
            self.assertEqual(
                scheduler_module.main(["--prepare-weekly-parameter-cache"]),
                2,
            )

    def test_weekly_input_worker_builds_without_starting_search(self) -> None:
        worker = mock.MagicMock()
        with mock.patch.object(
            scheduler_module,
            "LinuxTradingScheduler",
            return_value=worker,
        ), mock.patch.object(
            scheduler_module,
            "build_and_write_trading_parameter_harness_input",
            return_value={"status": "needs_evidence"},
        ) as builder, mock.patch("builtins.print"):
            self.assertEqual(
                scheduler_module.main(["--build-weekly-parameter-input"]),
                0,
            )

        builder.assert_called_once()
        worker.prepare_weekly_parameter_cache.assert_not_called()

    def test_longterm_open_requires_both_flags_and_uses_only_longterm_endpoint(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))
            calls: list[str] = []

            def fake_http(method: str, url: str, **_kwargs):
                calls.append(f"{method} {url}")
                return {
                    "data": {
                        "ran": True,
                        "engine_state": "RUNNING",
                        "submitted_count": 1,
                        "rejected_count": 0,
                    }
                }

            with mock.patch.dict(
                os.environ,
                {
                    "KIWOM_LINUX_AUTOTRADE_ENABLED": "0",
                    "KIWOM_LONGTERM_LIVE_EXECUTION_ENABLED": "1",
                    "KIWOM_LONGTERM_CONFIRM_LIVE": "1",
                },
                clear=False,
            ), mock.patch.object(scheduler_module.base, "_http_json", side_effect=fake_http):
                payload = scheduler.run_once(datetime(2026, 7, 20, 9, 1, tzinfo=KST))

            self.assertTrue(payload["last_longterm_open"]["ok"])
            self.assertEqual(
                calls,
                ["POST http://trading-api:8200/api/longterm/run-next-session-orders"],
            )

    def test_longterm_close_builds_plan_without_enabling_live_orders(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))
            calls: list[str] = []
            _postclose_receipt(scheduler, datetime(2026, 7, 20, 18, 5, tzinfo=KST))

            def fake_http(method: str, url: str, **_kwargs):
                calls.append(f"{method} {url}")
                if url.endswith("/api/longterm/state"):
                    return {"data": {"is_active": False}}
                if url.endswith("/api/longterm/start"):
                    return {"data": {"is_active": True, "engine_state": "SCHEDULED"}}
                if url.endswith("/api/longterm/run-close-cycle"):
                    return {"data": {"ran": True, "engine_state": "READY_FOR_NEXT_SESSION"}}
                if url.endswith("/api/longterm/reviews/capture"):
                    return {
                        "data": {
                            "review_mode": "scheduled_daily_close_evidence",
                            "capture_policy": "all_dynamic_outcome_eligible_candidates",
                            "candidate_count": 17,
                            "eligible_candidate_count": 17,
                            "captured_eligible_membership_count": 17,
                            "evidence_ready_candidate_count": 17,
                            "evidence_blocked_candidate_count": 0,
                            "evidence_session_date": "2026-07-20",
                            "snapshot_stale": False,
                            "position_engine_context_blocked_count": 0,
                            "provenance": {
                                "verification_status": "verified",
                                "lookahead_free": True,
                            },
                        }
                    }
                raise AssertionError(url)

            with mock.patch.dict(
                os.environ,
                {
                    "KIWOM_LINUX_AUTOTRADE_ENABLED": "0",
                    "KIWOM_LONGTERM_SCHEDULER_ENABLED": "1",
                    "KIWOM_LONGTERM_LIVE_EXECUTION_ENABLED": "0",
                },
                clear=False,
            ), mock.patch.object(scheduler_module.base, "_http_json", side_effect=fake_http):
                payload = _run_and_finish_evening(scheduler, datetime(2026, 7, 20, 18, 5, tzinfo=KST))

            self.assertTrue(payload["last_longterm_close"]["ok"])
            self.assertEqual(
                calls,
                [
                    "GET http://trading-api:8200/api/longterm/state",
                    "POST http://trading-api:8200/api/longterm/start",
                    "POST http://trading-api:8200/api/longterm/run-close-cycle",
                    "POST http://trading-api:8200/api/longterm/reviews/capture",
                ],
            )
            self.assertEqual(
                payload["last_longterm_close"]["review_capture"]["response"]["candidate_count"],
                17,
            )

    def test_completed_close_marker_replans_changed_source_using_the_same_bounded_owner(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))
            now = datetime(2026, 7, 20, 18, 20, tzinfo=KST)
            for event in ["longterm_close", "longterm_review_capture"]:
                marker = scheduler._marker(event, now); marker.parent.mkdir(parents=True, exist_ok=True); marker.write_text("completed")
            state_path = scheduler.root / "cache/longterm_engine_state.json"; state_path.parent.mkdir(parents=True, exist_ok=True)
            plan = {"identity_version": 4, "source_session_date": "2026-07-20", "plan_id": "sealed", "runtime_commit": "old-source",
                "runtime_parameter_profile": {"profile_id": "old-profile"}}
            state_path.write_text(json.dumps({"last_rebalance_plan": plan}))
            calls = []
            def http(method, url, **kwargs):
                calls.append(method)
                if method == "GET": return {"data": {"is_active": True}}
                plan.update(identity_version=4, source_session_date="2026-07-20", runtime_commit="new-source", runtime_parameter_profile={"profile_id": "new-profile"})
                state_path.write_text(json.dumps({"last_rebalance_plan": plan}))
                return {"data": {"ran": True, "engine_state": "READY_FOR_NEXT_SESSION"}}
            with mock.patch.object(scheduler, "_current_deployment_runtime_profile", return_value={"lanes": {"longterm": {"profile_id": "new-profile"}}}), mock.patch.object(scheduler_module, "current_source_commit", return_value="new-source"), mock.patch.object(scheduler_module.base, "_http_json", side_effect=http):
                scheduler._longterm_close_tick(now)
                scheduler._longterm_close_tick(now + timedelta(seconds=130))
                self.assertEqual(calls, ["GET", "POST"])
                plan["runtime_commit"] = "old-source"; state_path.write_text(json.dumps({"last_rebalance_plan": plan}))
                scheduler._longterm_close_tick(now + timedelta(seconds=60))
                self.assertEqual(calls, ["GET", "POST"])
                plan["source_session_date"] = "2026-07-17"
                state_path.write_text(json.dumps({"last_rebalance_plan": plan}))
                scheduler._longterm_close_tick(now + timedelta(seconds=260))
                self.assertEqual(calls, ["GET", "POST"] * 2)
                plan.pop("source_session_date")
                state_path.write_text(json.dumps({"last_rebalance_plan": plan}))
                scheduler._longterm_close_tick(now + timedelta(seconds=390))
                self.assertEqual(calls, ["GET", "POST"] * 3)
                plan.pop("source_session_date")
                plan["identity_version"] = 3
                state_path.write_text(json.dumps({"last_rebalance_plan": plan}))
                scheduler._longterm_close_tick(now + timedelta(seconds=520))
                self.assertEqual(calls, ["GET", "POST"] * 3)
            self.assertTrue(scheduler._marker("longterm_close", now).exists())

    def test_morning_catchup_rebuilds_only_a_missed_latest_session_plan(self) -> None:
        # 2026-11-11: the 11/10 close window passed before that session's research
        # existed, so 09:01 had no plan although morning collection had the data.
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))
            state_path = scheduler.root / "cache/longterm_engine_state.json"
            state_path.parent.mkdir(parents=True, exist_ok=True)
            plan = {"identity_version": 4, "plan_id": "old", "source_session_date": "2026-11-09",
                    "runtime_commit": "src", "runtime_parameter_profile": {"profile_id": "lt"}}
            state_path.write_text(json.dumps({"last_rebalance_plan": plan}))
            calls = []

            def http(method, url, **_kwargs):
                calls.append(f"{method} {url.rsplit('/api/', 1)[-1]}")
                if method == "GET":
                    return {"data": {"is_active": True}}
                plan.update(plan_id="new", source_session_date="2026-11-10")
                state_path.write_text(json.dumps({"last_rebalance_plan": plan}))
                return {"data": {"ran": True, "engine_state": "READY_FOR_NEXT_SESSION"}}

            morning = datetime(2026, 11, 11, 7, 40, tzinfo=KST)
            with mock.patch.object(scheduler, "_current_deployment_runtime_profile",
                                   return_value={"lanes": {"longterm": {"profile_id": "lt"}}}), \
                    mock.patch.object(scheduler_module, "current_source_commit", return_value="src"), \
                    mock.patch.object(scheduler_module, "latest_completed_session_date", return_value="20261110"), \
                    mock.patch.object(scheduler_module.base, "_http_json", side_effect=http):
                scheduler._longterm_morning_catchup_tick(datetime(2026, 11, 11, 7, 20, tzinfo=KST))
                scheduler._longterm_morning_catchup_tick(datetime(2026, 11, 11, 9, 1, tzinfo=KST))
                self.assertEqual(calls, [])
                scheduler._longterm_morning_catchup_tick(morning)
                self.assertEqual(calls, ["GET longterm/state", "POST longterm/run-close-cycle"])
                self.assertTrue(scheduler.runtime_status["last_longterm_catchup"]["ok"])
                scheduler._longterm_morning_catchup_tick(morning + timedelta(minutes=30))
                self.assertEqual(len(calls), 2)  # The plan now matches the latest session.

    def test_longterm_close_deferred_cadence_still_captures_daily_evidence(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))
            calls: list[tuple[str, str, dict]] = []
            _postclose_receipt(scheduler, datetime(2026, 7, 21, 18, 5, tzinfo=KST))

            def fake_http(method: str, url: str, **kwargs):
                calls.append((method, url, dict(kwargs.get("payload") or {})))
                if url.endswith("/api/longterm/state"):
                    return {"data": {"is_active": True}}
                if url.endswith("/api/longterm/run-close-cycle"):
                    return {
                        "data": {
                            "ran": False,
                            "engine_state": "RUNNING",
                            "reason": "rebalance_interval_not_reached",
                            "rebalance_cadence": {
                                "rebalance_due": False,
                                "sessions_since_rebalance": 3,
                            },
                        }
                    }
                if url.endswith("/api/longterm/reviews/capture"):
                    return {
                        "data": {
                            "candidate_count": 23,
                            "eligible_candidate_count": 23,
                            "captured_eligible_membership_count": 23,
                            "evidence_ready_candidate_count": 23,
                            "evidence_blocked_candidate_count": 0,
                            "evidence_session_date": "2026-07-21",
                            "capture_policy": "all_dynamic_outcome_eligible_candidates",
                            "deduplicated": False,
                            "snapshot_stale": False,
                            "position_engine_context_blocked_count": 0,
                            "provenance": {
                                "verification_status": "verified",
                                "lookahead_free": True,
                            },
                        }
                    }
                raise AssertionError(url)

            with mock.patch.dict(
                os.environ,
                {
                    "KIWOM_LINUX_AUTOTRADE_ENABLED": "0",
                    "KIWOM_LONGTERM_SCHEDULER_ENABLED": "1",
                },
                clear=False,
            ), mock.patch.object(
                scheduler_module.base, "_http_json", side_effect=fake_http
            ):
                payload = _run_and_finish_evening(scheduler, datetime(2026, 7, 21, 18, 5, tzinfo=KST))

            self.assertTrue(payload["last_longterm_close"]["ok"])
            capture_call = next(
                item for item in calls if item[1].endswith("/reviews/capture")
            )
            self.assertTrue(capture_call[2]["capture_all_eligible"])
            self.assertTrue(capture_call[2]["scheduled_auto_capture"])
            self.assertTrue(capture_call[2]["force_refresh_board"])
            self.assertNotIn("max_candidates", capture_call[2])

    def test_longterm_evidence_capture_is_independent_from_engine_start_failure(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))

            def fake_http(method: str, url: str, **_kwargs):
                if url.endswith("/api/longterm/reviews/capture"):
                    return {
                        "data": {
                            "candidate_count": 9,
                            "eligible_candidate_count": 9,
                            "captured_eligible_membership_count": 9,
                            "evidence_ready_candidate_count": 9,
                            "evidence_blocked_candidate_count": 0,
                            "evidence_session_date": "2026-07-22",
                            "capture_policy": "all_dynamic_outcome_eligible_candidates",
                            "snapshot_stale": False,
                            "position_engine_context_blocked_count": 0,
                            "provenance": {
                                "verification_status": "verified",
                                "lookahead_free": True,
                            },
                        }
                    }
                if url.endswith("/api/longterm/state"):
                    return {"data": {"is_active": False}}
                if url.endswith("/api/longterm/start"):
                    raise RuntimeError("engine readiness failed")
                raise AssertionError(url)

            now = datetime(2026, 7, 22, 18, 5, tzinfo=KST)
            _postclose_receipt(scheduler, now)
            with mock.patch.dict(
                os.environ,
                {
                    "KIWOM_LINUX_AUTOTRADE_ENABLED": "0",
                    "KIWOM_LONGTERM_SCHEDULER_ENABLED": "1",
                },
                clear=False,
            ), mock.patch.object(
                scheduler_module.base, "_http_json", side_effect=fake_http
            ):
                payload = _run_and_finish_evening(scheduler, now)

            self.assertTrue(payload["last_longterm_review_capture"]["ok"])
            self.assertTrue(
                scheduler._marker("longterm_review_capture", now).is_file()
            )
            self.assertFalse(payload["last_longterm_close"]["ok"])
            self.assertFalse(scheduler._marker("longterm_close", now).exists())

    def test_longterm_zero_candidate_capture_never_writes_success_marker(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))
            capture_calls = []
            position = {"code": "005930", "strategy_scope": "longterm", "qty": 1,
                        "opened_at": "2026-07-01T09:00:00+09:00"}
            scheduler_module.base._write_json_atomic(
                scheduler.root / "cache/positions.json", {"positions": {"005930": position}})

            def fake_http(method: str, url: str, **_kwargs):
                if url.endswith("/api/longterm/reviews/capture"):
                    capture_calls.append(_kwargs["payload"])
                    scheduler_module.base._write_json_atomic(
                        scheduler.root / "cache/longterm_research.json",
                        {"generated_at": now.isoformat(), "source_session_date": now.date().isoformat(),
                         "snapshot_stale": False,
                         "point_in_time_provenance": {"source_snapshot_fingerprint": "captured-source"}},
                    )
                    scheduler_module.base._write_json_atomic(
                        scheduler.root / "cache/longterm_universe_snapshot.json", {"generated_at": now.isoformat()})
                    return {
                        "data": {
                            "board_generated_at": now.isoformat(),
                            "candidate_count": 0,
                            "eligible_candidate_count": 0,
                            "captured_eligible_membership_count": 0,
                            "evidence_ready_candidate_count": 0,
                            "evidence_blocked_candidate_count": 0,
                            "evidence_session_date": None,
                            "capture_policy": "all_dynamic_outcome_eligible_candidates",
                            "snapshot_stale": False,
                            "position_engine_context_blocked_count": 0,
                            "provenance": {
                                "verification_status": "verified",
                                "lookahead_free": True,
                                "source_snapshot_fingerprint": "captured-source",
                            },
                        }
                    }
                if url.endswith("/api/longterm/state"):
                    return {"data": {"is_active": False}}
                if url.endswith("/api/longterm/start"):
                    raise RuntimeError("engine unavailable")
                raise AssertionError(url)

            now = datetime(2026, 7, 23, 18, 5, tzinfo=KST)
            _postclose_receipt(scheduler, now)
            with mock.patch.dict(
                os.environ,
                {
                    "KIWOM_LINUX_AUTOTRADE_ENABLED": "0",
                    "KIWOM_LONGTERM_SCHEDULER_ENABLED": "1",
                },
                clear=False,
            ), mock.patch.object(
                scheduler_module.base, "_http_json", side_effect=fake_http
            ):
                payload = _run_and_finish_evening(scheduler, now)
                # A repeated force refresh and normal account sync can rewrite
                # all these clocks without advancing any captured evidence.
                scheduler_module.base._write_json_atomic(
                    scheduler.root / "cache/longterm_universe_snapshot.json",
                    {"generated_at": (now + timedelta(seconds=120)).isoformat()})
                scheduler_module.base._write_json_atomic(
                    scheduler.root / "cache/longterm_research.json",
                    {"generated_at": (now + timedelta(seconds=120)).isoformat(),
                     "source_session_date": now.date().isoformat(), "snapshot_stale": False})
                scheduler_module.base._write_json_atomic(
                    scheduler.root / "cache/positions.json",
                    {"positions": {"005930": {**position, "updated_at": now.isoformat(),
                                              "synced_at": now.isoformat(), "current_price": 75000}}})
                scheduler._longterm_review_capture_tick(now + timedelta(seconds=130))
                scheduler._write_status(scheduler._status_payload(now))
                restarted = _scheduler(Path(temp_dir))
                # A failed close attempt is not new research evidence.
                scheduler_module.base._write_json_atomic(
                    scheduler.root / "cache/longterm_engine_state.json",
                    {"last_cycle_error": "503", "last_close_cycle_guard": {"checked_at": now.isoformat()}},
                )
                restarted._longterm_review_capture_tick(now + timedelta(seconds=260))
                self.assertEqual(len(capture_calls), 1)
                self.assertEqual(restarted.runtime_status["last_longterm_review_capture"],
                                 scheduler.runtime_status["last_longterm_review_capture"])

            self.assertFalse(payload["last_longterm_review_capture"]["ok"])
            self.assertEqual(
                payload["last_longterm_review_capture"]["status"],
                "evidence_blocked",
            )
            self.assertFalse(
                scheduler._marker("longterm_review_capture", now).exists()
            )

    def test_longterm_blocked_capture_recovers_when_ready_inputs_advance(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))
            now = datetime(2026, 7, 23, 18, 5, tzinfo=KST)
            calls = []
            ready = False
            board_path = scheduler.root / "cache/longterm_research.json"

            def fake_http(method, url, **kwargs):
                self.assertEqual((method, url),
                                 ("POST", "http://trading-api:8200/api/longterm/reviews/capture"))
                calls.append(kwargs["payload"])
                generated = (now + timedelta(minutes=len(calls))).isoformat()
                scheduler_module.base._write_json_atomic(board_path, {
                    "generated_at": generated, "source_session_date": now.date().isoformat(),
                    "snapshot_stale": False,
                    "point_in_time_provenance": {"source_snapshot_fingerprint": generated},
                })
                if not ready:
                    # Input publication while capture is running must not be
                    # remembered as already evaluated by this denied receipt.
                    scheduler_module.base._write_json_atomic(
                        scheduler.root / "cache/premarket_data_ready.json", {"status": "ready"})
                    scheduler_module.base._write_json_atomic(
                        scheduler.root / "cache/longterm_universe_snapshot.json", {"scanned_at": generated})
                    scheduler_module.base._write_json_atomic(
                        scheduler.root / "cache/longterm_engine_state.json",
                        {"last_close_cycle_at": generated, "last_cycle_summary": {"board_generated_at": generated}})
                return {"data": {
                    "board_generated_at": generated,
                    "candidate_count": 1, "eligible_candidate_count": 1,
                    "captured_eligible_membership_count": 1,
                    "evidence_ready_candidate_count": int(ready),
                    "evidence_blocked_candidate_count": int(not ready),
                    "position_engine_context_blocked_count": 0,
                    "evidence_session_date": now.date().isoformat(),
                    "capture_policy": "all_dynamic_outcome_eligible_candidates",
                    "snapshot_stale": False,
                    "provenance": {"verification_status": "verified", "lookahead_free": True,
                                   "source_snapshot_fingerprint": generated},
                }}

            with mock.patch.dict(os.environ, {"KIWOM_LONGTERM_SCHEDULER_ENABLED": "1"}), \
                    mock.patch.object(scheduler_module.base, "_http_json", side_effect=fake_http):
                scheduler._longterm_review_capture_tick(now)
                self.assertEqual(scheduler.runtime_status["last_longterm_review_capture"]["status"],
                                 "evidence_blocked")
                self.assertFalse(scheduler._marker("longterm_review_capture", now).exists())
                ready = True
                scheduler._longterm_review_capture_tick(now + timedelta(seconds=130))
                scheduler._longterm_review_capture_tick(now + timedelta(seconds=260))
            self.assertEqual(len(calls), 2)
            self.assertTrue(all(call["force_refresh_board"] for call in calls))
            self.assertTrue(scheduler.runtime_status["last_longterm_review_capture"]["ok"])
            self.assertTrue(scheduler._marker("longterm_review_capture", now).is_file())

    def test_longterm_capture_reuses_current_daily_board_and_retries_transport_failure(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))
            now = datetime(2026, 7, 23, 18, 5, tzinfo=KST)
            board_path = scheduler.root / "cache/longterm_research.json"
            scheduler_module.base._write_json_atomic(board_path, {
                "generated_at": now.isoformat(), "source_session_date": now.date().isoformat(),
                "snapshot_stale": False,
            })
            denied = {"data": {"candidate_count": 0, "board_generated_at": now.isoformat()}}
            with mock.patch.dict(os.environ, {"KIWOM_LONGTERM_SCHEDULER_ENABLED": "1"}), \
                    mock.patch.object(scheduler_module.base, "_http_json",
                                      side_effect=[RuntimeError("503"), denied, denied]) as http:
                scheduler._longterm_review_capture_tick(now)
                self.assertEqual(scheduler.runtime_status["last_longterm_review_capture"]["status"], "failed")
                scheduler._longterm_review_capture_tick(now + timedelta(seconds=130))
                scheduler._longterm_review_capture_tick(now + timedelta(seconds=260))
                self.assertEqual(http.call_count, 2)
                # A corrected board published by the normal daily owner wakes
                # capture without another forced rebuild of that board.
                scheduler_module.base._write_json_atomic(board_path, {
                    "generated_at": (now + timedelta(minutes=5)).isoformat(),
                    "source_session_date": now.date().isoformat(), "snapshot_stale": False,
                    "capture_readiness": {"score_input_ready_count": 1},
                })
                scheduler._longterm_review_capture_tick(now + timedelta(seconds=390))
                self.assertEqual(http.call_count, 3)
                for call in http.call_args_list:
                    self.assertFalse(call.kwargs["payload"]["force_refresh_board"])
            self.assertFalse(scheduler._marker("longterm_review_capture", now).exists())

    def test_1620_never_invokes_preclose_endpoint(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))

            with mock.patch.object(scheduler.delegate, "_run_preclose_event") as preclose:
                scheduler.run_once(datetime(2026, 7, 20, 16, 20, tzinfo=KST))

            preclose.assert_not_called()

    def test_evening_outcome_event_tracks_prior_decisions_without_order_api(self) -> None:
        from scripts import _evening_research_worker as worker
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))
            now = datetime(2026, 7, 20, 20, 30, tzinfo=KST)
            _postclose_receipt(scheduler, now)
            with mock.patch.dict(os.environ, {"KIWOM_LONGTERM_SCHEDULER_ENABLED": "0",
                    "KIWOM_LINUX_AUTOTRADE_ENABLED": "0"}), mock.patch(
                    "domains.execution.preclose_outcome_service.collect_pending_preclose_outcomes",
                    return_value={"ok": True, "completed_count": 1, "pending_count": 0,
                                  "artifacts": ["cache/preclose_rerank/2026-07-19.outcome.json"], "errors": []}) as collect, mock.patch.object(
                    scheduler, "_run_evening_evaluation", side_effect=lambda event, **kw: worker.evaluate(
                        root=scheduler.root, journal_root=scheduler.research_journal_root,
                        event=event, session=kw["session"].strftime("%Y%m%d"))):
                payload = _run_and_finish_evening(scheduler, now)
            collect.assert_called_once()
            self.assertEqual(payload["last_preclose_outcome"]["status"], "complete")

    def test_research_journal_tick_collects_only_read_only_sources_and_writes_marker(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))
            now = datetime(2026, 8, 3, 8, 10, tzinfo=KST)
            as_of = now.isoformat(timespec="seconds")
            positions = [
                {
                    "code": "005930",
                    "qty": 1,
                    "avg_price": 70_000,
                    "stop_loss": 66_000,
                    "target_1": 75_000,
                    "target_2": 80_000,
                    "trailing_stop_pct": 5,
                    "max_holding_sessions": 10,
                    "opened_on": "2026-07-31",
                    "holding_sessions": 1,
                    "highest_price": 72_000,
                }
            ]
            open_orders = [
                {
                    "order_id": "B1",
                    "code": "000660",
                    "side": "BUY",
                    "status": "SUBMITTED",
                    "qty": 1,
                    "limit_price": 190_000,
                    "submitted_at": "2026-07-31T15:00:00+09:00",
                    "stop_loss": 180_000,
                    "target_1": 205_000,
                    "target_2": 220_000,
                    "trailing_stop_pct": 5,
                    "max_holding_sessions": 20,
                }
            ]
            bootstrap_policy = build_premarket_parameter_policy(
                session_date="2026-07-31",
                generated_at="2026-07-31T18:00:00+09:00",
                account_equity_krw=20_000_000,
                market_strength=55,
            )
            state = {
                "generated_at": as_of,
                "mode": "real",
                "candidate_count": 1,
                "snapshot_scanned_at": as_of,
                "last_account_sync_at": as_of,
                "last_cycle_at": as_of,
                "last_cycle_summary": {
                    "market_regime": {
                        "name": "neutral",
                        "market_risk_off_score": 30,
                        "group_breadth_weakness_score": 40,
                        "context_weakening_score": 20,
                    }
                },
                "premarket_parameter_policy": bootstrap_policy,
                "longterm": {
                    "last_close_cycle_at": as_of,
                    "last_rebalance_plan": {
                        "actions": [
                            {"code": "000660", "action": "BUY", "qty": 1}
                        ]
                    },
                },
            }
            research_short_candidates = [
                {
                    "code": "005930",
                    "total_score": 67,
                    "trade_plan": {
                        "entry_min": 69_000,
                        "entry_max": 71_000,
                        "stop_loss": 66_000,
                    },
                }
            ]
            research_short_source = {
                "scanned_at": as_of,
                "built_at": as_of,
                "source_path": "cache/shortterm.json",
                "candidate_payload_fingerprint": scheduler_module.research_fingerprint(
                    research_short_candidates
                ),
            }
            research_short_contract = {
                "schema": "kiwom.strategy-parameter-shortterm-candidates.v1",
                "schema_version": 1,
                "status": "complete",
                "research_only": True,
                "candidate_count": 1,
                "membership_codes": ["005930"],
                "membership_fingerprint": scheduler_module.membership_fingerprint(
                    ["005930"]
                ),
                "candidate_payload_fingerprint": scheduler_module.research_fingerprint(
                    research_short_candidates
                ),
                "source": research_short_source,
                "source_fingerprint": scheduler_module.research_fingerprint(
                    research_short_source
                ),
                "freshness": {
                    "status": "fresh",
                    "scanned_at": as_of,
                    "built_at": as_of,
                    "scan_age_minutes": 0,
                    "maximum_scan_age_minutes": 180,
                },
                "candidates": research_short_candidates,
                "safety": {
                    "state_mutated": False,
                    "broker_read_performed": False,
                    "broker_write_authority": False,
                    "orders_authorized": False,
                    "orders_submitted": 0,
                },
            }
            research_long_candidates = [{"code": "000660", "score": 75}]
            research_long_payload_fingerprint = (
                scheduler_module.research_fingerprint(research_long_candidates)
            )
            research_long_source = {
                "generated_at": as_of,
                "snapshot_scanned_at": as_of,
                "research_updated_at": as_of,
                "source_scan_status": "complete",
                "source_universe_count": 2,
                "source_universe_codes": ["000660", "005930"],
                "source_universe_membership_fingerprint": (
                    scheduler_module.membership_fingerprint(["000660", "005930"])
                ),
                "source_scan_fingerprint": "c" * 64,
                "candidate_payload_fingerprint": research_long_payload_fingerprint,
            }
            research_long_contract = {
                "schema": "kiwom.strategy-parameter-longterm-candidates.v1",
                "schema_version": 1,
                "status": "complete",
                "research_only": True,
                "candidate_count": 1,
                "membership_codes": ["000660"],
                "membership_fingerprint": scheduler_module.membership_fingerprint(
                    ["000660"]
                ),
                "candidate_payload_fingerprint": research_long_payload_fingerprint,
                "source": research_long_source,
                "source_fingerprint": scheduler_module.research_fingerprint(
                    research_long_source
                ),
                "freshness": {
                    "status": "fresh",
                    "generated_at": as_of,
                    "snapshot_scanned_at": as_of,
                    "research_updated_at": as_of,
                },
                "point_in_time": {
                    "status": "verified",
                    "membership_verified": True,
                    "features_verified": True,
                    "price_verified": True,
                    "lookahead_free": True,
                    "source_scan_fingerprint": "c" * 64,
                },
                "candidates": research_long_candidates,
                "safety": {
                    "state_mutated": False,
                    "broker_read_performed": False,
                    "broker_write_authority": False,
                    "orders_authorized": False,
                    "orders_submitted": 0,
                },
            }
            responses = {
                "api/autotrade/state": state,
                "api/account/overview": {
                    "generated_at": as_of,
                    "orderable_cash": 5_000_000,
                    "deposit": 1_000_000,
                    "total_eval_amount": 19_000_000,
                },
                "api/gateway/account-snapshot": {
                    "generated_at": as_of,
                    "snapshot_at": as_of,
                    "stale": False,
                    "sync_errors": [],
                    "holdings_available": True,
                    "open_orders_available": True,
                    "holdings": positions,
                    "open_orders": open_orders,
                    "source": "external_session_gateway",
                },
                "api/autotrade/positions": positions,
                "api/autotrade/orders?limit=200": open_orders,
                "api/research/strategy-parameters/shortterm-candidates": (
                    research_short_contract
                ),
                "api/research/strategy-parameters/longterm-candidates": (
                    research_long_contract
                ),
            }
            calls: list[str] = []
            prior_sessions = [
                f"2026-07-{day:02d}" for day in range(11, 31)
            ]

            def fake_get(path: str, *, timeout_seconds: float = 30.0):
                calls.append(path)
                value = responses[path]
                envelope = {"ok": True, "data": value}
                if isinstance(value, list):
                    envelope["total"] = len(value)
                return value, envelope

            with mock.patch.object(
                scheduler,
                "_research_api_get",
                side_effect=fake_get,
            ), mock.patch.object(
                scheduler_module,
                "load_runtime_tradable_core_codes",
                return_value=["000660", "005930"],
            ), mock.patch.object(
                scheduler_module,
                "_prior_session_dates_from_cache",
                return_value=prior_sessions,
            ):
                scheduler._research_journal_tick(phase="premarket", now=now)
                responses["api/gateway/account-snapshot"]["holdings"] = [
                    {"code": "035420", "qty": 1, "avg_price": 70_000}
                ]
                scheduler._research_journal_tick(phase="close", now=now)

            target = (
                scheduler.research_journal_root
                / "2026-08-03"
                / "premarket.json"
            )
            self.assertTrue(
                target.is_file(),
                scheduler.runtime_status["last_research_journal_premarket"],
            )
            self.assertTrue(
                scheduler._marker("research_journal_premarket", now).is_file()
            )
            payload = json.loads(target.read_text(encoding="utf-8"))
            self.assertEqual(payload["status"], "complete")
            self.assertEqual(payload["provenance"]["capture_mode"], "read_only")
            self.assertFalse(payload["provenance"]["broker_write_authority"])
            self.assertEqual(payload["provenance"]["orders_submitted"], 0)
            self.assertEqual(
                payload["pending_buy_reservations"][0]["reserved_notional_krw"],
                190_000,
            )
            self.assertTrue(all(not call.startswith("POST ") for call in calls))
            self.assertFalse(
                (scheduler.research_journal_root / "2026-08-03" / "close.json").exists()
            )
            self.assertFalse(
                scheduler._marker("research_journal_close", now).exists()
            )
            self.assertIn(
                "collection_incomplete:position_membership_or_count_mismatch",
                scheduler.runtime_status["last_research_journal_close"]["blockers"],
            )

    def test_research_journal_rejection_never_writes_success_marker(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))
            now = datetime(2026, 8, 3, 18, 10, tzinfo=KST)
            with mock.patch.object(
                scheduler,
                "_build_research_journal_capture",
                return_value={
                    "session_date": "2026-08-03",
                    "capture_phase": "close",
                    "captured_at": now.isoformat(timespec="seconds"),
                    "collection_blockers": ["account_equity_missing_or_zero"],
                },
            ):
                scheduler._research_journal_tick(phase="close", now=now)

            self.assertFalse(
                scheduler._marker("research_journal_close", now).exists()
            )
            self.assertFalse(
                (scheduler.research_journal_root / "2026-08-03" / "close.json").exists()
            )
            self.assertFalse(scheduler.runtime_status["last_research_journal_close"]["ok"])

    def test_research_journal_noncomplete_success_never_writes_marker(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))
            now = datetime(2026, 8, 3, 8, 10, tzinfo=KST)
            with mock.patch.object(
                scheduler,
                "_build_research_journal_capture",
                return_value={"capture_phase": "premarket"},
            ), mock.patch.object(
                scheduler_module,
                "produce_research_journal_capture",
                return_value={"ok": True, "status": "written"},
            ):
                scheduler._research_journal_tick(phase="premarket", now=now)

            self.assertFalse(
                scheduler._marker("research_journal_premarket", now).exists()
            )
            self.assertEqual(
                scheduler.runtime_status["last_research_journal_premarket"][
                    "status"
                ],
                "written",
            )

    def test_research_journal_recovers_marker_only_from_valid_canonical_entry(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))
            now = datetime(2026, 8, 3, 8, 10, tzinfo=KST)
            canonical = (
                scheduler.research_journal_root / "2026-08-03" / "premarket.json"
            )
            canonical.parent.mkdir(parents=True, exist_ok=True)
            entry = {"status": "complete", "capture_phase": "premarket"}
            entry["entry_fingerprint"] = scheduler_module.research_fingerprint(entry)
            canonical.write_text(json.dumps(entry), encoding="utf-8")

            with mock.patch.object(
                scheduler,
                "_build_research_journal_capture",
                side_effect=AssertionError("valid canonical must be recovered"),
            ):
                scheduler._research_journal_tick(phase="premarket", now=now)

            marker = scheduler._marker("research_journal_premarket", now)
            self.assertTrue(marker.is_file())
            status = scheduler.runtime_status["last_research_journal_premarket"]
            self.assertTrue(status["recovered_from_canonical"])
            self.assertEqual(status["entry_fingerprint"], entry["entry_fingerprint"])

    def test_research_journal_removes_stale_marker_and_never_recreates_it_without_canonical(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))
            now = datetime(2026, 8, 3, 8, 10, tzinfo=KST)
            marker = scheduler._marker("research_journal_premarket", now)
            marker.parent.mkdir(parents=True, exist_ok=True)
            marker.write_text('{"ok":true,"status":"complete"}', encoding="utf-8")

            with mock.patch.object(
                scheduler,
                "_build_research_journal_capture",
                return_value={"capture_phase": "premarket"},
            ), mock.patch.object(
                scheduler_module,
                "produce_research_journal_capture",
                return_value={"ok": True, "status": "complete"},
            ):
                scheduler._research_journal_tick(phase="premarket", now=now)

            self.assertFalse(marker.exists())
            status = scheduler.runtime_status["last_research_journal_premarket"]
            self.assertFalse(status["ok"])
            self.assertIn(
                "canonical_journal_missing_or_invalid_after_capture",
                status["blockers"],
            )

    def test_bootstrap_overlay_requires_exact_prior_session_and_profile_identity(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))
            policy = build_premarket_parameter_policy(
                session_date="2026-07-31",
                generated_at="2026-07-31T18:00:00+09:00",
                account_equity_krw=20_000_000,
                market_strength=55,
            )
            effective = dict(policy["effective"])
            profile_fingerprint = str(effective["runtime_profile_fingerprint"])

            state, blocker = scheduler._bootstrap_research_overlay_state(
                policy=policy,
                effective=effective,
                session_date="2026-08-03",
                expected_previous_session="2026-07-31",
            )
            self.assertIsNone(blocker)
            assert state is not None
            self.assertTrue(state["bootstrap"])
            self.assertEqual(state["source_session_date"], "2026-07-31")
            self.assertEqual(
                state["source_entry_fingerprint"],
                state["bootstrap_source_fingerprint"],
            )
            declared = state["source_fingerprint"]
            body = deepcopy(state)
            body.pop("source_fingerprint")
            self.assertEqual(declared, scheduler_module.research_fingerprint(body))

            stale_policy = deepcopy(policy)
            stale_policy["session_date"] = "2026-07-30"
            rejected, rejected_blocker = scheduler._bootstrap_research_overlay_state(
                policy=stale_policy,
                effective=effective,
                session_date="2026-08-03",
                expected_previous_session="2026-07-31",
            )
            self.assertIsNone(rejected)
            self.assertEqual(
                rejected_blocker,
                "bootstrap_runtime_overlay_not_prior_completed_session",
            )

            mismatch = deepcopy(policy)
            mismatch["effective"]["runtime_profile_fingerprint"] = "b" * 64
            rejected, rejected_blocker = scheduler._bootstrap_research_overlay_state(
                policy=mismatch,
                effective=effective,
                session_date="2026-08-03",
                expected_previous_session="2026-07-31",
            )
            self.assertIsNone(rejected)
            self.assertEqual(
                rejected_blocker,
                "bootstrap_runtime_profile_fingerprint_mismatch",
            )

            current_session_policy = build_premarket_parameter_policy(
                session_date="2026-08-03",
                generated_at="2026-08-03T08:00:00+09:00",
                account_equity_krw=20_000_000,
                market_strength=55,
            )
            rejected, rejected_blocker = scheduler._bootstrap_research_overlay_state(
                policy=current_session_policy,
                effective=dict(current_session_policy["effective"]),
                session_date="2026-08-03",
                expected_previous_session="2026-07-31",
            )
            self.assertIsNone(rejected)
            self.assertEqual(
                rejected_blocker,
                "bootstrap_runtime_overlay_not_prior_completed_session",
            )

            future_policy = build_premarket_parameter_policy(
                session_date="2026-08-04",
                generated_at="2026-08-04T08:00:00+09:00",
                account_equity_krw=20_000_000,
                market_strength=55,
            )
            rejected, rejected_blocker = scheduler._bootstrap_research_overlay_state(
                policy=future_policy,
                effective=dict(future_policy["effective"]),
                session_date="2026-08-03",
                expected_previous_session="2026-07-31",
            )
            self.assertIsNone(rejected)
            self.assertEqual(
                rejected_blocker,
                "bootstrap_runtime_overlay_not_prior_completed_session",
            )

    def test_research_candidates_are_hypothetical_intents_not_broker_orders(self) -> None:
        full_plan = {
            "execution_status": "NOW",
            "trade_side": "LONG",
            "quantity": 1,
            "entry_max": 71_000,
            "stop_loss": 66_000,
            "target_1": 75_000,
            "target_2": 80_000,
            "trailing_stop_pct": 5,
            "max_holding_sessions": 10,
        }
        short_templates = scheduler_module._candidate_templates(
            [
                {"code": "005930", "trade_plan": full_plan},
                {
                    "code": "000001",
                    "trade_plan": {**full_plan, "execution_status": "WAIT"},
                },
                {
                    "code": "000002",
                    "trade_plan": {
                        key: value
                        for key, value in full_plan.items()
                        if key != "execution_status"
                    },
                },
            ],
            lane="shortterm",
        )
        long_templates = scheduler_module._candidate_templates(
            [{"code": "000660", "score": 75}],
            lane="longterm",
            longterm_actions={
                "000660": {"action": "BUY", "qty": 1}
            },
        )
        templates = {
            "shortterm": short_templates,
            "longterm": long_templates,
        }

        orders, blockers = scheduler_module.LinuxTradingScheduler._ledger_buy_orders(
            templates,
            session_date="2026-08-03",
        )

        self.assertEqual(orders, [])
        self.assertEqual(blockers, [])
        self.assertEqual(
            short_templates[0]["order_template"]["action"],
            "RESEARCH_BUY_INTENT",
        )
        self.assertTrue(short_templates[0]["order_template"]["replay_eligible"])
        self.assertTrue(short_templates[0]["order_template"]["hypothetical"])
        self.assertFalse(short_templates[0]["order_template"]["broker_order"])
        self.assertEqual(short_templates[1]["order_template"]["action"], "NO_ORDER")
        self.assertEqual(short_templates[2]["order_template"]["action"], "NO_ORDER")
        self.assertEqual(
            long_templates[0]["order_template"]["action"],
            "RESEARCH_BUY_INTENT",
        )

    def test_shortterm_research_candidate_contract_fails_closed_on_zero_stale_or_mismatch(self) -> None:
        candidates = [
            {"code": f"{index:06d}", "total_score": 67}
            for index in range(1, 138)
        ]
        membership_codes = sorted(row["code"] for row in candidates)
        source = {
            "scanned_at": "2026-08-03T08:00:00+09:00",
            "built_at": "2026-08-03T08:00:00+09:00",
            "candidate_payload_fingerprint": scheduler_module.research_fingerprint(
                candidates
            ),
        }
        valid = {
            "schema": "kiwom.strategy-parameter-shortterm-candidates.v1",
            "schema_version": 1,
            "status": "complete",
            "research_only": True,
            "candidate_count": len(candidates),
            "membership_codes": membership_codes,
            "membership_fingerprint": scheduler_module.membership_fingerprint(
                membership_codes
            ),
            "candidate_payload_fingerprint": scheduler_module.research_fingerprint(
                candidates
            ),
            "source": source,
            "source_fingerprint": scheduler_module.research_fingerprint(source),
            "freshness": {
                "status": "fresh",
                "scanned_at": source["scanned_at"],
                "built_at": source["built_at"],
                "scan_age_minutes": 0,
                "maximum_scan_age_minutes": 180,
            },
            "candidates": candidates,
            "safety": {
                "state_mutated": False,
                "broker_read_performed": False,
                "broker_write_authority": False,
                "orders_authorized": False,
                "orders_submitted": 0,
            },
        }

        rows, blockers = scheduler_module._validated_shortterm_research_candidates(
            valid
        )
        self.assertEqual(len(rows), 137)
        self.assertEqual(rows, candidates)
        self.assertEqual(blockers, [])

        zero = deepcopy(valid)
        zero["candidate_count"] = 0
        zero["candidates"] = []
        zero["membership_codes"] = []
        zero["membership_fingerprint"] = scheduler_module.membership_fingerprint([])
        zero["candidate_payload_fingerprint"] = scheduler_module.research_fingerprint([])
        _, zero_blockers = scheduler_module._validated_shortterm_research_candidates(
            zero
        )
        self.assertIn(
            "shortterm_research_candidate_zero_without_complete_scan",
            zero_blockers,
        )

        complete_zero = deepcopy(zero)
        complete_zero["source"].update(
            {
                "candidate_payload_fingerprint": complete_zero[
                    "candidate_payload_fingerprint"
                ],
                "source_scan_complete": True,
                "source_universe_count": len(candidates),
                "source_universe_membership_fingerprint": "a" * 64,
                "source_scan_fingerprint": "b" * 64,
            }
        )
        complete_zero["source_fingerprint"] = scheduler_module.research_fingerprint(
            complete_zero["source"]
        )
        zero_rows, complete_zero_blockers = (
            scheduler_module._validated_shortterm_research_candidates(
                complete_zero
            )
        )
        self.assertEqual(zero_rows, [])
        self.assertEqual(complete_zero_blockers, [])

        stale = deepcopy(valid)
        stale["freshness"]["status"] = "stale"
        _, stale_blockers = scheduler_module._validated_shortterm_research_candidates(
            stale
        )
        self.assertIn(
            "shortterm_research_candidate_freshness_invalid",
            stale_blockers,
        )

        mismatch = deepcopy(valid)
        mismatch["membership_fingerprint"] = "f" * 64
        _, mismatch_blockers = (
            scheduler_module._validated_shortterm_research_candidates(mismatch)
        )
        self.assertIn(
            "shortterm_research_candidate_membership_fingerprint_mismatch",
            mismatch_blockers,
        )

    def test_longterm_research_candidate_contract_accepts_proven_complete_zero_only(self) -> None:
        generated_at = "2026-08-03T08:00:00+09:00"
        candidates = [{"code": "000660", "score": 75, "rank_eligible": True}]
        payload_fingerprint = scheduler_module.research_fingerprint(candidates)
        source = {
            "generated_at": generated_at,
            "snapshot_scanned_at": generated_at,
            "research_updated_at": generated_at,
            "source_scan_status": "complete",
            "source_universe_count": 2,
            "source_universe_codes": ["000660", "005930"],
            "source_universe_membership_fingerprint": (
                scheduler_module.membership_fingerprint(["000660", "005930"])
            ),
            "source_scan_fingerprint": "a" * 64,
            "candidate_payload_fingerprint": payload_fingerprint,
        }
        valid = {
            "schema": "kiwom.strategy-parameter-longterm-candidates.v1",
            "schema_version": 1,
            "status": "complete",
            "research_only": True,
            "candidate_count": 1,
            "membership_codes": ["000660"],
            "membership_fingerprint": scheduler_module.membership_fingerprint(
                ["000660"]
            ),
            "candidate_payload_fingerprint": payload_fingerprint,
            "source": source,
            "source_fingerprint": scheduler_module.research_fingerprint(source),
            "freshness": {
                "status": "fresh",
                "generated_at": generated_at,
                "snapshot_scanned_at": generated_at,
                "research_updated_at": generated_at,
            },
            "point_in_time": {
                "status": "verified",
                "membership_verified": True,
                "features_verified": True,
                "price_verified": True,
                "lookahead_free": True,
                "source_scan_fingerprint": "a" * 64,
            },
            "candidates": candidates,
            "safety": {
                "state_mutated": False,
                "broker_read_performed": False,
                "broker_write_authority": False,
                "orders_authorized": False,
                "orders_submitted": 0,
            },
        }

        rows, blockers = scheduler_module._validated_longterm_research_candidates(
            valid
        )
        self.assertEqual(rows, candidates)
        self.assertEqual(blockers, [])

        complete_zero = deepcopy(valid)
        complete_zero["candidate_count"] = 0
        complete_zero["candidates"] = []
        complete_zero["membership_codes"] = []
        complete_zero["membership_fingerprint"] = (
            scheduler_module.membership_fingerprint([])
        )
        complete_zero["candidate_payload_fingerprint"] = (
            scheduler_module.research_fingerprint([])
        )
        complete_zero["source"]["candidate_payload_fingerprint"] = complete_zero[
            "candidate_payload_fingerprint"
        ]
        complete_zero["source_fingerprint"] = scheduler_module.research_fingerprint(
            complete_zero["source"]
        )
        complete_zero["point_in_time"].update(
            {
                "status": "membership_verified_empty_candidate_set",
                "features_verified": False,
                "price_verified": False,
                "lookahead_free": False,
            }
        )
        zero_rows, zero_blockers = (
            scheduler_module._validated_longterm_research_candidates(complete_zero)
        )
        self.assertEqual(zero_rows, [])
        self.assertEqual(zero_blockers, [])

        incomplete_zero = deepcopy(complete_zero)
        incomplete_zero["source"]["source_universe_codes"] = []
        incomplete_zero["source"]["source_universe_count"] = 0
        incomplete_zero["source"]["source_universe_membership_fingerprint"] = (
            scheduler_module.membership_fingerprint([])
        )
        incomplete_zero["source_fingerprint"] = scheduler_module.research_fingerprint(
            incomplete_zero["source"]
        )
        _, incomplete_blockers = (
            scheduler_module._validated_longterm_research_candidates(incomplete_zero)
        )
        self.assertIn(
            "longterm_research_candidate_full_board_proof_invalid",
            incomplete_blockers,
        )

        stale = deepcopy(valid)
        stale["freshness"]["status"] = "stale"
        _, stale_blockers = scheduler_module._validated_longterm_research_candidates(
            stale
        )
        self.assertIn(
            "longterm_research_candidate_freshness_invalid",
            stale_blockers,
        )

    def test_previous_close_produces_fingerprinted_universe_transition(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))
            prior_dir = scheduler.research_journal_root / "2026-07-31"
            prior_dir.mkdir(parents=True, exist_ok=True)
            window = {
                "status": "complete",
                "session_date": "2026-07-31",
                "end_universe_membership_fingerprint": "a" * 64,
            }
            window["window_fingerprint"] = scheduler_module.research_fingerprint(
                window
            )
            entry = {
                "status": "complete",
                "account_replay_window": window,
            }
            entry["entry_fingerprint"] = scheduler_module.research_fingerprint(
                entry
            )
            (prior_dir / "close.json").write_text(
                json.dumps(entry),
                encoding="utf-8",
            )

            transition = scheduler._previous_research_universe_transition(
                session_date="2026-08-03",
                target_membership_fingerprint="b" * 64,
                observed_at="2026-08-03T08:10:00+09:00",
                expected_previous_session="2026-07-31",
            )

            self.assertIsNotNone(transition)
            assert transition is not None
            self.assertEqual(transition["source_session_date"], "2026-07-31")
            self.assertEqual(
                transition["source_membership_fingerprint"],
                "a" * 64,
            )
            declared = transition["transition_fingerprint"]
            body = deepcopy(transition)
            body.pop("transition_fingerprint")
            self.assertEqual(
                declared,
                scheduler_module.research_fingerprint(body),
            )

    def test_previous_session_resolution_handles_weekend_and_configured_holiday(self) -> None:
        monday_premarket = datetime(2026, 8, 3, 8, 10, tzinfo=KST)
        self.assertEqual(
            scheduler_module.latest_completed_session_date(
                monday_premarket,
                closed_dates=frozenset(),
            ),
            "20260731",
        )
        tuesday_after_monday_holiday = datetime(2026, 8, 4, 8, 10, tzinfo=KST)
        self.assertEqual(
            scheduler_module.latest_completed_session_date(
                tuesday_after_monday_holiday,
                closed_dates={"20260803"},
            ),
            "20260731",
        )

    def test_previous_overlay_never_falls_back_past_missing_expected_session(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))
            friday = scheduler.research_journal_root / "2026-07-31" / "close.json"
            friday.parent.mkdir(parents=True, exist_ok=True)
            entry = {
                "status": "complete",
                "overlay_state": {"smoothed_market_strength": 50},
            }
            entry["entry_fingerprint"] = scheduler_module.research_fingerprint(entry)
            friday.write_text(json.dumps(entry), encoding="utf-8")

            state, blocker = scheduler._previous_research_overlay_state(
                session_date="2026-08-04",
                expected_previous_session="2026-08-03",
            )
            self.assertIsNone(state)
            self.assertEqual(blocker, "expected_previous_close_journal_missing")

            transition = scheduler._previous_research_universe_transition(
                session_date="2026-08-04",
                target_membership_fingerprint="b" * 64,
                observed_at="2026-08-04T08:10:00+09:00",
                expected_previous_session="2026-08-03",
            )
            self.assertIsNone(transition)

    def test_weekly_catchup_launches_bounded_read_only_workers(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))
            now = datetime(2026, 8, 3, 5, 40, tzinfo=KST)
            scheduler.now = lambda: datetime(2026, 8, 3, 6, 0, tzinfo=KST)
            coordinator = mock.MagicMock()
            coordinator.policy = scheduler_module.WeeklySearchCatchupPolicy()
            coordinator.claim.return_value = {
                "launch": True,
                "status": "running",
                "state": {"deadline_at": "2026-08-03T07:10:00+09:00"},
            }
            coordinator.finish.return_value = {
                "launch": False,
                "status": "complete",
                "fallback_available": True,
                "authority": {
                    "orders_authorized": False,
                    "broker_write_authority": False,
                    "engine_start_authorized": False,
                    "buy_pause_release_authorized": False,
                },
            }
            scheduler.weekly_catchup = coordinator
            with mock.patch.object(
                scheduler_module,
                "build_and_write_trading_parameter_harness_input",
            ) as parent_builder, mock.patch.object(
                scheduler,
                "_current_scheduler_inputs",
                return_value={"evidence_fingerprint": "e" * 64},
            ), mock.patch.object(
                scheduler,
                "_run_weekly_parameter_input_subprocess",
                return_value={"ok": True, "status": "built"},
            ) as input_worker, mock.patch.object(
                scheduler,
                "_run_weekly_parameter_cache_subprocess",
                return_value={"ok": True, "status": "computed"},
            ) as search_worker:
                scheduler._weekly_parameter_catchup_tick(now)

            parent_builder.assert_not_called()
            input_worker.assert_called_once()
            search_worker.assert_called_once_with(timeout_seconds=4200.0)
            coordinator.finish.assert_called_once()
            finish_kwargs = coordinator.finish.call_args.kwargs
            self.assertTrue(finish_kwargs["search_succeeded"])
            self.assertFalse(
                scheduler.runtime_status["last_weekly_parameter_catchup"][
                    "orders_authorized"
                ]
            )

    def test_weekly_catchup_keeps_fallback_when_search_worker_times_out(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))
            now = datetime(2026, 8, 3, 5, 40, tzinfo=KST)
            scheduler.now = lambda: datetime(2026, 8, 3, 7, 0, tzinfo=KST)
            coordinator = mock.MagicMock()
            coordinator.policy = scheduler_module.WeeklySearchCatchupPolicy()
            coordinator.claim.return_value = {
                "launch": True,
                "status": "running",
                "state": {"deadline_at": "2026-08-03T05:41:00+09:00"},
            }
            coordinator.finish.return_value = {
                "launch": False,
                "status": "failed",
                "fallback_available": True,
            }
            scheduler.weekly_catchup = coordinator
            with mock.patch.object(
                scheduler_module,
                "build_and_write_trading_parameter_harness_input",
            ) as parent_builder, mock.patch.object(
                scheduler,
                "_current_scheduler_inputs",
                return_value={"evidence_fingerprint": "e" * 64},
            ), mock.patch.object(
                scheduler,
                "_run_weekly_parameter_input_subprocess",
                return_value={"ok": True, "status": "built"},
            ), mock.patch.object(
                scheduler,
                "_run_weekly_parameter_cache_subprocess",
                return_value={
                    "ok": False,
                    "status": "failed",
                    "timed_out": True,
                    "reason": "harness subprocess timed out",
                },
            ):
                scheduler._weekly_parameter_catchup_tick(now)

            parent_builder.assert_not_called()
            finish_kwargs = coordinator.finish.call_args.kwargs
            self.assertFalse(finish_kwargs["search_succeeded"])
            self.assertEqual(
                finish_kwargs["failure_reason"],
                "harness subprocess timed out",
            )
            self.assertTrue(
                scheduler.runtime_status["last_weekly_parameter_catchup"][
                    "fallback_available"
                ]
            )

    def test_weekly_catchup_identity_ignores_generated_at_only(self) -> None:
        first = {
            "generated_at": "2026-08-03T05:39:00+09:00",
            "observations": [{"code": "005930", "score": 70}],
            "source": {"fingerprint": "a" * 64},
        }
        second = deepcopy(first)
        second["generated_at"] = "2026-08-03T05:40:00+09:00"
        self.assertEqual(
            scheduler_module.LinuxTradingScheduler._harness_input_semantic_fingerprint(
                first
            ),
            scheduler_module.LinuxTradingScheduler._harness_input_semantic_fingerprint(
                second
            ),
        )
        second["source"]["fingerprint"] = "b" * 64
        self.assertNotEqual(
            scheduler_module.LinuxTradingScheduler._harness_input_semantic_fingerprint(
                first
            ),
            scheduler_module.LinuxTradingScheduler._harness_input_semantic_fingerprint(
                second
            ),
        )

    def test_weekly_catchup_builds_input_in_child_before_no_launch_decision(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))
            now = datetime(2026, 8, 3, 5, 40, tzinfo=KST)
            coordinator = mock.MagicMock()
            coordinator.policy = scheduler_module.WeeklySearchCatchupPolicy()
            coordinator.claim.return_value = {
                "launch": False,
                "status": "complete",
                "fallback_available": True,
                "authority": {"orders_authorized": False},
            }
            scheduler.weekly_catchup = coordinator

            with mock.patch.object(
                scheduler_module,
                "build_and_write_trading_parameter_harness_input",
            ) as parent_builder, mock.patch.object(
                scheduler,
                "_run_weekly_parameter_input_subprocess",
                return_value={"ok": True, "status": "built"},
            ) as input_worker, mock.patch.object(
                scheduler,
                "_run_weekly_parameter_cache_subprocess",
            ) as search_worker:
                scheduler._weekly_parameter_catchup_tick(now)

            parent_builder.assert_not_called()
            input_worker.assert_called_once()
            search_worker.assert_not_called()
            coordinator.claim.assert_called_once()

    def test_weekly_catchup_claim_uses_identity_written_by_input_worker(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))
            now = datetime(2026, 8, 3, 5, 40, tzinfo=KST)
            coordinator = mock.MagicMock()
            coordinator.policy = scheduler_module.WeeklySearchCatchupPolicy()
            coordinator.claim.return_value = {
                "launch": False,
                "status": "running",
                "fallback_available": True,
            }
            scheduler.weekly_catchup = coordinator

            with mock.patch.object(
                scheduler_module,
                "build_and_write_trading_parameter_harness_input",
            ) as parent_builder, mock.patch.object(
                scheduler,
                "_run_weekly_parameter_input_subprocess",
                return_value={"ok": True, "status": "built"},
            ), mock.patch.object(
                scheduler,
                "_current_scheduler_inputs",
                return_value={"evidence_fingerprint": "f" * 64},
            ):
                scheduler._weekly_parameter_catchup_tick(now)

            parent_builder.assert_not_called()
            self.assertEqual(
                coordinator.claim.call_args.kwargs[
                    "expected_evidence_fingerprint"
                ],
                "f" * 64,
            )

    def test_weekly_catchup_never_rebuilds_on_tuesday_through_friday(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))
            coordinator = mock.MagicMock()
            coordinator.policy = scheduler_module.WeeklySearchCatchupPolicy()
            scheduler.weekly_catchup = coordinator

            with mock.patch.object(
                scheduler_module,
                "build_and_write_trading_parameter_harness_input",
            ) as builder, mock.patch.object(
                scheduler_module.subprocess,
                "Popen",
            ) as popen:
                for day in range(4, 8):
                    scheduler._weekly_parameter_catchup_tick(
                        datetime(2026, 8, day, 5, 40, tzinfo=KST)
                    )

            builder.assert_not_called()
            coordinator.claim.assert_not_called()
            popen.assert_not_called()

    def test_weekly_catchup_uses_tuesday_when_monday_is_market_holiday(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = _scheduler(Path(temp_dir))
            coordinator = mock.MagicMock()
            coordinator.policy = scheduler_module.WeeklySearchCatchupPolicy()
            coordinator.claim.return_value = {
                "launch": False,
                "status": "complete",
                "fallback_available": True,
            }
            scheduler.weekly_catchup = coordinator

            with mock.patch.dict(
                os.environ,
                {"KIWOM_KRX_MARKET_CLOSED_DATES": "20260803"},
            ), mock.patch.object(
                scheduler_module,
                "build_and_write_trading_parameter_harness_input",
            ) as parent_builder, mock.patch.object(
                scheduler,
                "_run_weekly_parameter_input_subprocess",
                return_value={"ok": True, "status": "built"},
            ) as input_worker, mock.patch.object(
                scheduler,
                "_current_scheduler_inputs",
                return_value={"evidence_fingerprint": "e" * 64},
            ):
                scheduler._weekly_parameter_catchup_tick(
                    datetime(2026, 8, 4, 5, 40, tzinfo=KST)
                )

            parent_builder.assert_not_called()
            input_worker.assert_called_once()
            coordinator.claim.assert_called_once()


if __name__ == "__main__":
    unittest.main()
