from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from .research_policy_domain import normalize_source_tier, normalize_theme_type


KST = timezone(timedelta(hours=9))
DEFAULT_LLM_MODE = "heuristic"
DEFAULT_LLM_TIMEOUT_SEC = 20.0
DEFAULT_SOURCE_CLASSES = ("official_policy", "official_contract", "issuer_event", "sector_news", "rumor_watch")
DEFAULT_MAPPING_TIERS = ("direct_beneficiary", "value_chain_beneficiary", "reference_only")
_GENERIC_OFFICIAL_DIRECTORY_HINTS = (
    "공식 채널입니다",
    "공식 출처입니다",
    "메타데이터와 원문 문서를 제공합니다",
)


def _now_iso(now_provider: Callable[[], datetime]) -> str:
    return now_provider().astimezone(KST).isoformat(timespec="seconds")


def _normalize_code(code: Any) -> str:
    text = str(code or "").strip().upper()
    return text[1:] if text.startswith("A") and len(text) > 1 else text


def _string_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        text = value.strip()
        return [text] if text else []
    if isinstance(value, (list, tuple, set)):
        return [str(item).strip() for item in value if str(item).strip()]
    return []


def _text_tokens(*values: Any) -> set[str]:
    tokens: set[str] = set()
    for value in values:
        text = str(value or "").strip().lower()
        if not text:
            continue
        tokens.add(text)
        for part in re.split(r"[\s,./()\-:;]+", text):
            cleaned = str(part or "").strip()
            if cleaned:
                tokens.add(cleaned)
    return tokens


def _normalize_entity_text(value: Any) -> str:
    text = str(value or "").strip().lower()
    if not text:
        return ""
    text = re.sub(r"주식회사|㈜|\(주\)|\[주\]", "", text)
    text = re.sub(r"[\s,./()\-_:;'\"]+", "", text)
    return text


def _entity_alias_is_usable(alias: str) -> bool:
    text = _normalize_entity_text(alias)
    if not text:
        return False
    if re.fullmatch(r"[a-z0-9]+", text):
        return len(text) >= 4
    return len(text) >= 2


def _extract_direct_code_candidates(*values: Any) -> list[str]:
    codes: list[str] = []
    seen: set[str] = set()
    for value in values:
        text = str(value or "").strip()
        if not text:
            continue
        for match in re.finditer(r"(?<!\d)A?\d{6}(?!\d)", text):
            code = _normalize_code(match.group(0))
            if code and code not in seen:
                seen.add(code)
                codes.append(code)
    return codes


def _is_kind_source(*, source_name: str, source_url: str) -> bool:
    normalized_source_name = str(source_name or "").strip().lower()
    normalized_source_url = str(source_url or "").strip().lower()
    return normalized_source_name in {"kind", "kind.krx.co.kr"} or "kind.krx" in normalized_source_name or "kind.krx" in normalized_source_url


def _is_opendart_source(*, source_name: str, source_url: str) -> bool:
    normalized_source_name = str(source_name or "").strip().lower()
    normalized_source_url = str(source_url or "").strip().lower()
    return (
        normalized_source_name in {"opendart", "opendart.fss.or.kr", "dart.fss.or.kr"}
        or "opendart" in normalized_source_name
        or "dart.fss.or.kr" in normalized_source_name
        or "dart.fss.or.kr" in normalized_source_url
        or "opendart.fss.or.kr" in normalized_source_url
    )


def _official_topic_contract_from_source(*, source_name: str, source_url: str) -> dict[str, Any] | None:
    if _is_kind_source(source_name=source_name, source_url=source_url):
        return {
            "news_topic_id": "issuer_notice_official",
            "news_topic_name": "Issuer notice / exchange disclosure",
            "bridge_path": [
                "source:exchange",
                "topic:issuer_notice_official",
                "industry:Disclosure",
                "sub:Issuer notice",
                "chain:Single-company exchange notice",
            ],
            "mapped_industries": ["Disclosure"],
            "mapped_sub_industries": ["Issuer notice"],
        }
    if _is_opendart_source(source_name=source_name, source_url=source_url):
        return {
            "news_topic_id": "issuer_filing_official",
            "news_topic_name": "Issuer filing / disclosure",
            "bridge_path": [
                "source:disclosure",
                "topic:issuer_filing_official",
                "industry:Disclosure",
                "sub:Filing",
                "chain:Issuer filing document",
            ],
            "mapped_industries": ["Disclosure"],
            "mapped_sub_industries": ["Filing"],
        }
    return None


