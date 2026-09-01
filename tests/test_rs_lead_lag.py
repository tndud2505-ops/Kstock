from __future__ import annotations

from dataclasses import asdict

import numpy as np
import pandas as pd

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


def test_industry_flow_and_follower_observations_are_serialized() -> None:
    leader, events = _signal(seed=9)
    follower = _lag(leader, 2, seed=10)
    result = _analysis({"LEAD": (leader, events), "FOLLOW": (follower, set())})

    summary = result.industries[0]
    detail = result.industry_details[0]
    assert summary.industry_return_20d_pct is not None
    assert summary.industry_return_60d_pct is not None
    assert summary.breadth_positive_20d_pct is not None
    assert 0.0 <= summary.breadth_positive_20d_pct <= 100.0
    assert summary.industry_momentum_score is not None
    assert 0.0 <= summary.industry_momentum_score <= 100.0
    assert detail.industry_return_20d_pct == summary.industry_return_20d_pct
    assert detail.industry_return_60d_pct == summary.industry_return_60d_pct
    assert detail.breadth_positive_20d_pct == summary.breadth_positive_20d_pct
    assert detail.industry_momentum_score == summary.industry_momentum_score

    follower_row = next(
        row for row in detail.followers if row.code == "FOLLOW"
    )
    assert follower_row.adjusted_return_20d is not None
    assert follower_row.adjusted_return_60d is not None
    assert follower_row.volume_ratio_5_20 is not None


def test_industry_flow_is_point_in_time_stable() -> None:
    leader, events = _signal(seed=12)
    follower = _lag(leader, 2, seed=13)
    frames = {
        "LEAD": _frame(leader, event_indices=events),
        "FOLLOW": _frame(follower),
        "N1": _frame(np.zeros(len(leader))),
        "N2": _frame(np.zeros(len(leader))),
        "N3": _frame(np.zeros(len(leader))),
    }
    cutoff = frames["LEAD"]["date"].iloc[-15]
    assignments = {code: ("chips", "반도체") for code in frames}
    full = compute_industry_lead_lag(
        frames,
        names={code: code for code in frames},
        assignments=assignments,
        as_of_date=cutoff,
    )
    truncated = compute_industry_lead_lag(
        {
            code: frame[frame["date"] <= cutoff].copy()
            for code, frame in frames.items()
        },
        names={code: code for code in frames},
        assignments=assignments,
        as_of_date=cutoff,
    )
    assert asdict(full.industries[0]) == asdict(truncated.industries[0])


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
