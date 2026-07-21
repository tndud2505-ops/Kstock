from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timezone
import math
import re
from typing import Any, Iterable


DEFAULT_STORE_PAYLOAD = {
    "schema_version": 1,
    "groups": [],
    "memberships": [],
    "issue_mappings": [],
    "recent_changes": [],
}

_SLUG_PATTERN = re.compile(r"[^\w]+", re.UNICODE)
_TOKEN_PATTERN = re.compile(r"[0-9A-Za-z가-힣]+", re.UNICODE)


def _text(value: Any) -> str:
    return str(value or "").strip()


def _slug(value: Any) -> str:
    text = _text(value).lower()
    if not text:
        return "blank"
    normalized = _SLUG_PATTERN.sub("-", text).strip("-")
    return normalized or "blank"


def _safe_float(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(number) or math.isinf(number):
        return None
    return number


def _avg(values: Iterable[float | None]) -> float | None:
    cleaned = [float(value) for value in values if value is not None]
    if not cleaned:
        return None
    return sum(cleaned) / len(cleaned)


def _clamp(value: float, minimum: float = 0.0, maximum: float = 100.0) -> float:
    return max(minimum, min(maximum, float(value)))


def _parse_iso(value: Any) -> datetime | None:
    text = _text(value)
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _age_days(now: datetime, value: Any) -> float | None:
    parsed = _parse_iso(value)
    if parsed is None:
        return None
    return round(max(0.0, (now - parsed.astimezone(now.tzinfo or timezone.utc)).total_seconds() / 86400.0), 2)


def _candidate_proxy_ctx(candidate: dict[str, Any]) -> float | None:
    industry_score = _safe_float(candidate.get("industry_turnaround_score"))
    if industry_score is None:
        industry_score = _safe_float(candidate.get("sector_rotation_score"))
    stock_score = _safe_float(candidate.get("stock_recovery_score"))
    if stock_score is None:
        stock_score = _safe_float(candidate.get("stock_trend_score"))
    if industry_score is None and stock_score is None:
        return None
    if industry_score is None:
        return stock_score
    if stock_score is None:
        return industry_score
    return industry_score * 0.55 + stock_score * 0.45


def _source_type_from_tier(value: Any) -> str:
    tier = _text(value).lower()
    if tier in {"official", "semi_official", "government", "exchange", "disclosure"}:
        return "official"
    if tier == "major_news":
        return "major_news"
    return "other"


def _tokens(*values: Any) -> set[str]:
    found: set[str] = set()
    for value in values:
        text = _text(value).lower()
        if not text:
            continue
        found.update(token for token in _TOKEN_PATTERN.findall(text) if len(token) >= 2)
    return found


def _make_change(action: str, *, changed_at: str, group_id: str | None = None, issue_id: str | None = None, summary: str = "") -> dict[str, Any]:
    return {
        "changed_at": changed_at,
        "action": action,
        "group_id": group_id,
        "issue_id": issue_id,
        "summary": summary,
    }


def normalize_shared_group_store(payload: dict[str, Any] | None) -> dict[str, Any]:
    raw = payload if isinstance(payload, dict) else {}
    groups = [item for item in raw.get("groups", []) if isinstance(item, dict)]
    memberships = [item for item in raw.get("memberships", []) if isinstance(item, dict)]
    issue_mappings = [item for item in raw.get("issue_mappings", []) if isinstance(item, dict)]
    recent_changes = [item for item in raw.get("recent_changes", []) if isinstance(item, dict)]
    return {
        "schema_version": max(1, int(_safe_float(raw.get("schema_version")) or 1)),
        "groups": [
            {
                "group_id": _text(item.get("group_id")),
                "parent_group_id": _text(item.get("parent_group_id")) or None,
                "name": _text(item.get("name")),
                "description": _text(item.get("description")),
                "display_order": int(_safe_float(item.get("display_order")) or 0),
                "origin": _text(item.get("origin")) or "user",
                "editable": bool(item.get("editable", True)),
            }
            for item in groups
            if _text(item.get("group_id")) and _text(item.get("name"))
        ],
        "memberships": [
            {
                "group_id": _text(item.get("group_id")),
                "code": _text(item.get("code")).upper(),
                "source": _text(item.get("source")) or "user",
                "updated_at": _text(item.get("updated_at")) or None,
            }
            for item in memberships
            if _text(item.get("group_id")) and _text(item.get("code"))
        ],
        "issue_mappings": [
            {
                "issue_id": _text(item.get("issue_id")),
                "linked_group_ids": sorted({_text(value) for value in item.get("linked_group_ids", []) if _text(value)}),
                "approved_state": _text(item.get("approved_state")) or "suggested",
                "matched_reason": _text(item.get("matched_reason")),
                "confidence": round(_clamp((_safe_float(item.get("confidence")) or 0.0) * (1.0 if (_safe_float(item.get("confidence")) or 0.0) <= 1 else 0.01), 0.0, 1.0), 3),
                "source_type": _text(item.get("source_type")) or "other",
                "age_days": _safe_float(item.get("age_days")),
                "llm_assisted": bool(item.get("llm_assisted")),
                "updated_at": _text(item.get("updated_at")) or None,
            }
            for item in issue_mappings
            if _text(item.get("issue_id"))
        ],
        "recent_changes": [
            {
                "changed_at": _text(item.get("changed_at")) or None,
                "action": _text(item.get("action")),
                "group_id": _text(item.get("group_id")) or None,
                "issue_id": _text(item.get("issue_id")) or None,
                "summary": _text(item.get("summary")),
            }
            for item in recent_changes
            if _text(item.get("action"))
        ][:40],
    }


def _ensure_two_level_hierarchy(groups: list[dict[str, Any]]) -> None:
    by_id = {group["group_id"]: group for group in groups}
    for group in groups:
        parent_id = group.get("parent_group_id")
        if not parent_id:
            continue
        parent = by_id.get(parent_id)
        if parent is None:
            raise ValueError("parent group does not exist")
        if parent.get("parent_group_id"):
            raise ValueError("child depth cannot exceed one level")


def _next_unique_group_id(groups: list[dict[str, Any]], *, parent_group_id: str | None, name: str) -> str:
    base = f"user-child::{_slug(parent_group_id)}::{_slug(name)}" if parent_group_id else f"user-parent::{_slug(name)}"
    existing = {group["group_id"] for group in groups}
    if base not in existing:
        return base
    suffix = 2
    while f"{base}-{suffix}" in existing:
        suffix += 1
    return f"{base}-{suffix}"


def upsert_shared_group(
    payload: dict[str, Any] | None,
    *,
    changed_at: str,
    group_id: str | None,
    name: str,
    parent_group_id: str | None = None,
    description: str = "",
    display_order: int = 0,
) -> dict[str, Any]:
    normalized = normalize_shared_group_store(payload)
    groups = [dict(item) for item in normalized["groups"]]
    target_id = _text(group_id) or _next_unique_group_id(groups, parent_group_id=_text(parent_group_id) or None, name=name)
    parent_id = _text(parent_group_id) or None
    found = False
    for item in groups:
        if item["group_id"] != target_id:
            continue
        item.update(
            {
                "name": _text(name),
                "parent_group_id": parent_id,
                "description": _text(description),
                "display_order": int(display_order),
                "origin": "user",
                "editable": True,
            }
        )
        found = True
        break
    if not found:
        groups.append(
            {
                "group_id": target_id,
                "name": _text(name),
                "parent_group_id": parent_id,
                "description": _text(description),
                "display_order": int(display_order),
                "origin": "user",
                "editable": True,
            }
        )
    _ensure_two_level_hierarchy(groups)
    normalized["groups"] = groups
    normalized["recent_changes"] = [
        _make_change(
            "group_upsert",
            changed_at=changed_at,
            group_id=target_id,
            summary=f"{'updated' if found else 'created'} group {_text(name)}",
        ),
        *normalized["recent_changes"],
    ][:40]
    return normalized


def delete_shared_group(payload: dict[str, Any] | None, *, changed_at: str, group_id: str) -> dict[str, Any]:
    normalized = normalize_shared_group_store(payload)
    target_id = _text(group_id)
    child_ids = {
        item["group_id"]
        for item in normalized["groups"]
        if item.get("parent_group_id") == target_id
    }
    deleted_ids = {target_id, *child_ids}
    normalized["groups"] = [item for item in normalized["groups"] if item["group_id"] not in deleted_ids]
    normalized["memberships"] = [item for item in normalized["memberships"] if item["group_id"] not in deleted_ids]
    updated_issue_mappings: list[dict[str, Any]] = []
    for item in normalized["issue_mappings"]:
        linked_group_ids = [value for value in item.get("linked_group_ids", []) if value not in deleted_ids]
        updated_issue_mappings.append({**item, "linked_group_ids": linked_group_ids})
    normalized["issue_mappings"] = updated_issue_mappings
    normalized["recent_changes"] = [
        _make_change("group_delete", changed_at=changed_at, group_id=target_id, summary=f"deleted group {target_id}"),
        *normalized["recent_changes"],
    ][:40]
    return normalized


def replace_group_memberships(
    payload: dict[str, Any] | None,
    *,
    changed_at: str,
    group_id: str,
    codes: list[str],
) -> dict[str, Any]:
    normalized = normalize_shared_group_store(payload)
    target_id = _text(group_id)
    group = next((item for item in normalized["groups"] if item["group_id"] == target_id), None)
    if group is None:
        raise ValueError("group does not exist")
    if not group.get("parent_group_id"):
        raise ValueError("memberships are only allowed on child groups")
    cleaned_codes = sorted({_text(code).upper() for code in codes if _text(code)})
    memberships = [item for item in normalized["memberships"] if item["group_id"] != target_id]
    memberships.extend(
        {
            "group_id": target_id,
            "code": code,
            "source": "user",
            "updated_at": changed_at,
        }
        for code in cleaned_codes
    )
    normalized["memberships"] = memberships
    normalized["recent_changes"] = [
        _make_change(
            "membership_replace",
            changed_at=changed_at,
            group_id=target_id,
            summary=f"replaced memberships with {len(cleaned_codes)} codes",
        ),
        *normalized["recent_changes"],
    ][:40]
    return normalized


def upsert_issue_mapping(
    payload: dict[str, Any] | None,
    *,
    changed_at: str,
    issue_id: str,
    linked_group_ids: list[str],
    approved_state: str,
    matched_reason: str = "",
    confidence: float | None = None,
    source_type: str = "other",
    age_days: float | None = None,
    llm_assisted: bool = False,
) -> dict[str, Any]:
    normalized = normalize_shared_group_store(payload)
    target_id = _text(issue_id)
    cleaned_linked_group_ids = sorted({_text(item) for item in linked_group_ids if _text(item)})
    normalized_state = _text(approved_state) or "suggested"
    updated = False
    next_items: list[dict[str, Any]] = []
    for item in normalized["issue_mappings"]:
        if item["issue_id"] != target_id:
            next_items.append(item)
            continue
        next_items.append(
            {
                **item,
                "linked_group_ids": cleaned_linked_group_ids,
                "approved_state": normalized_state,
                "matched_reason": _text(matched_reason),
                "confidence": round(_clamp((confidence or item.get("confidence") or 0.0) * (1.0 if (confidence or item.get("confidence") or 0.0) <= 1 else 0.01), 0.0, 1.0), 3),
                "source_type": _text(source_type) or item.get("source_type") or "other",
                "age_days": _safe_float(age_days) if age_days is not None else item.get("age_days"),
                "llm_assisted": bool(llm_assisted),
                "updated_at": changed_at,
            }
        )
        updated = True
    if not updated:
        next_items.append(
            {
                "issue_id": target_id,
                "linked_group_ids": cleaned_linked_group_ids,
                "approved_state": normalized_state,
                "matched_reason": _text(matched_reason),
                "confidence": round(_clamp((confidence or 0.0) * (1.0 if (confidence or 0.0) <= 1 else 0.01), 0.0, 1.0), 3),
                "source_type": _text(source_type) or "other",
                "age_days": _safe_float(age_days),
                "llm_assisted": bool(llm_assisted),
                "updated_at": changed_at,
            }
        )
    normalized["issue_mappings"] = next_items
    normalized["recent_changes"] = [
        _make_change(
            "issue_mapping_upsert",
            changed_at=changed_at,
            issue_id=target_id,
            summary=f"{normalized_state} mapping with {len(cleaned_linked_group_ids)} groups",
        ),
        *normalized["recent_changes"],
    ][:40]
    return normalized


def _system_groups_from_candidates(candidates: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, set[str]]]:
    groups: list[dict[str, Any]] = []
    memberships: dict[str, set[str]] = defaultdict(set)
    parent_seen: dict[str, dict[str, Any]] = {}
    child_seen: dict[str, dict[str, Any]] = {}
    for candidate in candidates:
        code = _text(candidate.get("code")).upper()
        if not code:
            continue
        parent_name = _text(candidate.get("sector")) or "기타"
        child_name = (
            _text(candidate.get("sub_industry"))
            or _text(candidate.get("industry"))
            or _text(candidate.get("value_chain"))
            or "기본"
        )
        if child_name == parent_name:
            child_name = _text(candidate.get("value_chain")) or "기본"
        parent_id = f"system-parent::{_slug(parent_name)}"
        child_id = f"system-child::{_slug(parent_name)}::{_slug(child_name)}"
        if parent_id not in parent_seen:
            parent_seen[parent_id] = {
                "group_id": parent_id,
                "parent_group_id": None,
                "name": parent_name,
                "description": "system sector bridge",
                "display_order": 0,
                "origin": "system",
                "editable": False,
            }
        if child_id not in child_seen:
            child_seen[child_id] = {
                "group_id": child_id,
                "parent_group_id": parent_id,
                "name": child_name,
                "description": "system classification bridge",
                "display_order": 0,
                "origin": "system",
                "editable": False,
            }
        memberships[child_id].add(code)
    groups.extend(parent_seen.values())
    groups.extend(child_seen.values())
    return groups, memberships


