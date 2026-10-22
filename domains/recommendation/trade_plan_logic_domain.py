from __future__ import annotations

import math

from shared.models import MainRowData, TradePlan

# Setup recognition uses completed-session Wilder ATR%, not the retired close-
# movement proxy. Paired OHLC calibration supports this conservative 2x rescale
# of the old 3.0/2.8 ceilings; it is not a profitability-optimized parameter set.
# See the October22 entry review. Rebound risk brakes and ATR-based sizing/stops
# are separate controls and deliberately retain their conservative limits.
_PULLBACK_ATR_MAX_PCT = 6.0
_BREAKOUT_ATR_MAX_PCT = 5.6


def _safe(v: float | None) -> float | None:
    return None if v is None else float(v)


def _clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


def _round_price(v: float | None) -> float | None:
    if v is None:
        return None
    return round(float(v), 2)


def _derive_close(row: MainRowData) -> float | None:
    ma20 = _safe(row.ma20)
    gap20 = _safe(row.gap20)
    if ma20 is None or gap20 is None:
        return None
    return ma20 * (1.0 + gap20 / 100.0)


def _atr_price(close: float | None, atr_pct: float | None, mult: float = 1.0) -> float:
    if close is None or atr_pct is None:
        return 0.0
    return close * (atr_pct / 100.0) * mult


def _rr(entry: float | None, stop: float | None, target: float | None, side: str) -> float | None:
    if entry is None or stop is None or target is None:
        return None
    risk = (entry - stop) if side == "long" else (stop - entry)
    reward = (target - entry) if side == "long" else (entry - target)
    if risk <= 0:
        return None
    return round(reward / risk, 2)


def _recent_high_20(close: float | None, pullback_pct: float | None) -> float | None:
    if close is None or pullback_pct is None:
        return None
    denominator = 1.0 - float(pullback_pct) / 100.0
    if denominator <= 0.0:
        return None
    value = float(close) / denominator
    return value if math.isfinite(value) and value > 0.0 else None


def _structural_targets(
    *,
    row: MainRowData,
    setup: str,
    entry: float,
    close: float | None,
) -> list[float]:
    candidates: list[float | None] = []
    recent_high_20 = _safe(getattr(row, "recent_high_20", None)) or _recent_high_20(
        close, _safe(row.pullback20)
    )
    recent_high_60 = _safe(getattr(row, "recent_high_60", None))
    recent_high_120 = _safe(getattr(row, "recent_high_120", None))
    box_upper = _safe(row.box_upper)
    box_lower = _safe(row.box_lower)
    ma20 = _safe(row.ma20)

    if setup == "pullback":
        candidates.extend((box_upper, recent_high_20, recent_high_60, recent_high_120))
    elif setup == "breakout":
        candidates.extend((recent_high_20, recent_high_60, recent_high_120))
        if box_upper is not None and box_lower is not None and box_upper > box_lower:
            candidates.append(box_upper + (box_upper - box_lower))
    elif setup == "rebound":
        candidates.extend(
            (ma20, box_upper, recent_high_20, recent_high_60, recent_high_120)
        )

    normalized: list[float] = []
    for raw in candidates:
        if raw is None or not math.isfinite(float(raw)) or float(raw) <= entry:
            continue
        price = float(_round_price(raw) or 0.0)
        if price <= entry or any(abs(price - item) < 0.01 for item in normalized):
            continue
        normalized.append(price)
    return sorted(normalized)


def _position_pct(*, base: float, bullish: float, breakdown: float, atr: float | None, rr1: float | None) -> float:
    score = base
    if bullish >= 70:
        score += 2
    if breakdown >= 35:
        score -= 3
    if atr is not None and atr < 2.2:
        score += 2
    elif atr is not None and atr > 3.5:
        score -= 3
    if rr1 is not None and rr1 >= 1.8:
        score += 1
    elif rr1 is not None and rr1 < 1.5:
        score -= 3
    return float(_clamp(round(score), 5, 15))


