from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from domains.analysis_gateway.view_models_domain import AutoTradeCandidateView
from domains.execution.autotrade_state_store_infra import AutoTradeStateStore
from domains.execution.execution_service_application import ExecutionService
from domains.execution.order_store_infra import OrderStore
from domains.position.position_service_application import PositionService
from domains.position.position_store_infra import PositionStore
from domains.risk.risk_service_application import RiskService
from domains.risk.operational_limits import (
    MAX_DAILY_NEW_BUYS,
    MAX_NEW_BUYS_PER_CYCLE,
    MAX_OPEN_POSITIONS,
)
from domains.risk.premarket_parameter_policy import shortterm_buy_count_limits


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


def _preflight(
    service: RiskService,
    *,
    risk_reward: float,
    snapshot_age_minutes: float = 5.0,
) -> dict:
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
        snapshot_age_minutes=snapshot_age_minutes,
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
    assert result["maximum_positions"] == MAX_OPEN_POSITIONS
    assert result["maximum_new_buys_per_day"] == MAX_DAILY_NEW_BUYS
    assert result["maximum_new_buys_per_cycle"] == MAX_NEW_BUYS_PER_CYCLE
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
    assert result["minimum_risk_reward"] == 1.35
    assert regime.target_position_count == 6
    assert regime.max_new_buys_per_cycle == 2
    assert regime.target_investment_ratio == 0.33
    assert regime.daily_new_buy_target_krw == 55_000.0
    assert regime.daily_new_buy_cap_krw == 440_000.0
    assert regime.effective_minimum_order_notional_krw == 27_500.0
    assert _preflight(service, risk_reward=1.35)["ok"] is True
    assert _preflight(service, risk_reward=1.34)["ok"] is False


def test_runtime_minimum_order_never_exceeds_available_daily_buy_budget() -> None:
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
    assert regime.effective_minimum_order_notional_krw == 50_000.0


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

    assert result["minimum_risk_reward"] == 1.3
    assert result["maximum_positions"] == MAX_OPEN_POSITIONS
    assert result["maximum_new_buys_per_day"] == MAX_DAILY_NEW_BUYS
    assert result["maximum_new_buys_per_cycle"] == MAX_NEW_BUYS_PER_CYCLE


def test_operational_position_and_daily_buy_ceiling_blocks_only_after_limit() -> None:
    service = RiskService()
    profile = service.build_capital_profile(
        account_equity=50_000_000.0,
        available_cash=50_000_000.0,
        current_price=100_000.0,
    )
    regime = service.assess_market_regime(
        actionable_candidates_count=0,
        top_candidate_score=None,
    )

    allowed, reason = service.validate_open(
        daily_realized_pnl=0.0,
        current_group_count=0,
        current_open_positions=MAX_OPEN_POSITIONS - 1,
        today_buy_count_total=MAX_DAILY_NEW_BUYS - 1,
        market_regime=regime,
        profile=profile,
    )
    assert allowed is True
    assert reason is None

    blocked_positions, position_reason = service.validate_open(
        daily_realized_pnl=0.0,
        current_group_count=0,
        current_open_positions=MAX_OPEN_POSITIONS,
        today_buy_count_total=0,
        market_regime=regime,
        profile=profile,
    )
    assert blocked_positions is False
    assert position_reason == "Maximum concurrent positions reached."

    blocked_daily, daily_reason = service.validate_open(
        daily_realized_pnl=0.0,
        current_group_count=0,
        current_open_positions=0,
        today_buy_count_total=MAX_DAILY_NEW_BUYS,
        market_regime=regime,
        profile=profile,
    )
    assert blocked_daily is False
    assert daily_reason == "Daily new-buy limit reached."


def test_pending_sell_does_not_free_an_open_position_slot_before_fill() -> None:
    execution = object.__new__(ExecutionService)
    execution.order_store = SimpleNamespace(
        list_pending=lambda _limit: [{"code": "000001", "action": "SELL"}]
    )
    positions = [
        {"code": f"{index:06d}"}
        for index in range(1, MAX_OPEN_POSITIONS + 1)
    ]

    assert execution._reserved_new_position_buy_slots(positions=positions) == 0
    profile = RiskService().build_capital_profile(
        account_equity=50_000_000.0,
        available_cash=50_000_000.0,
        current_price=100_000.0,
    )
    allowed, reason = RiskService().validate_open(
        daily_realized_pnl=0.0,
        current_group_count=0,
        current_open_positions=len(positions),
        today_buy_count_total=0,
        market_regime=RiskService().assess_market_regime(
            actionable_candidates_count=0,
            top_candidate_score=None,
        ),
        profile=profile,
    )

    assert allowed is False
    assert reason == "Maximum concurrent positions reached."


