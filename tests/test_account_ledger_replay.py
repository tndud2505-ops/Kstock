from __future__ import annotations

from copy import deepcopy

from domains.strategy_parameters.account_ledger_replay import (
    AccountLedgerReplayPolicy,
    replay_account_ledger,
    summarize_holdings_goal,
)
from scripts.check_deployment_holdings_goal import (
    build_deployment_holdings_goal_check,
    historical_goal_evidence,
)


def test_holdings_goal_uses_session_40_after_sells_not_turnover_or_pending() -> None:
    from scripts.run_trading_parameter_harness import run_holdings_goal_scenarios

    report = run_holdings_goal_scenarios()
    from domains.risk.premarket_parameter_policy import load_premarket_parameter_config

    config = load_premarket_parameter_config()
    configured_capacities = {
        "shortterm": config["shortterm"]["trade"]["defaults"]["maximum_positions"],
        "longterm": config["longterm"]["portfolio"]["defaults"]["maximum_positions"],
    }
    assert report["scope"] == "combined_shortterm_longterm_capacity_stress"
    assert report["position_capacities"] == configured_capacities
    assert report["position_capacity"] == sum(configured_capacities.values())
    strong = report["scenarios"]["strong_cash_start"]
    assert strong["goal"]["status"] == "within_goal"
    assert strong["goal"]["shortfall_krw"] == 0
    assert all(
        strong["goal"]["checkpoint_holdings_by_scope_krw"][scope] > 0
        for scope in ("shortterm", "longterm")
    )
    assert max(row["position_count"] for row in strong["sessions"]) <= report[
        "position_capacity"
    ]
    assert max(
        row["position_count_by_scope"]["shortterm"] for row in strong["sessions"]
    ) <= configured_capacities["shortterm"]
    assert max(
        row["position_count_by_scope"]["longterm"] for row in strong["sessions"]
    ) <= configured_capacities["longterm"]
    assert report["orders_authorized"] is False
    assert report["promotion_eligible"] is False
    for scenario in report["scenarios"].values():
        assert scenario["completeness"] is True
        goal = scenario["goal"]
        assert goal["observed_sessions"] == 40
        assert goal["checkpoint_holdings_krw"] == scenario["sessions"][39]["market_value"]
        assert goal["forced_buy"] is False and goal["forced_sell"] is False
        assert goal["target_min_krw"] == 30000000
        assert goal["target_max_krw"] == 40000000
    weak = report["scenarios"]["weak_market"]
    assert not any(event["event"] == "buy_fill" for event in weak["events"])
    sell = report["scenarios"]["protective_sell"]
    assert any(event["event"] == "sell" for event in sell["events"])
    assert sell["goal"]["status"] == "below_goal"
    pending = report["scenarios"]["pending_cash"]
    assert any(event["event"] == "buy_pending" for event in pending["events"])
    assert any(event.get("reason") == "available_cash" for event in pending["events"])
    assert pending["goal"]["checkpoint_holdings_krw"] == 0
    assert pending["goal"]["checkpoint_reserved_cash_krw"] > 0
    outage = report["scenarios"]["data_outage"]
    outage_dates = {row["date"] for row in outage["sessions"][10:20]}
    assert not any(event["event"] == "buy_fill" and event["date"] in outage_dates for event in outage["events"])


def test_combined_replay_enforces_lane_position_caps() -> None:
    sessions = [
        {
            "date": "2026-07-01",
            "bars": [
                _bar("S1", 100, 100, 100, 100),
                _bar("S2", 100, 100, 100, 100),
                _bar("L1", 100, 100, 100, 100),
                _bar("L2", 100, 100, 100, 100),
            ],
            "buy_orders": [
                _buy("S-1", "S1", 1, 100, status="filled", strategy_scope="shortterm"),
                _buy("S-2", "S2", 1, 100, status="filled", strategy_scope="shortterm"),
                _buy("L-1", "L1", 1, 100, status="filled", strategy_scope="longterm"),
                _buy("L-2", "L2", 1, 100, status="filled", strategy_scope="longterm"),
            ],
        }
    ]
    result = replay_account_ledger(
        initial_cash=1_000,
        sessions=sessions,
        policy=_policy(
            max_positions=4,
            shortterm_max_positions=1,
            longterm_max_positions=1,
            daily_committed_buy_cap=1_000,
            rolling_5_session_committed_buy_cap=1_000,
            rolling_20_session_committed_buy_cap=1_000,
        ),
    )

    assert result["completeness"] is True
    assert result["position_count_by_scope"] == {
        "shortterm": 1,
        "longterm": 1,
        "unscoped": 0,
    }
    assert sorted(
        event["reason"]
        for event in result["events"]
        if event["event"] == "buy_blocked"
    ) == ["longterm_max_positions", "shortterm_max_positions"]


