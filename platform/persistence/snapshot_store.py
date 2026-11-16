"""storage.snapshot_store — Snapshot JSON persistence layer.

Handles atomic save/load of RecommendationSnapshot to/from JSON files.
Extracted from the old screener facade into the platform persistence layer.
"""

from __future__ import annotations

import copy
import math
from pathlib import Path
from typing import Any

from common.json_store_utils import load_json_dict, save_json_dict
from shared.analysis.chart_factors import SCORE_MODEL_VERSION

from shared.models import (
    RecommendationRowData,
    RecommendationSnapshot,
    TradePlan,
    RecommendationWeights,
)

DEFAULT_SNAPSHOT_PATH = Path("cache/latest_scan.json")
_SCHEMA_VERSION = 4
SCORING_VERSION = SCORE_MODEL_VERSION


def _normalize_snapshot_code(value: Any) -> str:
    text = str(value or "").strip().upper()
    if text.startswith("A") and len(text) >= 7:
        text = text[1:]
    return text[-6:] if len(text) >= 6 else text


def _safe_float_json(v: Any) -> float | None:
    if v is None:
        return None
    try:
        f = float(v)
        if math.isnan(f) or math.isinf(f):
            return None
        return round(f, 4)
    except (TypeError, ValueError):
        return None


def _row_to_dict(row: RecommendationRowData, scanned_at: str) -> dict[str, Any]:
    plan = getattr(row, "trade_plan", None)
    plan_dict = None
    if plan is not None:
        plan_dict = {
            "trade_side": plan.trade_side,
            "trade_setup": plan.trade_setup,
            "entry_min": _safe_float_json(plan.entry_min),
            "entry_max": _safe_float_json(plan.entry_max),
            "stop_loss": _safe_float_json(plan.stop_loss),
            "target_1": _safe_float_json(plan.target_1),
            "target_2": _safe_float_json(plan.target_2),
            "risk_reward_1": _safe_float_json(plan.risk_reward_1),
            "risk_reward_2": _safe_float_json(plan.risk_reward_2),
            "suggested_position_pct": _safe_float_json(plan.suggested_position_pct),
            "execution_status": plan.execution_status,
            "execution_reason": plan.execution_reason,
            "warning_text": plan.warning_text,
        }
    return {
        "code": row.code,
        "name": row.name,
        "group": row.group_key,
        "rs_group_key": getattr(row, "rs_group_key", None),
        "pattern": row.pattern_name,
        "pattern_name": row.pattern_name,
        "primary_chart_state": getattr(row, "primary_chart_state", None) or row.pattern_name,
        "chart_conditions": list(getattr(row, "chart_conditions", []) or []),
        "pattern_score": _safe_float_json(row.pattern_score),
        "rs_score": _safe_float_json(row.rs_score),
        "score_model_version": getattr(row, "score_model_version", None),
        "chart_factor_evidence": getattr(row, "chart_factor_evidence", {}),
        "lead_lag_score": _safe_float_json(getattr(row, "lead_lag_score", row.rs_score)),
        "chart_type_score": _safe_float_json(getattr(row, "chart_type_score", None)),
        "trend_structure_score": _safe_float_json(getattr(row, "trend_structure_score", None)),
        "rs_scoring_version": getattr(row, "rs_scoring_version", None),
        "lead_lag_status": getattr(row, "lead_lag_status", None),
        "lead_lag_days": getattr(row, "lead_lag_days", None),
        "lead_lag_correlation": _safe_float_json(getattr(row, "lead_lag_correlation", None)),
        "quality_score": _safe_float_json(row.quality_score),
        "total_score": _safe_float_json(row.total_score),
        "similarity": _safe_float_json(row.similarity),
        "rs_gap": _safe_float_json(getattr(row, "rs_gap", None)),
        "rs_value": _safe_float_json(getattr(row, "rs_value", None)),
        "leader_code": getattr(row, "leader_code", None),
        "leader_name": getattr(row, "leader_name", None),
        "leader_rs_value": _safe_float_json(getattr(row, "leader_rs_value", None)),
        "is_laggard_candidate": bool(getattr(row, "is_laggard_candidate", False)),
        "current_price": _safe_float_json(getattr(row, "current_price", None)),
        "ma5": _safe_float_json(getattr(row, "ma5", None)),
        "ma20": _safe_float_json(getattr(row, "ma20", None)),
        "ma60": _safe_float_json(getattr(row, "ma60", None)),
        "gap5": _safe_float_json(getattr(row, "gap5", None)),
        "gap20": _safe_float_json(row.gap20),
        "gap60": _safe_float_json(row.gap60),
        "slope5": _safe_float_json(getattr(row, "slope5", None)),
        "slope20": _safe_float_json(row.slope20),
        "slope60": _safe_float_json(row.slope60),
        "ma20_slope": _safe_float_json(row.ma20_slope),
        "ma60_slope": _safe_float_json(row.ma60_slope),
        "ma120": _safe_float_json(getattr(row, "ma120", None)),
        "pullback20": _safe_float_json(row.pullback20),
        "rebound20": _safe_float_json(row.rebound20),
        "vol_ratio": _safe_float_json(row.vol_ratio),
        "box_upper": _safe_float_json(getattr(row, "box_upper", None)),
        "box_lower": _safe_float_json(getattr(row, "box_lower", None)),
        "box_status": getattr(row, "box_status", None),
        "box_width_pct": _safe_float_json(getattr(row, "box_width_pct", None)),
        "breakout_proximity_pct": _safe_float_json(getattr(row, "breakout_proximity_pct", None)),
        "days_since_bullish_alignment": getattr(row, "days_since_bullish_alignment", None),
        "days_since_ma5_cross_ma20": getattr(row, "days_since_ma5_cross_ma20", None),
        "days_since_ma20_cross_ma60": getattr(row, "days_since_ma20_cross_ma60", None),
        "days_since_ma5_cross_down_ma20": getattr(row, "days_since_ma5_cross_down_ma20", None),
        "days_since_ma20_cross_down_ma60": getattr(row, "days_since_ma20_cross_down_ma60", None),
        "days_since_price_cross_above_ma5": getattr(row, "days_since_price_cross_above_ma5", None),
        "days_since_price_cross_above_ma20": getattr(row, "days_since_price_cross_above_ma20", None),
        "days_since_price_cross_below_ma5": getattr(row, "days_since_price_cross_below_ma5", None),
        "days_since_price_cross_below_ma20": getattr(row, "days_since_price_cross_below_ma20", None),
        "recent_large_drop_pct_20d": _safe_float_json(getattr(row, "recent_large_drop_pct_20d", None)),
        "recent_large_drop_pct_60d": _safe_float_json(getattr(row, "recent_large_drop_pct_60d", None)),
        "atr": _safe_float_json(row.atr),
        "atr_definition": getattr(row, "atr_definition", None),
        "foreign_avg_5": _safe_float_json(getattr(row, "foreign_avg_5", None)),
        "foreign_avg_20": _safe_float_json(getattr(row, "foreign_avg_20", None)),
        "foreign_avg_40": _safe_float_json(getattr(row, "foreign_avg_40", None)),
        "foreign_avg_method": getattr(row, "foreign_avg_method", None),
        "signal_state": row.signal_state,
        "bullish_score": _safe_float_json(row.bullish_score),
        "bearish_score": _safe_float_json(row.bearish_score),
        "breakdown_score": _safe_float_json(row.breakdown_score),
        "group_leader_weakness_score": _safe_float_json(getattr(row, "group_leader_weakness_score", 0.0)),
        "group_breadth_weakness_score": _safe_float_json(getattr(row, "group_breadth_weakness_score", 0.0)),
        "market_risk_off_score": _safe_float_json(getattr(row, "market_risk_off_score", 0.0)),
        "context_weakening_score": _safe_float_json(getattr(row, "context_weakening_score", 0.0)),
        "short_sale_risk_score": _safe_float_json(getattr(row, "short_sale_risk_score", 0.0)),
        "loan_risk_score": _safe_float_json(getattr(row, "loan_risk_score", 0.0)),
        "anomaly_risk_score": _safe_float_json(getattr(row, "anomaly_risk_score", None)),
        "anomaly_risk_coverage_ratio": _safe_float_json(getattr(row, "anomaly_risk_coverage_ratio", None)),
        "anomaly_risk_confidence": getattr(row, "anomaly_risk_confidence", None),
        "anomaly_risk_penalty": _safe_float_json(getattr(row, "anomaly_risk_penalty", 0.0)),
        "anomaly_risk_flags": list(getattr(row, "anomaly_risk_flags", []) or []),
        "short_trade_ratio": _safe_float_json(getattr(row, "short_trade_ratio", None)),
        "short_trade_ratio_5d": _safe_float_json(getattr(row, "short_trade_ratio_5d", None)),
        "short_trade_ratio_20d": _safe_float_json(getattr(row, "short_trade_ratio_20d", None)),
        "short_trade_qty": getattr(row, "short_trade_qty", None),
        "short_trade_qty_5d": getattr(row, "short_trade_qty_5d", None),
        "short_trade_qty_20d": getattr(row, "short_trade_qty_20d", None),
        "short_trade_value_krw": _safe_float_json(getattr(row, "short_trade_value_krw", None)),
        "short_trade_value_ratio": _safe_float_json(getattr(row, "short_trade_value_ratio", None)),
        "short_trade_value_40d_avg_krw": _safe_float_json(getattr(row, "short_trade_value_40d_avg_krw", None)),
        "short_trade_value_40d_multiple": _safe_float_json(getattr(row, "short_trade_value_40d_multiple", None)),
        "short_avg_price_krw": _safe_float_json(getattr(row, "short_avg_price_krw", None)),
        "net_short_balance_ratio": _safe_float_json(getattr(row, "net_short_balance_ratio", None)),
        "net_short_balance_change_5d_pct": _safe_float_json(getattr(row, "net_short_balance_change_5d_pct", None)),
        "net_short_as_of_date": getattr(row, "net_short_as_of_date", None),
        "loan_balance": getattr(row, "loan_balance", None),
        "loan_change_5d_pct": _safe_float_json(getattr(row, "loan_change_5d_pct", None)),
        "short_component_status": getattr(row, "short_component_status", None),
        "net_short_component_status": getattr(row, "net_short_component_status", None),
        "loan_component_status": getattr(row, "loan_component_status", None),
        "anomaly_as_of_date": getattr(row, "anomaly_as_of_date", None),
        "anomaly_risk_scoring_version": getattr(row, "anomaly_risk_scoring_version", None),
        "preclose_entry_score": _safe_float_json(getattr(row, "preclose_entry_score", 0.0)),
        "preclose_rank": getattr(row, "preclose_rank", None),
        "preclose_price": _safe_float_json(getattr(row, "preclose_price", None)),
        "preclose_price_at": getattr(row, "preclose_price_at", None),
        "preclose_price_source": getattr(row, "preclose_price_source", None),
        "trade_plan": plan_dict,
        "reason": row.reason,
        "scanned_at": row.scanned_at or scanned_at,
    }


