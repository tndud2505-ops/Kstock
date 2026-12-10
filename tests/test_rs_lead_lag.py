from __future__ import annotations

from dataclasses import asdict
from unittest.mock import patch

import numpy as np
import pandas as pd

from domains.rs import rs_lead_lag_domain as leadlag

from domains.rs.rs_lead_lag_domain import (
    classify_pair_status,
    compute_industry_lead_lag,
)
from shared.models.rs_lead_lag import (
    DEFAULT_RS_LEAD_LAG_WEIGHTS,
    INDUSTRY_LEAD_LAG_MODEL_VERSION,
    RsLeadLagConfig,
)


def _signal(
    *,
    seed: int,
    return_count: int = 179,
    event_offset: int = 48,
    event_step: int = 10,
    event_count: int = 12,
) -> tuple[np.ndarray, set[int]]:
    rng = np.random.default_rng(seed)
    values = rng.normal(0.0, 0.003, return_count)
    events = {
        event_offset + event_step * index
        for index in range(event_count)
        if event_offset + event_step * index < return_count - 3
    }
    for index in events:
        values[index] = 0.032 + (index % 3) * 0.002
    return values, events


def _lag(values: np.ndarray, sessions: int, *, seed: int, scale: float = 0.85) -> np.ndarray:
    rng = np.random.default_rng(seed)
    result = rng.normal(0.0, 0.001, len(values))
    result[sessions:] += values[:-sessions] * scale
    return result


def _frame(values: np.ndarray, *, event_indices: set[int] = frozenset()) -> pd.DataFrame:
    dates = pd.bdate_range("2025-12-01", periods=len(values) + 1)
    closes = [100.0]
    for value in values:
        closes.append(closes[-1] * (1.0 + float(value)))
    volumes = np.full(len(values) + 1, 100_000.0)
    for index in event_indices:
        volumes[index + 1] = 180_000.0
    return pd.DataFrame({"date": dates, "close": closes, "volume": volumes})


def _analysis(
    series: dict[str, tuple[np.ndarray, set[int]]],
    *,
    neutral_count: int = 3,
    as_of_date: object | None = None,
    config: RsLeadLagConfig | None = None,
):
    price_map = {
        code: _frame(values, event_indices=events)
        for code, (values, events) in series.items()
    }
    return_count = len(next(iter(series.values()))[0])
    for index in range(neutral_count):
        code = f"N{index + 1}"
        price_map[code] = _frame(np.zeros(return_count))
    assignments = {code: ("chips", "반도체") for code in price_map}
    names = {code: code for code in price_map}
    return compute_industry_lead_lag(
        price_map,
        names=names,
        assignments=assignments,
        as_of_date=as_of_date,
        config=config,
    )


def _pair(result, leader: str, follower: str):
    return next(
        pair
        for pair in result.pairs
        if pair.leader_code == leader and pair.follower_code == follower
    )


def test_contract_defaults_are_stable_and_serializable() -> None:
    assert INDUSTRY_LEAD_LAG_MODEL_VERSION == "industry_lead_lag_v1"
    assert DEFAULT_RS_LEAD_LAG_WEIGHTS["current_strength"] == {
        "return_20d_rank_score": 60.0,
        "return_60d_rank_score": 25.0,
        "volume_confirmation_score": 15.0,
    }
    assert DEFAULT_RS_LEAD_LAG_WEIGHTS["historical_relation"] == {
        "lag_correlation_score": 30.0,
        "direction_asymmetry_score": 25.0,
        "mean_car_3d_score": 20.0,
        "positive_car_ratio_score": 15.0,
        "stability_score": 10.0,
    }
    assert RsLeadLagConfig().minimum_trading_days == 141


def test_two_session_lead_is_confirmed_and_scored() -> None:
    leader, events = _signal(seed=7)
    follower = _lag(leader, 2, seed=8)

    result = _analysis({"LEAD": (leader, events), "FOLLOW": (follower, set())})
    pair = _pair(result, "LEAD", "FOLLOW")

    assert pair.optimal_lag == 2
    assert pair.lag_correlation is not None and pair.lag_correlation >= 0.8
    assert pair.valid_event_count >= 8
    assert pair.mean_car_3d is not None and pair.mean_car_3d > 0
    assert pair.relation_confirmed is True
    assert pair.historical_relation_score is not None
    assert pair.follower_score is not None
    assert any(leader_row.code == "LEAD" and leader_row.is_valid for leader_row in result.leaders)
    assert len(result.pairs) == 5 * 4


