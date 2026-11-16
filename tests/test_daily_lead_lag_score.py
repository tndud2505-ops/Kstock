import json
from dataclasses import asdict
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import pandas as pd
import pytest

from domains.rs.daily_lead_lag_score import (
    DAILY_LEAD_LAG_SCORE_VERSION, compute_daily_lead_lag_groups, point_in_time_daily_scores,
)
from domains.recommendation.simulation_service import _SymbolMeta, _point_in_time_rs_components
from shared.models import SymbolMeta
from tests.test_rs_lead_lag import _frame, _lag, _signal


def inputs():
    lead, events = _signal(seed=7)
    prices = {"L": _frame(lead, event_indices=events), "F": _frame(_lag(lead, 2, seed=8))}
    prices.update({f"N{i}": _frame(np.zeros(len(lead))) for i in range(3)})
    metadata = {code: SymbolMeta(code=code, name=code, industry="chips") for code in prices}
    return prices, metadata


def test_daily_score_replaces_not_adds_legacy_and_uses_official_groups():
    prices, metadata = inputs()
    groups = compute_daily_lead_lag_groups(prices, metadata)
    assert groups[0].group_key == "industry:chips"
    rows = {row.code: row for row in groups[0].items}
    assert rows["L"].total_score > 0
    assert rows["L"].lead_lag_status == "leader"
    for row in rows.values():
        assert row.rs_scoring_version == DAILY_LEAD_LAG_SCORE_VERSION
        assert row.rs_gap is None and row.similarity is None
        assert 0 <= row.total_score <= 100


def test_each_historical_close_matches_daily_producer_and_ignores_future():
    prices, metadata = inputs()
    cutoff = prices["L"]["date"].iloc[-6]
    token = cutoff.strftime("%Y%m%d")
    expected = {r.code: r.total_score for g in compute_daily_lead_lag_groups(prices, metadata, as_of_date=cutoff) for r in g.items}
    replays = {c: _SymbolMeta(code=c, name=c, group_key="display", rs_score=99, rs_group_key="industry:chips") for c in prices}
    actual = _point_in_time_rs_components(daily_frames=prices, symbol_meta=replays, target_sessions={token})
    for c in prices:
        assert actual[c][token]["score"] == expected[c]
        prices[c].loc[prices[c]["date"] > cutoff, "close"] *= 100
    again = _point_in_time_rs_components(daily_frames=prices, symbol_meta=replays, target_sessions={token})
    assert actual == again


def test_missing_industry_is_not_a_shared_peer_bucket():
    prices, _ = inputs()
    metadata = {c: SymbolMeta(code=c, name=c) for c in prices}
    groups = compute_daily_lead_lag_groups(prices, metadata)
    assert all(len(group.items) == 1 for group in groups)
    assert all(row.total_score == 0 for group in groups for row in group.items)


def test_unavailable_scan_row_has_zero_daily_identity_without_invented_relation():
    from domains.rs.rs_service_application import RSService
    from domains.scan.scan_service_application import ScanService
    from domains.recommendation.recommendation_service_application import RecommendationService
    from shared.models import CollectedSymbolData

    prices, metadata = inputs()
    collected = {
        code: CollectedSymbolData(code=code, name=code, meta=metadata[code], daily_df=frame, ok=True)
        for code, frame in prices.items()
    }
    missing = CollectedSymbolData(
        code="X", name="X", meta=SymbolMeta(code="X", name="X", industry="chips"),
        daily_df=pd.DataFrame(), ok=False,
        error="ka10081 returned insufficient daily rows",
    )
    collected["X"] = missing
    computed = RSService().compute_from_collected(collected)
    result = computed.by_code["X"]
    assert result.total_score == 0 and result.lead_lag_status == "insufficient_sample"
    assert result.rs_scoring_version == DAILY_LEAD_LAG_SCORE_VERSION
    assert result.leader_code is None and result.lead_lag_days is None
    assert result.lead_lag_correlation is None
    assert result.rs_gap is None and result.similarity is None
    assert missing.error in result.notes
    scanner = ScanService(SimpleNamespace(), include_foreign_metrics=False)
    item = scanner.build_scan_item_result(missing)
    assert not item.ok
    rows = scanner.build_all_main_rows({"X": item}, computed)
    service = RecommendationService.__new__(RecommendationService)
    service.quality_scoring_parameters = None
    service.chart_type_scoring_parameters = None
    service.trend_structure_scoring_parameters = None
    recommendations = service.build_recommendations(rows, watchlist_codes=set())
    assert recommendations[0].rs_score == 0
    assert recommendations[0].rs_scoring_version == DAILY_LEAD_LAG_SCORE_VERSION

    # The optional pair observation survives scan/recommendation and old snapshots
    # remain readable without reconstructing R from a score or legacy similarity.
    from storage.snapshot_store import dict_to_snapshot, snapshot_to_dict
    from shared.models import RecommendationSnapshot, RecommendationWeights

    all_rows = scanner.build_all_main_rows(
        {code: scanner.build_scan_item_result(value) for code, value in collected.items()}, computed,
    )
    follower = next(row for row in all_rows if row.lead_lag_correlation is not None)
    assert follower.lead_lag_correlation == computed.by_code[follower.code].lead_lag_correlation
    full_recommendations = service.build_recommendations(all_rows, watchlist_codes=set())
    observed = next(row for row in full_recommendations if row.code == follower.code)
    assert observed.lead_lag_correlation == follower.lead_lag_correlation
    payload = json.loads(json.dumps(snapshot_to_dict(RecommendationSnapshot(
        scanned_at="2026-11-17T08:00:00+09:00", weights=RecommendationWeights(),
        items=full_recommendations,
    )), allow_nan=False))
    restored = dict_to_snapshot(payload)
    saved_follower = next(row for row in restored.items if row.code == follower.code)
    assert saved_follower.lead_lag_correlation == pytest.approx(follower.lead_lag_correlation, abs=0.00005)
    for row in payload["items"]:
        row.pop("lead_lag_correlation")
    assert all(row.lead_lag_correlation is None for row in dict_to_snapshot(payload).items)
    follower.lead_lag_correlation = None
    without_observation = service.build_recommendations(all_rows, watchlist_codes=set())
    assert [
        {key: value for key, value in asdict(row).items() if key != "lead_lag_correlation"}
        for row in full_recommendations
    ] == [
        {key: value for key, value in asdict(row).items() if key != "lead_lag_correlation"}
        for row in without_observation
    ]
    with pytest.raises(RuntimeError, match="데이터"):
        RSService().compute_from_collected({"X": missing})