def test_deployment_goal_check_uses_both_lanes_without_authorizing_orders() -> None:
    result = build_deployment_holdings_goal_check(source_commit="a" * 40)

    assert result["deployment_admission"] == "pass"
    assert result["goal_outcome_blocks_deployment"] is False
    assert result["orders_authorized"] is False
    assert result["forced_buy"] is False
    assert result["forced_sell"] is False
    assert result["position_capacities"] == {
        "shortterm": 24,
        "longterm": 16,
    }
    strong = result["structural_replay"]["scenarios"]["strong_cash_start"]
    assert strong["status"] == "within_goal"
    assert strong["shortfall_krw"] == 0
    assert strong["checkpoint_holdings_by_scope_krw"]["shortterm"] > 0
    assert strong["checkpoint_holdings_by_scope_krw"]["longterm"] > 0
    assert len(strong["daily_records"]) == 40
    assert strong["daily_records"][-1]["holdings_krw"] == 33_320_000
    assert strong["daily_records"][-1]["shortfall_krw"] == 0
    weak_daily = result["structural_replay"]["scenarios"]["weak_market"][
        "daily_records"
    ]
    assert weak_daily[0]["buy_block_reasons"] == {
        "market_strength_below_activity_condition": 1
    }
    outage_daily = result["structural_replay"]["scenarios"]["data_outage"][
        "daily_records"
    ]
    assert outage_daily[10]["buy_block_reasons"]["data_readiness_unavailable"] == 1
    assert result["historical_replay"] == {
        "status": "unavailable",
        "reason": "latest_parameter_harness_report_unavailable",
        "candidates": [],
    }


def test_historical_goal_prefers_shared_account_evidence() -> None:
    goal = {
        "status": "below_goal",
        "checkpoint_holdings_krw": 25_000_000,
        "shortfall_krw": 5_000_000,
        "buy_block_reasons": {"score_below_threshold": 3},
    }
    evidence = historical_goal_evidence(
        {
            "generated_at": "2026-09-14T12:00:00+09:00",
            "shortterm": {"holdings_goal": {**goal, "checkpoint_holdings_krw": 10}},
            "shared_allocation": {
                "final_holdout": {
                    "candidate_specific": True,
                    "research_candidate_intent_count": 8,
                    "holdings_goal": goal,
                },
            },
        }
    )

    assert evidence["status"] == "available"
    assert len(evidence["candidates"]) == 1
    assert "/shared_allocation/" in evidence["candidates"][0]["path"]
    assert evidence["candidates"][0]["shortfall_krw"] == 5_000_000


def test_historical_goal_does_not_accept_single_lane_evidence_as_combined() -> None:
    evidence = historical_goal_evidence(
        {
            "generated_at": "2026-09-14T12:00:00+09:00",
            "shortterm": {
                "holdings_goal": {
                    "status": "within_goal",
                    "checkpoint_holdings_krw": 33_000_000,
                }
            },
        }
    )

    assert evidence["status"] == "unavailable"
    assert evidence["reason"] == "combined_historical_holdings_goal_not_found"


