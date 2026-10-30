import sqlite3
from datetime import datetime
from pathlib import Path
from unittest import mock

import pytest

from domains.execution.entry_evidence import EntryEvidenceStore, build_evidence, evidence_path
from domains.execution.order_store_infra import OrderStore
from domains.execution.execution_service_application import ExecutionService
from domains.execution.order_logic_domain import build_order_plan
from tests.test_rest_execution_service_pilot_contract import _RecordingRestExecutionClient, _execution, _evaluate


def test_facts_are_immutable_repeat_observation_deduplicates_and_intent_survives_restart(tmp_path):
    path = tmp_path/"research"/"entry.sqlite3"
    store = EntryEvidenceStore(path)
    candidate = {"code":"005930","source_session_date":"2026-06-30","trade_setup":"pullback","total_score":70}
    evidence = build_evidence(candidate,owner="legacy",decision="buy")
    refs = store.record(evidence, observed_at="2026-07-01T09:01:00+09:00")
    assert store.record(evidence, observed_at="2026-07-01T09:02:00+09:00") == refs
    bound = store.bind_intent(refs, "intent-1")
    assert EntryEvidenceStore(path).verify_intent(bound,"intent-1")
    assert len(store.snapshots()) == 1
    changed = store.record(build_evidence({**candidate,"total_score":72},owner="legacy",decision="hold"))
    assert changed["candidate_id"] == refs["candidate_id"]
    assert changed["entry_evidence_id"] != refs["entry_evidence_id"]
    with pytest.raises(ValueError): store.bind_intent(changed,"intent-1")
    with sqlite3.connect(path) as connection, pytest.raises(sqlite3.IntegrityError):
        connection.execute("UPDATE entry_evidence SET payload='{}'")
    backup = tmp_path/"backup.sqlite3"
    store.backup(backup)
    assert EntryEvidenceStore(backup).verify_intent(bound,"intent-1")


def test_equal_observation_clock_keeps_first_appended_candidate_fact(tmp_path):
    store = EntryEvidenceStore(tmp_path / "entry.sqlite3")
    candidate = {"code": "005930", "source_session_date": "2026-06-30", "trade_setup": "pullback"}
    facts = [build_evidence({**candidate, "total_score": score}, owner="legacy") for score in (60, 80)]
    first, later = sorted(facts, key=lambda item: item.entry_evidence_id, reverse=True)
    assert first.candidate_id == later.candidate_id
    for fact in (first, later):
        store.record(fact, observed_at="2026-07-01T09:01:00+09:00")
    store.record(first, observed_at="2026-07-01T09:02:00+09:00")
    saved = EntryEvidenceStore(store.path).snapshots()
    assert [row["entry_evidence_id"] for row in saved] == [first.entry_evidence_id, later.entry_evidence_id]
    assert saved[0]["facts"]["total_score"] == first.facts["facts"]["total_score"]


def test_actual_buy_has_durable_evidence_before_rest_client_and_failure_sends_nothing(tmp_path):
    client = _RecordingRestExecutionClient()
    service = _execution(tmp_path, client)
    original = client.submit_stock_order
    def submit(**kwargs):
        assert service.entry_evidence_store.verify_intent(kwargs["entry_context"],kwargs["rqname"])
        return original(**kwargs)
    client.submit_stock_order = submit
    result = _evaluate(service, arm_nonce="evidence-before-submit")
    assert result["ok"]
    row = service.order_store.list_all()[0]
    assert row["entry_evidence_id"]
    assert row["intent_idempotency_key"] == "rest-pilot-buy-evidence-before-submit"
    failing = _execution(tmp_path/"failing", _RecordingRestExecutionClient())
    with mock.patch.object(failing.entry_evidence_store,"record",side_effect=OSError("disk full")):
        blocked = _evaluate(failing,arm_nonce="fail")
    assert blocked["reason"] == "entry_evidence_persistence_failed"
    assert not failing.broker.client.calls
    failing.position_service.upsert_buy(code="000660",name="fixture",group_key="g",qty=1,price=100,
        stop_loss=95,target_1=110,target_2=120)
    failing.broker.set_mode("paper")
    with mock.patch.object(failing.entry_evidence_store,"record",side_effect=OSError("disk full")):
        sells = failing.monitor_and_sell(current_price_by_code={"000660":90},
            now=datetime.fromisoformat("2026-07-16T10:00:00+09:00"))
    assert sells and sells[0]["action"] == "SELL_ALL"


