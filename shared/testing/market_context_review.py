from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from shared.models.recommendation import RecommendationSnapshot


def _safe_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return round(float(value), 4)
    except (TypeError, ValueError):
        return None


def _safe_int(value: Any) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


@dataclass(frozen=True)
class MarketSeriesPoint:
    symbol: str
    name: str
    close: float | None
    change_pct: float | None
    source: str


@dataclass(frozen=True)
class MarketBreadthPoint:
    market: str
    advancing: int
    declining: int
    unchanged: int
    average_change_pct: float | None
    source: str
    advance_decline_ratio: float | None = None


@dataclass(frozen=True)
class MarketContextSnapshot:
    captured_at: str
    reference_date: str
    provider_status: dict[str, str] = field(default_factory=dict)
    indices: list[MarketSeriesPoint] = field(default_factory=list)
    fx: list[MarketSeriesPoint] = field(default_factory=list)
    breadth: list[MarketBreadthPoint] = field(default_factory=list)


@dataclass(frozen=True)
class MarketContextAlignmentReview:
    generated_at: str
    snapshot_scanned_at: str
    reference_date: str
    provider_status: dict[str, str]
    external_market_tone: str
    internal_context_tone: str
    alignment_verdict: str
    external_summary: dict[str, Any]
    internal_summary: dict[str, Any]
    top_group_pressure: list[dict[str, Any]]
    warnings: list[str] = field(default_factory=list)
    research_only: bool = True
    paper_only: bool = True
    order_enabled: bool = False
    autotrade_eligible: bool = False
    live_trading_approved: bool = False


def _normalize_series_rows(rows: list[dict[str, Any]] | None) -> list[MarketSeriesPoint]:
    normalized: list[MarketSeriesPoint] = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        symbol = str(row.get("symbol") or "").strip()
        if not symbol:
            continue
        normalized.append(
            MarketSeriesPoint(
                symbol=symbol,
                name=str(row.get("name") or symbol).strip(),
                close=_safe_float(row.get("close")),
                change_pct=_safe_float(row.get("change_pct")),
                source=str(row.get("source") or "").strip(),
            )
        )
    return normalized


def _normalize_breadth_rows(rows: list[dict[str, Any]] | None) -> list[MarketBreadthPoint]:
    normalized: list[MarketBreadthPoint] = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        market = str(row.get("market") or "").strip()
        if not market:
            continue
        advancing = _safe_int(row.get("advancing"))
        declining = _safe_int(row.get("declining"))
        ratio = None
        if declining > 0:
            ratio = round(advancing / declining, 4)
        normalized.append(
            MarketBreadthPoint(
                market=market,
                advancing=advancing,
                declining=declining,
                unchanged=_safe_int(row.get("unchanged")),
                average_change_pct=_safe_float(row.get("average_change_pct")),
                source=str(row.get("source") or "").strip(),
                advance_decline_ratio=ratio,
            )
        )
    return normalized


def build_market_context_snapshot(
    *,
    captured_at: str,
    reference_date: str,
    provider_status: dict[str, str] | None = None,
    indices: list[dict[str, Any]] | None = None,
    fx: list[dict[str, Any]] | None = None,
    breadth: list[dict[str, Any]] | None = None,
) -> MarketContextSnapshot:
    return MarketContextSnapshot(
        captured_at=str(captured_at or "").strip(),
        reference_date=str(reference_date or "").strip(),
        provider_status={str(key): str(value) for key, value in dict(provider_status or {}).items()},
        indices=_normalize_series_rows(indices),
        fx=_normalize_series_rows(fx),
        breadth=_normalize_breadth_rows(breadth),
    )


