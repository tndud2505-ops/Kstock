from __future__ import annotations

from datetime import datetime
import time
from typing import Any, Callable, Mapping

try:
    from PyQt5.QtCore import QTimer

    _HAS_QT = True
except Exception:
    _HAS_QT = False

from common.debug_utils import append_jsonl_debug
from domains.recommendation.scoring_logic_domain import (
    compute_quality_score,
)
from domains.scan.analysis_logic_domain import PatternScoringParameters, analyze_collected
from domains.scan.context_risk_logic_domain import apply_contextual_weakening_scores
from domains.scan.signal_logic_domain import (
    build_signal_reasons,
    compute_bearish_score,
    compute_breakdown_score,
    compute_bullish_score,
    decide_scan_pass,
    decide_signal_state,
)
from domains.scan.market_data_collector_infra import MarketDataCollector
from domains.scan.stock_service_application import StockService
from shared.analysis.price_features import compute_box_observation
from shared.analysis.chart_factors import SCORE_MODEL_VERSION, compute_chart_factor_batch, factor_metadata
from scripts.market_data_lifecycle import KST, latest_completed_session_date
from shared.analysis.signal_helpers import safe_float
from shared.models import MainRowData, RSComputedData, ScanItemResult, SymbolMeta


def _dedupe_limit(items: list[str], limit: int = 4) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for item in items:
        text = (item or "").strip()
        if not text or text in seen:
            continue
        seen.add(text)
        out.append(text)
        if len(out) >= limit:
            break
    return out


def _build_risk_reasons(
    *,
    signal_state: str,
    bearish_score: float,
    breakdown_score: float,
    gap20: float | None,
    rebound20: float | None,
    pullback20: float | None,
    vol_ratio: float | None,
    rs_score: float | None,
    fallback: list[str],
) -> list[str]:
    reasons: list[str] = []

    if signal_state == "BREAKDOWN":
        reasons.extend(["지지선 이탈 경계", "구조 훼손 진행"])
        if gap20 is not None and gap20 < 0:
            reasons.append("20일선 하방 이격 확대")
        if rebound20 is None or rebound20 <= 0:
            reasons.append("반등 실패 후 재하락 가능성")
        elif rebound20 < 2.0:
            reasons.append("반등 탄력 부족")
    elif signal_state == "BEARISH_WATCH":
        reasons.append("약세 전환 주의")
        if gap20 is not None and gap20 < 0:
            reasons.append("20일선 하방 이격 확대")
        if rs_score is not None and rs_score < 40.0:
            reasons.append("RS 약화")
        if pullback20 is not None and pullback20 >= 10.0:
            reasons.append("낙폭 확대 구간")
        if vol_ratio is not None and vol_ratio >= 1.5 and bearish_score >= 40.0:
            reasons.append("거래량 동반 변동성 확대")

    if breakdown_score >= bearish_score and signal_state in {"BREAKDOWN", "BEARISH_WATCH"}:
        reasons = [r for r in reasons if r != "약세 전환 주의"]
        if signal_state == "BREAKDOWN":
            reasons.insert(0, "구조 훼손 진행")

    reasons.extend(fallback)
    trimmed = _dedupe_limit(reasons, limit=4)
    if len(trimmed) < 2:
        trimmed = _dedupe_limit(trimmed + ["관찰 필요", "추가 확인 필요"], limit=2)
    return trimmed


def _build_action_hint(*, signal_state: str, bearish_score: float, breakdown_score: float) -> str:
    if signal_state == "BREAKDOWN":
        if breakdown_score >= 60.0:
            return "비중 축소 검토"
        return "이탈 경계"
    if signal_state == "BEARISH_WATCH":
        if bearish_score >= 60.0:
            return "반등 확인 전 보수적 접근"
        return "신규 진입 보류"
    return "관찰 유지"


