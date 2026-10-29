import copy

import pandas as pd

from domains.execution.entry_performance import candidate_outcome, trade_performance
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
