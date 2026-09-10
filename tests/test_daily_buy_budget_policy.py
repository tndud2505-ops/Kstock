from __future__ import annotations

from datetime import datetime, timedelta, timezone

from domains.risk.daily_buy_budget_policy import (
    buy_budget_usage_for_recent_sessions,
    cap_buy_qty_to_remaining_budget,
    committed_buy_notional_today,
    daily_buy_budget_usage_today,
    shared_buy_budget_limits,
)
from domains.risk.risk_service_application import RiskService


KST = timezone(timedelta(hours=9))
NOW = datetime(2026, 7, 30, 10, 0, tzinfo=KST)


def test_committed_buy_notional_counts_shortterm_and_longterm_working_orders() -> None:
    rows = [
        {
            "ts": "2026-07-30T09:01:00+09:00",
            "action": "BUY",
            "strategy_scope": "longterm",
            "qty": 2,
            "submitted_price": 80_000,
            "status": "SUBMITTED",
            "fill_pending": True,
        },
        {
            "ts": "2026-07-30T09:20:00+09:00",
            "action": "BUY",
            "strategy_scope": "shortterm",
            "qty": 1,
            "price": 120_000,
            "status": "FILLED",
            "filled_qty": 1,
            "fill_price": 121_000,
        },
        {
            "ts": "2026-07-30T09:25:00+09:00",
            "action": "SELL",
            "strategy_scope": "shortterm",
            "qty": 1,
            "price": 130_000,
            "status": "FILLED",
        },
    ]

    assert committed_buy_notional_today(rows, now=NOW) == 281_000.0


def test_rejected_and_cancelled_unfilled_buys_release_budget_but_partial_fill_does_not() -> None:
    rows = [
        {
            "ts": "2026-07-30T09:01:00+09:00",
            "action": "BUY",
            "qty": 3,
            "submitted_price": 50_000,
            "status": "REJECTED",
        },
        {
            "ts": "2026-07-30T09:02:00+09:00",
            "action": "BUY",
            "qty": 3,
            "submitted_price": 50_000,
            "status": "CANCELLED",
        },
        {
            "ts": "2026-07-30T09:03:00+09:00",
            "action": "BUY",
            "qty": 3,
            "submitted_price": 50_000,
            "status": "CANCELLED",
            "filled_qty": 1,
            "fill_price": 49_000,
        },
    ]

    assert committed_buy_notional_today(rows, now=NOW) == 49_000.0


def test_pre_submission_authorization_blocks_do_not_reserve_buy_budget_directly() -> None:
    rows = [
        {
            "ts": "2026-07-30T09:40:00+09:00",
            "action": "BUY",
            "status": status,
            "qty": 10,
            "submitted_price": 100_000,
            "broker_mode": "real",
        }
        for status in ("ORDER_NOT_AUTHORIZED", "RISK_BLOCKED", "BLOCKED")
    ]

    assert committed_buy_notional_today(rows, now=NOW) == 0.0


def test_budget_qty_cap_never_rounds_above_remaining_won_budget() -> None:
    capped = cap_buy_qty_to_remaining_budget(
        requested_qty=5,
        price=80_000,
        remaining_budget_krw=300_000,
    )

    assert capped == 3
    assert capped * 80_000 <= 300_000


def test_market_regime_exposes_shared_daily_budget_bands() -> None:
    service = RiskService()

    defensive = service.assess_market_regime(
        actionable_candidates_count=1,
        top_candidate_score=60,
    )
    neutral = service.assess_market_regime(
        actionable_candidates_count=3,
        top_candidate_score=64,
    )
    good = service.assess_market_regime(
        actionable_candidates_count=6,
        top_candidate_score=70,
    )

    assert defensive.daily_new_buy_target_krw == 200_000.0
    assert defensive.daily_new_buy_cap_krw == 300_000.0
    assert defensive.effective_minimum_order_notional_krw == 100_000.0
    assert neutral.daily_new_buy_target_krw == 400_000.0
    assert neutral.daily_new_buy_cap_krw == 500_000.0
    assert good.daily_new_buy_target_krw == 700_000.0
    assert good.daily_new_buy_cap_krw == 900_000.0
    assert good.daily_new_buy_target_krw < good.daily_new_buy_cap_krw