def _scan_lookup(scan_rows: Iterable[Any]) -> dict[str, dict[str, Any]]:
    lookup: dict[str, dict[str, Any]] = {}
    for row in scan_rows:
        if isinstance(row, dict):
            code = _text(row.get("code")).upper()
            getter = row.get
        else:
            code = _text(getattr(row, "code", "")).upper()
            getter = lambda key, default=None: getattr(row, key, default)
        if not code:
            continue
        lookup[code] = {
            "group_key": _text(getter("group_key")),
            "context_weakening_score": _safe_float(getter("context_weakening_score")),
            "group_leader_weakness_score": _safe_float(getter("group_leader_weakness_score")),
            "group_breadth_weakness_score": _safe_float(getter("group_breadth_weakness_score")),
        }
    return lookup


def _group_metrics(
    *,
    group_id: str,
    group_def: dict[str, Any],
    member_codes: set[str],
    candidate_by_code: dict[str, dict[str, Any]],
    scan_by_code: dict[str, dict[str, Any]],
    issue_catalog: list[dict[str, Any]],
    recent_changes: list[dict[str, Any]],
    issue_scope_group_ids: set[str] | None = None,
) -> dict[str, Any]:
    members = [candidate_by_code[code] for code in member_codes if code in candidate_by_code]
    members.sort(
        key=lambda item: (
            float(_safe_float(item.get("longterm_score")) or 0.0),
            float(_safe_float(item.get("rs_score")) or 0.0),
        ),
        reverse=True,
    )
    rs_score = _avg(_safe_float(item.get("rs_score")) for item in members)
    research_ctx = _avg(_candidate_proxy_ctx(item) for item in members)
    mapping_confidence = _avg(
        (
            (_safe_float(item.get("classification_confidence")) or 0.0) * 100.0
            if _safe_float(item.get("classification_confidence")) is not None
            else None
        )
        for item in members
    )
    context_weakening = _avg(
        scan_by_code.get(_text(item.get("code")).upper(), {}).get("context_weakening_score")
        for item in members
    )
    execution_ctx = None if context_weakening is None else round(_clamp(100.0 - context_weakening), 2)
    leader = members[0] if members else None
    cycle_hint = Counter(_text(item.get("cycle_phase")) for item in members if _text(item.get("cycle_phase"))).most_common(1)
    linked_themes = Counter(theme for item in members for theme in (item.get("linked_themes") or []) if _text(theme))
    scoped_group_ids = issue_scope_group_ids or {group_id}
    affected_issue_entries = [
        item
        for item in issue_catalog
        if scoped_group_ids.intersection(set(item.get("resolved_group_ids") or []))
    ]
    affected_issue_entries.sort(
        key=lambda item: (
            item.get("age_days") is None,
            float(item.get("age_days") or 9999.0),
            item.get("source_type") != "official",
        )
    )
    official_count = sum(1 for item in affected_issue_entries if item.get("source_type") == "official")
    major_news_count = sum(1 for item in affected_issue_entries if item.get("source_type") == "major_news")
    latest_age = min((float(item.get("age_days")) for item in affected_issue_entries if item.get("age_days") is not None), default=None)
    pending_count = sum(
        1
        for item in affected_issue_entries
        if _text(item.get("approved_state")) in {"suggested", "pending_review", "llm_draft"}
    )
    group_changes = [item for item in recent_changes if _text(item.get("group_id")) == group_id][:5]
    return {
        "group_id": group_id,
        "parent_group_id": group_def.get("parent_group_id"),
        "name": group_def.get("name"),
        "description": group_def.get("description") or "",
        "origin": group_def.get("origin") or "user",
        "editable": bool(group_def.get("editable")),
        "display_order": int(group_def.get("display_order") or 0),
        "member_count": len(member_codes),
        "member_codes": sorted(member_codes),
        "rs_score": round(rs_score, 2) if rs_score is not None else None,
        "research_ctx_score": round(research_ctx, 2) if research_ctx is not None else None,
        "execution_ctx_score": execution_ctx,
        "mapping_confidence_pct": round(mapping_confidence, 2) if mapping_confidence is not None else None,
        "top_leader": f"{leader.get('name')} {leader.get('code')}" if leader else None,
        "cycle_hint": cycle_hint[0][0] if cycle_hint else None,
        "linked_theme_names": [name for name, _ in linked_themes.most_common(5)],
        "stocks_preview": [
            {
                "code": item.get("code"),
                "name": item.get("name"),
                "rs_score": round(_safe_float(item.get("rs_score")) or 0.0, 2) if _safe_float(item.get("rs_score")) is not None else None,
                "research_ctx_score": round(_candidate_proxy_ctx(item) or 0.0, 2) if _candidate_proxy_ctx(item) is not None else None,
                "longterm_score": round(_safe_float(item.get("longterm_score")) or 0.0, 2) if _safe_float(item.get("longterm_score")) is not None else None,
                "linked_themes": list(item.get("linked_themes") or [])[:3],
            }
            for item in members[:6]
        ],
        "taxonomy_context": {
            "sectors": sorted({_text(item.get("sector")) for item in members if _text(item.get("sector"))}),
            "industries": sorted({_text(item.get("industry")) for item in members if _text(item.get("industry"))}),
            "sub_industries": sorted({_text(item.get("sub_industry")) for item in members if _text(item.get("sub_industry"))}),
            "value_chains": sorted({_text(item.get("value_chain")) for item in members if _text(item.get("value_chain"))}),
        },
        "issue_summary": {
            "official_count": official_count,
            "major_news_count": major_news_count,
            "pending_count": pending_count,
            "latest_age_days": round(latest_age, 2) if latest_age is not None else None,
            "linked_issue_ids": [item.get("issue_id") for item in affected_issue_entries[:4]],
            "linked_issue_previews": [
                {
                    "issue_id": item.get("issue_id"),
                    "title": item.get("title"),
                    "source_type": item.get("source_type"),
                    "age_days": item.get("age_days"),
                    "approved_state": item.get("approved_state"),
                    "confidence": item.get("confidence"),
                }
                for item in affected_issue_entries[:6]
            ],
        },
        "recent_changes": group_changes,
    }


