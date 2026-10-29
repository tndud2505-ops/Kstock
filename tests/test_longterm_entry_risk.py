import copy
from datetime import datetime, timedelta, timezone

import pandas as pd
import pytest

from domains.longterm.entry_risk_policy import (
    ADJUSTED_DAILY_BASIS, ENTRY_RISK_POLICY, loss_exit_confirmation, runup_guard, trading_sessions,
)
from domains.longterm.rebalance_logic_domain import build_rebalance_plan


def daily_frame():
    dates = trading_sessions("2026-03-01", "2026-06-30")[-64:]
    frame = pd.DataFrame({"date": dates, "close": [100.0]*64, "volume": [1000]*64})
    frame.attrs.update(price_basis=ADJUSTED_DAILY_BASIS,
                       basis_verified_from=dates[0], basis_verified_through=dates[-1])
    return frame


@pytest.mark.parametrize("last,base21,base63,allowed", [
    (130, 120, 100, False), (120, 100, 120, False), (119.999, 100, 100, True),
    (129.999, 120, 100, True), (130, 100, 100, False),
])
def test_runup_boundaries_or_and_release(last, base21, base63, allowed):
    frame = daily_frame()
    frame.loc[0, "close"], frame.loc[42, "close"], frame.loc[63, "close"] = base63, base21, last
    result = runup_guard(frame, source_session_date="2026-06-30")
    assert result["buy_allowed"] is allowed
    assert result["state"] in {"pass", "hold"}


@pytest.mark.parametrize("change", ["basis", "basis_range", "nan", "negative", "stale", "incomplete", "missing_session", "suspension"])
def test_runup_unknown_is_never_a_buy(change):
    frame = daily_frame()
    source = "2026-06-30"
    if change == "basis": frame.attrs.clear()
    if change == "basis_range": frame.attrs["basis_verified_from"] = "2026-06-29"
    if change == "nan": frame.loc[20, "close"] = float("nan")
    if change == "negative": frame.loc[20, "close"] = -10
    if change == "stale": source = "2026-07-01"
    if change == "incomplete": source = "2026-06-29"
    if change == "missing_session": frame = frame.drop(index=20)
    if change == "suspension": frame.loc[20, "volume"] = 0
    result = runup_guard(frame, source_session_date=source)
    assert result["state"] == "unknown"
    assert result["buy_allowed"] is False


def board(allowed=False):
    candidate = {"code": "005930", "close": 100, "longterm_score": 80, "trade_decision": "buy_or_add",
        "portfolio_score_action": "add", "price_as_of_date": "2026-06-30", "feature_as_of_date": "2026-06-30",
        "runup_guard": {"policy_version": ENTRY_RISK_POLICY, "buy_allowed": allowed,
                         "state": "pass" if allowed else "hold", "reason": "test_runup"}}
    return {"source_session_date": "2026-06-30", "generated_at": "2026-06-30T18:00:00+09:00",
        "candidates": [candidate], "scenario_review": {"scenarios": [{"scenario_id": "quality_core_monthly",
        "eligible_codes": ["005930"], "max_single_weight_pct": 10,
        "allocations": [{"code": "005930", "paper_weight_pct": 10}]}]}}


def test_waiting_only_original_selected_basket_releases_between_rebalances():
    payload = board()
    first = build_rebalance_plan(board=payload, positions=[], total_equity_krw=1_000_000,
                                 available_cash_krw=1_000_000, engine_budget_ratio=0.5)
    assert first["actions"][0]["qty"] == 0
    assert "005930" in first["waiting_candidates"]
    payload["candidates"][0]["runup_guard"]["buy_allowed"] = True
    payload["scenario_review"]["scenarios"][0]["allocations"].append({"code": "000660", "paper_weight_pct": 10})
    second = build_rebalance_plan(board=payload, positions=[], total_equity_krw=2_000_000,
        available_cash_krw=2_000_000, engine_budget_ratio=0.5, rebalance_due=False,
        waiting_candidates=first["waiting_candidates"])
    assert [a["code"] for a in second["actions"]] == ["005930"]
    assert second["actions"][0]["waitlist_released"] is True
    assert second["actions"][0]["qty"] == 0  # Sizing is deferred to current account at next open.
    payload["scenario_review"]["scenarios"][0]["eligible_codes"] = []
    third = build_rebalance_plan(board=payload, positions=[], total_equity_krw=2_000_000,
        available_cash_krw=2_000_000, rebalance_due=False, waiting_candidates=first["waiting_candidates"])
    assert not third["actions"]
    assert third["waiting_candidates"]["005930"]["reason"] == "current_scenario_eligibility_failed"


@pytest.mark.parametrize("decision,price,confirmed", [("exit",85,True),("exit",84,True),
    ("exit",85.001,False),("watch_only",80,False),("trim_hold",80,False)])
