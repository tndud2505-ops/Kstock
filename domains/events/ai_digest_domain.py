from __future__ import annotations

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
                "title": "AI Lab summary",
                "target_scope": "Snapshot, event cache, and research overview",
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
                "id": "longterm_summary",
                "title": "Long-term summary",
                "target_scope": "Long-term board and shared workspace",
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
                "title": "FinNLP / FinGPT guardrail",
                "detail": "Text summaries remain watch-only support and must not submit or unblock orders.",
                "current_state": "watch_only=true, order_link_allowed=false",
            },
            {
                "code": "paper_only_finrl",
                "title": "FinRL research boundary",
                "detail": "Reinforcement-learning output stays in research mode until simulator, reward design, and broker safety are verified.",
                "current_state": "paper_only=true, live_ordering_enabled=false",
            },
            {
                "code": "execution_authority",
                "title": "Execution authority",
                "detail": "Trade plan, CTX brake, preflight, and gateway freshness rules remain the execution authority.",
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
                "title": "LLM live execution disconnected",
                "detail": "LLM summaries stay disconnected from live order execution and cannot bridge into runtime submission paths.",
            },
            {
                "code": "rl_market_sim_unverified",
                "title": "RL market simulator unverified",
                "detail": "RL remains paper-only until reward design, market simulator, and position safety checks are verified.",
            },
            {
                "code": "broker_contract_disconnected",
                "title": "Broker contract disconnected",
                "detail": "RL and LLM research outputs remain separate from broker safety and execution contracts.",
            },
        ],
        "modules": [
            {
                "id": "finnlp",
                "name": "FinNLP",
                "status": "ready",
                "recommended_role": "event_structuring",
                "summary": "Vendored news and announcement collector inventory for watch-only event labeling.",
                "principle": "????モ닪?????????댁벖???類ㅻ㎍?????モ닪???????モ닪???????띻샴癲? ???援온??????띻샴?? ?熬곣뫖?삥납???? ????モ닪?????留?????源????????????モ닪???",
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
                "principle": "????源?????モ닪?管異?????モ닪?管萸????モ닪筌?? ????モ닪??????モ닪筌?? ??辱????留?????モ닪?????????モ닪???headline, summary, operator note??????モ닪??????モ닪????",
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
                "principle": "??醫딆┫??????モ닪???????モ닪???????モ닪???????モ닪??꾨꺌??????곗뒩泳???????モ닪?????????????モ닪???얜Ŋ?????⑤슢????????モ닪???????モ닪??낆０??????嚥▲굧???뚪뜮???????モ닪??????モ닪筌?? ????モ닪??????モ닪???",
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
