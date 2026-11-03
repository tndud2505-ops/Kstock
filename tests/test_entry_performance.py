import copy
import json

import pandas as pd
import pytest

from domains.execution.entry_performance import canonical_fills, candidate_outcome, trade_performance
from domains.longterm.entry_risk_policy import ADJUSTED_DAILY_BASIS, trading_sessions


def fill(side,qty,price,day,*,setup="pullback",order=None,**kw):
    return {"action":side,"code":"005930","filled_qty":qty,"fill_price":price,"qty":qty,
        "broker_mode":"real","status":"FILLED","strategy_scope":"shortterm","trade_setup":setup,
        "account_no":"test-account","order_no":str(order or day),"ts":f"2026-06-{day:02d}T09:01:00+09:00",**kw}


def test_average_cost_mixed_types_partial_close_reentry_and_dedup():
    orders=[fill("BUY",10,100,1), fill("BUY",10,200,2,setup="breakout"),
        fill("SELL",5,180,3,realized_pnl=150), fill("SELL",15,160,4,realized_pnl=150),
        fill("BUY",2,100,5,setup="rebound"), fill("SELL",1,110,6,realized_pnl=10)]
    orders.insert(3,copy.deepcopy(orders[2]))
    report=trade_performance(orders,[{"code":"005930","strategy_scope":"shortterm","qty":1,"current_price":120}])
    assert report["fill_count"]==6
    assert len(report["episodes"])==2
    assert report["episodes"][0]["closed"]
    assert report["episodes"][0]["realized_gross"]==300
    assert report["episodes"][0]["mixed_type_allocation_estimate"]
    assert report["reconciliation"]["residual"]==0
    rebound=next(g for g in report["groups"] if g["entry_type"]=="rebound")
    assert (rebound["realized_gross"],rebound["unrealized_gross"],rebound["total_gross"])==(10,20,30)
    assert rebound["closed_statistic_sample_count"]==0
    assert rebound["win_rate_gross"] is None
    assert rebound["actual_realized_net"] is None
    assert rebound["estimated_total_net"] < 30
    assert report==trade_performance(orders,[{"code":"005930","strategy_scope":"shortterm","qty":1,"current_price":120}])


def test_acceptance_not_fill_missing_buy_unknown_type_and_real_costs():
    orders=[{"action":"BUY","code":"005930","qty":10,"price":100,"status":"SUBMITTED"},
        fill("SELL",10,120,2,realized_pnl=20),
        fill("BUY",2,100,3,setup="",fee=1,tax=0),fill("SELL",2,110,4,fee=1,tax=2,realized_pnl=20)]
    report=trade_performance(orders,[])
    assert report["fill_count"]==3
    assert len(report["missing_buy_sells"])==1
    group=report["groups"][0]
    assert group["entry_type"]=="unknown"
    assert group["actual_realized_net"]==16
    assert group["win_rate_gross"] is None
    assert report["reconciliation"]["status"]=="unresolved"


def test_source_scope_overrides_engine_label_but_engine_alone_is_not_longterm():
    report=trade_performance([fill("BUY",1,100,1,engine_id="longterm",strategy_scope="longterm")],
        [{"code":"005930","strategy_scope":"longterm","qty":1,"current_price":110}])
    assert report["groups"][0]["strategy_owner"]=="longterm"
    report=trade_performance([fill("BUY",1,100,1,engine_id="longterm",strategy_scope="")],[])
    assert report["groups"][0]["strategy_owner"]=="unknown_owner"


def test_candidate_pending_missing_adjustment_and_benchmark_basis():
    dates=trading_sessions("2026-06-01","2026-06-30")
    frame=pd.DataFrame({"date":dates,"close":[100+v for v in range(len(dates))],"volume":1000})
    frame.attrs["price_basis"]=ADJUSTED_DAILY_BASIS
    frame.attrs.update(basis_verified_from=dates[0], basis_verified_through=dates[-1])
    sample={"candidate_id":"c","entry_evidence_id":"e","source_session_date":dates[0],
            "reference_price":100,"facts":{"close":100,"price_basis":ADJUSTED_DAILY_BASIS}}
    assert candidate_outcome(sample,5,frame,as_of=dates[1])["state"]=="pending"
    result=candidate_outcome(sample,5,frame,as_of=dates[-1])
    assert round(result["return_pct"],6)==5
    assert result["excess_return_pct"] is None
    benchmark={"source_session_date":dates[0],"target_session_date":dates[5],
               "price_basis":ADJUSTED_DAILY_BASIS,"kind":"universe_average","return_pct":2}
    result=candidate_outcome(sample,5,frame,as_of=dates[-1],benchmark=benchmark)
    assert round(result["excess_return_pct"],6)==3
    assert result["benchmark_kind"]=="universe_average"
    frame.loc[0,"close"]=50
    assert candidate_outcome(sample,5,frame,as_of=dates[-1])["return_pct"] is None