def test_incomplete_or_short_goal_evidence_never_claims_deadline_success() -> None:
    goal = dict(planning_capital_krw=50000000, horizon_sessions=40,
                target_min_ratio=.6, target_max_ratio=.8)
    row = dict(date="2026-01-05", market_value=35000000, cash=15000000,
               reserved_cash=0, equity=50000000)
    assert summarize_holdings_goal(dict(completeness=False, sessions=[row]), **goal)["status"] == "not_evaluable"
    assert summarize_holdings_goal(dict(completeness=True, sessions=[row]), **goal)["status"] == "in_progress"
    for invalid in (1, [None], [dict(row, market_value="nan")], [dict(row, market_value=-1)], [row, row]):
        assert summarize_holdings_goal(dict(completeness=True, sessions=invalid), **goal)["status"] == "not_evaluable"


def _policy(**overrides) -> AccountLedgerReplayPolicy:
    values = {
        "max_positions": 5,
        "daily_committed_buy_cap": 500,
        "rolling_5_session_committed_buy_cap": 600,
        "rolling_20_session_committed_buy_cap": 1_000,
        "buy_cost_bps": 100,
        "sell_cost_bps": 100,
    }
    values.update(overrides)
    return AccountLedgerReplayPolicy(**values)


def _buy(order_id: str, code: str, quantity: int, limit_price: float, **overrides) -> dict:
    row = {
        "order_id": order_id,
        "code": code,
        "quantity": quantity,
        "limit_price": limit_price,
        "status": "pending",
        "stop_loss": limit_price * 0.9,
        "target_1": limit_price * 1.1,
        "target_2": limit_price * 1.2,
        "trailing_stop_pct": 10,
        "max_holding_sessions": 10,
    }
    row.update(overrides)
    return row


def _position(code: str, **overrides) -> dict:
    row = {
        "code": code,
        "quantity": 1,
        "avg_price": 100,
        "stop_loss": 90,
        "target_1": 110,
        "target_2": 130,
        "trailing_stop_pct": 10,
        "max_holding_sessions": 20,
        "opened_on": "2026-07-01",
        "holding_sessions": 1,
        "highest_price": 100,
    }
    row.update(overrides)
    return row


def _bar(code: str, open_price: float, high: float, low: float, close: float) -> dict:
    return {"code": code, "open": open_price, "high": high, "low": low, "close": close}


def test_pending_reservation_and_committed_caps_are_stateful() -> None:
    sessions = [
        {
            "date": "2026-07-01",
            "bars": [],
            "buy_orders": [
                _buy("A-1", "000001", 4, 100),
                _buy("B-1", "000002", 1, 150),
            ],
        },
        {
            "date": "2026-07-02",
            "bars": [],
            "pending_updates": [
                {"order_id": "A-1", "status": "filled", "fill_price": 90},
            ],
            "buy_orders": [_buy("C-1", "000003", 3, 100)],
        },
    ]

    result = replay_account_ledger(initial_cash=1_000, sessions=sessions, policy=_policy())

    assert result["completeness"] is True
    assert result["ending_cash"] == 636.4
    assert result["reserved_cash"] == 0
    assert result["position_count"] == 1
    assert result["projected_position_count"] == 1
    assert result["pending_buy_count"] == 0
    assert result["costs"]["buy"] == 3.6
    assert result["committed_buy_by_session"] == [
        {"date": "2026-07-01", "amount": 360.0},
        {"date": "2026-07-02", "amount": 0.0},
    ]
    assert result["sessions"][0]["reserved_cash"] == 404.0
    assert result["sessions"][0]["available_cash"] == 596.0
    assert [event["reason"] for event in result["events"] if event["event"] == "buy_blocked"] == [
        "daily_committed_buy_cap", "rolling_5_session_committed_buy_cap",
    ]