def test_weak_market_context_prevents_good_budget_even_with_many_candidates() -> None:
    regime = RiskService().assess_market_regime(
        actionable_candidates_count=8,
        top_candidate_score=75,
        market_risk_off_score=72,
        group_breadth_weakness_score=68,
        context_weakening_score=70,
    )

    assert regime.name == "defensive"
    assert regime.daily_new_buy_cap_krw == 300_000.0


def test_good_budget_is_a_target_not_a_forced_minimum() -> None:
    regime = RiskService().assess_market_regime(
        actionable_candidates_count=6,
        top_candidate_score=70,
    )

    assert regime.allow_new_buys is True
    assert regime.daily_new_buy_target_krw == 700_000.0
    assert not hasattr(regime, "minimum_daily_spend_krw")


def test_filled_sell_releases_rolling_budget_from_the_next_session_only() -> None:
    rows = [
        {
            "ts": "2026-07-06T10:00:00+09:00",
            "action": "BUY",
            "strategy_scope": "shortterm",
            "qty": 10,
            "filled_qty": 10,
            "fill_price": 100_000,
            "status": "FILLED",
        },
        {
            "ts": "2026-07-30T10:00:00+09:00",
            "filled_at": "2026-07-30T10:00:00+09:00",
            "action": "SELL",
            "strategy_scope": "shortterm",
            "qty": 10,
            "filled_qty": 10,
            "fill_price": 120_000,
            "status": "FILLED",
        },
        {
            "ts": "2026-07-30T09:30:00+09:00",
            "action": "BUY",
            "strategy_scope": "shortterm",
            "qty": 10,
            "submitted_price": 100_000,
            "status": "CANCELLED",
        },
    ]

    same_session_limits = shared_buy_budget_limits(
        rows,
        daily_cap_krw=500_000,
        rolling_5_session_cap_krw=2_000_000,
        rolling_20_session_cap_krw=1_000_000,
        now=NOW,
        strategy_scope="shortterm",
        strategy_share_ratio=1.0,
    )

    assert same_session_limits["effective_remaining_krw"] == 0.0
    assert (
        same_session_limits["periods"]["rolling_20_session"]["total_committed_krw"]
        == 1_000_000.0
    )

    next_session_limits = shared_buy_budget_limits(
        rows,
        daily_cap_krw=500_000,
        rolling_5_session_cap_krw=2_000_000,
        rolling_20_session_cap_krw=1_000_000,
        now=datetime(2026, 7, 31, 10, 0, tzinfo=KST),
        strategy_scope="shortterm",
        strategy_share_ratio=1.0,
    )

    rolling_20 = next_session_limits["periods"]["rolling_20_session"]
    assert rolling_20["total_gross_buy_committed_krw"] == 1_000_000.0
    assert rolling_20["total_recycled_sell_krw"] == 1_200_000.0
    assert rolling_20["total_committed_krw"] == 0.0
    assert next_session_limits["effective_remaining_krw"] == 500_000.0
    assert cap_buy_qty_to_remaining_budget(
        requested_qty=1,
        price=50_000,
        remaining_budget_krw=next_session_limits["effective_remaining_krw"],
    ) == 1


def test_same_day_sell_never_replenishes_the_daily_buy_cap() -> None:
    rows = [
        {
            "ts": "2026-07-30T09:20:00+09:00",
            "action": "BUY",
            "strategy_scope": "shortterm",
            "qty": 4,
            "filled_qty": 4,
            "fill_price": 100_000,
            "status": "FILLED",
        },
        {
            "ts": "2026-07-30T14:00:00+09:00",
            "filled_at": "2026-07-30T14:00:00+09:00",
            "action": "SELL",
            "strategy_scope": "shortterm",
            "qty": 4,
            "filled_qty": 4,
            "fill_price": 105_000,
            "status": "FILLED",
        },
    ]

    limits = shared_buy_budget_limits(
        rows,
        daily_cap_krw=500_000,
        rolling_5_session_cap_krw=1_000_000,
        rolling_20_session_cap_krw=2_000_000,
        now=NOW,
        strategy_scope="shortterm",
        strategy_share_ratio=1.0,
    )

    assert limits["periods"]["daily"]["total_committed_krw"] == 400_000.0
    assert limits["periods"]["daily"]["total_recycled_sell_krw"] == 0.0
    assert limits["periods"]["rolling_5_session"]["total_recycled_sell_krw"] == 0.0
    assert limits["periods"]["rolling_20_session"]["total_recycled_sell_krw"] == 0.0
    assert limits["periods"]["daily"]["lane_recycled_sell_krw"] == 0.0
    assert limits["periods"]["rolling_5_session"]["lane_recycled_sell_krw"] == 0.0
    assert limits["periods"]["rolling_20_session"]["lane_recycled_sell_krw"] == 0.0
    assert limits["effective_remaining_krw"] == 100_000.0