def test_candidate_duplicate_or_unverified_basis_and_suspension_are_missing():
    dates=trading_sessions("2026-06-01","2026-06-30")
    frame=pd.DataFrame({"date":dates,"close":100.0,"volume":1000})
    frame.attrs.update(price_basis=ADJUSTED_DAILY_BASIS,basis_verified_from=dates[0],basis_verified_through=dates[-1])
    sample={"candidate_id":"c","entry_evidence_id":"e","source_session_date":dates[0],
        "reference_price":100,"facts":{"close":100,"price_basis":ADJUSTED_DAILY_BASIS}}
    changed=frame.copy()
    changed.loc[1,"date"]=dates[0]
    assert candidate_outcome(sample,1,changed,as_of=dates[-1])["state"]=="missing"
    changed=frame.copy()
    changed.attrs["basis_verified_from"]=dates[1]
    assert candidate_outcome(sample,1,changed,as_of=dates[-1])["return_pct"] is None
    changed=frame.copy()
    changed.loc[1,"volume"]=0
    assert candidate_outcome(sample,1,changed,as_of=dates[-1])["return_pct"] is None


def test_policy_versions_and_condition_states_are_distinct_without_numeric_group_explosion():
    from domains.execution.entry_performance import candidate_groups
    samples=[{"candidate_id":str(i),"strategy_owner":"legacy","entry_type":"pullback","facts":{"total_score":71},
        "policy_version":policy,"conditions":{"runup":{"state":"pass","return_21d_pct":i}}}
        for i,policy in enumerate(["old","new","new"])]
    outcomes=[{"candidate_id":str(i),"horizon_sessions":5,"state":"ready","return_pct":i,"excess_return_pct":None} for i in range(3)]
    groups=candidate_groups(samples,outcomes)
    assert sorted(row["candidate_count"] for row in groups)==[1,2]
    assert all(row["conditions"]=={"runup":"pass"} for row in groups)


@pytest.mark.parametrize("price", [None, 0, -1, float("nan"), float("inf"), True])
def test_missing_add_buy_price_conserves_residual_and_never_claims_a_closed_win(price):
    orders = [fill("BUY", 10, 100, 1, fee=1, tax=0),
              fill("BUY", 10, price, 2, setup="breakout", entry_evidence_id="immutable-add"),
              fill("SELL", 10, 110, 3, realized_pnl=100, fee=1, tax=0)]
    original = copy.deepcopy(orders)
    report = trade_performance(orders, [{"code":"005930", "strategy_scope":"shortterm", "qty":10, "current_price":120}])
    episode = report["episodes"][0]
    assert episode["qty"] == episode["unresolved_residual_qty"] == 10
    assert not episode["closed"] and not episode["reconciled"]
    assert episode["realized_gross"] is episode["actual_realized_net"] is None
    assert episode["mixed_type_allocation_estimate"]
    assert all(g["closed_statistic_sample_count"] == g["closed_episode_count"] == 0 for g in report["groups"])
    assert all(g["win_rate_gross"] is g["profit_factor_gross"] is g["total_gross"] is None for g in report["groups"])
    assert report["reconciliation"]["status"] == "unresolved"
    assert report["reconciliation"]["residual"] is None
    assert "immutable-add" in report["fill_links"][-1]["episode_entry_evidence_ids"]
    assert orders == original  # Original ledger/evidence is never repaired in place.


@pytest.mark.parametrize("quantity", [None, 0, -1, 1.5, float("nan"), True])
def test_unknown_actual_buy_quantity_cannot_be_replaced_by_submitted_quantity(quantity):
    orders = [fill("BUY", 10, 100, 1), {**fill("BUY", quantity, 100, 2), "qty":10},
              fill("SELL", 10, 110, 3, realized_pnl=100),
              fill("BUY", 2, 100, 4), fill("SELL", 2, 110, 5, realized_pnl=20)]
    report = trade_performance(orders, [])
    assert len(report["episodes"]) == 1  # No provable intervening flat boundary.
    episode = report["episodes"][0]
    assert not episode["closed"] and not episode["quantity_complete"]
    assert episode["qty"] is episode["unresolved_residual_qty"] is None
    assert report["groups"][0]["closed_statistic_sample_count"] == 0