def test_minimum_top_up_preserves_existing_plan_and_does_not_consume_position_slot() -> None:
    position = _position("A", partial_taken=True)
    result = replay_account_ledger(
        initial_cash=1000, initial_positions=[position],
        sessions=[dict(date="2026-07-02", bars=[_bar("A", 101, 101, 101, 101)],
                       buy_orders=[_buy("top", "A", 2, 100, status="filled", fill_price=95)])],
        policy=_policy(max_positions=1, minimum_position_notional_krw=300),
    )
    assert result["completeness"] is True
    held = result["positions"][0]
    assert held["quantity"] == 3 and held["avg_price"] == 96.6667
    assert held["stop_loss"] == position["stop_loss"]
    assert held["target_2"] == position["target_2"]
    assert held["partial_taken"] is True
    assert held["opened_on"] == position["opened_on"]
    assert result["market_value"] == 303
    for changed in (dict(position, quantity=3), dict(position, partial_fill_cleanup_required=True)):
        blocked = replay_account_ledger(
            initial_cash=1000, initial_positions=[changed],
            sessions=[dict(date="2026-07-02", bars=[_bar("A",101,101,101,101)],
                           buy_orders=[_buy("top", "A", 2, 100, status="filled")])],
            policy=_policy(minimum_position_notional_krw=300),
        )
        expected = "minimum_order_notional" if changed.get("partial_fill_cleanup_required") else "existing_or_pending_position"
        assert any(e.get("reason") == expected for e in blocked["events"])


def test_partial_fill_duplicate_then_cancel_matches_live_money_budget() -> None:
    from datetime import datetime
    from domains.risk.daily_buy_budget_policy import KST, buy_budget_usage_for_recent_sessions
    partial = dict(order_id="A-1", status="partially_filled", filled_quantity=1, fill_price=95)
    result = replay_account_ledger(
        initial_cash=1000,
        sessions=[
            dict(date="2026-07-01", bars=[], buy_orders=[_buy("A-1", "A", 2, 100)]),
            dict(date="2026-07-02", bars=[], pending_updates=[partial, dict(partial)]),
            dict(date="2026-07-03", bars=[_bar("A",100,100,100,100)],
                 pending_updates=[dict(order_id="A-1",status="cancelled")]),
        ], policy=_policy(),
    )
    assert result["completeness"] is True
    assert result["positions"][0]["quantity"] == 1
    assert result["ending_cash"] == 904.05
    assert result["sessions"][1]["reserved_cash"] == 101
    assert result["reserved_cash"] == 0
    assert len([e for e in result["events"] if e["event"] == "buy_fill"]) == 1
    live_rows = [dict(action="BUY", ts="2026-07-01", qty=2, filled_qty=1,
                      remaining_qty=0, status="CANCELLED", submitted_price=100, fill_price=95)]
    oracle = buy_budget_usage_for_recent_sessions(live_rows, sessions=5, now=datetime(2026,7,3,tzinfo=KST))
    assert result["sessions"][-1]["committed_buy"]["rolling_5_sessions"] == oracle["committed_krw"] == 95
    assert len([e for e in result["events"] if e["event"] == "buy_pending"]) == 1


def test_pending_top_up_changes_position_only_as_fills_arrive() -> None:
    original = _position("A")
    result = replay_account_ledger(initial_cash=1000, initial_positions=[original],
        policy=_policy(max_positions=1, minimum_position_notional_krw=300), sessions=[
            dict(date="2026-07-02",bars=[_bar("A",100,100,100,100)],buy_orders=[_buy("top","A",2,100)]),
            dict(date="2026-07-03",bars=[_bar("A",100,100,100,100)],
                 pending_updates=[dict(order_id="top",status="partially_filled",filled_quantity=1,fill_price=95)]),
            dict(date="2026-07-06",bars=[_bar("A",100,100,100,100)],
                 pending_updates=[dict(order_id="top",status="filled",filled_quantity=2,fill_price=96)]),
        ])
    assert result["completeness"] is True
    assert [s["market_value"] for s in result["sessions"]] == [100,200,300]
    assert result["positions"][0]["avg_price"] == 97.3333
    assert result["positions"][0]["opened_on"] == original["opened_on"]
    assert result["positions"][0]["target_2"] == original["target_2"]
    assert result["ending_cash"] == 806.08