def _dict_to_row(d: dict[str, Any]) -> RecommendationRowData:
    trade_plan_raw = d.get("trade_plan")
    trade_plan = None
    if isinstance(trade_plan_raw, dict):
        trade_plan = TradePlan(
            trade_side=str(trade_plan_raw.get("trade_side") or "avoid"),
            trade_setup=str(trade_plan_raw.get("trade_setup") or "none"),
            entry_min=_safe_float_json(trade_plan_raw.get("entry_min")),
            entry_max=_safe_float_json(trade_plan_raw.get("entry_max")),
            stop_loss=_safe_float_json(trade_plan_raw.get("stop_loss")),
            target_1=_safe_float_json(trade_plan_raw.get("target_1")),
            target_2=_safe_float_json(trade_plan_raw.get("target_2")),
            risk_reward_1=_safe_float_json(trade_plan_raw.get("risk_reward_1")),
            risk_reward_2=_safe_float_json(trade_plan_raw.get("risk_reward_2")),
            suggested_position_pct=float(_safe_float_json(trade_plan_raw.get("suggested_position_pct")) or 5.0),
            execution_status=str(trade_plan_raw.get("execution_status") or "wait"),
            execution_reason=str(trade_plan_raw.get("execution_reason") or "조건 확인 후 대기"),
            warning_text=str(trade_plan_raw.get("warning_text") or "관망"),
        )
    return RecommendationRowData(
        rank=0,
        total_score=_safe_float_json(d.get("total_score")),
        signal_state=d.get("signal_state", d.get("grade", "NEUTRAL")),
        code=d.get("code", ""),
        name=d.get("name", ""),
        group_key=d.get("group", ""),
        pattern_name=d.get("pattern_name") or d.get("pattern", "NONE"),
        pattern_score=d.get("pattern_score") or 0.0,
        primary_chart_state=d.get("primary_chart_state") or d.get("pattern_name") or d.get("pattern", "NONE"),
        chart_conditions=list(d.get("chart_conditions") or []),
        rs_score=d.get("rs_score") or 0.0,
        quality_score=d.get("quality_score") or 0.0,
        reason=d.get("reason", ""),
        lead_lag_score=d.get("lead_lag_score", d.get("rs_score")) or 0.0,
        chart_type_score=_safe_float_json(d.get("chart_type_score")),
        trend_structure_score=_safe_float_json(d.get("trend_structure_score")),
        score_model_version=d.get("score_model_version"),
        chart_factor_evidence=dict(d.get("chart_factor_evidence") or {}),
        slope20=_safe_float_json(d.get("slope20")),
        slope60=_safe_float_json(d.get("slope60")),
        ma20_slope=_safe_float_json(d.get("ma20_slope")),
        ma60_slope=_safe_float_json(d.get("ma60_slope")),
        rs_group_key=d.get("rs_group_key"),
        bullish_score=d.get("bullish_score") or 0.0,
        bearish_score=d.get("bearish_score") or 0.0,
        breakdown_score=d.get("breakdown_score") or 0.0,
        group_leader_weakness_score=d.get("group_leader_weakness_score") or 0.0,
        group_breadth_weakness_score=d.get("group_breadth_weakness_score") or 0.0,
        market_risk_off_score=d.get("market_risk_off_score") or 0.0,
        context_weakening_score=d.get("context_weakening_score") or 0.0,
        short_sale_risk_score=d.get("short_sale_risk_score") or 0.0,
        loan_risk_score=d.get("loan_risk_score") or 0.0,
        anomaly_risk_score=d.get("anomaly_risk_score"),
        anomaly_risk_coverage_ratio=d.get("anomaly_risk_coverage_ratio"),
        anomaly_risk_confidence=d.get("anomaly_risk_confidence"),
        anomaly_risk_penalty=d.get("anomaly_risk_penalty") or 0.0,
        anomaly_risk_flags=list(d.get("anomaly_risk_flags") or []),
        short_trade_ratio=d.get("short_trade_ratio"),
        short_trade_ratio_5d=d.get("short_trade_ratio_5d"),
        short_trade_ratio_20d=d.get("short_trade_ratio_20d"),
        short_trade_qty=d.get("short_trade_qty"),
        short_trade_qty_5d=d.get("short_trade_qty_5d"),
        short_trade_qty_20d=d.get("short_trade_qty_20d"),
        short_trade_value_krw=d.get("short_trade_value_krw"),
        short_trade_value_ratio=d.get("short_trade_value_ratio"),
        short_trade_value_40d_avg_krw=d.get("short_trade_value_40d_avg_krw"),
        short_trade_value_40d_multiple=d.get("short_trade_value_40d_multiple"),
        short_avg_price_krw=d.get("short_avg_price_krw"),
        net_short_balance_ratio=d.get("net_short_balance_ratio"),
        net_short_balance_change_5d_pct=d.get("net_short_balance_change_5d_pct"),
        net_short_as_of_date=d.get("net_short_as_of_date"),
        loan_balance=d.get("loan_balance"),
        loan_change_5d_pct=d.get("loan_change_5d_pct"),
        short_component_status=d.get("short_component_status"),
        net_short_component_status=d.get("net_short_component_status"),
        loan_component_status=d.get("loan_component_status"),
        anomaly_as_of_date=d.get("anomaly_as_of_date"),
        anomaly_risk_scoring_version=d.get("anomaly_risk_scoring_version"),
        preclose_entry_score=d.get("preclose_entry_score") or 0.0,
        preclose_rank=d.get("preclose_rank"),
        preclose_price=d.get("preclose_price"),
        preclose_price_at=d.get("preclose_price_at"),
        preclose_price_source=d.get("preclose_price_source"),
        trade_plan=trade_plan,
        similarity=d.get("similarity"),
        rs_scoring_version=d.get("rs_scoring_version"),
        lead_lag_status=d.get("lead_lag_status"),
        lead_lag_days=d.get("lead_lag_days"),
        lead_lag_correlation=_safe_float_json(d.get("lead_lag_correlation")),
        rs_gap=d.get("rs_gap"),
        rs_value=d.get("rs_value"),
        leader_code=d.get("leader_code"),
        leader_name=d.get("leader_name"),
        leader_rs_value=d.get("leader_rs_value"),
        is_laggard_candidate=bool(d.get("is_laggard_candidate", False)),
        current_price=_safe_float_json(d.get("current_price")),
        ma5=_safe_float_json(d.get("ma5")),
        ma20=_safe_float_json(d.get("ma20")),
        ma60=_safe_float_json(d.get("ma60")),
        gap5=_safe_float_json(d.get("gap5")),
        gap20=d.get("gap20"),
        gap60=d.get("gap60"),
        slope5=_safe_float_json(d.get("slope5")),
        ma120=d.get("ma120"),
        atr=d.get("atr"),
        atr_definition=d.get("atr_definition"),
        pullback20=d.get("pullback20"),
        rebound20=d.get("rebound20"),
        vol_ratio=d.get("vol_ratio"),
        box_upper=_safe_float_json(d.get("box_upper")),
        box_lower=_safe_float_json(d.get("box_lower")),
        box_status=d.get("box_status"),
        box_width_pct=_safe_float_json(d.get("box_width_pct")),
        breakout_proximity_pct=_safe_float_json(d.get("breakout_proximity_pct")),
        days_since_bullish_alignment=d.get("days_since_bullish_alignment"),
        days_since_ma5_cross_ma20=d.get("days_since_ma5_cross_ma20"),
        days_since_ma20_cross_ma60=d.get("days_since_ma20_cross_ma60"),
        days_since_ma5_cross_down_ma20=d.get("days_since_ma5_cross_down_ma20"),
        days_since_ma20_cross_down_ma60=d.get("days_since_ma20_cross_down_ma60"),
        days_since_price_cross_above_ma5=d.get("days_since_price_cross_above_ma5"),
        days_since_price_cross_above_ma20=d.get("days_since_price_cross_above_ma20"),
        days_since_price_cross_below_ma5=d.get("days_since_price_cross_below_ma5"),
        days_since_price_cross_below_ma20=d.get("days_since_price_cross_below_ma20"),
        recent_large_drop_pct_20d=_safe_float_json(d.get("recent_large_drop_pct_20d")),
        recent_large_drop_pct_60d=_safe_float_json(d.get("recent_large_drop_pct_60d")),
        foreign_avg_5=d.get("foreign_avg_5"),
        foreign_avg_20=d.get("foreign_avg_20"),
        foreign_avg_40=d.get("foreign_avg_40"),
        foreign_avg_method=d.get("foreign_avg_method"),
        scanned_at=d.get("scanned_at"),
    )