def test_dynamic_overlay_multiplier_cannot_exceed_operational_daily_or_cycle_cap() -> None:
    assert shortterm_buy_count_limits(
        market_strength=100.0,
        neutral_market_strength=50.0,
        strong_market_strength=80.0,
        maximum_multiplier=2.0,
        maximum_positions=MAX_OPEN_POSITIONS,
        base_daily_limit=MAX_DAILY_NEW_BUYS,
        base_cycle_limit=MAX_NEW_BUYS_PER_CYCLE,
    ) == (MAX_DAILY_NEW_BUYS, MAX_NEW_BUYS_PER_CYCLE)
    assert shortterm_buy_count_limits(
        market_strength=25.0,
        neutral_market_strength=50.0,
        strong_market_strength=80.0,
        maximum_multiplier=2.0,
        maximum_positions=MAX_OPEN_POSITIONS,
        base_daily_limit=MAX_DAILY_NEW_BUYS,
        base_cycle_limit=MAX_NEW_BUYS_PER_CYCLE,
    ) == (0, 0)
    assert shortterm_buy_count_limits(
        market_strength=100.0,
        neutral_market_strength=50.0,
        strong_market_strength=80.0,
        maximum_multiplier=2.0,
        maximum_positions=MAX_OPEN_POSITIONS,
        base_daily_limit=0,
        base_cycle_limit=MAX_NEW_BUYS_PER_CYCLE,
    ) == (0, 0)


def test_stale_quote_is_a_final_preflight_blocker() -> None:
    result = _preflight(
        RiskService(),
        risk_reward=1.5,
        snapshot_age_minutes=181.0,
    )

    assert result["ok"] is False
    assert any("snapshot" in blocker.lower() for blocker in result["blockers"])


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


def _no_order_execution_service(tmp_path) -> tuple[ExecutionService, _NoOrderBroker]:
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
    service.start("paper")
    return service, broker


def test_final_buy_consumer_blocks_actionable_false_before_broker_call(tmp_path) -> None:
    service, broker = _no_order_execution_service(tmp_path)

    result = service.evaluate_and_buy(
        candidate=SimpleNamespace(actionable=False, code="000001"),
        available_cash=10_000_000.0,
        account_equity=10_000_000.0,
        current_price=100_000.0,
        current_group_count=0,
        snapshot_age_minutes=5.0,
        now=NOW,
    )

    assert result["ok"] is False
    assert result["blockers"] == ["actionable=false"]
    assert broker.buy_calls == []


def test_final_buy_consumer_blocks_ctx_failure_before_broker_call(tmp_path) -> None:
    service, broker = _no_order_execution_service(tmp_path)

    result = service.evaluate_and_buy(
        candidate=SimpleNamespace(code="000001"),
        available_cash=10_000_000.0,
        account_equity=10_000_000.0,
        current_price=100_000.0,
        current_group_count=0,
        snapshot_age_minutes=5.0,
        now=NOW,
        ctx_enabled=True,
        ctx_entry_allowed=False,
    )

    assert result["ok"] is False
    assert result["blockers"] == ["ctx_entry_not_allowed"]
    assert broker.buy_calls == []


def test_daily_six_buy_cap_also_blocks_preclose_before_broker_call(tmp_path) -> None:
    broker = _NoOrderBroker()
    order_store = OrderStore(tmp_path / "orders.json")
    today = datetime.now(KST).date().isoformat()
    for index in range(MAX_DAILY_NEW_BUYS):
        order_store.add(
            {
                "ts": f"{today}T10:0{index}:00+09:00",
                "action": "BUY",
                "strategy_scope": "shortterm",
                "code": f"00000{index + 1}",
                "qty": 1,
                "filled_qty": 1,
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

    candidate = AutoTradeCandidateView(
        code="000100",
        name="Test",
        group_key="test",
        signal_state="BULLISH_CANDIDATE",
        pattern_name="UP_CHANNEL",
        total_score=70.0,
        rs_score=70.0,
        quality_score=70.0,
        trade_setup="pullback",
        execution_status="now",
        entry_min=100_000.0,
        entry_max=101_000.0,
        stop_loss=96_000.0,
        target_1=108_000.0,
        target_2=112_000.0,
        risk_reward_1=1.5,
        warning_text="",
        suggested_position_pct=8.0,
        atr=2.0,
        vol_ratio=1.0,
        preclose_entry_ready=True,
    )
    result = service.evaluate_and_buy(
        candidate=candidate,
        available_cash=15_000_000.0,
        account_equity=50_000_000.0,
        current_price=100_000.0,
        current_group_count=0,
        actionable_candidates_count=6,
        top_candidate_score=70.0,
        snapshot_age_minutes=5.0,
        now=NOW.replace(hour=14, minute=45),
    )

    assert result["ok"] is False
    assert result["reason"] == "Daily new-buy limit reached."
    assert result["preflight"]["market_regime"]["max_new_buys_per_cycle"] <= MAX_NEW_BUYS_PER_CYCLE
    assert broker.buy_calls == []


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
        trade_setup="pullback",
        execution_status="now",
        entry_min=99_000.0,
        entry_max=101_000.0,
        stop_loss=96_000.0,
        target_1=108_000.0,
        target_2=112_000.0,
        risk_reward_1=1.35,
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