def test_fixed_capital_uses_cost_basis_and_does_not_shrink_rolling_cap_to_gap() -> None:
    allocation = dict(target_exposure_ratio=.5, ceiling_ratio=.6, daily_hard_buy_ratio=.2,
                      rolling_5_buy_ratio=.3, rolling_20_buy_ratio=.4, ramp_sessions=40)
    result = replay_account_ledger(
        initial_cash=900, initial_positions=[_position("A", quantity=4, target_1=300, target_2=400)],
        sessions=[dict(date="2026-07-02", bars=[_bar("A",200,200,200,200)], buy_orders=[])],
        session_allocation_overrides={"2026-07-02":allocation},
        policy=_policy(planning_capital_krw=1000, strategy_remaining_capital_stop_krw=0),
    )
    cap = result["sessions"][0]["allocation_cap_evidence"]
    assert cap["allocation_capital_krw"] == 1000
    assert cap["starting_committed_exposure"] == 400
    assert cap["starting_exposure_ratio"] == .4
    assert cap["effective_daily_buy_cap_ratio"] == .1
    assert cap["effective_rolling_20_buy_cap_ratio"] == .4
    assert result["market_value"] == 800


def test_partial_terminal_cleanup_cannot_be_repaired_by_top_up() -> None:
    result = replay_account_ledger(initial_cash=1000, policy=_policy(minimum_position_notional_krw=300), sessions=[
        dict(date="2026-07-01", bars=[], buy_orders=[_buy("a", "A", 3, 100)]),
        dict(date="2026-07-02", bars=[], pending_updates=[dict(order_id="a",status="partially_filled",filled_quantity=1,fill_price=100)]),
        dict(date="2026-07-03", bars=[_bar("A",100,100,100,100)],
             pending_updates=[dict(order_id="a",status="cancelled")],
             buy_orders=[_buy("top", "A", 2, 100, status="filled")]),
        dict(date="2026-07-06", bars=[_bar("A",100,100,100,100)]),
    ])
    assert result["completeness"] is True
    assert sum(e.get("quantity",0) for e in result["events"] if e["event"] == "buy_fill") == 1
    assert any(e.get("reason") == "existing_or_pending_position" for e in result["events"])
    assert any(e.get("reason") == "under_minimum_partial_fill_cleanup" for e in result["events"])


def test_fixed_capital_floor_and_order_room_are_separate_from_cash() -> None:
    for held_qty, buy_qty, expected in ((9,1,"strategy_remaining_capital_at_or_below_stop_floor"),
                                        (8,1,None), (8,3,"strategy_remaining_capital")):
        result = replay_account_ledger(
            initial_cash=10000, initial_positions=[_position("A",quantity=held_qty)],
            sessions=[dict(date="2026-07-02", bars=[_bar("A",100,100,100,100)],
                           buy_orders=[_buy("b","B",buy_qty,100,status="filled")])],
            policy=_policy(planning_capital_krw=1000,strategy_remaining_capital_stop_krw=100),
        )
        assert result["completeness"] is True
        assert result["events"][-1].get("reason") == expected
        assert (result["events"][-1]["event"] == "buy_fill") is (expected is None)


def test_cumulative_fill_average_and_terminal_duplicate_do_not_double_debit() -> None:
    final = dict(order_id="a",status="filled",filled_quantity=4,fill_price=96)
    result = replay_account_ledger(initial_cash=1000,policy=_policy(),sessions=[
        dict(date="2026-07-01",bars=[],buy_orders=[_buy("a","A",4,100)]),
        dict(date="2026-07-02",bars=[],pending_updates=[dict(order_id="a",status="partially_filled",filled_quantity=2,fill_price=95)]),
        dict(date="2026-07-03",bars=[_bar("A",100,100,100,100)],pending_updates=[final]),
        dict(date="2026-07-06",bars=[_bar("A",100,100,100,100)],pending_updates=[dict(final)]),
    ])
    assert result["completeness"] is True
    assert result["ending_cash"] == 612.16
    assert result["positions"][0]["quantity"] == 4
    assert result["positions"][0]["avg_price"] == 96
    assert result["reserved_cash"] == 0
    assert [e["price"] for e in result["events"] if e["event"] == "buy_fill"] == [95,97]


