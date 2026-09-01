from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Mapping

from domains.recommendation.scoring_logic_domain import (
    QualityScoringParameters,
    build_reason,
    compute_quality_score,
    compute_total_score,
)
from domains.recommendation.trade_plan_logic_domain import build_trade_plan
from shared.config.presets import WEIGHT_PRESETS
from shared.models import MainRowData, RecommendationRowData, RecommendationSnapshot, RecommendationWeights, TradePlan
from domains.watchlist.watchlist_store_infra import WatchlistStore
from domains.rs.rs_logic_domain import INDUSTRY_MOMENTUM_MODEL_VERSION
from storage.snapshot_store import DEFAULT_SNAPSHOT_PATH, load_snapshot_json, save_snapshot_json

_KST = timezone(timedelta(hours=9))
_SCHEMA_VERSION = 4


def _now_iso() -> str:
    return datetime.now(_KST).isoformat(timespec="seconds")


def _compute_preclose_entry_score(
    *,
    total_score: float,
    context_weakening_score: float | None,
    market_risk_off_score: float | None,
    trade_setup: str,
) -> float:
    score = float(total_score)
    if str(trade_setup or "").lower() != "pullback":
        score -= 6.0
    weakening_penalty = max(0.0, float(context_weakening_score or 0.0) - 35.0) * 0.35
    market_penalty = max(0.0, float(market_risk_off_score or 0.0) - 45.0) * 0.15
    return round(max(0.0, min(100.0, score - weakening_penalty - market_penalty)), 2)