def test_loss_exit_requires_valid_exit_and_current_loss(decision, price, confirmed):
    candidate = {"trade_decision": decision, "price_as_of_date": "2026-06-30", "feature_as_of_date": "2026-06-30"}
    position = {"strategy_scope":"longterm","qty":10,"avg_price":100,"current_price":price}
    result = loss_exit_confirmation(candidate, position, source_session_date="2026-06-30")
    assert result["loss_exit_confirmed"] is confirmed
    assert not loss_exit_confirmation(candidate, {**position, "strategy_scope":"shortterm"},
                                      source_session_date="2026-06-30")["loss_exit_confirmed"]


def test_loss_exit_is_independent_of_weakness_and_minimum_holding():
    payload = board(True)
    candidate = payload["candidates"][0]
    candidate.update(trade_decision="exit", close=84, return_5d_pct=1, return_1m_pct=1, return_3m_pct=1)
    position = {"code":"005930", "strategy_scope":"longterm","qty":10,"avg_price":100,
                "current_price":84, "holding_sessions":1}
    plan = build_rebalance_plan(board=payload, positions=[position], total_equity_krw=1_000_000, available_cash_krw=0)
    action = plan["actions"][0]
    assert (action["action"], action["qty"], action["reason"]) == ("SELL",10,"state_exit_loss_confirmed")
    assert action["sell_guard"]["minimum_holding_exempt"]
    assert not action["sell_guard"]["plan_price_trigger_confirmed"]

@pytest.fixture
def contract_helper():
    from tests.test_longterm_engine_contract import LongTermEngineContractTests
    helper=LongTermEngineContractTests()
    yield helper
    helper.doCleanups()


def test_wait_release_is_executable_before_rebalance_rechecks_pending_and_current_holding(contract_helper):
    payload=board(False)
    positions,orders,submitted=[],[],[]
    service=contract_helper._build_service(board=payload,positions=positions,orders=orders,
        live_execution_enabled=True,submitter=lambda action: submitted.append(dict(action)) or
        {"ok":True,"status":"SUBMITTED","qty":action["qty"]})
    service._positions_provider=lambda:list(positions)
    service._orders_provider=lambda:list(orders)
    allowed=[False]
    service._runup_provider=lambda code,session: {"policy_version":ENTRY_RISK_POLICY,
        "source_session_date":session,"buy_allowed":allowed[0],"state":"pass" if allowed[0] else "hold",
        "reason":"fixture","return_21d_pct":0 if allowed[0] else 20,"return_63d_pct":0}
    service.start()
    first=service.run_close_cycle()
    original=first["waiting_candidates"]["005930"]["selection_candidate_id"]
    assert first["rebalance_plan"]["actions"][0]["qty"] == 0
    allowed[0]=True
    payload.update(source_session_date="2026-07-01",generated_at="2026-07-01T18:05:00+09:00")
    payload["candidates"][0].update(price_as_of_date="2026-07-01",feature_as_of_date="2026-07-01")
    service._now_provider=lambda:datetime.fromisoformat("2026-07-01T18:05:00+09:00")
    second=service.run_close_cycle()
    assert not second["rebalance_plan"]["rebalance_due"]
    assert second["rebalance_plan"]["actions"][0]["waitlist_released"]
    assert second["waiting_candidates"]["005930"]["selection_candidate_id"] == original
    positions.append({"code":"005930","strategy_scope":"longterm","qty":5,"avg_price":100,"current_price":100})
    orders.append({"code":"005930","action":"BUY","status":"SUBMITTED","qty":1,"remaining_qty":1})
    service._now_provider=lambda:datetime.fromisoformat("2026-07-02T09:01:00+09:00")
    blocked=service.run_next_session_orders()
    assert not submitted
    assert any(x["reason"] in {"working_order_exists","prior_order_reconciliation_required"} for x in blocked["skipped"])
    orders.clear()
    def submit(action):
        refs={key:action[key] for key in ("candidate_id","entry_evidence_id","entry_decision_id","entry_intent_id")}
        assert service.entry_evidence_store.verify_intent(refs,action["action_id"],code="005930",owner="longterm")
        ledger=service._load_state()["action_execution_ledger"][action["action_id"]]
        assert ledger["status"] == "SUBMITTING"
        assert ledger["current_qty"] == 5
        assert ledger["entry_evidence_id"] == action["entry_evidence_id"]
        submitted.append(dict(action))
        return {"ok":True,"status":"SUBMITTED","qty":action["qty"]}
    service._order_submitter=submit
    result=service.run_next_session_orders()
    assert result["submitted_count"] == 1
    assert submitted[0]["current_qty"] == 5
    assert submitted[0]["qty"] <= submitted[0]["target_qty"]-5
    assert submitted[0]["deferred_allocation_proof"]["current_qty"] == 5
    assert service.run_next_session_orders()["submitted_count"] == 0