def snapshot_to_dict(snap: RecommendationSnapshot) -> dict[str, Any]:
    return {
        "schema_version": snap.schema_version,
        "scoring_version": SCORING_VERSION,
        "scanned_at": snap.scanned_at,
        "weights": {
            "lead_lag": snap.weights.lead_lag,
            "chart_type": snap.weights.chart_type,
            "trend_structure": snap.weights.trend_structure,
            "quality": snap.weights.quality,
        },
        "items": [_row_to_dict(r, snap.scanned_at) for r in snap.items],
    }


def dict_to_snapshot(data: dict[str, Any]) -> RecommendationSnapshot:
    w = data.get("weights", {})
    if all(key in w for key in ("lead_lag", "chart_type", "trend_structure", "quality")):
        weights = RecommendationWeights(
            lead_lag=w["lead_lag"],
            chart_type=w["chart_type"],
            trend_structure=w["trend_structure"],
            quality=w["quality"],
        )
    else:
        weights = RecommendationWeights(
            rs=w.get("rs", 50.0),
            pattern=w.get("pattern", 35.0),
            quality=w.get("quality", 15.0),
        )
    items = [_dict_to_row(d) for d in data.get("items", [])]
    items.sort(key=lambda r: r.total_score if r.total_score is not None else -1.0, reverse=True)
    for i, r in enumerate(items, 1):
        r.rank = i
    return RecommendationSnapshot(
        scanned_at=data.get("scanned_at", ""),
        weights=weights,
        items=items,
        schema_version=data.get("schema_version", _SCHEMA_VERSION),
    )