def _issue_match_suggestions(
    *,
    issue: dict[str, Any],
    child_groups: list[dict[str, Any]],
) -> tuple[list[str], float | None, str]:
    scores: list[tuple[str, float, list[str]]] = []
    issue_codes = {_text(code).upper() for code in issue.get("affected_codes") or [] if _text(code)}
    reference_codes = {_text(code).upper() for code in issue.get("reference_codes") or [] if _text(code)}
    affected_sector = _text(issue.get("affected_sector"))
    affected_industries = {_text(item) for item in issue.get("affected_industries") or [] if _text(item)}
    affected_sub_industries = {_text(item) for item in issue.get("affected_sub_industries") or [] if _text(item)}
    affected_themes = {_text(item) for item in issue.get("affected_themes") or [] if _text(item)}
    issue_tokens = _tokens(
        issue.get("title"),
        issue.get("claim"),
        issue.get("summary"),
        *(issue.get("matched_aliases") or []),
        *(issue.get("matched_company_aliases") or []),
    )

    for group in child_groups:
        group_id = _text(group.get("group_id"))
        member_codes = {_text(code).upper() for code in group.get("member_codes") or [] if _text(code)}
        taxonomy = group.get("taxonomy_context") if isinstance(group.get("taxonomy_context"), dict) else {}
        reasons: list[str] = []
        score = 0.0
        code_overlap = len(issue_codes.intersection(member_codes))
        if code_overlap:
            score += 1.2 + min(0.4, code_overlap * 0.08)
            reasons.append("code overlap")
        reference_overlap = len(reference_codes.intersection(member_codes))
        if reference_overlap:
            score += 0.65 + min(0.24, reference_overlap * 0.06)
            reasons.append("reference code")
        group_themes = {_text(item) for item in group.get("linked_theme_names") or [] if _text(item)}
        if affected_themes.intersection(group_themes):
            score += 0.55
            reasons.append("theme overlap")
        group_sub_industries = {_text(item) for item in taxonomy.get("sub_industries") or [] if _text(item)}
        if affected_sub_industries.intersection(group_sub_industries):
            score += 0.5
            reasons.append("sub-industry overlap")
        group_industries = {_text(item) for item in taxonomy.get("industries") or [] if _text(item)}
        if affected_industries.intersection(group_industries):
            score += 0.36
            reasons.append("industry overlap")
        group_sectors = {_text(item) for item in taxonomy.get("sectors") or [] if _text(item)}
        if affected_sector and affected_sector in group_sectors:
            score += 0.24
            reasons.append("sector overlap")
        group_tokens = _tokens(group.get("name"), *(taxonomy.get("industries") or []), *(taxonomy.get("sub_industries") or []), *(group.get("linked_theme_names") or []))
        token_overlap = issue_tokens.intersection(group_tokens)
        if token_overlap:
            score += min(0.18, len(token_overlap) * 0.06)
            reasons.append("title/token overlap")
        if score <= 0:
            continue
        scores.append((group_id, score, reasons))

    scores.sort(key=lambda item: (item[1], item[0]), reverse=True)
    top = scores[:3]
    if not top:
        return [], None, ""
    confidence = round(_clamp((top[0][1] / 1.7), 0.0, 0.96), 3)
    return [group_id for group_id, _, _ in top], confidence, ", ".join(top[0][2][:2])


