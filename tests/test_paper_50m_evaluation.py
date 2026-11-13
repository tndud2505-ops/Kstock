import json
import sqlite3

import pandas as pd

from domains.execution import paper_50m_evaluation as paper


def _db(path, decisions):
    con = sqlite3.connect(path)
    con.execute("create table entry_evidence (entry_evidence_id text primary key, candidate_id text, observed_at text, payload text)")
    con.execute("create table entry_events (event_id text primary key, candidate_id text, entry_evidence_id text, kind text, observed_at text, payload text)")
    for i, (ts, code, reason, facts) in enumerate(decisions):
        con.execute("insert into entry_evidence values (?,?,?,?)", (f"ee{i}", "c", ts, json.dumps({"code": code, "facts": facts})))
        con.execute("insert into entry_events values (?,?,?,?,?,?)", (f"ev{i}", "c", f"ee{i}", "decision", ts, json.dumps({"decision": "rejected", "reason": reason})))
    con.commit()
    con.close()


def _bars(root, code, rows):
    root.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows, columns=["date", "open", "high", "low", "close"]).to_pickle(root / f"{code}.pkl")


def _facts(score, rr, chase, entry_max=101.0):
    return {"total_score": score, "risk_reward_1": rr, "execution_status": "chase_forbidden" if chase else "ready",
            "entry_min": 99.0, "entry_max": entry_max, "stop_loss": 95.0, "target_1": 110.0, "target_2": 120.0,
            "trade_setup": "rebound"}


def test_variants_differ_only_by_recorded_gate_and_follow_stop_target_rules(tmp_path):
    db = tmp_path / "j.sqlite3"
    _db(db, [
        ("2026-11-02T09:20:00+09:00", "AAA", "rule_engine_buy", _facts(60, 2.0, False)),
        ("2026-11-02T09:20:00+09:00", "BBB", "execution status blocked", _facts(60, 2.0, True)),
        ("2026-11-02T09:20:00+09:00", "CCC", "score below threshold", _facts(40, 2.0, False)),
    ])
    daily = tmp_path / "cache/daily"
    _bars(daily, "AAA", [("20261102", 100, 111, 99, 108), ("20261103", 108, 121, 107, 118)])
    _bars(daily, "BBB", [("20261102", 104, 105, 103, 104), ("20261103", 90, 92, 88, 89)])
    report = paper.run_evaluation(tmp_path, as_of="20261103", journal_db=db, start="2026-11-01")
    base, relaxed = report["variants"]["baseline"]["open"], report["variants"]["chase_off"]["open"]
    assert base["entries"] == 1 and base["trades"][0]["exit_reason"] == "target_2"
    # Half at target 1 and half at target 2, each net of the 0.3 % round trip.
    assert base["trades"][0]["realized_krw"] == round(5000 * (110 - 100.3) + 5000 * (120 - 100.3))
    assert {t["code"] for t in relaxed["trades"]} == {"AAA", "BBB"}
    bbb = next(t for t in relaxed["trades"] if t["code"] == "BBB")
    assert bbb["exit_reason"] == "stop_gap" and bbb["return_pct"] < -10
    # Unfavourable pricing buys at the session high; AAA's high is already past target 1.
    pessimistic = report["variants"]["baseline"]["high"]
    assert pessimistic["entries"] == 0
    assert pessimistic["daily"][0]["skipped"] == {"opened_above_entry_range": 1}
    assert set(report["variants"]) == {"baseline", "chase_off", "rr_1_0", "chase_off_rr_1_0", "all_relaxed_score_50"}
    assert report["orders_authorized"] is False and report["blocks_deployment"] is False
    assert report["gate_rejections"][0]["first_reason"]["execution status blocked"] == 1


def test_longterm_hard_stop_ignores_research_decision(tmp_path):
    daily = tmp_path / "cache/daily"
    _bars(daily, "LLL", [("20261001", 100, 100, 100, 100), ("20261002", 95, 95, 90, 90),
                         ("20261005", 84, 85, 83, 84), ("20261006", 86, 86, 85, 85), ("20261015", 78, 79, 77, 78)])
    orders = [{"code": "LLL", "strategy_scope": "longterm", "action": "BUY", "status": "FILLED", "filled_qty": 10,
               "fill_price": 100, "ts": "2026-10-01T09:01:00+09:00"},
              {"code": "LLL", "strategy_scope": "longterm", "action": "SELL", "status": "FILLED", "filled_qty": 10,
               "fill_price": 78, "ts": "2026-10-15T09:01:00+09:00"}]
    result = paper.longterm_hard_stop(orders, paper.DailyBars(daily))
    episode = result["episodes"][0]
    assert episode["trigger_close_date"] == "2026-10-05"
    assert episode["shadow_exit"] == {"date": "2026-10-06", "price": 86.0}
    assert result["shadow_minus_actual_krw_total"] == 80