def test_chart_four_factor_zero_is_not_a_score_sample():
    record = build_evidence({"code":"005930","total_score":0,"rs_score":0,
        "chart_signal":{"event_id":"sig","kind":"triangle","signal_date":"20260630","reference_close":100}},
        owner="chart-no-symmetric-v1")
    assert record.facts["score_applicability"] == "chart_pattern_only"
    assert "total_score" not in record.facts["facts"]
    assert "rs_score" not in record.facts["facts"]


def test_only_legacy_quantity_multipliers_change_and_minimum_never_uplifts():
    service = object.__new__(ExecutionService)
    service.is_chart_strategy = False
    assert [service._strategy_multiplier(s) for s in ("pullback","breakout","rebound")] == [0.40,0.45,0.45]
    service.is_chart_strategy = True
    assert [service._strategy_multiplier(s) for s in ("pullback","breakout","rebound","chart_breakout")] == [1.0,0.9,0.45,0.0]
    params = dict(available_cash=1_000_000,account_equity=1_000_000,suggested_position_pct=10,
        current_price=80_000,stop_loss=79_000,atr_pct=1,risk_reward_1=2,same_group_penalty=False,
        max_account_risk_pct=.01,strategy_multiplier=.40,minimum_order_notional=70_000)
    plan = build_order_plan(**params,allow_minimum_uplift=False)
    assert plan["qty"] == 0
    assert plan["minimum_notional_uplift_qty"] == 0


def test_configured_research_root_is_used(tmp_path,monkeypatch):
    monkeypatch.setenv("KIWOM_STRATEGY_RESEARCH_JOURNAL_ROOT","private/research")
    assert evidence_path(tmp_path) == tmp_path/"private/research/entry_evidence.sqlite3"

def test_file_research_setting_is_shared_without_loading_other_runtime_flags(tmp_path, monkeypatch):
    monkeypatch.delenv("KIWOM_STRATEGY_RESEARCH_JOURNAL_ROOT", raising=False)
    (tmp_path/"linux_autotrade.env").write_text("KIWOM_STRATEGY_RESEARCH_JOURNAL_ROOT=private/research\nLIVE_ORDERS_ENABLED=1\n")
    assert evidence_path(tmp_path) == tmp_path/"private/research/entry_evidence.sqlite3"
    assert "LIVE_ORDERS_ENABLED" not in __import__("os").environ


def test_intent_binding_checks_symbol_owner_and_rejects_mutated_fact(tmp_path):
    store = EntryEvidenceStore(tmp_path/"entry.sqlite3")
    evidence = build_evidence({"code":"005930","price_as_of_date":"2026-06-30"}, owner="legacy")
    refs = store.bind_intent(store.record(evidence), "test-intent")
    assert store.verify_intent(refs,"test-intent",code="005930",owner="legacy")
    assert not store.verify_intent(refs,"test-intent",code="000660",owner="legacy")
    assert not store.verify_intent(refs,"test-intent",code="005930",owner="longterm")
    evidence.facts["reference_price"] = 1
    with pytest.raises(ValueError, match="identity"):
        store.record(evidence)
    with sqlite3.connect(store.path) as connection, pytest.raises(sqlite3.IntegrityError):
        connection.execute("DELETE FROM entry_intent_links")


