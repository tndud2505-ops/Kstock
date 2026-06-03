from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
from typing import Any

from domains.events.ai4finance_upstream_domain import (
    build_ai4finance_vendor_snapshot,
    build_stock_ai_upstream_payload,
)

DEFAULT_RESEARCH_LAB_REFETCH_SECONDS = 120
DEFAULT_STOCK_EVENT_CACHE_MAX_AGE_MINUTES = 30
STOCK_EVENT_ROUTE_MAX_AGE_MINUTES_CAP = 1440


def _now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _coerce_items(payload: dict[str, Any], key: str) -> list[dict[str, Any]]:
    raw = payload.get(key) or []
    return [item for item in raw if isinstance(item, dict)]


def _dedupe(values: list[str], limit: int = 6) -> list[str]:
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


def _freshness_status(last_updated_at: str | None, total_events: int) -> str:
    if total_events <= 0:
        return "no_event_data"
    if not last_updated_at:
        return "undated"
    try:
        event_at = datetime.fromisoformat(last_updated_at.replace("Z", "+00:00"))
    except ValueError:
        return "undated"
    age_hours = (datetime.now(event_at.tzinfo or timezone.utc) - event_at).total_seconds() / 3600
    if age_hours <= 6:
        return "fresh"
    if age_hours <= 30:
        return "aging"
    return "stale"


def _event_regime(*, total_events: int, positive_count: int, negative_count: int, direct_count: int) -> str:
    if total_events <= 0:
        return "quiet"
    if negative_count > positive_count:
        return "caution"
    if positive_count > 0 and direct_count > 0:
        return "supportive"
    return "mixed"


def _build_upstream_summary(*, source_mix: list[str], shared_state: dict[str, Any] | None = None) -> dict[str, Any]:
    if shared_state and isinstance(shared_state.get("upstream_snapshot"), dict):
        snapshot = shared_state["upstream_snapshot"]
        finnlp = snapshot.get("finnlp", {})
        fingpt = snapshot.get("fingpt", {})
        return {
            "vendor_root": snapshot.get("vendor_root"),
            "finnlp": {
                "available": bool(finnlp.get("available")),
                "repo": finnlp.get("repo"),
                "commit_short": finnlp.get("commit_short"),
                "news_collector_count": int(finnlp.get("news_collector_count", 0)),
                "announcement_collector_count": int(finnlp.get("announcement_collector_count", 0)),
                "source_mix": source_mix,
                "suggested_collectors": list(finnlp.get("news_collectors") or [])[:3],
            },
            "fingpt": {
                "available": bool(fingpt.get("available")),
                "repo": fingpt.get("repo"),
                "commit_short": fingpt.get("commit_short"),
                "benchmark_task_count": int(fingpt.get("benchmark_task_count", 0)),
                "prompt_templates": list(fingpt.get("sentiment_templates") or [])[:3],
            },
        }
    return build_stock_ai_upstream_payload(source_mix=source_mix)


