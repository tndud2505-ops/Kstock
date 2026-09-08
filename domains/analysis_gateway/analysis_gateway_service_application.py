from __future__ import annotations

from datetime import datetime, timezone, timedelta
from typing import Any

from domains.analysis_gateway.view_models_domain import (
    AutoTradeCandidateView,
    RecommendationView,
    ScanCandidateView,
    StockAnalysisView,
    WatchlistMonitorView,
)
from domains.events.watchlist_event_service_application import build_watchlist_signal_entries_with_events

_KST = timezone(timedelta(hours=9))


def _derive_snapshot_price(row: Any) -> float | None:
    ma20 = getattr(row, "ma20", None)
    gap20 = getattr(row, "gap20", None)
    if ma20 is None or gap20 is None:
        return None
    try:
        return float(ma20) * (1.0 + float(gap20) / 100.0)
    except Exception:
        return None


def _safe_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except Exception:
        return None


def _distance_to_entry_pct(price: float | None, entry_min: float | None, entry_max: float | None) -> float | None:
    if price is None:
        return None
    low = _safe_float(entry_min)
    high = _safe_float(entry_max)
    if low is None and high is None:
        return None
    if low is not None and price < low and low != 0:
        return round(((low - price) / low) * 100.0, 2)
    if high is not None and price > high and high != 0:
        return round(((price - high) / high) * 100.0, 2)
    return 0.0