class RecommendationService:
    def __init__(
        self,
        watchlist_store: WatchlistStore | None = None,
        user_id: str = "default",
        *,
        quality_scoring_parameters: (
            QualityScoringParameters | Mapping[str, Any] | None
        ) = None,
    ) -> None:
        self.watchlist_store = watchlist_store or WatchlistStore()
        self.user_id = user_id
        self.quality_scoring_parameters = quality_scoring_parameters

    def list_watchlist_items(self) -> list[Any]:
        return self.watchlist_store.get_watchlist(self.user_id)

    def get_watchlist_code_set(self) -> set[str]:
        return {str(item.code) for item in self.list_watchlist_items()}

    def add_watchlist_item(self, code: str, name: str = "") -> bool:
        return self.watchlist_store.add_item(self.user_id, code, name)

    def remove_watchlist_item(self, code: str) -> bool:
        return self.watchlist_store.remove_item(self.user_id, code)

    @staticmethod
    def build_trade_plan(row: MainRowData) -> TradePlan:
        return build_trade_plan(row)

    def build_trade_plan_map(self, all_rows: list[MainRowData]) -> dict[str, TradePlan]:
        return {row.code: build_trade_plan(row) for row in all_rows}

    def build_recommendations(
        self,
        all_rows: list[MainRowData],
        weights: RecommendationWeights | None = None,
        signal_filter: str = "all",
        watchlist_codes: set[str] | None = None,
        anomaly_risk_by_code: dict[str, dict[str, Any]] | None = None,
    ) -> list[RecommendationRowData]:
        if weights is None:
            weights = WEIGHT_PRESETS["균형형"]
        if watchlist_codes is None:
            watchlist_codes = self.get_watchlist_code_set()

        results: list[RecommendationRowData] = []
        for r in all_rows:
            trade_plan = build_trade_plan(r)
            quality = compute_quality_score(
                atr=r.atr,
                gap20=r.gap20,
                gap60=r.gap60,
                vol_ratio=(
                    None
                    if getattr(r, "rs_model_version", None) == INDUSTRY_MOMENTUM_MODEL_VERSION
                    else r.vol_ratio
                ),
                similarity=r.similarity,
                parameters=self.quality_scoring_parameters,
            )
            anomaly_risk = (anomaly_risk_by_code or {}).get(str(r.code or "").strip(), {})
            anomaly_penalty = max(0.0, min(10.0, float(anomaly_risk.get("anomaly_risk_penalty") or 0.0)))
            total = compute_total_score(
                rs_score=r.rs_score,
                pattern_score=r.pattern_score,
                quality_score=quality,
                weights=weights,
                anomaly_risk_penalty=anomaly_penalty,
            )
            row = RecommendationRowData(
                rank=0,
                total_score=total,
                signal_state=r.signal_state,
                code=r.code,
                name=r.name,
                group_key=r.group_key,
                pattern_name=r.pattern_name,
                pattern_score=r.pattern_score,
                primary_chart_state=getattr(r, "primary_chart_state", None) or r.pattern_name,
                chart_conditions=list(getattr(r, "chart_conditions", []) or []),
                rs_score=float(r.rs_score or 0),
                quality_score=quality,
                reason="",
                is_watchlist=(r.code in watchlist_codes),
                bullish_score=r.bullish_score,
                bearish_score=r.bearish_score,
                breakdown_score=r.breakdown_score,
                similarity=r.similarity,
                rs_gap=r.rs_gap,
                leader_code=getattr(r, "leader_code", None),
                leader_name=getattr(r, "leader_name", None),
                is_leader=bool(
                    getattr(r, "leader_code", None)
                    and getattr(r, "leader_code", None) == r.code
                ),
                rs_model_version=getattr(r, "rs_model_version", None),
                shadow_rs_model_version=getattr(r, "shadow_rs_model_version", None),
                legacy_rs_score=getattr(r, "legacy_rs_score", None),
                shadow_rs_score=getattr(r, "shadow_rs_score", None),
                rs_industry_key=getattr(r, "rs_industry_key", None),
                rs_industry_label=getattr(r, "rs_industry_label", None),
                industry_momentum_score=getattr(r, "industry_momentum_score", None),
                stock_leadership_score=getattr(r, "stock_leadership_score", None),
                industry_return_20d=getattr(r, "industry_return_20d", None),
                industry_return_60d=getattr(r, "industry_return_60d", None),
                stock_return_20d=getattr(r, "stock_return_20d", None),
                stock_return_60d=getattr(r, "stock_return_60d", None),
                industry_breadth_20d=getattr(r, "industry_breadth_20d", None),
                volume_confirmation_score=getattr(r, "volume_confirmation_score", None),
                leader_confidence=getattr(r, "leader_confidence", None),
                gap20=r.gap20,
                gap60=r.gap60,
                ma120=r.ma120,
                atr=r.atr,
                atr_definition=getattr(r, "atr_definition", None),
                pullback20=r.pullback20,
                rebound20=r.rebound20,
                vol_ratio=r.vol_ratio,
                foreign_avg_5=getattr(r, "foreign_avg_5", None),
                foreign_avg_20=getattr(r, "foreign_avg_20", None),
                foreign_avg_40=getattr(r, "foreign_avg_40", None),
                foreign_avg_method=getattr(r, "foreign_avg_method", None),
                group_leader_weakness_score=float(getattr(r, "group_leader_weakness_score", 0.0) or 0.0),
                group_breadth_weakness_score=float(getattr(r, "group_breadth_weakness_score", 0.0) or 0.0),
                market_risk_off_score=float(getattr(r, "market_risk_off_score", 0.0) or 0.0),
                context_weakening_score=float(getattr(r, "context_weakening_score", 0.0) or 0.0),
                short_sale_risk_score=float(anomaly_risk.get("short_sale_risk_score") or 0.0),
                loan_risk_score=float(anomaly_risk.get("loan_risk_score") or 0.0),
                anomaly_risk_score=anomaly_risk.get("anomaly_risk_score"),
                anomaly_risk_coverage_ratio=anomaly_risk.get("anomaly_risk_coverage_ratio"),
                anomaly_risk_confidence=anomaly_risk.get("anomaly_risk_confidence"),
                anomaly_risk_penalty=anomaly_penalty,
                anomaly_risk_flags=[
                    str(flag)
                    for flag in anomaly_risk.get("anomaly_risk_flags") or []
                    if str(flag)
                ],
                short_trade_ratio=anomaly_risk.get("short_trade_ratio"),
                short_trade_ratio_5d=anomaly_risk.get("short_trade_ratio_5d"),
                short_trade_ratio_20d=anomaly_risk.get("short_trade_ratio_20d"),
                net_short_balance_ratio=anomaly_risk.get("net_short_balance_ratio"),
                net_short_balance_change_5d_pct=anomaly_risk.get("net_short_balance_change_5d_pct"),
                net_short_as_of_date=anomaly_risk.get("net_short_as_of_date"),
                loan_change_5d_pct=anomaly_risk.get("loan_change_5d_pct"),
                short_component_status=anomaly_risk.get("short_component_status"),
                net_short_component_status=anomaly_risk.get("net_short_component_status"),
                loan_component_status=anomaly_risk.get("loan_component_status"),
                anomaly_as_of_date=anomaly_risk.get("anomaly_as_of_date"),
                anomaly_risk_scoring_version=anomaly_risk.get("anomaly_risk_scoring_version"),
                trade_plan=trade_plan,
            )
            row.preclose_entry_score = _compute_preclose_entry_score(
                total_score=total,
                context_weakening_score=row.context_weakening_score,
                market_risk_off_score=row.market_risk_off_score,
                trade_setup=str(getattr(trade_plan, "trade_setup", "none")),
            )
            row.reason = build_reason(row)
            results.append(row)

        if signal_filter == "bullish":
            results = [r for r in results if r.signal_state == "BULLISH_CANDIDATE"]
        elif signal_filter == "bearish":
            results = [r for r in results if r.signal_state in ("BEARISH_WATCH", "BREAKDOWN")]
        elif signal_filter == "breakdown":
            results = [r for r in results if r.signal_state == "BREAKDOWN"]

        results.sort(key=lambda r: r.total_score, reverse=True)
        for i, r in enumerate(results, 1):
            r.rank = i
        return results

    def build_snapshot(
        self,
        rows: list[RecommendationRowData],
        weights: RecommendationWeights | None = None,
        scanned_at: str | None = None,
    ) -> RecommendationSnapshot:
        if weights is None:
            weights = WEIGHT_PRESETS["균형형"]
        if scanned_at is None:
            scanned_at = _now_iso()
        return RecommendationSnapshot(scanned_at=scanned_at, weights=weights, items=list(rows), schema_version=_SCHEMA_VERSION)

    def save_snapshot_json(self, snapshot: RecommendationSnapshot, path: str | Path = DEFAULT_SNAPSHOT_PATH) -> Path:
        return save_snapshot_json(snapshot, path)

    @staticmethod
    def load_snapshot_json(path: str | Path = DEFAULT_SNAPSHOT_PATH) -> RecommendationSnapshot | None:
        return load_snapshot_json(path)