def test_insufficient_history_never_reuses_latest_rs():
    prices, metadata = inputs()
    prices = {c: f.head(50) for c, f in prices.items()}
    token = prices["L"]["date"].iloc[-1].strftime("%Y%m%d")
    actual = point_in_time_daily_scores(prices, metadata, target_sessions={token})
    assert all(rows[token]["score"] == 0 for rows in actual.values())
    assert all(
        rows[token]["status"] == "insufficient_sample"
        for rows in actual.values()
    )


def test_role_max_uses_one_eligible_role_and_keeps_inactive_follower_out():
    prices, metadata = inputs()
    leader = SimpleNamespace(code="L", name="L", leader_score=30)
    peer = SimpleNamespace(code="F", name="F", leader_score=60)
    relation = SimpleNamespace(leader_code="F", leader_name="F", follower_code="L",
        follower_score=80, relation_confirmed=True, status="waiting", optimal_lag=2,
        lag_correlation=0.42)
    other = SimpleNamespace(code="N0", name="N0", leader_score=40)
    other_pair = SimpleNamespace(leader_code="N0", leader_name="N0", follower_code="L",
        follower_score=50, relation_confirmed=True, status="waiting", optimal_lag=1,
        lag_correlation=0.91)
    analysis = SimpleNamespace(status="ready", industry_details=[SimpleNamespace(
        industry_key="industry:chips", leaders=[leader, peer, other],
        followers=[SimpleNamespace(code="L", primary_leader_code="N0", status="waiting")],
        pairs=[relation, other_pair], members=["L", "F", "N0"],
    )])
    with patch("domains.rs.daily_lead_lag_score.compute_industry_lead_lag", return_value=analysis):
        row = compute_daily_lead_lag_groups(prices, metadata)[0].items[0]
        assert (row.total_score, row.lead_lag_status, row.leader_code) == (80, "waiting", "F")
        assert row.lead_lag_correlation == relation.lag_correlation
        before = asdict(row)
        relation.lag_correlation = None
        after = asdict(compute_daily_lead_lag_groups(prices, metadata)[0].items[0])
        assert after.pop("lead_lag_correlation") is None
        before.pop("lead_lag_correlation")
        assert after == before
        relation.lag_correlation = 0.42
        leader.leader_score = 80  # A tied/winning leader never displays another role's R.
        row = compute_daily_lead_lag_groups(prices, metadata)[0].items[0]
        assert row.is_leader and row.lead_lag_correlation is None
        leader.leader_score = 30
        relation.status = "caught_up"
        other_pair.status = "caught_up"
        row = compute_daily_lead_lag_groups(prices, metadata)[0].items[0]
        assert (row.total_score, row.lead_lag_status) == (30, "leader")
        assert row.lead_lag_correlation is None


def test_new_model_consumers_reject_legacy_and_mixed_score_inputs():
    from domains.recommendation.simulation_service import prepare_shortterm_simulation_base
    from tests.test_strategy_parameter_evaluation_harness import _canonical_shortterm_base
    base = _canonical_shortterm_base()
    base["meta"]["rs_scoring_version"] = "legacy"
    with pytest.raises(ValueError, match="lead.lag"):
        prepare_shortterm_simulation_base(base, window="3m", validate_identity=False)
    base["meta"]["rs_scoring_version"] = DAILY_LEAD_LAG_SCORE_VERSION
    base["replays"][0]["rows"][0]["rs_gap"] = 0
    with pytest.raises(ValueError, match="legacy RS"):
        prepare_shortterm_simulation_base(base, window="3m", validate_identity=False)


def test_ambiguous_peer_identity_is_not_silently_relabelled():
    prices, _ = inputs()
    metadata = {c: _SymbolMeta(c, c, "display", 99, "chips") for c in prices}
    with pytest.raises(ValueError, match="official rs_group_key"):
        _point_in_time_rs_components(daily_frames=prices, symbol_meta=metadata)
