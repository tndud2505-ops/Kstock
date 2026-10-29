"""The existing evening owner records outcomes without any order API."""
import sqlite3
from datetime import datetime, timedelta
from unittest import mock

from domains.execution.entry_evidence import EntryEvidenceStore, build_evidence
from scripts import run_linux_trading_scheduler as scheduler_module
from tests.test_linux_trading_scheduler import _scheduler, KST


def test_evening_owner_uses_configured_store_and_preserves_one_completion_marker(tmp_path):
    scheduler = _scheduler(tmp_path)
    scheduler.research_journal_root = tmp_path / "private-research"
    database = scheduler.research_journal_root / "entry_evidence.sqlite3"
    store = EntryEvidenceStore(database)
    store.record(build_evidence({"code":"005930","source_session_date":"2026-07-20",
                                "close":100}, owner="longterm"))
    now = datetime(2026,7,20,20,30,tzinfo=KST)
    with mock.patch.object(scheduler_module, "collect_pending_preclose_outcomes",
            return_value={"ok":True,"pending_count":0}) as legacy:
        scheduler._preclose_outcome_tick(now)
        first = scheduler.runtime_status["last_preclose_outcome"]
        assert first["status"] == "complete"
        assert first["response"]["entry_evidence_outcomes"]["candidate_samples"] == 1
        scheduler._preclose_outcome_tick(now + timedelta(minutes=1))
        legacy.assert_called_once()
    with sqlite3.connect(database) as connection:
        assert connection.execute("SELECT COUNT(*) FROM entry_events WHERE kind='candidate_outcome'").fetchone()[0] == 6
    assert not (tmp_path/"cache/strategy_parameter_research_journal/entry_evidence.sqlite3").exists()


def test_evidence_failure_keeps_existing_evening_retry_available(tmp_path):
    scheduler = _scheduler(tmp_path)
    now = datetime(2026,7,20,20,30,tzinfo=KST)
    with mock.patch.object(scheduler_module, "collect_pending_preclose_outcomes",
            return_value={"ok":True,"pending_count":0}), mock.patch(
            "domains.execution.entry_performance.update_entry_outcomes",
            side_effect=OSError("disk full")):
        scheduler._preclose_outcome_tick(now)
    assert not scheduler._marker("preclose_outcome", now).exists()
    outcome = scheduler.runtime_status["last_preclose_outcome"]
    assert outcome["status"] == "pending"
    assert outcome["response"]["entry_evidence_outcomes"] == {"ok":False,"error":"OSError"}