def build_trade_plan(row: MainRowData) -> TradePlan:
    close = _derive_close(row)
    atr = _safe(row.atr)
    box_upper = _safe(row.box_upper)
    box_lower = _safe(row.box_lower)
    ma20 = _safe(row.ma20)
    prox = _safe(row.breakout_proximity_pct)
    gap20 = _safe(row.gap20)
    pullback20 = _safe(row.pullback20)
    rebound20 = _safe(row.rebound20)
    vol = _safe(row.vol_ratio)
    context_weakening = _safe(getattr(row, "context_weakening_score", None)) or 0.0
    market_risk_off = _safe(getattr(row, "market_risk_off_score", None)) or 0.0

    plan = TradePlan(
        trade_side="avoid",
        trade_setup="none",
        execution_status="wait",
        execution_reason="Wait for cleaner conditions.",
        warning_text="Signal quality is not ready yet.",
        suggested_position_pct=5.0,
    )

    if row.signal_state == "BULLISH_CANDIDATE":
        plan.trade_side = "long"

        is_pullback = (
            row.pattern_name in {"TIGHT_BASE", "UP_CHANNEL"}
            and gap20 is not None
            and -2.5 <= gap20 <= 4.5
            and pullback20 is not None
            and 2.0 <= pullback20 <= 12.0
            and (atr is None or atr <= _PULLBACK_ATR_MAX_PCT)
        )
        is_breakout = (
            box_upper is not None
            and prox is not None
            and prox <= 1.4
            and (vol is None or vol >= 1.05)
            and row.bullish_score >= 60
            and (gap20 is None or gap20 <= 6.0)
            and (atr is None or atr <= _BREAKOUT_ATR_MAX_PCT)
        ) or (
            row.pattern_name == "BREAKOUT_READY"
            and row.bullish_score >= 63
            and (vol is None or vol >= 1.1)
            and (gap20 is None or gap20 <= 5.5)
            and (atr is None or atr <= _BREAKOUT_ATR_MAX_PCT)
        )
        is_rebound = (
            (row.pattern_name == "EARLY_TURN" and row.pattern_score >= 50 and row.bullish_score >= 60)
            or (
                rebound20 is not None
                and rebound20 >= 6.5
                and row.pattern_score >= 52
                and row.bullish_score >= 60
                and (vol is None or vol >= 1.0)
            )
        )

        if is_pullback:
            plan.trade_setup = "pullback"
            if ma20 is not None:
                width = _atr_price(ma20, atr, 0.45) if atr is not None else ma20 * 0.01
                plan.entry_min = _round_price(ma20 - width)
                plan.entry_max = _round_price(ma20 + width)
            else:
                plan.entry_min = _round_price(close)
                plan.entry_max = _round_price(close)
            stop_base = box_lower if box_lower is not None else ma20
            stop_atr = (close - _atr_price(close, atr, 1.1)) if close is not None else None
            if stop_base is not None and stop_atr is not None:
                plan.stop_loss = _round_price(min(stop_base, stop_atr))
            else:
                plan.stop_loss = _round_price(stop_base or stop_atr)
            plan.execution_reason = "Prefer disciplined pullback entries near support."
            plan.warning_text = "Avoid chasing straight-line rebounds."
        elif is_breakout:
            plan.trade_setup = "breakout"
            if box_upper is not None:
                plan.entry_min = _round_price(box_upper * 0.998)
                plan.entry_max = _round_price(box_upper * 1.003)
            else:
                plan.entry_min = _round_price(close)
                plan.entry_max = _round_price(close)
            stop_anchor = ma20 if ma20 is not None else box_lower
            stop_atr = (close - _atr_price(close, atr, 1.0)) if close is not None else None
            if stop_anchor is not None and stop_atr is not None:
                plan.stop_loss = _round_price(min(stop_anchor, stop_atr))
            else:
                plan.stop_loss = _round_price(stop_anchor or stop_atr)
            plan.execution_reason = "Breakout can work, but use a tighter confirmation band."
            plan.warning_text = "Breakout entries are secondary and should not chase extension."
        elif is_rebound:
            plan.trade_setup = "rebound"
            base = close if close is not None else ma20
            if base is not None:
                width = _atr_price(base, atr, 0.5) if atr is not None else base * 0.012
                plan.entry_min = _round_price(base - width)
                plan.entry_max = _round_price(base + width)
                plan.stop_loss = _round_price(base - max(width * 1.2, _atr_price(base, atr, 1.0)))
            plan.execution_reason = "Early rebound setups need confirmation before sizing up."
            plan.warning_text = "Rebound setups fail quickly when momentum fades."

        if plan.trade_setup == "none":
            plan.trade_side = "avoid"
            plan.execution_status = "wait"
            plan.execution_reason = "No supported pullback, breakout, or rebound setup is ready."
            plan.warning_text = "Watch only until a complete entry, stop, and target plan forms."
            return plan

        entry_ref = plan.entry_max or plan.entry_min
        if close is not None and entry_ref is not None and close > entry_ref * 1.01:
            plan.execution_status = "chase_forbidden"
            plan.execution_reason = "Price already stretched above the preferred entry zone."
            plan.warning_text = "Do not chase an overextended move."
        elif plan.entry_min is not None and close is not None and close < plan.entry_min * 0.995:
            plan.execution_status = "wait"
            plan.execution_reason = "Still below the preferred entry pocket. Wait for support confirmation."
        else:
            plan.execution_status = "now"

        structural_target_used = False
        if plan.entry_max and plan.stop_loss:
            entry = float(plan.entry_max)
            risk = entry - float(plan.stop_loss)
            if risk > 0:
                fallback_target_1 = entry + risk * 1.5
                fallback_target_2 = entry + risk * 2.5
                structural_targets = _structural_targets(
                    row=row,
                    setup=plan.trade_setup,
                    entry=entry,
                    close=close,
                )
                if structural_targets:
                    structural_target_used = True
                    plan.target_1 = _round_price(structural_targets[0])
                    plan.target_2 = _round_price(
                        max(structural_targets[1], structural_targets[0] + risk)
                        if len(structural_targets) > 1
                        else max(fallback_target_2, structural_targets[0] + risk)
                    )
                else:
                    plan.target_1 = _round_price(fallback_target_1)
                    plan.target_2 = _round_price(fallback_target_2)

        plan.risk_reward_1 = _rr(plan.entry_max or plan.entry_min, plan.stop_loss, plan.target_1, "long")
        plan.risk_reward_2 = _rr(plan.entry_max or plan.entry_min, plan.stop_loss, plan.target_2, "long")
        plan.suggested_position_pct = _position_pct(
            base=10,
            bullish=row.bullish_score,
            breakdown=row.breakdown_score,
            atr=atr,
            rr1=plan.risk_reward_1,
        )
        if plan.trade_setup == "rebound":
            plan.suggested_position_pct = min(plan.suggested_position_pct, 8.0)
        if structural_target_used and (
            plan.risk_reward_1 is None or plan.risk_reward_1 < 1.5
        ):
            plan.execution_status = "wait"
            plan.execution_reason = "Nearest structural resistance offers less than 1.5R."
            plan.warning_text = "Skip the entry until price, stop, and resistance leave at least 1.5R of room."

        if gap20 is not None and gap20 >= 9.0:
            plan.execution_status = "chase_forbidden"
            plan.execution_reason = "Gap versus MA20 is too extended for a disciplined entry."
            plan.warning_text = "Overheated names stay watch-only until they reset."
        if plan.trade_setup == "rebound" and (
            (atr is not None and atr >= 4.0) or (gap20 is not None and gap20 >= 7.0)
        ):
            plan.execution_status = "chase_forbidden"
            plan.execution_reason = "Rebound setup is too volatile or extended for a fresh entry."
            plan.warning_text = "Treat this as rebound watch-only until volatility cools or price resets."
            plan.suggested_position_pct = min(plan.suggested_position_pct, 6.0)
        if plan.trade_setup == "rebound" and context_weakening >= 52.0:
            plan.execution_status = "wait"
            plan.execution_reason = "Rebound setups need a cleaner reset when group context is already weakening."
            plan.warning_text = "Keep rebound setups on a short leash until breadth stabilizes."
            plan.suggested_position_pct = min(plan.suggested_position_pct, 7.0)
        if context_weakening >= 70.0:
            plan.execution_status = "wait"
            plan.execution_reason = "Leader and breadth weakness are raising follow-through risk."
            plan.warning_text = "Avoid chasing while the group leader and breadth are fading."
            plan.suggested_position_pct = min(plan.suggested_position_pct, 6.0)
        elif context_weakening >= 58.0:
            if plan.trade_setup in {"breakout", "rebound"}:
                plan.execution_status = "wait"
                plan.execution_reason = "Context risk is elevated, so wait for a cleaner reset."
            plan.warning_text = "Group momentum is fading. Favor smaller size and review partial profits."
            plan.suggested_position_pct = min(plan.suggested_position_pct, 9.0)
        elif market_risk_off >= 70.0:
            plan.warning_text = "Broad market risk-off conditions reduce late follow-through."
            plan.suggested_position_pct = min(plan.suggested_position_pct, 9.0)

    elif row.signal_state in {"BEARISH_WATCH", "BREAKDOWN"}:
        plan.trade_side = "short_like"

        is_breakdown_follow = row.signal_state == "BREAKDOWN" or row.breakdown_score >= 45
        if is_breakdown_follow:
            plan.trade_setup = "breakdown_follow"
            base = close if close is not None else (box_lower or ma20)
            if base is not None:
                width = _atr_price(base, atr, 0.5) if atr is not None else base * 0.012
                plan.entry_min = _round_price(base - width)
                plan.entry_max = _round_price(base + width)
                stop_box = box_lower if box_lower is not None else ma20
                stop_atr = _round_price(base + max(width * 1.2, _atr_price(base, atr, 1.0)))
                if stop_box is not None and stop_atr is not None:
                    plan.stop_loss = _round_price(max(stop_box, stop_atr))
                else:
                    plan.stop_loss = _round_price(stop_box or stop_atr)
            entry_ref = plan.entry_min or plan.entry_max
            if entry_ref is not None and plan.stop_loss is not None:
                risk = plan.stop_loss - entry_ref
                if risk > 0:
                    plan.target_1 = _round_price(entry_ref - risk * 1.5)
                    plan.target_2 = _round_price(entry_ref - risk * 2.5)
            plan.risk_reward_1 = _rr(plan.entry_min or plan.entry_max, plan.stop_loss, plan.target_1, "short_like")
            plan.risk_reward_2 = _rr(plan.entry_min or plan.entry_max, plan.stop_loss, plan.target_2, "short_like")
            plan.suggested_position_pct = _position_pct(
                base=8,
                bullish=0.0,
                breakdown=row.breakdown_score,
                atr=atr,
                rr1=plan.risk_reward_1,
            )
            plan.execution_status = "wait"
            plan.execution_reason = "Breakdown follow setups stay defensive for long-only execution."
            plan.warning_text = "Reduce exposure into weak rebounds."
        else:
            plan.trade_side = "avoid"
            plan.trade_setup = "none"
            plan.execution_status = "wait"
            plan.execution_reason = "Trend damage is still unresolved."
            plan.warning_text = "Stand aside until support is rebuilt."
            plan.suggested_position_pct = 5.0

        if atr is not None and atr >= 4.0:
            plan.execution_status = "chase_forbidden"
            plan.execution_reason = "Volatility is too high for disciplined execution."
            plan.warning_text = "Observe only until volatility contracts."

    return plan