def save_snapshot_json(
    snapshot: RecommendationSnapshot,
    path: str | Path = DEFAULT_SNAPSHOT_PATH,
) -> Path:
    path = Path(path)
    save_json_dict(path, snapshot_to_dict(snapshot), module_name="snapshot_store")
    return path


def load_snapshot_json(
    path: str | Path = DEFAULT_SNAPSHOT_PATH,
) -> RecommendationSnapshot | None:
    path = Path(path)
    if not path.is_file():
        return None
    data = load_json_dict(path, default={}, module_name="snapshot_store")
    if not data:
        return None
    try:
        return dict_to_snapshot(data)
    except (KeyError, TypeError, ValueError):
        return None


def merge_snapshot_rows(
    base_rows: list[RecommendationRowData] | None,
    incoming_rows: list[RecommendationRowData] | None,
) -> list[RecommendationRowData]:
    merged_by_code: dict[str, RecommendationRowData] = {}
    for row in list(base_rows or []):
        normalized = _normalize_snapshot_code(getattr(row, "code", ""))
        if not normalized:
            continue
        merged_by_code[normalized] = copy.deepcopy(row)
    for row in list(incoming_rows or []):
        normalized = _normalize_snapshot_code(getattr(row, "code", ""))
        if not normalized:
            continue
        merged_by_code[normalized] = copy.deepcopy(row)
    merged = list(merged_by_code.values())
    merged.sort(key=lambda row: float(getattr(row, "total_score", 0.0) or 0.0), reverse=True)
    for index, row in enumerate(merged, start=1):
        row.rank = index
    return merged


def merge_snapshots(
    base_snapshot: RecommendationSnapshot | None,
    incoming_snapshot: RecommendationSnapshot,
) -> RecommendationSnapshot:
    weights = incoming_snapshot.weights if incoming_snapshot is not None else (
        base_snapshot.weights if base_snapshot is not None else RecommendationWeights()
    )
    schema_version = max(
        int(getattr(base_snapshot, "schema_version", _SCHEMA_VERSION) or _SCHEMA_VERSION),
        int(getattr(incoming_snapshot, "schema_version", _SCHEMA_VERSION) or _SCHEMA_VERSION),
    )
    scanned_at = str(getattr(incoming_snapshot, "scanned_at", "") or getattr(base_snapshot, "scanned_at", "") or "")
    merged_rows = merge_snapshot_rows(
        list(getattr(base_snapshot, "items", []) or []),
        list(getattr(incoming_snapshot, "items", []) or []),
    )
    return RecommendationSnapshot(
        scanned_at=scanned_at,
        weights=weights,
        items=merged_rows,
        schema_version=schema_version,
    )
