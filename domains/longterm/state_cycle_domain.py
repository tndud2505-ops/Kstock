from __future__ import annotations

import math
from typing import Any


PRICE_SELL_POLICY = "industry-state-price-weakness-v1"


def price_sell_confirmation(candidate: dict[str, Any], *, source_session_date: str) -> dict[str, Any]:
    """Confirm stock weakness, never industry/score weakness alone.

    All three completed-session horizons must be present. In particular a
    missing return is not zero, and an old cached confirmation is not authority.
    """
    returns = {}
    for key in ("return_5d_pct", "return_1m_pct", "return_3m_pct"):
        raw = candidate.get(key)
        try:
            value = float(raw) if raw is not None and not isinstance(raw, bool) else float("nan")
        except (TypeError, ValueError):
            value = float("nan")
        returns[key] = value if math.isfinite(value) else None
    try:
        close = float(candidate.get("close") or 0)
    except (TypeError, ValueError):
        close = 0.0
    price_date = str(candidate.get("price_as_of_date") or "")[:10]
    feature_date = str(candidate.get("feature_as_of_date") or "")[:10]
    ready = bool(source_session_date and price_date == source_session_date
                 and feature_date == source_session_date
                 and math.isfinite(close) and close > 0
                 and all(value is not None for value in returns.values()))
    negative = sum(value is not None and value < 0 for value in returns.values())
    decision = str(candidate.get("trade_decision") or "")
    evidence = {"policy_version": PRICE_SELL_POLICY, "source_session_date": source_session_date,
                "price_as_of_date": price_date, "feature_as_of_date": feature_date, "returns": returns,
                "negative_windows": negative, "data_ready": ready,
                "stock_weakness_confirmed": ready and negative >= 2}
    return {"price_sell_evidence": evidence,
            "price_exit_confirmed": ready and negative >= 2 and decision == "exit",
            "price_trim_confirmed": ready and negative >= 2 and decision == "trim_hold"}

INDUSTRY_STATE_UPTREND = "uptrend"
INDUSTRY_STATE_TURNAROUND = "turnaround"
INDUSTRY_STATE_RECOVERY = "recovery"
INDUSTRY_STATE_MIXED = "mixed"
INDUSTRY_STATE_COOLING = "cooling"
INDUSTRY_STATE_WEAK = "weak"
INDUSTRY_STATE_DATA_INSUFFICIENT = "data_insufficient"

INDUSTRY_STATE_LABELS = {
    INDUSTRY_STATE_UPTREND: "상승 추세",
    INDUSTRY_STATE_TURNAROUND: "전환 초입",
    INDUSTRY_STATE_RECOVERY: "회복 진행",
    INDUSTRY_STATE_MIXED: "혼조 구간",
    INDUSTRY_STATE_COOLING: "과열 후 둔화",
    INDUSTRY_STATE_WEAK: "약세 지속",
    INDUSTRY_STATE_DATA_INSUFFICIENT: "판단 보류",
}

LEGACY_INDUSTRY_STATE_MAP = {
    "extended_momentum": INDUSTRY_STATE_UPTREND,
    "early_turn": INDUSTRY_STATE_TURNAROUND,
    "confirmed_recovery": INDUSTRY_STATE_RECOVERY,
    "neutral": INDUSTRY_STATE_MIXED,
    "rollover": INDUSTRY_STATE_COOLING,
    "laggard": INDUSTRY_STATE_WEAK,
    "legacy_unknown": INDUSTRY_STATE_MIXED,
    "unknown": INDUSTRY_STATE_MIXED,
}

STOCK_STATE_STRONG = "strong"
STOCK_STATE_RELATIVE_STRONG = "relative_strong"
STOCK_STATE_RECOVERY_CONFIRMED = "recovery_confirmed"
STOCK_STATE_SYNCHRONIZED = "synchronized"
STOCK_STATE_RECOVERY_WATCH = "recovery_watch"
STOCK_STATE_RECENT_COOLING = "recent_cooling"
STOCK_STATE_COOLING_WEAKNESS = "cooling_weakness"
STOCK_STATE_CHASING_RISK = "chasing_risk"
STOCK_STATE_FRAGILE_REBOUND = "fragile_rebound"
STOCK_STATE_MIXED = "mixed"
STOCK_STATE_WEAK = "weak"

