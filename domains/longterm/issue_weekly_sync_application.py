from __future__ import annotations

import json
import hashlib
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

from .research_store_infra import LongTermIssueQueueStore


KST = timezone(timedelta(hours=9))


def _now_iso(now_provider: Callable[[], datetime]) -> str:
    return now_provider().astimezone(KST).isoformat(timespec="seconds")


def _load_state(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _save_state(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _normalize_issue_queue_item(raw: dict[str, Any], *, now_iso: str) -> dict[str, Any]:
    classification = raw.get("classification") if isinstance(raw.get("classification"), dict) else {}
    issue_id = str(raw.get("issue_id") or "").strip()
    if not issue_id:
        seed = "||".join(
            [
                str(raw.get("title") or raw.get("claim") or "").strip().lower(),
                str(raw.get("source_url") or "").strip().lower(),
                str(raw.get("published_at") or "").strip().lower(),
                ",".join(str(item).strip().upper() for item in raw.get("affected_codes") or [] if str(item).strip()),
                ",".join(str(item).strip().lower() for item in raw.get("affected_themes") or [] if str(item).strip()),
            ]
        )
        issue_id = f"issue-{hashlib.sha1(seed.encode('utf-8')).hexdigest()[:12]}"
    normalized = {
        "issue_id": issue_id,
        "title": str(raw.get("title") or raw.get("claim") or "").strip(),
        "claim": str(raw.get("claim") or raw.get("title") or "").strip(),
        "summary": str(raw.get("summary") or "").strip(),
        "corp_name": str(raw.get("corp_name") or "").strip(),
        "source_name": str(raw.get("source_name") or "").strip(),
        "source_url": str(raw.get("source_url") or "").strip(),
        "source_tier": str(raw.get("source_tier") or "other").strip(),
        "source_class": str(raw.get("source_class") or "").strip(),
        "collector_mode": str(raw.get("collector_mode") or "").strip(),
        "collected_at": raw.get("collected_at"),
        "published_at": raw.get("published_at"),
        "affected_sector": str(raw.get("affected_sector") or "").strip(),
        "affected_industries": [str(item).strip() for item in raw.get("affected_industries") or [] if str(item).strip()],
        "affected_sub_industries": [str(item).strip() for item in raw.get("affected_sub_industries") or [] if str(item).strip()],
        "affected_themes": [str(item).strip() for item in raw.get("affected_themes") or [] if str(item).strip()],
        "affected_codes": [str(item).strip() for item in raw.get("affected_codes") or [] if str(item).strip()],
        "reference_codes": [str(item).strip() for item in raw.get("reference_codes") or [] if str(item).strip()],
        "news_topic_id": str(raw.get("news_topic_id") or "").strip(),
        "news_topic_name": str(raw.get("news_topic_name") or "").strip(),
        "bridge_path": [str(item).strip() for item in raw.get("bridge_path") or [] if str(item).strip()],
        "bridge_upgrade_template": str(raw.get("bridge_upgrade_template") or "").strip(),
        "bridge_upgrade_next_action": str(raw.get("bridge_upgrade_next_action") or "").strip(),
        "bridge_seed_target": str(raw.get("bridge_seed_target") or "").strip(),
        "bridge_seed_followup": str(raw.get("bridge_seed_followup") or "").strip(),
        "bridge_audit_scope": str(raw.get("bridge_audit_scope") or "").strip(),
        "bridge_scope_priority": str(raw.get("bridge_scope_priority") or "").strip(),
        "bridge_taxonomy_target": str(raw.get("bridge_taxonomy_target") or "").strip(),
        "bridge_code_rule": str(raw.get("bridge_code_rule") or "").strip(),
        "status": str(raw.get("status") or "queued").strip() or "queued",
        "review_status": str(raw.get("review_status") or classification.get("review_status") or "pending").strip() or "pending",
        "classification": classification,
        "created_at": str(raw.get("created_at") or now_iso),
        "updated_at": now_iso,
        "classified_at": raw.get("classified_at"),
        "promoted_at": raw.get("promoted_at"),
    }
    return _apply_mapping_defaults(_apply_official_seed_defaults(normalized))


def _repair_queue_item(raw: dict[str, Any]) -> dict[str, Any]:
    base_updated_at = str(raw.get("updated_at") or raw.get("created_at") or datetime.now(KST).isoformat(timespec="seconds"))
    repaired = _normalize_issue_queue_item(raw, now_iso=base_updated_at)
    classification = raw.get("classification") if isinstance(raw.get("classification"), dict) else {}
    if classification:
        repaired = _project_issue_classification_to_raw(repaired, classification)
        merged_classification = dict(classification)
        for field in (
            "source_class",
            "news_topic_id",
            "news_topic_name",
            "entity_match_method",
            "bridge_upgrade_template",
            "bridge_upgrade_next_action",
            "bridge_seed_target",
            "bridge_seed_followup",
            "bridge_audit_scope",
            "bridge_scope_priority",
            "bridge_taxonomy_target",
            "bridge_code_rule",
            "affected_sector",
        ):
            value = str(merged_classification.get(field) or "").strip()
            if value:
                continue
            repaired_value = str(repaired.get(field) or "").strip()
            if repaired_value:
                merged_classification[field] = repaired_value
        for field in (
            "bridge_path",
            "matched_aliases",
            "matched_company_aliases",
            "affected_industries",
            "affected_sub_industries",
            "affected_themes",
            "affected_codes",
            "reference_codes",
        ):
            values = [str(item).strip() for item in merged_classification.get(field) or [] if str(item).strip()]
            if values:
                continue
            repaired_values = [str(item).strip() for item in repaired.get(field) or [] if str(item).strip()]
            if repaired_values:
                merged_classification[field] = repaired_values
        repaired["classification"] = merged_classification
    repaired["created_at"] = str(raw.get("created_at") or repaired.get("created_at") or base_updated_at)
    repaired["updated_at"] = str(raw.get("updated_at") or repaired.get("updated_at") or base_updated_at)
    repaired["classified_at"] = raw.get("classified_at") if "classified_at" in raw else repaired.get("classified_at")
    repaired["promoted_at"] = raw.get("promoted_at") if "promoted_at" in raw else repaired.get("promoted_at")
    return repaired


def _repair_queue_payload(queue_payload: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    items = [item for item in queue_payload.get("items", []) if isinstance(item, dict)]
    repaired_items = [_repair_queue_item(item) for item in items]
    repaired_payload = {
        key: value
        for key, value in queue_payload.items()
        if key not in {"schema_version", "items"}
    }
    repaired_payload["schema_version"] = int(queue_payload.get("schema_version") or 1)
    repaired_payload["items"] = repaired_items
    return repaired_payload, repaired_items != items


def _load_queue_payload(queue_store: LongTermIssueQueueStore, *, persist_repairs: bool) -> dict[str, Any]:
    queue_payload = queue_store.load()
    repaired_payload, changed = _repair_queue_payload(queue_payload)
    if changed and persist_repairs:
        queue_store.save(repaired_payload)
    return repaired_payload


def _project_issue_classification_to_raw(raw: dict[str, Any], classification: dict[str, Any]) -> dict[str, Any]:
    copied = dict(raw)
    if not isinstance(classification, dict):
        return _apply_mapping_defaults(_apply_official_seed_defaults(copied))

    string_fields = (
        "source_class",
        "news_topic_id",
        "news_topic_name",
        "entity_match_method",
        "bridge_upgrade_template",
        "bridge_upgrade_next_action",
        "bridge_seed_target",
        "bridge_seed_followup",
        "bridge_audit_scope",
        "bridge_scope_priority",
        "bridge_taxonomy_target",
        "bridge_code_rule",
        "affected_sector",
    )
    list_fields = (
        "bridge_path",
        "matched_aliases",
        "matched_company_aliases",
        "affected_industries",
        "affected_sub_industries",
        "affected_themes",
        "affected_codes",
        "reference_codes",
    )

    for field in string_fields:
        value = str(classification.get(field) or "").strip()
        if value:
            copied[field] = value

    for field in list_fields:
        values = [str(item).strip() for item in classification.get(field) or [] if str(item).strip()]
        if values:
            copied[field] = values

    copied.pop("mapping_method", None)
    copied.pop("review_required", None)

    return _apply_mapping_defaults(_apply_official_seed_defaults(copied))


def _upsert_queue(queue_payload: dict[str, Any], items: list[dict[str, Any]], *, now_iso: str) -> dict[str, Any]:
    existing = {
        str(item.get("issue_id") or "").strip(): item
        for item in queue_payload.get("items", [])
        if isinstance(item, dict) and str(item.get("issue_id") or "").strip()
    }
    for raw in items:
        if not isinstance(raw, dict):
            continue
        normalized = _normalize_issue_queue_item(raw, now_iso=now_iso)
        issue_id = str(normalized.get("issue_id") or "").strip()
        if not issue_id:
            continue
        previous = existing.get(issue_id, {})
        normalized["created_at"] = str(previous.get("created_at") or normalized.get("created_at") or now_iso)
        if "collector_mode" not in raw:
            normalized["collector_mode"] = str(previous.get("collector_mode") or normalized.get("collector_mode") or "").strip()
        if "collected_at" not in raw:
            normalized["collected_at"] = previous.get("collected_at") or normalized.get("collected_at")
        if previous.get("classification") and not normalized.get("classification"):
            normalized["classification"] = previous.get("classification")
            normalized["review_status"] = str(previous.get("review_status") or normalized.get("review_status") or "pending")
            normalized["classified_at"] = previous.get("classified_at")
            normalized["promoted_at"] = previous.get("promoted_at")
        existing[issue_id] = normalized
    return {"schema_version": 1, "items": sorted(existing.values(), key=lambda item: str(item.get("updated_at") or ""), reverse=True)}


def _issue_mapping_method(raw: dict[str, Any]) -> str:
    classification = raw.get("classification") if isinstance(raw.get("classification"), dict) else {}
    affected_codes = [str(item).strip().upper() for item in (classification.get("affected_codes") or raw.get("affected_codes") or []) if str(item).strip()]
    entity_match_method = str(classification.get("entity_match_method") or raw.get("entity_match_method") or "").strip()
    if affected_codes:
        return "alias_match" if entity_match_method == "name_alias" else "exact_code"
    affected_sub_industries = [str(item).strip() for item in (classification.get("affected_sub_industries") or raw.get("affected_sub_industries") or []) if str(item).strip()]
    affected_industries = [str(item).strip() for item in (classification.get("affected_industries") or raw.get("affected_industries") or []) if str(item).strip()]
    theme_id = str(classification.get("theme_id") or raw.get("theme_id") or "").strip()
    affected_sector = str(classification.get("affected_sector") or raw.get("affected_sector") or "").strip()
    if affected_sub_industries:
        return "sub_industry_bridge"
    if affected_industries:
        return "industry_bridge"
    if theme_id:
        return "theme_bridge"
    if affected_sector:
        return "sector_bridge"
    return "weak_signal"


def _is_kind_source(*, source_name: str, source_url: str) -> bool:
    return source_name in {"kind", "kind.krx.co.kr"} or "kind.krx" in source_name or "kind.krx" in source_url


def _is_opendart_source(*, source_name: str, source_url: str) -> bool:
    return (
        source_name in {"opendart", "opendart.fss.or.kr", "dart.fss.or.kr"}
        or "opendart" in source_name
        or "dart.fss.or.kr" in source_name
        or "dart.fss.or.kr" in source_url
        or "opendart.fss.or.kr" in source_url
    )


def _is_krx_market_source(*, source_name: str, source_url: str) -> bool:
    return source_name in {"krx", "data.krx.co.kr"} or "data.krx.co.kr" in source_name or "data.krx.co.kr" in source_url


def _official_topic_seed_contract(*, news_topic_id: str, audit_scope: str, scope_priority: str) -> dict[str, Any]:
    if news_topic_id == "market_breadth_official":
        return {
            "source_class": "sector_news",
            "news_topic_id": "market_breadth_official",
            "news_topic_name": "Market breadth / trading value",
            "bridge_path": ["source:exchange", "topic:market_breadth_official", "industry:Exchange", "sub:Market breadth", "chain:Trading value"],
            "bridge_upgrade_template": "exchange bridge",
            "bridge_upgrade_next_action": "news-topic alias first",
            "bridge_seed_target": "seed market-breadth topic + exchange taxonomy",
            "bridge_seed_followup": "attach code only after company-level follow-on evidence",
            "affected_sector": "exchange",
            "affected_industries": ["Exchange"],
            "affected_sub_industries": ["Market breadth"],
            "bridge_audit_scope": audit_scope or "market-wide official context",
            "bridge_scope_priority": scope_priority or "outside initial 90% target",
            "bridge_taxonomy_target": "exchange > market breadth",
            "bridge_code_rule": "wait for issuer-linked follow-on evidence before attaching a stock code",
        }
    if news_topic_id == "issuer_notice_official":
        return {
            "source_class": "issuer_event",
            "news_topic_id": "issuer_notice_official",
            "news_topic_name": "Issuer notice / exchange disclosure",
            "bridge_path": ["source:exchange", "topic:issuer_notice_official", "industry:Disclosure", "sub:Issuer notice", "chain:Single-company exchange notice"],
            "bridge_upgrade_template": "exchange bridge",
            "bridge_upgrade_next_action": "news-topic alias first",
            "bridge_seed_target": "seed issuer-notice topic + disclosure taxonomy",
            "bridge_seed_followup": "attach issuer code from the single-company exchange notice",
            "affected_sector": "disclosure",
            "affected_industries": ["Disclosure"],
            "affected_sub_industries": ["Issuer notice"],
            "bridge_audit_scope": audit_scope or "generic official directory context",
            "bridge_scope_priority": scope_priority or "outside initial 90% target",
            "bridge_taxonomy_target": "disclosure > issuer notice",
            "bridge_code_rule": "wait for an issuer-clear exchange notice before attaching a stock code",
        }
    if news_topic_id == "issuer_filing_official":
        return {
            "source_class": "issuer_event",
            "news_topic_id": "issuer_filing_official",
            "news_topic_name": "Issuer filing / disclosure",
            "bridge_path": ["source:disclosure", "topic:issuer_filing_official", "industry:Disclosure", "sub:Filing", "chain:Issuer filing document"],
            "bridge_upgrade_template": "disclosure bridge",
            "bridge_upgrade_next_action": "news-topic alias first",
            "bridge_seed_target": "seed filing topic + disclosure taxonomy",
            "bridge_seed_followup": "attach issuer code from the filing document",
            "affected_sector": "disclosure",
            "affected_industries": ["Disclosure"],
            "affected_sub_industries": ["Filing"],
            "bridge_audit_scope": audit_scope or "generic official directory context",
            "bridge_scope_priority": scope_priority or "outside initial 90% target",
            "bridge_taxonomy_target": "disclosure > filing",
            "bridge_code_rule": "wait for an issuer-clear filing before attaching a stock code",
        }
    return {}


def _issue_official_scope_contract(raw: dict[str, Any]) -> dict[str, str | None]:
    classification = raw.get("classification") if isinstance(raw.get("classification"), dict) else {}
    source_name = str(raw.get("source_name") or "").strip().lower()
    source_url = str(raw.get("source_url") or "").strip().lower()
    title = str(raw.get("title") or raw.get("claim") or "").strip()
    news_topic_id = str(classification.get("news_topic_id") or raw.get("news_topic_id") or "").strip()
    generic_hints = (
        "공식 채널입니다",
        "공식 출처입니다",
        "메타데이터와 원문 문서를 제공합니다",
    )
    is_kind = _is_kind_source(source_name=source_name, source_url=source_url)
    is_dart = _is_opendart_source(source_name=source_name, source_url=source_url)
    is_krx_market = _is_krx_market_source(source_name=source_name, source_url=source_url)
    is_generic_directory = (is_kind or is_dart) and any(hint in title for hint in generic_hints)
    if is_generic_directory:
        return {"bridge_audit_scope": "generic official directory context", "bridge_scope_priority": "outside initial 90% target"}
    if news_topic_id in {"issuer_notice_official", "issuer_filing_official"}:
        return {"bridge_audit_scope": "issuer-clear official update", "bridge_scope_priority": "inside initial 90% target"}
    if news_topic_id == "market_breadth_official":
        return {"bridge_audit_scope": "market-wide official context", "bridge_scope_priority": "outside initial 90% target"}
    if is_krx_market:
        return {"bridge_audit_scope": "market-wide official context", "bridge_scope_priority": "outside initial 90% target"}
    if is_kind or is_dart:
        return {"bridge_audit_scope": "issuer-clear official update", "bridge_scope_priority": "inside initial 90% target"}
    return {"bridge_audit_scope": None, "bridge_scope_priority": None}


def _issue_official_seed_contract(raw: dict[str, Any]) -> dict[str, Any]:
    source_name = str(raw.get("source_name") or "").strip().lower()
    source_url = str(raw.get("source_url") or "").strip().lower()
    classification = raw.get("classification") if isinstance(raw.get("classification"), dict) else {}
    news_topic_id = str(classification.get("news_topic_id") or raw.get("news_topic_id") or "").strip()
    scope_contract = _issue_official_scope_contract(raw)
    audit_scope = str(scope_contract.get("bridge_audit_scope") or "").strip()
    scope_priority = str(scope_contract.get("bridge_scope_priority") or "").strip()
    explicit_topic_seed = _official_topic_seed_contract(
        news_topic_id=news_topic_id,
        audit_scope=audit_scope,
        scope_priority=scope_priority,
    )
    if explicit_topic_seed:
        return explicit_topic_seed
    if _is_kind_source(source_name=source_name, source_url=source_url):
        return _official_topic_seed_contract(
            news_topic_id="issuer_notice_official",
            audit_scope=audit_scope,
            scope_priority=scope_priority,
        )
    if _is_opendart_source(source_name=source_name, source_url=source_url):
        return _official_topic_seed_contract(
            news_topic_id="issuer_filing_official",
            audit_scope=audit_scope,
            scope_priority=scope_priority,
        )
    if _is_krx_market_source(source_name=source_name, source_url=source_url):
        return _official_topic_seed_contract(
            news_topic_id="market_breadth_official",
            audit_scope=audit_scope,
            scope_priority=scope_priority,
        )
    return {}


def _apply_official_seed_defaults(raw: dict[str, Any]) -> dict[str, Any]:
    copied = dict(raw)
    seed = _issue_official_seed_contract(copied)
    if not seed:
        return copied
    for field in (
        "source_class",
        "news_topic_id",
        "news_topic_name",
        "bridge_upgrade_template",
        "bridge_upgrade_next_action",
        "bridge_seed_target",
        "bridge_seed_followup",
        "bridge_audit_scope",
        "bridge_scope_priority",
        "bridge_taxonomy_target",
        "bridge_code_rule",
        "affected_sector",
    ):
        value = str(copied.get(field) or "").strip()
        if value:
            continue
        seeded = str(seed.get(field) or "").strip()
        if seeded:
            copied[field] = seeded
    for field in ("bridge_path", "affected_industries", "affected_sub_industries"):
        values = [str(item).strip() for item in copied.get(field) or [] if str(item).strip()]
        if values:
            continue
        seeded_values = [str(item).strip() for item in seed.get(field) or [] if str(item).strip()]
        if seeded_values:
            copied[field] = seeded_values
    return copied


def _apply_mapping_defaults(raw: dict[str, Any]) -> dict[str, Any]:
    copied = dict(raw)
    classification = copied.get("classification") if isinstance(copied.get("classification"), dict) else {}
    mapping_method = str(copied.get("mapping_method") or "").strip() or _issue_mapping_method(copied)
    copied["mapping_method"] = mapping_method
    if not str(copied.get("entity_match_method") or "").strip():
        affected_codes = [str(item).strip() for item in (classification.get("affected_codes") or copied.get("affected_codes") or []) if str(item).strip()]
        matched_company_aliases = [str(item).strip() for item in (classification.get("matched_company_aliases") or copied.get("matched_company_aliases") or []) if str(item).strip()]
        if mapping_method == "exact_code" and affected_codes:
            copied["entity_match_method"] = "explicit_code"
        elif mapping_method == "alias_match" and matched_company_aliases:
            copied["entity_match_method"] = "name_alias"
    if not str(copied.get("entity_match_method") or "").strip():
        official_scope = _issue_official_scope_contract(copied)
        if str(official_scope.get("bridge_audit_scope") or "").strip() == "generic official directory context":
            copied["entity_match_method"] = "source_directory"
    if "review_required" not in copied or copied.get("review_required") is None:
        review_status = str(copied.get("review_status") or "").strip()
        copied["review_required"] = bool(review_status in {"pending", "queued", "ai_draft"}) and mapping_method not in {"exact_code", "alias_match"}
    return copied


def _issue_response_item(raw: dict[str, Any]) -> dict[str, Any]:
    classification = raw.get("classification") if isinstance(raw.get("classification"), dict) else {}
    affected_codes = [str(item).strip().upper() for item in (classification.get("affected_codes") or raw.get("affected_codes") or []) if str(item).strip()]
    mapping_method = _issue_mapping_method(raw)
    review_status = str(raw.get("review_status") or "").strip()
    official_scope_contract = _issue_official_scope_contract(raw)
    return {
        **raw,
        "mapping_method": mapping_method,
        "review_required": bool(review_status in {"pending", "queued", "ai_draft"}) and mapping_method not in {"exact_code", "alias_match"},
        "bridge_audit_scope": official_scope_contract.get("bridge_audit_scope"),
        "bridge_scope_priority": official_scope_contract.get("bridge_scope_priority"),
        "affected_codes": affected_codes,
    }


def _build_issue_collect_summary(
    items: list[dict[str, Any]],
    *,
    captured_at: str,
    collected_count: int,
    classified_count: int,
    collector_mode: str,
    source_readiness: dict[str, Any] | None = None,
) -> dict[str, Any]:
    issuer_clear_items = [item for item in items if str(item.get("bridge_audit_scope") or "") == "issuer-clear official update"]
    issuer_clear_exact_code = [item for item in issuer_clear_items if str(item.get("mapping_method") or "") == "exact_code"]
    issuer_clear_alias_match = [item for item in issuer_clear_items if str(item.get("mapping_method") or "") == "alias_match"]
    issuer_clear_still_review = [
        item
        for item in issuer_clear_items
        if bool(item.get("review_required")) and str(item.get("mapping_method") or "") not in {"exact_code", "alias_match"}
    ]
    generic_official = [item for item in items if str(item.get("bridge_audit_scope") or "") == "generic official directory context"]
    issuer_clear_visible_count = len(issuer_clear_items)
    issuer_clear_bridge_rate = (
        round((len(issuer_clear_exact_code) + len(issuer_clear_alias_match)) / issuer_clear_visible_count, 3)
        if issuer_clear_visible_count > 0
        else None
    )
    normalized_source_readiness: dict[str, dict[str, Any]] = {}
    if isinstance(source_readiness, dict):
        for raw_key, raw_value in source_readiness.items():
            if not isinstance(raw_value, dict):
                continue
            key = str(raw_key or "").strip()
            if not key:
                continue
            normalized_source_readiness[key] = {
                "source_name": str(raw_value.get("source_name") or key).strip() or key,
                "topic_key": str(raw_value.get("topic_key") or "").strip() or None,
                "enabled": bool(raw_value.get("enabled")),
                "status": str(raw_value.get("status") or "").strip() or ("ready" if bool(raw_value.get("enabled")) else "unknown"),
                "message": str(raw_value.get("message") or "").strip(),
            }

    payload = {
        "captured_at": captured_at,
        "collector_mode": str(collector_mode or "rule_based").strip() or "rule_based",
        "collected_count": max(0, int(collected_count)),
        "classified_count": max(0, int(classified_count)),
        "issuer_clear_visible_count": issuer_clear_visible_count,
        "issuer_clear_exact_code_count": len(issuer_clear_exact_code),
        "issuer_clear_alias_match_count": len(issuer_clear_alias_match),
        "issuer_clear_still_review_count": len(issuer_clear_still_review),
        "generic_official_count": len(generic_official),
        "issuer_clear_bridge_rate": issuer_clear_bridge_rate,
        "mapping_method_counts": dict(Counter(str(item.get("mapping_method") or "unknown") for item in items)),
        "source_counts": dict(Counter(str(item.get("source_name") or "unknown") for item in items)),
    }
    if normalized_source_readiness:
        payload["source_readiness"] = normalized_source_readiness
    return payload


def run_weekly_issue_sync(
    *,
    collector: Any,
    classifier: Any,
    queue_store: LongTermIssueQueueStore,
    state_path: Path,
    now_provider: Callable[[], datetime] | None = None,
    expected_weekday: int = 2,
    force: bool = False,
    save_results: bool = True,
    theme_ids: list[str] | None = None,
    codes: list[str] | None = None,
    include_theme_news: bool | None = None,
    include_stock_events: bool | None = None,
    max_themes: int = 5,
    max_codes: int = 20,
) -> dict[str, Any]:
    now_provider = now_provider or (lambda: datetime.now(KST))
    now = now_provider().astimezone(KST)
    now_iso = _now_iso(now_provider)
    run_date = now.date().isoformat()
    state = _load_state(state_path)

    if not force and now.weekday() != int(expected_weekday):
        return {
            "status": "skipped_wrong_weekday",
            "run_date": run_date,
            "expected_weekday": int(expected_weekday),
            "actual_weekday": now.weekday(),
        }

    if not force and str(state.get("last_run_date") or "") == run_date:
        return {
            "status": "skipped_already_ran_today",
            "run_date": run_date,
            "last_status": str(state.get("last_status") or ""),
        }

    effective_include_theme_news = bool(include_theme_news) if include_theme_news is not None else (bool(theme_ids) or not bool(codes))
    effective_include_stock_events = bool(include_stock_events) if include_stock_events is not None else bool(codes)

    collection = collector.collect(
        theme_ids=theme_ids,
        codes=codes,
        include_theme_news=effective_include_theme_news,
        include_stock_events=effective_include_stock_events,
        max_themes=max_themes,
        max_codes=max_codes,
    )
    collected_items = [item for item in collection.get("items", []) if isinstance(item, dict)]
    queue_payload = _upsert_queue(_load_queue_payload(queue_store, persist_repairs=save_results), collected_items, now_iso=now_iso)

    classified_count = 0
    updated_items: list[dict[str, Any]] = []
    for item in queue_payload.get("items", []):
        copied = dict(item)
        issue_id = str(copied.get("issue_id") or "").strip()
        should_classify = issue_id in {str(raw.get("issue_id") or "").strip() for raw in collected_items}
        if should_classify:
            copied["classification"] = classifier.classify_issue(copied)
            copied = _project_issue_classification_to_raw(copied, copied["classification"])
            copied["review_status"] = "ai_draft"
            copied["classified_at"] = copied["classification"].get("classified_at") or now_iso
            copied["updated_at"] = now_iso
            classified_count += 1
        updated_items.append(copied)
    collected_issue_ids = {str(raw.get("issue_id") or "").strip() for raw in collected_items if str(raw.get("issue_id") or "").strip()}
    collected_response_items = [
        _issue_response_item(item)
        for item in updated_items
        if str(item.get("issue_id") or "").strip() in collected_issue_ids
    ]
    queue_payload = {
        "schema_version": 1,
        "items": updated_items,
        "last_collect_summary": _build_issue_collect_summary(
            collected_response_items,
            captured_at=str(collection.get("collected_at") or now_iso),
            collected_count=len(collected_items),
            classified_count=classified_count,
            collector_mode=str(collection.get("collector_mode") or "rule_based"),
            source_readiness=collection.get("source_readiness") if isinstance(collection.get("source_readiness"), dict) else None,
        ),
    }

    if save_results:
        queue_store.save(queue_payload)
        _save_state(
            state_path,
            {
                "last_run_date": run_date,
                "last_status": "ok",
                "updated_at": now_iso,
                "collected_count": len(collected_items),
                "classified_count": classified_count,
            },
        )

    return {
        "status": "ok",
        "run_date": run_date,
        "collected_at": collection.get("collected_at") or now_iso,
        "collector_mode": collection.get("collector_mode") or "rule_based",
        "stats": collection.get("stats") or {},
        "collected_count": len(collected_items),
        "classified_count": classified_count,
        "collector": {
            "collected_at": collection.get("collected_at") or now_iso,
            "collector_mode": collection.get("collector_mode") or "rule_based",
            "stats": collection.get("stats") or {},
            "source_readiness": collection.get("source_readiness") if isinstance(collection.get("source_readiness"), dict) else {},
            "scoped_summary": queue_payload.get("last_collect_summary"),
        },
        "queue": queue_payload,
    }
