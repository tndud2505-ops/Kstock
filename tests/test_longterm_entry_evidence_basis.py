"""Original price provenance must reach every LT candidate before first capture."""
from datetime import datetime, timezone

import pandas as pd
import pytest

from domains.execution.entry_evidence import EntryEvidenceStore, build_evidence
from domains.execution.entry_performance import candidate_outcome
from domains.longterm.entry_risk_policy import ADJUSTED_DAILY_BASIS
from domains.longterm.research_service_application import LongTermResearchService
from tests.test_longterm_review_snapshot_pit_contract import _row


def board_from_daily(tmp_path, *, attrs=None, dates=None):
    daily = tmp_path / "daily"
    daily.mkdir(exist_ok=True)
    frame = pd.DataFrame({"date": dates or ["2026-06-01", "2026-06-02"],
                          "close": [90.0, 100.0], "volume": [100, 100]})
    frame.attrs = attrs if attrs is not None else {
        "price_basis": ADJUSTED_DAILY_BASIS,
        "basis_verified_from": "2026-06-01", "basis_verified_through": "2026-06-02"}
    frame.to_pickle(daily / "005930.pkl")
    service = LongTermResearchService(daily_cache_dir=daily, taxonomy_path=None,
        theme_taxonomy_path=None, news_topic_taxonomy_path=None, issue_policy_path=None,
        now_provider=lambda: datetime(2026, 6, 2, 8, tzinfo=timezone.utc))
    board = service.build_board(rows=[_row()], snapshot_scanned_at="2026-06-02T16:00:00+09:00")
    return board["candidates"][0]


def test_unselected_candidate_first_snapshot_supports_future_outcome(tmp_path):
    candidate = board_from_daily(tmp_path)
    # No 64-bar run-up guard and no selected allocation: provenance still exists.
    assert not candidate.get("runup_guard")
    store = EntryEvidenceStore(tmp_path / "entry.sqlite3")
    refs = store.record(build_evidence(candidate, owner="longterm", decision="wait"))
    saved = store.snapshots()[0]
    assert saved["entry_evidence_id"] == refs["entry_evidence_id"]
    assert saved["facts"]["price_basis"] == ADJUSTED_DAILY_BASIS
    assert saved["facts"]["source_close"] == 100
    assert saved["facts"]["basis_verified_through"] == "2026-06-02"
    future = pd.DataFrame({"date": ["2026-06-02", "2026-06-04"],
                           "close": [100, 103], "volume": [100, 100]})
    # June 3 is an exchange holiday in the repository calendar.
    from domains.longterm.entry_risk_policy import trading_sessions
    target = trading_sessions("2026-06-02", "2026-06-10")[1]
    future.loc[1, "date"] = target
    future.attrs = {"price_basis": ADJUSTED_DAILY_BASIS,
                    "basis_verified_from": "2026-06-02", "basis_verified_through": target}
    result = candidate_outcome(saved, 1, future, as_of=target)
    assert result["state"] == "ready"
    assert result["return_pct"] == pytest.approx(3)
    # A later fetch must never rewrite the original saved close or facts.
    future.loc[0, "close"] = 50
    assert candidate_outcome(saved, 1, future, as_of=target)["reason"] == "historical_price_adjustment_changed"
    assert store.snapshots()[0] == saved


@pytest.mark.parametrize("attrs,dates", [
    ({}, None),
    ({"price_basis": ADJUSTED_DAILY_BASIS}, None),
    ({"price_basis": ADJUSTED_DAILY_BASIS, "basis_verified_from": "2026-06-01",
      "basis_verified_through": "2026-06-01"}, None),
    ({"price_basis": ADJUSTED_DAILY_BASIS, "basis_verified_from": "2026-06-01",
      "basis_verified_through": "2026-06-02"}, ["2026-06-02", "2026-06-02"]),
])
def test_unproven_original_basis_remains_unknown(tmp_path, attrs, dates):
    candidate = board_from_daily(tmp_path, attrs=attrs, dates=dates)
    saved = build_evidence(candidate, owner="longterm").facts
    assert saved["facts"]["price_basis"] is None
    assert saved["facts"]["source_close"] is None
    assert saved["facts"]["price_basis_reason"] != "original_daily_fetch_verified"