def test_twenty_session_cap_uses_prior_zero_sessions_and_does_not_manufacture_room() -> None:
    prior = [
        {"date": "2026-06-15", "amount": 400},
        {"date": "2026-06-16", "amount": 0},
        {"date": "2026-06-17", "amount": 0},
        {"date": "2026-06-18", "amount": 0},
        {"date": "2026-06-19", "amount": 0},
        {"date": "2026-06-22", "amount": 0},
        {"date": "2026-06-23", "amount": 400},
        {"date": "2026-06-24", "amount": 0},
        {"date": "2026-06-25", "amount": 0},
        {"date": "2026-06-26", "amount": 0},
        {"date": "2026-06-29", "amount": 0},
        {"date": "2026-06-30", "amount": 0},
    ]
    sessions = [
        {
            "date": "2026-07-01",
            "bars": [],
            "buy_orders": [_buy("A-1", "000001", 1, 250)],
        }
    ]

    result = replay_account_ledger(
        initial_cash=1_000,
        sessions=sessions,
        policy=_policy(),
        prior_committed_buys=prior,
    )

    assert result["completeness"] is True
    assert result["pending_buy_count"] == 0
    blocked = next(event for event in result["events"] if event["event"] == "buy_blocked")
    assert blocked["reason"] == "rolling_20_session_committed_buy_cap"
    assert result["sessions"][0]["committed_buy"]["rolling_5_sessions"] == 0
    assert result["sessions"][0]["committed_buy"]["rolling_20_sessions"] == 800


def test_initial_pending_cancel_releases_unfilled_money_reservation() -> None:
    initial_pending = [
        {
            **_buy("A-1", "000001", 2, 100),
            "submitted_on": "2026-07-01",
        }
    ]
    sessions = [
        {
            "date": "2026-07-02",
            "bars": [],
            "pending_updates": [{"order_id": "A-1", "status": "cancelled"}],
            "buy_orders": [_buy("B-1", "000002", 5, 100)],
        }
    ]

    result = replay_account_ledger(
        initial_cash=1_000,
        sessions=sessions,
        policy=_policy(),
        initial_pending_buys=initial_pending,
    )

    assert result["completeness"] is True
    assert result["ending_cash"] == 1_000
    assert result["reserved_cash"] == 505
    assert result["pending_buy_count"] == 1
    assert result["committed_buy_by_session"] == [
        {"date": "2026-07-01", "amount": 0.0},
        {"date": "2026-07-02", "amount": 500.0},
    ]
    assert [event["event"] for event in result["events"]] == ["buy_cancel", "buy_pending"]


def test_completed_sell_recycles_rolling_cap_on_the_next_replay_session() -> None:
    sessions = [
        {
            "date": "2026-07-02",
            "bars": [_bar("000001", 100, 130, 99, 130)],
            "buy_orders": [
                _buy(
                    "B-1",
                    "000002",
                    5,
                    100,
                    status="filled",
                    fill_price=100,
                )
            ],
        },
        {
            "date": "2026-07-03",
            "bars": [],
            "buy_orders": [
                _buy(
                    "C-1",
                    "000003",
                    5,
                    100,
                    status="filled",
                    fill_price=100,
                )
            ],
        },
    ]

    result = replay_account_ledger(
        initial_cash=0,
        sessions=sessions,
        policy=_policy(
            daily_committed_buy_cap=500,
            rolling_5_session_committed_buy_cap=500,
            rolling_20_session_committed_buy_cap=500,
            buy_cost_bps=0,
            sell_cost_bps=0,
        ),
        initial_positions=[_position("000001", quantity=5)],
        prior_committed_buys=[{"date": "2026-07-01", "amount": 500}],
    )

    assert result["completeness"] is True
    blocked = [event for event in result["events"] if event["event"] == "buy_blocked"]
    assert blocked == [
        {
            "date": "2026-07-02",
            "event": "buy_blocked",
            "order_id": "B-1",
            "code": "000002",
            "committed_notional": 500.0,
            "reason": "rolling_5_session_committed_buy_cap",
        }
    ]
    assert any(
        event["event"] == "buy_fill" and event["order_id"] == "C-1"
        for event in result["events"]
    )
    assert result["recycled_sell_by_session"] == [
        {"date": "2026-07-01", "amount": 0.0},
        {"date": "2026-07-02", "amount": 650.0},
        {"date": "2026-07-03", "amount": 0.0},
    ]


