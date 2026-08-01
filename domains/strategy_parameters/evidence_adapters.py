from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any


DEFAULT_MAXIMUM_HOLDING_SESSIONS = 1


def _number(value: Any) -> float | None:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def _session(value: Any) -> str:
    text = str(value or "").strip()
    if len(text) == 8 and text.isdigit():
        return f"{text[:4]}-{text[4:6]}-{text[6:8]}"
    return text[:10]


def _slope_pct(values: list[float], window: int) -> float | None:
    if len(values) < window:
        return None
    sample = values[-window:]
    average_x = (window - 1) / 2.0
    average_y = sum(sample) / window
    denominator = sum((index - average_x) ** 2 for index in range(window))
    if denominator <= 0.0 or abs(average_y) < 1e-9:
        return 0.0
    numerator = sum(
        (index - average_x) * (sample[index] - average_y)
        for index in range(window)
    )
    return round((numerator / denominator) / abs(average_y) * 100.0, 4)


def _derived_pattern_inputs(
    rows: list[dict[str, Any]],
    index: int,
) -> dict[str, Any]:
    current = rows[index]
    closes = [
        value
        for value in (_number(row.get("close")) for row in rows[: index + 1])
        if value is not None and value > 0.0
    ]
    atr = _number(current.get("atr"))
    gap20 = _number(current.get("gap20"))
    gap60 = _number(current.get("gap60"))
    vol_ratio = _number(current.get("vol_ratio"))
    if len(closes) < 120 or any(
        value is None for value in (atr, gap20, gap60, vol_ratio)
    ):
        return {
            "pattern_name": None,
            "ma_status": None,
            "slope20": None,
            "slope60": None,
            "gap_ma20_pct": gap20,
            "gap_ma60_pct": gap60,
            "pullback_from_20d_high_pct": None,
            "rebound_from_20d_low_pct": None,
            "vol_ratio_5_20": vol_ratio,
            "pattern_raw_components_derived": False,
        }

    ma5 = sum(closes[-5:]) / 5.0
    ma20 = sum(closes[-20:]) / 20.0
    ma60 = sum(closes[-60:]) / 60.0
    ma120 = sum(closes[-120:]) / 120.0
    ma_status = (
        "BULLISH"
        if ma5 > ma20 > ma60 > ma120
        else "MIXED"
    )
    slope20 = _slope_pct(closes, 20)
    slope60 = _slope_pct(closes, 60)
    close = closes[-1]
    recent = closes[-20:]
    recent_high = max(recent)
    recent_low = min(recent)
    pullback = (1.0 - close / recent_high) * 100.0
    rebound = (close / recent_low - 1.0) * 100.0

    from domains.scan.analysis_logic_domain import classify_pattern

    pattern_name = classify_pattern(
        ma_status=ma_status,
        cur=close,
        ma5=ma5,
        ma20=ma20,
        ma60=ma60,
        slope20=float(slope20),
        slope60=float(slope60),
        gap_ma20_pct=float(gap20),
        gap_ma60_pct=float(gap60),
        atr=float(atr),
        pullback_from_20d_high_pct=pullback,
        rebound_from_20d_low_pct=rebound,
        vol_ratio_5_20=float(vol_ratio),
    )
    return {
        "pattern_name": pattern_name,
        "ma_status": ma_status,
        "slope20": slope20,
        "slope60": slope60,
        "gap_ma20_pct": gap20,
        "gap_ma60_pct": gap60,
        "pullback_from_20d_high_pct": round(pullback, 4),
        "rebound_from_20d_low_pct": round(rebound, 4),
        "vol_ratio_5_20": vol_ratio,
        "pattern_raw_components_derived": True,
    }


def _bounded_long_outcome(
    *,
    rows: list[dict[str, Any]],
    signal_index: int,
    stop_loss: float | None,
    target_1: float | None,
    maximum_holding_sessions: int,
) -> dict[str, Any]:
    future = rows[
        signal_index + 1 : signal_index + 1 + maximum_holding_sessions
    ]
    if not future:
        return {
            "data_ready": False,
            "entry_price": None,
            "exit_price": None,
            "exit_reason": "future_bar_missing",
            "holding_sessions": 0,
            "future_return_pct": None,
        }
    entry_price = _number(future[0].get("open"))
    if entry_price is None or entry_price <= 0.0:
        return {
            "data_ready": False,
            "entry_price": None,
            "exit_price": None,
            "exit_reason": "next_open_missing",
            "holding_sessions": 0,
            "future_return_pct": None,
        }
    if stop_loss is not None and stop_loss >= entry_price:
        return {
            "data_ready": True,
            "entry_price": entry_price,
            "exit_price": None,
            "exit_reason": "entry_not_above_stop",
            "holding_sessions": 0,
            "future_return_pct": None,
        }
    if target_1 is not None and target_1 <= entry_price:
        return {
            "data_ready": True,
            "entry_price": entry_price,
            "exit_price": None,
            "exit_reason": "entry_not_below_target",
            "holding_sessions": 0,
            "future_return_pct": None,
        }

    exit_price: float | None = None
    exit_reason = "maximum_holding_close"
    holding_sessions = 0
    for offset, bar in enumerate(future, start=1):
        bar_open = _number(bar.get("open"))
        high = _number(bar.get("high"))
        low = _number(bar.get("low"))
        close = _number(bar.get("close"))
        if any(value is None for value in (bar_open, high, low, close)):
            return {
                "data_ready": False,
                "entry_price": entry_price,
                "exit_price": None,
                "exit_reason": "holding_bar_ohlc_missing",
                "holding_sessions": offset - 1,
                "future_return_pct": None,
            }
        holding_sessions = offset
        stop_hit = stop_loss is not None and float(low) <= stop_loss
        target_hit = target_1 is not None and float(high) >= target_1
        if stop_hit:
            exit_price = (
                min(float(bar_open), stop_loss)
                if offset > 1
                else stop_loss
            )
            exit_reason = (
                "same_bar_collision_stop_first"
                if target_hit
                else "stop_loss"
            )
            break
        if target_hit:
            exit_price = target_1
            exit_reason = "target_1"
            break
        exit_price = float(close)
    future_return_pct = (
        round((exit_price / entry_price - 1.0) * 100.0, 6)
        if exit_price is not None
        else None
    )
    return {
        "data_ready": True,
        "entry_price": entry_price,
        "exit_price": exit_price,
        "exit_reason": exit_reason,
        "holding_sessions": holding_sessions,
        "future_return_pct": future_return_pct,
    }


