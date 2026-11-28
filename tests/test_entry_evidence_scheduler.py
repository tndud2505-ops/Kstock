"""The existing evening owner records outcomes without any order API."""
import sqlite3
from datetime import datetime, timedelta
from unittest import mock

from domains.execution.entry_evidence import EntryEvidenceStore, build_evidence
from tests.test_linux_trading_scheduler import _postclose_receipt, _scheduler, KST


def test_evening_owner_uses_configured_store_and_preserves_one_completion_marker(tmp_path):
    scheduler = _scheduler(tmp_path)
    scheduler.research_journal_root = tmp_path / "private-research"
    database = scheduler.research_journal_root / "entry_evidence.sqlite3"
    store = EntryEvidenceStore(database)
    store.record(build_evidence({"code":"005930","source_session_date":"2026-07-20",
                                "close":100}, owner="longterm"))
    now = datetime(2026,7,20,20,30,tzinfo=KST)
    _postclose_receipt(scheduler, now)
    with mock.patch.object(scheduler, "_longterm_review_capture_tick"), mock.patch.object(
        scheduler, "_run_evening_evaluation", wraps=scheduler._run_evening_evaluation
    ) as worker:
        scheduler._run_evening_research(lambda: now)
        first = scheduler.runtime_status["last_preclose_outcome"]
        assert first["status"] == "complete"
        assert first["response"]["entry_evidence_outcomes"]["candidate_samples"] == 1
        assert scheduler._marker("preclose_outcome", now).is_file()
        scheduler._run_evening_research(lambda: now + timedelta(minutes=1))
        assert sum(call.args[0] == "preclose_outcome" for call in worker.call_args_list) == 1
    with sqlite3.connect(database) as connection:
        assert connection.execute("SELECT COUNT(*) FROM entry_events WHERE kind='candidate_outcome'").fetchone()[0] == 6
    assert not (tmp_path/"cache/strategy_parameter_research_journal/entry_evidence.sqlite3").exists()


def test_evidence_failure_keeps_existing_evening_retry_available(tmp_path):
    scheduler = _scheduler(tmp_path)
    now = datetime(2026,7,20,20,30,tzinfo=KST)
    _postclose_receipt(scheduler, now)
    database = scheduler.research_journal_root / "entry_evidence.sqlite3"
    database.mkdir(parents=True)
    with mock.patch.object(scheduler, "_longterm_review_capture_tick"):
        scheduler._run_evening_research(lambda: now)
    assert not scheduler._marker("preclose_outcome", now).exists()
    outcome = scheduler.runtime_status["last_preclose_outcome"]
    assert not outcome["ok"]
    assert outcome["response"]["entry_evidence_outcomes"] == {"ok":False,"error":"OperationalError"}
    database.rmdir()
    with mock.patch.object(scheduler, "_longterm_review_capture_tick"):
        scheduler._run_evening_research(lambda: now + timedelta(seconds=scheduler.args.retry_seconds + 1))
    assert scheduler._marker("preclose_outcome", now).is_file()