def test_ratio_caps_follow_prior_ending_equity_sequentially() -> None:
    sessions = [
        {
            "date": "2026-07-01",
            "bars": [],
            "buy_orders": [
                _buy(
                    "A-1",
                    "000001",
                    1,
                    100,
                    status="filled",
                    fill_price=100,
                    stop_loss=1,
                    target_1=1_000,
                    target_2=2_000,
                )
            ],
        },
        {
            "date": "2026-07-02",
            "bars": [_bar("000001", 100, 200, 100, 200)],
            "buy_orders": [],
        },
        {
            "date": "2026-07-03",
            "bars": [_bar("000001", 200, 200, 200, 200)],
            "buy_orders": [
                _buy(
                    "B-1",
                    "000002",
                    1,
                    105,
                    status="filled",
                    fill_price=105,
                )
            ],
        },
    ]
    ratios = {
        session["date"]: {
            "daily_committed_buy_cap_ratio": 0.10,
            "rolling_5_session_committed_buy_cap_ratio": 1.0,
            "rolling_20_session_committed_buy_cap_ratio": 1.0,
        }
        for session in sessions
    }

    result = replay_account_ledger(
        initial_cash=1_000,
        sessions=sessions,
        policy=_policy(
            daily_committed_buy_cap=100,
            rolling_5_session_committed_buy_cap=1_000,
            rolling_20_session_committed_buy_cap=1_000,
            buy_cost_bps=0,
            sell_cost_bps=0,
        ),
        session_cap_ratio_overrides=ratios,
    )

    assert result["completeness"] is True
    assert [row["starting_equity"] for row in result["sessions"]] == [
        1_000,
        1_000,
        1_100,
    ]
    assert result["sessions"][2]["committed_buy_caps"]["daily"] == 110
    assert any(
        event["event"] == "buy_fill" and event["order_id"] == "B-1"
        for event in result["events"]
    )
    assert result["session_cap_ratio_overrides_applied"] is True


def test_allocation_caps_follow_candidate_starting_exposure_not_static_snapshot() -> None:
    sessions = [
        {
            "date": "2026-07-01",
            "bars": [],
            "buy_orders": [
                _buy(
                    "A-1",
                    "000001",
                    3,
                    100,
                    status="filled",
                    fill_price=100,
                )
            ],
        },
        {
            "date": "2026-07-02",
            "bars": [_bar("000001", 100, 101, 99, 100)],
            "buy_orders": [
                _buy(
                    "B-1",
                    "000002",
                    1,
                    100,
                    status="filled",
                    fill_price=100,
                )
            ],
        },
    ]
    allocation = {
        session["date"]: {
            "target_exposure_ratio": 0.30,
            "ceiling_ratio": 0.35,
            "daily_hard_buy_ratio": 0.30,
            "rolling_5_buy_ratio": 0.50,
            "rolling_20_buy_ratio": 0.80,
            "ramp_sessions": 1,
        }
        for session in sessions
    }

    result = replay_account_ledger(
        initial_cash=1_000,
        sessions=sessions,
        policy=_policy(
            daily_committed_buy_cap=1_000,
            rolling_5_session_committed_buy_cap=1_000,
            rolling_20_session_committed_buy_cap=1_000,
            buy_cost_bps=0,
            sell_cost_bps=0,
        ),
        session_allocation_overrides=allocation,
    )

    assert result["completeness"] is True
    assert result["session_allocation_overrides_applied"] is True
    second = result["sessions"][1]["allocation_cap_evidence"]
    assert second["starting_committed_exposure"] == 300
    assert second["starting_exposure_ratio"] == 0.3
    assert second["available_exposure_gap_ratio"] == 0
    assert any(
        event["event"] == "buy_blocked"
        and event["order_id"] == "B-1"
        and event["reason"] == "daily_committed_buy_cap"
        for event in result["events"]
    )