def test_incomplete_price_only_contaminates_its_episode_preserving_prior_and_reentry_statistics():
    orders = [fill("BUY", 1, 100, 1), fill("SELL", 1, 90, 2, realized_pnl=-10),
              fill("BUY", 10, 100, 3), fill("BUY", 10, None, 4, setup="breakout"),
              fill("SELL", 5, 110, 5, realized_pnl=50), fill("SELL", 15, 110, 6, realized_pnl=150),
              fill("BUY", 1, 100, 7), fill("SELL", 1, 120, 8, realized_pnl=20)]
    report = trade_performance(orders, [])
    assert len(report["episodes"]) == 3
    assert all(e["closed"] for e in report["episodes"])
    assert [e["pnl_complete"] for e in report["episodes"]] == [True, False, True]
    group = next(g for g in report["groups"] if g["entry_type"] == "pullback")
    assert group["closed_statistic_sample_count"] == 2
    assert group["win_rate_gross"] == 0.5 and group["profit_factor_gross"] == 2
    assert group["realized_gross"] is None  # Known eligible samples do not imply a complete total.


def test_cumulative_partial_cancel_dedup_does_not_hide_latest_missing_price_and_can_be_enriched():
    partial = fill("BUY", 4, 100, 1, status="PARTIAL", last_sync_at="2026-06-01T10:00:00+09:00")
    cancelled = fill("BUY", 10, None, 1, status="CANCELLED", last_sync_at="2026-06-01T11:00:00+09:00")
    rows = [partial, copy.deepcopy(partial), cancelled, fill("SELL", 5, 110, 2, realized_pnl=50)]
    fills, excluded = canonical_fills(rows)
    assert len(fills) == len(excluded) == 1
    assert excluded[0]["filled_qty"] == 10
    report = trade_performance(rows, [])
    assert report["episodes"][0]["qty"] == 5
    assert len(report["fill_links"]) == 2
    enriched = {**cancelled, "fill_price":100, "last_sync_at":"2026-06-01T12:00:00+09:00", "fee":1, "tax":0}
    fills, excluded = canonical_fills([*rows, enriched, partial])
    assert len(fills) == 2 and not excluded
    report = trade_performance([*rows, enriched, partial], [{"code":"005930", "strategy_scope":"shortterm", "qty":5, "current_price":120}])
    assert report["episodes"][0]["realized_gross"] == 50
    assert report["episodes"][0]["unrealized_gross"] == 100
    assert report["episodes"][0]["actual_realized_net"] is None  # SELL costs still missing.


def test_shared_sync_timestamp_uses_order_sessions_without_claiming_execution_timestamps():
    observed = "2026-06-10T18:00:00+09:00"
    buy = fill("BUY", 10, 100, 1, filled_at=observed, order="900")
    sell = fill("SELL", 10, 110, 2, filled_at=observed, order="100", realized_pnl=100)
    report = trade_performance([sell, buy], [])
    assert [r["action"] for r in report["fill_links"]] == ["BUY", "SELL"]
    assert report["episodes"][0]["realized_gross"] == 100
    assert report["groups"][0]["closed_statistic_sample_count"] == 1
    assert all(r["actual_fill_time"] is None and r["fill_observed_at"] == observed for r in report["fill_links"])
    assert report["episodes"][0]["opened_at"] is report["episodes"][0]["closed_at"] is None
    assert report["period"]["first_fill_session"] == "2026-06-01"


def test_overlapping_intraday_cumulative_fills_are_ambiguous_but_later_sessions_survive():
    buy = fill("BUY", 10, 100, 1, ts="2026-06-01T09:00:00+09:00", filled_at="2026-06-01T11:00:00+09:00")
    sell = fill("SELL", 10, 110, 1, ts="2026-06-01T10:00:00+09:00", filled_at="2026-06-01T11:00:00+09:00", realized_pnl=100)
    later = [fill("BUY", 1, 100, 2), fill("SELL", 1, 90, 3, realized_pnl=-10)]
    for first in ([buy, sell], [sell, buy]):
        report = trade_performance([*first, *later], [])
        assert len(report["episodes"]) == 2
        assert report["episodes"][0]["ordering_ambiguous"]
        assert report["episodes"][0]["realized_gross"] is None
        assert report["episodes"][1]["realized_gross"] == -10
        assert report["groups"][0]["closed_statistic_sample_count"] == 1
        assert report["groups"][0]["win_rate_gross"] == 0


