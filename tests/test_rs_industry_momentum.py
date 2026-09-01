from __future__ import annotations

import pandas as pd
import json

from domains.rs.rs_logic_domain import (
    INDUSTRY_MOMENTUM_MODEL_VERSION,
    IndustryMomentumConfig,
    compute_industry_momentum_groups,
    compute_leader_confidence_score,
    compute_volume_confirmation_score,
)
from shared.models import SymbolMeta
from domains.rs.rs_model_policy import (
    LEGACY_RS_MODEL_VERSION,
    industry_model_promotion_is_eligible,
    load_rs_model_policy,
)


def _frame(*, daily_return: float, volume_ratio: float = 1.2, periods: int = 80) -> pd.DataFrame:
    dates = pd.bdate_range("2026-01-02", periods=periods)
    closes = [100.0]
    for _ in range(1, periods):
        closes.append(closes[-1] * (1.0 + daily_return))
    base_volume = 100_000.0
    volumes = [base_volume] * (periods - 5) + [base_volume * volume_ratio] * 5
    return pd.DataFrame({"date": dates, "close": closes, "volume": volumes})


def test_volume_confirmation_prefers_moderate_confirmation_over_heat() -> None:
    assert compute_volume_confirmation_score(1.2) == 100.0
    assert compute_volume_confirmation_score(0.0) == 0.0
    assert compute_volume_confirmation_score(0.5) == 0.0
    assert compute_volume_confirmation_score(3.0) == 0.0
    assert compute_volume_confirmation_score(4.0) == 0.0
    assert compute_volume_confirmation_score(1.0) > compute_volume_confirmation_score(0.7)
    assert compute_volume_confirmation_score(None) == 0.0


def test_leader_confidence_uses_sample_size_and_leadership_separation() -> None:
    close_race = compute_leader_confidence_score({"A": 80.0, "B": 79.0, "C": 60.0})
    clear_leader = compute_leader_confidence_score({"A": 90.0, "B": 70.0, "C": 60.0})

    assert close_race is not None
    assert clear_leader is not None
    assert clear_leader > close_race
    assert compute_leader_confidence_score({"A": 90.0}) is None


def test_industry_momentum_scores_strong_industry_and_selects_price_led_leader() -> None:
    price_map = {
        "A1": _frame(daily_return=0.006, volume_ratio=1.0),
        "A2": _frame(daily_return=0.004, volume_ratio=1.2),
        "A3": _frame(daily_return=0.002, volume_ratio=1.2),
        "B1": _frame(daily_return=-0.001, volume_ratio=1.2),
        "B2": _frame(daily_return=-0.002, volume_ratio=1.2),
        "B3": _frame(daily_return=-0.003, volume_ratio=1.2),
    }
    meta_map = {
        code: SymbolMeta(code=code, name=code, industry="산업 A" if code.startswith("A") else "산업 B")
        for code in price_map
    }
    assignments = {
        code: ("industry_a", "산업 A") if code.startswith("A") else ("industry_b", "산업 B")
        for code in price_map
    }

    groups = compute_industry_momentum_groups(
        price_map,
        meta_map,
        assignments=assignments,
        config=IndustryMomentumConfig(min_group_size=3),
    )
    by_group = {group.group_key: group for group in groups}
    strong = by_group["industry_a"]
    weak = by_group["industry_b"]
    strong_items = {item.code: item for item in strong.items}

    assert strong.leader_code == "A1"
    assert strong_items["A1"].is_leader is True
    assert strong_items["A1"].rs_model_version == INDUSTRY_MOMENTUM_MODEL_VERSION
    assert strong_items["A1"].stock_leadership_score > strong_items["A2"].stock_leadership_score
    assert strong_items["A1"].industry_momentum_score > weak.items[0].industry_momentum_score
    assert strong_items["A1"].leader_confidence is not None
    assert strong_items["A1"].total_score == round(
        (strong_items["A1"].industry_momentum_score or 0.0) * 0.6
        + (strong_items["A1"].stock_leadership_score or 0.0) * 0.4,
        1,
    )


def test_industry_momentum_marks_small_group_as_unscored() -> None:
    price_map = {
        "A1": _frame(daily_return=0.002),
        "A2": _frame(daily_return=0.001),
    }
    meta_map = {
        code: SymbolMeta(code=code, name=code, industry="소형 산업")
        for code in price_map
    }

    [group] = compute_industry_momentum_groups(
        price_map,
        meta_map,
        assignments={code: ("small", "소형 산업") for code in price_map},
        config=IndustryMomentumConfig(min_group_size=3),
    )

    assert group.leader_code is None
    assert all(item.total_score is None for item in group.items)
    assert all("group_too_small(2)" in item.notes for item in group.items)