def market_context_snapshot_to_dict(snapshot: MarketContextSnapshot) -> dict[str, Any]:
    return {
        "captured_at": snapshot.captured_at,
        "reference_date": snapshot.reference_date,
        "provider_status": dict(snapshot.provider_status),
        "indices": [
            {
                "symbol": item.symbol,
                "name": item.name,
                "close": item.close,
                "change_pct": item.change_pct,
                "source": item.source,
            }
            for item in snapshot.indices
        ],
        "fx": [
            {
                "symbol": item.symbol,
                "name": item.name,
                "close": item.close,
                "change_pct": item.change_pct,
                "source": item.source,
            }
            for item in snapshot.fx
        ],
        "breadth": [
            {
                "market": item.market,
                "advancing": item.advancing,
                "declining": item.declining,
                "unchanged": item.unchanged,
                "average_change_pct": item.average_change_pct,
                "advance_decline_ratio": item.advance_decline_ratio,
                "source": item.source,
            }
            for item in snapshot.breadth
        ],
    }


def _summarize_internal_context(snapshot: RecommendationSnapshot) -> tuple[dict[str, Any], str, list[dict[str, Any]]]:
    items = list(snapshot.items or [])
    if not items:
        return (
            {
                "candidate_count": 0,
                "average_context_weakening_score": 0.0,
                "high_context_count": 0,
                "max_context_weakening_score": 0.0,
            },
            "mixed",
            [],
        )

    scores = [float(getattr(item, "context_weakening_score", 0.0) or 0.0) for item in items]
    average_score = round(sum(scores) / len(scores), 4)
    high_context_count = sum(1 for score in scores if score >= 60.0)
    max_score = round(max(scores), 4)

    by_group: dict[str, dict[str, float]] = {}
    for item in items:
        group_key = str(getattr(item, "group_key", "") or "").strip() or "unknown"
        bucket = by_group.setdefault(
            group_key,
            {
                "count": 0.0,
                "context_total": 0.0,
                "leader_total": 0.0,
                "breadth_total": 0.0,
                "market_total": 0.0,
            },
        )
        bucket["count"] += 1.0
        bucket["context_total"] += float(getattr(item, "context_weakening_score", 0.0) or 0.0)
        bucket["leader_total"] += float(getattr(item, "group_leader_weakness_score", 0.0) or 0.0)
        bucket["breadth_total"] += float(getattr(item, "group_breadth_weakness_score", 0.0) or 0.0)
        bucket["market_total"] += float(getattr(item, "market_risk_off_score", 0.0) or 0.0)

    top_group_pressure: list[dict[str, Any]] = []
    for group_key, bucket in by_group.items():
        count = max(1.0, bucket["count"])
        top_group_pressure.append(
            {
                "group_key": group_key,
                "candidate_count": int(count),
                "average_context_weakening_score": round(bucket["context_total"] / count, 4),
                "average_group_leader_weakness_score": round(bucket["leader_total"] / count, 4),
                "average_group_breadth_weakness_score": round(bucket["breadth_total"] / count, 4),
                "average_market_risk_off_score": round(bucket["market_total"] / count, 4),
            }
        )
    top_group_pressure.sort(
        key=lambda item: (
            float(item["average_context_weakening_score"]),
            float(item["average_group_leader_weakness_score"]),
            float(item["average_group_breadth_weakness_score"]),
        ),
        reverse=True,
    )

    tone = "mixed"
    if average_score >= 55.0 or high_context_count >= max(1, len(items) // 2 + len(items) % 2):
        tone = "elevated"
    elif average_score <= 25.0 and high_context_count == 0:
        tone = "calm"

    return (
        {
            "candidate_count": len(items),
            "average_context_weakening_score": average_score,
            "high_context_count": high_context_count,
            "max_context_weakening_score": max_score,
        },
        tone,
        top_group_pressure[:5],
    )


def _summarize_external_context(snapshot: MarketContextSnapshot) -> tuple[dict[str, Any], str]:
    negative_indices = sum(1 for item in snapshot.indices if item.change_pct is not None and item.change_pct <= -0.7)
    positive_indices = sum(1 for item in snapshot.indices if item.change_pct is not None and item.change_pct >= 0.7)
    breadth_weak_count = sum(
        1
        for item in snapshot.breadth
        if item.advance_decline_ratio is not None and item.advance_decline_ratio < 0.85
    )
    breadth_strong_count = sum(
        1
        for item in snapshot.breadth
        if item.advance_decline_ratio is not None and item.advance_decline_ratio > 1.15
    )
    usdkrw_change = next(
        (
            item.change_pct
            for item in snapshot.fx
            if str(item.symbol).upper() == "USD/KRW"
        ),
        None,
    )
    fx_risk_off = usdkrw_change is not None and usdkrw_change >= 0.3
    fx_supportive = usdkrw_change is not None and usdkrw_change <= -0.3

    tone = "mixed"
    if negative_indices >= 2 or breadth_weak_count >= 2 or (breadth_weak_count >= 1 and fx_risk_off):
        tone = "risk_off"
    elif positive_indices >= 2 or breadth_strong_count >= 2 or (breadth_strong_count >= 1 and fx_supportive):
        tone = "risk_on"

    return (
        {
            "negative_index_count": negative_indices,
            "positive_index_count": positive_indices,
            "breadth_weak_count": breadth_weak_count,
            "breadth_strong_count": breadth_strong_count,
            "usdkrw_change_pct": usdkrw_change,
            "fx_risk_off": fx_risk_off,
        },
        tone,
    )


def build_market_context_alignment_review(
    *,
    recommendation_snapshot: RecommendationSnapshot,
    market_context_snapshot: MarketContextSnapshot,
    generated_at: str,
) -> MarketContextAlignmentReview:
    external_summary, external_tone = _summarize_external_context(market_context_snapshot)
    internal_summary, internal_tone, top_group_pressure = _summarize_internal_context(recommendation_snapshot)

    alignment_verdict = "mixed"
    if external_tone == "risk_off" and internal_tone == "elevated":
        alignment_verdict = "aligned"
    elif external_tone == "risk_on" and internal_tone == "calm":
        alignment_verdict = "aligned"
    elif external_tone in {"risk_off", "risk_on"} and internal_tone in {"calm", "elevated"}:
        alignment_verdict = "diverged"

    warnings: list[str] = []
    for provider, status in market_context_snapshot.provider_status.items():
        if status != "ok":
            warnings.append(f"{provider}:{status}")
    if not market_context_snapshot.breadth:
        warnings.append("breadth_unavailable")
    if not market_context_snapshot.indices:
        warnings.append("index_context_unavailable")

    return MarketContextAlignmentReview(
        generated_at=str(generated_at or "").strip(),
        snapshot_scanned_at=str(getattr(recommendation_snapshot, "scanned_at", "") or "").strip(),
        reference_date=market_context_snapshot.reference_date,
        provider_status=dict(market_context_snapshot.provider_status),
        external_market_tone=external_tone,
        internal_context_tone=internal_tone,
        alignment_verdict=alignment_verdict,
        external_summary=external_summary,
        internal_summary=internal_summary,
        top_group_pressure=top_group_pressure,
        warnings=warnings,
    )


def market_context_alignment_review_to_dict(review: MarketContextAlignmentReview) -> dict[str, Any]:
    return {
        "generated_at": review.generated_at,
        "snapshot_scanned_at": review.snapshot_scanned_at,
        "reference_date": review.reference_date,
        "provider_status": dict(review.provider_status),
        "external_market_tone": review.external_market_tone,
        "internal_context_tone": review.internal_context_tone,
        "alignment_verdict": review.alignment_verdict,
        "external_summary": dict(review.external_summary),
        "internal_summary": dict(review.internal_summary),
        "top_group_pressure": [dict(item) for item in review.top_group_pressure],
        "warnings": list(review.warnings),
        "research_only": review.research_only,
        "paper_only": review.paper_only,
        "order_enabled": review.order_enabled,
        "autotrade_eligible": review.autotrade_eligible,
        "live_trading_approved": review.live_trading_approved,
    }