def test_same_day_only_is_reference_correlation_not_a_confirmed_relation() -> None:
    leader, events = _signal(seed=11)
    result = _analysis({"A": (leader, events), "B": (leader.copy(), set())})
    pair = _pair(result, "A", "B")

    assert pair.same_day_correlation is not None and pair.same_day_correlation > 0.99
    assert pair.relation_confirmed is False
    assert pair.status == "relationship_unconfirmed"
    assert pair.follower_score is None


def test_reverse_dominant_direction_is_rejected() -> None:
    actual_leader, events = _signal(seed=13)
    apparent_leader = _lag(actual_leader, 2, seed=14)
    apparent_events = {index + 2 for index in events if index + 2 < len(apparent_leader) - 3}
    result = _analysis(
        {
            "ACTUAL": (actual_leader, events),
            "APPARENT": (apparent_leader, apparent_events),
        }
    )
    wrong_way = _pair(result, "APPARENT", "ACTUAL")

    assert wrong_way.reverse_lag_correlation is not None
    assert wrong_way.lag_correlation is None or wrong_way.direction_asymmetry < 0.05
    assert wrong_way.valid_event_count >= 8
    assert wrong_way.relation_confirmed is False
    assert wrong_way.status == "relationship_unconfirmed"


def test_short_history_and_too_few_events_have_no_score() -> None:
    short_leader, short_events = _signal(seed=17, return_count=139, event_offset=20)
    short_follower = _lag(short_leader, 2, seed=18)
    short = _analysis(
        {"LEAD": (short_leader, short_events), "FOLLOW": (short_follower, set())}
    )
    short_pair = _pair(short, "LEAD", "FOLLOW")
    assert short_pair.status == "insufficient_sample"
    assert short_pair.follower_score is None
    assert short.industries[0].leaders == ()
    assert {row.code for row in short.industry_details[0].followers} == {
        "LEAD", "FOLLOW", "N1", "N2", "N3",
    }

    sparse_leader, sparse_events = _signal(seed=19, event_count=6)
    sparse_follower = _lag(sparse_leader, 2, seed=20)
    sparse = _analysis(
        {"LEAD": (sparse_leader, sparse_events), "FOLLOW": (sparse_follower, set())}
    )
    sparse_pair = _pair(sparse, "LEAD", "FOLLOW")
    assert sparse_pair.valid_event_count < 8
    assert sparse_pair.status == "insufficient_sample"
    assert sparse_pair.historical_relation_score is None
    assert sparse_pair.follower_score is None


def test_volume_observation_below_ninety_five_percent_fails_sample_gate() -> None:
    leader, events = _signal(seed=21)
    follower = _lag(leader, 2, seed=22)
    frames = {
        "LEAD": _frame(leader, event_indices=events),
        "FOLLOW": _frame(follower),
        "N1": _frame(np.zeros(len(leader))),
        "N2": _frame(np.zeros(len(leader))),
        "N3": _frame(np.zeros(len(leader))),
    }
    last_window = frames["LEAD"].index[-141:]
    frames["LEAD"].loc[last_window[-8:], "volume"] = np.nan

    result = compute_industry_lead_lag(
        frames,
        names={code: code for code in frames},
        assignments={code: ("chips", "반도체") for code in frames},
    )
    pair = _pair(result, "LEAD", "FOLLOW")
    leader_row = next(row for row in result.leaders if row.code == "LEAD")

    assert pair.status == "insufficient_sample"
    assert leader_row.current_strength_score is None
    assert leader_row.leader_score is None


def test_recent_sixty_session_reversal_marks_relationship_departed() -> None:
    rng = np.random.default_rng(101)
    leader = rng.normal(0.0, 0.004, 179)
    events = set(range(60, 116, 7))
    for index in events:
        leader[index] = 0.034
    follower = np.zeros_like(leader)
    follower[2:] = leader[:-2] * 0.85
    follower[121:] = leader[119:-2] * -0.20

    result = _analysis({"LEAD": (leader, events), "FOLLOW": (follower, set())})
    pair = _pair(result, "LEAD", "FOLLOW")

    assert pair.correlation_120 is not None and pair.correlation_120 >= 0.2
    assert pair.correlation_60 is not None and pair.correlation_60 < 0
    assert pair.valid_event_count >= 8
    assert pair.status == "relationship_departed"
    assert pair.relation_confirmed is False