def _coerce_int(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def _coerce_float(value: Any) -> float | None:
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def _normalize_issuer_clear_topic_breakdown(raw: Any) -> dict[str, dict[str, int]]:
    if not isinstance(raw, dict):
        return {}
    return {
        str(key): {
            "visible": _coerce_int((value or {}).get("visible")),
            "exact_code": _coerce_int((value or {}).get("exact_code")),
            "alias_match": _coerce_int((value or {}).get("alias_match")),
            "still_review": _coerce_int((value or {}).get("still_review")),
        }
        for key, value in raw.items()
        if str(key).strip() and isinstance(value, dict)
    }


def _normalize_issuer_clear_fast_path_pending_topic_breakdown(raw: Any) -> dict[str, dict[str, int]]:
    if not isinstance(raw, dict):
        return {}
    return {
        str(key): {
            "exact_code": _coerce_int((value or {}).get("exact_code")),
            "alias_match": _coerce_int((value or {}).get("alias_match")),
            "total": _coerce_int((value or {}).get("total")),
        }
        for key, value in raw.items()
        if str(key).strip() and isinstance(value, dict)
    }


def _normalize_issuer_clear_fast_path_confirmed_topic_breakdown(raw: Any) -> dict[str, dict[str, int]]:
    if not isinstance(raw, dict):
        return {}
    return {
        str(key): {
            "exact_code": _coerce_int((value or {}).get("exact_code")),
            "alias_match": _coerce_int((value or {}).get("alias_match")),
            "total": _coerce_int((value or {}).get("total")),
        }
        for key, value in raw.items()
        if str(key).strip() and isinstance(value, dict)
    }


def _normalize_source_readiness(raw: Any) -> dict[str, dict[str, Any]]:
    if not isinstance(raw, dict):
        return {}
    rows: dict[str, dict[str, Any]] = {}
    for key, value in raw.items():
        if not str(key).strip() or not isinstance(value, dict):
            continue
        rows[str(key)] = {
            "source_name": str(value.get("source_name") or key).strip() or str(key),
            "topic_key": str(value.get("topic_key") or "").strip() or None,
            "enabled": bool(value.get("enabled")),
            "status": str(value.get("status") or "").strip() or ("ready" if bool(value.get("enabled")) else "unknown"),
            "message": str(value.get("message") or "").strip(),
        }
    return rows


def _delta_issuer_clear_topic_breakdown(
    first: dict[str, dict[str, int]] | None,
    latest: dict[str, dict[str, int]] | None,
) -> dict[str, dict[str, int]]:
    first_rows = first or {}
    latest_rows = latest or {}
    topic_keys = sorted(set(first_rows.keys()) | set(latest_rows.keys()))
    return {
        key: {
            "visible": _coerce_int((latest_rows.get(key) or {}).get("visible")) - _coerce_int((first_rows.get(key) or {}).get("visible")),
            "exact_code": _coerce_int((latest_rows.get(key) or {}).get("exact_code")) - _coerce_int((first_rows.get(key) or {}).get("exact_code")),
            "alias_match": _coerce_int((latest_rows.get(key) or {}).get("alias_match")) - _coerce_int((first_rows.get(key) or {}).get("alias_match")),
            "still_review": _coerce_int((latest_rows.get(key) or {}).get("still_review")) - _coerce_int((first_rows.get(key) or {}).get("still_review")),
        }
        for key in topic_keys
    }


def _delta_issuer_clear_fast_path_confirmed_topic_breakdown(
    first: dict[str, dict[str, int]] | None,
    latest: dict[str, dict[str, int]] | None,
) -> dict[str, dict[str, int]]:
    first_rows = first or {}
    latest_rows = latest or {}
    topic_keys = sorted(set(first_rows.keys()) | set(latest_rows.keys()))
    return {
        key: {
            "exact_code": _coerce_int((latest_rows.get(key) or {}).get("exact_code")) - _coerce_int((first_rows.get(key) or {}).get("exact_code")),
            "alias_match": _coerce_int((latest_rows.get(key) or {}).get("alias_match")) - _coerce_int((first_rows.get(key) or {}).get("alias_match")),
            "total": _coerce_int((latest_rows.get(key) or {}).get("total")) - _coerce_int((first_rows.get(key) or {}).get("total")),
        }
        for key in topic_keys
    }


def _normalize_issuer_clear_trend_section(raw: dict[str, Any] | None) -> dict[str, Any]:
    section = raw if isinstance(raw, dict) else {}
    return {
        "issuer_clear_visible_count": _coerce_int(section.get("issuer_clear_visible_count")),
        "issuer_clear_exact_code_count": _coerce_int(section.get("issuer_clear_exact_code_count")),
        "issuer_clear_alias_match_count": _coerce_int(section.get("issuer_clear_alias_match_count")),
        "issuer_clear_fast_path_confirmed_count": _coerce_int(section.get("issuer_clear_fast_path_confirmed_count")),
        "issuer_clear_fast_path_confirmed_exact_count": _coerce_int(section.get("issuer_clear_fast_path_confirmed_exact_count")),
        "issuer_clear_fast_path_confirmed_alias_count": _coerce_int(section.get("issuer_clear_fast_path_confirmed_alias_count")),
        "issuer_clear_fast_path_confirmed_topic_breakdown": _normalize_issuer_clear_fast_path_confirmed_topic_breakdown(
            section.get("issuer_clear_fast_path_confirmed_topic_breakdown")
        ),
        "issuer_clear_still_review_count": _coerce_int(section.get("issuer_clear_still_review_count")),
        "generic_official_count": _coerce_int(section.get("generic_official_count")),
        "issuer_clear_bridge_rate": _coerce_float(section.get("issuer_clear_bridge_rate")),
        "issuer_clear_topic_breakdown": _normalize_issuer_clear_topic_breakdown(section.get("issuer_clear_topic_breakdown")),
    }


def _normalize_issuer_clear_collect_summary(raw: dict[str, Any] | None) -> dict[str, Any] | None:
    section = raw if isinstance(raw, dict) else None
    if not section:
        return None
    return {
        "captured_at": section.get("captured_at"),
        "collector_mode": str(section.get("collector_mode") or "").strip() or "rule_based",
        "collected_count": _coerce_int(section.get("collected_count")),
        "classified_count": _coerce_int(section.get("classified_count")),
        "issuer_clear_visible_count": _coerce_int(section.get("issuer_clear_visible_count")),
        "issuer_clear_exact_code_count": _coerce_int(section.get("issuer_clear_exact_code_count")),
        "issuer_clear_alias_match_count": _coerce_int(section.get("issuer_clear_alias_match_count")),
        "issuer_clear_fast_path_pending_count": _coerce_int(section.get("issuer_clear_fast_path_pending_count")),
        "issuer_clear_fast_path_pending_exact_count": _coerce_int(section.get("issuer_clear_fast_path_pending_exact_count")),
        "issuer_clear_fast_path_pending_alias_count": _coerce_int(section.get("issuer_clear_fast_path_pending_alias_count")),
        "issuer_clear_fast_path_pending_topic_breakdown": _normalize_issuer_clear_fast_path_pending_topic_breakdown(
            section.get("issuer_clear_fast_path_pending_topic_breakdown")
        ),
        "issuer_clear_fast_path_confirmed_count": _coerce_int(section.get("issuer_clear_fast_path_confirmed_count")),
        "issuer_clear_fast_path_confirmed_exact_count": _coerce_int(section.get("issuer_clear_fast_path_confirmed_exact_count")),
        "issuer_clear_fast_path_confirmed_alias_count": _coerce_int(section.get("issuer_clear_fast_path_confirmed_alias_count")),
        "issuer_clear_fast_path_confirmed_topic_breakdown": _normalize_issuer_clear_fast_path_confirmed_topic_breakdown(
            section.get("issuer_clear_fast_path_confirmed_topic_breakdown")
        ),
        "issuer_clear_still_review_count": _coerce_int(section.get("issuer_clear_still_review_count")),
        "generic_official_count": _coerce_int(section.get("generic_official_count")),
        "issuer_clear_bridge_rate": _coerce_float(section.get("issuer_clear_bridge_rate")),
        "mapping_method_counts": {
            str(key): _coerce_int(value)
            for key, value in (section.get("mapping_method_counts") or {}).items()
            if str(key).strip()
        }
        if isinstance(section.get("mapping_method_counts"), dict)
        else {},
        "source_counts": {
            str(key): _coerce_int(value)
            for key, value in (section.get("source_counts") or {}).items()
            if str(key).strip()
        }
        if isinstance(section.get("source_counts"), dict)
        else {},
        "issuer_clear_topic_breakdown": _normalize_issuer_clear_topic_breakdown(section.get("issuer_clear_topic_breakdown")),
        "source_readiness": _normalize_source_readiness(section.get("source_readiness")),
    }


def _normalize_mapping_audit_action_summary(raw: dict[str, Any] | None) -> dict[str, Any] | None:
    section = raw if isinstance(raw, dict) else None
    if not section:
        return None
    fast_path_focus = section.get("fast_path_audit_focus") if isinstance(section.get("fast_path_audit_focus"), dict) else None
    best_ready_now = section.get("best_ready_now_lever") if isinstance(section.get("best_ready_now_lever"), dict) else None
    best_taxonomy = section.get("best_taxonomy_reducer") if isinstance(section.get("best_taxonomy_reducer"), dict) else None
    best_audited = section.get("best_audited_gain_lever") if isinstance(section.get("best_audited_gain_lever"), dict) else None
    lane_statuses = [
        {
            "topic_key": str(row.get("topic_key") or "").strip(),
            "topic_label": str(row.get("topic_label") or "").strip(),
            "status": str(row.get("status") or "").strip(),
            "visible_count": _coerce_int(row.get("visible_count")),
            "exact_count": _coerce_int(row.get("exact_count")),
            "alias_count": _coerce_int(row.get("alias_count")),
            "review_count": _coerce_int(row.get("review_count")),
            "pending_count": _coerce_int(row.get("pending_count")),
            "confirmed_count": _coerce_int(row.get("confirmed_count")),
            "source_name": str(row.get("source_name") or "").strip() or None,
            "source_status": str(row.get("source_status") or "").strip() or None,
            "reason": str(row.get("reason") or "").strip() or None,
            "next_step": str(row.get("next_step") or "").strip() or None,
        }
        for row in (section.get("lane_statuses") or [])
        if isinstance(row, dict) and str(row.get("topic_key") or "").strip()
    ]
    return {
        "current_focus": str(section.get("current_focus") or "").strip(),
        "current_focus_reason": str(section.get("current_focus_reason") or "").strip(),
        "intake_focus": str(section.get("intake_focus") or "").strip() or None,
        "intake_focus_label": str(section.get("intake_focus_label") or "").strip() or None,
        "intake_reason": str(section.get("intake_reason") or "").strip() or None,
        "intake_blocker_label": str(section.get("intake_blocker_label") or "").strip() or None,
        "intake_next_step": str(section.get("intake_next_step") or "").strip() or None,
        "next_workbench_label": str(section.get("next_workbench_label") or "").strip() or None,
        "next_workbench_scope": str(section.get("next_workbench_scope") or "").strip() or None,
        "next_workbench_surface_label": str(section.get("next_workbench_surface_label") or "").strip() or None,
        "next_workbench_route": str(section.get("next_workbench_route") or "").strip() or None,
        "external_gate_key": str(section.get("external_gate_key") or "").strip() or None,
        "external_gate_status": str(section.get("external_gate_status") or "").strip() or None,
        "external_gate_label": str(section.get("external_gate_label") or "").strip() or None,
        "external_gate_reason": str(section.get("external_gate_reason") or "").strip() or None,
        "external_gate_next_step": str(section.get("external_gate_next_step") or "").strip() or None,
        "lane_statuses": lane_statuses,
        "fast_path_audit_focus": {
            "topic_key": str(fast_path_focus.get("topic_key") or "").strip(),
            "pending_count": _coerce_int(fast_path_focus.get("pending_count")),
            "exact_count": _coerce_int(fast_path_focus.get("exact_count")),
            "alias_count": _coerce_int(fast_path_focus.get("alias_count")),
        }
        if fast_path_focus
        else None,
        "fast_path_audit_reason": str(section.get("fast_path_audit_reason") or "").strip() or None,
        "best_ready_now_lever": {
            "suggestion_type": str(best_ready_now.get("suggestion_type") or "").strip(),
            "apply_count": _coerce_int(best_ready_now.get("apply_count")),
            "ready_now_delta_sum": _coerce_int(best_ready_now.get("ready_now_delta_sum"))
            if best_ready_now.get("ready_now_delta_sum") is not None
            else None,
        }
        if best_ready_now
        else None,
        "best_taxonomy_reducer": {
            "suggestion_type": str(best_taxonomy.get("suggestion_type") or "").strip(),
            "apply_count": _coerce_int(best_taxonomy.get("apply_count")),
            "blocked_taxonomy_delta_sum": _coerce_int(best_taxonomy.get("blocked_taxonomy_delta_sum"))
            if best_taxonomy.get("blocked_taxonomy_delta_sum") is not None
            else None,
        }
        if best_taxonomy
        else None,
        "best_audited_gain_lever": {
            "suggestion_type": str(best_audited.get("suggestion_type") or "").strip(),
            "apply_count": _coerce_int(best_audited.get("apply_count")),
            "audited_match_rate_delta_avg": _coerce_float(best_audited.get("audited_match_rate_delta_avg")),
        }
        if best_audited
        else None,
    }


def _build_issuer_clear_trend_summary(shared_state: dict[str, Any] | None = None) -> dict[str, Any] | None:
    shared = shared_state if isinstance(shared_state, dict) else {}
    queue_payload = shared.get("issue_queue") if isinstance(shared.get("issue_queue"), dict) else {}
    raw_trend = queue_payload.get("mapping_audit_trend_summary")
    if isinstance(raw_trend, dict):
        return {
            "checkpoint_count": _coerce_int(raw_trend.get("checkpoint_count")),
            "first_snapshot_at": raw_trend.get("first_snapshot_at"),
            "latest_snapshot_at": raw_trend.get("latest_snapshot_at"),
            "first": _normalize_issuer_clear_trend_section(raw_trend.get("first")),
            "latest": _normalize_issuer_clear_trend_section(raw_trend.get("latest")),
            "delta": _normalize_issuer_clear_trend_section(raw_trend.get("delta")),
        }

    history = queue_payload.get("mapping_audit_history")
    if not isinstance(history, list):
        history = shared.get("mapping_audit_history")
    timeline = [row for row in (history or []) if isinstance(row, dict)]
    if not timeline:
        return None
    first = timeline[0]
    latest = timeline[-1]
    first_section = _normalize_issuer_clear_trend_section(first)
    latest_section = _normalize_issuer_clear_trend_section(latest)
    first_rate = first_section["issuer_clear_bridge_rate"]
    latest_rate = latest_section["issuer_clear_bridge_rate"]
    delta_topic_breakdown = _delta_issuer_clear_topic_breakdown(
        first_section.get("issuer_clear_topic_breakdown"),
        latest_section.get("issuer_clear_topic_breakdown"),
    )
    delta_fast_path_confirmed_topic_breakdown = _delta_issuer_clear_fast_path_confirmed_topic_breakdown(
        first_section.get("issuer_clear_fast_path_confirmed_topic_breakdown"),
        latest_section.get("issuer_clear_fast_path_confirmed_topic_breakdown"),
    )
    return {
        "checkpoint_count": len(timeline),
        "first_snapshot_at": first.get("captured_at"),
        "latest_snapshot_at": latest.get("captured_at"),
        "first": first_section,
        "latest": latest_section,
        "delta": {
            "issuer_clear_visible_count": latest_section["issuer_clear_visible_count"] - first_section["issuer_clear_visible_count"],
            "issuer_clear_exact_code_count": latest_section["issuer_clear_exact_code_count"] - first_section["issuer_clear_exact_code_count"],
            "issuer_clear_alias_match_count": latest_section["issuer_clear_alias_match_count"] - first_section["issuer_clear_alias_match_count"],
            "issuer_clear_fast_path_confirmed_count": latest_section["issuer_clear_fast_path_confirmed_count"] - first_section["issuer_clear_fast_path_confirmed_count"],
            "issuer_clear_fast_path_confirmed_exact_count": latest_section["issuer_clear_fast_path_confirmed_exact_count"] - first_section["issuer_clear_fast_path_confirmed_exact_count"],
            "issuer_clear_fast_path_confirmed_alias_count": latest_section["issuer_clear_fast_path_confirmed_alias_count"] - first_section["issuer_clear_fast_path_confirmed_alias_count"],
            "issuer_clear_fast_path_confirmed_topic_breakdown": delta_fast_path_confirmed_topic_breakdown,
            "issuer_clear_still_review_count": latest_section["issuer_clear_still_review_count"] - first_section["issuer_clear_still_review_count"],
            "generic_official_count": latest_section["generic_official_count"] - first_section["generic_official_count"],
            "issuer_clear_bridge_rate": round(latest_rate - first_rate, 3)
            if isinstance(first_rate, float) and isinstance(latest_rate, float)
            else None,
            "issuer_clear_topic_breakdown": delta_topic_breakdown,
        },
    }


def build_stock_ai_intel_payload(
    event_payload: dict[str, Any] | None,
    *,
    shared_state: dict[str, Any] | None = None,
) -> dict[str, Any]:
    payload = dict(event_payload or {})
    code = str(payload.get("code") or "").upper()
    name = str(payload.get("name") or code).strip() or code
    direct_events = _coerce_items(payload, "direct_events")
    sector_events = _coerce_items(payload, "sector_events")
    macro_events = _coerce_items(payload, "macro_events")
    all_events = [*direct_events, *sector_events, *macro_events]
    total_events = int(payload.get("total_events") or len(all_events) or 0)

    directions = Counter(str(item.get("direction") or "neutral").strip().lower() for item in all_events)
    positive_count = int(directions.get("positive", 0))
    negative_count = int(directions.get("negative", 0))
    neutral_count = max(0, total_events - positive_count - negative_count)
    source_counts = Counter(str(item.get("source") or "unknown").strip().lower() for item in all_events)
    top_catalysts = [str(item) for item in (payload.get("top_catalysts") or [])]
    top_risks = [str(item) for item in (payload.get("top_risks") or [])]
    event_tags = _dedupe([str(item.get("tag") or "") for item in all_events], limit=6)
    freshness_status = _freshness_status(str(payload.get("last_updated_at") or "") or None, total_events)
    regime = _event_regime(
        total_events=total_events,
        positive_count=positive_count,
        negative_count=negative_count,
        direct_count=len(direct_events),
    )

    if payload.get("last_event_summary"):
        headline = f"{name}: {payload['last_event_summary']}"
    elif top_catalysts:
        headline = f"{name}: catalyst focus on {top_catalysts[0]}"
    elif top_risks:
        headline = f"{name}: risk focus on {top_risks[0]}"
    else:
        headline = f"{name}: event coverage is thin"

    if regime == "supportive":
        summary = (
            f"Direct events {len(direct_events)} and positive signals {positive_count} are supportive, "
            "but this layer remains watch-only operator context."
        )
        operator_note = "Keep price structure, execution timing, and runtime gates as the authority."
        stance = "watch_supportive"
    elif regime == "caution":
        summary = (
            f"Negative signals {negative_count} outweigh positive signals {positive_count}. "
            "Use this as risk-first context, not as an order trigger."
        )
        operator_note = "Verify source quality and direct-event relevance before acting on the caution label."
        stance = "watch_risk_first"
    elif regime == "mixed":
        summary = "Signals are mixed. Prefer the existing trade plan and CTX gate over the event overlay."
        operator_note = "Treat sector and macro context as explanation support only."
        stance = "watch_mixed"
    else:
        summary = "Event coverage is limited. Prefer price and execution evidence over the AI overlay."
        operator_note = "No-event or undated-event states should never unblock an order path."
        stance = "watch_quiet"

    bullets = _dedupe(
        [
            f"Direct {len(direct_events)} / sector {len(sector_events)} / macro {len(macro_events)} events",
            f"Positive {positive_count} / negative {negative_count} / neutral {neutral_count}",
            f"Top catalysts: {', '.join(top_catalysts[:2])}" if top_catalysts else "",
            f"Top risks: {', '.join(top_risks[:2])}" if top_risks else "",
            f"Key tags: {', '.join(event_tags[:3])}" if event_tags else "",
        ],
        limit=5,
    )

    return {
        "code": code,
        "name": name,
        "generated_at": _now_iso(),
        "watch_only": True,
        "order_link_allowed": False,
        "upstream": _build_upstream_summary(source_mix=sorted(source_counts.keys()), shared_state=shared_state),
        "nlp": {
            "event_regime": regime,
            "freshness_status": freshness_status,
            "total_events": total_events,
            "direct_count": len(direct_events),
            "sector_count": len(sector_events),
            "macro_count": len(macro_events),
            "positive_count": positive_count,
            "negative_count": negative_count,
            "neutral_count": neutral_count,
            "source_mix": sorted(source_counts.keys()),
            "top_catalysts": top_catalysts[:3],
            "top_risks": top_risks[:3],
            "key_tags": event_tags[:5],
        },
        "gpt": {
            "headline": headline,
            "summary": summary,
            "operator_note": operator_note,
            "bullets": bullets,
            "stance": stance,
            "watch_only": True,
            "order_link_allowed": False,
            "updated_at": payload.get("last_updated_at"),
        },
    }


def build_research_lab_summary(
    *,
    snapshot_meta: dict[str, Any] | None = None,
    event_cache_count: int = 0,
    candidate_count: int | None = None,
    shared_state: dict[str, Any] | None = None,
) -> dict[str, Any]:
    meta = dict(snapshot_meta or {})
    queue_payload = (shared_state or {}).get("issue_queue") if isinstance((shared_state or {}).get("issue_queue"), dict) else {}
    shared_candidates = (shared_state or {}).get("candidates") or []
    normalized_research_items = list((shared_state or {}).get("normalized_research_items") or [])
    safe_candidate_count = int(candidate_count if candidate_count is not None else len(shared_candidates))
    vendor_snapshot = (
        shared_state.get("upstream_snapshot")
        if shared_state and isinstance(shared_state.get("upstream_snapshot"), dict)
        else build_ai4finance_vendor_snapshot()
    )
    finnlp = vendor_snapshot.get("finnlp", {})
    fingpt = vendor_snapshot.get("fingpt", {})
    finrl = vendor_snapshot.get("finrl", {})
    effective_event_cache_count = int((shared_state or {}).get("event_cache_count") or event_cache_count or 0)
    total_event_cache_count = int((shared_state or {}).get("event_cache_total_count") or 0)
    recent_event_cache_window_minutes = int((shared_state or {}).get("event_cache_recent_window_minutes") or DEFAULT_STOCK_EVENT_CACHE_MAX_AGE_MINUTES)
    normalized_item_count = int((shared_state or {}).get("normalized_item_count") or 0)
    issue_queue_count = int((shared_state or {}).get("issue_queue_count") or 0)
    evidence_item_count = int((shared_state or {}).get("evidence_item_count") or 0)
    recent_research_items = sorted(
        [item for item in normalized_research_items if isinstance(item, dict)],
        key=lambda item: str(item.get("published_at") or ""),
        reverse=True,
    )[:48]
    issue_items = [item for item in normalized_research_items if isinstance(item, dict) and str(item.get("item_kind") or "") == "issue"]
    watch_only_item_count = sum(1 for item in normalized_research_items if isinstance(item, dict) and item.get("watch_only"))
    code_linked_item_count = sum(1 for item in normalized_research_items if isinstance(item, dict) and item.get("code"))
    official_item_count = sum(
        1
        for item in normalized_research_items
        if isinstance(item, dict) and str(item.get("source_tier") or "") in {"official", "government", "exchange", "disclosure"}
    )
    pending_review_count = sum(
        1
        for item in normalized_research_items
        if isinstance(item, dict) and (
            item.get("review_required")
            or str(item.get("review_status") or item.get("classification") or "") in {"pending", "queued", "ai_draft"}
        )
    )
    promoted_item_count = sum(
        1
        for item in normalized_research_items
        if isinstance(item, dict) and (item.get("item_kind") == "evidence" or item.get("promoted_at"))
    )
    hidden_item_count = sum(1 for item in normalized_research_items if isinstance(item, dict) and item.get("hidden"))
    seen_item_count = sum(1 for item in normalized_research_items if isinstance(item, dict) and item.get("seen"))
    mapping_review_required_count = sum(
        1
        for item in normalized_research_items
        if isinstance(item, dict)
        and (
            item.get("review_required")
            or str(item.get("review_status") or item.get("classification") or "") in {"pending", "queued", "ai_draft"}
        )
    )
    mapping_reviewed_count = sum(1 for item in issue_items if str(item.get("mapping_audit_status") or "").strip())
    mapping_confirmed_count = sum(1 for item in issue_items if str(item.get("mapping_audit_status") or "").strip() == "confirmed_match")
    mapping_rejected_count = sum(1 for item in issue_items if str(item.get("mapping_audit_status") or "").strip() == "rejected_match")
    mapping_taxonomy_update_count = sum(
        1 for item in issue_items if str(item.get("mapping_audit_status") or "").strip() == "needs_taxonomy_update"
    )
    mapping_audited_match_rate = round(mapping_confirmed_count / mapping_reviewed_count, 3) if mapping_reviewed_count > 0 else None
    queue_mapping_audit = queue_payload.get("mapping_audit") if isinstance(queue_payload, dict) and isinstance(queue_payload.get("mapping_audit"), dict) else {}
    issuer_clear_items = [
        item
        for item in issue_items
        if isinstance(item, dict) and str(item.get("bridge_audit_scope") or "").strip() == "issuer-clear official update"
    ]
    issuer_clear_visible_count = len(issuer_clear_items)
    issuer_clear_exact_code_count = sum(1 for item in issuer_clear_items if str(item.get("mapping_method") or "").strip() == "exact_code")
    issuer_clear_alias_match_count = sum(1 for item in issuer_clear_items if str(item.get("mapping_method") or "").strip() == "alias_match")
    issuer_clear_fast_path_pending_exact_count = sum(
        1
        for item in issue_items
        if (
            str(item.get("bridge_audit_scope") or "").strip() == "issuer-clear official update"
            and str(item.get("mapping_method") or "").strip() == "exact_code"
            and not item.get("review_required")
            and not str(item.get("mapping_audit_status") or "").strip()
        )
    )
    issuer_clear_fast_path_pending_alias_count = sum(
        1
        for item in issue_items
        if (
            str(item.get("bridge_audit_scope") or "").strip() == "issuer-clear official update"
            and str(item.get("mapping_method") or "").strip() == "alias_match"
            and not item.get("review_required")
            and not str(item.get("mapping_audit_status") or "").strip()
        )
    )
    issuer_clear_fast_path_pending_count = (
        issuer_clear_fast_path_pending_exact_count + issuer_clear_fast_path_pending_alias_count
    )
    issuer_clear_fast_path_confirmed_exact_count = sum(
        1
        for item in issue_items
        if (
            str(item.get("bridge_audit_scope") or "").strip() == "issuer-clear official update"
            and str(item.get("mapping_method") or "").strip() == "exact_code"
            and not item.get("review_required")
            and str(item.get("mapping_audit_status") or "").strip() == "confirmed_match"
        )
    )
    issuer_clear_fast_path_confirmed_alias_count = sum(
        1
        for item in issue_items
        if (
            str(item.get("bridge_audit_scope") or "").strip() == "issuer-clear official update"
            and str(item.get("mapping_method") or "").strip() == "alias_match"
            and not item.get("review_required")
            and str(item.get("mapping_audit_status") or "").strip() == "confirmed_match"
        )
    )
    issuer_clear_fast_path_confirmed_count = (
        issuer_clear_fast_path_confirmed_exact_count + issuer_clear_fast_path_confirmed_alias_count
    )
    issuer_clear_fast_path_pending_topic_breakdown: dict[str, dict[str, int]] = {}
    issuer_clear_fast_path_confirmed_topic_breakdown: dict[str, dict[str, int]] = {}
    for item in issue_items:
        if str(item.get("bridge_audit_scope") or "").strip() != "issuer-clear official update":
            continue
        if item.get("review_required"):
            continue
        mapping_method = str(item.get("mapping_method") or "").strip()
        if mapping_method not in {"exact_code", "alias_match"}:
            continue
        topic_key = str(item.get("news_topic_id") or "unknown_topic").strip() or "unknown_topic"
        mapping_audit_status = str(item.get("mapping_audit_status") or "").strip()
        if not mapping_audit_status:
            bucket = issuer_clear_fast_path_pending_topic_breakdown.setdefault(
                topic_key,
                {"exact_code": 0, "alias_match": 0, "total": 0},
            )
            bucket[mapping_method] += 1
            bucket["total"] += 1
        elif mapping_audit_status == "confirmed_match":
            bucket = issuer_clear_fast_path_confirmed_topic_breakdown.setdefault(
                topic_key,
                {"exact_code": 0, "alias_match": 0, "total": 0},
            )
            bucket[mapping_method] += 1
            bucket["total"] += 1
    issuer_clear_still_review_count = sum(
        1
        for item in issuer_clear_items
        if (
            item.get("review_required")
            or str(item.get("review_status") or item.get("classification") or "").strip() in {"pending", "queued", "ai_draft"}
        )
        and str(item.get("mapping_method") or "").strip() not in {"exact_code", "alias_match"}
    )
    issuer_clear_bridge_rate = (
        round((issuer_clear_exact_code_count + issuer_clear_alias_match_count) / issuer_clear_visible_count, 3)
        if issuer_clear_visible_count > 0
        else None
    )
    issuer_clear_topic_breakdown: dict[str, dict[str, int]] = {}
    for item in issuer_clear_items:
        topic_key = str(item.get("news_topic_id") or "unknown_topic").strip() or "unknown_topic"
        bucket = issuer_clear_topic_breakdown.setdefault(
            topic_key,
            {
                "visible": 0,
                "exact_code": 0,
                "alias_match": 0,
                "still_review": 0,
            },
        )
        bucket["visible"] += 1
        mapping_method = str(item.get("mapping_method") or "").strip()
        if mapping_method == "exact_code":
            bucket["exact_code"] += 1
        elif mapping_method == "alias_match":
            bucket["alias_match"] += 1
        elif (
            item.get("review_required")
            or str(item.get("review_status") or item.get("classification") or "").strip() in {"pending", "queued", "ai_draft"}
        ):
            bucket["still_review"] += 1
    generic_official_directory_count = sum(
        1
        for item in issue_items
        if isinstance(item, dict) and str(item.get("bridge_audit_scope") or "").strip() == "generic official directory context"
    )
    issuer_clear_trend_summary = _build_issuer_clear_trend_summary(shared_state)
    if queue_mapping_audit:
        issuer_clear_visible_count = _coerce_int(queue_mapping_audit.get("issuer_clear_visible_count"))
        issuer_clear_exact_code_count = _coerce_int(queue_mapping_audit.get("issuer_clear_exact_code_count"))
        issuer_clear_alias_match_count = _coerce_int(queue_mapping_audit.get("issuer_clear_alias_match_count"))
        issuer_clear_still_review_count = _coerce_int(queue_mapping_audit.get("issuer_clear_still_review_count"))
        generic_official_directory_count = _coerce_int(queue_mapping_audit.get("generic_official_count"))
        issuer_clear_bridge_rate = _coerce_float(queue_mapping_audit.get("issuer_clear_bridge_rate"))
        normalized_topic_breakdown = _normalize_issuer_clear_topic_breakdown(queue_mapping_audit.get("issuer_clear_topic_breakdown"))
        if normalized_topic_breakdown:
            issuer_clear_topic_breakdown = normalized_topic_breakdown
    trend_latest = issuer_clear_trend_summary.get("latest") if isinstance(issuer_clear_trend_summary, dict) and isinstance(issuer_clear_trend_summary.get("latest"), dict) else {}
    if issuer_clear_fast_path_confirmed_count <= 0:
        issuer_clear_fast_path_confirmed_count = _coerce_int(queue_mapping_audit.get("issuer_clear_fast_path_confirmed_count"))
        if issuer_clear_fast_path_confirmed_count <= 0:
            issuer_clear_fast_path_confirmed_count = _coerce_int(trend_latest.get("issuer_clear_fast_path_confirmed_count"))
    if issuer_clear_fast_path_confirmed_exact_count <= 0:
        issuer_clear_fast_path_confirmed_exact_count = _coerce_int(queue_mapping_audit.get("issuer_clear_fast_path_confirmed_exact_count"))
        if issuer_clear_fast_path_confirmed_exact_count <= 0:
            issuer_clear_fast_path_confirmed_exact_count = _coerce_int(trend_latest.get("issuer_clear_fast_path_confirmed_exact_count"))
    if issuer_clear_fast_path_confirmed_alias_count <= 0:
        issuer_clear_fast_path_confirmed_alias_count = _coerce_int(queue_mapping_audit.get("issuer_clear_fast_path_confirmed_alias_count"))
        if issuer_clear_fast_path_confirmed_alias_count <= 0:
            issuer_clear_fast_path_confirmed_alias_count = _coerce_int(trend_latest.get("issuer_clear_fast_path_confirmed_alias_count"))
    if not issuer_clear_fast_path_confirmed_topic_breakdown:
        issuer_clear_fast_path_confirmed_topic_breakdown = _normalize_issuer_clear_fast_path_confirmed_topic_breakdown(
            queue_mapping_audit.get("issuer_clear_fast_path_confirmed_topic_breakdown")
        )
        if not issuer_clear_fast_path_confirmed_topic_breakdown:
            issuer_clear_fast_path_confirmed_topic_breakdown = _normalize_issuer_clear_fast_path_confirmed_topic_breakdown(
                trend_latest.get("issuer_clear_fast_path_confirmed_topic_breakdown")
            )
    issuer_clear_last_collect_summary = _normalize_issuer_clear_collect_summary(
        queue_payload.get("last_collect_summary") if isinstance(queue_payload, dict) else None
    )
    mapping_audit_action_summary = _normalize_mapping_audit_action_summary(
        queue_payload.get("mapping_audit_action_summary") if isinstance(queue_payload, dict) else None
    )

    return {
        "title": "AI Research Lab",
        "generated_at": _now_iso(),
        "scope": "paper_only",
        "paper_only": True,
        "live_ordering_enabled": False,
        "snapshot_updated_at": meta.get("snapshot_updated_at") or meta.get("scanned_at"),
        "event_cache_count": effective_event_cache_count,
        "event_cache_total_count": total_event_cache_count,
        "candidate_count": safe_candidate_count,
        "scan_universe_count": int(meta.get("universe_total") or meta.get("total_scanned") or 0),
        "normalized_item_count": normalized_item_count,
        "issue_queue_count": issue_queue_count,
        "evidence_item_count": evidence_item_count,
        "watch_only_item_count": watch_only_item_count,
        "code_linked_item_count": code_linked_item_count,
        "official_item_count": official_item_count,
        "pending_review_count": pending_review_count,
        "promoted_item_count": promoted_item_count,
        "hidden_item_count": hidden_item_count,
        "seen_item_count": seen_item_count,
        "mapping_review_required_count": mapping_review_required_count,
        "mapping_reviewed_count": mapping_reviewed_count,
        "mapping_confirmed_count": mapping_confirmed_count,
        "mapping_rejected_count": mapping_rejected_count,
        "mapping_taxonomy_update_count": mapping_taxonomy_update_count,
        "mapping_audited_match_rate": mapping_audited_match_rate,
        "issuer_clear_visible_count": issuer_clear_visible_count,
        "issuer_clear_exact_code_count": issuer_clear_exact_code_count,
        "issuer_clear_alias_match_count": issuer_clear_alias_match_count,
        "issuer_clear_fast_path_pending_count": issuer_clear_fast_path_pending_count,
        "issuer_clear_fast_path_pending_exact_count": issuer_clear_fast_path_pending_exact_count,
        "issuer_clear_fast_path_pending_alias_count": issuer_clear_fast_path_pending_alias_count,
        "issuer_clear_fast_path_pending_topic_breakdown": issuer_clear_fast_path_pending_topic_breakdown,
        "issuer_clear_fast_path_confirmed_count": issuer_clear_fast_path_confirmed_count,
        "issuer_clear_fast_path_confirmed_exact_count": issuer_clear_fast_path_confirmed_exact_count,
        "issuer_clear_fast_path_confirmed_alias_count": issuer_clear_fast_path_confirmed_alias_count,
        "issuer_clear_fast_path_confirmed_topic_breakdown": issuer_clear_fast_path_confirmed_topic_breakdown,
        "issuer_clear_still_review_count": issuer_clear_still_review_count,
        "issuer_clear_bridge_rate": issuer_clear_bridge_rate,
        "generic_official_directory_count": generic_official_directory_count,
        "issuer_clear_topic_breakdown": issuer_clear_topic_breakdown,
        "issuer_clear_trend_summary": issuer_clear_trend_summary,
        "issuer_clear_last_collect_summary": issuer_clear_last_collect_summary,
        "mapping_audit_action_summary": mapping_audit_action_summary,
        "recent_research_items": recent_research_items,
        "freshness_contract": {
            "summary_refetch_seconds": DEFAULT_RESEARCH_LAB_REFETCH_SECONDS,
            "stock_event_cache_max_age_minutes": DEFAULT_STOCK_EVENT_CACHE_MAX_AGE_MINUTES,
            "stock_event_recent_count_window_minutes": recent_event_cache_window_minutes,
            "stock_event_route_max_age_minutes_cap": STOCK_EVENT_ROUTE_MAX_AGE_MINUTES_CAP,
            "summary_generated_field": "generated_at",
            "snapshot_updated_field": "snapshot_updated_at",
            "item_published_field": "published_at",
        },
        "operator_views": [
            {
                "id": "research_lab_summary",
                "title": "AI Lab 요약 화면",
                "target_scope": "최신 snapshot 후보 전체와 장기 research 공용 항목 전체",
                "api_path": "/api/research-lab/summary",
                "shared_loader": "ResearchSharedService.load_state()",
                "builder": "build_research_lab_summary()",
                "refresh_interval_seconds": DEFAULT_RESEARCH_LAB_REFETCH_SECONDS,
                "cache_window_minutes": None,
                "key_fields": [
                    "candidate_count",
                    "scan_universe_count",
                    "event_cache_count",
                    "event_cache_total_count",
                    "normalized_item_count",
                    "issue_queue_count",
                    "evidence_item_count",
                    "watch_only_item_count",
                    "code_linked_item_count",
                    "official_item_count",
                    "issuer_clear_visible_count",
                    "issuer_clear_exact_code_count",
                    "issuer_clear_alias_match_count",
                    "issuer_clear_still_review_count",
                    "generic_official_directory_count",
                    "mapping_audit_action_summary",
                    "issuer_clear_trend_summary",
                    "generated_at",
                    "snapshot_updated_at",
                ],
            },
            {
                "id": "stock_ai_intel",
                "title": "종목 상세 AI Intel",
                "target_scope": "선택한 종목 1개",
                "api_path": "/api/stocks/{code}/intel",
                "shared_loader": "ResearchSharedService.load_state() + get_stock_detail() + build_stock_event_payload_from_provider()",
                "builder": "build_stock_ai_intel_payload()",
                "refresh_interval_seconds": DEFAULT_RESEARCH_LAB_REFETCH_SECONDS,
                "cache_window_minutes": DEFAULT_STOCK_EVENT_CACHE_MAX_AGE_MINUTES,
                "key_fields": [
                    "nlp.event_regime",
                    "nlp.freshness_status",
                    "nlp.source_mix",
                    "gpt.headline",
                    "gpt.summary",
                    "gpt.operator_note",
                    "gpt.bullets",
                    "watch_only",
                    "order_link_allowed",
                ],
            },
            {
                "id": "longterm_summary",
                "title": "장기 리서치 요약 화면",
                "target_scope": "장기 후보 보드와 공용 근거 묶음",
                "api_path": "/api/longterm/summary",
                "shared_loader": "ResearchSharedService.load_state()",
                "builder": "LongTermResearchService.refresh_board()/summary readers",
                "refresh_interval_seconds": DEFAULT_RESEARCH_LAB_REFETCH_SECONDS,
                "cache_window_minutes": None,
                "key_fields": [
                    "generated_at",
                    "snapshot_scanned_at",
                    "research_updated_at",
                    "candidates",
                    "evidence",
                    "themes",
                ],
            },
        ],
        "vendor_root": vendor_snapshot.get("vendor_root"),
        "upstream_repos": [finnlp, fingpt, finrl],
        "guardrails": [
            "FinNLP/FinGPT output is watch-only and cannot submit or unblock orders.",
            "FinRL stays in paper-only research until Korean market simulator, reward design, and broker safety are verified.",
            "Existing trade-plan, CTX brake, preflight, and gateway freshness rules remain the execution authority.",
        ],
        "guardrail_items": [
            {
                "code": "watch_only_output",
                "title": "FinNLP / FinGPT 출력 경계",
                "detail": "텍스트 구조화와 운영자 요약은 watch-only 보조 정보로만 노출되며 주문 제출이나 주문 해제를 하지 않습니다.",
                "current_state": "watch_only=true, order_link_allowed=false",
            },
            {
                "code": "paper_only_finrl",
                "title": "FinRL 연구 경계",
                "detail": "강화학습은 전략 inventory와 연구 메모만 보여주며 한국 시장 시뮬레이터, reward 설계, 브로커 안전 계약 검증 전까지 운영 경로에 연결하지 않습니다.",
                "current_state": "paper_only=true, live_ordering_enabled=false",
            },
            {
                "code": "execution_authority",
                "title": "실행 권한 유지",
                "detail": "기존 trade plan, CTX brake, preflight, gateway freshness 규칙이 계속 실주문 실행 권한을 가집니다.",
                "current_state": "existing_runtime_authority=active",
            },
        ],
        "blockers": [
            "LLM summaries are not connected to live order execution.",
            "RL reward design and Korean market simulator are still unverified.",
            "Broker safety contract for RL/LLM output remains intentionally disconnected.",
        ],
        "blocker_items": [
            {
                "code": "llm_live_execution_disconnected",
                "title": "LLM 요약은 실주문과 분리",
                "detail": "요약과 설명은 운영자 해석 보조용이며 live order execution 경로에 직접 연결되어 있지 않습니다.",
            },
            {
                "code": "rl_market_sim_unverified",
                "title": "RL 검증 미완료",
                "detail": "reward 설계와 한국 시장 시뮬레이터가 아직 검증되지 않아 paper-only 연구를 유지합니다.",
            },
            {
                "code": "broker_contract_disconnected",
                "title": "브로커 안전 계약 미연결",
                "detail": "RL / LLM 출력용 broker safety contract는 의도적으로 분리된 상태입니다.",
            },
        ],
        "modules": [
            {
                "id": "finnlp",
                "name": "FinNLP",
                "status": "ready",
                "recommended_role": "event_structuring",
                "summary": "Vendored news and announcement collector inventory for watch-only event labeling.",
                "principle": "뉴스와 공시를 읽고 사건 종류, 관련 종목, 방향, 태그를 구조화합니다.",
                "reads": ["news", "disclosure", "event_cache"],
                "produces": ["event labels", "source mix", "tag inventory"],
                "paper_only": False,
                "ui_target": "Stock Detail AI Intel",
                "order_link_allowed": False,
                "upstream_repo": finnlp.get("repo"),
                "upstream_commit": finnlp.get("commit_short"),
                "upstream_asset_count": int(finnlp.get("news_collector_count", 0))
                + int(finnlp.get("announcement_collector_count", 0)),
            },
            {
                "id": "fingpt",
                "name": "FinGPT",
                "status": "ready",
                "recommended_role": "operator_digest",
                "summary": "Vendored benchmark prompts and task inventory for watch-only operator summaries.",
                "principle": "구조화된 이벤트를 운영자가 빠르게 읽을 수 있는 headline, summary, operator note로 압축합니다.",
                "reads": ["normalized events", "source mix", "event regime"],
                "produces": ["headline", "summary", "operator note", "bullets"],
                "paper_only": False,
                "ui_target": "Stock Detail AI Intel",
                "order_link_allowed": False,
                "upstream_repo": fingpt.get("repo"),
                "upstream_commit": fingpt.get("commit_short"),
                "upstream_asset_count": int(fingpt.get("benchmark_task_count", 0)),
            },
            {
                "id": "finrl",
                "name": "FinRL",
                "status": "defer",
                "recommended_role": "paper_only_research",
                "summary": "Vendored strategy inventory only; execution stays outside KIWOM live order paths.",
                "principle": "강화학습 전략 연구 자산은 분리된 연구 구역에서만 보관하고 실주문 경로와 연결하지 않습니다.",
                "reads": ["strategy inventory", "paper-only research notes"],
                "produces": ["research references", "strategy inventory"],
                "paper_only": True,
                "ui_target": "AI Research Lab",
                "order_link_allowed": False,
                "upstream_repo": finrl.get("repo"),
                "upstream_commit": finrl.get("commit_short"),
                "upstream_asset_count": int(finrl.get("strategy_file_count", 0)),
            },
        ],
    }