STOCK_STATE_LABELS = {
    STOCK_STATE_STRONG: "종목 강함",
    STOCK_STATE_RELATIVE_STRONG: "상대 강세",
    STOCK_STATE_RECOVERY_CONFIRMED: "종목 회복 확인",
    STOCK_STATE_SYNCHRONIZED: "종목 동행",
    STOCK_STATE_RECOVERY_WATCH: "회복 신호 확인",
    STOCK_STATE_RECENT_COOLING: "최근 둔화",
    STOCK_STATE_COOLING_WEAKNESS: "둔화 취약",
    STOCK_STATE_CHASING_RISK: "추격 위험",
    STOCK_STATE_FRAGILE_REBOUND: "반등 취약",
    STOCK_STATE_MIXED: "관찰",
    STOCK_STATE_WEAK: "약세",
}

TRADE_DECISION_BUY_OR_HOLD = "buy_or_hold"
TRADE_DECISION_SMALL_NEW_BUY = "small_new_buy"
TRADE_DECISION_BUY_OR_ADD = "buy_or_add"
TRADE_DECISION_WATCH_ONLY = "watch_only"
TRADE_DECISION_TRIM_HOLD = "trim_hold"
TRADE_DECISION_EXIT = "exit"

TRADE_DECISION_LABELS = {
    TRADE_DECISION_BUY_OR_HOLD: "보유 유지 또는 신규 편입",
    TRADE_DECISION_SMALL_NEW_BUY: "소규모 신규 편입",
    TRADE_DECISION_BUY_OR_ADD: "신규 편입/추가",
    TRADE_DECISION_WATCH_ONLY: "관찰만",
    TRADE_DECISION_TRIM_HOLD: "신규 금지, 필요시 비중 축소",
    TRADE_DECISION_EXIT: "청산 또는 신규 금지",
}


def normalize_industry_state(value: Any) -> str:
    normalized = str(value or "").strip().lower()
    if normalized in INDUSTRY_STATE_LABELS:
        return normalized
    return LEGACY_INDUSTRY_STATE_MAP.get(normalized, INDUSTRY_STATE_MIXED)


def normalize_stock_state(value: Any) -> str:
    normalized = str(value or "").strip().lower()
    if normalized in STOCK_STATE_LABELS:
        return normalized
    return STOCK_STATE_MIXED


def normalize_trade_decision(value: Any) -> str:
    normalized = str(value or "").strip().lower()
    if normalized in TRADE_DECISION_LABELS:
        return normalized
    return TRADE_DECISION_WATCH_ONLY


def _safe_float(value: Any) -> float | None:
    try:
        if value is None or value == "":
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _count_positive(*values: Any) -> int:
    return sum(1 for value in values if (_safe_float(value) or 0.0) > 0.0)


def _count_negative(*values: Any) -> int:
    return sum(1 for value in values if (_safe_float(value) or 0.0) < 0.0)


def industry_state_label(value: str) -> str:
    return INDUSTRY_STATE_LABELS.get(normalize_industry_state(value), "판단 보류")


def stock_state_label(value: str) -> str:
    return STOCK_STATE_LABELS.get(normalize_stock_state(value), "관찰")


def trade_decision_label(value: str) -> str:
    return TRADE_DECISION_LABELS.get(normalize_trade_decision(value), "관찰만")


def trade_decision_weight_multiplier(value: str) -> float:
    normalized = normalize_trade_decision(value)
    if normalized == TRADE_DECISION_SMALL_NEW_BUY:
        return 0.5
    if normalized in {TRADE_DECISION_BUY_OR_HOLD, TRADE_DECISION_BUY_OR_ADD}:
        return 1.0
    return 0.0