def test_nonoverlapping_observation_and_next_submission_prove_intraday_order():
    buy = fill("BUY", 10, 100, 1, filled_at="2026-06-01T09:02:00+09:00")
    sell = fill("SELL", 10, 110, 1, ts="2026-06-01T10:00:00+09:00", filled_at="2026-06-01T10:02:00+09:00", realized_pnl=100)
    report = trade_performance([sell, buy], [])
    assert not report["episodes"][0]["ordering_ambiguous"]
    assert report["episodes"][0]["realized_gross"] == 100
    assert report["groups"][0]["closed_statistic_sample_count"] == 1


def test_later_cumulative_sync_cannot_use_stale_first_filled_at_as_execution_time():
    buy = fill("BUY", 10, 100, 1, filled_at="2026-06-01T09:02:00+09:00",
               last_sync_at="2026-06-01T11:00:00+09:00", broker_fill_observed_at="2026-06-01T09:01:30+09:00")
    sell = fill("SELL", 10, 110, 1, ts="2026-06-01T10:00:00+09:00",
                filled_at="2026-06-01T11:00:00+09:00", realized_pnl=100)
    report = trade_performance([buy, sell], [])
    assert report["episodes"][0]["ordering_ambiguous"]
    assert report["groups"][0]["closed_statistic_sample_count"] == 0
    assert report["fill_links"][0]["fill_observed_at"] == "2026-06-01T11:00:00+09:00"


def test_incomplete_order_is_scoped_to_its_owner_and_symbol():
    orders = [fill("BUY", 10, None, 1), fill("SELL", 10, 110, 2, realized_pnl=100),
              fill("BUY", 1, 100, 1, strategy_scope="longterm", order=101),
              fill("SELL", 1, 110, 2, strategy_scope="longterm", order=102, realized_pnl=10),
              fill("BUY", 1, 100, 1, code="000660"),
              fill("SELL", 1, 110, 2, code="000660", realized_pnl=10)]
    report = trade_performance(orders, [])
    good = [e for e in report["episodes"] if e["pnl_complete"]]
    assert len(good) == 2 and all(e["closed"] and e["realized_gross"] == 10 for e in good)
    assert sum(g["closed_statistic_sample_count"] for g in report["groups"]) == 2


def test_conflicting_same_observation_cumulative_price_is_not_resolved_by_input_order():
    first = fill("BUY", 10, 100, 1, last_sync_at="2026-06-01T10:00:00+09:00")
    conflicting = {**first, "fill_price":200}
    for rows in ([first, conflicting], [conflicting, first]):
        fills, excluded = canonical_fills(rows)
        assert not fills and len(excluded) == 1
        assert excluded[0]["filled_qty"] == 10 and excluded[0]["fill_price"] is None


def test_later_invalid_cumulative_quantity_preserves_known_fill_without_claiming_final_quantity():
    partial = fill("BUY", 4, 100, 1, status="PARTIAL", last_sync_at="2026-06-01T10:00:00+09:00")
    invalid = {**partial, "filled_qty":None, "status":"CANCELLED", "last_fill_qty":2,
               "last_sync_at":"2026-06-01T11:00:00+09:00"}
    report = trade_performance([partial, invalid, fill("SELL", 2, 110, 2, realized_pnl=20)], [])
    assert len(report["excluded_fill_rows"]) == 1
    episode = report["episodes"][0]
    assert episode["qty"] is None and episode["reconstructed_qty_known"] == 2
    assert not episode["closed"] and not episode["quantity_complete"]
    assert report["fill_links"][0]["actual_cumulative_filled_qty"] is None
    assert report["fill_links"][0]["known_cumulative_filled_qty"] == 4


def test_broker_order_date_time_bounds_survive_late_sync_insert_timestamp():
    observed = "2026-06-10T18:00:00+09:00"
    buy = fill("BUY", 1, 100, 1, ts=observed, order_date="20260601", order_time="090100", filled_at=observed)
    sell = fill("SELL", 1, 110, 2, ts=observed, order_date="20260602", order_time="090100", filled_at=observed, realized_pnl=10)
    report = trade_performance([sell, buy], [])
    assert report["episodes"][0]["realized_gross"] == 10
    assert [r["fill_session"] for r in report["fill_links"]] == ["2026-06-01", "2026-06-02"]


