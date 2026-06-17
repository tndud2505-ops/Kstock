from __future__ import annotations

from datetime import datetime, timedelta
import json
from pathlib import Path
import re
from typing import Any, Callable

from domains.events.ai4finance_upstream_domain import build_ai4finance_vendor_snapshot
from domains.events.event_store_infra import EventStore
from domains.longterm.research_store_infra import LongTermIssueQueueStore, LongTermResearchStore

from .research_shared_models import ResearchNormalizedItem

DEFAULT_EVENT_CACHE_FRESHNESS_MINUTES = 30
DEFAULT_LONGTERM_ENTITY_ALIAS_PATH = Path("config/longterm_entity_aliases.json")


class ResearchSharedService:
    _INLINE_CODE_PATTERN = re.compile(r"(?<!\d)(\d{6})(?!\d)")
    _COMPANY_MARKER_PATTERN = re.compile(r"(주식회사|유한회사|합자회사|합명회사|㈜|\(주\)|주\))", re.IGNORECASE)
    _COMPANY_TEXT_CLEAN_PATTERN = re.compile(r"[^0-9A-Za-z가-힣]+")
    _OFFICIAL_BRIDGE_SEEDS: dict[str, dict[str, Any]] = {
        "https://data.krx.co.kr/contents/mdc/main/main/index.cmd": {
            "news_topic_id": "market_breadth_official",
            "news_topic_name": "Market breadth / trading value",
            "bridge_path": [
                "source:exchange",
                "topic:market_breadth_official",
                "industry:Exchange",
                "sub:Market breadth",
                "chain:Trading value",
            ],
            "bridge_upgrade_template": "exchange bridge",
            "bridge_upgrade_next_action": "news-topic alias first",
            "bridge_seed_target": "seed market-breadth topic + exchange taxonomy",
            "bridge_seed_followup": "attach code only after company-level follow-on evidence",
            "bridge_audit_scope": "market-wide official context",
            "bridge_scope_priority": "outside initial 90% target",
            "bridge_taxonomy_target": "exchange > market breadth",
            "bridge_code_rule": "wait for issuer-linked follow-on evidence before attaching a stock code",
            "affected_sector": "exchange",
            "affected_industries": ["Exchange"],
            "affected_sub_industries": ["Market breadth"],
        },
        "https://kind.krx.co.kr/": {
            "news_topic_id": "issuer_notice_official",
            "news_topic_name": "Issuer notice / exchange disclosure",
            "bridge_path": [
                "source:exchange",
                "topic:issuer_notice_official",
                "industry:Disclosure",
                "sub:Issuer notice",
                "chain:Single-company exchange notice",
            ],
            "bridge_upgrade_template": "exchange bridge",
            "bridge_upgrade_next_action": "news-topic alias first",
            "bridge_seed_target": "seed issuer-notice topic + disclosure taxonomy",
            "bridge_seed_followup": "attach issuer code from the single-company exchange notice",
            "bridge_audit_scope": "issuer-clear official update",
            "bridge_scope_priority": "inside initial 90% target",
            "bridge_taxonomy_target": "disclosure > issuer notice",
            "bridge_code_rule": "single-company exchange notice should attach the issuer code",
            "affected_sector": "disclosure",
            "affected_industries": ["Disclosure"],
            "affected_sub_industries": ["Issuer notice"],
        },
        "https://opendart.fss.or.kr/intro/main.do": {
            "news_topic_id": "issuer_filing_official",
            "news_topic_name": "Issuer filing / disclosure",
            "bridge_path": [
                "source:disclosure",
                "topic:issuer_filing_official",
                "industry:Disclosure",
                "sub:Filing",
                "chain:Issuer filing document",
            ],
            "bridge_upgrade_template": "disclosure bridge",
            "bridge_upgrade_next_action": "news-topic alias first",
            "bridge_seed_target": "seed filing topic + disclosure taxonomy",
            "bridge_seed_followup": "attach issuer code from the filing company",
            "bridge_audit_scope": "issuer-clear official update",
            "bridge_scope_priority": "inside initial 90% target",
            "bridge_taxonomy_target": "disclosure > filing",
            "bridge_code_rule": "filing company should attach the issuer code",
            "affected_sector": "disclosure",
            "affected_industries": ["Disclosure"],
            "affected_sub_industries": ["Filing"],
        },
    }
    _GENERIC_OFFICIAL_DIRECTORY_HINTS = (
        "\uacf5\uc2dd \ucc44\ub110\uc785\ub2c8\ub2e4",
        "\uacf5\uc2dd \ucd9c\ucc98\uc785\ub2c8\ub2e4",
        "\uba54\ud0c0\ub370\uc774\ud130\uc640 \uc6d0\ubb38 \ubb38\uc11c\ub97c \uc81c\uacf5\ud569\ub2c8\ub2e4",
    )

    def __init__(
        self,
        *,
        longterm_store: LongTermResearchStore,
        issue_queue_store: LongTermIssueQueueStore,
        event_store: EventStore,
        upstream_snapshot_loader: Callable[[], dict[str, Any]] | None = None,
        entity_alias_loader: Callable[[], dict[str, Any]] | None = None,
    ) -> None:
        self._longterm_store = longterm_store
        self._issue_queue_store = issue_queue_store
        self._event_store = event_store
        self._upstream_snapshot_loader = upstream_snapshot_loader or build_ai4finance_vendor_snapshot
        self._entity_alias_loader = entity_alias_loader or self._load_entity_alias_payload

    @staticmethod
    def _dict_list(value: Any) -> list[dict[str, Any]]:
        if not isinstance(value, list):
            return []
        return [item for item in value if isinstance(item, dict)]

    @staticmethod
    def _text(value: Any) -> str:
        return str(value or "").strip()

    @staticmethod
    def _parse_iso(value: Any) -> datetime | None:
        text = str(value or "").strip()
        if not text:
            return None
        try:
            return datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            return None

    @staticmethod
    def _coerce_codes(item: dict[str, Any]) -> list[str]:
        raw = item.get("affected_codes")
        if isinstance(raw, list):
            return [str(code).strip().upper() for code in raw if str(code).strip()]
        text = str(raw or "").strip().upper()
        return [text] if text else []

    @staticmethod
    def _coerce_text_list(value: Any) -> list[str]:
        if isinstance(value, list):
            return [str(item).strip() for item in value if str(item).strip()]
        text = str(value or "").strip()
        return [text] if text else []

    @classmethod
    def _extract_inline_codes(cls, *values: Any) -> list[str]:
        codes: list[str] = []
        for value in values:
            text = str(value or "").strip()
            if not text:
                continue
            for match in cls._INLINE_CODE_PATTERN.findall(text):
                code = str(match).strip().upper()
                if code and code not in codes:
                    codes.append(code)
        return codes

    @classmethod
    def _normalize_company_text(cls, value: Any) -> str:
        text = str(value or "").strip()
        if not text:
            return ""
        text = cls._COMPANY_MARKER_PATTERN.sub("", text)
        text = cls._COMPANY_TEXT_CLEAN_PATTERN.sub("", text)
        return text.lower()

    @classmethod
    def _is_usable_alias(cls, value: Any) -> bool:
        return len(cls._normalize_company_text(value)) >= 2

    @classmethod
    def _resolve_candidate_codes_from_title(cls, title: Any, candidates: list[dict[str, Any]]) -> tuple[list[str], list[str]]:
        text = str(title or "").strip()
        if not text:
            return [], []
        normalized_text = cls._normalize_company_text(text)
        matches: list[tuple[str, str]] = []
        for candidate in candidates:
            code = str(candidate.get("code") or "").strip().upper()
            name = str(candidate.get("name") or "").strip()
            if not code or not name or len(name) < 2:
                continue
            alias_values = [name, *(cls._coerce_text_list(candidate.get("aliases")))]
            for alias in alias_values:
                alias_text = str(alias or "").strip()
                if not alias_text or not cls._is_usable_alias(alias_text):
                    continue
                normalized_alias = cls._normalize_company_text(alias_text)
                if alias_text in text or (normalized_alias and normalized_alias in normalized_text):
                    matches.append((code, alias_text))
        unique_codes: list[str] = []
        unique_names: list[str] = []
        for code, name in matches:
            if code not in unique_codes:
                unique_codes.append(code)
            if name not in unique_names:
                unique_names.append(name)
        if len(unique_codes) != 1:
            return [], []
        return unique_codes, unique_names

    @classmethod
    def _resolve_candidate_codes_from_texts(cls, values: list[Any], candidates: list[dict[str, Any]]) -> tuple[list[str], list[str]]:
        parts = [str(value or "").strip() for value in values if str(value or "").strip()]
        if not parts:
            return [], []
        merged = " ".join(parts)
        return cls._resolve_candidate_codes_from_title(merged, candidates)

    @classmethod
    def _official_bridge_seed(
        cls,
        source_url: Any,
        source_name: Any = None,
        news_topic_id: Any = None,
    ) -> dict[str, Any]:
        normalized_url = str(source_url or "").strip().lower()
        normalized_name = str(source_name or "").strip().lower()
        normalized_topic = str(news_topic_id or "").strip()
        if normalized_topic == "issuer_notice_official":
            return dict(cls._OFFICIAL_BRIDGE_SEEDS["https://kind.krx.co.kr/"])
        if normalized_topic == "issuer_filing_official":
            return dict(cls._OFFICIAL_BRIDGE_SEEDS["https://opendart.fss.or.kr/intro/main.do"])
        if normalized_topic == "market_breadth_official":
            return dict(cls._OFFICIAL_BRIDGE_SEEDS["https://data.krx.co.kr/contents/mdc/main/main/index.cmd"])
        if normalized_url:
            seeded = cls._OFFICIAL_BRIDGE_SEEDS.get(normalized_url)
            if seeded:
                return dict(seeded)
        if "kind.krx.co.kr" in normalized_url or normalized_name in {"kind", "kind.krx.co.kr"} or "kind.krx" in normalized_name:
            return dict(cls._OFFICIAL_BRIDGE_SEEDS["https://kind.krx.co.kr/"])
        if (
            "opendart" in normalized_url
            or "dart.fss.or.kr" in normalized_url
            or normalized_name in {"opendart", "opendart.fss.or.kr", "dart.fss.or.kr"}
            or "opendart" in normalized_name
            or "dart.fss.or.kr" in normalized_name
        ):
            return dict(cls._OFFICIAL_BRIDGE_SEEDS["https://opendart.fss.or.kr/intro/main.do"])
        if "data.krx.co.kr" in normalized_url or normalized_name in {"krx", "data.krx.co.kr"} or "data.krx.co.kr" in normalized_name:
            return dict(cls._OFFICIAL_BRIDGE_SEEDS["https://data.krx.co.kr/contents/mdc/main/main/index.cmd"])
        return {}

    @classmethod
    def _generic_official_directory_overrides(
        cls,
        *,
        title: Any,
        published_at: Any,
        affected_codes: list[str],
        source_url: Any,
        source_name: Any = None,
    ) -> dict[str, Any]:
        normalized_source = str(source_url or "").strip().lower()
        normalized_name = str(source_name or "").strip().lower()
        is_kind = "kind.krx" in normalized_source or normalized_name in {"kind", "kind.krx.co.kr"} or "kind.krx" in normalized_name
        is_dart = (
            "opendart" in normalized_source
            or "dart.fss.or.kr" in normalized_source
            or normalized_name in {"opendart", "opendart.fss.or.kr", "dart.fss.or.kr"}
            or "opendart" in normalized_name
            or "dart.fss.or.kr" in normalized_name
        )
        if not is_kind and not is_dart:
            return {}
        if cls._text(published_at):
            return {}
        if affected_codes:
            return {}
        normalized_title = cls._text(title)
        if not normalized_title:
            return {}
        if not any(hint in normalized_title for hint in cls._GENERIC_OFFICIAL_DIRECTORY_HINTS):
            return {}
        if is_kind:
            return {
                "bridge_audit_scope": "generic official directory context",
                "bridge_scope_priority": "outside initial 90% target",
                "bridge_upgrade_next_action": "collect issuer-clear row first",
                "bridge_code_rule": "wait for an issuer-clear exchange notice before attaching a stock code",
            }
        return {
            "bridge_audit_scope": "generic official directory context",
            "bridge_scope_priority": "outside initial 90% target",
            "bridge_upgrade_next_action": "collect issuer-clear row first",
            "bridge_code_rule": "wait for an issuer-clear filing before attaching a stock code",
        }

    @staticmethod
    def _load_entity_alias_payload() -> dict[str, Any]:
        path = DEFAULT_LONGTERM_ENTITY_ALIAS_PATH
        if not path.exists():
            return {"aliases_by_code": {}}
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {"aliases_by_code": {}}

    @classmethod
    def _with_candidate_aliases(cls, candidates: list[dict[str, Any]], alias_payload: dict[str, Any] | None) -> list[dict[str, Any]]:
        aliases_by_code = alias_payload.get("aliases_by_code") if isinstance(alias_payload, dict) and isinstance(alias_payload.get("aliases_by_code"), dict) else {}
        enriched: list[dict[str, Any]] = []
        for candidate in candidates:
            if not isinstance(candidate, dict):
                continue
            code = str(candidate.get("code") or "").strip()
            name = str(candidate.get("name") or "").strip()
            manual_aliases = aliases_by_code.get(code) or aliases_by_code.get(code.upper()) or aliases_by_code.get(code.lower()) or []
            alias_values = [
                name,
                name.replace(" ", "") if name else "",
                *(cls._coerce_text_list(candidate.get("aliases"))),
                *(cls._coerce_text_list(manual_aliases)),
            ]
            aliases: list[str] = []
            seen: set[str] = set()
            for alias in alias_values:
                text = str(alias or "").strip()
                if not text or text in seen:
                    continue
                seen.add(text)
                aliases.append(text)
            enriched.append({**candidate, "aliases": aliases})
        return enriched

    @classmethod
    def _mapping_method(
        cls,
        *,
        codes: list[str],
        entity_match_method: str | None,
        affected_sub_industries: list[str],
        affected_industries: list[str],
        theme_id: str | None,
        affected_sector: str | None,
    ) -> str:
        if codes:
            if cls._text(entity_match_method) == "name_alias":
                return "alias_match"
            return "exact_code"
        if affected_sub_industries:
            return "sub_industry_bridge"
        if affected_industries:
            return "industry_bridge"
        if theme_id:
            return "theme_bridge"
        if cls._text(affected_sector):
            return "sector_bridge"
        return "weak_signal"

    @staticmethod
    def _mapping_confidence(*, raw_confidence: Any, mapping_method: str) -> float:
        try:
            if raw_confidence is not None:
                value = float(raw_confidence)
                if value > 1.0:
                    value = value / 100.0
                return round(max(0.0, min(1.0, value)), 3)
        except (TypeError, ValueError):
            pass
        defaults = {
            "exact_code": 0.92,
            "alias_match": 0.84,
            "sub_industry_bridge": 0.72,
            "industry_bridge": 0.58,
            "theme_bridge": 0.44,
            "sector_bridge": 0.32,
            "weak_signal": 0.18,
        }
        return defaults.get(mapping_method, 0.18)

    @classmethod
    def _normalize_evidence_items(cls, evidence_items: list[dict[str, Any]], candidates: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
        normalized: list[dict[str, Any]] = []
        candidate_rows = candidates or []
        for item in evidence_items:
            codes = cls._coerce_codes(item) or [""]
            score_input_ready = bool(item.get("score_input_ready"))
            score_eligible = bool(item.get("score_eligible"))
            watch_only = (not score_eligible) or (not score_input_ready)
            classification = "score_input_ready" if score_input_ready and score_eligible else "watch_only"
            theme_id = cls._text(item.get("theme_id")) or None
            theme_name = cls._text(item.get("theme_name")) or None
            news_topic_id = cls._text(item.get("news_topic_id")) or None
            news_topic_name = cls._text(item.get("news_topic_name")) or None
            entity_match_method = cls._text(item.get("entity_match_method")) or None
            title = cls._text(item.get("title") or item.get("claim"))
            claim = cls._text(item.get("claim")) or title or None
            item_id = cls._text(item.get("evidence_id") or title or "evidence")
            source_name = cls._text(item.get("source_name")) or None
            source_url = cls._text(item.get("source_url")) or None
            matched_aliases = cls._coerce_text_list(item.get("matched_aliases"))
            bridge_path = cls._coerce_text_list(item.get("bridge_path"))
            official_seed = cls._official_bridge_seed(source_url, source_name, news_topic_id)
            bridge_upgrade_template = cls._text(item.get("bridge_upgrade_template")) or None
            bridge_upgrade_next_action = cls._text(item.get("bridge_upgrade_next_action")) or None
            bridge_seed_target = cls._text(item.get("bridge_seed_target")) or None
            bridge_seed_followup = cls._text(item.get("bridge_seed_followup")) or None
            bridge_audit_scope = cls._text(item.get("bridge_audit_scope")) or None
            bridge_scope_priority = cls._text(item.get("bridge_scope_priority")) or None
            bridge_taxonomy_target = cls._text(item.get("bridge_taxonomy_target")) or None
            bridge_code_rule = cls._text(item.get("bridge_code_rule")) or None
            if official_seed:
                news_topic_id = news_topic_id or cls._text(official_seed.get("news_topic_id")) or None
                news_topic_name = news_topic_name or cls._text(official_seed.get("news_topic_name")) or None
                bridge_path = bridge_path or cls._coerce_text_list(official_seed.get("bridge_path"))
                bridge_upgrade_template = bridge_upgrade_template or cls._text(official_seed.get("bridge_upgrade_template")) or None
                bridge_upgrade_next_action = bridge_upgrade_next_action or cls._text(official_seed.get("bridge_upgrade_next_action")) or None
                bridge_seed_target = bridge_seed_target or cls._text(official_seed.get("bridge_seed_target")) or None
                bridge_seed_followup = bridge_seed_followup or cls._text(official_seed.get("bridge_seed_followup")) or None
                bridge_audit_scope = bridge_audit_scope or cls._text(official_seed.get("bridge_audit_scope")) or None
                bridge_scope_priority = bridge_scope_priority or cls._text(official_seed.get("bridge_scope_priority")) or None
                bridge_taxonomy_target = bridge_taxonomy_target or cls._text(official_seed.get("bridge_taxonomy_target")) or None
                bridge_code_rule = bridge_code_rule or cls._text(official_seed.get("bridge_code_rule")) or None
            matched_company_aliases = cls._coerce_text_list(item.get("matched_company_aliases"))
            mapping_audit_status = cls._text(item.get("mapping_audit_status")) or None
            mapping_audited_at = item.get("mapping_audited_at")
            affected_sector = cls._text(item.get("affected_sector")) or None
            affected_industries = cls._coerce_text_list(item.get("affected_industries"))
            affected_sub_industries = cls._coerce_text_list(item.get("affected_sub_industries"))
            affected_codes = [code for code in cls._coerce_codes(item) if code]
            if official_seed:
                affected_sector = affected_sector or cls._text(official_seed.get("affected_sector")) or None
                affected_industries = affected_industries or cls._coerce_text_list(official_seed.get("affected_industries"))
                affected_sub_industries = affected_sub_industries or cls._coerce_text_list(official_seed.get("affected_sub_industries"))
                if not affected_codes:
                    affected_codes = cls._extract_inline_codes(title, item.get("claim"), item.get("corp_name"), source_name, source_url)
                    if affected_codes and not entity_match_method:
                        entity_match_method = "explicit_code"
                if not affected_codes:
                    alias_codes, company_aliases = cls._resolve_candidate_codes_from_texts(
                        [title, item.get("corp_name"), item.get("claim"), item.get("summary")],
                        candidate_rows,
                    )
                    if alias_codes:
                        affected_codes = alias_codes
                        matched_company_aliases = matched_company_aliases or company_aliases
                        if not entity_match_method:
                            entity_match_method = "name_alias"
            if not entity_match_method:
                if affected_codes:
                    entity_match_method = "explicit_code"
                elif matched_company_aliases:
                    entity_match_method = "name_alias"
            generic_official_overrides = cls._generic_official_directory_overrides(
                title=title,
                published_at=item.get("published_at"),
                affected_codes=affected_codes,
                source_url=source_url,
                source_name=source_name,
            )
            if generic_official_overrides:
                bridge_audit_scope = cls._text(generic_official_overrides.get("bridge_audit_scope")) or bridge_audit_scope
                bridge_scope_priority = cls._text(generic_official_overrides.get("bridge_scope_priority")) or bridge_scope_priority
                bridge_upgrade_next_action = cls._text(generic_official_overrides.get("bridge_upgrade_next_action")) or bridge_upgrade_next_action
                bridge_code_rule = cls._text(generic_official_overrides.get("bridge_code_rule")) or bridge_code_rule
                if not entity_match_method and not affected_codes and not matched_company_aliases:
                    entity_match_method = "source_directory"
            mapping_method = cls._mapping_method(
                codes=affected_codes,
                entity_match_method=entity_match_method,
                affected_sub_industries=affected_sub_industries,
                affected_industries=affected_industries,
                theme_id=theme_id,
                affected_sector=affected_sector,
            )
            mapping_confidence = cls._mapping_confidence(raw_confidence=item.get("confidence"), mapping_method=mapping_method)
            review_required = mapping_method != "exact_code" and mapping_confidence < 0.75
            for code in codes:
                normalized.append(
                    ResearchNormalizedItem(
                        item_id=item_id,
                        item_kind="evidence",
                        title=title,
                        claim=claim,
                        code=code or None,
                        corp_name=cls._text(item.get("corp_name")) or None,
                        source_tier=cls._text(item.get("source_tier") or "other"),
                        published_at=item.get("published_at"),
                        theme_id=theme_id,
                        classification=classification,
                        watch_only=watch_only,
                        source_name=source_name,
                        source_url=source_url,
                        theme_name=theme_name,
                        news_topic_id=news_topic_id,
                        news_topic_name=news_topic_name,
                        entity_match_method=entity_match_method,
                        review_status="promoted",
                        mapping_method=mapping_method,
                        mapping_confidence=mapping_confidence,
                        review_required=review_required,
                        promoted_at=item.get("promoted_at"),
                        seen=bool(item.get("seen")),
                        hidden=bool(item.get("hidden")),
                        matched_aliases=matched_aliases,
                        bridge_path=bridge_path,
                        matched_company_aliases=matched_company_aliases,
                        bridge_upgrade_template=bridge_upgrade_template,
                        bridge_upgrade_next_action=bridge_upgrade_next_action,
                        bridge_seed_target=bridge_seed_target,
                        bridge_seed_followup=bridge_seed_followup,
                        bridge_audit_scope=bridge_audit_scope,
                        bridge_scope_priority=bridge_scope_priority,
                        bridge_taxonomy_target=bridge_taxonomy_target,
                        bridge_code_rule=bridge_code_rule,
                        mapping_audit_status=mapping_audit_status,
                        mapping_audited_at=mapping_audited_at,
                        affected_sector=affected_sector,
                        affected_industries=affected_industries,
                        affected_sub_industries=affected_sub_industries,
                        affected_codes=affected_codes,
                    ).to_dict()
                )
        return normalized

    @classmethod
    def _normalize_issue_items(cls, issue_items: list[dict[str, Any]], candidates: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
        normalized: list[dict[str, Any]] = []
        candidate_rows = candidates or []
        for item in issue_items:
            classification = cls._text(item.get("review_status") or "queued")
            classification_payload = item.get("classification") if isinstance(item.get("classification"), dict) else {}
            issue_codes = cls._coerce_codes(
                {
                    "affected_codes": classification_payload.get("affected_codes") or item.get("affected_codes") or item.get("candidate_codes")
                }
            )
            codes = issue_codes or [""]
            theme_id = cls._text(classification_payload.get("theme_id")) or None
            theme_name = cls._text(classification_payload.get("theme_name")) or None
            news_topic_id = cls._text(classification_payload.get("news_topic_id") or item.get("news_topic_id")) or None
            news_topic_name = cls._text(classification_payload.get("news_topic_name") or item.get("news_topic_name")) or None
            entity_match_method = cls._text(classification_payload.get("entity_match_method") or item.get("entity_match_method")) or None
            title = cls._text(item.get("title") or item.get("claim"))
            claim = cls._text(item.get("claim")) or title or None
            item_id = cls._text(item.get("issue_id") or title or "issue")
            source_name = cls._text(item.get("source_name")) or None
            source_url = cls._text(item.get("source_url")) or None
            collector_mode = cls._text(item.get("collector_mode")) or None
            collected_at = item.get("collected_at")
            classified_at = item.get("classified_at")
            classifier_mode = cls._text(classification_payload.get("classifier_mode") or item.get("classifier_mode")) or None
            classification_rationale = cls._text(classification_payload.get("rationale") or item.get("classification_rationale")) or None
            matched_aliases = cls._coerce_text_list(classification_payload.get("matched_aliases") or item.get("matched_aliases"))
            bridge_path = cls._coerce_text_list(classification_payload.get("bridge_path") or item.get("bridge_path"))
            official_seed = cls._official_bridge_seed(source_url, source_name, news_topic_id)
            bridge_upgrade_template = cls._text(classification_payload.get("bridge_upgrade_template") or item.get("bridge_upgrade_template")) or None
            bridge_upgrade_next_action = cls._text(classification_payload.get("bridge_upgrade_next_action") or item.get("bridge_upgrade_next_action")) or None
            bridge_seed_target = cls._text(classification_payload.get("bridge_seed_target") or item.get("bridge_seed_target")) or None
            bridge_seed_followup = cls._text(classification_payload.get("bridge_seed_followup") or item.get("bridge_seed_followup")) or None
            bridge_audit_scope = cls._text(classification_payload.get("bridge_audit_scope") or item.get("bridge_audit_scope")) or None
            bridge_scope_priority = cls._text(classification_payload.get("bridge_scope_priority") or item.get("bridge_scope_priority")) or None
            bridge_taxonomy_target = cls._text(classification_payload.get("bridge_taxonomy_target") or item.get("bridge_taxonomy_target")) or None
            bridge_code_rule = cls._text(classification_payload.get("bridge_code_rule") or item.get("bridge_code_rule")) or None
            if official_seed:
                news_topic_id = news_topic_id or cls._text(official_seed.get("news_topic_id")) or None
                news_topic_name = news_topic_name or cls._text(official_seed.get("news_topic_name")) or None
                bridge_path = bridge_path or cls._coerce_text_list(official_seed.get("bridge_path"))
                bridge_upgrade_template = bridge_upgrade_template or cls._text(official_seed.get("bridge_upgrade_template")) or None
                bridge_upgrade_next_action = bridge_upgrade_next_action or cls._text(official_seed.get("bridge_upgrade_next_action")) or None
                bridge_seed_target = bridge_seed_target or cls._text(official_seed.get("bridge_seed_target")) or None
                bridge_seed_followup = bridge_seed_followup or cls._text(official_seed.get("bridge_seed_followup")) or None
                bridge_audit_scope = bridge_audit_scope or cls._text(official_seed.get("bridge_audit_scope")) or None
                bridge_scope_priority = bridge_scope_priority or cls._text(official_seed.get("bridge_scope_priority")) or None
                bridge_taxonomy_target = bridge_taxonomy_target or cls._text(official_seed.get("bridge_taxonomy_target")) or None
                bridge_code_rule = bridge_code_rule or cls._text(official_seed.get("bridge_code_rule")) or None
            matched_company_aliases = cls._coerce_text_list(
                classification_payload.get("matched_company_aliases") or item.get("matched_company_aliases")
            )
            mapping_audit_status = cls._text(item.get("mapping_audit_status")) or None
            mapping_audited_at = item.get("mapping_audited_at")
            affected_sector = cls._text(classification_payload.get("affected_sector") or item.get("affected_sector")) or None
            affected_industries = cls._coerce_text_list(classification_payload.get("affected_industries") or item.get("affected_industries"))
            affected_sub_industries = cls._coerce_text_list(
                classification_payload.get("affected_sub_industries") or item.get("affected_sub_industries")
            )
            if official_seed:
                affected_sector = affected_sector or cls._text(official_seed.get("affected_sector")) or None
                affected_industries = affected_industries or cls._coerce_text_list(official_seed.get("affected_industries"))
                affected_sub_industries = affected_sub_industries or cls._coerce_text_list(official_seed.get("affected_sub_industries"))
            affected_codes = [
                code
                for code in cls._coerce_codes(
                    {
                        "affected_codes": classification_payload.get("affected_codes") or item.get("affected_codes") or item.get("candidate_codes")
                    }
                )
                if code
            ]
            if official_seed and not affected_codes:
                affected_codes = cls._extract_inline_codes(
                    title,
                    item.get("claim"),
                    item.get("corp_name"),
                    source_name,
                    source_url,
                )
                if affected_codes and not entity_match_method:
                    entity_match_method = "explicit_code"
            if official_seed and not affected_codes:
                alias_codes, company_aliases = cls._resolve_candidate_codes_from_texts(
                    [title, item.get("corp_name"), item.get("claim"), item.get("summary")],
                    candidate_rows,
                )
                if alias_codes:
                    affected_codes = alias_codes
                    matched_company_aliases = matched_company_aliases or company_aliases
                    if not entity_match_method:
                        entity_match_method = "name_alias"
            generic_official_overrides = cls._generic_official_directory_overrides(
                title=title,
                published_at=item.get("published_at"),
                affected_codes=affected_codes,
                source_url=source_url,
                source_name=source_name,
            )
            if generic_official_overrides:
                bridge_audit_scope = cls._text(generic_official_overrides.get("bridge_audit_scope")) or bridge_audit_scope
                bridge_scope_priority = cls._text(generic_official_overrides.get("bridge_scope_priority")) or bridge_scope_priority
                bridge_upgrade_next_action = cls._text(generic_official_overrides.get("bridge_upgrade_next_action")) or bridge_upgrade_next_action
                bridge_code_rule = cls._text(generic_official_overrides.get("bridge_code_rule")) or bridge_code_rule
                if not entity_match_method and not affected_codes and not matched_company_aliases:
                    entity_match_method = "source_directory"
            mapping_method = cls._mapping_method(
                codes=affected_codes,
                entity_match_method=entity_match_method,
                affected_sub_industries=affected_sub_industries,
                affected_industries=affected_industries,
                theme_id=theme_id,
                affected_sector=affected_sector,
            )
            mapping_confidence = cls._mapping_confidence(
                raw_confidence=classification_payload.get("confidence"),
                mapping_method=mapping_method,
            )
            if mapping_audit_status == "confirmed_match":
                review_required = False
            elif mapping_audit_status in {"rejected_match", "needs_taxonomy_update"}:
                review_required = True
            elif (
                official_seed
                and mapping_method == "exact_code"
                and cls._text(entity_match_method) == "explicit_code"
            ):
                review_required = False
            elif (
                official_seed
                and mapping_method == "alias_match"
                and cls._text(entity_match_method) == "name_alias"
                and bool(matched_company_aliases)
            ):
                review_required = False
            else:
                review_required = classification in {"pending", "queued", "ai_draft"} or mapping_method == "weak_signal" or mapping_confidence < 0.7
            for code in codes:
                normalized.append(
                    ResearchNormalizedItem(
                        item_id=item_id,
                        item_kind="issue",
                        title=title,
                        claim=claim,
                        code=code or None,
                        corp_name=cls._text(item.get("corp_name")) or None,
                        source_tier=cls._text(item.get("source_tier") or "other"),
                        published_at=item.get("published_at"),
                        theme_id=theme_id,
                        classification=classification,
                        watch_only=True,
                        source_name=source_name,
                        source_url=source_url,
                        collector_mode=collector_mode,
                        collected_at=collected_at,
                        theme_name=theme_name,
                        news_topic_id=news_topic_id,
                        news_topic_name=news_topic_name,
                        entity_match_method=entity_match_method,
                        review_status=classification,
                        mapping_method=mapping_method,
                        mapping_confidence=mapping_confidence,
                        review_required=review_required,
                        promoted_at=item.get("promoted_at"),
                        classified_at=classified_at,
                        classifier_mode=classifier_mode,
                        classification_rationale=classification_rationale,
                        seen=bool(item.get("seen")),
                        hidden=bool(item.get("hidden")),
                        matched_aliases=matched_aliases,
                        bridge_path=bridge_path,
                        matched_company_aliases=matched_company_aliases,
                        bridge_upgrade_template=bridge_upgrade_template,
                        bridge_upgrade_next_action=bridge_upgrade_next_action,
                        bridge_seed_target=bridge_seed_target,
                        bridge_seed_followup=bridge_seed_followup,
                        bridge_audit_scope=bridge_audit_scope,
                        bridge_scope_priority=bridge_scope_priority,
                        bridge_taxonomy_target=bridge_taxonomy_target,
                        bridge_code_rule=bridge_code_rule,
                        mapping_audit_status=mapping_audit_status,
                        mapping_audited_at=mapping_audited_at,
                        affected_sector=affected_sector,
                        affected_industries=affected_industries,
                        affected_sub_industries=affected_sub_industries,
                        affected_codes=affected_codes,
                    ).to_dict()
                )
        return normalized

    @classmethod
    def _repair_evidence_item(cls, item: dict[str, Any], candidates: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        if not isinstance(item, dict):
            return {}
        normalized_rows = cls._normalize_evidence_items([item], candidates or [])
        if not normalized_rows:
            return dict(item)
        primary = normalized_rows[0]
        repaired = dict(item)
        for field in (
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
            "mapping_method",
        ):
            if cls._text(repaired.get(field)):
                continue
            value = cls._text(primary.get(field))
            if value:
                repaired[field] = value
        for field in (
            "bridge_path",
            "matched_aliases",
            "matched_company_aliases",
            "affected_industries",
            "affected_sub_industries",
            "affected_codes",
            "reference_codes",
        ):
            current_values = cls._coerce_text_list(repaired.get(field))
            if current_values:
                continue
            normalized_values = cls._coerce_text_list(primary.get(field))
            if normalized_values:
                repaired[field] = normalized_values
        if repaired.get("mapping_confidence") is None:
            confidence = primary.get("mapping_confidence")
            if confidence is not None:
                repaired["mapping_confidence"] = confidence
        if "review_required" not in repaired or repaired.get("review_required") is None:
            repaired["review_required"] = bool(primary.get("review_required"))
        return repaired

    @classmethod
    def _repair_evidence_items(
        cls,
        evidence_items: list[dict[str, Any]],
        candidates: list[dict[str, Any]] | None = None,
    ) -> tuple[list[dict[str, Any]], bool]:
        repaired_items: list[dict[str, Any]] = []
        changed = False
        for item in evidence_items:
            if not isinstance(item, dict):
                continue
            repaired = cls._repair_evidence_item(item, candidates)
            repaired_items.append(repaired)
            if repaired != item:
                changed = True
        return repaired_items, changed

    @staticmethod
    def _build_evidence_board(evidence: list[dict[str, Any]]) -> dict[str, Any]:
        score_input_ready = [item for item in evidence if isinstance(item, dict) and item.get("score_input_ready")]
        official_but_not_ready = [
            item
            for item in evidence
            if isinstance(item, dict) and item.get("score_eligible") and not item.get("score_input_ready")
        ]
        watch_only = [item for item in evidence if isinstance(item, dict) and not item.get("score_eligible")]
        return {
            "research_only": True,
            "paper_only": True,
            "order_enabled": False,
            "autotrade_eligible": False,
            "live_trading_approved": False,
            "groups": {
                "score_input_ready": score_input_ready,
                "official_but_not_ready": official_but_not_ready,
                "watch_only": watch_only,
            },
            "counts": {
                "score_input_ready": len(score_input_ready),
                "official_but_not_ready": len(official_but_not_ready),
                "watch_only": len(watch_only),
            },
        }

    @classmethod
    def _build_saved_evidence_repair_status(
        cls,
        raw_evidence_items: list[dict[str, Any]],
        repaired_evidence_items: list[dict[str, Any]],
        *,
        persist_repairs: bool,
        persist_error: OSError | None = None,
    ) -> dict[str, Any]:
        metrics = {
            "official_row_count": 0,
            "repair_needed_count": 0,
            "runtime_repaired_count": 0,
            "missing_topic_count": 0,
            "missing_bridge_count": 0,
            "codes_missing_mapping_count": 0,
            "codes_missing_entity_match_count": 0,
        }
        for raw_item, repaired_item in zip(raw_evidence_items, repaired_evidence_items):
            if not isinstance(raw_item, dict) or not isinstance(repaired_item, dict):
                continue
            source_name = cls._text(raw_item.get("source_name")).lower()
            source_url = cls._text(raw_item.get("source_url")).lower()
            topic_id = cls._text(raw_item.get("news_topic_id"))
            official_seed = cls._official_bridge_seed(source_url, source_name, topic_id)
            if not official_seed:
                continue
            metrics["official_row_count"] += 1
            needs_repair = False
            if not cls._text(raw_item.get("news_topic_id")):
                metrics["missing_topic_count"] += 1
                needs_repair = True
            if not cls._coerce_text_list(raw_item.get("bridge_path")):
                metrics["missing_bridge_count"] += 1
                needs_repair = True
            if cls._coerce_text_list(raw_item.get("affected_codes")) and not cls._text(raw_item.get("mapping_method")):
                metrics["codes_missing_mapping_count"] += 1
                needs_repair = True
            if cls._coerce_text_list(raw_item.get("affected_codes")) and not cls._text(raw_item.get("entity_match_method")):
                metrics["codes_missing_entity_match_count"] += 1
                needs_repair = True
            if raw_item != repaired_item:
                metrics["runtime_repaired_count"] += 1
                needs_repair = True
            if needs_repair:
                metrics["repair_needed_count"] += 1

        if metrics["repair_needed_count"] <= 0:
            status = "clean"
            label = "Saved evidence already aligned"
            reason = "Saved official evidence rows already carry official topic and bridge provenance."
            next_step = "No saved-evidence repair is pending."
        elif persist_error is not None:
            status = "pending_file_lock" if isinstance(persist_error, PermissionError) else "persist_failed"
            label = "Saved evidence repair pending"
            reason = "Runtime official evidence rows are repaired in memory, but the saved evidence file could not be updated."
            next_step = "Retry evidence persistence during a safe maintenance window after the current file lock clears."
        elif persist_repairs:
            status = "persisted"
            label = "Saved evidence repaired"
            reason = "Saved official evidence rows were backfilled with official topic and bridge provenance."
            next_step = "Use the repaired evidence file as the new official baseline."
        else:
            status = "runtime_only"
            label = "Saved evidence repair visible only at runtime"
            reason = "Runtime official evidence rows are repaired in memory, but persistence was not attempted."
            next_step = "Persist the repaired evidence file when the current runtime can safely write the evidence store."

        return {
            "status": status,
            "label": label,
            "reason": reason,
            "next_step": next_step,
            "persist_blocker": "file_lock" if isinstance(persist_error, PermissionError) else (type(persist_error).__name__ if persist_error else None),
            **metrics,
        }

    @classmethod
    def _count_recent_event_cache_items(cls, event_cache_items: dict[str, Any], freshness_minutes: int) -> int:
        if not isinstance(event_cache_items, dict):
            return 0
        threshold = datetime.now().astimezone() - timedelta(minutes=max(1, int(freshness_minutes)))
        count = 0
        for item in event_cache_items.values():
            if not isinstance(item, dict):
                continue
            timestamp = cls._parse_iso(item.get("last_updated_at"))
            if timestamp is None:
                continue
            if timestamp.tzinfo is None:
                timestamp = timestamp.astimezone()
            if timestamp >= threshold:
                count += 1
        return count

    def load_state(self) -> dict[str, Any]:
        longterm_board = self._longterm_store.load() or {}
        issue_queue = self._issue_queue_store.load()
        evidence_items = self._dict_list(longterm_board.get("evidence"))
        themes = self._dict_list(longterm_board.get("themes"))
        theme_map = longterm_board.get("theme_map") if isinstance(longterm_board.get("theme_map"), dict) else {"themes": []}
        raw_candidates = self._dict_list(longterm_board.get("candidates"))
        entity_alias_payload = self._entity_alias_loader()
        candidates = self._with_candidate_aliases(raw_candidates, entity_alias_payload)
        repaired_evidence_items, evidence_changed = self._repair_evidence_items(evidence_items, candidates)
        rebuilt_evidence_board = self._build_evidence_board(repaired_evidence_items)
        evidence_board_changed = rebuilt_evidence_board != (longterm_board.get("evidence_board") if isinstance(longterm_board.get("evidence_board"), dict) else None)
        repaired_board = dict(longterm_board)
        repaired_board["evidence"] = repaired_evidence_items
        repaired_board["evidence_board"] = rebuilt_evidence_board
        evidence_persist_error: OSError | None = None
        if evidence_changed or evidence_board_changed:
            try:
                self._longterm_store.save(repaired_board)
            except OSError as exc:
                evidence_persist_error = exc
        longterm_board = repaired_board
        saved_evidence_repair_status = self._build_saved_evidence_repair_status(
            evidence_items,
            repaired_evidence_items,
            persist_repairs=bool(evidence_changed or evidence_board_changed),
            persist_error=evidence_persist_error,
        )
        longterm_board["saved_evidence_repair_status"] = saved_evidence_repair_status
        evidence_items = repaired_evidence_items
        issue_items = self._dict_list(issue_queue.get("items"))
        normalized_research_items = [
            *self._normalize_evidence_items(evidence_items, candidates),
            *self._normalize_issue_items(issue_items, candidates),
        ]
        event_cache_items = (self._event_store._load().get("items") or {}) if hasattr(self._event_store, "_load") else {}
        recent_event_cache_count = self._count_recent_event_cache_items(event_cache_items, DEFAULT_EVENT_CACHE_FRESHNESS_MINUTES)
        upstream_snapshot = self._upstream_snapshot_loader()
        return {
            "longterm_board": longterm_board,
            "issue_queue": issue_queue,
            "evidence_items": evidence_items,
            "themes": themes,
            "theme_map": theme_map if isinstance(theme_map, dict) else {"themes": []},
            "candidates": candidates,
            "normalized_research_items": normalized_research_items,
            "issue_queue_count": len(issue_items),
            "evidence_item_count": len(evidence_items),
            "normalized_item_count": len(normalized_research_items),
            "event_cache_count": recent_event_cache_count,
            "event_cache_total_count": len(event_cache_items) if isinstance(event_cache_items, dict) else 0,
            "event_cache_recent_window_minutes": DEFAULT_EVENT_CACHE_FRESHNESS_MINUTES,
            "upstream_snapshot": upstream_snapshot,
            "saved_evidence_repair_status": saved_evidence_repair_status,
        }
