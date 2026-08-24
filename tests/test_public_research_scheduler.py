from __future__ import annotations

import json
import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

from scripts import run_public_research_scheduler as research


def _scheduler(root: Path) -> research.PublicResearchScheduler:
    args = research.parse_args(
        [
            "--project-root",
            str(root),
            "--status-path",
            str(root / "tmp" / "public_research_scheduler.last.json"),
            "--public-api-base",
            "http://public-api:8100",
        ]
    )
    return research.PublicResearchScheduler(args)


def test_missing_artifact_waits_for_weekly_window() -> None:
    with tempfile.TemporaryDirectory() as temp_dir:
        scheduler = _scheduler(Path(temp_dir))
        now = datetime(2026, 8, 6, 12, 0, tzinfo=research.KST)
        assert scheduler._due(now) is False


def test_missing_artifact_is_due_inside_weekly_window() -> None:
    with tempfile.TemporaryDirectory() as temp_dir:
        scheduler = _scheduler(Path(temp_dir))
        now = datetime(2026, 8, 9, 4, 30, tzinfo=research.KST)
        assert scheduler._due(now) is True


def test_fresh_artifact_is_not_recomputed_during_daily_site_deploy_window() -> None:
    with tempfile.TemporaryDirectory() as temp_dir:
        scheduler = _scheduler(Path(temp_dir))
        scheduler.cache_path.parent.mkdir(parents=True)
        scheduler.cache_path.write_text('{"window":"3m","meta":{}}', encoding="utf-8")
        now = datetime.now(research.KST)
        if now.weekday() == scheduler.args.weekday and (
            research._clock_minutes(scheduler.args.at)
            <= now.hour * 60 + now.minute
            < research._clock_minutes(scheduler.args.window_end)
        ):
            now += timedelta(days=1)
        assert scheduler._due(now) is False


def test_prepare_writes_verified_status_and_has_no_deploy_or_order_authority() -> None:
    with tempfile.TemporaryDirectory() as temp_dir:
        scheduler = _scheduler(Path(temp_dir))
        scheduler.cache_path.parent.mkdir(parents=True)
        payload = {
            "window": "3m",
            "timing": {
                "status": "complete",
                "combination_count": 26,
                "completed_count": 26,
            },
            "meta": {
                "base_id": "a" * 64,
                "membership_fingerprint": "b" * 64,
                "universe_count": 946,
                "snapshot_scanned_at": "2026-08-06T16:00:00+09:00",
            },
        }

        def run_command(*args, **kwargs):
            scheduler.cache_path.write_text(json.dumps(payload), encoding="utf-8")
            scheduler.progress_path.parent.mkdir(parents=True, exist_ok=True)
            scheduler.progress_path.write_text(
                json.dumps({"status": "complete", "completed_count": 26}),
                encoding="utf-8",
            )
            return mock.Mock(returncode=0, stdout="{}", stderr="")

        with mock.patch.object(research.subprocess, "run", side_effect=run_command) as runner:
            result = scheduler.prepare(datetime(2026, 8, 6, 18, 0, tzinfo=research.KST))

        runner.assert_called_once()
        command = runner.call_args.args[0]
        assert "--prepare-weight-grid-cache-only" in command
        assert result["ok"] is True
        assert result["universe_count"] == 946
        assert result["orders_sent"] is False
        assert result["broker_write_authority"] is False
        assert result["deployment_performed"] is False
        assert result["research_timing"]["completed_count"] == 26
        assert result["grid_progress"]["status"] == "complete"


def test_scheduler_lock_is_exclusive_and_released_without_stale_linux_lock_state() -> None:
    with tempfile.TemporaryDirectory() as temp_dir:
        scheduler = _scheduler(Path(temp_dir))
        descriptor = scheduler._acquire_lock()
        assert descriptor is not None
        try:
            result = scheduler.prepare(datetime(2026, 8, 6, 18, 0, tzinfo=research.KST))
            assert result["status"] == "busy"
        finally:
            scheduler._release_lock(descriptor)
        second_descriptor = scheduler._acquire_lock()
        assert second_descriptor is not None
        scheduler._release_lock(second_descriptor)

def test_compose_runs_public_research_as_an_independent_service() -> None:
    root = Path(__file__).resolve().parents[1]
    compose = (root / "compose.yaml").read_text(encoding="utf-8")
    morning = (root / "scripts" / "run_linux_morning_pipeline.py").read_text(encoding="utf-8")

    assert "public-research-scheduler:" in compose
    assert "scripts.run_public_research_scheduler" in compose
    assert "public_research_scheduler.last.json" in compose
    assert '"public_weight_grid_cache"' not in morning
    assert '"--prepare-weight-grid-cache-only"' not in morning