def test_sell_recycling_uses_fill_session_not_submission_session() -> None:
    rows = [
        {
            "ts": "2026-07-29T14:50:00+09:00",
            "filled_at": "2026-07-30T09:10:00+09:00",
            "action": "SELL",
            "strategy_scope": "shortterm",
            "qty": 2,
            "filled_qty": 2,
            "fill_price": 100_000,
            "status": "FILLED",
        }
    ]

    same_session = shared_buy_budget_limits(
        rows,
        daily_cap_krw=500_000,
        rolling_5_session_cap_krw=3_000_000,
        rolling_20_session_cap_krw=12_000_000,
        now=NOW,
        strategy_scope="shortterm",
        strategy_share_ratio=1.0,
    )
    next_session = shared_buy_budget_limits(
        rows,
        daily_cap_krw=500_000,
        rolling_5_session_cap_krw=3_000_000,
        rolling_20_session_cap_krw=12_000_000,
        now=datetime(2026, 7, 31, 10, 0, tzinfo=KST),
        strategy_scope="shortterm",
        strategy_share_ratio=1.0,
    )

    assert same_session["periods"]["rolling_5_session"]["lane_recycled_sell_krw"] == 0.0
    assert next_session["periods"]["rolling_5_session"]["lane_recycled_sell_krw"] == 200_000.0


def test_only_actual_filled_sell_quantity_recycles_budget() -> None:
    rows = [
        {
            "ts": "2026-07-29T10:00:00+09:00",
            "action": "SELL",
            "strategy_scope": "shortterm",
            "qty": 3,
            "submitted_price": 100_000,
            "status": status,
            "fill_pending": status in {"SUBMITTED", "PENDING"},
        }
        for status in ("SUBMITTED", "PENDING", "REJECTED")
    ]
    rows.append(
        {
            "ts": "2026-07-29T11:00:00+09:00",
            "filled_at": "2026-07-29T11:05:00+09:00",
            "action": "SELL",
            "strategy_scope": "shortterm",
            "qty": 5,
            "filled_qty": 2,
            "fill_price": 110_000,
            "remaining_qty": 3,
            "status": "PARTIAL",
            "fill_pending": True,
        }
    )

    limits = shared_buy_budget_limits(
        rows,
        daily_cap_krw=500_000,
        rolling_5_session_cap_krw=3_000_000,
        rolling_20_session_cap_krw=12_000_000,
        now=NOW,
        strategy_scope="shortterm",
        strategy_share_ratio=1.0,
    )

    assert limits["periods"]["rolling_5_session"]["lane_recycled_sell_krw"] == 220_000.0


def test_prior_session_sell_recycling_is_scoped_by_strategy_lane() -> None:
    rows = [
        {
            "ts": "2026-07-29T10:00:00+09:00",
            "filled_at": "2026-07-29T10:00:00+09:00",
            "action": "SELL",
            "strategy_scope": scope,
            "qty": 1,
            "filled_qty": 1,
            "fill_price": price,
            "status": "FILLED",
        }
        for scope, price in (("shortterm", 120_000), ("longterm", 300_000))
    ]

    limits = shared_buy_budget_limits(
        rows,
        daily_cap_krw=1_000_000,
        rolling_5_session_cap_krw=3_000_000,
        now=NOW,
        strategy_scope="shortterm",
        strategy_share_ratio=1.0,
    )
    rolling = limits["periods"]["rolling_5_session"]

    assert rolling["total_recycled_sell_krw"] == 420_000.0
    assert rolling["lane_recycled_sell_krw"] == 120_000.0


def test_rolling_window_uses_configured_krx_closed_dates(monkeypatch) -> None:
    monkeypatch.setenv("KIWOM_KRX_MARKET_CLOSED_DATES", "20260729")
    rows = [
        {
            "ts": "2026-07-28T10:00:00+09:00",
            "action": "BUY",
            "strategy_scope": "shortterm",
            "qty": 1,
            "filled_qty": 1,
            "fill_price": 100_000,
            "status": "FILLED",
        }
    ]

    usage = buy_budget_usage_for_recent_sessions(
        rows,
        sessions=2,
        now=NOW,
        strategy_scope="shortterm",
    )

    assert usage["committed_krw"] == 100_000.0


