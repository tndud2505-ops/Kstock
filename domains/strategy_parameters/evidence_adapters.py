from __future__ import annotations

import hashlib
import json
import math
import pickle
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Mapping


DEFAULT_MAXIMUM_HOLDING_SESSIONS = 1

LONGTERM_OUTCOME_HORIZONS: dict[str, int] = {
    "1m": 21,
    "3m": 63,
    "6m": 126,
}
LONGTERM_POINT_IN_TIME_PROVENANCE_FIELDS = (
    "point_in_time_membership",
    "point_in_time_features",
    "point_in_time_price",
    "lookahead_free",
)
LONGTERM_RAW_SCORE_FIELDS = (
    "industry_return_3m",
    "industry_return_6m",
    "industry_return_12m",
    "industry_breadth_positive",
    "industry_long_ma_above",
    "industry_rs_score",
    "stock_return_3m",
    "stock_return_6m",
    "stock_return_12m",
    "above_ma120",
    "cycle_phase",
    "stock_rs_score",
    "gap20",
    "gap60",
    "vol_ratio",
    "atr",
    "has_average_trading_value",
)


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


def load_shortterm_public_base_payload(path: str | Path) -> dict[str, Any]:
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
    return payload


def resolve_shortterm_public_base_sessions(
    base_payload: Mapping[str, Any],
    *,
    window_sessions: int,
) -> list[str]:
    required_sessions = max(1, int(window_sessions))
    sessions = {
        _session(row.get("date"))
        for replay in base_payload.get("replays") or []
        if isinstance(replay, Mapping)
        for row in replay.get("rows") or []
        if isinstance(row, Mapping)
        and (_number(row.get("close")) or 0.0) > 0.0
        and _session(row.get("date"))
    }
    return sorted(sessions)[-required_sessions:]