class ScanService:
    def __init__(
        self,
        client: Any,
        collector: MarketDataCollector | None = None,
        interval_ms: int = 200,
        *,
        include_foreign_metrics: bool = True,
        pattern_scoring_parameters: (
            PatternScoringParameters | Mapping[str, Any] | None
        ) = None,
        abort_on_provider_overload: bool = False,
        overload_failure_threshold: int = 3,
    ):
        self.client = client
        self.collector = collector or MarketDataCollector(client)
        self.include_foreign_metrics = bool(include_foreign_metrics)
        self.pattern_scoring_parameters = pattern_scoring_parameters
        self.stock_service = StockService(
            client,
            collector=self.collector,
            include_foreign_metrics=self.include_foreign_metrics,
            pattern_scoring_parameters=self.pattern_scoring_parameters,
        )
        self.abort_on_provider_overload = bool(abort_on_provider_overload)
        self.overload_failure_threshold = max(1, int(overload_failure_threshold or 1))
        self.abort_reason: str | None = None
        self._provider_overload_failures = 0
        self._provider_overload_events = 0
        self._last_provider_overload_error: str | None = None
        self._last_provider_overload_at: str | None = None
        self._scan_started_at: str | None = None
        self.on_log: Callable[[str], None] | None = None
        self.on_progress: Callable[[int, int, int], None] | None = None
        self.on_item_done: Callable[[ScanItemResult], None] | None = None
        self.on_finished: Callable[[str], None] | None = None
        self.daily_cache_all: dict[str, Any] = {}
        self.daily_cache_pass: dict[str, Any] = {}
        self.collected_cache_all: dict[str, Any] = {}
        self.collected_cache_pass: dict[str, Any] = {}
        self._metas: list[SymbolMeta] = []
        self._idx = 0
        self._pass_count = 0
        self._running = False
        self._base_interval_ms = max(50, int(interval_ms))
        self._interval_ms = self._base_interval_ms
        self._timer = None
        if _HAS_QT:
            self._timer = QTimer()
            self._timer.setInterval(self._interval_ms)
            self._timer.setSingleShot(True)
            self._timer.timeout.connect(self._step)

    def start(self, metas_or_codes: list[SymbolMeta | str]) -> None:
        self._metas = [m if isinstance(m, SymbolMeta) else SymbolMeta(code=str(m), name="") for m in metas_or_codes]
        self._idx = 0
        self._pass_count = 0
        self._running = True
        self.abort_reason = None
        self._provider_overload_failures = 0
        self._provider_overload_events = 0
        self._last_provider_overload_error = None
        self._last_provider_overload_at = None
        self._scan_started_at = datetime.now().isoformat(timespec="seconds")
        self.daily_cache_all.clear()
        self.daily_cache_pass.clear()
        self.collected_cache_all.clear()
        self.collected_cache_pass.clear()
        self._set_interval_ms(self._base_interval_ms)
        append_jsonl_debug("scan_service", "scan_started", self.build_runtime_diagnostics())
        self._log(f"=== 스캔 시작 === (count={len(self._metas)})")
        if self._timer is not None:
            self._timer.start()
        else:
            while self._running and self._idx < len(self._metas):
                self._step()
                if self._running and self._idx < len(self._metas):
                    time.sleep(self._interval_ms / 1000.0)

    def stop(self) -> None:
        self._running = False
        if self._timer is not None:
            self._timer.stop()
        self._log("=== 스캔 중지 요청 ===")

    def _log(self, msg: str) -> None:
        if self.on_log:
            try:
                self.on_log(msg)
            except Exception:
                pass

    def _emit_progress(self) -> None:
        if self.on_progress:
            try:
                self.on_progress(self._idx, len(self._metas), self._pass_count)
            except Exception:
                pass

    def _set_interval_ms(self, interval_ms: int) -> None:
        normalized = max(50, int(interval_ms))
        self._interval_ms = normalized
        if self._timer is not None:
            self._timer.setInterval(normalized)

    def _next_overload_backoff_interval_ms(self) -> int:
        growth = max(1, 2 ** max(1, self._provider_overload_failures))
        return min(max(self._base_interval_ms, 5000), self._base_interval_ms * growth)

    def build_runtime_diagnostics(self) -> dict[str, Any]:
        return {
            "scan_started_at": self._scan_started_at,
            "processed_count": int(self._idx),
            "total_count": int(len(self._metas)),
            "pass_count": int(self._pass_count),
            "base_interval_ms": int(self._base_interval_ms),
            "current_interval_ms": int(self._interval_ms),
            "include_foreign_metrics": bool(self.include_foreign_metrics),
            "abort_on_provider_overload": bool(self.abort_on_provider_overload),
            "overload_failure_threshold": int(self.overload_failure_threshold),
            "provider_overload_failures": int(self._provider_overload_failures),
            "provider_overload_events": int(self._provider_overload_events),
            "last_provider_overload_error": self._last_provider_overload_error,
            "last_provider_overload_at": self._last_provider_overload_at,
            "abort_reason": self.abort_reason,
        }

    def _display_group(self, meta: SymbolMeta) -> str:
        return meta.group_key or meta.industry or "UNSET"

    def _warnings_text(self, warnings: list[str]) -> str:
        return ", ".join(warnings[:3]) if warnings else ""

    def _build_row(
        self,
        item: ScanItemResult,
        rs_data: RSComputedData | None,
        *,
        current_price: float | None = None,
    ) -> MainRowData:
        rs_item = ((rs_data.by_code if rs_data is not None else {}) or {}).get(item.code)
        daily_df = getattr(item.collected, "daily_df", None) if hasattr(item, "collected") else None
        factors = getattr(self, "_chart_factors", {}).get(item.code, {})
        ma_status = item.ma_status
        pattern_name = item.pattern_name
        primary_chart_state = item.primary_chart_state or pattern_name
        chart_conditions = list(item.chart_conditions or [])
        pattern_score = item.pattern_score
        warnings_text = item.warnings_text
        feature = dict(item.feature_dict or {})
        if current_price is not None and hasattr(item, "collected"):
            intraday_analysis = analyze_collected(
                item.collected,
                current_price=current_price,
                pattern_scoring_parameters=self.pattern_scoring_parameters,
            )
            intraday_analysis = self.stock_service._attach_foreign_metrics(
                intraday_analysis,
                item.collected,
                current_price=current_price,
                today=datetime.now().strftime("%Y%m%d"),
            )
            feature = dict(intraday_analysis.feature_dict or {})
            ma_status = intraday_analysis.ma_status
            pattern_name = intraday_analysis.pattern_name
            primary_chart_state = intraday_analysis.primary_chart_state or pattern_name
            chart_conditions = list(intraday_analysis.chart_conditions or [])
            pattern_score = intraday_analysis.pattern_score
            warnings_text = self._warnings_text(intraday_analysis.warnings)

        bull = compute_bullish_score(feature, ma_status, pattern_score)
        bear = compute_bearish_score(feature, ma_status)
        bd = compute_breakdown_score(feature, daily_df)
        state = decide_signal_state(bull, bear, bd)
        reasons = build_signal_reasons(
            signal_state=state,
            pattern_name=pattern_name,
            bullish_score=bull,
            bearish_score=bear,
            breakdown_score=bd,
            feature=feature,
            rs_score=safe_float(getattr(rs_item, "total_score", None)),
        )
        box_upper, box_lower, box_status = compute_box_observation(daily_df)

        rs_score = safe_float(getattr(rs_item, "total_score", None))
        risk_reasons = _build_risk_reasons(
            signal_state=state,
            bearish_score=bear,
            breakdown_score=bd,
            gap20=safe_float(feature.get("gap_ma20_pct")),
            rebound20=safe_float(feature.get("rebound_from_20d_low_pct")),
            pullback20=safe_float(feature.get("pullback_from_20d_high_pct")),
            vol_ratio=safe_float(feature.get("vol_ratio_5_20")),
            rs_score=rs_score,
            fallback=reasons,
        )
        action_hint = _build_action_hint(signal_state=state, bearish_score=bear, breakdown_score=bd)

        return MainRowData(
            code=item.code,
            name=item.name,
            group_key=item.display_group,
            signal_state=state,
            ma_status=ma_status,
            pattern_name=pattern_name,
            pattern_score=pattern_score,
            rs_group_key=getattr(rs_item, "group_key", None),
            primary_chart_state=primary_chart_state,
            chart_conditions=chart_conditions,
            bullish_score=bull,
            bearish_score=bear,
            breakdown_score=bd,
            signal_reasons=reasons,
            risk_reasons=risk_reasons,
            action_hint=action_hint,
            warnings=warnings_text,
            rs_score=rs_score,
            similarity=safe_float(getattr(rs_item, "similarity", None)),
            lead_lag_score=rs_score or 0.0,
            chart_type_score=factors.get("chartScore"),
            trend_structure_score=factors.get("trendScore"),
            chart_factor_evidence=factor_metadata(factors),
            quality_score=compute_quality_score(
                atr=safe_float(feature.get("atr_pct")),
                gap20=None,
                gap60=None,
                vol_ratio=safe_float(feature.get("vol_ratio_5_20")),
            ),
            score_model_version=SCORE_MODEL_VERSION,
            rs_scoring_version=getattr(rs_item, "rs_scoring_version", None),
            lead_lag_status=getattr(rs_item, "lead_lag_status", None),
            lead_lag_days=getattr(rs_item, "lead_lag_days", None),
            lead_lag_evidence=(dict(rs_item.lead_lag_evidence)
                               if getattr(rs_item, "lead_lag_evidence", None) is not None else None),
            rs_gap=safe_float(getattr(rs_item, "rs_gap", None)),
            rs_value=safe_float(getattr(rs_item, "rs_value", None)),
            leader_code=getattr(rs_item, "leader_code", None),
            leader_name=getattr(rs_item, "leader_name", None),
            leader_rs_value=safe_float(getattr(rs_item, "leader_rs_value", None)),
            is_laggard_candidate=bool(getattr(rs_item, "is_laggard_candidate", False)),
            current_price=safe_float(current_price) if current_price is not None else safe_float(
                feature.get("current_price") if feature.get("current_price") is not None else feature.get("cur")
            ),
            ma5=safe_float(feature.get("ma5")),
            ma20=safe_float(feature.get("ma20")),
            ma60=safe_float(feature.get("ma60")),
            ma120=safe_float(feature.get("ma120")),
            gap5=safe_float(feature.get("gap_ma5_pct")),
            gap20=safe_float(feature.get("gap_ma20_pct")),
            gap60=safe_float(feature.get("gap_ma60_pct")),
            atr=safe_float(feature.get("atr_pct")),
            atr_definition=str(feature.get("atr_definition")) if feature.get("atr_definition") else None,
            slope5=safe_float(feature.get("slope_ma5_pct")),
            slope20=safe_float(feature.get("slope_ma20_pct")),
            slope60=safe_float(feature.get("slope_ma60_pct")),
            ma20_slope=safe_float(feature.get("ma20_slope_pct")),
            ma60_slope=safe_float(feature.get("ma60_slope_pct")),
            pullback20=safe_float(feature.get("pullback_from_20d_high_pct")),
            rebound20=safe_float(feature.get("rebound_from_20d_low_pct")),
            recent_high_20=safe_float(feature.get("recent_high_20")),
            recent_high_60=safe_float(feature.get("recent_high_60")),
            recent_high_120=safe_float(feature.get("recent_high_120")),
            vol_ratio=safe_float(feature.get("vol_ratio_5_20")),
            foreign_avg_5=safe_float((feature.get("foreign_avg") or {}).get("5")) if isinstance(feature.get("foreign_avg"), dict) else None,
            foreign_avg_20=safe_float((feature.get("foreign_avg") or {}).get("20")) if isinstance(feature.get("foreign_avg"), dict) else None,
            foreign_avg_40=safe_float((feature.get("foreign_avg") or {}).get("40")) if isinstance(feature.get("foreign_avg"), dict) else None,
            foreign_avg_method=str(feature.get("foreign_avg_method")) if feature.get("foreign_avg_method") else None,
            box_upper=safe_float(feature.get("box_upper")) if feature.get("box_upper") is not None else box_upper,
            box_lower=safe_float(feature.get("box_lower")) if feature.get("box_lower") is not None else box_lower,
            box_status=feature.get("box_status") or box_status,
            box_width_pct=safe_float(feature.get("box_width_pct")),
            breakout_proximity_pct=safe_float(feature.get("breakout_proximity_pct")),
            days_since_bullish_alignment=int(feature.get("days_since_bullish_alignment")) if feature.get("days_since_bullish_alignment") is not None else None,
            days_since_ma5_cross_ma20=int(feature.get("days_since_ma5_cross_ma20")) if feature.get("days_since_ma5_cross_ma20") is not None else None,
            days_since_ma20_cross_ma60=int(feature.get("days_since_ma20_cross_ma60")) if feature.get("days_since_ma20_cross_ma60") is not None else None,
            days_since_ma5_cross_down_ma20=int(feature.get("days_since_ma5_cross_down_ma20")) if feature.get("days_since_ma5_cross_down_ma20") is not None else None,
            days_since_ma20_cross_down_ma60=int(feature.get("days_since_ma20_cross_down_ma60")) if feature.get("days_since_ma20_cross_down_ma60") is not None else None,
            days_since_price_cross_above_ma5=int(feature.get("days_since_price_cross_above_ma5")) if feature.get("days_since_price_cross_above_ma5") is not None else None,
            days_since_price_cross_above_ma20=int(feature.get("days_since_price_cross_above_ma20")) if feature.get("days_since_price_cross_above_ma20") is not None else None,
            days_since_price_cross_below_ma5=int(feature.get("days_since_price_cross_below_ma5")) if feature.get("days_since_price_cross_below_ma5") is not None else None,
            days_since_price_cross_below_ma20=int(feature.get("days_since_price_cross_below_ma20")) if feature.get("days_since_price_cross_below_ma20") is not None else None,
            recent_large_drop_pct_20d=safe_float(feature.get("recent_large_drop_pct_20d")),
            recent_large_drop_pct_60d=safe_float(feature.get("recent_large_drop_pct_60d")),
        )

    def _apply_contextual_risk_overlay(self, rows: list[MainRowData]) -> None:
        apply_contextual_weakening_scores(rows)
        for row in rows:
            if row.context_weakening_score >= 70.0:
                row.risk_reasons = _dedupe_limit(
                    [
                        "Leader weakness is severe.",
                        "Group breadth is fading.",
                        "Avoid chasing and review partial exits.",
                    ]
                    + row.risk_reasons,
                    limit=4,
                )
                if row.signal_state == "BULLISH_CANDIDATE":
                    row.action_hint = "Avoid chasing / review partial exits"
            elif row.context_weakening_score >= 50.0:
                row.risk_reasons = _dedupe_limit(
                    [
                        "Leader or breadth is weakening.",
                        "Late-day follow-through risk is elevated.",
                    ]
                    + row.risk_reasons,
                    limit=4,
                )
                if row.signal_state == "BULLISH_CANDIDATE":
                    row.action_hint = "Tighter entry / partial-profit warning"

    def _prepare_chart_factors(self, items: dict[str, ScanItemResult]) -> None:
        # Daily geometry is independent of the current-price rerank below.
        as_of = latest_completed_session_date(datetime.now(KST))
        self._chart_factors = compute_chart_factor_batch(
            {code: getattr(getattr(item, "collected", None), "daily_df", None)
             for code, item in items.items()}, as_of=as_of,
        )

    def build_main_rows(
        self,
        scan_items_by_code: dict[str, ScanItemResult],
        rs_data: RSComputedData | None = None,
        *,
        current_price_by_code: dict[str, float] | None = None,
    ) -> tuple[dict[str, MainRowData], list[MainRowData], list[MainRowData]]:
        scan_results: dict[str, MainRowData] = {}
        bullish_rows: list[MainRowData] = []
        bearish_rows: list[MainRowData] = []
        self._prepare_chart_factors(scan_items_by_code)
        for code, item in scan_items_by_code.items():
            if not item.ok:
                continue
            row = self._build_row(item, rs_data, current_price=(current_price_by_code or {}).get(code))
            scan_results[code] = row
            if row.signal_state == "BULLISH_CANDIDATE":
                bullish_rows.append(row)
            elif row.signal_state in ("BEARISH_WATCH", "BREAKDOWN"):
                bearish_rows.append(row)
        self._apply_contextual_risk_overlay(list(scan_results.values()))
        bullish_rows.sort(key=lambda r: r.bullish_score, reverse=True)
        bearish_rows.sort(key=lambda r: r.bearish_score, reverse=True)
        return scan_results, bullish_rows, bearish_rows

    def build_all_main_rows(
        self,
        scan_items_by_code: dict[str, ScanItemResult],
        rs_data: RSComputedData | None = None,
        *,
        current_price_by_code: dict[str, float] | None = None,
    ) -> list[MainRowData]:
        # The "all rows" view must preserve the full requested universe.  A
        # provider-unavailable/insufficient symbol is represented as a neutral
        # row with its warning state instead of silently disappearing and
        # breaking the current active-universe public contract.
        self._prepare_chart_factors(scan_items_by_code)
        rows = [
            self._build_row(item, rs_data, current_price=(current_price_by_code or {}).get(item.code))
            for item in scan_items_by_code.values()
        ]
        self._apply_contextual_risk_overlay(rows)
        rows.sort(key=lambda r: (r.bullish_score, r.pattern_score), reverse=True)
        return rows

    def build_scan_item_result(self, collected: Any) -> ScanItemResult:
        analysis = self.stock_service.analyze_cached(collected)
        decision = decide_scan_pass(analysis)
        return ScanItemResult(
            code=analysis.code,
            name=analysis.name,
            meta=analysis.meta,
            collected=collected,
            ok=decision.ok,
            ma_status=analysis.ma_status,
            pattern_name=analysis.pattern_name,
            primary_chart_state=analysis.primary_chart_state,
            chart_conditions=list(analysis.chart_conditions),
            display_group=self._display_group(analysis.meta),
            warnings_text=self._warnings_text(analysis.warnings),
            error=decision.reason,
            warnings=list(analysis.warnings),
            debug_info=dict(analysis.debug_info),
            feature_dict=dict(analysis.feature_dict),
            pattern_score=analysis.pattern_score,
        )

    def _provider_overload_message(self, error: Any) -> str | None:
        text = str(error or "").strip()
        if not text:
            return None
        lowered = text.lower()
        overload_markers = (
            "gateway_request_queue_full",
            "request queue is full",
            "timed out",
            "timeout",
            "too many requests",
            "rate limit",
            "status=429",
            "(1700)",
            "조회제한",
            "과부하",
            "실시간 이벤트",
        )
        if any(marker in lowered for marker in overload_markers):
            return text
        return None

    def _track_provider_overload(self, collected: Any, result: ScanItemResult) -> bool:
        overload_message = self._provider_overload_message(
            getattr(collected, "error", None) or getattr(result, "error", None)
        )
        if overload_message is None:
            if self._provider_overload_failures > 0:
                recovered_from = self._provider_overload_failures
                previous_interval_ms = self._interval_ms
                self._provider_overload_failures = 0
                self._set_interval_ms(self._base_interval_ms)
                append_jsonl_debug(
                    "scan_service",
                    "provider_overload_recovered",
                    {
                        **self.build_runtime_diagnostics(),
                        "recovered_from_failures": recovered_from,
                        "interval_ms_before_reset": previous_interval_ms,
                    },
                )
            else:
                self._provider_overload_failures = 0
            return False
        self._provider_overload_failures += 1
        self._provider_overload_events += 1
        self._last_provider_overload_error = overload_message
        self._last_provider_overload_at = datetime.now().isoformat(timespec="seconds")
        previous_interval_ms = self._interval_ms
        self._set_interval_ms(self._next_overload_backoff_interval_ms())
        should_abort = bool(
            self.abort_on_provider_overload
            and self._provider_overload_failures >= self.overload_failure_threshold
        )
        append_jsonl_debug(
            "scan_service",
            "provider_overload_signal",
            {
                **self.build_runtime_diagnostics(),
                "code": getattr(collected, "code", None) or getattr(result, "code", None),
                "name": getattr(collected, "name", None) or getattr(result, "name", None),
                "error": overload_message,
                "interval_ms_before": previous_interval_ms,
                "interval_ms_after": self._interval_ms,
                "action": "abort" if should_abort else "backoff",
            },
        )
        if not should_abort:
            return False
        self.abort_reason = (
            "Scan aborted after repeated provider overload errors: "
            f"{overload_message}"
        )
        self._log(self.abort_reason)
        append_jsonl_debug("scan_service", "provider_overload_abort", self.build_runtime_diagnostics())
        return True

    def _step(self) -> None:
        if not self._running:
            return
        if self._idx >= len(self._metas):
            self._finish()
            return

        meta = self._metas[self._idx]
        self._idx += 1
        collected = self.collector.collect_daily(meta.code, end_yyyymmdd=datetime.now().strftime("%Y%m%d"), meta=meta)
        self.collected_cache_all[collected.code] = collected
        if collected.ok:
            self.daily_cache_all[collected.code] = collected.daily_df

        result = self.build_scan_item_result(collected)

        if result.ok:
            self._pass_count += 1
            self.daily_cache_pass[result.code] = collected.daily_df
            self.collected_cache_pass[result.code] = collected
        elif collected.error:
            append_jsonl_debug(
                "scan_service",
                "invalid_collect",
                {
                    "code": collected.code,
                    "name": collected.name,
                    "error": collected.error,
                    "warnings": collected.warnings[:10],
                    "provider_overload_error": self._provider_overload_message(collected.error),
                    **self.build_runtime_diagnostics(),
                },
            )

        self._emit_progress()
        if self.on_item_done:
            try:
                self.on_item_done(result)
            except Exception as exc:
                self._log(f"item callback error: {exc}")

        if self._track_provider_overload(collected, result):
            self._finish()
            return

        if self._idx < len(self._metas):
            if self._timer is not None:
                self._timer.start()
        else:
            self._finish()

    def _finish(self) -> None:
        self._running = False
        msg = f"=== 스캔 완료 === (pass={self._pass_count}/{len(self._metas)})"
        append_jsonl_debug(
            "scan_service",
            "scan_aborted" if self.abort_reason else "scan_finished",
            self.build_runtime_diagnostics(),
        )
        self._log(msg)
        if self.on_finished:
            try:
                self.on_finished(msg)
            except Exception:
                pass
