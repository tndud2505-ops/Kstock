from __future__ import annotations

import hashlib
import json
import os
import subprocess
import tempfile
import unittest
from argparse import Namespace
from datetime import datetime, timezone, timedelta
from pathlib import Path
from unittest import mock

from domains.anomaly.premarket_readiness import (
    validate_anomaly_premarket_data,
    write_anomaly_premarket_receipt,
)
from domains.anomaly.rest_snapshot_application import (
    CALCULATION_VERSION,
    RISK_POLICY_VERSION,
    SOURCE_API_IDS,
)
from scripts import run_linux_autotrade_scheduler as scheduler_module
from scripts.market_data_lifecycle import latest_completed_session_date


KST = timezone(timedelta(hours=9))


def test_unverified_upload_hold_ends_only_after_a_later_uploaded_publication(tmp_path):
    # 11/09 and 11/23: an OOM-killed upload held every later post-close until manual recovery.
    scheduler = scheduler_module.LinuxAutotradeScheduler(_args(tmp_path))
    failed_at = datetime(2026, 11, 23, 20, 36, tzinfo=KST)
    failed = {"ok": False, "status": "failed", "failed_stage": "public_deploy_verification",
              "finished_at": failed_at.isoformat()}
    morning = scheduler._event_status_path("morning")
    morning.parent.mkdir(parents=True, exist_ok=True)
    published = {"ok": True, "status": "ok", "stages": {"public_deploy": {"exit_code": 0}}}
    assert not scheduler._unverified_upload_superseded("post_close", failed)
    morning.write_text(json.dumps({**published, "finished_at": (failed_at - timedelta(hours=1)).isoformat()}))
    assert not scheduler._unverified_upload_superseded("post_close", failed)
    morning.write_text(json.dumps({**published, "finished_at": (failed_at + timedelta(hours=11)).isoformat()}))
    assert scheduler._unverified_upload_superseded("post_close", failed)


def test_guarded_recovery_rebuilds_local_file_limit_rejection_but_not_uncertain_upload(tmp_path, monkeypatch):
    from scripts import recover_linux_publication as recovery
    from scripts.run_linux_morning_pipeline import _is_preupload_file_limit_rejection

    temporary = tmp_path / "tmp"
    temporary.mkdir()
    path = temporary / "linux_pipeline_post_close.last.json"
    output = (
        "wrangler 4.111.0\n\x1b[31m[ERROR]\x1b[0m Error: Pages only supports up to "
        "20,000 files in a deployment for your current plan. Ensure you have specified "
        "your build output directory correctly."
    )
    prior = {
        "event": "post_close", "started_at": datetime.now(KST).isoformat(),
        "status": "failed", "ok": False, "failed_stage": "public_deploy_verification",
        "stages": {name: {"exit_code": 0} for name in
                   ("rest_daily_core", "rest_anomaly_core", "rest_scan_core", "longterm_research")},
    }
    prior["stages"]["public_deploy"] = {"exit_code": 1, "stdout_tail": output}
    path.write_text(json.dumps(prior), encoding="utf-8")
    assert _is_preupload_file_limit_rejection(prior)
    assert scheduler_module._can_resume_publication(prior, "post_close")
    calls = []
    monkeypatch.setattr(recovery, "_production_preflight_error", lambda *args: None)
    monkeypatch.setattr(recovery, "_run_pipeline", lambda **kwargs: (calls.append(kwargs) is None, {}))
    with unittest.TestCase().assertRaisesRegex(RuntimeError, "fences"):
        recovery.recover(tmp_path)
    for name in ("linux_autotrade.paused", "live_new_buys.paused"):
        (temporary / name).touch()
    assert recovery.recover(tmp_path)
    assert len(calls) == 1
    assert calls[0]["event"] == "post_close" and calls[0]["status_path"] == path
    assert not calls[0].get("force_fresh_collection", False)

    variants = [
        {"public_deployment_receipt": {"status": "verified"}},
        {"started_at": (datetime.now(KST) - timedelta(hours=13)).isoformat()},
        {"stages": {**prior["stages"], "rest_daily_core": {"exit_code": 1}}},
        {"stages": {**prior["stages"], "public_deploy": {"exit_code": 1, "stdout_tail": "connection reset"}}},
        {"stages": {**prior["stages"], "public_deploy": {"exit_code": 0, "stdout_tail": output}}},
        {"stages": {**prior["stages"], "public_deploy": {
            "exit_code": 1, "stdout_tail": output + "\nhttps://accepted.example.pages.dev"}}},
    ]
    for override in variants:
        rejected = {**prior, **override}
        assert not scheduler_module._can_resume_publication(rejected, "post_close")
        path.write_text(json.dumps(rejected), encoding="utf-8")
        assert recovery.recover(tmp_path)
    assert len(calls) == 1  # An uncertain upload never dispatches a second publication.


def test_guarded_deploy_publication_recovery_uses_only_bounded_completed_collection(tmp_path, monkeypatch):
    from scripts import recover_linux_publication as recovery
    temporary = tmp_path / "tmp"
    temporary.mkdir()
    status_path = temporary / "linux_pipeline_morning.last.json"
    prior = {
        "event": "morning", "started_at": datetime.now(KST).isoformat(),
        "status": "failed", "ok": False, "failed_stage": "public_release_receipt_write",
        "stages": {name: {"exit_code": 0} for name in
                   ("rest_daily_core", "rest_anomaly_core", "rest_scan_core", "longterm_research")},
    }
    status_path.write_text(json.dumps(prior), encoding="utf-8")
    calls = []
    monkeypatch.setattr(recovery, "_production_preflight_error", lambda *args: None)
    monkeypatch.setattr(recovery, "_run_pipeline", lambda **kwargs: (calls.append(kwargs) is None, {"status": "ok"}))
    with unittest.TestCase().assertRaisesRegex(RuntimeError, "fences"):
        recovery.recover(tmp_path)
    for name in ("linux_autotrade.paused", "live_new_buys.paused"):
        (temporary / name).touch()
    assert recovery.recover(tmp_path)
    assert calls[0]["event"] == "morning" and calls[0]["status_path"] == status_path
    assert calls[0]["deployment_mode"] == "production" and calls[0]["skip_deploy"] is False
    for override in ({"status": "running"}, {"ok": True},
                     {"started_at": (datetime.now(KST)-timedelta(hours=13)).isoformat()},
                     {"failed_stage": "rest_daily_core"}, {"stages": {}}):
        status_path.write_text(json.dumps({**prior, **override}), encoding="utf-8")
        assert recovery.recover(tmp_path)
    assert len(calls) == 1
    # An explicit operator full-deploy request may collect afresh. It does not
    # silently reuse the failed collection or forge scheduler health/markers.
    scheduler_status = temporary / "linux_orchestrator.last.json"
    scheduler_status.write_text(json.dumps({"last_pipeline": {"event": "morning", "ok": False}}), encoding="utf-8")
    commit = "a" * 40
    token = f"kstock-deploy-pause-v1:{commit}:20261011T000000Z"
    sealed_source = tmp_path / "sealed-source"
    sealed_source.write_text(commit, encoding="utf-8")
    monkeypatch.setattr(recovery, "SEALED_SOURCE_PATH", sealed_source)
    fresh_args = {"fresh_collection": True, "handoff_token": token, "source_commit": commit}
    with unittest.TestCase().assertRaisesRegex(RuntimeError, "owned full handoff fences"):
        recovery.recover(tmp_path, **fresh_args)
    for name in ("linux_autotrade.paused", "linux_autotrade.paused.deploy-owned"):
        (temporary / name).write_bytes((token + "\n").encode())
    assert recovery.recover(tmp_path, **fresh_args)
    assert len(calls) == 2
    assert calls[-1]["force_fresh_collection"] is True
    assert calls[-1]["event"] == "morning" and calls[-1]["status_path"] == status_path
    scheduler_status.write_text(json.dumps({"last_pipeline": {"event": "foreign"}}), encoding="utf-8")
    with unittest.TestCase().assertRaisesRegex(RuntimeError, "canonical scheduler event"):
        recovery.recover(tmp_path, **fresh_args)
    assert len(calls) == 2
    with unittest.TestCase().assertRaisesRegex(RuntimeError, "handoff identity"):
        recovery.recover(tmp_path, **{**fresh_args, "handoff_token": token.replace("deploy-pause", "stage-only-pause")})
    sealed_source.write_text("b" * 40, encoding="utf-8")
    with unittest.TestCase().assertRaisesRegex(RuntimeError, "sealed source"):
        recovery.recover(tmp_path, **fresh_args)
    assert len(calls) == 2
    sealed_source.write_text(commit, encoding="utf-8")
    scheduler_token = token.replace("T000000Z", "T000010Z")
    for name in ("linux_autotrade.paused", "linux_autotrade.paused.deploy-owned"):
        (temporary / name).write_bytes((scheduler_token + "\n").encode())
    recovery._validate_fresh_handoff(tmp_path, token, commit)
    (temporary / "linux_autotrade.paused.deploy-owned").write_bytes((token + "\n").encode())
    with unittest.TestCase().assertRaisesRegex(RuntimeError, "owned full handoff fences"):
        recovery._validate_fresh_handoff(tmp_path, token, commit)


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
        partitioned_research_enabled=False,
        partitioned_research_root=root.parent / "research",
        partitioned_research_at="12:30",
        partitioned_research_window_end="20:30",
        partitioned_research_timeout_seconds=28800.0,
        partitioned_research_min_available_mib=768.0,
        partitioned_research_max_rss_mib=700.0,
        partitioned_research_target_count=2000,
        partitioned_research_partition_limit=625,
        partitioned_research_window_sessions=63,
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