def test_chart_buy_persists_actual_pattern_before_transport_and_storage_failure_blocks(tmp_path):
    from types import SimpleNamespace
    from domains.recommendation.chart_live_strategy import STRATEGY_ID, entry_candidate
    now = datetime.fromisoformat("2026-10-13T09:02:00+09:00")
    signal = {"family":"breakout","event_id":"chart-test","kind":"descending_triangle",
        "signal_date":"20261012","known_at":"20261012","stop":950,"boundary":980,
        "reference_close":1000,"targets":[1120,1200],"projected_target":1250,"rank":60,"turnover":100000000}
    candidate, error = entry_candidate({"code":"005930","name":"fixture","group_key":"test","chart_signal":signal},1000,now)
    assert error is None
    candidate.update(quote_at=now.isoformat(),total_score=0,rs_score=0,quality_score=0,atr=None)
    client = _RecordingRestExecutionClient()
    client.kiwoom_rest_pilot = False
    base = _execution(tmp_path, client)
    base.risk_service.config.buy_start_minute = 1
    service = ExecutionService(position_service=base.position_service,risk_service=base.risk_service,
        broker_client=base.broker,order_store=base.order_store,state_store=base.state_store,
        strategy_instance_id=STRATEGY_ID,clock=lambda:now)
    service.start("real")
    candidate["suggested_position_pct"] = 100 * service.risk_service.build_capital_profile(
        account_equity=50_000_000, available_cash=50_000_000, current_price=1000).position_pct_cap
    original = client.submit_stock_order
    def submit(**kwargs):
        assert service.entry_evidence_store.verify_intent(kwargs["entry_context"],kwargs["rqname"],
            code="005930",owner=STRATEGY_ID)
        return original(**kwargs)
    client.submit_stock_order = submit
    kwargs = dict(candidate=SimpleNamespace(**candidate),available_cash=50_000_000,
        account_equity=50_000_000,current_price=1000,current_group_count=0,
        actionable_candidates_count=5,top_candidate_score=80,snapshot_age_minutes=5,now=now)
    with mock.patch.object(service.entry_evidence_store,"record",side_effect=OSError("disk full")):
        result = service.evaluate_and_buy(**kwargs)
    assert result["reason"] == "entry_evidence_persistence_failed"
    assert not client.calls
    result = service.evaluate_and_buy(**kwargs)
    assert result["ok"], result
    fact = service.entry_evidence_store.lookup(result["entry_evidence_id"])
    assert fact["entry_type"] == "descending_triangle"
    assert "total_score" not in fact["facts"]
    assert fact["facts"]["chart_signal"] == signal
    assert fact["sizing"]["final_qty"] == client.calls[0]["qty"]


def test_gateway_reservation_restart_and_fill_cancel_keep_original_references(tmp_path):
    from tests.test_gateway_order_idempotency import GatewayOrderIdempotencyTests, SubmittingFakeKiwoomClient, order
    from domains.execution.order_intent_journal import OrderIntentJournal
    helper = GatewayOrderIdempotencyTests()
    client = SubmittingFakeKiwoomClient()
    gateway = helper._gateway(client,tmp_path/"intents.json")
    gateway.handle_request({"action":"account_snapshot_refresh","account_no":"0000009999","password":"4321"})
    evidence = EntryEvidenceStore(tmp_path/"entry.sqlite3")
    refs = evidence.bind_intent(evidence.record(build_evidence(
        {"code":"005930","source_session_date":"2026-06-30"},owner="legacy")),"gateway-evidence")
    request = {**order("gateway-evidence"),"entry_context":refs}
    original = client.submit_stock_order
    def submit(**kwargs):
        assert gateway.intent_journal.get("gateway-evidence")["request"]["entry_context"] == refs
        return original(**kwargs)
    client.submit_stock_order = submit
    first = gateway.submit_order(request)
    assert first["entry_context"] == refs
    restarted = helper._gateway(client,tmp_path/"intents.json")
    assert restarted.submit_order(request)["entry_context"] == refs
    assert client.submit_call_count == 1
    journal = OrderIntentJournal(tmp_path/"intents.json")
    journal.update("gateway-evidence",status="PARTIALLY_FILLED",filled_qty=1)
    journal.update("gateway-evidence",status="CANCELLED")
    assert journal.get("gateway-evidence")["request"]["entry_context"] == refs
    orders = OrderStore(tmp_path/"orders.json")
    orders.add({"code":"005930","action":"BUY","order_id":"12345","order_no":"12345",
        "account_no":"0000009999","qty":2,"order_qty":2,"status":"SUBMITTED","broker_mode":"real",
        "fill_pending":True,"intent_idempotency_key":"gateway-evidence",**refs})
    for payload in ({"status":"PARTIAL","filled_qty":1,"remaining_qty":1,"fill_price":100},
                    {"status":"CANCELLED","filled_qty":1,"remaining_qty":0,"fill_price":100}):
        row = orders.upsert_live_order({"code":"005930","action":"BUY","order_no":"12345",
            "account_no":"0000009999","order_qty":2,"qty":2,**payload})
        assert row["entry_evidence_id"] == refs["entry_evidence_id"]
    assert OrderStore(tmp_path/"orders.json").list_all()[0]["entry_intent_id"] == "gateway-evidence"