def _is_generic_official_directory_row(*, title: str, source_name: str, source_url: str, affected_codes: list[str]) -> bool:
    if affected_codes:
        return False
    normalized_title = str(title or "").strip()
    if not normalized_title:
        return False
    if not any(hint in normalized_title for hint in _GENERIC_OFFICIAL_DIRECTORY_HINTS):
        return False
    return _is_kind_source(source_name=source_name, source_url=source_url) or _is_opendart_source(
        source_name=source_name,
        source_url=source_url,
    )


class LongTermIssueClassifier:
    def __init__(
        self,
        *,
        theme_taxonomy: dict[str, Any] | None = None,
        news_topic_taxonomy: dict[str, Any] | None = None,
        universe_by_code: dict[str, dict[str, Any]] | None = None,
        issue_policy: dict[str, Any] | None = None,
        now_provider: Callable[[], datetime] | None = None,
        llm_client: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
    ) -> None:
        self.theme_taxonomy = theme_taxonomy or {"themes": []}
        self.news_topic_taxonomy = news_topic_taxonomy or {"news_topics": []}
        self.universe_by_code = universe_by_code or {}
        self.entity_alias_index = self._build_entity_alias_index(self.universe_by_code)
        self.issue_policy = issue_policy or {}
        self.now_provider = now_provider or (lambda: datetime.now(KST))
        self.llm_client = llm_client

    def classify_issue(self, item: dict[str, Any]) -> dict[str, Any]:
        heuristic = self._heuristic_classification(item)
        mode = str(os.getenv("KIWOM_LONGTERM_ISSUE_LLM_MODE") or DEFAULT_LLM_MODE).strip().lower()
        if mode != "openai_compatible":
            return heuristic
        llm_result = self._llm_classification(item, fallback=heuristic)
        return self._merge_classification(base=heuristic, override=llm_result)

    def classify_batch(self, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [self.classify_issue(item) for item in items if isinstance(item, dict)]

    def classifier_status(self) -> dict[str, Any]:
        mode = str(os.getenv("KIWOM_LONGTERM_ISSUE_LLM_MODE") or DEFAULT_LLM_MODE).strip().lower()
        configured = bool(os.getenv("KIWOM_LONGTERM_ISSUE_LLM_MODEL")) and bool(os.getenv("KIWOM_LONGTERM_ISSUE_LLM_BASE_URL"))
        return {
            "mode": mode,
            "llm_configured": configured,
            "model": str(os.getenv("KIWOM_LONGTERM_ISSUE_LLM_MODEL") or "").strip(),
            "base_url": str(os.getenv("KIWOM_LONGTERM_ISSUE_LLM_BASE_URL") or "").strip(),
            "automatic_effect": "ai_draft_only",
            "requires_operator_approval_for_promotion": True,
        }

    def _policy_source_classes(self) -> set[str]:
        items = self.issue_policy.get("source_classes") if isinstance(self.issue_policy, dict) else []
        values = {str(item.get("source_class") or "").strip() for item in items or [] if isinstance(item, dict)}
        return values or set(DEFAULT_SOURCE_CLASSES)

    def _policy_mapping_tiers(self) -> set[str]:
        items = self.issue_policy.get("mapping_tiers") if isinstance(self.issue_policy, dict) else []
        values = {str(item.get("mapping_tier") or "").strip() for item in items or [] if isinstance(item, dict)}
        return values or set(DEFAULT_MAPPING_TIERS)

    def _heuristic_classification(self, item: dict[str, Any]) -> dict[str, Any]:
        source_url = str(item.get("source_url") or "").strip()
        source_name = str(item.get("source_name") or "").strip()
        source_tier = normalize_source_tier(item.get("source_tier"), source_url)
        title = str(item.get("title") or item.get("claim") or "").strip()
        summary = str(item.get("summary") or item.get("research_note") or "").strip()
        claim = str(item.get("claim") or title or summary).strip()
        corp_name = str(item.get("corp_name") or "").strip()
        watch_reason = str(item.get("watch_reason") or "").strip()
        explicit_codes = [_normalize_code(value) for value in _string_list(item.get("affected_codes") or item.get("candidate_codes")) if _normalize_code(value)]
        text_codes = self._resolve_candidate_codes_from_text_codes(
            title=title,
            summary=summary,
            claim=claim,
            corp_name=corp_name,
            source_url=source_url,
        )
        alias_codes, matched_company_aliases = self._resolve_candidate_codes_from_aliases(
            title=title,
            summary=summary,
            claim=claim,
            corp_name=corp_name,
        )
        candidate_codes = explicit_codes or text_codes or alias_codes
        entity_match_method = (
            "explicit_code"
            if (explicit_codes or text_codes)
            else ("name_alias" if alias_codes else "none")
        )
        reference_codes = [_normalize_code(value) for value in _string_list(item.get("reference_codes")) if _normalize_code(value)]
        affected_industries = _string_list(item.get("affected_industries"))
        affected_sub_industries = _string_list(item.get("affected_sub_industries"))
        affected_sector = str(item.get("affected_sector") or "").strip()
        explicit_theme_id = str(item.get("theme_id") or "").strip()
        explicit_theme_name = str(item.get("theme_name") or "").strip()
        explicit_source_class = str(item.get("source_class") or "").strip()
        explicit_news_topic_id = str(item.get("news_topic_id") or "").strip()
        explicit_news_topic_name = str(item.get("news_topic_name") or "").strip()
        explicit_bridge_path = _string_list(item.get("bridge_path"))
        theme_id, theme_name, theme_type, overlap = self._resolve_theme(
            text_values=[
                title,
                summary,
                claim,
                watch_reason,
                affected_sector,
                *affected_industries,
                *affected_sub_industries,
                explicit_theme_name,
            ],
            explicit_theme_id=explicit_theme_id,
            explicit_theme_name=explicit_theme_name,
        )
        (
            news_topic_id,
            news_topic_name,
            matched_aliases,
            bridge_path,
            topic_payload,
        ) = self._resolve_news_topic(
            text_values=[
                title,
                summary,
                claim,
                watch_reason,
                affected_sector,
                *affected_industries,
                *affected_sub_industries,
                explicit_news_topic_name,
                explicit_theme_name,
            ],
            explicit_news_topic_id=explicit_news_topic_id,
            explicit_news_topic_name=explicit_news_topic_name,
            explicit_bridge_path=explicit_bridge_path,
        )
        source_topic_contract = _official_topic_contract_from_source(source_name=source_name, source_url=source_url)
        if source_topic_contract and news_topic_id and news_topic_id == str(source_topic_contract.get("news_topic_id") or "").strip():
            if not news_topic_name:
                news_topic_name = str(source_topic_contract.get("news_topic_name") or news_topic_id).strip()
            if not bridge_path:
                bridge_path = _string_list(source_topic_contract.get("bridge_path"))
            if topic_payload is None:
                topic_payload = source_topic_contract
        if not news_topic_id:
            if source_topic_contract:
                news_topic_id = str(source_topic_contract.get("news_topic_id") or "").strip()
                news_topic_name = str(source_topic_contract.get("news_topic_name") or news_topic_id).strip()
                bridge_path = _string_list(source_topic_contract.get("bridge_path"))
                topic_payload = source_topic_contract
        if topic_payload:
            if not theme_id:
                theme_id = str((topic_payload.get("mapped_theme_ids") or [""])[0] or "").strip()
            if not theme_name and theme_id:
                theme_name = self._theme_name_for_id(theme_id)
            if theme_id and theme_type == "data_insufficient":
                theme_type = self._theme_type_for_id(theme_id)
            if not affected_industries:
                affected_industries = _string_list(topic_payload.get("mapped_industries"))
            if not affected_sub_industries:
                affected_sub_industries = _string_list(topic_payload.get("mapped_sub_industries"))
            if not affected_sector:
                affected_sector = str(topic_payload.get("sector") or news_topic_id or "").strip()
        if entity_match_method == "none" and _is_generic_official_directory_row(
            title=title,
            source_name=source_name,
            source_url=source_url,
            affected_codes=candidate_codes,
        ):
            entity_match_method = "source_directory"
        source_class = self._infer_source_class(
            source_tier=source_tier,
            theme_type=theme_type,
            candidate_codes=candidate_codes,
            title=title,
            summary=summary,
            claim=claim,
            explicit_source_class=explicit_source_class,
            explicit_news_topic_id=news_topic_id or explicit_news_topic_id,
        )
        mapping_tier = self._infer_mapping_tier(
            candidate_codes=candidate_codes,
            reference_codes=reference_codes,
            affected_sector=affected_sector,
            affected_industries=affected_industries,
            affected_sub_industries=affected_sub_industries,
            theme_id=theme_id,
            explicit_mapping_tier=str(item.get("mapping_tier") or "").strip(),
        )
        confidence = 0.55
        if theme_id:
            confidence += min(0.25, overlap * 0.05)
        if candidate_codes:
            confidence += 0.10
        if entity_match_method == "name_alias":
            confidence += 0.06
        if source_tier in {"government", "exchange", "disclosure"}:
            confidence += 0.05
        confidence = max(0.0, min(0.98, confidence))
        theme_ids = _string_list(item.get("affected_themes"))
        if theme_id and theme_id not in theme_ids:
            theme_ids.insert(0, theme_id)
        return {
            "classifier_mode": "heuristic",
            "classified_at": _now_iso(self.now_provider),
            "source_class": source_class,
            "mapping_tier": mapping_tier,
            "theme_id": theme_id,
            "theme_name": theme_name,
            "theme_type": theme_type,
            "news_topic_id": news_topic_id,
            "news_topic_name": news_topic_name,
            "matched_aliases": matched_aliases,
            "bridge_path": bridge_path,
            "entity_match_method": entity_match_method,
            "matched_company_aliases": matched_company_aliases,
            "affected_sector": affected_sector or (theme_id if theme_type == "official_policy_theme" else ""),
            "affected_industries": affected_industries,
            "affected_sub_industries": affected_sub_industries,
            "affected_themes": theme_ids,
            "affected_codes": candidate_codes,
            "reference_codes": reference_codes,
            "confidence": round(confidence, 3),
            "review_status": "ai_draft",
            "watch_reason": watch_reason or self._default_watch_reason(source_class=source_class, mapping_tier=mapping_tier),
            "research_note": summary or claim,
            "rationale": f"heuristic theme={theme_id or 'none'} source_class={source_class} mapping_tier={mapping_tier}",
        }

    @staticmethod
    def _build_entity_alias_index(universe_by_code: dict[str, dict[str, Any]]) -> dict[str, dict[str, str]]:
        candidate_map: dict[str, set[tuple[str, str]]] = {}
        for raw_code, meta in (universe_by_code or {}).items():
            code = _normalize_code(raw_code)
            if not code or not isinstance(meta, dict):
                continue
            alias_values = [
                str(meta.get("name") or "").strip(),
                *(_string_list(meta.get("aliases"))),
            ]
            for alias in alias_values:
                normalized = _normalize_entity_text(alias)
                if not _entity_alias_is_usable(normalized):
                    continue
                candidate_map.setdefault(normalized, set()).add((code, alias.strip()))
        unique_index: dict[str, dict[str, str]] = {}
        for normalized, matches in candidate_map.items():
            if len(matches) != 1:
                continue
            code, alias = next(iter(matches))
            unique_index[normalized] = {"code": code, "alias": alias}
        return unique_index

    def _resolve_candidate_codes_from_aliases(self, *, title: str, summary: str, claim: str, corp_name: str) -> tuple[list[str], list[str]]:
        haystack = _normalize_entity_text(" ".join(value for value in [title, summary, claim, corp_name] if value))
        if not haystack:
            return [], []
        matched_codes: list[str] = []
        matched_aliases: list[str] = []
        for alias_key, payload in sorted(self.entity_alias_index.items(), key=lambda item: len(item[0]), reverse=True):
            if alias_key not in haystack:
                continue
            code = _normalize_code(payload.get("code"))
            alias = str(payload.get("alias") or "").strip()
            if code and code not in matched_codes:
                matched_codes.append(code)
            if alias and alias not in matched_aliases:
                matched_aliases.append(alias)
        return matched_codes[:4], matched_aliases[:4]

    def _resolve_candidate_codes_from_text_codes(self, *, title: str, summary: str, claim: str, corp_name: str, source_url: str) -> list[str]:
        candidates = _extract_direct_code_candidates(title, summary, claim, corp_name, source_url)
        if not candidates:
            return []
        if not self.universe_by_code:
            return candidates[:4]
        return [code for code in candidates if code in self.universe_by_code][:4]

    def _resolve_theme(self, *, text_values: list[str], explicit_theme_id: str, explicit_theme_name: str) -> tuple[str, str, str, int]:
        themes = self.theme_taxonomy.get("themes") if isinstance(self.theme_taxonomy, dict) else []
        by_id = {
            str(item.get("theme_id") or "").strip(): item
            for item in themes or []
            if isinstance(item, dict) and str(item.get("theme_id") or "").strip()
        }
        if explicit_theme_id and explicit_theme_id in by_id:
            item = by_id[explicit_theme_id]
            return (
                explicit_theme_id,
                explicit_theme_name or str(item.get("theme_name") or explicit_theme_id),
                normalize_theme_type(item.get("theme_type") or "none"),
                99,
            )
        evidence_tokens = _text_tokens(*text_values)
        best_item: dict[str, Any] | None = None
        best_overlap = 0
        for theme in themes or []:
            if not isinstance(theme, dict):
                continue
            theme_tokens = _text_tokens(
                theme.get("theme_id"),
                theme.get("theme_name"),
                *(theme.get("keywords_ko") or []),
                *(theme.get("keywords_en") or []),
            )
            overlap = len(evidence_tokens & theme_tokens)
            if overlap > best_overlap:
                best_item = theme
                best_overlap = overlap
        if best_item and best_overlap > 1:
            theme_id = str(best_item.get("theme_id") or "").strip()
            return (
                theme_id,
                explicit_theme_name or str(best_item.get("theme_name") or theme_id),
                normalize_theme_type(best_item.get("theme_type") or "none"),
                best_overlap,
            )
        return explicit_theme_id, explicit_theme_name, normalize_theme_type("data_insufficient"), 0

    def _resolve_news_topic(
        self,
        *,
        text_values: list[str],
        explicit_news_topic_id: str,
        explicit_news_topic_name: str,
        explicit_bridge_path: list[str],
    ) -> tuple[str, str, list[str], list[str], dict[str, Any] | None]:
        topics = self.news_topic_taxonomy.get("news_topics") if isinstance(self.news_topic_taxonomy, dict) else []
        by_id = {
            str(item.get("news_topic_id") or "").strip(): item
            for item in topics or []
            if isinstance(item, dict) and str(item.get("news_topic_id") or "").strip()
        }
        if explicit_news_topic_id and explicit_news_topic_id in by_id:
            item = by_id[explicit_news_topic_id]
            return (
                explicit_news_topic_id,
                explicit_news_topic_name or str(item.get("news_topic_name") or explicit_news_topic_id),
                [value for value in _string_list(item.get("aliases_ko")) if value][:2],
                self._bridge_path(item),
                item,
            )
        evidence_tokens = _text_tokens(*text_values)
        best_item: dict[str, Any] | None = None
        best_overlap = 0
        best_aliases: list[str] = []
        for topic in topics or []:
            if not isinstance(topic, dict):
                continue
            topic_tokens = _text_tokens(
                topic.get("news_topic_id"),
                topic.get("news_topic_name"),
                *(topic.get("aliases_ko") or []),
                *(topic.get("aliases_en") or []),
                *(topic.get("keywords_ko") or []),
                *(topic.get("keywords_en") or []),
            )
            overlap_tokens = evidence_tokens & topic_tokens
            overlap = len(overlap_tokens)
            if overlap > best_overlap:
                best_item = topic
                best_overlap = overlap
                best_aliases = [
                    str(value).strip()
                    for value in [
                        *(topic.get("aliases_ko") or []),
                        *(topic.get("aliases_en") or []),
                        *(topic.get("keywords_ko") or []),
                        *(topic.get("keywords_en") or []),
                    ]
                    if str(value).strip() and _text_tokens(value) & overlap_tokens
                ][:3]
        if best_item and best_overlap > 1:
            topic_id = str(best_item.get("news_topic_id") or "").strip()
            topic_name = explicit_news_topic_name or str(best_item.get("news_topic_name") or topic_id)
            return topic_id, topic_name, best_aliases, self._bridge_path(best_item), best_item
        return explicit_news_topic_id, explicit_news_topic_name, [], explicit_bridge_path, None

    def _theme_name_for_id(self, theme_id: str) -> str:
        for theme in self.theme_taxonomy.get("themes") or []:
            if isinstance(theme, dict) and str(theme.get("theme_id") or "").strip() == theme_id:
                return str(theme.get("theme_name") or theme_id).strip()
        return theme_id

    def _theme_type_for_id(self, theme_id: str) -> str:
        for theme in self.theme_taxonomy.get("themes") or []:
            if isinstance(theme, dict) and str(theme.get("theme_id") or "").strip() == theme_id:
                return normalize_theme_type(theme.get("theme_type") or "none")
        return normalize_theme_type("data_insufficient")

    @staticmethod
    def _bridge_path(item: dict[str, Any]) -> list[str]:
        parts: list[str] = []
        mapped_theme_ids = _string_list(item.get("mapped_theme_ids"))
        mapped_industries = _string_list(item.get("mapped_industries"))
        mapped_sub_industries = _string_list(item.get("mapped_sub_industries"))
        mapped_value_chains = _string_list(item.get("mapped_value_chains"))
        if mapped_theme_ids:
            parts.append(f"theme:{mapped_theme_ids[0]}")
        if mapped_industries:
            parts.append(f"industry:{mapped_industries[0]}")
        if mapped_sub_industries:
            parts.append(f"sub:{mapped_sub_industries[0]}")
        if mapped_value_chains:
            parts.append(f"chain:{mapped_value_chains[0]}")
        return parts

    def _infer_source_class(
        self,
        *,
        source_tier: str,
        theme_type: str,
        candidate_codes: list[str],
        title: str,
        summary: str,
        claim: str,
        explicit_source_class: str,
        explicit_news_topic_id: str,
    ) -> str:
        valid = self._policy_source_classes()
        if (
            explicit_source_class in valid
            and explicit_news_topic_id in {"issuer_notice_official", "issuer_filing_official"}
        ):
            return explicit_source_class
        tokens = _text_tokens(title, summary, claim)
        value = "sector_news"
        if explicit_news_topic_id in {"issuer_notice_official", "issuer_filing_official"}:
            value = "issuer_event"
        elif theme_type == "official_policy_theme":
            value = "official_policy"
        elif theme_type in {"political_watch_theme", "rumor_theme"}:
            value = "rumor_watch"
        elif source_tier == "major_news":
            value = "sector_news"
        elif candidate_codes:
            value = "issuer_event"
        elif theme_type in {"contract_order_theme", "supply_chain_theme", "earnings_revision_theme"}:
            value = "official_contract"
        elif source_tier in {"government", "exchange", "disclosure", "official", "semi_official"}:
            if {"policy", "governance", "buyback", "dividend"} & tokens:
                value = "official_policy"
            else:
                value = "official_contract"
        if value not in valid:
            return "sector_news" if "sector_news" in valid else sorted(valid)[0]
        return value

    def _infer_mapping_tier(
        self,
        *,
        candidate_codes: list[str],
        reference_codes: list[str],
        affected_sector: str,
        affected_industries: list[str],
        affected_sub_industries: list[str],
        theme_id: str,
        explicit_mapping_tier: str,
    ) -> str:
        valid = self._policy_mapping_tiers()
        if explicit_mapping_tier in valid:
            return explicit_mapping_tier
        if candidate_codes:
            value = "direct_beneficiary"
        elif reference_codes:
            value = "reference_only"
        elif affected_sector or affected_industries or affected_sub_industries or theme_id:
            value = "value_chain_beneficiary"
        else:
            value = "reference_only"
        return value if value in valid else "reference_only"

    @staticmethod
    def _default_watch_reason(*, source_class: str, mapping_tier: str) -> str:
        if mapping_tier == "value_chain_beneficiary":
            return "AI draft classified as value-chain linkage; operator approval required before score input."
        if mapping_tier == "reference_only":
            return "AI draft classified as reference-only linkage; keep watch-only until upgraded."
        if source_class in {"sector_news", "rumor_watch"}:
            return "AI draft classified as watch-only source class; operator approval required."
        return "AI draft classification; operator approval required before promotion."

    def _llm_classification(self, item: dict[str, Any], *, fallback: dict[str, Any]) -> dict[str, Any]:
        payload = self._llm_prompt_payload(item, fallback=fallback)
        if self.llm_client is not None:
            try:
                return self.llm_client(payload)
            except Exception:
                return {}
        model = str(os.getenv("KIWOM_LONGTERM_ISSUE_LLM_MODEL") or "").strip()
        base_url = str(os.getenv("KIWOM_LONGTERM_ISSUE_LLM_BASE_URL") or "").strip().rstrip("/")
        api_key = str(os.getenv("KIWOM_LONGTERM_ISSUE_LLM_API_KEY") or "").strip()
        if not model or not base_url:
            return {}
        body = {
            "model": model,
            "temperature": 0.1,
            "messages": [
                {"role": "system", "content": payload["system"]},
                {"role": "user", "content": payload["user"]},
            ],
        }
        request = urllib.request.Request(
            f"{base_url}/chat/completions",
            data=json.dumps(body).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                **({"Authorization": f"Bearer {api_key}"} if api_key else {}),
            },
            method="POST",
        )
        try:
            timeout = float(str(os.getenv("KIWOM_LONGTERM_ISSUE_LLM_TIMEOUT_SEC") or DEFAULT_LLM_TIMEOUT_SEC))
        except ValueError:
            timeout = DEFAULT_LLM_TIMEOUT_SEC
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                raw = json.loads(response.read().decode("utf-8"))
        except (urllib.error.URLError, OSError, json.JSONDecodeError, TypeError, ValueError):
            return {}
        try:
            content = raw["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError):
            return {}
        try:
            return json.loads(content) if isinstance(content, str) else {}
        except (json.JSONDecodeError, TypeError, ValueError):
            return {}

    def _llm_prompt_payload(self, item: dict[str, Any], *, fallback: dict[str, Any]) -> dict[str, str]:
        allowed_theme_ids = [
            str(theme.get("theme_id") or "").strip()
            for theme in self.theme_taxonomy.get("themes") or []
            if isinstance(theme, dict) and str(theme.get("theme_id") or "").strip()
        ]
        allowed_news_topic_ids = [
            str(topic.get("news_topic_id") or "").strip()
            for topic in self.news_topic_taxonomy.get("news_topics") or []
            if isinstance(topic, dict) and str(topic.get("news_topic_id") or "").strip()
        ]
        return {
            "system": (
                "You classify Korean long-term research issues for a stock-research queue. "
                "Return JSON only with keys: source_class, mapping_tier, theme_id, theme_name, theme_type, "
                "news_topic_id, news_topic_name, matched_aliases, bridge_path, "
                "affected_sector, affected_industries, affected_sub_industries, affected_themes, affected_codes, "
                "reference_codes, confidence, watch_reason, research_note, rationale. "
                f"Allowed source_class: {sorted(self._policy_source_classes())}. "
                f"Allowed mapping_tier: {sorted(self._policy_mapping_tiers())}. "
                f"Preferred theme_id values: {allowed_theme_ids}. "
                f"Preferred news_topic_id values: {allowed_news_topic_ids}."
            ),
            "user": json.dumps(
                {
                    "item": item,
                    "heuristic_fallback": fallback,
                },
                ensure_ascii=False,
            ),
        }

    def _merge_classification(self, *, base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(override, dict):
            return base
        merged = dict(base)
        for key in (
            "source_class",
            "mapping_tier",
            "theme_id",
            "theme_name",
            "theme_type",
            "news_topic_id",
            "news_topic_name",
            "affected_sector",
            "watch_reason",
            "research_note",
            "rationale",
        ):
            value = override.get(key)
            if isinstance(value, str) and value.strip():
                merged[key] = value.strip()
        for key in ("affected_industries", "affected_sub_industries", "affected_themes", "affected_codes", "reference_codes"):
            values = _string_list(override.get(key))
            if values:
                merged[key] = [_normalize_code(value) if "codes" in key else value for value in values]
        for key in ("matched_aliases", "bridge_path"):
            values = _string_list(override.get(key))
            if values:
                merged[key] = values
        try:
            confidence = float(override.get("confidence"))
            merged["confidence"] = round(max(0.0, min(0.99, confidence)), 3)
        except (TypeError, ValueError):
            pass
        merged["classifier_mode"] = "openai_compatible"
        merged["classified_at"] = _now_iso(self.now_provider)
        merged["review_status"] = "ai_draft"
        return merged
