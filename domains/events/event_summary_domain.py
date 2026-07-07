from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Iterable

from .event_classifier_domain import classify_raw_item
from .event_rules_domain import EVENT_TEMPLATES

_ACTIONABLE_EVENT_TYPES = {
    "convertible",
    "dilution",
    "earnings_cut",
    "legal_issue",
    "operations_issue",
}
_NOISE_EVENT_TYPES = {
    "market_notice",
    "ownership_report",
    "sustainability_report",
}


def summary_line(event_type: str) -> str:
    return EVENT_TEMPLATES.get(event_type, EVENT_TEMPLATES["other"])


def _event_timestamp(value: Any) -> float:
    text = str(value or "").strip()
    if not text:
        return 0.0
    try:
        if len(text) == 8 and text.isdigit():
            return datetime.strptime(text, "%Y%m%d").replace(tzinfo=timezone.utc).timestamp()
        return datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0.0


def event_sort_key(item: dict[str, Any]) -> tuple[int, float]:
    try:
        severity = int(item.get("severity") or 0)
    except (TypeError, ValueError):
        severity = 0
    return (severity, _event_timestamp(item.get("published_at")))


def event_signal_level(event_type: Any, severity: Any) -> str:
    normalized_type = str(event_type or "").strip()
    try:
        score = int(severity or 0)
    except (TypeError, ValueError):
        score = 0
    if normalized_type in _NOISE_EVENT_TYPES:
        return "noise"
    if normalized_type in _ACTIONABLE_EVENT_TYPES and score >= 70:
        return "actionable"
    if score >= 40:
        return "context"
    return "noise"


def build_event_items(*, code: str, name: str, group_key: str | None = None, disclosure_items: Iterable[dict[str, Any]] | None = None, news_items: Iterable[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []

    for raw in disclosure_items or []:
        item = classify_raw_item(
            code=code,
            name=name,
            group_key=group_key,
            source="disclosure",
            title=str(raw.get("title") or raw.get("report_nm") or ""),
            summary_source=str(raw.get("summary") or raw.get("body") or ""),
            published_at=raw.get("published_at") or raw.get("rcept_dt"),
        )
        item["summary"] = summary_line(item["event_type"])
        item["signal_level"] = event_signal_level(item.get("event_type"), item.get("severity"))
        out.append(item)

    for raw in news_items or []:
        item = classify_raw_item(
            code=code,
            name=name,
            group_key=group_key,
            source="news",
            title=str(raw.get("title") or ""),
            summary_source=str(raw.get("description") or raw.get("summary") or ""),
            published_at=raw.get("published_at") or raw.get("pubDate"),
        )
        item["summary"] = summary_line(item["event_type"])
        item["signal_level"] = event_signal_level(item.get("event_type"), item.get("severity"))
        out.append(item)

    out.sort(key=event_sort_key, reverse=True)
    return out


def _dedupe(values: Iterable[str], limit: int = 4) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for value in values:
        text = str(value or "").strip()
        if not text or text in seen:
            continue
        seen.add(text)
        out.append(text)
        if len(out) >= limit:
            break
    return out


def build_stock_event_payload(*, code: str, name: str, group_key: str | None = None, disclosure_items: Iterable[dict[str, Any]] | None = None, news_items: Iterable[dict[str, Any]] | None = None) -> dict[str, Any]:
    items = build_event_items(
        code=code,
        name=name,
        group_key=group_key,
        disclosure_items=disclosure_items,
        news_items=news_items,
    )

    direct_events = [x for x in items if x["scope"] == "direct"]
    sector_events = [x for x in items if x["scope"] == "sector"]
    macro_events = [x for x in items if x["scope"] == "macro"]

    risk_tags = _dedupe(x.get("tag") for x in items if x.get("direction") == "negative")
    catalyst_tags = _dedupe(x.get("tag") for x in items if x.get("direction") == "positive")

    top_event = items[0] if items else None
    return {
        "code": code,
        "name": name,
        "last_updated_at": top_event.get("published_at") if top_event else None,
        "last_event_summary": top_event.get("summary") if top_event else "",
        "event_direction": top_event.get("direction") if top_event else None,
        "event_severity": top_event.get("severity") if top_event else None,
        "event_signal_level": top_event.get("signal_level") if top_event else None,
        "direct_events": direct_events,
        "sector_events": sector_events,
        "macro_events": macro_events,
        "top_risks": risk_tags,
        "top_catalysts": catalyst_tags,
        "total_events": len(items),
    }


def attach_event_summary_to_watchlist_entry(entry: dict[str, Any], payload: dict[str, Any]) -> dict[str, Any]:
    entry.update({
        "last_event_summary": payload.get("last_event_summary", ""),
        "event_direction": payload.get("event_direction"),
        "event_severity": payload.get("event_severity"),
        "event_signal_level": payload.get("event_signal_level"),
        "event_updated_at": payload.get("last_updated_at"),
        "top_risks": payload.get("top_risks", []),
        "top_catalysts": payload.get("top_catalysts", []),
    })
    return entry
