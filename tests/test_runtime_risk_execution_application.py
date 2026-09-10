from __future__ import annotations

from datetime import datetime, timedelta, timezone

from domains.analysis_gateway.view_models_domain import AutoTradeCandidateView
from domains.execution.autotrade_state_store_infra import AutoTradeStateStore
from domains.execution.execution_service_application import ExecutionService
from domains.execution.order_store_infra import OrderStore
from domains.position.position_service_application import PositionService
from domains.position.position_store_infra import PositionStore
from domains.risk.risk_service_application import RiskService


KST = timezone(timedelta(hours=9))
NOW = datetime(2026, 7, 30, 10, 0, tzinfo=KST)


def _active_allocation() -> dict[str, float]:
    return {
        "target_exposure_ratio": 0.60,
        "shortterm_share_ratio": 0.55,
        "longterm_share_ratio": 0.45,
        "daily_new_buy_soft_krw": 100_000.0,
        "daily_new_buy_hard_krw": 800_000.0,
        "rolling_5_session_buy_cap_krw": 1_400_000.0,
        "rolling_20_session_buy_cap_krw": 3_200_000.0,
    }


def _preflight(service: RiskService, *, risk_reward: float) -> dict:
    return service.build_buy_preflight(
        daily_realized_pnl=0.0,
        current_group_count=0,
        current_open_positions=0,
        today_buy_count_total=0,
        today_trade_count_total=0,
        today_symbol_buy_count=0,
        consecutive_stop_losses=0,
        actionable_candidates_count=6,
        top_candidate_score=70.0,
        current_price=100_000.0,
        available_cash=15_000_000.0,
        account_equity=20_000_000.0,
        stop_loss=96_000.0,
        target_1=108_000.0,
        risk_reward_1=risk_reward,
        suggested_position_pct=8.0,
        snapshot_age_minutes=5.0,
        has_position=False,
        has_pending_buy=False,
        now=NOW,
    )


def test_fallback_runtime_parameters_preserve_safe_defaults() -> None:
    service = RiskService()

    result = service.apply_runtime_parameters(
        shortterm_profile=None,
        active_allocation_parameters=None,
    )

    assert result["minimum_risk_reward"] == 1.5
    assert result["maximum_positions"] == 12
    assert result["maximum_new_buys_per_day"] == 8
    assert result["maximum_new_buys_per_cycle"] == 4
    assert result["runtime_allocation_active"] is False
    assert service.assess_market_regime(
        actionable_candidates_count=6,
        top_candidate_score=70.0,
    ).daily_new_buy_cap_krw == 900_000.0


def test_validated_runtime_profile_changes_rr_positions_cycle_and_proportional_caps() -> None:
    service = RiskService()
    result = service.apply_runtime_parameters(
        shortterm_profile={
            "minimum_risk_reward": 1.35,
            "maximum_positions": 6,
            "maximum_new_buys_per_day": 3,
            "maximum_new_buys_per_cycle": 2,
        },
        active_allocation_parameters=_active_allocation(),
    )
    regime = service.assess_market_regime(
        actionable_candidates_count=6,
        top_candidate_score=70.0,
    )

    assert result["runtime_allocation_active"] is True
    assert result["minimum_risk_reward"] == 1.5
    assert regime.target_position_count == 6
    assert regime.max_new_buys_per_cycle == 2
    assert regime.target_investment_ratio == 0.33
    assert regime.daily_new_buy_target_krw == 55_000.0
    assert regime.daily_new_buy_cap_krw == 440_000.0
    assert regime.effective_minimum_order_notional_krw == 300_000.0
    assert _preflight(service, risk_reward=1.5)["ok"] is True
    assert _preflight(service, risk_reward=1.49)["ok"] is False


def test_runtime_minimum_order_is_not_lowered_to_fit_daily_buy_budget() -> None:
    service = RiskService()
    allocation = _active_allocation()
    allocation.update(
        {
            "daily_new_buy_soft_krw": 50_000.0,
            "daily_new_buy_hard_krw": 50_000.0,
            "shortterm_share_ratio": 1.0,
        }
    )
    service.apply_runtime_parameters(
        shortterm_profile={
            "minimum_risk_reward": 1.35,
            "maximum_positions": 6,
            "maximum_new_buys_per_day": 2,
            "maximum_new_buys_per_cycle": 1,
        },
        active_allocation_parameters=allocation,
    )

    regime = service.assess_market_regime(
        actionable_candidates_count=1,
        top_candidate_score=60.0,
    )

    assert regime.name == "defensive"
    assert regime.daily_new_buy_cap_krw == 50_000.0
    assert regime.effective_minimum_order_notional_krw == 100_000.0


def test_runtime_parameters_cannot_exceed_hard_ceilings_or_search_rr_floor() -> None:
    service = RiskService()

    result = service.apply_runtime_parameters(
        shortterm_profile={
            "minimum_risk_reward": 0.1,
            "maximum_positions": 999,
            "maximum_new_buys_per_day": 999,
            "maximum_new_buys_per_cycle": 999,
        },
        active_allocation_parameters=_active_allocation(),
    )

    assert result["minimum_risk_reward"] == 1.5
    assert result["maximum_positions"] == 12
    assert result["maximum_new_buys_per_day"] == 8
    assert result["maximum_new_buys_per_cycle"] == 4