@pytest.mark.parametrize("price,average,expected",[(84,100,1),(85,100,1),(85.01,100,0),(84,90,0)])
def test_loss_exit_rechecks_current_average_and_recovery_before_submit(contract_helper,price,average,expected):
    payload=board(True)
    payload["candidates"][0].update(trade_decision="exit",close=84,
        return_5d_pct=1,return_1m_pct=1,return_3m_pct=1)
    position={"code":"005930","strategy_scope":"longterm","qty":10,"sellable_qty":10,
        "avg_price":100,"current_price":84,"holding_sessions":1}
    service=contract_helper._build_service(board=payload,positions=[position],live_execution_enabled=True)
    service.start()
    plan=service.run_close_cycle()["rebalance_plan"]
    assert plan["actions"][0]["reason"] == "state_exit_loss_confirmed"
    position["avg_price"]=average
    service._current_price_provider=lambda codes:{"005930":price}
    result=service.run_next_session_orders()
    assert result["submitted_count"] == expected
    if not expected:
        assert any(row["reason"]=="loss_exit_recovered_or_unconfirmed" for row in result["skipped"])


def test_longterm_failed_entry_disk_never_sets_submitting_buy_and_other_sell_continues(contract_helper,monkeypatch):
    payload=board(True)
    payload["candidates"].append({"code":"000660","close":84,"trade_decision":"exit",
        "price_as_of_date":"2026-06-30","feature_as_of_date":"2026-06-30",
        "return_5d_pct":1,"return_1m_pct":1,"return_3m_pct":1})
    position={"code":"000660","qty":10,"sellable_qty":10,"avg_price":100,
        "current_price":84,"strategy_scope":"longterm","holding_sessions":1}
    sent=[]
    service=contract_helper._build_service(board=payload,positions=[position],live_execution_enabled=True,
        submitter=lambda action:sent.append(action) or {"ok":True,"status":"SUBMITTED","qty":action["qty"]})
    service.start()
    plan=service.run_close_cycle()["rebalance_plan"]
    buy=next(a for a in plan["actions"] if a["action"]=="BUY")
    def failed(*args,**kwargs): raise OSError("disk full")
    monkeypatch.setattr(service.entry_evidence_store,"record",failed)
    result=service.run_next_session_orders()
    assert any(row["reason"]=="entry_evidence_persistence_failed" for row in result["skipped"])
    assert buy["action_id"] not in service._load_state()["action_execution_ledger"]
    assert len(sent)==1 and sent[0]["action"]=="SELL"


def test_plan_v4_seal_covers_entry_reference_and_old_buy_plan_is_not_upgraded(contract_helper):
    from domains.execution.longterm_plan_identity import longterm_plan_identity
    service=contract_helper._build_service(board=board(True),live_execution_enabled=True)
    service.start()
    plan=service.run_close_cycle()["rebalance_plan"]
    assert plan["identity_version"]==4
    changed=copy.deepcopy(plan)
    changed["actions"][0]["entry_evidence_id"]="another-fact"
    assert longterm_plan_identity(changed)!=longterm_plan_identity(plan)
    state=service._load_state()
    state["last_rebalance_plan"]=changed
    service._save_state(state)
    assert service.run_next_session_orders()["reason"]=="longterm_plan_identity_mismatch"


def test_completed_wait_does_not_buy_again_and_weaker_current_decision_can_only_reduce_weight():
    payload=board()
    initial=build_rebalance_plan(board=payload,positions=[],total_equity_krw=1_000_000,available_cash_krw=1_000_000)
    waiting=initial["waiting_candidates"]
    payload["candidates"][0].update(trade_decision="small_new_buy",runup_guard={"buy_allowed":True})
    reduced=build_rebalance_plan(board=payload,positions=[],total_equity_krw=1_000_000,
        available_cash_krw=1_000_000,rebalance_due=False,waiting_candidates=waiting)
    assert reduced["actions"][0]["target_weight_pct"]==5
    waiting["005930"].update(state="released_pending_execution",execution_target_qty=10)
    completed=build_rebalance_plan(board=payload,
        positions=[{"code":"005930","strategy_scope":"longterm","qty":10,"avg_price":100,"current_price":100}],
        total_equity_krw=1_000_000,available_cash_krw=1_000_000,rebalance_due=False,waiting_candidates=waiting)
    assert completed["waiting_candidates"]["005930"]["state"]=="completed"
    assert all(row["action"]!="BUY" and not row.get("waitlist_released") for row in completed["actions"])
