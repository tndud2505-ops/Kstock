from __future__ import annotations

from shared.models import MainRowData, TradePlan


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

    # Base neutral plan
    plan = TradePlan(
        trade_side="avoid",
        trade_setup="none",
        execution_status="wait",
        execution_reason="관망 구간입니다.",
        warning_text="신호 확정 전 관망",
        suggested_position_pct=5.0,
    )

    if row.signal_state == "BULLISH_CANDIDATE":
        plan.trade_side = "long"

        is_breakout = (
            box_upper is not None
            and prox is not None
            and prox <= 2.8
            and (vol is None or vol >= 0.8)
            and row.bullish_score >= 55
        ) or (
            row.pattern_name == "BREAKOUT_READY"
            and row.bullish_score >= 55
            and (vol is None or vol >= 0.8)
        )
        is_pullback = (
            row.pattern_name in {"TIGHT_BASE", "UP_CHANNEL"}
            and gap20 is not None
            and -2.5 <= gap20 <= 4.5
            and pullback20 is not None
            and 2.0 <= pullback20 <= 12.0
            and (atr is None or atr <= 3.0)
        )
        is_rebound = (
            row.pattern_name == "EARLY_TURN"
            or (rebound20 is not None and rebound20 >= 5.0 and row.pattern_score >= 45)
        )

        if is_breakout:
            plan.trade_setup = "breakout"
            if box_upper is not None:
                plan.entry_min = _round_price(box_upper * 0.997)
                plan.entry_max = _round_price(box_upper * 1.005)
            else:
                plan.entry_min = _round_price(close)
                plan.entry_max = _round_price(close)
            stop_anchor = ma20 if ma20 is not None else box_lower
            stop_atr = (close - _atr_price(close, atr, 1.0)) if close is not None else None
            if stop_anchor is not None and stop_atr is not None:
                plan.stop_loss = _round_price(min(stop_anchor, stop_atr))
            else:
                plan.stop_loss = _round_price(stop_anchor or stop_atr)
            plan.execution_reason = "박스 상단 돌파 시나리오입니다. 돌파 확인 후 접근하세요."
            plan.warning_text = "상단 이탈 후 급등 추격 금지"
        elif is_pullback:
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
            plan.execution_reason = "눌림 구간 재진입 시나리오입니다. 분할 진입이 유리합니다."
            plan.warning_text = "반등 과열 시 추격 금지"
        elif is_rebound:
            plan.trade_setup = "rebound"
            base = close if close is not None else ma20
            if base is not None:
                width = _atr_price(base, atr, 0.5) if atr is not None else base * 0.012
                plan.entry_min = _round_price(base - width)
                plan.entry_max = _round_price(base + width)
                plan.stop_loss = _round_price(base - max(width * 1.2, _atr_price(base, atr, 1.0)))
            plan.execution_reason = "초기 반전 확인형 접근입니다. 신호 재확인 후 진입하세요."
            plan.warning_text = "반전 실패 가능성 주의"

        entry_ref = plan.entry_max or plan.entry_min
        if close is not None and entry_ref is not None and close > entry_ref * 1.01:
            plan.execution_status = "chase_forbidden"
            plan.execution_reason = "진입 상단을 이미 이탈해 추격 매수 금지 구간입니다."
            plan.warning_text = "추격 금지"
        elif plan.entry_min is not None and close is not None and close < plan.entry_min * 0.995:
            plan.execution_status = "wait"
            plan.execution_reason = "진입 구간 도달 전입니다. 눌림 확인 후 접근하세요."
        else:
            plan.execution_status = "now"

        if plan.entry_max and plan.stop_loss:
            risk = plan.entry_max - plan.stop_loss
            if risk > 0:
                plan.target_1 = _round_price(plan.entry_max + risk * 1.5)
                plan.target_2 = _round_price(plan.entry_max + risk * 2.5)

        plan.risk_reward_1 = _rr(plan.entry_max or plan.entry_min, plan.stop_loss, plan.target_1, "long")
        plan.risk_reward_2 = _rr(plan.entry_max or plan.entry_min, plan.stop_loss, plan.target_2, "long")
        plan.suggested_position_pct = _position_pct(
            base=10,
            bullish=row.bullish_score,
            breakdown=row.breakdown_score,
            atr=atr,
            rr1=plan.risk_reward_1,
        )

        if gap20 is not None and gap20 >= 9.0:
            plan.execution_status = "chase_forbidden"
            plan.execution_reason = "20일선 이격이 커 과열 구간입니다."
            plan.warning_text = "과열 추격 금지"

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
            plan.execution_reason = "지지 이탈 추세 주의 구간입니다. 신규 매수는 보류하세요."
            plan.warning_text = "보유자는 반등 시 비중 축소 검토"
        else:
            plan.trade_side = "avoid"
            plan.trade_setup = "none"
            plan.execution_status = "wait"
            plan.execution_reason = "하락 주의 구간입니다. 지지 회복 전 신규 접근을 보류하세요."
            plan.warning_text = "신규 매수 보류 / 지지 회복 전 관망"
            plan.suggested_position_pct = 5.0

        if atr is not None and atr >= 4.0:
            plan.execution_status = "chase_forbidden"
            plan.execution_reason = "변동성이 과도해 추격 대응을 금지합니다."
            plan.warning_text = "낙폭 과대 구간, 반등 확인 전 관망"

    return plan