class AnalysisGatewayService:
    """UI/API/실행엔진이 공통으로 쓰는 조회·통합 파사드.

    계산 로직은 기존 서비스에 위임하고, 이 계층은 통합 모델만 제공한다.
    """

    def __init__(
        self,
        *,
        stock_service: Any,
        chart_service: Any,
        recommendation_service: Any,
        event_provider: Any,
        event_store: Any,
    ) -> None:
        self.stock_service = stock_service
        self.chart_service = chart_service
        self.recommendation_service = recommendation_service
        self.event_provider = event_provider
        self.event_store = event_store

        self.scan_items_by_code: dict[str, Any] = {}
        self.collected_by_code: dict[str, Any] = {}
        self.rs_results: Any = None
        self.all_main_rows: list[Any] = []
        self.trade_plan_by_code: dict[str, Any] = {}

    def update_context(
        self,
        *,
        scan_items_by_code: dict[str, Any],
        collected_by_code: dict[str, Any],
        rs_results: Any,
        all_main_rows: list[Any],
        trade_plan_by_code: dict[str, Any],
    ) -> None:
        self.scan_items_by_code = dict(scan_items_by_code)
        self.collected_by_code = dict(collected_by_code)
        self.rs_results = rs_results
        self.all_main_rows = list(all_main_rows)
        self.trade_plan_by_code = dict(trade_plan_by_code)

    def get_scan_candidates(self, universe: list[Any], filters: Any | None = None) -> list[ScanCandidateView]:
        out = [
            ScanCandidateView(code=m.code, name=getattr(m, "name", ""), group_key=getattr(m, "group_key", None))
            for m in universe
        ]
        if filters and getattr(filters, "codes", None):
            allowed = {str(c).upper() for c in filters.codes}
            out = [x for x in out if x.code.upper() in allowed]
        return out

    def get_recommendation_bundle(self, *, signal_filter: str, weights: Any) -> list[RecommendationView]:
        rows = self.recommendation_service.build_recommendations(
            self.all_main_rows,
            weights=weights,
            signal_filter=signal_filter,
            watchlist_codes=self.recommendation_service.get_watchlist_code_set(),
        )
        views: list[RecommendationView] = []
        for row in rows:
            plan = getattr(row, "trade_plan", None)
            views.append(
                RecommendationView(
                    code=row.code,
                    name=row.name,
                    group_key=row.group_key,
                    signal_state=row.signal_state,
                    pattern_name=row.pattern_name,
                    total_score=float(row.total_score),
                    rs_score=float(row.rs_score or 0.0),
                    quality_score=float(row.quality_score or 0.0),
                    lead_lag_score=float(getattr(row, "lead_lag_score", row.rs_score) or 0.0),
                    chart_type_score=float(getattr(row, "chart_type_score", 0.0) or 0.0),
                    trend_structure_score=float(getattr(row, "trend_structure_score", row.pattern_score) or 0.0),
                    trade_setup=str(getattr(plan, "trade_setup", "none")),
                    execution_status=str(getattr(plan, "execution_status", "wait")),
                    entry_min=getattr(plan, "entry_min", None),
                    entry_max=getattr(plan, "entry_max", None),
                    stop_loss=getattr(plan, "stop_loss", None),
                    target_1=getattr(plan, "target_1", None),
                    target_2=getattr(plan, "target_2", None),
                    risk_reward_1=getattr(plan, "risk_reward_1", None),
                    warning_text=str(getattr(plan, "warning_text", "")),
                    raw=row,
                )
            )
        return views

    def get_stock_analysis_bundle(self, code: str) -> StockAnalysisView:
        code_u = str(code or "").strip().upper()
        row = next((x for x in self.all_main_rows if x.code.upper() == code_u), None)
        rec = next((x for x in self.get_recommendation_bundle(signal_filter="all", weights=self.recommendation_service.build_snapshot([]).weights) if x.code.upper() == code_u), None)

        chart_payload = None
        collected = self.collected_by_code.get(code_u)
        if collected is not None:
            analyzed = self.stock_service.analyze_cached(collected)
            chart_payload = self.chart_service.from_analysis(analyzed)
            chart_payload.trade_plan = self.trade_plan_by_code.get(code_u)

        events = None
        watch_items = [
            {
                "code": code_u,
                "name": (getattr(row, "name", "") if row is not None else ""),
                "group_key": (getattr(row, "group_key", None) if row is not None else None),
            }
        ]
        enriched = build_watchlist_signal_entries_with_events(
            watch_items,
            provider=self.event_provider,
            cache_store=self.event_store,
            max_age_minutes=30,
            include_payload=True,
            fetch_remote_if_missing=True,
        )
        if enriched:
            events = enriched[0]

        return StockAnalysisView(
            code=code_u,
            name=(getattr(row, "name", "") if row is not None else ""),
            group_key=(getattr(row, "group_key", None) if row is not None else None),
            row=row,
            recommendation=rec,
            chart_payload=chart_payload,
            events=events,
        )

    def get_watchlist_monitor_bundle(self) -> list[WatchlistMonitorView]:
        raw_items = self.recommendation_service.list_watchlist_items()
        rows_by_code = {r.code.upper(): r for r in self.all_main_rows}
        event_items = []
        for item in raw_items:
            code = str(getattr(item, "code", "") or "").upper()
            row = rows_by_code.get(code)
            event_items.append({
                "code": code,
                "name": str(getattr(item, "name", "") or ""),
                "group_key": (row.group_key if row is not None else None),
            })

        enriched = build_watchlist_signal_entries_with_events(
            event_items,
            provider=self.event_provider,
            cache_store=self.event_store,
            max_age_minutes=10,
            include_payload=True,
            fetch_remote_if_missing=False,
        )

        views: list[WatchlistMonitorView] = []
        for item in enriched:
            row = rows_by_code.get(str(item.get("code", "")).upper())
            views.append(
                WatchlistMonitorView(
                    code=str(item.get("code", "")),
                    name=str(item.get("name", "")),
                    signal_state=(row.signal_state if row is not None else None),
                    risk_reasons=(list(getattr(row, "risk_reasons", [])) if row is not None else []),
                    event_summary=str(item.get("last_event_summary", "") or ""),
                    event_severity=item.get("event_severity"),
                    action_hint=(getattr(row, "action_hint", "관찰 유지") if row is not None else "관찰 유지"),
                )
            )
        return views

    def get_autotrade_candidates(self, *, signal_filter: str = "bullish", weights: Any | None = None) -> list[AutoTradeCandidateView]:
        if weights is None:
            weights = self.recommendation_service.build_snapshot([]).weights
        bundle = self.get_recommendation_bundle(signal_filter=signal_filter, weights=weights)
        now = datetime.now(_KST).isoformat(timespec="seconds")

        out: list[AutoTradeCandidateView] = []
        for item in bundle:
            row = getattr(item, "raw", None)
            plan = getattr(row, "trade_plan", None)
            snapshot_price = _derive_snapshot_price(row)
            context_weakening_score = _safe_float(getattr(row, "context_weakening_score", None))
            group_leader_weakness_score = _safe_float(getattr(row, "group_leader_weakness_score", None))
            group_breadth_weakness_score = _safe_float(getattr(row, "group_breadth_weakness_score", None))
            market_risk_off_score = _safe_float(getattr(row, "market_risk_off_score", None))
            preclose_entry_score = _safe_float(getattr(row, "preclose_entry_score", None))
            block_reason = None
            if item.signal_state != "BULLISH_CANDIDATE":
                block_reason = "상승 후보 아님"
            elif item.trade_setup not in {"pullback", "breakout", "rebound"}:
                block_reason = "허용 매매 타입 아님"
            elif item.execution_status not in {"now", "wait"}:
                block_reason = "실행 상태 차단"
            elif item.total_score < 55.0:
                block_reason = "점수 기준 미달"
            elif (item.risk_reward_1 is None) or (item.risk_reward_1 < 1.5):
                block_reason = "손익비 기준 미달"
            elif item.pattern_name == "EXTENDED":
                block_reason = "과열 패턴 차단"

            preclose_entry_ready = bool(
                block_reason is None
                and item.trade_setup == "pullback"
                and preclose_entry_score is not None
                and preclose_entry_score >= 60.0
                and float(context_weakening_score or 0.0) < 58.0
                and float(market_risk_off_score or 0.0) < 65.0
            )

            watch_level = "WATCH_NONE"
            watch_reason = ""
            if float(context_weakening_score or 0.0) >= 70.0:
                watch_level = "WATCH_EXIT"
                watch_reason = "Leader and breadth weakness are severe."
            elif float(context_weakening_score or 0.0) >= 50.0:
                watch_level = "WATCH_TIGHT"
                watch_reason = "Late follow-through risk is elevated."

            out.append(
                AutoTradeCandidateView(
                    code=item.code,
                    name=item.name,
                    group_key=item.group_key,
                    signal_state=item.signal_state,
                    pattern_name=item.pattern_name,
                    total_score=item.total_score,
                    rs_score=item.rs_score,
                    quality_score=item.quality_score,
                    lead_lag_score=item.lead_lag_score,
                    chart_type_score=item.chart_type_score,
                    trend_structure_score=item.trend_structure_score,
                    trade_setup=item.trade_setup,
                    execution_status=item.execution_status,
                    entry_min=item.entry_min,
                    entry_max=item.entry_max,
                    stop_loss=item.stop_loss,
                    target_1=item.target_1,
                    target_2=item.target_2,
                    risk_reward_1=item.risk_reward_1,
                    warning_text=item.warning_text,
                    risk_reward_2=getattr(plan, "risk_reward_2", None),
                    suggested_position_pct=getattr(plan, "suggested_position_pct", None),
                    pattern_score=_safe_float(getattr(row, "pattern_score", None)),
                    bullish_score=_safe_float(getattr(row, "bullish_score", None)),
                    bearish_score=_safe_float(getattr(row, "bearish_score", None)),
                    breakdown_score=_safe_float(getattr(row, "breakdown_score", None)),
                    atr=_safe_float(getattr(row, "atr", None)),
                    gap20=_safe_float(getattr(row, "gap20", None)),
                    gap60=_safe_float(getattr(row, "gap60", None)),
                    vol_ratio=_safe_float(getattr(row, "vol_ratio", None)),
                    pullback20=_safe_float(getattr(row, "pullback20", None)),
                    rebound20=_safe_float(getattr(row, "rebound20", None)),
                    group_leader_weakness_score=group_leader_weakness_score,
                    group_breadth_weakness_score=group_breadth_weakness_score,
                    market_risk_off_score=market_risk_off_score,
                    context_weakening_score=context_weakening_score,
                    short_sale_risk_score=_safe_float(getattr(row, "short_sale_risk_score", None)),
                    loan_risk_score=_safe_float(getattr(row, "loan_risk_score", None)),
                    anomaly_risk_score=_safe_float(getattr(row, "anomaly_risk_score", None)),
                    anomaly_risk_coverage_ratio=_safe_float(getattr(row, "anomaly_risk_coverage_ratio", None)),
                    anomaly_risk_confidence=getattr(row, "anomaly_risk_confidence", None),
                    anomaly_risk_penalty=_safe_float(getattr(row, "anomaly_risk_penalty", None)),
                    anomaly_risk_flags=list(getattr(row, "anomaly_risk_flags", []) or []),
                    short_trade_ratio=_safe_float(getattr(row, "short_trade_ratio", None)),
                    short_trade_ratio_5d=_safe_float(getattr(row, "short_trade_ratio_5d", None)),
                    short_trade_ratio_20d=_safe_float(getattr(row, "short_trade_ratio_20d", None)),
                    short_trade_qty=getattr(row, "short_trade_qty", None),
                    short_trade_qty_5d=getattr(row, "short_trade_qty_5d", None),
                    short_trade_qty_20d=getattr(row, "short_trade_qty_20d", None),
                    short_trade_value_krw=_safe_float(getattr(row, "short_trade_value_krw", None)),
                    short_trade_value_ratio=_safe_float(getattr(row, "short_trade_value_ratio", None)),
                    short_trade_value_40d_avg_krw=_safe_float(getattr(row, "short_trade_value_40d_avg_krw", None)),
                    short_trade_value_40d_multiple=_safe_float(getattr(row, "short_trade_value_40d_multiple", None)),
                    short_avg_price_krw=_safe_float(getattr(row, "short_avg_price_krw", None)),
                    net_short_balance_ratio=_safe_float(getattr(row, "net_short_balance_ratio", None)),
                    net_short_balance_change_5d_pct=_safe_float(getattr(row, "net_short_balance_change_5d_pct", None)),
                    net_short_as_of_date=getattr(row, "net_short_as_of_date", None),
                    loan_balance=getattr(row, "loan_balance", None),
                    loan_change_5d_pct=_safe_float(getattr(row, "loan_change_5d_pct", None)),
                    short_component_status=getattr(row, "short_component_status", None),
                    net_short_component_status=getattr(row, "net_short_component_status", None),
                    loan_component_status=getattr(row, "loan_component_status", None),
                    anomaly_as_of_date=getattr(row, "anomaly_as_of_date", None),
                    anomaly_risk_scoring_version=getattr(row, "anomaly_risk_scoring_version", None),
                    preclose_entry_score=preclose_entry_score,
                    preclose_entry_ready=preclose_entry_ready,
                    block_reason=block_reason,
                    snapshot_price=snapshot_price,
                    current_price=snapshot_price,
                    latest_price=snapshot_price,
                    latest_price_time=now,
                    distance_to_entry_pct=_distance_to_entry_pct(snapshot_price, item.entry_min, item.entry_max),
                    watch_level=watch_level,
                    watch_reason=watch_reason,
                    last_checked_at=now,
                )
            )

        out.sort(key=lambda x: (x.block_reason is not None, -(1.0 if x.execution_status == "now" else 0.0), -x.total_score, -x.rs_score, -x.quality_score))
        return out