def test_private_entry_fields_rejected_by_existing_public_release_boundary(tmp_path):
    import json
    from scripts.public_static_release_receipt import _validate_private_field_boundary
    for key in ("entry_evidence_id","entry_evidence_ids","entry_context","entry_intent_id"):
        path=tmp_path/"accidental-export.json"
        path.write_text(json.dumps({"nested":{key:"private"}}))
        with pytest.raises(RuntimeError,match="private trading field"):
            _validate_private_field_boundary([path])


def test_online_backup_includes_committed_wal_and_never_rewinds_live_store(tmp_path):
    store=EntryEvidenceStore(tmp_path/"entry.sqlite3")
    refs=store.record(build_evidence({"code":"005930"},owner="legacy"))
    with sqlite3.connect(store.path) as writer:
        writer.execute("PRAGMA wal_autocheckpoint=0")
        store.event(refs,"after_initial_capture",{"value":1})
        store.backup(tmp_path/"forensic.sqlite3")
        store.event(refs,"after_backup",{"value":2})
    with sqlite3.connect(tmp_path/"forensic.sqlite3") as backup:
        assert backup.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        count = backup.execute("SELECT COUNT(*) FROM entry_events").fetchone()[0]
    with sqlite3.connect(store.path) as live:
        assert live.execute("SELECT COUNT(*) FROM entry_events").fetchone()[0] == count+1


def test_candidate_execution_keeps_observed_model_context_and_cleanup_keeps_database(tmp_path):
    from domains.execution.entry_evidence import record_candidates
    from scripts.cleanup_legacy_runtime_logs import cleanup_legacy_runtime_logs
    store = EntryEvidenceStore(evidence_path(tmp_path))
    row = record_candidates(store, [{"code":"005930","trade_setup":"pullback"}], owner="legacy",
        context={"score_model_version":"observed-v1","candidate_score_weights":{"rs":0.4}})[0]
    final = build_evidence(row, owner="legacy", decision="buy",
        context={"score_model_version":None,"candidate_score_weights":None})
    assert final.facts["facts"]["score_model_version"] == "observed-v1"
    assert final.facts["facts"]["candidate_score_weights"] == {"rs":0.4}
    debug = tmp_path/"cache/debug"
    debug.mkdir()
    (debug/"autotrade_decision.jsonl").write_text("{}\n")
    result = cleanup_legacy_runtime_logs(project_root=tmp_path, execute=True)
    assert result["removed"] == ["cache/debug/autotrade_decision.jsonl"]
    assert store.lookup(row["entry_evidence_id"]) is not None


def test_topup_persists_add_decision_before_broker_and_failure_does_not_submit(tmp_path):
    from tests.test_rest_execution_service_pilot_contract import _candidate
    client = _RecordingRestExecutionClient()
    client.kiwoom_rest_pilot = False
    service = _execution(tmp_path, client)
    service.position_service.upsert_buy(code="108320",name="fixture",group_key="semiconductor",
        qty=3,price=61000,stop_loss=59000,target_1=67000,target_2=70000)
    original = client.submit_stock_order
    def submit(**kwargs):
        assert service.entry_evidence_store.verify_intent(kwargs["entry_context"],kwargs["rqname"])
        fact = service.entry_evidence_store.lookup(kwargs["entry_context"]["entry_evidence_id"])
        assert fact["entry_kind"] == "add"
        return original(**kwargs)
    client.submit_stock_order = submit
    kwargs = dict(candidate=_candidate(),available_cash=15_000_000,account_equity=15_000_000,
        current_price=61000,current_group_count=1,actionable_candidates_count=1,
        top_candidate_score=57,snapshot_age_minutes=10,
        now=datetime.fromisoformat("2026-07-16T10:00:00+09:00"),
        capital_deployment_profile="seed_15m_fast",minimum_order_notional=300_000)
    with mock.patch.object(service.entry_evidence_store,"record",side_effect=OSError("disk full")):
        result = service.evaluate_and_buy(**kwargs)
    assert result["reason"] == "entry_evidence_persistence_failed", result
    assert not client.calls
    result = service.evaluate_and_buy(**kwargs)
    assert result["ok"], result
    assert result["qty"] == 2
