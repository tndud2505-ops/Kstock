from dataclasses import asdict
from unittest.mock import patch

import pandas as pd

from domains.rs.daily_lead_lag_score import compute_daily_lead_lag_groups, point_in_time_daily_scores
from domains.rs.daily_lead_lag_cache import DailyLeadLagCache
from shared.models import SymbolMeta
from tests.test_daily_lead_lag_score import inputs


def test_disk_cache_reuses_exact_scores_after_restart_and_ignores_future(tmp_path):
    prices, metadata = inputs()
    cutoff = prices["L"]["date"].iloc[-2]
    expected = compute_daily_lead_lag_groups(prices, metadata, as_of_date=cutoff)
    cold = DailyLeadLagCache(tmp_path)
    actual = compute_daily_lead_lag_groups(prices, metadata, as_of_date=cutoff, cache=cold)
    assert [asdict(g) for g in actual] == [asdict(g) for g in expected]
    assert cold.stats["computed_groups"] == 1
    for frame in prices.values():
        frame.loc[frame["date"] > cutoff, "close"] *= 100
    warm = DailyLeadLagCache(tmp_path)
    with patch("domains.rs.daily_lead_lag_score.compute_industry_lead_lag", side_effect=AssertionError("recomputed")):
        reused = compute_daily_lead_lag_groups(prices, metadata, as_of_date=cutoff, cache=warm)
    assert [asdict(g) for g in reused] == [asdict(g) for g in expected]
    assert warm.stats["reused_groups"] == 1


def test_new_session_only_computes_new_date_and_matches_uncached(tmp_path):
    prices, metadata = inputs()
    dates = prices["L"]["date"].dt.strftime("%Y%m%d")
    first, second = dates.iloc[-2:]
    prefix = {code: frame.iloc[:-1].copy() for code, frame in prices.items()}
    point_in_time_daily_scores(prefix, metadata, target_sessions={first}, cache_dir=tmp_path)
    stats = {}
    actual = point_in_time_daily_scores(prices, metadata, target_sessions={first, second}, cache_dir=tmp_path, cache_stats=stats)
    expected = point_in_time_daily_scores(prices, metadata, target_sessions={first, second})
    assert actual == expected
    assert stats["reused_groups"] == 1 and stats["computed_groups"] == 1


def test_correction_only_invalidates_affected_industry_and_dates(tmp_path):
    prices, metadata = inputs()
    prices["U"] = prices["L"].copy()
    metadata["U"] = SymbolMeta(code="U", name="U", industry="unrelated")
    dates = prices["L"]["date"].dt.strftime("%Y%m%d")
    sessions = set(dates.iloc[-2:])
    point_in_time_daily_scores(prices, metadata, target_sessions=sessions, cache_dir=tmp_path)
    prices["F"].loc[prices["F"].index[-1], "volume"] *= 2
    stats = {}
    actual = point_in_time_daily_scores(prices, metadata, target_sessions=sessions, cache_dir=tmp_path, cache_stats=stats)
    assert actual == point_in_time_daily_scores(prices, metadata, target_sessions=sessions)
    assert stats["computed_groups"] == 1 and stats["reused_groups"] == 3


def test_membership_and_formula_changes_do_not_reuse_old_scores(tmp_path):
    prices, metadata = inputs()
    compute_daily_lead_lag_groups(prices, metadata, cache=DailyLeadLagCache(tmp_path))
    prices.pop("N0")
    changed = DailyLeadLagCache(tmp_path)
    compute_daily_lead_lag_groups(prices, metadata, cache=changed)
    assert changed.stats["computed_groups"] == 1
    with patch("domains.rs.daily_lead_lag_cache.calculation_identity", return_value="changed-formula"):
        formula = DailyLeadLagCache(tmp_path)
        compute_daily_lead_lag_groups(prices, metadata, cache=formula)
    assert formula.stats["computed_groups"] == 1


def test_corrupt_cache_recomputes_instead_of_publishing_wrong_score(tmp_path):
    prices, metadata = inputs()
    expected = compute_daily_lead_lag_groups(prices, metadata, cache=DailyLeadLagCache(tmp_path))
    path = next(tmp_path.rglob("*.json"))
    path.write_text('{"corrupt": true}', encoding="utf-8")
    repaired = DailyLeadLagCache(tmp_path)
    actual = compute_daily_lead_lag_groups(prices, metadata, cache=repaired)
    assert [asdict(g) for g in actual] == [asdict(g) for g in expected]
    assert repaired.stats["invalid_entries"] == 1 and repaired.stats["computed_groups"] == 1