def _valid_v3_anomaly_artifacts(active_codes: list[str], now: datetime) -> tuple[dict, dict]:
    fingerprint = hashlib.sha256("\n".join(sorted(active_codes)).encode("ascii")).hexdigest()
    snapshot_id = f"test-anomaly-v3-{fingerprint[:12]}"
    policy_version = RISK_POLICY_VERSION

    def risk_row(code: str) -> dict:
        return {
            "code": code,
            "name": f"Test {code}",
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

    completed_session = datetime.strptime(
        latest_completed_session_date(now), "%Y%m%d"
    ).date().isoformat()
    snapshot = {
        "as_of_date": completed_session,
        "collected_at": now.isoformat(),
        "source_note": "test fixture",
        "source": "kiwoom_rest",
        "source_api_ids": list(SOURCE_API_IDS),
        "freshness_status": "fresh",
        "universe_count": len(active_codes),
        "collected_count": len(active_codes),
        "excluded_count": 0,
        "calculation_version": CALCULATION_VERSION,
        "snapshot_id": snapshot_id,
        "universe_fingerprint": fingerprint,
    }
    first_code = active_codes[0]
    public = {
        "snapshot": snapshot,
        "loan_pressure": [
            {
                "code": first_code,
                "name": f"Test {first_code}",
                "loan_balance": 1000,
                "loan_change_5d_pct": 5.0,
                "status": "observed",
                "summary_line": "Verified test lending observation",
                "risk_policy_version": policy_version,
                "anomaly_risk_score": 25.0,
                "anomaly_risk_coverage_ratio": 1.0,
                "anomaly_risk_confidence": "observed",
                "net_short_component_status": "not_collected",
            }
        ],
        "short_pressure": [
            {
                "code": first_code,
                "name": f"Test {first_code}",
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
                "anomaly_risk_score": 25.0,
                "anomaly_risk_coverage_ratio": 1.0,
                "anomaly_risk_confidence": "observed",
                "net_short_component_status": "not_collected",
            }
        ],
        "risk_pressure": [risk_row(code) for code in active_codes],
    }
    scoring = {
        "snapshot": {
            **snapshot,
            "scoring_row_count": len(active_codes),
            "loan_collected_count": len(active_codes),
        },
        "rows": [
            {
                "code": code,
                "name": f"Test {code}",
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
            for code in active_codes
        ],
    }
    return public, scoring


def _write_anomaly_pair(
    root: Path,
    *,
    codes: list[str],
    now: datetime,
    as_of_date: str,
) -> None:
    public, scoring = _valid_v3_anomaly_artifacts(codes, now)
    for payload in (public, scoring):
        payload["snapshot"]["as_of_date"] = as_of_date
    cache = root / "cache"
    cache.mkdir(parents=True, exist_ok=True)
    (cache / "public_anomaly_summary.json").write_text(
        json.dumps(public), encoding="utf-8"
    )
    (cache / "anomaly_scoring_latest.json").write_text(
        json.dumps(scoring), encoding="utf-8"
    )


def _write_ready_pipeline(
    root: Path,
    now: datetime,
    *,
    event: str = "morning",
    active_codes: list[str] | None = None,
) -> None:
    codes = list(active_codes or ["000001"])
    stages = {
        name: {"exit_code": 0}
        for name in (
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
    }
    status_path = root / "tmp" / f"linux_pipeline_{event}.last.json"
    status_path.parent.mkdir(parents=True, exist_ok=True)
    status_path.write_text(
        json.dumps(
            {
                "ok": True,
                "status": "ok",
                "finished_at": now.isoformat(),
                "stages": stages,
            }
        ),
        encoding="utf-8",
    )
    scan_path = root / "cache" / "latest_scan.json"
    scan_path.parent.mkdir(parents=True, exist_ok=True)
    scan_path.write_text(
        json.dumps(
            {
                "scanned_at": now.isoformat(),
                "items": [{"code": code} for code in codes],
            }
        ),
        encoding="utf-8",
    )
    canonical_path = root / "public-web" / "public" / "data" / "scan-snapshot.json"
    canonical_path.parent.mkdir(parents=True, exist_ok=True)
    canonical_path.write_text(
        json.dumps({"rows": [{"code": code} for code in reversed(codes)]}),
        encoding="utf-8",
    )
    public_anomaly, scoring_anomaly = _valid_v3_anomaly_artifacts(codes, now)
    (root / "cache" / "public_anomaly_summary.json").write_text(
        json.dumps(public_anomaly),
        encoding="utf-8",
    )
    (root / "cache" / "anomaly_scoring_latest.json").write_text(
        json.dumps(scoring_anomaly),
        encoding="utf-8",
    )
    write_anomaly_premarket_receipt(
        root,
        active_codes=codes,
        now=now,
    )


class LinuxAutotradeSchedulerTests(unittest.TestCase):
    def setUp(self) -> None:
        # Contract tests must never inherit production scheduler controls.
        # In particular, a production pause path would let a test write its
        # synthetic maintenance marker into the live runtime directory.
        keys = (
            "KIWOM_LINUX_AUTOTRADE_PAUSE_FILE",
            "KIWOM_LINUX_PIPELINE_RUN_ON_START",
            "KIWOM_LINUX_AUTOTRADE_RUN_ON_START",
            "KIWOM_LINUX_SCHEDULER_CATCH_UP",
            "KIWOM_LINUX_EMBEDDED_TRADING_EVENTS_ENABLED",
            "KIWOM_LINUX_AUTOTRADE_ENABLED",
            "KIWOM_LINUX_AUTOTRADE_CONFIRM_LIVE",
        )
        original = {key: os.environ.get(key) for key in keys if key in os.environ}
        for key in keys:
            os.environ.pop(key, None)

        def restore_scheduler_env() -> None:
            for key in keys:
                os.environ.pop(key, None)
            os.environ.update(original)

        self.addCleanup(restore_scheduler_env)

    def test_partitioned_research_runs_once_in_sunday_window(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            args = _args(root)
            args.partitioned_research_enabled = True
            scheduler = scheduler_module.LinuxAutotradeScheduler(args)
            now = datetime(2026, 8, 16, 12, 30, tzinfo=KST)
            result = {
                "ok": True,
                "status": "complete",
                "receipt_id": "a" * 64,
                "universe_count": 1985,
                "orders_authorized": False,
            }

            with mock.patch.object(
                scheduler,
                "_run_partitioned_research_subprocess",
                return_value=result,
            ) as worker:
                scheduler._partitioned_research_tick(now)
                scheduler._partitioned_research_tick(now + timedelta(minutes=1))

            worker.assert_called_once()
            self.assertTrue(scheduler._partitioned_research_marker(now).is_file())
            status = json.loads(
                scheduler._partitioned_research_status_path().read_text(
                    encoding="utf-8"
                )
            )
            self.assertTrue(status["ok"])
            self.assertFalse(status["orders_authorized"])

    def test_partitioned_research_does_not_run_outside_sunday_window(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            args = _args(root)
            args.partitioned_research_enabled = True
            scheduler = scheduler_module.LinuxAutotradeScheduler(args)

            with mock.patch.object(
                scheduler,
                "_run_partitioned_research_subprocess",
                side_effect=AssertionError("partitioned research must not run"),
            ):
                scheduler._partitioned_research_tick(
                    datetime(2026, 8, 15, 12, 30, tzinfo=KST)
                )
                scheduler._partitioned_research_tick(
                    datetime(2026, 8, 16, 20, 30, tzinfo=KST)
                )

    def test_partitioned_research_child_environment_strips_credentials(self) -> None:
        with mock.patch.dict(
            os.environ,
            {
                "KIWOOM_REST_APP_KEY": "secret",
                "CLOUDFLARE_API_TOKEN": "secret",
                "AWS_SECRET_ACCESS_KEY": "secret",
                "PATH": "test-path",
            },
            clear=True,
        ):
            environment = scheduler_module.LinuxAutotradeScheduler._partitioned_research_environment()

        self.assertEqual(environment["PATH"], "test-path")
        self.assertNotIn("KIWOOM_REST_APP_KEY", environment)
        self.assertNotIn("CLOUDFLARE_API_TOKEN", environment)
        self.assertNotIn("AWS_SECRET_ACCESS_KEY", environment)
        self.assertEqual(environment["KIWOM_LINUX_AUTOTRADE_ENABLED"], "0")
        self.assertEqual(environment["KIWOM_LONGTERM_CONFIRM_LIVE"], "0")

    def test_partitioned_research_resource_preflight_fails_before_launch(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            args = _args(root)
            scheduler = scheduler_module.LinuxAutotradeScheduler(args)
            with mock.patch.object(
                scheduler,
                "_available_memory_mib",
                return_value=400.0,
            ), mock.patch.object(
                scheduler_module.subprocess,
                "Popen",
                side_effect=AssertionError("worker must not launch"),
            ):
                result = scheduler._run_partitioned_research_subprocess(
                    now=datetime(2026, 8, 16, 12, 30, tzinfo=KST),
                    timeout_seconds=60,
                )

            self.assertEqual(result["status"], "resource_preflight_failed")
            self.assertFalse(result["orders_authorized"])

    def test_partitioned_research_launches_bounded_research_only_child(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            args = _args(root)
            scheduler = scheduler_module.LinuxAutotradeScheduler(args)
            payload = {
                "schema_version": "maximum-safe-partitioned-research-run-v1",
                "status": "complete",
                "research_only": True,
                "live_apply_allowed": False,
                "promotion_allowed": False,
                "runtime_connected": False,
                "orders_authorized": False,
                "receipt_id": "a" * 64,
                "universe_count": 1985,
                "set_id": "b" * 64,
                "selected_net_positive": False,
                "promotion_blockers": ["selected_net_return_not_positive"],
            }
            process = mock.MagicMock()
            process.communicate.return_value = (
                "{\"progress\":true}\n" + json.dumps(payload),
                "bounded diagnostic",
            )
            process.returncode = 0

            with mock.patch.object(
                scheduler,
                "_available_memory_mib",
                return_value=1024.0,
            ), mock.patch.object(
                scheduler_module.subprocess,
                "Popen",
                return_value=process,
            ) as popen:
                result = scheduler._run_partitioned_research_subprocess(
                    now=datetime(2026, 8, 16, 12, 30, tzinfo=KST),
                    timeout_seconds=60,
                )

            self.assertTrue(result["ok"])
            self.assertEqual(result["universe_count"], 1985)
            self.assertFalse(result["orders_authorized"])
            self.assertFalse(result["promotion_allowed"])
            self.assertFalse(result["runtime_connected"])
            command = popen.call_args.args[0]
            self.assertIn("run_partitioned_research_pipeline.py", command[1])
            self.assertIn("--target-count", command)
            self.assertIn("--sealed-tape-status", command)
            self.assertIn("--active-universe", command)
            self.assertNotIn("--allow-expensive-tape-build", command)
            environment = popen.call_args.kwargs["env"]
            self.assertEqual(environment["KIWOM_LINUX_AUTOTRADE_ENABLED"], "0")
            self.assertFalse(scheduler._partitioned_research_lock().exists())

    def test_partitioned_research_rejects_any_runtime_or_promotion_authority(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            scheduler = scheduler_module.LinuxAutotradeScheduler(_args(root))
            payload = {
                "schema_version": "maximum-safe-partitioned-research-run-v1",
                "status": "complete",
                "research_only": True,
                "live_apply_allowed": False,
                "promotion_allowed": True,
                "runtime_connected": False,
                "orders_authorized": False,
            }
            process = mock.MagicMock()
            process.communicate.return_value = (json.dumps(payload), "")
            process.returncode = 0
            with mock.patch.object(
                scheduler,
                "_available_memory_mib",
                return_value=1024.0,
            ), mock.patch.object(
                scheduler_module.subprocess,
                "Popen",
                return_value=process,
            ):
                result = scheduler._run_partitioned_research_subprocess(
                    now=datetime(2026, 8, 16, 12, 30, tzinfo=KST),
                    timeout_seconds=60,
                )

            self.assertFalse(result["ok"])
            self.assertEqual(result["status"], "invalid_worker_output")
            self.assertFalse(result["orders_authorized"])

    def test_public_scheduler_reports_only_effective_embedded_autotrade_authority(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            scheduler = scheduler_module.LinuxAutotradeScheduler(_args(root))
            now = datetime(2026, 7, 20, 6, 0, tzinfo=KST)

            with mock.patch.dict(
                os.environ,
                {
                    "KIWOM_LINUX_AUTOTRADE_ENABLED": "1",
                    "KIWOM_LINUX_AUTOTRADE_CONFIRM_LIVE": "1",
                    "KIWOM_LINUX_EMBEDDED_TRADING_EVENTS_ENABLED": "0",
                },
                clear=False,
            ):
                payload = scheduler._status_payload(now)

            self.assertFalse(payload["embedded_trading_events_enabled"])
            self.assertFalse(payload["autotrade_enabled"])
            self.assertFalse(payload["live_confirmation_enabled"])

    def test_heartbeat_refresh_preserves_active_pipeline_status(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            scheduler = scheduler_module.LinuxAutotradeScheduler(_args(root))
            started = datetime(2026, 7, 20, 6, 20, tzinfo=KST)
            later = started + timedelta(minutes=10)
            initial = {
                "scheduler": "linux_autotrade_scheduler",
                "status": "running",
                "ok": True,
                "now": started.isoformat(),
                "heartbeat_at": started.isoformat(),
                "active_event": "morning",
                "active_pipeline_started_at": started.isoformat(),
                "last_pipeline": {"event": "startup", "ok": True},
            }
            scheduler.now = lambda: started
            scheduler._write_scheduler_status(initial)

            class _StopAfterOneBeat:
                calls = 0

                def wait(self, interval: int) -> bool:
                    self.calls += 1
                    self.interval = interval
                    return self.calls > 1

            stop_event = _StopAfterOneBeat()
            scheduler.now = lambda: later
            scheduler._heartbeat_loop(stop_event)
            persisted = json.loads(
                scheduler.args.status_path.read_text(encoding="utf-8")
            )

            self.assertEqual(stop_event.interval, 30)
            self.assertEqual(persisted["heartbeat_at"], later.isoformat())
            self.assertEqual(persisted["now"], started.isoformat())
            self.assertEqual(persisted["active_event"], "morning")
            self.assertEqual(
                persisted["last_pipeline"],
                {"event": "startup", "ok": True},
            )

    def test_startup_success_is_reused_by_morning_without_duplicate_collection(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            now = datetime(2026, 7, 20, 9, 0, tzinfo=KST)
            args = _args(root)
            scheduler = scheduler_module.LinuxAutotradeScheduler(args)
            events: list[str] = []

            def fake_pipeline(**kwargs):
                status_path = Path(kwargs["status_path"])
                event = status_path.name.removeprefix("linux_pipeline_").removesuffix(".last.json")
                events.append(event)
                _write_ready_pipeline(root, now, event=event)
                return True, json.loads(status_path.read_text(encoding="utf-8"))

            with mock.patch.dict(
                os.environ,
                {
                    "KIWOM_LINUX_PIPELINE_RUN_ON_START": "1",
                    "KIWOM_LINUX_AUTOTRADE_RUN_ON_START": "0",
                    "KIWOM_LINUX_SCHEDULER_CATCH_UP": "1",
                    "KIWOM_LINUX_AUTOTRADE_ENABLED": "0",
                },
                clear=False,
            ), mock.patch.object(scheduler_module, "_run_pipeline", side_effect=fake_pipeline):
                scheduler.run_once(now)

            self.assertEqual(events, ["startup"])

    def test_midday_boot_can_start_mock_engine_from_fresh_startup_pipeline(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            now = datetime(2026, 7, 20, 9, 0, tzinfo=KST)
            args = _args(root)
            scheduler = scheduler_module.LinuxAutotradeScheduler(args)
            events: list[str] = []

            def fake_pipeline(**kwargs):
                status_path = Path(kwargs["status_path"])
                event = status_path.name.removeprefix("linux_pipeline_").removesuffix(".last.json")
                events.append(event)
                _write_ready_pipeline(root, now, event=event)
                return True, json.loads(status_path.read_text(encoding="utf-8"))

            def fake_http(method: str, url: str, *, payload=None, timeout_seconds=30.0):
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
                    return {"data": {"engine_state": "STARTING"}}
                raise AssertionError(url)

            with mock.patch.dict(
                os.environ,
                {
                    "KIWOM_LINUX_PIPELINE_RUN_ON_START": "1",
                    "KIWOM_LINUX_AUTOTRADE_RUN_ON_START": "1",
                    "KIWOM_LINUX_SCHEDULER_CATCH_UP": "1",
                    "KIWOM_LINUX_AUTOTRADE_ENABLED": "1",
                    "KIWOM_LINUX_AUTOTRADE_CONFIRM_LIVE": "1",
                },
                clear=False,
            ), mock.patch.object(scheduler_module, "_run_pipeline", side_effect=fake_pipeline), mock.patch.object(
                scheduler_module, "_http_json", side_effect=fake_http
            ):
                payload = scheduler.run_once(now)

            self.assertEqual(events, ["startup"])
            self.assertEqual(payload["last_autotrade"]["action"], "started")
            self.assertIs(payload["last_autotrade"]["trading_data_ready"], True)
            self.assertEqual(payload["last_autotrade"]["pipeline_finished_at"], now.isoformat())

    def test_failed_startup_is_retried_after_pipeline_cooldown(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            args = _args(root)
            scheduler = scheduler_module.LinuxAutotradeScheduler(args)
            first = datetime(2026, 7, 20, 9, 0, tzinfo=KST)
            second = first + timedelta(minutes=16)
            calls: list[str] = []

            def fake_pipeline(**kwargs):
                status_path = Path(kwargs["status_path"])
                event = status_path.name.removeprefix("linux_pipeline_").removesuffix(".last.json")
                calls.append(event)
                success = len(calls) > 1
                status = {
                    "ok": success,
                    "status": "ok" if success else "failed",
                    "finished_at": (second if success else first).isoformat(),
                    "stages": {},
                }
                if not success:
                    status.update({"failed_stage": "rest_scan_core", "error": "stage failed: rest_scan_core"})
                else:
                    _write_ready_pipeline(root, second, event=event)
                    status = json.loads(status_path.read_text(encoding="utf-8"))
                status_path.parent.mkdir(parents=True, exist_ok=True)
                status_path.write_text(json.dumps(status), encoding="utf-8")
                return success, status

            with mock.patch.dict(
                os.environ,
                {
                    "KIWOM_LINUX_PIPELINE_RUN_ON_START": "1",
                    "KIWOM_LINUX_AUTOTRADE_RUN_ON_START": "0",
                    "KIWOM_LINUX_SCHEDULER_CATCH_UP": "1",
                    "KIWOM_LINUX_AUTOTRADE_ENABLED": "0",
                },
                clear=False,
            ), mock.patch.object(scheduler_module, "_run_pipeline", side_effect=fake_pipeline):
                scheduler.run_once(first)
                scheduler.run_once(second)

            self.assertEqual(calls, ["startup", "startup"])

    def test_failed_startup_does_not_fall_through_to_morning_on_next_poll(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            args = _args(root)
            scheduler = scheduler_module.LinuxAutotradeScheduler(args)
            first = datetime(2026, 7, 20, 9, 0, tzinfo=KST)
            second = first + timedelta(seconds=30)
            calls: list[str] = []

            def failing_pipeline(**kwargs):
                status_path = Path(kwargs["status_path"])
                event = status_path.name.removeprefix("linux_pipeline_").removesuffix(".last.json")
                calls.append(event)
                status = {
                    "ok": False,
                    "status": "failed",
                    "finished_at": first.isoformat(),
                    "failed_stage": "rest_scan_core",
                    "error": "temporary REST failure",
                    "stages": {},
                }
                status_path.parent.mkdir(parents=True, exist_ok=True)
                status_path.write_text(json.dumps(status), encoding="utf-8")
                return False, status

            with mock.patch.dict(
                os.environ,
                {
                    "KIWOM_LINUX_PIPELINE_RUN_ON_START": "1",
                    "KIWOM_LINUX_AUTOTRADE_RUN_ON_START": "0",
                    "KIWOM_LINUX_SCHEDULER_CATCH_UP": "1",
                    "KIWOM_LINUX_AUTOTRADE_ENABLED": "0",
                },
                clear=False,
            ), mock.patch.object(scheduler_module, "_run_pipeline", side_effect=failing_pipeline):
                scheduler.run_once(first)
                scheduler.run_once(second)

            self.assertEqual(calls, ["startup"])

    def test_terminal_production_failure_retries_after_preflight_recovers(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            args = _args(root)
            args.skip_deploy = False
            first = datetime(2026, 7, 20, 16, 20, tzinfo=KST)
            retry = first + timedelta(minutes=16)
            status_path = root / "tmp" / "linux_pipeline_post_close.last.json"
            status_path.parent.mkdir(parents=True, exist_ok=True)
            status_path.write_text(
                json.dumps(
                    {
                        "ok": False,
                        "status": "failed",
                        "finished_at": first.isoformat(),
                        "failed_stage": "production_preflight",
                        "error": "production Pages deploy found source changes outside generated public data",
                    }
                ),
                encoding="utf-8",
            )
            scheduler = scheduler_module.LinuxAutotradeScheduler(args)
            calls: list[str] = []

            def fake_pipeline(**kwargs):
                calls.append("pipeline")
                status = {
                    "ok": True,
                    "status": "ok",
                    "finished_at": retry.isoformat(),
                    "stages": {
                        name: {"exit_code": 0}
                        for name in ("rest_scan_core", "public_static_export", "public_release_receipt_write", "public_web_build", "public_bundle_quality", "public_release_receipt_dist_verify")
                    },
                }
                status_path.write_text(json.dumps(status), encoding="utf-8")
                (root / "cache").mkdir(parents=True, exist_ok=True)
                (root / "cache" / "latest_scan.json").write_text(
                    json.dumps({"scanned_at": retry.isoformat()}),
                    encoding="utf-8",
                )
                return True, status

            with mock.patch.object(scheduler_module, "_production_preflight_error", return_value=None), mock.patch.object(
                scheduler_module, "_run_pipeline", side_effect=fake_pipeline
            ):
                result = scheduler._run_scheduled_pipeline("post_close", retry, allow_terminal_recovery=True)


            self.assertTrue(result)
            self.assertEqual(calls, ["pipeline"])

    def test_boot_recovers_prior_startup_source_failure_after_preflight_is_fixed(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            failed_at = datetime(2026, 7, 20, 0, 0, tzinfo=KST)
            now = failed_at + timedelta(hours=2)
            args = _args(root)
            args.skip_deploy = False
            startup_status_path = root / "tmp" / "linux_pipeline_startup.last.json"
            startup_status_path.parent.mkdir(parents=True, exist_ok=True)
            failed_status = {
                "ok": False,
                "status": "failed",
                "finished_at": failed_at.isoformat(),
                "failed_stage": "production_preflight",
                "error": "production Pages deploy found source changes outside generated public data",
            }
            startup_status_path.write_text(
                json.dumps(failed_status),
                encoding="utf-8",
            )
            args.status_path.write_text(
                json.dumps(
                    {
                        "scheduler": "linux_autotrade_scheduler",
                        "status": "running",
                        "ok": True,
                        "last_pipeline": {
                            "event": "startup",
                            **failed_status,
                            "terminal_production_failure": True,
                        },
                    }
                ),
                encoding="utf-8",
            )
            scheduler = scheduler_module.LinuxAutotradeScheduler(args)
            events: list[str] = []

            def fake_pipeline(**kwargs):
                status_path = Path(kwargs["status_path"])
                event = status_path.name.removeprefix("linux_pipeline_").removesuffix(".last.json")
                events.append(event)
                _write_ready_pipeline(root, now, event=event)
                return True, json.loads(status_path.read_text(encoding="utf-8"))

            with mock.patch.dict(
                os.environ,
                {
                    "KIWOM_LINUX_PIPELINE_RUN_ON_START": "0",
                    "KIWOM_LINUX_AUTOTRADE_RUN_ON_START": "0",
                    "KIWOM_LINUX_PIPELINE_RECOVER_ON_START": "1",
                    "KIWOM_LINUX_AUTOTRADE_ENABLED": "0",
                },
                clear=False,
            ), mock.patch.object(
                scheduler_module,
                "_production_preflight_error",
                return_value=None,
            ), mock.patch.object(
                scheduler_module,
                "_run_pipeline",
                side_effect=fake_pipeline,
            ):
                scheduler.run_once(now)

            self.assertEqual(events, ["startup"])
            self.assertTrue(scheduler.runtime_status["last_pipeline"]["ok"])

    def test_boot_does_not_retry_prior_startup_failure_without_explicit_recovery(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            failed_at = datetime(2026, 7, 20, 0, 0, tzinfo=KST)
            now = failed_at + timedelta(hours=2)
            args = _args(root)
            args.skip_deploy = False
            startup_status_path = root / "tmp" / "linux_pipeline_startup.last.json"
            startup_status_path.parent.mkdir(parents=True, exist_ok=True)
            failed_status = {
                "ok": False,
                "status": "failed",
                "finished_at": failed_at.isoformat(),
                "failed_stage": "production_preflight",
                "error": "production Pages deploy found source changes outside generated public data",
            }
            startup_status_path.write_text(json.dumps(failed_status), encoding="utf-8")
            args.status_path.write_text(
                json.dumps(
                    {
                        "scheduler": "linux_autotrade_scheduler",
                        "status": "running",
                        "ok": True,
                        "last_pipeline": {
                            "event": "startup",
                            **failed_status,
                            "terminal_production_failure": True,
                        },
                    }
                ),
                encoding="utf-8",
            )
            scheduler = scheduler_module.LinuxAutotradeScheduler(args)

            with mock.patch.dict(
                os.environ,
                {
                    "KIWOM_LINUX_PIPELINE_RUN_ON_START": "0",
                    "KIWOM_LINUX_AUTOTRADE_RUN_ON_START": "0",
                    "KIWOM_LINUX_PIPELINE_RECOVER_ON_START": "0",
                    "KIWOM_LINUX_AUTOTRADE_ENABLED": "0",
                },
                clear=False,
            ), mock.patch.object(
                scheduler_module,
                "_production_preflight_error",
                return_value=None,
            ), mock.patch.object(
                scheduler_module,
                "_run_pipeline",
                side_effect=AssertionError("container restart must not launch the full pipeline"),
            ):
                scheduler.run_once(now)

            self.assertFalse(scheduler.runtime_status["last_pipeline"]["ok"])

    def test_boot_reconciles_newer_successful_event_receipt(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            failed_at = datetime(2026, 7, 20, 0, 0, tzinfo=KST)
            succeeded_at = failed_at + timedelta(hours=1)
            args = _args(root)
            args.status_path.parent.mkdir(parents=True, exist_ok=True)
            args.status_path.write_text(
                json.dumps(
                    {
                        "scheduler": "linux_autotrade_scheduler",
                        "status": "running",
                        "ok": True,
                        "last_pipeline": {
                            "event": "startup",
                            "ok": False,
                            "status": "failed",
                            "finished_at": failed_at.isoformat(),
                            "error": "old deploy failure",
                        },
                    }
                ),
                encoding="utf-8",
            )
            event_path = root / "tmp" / "linux_pipeline_startup.last.json"
            event_path.write_text(
                json.dumps(
                    {
                        "ok": True,
                        "status": "ok",
                        "finished_at": succeeded_at.isoformat(),
                        "cache_only_contract": {"external_market_calls": 0},
                    }
                ),
                encoding="utf-8",
            )

            scheduler = scheduler_module.LinuxAutotradeScheduler(args)

            self.assertTrue(scheduler.runtime_status["last_pipeline"]["ok"])
            self.assertEqual(scheduler.runtime_status["last_pipeline"]["event"], "startup")
            self.assertIsNone(scheduler.runtime_status["last_pipeline"]["error"])

    def test_boot_keeps_prior_startup_source_failure_when_preflight_is_still_broken(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            failed_at = datetime(2026, 7, 20, 0, 0, tzinfo=KST)
            now = failed_at + timedelta(hours=2)
            args = _args(root)
            args.skip_deploy = False
            startup_status_path = root / "tmp" / "linux_pipeline_startup.last.json"
            startup_status_path.parent.mkdir(parents=True, exist_ok=True)
            failed_status = {
                "ok": False,
                "status": "failed",
                "finished_at": failed_at.isoformat(),
                "failed_stage": "production_preflight",
                "error": "production Pages deploy found source changes outside generated public data",
            }
            startup_status_path.write_text(json.dumps(failed_status), encoding="utf-8")
            args.status_path.write_text(
                json.dumps(
                    {
                        "scheduler": "linux_autotrade_scheduler",
                        "status": "running",
                        "ok": True,
                        "last_pipeline": {
                            "event": "startup",
                            **failed_status,
                            "terminal_production_failure": True,
                        },
                    }
                ),
                encoding="utf-8",
            )
            scheduler = scheduler_module.LinuxAutotradeScheduler(args)

            with mock.patch.dict(
                os.environ,
                {
                    "KIWOM_LINUX_PIPELINE_RUN_ON_START": "0",
                    "KIWOM_LINUX_AUTOTRADE_RUN_ON_START": "0",
                    "KIWOM_LINUX_AUTOTRADE_ENABLED": "0",
                },
                clear=False,
            ), mock.patch.object(
                scheduler_module,
                "_production_preflight_error",
                return_value="production Pages deploy found source changes outside generated public data",
            ), mock.patch.object(
                scheduler_module,
                "_run_pipeline",
                side_effect=AssertionError("pipeline must remain fail-closed"),
            ):
                scheduler.run_once(now)

            self.assertFalse(scheduler.runtime_status["last_pipeline"]["ok"])

    def test_boot_after_post_close_runs_post_close_without_startup_or_morning_duplicate(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            now = datetime(2026, 7, 20, 17, 0, tzinfo=KST)
            args = _args(root)
            scheduler = scheduler_module.LinuxAutotradeScheduler(args)
            events: list[str] = []

            def fake_pipeline(**kwargs):
                status_path = Path(kwargs["status_path"])
                event = status_path.name.removeprefix("linux_pipeline_").removesuffix(".last.json")
                events.append(event)
                _write_ready_pipeline(root, now, event=event)
                return True, json.loads(status_path.read_text(encoding="utf-8"))

            with mock.patch.dict(
                os.environ,
                {
                    "KIWOM_LINUX_PIPELINE_RUN_ON_START": "1",
                    "KIWOM_LINUX_AUTOTRADE_RUN_ON_START": "1",
                    "KIWOM_LINUX_SCHEDULER_CATCH_UP": "1",
                    "KIWOM_LINUX_AUTOTRADE_ENABLED": "0",
                },
                clear=False,
            ), mock.patch.object(scheduler_module, "_run_pipeline", side_effect=fake_pipeline):
                scheduler.run_once(now)
                scheduler.run_once(now + timedelta(minutes=1))

            self.assertEqual(events, ["post_close"])

    def test_late_successful_startup_is_reused_as_post_close_without_duplicate_collection(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            started = datetime(2026, 7, 20, 15, 59, tzinfo=KST)
            finished = datetime(2026, 7, 20, 16, 25, tzinfo=KST)
            _write_ready_pipeline(root, finished, event="startup")
            startup_path = root / "tmp" / "linux_pipeline_startup.last.json"
            startup_status = json.loads(startup_path.read_text(encoding="utf-8"))
            startup_status["started_at"] = started.isoformat()
            startup_path.write_text(json.dumps(startup_status), encoding="utf-8")
            scheduler = scheduler_module.LinuxAutotradeScheduler(_args(root))

            with mock.patch.object(
                scheduler_module,
                "_run_pipeline",
                side_effect=AssertionError("late startup must prevent duplicate post-close collection"),
            ):
                result = scheduler._run_scheduled_pipeline("post_close", finished + timedelta(minutes=1))

            self.assertTrue(result)
            promoted = json.loads((root / "tmp" / "linux_pipeline_post_close.last.json").read_text(encoding="utf-8"))
            self.assertEqual(promoted["source_event"], "startup")
            self.assertEqual(promoted["reused_as_event"], "post_close")
            self.assertTrue(
                scheduler_module._marker_path(root, "post_close", finished + timedelta(minutes=1)).is_file()
            )

    def test_failed_public_deploy_retries_deploy_only_when_bundle_is_available(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            args = _args(root)
            args.skip_deploy = False
            first = datetime(2026, 7, 20, 16, 20, tzinfo=KST)
            retry = first + timedelta(minutes=16)
            status_path = root / "tmp" / "linux_pipeline_post_close.last.json"
            status_path.parent.mkdir(parents=True, exist_ok=True)
            (root / "public-web" / "dist").mkdir(parents=True, exist_ok=True)
            args.pipeline_env_file.write_text(
                "KIWOM_PUBLIC_PAGES_PROJECT_NAME=kiwom-public-web\nKIWOM_PUBLIC_PAGES_BRANCH=main\n",
                encoding="utf-8",
            )
            smoke_path = root / 'tmp/smoke.json'
            smoke_path.write_text(json.dumps({'used_sealed_dist': True, 'release_git_commit': 'a'*40,
                'release_dist_sha256': 'dist', 'release_data_sha256': 'data'}), encoding='utf-8')
            status_path.write_text(
                json.dumps(
                    {
                        "ok": False,
                        "status": "failed",
                        "finished_at": first.isoformat(),
                        "failed_stage": "public_deploy",
                        "started_at": first.isoformat(),
                        "error": "stage failed: public_deploy exit_code=1",
                        "deploy_bundle_tree_sha256": "bundle-tree",
                        "sealed_dist_smoke_receipt": str(smoke_path),
                        "stages": {
                            name: {"exit_code": 0}
                            for name in ("public_static_export", "public_release_receipt_write", "public_web_build", "public_release_receipt_dist_verify")
                        },
                    }
                ),
                encoding="utf-8",
            )
            scheduler = scheduler_module.LinuxAutotradeScheduler(args)
            completed = subprocess.CompletedProcess(args=["npm"], returncode=0, stdout='upload receipt')
            with mock.patch.object(scheduler_module, "_production_preflight_error", return_value=None) as preflight, mock.patch(
                "scripts.public_static_release_receipt.verify_receipt",
                side_effect=RuntimeError("source includes quarantined files; use the final dist seal"),
            ), mock.patch(
                "scripts.run_linux_morning_pipeline._directory_tree_sha256",
                return_value="bundle-tree",
            ) as dist_digest, mock.patch.object(
                scheduler_module.subprocess, "run", return_value=completed
            ) as run_mock, mock.patch('scripts.seal_public_pages_dist.verify_receipt',
                return_value={'git_commit':'a'*40, 'dist_sha256':'dist', 'data_sha256':'data'}), mock.patch(
                'scripts.run_linux_morning_pipeline._assert_release_source_unchanged'), mock.patch(
                'scripts.run_linux_morning_pipeline._verify_public_deployment', return_value={'status':'verified'}) as verify:
                result = scheduler._run_scheduled_pipeline("post_close", retry, allow_terminal_recovery=True)
                self.assertTrue(result)
                failed = json.loads(status_path.read_text(encoding='utf-8'))
                failed.update(status='failed', failed_stage='public_deploy', ok=False, finished_at=retry.isoformat())
                failed.pop('deploy_retry_attempted_at', None)
                status_path.write_text(json.dumps(failed), encoding='utf-8')
                dist_digest.side_effect = ['bundle-tree', 'changed-after-seal-check']
                self.assertFalse(scheduler._run_scheduled_pipeline('post_close', retry, force=True))
                self.assertEqual(run_mock.call_count, 1)  # A changed accepted subset never uploads.
                dist_digest.side_effect = None
                status_path.write_text(json.dumps(failed), encoding='utf-8')
                completed.returncode = 1  # The server may have accepted before losing its response.
                self.assertFalse(scheduler._run_scheduled_pipeline('post_close', retry, force=True))
                self.assertEqual(json.loads(status_path.read_text())['failed_stage'], 'public_deploy_verification')
                self.assertFalse(scheduler._run_scheduled_pipeline('post_close', retry, force=True))

            self.assertTrue(result)
            self.assertTrue(preflight.call_args.kwargs["cache_only"])
            command = run_mock.call_args.args[0]
            self.assertIn('node', command)
            verify.assert_called_once()
            self.assertEqual(run_mock.call_count, 2)  # No third upload, even with force.
            self.assertEqual(json.loads(status_path.read_text(encoding="utf-8"))["status"], "failed")

    def test_previous_session_upload_retry_cannot_starve_current_collection(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            args = _args(root)
            now = datetime(2026, 10, 14, 20, 40, tzinfo=KST)
            status_path = root / "tmp" / "linux_pipeline_post_close.last.json"
            status_path.parent.mkdir(parents=True, exist_ok=True)
            stale = {"ok": False, "status": "failed", "failed_stage": "public_deploy",
                     "started_at": (now - timedelta(days=1)).isoformat(),
                     "finished_at": now.isoformat(), "error": "retry bundle differs"}
            status_path.write_text(json.dumps(stale), encoding="utf-8")
            scheduler = scheduler_module.LinuxAutotradeScheduler(args)
            with mock.patch.object(scheduler_module, "_run_pipeline", return_value=(True,
                {"ok": True, "status": "success", "finished_at": now.isoformat()})) as pipeline:
                # The upload-only lane must not turn this into intraday collection.
                self.assertIsNone(scheduler._run_scheduled_pipeline("post_close", now, publish_only=True))
                pipeline.assert_not_called()
                self.assertEqual(json.loads(status_path.read_text()), stale)
                self.assertTrue(scheduler._run_scheduled_pipeline("post_close", now))
                pipeline.assert_called_once()

    def test_cache_only_production_preflight_does_not_load_rest_credentials(self) -> None:
        from scripts import run_linux_morning_pipeline as morning_pipeline

        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            pipeline_env = root / "public_pipeline.env"
            pipeline_env.write_text(
                "CLOUDFLARE_API_TOKEN=test-token\nKIWOM_PUBLIC_PAGES_BRANCH=main\n",
                encoding="utf-8",
            )
            missing_rest = root / "missing-kiwoom.rest.env"
            with mock.patch.object(
                morning_pipeline,
                "_assert_production_source_ready",
            ) as source_guard:
                error = scheduler_module._production_preflight_error(
                    root,
                    pipeline_env,
                    missing_rest,
                    cache_only=True,
                )

            self.assertIsNone(error)
            source_guard.assert_called_once_with(root, mock.ANY, require_current_remote_main=True)

    def test_collection_preflight_keeps_credentials_and_defers_publication_identity(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            from scripts import run_linux_morning_pipeline as morning_pipeline

            root = Path(temp_dir)
            pipeline_env = root / "public_pipeline.env"
            pipeline_env.write_text("CLOUDFLARE_API_TOKEN=test-token\n", encoding="utf-8")
            rest_env = root / "kiwoom.rest.env"
            rest_env.write_text(
                "KIWOOM_REST_APP_KEY=test-key\nKIWOOM_REST_APP_SECRET=test-secret\n",
                encoding="utf-8",
            )
            with mock.patch.object(morning_pipeline, "_assert_production_source_ready") as guard:
                self.assertIsNone(scheduler_module._production_preflight_error(root, pipeline_env, rest_env))
            guard.assert_called_once_with(root, mock.ANY, require_current_remote_main=False)

    def test_pipeline_subprocess_runs_as_project_module(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            status_path = root / "tmp" / "linux_pipeline_morning.last.json"
            completed = scheduler_module.subprocess.CompletedProcess(
                args=["python"],
                returncode=0,
                stdout="",
                stderr="",
            )
            with mock.patch.object(scheduler_module.subprocess, "run", return_value=completed) as run_mock:
                scheduler_module._run_pipeline(
                    project_root=root,
                    rest_env_file=root / "kiwoom.rest.env",
                    pipeline_env_file=root / "public_pipeline.env",
                    status_path=status_path,
                    deployment_mode="production",
                    skip_deploy=True,
                    event="post_close",
                )

            command = run_mock.call_args.args[0]
            module_index = command.index("-m")
            self.assertEqual(command[module_index + 1], "scripts.run_linux_morning_pipeline")
            self.assertNotIn("run_linux_morning_pipeline.py", command)
            self.assertEqual(command[command.index("--event") + 1], "post_close")

    def test_pipeline_retry_resumes_after_verified_collection_stages(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            status_path = root / "tmp" / "linux_pipeline_post_close.last.json"
            status_path.parent.mkdir(parents=True)
            status_path.write_text(
                json.dumps(
                    {
                        "ok": False,
                        "status": "failed",
                        "event": "post_close",
                        "started_at": datetime.now(KST).isoformat(),
                        "failed_stage": "public_smoke",
                        "stages": {
                            name: {"exit_code": 0}
                            for name in (
                                "rest_daily_core",
                                "rest_anomaly_core",
                                "rest_scan_core",
                                "longterm_research",
                            )
                        },
                    }
                ),
                encoding="utf-8",
            )
            completed = scheduler_module.subprocess.CompletedProcess(
                args=["python"],
                returncode=1,
            )
            with mock.patch.object(
                scheduler_module.subprocess,
                "run",
                return_value=completed,
            ) as run_mock:
                scheduler_module._run_pipeline(
                    project_root=root,
                    rest_env_file=root / "kiwoom.rest.env",
                    pipeline_env_file=root / "public_pipeline.env",
                    status_path=status_path,
                    deployment_mode="production",
                    skip_deploy=True,
                    event="post_close",
                )

            command = run_mock.call_args.args[0]
            self.assertIn("--resume-after-collection", command)
            resume = status_path.with_suffix(".resume.json")
            self.assertTrue(resume.is_file())
            self.assertEqual(
                json.loads(resume.read_text(encoding="utf-8"))["failed_stage"],
                "public_smoke",
            )

    def test_pipeline_retry_collects_again_when_resume_time_is_unusable(self) -> None:
        from scripts.run_linux_morning_pipeline import COLLECTION_RESUME_MAX_AGE_SECONDS

        now = datetime.now(KST)
        for started_at in (
            None,
            "not-a-time",
            (now - timedelta(seconds=COLLECTION_RESUME_MAX_AGE_SECONDS + 60)).isoformat(),
            (now + timedelta(hours=1)).isoformat(),
        ):
            with self.subTest(started_at=started_at), tempfile.TemporaryDirectory() as temp_dir:
                root = Path(temp_dir)
                status_path = root / "status.json"
                status_path.write_text(json.dumps({
                    "event": "post_close",
                    "started_at": started_at,
                    "failed_stage": "public_smoke",
                    "stages": {name: {"exit_code": 0} for name in (
                        "rest_daily_core", "rest_anomaly_core", "rest_scan_core", "longterm_research",
                    )},
                }), encoding="utf-8")
                completed = scheduler_module.subprocess.CompletedProcess(args=["python"], returncode=1)
                with mock.patch.object(scheduler_module.subprocess, "run", return_value=completed) as run_mock:
                    scheduler_module._run_pipeline(
                        project_root=root,
                        rest_env_file=root / "kiwoom.rest.env",
                        pipeline_env_file=root / "public_pipeline.env",
                        status_path=status_path,
                        deployment_mode="production",
                        skip_deploy=True,
                        event="post_close",
                    )
                self.assertNotIn("--resume-after-collection", run_mock.call_args.args[0])
                self.assertFalse(status_path.with_suffix(".resume.json").exists())

    def test_pipeline_retry_does_not_resume_with_incomplete_collection(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            status_path = root / "tmp" / "linux_pipeline_post_close.last.json"
            status_path.parent.mkdir(parents=True)
            status_path.write_text(
                json.dumps(
                    {
                        "event": "post_close",
                        "failed_stage": "public_partitioned_feature_tape",
                        "stages": {"rest_daily_core": {"exit_code": 0}},
                    }
                ),
                encoding="utf-8",
            )
            completed = scheduler_module.subprocess.CompletedProcess(
                args=["python"],
                returncode=1,
            )
            with mock.patch.object(
                scheduler_module.subprocess,
                "run",
                return_value=completed,
            ) as run_mock:
                scheduler_module._run_pipeline(
                    project_root=root,
                    rest_env_file=root / "kiwoom.rest.env",
                    pipeline_env_file=root / "public_pipeline.env",
                    status_path=status_path,
                    deployment_mode="production",
                    skip_deploy=True,
                    event="post_close",
                )

            self.assertNotIn("--resume-after-collection", run_mock.call_args.args[0])
            self.assertFalse(status_path.with_suffix(".resume.json").exists())

    def test_post_close_receipt_allows_one_provider_session_lag_without_live_readiness(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            now = datetime(2026, 8, 7, 18, 0, tzinfo=KST)
            codes = ["000001"]
            _write_anomaly_pair(
                root, codes=codes, now=now, as_of_date="2026-08-06"
            )

            with self.assertRaisesRegex(RuntimeError, "session_lag=1 allowed=0"):
                write_anomaly_premarket_receipt(root, active_codes=codes, now=now)

            receipt = write_anomaly_premarket_receipt(
                root,
                active_codes=codes,
                now=now,
                max_as_of_session_lag=1,
            )

            self.assertEqual(receipt["as_of_date"], "2026-08-06")
            self.assertEqual(receipt["expected_as_of_date"], "2026-08-07")
            self.assertEqual(receipt["session_lag"], 1)
            self.assertFalse(receipt["trading_session_ready"])
            with self.assertRaisesRegex(RuntimeError, "session_lag=1 allowed=0"):
                validate_anomaly_premarket_data(root, active_codes=codes, now=now)
            validated = validate_anomaly_premarket_data(
                root,
                active_codes=codes,
                now=now,
                max_as_of_session_lag=1,
            )
            self.assertFalse(validated["trading_session_ready"])

    def test_post_close_receipt_rejects_two_session_provider_lag(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            now = datetime(2026, 8, 7, 18, 0, tzinfo=KST)
            codes = ["000001"]
            _write_anomaly_pair(
                root, codes=codes, now=now, as_of_date="2026-08-05"
            )

            with self.assertRaisesRegex(RuntimeError, "session_lag=2 allowed=1"):
                write_anomaly_premarket_receipt(
                    root,
                    active_codes=codes,
                    now=now,
                    max_as_of_session_lag=1,
                )

    def test_post_close_receipt_rejects_future_session_even_with_lag_allowance(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            now = datetime(2026, 8, 7, 18, 0, tzinfo=KST)
            codes = ["000001"]
            _write_anomaly_pair(
                root, codes=codes, now=now, as_of_date="2026-08-10"
            )

            with self.assertRaisesRegex(RuntimeError, "later than the latest completed KRX session"):
                write_anomaly_premarket_receipt(
                    root,
                    active_codes=codes,
                    now=now,
                    max_as_of_session_lag=1,
                )

    def test_trading_anomaly_gate_accepts_one_provider_session_lag(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            now = datetime(2026, 8, 7, 18, 0, tzinfo=KST)
            codes = ["000001"]
            _write_anomaly_pair(
                root, codes=codes, now=now, as_of_date="2026-08-06"
            )
            write_anomaly_premarket_receipt(
                root,
                active_codes=codes,
                now=now,
                max_as_of_session_lag=1,
            )

            ready, reason = scheduler_module._anomaly_artifacts_ready(
                root,
                active_codes=codes,
                now=now,
                max_age_minutes=240.0,
            )

            self.assertTrue(ready, reason)
            self.assertIn("bounded provider lag=1", reason)

    def test_trading_anomaly_gate_rejects_two_provider_sessions_lag(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            now = datetime(2026, 8, 7, 18, 0, tzinfo=KST)
            codes = ["000001"]
            _write_anomaly_pair(
                root, codes=codes, now=now, as_of_date="2026-08-05"
            )
            write_anomaly_premarket_receipt(
                root,
                active_codes=codes,
                now=now,
                max_as_of_session_lag=2,
            )

            ready, reason = scheduler_module._anomaly_artifacts_ready(
                root,
                active_codes=codes,
                now=now,
                max_age_minutes=240.0,
            )

            self.assertFalse(ready)
            self.assertIn("session_lag=2 allowed=1", reason)

    def test_one_session_lag_skips_weekend_and_configured_closure(self) -> None:
        cases = (
            (
                datetime(2026, 8, 10, 8, 0, tzinfo=KST),
                "2026-08-06",
                (),
                "2026-08-07",
            ),
            (
                datetime(2026, 8, 10, 18, 0, tzinfo=KST),
                "2026-08-06",
                ("20260807",),
                "2026-08-10",
            ),
        )
        for now, actual, closed_dates, expected in cases:
            with self.subTest(now=now, closed_dates=closed_dates), tempfile.TemporaryDirectory() as temp_dir:
                root = Path(temp_dir)
                codes = ["000001"]
                _write_anomaly_pair(root, codes=codes, now=now, as_of_date=actual)

                receipt = write_anomaly_premarket_receipt(
                    root,
                    active_codes=codes,
                    now=now,
                    closed_dates=closed_dates,
                    max_as_of_session_lag=1,
                )

                self.assertEqual(receipt["expected_as_of_date"], expected)
                self.assertEqual(receipt["session_lag"], 1)
                self.assertFalse(receipt["trading_session_ready"])

    def test_substitute_holiday_keeps_friday_anomaly_trading_ready(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            now = datetime(2026, 8, 18, 8, 40, tzinfo=KST)
            codes = ["000001"]
            _write_anomaly_pair(
                root,
                codes=codes,
                now=now,
                as_of_date="2026-08-14",
            )

            receipt = write_anomaly_premarket_receipt(
                root,
                active_codes=codes,
                now=now,
            )

            self.assertEqual(receipt["expected_as_of_date"], "2026-08-14")
            self.assertEqual(receipt["session_lag"], 0)
            self.assertTrue(receipt["trading_session_ready"])

    def test_receipt_rejects_as_of_date_on_configured_market_closure(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            now = datetime(2026, 8, 10, 18, 0, tzinfo=KST)
            codes = ["000001"]
            _write_anomaly_pair(
                root, codes=codes, now=now, as_of_date="2026-08-07"
            )

            with self.assertRaisesRegex(RuntimeError, "is not a KRX session"):
                write_anomaly_premarket_receipt(
                    root,
                    active_codes=codes,
                    now=now,
                    closed_dates=("20260807",),
                    max_as_of_session_lag=1,
                )

    def test_schema_v1_premarket_receipt_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            now = datetime(2026, 8, 7, 18, 0, tzinfo=KST)
            codes = ["000001"]
            _write_anomaly_pair(
                root, codes=codes, now=now, as_of_date="2026-08-07"
            )
            receipt = write_anomaly_premarket_receipt(
                root, active_codes=codes, now=now
            )
            receipt["schema_version"] = 1
            (root / "cache" / "premarket_data_ready.json").write_text(
                json.dumps(receipt), encoding="utf-8"
            )

            with self.assertRaisesRegex(RuntimeError, "schema_version"):
                validate_anomaly_premarket_data(root, active_codes=codes, now=now)

    def test_terminal_production_guard_failure_does_not_retry_same_kst_day(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            now = datetime(2026, 7, 20, 13, 0, tzinfo=KST)
            status_path = root / "tmp" / "linux_pipeline_morning.last.json"
            status_path.parent.mkdir(parents=True, exist_ok=True)
            status_path.write_text(
                json.dumps(
                    {
                        "ok": False,
                        "status": "failed",
                        "finished_at": now.isoformat(),
                        "failed_stage": "public_deploy",
                        "error": "production Pages deploy requires the checked-out branch to be 'main'",
                    }
                ),
                encoding="utf-8",
            )
            scheduler = scheduler_module.LinuxAutotradeScheduler(_args(root))
            self.assertFalse(scheduler._pipeline_due("morning", now))
            self.assertTrue(
                scheduler_module._is_terminal_production_failure(
                    json.loads(status_path.read_text(encoding="utf-8")),
                    now=now,
                )
            )
            self.assertFalse(
                scheduler_module._is_terminal_production_failure(
                    json.loads(status_path.read_text(encoding="utf-8")),
                    now=now + timedelta(days=1),
                )
            )

    def test_production_preflight_blocks_post_close_before_rest_pipeline(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            args = _args(root)
            args.skip_deploy = False
            scheduler = scheduler_module.LinuxAutotradeScheduler(args)
            now = datetime(2026, 7, 20, 16, 20, tzinfo=KST)
            with mock.patch.object(
                scheduler_module,
                "_production_preflight_error",
                return_value="production Pages deploy requires the checked-out branch to be 'main'",
            ), mock.patch.object(
                scheduler_module,
                "_run_pipeline",
                side_effect=AssertionError("REST pipeline must not start after preflight failure"),
            ):
                scheduler._run_scheduled_pipeline("post_close", now)
            status = json.loads((root / "tmp" / "linux_pipeline_post_close.last.json").read_text(encoding="utf-8"))
            self.assertEqual(status["failed_stage"], "production_preflight")
            self.assertFalse(status["ok"])
            self.assertFalse(scheduler.runtime_status["last_pipeline"]["ok"])

    def test_source_transition_preserves_collection_receipt_before_preflight(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            scheduler = scheduler_module.LinuxAutotradeScheduler(_args(root))
            status_path = root / "tmp" / "linux_pipeline_morning.last.json"
            status_path.parent.mkdir(parents=True, exist_ok=True)
            receipt = b'{"event":"morning","failed_stage":"public_static_export","stages":{"rest_daily_core":{"exit_code":0}}}'
            status_path.write_bytes(receipt)
            marker = root / "tmp" / "prebuild_image_tag_restore.required"
            marker.write_text("status=source_transition_in_progress\n", encoding="utf-8")
            with mock.patch.object(scheduler_module, "_production_preflight_error") as preflight, mock.patch.object(
                scheduler_module, "_run_pipeline"
            ) as pipeline:
                self.assertIsNone(scheduler._run_scheduled_pipeline(
                    "morning", datetime(2026, 7, 20, 8, 20, tzinfo=KST), force=True
                ))
            preflight.assert_not_called()
            pipeline.assert_not_called()
            self.assertEqual(status_path.read_bytes(), receipt)

    def test_pipeline_gate_rejects_stale_or_incomplete_status(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            now = datetime(2026, 7, 20, 8, 40, tzinfo=KST)
            status_path = root / "pipeline.json"
            scan_path = root / "scan.json"
            status_path.write_text(
                json.dumps(
                    {
                        "ok": True,
                        "status": "ok",
                        "finished_at": now.isoformat(),
                        "stages": {"rest_scan_core": {"exit_code": 0}},
                    }
                ),
                encoding="utf-8",
            )
            scan_path.write_text(json.dumps({"scanned_at": now.isoformat()}), encoding="utf-8")
            ready, reason, _ = scheduler_module._pipeline_success(
                status_path,
                scan_path,
                now=now,
                max_age_minutes=240,
            )
            self.assertFalse(ready)
            self.assertIn("required pipeline stage", reason)

    def test_trading_data_gate_accepts_public_site_failures_after_source_receipt(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            now = datetime(2026, 7, 20, 8, 40, tzinfo=KST)
            _write_ready_pipeline(root, now)
            status_path = root / "tmp" / "linux_pipeline_morning.last.json"
            baseline_status = json.loads(status_path.read_text(encoding="utf-8"))

            for failed_stage in (
                "public_partitioned_feature_tape",
                "public_static_export",
                "public_source_quality",
                "public_release_receipt_write",
                "public_web_build",
                "public_bundle_quality",
                "public_release_receipt_dist_verify",
                "public_dist_quarantine",
                "public_dist_seal",
                "public_smoke",
                "public_deploy",
                "public_deploy_verification",
            ):
                with self.subTest(failed_stage=failed_stage):
                    status = json.loads(json.dumps(baseline_status))
                    status.update(
                        {
                            "ok": False,
                            "status": "failed",
                            "failed_stage": failed_stage,
                            "error": f"stage failed: {failed_stage} exit_code=1",
                        }
                    )
                    status["stages"][failed_stage] = {"exit_code": 1}
                    status_path.write_text(json.dumps(status), encoding="utf-8")

                    ready, reason, selected = (
                        scheduler_module._trading_data_success(
                            status_path,
                            root / "cache" / "latest_scan.json",
                            now=now,
                            max_age_minutes=240,
                        )
                    )

                    self.assertTrue(ready, reason)
                    self.assertIn("public site stage failed", reason)
                    self.assertEqual(selected["failed_stage"], failed_stage)

                    public_ready, _, _ = scheduler_module._pipeline_success(
                        status_path,
                        root / "cache" / "latest_scan.json",
                        now=now,
                        max_age_minutes=240,
                    )
                    self.assertFalse(public_ready)

    def test_trading_data_gate_accepts_site_failure_without_source_receipt(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            now = datetime(2026, 7, 20, 8, 40, tzinfo=KST)
            _write_ready_pipeline(root, now)
            status_path = root / "tmp" / "linux_pipeline_morning.last.json"
            status = json.loads(status_path.read_text(encoding="utf-8"))
            status.update(
                {
                    "ok": False,
                    "status": "failed",
                    "failed_stage": "public_web_build",
                    "error": "stage failed: public_web_build exit_code=1",
                }
            )
            status["stages"]["public_web_build"] = {"exit_code": 1}
            status["stages"].pop("public_release_receipt_write")
            status_path.write_text(json.dumps(status), encoding="utf-8")

            ready, reason, selected = scheduler_module._trading_data_success(
                status_path,
                root / "cache" / "latest_scan.json",
                now=now,
                max_age_minutes=240,
            )

            self.assertTrue(ready, reason)
            self.assertIn("public site stage failed", reason)
            self.assertEqual(selected["failed_stage"], "public_web_build")

    def test_trading_data_gate_rejects_data_pipeline_failure(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            now = datetime(2026, 7, 20, 8, 40, tzinfo=KST)
            _write_ready_pipeline(root, now)
            status_path = root / "tmp" / "linux_pipeline_morning.last.json"
            status = json.loads(status_path.read_text(encoding="utf-8"))
            status.update(
                {
                    "ok": False,
                    "status": "failed",
                    "failed_stage": "rest_anomaly_core",
                    "error": "stage failed: rest_anomaly_core exit_code=1",
                }
            )
            status["stages"]["rest_anomaly_core"] = {"exit_code": 1}
            status_path.write_text(json.dumps(status), encoding="utf-8")

            ready, reason, _ = scheduler_module._trading_data_success(
                status_path,
                root / "cache" / "latest_scan.json",
                now=now,
                max_age_minutes=240,
            )

            self.assertFalse(ready)
            self.assertIn("did not reach the trading-data checkpoint", reason)

    def test_trading_data_checkpoint_does_not_expire_while_runtime_owns_row_freshness(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            morning = datetime(2026, 7, 20, 7, 58, tzinfo=KST)
            now = datetime(2026, 7, 20, 14, 0, tzinfo=KST)
            _write_ready_pipeline(root, morning, active_codes=["000001", "000002"])
            scan_path = root / "cache" / "latest_scan.json"
            status_path = root / "tmp" / "linux_pipeline_morning.last.json"
            original = scan_path.read_bytes()
            partial_path = scan_path.with_name("latest_scan_partial.json")
            # The existing runtime owns this subset; it must not rewrite or
            # replace the complete morning evidence to keep monitoring ready.
            partial_path.write_text(json.dumps({
                "scanned_at": (now - timedelta(minutes=2)).isoformat(),
                "items": [{"code": "000001", "scanned_at": (now - timedelta(minutes=2)).isoformat()}],
            }), encoding="utf-8")
            ready, reason, _ = scheduler_module._trading_data_success(
                status_path, scan_path, now=now, max_age_minutes=240,
            )
            self.assertTrue(ready, reason)
            self.assertIn("same-session trading-data checkpoint", reason)
            self.assertEqual(scan_path.read_bytes(), original)
            self.assertFalse(scheduler_module._pipeline_success(
                status_path, scan_path, now=now, max_age_minutes=240,
            )[0])
            # The checkpoint does not assert fresh candidates or consume their
            # mutable file. Missing partial data still blocks at the engine's
            # existing per-row freshness gate, not by erasing daily readiness.
            partial_path.unlink()
            self.assertTrue(scheduler_module._trading_data_success(
                status_path, scan_path, now=now, max_age_minutes=240,
            )[0])

    def test_trading_checkpoint_rejects_wrong_session_future_and_incomplete_full_scan(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            morning = datetime(2026, 7, 20, 7, 58, tzinfo=KST)
            now = datetime(2026, 7, 20, 14, 0, tzinfo=KST)
            for change in ("prior_scan", "future_scan", "future_receipt", "missing_member", "failed_stage", "bad_anomaly"):
                with self.subTest(change=change):
                    _write_ready_pipeline(root, morning, active_codes=["000001", "000002"])
                    scan_path = root / "cache" / "latest_scan.json"
                    status_path = root / "tmp" / "linux_pipeline_morning.last.json"
                    scan = json.loads(scan_path.read_text(encoding="utf-8"))
                    status = json.loads(status_path.read_text(encoding="utf-8"))
                    if change == "prior_scan":
                        scan["scanned_at"] = (morning - timedelta(days=1)).isoformat()
                    elif change == "future_scan":
                        scan["scanned_at"] = (now + timedelta(minutes=1)).isoformat()
                    elif change == "future_receipt":
                        status["finished_at"] = (now + timedelta(minutes=1)).isoformat()
                    elif change == "missing_member":
                        scan["items"].pop()
                    elif change == "failed_stage":
                        status["stages"]["rest_scan_core"]["exit_code"] = 1
                    else:
                        (root / "cache" / "anomaly_scoring_latest.json").write_text("{}", encoding="utf-8")
                    scan_path.write_text(json.dumps(scan), encoding="utf-8")
                    status_path.write_text(json.dumps(status), encoding="utf-8")
                    self.assertFalse(scheduler_module._trading_data_success(
                        status_path, scan_path, now=now, max_age_minutes=240,
                    )[0])

    def test_trading_data_gate_accepts_fresh_intraday_scan_after_pipeline_age(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            pipeline_finished_at = datetime(2026, 7, 20, 6, 42, tzinfo=KST)
            now = datetime(2026, 7, 20, 11, 15, tzinfo=KST)
            _write_ready_pipeline(root, pipeline_finished_at)
            scan_path = root / "cache" / "latest_scan.json"
            scan = json.loads(scan_path.read_text(encoding="utf-8"))
            scan["scanned_at"] = (now - timedelta(minutes=24)).isoformat()
            scan_path.write_text(json.dumps(scan), encoding="utf-8")
            status_path = root / "tmp" / "linux_pipeline_morning.last.json"

            ready, reason, _ = scheduler_module._trading_data_success(
                status_path,
                scan_path,
                now=now,
                max_age_minutes=240,
            )

            self.assertTrue(ready, reason)
            self.assertIn("same-session trading-data checkpoint", reason)
            self.assertFalse(
                scheduler_module._pipeline_success(
                    status_path,
                    scan_path,
                    now=now,
                    max_age_minutes=240,
                )[0]
            )

    def test_trading_data_gate_rejects_fresh_scan_after_prior_session_pipeline(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            pipeline_finished_at = datetime(2026, 7, 19, 18, 0, tzinfo=KST)
            now = datetime(2026, 7, 20, 11, 15, tzinfo=KST)
            _write_ready_pipeline(root, pipeline_finished_at)
            scan_path = root / "cache" / "latest_scan.json"
            scan = json.loads(scan_path.read_text(encoding="utf-8"))
            scan["scanned_at"] = (now - timedelta(minutes=10)).isoformat()
            scan_path.write_text(json.dumps(scan), encoding="utf-8")

            ready, reason, _ = scheduler_module._trading_data_success(
                root / "tmp" / "linux_pipeline_morning.last.json",
                scan_path,
                now=now,
                max_age_minutes=240,
            )

            self.assertFalse(ready)
            self.assertIn("not from today's KST run", reason)

    def test_publishing_reuses_only_completed_fresh_trading_data(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            now = datetime(2026, 7, 20, 8, 40, tzinfo=KST)
            _write_ready_pipeline(root, now)
            path = root / "tmp" / "linux_pipeline_morning.last.json"
            status = json.loads(path.read_text(encoding="utf-8"))
            status.update(ok=False, status="running", current_stage="public_web_build")
            status.pop("finished_at")
            status["stages"]["longterm_research"]["finished_at"] = (now - timedelta(minutes=2)).isoformat()
            for public_stage in (
                "public_web_build", "public_dist_quarantine", "public_dist_seal",
                "public_deploy_verification",
            ):
                with self.subTest(public_stage=public_stage):
                    status["current_stage"] = public_stage
                    path.write_text(json.dumps(status), encoding="utf-8")
                    ready, reason, selected = scheduler_module._trading_data_success(
                        path, root / "cache" / "latest_scan.json", now=now, max_age_minutes=240
                    )
                    self.assertTrue(ready, reason)
                    self.assertEqual(selected["status"], "running")
                    self.assertNotIn("finished_at", selected)
                    self.assertFalse(scheduler_module._pipeline_success(
                        path, root / "cache" / "latest_scan.json", now=now, max_age_minutes=240
                    )[0])
            for stage, finish, exit_code in (
                ("rest_anomaly_core", now.isoformat(), 0),
                ("public_dist_seal", None, 0),
                ("public_web_build", (now + timedelta(minutes=5)).isoformat(), 0),
                ("public_web_build", (now - timedelta(days=1)).isoformat(), 0),
                ("public_web_build", now.isoformat(), 1),
            ):
                with self.subTest(stage=stage, finish=finish, exit_code=exit_code):
                    status["current_stage"] = stage
                    status["stages"]["longterm_research"]["finished_at"] = finish
                    status["stages"]["rest_anomaly_core"]["exit_code"] = exit_code
                    path.write_text(json.dumps(status), encoding="utf-8")
                    self.assertFalse(scheduler_module._trading_data_success(
                        path, root / "cache" / "latest_scan.json", now=now, max_age_minutes=240
                    )[0])

    def test_pipeline_gate_accepts_verified_cache_only_revalidation(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            now = datetime(2026, 7, 20, 8, 40, tzinfo=KST)
            codes = ["000001", "000002"]
            _write_ready_pipeline(root, now, active_codes=codes)
            status_path = root / "tmp" / "linux_pipeline_morning.last.json"
            status = json.loads(status_path.read_text(encoding="utf-8"))
            status["stages"] = {
                name: {"exit_code": 0}
                for name in (
                    "public_release_receipt_source_verify",
                    "public_source_quality",
                    "public_web_build",
                    "public_release_receipt_dist_verify",
                )
            }
            status["cache_only_contract"] = {
                "external_market_data_calls": 0,
                "collection_stages_skipped": [
                    "rest_daily_core",
                    "rest_scan_core",
                    "rest_anomaly_core",
                    "longterm_research",
                    "public_static_export",
                ],
                "universe_count": len(codes),
                "universe_fingerprint": hashlib.sha256(
                    "\n".join(sorted(codes)).encode("ascii")
                ).hexdigest(),
            }
            status_path.write_text(json.dumps(status), encoding="utf-8")

            ready, reason, _ = scheduler_module._pipeline_success(
                status_path,
                root / "cache" / "latest_scan.json",
                now=now,
                max_age_minutes=240,
            )

            self.assertTrue(ready, reason)

    def test_cache_only_trading_data_gate_accepts_public_site_failures(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            now = datetime(2026, 7, 20, 8, 40, tzinfo=KST)
            codes = ["000001", "000002"]
            _write_ready_pipeline(root, now, active_codes=codes)
            status_path = root / "tmp" / "linux_pipeline_morning.last.json"
            baseline = json.loads(status_path.read_text(encoding="utf-8"))
            baseline["cache_only_contract"] = {
                "external_market_data_calls": 0,
                "collection_stages_skipped": [
                    "rest_daily_core",
                    "rest_scan_core",
                    "rest_anomaly_core",
                    "longterm_research",
                    "public_static_export",
                ],
                "universe_count": len(codes),
                "universe_fingerprint": hashlib.sha256(
                    "\n".join(sorted(codes)).encode("ascii")
                ).hexdigest(),
            }

            for failed_stage in (
                "public_static_export",
                "public_source_quality",
                "public_release_receipt_source_verify",
                "public_release_receipt_write",
                "public_web_build",
                "public_bundle_quality",
                "public_release_receipt_dist_verify",
                "public_smoke",
                "public_deploy",
            ):
                with self.subTest(failed_stage=failed_stage):
                    status = json.loads(json.dumps(baseline))
                    status.update(
                        {
                            "ok": False,
                            "status": "failed",
                            "failed_stage": failed_stage,
                            "error": f"stage failed: {failed_stage} exit_code=1",
                        }
                    )
                    status["stages"][failed_stage] = {"exit_code": 1}
                    status_path.write_text(json.dumps(status), encoding="utf-8")

                    ready, reason, selected = (
                        scheduler_module._trading_data_success(
                            status_path,
                            root / "cache" / "latest_scan.json",
                            now=now,
                            max_age_minutes=240,
                        )
                    )

                    self.assertTrue(ready, reason)
                    self.assertIn("public site stage failed", reason)
                    self.assertEqual(selected["failed_stage"], failed_stage)

                    public_ready, _, _ = scheduler_module._pipeline_success(
                        status_path,
                        root / "cache" / "latest_scan.json",
                        now=now,
                        max_age_minutes=240,
                    )
                    self.assertFalse(public_ready)

    def test_cache_only_trading_data_gate_rejects_collection_failures(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            now = datetime(2026, 7, 20, 8, 40, tzinfo=KST)
            codes = ["000001", "000002"]
            _write_ready_pipeline(root, now, active_codes=codes)
            status_path = root / "tmp" / "linux_pipeline_morning.last.json"
            baseline = json.loads(status_path.read_text(encoding="utf-8"))
            baseline["cache_only_contract"] = {
                "external_market_data_calls": 0,
                "collection_stages_skipped": [
                    "rest_daily_core",
                    "rest_scan_core",
                    "rest_anomaly_core",
                    "longterm_research",
                    "public_static_export",
                ],
                "universe_count": len(codes),
                "universe_fingerprint": hashlib.sha256(
                    "\n".join(sorted(codes)).encode("ascii")
                ).hexdigest(),
            }

            for failed_stage in (
                "rest_daily_core",
                "rest_scan_core",
                "rest_anomaly_core",
                "longterm_research",
            ):
                with self.subTest(failed_stage=failed_stage):
                    status = json.loads(json.dumps(baseline))
                    status.update(
                        {
                            "ok": False,
                            "status": "failed",
                            "failed_stage": failed_stage,
                            "error": f"stage failed: {failed_stage} exit_code=1",
                        }
                    )
                    status["stages"][failed_stage] = {"exit_code": 1}
                    status_path.write_text(json.dumps(status), encoding="utf-8")

                    ready, reason, _ = scheduler_module._trading_data_success(
                        status_path,
                        root / "cache" / "latest_scan.json",
                        now=now,
                        max_age_minutes=240,
                    )

                    self.assertFalse(ready)
                    self.assertIn("did not reach the trading-data checkpoint", reason)

    def test_pipeline_gate_requires_matching_v2_anomaly_artifacts(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            now = datetime(2026, 7, 20, 8, 40, tzinfo=KST)
            _write_ready_pipeline(root, now)
            (root / "cache" / "anomaly_scoring_latest.json").unlink()

            ready, reason, _ = scheduler_module._pipeline_success(
                root / "tmp" / "linux_pipeline_morning.last.json",
                root / "cache" / "latest_scan.json",
                now=now,
                max_age_minutes=240,
            )

            self.assertFalse(ready)
            self.assertIn("anomaly scoring snapshot is missing", reason)

    def test_pipeline_gate_reuses_friday_anomaly_receipt_before_monday_open(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            friday = datetime(2026, 7, 10, 18, 0, tzinfo=KST)
            monday = datetime(2026, 7, 13, 8, 40, tzinfo=KST)
            _write_ready_pipeline(root, friday)
            status_path = root / "tmp" / "linux_pipeline_morning.last.json"
            status = json.loads(status_path.read_text(encoding="utf-8"))
            status["finished_at"] = monday.isoformat()
            status_path.write_text(json.dumps(status), encoding="utf-8")
            scan_path = root / "cache" / "latest_scan.json"
            scan = json.loads(scan_path.read_text(encoding="utf-8"))
            scan["scanned_at"] = monday.isoformat()
            scan_path.write_text(json.dumps(scan), encoding="utf-8")

            ready, reason, _ = scheduler_module._pipeline_success(
                status_path,
                scan_path,
                now=monday,
                max_age_minutes=240,
            )

            self.assertTrue(ready, reason)
            receipt = json.loads(
                (root / "cache" / "premarket_data_ready.json").read_text(encoding="utf-8")
            )
            self.assertEqual(receipt["as_of_date"], "2026-07-10")

    def test_pipeline_gate_rejects_tampered_anomaly_after_receipt(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            now = datetime(2026, 7, 20, 8, 40, tzinfo=KST)
            _write_ready_pipeline(root, now)
            scoring_path = root / "cache" / "anomaly_scoring_latest.json"
            scoring = json.loads(scoring_path.read_text(encoding="utf-8"))
            scoring["rows"][0]["anomaly_risk_score"] = 99.0
            scoring_path.write_text(json.dumps(scoring), encoding="utf-8")

            ready, reason, _ = scheduler_module._pipeline_success(
                root / "tmp" / "linux_pipeline_morning.last.json",
                root / "cache" / "latest_scan.json",
                now=now,
                max_age_minutes=240,
            )

            self.assertFalse(ready)
            self.assertIn("premarket data receipt mismatch: scoring_sha256", reason)

    def test_pipeline_gate_rejects_same_count_different_canonical_membership(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            now = datetime(2026, 7, 20, 8, 40, tzinfo=KST)
            _write_ready_pipeline(
                root,
                now,
                active_codes=["000001", "000002", "000003"],
            )
            canonical_path = (
                root / "public-web" / "public" / "data" / "scan-snapshot.json"
            )
            canonical_path.write_text(
                json.dumps(
                    {
                        "rows": [
                            {"code": "000001"},
                            {"code": "000002"},
                            {"code": "000004"},
                        ]
                    }
                ),
                encoding="utf-8",
            )

            ready, reason, _ = scheduler_module._pipeline_success(
                root / "tmp" / "linux_pipeline_morning.last.json",
                root / "cache" / "latest_scan.json",
                now=now,
                max_age_minutes=240,
            )

            self.assertFalse(ready)
            self.assertIn("exact active tradable-core membership", reason)

    def test_pipeline_gate_rejects_corrupt_v2_anomaly_schema(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            now = datetime(2026, 7, 20, 8, 40, tzinfo=KST)
            _write_ready_pipeline(root, now)
            summary_path = root / "cache" / "public_anomaly_summary.json"
            summary = json.loads(summary_path.read_text(encoding="utf-8"))
            summary["risk_pressure"][0].pop("short_component_status")
            summary_path.write_text(json.dumps(summary), encoding="utf-8")

            ready, reason, _ = scheduler_module._pipeline_success(
                root / "tmp" / "linux_pipeline_morning.last.json",
                root / "cache" / "latest_scan.json",
                now=now,
                max_age_minutes=240,
            )

            self.assertFalse(ready)
            self.assertIn("anomaly artifact schema validation failed", reason)
            self.assertIn("short_component_status", reason)

    def test_pipeline_gate_rejects_corrupt_private_scoring_schema(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            now = datetime(2026, 7, 20, 8, 40, tzinfo=KST)
            _write_ready_pipeline(root, now)
            scoring_path = root / "cache" / "anomaly_scoring_latest.json"
            scoring = json.loads(scoring_path.read_text(encoding="utf-8"))
            scoring["rows"][0]["history"] = "not-a-list"
            scoring_path.write_text(json.dumps(scoring), encoding="utf-8")

            ready, reason, _ = scheduler_module._pipeline_success(
                root / "tmp" / "linux_pipeline_morning.last.json",
                root / "cache" / "latest_scan.json",
                now=now,
                max_age_minutes=240,
            )

            self.assertFalse(ready)
            self.assertIn("anomaly artifact schema validation failed", reason)
            self.assertIn("history must be a list", reason)

    def test_autotrade_stays_blocked_without_explicit_live_confirmation(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            now = datetime(2026, 7, 20, 9, 0, tzinfo=KST)
            _write_ready_pipeline(root, now)
            args = _args(root)
            scheduler = scheduler_module.LinuxAutotradeScheduler(args)
            env = {
                "KIWOM_LINUX_AUTOTRADE_ENABLED": "1",
                "KIWOM_LINUX_AUTOTRADE_CONFIRM_LIVE": "0",
            }
            with mock.patch.dict(os.environ, env, clear=False), mock.patch.object(
                scheduler_module, "_http_json", side_effect=AssertionError("API must not be called")
            ):
                scheduler._autotrade_tick(now)
            self.assertEqual(scheduler.runtime_status["last_autotrade"]["action"], "blocked_by_confirmation")

    def test_autotrade_pause_file_blocks_gateway_reconnect_and_state_reads(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            now = datetime(2026, 7, 20, 9, 0, tzinfo=KST)
            _write_ready_pipeline(root, now)
            scheduler = scheduler_module.LinuxAutotradeScheduler(_args(root))
            scheduler.pause_path.parent.mkdir(parents=True, exist_ok=True)
            scheduler.pause_path.write_text("maintenance\n", encoding="utf-8")

            with mock.patch.dict(
                os.environ,
                {
                    "KIWOM_LINUX_AUTOTRADE_ENABLED": "1",
                    "KIWOM_LINUX_AUTOTRADE_CONFIRM_LIVE": "1",
                },
                clear=False,
            ), mock.patch.object(
                scheduler_module,
                "_http_json",
                side_effect=AssertionError("paused scheduler must not call private API"),
            ):
                scheduler._autotrade_tick(now)

            self.assertEqual(scheduler.runtime_status["last_autotrade"]["action"], "paused")

    def test_public_pipeline_failure_does_not_block_private_account_readiness(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            first = datetime(2026, 7, 20, 9, 0, tzinfo=KST)
            second = first + timedelta(seconds=30)
            scheduler = scheduler_module.LinuxAutotradeScheduler(_args(root))
            calls: list[str] = []

            def fake_http(method: str, url: str, *, payload=None, timeout_seconds=30.0):
                route = url.removeprefix("http://trading-api:8200/")
                calls.append(f"{method} {route}")
                if url.endswith("/health"):
                    return {"ok": True}
                if url.endswith("/api/gateway/status"):
                    return {
                        "data": {
                            "connected": True,
                            "account_resolved": True,
                            "financial_snapshot_ready": True,
                            "live_orders_enabled": True,
                            "capabilities": {"buy_submit": True},
                        }
                    }
                if url.endswith("/api/account/refresh"):
                    return _ready_account_refresh()
                if url.endswith("/api/autotrade/control-state"):
                    return {"data": {"is_engine_active": False}}
                if url.endswith("/api/autotrade/start"):
                    return {"data": {"engine_state": "STARTING"}}
                raise AssertionError(url)

            env = {
                "KIWOM_LINUX_AUTOTRADE_ENABLED": "1",
                "KIWOM_LINUX_AUTOTRADE_CONFIRM_LIVE": "1",
            }
            with mock.patch.dict(os.environ, env, clear=False), mock.patch.object(
                scheduler_module, "_http_json", side_effect=fake_http
            ):
                scheduler._autotrade_tick(first)

                self.assertEqual(
                    scheduler.runtime_status["last_account_refresh"]["action"],
                    "refreshed",
                )
                self.assertEqual(
                    scheduler.runtime_status["last_autotrade"]["action"],
                    "blocked_by_pipeline",
                )
                self.assertEqual(
                    scheduler.runtime_status["last_autotrade"][
                        "account_refresh_action"
                    ],
                    "refreshed",
                )
                self.assertEqual(
                    calls,
                    [
                        "GET health",
                        "GET api/gateway/status",
                        "GET api/autotrade/control-state",
                        "POST api/account/refresh",
                    ],
                )

                _write_ready_pipeline(root, second)
                scheduler._autotrade_tick(second)

            self.assertEqual(scheduler.runtime_status["last_autotrade"]["action"], "started")
            self.assertEqual(
                scheduler.runtime_status["last_account_refresh"]["action"],
                "already_done",
            )
            self.assertEqual(
                calls[4:],
                [
                    "GET health",
                    "GET api/gateway/status",
                    "GET api/autotrade/control-state",
                    "POST api/autotrade/start",
                ],
            )

    def test_active_engine_recovers_account_read_error_without_restart_or_order(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            now = datetime(2026, 9, 8, 10, 0, tzinfo=KST)
            scheduler = scheduler_module.LinuxAutotradeScheduler(_args(root))
            calls = []

            def fake_http(method, url, *, payload=None, timeout_seconds=30.0):
                route = url.removeprefix('http://trading-api:8200/')
                calls.append((method, route, timeout_seconds))
                if route == 'health':
                    return {'ok': True}
                if route == 'api/gateway/status':
                    return {'data': {'connected': True, 'account_resolved': True,
                                     'financial_snapshot_ready': False,
                                     'last_gateway_error': 'history timed out'}}
                if route == 'api/autotrade/control-state':
                    return {'data': {'is_engine_active': True, 'engine_state': 'RUNNING',
                                     'new_buys_paused': True,
                                     'new_buys_paused_reason': 'operator_review'}}
                if route == 'api/account/prepare':
                    return {'data': _ready_account_refresh()['data'] | {
                        'prepare_completed': True, 'account_queries_complete': True,
                    }}
                raise AssertionError(f'unexpected runtime mutation: {method} {route}')

            with mock.patch.dict(os.environ, {
                'KIWOM_LINUX_AUTOTRADE_ENABLED': '1',
                'KIWOM_LINUX_AUTOTRADE_CONFIRM_LIVE': '1',
            }), mock.patch.object(scheduler_module, '_http_json', side_effect=fake_http):
                scheduler._autotrade_tick(now)

            self.assertEqual(scheduler.runtime_status['last_autotrade']['action'], 'already_active')
            self.assertEqual(scheduler.runtime_status['last_account_refresh']['action'], 'refreshed')
            recovery = [call for call in calls if call[0] == 'POST']
            self.assertEqual(len(recovery), 1)
            self.assertEqual(recovery[0][1], 'api/account/prepare')
            self.assertLessEqual(recovery[0][2], 60)

            calls.clear()
            scheduler.runtime_status['last_account_refresh'] = {
                'action': 'failed', 'at': now.isoformat(), 'reason': 'read timeout',
            }
            with mock.patch.dict(os.environ, {
                'KIWOM_LINUX_AUTOTRADE_ENABLED': '1',
                'KIWOM_LINUX_AUTOTRADE_CONFIRM_LIVE': '1',
            }), mock.patch.object(scheduler_module, '_http_json', side_effect=fake_http):
                scheduler._autotrade_tick(now + timedelta(seconds=1))
            self.assertEqual(scheduler.runtime_status['last_account_refresh']['action'], 'retry_wait')
            self.assertFalse(any(method == 'POST' for method, _, _ in calls))

    def test_active_engine_is_observed_while_public_pipeline_is_not_ready(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            now = datetime(2026, 7, 20, 9, 0, tzinfo=KST)
            scheduler = scheduler_module.LinuxAutotradeScheduler(_args(root))
            calls: list[str] = []
            pause_payloads: list[dict] = []

            def fake_http(method: str, url: str, *, payload=None, timeout_seconds=30.0):
                route = url.removeprefix("http://trading-api:8200/")
                calls.append(f"{method} {route}")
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
                    return {
                        "data": {
                            "is_engine_active": True,
                            "engine_state": "RUNNING",
                            "new_buys_paused": False,
                        }
                    }
                if url.endswith("/api/autotrade/new-buys-pause"):
                    pause_payloads.append(dict(payload or {}))
                    return {"data": {"new_buys_paused": True}}
                if url.endswith("/api/autotrade/state"):
                    raise TimeoutError("full autotrade state is too expensive")
                raise AssertionError(url)

            with mock.patch.dict(
                os.environ,
                {
                    "KIWOM_LINUX_AUTOTRADE_ENABLED": "1",
                    "KIWOM_LINUX_AUTOTRADE_CONFIRM_LIVE": "1",
                },
                clear=False,
            ), mock.patch.object(
                scheduler_module, "_http_json", side_effect=fake_http
            ):
                scheduler._autotrade_tick(now)

            self.assertEqual(
                scheduler.runtime_status["last_autotrade"]["action"],
                "already_active",
            )
            self.assertFalse(
                scheduler.runtime_status["last_autotrade"]["trading_data_ready"]
            )
            self.assertEqual(
                calls,
                [
                    "GET health",
                    "GET api/gateway/status",
                    "GET api/autotrade/control-state",
                    "POST api/autotrade/new-buys-pause",
                ],
            )
            self.assertEqual(
                pause_payloads,
                [
                    {
                        "enabled": True,
                        "reason": "public_trading_data_not_ready",
                        "source": "linux_autotrade_scheduler",
                    }
                ],
            )

    def test_active_engine_releases_only_scheduler_owned_pipeline_pause_when_ready(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            now = datetime(2026, 7, 20, 9, 0, tzinfo=KST)
            _write_ready_pipeline(root, now)
            scheduler = scheduler_module.LinuxAutotradeScheduler(_args(root))
            pause_payloads: list[dict] = []

            def fake_http(method: str, url: str, *, payload=None, timeout_seconds=30.0):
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
                    return {
                        "data": {
                            "is_engine_active": True,
                            "engine_state": "RUNNING",
                            "new_buys_paused": True,
                            "new_buys_paused_reason": "public_trading_data_not_ready",
                            "new_buys_paused_updated_by": "linux_autotrade_scheduler",
                        }
                    }
                if url.endswith("/api/autotrade/new-buys-pause"):
                    pause_payloads.append(dict(payload or {}))
                    return {"data": {"new_buys_paused": False}}
                raise AssertionError(url)

            with mock.patch.dict(
                os.environ,
                {
                    "KIWOM_LINUX_AUTOTRADE_ENABLED": "1",
                    "KIWOM_LINUX_AUTOTRADE_CONFIRM_LIVE": "1",
                },
                clear=False,
            ), mock.patch.object(
                scheduler_module, "_http_json", side_effect=fake_http
            ):
                scheduler._autotrade_tick(now)

            self.assertEqual(
                pause_payloads,
                [
                    {
                        "enabled": False,
                        "reason": "public_trading_data_restored",
                        "source": "linux_autotrade_scheduler",
                    }
                ],
            )

    def test_public_web_build_failure_does_not_block_engine_when_trading_data_is_ready(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            now = datetime(2026, 7, 20, 9, 0, tzinfo=KST)
            _write_ready_pipeline(root, now)
            status_path = root / "tmp" / "linux_pipeline_morning.last.json"
            status = json.loads(status_path.read_text(encoding="utf-8"))
            status.update(
                {
                    "ok": False,
                    "status": "failed",
                    "failed_stage": "public_web_build",
                    "error": "stage failed: public_web_build exit_code=1",
                }
            )
            status["stages"]["public_web_build"] = {"exit_code": 1}
            status_path.write_text(json.dumps(status), encoding="utf-8")
            scheduler = scheduler_module.LinuxAutotradeScheduler(_args(root))
            calls: list[str] = []

            def fake_http(method: str, url: str, *, payload=None, timeout_seconds=30.0):
                route = url.removeprefix("http://trading-api:8200/")
                calls.append(f"{method} {route}")
                if url.endswith("/health"):
                    return {"ok": True}
                if url.endswith("/api/gateway/status"):
                    return {
                        "data": {
                            "connected": True,
                            "account_resolved": True,
                            "financial_snapshot_ready": True,
                            "live_orders_enabled": True,
                            "capabilities": {"buy_submit": True},
                        }
                    }
                if url.endswith("/api/autotrade/control-state"):
                    return {"data": {"is_engine_active": False}}
                if url.endswith("/api/account/refresh"):
                    return _ready_account_refresh()
                if url.endswith("/api/autotrade/start"):
                    return {"data": {"engine_state": "STARTING"}}
                raise AssertionError(url)

            with mock.patch.dict(
                os.environ,
                {
                    "KIWOM_LINUX_AUTOTRADE_ENABLED": "1",
                    "KIWOM_LINUX_AUTOTRADE_CONFIRM_LIVE": "1",
                },
                clear=False,
            ), mock.patch.object(
                scheduler_module,
                "_http_json",
                side_effect=fake_http,
            ):
                scheduler._autotrade_tick(now)

            self.assertEqual(
                scheduler.runtime_status["last_account_refresh"]["action"],
                "refreshed",
            )
            self.assertEqual(
                scheduler.runtime_status["last_autotrade"]["action"],
                "started",
            )
            self.assertEqual(
                scheduler.runtime_status["last_autotrade"][
                    "public_pipeline_failed_stage"
                ],
                "public_web_build",
            )
            self.assertIn(
                "public site stage failed",
                scheduler.runtime_status["last_autotrade"][
                    "trading_data_readiness"
                ],
            )
            self.assertEqual(calls[-1], "POST api/autotrade/start")

    def test_autotrade_starts_only_after_pipeline_and_live_capability_are_ready(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            now = datetime(2026, 7, 20, 9, 0, tzinfo=KST)
            _write_ready_pipeline(root, now)
            args = _args(root)
            scheduler = scheduler_module.LinuxAutotradeScheduler(args)
            calls: list[tuple[str, str, dict | None, float]] = []

            def fake_http(method: str, url: str, *, payload=None, timeout_seconds=30.0):
                calls.append((method, url, payload, timeout_seconds))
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
                    return {"data": {"engine_state": "STARTING"}}
                raise AssertionError(url)

            env = {
                "KIWOM_LINUX_AUTOTRADE_ENABLED": "1",
                "KIWOM_LINUX_AUTOTRADE_CONFIRM_LIVE": "1",
            }
            with mock.patch.dict(os.environ, env, clear=False), mock.patch.object(
                scheduler_module, "_http_json", side_effect=fake_http
            ):
                scheduler._autotrade_tick(now)
            self.assertEqual(scheduler.runtime_status["last_autotrade"]["action"], "started")
            self.assertEqual([item[0] for item in calls], ["GET", "GET", "GET", "POST", "POST"])
            self.assertTrue(calls[1][1].endswith("/api/gateway/status"))
            self.assertTrue(calls[2][1].endswith("/api/autotrade/control-state"))
            self.assertTrue(calls[3][1].endswith("/api/account/refresh"))
            self.assertTrue(calls[-1][2]["confirm_live"])
            self.assertEqual(calls[-1][3], scheduler_module.DEFAULT_AUTOTRADE_START_TIMEOUT_SECONDS)

    def test_autotrade_start_timeout_can_cover_a_slow_full_scan(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            now = datetime(2026, 7, 20, 9, 0, tzinfo=KST)
            _write_ready_pipeline(root, now)
            scheduler = scheduler_module.LinuxAutotradeScheduler(_args(root))
            observed_timeout = None

            def fake_http(method: str, url: str, *, payload=None, timeout_seconds=30.0):
                nonlocal observed_timeout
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
                    observed_timeout = timeout_seconds
                    return {"data": {"engine_state": "STARTING"}}
                raise AssertionError(url)

            with mock.patch.dict(
                os.environ,
                {
                    "KIWOM_LINUX_AUTOTRADE_ENABLED": "1",
                    "KIWOM_LINUX_AUTOTRADE_CONFIRM_LIVE": "1",
                    "KIWOM_LINUX_AUTOTRADE_START_TIMEOUT_SECONDS": "4200",
                },
                clear=False,
            ), mock.patch.object(scheduler_module, "_http_json", side_effect=fake_http):
                scheduler._autotrade_tick(now)

            self.assertEqual(observed_timeout, 4200.0)

    def test_autotrade_reads_separate_gateway_status_when_state_omits_gateway(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            now = datetime(2026, 7, 20, 9, 0, tzinfo=KST)
            _write_ready_pipeline(root, now)
            scheduler = scheduler_module.LinuxAutotradeScheduler(_args(root))
            calls: list[tuple[str, str]] = []
            gateway_checks = 0

            def fake_http(method: str, url: str, *, payload=None, timeout_seconds=30.0):
                nonlocal gateway_checks
                calls.append((method, url))
                if url.endswith("/health"):
                    return {"ok": True}
                if url.endswith("/api/autotrade/control-state"):
                    return {"data": {"is_engine_active": False}}
                if url.endswith("/api/gateway/status"):
                    gateway_checks += 1
                    return {
                        "data": {
                            "connected": gateway_checks > 1,
                            "live_orders_enabled": True,
                            "capabilities": {"buy_submit": True},
                        }
                    }
                if url.endswith("/api/account/connect"):
                    return {"data": {"connected": True}}
                if url.endswith("/api/account/refresh"):
                    return _ready_account_refresh()
                if url.endswith("/api/autotrade/start"):
                    return {"data": {"engine_state": "STARTING"}}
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
                [url.removeprefix("http://trading-api:8200/") for _, url in calls],
                [
                    "health",
                    "api/gateway/status",
                    "api/account/connect",
                    "api/gateway/status",
                    "api/autotrade/control-state",
                    "api/account/refresh",
                    "api/autotrade/start",
                ],
            )

    def test_autotrade_rechecks_pause_after_gateway_reconnect_before_state(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            now = datetime(2026, 7, 20, 9, 0, tzinfo=KST)
            _write_ready_pipeline(root, now)
            scheduler = scheduler_module.LinuxAutotradeScheduler(_args(root))
            calls: list[str] = []

            def fake_http(method: str, url: str, *, payload=None, timeout_seconds=30.0):
                calls.append(url)
                if url.endswith("/health"):
                    return {"ok": True}
                if url.endswith("/api/gateway/status"):
                    return {"data": {"connected": False, "capabilities": {}}}
                if url.endswith("/api/account/connect"):
                    scheduler.pause_path.parent.mkdir(parents=True, exist_ok=True)
                    scheduler.pause_path.write_text("maintenance\n", encoding="utf-8")
                    return {"data": {"connected": True}}
                if url.endswith("/api/autotrade/control-state"):
                    raise AssertionError("state must not be read after maintenance pause")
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

            self.assertEqual(scheduler.runtime_status["last_autotrade"]["action"], "paused")
            self.assertFalse(
                any(url.endswith("/api/autotrade/control-state") for url in calls)
            )

    def test_after_hours_waits_for_next_window_even_with_positions(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            now = datetime(2026, 7, 20, 16, 0, tzinfo=KST)
            _write_ready_pipeline(root, now)
            args = _args(root)
            scheduler = scheduler_module.LinuxAutotradeScheduler(args)
            calls: list[str] = []

            def fake_http(method: str, url: str, *, payload=None, timeout_seconds=30.0):
                calls.append(url)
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
                    return {
                        "data": {
                            "is_engine_active": False,
                            "positions": [{"code": "005930", "qty": 2}],
                            "pending_orders": [],
                        }
                    }
                if url.endswith("/api/account/refresh"):
                    return _ready_account_refresh()
                if url.endswith("/api/autotrade/start"):
                    return {"data": {"engine_state": "STARTING"}}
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

            self.assertEqual(
                scheduler.runtime_status["last_autotrade"]["action"],
                "outside_start_window",
            )
            self.assertEqual(calls, [])

    def test_after_hours_waits_without_private_state_request(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            now = datetime(2026, 7, 20, 16, 0, tzinfo=KST)
            _write_ready_pipeline(root, now, event="post_close")
            scheduler = scheduler_module.LinuxAutotradeScheduler(_args(root))
            calls: list[str] = []

            def fake_http(method: str, url: str, *, payload=None, timeout_seconds=30.0):
                calls.append(url)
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
                    return {
                        "data": {
                            "is_engine_active": False,
                            "live_positions_count": 3,
                            "working_live_orders_count": 0,
                        }
                    }
                if url.endswith("/api/account/refresh"):
                    return _ready_account_refresh()
                if url.endswith("/api/autotrade/start"):
                    return {"data": {"engine_state": "STARTING"}}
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

            self.assertEqual(
                scheduler.runtime_status["last_autotrade"]["action"],
                "outside_start_window",
            )
            self.assertEqual(calls, [])

    def test_scheduler_does_not_catch_up_on_first_boot_without_flag(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            args = _args(root)
            scheduler = scheduler_module.LinuxAutotradeScheduler(args)
            after_morning = scheduler.started_at.astimezone(KST).replace(hour=7, minute=0, second=0, microsecond=0)
            scheduler.started_at = after_morning
            with mock.patch.dict(os.environ, {"KIWOM_LINUX_SCHEDULER_CATCH_UP": "0"}, clear=False), mock.patch.object(
                scheduler, "_run_scheduled_pipeline", side_effect=AssertionError("unexpected catch-up")
            ):
                scheduler.run_once(after_morning)

    def test_morning_pipeline_does_not_restart_after_autotrade_start(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            args = _args(root)
            scheduler = scheduler_module.LinuxAutotradeScheduler(args)
            now = datetime(2026, 8, 13, 14, 17, tzinfo=KST)

            with mock.patch.dict(
                os.environ,
                {
                    "KIWOM_LINUX_SCHEDULER_CATCH_UP": "1",
                    "KIWOM_LINUX_EMBEDDED_TRADING_EVENTS_ENABLED": "0",
                    "KIWOM_LINUX_AUTOTRADE_ENABLED": "0",
                },
                clear=False,
            ), mock.patch.object(
                scheduler,
                "_run_scheduled_pipeline",
                side_effect=AssertionError(
                    "morning pipeline must not compete with live trading"
                ),
            ):
                scheduler.run_once(now)

    def test_startup_marker_rechecks_freshness_before_skipping_pipeline(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            now = datetime(2026, 7, 20, 8, 40, tzinfo=KST)
            args = _args(root)
            scheduler = scheduler_module.LinuxAutotradeScheduler(args)
            startup_marker = scheduler_module._marker_path(root, "startup", now)
            startup_marker.parent.mkdir(parents=True, exist_ok=True)
            startup_marker.write_text("done\n", encoding="utf-8")
            stale = now - timedelta(minutes=300)
            status_path = root / "tmp" / "linux_pipeline_startup.last.json"
            status_path.parent.mkdir(parents=True, exist_ok=True)
            status_path.write_text(
                json.dumps(
                    {
                        "ok": True,
                        "status": "ok",
                        "finished_at": stale.isoformat(),
                        "stages": {
                            name: {"exit_code": 0}
                            for name in ("rest_scan_core", "public_static_export", "public_release_receipt_write", "public_web_build", "public_bundle_quality", "public_release_receipt_dist_verify")
                        },
                    }
                ),
                encoding="utf-8",
            )
            scan_path = root / "cache" / "latest_scan.json"
            scan_path.parent.mkdir(parents=True, exist_ok=True)
            scan_path.write_text(json.dumps({"scanned_at": stale.isoformat()}), encoding="utf-8")

            self.assertTrue(scheduler._pipeline_due("startup", now))

    def test_startup_marker_skips_when_pipeline_and_scan_are_fresh(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            now = datetime(2026, 7, 20, 8, 40, tzinfo=KST)
            args = _args(root)
            scheduler = scheduler_module.LinuxAutotradeScheduler(args)
            startup_marker = scheduler_module._marker_path(root, "startup", now)
            startup_marker.parent.mkdir(parents=True, exist_ok=True)
            startup_marker.write_text("done\n", encoding="utf-8")
            _write_ready_pipeline(root, now, event="startup")

            self.assertFalse(scheduler._pipeline_due("startup", now))

    def test_public_pipeline_due_retries_site_build_failure_even_when_trading_data_is_ready(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            now = datetime(2026, 7, 20, 9, 0, tzinfo=KST)
            _write_ready_pipeline(root, now)
            status_path = root / "tmp" / "linux_pipeline_morning.last.json"
            status = json.loads(status_path.read_text(encoding="utf-8"))
            status.update(
                {
                    "ok": False,
                    "status": "failed",
                    "failed_stage": "public_web_build",
                    "error": "stage failed: public_web_build exit_code=1",
                }
            )
            status["stages"]["public_web_build"] = {"exit_code": 1}
            status_path.write_text(json.dumps(status), encoding="utf-8")
            marker = scheduler_module._marker_path(root, "morning", now)
            marker.parent.mkdir(parents=True, exist_ok=True)
            marker.write_text("done\n", encoding="utf-8")
            scheduler = scheduler_module.LinuxAutotradeScheduler(_args(root))

            private_ready, reason, _ = scheduler_module._trading_data_success(
                status_path,
                root / "cache" / "latest_scan.json",
                now=now,
                max_age_minutes=240,
            )

            self.assertTrue(private_ready, reason)
            self.assertTrue(scheduler._pipeline_due("morning", now))

    def test_running_scheduler_adopts_recovery_without_marker_or_second_pipeline(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            now = datetime(2026, 7, 20, 18, 30, tzinfo=KST)
            scheduler = scheduler_module.LinuxAutotradeScheduler(_args(root))
            scheduler.runtime_status["last_pipeline"] = {"event": "post_close", "ok": False}
            scheduler.runtime_status["ok"] = False
            _write_ready_pipeline(root, now, event="post_close")
            marker = scheduler_module._marker_path(root, "post_close", now)
            self.assertFalse(marker.exists())
            with mock.patch.object(scheduler_module, "_run_pipeline") as runner:
                self.assertIsNone(scheduler._run_scheduled_pipeline("post_close", now))
                self.assertIsNone(scheduler._run_scheduled_pipeline("post_close", now))
            runner.assert_not_called()
            self.assertTrue(marker.is_file())
            self.assertTrue(scheduler.runtime_status["last_pipeline"]["ok"])
            self.assertTrue(scheduler.runtime_status["ok"])

    def test_recovery_adoption_keeps_one_late_data_check_by_collection_start(self) -> None:
        for start_hour in (17, 19):
            with self.subTest(start_hour=start_hour), tempfile.TemporaryDirectory() as temp_dir:
                root = Path(temp_dir)
                now = datetime(2026, 7, 20, 20, 0, tzinfo=KST)
                scheduler = scheduler_module.LinuxAutotradeScheduler(_args(root))
                _write_ready_pipeline(root, now, event="post_close")
                path = scheduler._event_status_path("post_close")
                status = json.loads(path.read_text(encoding="utf-8"))
                status["started_at"] = now.replace(hour=start_hour).isoformat()
                path.write_text(json.dumps(status), encoding="utf-8")
                self.assertFalse(scheduler._pipeline_due("post_close", now))
                # Use the provider-lag predicate after adoption. The receipt's
                # artifact validity was verified above by the real validator.
                (root / "cache" / "premarket_data_ready.json").write_text(json.dumps({
                    "schema_version": 2, "status": "ready",
                    "trading_session_ready": False, "session_lag": 1,
                }), encoding="utf-8")
                self.assertEqual(scheduler_module._post_close_reconciliation_due(
                    root, now=now, reconcile_at="19:00"), start_hour < 19)

    def test_missing_marker_does_not_adopt_invalid_or_unfinished_recovery(self) -> None:
        for variant in ("stale", "failed", "running", "future", "missing_stage", "tampered"):
            with self.subTest(variant=variant), tempfile.TemporaryDirectory() as temp_dir:
                root = Path(temp_dir)
                now = datetime(2026, 7, 20, 18, 30, tzinfo=KST)
                scheduler = scheduler_module.LinuxAutotradeScheduler(_args(root))
                observed = now - timedelta(minutes=300) if variant == "stale" else now
                _write_ready_pipeline(root, observed, event="post_close")
                path = scheduler._event_status_path("post_close")
                status = json.loads(path.read_text(encoding="utf-8"))
                if variant in ("failed", "running"):
                    status.update(status=variant, ok=False)
                elif variant == "future":
                    status["finished_at"] = (now + timedelta(minutes=5)).isoformat()
                elif variant == "missing_stage":
                    status["stages"].pop("rest_daily_core")
                elif variant == "tampered":
                    (root / "cache" / "anomaly_scoring_latest.json").write_text("{}", encoding="utf-8")
                path.write_text(json.dumps(status), encoding="utf-8")
                self.assertTrue(scheduler._pipeline_due("post_close", now))
                self.assertFalse(scheduler_module._marker_path(root, "post_close", now).exists())

    def test_completed_close_does_not_recollect_when_intraday_age_expires(self) -> None:
        for variant in ("valid", "morning", "previous_day", "before_close", "failed", "tampered", "missing_stage"):
            with self.subTest(variant=variant), tempfile.TemporaryDirectory() as temp_dir:
                root = Path(temp_dir)
                now = datetime(2026, 7, 20, 23, 0, tzinfo=KST)
                collected = now.replace(hour=17)
                if variant == "previous_day":
                    collected -= timedelta(days=1)
                if variant == "before_close":
                    collected = now.replace(hour=14)
                event = "morning" if variant == "morning" else "post_close"
                _write_ready_pipeline(root, collected, event=event)
                scheduler = scheduler_module.LinuxAutotradeScheduler(_args(root))
                path = scheduler._event_status_path(event)
                status = json.loads(path.read_text(encoding="utf-8"))
                status.update(event=event, started_at=collected.isoformat())
                if variant == "failed":
                    status.update(status="failed", ok=False)
                if variant == "missing_stage":
                    status["stages"].pop("rest_daily_core")
                path.write_text(json.dumps(status), encoding="utf-8")
                if variant == "tampered":
                    (root / "cache/anomaly_scoring_latest.json").write_text("{}", encoding="utf-8")
                self.assertEqual(scheduler._pipeline_due(event, now), variant != "valid")
                # No caller outside the public close scheduler gains this reuse.
                ready, _, _ = scheduler_module._pipeline_success(
                    path, root / "cache/latest_scan.json", now=now, max_age_minutes=240)
                self.assertFalse(ready)

    def test_scheduled_marker_retries_when_pipeline_or_scan_is_stale(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            now = datetime(2026, 7, 20, 16, 20, tzinfo=KST)
            args = _args(root)
            scheduler = scheduler_module.LinuxAutotradeScheduler(args)
            marker = scheduler_module._marker_path(root, "post_close", now)
            marker.parent.mkdir(parents=True, exist_ok=True)
            marker.write_text("done\n", encoding="utf-8")
            stale = now - timedelta(minutes=300)
            status_path = root / "tmp" / "linux_pipeline_post_close.last.json"
            status_path.parent.mkdir(parents=True, exist_ok=True)
            status_path.write_text(
                json.dumps(
                    {
                        "ok": True,
                        "status": "ok",
                        "finished_at": stale.isoformat(),
                        "stages": {
                            name: {"exit_code": 0}
                            for name in ("rest_scan_core", "public_static_export", "public_release_receipt_write", "public_web_build", "public_bundle_quality", "public_release_receipt_dist_verify")
                        },
                    }
                ),
                encoding="utf-8",
            )
            scan_path = root / "cache" / "latest_scan.json"
            scan_path.parent.mkdir(parents=True, exist_ok=True)
            scan_path.write_text(json.dumps({"scanned_at": stale.isoformat()}), encoding="utf-8")

            self.assertTrue(scheduler._pipeline_due("post_close", now))

    def test_lagged_post_close_publication_waits_for_one_1900_reconcile(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            scheduler = scheduler_module.LinuxAutotradeScheduler(_args(root))
            friday = datetime(2026, 8, 7, 17, 0, tzinfo=KST)
            post_close_marker = scheduler_module._marker_path(
                root,
                "post_close",
                friday,
            )
            post_close_marker.parent.mkdir(parents=True, exist_ok=True)
            post_close_marker.write_text("published\n", encoding="utf-8")
            receipt = root / "cache" / "premarket_data_ready.json"
            receipt.parent.mkdir(parents=True, exist_ok=True)
            receipt.write_text(
                json.dumps(
                    {
                        "schema_version": 2,
                        "status": "ready",
                        "session_lag": 1,
                        "trading_session_ready": False,
                    }
                ),
                encoding="utf-8",
            )

            self.assertFalse(
                scheduler._pipeline_due(
                    "post_close",
                    friday,
                    allow_terminal_recovery=True,
                )
            )
            reconcile_at = friday.replace(hour=19)
            self.assertTrue(
                scheduler_module._post_close_reconciliation_due(
                    root,
                    now=reconcile_at,
                    reconcile_at="19:00",
                )
            )
            reconcile_marker = scheduler_module._marker_path(
                root,
                "post_close_reconcile",
                reconcile_at,
            )
            reconcile_marker.write_text("attempted\n", encoding="utf-8")
            self.assertFalse(
                scheduler_module._post_close_reconciliation_due(
                    root,
                    now=reconcile_at,
                    reconcile_at="19:00",
                )
            )

    def test_exact_post_close_receipt_needs_no_evening_reconcile(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            friday = datetime(2026, 8, 7, 19, 0, tzinfo=KST)
            marker = scheduler_module._marker_path(root, "post_close", friday)
            marker.parent.mkdir(parents=True, exist_ok=True)
            marker.write_text("published\n", encoding="utf-8")
            receipt = root / "cache" / "premarket_data_ready.json"
            receipt.parent.mkdir(parents=True, exist_ok=True)
            receipt.write_text(
                json.dumps(
                    {
                        "schema_version": 2,
                        "status": "ready",
                        "session_lag": 0,
                        "trading_session_ready": True,
                    }
                ),
                encoding="utf-8",
            )

            self.assertFalse(
                scheduler_module._post_close_reconciliation_due(
                    root,
                    now=friday,
                    reconcile_at="19:00",
                )
            )

    def test_post_close_refreshes_private_account_without_storing_payload(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            scheduler = scheduler_module.LinuxAutotradeScheduler(_args(root))
            now = datetime(2026, 7, 20, 16, 30, tzinfo=KST)
            sensitive_payload = {
                "ok": True,
                "data": {
                    "account_no": "1234567890",
                    "connected": True,
                    "server_mode": "real",
                    "auth_status": "ready",
                    "financial_snapshot_ready": True,
                    "resolved_account_no": "1234567890",
                    "account_queries_complete": True,
                    "prepare_completed": True,
                    "holdings": [{"code": "005930", "qty": 1}],
                    "orders": [{"order_no": "abc"}],
                },
            }

            def fake_http(method: str, url: str, *, payload=None, timeout_seconds=30.0):
                if url.endswith("/api/gateway/status"):
                    self.assertEqual(method, "GET")
                    return {
                        "data": {
                            "connected": True,
                            "account_resolved": True,
                            "financial_snapshot_ready": True,
                            "last_gateway_error": None,
                        }
                    }
                self.assertEqual(method, "GET" if url.endswith("/health") else "POST")
                return {"ok": True} if url.endswith("/health") else sensitive_payload

            with mock.patch.dict(os.environ, {"KIWOM_LINUX_AUTOTRADE_ENABLED": "1"}, clear=False), mock.patch.object(
                scheduler_module, "_http_json", side_effect=fake_http
            ):
                scheduler._refresh_private_account(now, pipeline_ok=True)
                scheduler._refresh_private_account(now, pipeline_ok=True)
            refresh = scheduler.runtime_status["last_account_refresh"]
            self.assertNotIn("holdings", refresh)
            self.assertNotIn("orders", refresh)
            self.assertEqual(scheduler.runtime_status["last_account_refresh"]["action"], "already_done")
            self.assertTrue(
                scheduler.runtime_status["last_account_refresh"]["gateway_revalidated"]
            )

    def test_daily_account_marker_does_not_suppress_recovery_when_gateway_is_stale(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            scheduler = scheduler_module.LinuxAutotradeScheduler(_args(root))
            now = datetime(2026, 7, 20, 16, 30, tzinfo=KST)
            marker = scheduler_module._account_refresh_marker_path(root, now)
            marker.parent.mkdir(parents=True, exist_ok=True)
            marker.write_text("prior refresh\n", encoding="utf-8")
            calls: list[tuple[str, str]] = []

            def fake_http(method: str, url: str, *, payload=None, timeout_seconds=30.0):
                calls.append((method, url))
                if url.endswith("/api/gateway/status"):
                    return {
                        "data": {
                            "connected": False,
                            "account_resolved": False,
                            "financial_snapshot_ready": False,
                            "last_gateway_error": "token expired",
                        }
                    }
                if url.endswith("/health"):
                    return {"ok": True}
                if url.endswith("/api/account/refresh"):
                    return {
                        "ok": True,
                        "data": {
                            "connected": True,
                            "server_mode": "real",
                            "auth_status": "ready",
                            "financial_snapshot_ready": True,
                            "resolved_account_no": "1234567890",
                            "account_queries_complete": True,
                            "prepare_completed": True,
                        },
                    }
                raise AssertionError(url)

            with mock.patch.dict(
                os.environ,
                {"KIWOM_LINUX_AUTOTRADE_ENABLED": "1"},
                clear=False,
            ), mock.patch.object(
                scheduler_module,
                "_http_json",
                side_effect=fake_http,
            ):
                scheduler._refresh_private_account(now, pipeline_ok=False)

            self.assertEqual(
                scheduler.runtime_status["last_account_refresh"]["action"],
                "refreshed",
            )
            self.assertIn(
                ("POST", "http://trading-api:8200/api/account/refresh"),
                calls,
            )

    def test_daily_account_marker_does_not_suppress_stale_live_sync_prepare(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            scheduler = scheduler_module.LinuxAutotradeScheduler(_args(root))
            now = datetime(2026, 7, 20, 8, 20, tzinfo=KST)
            marker = scheduler_module._account_refresh_marker_path(root, now)
            marker.parent.mkdir(parents=True, exist_ok=True)
            marker.write_text("prior refresh\n", encoding="utf-8")
            calls: list[tuple[str, str]] = []

            def fake_http(method: str, url: str, *, payload=None, timeout_seconds=30.0):
                calls.append((method, url))
                if url.endswith("/api/gateway/status"):
                    return {
                        "data": {
                            "connected": True,
                            "account_resolved": True,
                            "financial_snapshot_ready": True,
                            "last_gateway_error": None,
                        }
                    }
                if url.endswith("/api/autotrade/state"):
                    return {
                        "data": {
                            "last_live_sync_status": "OK",
                            "last_live_sync_at": "2026-07-20T08:00:00+09:00",
                        }
                    }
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
                raise AssertionError(url)

            with mock.patch.dict(
                os.environ,
                {"KIWOM_LINUX_AUTOTRADE_ENABLED": "1"},
                clear=False,
            ), mock.patch.object(
                scheduler_module,
                "_http_json",
                side_effect=fake_http,
            ):
                scheduler._refresh_private_account(
                    now,
                    pipeline_ok=False,
                    require_prepare=True,
                )

            self.assertEqual(
                scheduler.runtime_status["last_account_refresh"]["action"],
                "refreshed",
            )
            self.assertIn(
                ("POST", "http://trading-api:8200/api/account/prepare"),
                calls,
            )

    def test_daily_account_marker_requires_terminal_ok_live_sync_for_prepare(self) -> None:
        for live_sync_status in ("RESET", "SYNCING", "", "ERROR"):
            with self.subTest(live_sync_status=live_sync_status), tempfile.TemporaryDirectory() as temp_dir:
                root = Path(temp_dir)
                scheduler = scheduler_module.LinuxAutotradeScheduler(_args(root))
                now = datetime(2026, 7, 20, 8, 20, tzinfo=KST)
                marker = scheduler_module._account_refresh_marker_path(root, now)
                marker.parent.mkdir(parents=True, exist_ok=True)
                marker.write_text("prior refresh\n", encoding="utf-8")
                calls: list[tuple[str, str]] = []

                def fake_http(method: str, url: str, *, payload=None, timeout_seconds=30.0):
                    calls.append((method, url))
                    if url.endswith("/api/gateway/status"):
                        return {
                            "data": {
                                "connected": True,
                                "account_resolved": True,
                                "financial_snapshot_ready": True,
                                "last_gateway_error": None,
                            }
                        }
                    if url.endswith("/api/autotrade/state"):
                        return {
                            "data": {
                                "last_live_sync_status": live_sync_status,
                                "last_live_sync_at": "2026-07-20T08:19:00+09:00",
                            }
                        }
                    if url.endswith("/health"):
                        return {"ok": True}
                    if url.endswith("/api/account/prepare"):
                        return {
                            "data": {
                                "prepare_completed": True,
                                "connected": True,
                                "server_mode": "real",
                                "auth_status": "ready",
                                "financial_snapshot_ready": True,
                                "resolved_account_no": "1234567890",
                                "account_queries_complete": True,
                            }
                        }
                    raise AssertionError(url)

                with mock.patch.dict(
                    os.environ,
                    {"KIWOM_LINUX_AUTOTRADE_ENABLED": "1"},
                    clear=False,
                ), mock.patch.object(
                    scheduler_module,
                    "_http_json",
                    side_effect=fake_http,
                ):
                    scheduler._refresh_private_account(
                        now,
                        pipeline_ok=False,
                        require_prepare=True,
                    )

                self.assertEqual(
                    scheduler.runtime_status["last_account_refresh"]["action"],
                    "refreshed",
                )
                self.assertIn(
                    ("POST", "http://trading-api:8200/api/account/prepare"),
                    calls,
                )

    def test_daily_account_marker_reuses_recent_terminal_ok_live_sync(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            scheduler = scheduler_module.LinuxAutotradeScheduler(_args(root))
            now = datetime(2026, 7, 20, 8, 20, tzinfo=KST)
            marker = scheduler_module._account_refresh_marker_path(root, now)
            marker.parent.mkdir(parents=True, exist_ok=True)
            marker.write_text("prior refresh\n", encoding="utf-8")
            calls: list[tuple[str, str]] = []

            def fake_http(method: str, url: str, *, payload=None, timeout_seconds=30.0):
                calls.append((method, url))
                if url.endswith("/api/gateway/status"):
                    return {
                        "data": {
                            "connected": True,
                            "account_resolved": True,
                            "financial_snapshot_ready": True,
                            "last_gateway_error": None,
                        }
                    }
                if url.endswith("/api/autotrade/state"):
                    return {
                        "data": {
                            "last_live_sync_status": "OK",
                            "last_live_sync_at": "2026-07-20T08:19:00+09:00",
                        }
                    }
                raise AssertionError(url)

            with mock.patch.dict(
                os.environ,
                {"KIWOM_LINUX_AUTOTRADE_ENABLED": "1"},
                clear=False,
            ), mock.patch.object(
                scheduler_module,
                "_http_json",
                side_effect=fake_http,
            ):
                scheduler._refresh_private_account(
                    now,
                    pipeline_ok=True,
                    require_prepare=True,
                )

            self.assertEqual(
                scheduler.runtime_status["last_account_refresh"]["action"],
                "already_done",
            )
            self.assertTrue(
                scheduler.runtime_status["last_account_refresh"][
                    "live_sync_revalidated"
                ]
            )
            self.assertNotIn(
                ("POST", "http://trading-api:8200/api/account/prepare"),
                calls,
            )

    def test_http_ok_account_prepare_failure_does_not_write_daily_marker(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            scheduler = scheduler_module.LinuxAutotradeScheduler(_args(root))
            now = datetime(2026, 7, 20, 8, 5, tzinfo=KST)

            def fake_http(method: str, url: str, *, payload=None, timeout_seconds=30.0):
                if url.endswith("/health"):
                    return {"ok": True}
                if url.endswith("/api/account/refresh"):
                    return {
                        "ok": True,
                        "data": {
                            "connected": True,
                            "server_mode": "real",
                            "auth_status": "error",
                            "financial_snapshot_ready": False,
                            "resolved_account_no": "",
                            "account_queries_complete": False,
                            "prepare_completed": False,
                            "last_error": "token invalid",
                        },
                    }
                raise AssertionError(url)

            with mock.patch.dict(
                os.environ,
                {"KIWOM_LINUX_AUTOTRADE_ENABLED": "1"},
                clear=False,
            ), mock.patch.object(
                scheduler_module,
                "_http_json",
                side_effect=fake_http,
            ):
                scheduler._refresh_private_account(now, pipeline_ok=True)

            refresh = scheduler.runtime_status["last_account_refresh"]
            self.assertEqual(refresh["action"], "failed")
            self.assertIn("token invalid", refresh["reason"])
            self.assertFalse(
                scheduler_module._account_refresh_marker_path(root, now).exists()
            )

    def test_failed_private_account_refresh_marks_scheduler_unhealthy_and_retries_after_cooldown(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            scheduler = scheduler_module.LinuxAutotradeScheduler(_args(root))
            first = datetime(2026, 7, 20, 16, 30, tzinfo=KST)
            second = first + timedelta(seconds=30)
            calls: list[str] = []

            def failing_http(method: str, url: str, *, payload=None, timeout_seconds=30.0):
                calls.append(f"{method} {url}")
                raise RuntimeError("trading api unavailable")

            with mock.patch.dict(os.environ, {"KIWOM_LINUX_AUTOTRADE_ENABLED": "1"}, clear=False), mock.patch.object(
                scheduler_module, "_http_json", side_effect=failing_http
            ):
                scheduler._refresh_private_account(first, pipeline_ok=True)
                scheduler._refresh_private_account(second, pipeline_ok=True)

            self.assertFalse(scheduler.runtime_status["ok"])
            self.assertEqual(scheduler.runtime_status["last_account_refresh"]["action"], "retry_wait")
            self.assertEqual(len(calls), 1)

    def test_preclose_prepare_and_rerank_use_dedicated_private_endpoints(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            scheduler = scheduler_module.LinuxAutotradeScheduler(_args(root))
            calls: list[str] = []

            def fake_http(method: str, url: str, **_kwargs):
                calls.append(f"{method} {url}")
                if url.endswith("/health"):
                    return {"ok": True}
                if url.endswith("/api/autotrade/preclose/prepare"):
                    return {"data": {"ok": True, "status": "prepared"}}
                if url.endswith("/api/autotrade/preclose/rerank"):
                    return {"data": {"ok": True, "status": "snapshot_ready"}}
                raise AssertionError(url)

            with mock.patch.dict(
                os.environ,
                {"KIWOM_LINUX_AUTOTRADE_ENABLED": "1"},
                clear=False,
            ), mock.patch.object(scheduler_module, "_http_json", side_effect=fake_http), mock.patch.object(
                scheduler, "now", side_effect=[
                    datetime(2026, 7, 20, 13, 50, tzinfo=KST),
                    datetime(2026, 7, 20, 14, 40, tzinfo=KST),
                ],
            ):
                scheduler._run_preclose_event("prepare", datetime(2026, 7, 20, 13, 50, tzinfo=KST))
                scheduler._run_preclose_event("rerank", datetime(2026, 7, 20, 14, 40, tzinfo=KST))

            self.assertIn("POST http://trading-api:8200/api/autotrade/preclose/prepare", calls)
            self.assertIn("POST http://trading-api:8200/api/autotrade/preclose/rerank", calls)
            self.assertNotIn("/api/order", "\n".join(calls))
            self.assertTrue((root / "tmp" / "linux_orchestrator_preclose_prepare_2026-07-20.done").is_file())
            self.assertTrue((root / "tmp" / "linux_orchestrator_preclose_rerank_2026-07-20.done").is_file())

    def test_preclose_transport_uses_fresh_clock_and_cannot_start_after_deadline(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            scheduler = scheduler_module.LinuxAutotradeScheduler(_args(Path(temp_dir)))
            earlier = datetime(2026, 10, 2, 14, 30, tzinfo=KST)
            deadline = earlier.replace(minute=35)
            calls = []

            def http(method, url, **kwargs):
                calls.append((method, kwargs.get("timeout_seconds")))
                return {"ok": True} if method == "GET" else {"data": {"status": "prepared"}}

            with mock.patch.dict(os.environ, {"KIWOM_LINUX_AUTOTRADE_ENABLED": "1"}), mock.patch.object(
                scheduler_module, "_http_json", side_effect=http
            ), mock.patch.object(scheduler, "now", return_value=deadline - timedelta(seconds=10)):
                scheduler._run_preclose_event("prepare", earlier)
            self.assertEqual(calls, [("GET", 15), ("POST", 40.0)])
            # A new scheduler has no success marker; its fresh clock still blocks a late POST.
            other = scheduler_module.LinuxAutotradeScheduler(_args(Path(temp_dir) / "other"))
            calls.clear()
            with mock.patch.dict(os.environ, {"KIWOM_LINUX_AUTOTRADE_ENABLED": "1"}), mock.patch.object(
                scheduler_module, "_http_json", side_effect=http
            ), mock.patch.object(other, "now", return_value=deadline):
                other._run_preclose_event("prepare", earlier)
            self.assertEqual(calls, [("GET", 15)])
            self.assertIn("preclose_prepare_deadline_reached", other.runtime_status["last_preclose"]["reason"])

    def test_post_close_run_never_invokes_preclose_buy_event(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            scheduler = scheduler_module.LinuxAutotradeScheduler(_args(root))
            now = datetime(2026, 7, 20, 16, 20, tzinfo=KST)
            scheduler.started_at = now.replace(hour=6, minute=0)

            with mock.patch.object(scheduler, "_run_preclose_event") as preclose, mock.patch.object(
                scheduler, "_run_scheduled_pipeline", return_value=True
            ), mock.patch.object(scheduler, "_refresh_private_account"), mock.patch.object(scheduler, "_autotrade_tick"):
                scheduler.run_once(now)

            preclose.assert_not_called()


if __name__ == "__main__":
    unittest.main()