def build_shared_group_workspace(
    *,
    candidates: list[dict[str, Any]],
    issue_items: list[dict[str, Any]],
    scan_rows: Iterable[Any],
    store_payload: dict[str, Any] | None,
    now: datetime,
    llm_assist_available: bool = False,
) -> dict[str, Any]:
    normalized_store = normalize_shared_group_store(store_payload)
    system_groups, system_memberships = _system_groups_from_candidates(candidates)
    groups = [*system_groups, *normalized_store["groups"]]
    _ensure_two_level_hierarchy(groups)
    child_memberships: dict[str, set[str]] = defaultdict(set)
    for group_id, codes in system_memberships.items():
        child_memberships[group_id].update(codes)
    for membership in normalized_store["memberships"]:
        child_memberships[membership["group_id"]].add(_text(membership.get("code")).upper())

    candidate_by_code = {
        _text(candidate.get("code")).upper(): candidate
        for candidate in candidates
        if _text(candidate.get("code"))
    }
    scan_by_code = _scan_lookup(scan_rows)
    group_defs_by_id = {group["group_id"]: group for group in groups}
    child_ids_by_parent: dict[str, list[str]] = defaultdict(list)
    for group in groups:
        if group.get("parent_group_id"):
            child_ids_by_parent[group["parent_group_id"]].append(group["group_id"])

    base_child_nodes: list[dict[str, Any]] = []
    for group in groups:
        if not group.get("parent_group_id"):
            continue
        member_codes = child_memberships.get(group["group_id"], set())
        base_child_nodes.append(
            _group_metrics(
                group_id=group["group_id"],
                group_def=group,
                member_codes=member_codes,
                candidate_by_code=candidate_by_code,
                scan_by_code=scan_by_code,
                issue_catalog=[],
                recent_changes=normalized_store["recent_changes"],
            )
        )
    base_child_by_id = {item["group_id"]: item for item in base_child_nodes}

    manual_issue_mapping_by_id = {
        item["issue_id"]: item
        for item in normalized_store["issue_mappings"]
    }
    issue_catalog: list[dict[str, Any]] = []
    for raw in issue_items:
        if bool(raw.get("hidden")):
            continue
        source_type = _source_type_from_tier(raw.get("source_tier"))
        if source_type not in {"official", "major_news"}:
            continue
        issue_id = _text(raw.get("issue_id") or raw.get("item_id"))
        if not issue_id:
            continue
        suggested_group_ids, suggested_confidence, suggested_reason = _issue_match_suggestions(
            issue=raw,
            child_groups=base_child_nodes,
        )
        manual = manual_issue_mapping_by_id.get(issue_id, {})
        resolved_group_ids = manual.get("linked_group_ids") or suggested_group_ids
        approved_state = _text(manual.get("approved_state")) or ("suggested" if suggested_group_ids else "unmapped")
        issue_age_days = _safe_float(manual.get("age_days"))
        if issue_age_days is None:
            issue_age_days = (
                _age_days(now, raw.get("published_at"))
                or _age_days(now, raw.get("updated_at"))
                or _age_days(now, raw.get("created_at"))
            )
        issue_catalog.append(
            {
                "issue_id": issue_id,
                "title": _text(raw.get("title") or raw.get("claim") or issue_id),
                "claim": _text(raw.get("claim") or raw.get("title") or issue_id),
                "source_type": _text(manual.get("source_type")) or source_type,
                "source_tier": _text(raw.get("source_tier")),
                "source_name": _text(raw.get("source_name")),
                "source_url": _text(raw.get("source_url")) or None,
                "published_at": _text(raw.get("published_at")) or None,
                "age_days": issue_age_days,
                "confidence": manual.get("confidence") if manual else suggested_confidence,
                "approved_state": approved_state,
                "matched_reason": _text(manual.get("matched_reason")) or suggested_reason,
                "llm_assisted": bool(manual.get("llm_assisted")),
                "suggested_group_ids": suggested_group_ids,
                "resolved_group_ids": resolved_group_ids,
                "affected_codes": sorted({_text(code).upper() for code in raw.get("affected_codes") or [] if _text(code)}),
                "reference_codes": sorted({_text(code).upper() for code in raw.get("reference_codes") or [] if _text(code)}),
                "affected_sector": _text(raw.get("affected_sector")) or None,
                "affected_industries": [_text(item) for item in raw.get("affected_industries") or [] if _text(item)],
                "affected_sub_industries": [_text(item) for item in raw.get("affected_sub_industries") or [] if _text(item)],
                "affected_themes": [_text(item) for item in raw.get("affected_themes") or [] if _text(item)],
            }
        )
    issue_catalog.sort(
        key=lambda item: (
            item.get("age_days") is None,
            float(item.get("age_days") or 9999.0),
            item.get("source_type") != "official",
            item.get("issue_id"),
        )
    )

    child_nodes: list[dict[str, Any]] = []
    for child in base_child_nodes:
        child_nodes.append(
            _group_metrics(
                group_id=child["group_id"],
                group_def=group_defs_by_id[child["group_id"]],
                member_codes=set(child.get("member_codes") or []),
                candidate_by_code=candidate_by_code,
                scan_by_code=scan_by_code,
                issue_catalog=issue_catalog,
                recent_changes=normalized_store["recent_changes"],
                issue_scope_group_ids={child["group_id"]},
            )
        )
    child_by_id = {item["group_id"]: item for item in child_nodes}

    parent_nodes: list[dict[str, Any]] = []
    for group in groups:
        if group.get("parent_group_id"):
            continue
        child_ids = child_ids_by_parent.get(group["group_id"], [])
        member_codes = {
            code
            for child_id in child_ids
            for code in child_memberships.get(child_id, set())
        }
        parent_node = _group_metrics(
            group_id=group["group_id"],
            group_def=group,
            member_codes=member_codes,
            candidate_by_code=candidate_by_code,
            scan_by_code=scan_by_code,
            issue_catalog=issue_catalog,
            recent_changes=normalized_store["recent_changes"],
            issue_scope_group_ids={group["group_id"], *child_ids},
        )
        parent_node["children"] = [
            child_by_id[child_id]
            for child_id in sorted(
                child_ids,
                key=lambda item: (
                    int(group_defs_by_id.get(item, {}).get("display_order") or 0),
                    _text(group_defs_by_id.get(item, {}).get("name")),
                ),
            )
            if child_id in child_by_id
        ]
        parent_nodes.append(parent_node)

    parent_nodes.sort(
        key=lambda item: (
            item.get("origin") != "user",
            int(item.get("display_order") or 0),
            -float(item.get("research_ctx_score") or 0.0),
            _text(item.get("name")),
        )
    )
    pending_issue_count = sum(
        1 for item in issue_catalog if _text(item.get("approved_state")) in {"suggested", "pending_review", "llm_draft"}
    )
    weekly_review_due_count = sum(
        1
        for item in issue_catalog
        if _text(item.get("approved_state")) in {"suggested", "pending_review", "llm_draft"}
        and (item.get("age_days") or 0.0) >= 7.0
    )
    return {
        "schema_version": 1,
        "shadow_only": True,
        "hierarchy_depth_limit": 1,
        "labels": {
            "research_ctx": "리서치 CTX",
            "execution_ctx": "실행 CTX(섀도우)",
        },
        "workflow": {
            "automatic_recommendation": "always_on",
            "review_cadence": "weekly",
            "llm_assist_available": bool(llm_assist_available),
            "weekly_review_due_count": weekly_review_due_count,
        },
        "counts": {
            "parent_count": len(parent_nodes),
            "child_count": len(child_nodes),
            "user_parent_count": sum(1 for item in parent_nodes if item.get("origin") == "user"),
            "user_child_count": sum(1 for item in child_nodes if item.get("origin") == "user"),
            "issue_count": len(issue_catalog),
            "official_issue_count": sum(1 for item in issue_catalog if item.get("source_type") == "official"),
            "major_news_issue_count": sum(1 for item in issue_catalog if item.get("source_type") == "major_news"),
            "pending_issue_count": pending_issue_count,
        },
        "group_catalog": [
            {
                "group_id": item["group_id"],
                "parent_group_id": item.get("parent_group_id"),
                "name": item.get("name"),
                "origin": item.get("origin"),
                "editable": bool(item.get("editable")),
            }
            for item in [*parent_nodes, *child_nodes]
        ],
        "parents": parent_nodes,
        "issue_catalog": issue_catalog[:80],
        "recent_changes": normalized_store["recent_changes"][:12],
    }