def test_pre_submission_authorization_blocks_do_not_reserve_buy_budget() -> None:
    rows = [
        {
            "ts": "2026-07-30T09:40:00+09:00",
            "action": "BUY",
            "status": "ORDER_NOT_AUTHORIZED",
            "qty": 10,
            "submitted_price": 100_000,
            "broker_mode": "real",
        },
        {
            "ts": "2026-07-30T09:41:00+09:00",
            "action": "BUY",
            "status": "RISK_BLOCKED",
            "qty": 10,
            "submitted_price": 100_000,
            "broker_mode": "real",
        },
        {
            "ts": "2026-07-30T09:42:00+09:00",
            "action": "BUY",
            "status": "BLOCKED",
            "qty": 10,
            "submitted_price": 100_000,
            "broker_mode": "real",
        },
    ]

    usage = daily_buy_budget_usage_today(rows, now=NOW)

    assert usage == {"filled_krw": 0.0, "reserved_krw": 0.0, "committed_krw": 0.0}


def test_strategy_lane_usage_does_not_double_count_other_lane() -> None:
    rows = [
        {
            "ts": "2026-07-30T09:10:00+09:00",
            "action": "BUY",
            "strategy_scope": "longterm",
            "qty": 3,
            "filled_qty": 3,
            "fill_price": 100_000,
            "status": "FILLED",
        },
        {
            "ts": "2026-07-30T09:20:00+09:00",
            "action": "BUY",
            "strategy_scope": "shortterm",
            "qty": 1,
            "filled_qty": 1,
            "fill_price": 100_000,
            "status": "FILLED",
        },
    ]

    limits = shared_buy_budget_limits(
        rows,
        daily_cap_krw=1_000_000,
        now=NOW,
        strategy_scope="shortterm",
        strategy_share_ratio=0.5,
    )
    daily = limits["periods"]["daily"]

    assert daily["total_committed_krw"] == 400_000.0
    assert daily["lane_committed_krw"] == 100_000.0
    assert daily["total_remaining_krw"] == 600_000.0
    assert daily["lane_remaining_krw"] == 400_000.0
    assert limits["effective_remaining_krw"] == 400_000.0
    assert buy_budget_usage_for_recent_sessions(
        rows,
        sessions=1,
        now=NOW,
        strategy_scope="longterm",
    )["committed_krw"] == 300_000.0


def test_legacy_engine_buys_consume_lane_budget_without_rewriting_journal() -> None:
    rows = [
        dict(ts=NOW.isoformat(), action="BUY", reason="rule_engine_buy",
             qty=8, filled_qty=8, fill_price=100_000, status="FILLED"),
        dict(ts=NOW.isoformat(), action="BUY", reason="rule_engine_buy",
             qty=2, submitted_price=100_000, status="SUBMITTED", fill_pending=True),
        dict(ts=NOW.isoformat(), action="BUY", reason="rule_engine_buy",
             metadata={"strategy_scope": "longterm"}, qty=1, filled_qty=1,
             fill_price=100_000, status="FILLED"),
    ]
    limits = shared_buy_budget_limits(rows, daily_cap_krw=2_000_000, now=NOW,
                                     strategy_scope="shortterm", strategy_share_ratio=0.6)
    assert limits["periods"]["daily"]["lane_committed_krw"] == 1_000_000
    assert limits["effective_remaining_krw"] == 200_000
    assert all("strategy_scope" not in row for row in rows)
    rows.append(dict(ts=NOW.isoformat(), action="BUY", reason="rule_engine_buy",
                     qty=5, filled_qty=5, fill_price=100_000, status="FILLED"))
    limits = shared_buy_budget_limits(rows, daily_cap_krw=2_000_000, now=NOW,
                                     strategy_scope="shortterm", strategy_share_ratio=0.6)
    assert limits["periods"]["daily"]["total_remaining_krw"] == 400_000
    assert limits["periods"]["daily"]["lane_committed_krw"] == 1_500_000
    assert limits["effective_remaining_krw"] == 0