def test_risk_off_always_zeroes_runtime_buy_caps() -> None:
    service = RiskService()
    service.apply_runtime_parameters(
        shortterm_profile={
            "minimum_risk_reward": 1.3,
            "maximum_positions": 12,
            "maximum_new_buys_per_day": 8,
            "maximum_new_buys_per_cycle": 4,
        },
        active_allocation_parameters=_active_allocation(),
    )

    regime = service.assess_market_regime(
        actionable_candidates_count=8,
        top_candidate_score=75.0,
        consecutive_stop_losses=2,
    )

    assert regime.allow_new_buys is False
    assert regime.daily_new_buy_target_krw == 0.0
    assert regime.daily_new_buy_cap_krw == 0.0
    assert regime.max_new_buys_per_cycle == 0


def test_explicit_orders_not_ready_fails_closed_with_zero_buy_caps() -> None:
    service = RiskService()
    allocation = _active_allocation()
    allocation["orders_ready"] = False

    result = service.apply_runtime_parameters(
        shortterm_profile={
            "minimum_risk_reward": 1.3,
            "maximum_positions": 12,
            "maximum_new_buys_per_day": 8,
            "maximum_new_buys_per_cycle": 4,
        },
        active_allocation_parameters=allocation,
    )
    regime = service.assess_market_regime(
        actionable_candidates_count=8,
        top_candidate_score=75.0,
    )

    assert result["orders_ready"] is False
    assert result["daily_new_buy_cap_krw"] == 0.0
    assert result["rolling_20_session_buy_cap_krw"] == 0.0
    assert regime.daily_new_buy_cap_krw == 0.0
    assert regime.target_investment_ratio == 0.0


class _NoOrderBroker:
    mode = "paper"

    def __init__(self) -> None:
        self.buy_calls: list[dict] = []

    def set_mode(self, mode: str) -> None:
        self.mode = mode

    def place_buy(self, **kwargs) -> None:
        self.buy_calls.append(kwargs)
        raise AssertionError("parameter application must not place an order")


def test_execution_runtime_apply_updates_cycle_limit_without_order_call(
    tmp_path,
) -> None:
    broker = _NoOrderBroker()
    service = ExecutionService(
        position_service=PositionService(
            PositionStore(tmp_path / "positions.json")
        ),
        risk_service=RiskService(),
        broker_client=broker,
        order_store=OrderStore(tmp_path / "orders.json"),
        state_store=AutoTradeStateStore(tmp_path / "state.json"),
    )

    result = service.apply_runtime_parameters(
        shortterm_profile={
            "minimum_risk_reward": 1.35,
            "maximum_positions": 6,
            "maximum_new_buys_per_day": 3,
            "maximum_new_buys_per_cycle": 2,
        },
        active_allocation_parameters=_active_allocation(),
    )

    assert result["execution"]["maximum_new_buys_per_cycle"] == 2
    assert result["orders_authorized"] is False
    assert result["orders_submitted"] == 0
    assert broker.buy_calls == []


def test_execution_blocks_when_rolling_20_session_cap_is_exhausted(
    tmp_path,
) -> None:
    broker = _NoOrderBroker()
    order_store = OrderStore(tmp_path / "orders.json")
    order_store.add(
        {
            "ts": "2026-07-06T10:00:00+09:00",
            "action": "BUY",
            "strategy_scope": "shortterm",
            "code": "005930",
            "qty": 32,
            "filled_qty": 32,
            "fill_price": 100_000.0,
            "status": "FILLED",
        }
    )
    service = ExecutionService(
        position_service=PositionService(
            PositionStore(tmp_path / "positions.json")
        ),
        risk_service=RiskService(),
        broker_client=broker,
        order_store=order_store,
        state_store=AutoTradeStateStore(tmp_path / "state.json"),
    )
    service.start("paper")
    service.apply_runtime_parameters(
        shortterm_profile={
            "minimum_risk_reward": 1.35,
            "maximum_positions": 6,
            "maximum_new_buys_per_day": 3,
            "maximum_new_buys_per_cycle": 2,
        },
        active_allocation_parameters=_active_allocation(),
    )
    candidate = AutoTradeCandidateView(
        code="000660",
        name="SK Hynix",
        group_key="semiconductor",
        signal_state="BULLISH_CANDIDATE",
        pattern_name="UP_CHANNEL",
        total_score=70.0,
        rs_score=68.0,
        quality_score=67.0,
        lead_lag_score=68.0,
        chart_type_score=67.0,
        trend_structure_score=67.0,
        trade_setup="pullback",
        execution_status="now",
        entry_min=99_000.0,
        entry_max=101_000.0,
        stop_loss=96_000.0,
        target_1=108_000.0,
        target_2=112_000.0,
        risk_reward_1=2.0,
        warning_text="",
        suggested_position_pct=10.0,
        atr=2.0,
        vol_ratio=1.0,
    )

    result = service.evaluate_and_buy(
        candidate=candidate,
        available_cash=15_000_000.0,
        account_equity=20_000_000.0,
        current_price=100_000.0,
        current_group_count=0,
        actionable_candidates_count=6,
        top_candidate_score=70.0,
        snapshot_age_minutes=5.0,
        now=NOW,
    )

    assert result["ok"] is False
    assert result["daily_buy_budget"]["effective_remaining_krw"] == 0.0
    assert (
        result["daily_buy_budget"]["periods"]["rolling_20_session"][
            "total_remaining_krw"
        ]
        == 0.0
    )
    assert broker.buy_calls == []