def test_point_in_time_cutoff_ignores_future_bars() -> None:
    leader, events = _signal(seed=23)
    follower = _lag(leader, 2, seed=24)
    full_frames = {
        "LEAD": _frame(leader, event_indices=events),
        "FOLLOW": _frame(follower),
        "N1": _frame(np.zeros(len(leader))),
        "N2": _frame(np.zeros(len(leader))),
        "N3": _frame(np.zeros(len(leader))),
    }
    cutoff = full_frames["LEAD"]["date"].iloc[-15]
    assignments = {code: ("chips", "반도체") for code in full_frames}

    from_full = compute_industry_lead_lag(
        full_frames,
        names={code: code for code in full_frames},
        assignments=assignments,
        as_of_date=cutoff,
    )
    truncated = {
        code: frame[frame["date"] <= cutoff].copy()
        for code, frame in full_frames.items()
    }
    from_truncated = compute_industry_lead_lag(
        truncated,
        names={code: code for code in truncated},
        assignments=assignments,
        as_of_date=cutoff,
    )

    assert asdict(from_full) == asdict(from_truncated)


def test_at_most_three_valid_leaders_and_each_nonleader_appears_once() -> None:
    series: dict[str, tuple[np.ndarray, set[int]]] = {}
    for index in range(4):
        leader, events = _signal(
            seed=30 + index,
            event_offset=44 + index,
            event_step=10,
        )
        follower = _lag(leader, (index % 3) + 1, seed=40 + index)
        series[f"L{index + 1}"] = (leader, events)
        series[f"F{index + 1}"] = (follower, set())

    result = _analysis(series, neutral_count=9)
    industry = result.industries[0]
    valid_candidates = [leader for leader in result.leaders if leader.is_valid]

    assert len(valid_candidates) >= 4
    assert len(industry.leaders) == 3
    assert all(leader.is_valid for leader in industry.leaders)
    follower_codes = [row.code for row in result.industry_details[0].followers]
    assert len(follower_codes) == len(set(follower_codes))
    assert set(follower_codes) == {
        code
        for code in series | {f"N{index + 1}": (np.array([]), set()) for index in range(9)}
        if code not in {leader.code for leader in industry.leaders}
    }


def test_status_classification_covers_departed_waiting_reaction_and_caught_up() -> None:
    assert classify_pair_status(
        sample_sufficient=True,
        historical_criteria_met=True,
        stable=False,
        spread_zscore=2.0,
        short_term_response_delta=-0.1,
    ) == "relationship_departed"
    assert classify_pair_status(
        sample_sufficient=True,
        historical_criteria_met=True,
        stable=True,
        spread_zscore=2.0,
        short_term_response_delta=-0.1,
    ) == "waiting"
    assert classify_pair_status(
        sample_sufficient=True,
        historical_criteria_met=True,
        stable=True,
        spread_zscore=2.0,
        short_term_response_delta=0.1,
    ) == "reaction_start"
    assert classify_pair_status(
        sample_sufficient=True,
        historical_criteria_met=True,
        stable=True,
        spread_zscore=-0.1,
        short_term_response_delta=0.1,
    ) == "caught_up"


def test_numpy_pair_helpers_preserve_legacy_correlation_and_full_result() -> None:
    def reference_correlation(leader, follower, *, lag, lookback):
        a, b = leader.to_numpy(dtype=float), follower.to_numpy(dtype=float)
        if lag:
            a, b = a[:-lag], b[lag:]
        valid = np.isfinite(a) & np.isfinite(b)
        a, b = a[valid][-lookback:], b[valid][-lookback:]
        count = len(a)
        if count < 8 or np.std(a) == 0 or np.std(b) == 0:
            return None, count
        return leadlag._rounded(float(np.corrcoef(a, b)[0, 1])), count

    def reference_response(series, calendar_end):
        recent = series.tail(4)
        if len(recent) < 4 or recent.isna().any() or recent.index[-1] != calendar_end:
            return None
        return leadlag._rounded((float(recent.iloc[-1]) - float(recent.iloc[:-1].mean())) * 100)

    rng = np.random.default_rng(27)
    a = rng.normal(size=180)
    b = np.roll(a, 2) + rng.normal(scale=0.1, size=180)
    a[::13], b[::17] = np.nan, np.nan
    config = RsLeadLagConfig()
    for left, right in ((a, b), (np.ones(180), b), (a[:7], b[:7]), (a * 1e100, b * 1e100), (a * 1e-100, b * 1e-100)):
        for lag in (0, *config.lag_sessions):
            for lookback in (config.correlation_lookback, config.stability_lookback):
                args = dict(lag=lag, lookback=lookback)
                series = pd.Series(left), pd.Series(right)
                assert leadlag._correlation(*series, **args) == reference_correlation(*series, **args)
    dates = pd.bdate_range("2025-12-01", periods=6)
    for values in ([1., 2., 3., 4., 5., 6.], [1., 2., np.nan, 4., 5., 6.], [1., 2., np.inf, 4., 5., 6.], [1., 2.]):
        series = pd.Series(values, index=dates[:len(values)])
        assert leadlag._short_term_response_delta(series, dates[-1]) == reference_response(series, dates[-1])
    float32_series = pd.Series(np.array([
        0.026728728786110878, 0.026783769950270653,
        0.026759419590234756, 0.026757311075925827,
    ], dtype=np.float32), index=dates[:4])
    assert reference_response(float32_series, dates[3]) == 0.000001
    assert leadlag._short_term_response_delta(float32_series, dates[3]) == 0.000001
    leader, events = _signal(seed=7)
    inputs = {"LEAD": (leader, events), "FOLLOW": (_lag(leader, 2, seed=8), set())}
    actual = asdict(_analysis(inputs))
    with patch.object(leadlag, "_correlation", reference_correlation), patch.object(leadlag, "_short_term_response_delta", reference_response):
        assert asdict(_analysis(inputs)) == actual


