from __future__ import annotations

from datetime import datetime, timedelta, timezone

from domains.analysis_gateway.view_models_domain import AutoTradeCandidateView
from domains.execution.autotrade_state_store_infra import AutoTradeStateStore
from domains.execution.broker_client_infra import BrokerClient
from domains.execution.execution_service_application import ExecutionService
from domains.execution.kiwoom_rest_execution_adapter import KiwoomRestPilotOrderContext
from domains.execution.order_store_infra import OrderStore
from domains.position.position_service_application import PositionService
from domains.position.position_store_infra import PositionStore
from domains.risk.risk_service_application import RiskService


KST = timezone(timedelta(hours=9))


class _RecordingRestExecutionClient:
    kiwoom_rest_execution_adapter = True

    def __init__(self) -> None:
        self.calls: list[dict[str, object]] = []

    def submit_stock_order(self, **kwargs: object) -> dict[str, object]:
        self.calls.append(dict(kwargs))
        return {
            "accepted": True,
            "submitted": True,
            "status": "SUBMITTED",
            "ord_no": "123456",
            "ret_code": 0,
        }


def _candidate() -> AutoTradeCandidateView:
    return AutoTradeCandidateView(
        code="108320",
        name="test",
        group_key="semiconductor",
        signal_state="BULLISH_CANDIDATE",
        pattern_name="UP_CHANNEL",
        total_score=69.5,
        rs_score=68.0,
        quality_score=67.0,
        lead_lag_score=68.0,
        chart_type_score=67.0,
        trend_structure_score=67.0,
        trade_setup="pullback",
        execution_status="now",
        entry_min=60_500.0,
        entry_max=61_500.0,
        stop_loss=59_500.0,
        target_1=67_000.0,
        target_2=70_000.0,
        risk_reward_1=2.0,
        warning_text="",
        suggested_position_pct=12.0,
        atr=2.0,
        vol_ratio=1.0,
    )


def _execution(tmp_path, client: _RecordingRestExecutionClient) -> ExecutionService:
    broker = BrokerClient(
        mode="real",
        client=client,
        account_context_provider=lambda **_kwargs: {
            "account_no": "12345678",
            "live_ready": True,
        },
    )
    service = ExecutionService(
        position_service=PositionService(PositionStore(tmp_path / "positions.json")),
        risk_service=RiskService(),
        order_store=OrderStore(tmp_path / "orders.json"),
        state_store=AutoTradeStateStore(tmp_path / "autotrade_state.json"),
        broker_client=broker,
    )
    service.start("real")
    return service


def _evaluate(service: ExecutionService, *, arm_nonce: str | None) -> dict[str, object]:
    return service.evaluate_and_buy(
        candidate=_candidate(),
        available_cash=2_000_000.0,
        account_equity=2_000_000.0,
        current_price=61_000.0,
        current_group_count=0,
        actionable_candidates_count=1,
        top_candidate_score=57.0,
        snapshot_age_minutes=10.0,
        now=datetime(2026, 7, 16, 10, 0, tzinfo=KST),
        capital_deployment_profile="current_safe",
        minimum_order_notional=0.0,
        max_order_qty=1,
        max_order_value=100_000.0,
        pilot_arm_nonce=arm_nonce,
        ctx_enabled=True,
        ctx_entry_allowed=True,
    )


def test_rest_execution_service_seals_one_share_pilot_context(tmp_path) -> None:
    client = _RecordingRestExecutionClient()
    result = _evaluate(_execution(tmp_path, client), arm_nonce="one-use-arm")

    assert result["ok"] is True
    assert len(client.calls) == 1
    call = client.calls[0]
    assert call["qty"] == 1
    assert call["price"] == 61_000
    assert call["rqname"] == "rest-pilot-buy-one-use-arm"
    context = call["pilot_context"]
    assert isinstance(context, KiwoomRestPilotOrderContext)
    assert context.arm_nonce == "one-use-arm"
    assert context.strategy == "pullback"
    assert context.stop_loss == 59_500
    assert context.planned_loss == 1_500
    assert context.ctx_enabled is True
    assert context.ctx_entry_allowed is True
    assert context.is_preclose is False
    assert context.is_topup is False
    assert context.is_reentry is False


def test_rest_execution_service_refuses_buy_without_arm_nonce(tmp_path) -> None:
    client = _RecordingRestExecutionClient()
    result = _evaluate(_execution(tmp_path, client), arm_nonce=None)

    assert result["ok"] is False
    assert result["reason"] == "REST live pilot arm nonce is missing."
    assert client.calls == []