def load_shortterm_public_base_observations(
    path: str | Path,
    *,
    maximum_holding_sessions: int = DEFAULT_MAXIMUM_HOLDING_SESSIONS,
    window_sessions: int | None = None,
    base_payload: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    source = Path(path)
    payload = (
        base_payload
        if base_payload is not None
        else load_shortterm_public_base_payload(source)
    )
    if not isinstance(payload, dict) or not isinstance(
        payload.get("replays"),
        list,
    ):
        raise ValueError("shortterm simulation base must contain replays.")
    base_meta = payload.get("meta") if isinstance(payload.get("meta"), dict) else {}
    if base_meta.get("rs_scoring_version") != "industry-lead-lag-daily-role-max-v1":
        raise ValueError("lead-lag training requires a freshly rebuilt daily-score base")
    anomaly_history_mode = str(
        base_meta.get("anomaly_history_mode") or "unavailable_not_scored"
    ).strip()
    anomaly_by_code_date: dict[str, dict[str, dict[str, Any]]] = {}
    for raw_history in payload.get("anomaly_history") or []:
        if not isinstance(raw_history, dict) or not isinstance(
            raw_history.get("rows"),
            list,
        ):
            continue
        history_code = str(raw_history.get("code") or "").strip()
        if not history_code:
            continue
        by_date: dict[str, dict[str, Any]] = {}
        for raw_observation in raw_history["rows"]:
            if not isinstance(raw_observation, dict):
                continue
            history_session = _session(raw_observation.get("date"))
            if history_session:
                by_date[history_session] = raw_observation
        if by_date:
            anomaly_by_code_date[history_code] = by_date
    holding_limit = max(1, int(maximum_holding_sessions))
    selected_sessions: set[str] | None = None
    if window_sessions is not None:
        selected_sessions = set(
            resolve_shortterm_public_base_sessions(
                payload,
                window_sessions=window_sessions,
            )
        )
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
            session = _session(current.get("date"))
            if (
                selected_sessions is not None
                and session not in selected_sessions
            ):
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
            rs_gap = _number(current.get("rs_gap"))
            similarity = _number(current.get("similarity"))
            anomaly_observation = anomaly_by_code_date.get(code, {}).get(
                session,
                {},
            )
            anomaly_values = {
                field: _number(anomaly_observation.get(field))
                for field in (
                    "short_trade_ratio",
                    "short_trade_ratio_5d",
                    "short_trade_ratio_20d",
                    "short_trade_value_ratio",
                    "short_trade_value_40d_multiple",
                    "loan_change_5d_pct",
                )
            }
            anomaly_core_fields = (
                "short_trade_ratio",
                "short_trade_ratio_5d",
                "short_trade_ratio_20d",
                "loan_change_5d_pct",
            )
            anomaly_complete = all(
                anomaly_values[field] is not None for field in anomaly_core_fields
            )
            anomaly_value_evidence_complete = all(
                anomaly_values[field] is not None
                for field in (
                    "short_trade_value_ratio",
                    "short_trade_value_40d_multiple",
                )
            )
            anomaly_usable = anomaly_values["short_trade_ratio"] is not None
            anomaly_available = anomaly_complete
            anomaly_point_in_time_verified = bool(
                anomaly_complete
                and anomaly_history_mode == "point_in_time_verified_scored"
                and str(
                    anomaly_observation.get("availability_status")
                    or ""
                ).strip().lower()
                in {"observed", "verified", "point_in_time_verified"}
            )
            evidence_limitations = [
                "trailing_exit_state_not_replayed",
                "portfolio_cash_pending_order_lifecycle_not_replayed",
            ]
            if rs_gap is not None or similarity is not None:
                raise ValueError("daily lead-lag base contains legacy RS components")
            if not anomaly_available:
                evidence_limitations.append(
                    "point_in_time_anomaly_raw_components_missing"
                )
            elif not anomaly_point_in_time_verified:
                evidence_limitations.append(
                    "point_in_time_anomaly_provenance_unverified"
                )
            observations.append(
                {
                    "session": session,
                    "code": code,
                    "trade_setup": current.get("trade_setup"),
                    "signal_close": close,
                    "rs_score": _number(current.get("rs_score")) or 0.0,
                    "rs_scoring_version": base_meta["rs_scoring_version"],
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
                    "rs_gap": rs_gap,
                    "similarity": similarity,
                    "rs_raw_components_available": (
                        rs_gap is not None and similarity is not None
                    ),
                    "anomaly_risk_score": None,
                    **anomaly_values,
                    "anomaly_raw_components_available": anomaly_available,
                    "anomaly_raw_components_usable": anomaly_usable,
                    "anomaly_raw_components_complete": anomaly_complete,
                    "anomaly_value_evidence_complete": anomaly_value_evidence_complete,
                    "anomaly_point_in_time_verified": (
                        anomaly_point_in_time_verified
                    ),
                    "anomaly_history_mode": anomaly_history_mode,
                    "anomaly_availability_status": anomaly_observation.get(
                        "availability_status"
                    ),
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
                    "evidence_limitations": evidence_limitations,
                }
            )
    return observations


def _normalized_code(value: Any) -> str:
    code = str(value or "").strip().upper()
    return code.zfill(6) if code.isdigit() and len(code) <= 6 else code


def _sha256_file(path: Path) -> str | None:
    try:
        digest = hashlib.sha256()
        with path.open("rb") as source:
            while chunk := source.read(1024 * 1024):
                digest.update(chunk)
        return digest.hexdigest()
    except OSError:
        return None


def _price_points_from_pickle(path: Path) -> list[tuple[str, float]]:
    try:
        with path.open("rb") as source:
            frame = pickle.load(source)
    except (
        OSError,
        pickle.PickleError,
        EOFError,
        AttributeError,
        ImportError,
        ValueError,
    ):
        return []
    if not hasattr(frame, "columns"):
        return []
    columns = {str(column).strip().lower(): column for column in frame.columns}
    date_column = next(
        (
            columns[name]
            for name in ("date", "일자")
            if name in columns
        ),
        None,
    )
    close_column = next(
        (
            columns[name]
            for name in ("close", "종가", "현재가")
            if name in columns
        ),
        None,
    )
    if date_column is None or close_column is None:
        return []
    try:
        dates = frame[date_column].tolist()
        closes = frame[close_column].tolist()
    except (AttributeError, KeyError, TypeError, ValueError):
        return []
    by_session: dict[str, float] = {}
    for raw_date, raw_close in zip(dates, closes):
        session = _session(raw_date)
        close = _number(raw_close)
        if len(session) != 10 or close is None or close <= 0.0:
            continue
        by_session[session] = abs(float(close))
    return sorted(by_session.items())


def _snapshot_session(review: Mapping[str, Any], candidate: Mapping[str, Any]) -> str:
    explicit = candidate.get("price_as_of_date") or review.get("price_as_of_date")
    if explicit:
        return _session(explicit)
    observed_at = review.get("snapshot_scanned_at")
    if not observed_at:
        return ""
    try:
        parsed = datetime.fromisoformat(str(observed_at).replace("Z", "+00:00"))
    except ValueError:
        return ""
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(timezone(timedelta(hours=9)))
    # A scan timestamp can name that session only after the Korean close. An
    # overnight/weekend timestamp still fails later because an exact price
    # session is required; the adapter never guesses the preceding session.
    if parsed.hour < 15 or (parsed.hour == 15 and parsed.minute < 30):
        return ""
    return parsed.date().isoformat()


def _longterm_raw_inputs(candidate: Mapping[str, Any]) -> dict[str, Any]:
    raw = {
        field: candidate.get(field)
        for field in LONGTERM_RAW_SCORE_FIELDS
    }
    for horizon in ("3m", "6m", "12m"):
        stock_key = f"stock_return_{horizon}"
        stock_return = candidate.get(stock_key)
        if stock_return is None:
            stock_return = candidate.get(f"return_{horizon}_pct")
        raw[stock_key] = stock_return
        industry_key = f"industry_return_{horizon}"
        if raw.get(industry_key) is None:
            excess = candidate.get(f"industry_excess_return_{horizon}_pct")
            stock_value = _number(stock_return)
            excess_value = _number(excess)
            if stock_value is not None and excess_value is not None:
                raw[industry_key] = round(stock_value - excess_value, 6)
    if raw.get("has_average_trading_value") is None:
        average_trading_value = _number(candidate.get("avg_trading_value_20"))
        if average_trading_value is not None:
            raw["has_average_trading_value"] = average_trading_value > 0.0
    return raw


def _invalid_longterm_raw_fields(raw: Mapping[str, Any]) -> list[str]:
    boolean_fields = {"above_ma120", "has_average_trading_value"}
    invalid: list[str] = []
    for field in LONGTERM_RAW_SCORE_FIELDS:
        value = raw.get(field)
        if field in boolean_fields:
            valid = isinstance(value, bool)
        elif field == "cycle_phase":
            valid = bool(str(value or "").strip())
        else:
            valid = _number(value) is not None
        if not valid:
            invalid.append(field)
    return invalid


def build_longterm_point_in_time_evidence(
    review_log_path: str | Path,
    *,
    daily_cache_dir: str | Path,
    horizon_sessions: Mapping[str, int] | None = None,
) -> dict[str, Any]:
    """Build fully matured long-term optimizer observations.

    This adapter deliberately accepts only evidence captured before outcomes:
    exact point-in-time membership/features/price provenance, the exact signal
    close preserved in the review, and later closes from the local daily cache.
    It does not reconstruct old rankings from today's universe or taxonomy.
    """

    source = Path(review_log_path)
    cache_root = Path(daily_cache_dir)
    horizons = {
        str(label): max(1, int(sessions))
        for label, sessions in (
            horizon_sessions or LONGTERM_OUTCOME_HORIZONS
        ).items()
    }
    blocker_counts: Counter[str] = Counter()
    try:
        payload = json.loads(source.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        payload = {}
        blocker_counts["longterm_review_log_unreadable"] += 1
    reviews = payload.get("reviews") if isinstance(payload, dict) else None
    if not isinstance(reviews, list):
        reviews = []
        if not blocker_counts:
            blocker_counts["longterm_review_log_schema_invalid"] += 1
    if not reviews:
        blocker_counts["longterm_review_log_empty"] += 1

    price_cache: dict[str, list[tuple[str, float]]] = {}

    def points(code: str) -> list[tuple[str, float]]:
        normalized = _normalized_code(code)
        if normalized not in price_cache:
            price_cache[normalized] = _price_points_from_pickle(
                cache_root / f"{normalized}.pkl"
            )
        return price_cache[normalized]

    observations: list[dict[str, Any]] = []
    partial_horizon_counts: Counter[str] = Counter()
    seen: set[tuple[str, str]] = set()
    reviewed_candidate_count = 0
    provenance_ready_review_count = 0
    for review in reviews:
        if not isinstance(review, dict):
            blocker_counts["review_entry_not_object"] += 1
            continue
        provenance = {
            **(
                payload.get("provenance")
                if isinstance(payload.get("provenance"), dict)
                else {}
            ),
            **(
                review.get("provenance")
                if isinstance(review.get("provenance"), dict)
                else {}
            ),
        }
        missing_provenance = [
            field
            for field in LONGTERM_POINT_IN_TIME_PROVENANCE_FIELDS
            if provenance.get(field) is not True
        ]
        if missing_provenance:
            for field in missing_provenance:
                blocker_counts[f"provenance_not_confirmed:{field}"] += 1
            continue
        provenance_ready_review_count += 1
        candidates = review.get("candidates")
        if not isinstance(candidates, list):
            blocker_counts["review_candidates_missing"] += 1
            continue
        outcome_policy = (
            review.get("outcome_policy")
            if isinstance(review.get("outcome_policy"), dict)
            else {}
        )
        default_benchmark = _normalized_code(
            outcome_policy.get("benchmark_code")
        )
        for candidate in candidates:
            if not isinstance(candidate, dict):
                blocker_counts["candidate_not_object"] += 1
                continue
            reviewed_candidate_count += 1
            if (
                candidate.get("score_input_ready") is False
                or candidate.get("data_ready") is False
                or candidate.get("score_blocked") is True
                or candidate.get("rank_eligible") is False
            ):
                blocker_counts["candidate_not_score_input_ready"] += 1
                continue
            code = _normalized_code(candidate.get("code"))
            session = _snapshot_session(review, candidate)
            if not code:
                blocker_counts["candidate_code_missing"] += 1
                continue
            if not session:
                blocker_counts["point_in_time_price_session_missing"] += 1
                continue
            key = (session, code)
            if key in seen:
                blocker_counts["duplicate_session_code"] += 1
                continue
            raw_inputs = _longterm_raw_inputs(candidate)
            missing_raw = _invalid_longterm_raw_fields(raw_inputs)
            if missing_raw:
                for field in missing_raw:
                    blocker_counts[f"raw_score_field_missing:{field}"] += 1
                continue
            if candidate.get("position_engine_context_ready") is not True:
                blocker_counts[
                    "position_engine_context_not_confirmed"
                ] += 1
                continue
            invalid_context_fields: list[str] = []
            for field in (
                "held",
                "price_exit_confirmed",
                "price_trim_confirmed",
                "rebalance_due",
            ):
                if not isinstance(candidate.get(field), bool):
                    invalid_context_fields.append(field)
            holding_sessions_value = _number(
                candidate.get("holding_sessions")
            )
            if (
                holding_sessions_value is None
                or holding_sessions_value < 0
                or not float(holding_sessions_value).is_integer()
            ):
                invalid_context_fields.append("holding_sessions")
            sessions_since_rebalance_value = _number(
                candidate.get("sessions_since_rebalance")
            )
            if (
                sessions_since_rebalance_value is None
                or sessions_since_rebalance_value < 0
                or not float(sessions_since_rebalance_value).is_integer()
            ):
                invalid_context_fields.append(
                    "sessions_since_rebalance"
                )
            if invalid_context_fields:
                for field in invalid_context_fields:
                    blocker_counts[
                        f"position_engine_context_field_missing_or_invalid:{field}"
                    ] += 1
                continue
            base_close = _number(candidate.get("base_close"))
            if base_close is None or base_close <= 0.0:
                blocker_counts["point_in_time_base_close_missing"] += 1
                continue
            candidate_points = points(code)
            if not candidate_points:
                blocker_counts["candidate_daily_cache_missing_or_unreadable"] += 1
                continue
            sessions = [item[0] for item in candidate_points]
            try:
                base_index = sessions.index(session)
            except ValueError:
                blocker_counts["signal_session_not_in_candidate_cache"] += 1
                continue
            cached_base_close = candidate_points[base_index][1]
            if not math.isclose(
                cached_base_close,
                base_close,
                rel_tol=1e-6,
                abs_tol=1e-6,
            ):
                blocker_counts["point_in_time_base_close_mismatch"] += 1
                continue
            benchmark_code = _normalized_code(
                candidate.get("benchmark_code") or default_benchmark
            )
            if not benchmark_code:
                blocker_counts["benchmark_code_missing"] += 1
                continue
            benchmark_points = points(benchmark_code)
            benchmark_by_session = dict(benchmark_points)
            benchmark_base = benchmark_by_session.get(session)
            if benchmark_base is None:
                blocker_counts["benchmark_signal_price_missing"] += 1
                continue
            benchmark_sessions = [item[0] for item in benchmark_points]
            benchmark_base_index = benchmark_sessions.index(session)
            candidate_by_session = dict(candidate_points)

            outcome_values: dict[str, float] = {}
            complete = True
            for label, holding_sessions in horizons.items():
                target_index = benchmark_base_index + holding_sessions
                if target_index >= len(benchmark_points):
                    blocker_counts[
                        f"future_horizon_unavailable_or_not_mature:{label}"
                    ] += 1
                    complete = False
                    continue
                target_session, benchmark_target = benchmark_points[target_index]
                target_close = candidate_by_session.get(target_session)
                if target_close is None:
                    blocker_counts[f"candidate_horizon_price_missing:{label}"] += 1
                    complete = False
                    continue
                outcome_values[f"future_return_{label}_pct"] = round(
                    (target_close / base_close - 1.0) * 100.0,
                    6,
                )
                outcome_values[f"benchmark_return_{label}_pct"] = round(
                    (benchmark_target / benchmark_base - 1.0) * 100.0,
                    6,
                )
                partial_horizon_counts[label] += 1
            if not complete:
                continue
            seen.add(key)
            observations.append(
                {
                    "session": session,
                    "code": code,
                    "sector": candidate.get("sector")
                    or candidate.get("industry")
                    or candidate.get("group_key")
                    or "UNKNOWN",
                    **raw_inputs,
                    **outcome_values,
                    "anomaly_risk_penalty": _number(
                        candidate.get("anomaly_risk_penalty")
                    )
                    or 0.0,
                    "held": candidate["held"],
                    "holding_sessions": int(holding_sessions_value),
                    **{field: candidate.get(field) for field in (
                        "trade_decision", "base_close", "price_as_of_date", "feature_as_of_date",
                        "return_5d_pct", "return_1m_pct", "return_3m_pct",
                    )},
                    "price_exit_confirmed": candidate[
                        "price_exit_confirmed"
                    ],
                    "price_trim_confirmed": candidate[
                        "price_trim_confirmed"
                    ],
                    "rebalance_due": candidate["rebalance_due"],
                    "sessions_since_rebalance": int(
                        sessions_since_rebalance_value
                    ),
                    "score_input_ready": True,
                    "data_ready": True,
                    "benchmark_code": benchmark_code,
                    "evidence_source": str(source),
                    "evidence_source_sha256": _sha256_file(source),
                    "fill_contract": "point_in_time_snapshot_close",
                    "outcome_contract": "exact_future_trading_session_close",
                    "point_in_time_membership": True,
                    "point_in_time_features": True,
                    "point_in_time_price": True,
                    "lookahead_free": True,
                }
            )

    status = "ready" if observations else "needs_evidence"
    if reviewed_candidate_count and not observations:
        blocker_counts["longterm_no_complete_1m_3m_6m_observations"] += 1
    return {
        "schema_version": 1,
        "status": status,
        "source": str(source),
        "source_sha256": _sha256_file(source),
        "daily_cache_dir": str(cache_root),
        "source_review_count": len(reviews),
        "provenance_ready_review_count": provenance_ready_review_count,
        "reviewed_candidate_count": reviewed_candidate_count,
        "observation_count": len(observations),
        "partial_horizon_counts": {
            label: int(partial_horizon_counts.get(label, 0))
            for label in horizons
        },
        "horizon_sessions": horizons,
        "blockers": [
            {"code": code, "count": count}
            for code, count in sorted(blocker_counts.items())
        ],
        "observations": observations,
        "contract": {
            "signal_price": "exact preserved snapshot close",
            "outcome_price": "close on exact +21/+63/+126 benchmark market session",
            "benchmark": "explicit snapshot benchmark on identical sessions",
            "membership_and_features": "captured before outcomes",
            "missing_data_policy": "exclude; never zero-fill or infer prior membership",
        },
    }


def load_longterm_point_in_time_observations(
    review_log_path: str | Path,
    *,
    daily_cache_dir: str | Path,
    horizon_sessions: Mapping[str, int] | None = None,
) -> list[dict[str, Any]]:
    return build_longterm_point_in_time_evidence(
        review_log_path,
        daily_cache_dir=daily_cache_dir,
        horizon_sessions=horizon_sessions,
    )["observations"]