def test_direction_counts_describe_selected_bounded_sample_without_changing_correlation() -> None:
    from dataclasses import replace
    from shared.models.rs import public_lead_lag_evidence

    # Older nonzero matches must not refill zeros in the last eight finite pairs.
    aligned_leader = np.array([
        0.08, -0.09, 0.07, -0.04, 0.02, np.nan, 0.0,
        0.03, -0.02, 1e-14, -0.01, 0.01, 0.02,
    ])
    aligned_follower = np.array([
        0.09, -0.10, 0.08, -0.01, 0.005, 0.02, 0.01,
        -0.0, 0.003, 2e-14, -0.04, 0.06, np.inf,
    ])
    leader_returns = np.r_[aligned_leader, 8.0, 9.0]
    follower_returns = np.r_[-8.0, -9.0, aligned_follower]
    dates = pd.bdate_range("2026-01-01", periods=len(leader_returns))

    def member(code: str, returns: np.ndarray) -> leadlag._MemberData:
        return leadlag._MemberData(
            code=code,
            name=code,
            close=pd.Series(100.0, index=dates),
            volume=pd.Series(100_000.0, index=dates),
            adjusted_return=pd.Series(returns, index=dates),
            eligible=True,
            observation_ratio=1.0,
            volume_observation_ratio=1.0,
            adjusted_return_20d=None,
            adjusted_return_60d=None,
            volume_ratio_5_20=1.2,
        )

    leader = member("LEAD", leader_returns)
    follower = member("FOLLOW", follower_returns)
    config = RsLeadLagConfig(correlation_lookback=8, lag_sessions=(2,))
    raw = leadlag._raw_pair(
        "industry", leader, follower,
        calendar_end=dates[-1], leader_event_positions=(), config=config,
    )
    pair = leadlag._score_pairs([raw])[0]
    expected_leader = np.array([-0.04, 0.02, 0.0, 0.03, -0.02, 1e-14, -0.01, 0.01])
    expected_follower = np.array([-0.01, 0.005, 0.01, 0.0, 0.003, 2e-14, -0.04, 0.06])
    expected_correlation = round(float(np.corrcoef(expected_leader, expected_follower)[0, 1]), 6)

    assert pair.optimal_lag == 2
    assert pair.sample_count == 8
    assert pair.direction_observation_count == 6
    assert pair.direction_match_count == 5
    assert np.isclose(pair.lag_correlation, expected_correlation, atol=1e-6)
    assert abs(pair.lag_correlation - 5 / 6) > 0.1
    evidence = public_lead_lag_evidence(asdict(pair))
    assert evidence["direction_observation_count"] == 6
    assert evidence["direction_match_count"] == 5

    # Even actionable scoring must ignore these optional display counts.
    actionable = replace(raw, sample_sufficient=True, historical_criteria_met=True, stable=True)
    scored = asdict(leadlag._score_pairs([actionable])[0])
    without_counts = asdict(leadlag._score_pairs([replace(
        actionable, direction_observation_count=None, direction_match_count=None,
    )])[0])
    assert scored["follower_score"] is not None
    for key in ("direction_observation_count", "direction_match_count"):
        scored.pop(key)
        without_counts.pop(key)
    assert scored == without_counts

    no_lag = leadlag._raw_pair(
        "industry", member("FLAT", np.zeros(len(dates))), follower,
        calendar_end=dates[-1], leader_event_positions=(), config=config,
    )
    no_lag_pair = leadlag._score_pairs([no_lag])[0]
    assert no_lag_pair.optimal_lag is None
    assert no_lag_pair.direction_observation_count is None
    assert no_lag_pair.direction_match_count is None