def scenario_trade_weight_multiplier(trade_decision: str, scenario_risk_tier: str) -> float:
    """The ordinary scenario and its selected waitlist share this sizing cap."""
    multiplier = trade_decision_weight_multiplier(trade_decision)
    if scenario_risk_tier == "soft_review":
        multiplier = min(multiplier, trade_decision_weight_multiplier(TRADE_DECISION_SMALL_NEW_BUY))
    return multiplier


def trade_decision_allows_new_buy(value: str) -> bool:
    return normalize_trade_decision(value) in {
        TRADE_DECISION_BUY_OR_HOLD,
        TRADE_DECISION_SMALL_NEW_BUY,
        TRADE_DECISION_BUY_OR_ADD,
    }


def classify_industry_state(
    *,
    return_5d: float | None,
    return_1m: float | None,
    return_3m: float | None,
    return_6m: float | None,
    return_12m: float | None,
    persistence_score: int | float | None,
    turnaround_score: float | None,
    leader_ratio: float | None,
    leader_count: int | float | None,
) -> str:
    if return_3m is None and return_6m is None and return_12m is None:
        return INDUSTRY_STATE_DATA_INSUFFICIENT

    has_leader_confirmation = (leader_count or 0.0) >= 3.0 or (leader_ratio or 0.0) >= 20.0
    has_turnaround_confirmation = (turnaround_score or 0.0) >= 40.0
    has_recovery_confirmation = (persistence_score or 0.0) >= 1.0 or has_leader_confirmation
    has_short_weakness = (return_1m is not None and return_1m < 0.0) or (return_5d is not None and return_5d < 0.0)

    if (return_3m or -1.0) > 0.0 and (return_6m or -1.0) > 0.0 and (return_12m or -1.0) > 0.0 and has_short_weakness:
        return INDUSTRY_STATE_COOLING
    if (return_3m or -1.0) > 0.0 and (return_6m or -1.0) > 0.0 and (return_12m or -1.0) > 0.0:
        return INDUSTRY_STATE_UPTREND
    if (return_3m or -1.0) > 0.0 and (return_6m or 0.0) <= 0.0 and (return_12m or 0.0) <= 0.0 and (has_turnaround_confirmation or has_leader_confirmation):
        return INDUSTRY_STATE_TURNAROUND
    if (return_3m or 0.0) <= 0.0 and (return_6m or 0.0) <= 0.0 and (return_12m or 0.0) <= 18.0 and (return_1m or 0.0) > 0.0 and (return_5d or 0.0) > 0.0 and (has_turnaround_confirmation or has_leader_confirmation):
        return INDUSTRY_STATE_TURNAROUND
    if (return_3m or 0.0) < 0.0 and (return_6m or -1.0) > 0.0 and (return_12m or -1.0) > 0.0:
        return INDUSTRY_STATE_COOLING
    if (return_3m or 1.0) < 0.0 and (return_6m or 1.0) < 0.0 and (return_12m or 1.0) < 0.0:
        return INDUSTRY_STATE_WEAK
    if (return_3m or -1.0) > 0.0 and (return_6m or -1.0) > 0.0 and ((return_12m or 0.0) <= 0.0 or has_recovery_confirmation):
        return INDUSTRY_STATE_RECOVERY
    return INDUSTRY_STATE_MIXED