def load_shortterm_public_base_observations(
    path: str | Path,
    *,
    maximum_holding_sessions: int = DEFAULT_MAXIMUM_HOLDING_SESSIONS,
) -> list[dict[str, Any]]:
    source = Path(path)
    try:
        payload = json.loads(source.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(
            f"shortterm simulation base is unreadable: {source}"
        ) from exc
    if not isinstance(payload, dict) or not isinstance(
        payload.get("replays"),
        list,
    ):
        raise ValueError("shortterm simulation base must contain replays.")
    holding_limit = max(1, int(maximum_holding_sessions))
    observations: list[dict[str, Any]] = []
    for replay in payload["replays"]:
        if not isinstance(replay, dict) or not isinstance(
            replay.get("rows"),
            list,
        ):
            continue
        code = str(replay.get("code") or "").strip()
        rows = sorted(
            (
                row
                for row in replay["rows"]
                if isinstance(row, dict)
            ),
            key=lambda row: str(row.get("date") or ""),
        )
        for index, current in enumerate(rows[:-1]):
            close = _number(current.get("close"))
            if not code or close is None or close <= 0.0:
                continue
            stop_loss = _number(current.get("stop_loss"))
            target_1 = _number(current.get("target_1"))
            long_signal = str(
                current.get("trade_side") or ""
            ).strip().lower() == "long"
            outcome = _bounded_long_outcome(
                rows=rows,
                signal_index=index,
                stop_loss=stop_loss,
                target_1=target_1,
                maximum_holding_sessions=holding_limit,
            )
            entry_price = _number(outcome.get("entry_price"))
            risk = (
                entry_price - stop_loss
                if entry_price is not None
                and stop_loss is not None
                and stop_loss < entry_price
                else None
            )
            reward = (
                target_1 - entry_price
                if entry_price is not None
                and target_1 is not None
                and target_1 > entry_price
                else None
            )
            risk_reward = (
                reward / risk
                if risk is not None
                and reward is not None
                and risk > 0.0
                else 0.0
            )
            execution_ready = (
                long_signal
                and outcome["data_ready"] is True
                and outcome["future_return_pct"] is not None
                and risk_reward > 0.0
            )
            pattern_inputs = _derived_pattern_inputs(rows, index)
            quality_ready = all(
                _number(current.get(field)) is not None
                for field in ("atr", "gap20", "gap60", "vol_ratio")
            )
            observations.append(
                {
                    "session": _session(current.get("date")),
                    "code": code,
                    "trade_setup": current.get("trade_setup"),
                    "signal_close": close,
                    "rs_score": _number(current.get("rs_score")) or 0.0,
                    "pattern_score": (
                        _number(current.get("pattern_score")) or 0.0
                    ),
                    "quality_score": (
                        _number(current.get("quality_score")) or 0.0
                    ),
                    "atr": _number(current.get("atr")),
                    "gap20": _number(current.get("gap20")),
                    "gap60": _number(current.get("gap60")),
                    "vol_ratio": _number(current.get("vol_ratio")),
                    **pattern_inputs,
                    "quality_raw_components_available": quality_ready,
                    "rs_gap": None,
                    "similarity": None,
                    "anomaly_risk_score": None,
                    "short_trade_ratio": None,
                    "short_trade_ratio_5d": None,
                    "short_trade_ratio_20d": None,
                    "loan_change_5d_pct": None,
                    "anomaly_raw_components_available": False,
                    "execution_status": (
                        "NOW" if execution_ready else "BLOCKED"
                    ),
                    "risk_reward": round(risk_reward, 6),
                    **outcome,
                    "tradable": True,
                    "evidence_source": str(source),
                    "fill_contract": "next_tradable_open_after_signal",
                    "outcome_contract": "bounded_stop_target_then_close",
                    "same_bar_collision_policy": "stop_first",
                    "maximum_holding_sessions": holding_limit,
                    "trailing_exit_replayed": False,
                    "portfolio_lifecycle_replayed": False,
                    "cash_and_pending_orders_replayed": False,
                    "evidence_limitations": [
                        "rs_raw_components_missing",
                        "point_in_time_anomaly_raw_components_missing",
                        "trailing_exit_state_not_replayed",
                        "portfolio_cash_pending_order_lifecycle_not_replayed",
                    ],
                }
            )
    return observations