def test_industry_momentum_handles_ties_missing_volume_and_session_gaps() -> None:
    tied = _frame(daily_return=0.002, volume_ratio=1.2)
    missing_volume = tied.drop(columns=["volume"])
    session_gap = tied.drop(index=[20]).reset_index(drop=True)
    price_map = {
        "A1": tied,
        "A2": tied.copy(),
        "A3": missing_volume,
        "A4": session_gap,
    }
    meta_map = {
        code: SymbolMeta(code=code, name=code, industry="산업 A")
        for code in price_map
    }

    [group] = compute_industry_momentum_groups(
        price_map,
        meta_map,
        assignments={code: ("industry_a", "산업 A") for code in price_map},
    )
    items = {item.code: item for item in group.items}

    assert items["A1"].stock_leadership_score == items["A2"].stock_leadership_score
    assert items["A3"].volume_ratio_5_20 is None
    assert items["A3"].volume_confirmation_score == 0.0
    assert items["A4"].stock_return_60d is not None
    assert sum(item.is_leader for item in group.items) == 1


def test_industry_momentum_uses_only_rows_at_or_before_as_of_date() -> None:
    stable = _frame(daily_return=0.001)
    shocked = stable.copy()
    future_date = pd.Timestamp(shocked["date"].iloc[-1]) + pd.Timedelta(days=1)
    shocked.loc[len(shocked)] = {
        "date": future_date,
        "close": float(shocked["close"].iloc[-1]) * 5.0,
        "volume": 10_000_000.0,
    }
    price_map = {"A1": shocked, "A2": stable, "A3": stable}
    meta_map = {
        code: SymbolMeta(code=code, name=code, industry="산업 A")
        for code in price_map
    }
    assignments = {code: ("industry_a", "산업 A") for code in price_map}

    [group] = compute_industry_momentum_groups(
        price_map,
        meta_map,
        assignments=assignments,
        as_of_date=stable["date"].iloc[-1],
    )
    items = {item.code: item for item in group.items}

    assert items["A1"].stock_return_20d == items["A2"].stock_return_20d
    assert items["A1"].volume_ratio_5_20 == items["A2"].volume_ratio_5_20


def _eligible_promotion_payload() -> dict[str, object]:
    fingerprint = "a" * 64
    return {
        "candidate_model": INDUSTRY_MOMENTUM_MODEL_VERSION,
        "taxonomy_coverage_ratio": 1.0,
        "minimum_bucket_size": 3,
        "point_in_time_membership": True,
        "lookahead_free": True,
        "execution_price_basis": "next_session_open",
        "fees_slippage_included": True,
        "chronological_fold_count": 3,
        "candidate_top_rs_return_win_count": 2,
        "candidate_aggregate_net_return": 1.0,
        "legacy_aggregate_net_return": 0.5,
        "candidate_max_drawdown_degradation_pct": 5.0,
        "backend_browser_max_score_delta": 0.01,
        "formula_fingerprint": fingerprint,
        "taxonomy_fingerprint": fingerprint,
        "universe_fingerprint": fingerprint,
        "data_fingerprint": fingerprint,
    }


def test_promotion_gate_rejects_current_gross_non_pit_evidence() -> None:
    payload = _eligible_promotion_payload()
    payload["fees_slippage_included"] = False
    payload["point_in_time_membership"] = False

    assert industry_model_promotion_is_eligible(payload) is False


def test_policy_activates_industry_model_only_with_sealed_evidence(tmp_path) -> None:
    policy_path = tmp_path / "policy.json"
    evidence_path = tmp_path / "evidence.json"
    fingerprints = {
        key: "a" * 64
        for key in (
            "formula_fingerprint",
            "taxonomy_fingerprint",
            "universe_fingerprint",
            "data_fingerprint",
        )
    }
    policy_path.write_text(
        json.dumps(
            {
                "active_model": INDUSTRY_MOMENTUM_MODEL_VERSION,
                "shadow_model": LEGACY_RS_MODEL_VERSION,
                "promotion_status": "promoted",
                "approved_fingerprints": fingerprints,
            }
        ),
        encoding="utf-8",
    )

    assert load_rs_model_policy(policy_path, promotion_evidence_path=evidence_path).active_model == LEGACY_RS_MODEL_VERSION

    evidence_path.write_text(json.dumps(_eligible_promotion_payload()), encoding="utf-8")

    assert load_rs_model_policy(policy_path, promotion_evidence_path=evidence_path).active_model == INDUSTRY_MOMENTUM_MODEL_VERSION