def classify_stock_state(
    *,
    industry_state: str,
    return_5d: float | None,
    return_1m: float | None,
    return_3m: float | None,
    above_ma120: bool | None,
    max_drawdown_6m_pct: float | None,
    volatility_60d_pct: float | None,
    industry_return_5d: float | None,
    industry_return_1m: float | None,
    industry_return_3m: float | None,
) -> str:
    recent_positive = _count_positive(return_5d, return_1m)
    recent_negative = _count_negative(return_5d, return_1m)
    industry_recent_positive = _count_positive(industry_return_5d, industry_return_1m, industry_return_3m)
    industry_recent_negative = _count_negative(industry_return_5d, industry_return_1m)
    stable_risk = (max_drawdown_6m_pct is None or max_drawdown_6m_pct > -45.0) and (
        volatility_60d_pct is None or volatility_60d_pct < 120.0
    )
    above_long_trend = above_ma120 is True
    recent_absolute_weak = _count_negative(return_3m, return_1m, return_5d) >= 2
    normalized_state = normalize_industry_state(industry_state)

    if normalized_state == INDUSTRY_STATE_UPTREND:
        if recent_negative > 0 or industry_recent_negative > 0:
            return STOCK_STATE_RECENT_COOLING
        if not stable_risk:
            return STOCK_STATE_CHASING_RISK
        if industry_recent_positive >= 2 and above_long_trend:
            return STOCK_STATE_STRONG
        return STOCK_STATE_RELATIVE_STRONG

    if normalized_state == INDUSTRY_STATE_RECOVERY:
        if recent_positive >= 2 and (above_long_trend or industry_recent_positive >= 2):
            return STOCK_STATE_SYNCHRONIZED
        if recent_positive >= 1 or industry_recent_positive >= 1:
            return STOCK_STATE_RECOVERY_CONFIRMED
        return STOCK_STATE_WEAK

    if normalized_state == INDUSTRY_STATE_TURNAROUND:
        if recent_absolute_weak and industry_recent_positive >= 2:
            return STOCK_STATE_FRAGILE_REBOUND
        if recent_positive >= 2 and industry_recent_positive >= 2:
            return STOCK_STATE_RECOVERY_CONFIRMED
        if recent_positive >= 1 or industry_recent_positive >= 1:
            return STOCK_STATE_RECOVERY_WATCH
        return STOCK_STATE_WEAK

    if normalized_state == INDUSTRY_STATE_COOLING:
        if recent_negative > 0 or industry_recent_negative > 0:
            return STOCK_STATE_COOLING_WEAKNESS
        if stable_risk and (industry_recent_positive >= 1 or above_long_trend):
            return STOCK_STATE_RECOVERY_WATCH
        return STOCK_STATE_CHASING_RISK

    if normalized_state == INDUSTRY_STATE_WEAK:
        if recent_positive >= 1 and industry_recent_positive >= 1 and stable_risk:
            return STOCK_STATE_RECOVERY_WATCH
        return STOCK_STATE_WEAK

    if industry_recent_positive >= 2 and recent_positive >= 1:
        return STOCK_STATE_RELATIVE_STRONG
    if recent_negative > 0 or industry_recent_negative > 0:
        return STOCK_STATE_RECENT_COOLING
    return STOCK_STATE_MIXED


def classify_trade_decision(*, industry_state: str, stock_state: str) -> str:
    normalized_industry = normalize_industry_state(industry_state)
    normalized_stock = normalize_stock_state(stock_state)

    if normalized_industry == INDUSTRY_STATE_UPTREND and normalized_stock == STOCK_STATE_STRONG:
        return TRADE_DECISION_BUY_OR_HOLD
    if normalized_industry == INDUSTRY_STATE_TURNAROUND and normalized_stock == STOCK_STATE_RECOVERY_CONFIRMED:
        return TRADE_DECISION_SMALL_NEW_BUY
    if normalized_industry == INDUSTRY_STATE_RECOVERY and normalized_stock == STOCK_STATE_SYNCHRONIZED:
        return TRADE_DECISION_BUY_OR_ADD
    if normalized_industry == INDUSTRY_STATE_MIXED:
        return TRADE_DECISION_WATCH_ONLY
    if normalized_industry == INDUSTRY_STATE_COOLING:
        if normalized_stock in {STOCK_STATE_COOLING_WEAKNESS, STOCK_STATE_CHASING_RISK, STOCK_STATE_RECENT_COOLING}:
            return TRADE_DECISION_TRIM_HOLD
        return TRADE_DECISION_WATCH_ONLY
    if normalized_industry == INDUSTRY_STATE_WEAK:
        return TRADE_DECISION_EXIT
    return TRADE_DECISION_WATCH_ONLY


def trim_sell_qty(current_qty: int) -> int:
    qty = max(0, int(current_qty or 0))
    if qty <= 1:
        return qty
    return max(1, int(math.ceil(qty / 2.0)))