def test_unwritable_cache_is_not_a_data_readiness_failure(tmp_path):
    prices, metadata = inputs()
    path = tmp_path / "not-a-directory"
    path.write_text("occupied", encoding="utf-8")
    cache = DailyLeadLagCache(path)
    actual = compute_daily_lead_lag_groups(prices, metadata, cache=cache)
    expected = compute_daily_lead_lag_groups(prices, metadata)
    assert [asdict(g) for g in actual] == [asdict(g) for g in expected]
    assert cache.stats["write_errors"] == 1


def test_discarded_old_history_does_not_force_same_day_recalculation(tmp_path):
    prices, metadata = inputs()
    expected = compute_daily_lead_lag_groups(prices, metadata, cache=DailyLeadLagCache(tmp_path))
    shortened = {code: frame.iloc[-150:].copy() for code, frame in prices.items()}
    cache = DailyLeadLagCache(tmp_path)
    actual = compute_daily_lead_lag_groups(shortened, metadata, cache=cache)
    assert [asdict(g) for g in actual] == [asdict(g) for g in expected]
    assert cache.stats["reused_groups"] == 1 and cache.stats["computed_groups"] == 0


def test_unrelated_industry_new_date_does_not_invalidate_unchanged_group(tmp_path):
    prices, metadata = inputs()
    prices["U"] = prices["L"].copy()
    metadata["U"] = SymbolMeta(code="U", name="U", industry="unrelated")
    compute_daily_lead_lag_groups(prices, metadata, cache=DailyLeadLagCache(tmp_path))
    row = prices["U"].iloc[[-1]].copy()
    row["date"] += pd.Timedelta(days=1)
    prices["U"] = pd.concat([prices["U"], row], ignore_index=True)
    cache = DailyLeadLagCache(tmp_path)
    actual = compute_daily_lead_lag_groups(prices, metadata, cache=cache)
    assert [asdict(g) for g in actual] == [asdict(g) for g in compute_daily_lead_lag_groups(prices, metadata)]
    assert cache.stats["computed_groups"] == 1 and cache.stats["reused_groups"] == 1


def test_simulation_base_restart_reuses_factors_but_weights_still_replay(tmp_path):
    from domains.recommendation.simulation_service import build_shortterm_simulation_base, prepare_shortterm_simulation_base
    from domains.strategy_parameters.evaluation_harness import evaluate_shortterm_public_base_profile
    from tests.test_strategy_parameter_evaluation_harness import _canonical_shortterm_base

    prices, metadata = inputs()
    rows = [{"code": code, "name": code, "group_key": "chips", "rs_group_key": "industry:chips"} for code in prices]
    kwargs = dict(snapshot_rows=rows, load_daily_df=prices.get, max_window="1m", score_cache_dir=tmp_path)
    cold = {}
    first = build_shortterm_simulation_base(**kwargs, score_cache_stats=cold)
    assert cold["computed_groups"] > 0
    warm = {}
    with patch("domains.rs.daily_lead_lag_score.compute_industry_lead_lag", side_effect=AssertionError("weight search recomputed factors")):
        second = build_shortterm_simulation_base(**kwargs, score_cache_stats=warm)
        # A canonical trading fixture makes the change in candidate trades
        # explicit, independent of whether the synthetic factor sample trades.
        prepared = prepare_shortterm_simulation_base(_canonical_shortterm_base(), window="3m")
        results = [evaluate_shortterm_public_base_profile(
            None, {"outer_weights": weights, "top_k": 1, "minimum_total_score": 50, "round_trip_cost_bps": 40},
            prepared_base=prepared, window_sessions=63,
        ) for weights in ({"rs": 80, "pattern": 10, "quality": 10}, {"rs": 10, "pattern": 80, "quality": 10})]
    assert first == second
    assert warm["computed_groups"] == 0 and warm["reused_groups"] == cold["computed_groups"]
    assert results[0]["gross_portfolio"]["trade_rows"] != results[1]["gross_portfolio"]["trade_rows"]