def test_stop_targets_trailing_and_max_hold_apply_costs_deterministically() -> None:
    positions = [
        _position("000001", quantity=2),
        _position("000002", quantity=4),
        _position("000003"),
        _position("000004", partial_taken=True, highest_price=120),
        _position("000005", max_holding_sessions=3, holding_sessions=2),
    ]
    sessions = [
        {
            "date": "2026-07-02",
            "bars": [
                _bar("000001", 100, 105, 89, 95),
                _bar("000002", 100, 111, 99, 108),
                _bar("000003", 100, 131, 99, 128),
                _bar("000004", 110, 112, 107, 109),
                _bar("000005", 100, 106, 99, 105),
            ],
        }
    ]

    result = replay_account_ledger(
        initial_cash=0,
        sessions=sessions,
        policy=_policy(max_positions=10),
        initial_positions=positions,
    )

    assert result["completeness"] is True
    assert result["ending_cash"] == 735.57
    assert result["realized_pnl"] == 35.57
    assert result["costs"] == {"buy": 0.0, "sell": 7.43, "total": 7.43}
    assert result["position_count"] == 1
    assert result["positions"][0]["code"] == "000002"
    assert result["positions"][0]["quantity"] == 2
    assert result["positions"][0]["partial_taken"] is True
    assert result["ending_equity"] == 951.57
    assert [event["reason"] for event in result["events"]] == [
        "stop_loss",
        "target_1",
        "target_2",
        "trailing_stop",
        "max_holding_sessions",
    ]


def test_stop_has_priority_when_daily_bar_also_crosses_targets() -> None:
    result = replay_account_ledger(
        initial_cash=0,
        sessions=[
            {
                "date": "2026-07-02",
                "bars": [_bar("000001", 100, 140, 80, 120)],
            }
        ],
        policy=_policy(),
        initial_positions=[_position("000001")],
    )

    assert result["completeness"] is True
    assert result["events"][0]["reason"] == "stop_loss"
    assert result["events"][0]["price"] == 90


def test_gap_below_stop_uses_open_instead_of_optimistic_stop_price() -> None:
    result = replay_account_ledger(
        initial_cash=0,
        sessions=[
            {
                "date": "2026-07-02",
                "bars": [_bar("000001", 80, 85, 70, 75)],
            }
        ],
        policy=_policy(),
        initial_positions=[_position("000001")],
    )

    assert result["completeness"] is True
    assert result["events"][0]["reason"] == "stop_loss"
    assert result["events"][0]["price"] == 80


def test_incomplete_inputs_return_false_and_explicit_blockers() -> None:
    missing_bar = replay_account_ledger(
        initial_cash=1_000,
        sessions=[{"date": "2026-07-02", "bars": []}],
        policy=_policy(),
        initial_positions=[_position("000001")],
    )
    missing_plan = replay_account_ledger(
        initial_cash=1_000,
        sessions=[
            {
                "date": "2026-07-02",
                "bars": [],
                "buy_orders": [
                    {key: value for key, value in _buy("A-1", "000001", 1, 100).items() if key != "target_2"}
                ],
            }
        ],
        policy=_policy(),
    )

    assert missing_bar["completeness"] is False
    assert missing_bar["blockers"] == ["2026-07-02:missing_bar_for_open_position:000001"]
    assert missing_plan["completeness"] is False
    assert any("target_2" in blocker for blocker in missing_plan["blockers"])

    non_iterable = replay_account_ledger(
        initial_cash=1_000,
        sessions=None,
        policy=_policy(),
    )
    assert non_iterable["completeness"] is False
    assert non_iterable["blockers"] == ["sessions:must_be_iterable"]


def test_same_inputs_produce_exact_same_ledger() -> None:
    sessions = [
        {
            "date": "2026-07-01",
            "bars": [],
            "buy_orders": [
                _buy("B-1", "000002", 1, 100),
                _buy("A-1", "000001", 1, 100),
            ],
        }
    ]

    first = replay_account_ledger(
        initial_cash=1_000,
        sessions=deepcopy(sessions),
        policy=_policy(),
    )
    second = replay_account_ledger(
        initial_cash=1_000,
        sessions=deepcopy(sessions),
        policy=_policy(),
    )

    assert first == second
    assert [event["order_id"] for event in first["events"]] == ["A-1", "B-1"]