def test_incomplete_fill_diagnostics_export_nonfinite_values_as_null_without_repairing_ledger():
    nan_fee = float("nan")
    incomplete = fill("BUY", 10, None, 2, fee=nan_fee, tax=float("inf"),
                      metadata={"broker_values": [float("-inf"), {"fee": nan_fee}], "finite_value": 7})
    orders = [fill("BUY", 10, 100, 1), incomplete, fill("SELL", 10, 110, 3, realized_pnl=100)]
    report = trade_performance(orders, [{"code": "005930", "strategy_scope": "shortterm", "qty": 10}])
    exported = json.loads(json.dumps(report, allow_nan=False))
    diagnostic = exported["excluded_fill_rows"][0]
    assert diagnostic["fee"] is diagnostic["tax"] is diagnostic["fill_price"] is None
    assert diagnostic["metadata"] == {"broker_values": [None, {"fee": None}], "finite_value": 7}
    assert diagnostic["filled_qty"] == exported["episodes"][0]["unresolved_residual_qty"] == 10
    assert exported["reconciliation"]["status"] == "unresolved"
    assert exported["reconciliation"]["residual"] is None
    assert exported["groups"][0]["closed_statistic_sample_count"] == 0
    assert exported["groups"][0]["actual_realized_net"] is None
    assert incomplete["fee"] is nan_fee
    assert incomplete["metadata"]["broker_values"][1]["fee"] is nan_fee
    assert incomplete["tax"] == float("inf")


def _settled_frame(dates, closes, fetched_at):
    frame=pd.DataFrame({"date":[d.replace("-","") for d in dates],"close":closes,"volume":1000})
    frame.attrs.update(price_basis=ADJUSTED_DAILY_BASIS,basis_verified_from=frame["date"].iloc[0],
                       basis_verified_through=frame["date"].iloc[-1],basis_fetched_at=fetched_at)
    return frame


def test_final_session_close_rejects_intraday_and_unsettled_fetches():
    # October30: anchors came from an intraday capture (030190 17,350 vs final 17,320).
    from domains.longterm.entry_risk_policy import final_session_close
    day=trading_sessions("2026-06-01","2026-06-05")[0]
    for fetched,expected in (("2026-06-01T14:00:00+09:00",None),("2026-06-01T15:35:00+09:00",None),
                             ("2026-06-01T15:45:00+09:00",100.0),("2026-06-02T07:00:00+09:00",100.0),
                             ("",None),("2026-06-01T15:45:00",None)):
        assert final_session_close(_settled_frame([day],[100.0],fetched),day)==expected, fetched


def test_unsettled_fact_is_confirmed_once_and_matures_without_repairing_old_facts(tmp_path):
    from domains.execution.entry_evidence import EntryEvidenceStore, build_evidence
    from domains.execution.entry_performance import SOURCE_CLOSE_CONFIRMATION, update_entry_outcomes
    import sqlite3
    d0,d1=trading_sessions("2026-06-01","2026-06-05")[:2]
    store=EntryEvidenceStore(tmp_path/"evidence.sqlite3")
    new=build_evidence({"code":"005930","source_session_date":d0,"price_basis_reason":"source_session_bar_not_final"},
                       owner="legacy",current_price=101)
    old=build_evidence({"code":"000660","source_session_date":d0},owner="legacy",current_price=101)
    store.record(new); store.record(old)
    daily=tmp_path/"cache"/"daily"; daily.mkdir(parents=True)
    def write(dates,closes,fetched):
        for code in ("005930","000660"):
            _settled_frame(dates,closes,fetched).to_pickle(daily/f"{code}.pkl")
    def events():
        with sqlite3.connect(store.path) as connection:
            return connection.execute("SELECT kind, COUNT(*) FROM entry_events GROUP BY kind").fetchall()
    write([d0],[100.0],"2026-06-01T16:30:00+09:00")
    before=events()
    update_entry_outcomes(project_root=tmp_path,as_of=d0,orders=[],positions=[],store=store,persist=False)
    assert events()==before  # a review writes nothing
    update_entry_outcomes(project_root=tmp_path,as_of=d0,orders=[],positions=[],store=store)
    confirmed=store.events_of_kind(SOURCE_CLOSE_CONFIRMATION)
    assert list(confirmed)==[new.candidate_id] and confirmed[new.candidate_id]["source_close"]==100.0
    write([d0,d1],[100.0,103.0],"2026-06-02T16:30:00+09:00")
    report=update_entry_outcomes(project_root=tmp_path,as_of=d1,orders=[],positions=[],store=store)
    one={o["candidate_id"]:o for o in report["candidate_outcomes"] if o["horizon_sessions"]==1}
    assert one[new.candidate_id]["state"]=="ready"
    assert round(one[new.candidate_id]["return_pct"],6)==round((103/101-1)*100,6)
    assert one[old.candidate_id]["reason"]=="price_adjustment_basis_unknown_or_mismatch"
    with sqlite3.connect(store.path) as connection:
        assert connection.execute("SELECT COUNT(*) FROM entry_events WHERE kind=?",(SOURCE_CLOSE_CONFIRMATION,)).fetchone()[0]==1

