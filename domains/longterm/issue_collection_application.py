from __future__ import annotations

import hashlib
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from domains.events.watchlist_event_service_application import EventSearchProvider, build_news_queries


KST = timezone(timedelta(hours=9))


def _now_iso(now_provider: Callable[[], datetime]) -> str:
    return now_provider().astimezone(KST).isoformat(timespec="seconds")


def _string_list(values: Any) -> list[str]:
    if values is None:
        return []
    if isinstance(values, str):
        text = values.strip()
        return [text] if text else []
    if isinstance(values, (list, tuple, set)):
        return [str(item).strip() for item in values if str(item).strip()]
    return []


def _compose_official_disclosure_claim(*, title: str, corp_name: str, summary: str, stock_code: str) -> str:
    normalized_title = str(title or "").strip()
    normalized_corp_name = str(corp_name or "").strip()
    normalized_summary = str(summary or "").strip()
    normalized_stock_code = str(stock_code or "").strip().upper()
    claim = normalized_title or normalized_summary
    if normalized_corp_name and claim and normalized_corp_name not in claim:
        claim = f"{normalized_corp_name} {claim}".strip()
    if normalized_stock_code and claim and normalized_stock_code not in claim:
        claim = f"{normalized_stock_code} {claim}".strip()
    return claim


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


def _official_disclosure_topic_contract(*, source_name: str, source_url: str) -> dict[str, Any]:
    if _is_kind_source(source_name=source_name, source_url=source_url):
        return {
            "source_class": "issuer_event",
            "news_topic_id": "issuer_notice_official",
            "news_topic_name": "Issuer notice / exchange disclosure",
            "bridge_path": [
                "source:exchange",
                "topic:issuer_notice_official",
                "industry:Disclosure",
                "sub:Issuer notice",
                "chain:Single-company exchange notice",
            ],
        }
    if _is_opendart_source(source_name=source_name, source_url=source_url):
        return {
            "source_class": "issuer_event",
            "news_topic_id": "issuer_filing_official",
            "news_topic_name": "Issuer filing / disclosure",
            "bridge_path": [
                "source:disclosure",
                "topic:issuer_filing_official",
                "industry:Disclosure",
                "sub:Filing",
                "chain:Issuer filing document",
            ],
        }
    return {}


class LongTermIssueCollector:
    def __init__(
        self,
        *,
        theme_taxonomy: dict[str, Any] | None,
        universe_by_code: dict[str, dict[str, Any]] | None,
        provider: EventSearchProvider,
        now_provider: Callable[[], datetime] | None = None,
    ) -> None:
        self.theme_taxonomy = theme_taxonomy or {"themes": []}
        self.universe_by_code = universe_by_code or {}
        self.provider = provider
        self.now_provider = now_provider or (lambda: datetime.now(KST))

    def collect(
        self,
        *,
        theme_ids: list[str] | None = None,
        codes: list[str] | None = None,
        include_theme_news: bool = True,
        include_stock_events: bool = False,
        max_themes: int = 5,
        max_codes: int = 20,
    ) -> dict[str, Any]:
        items: list[dict[str, Any]] = []
        if include_theme_news:
            items.extend(self._collect_theme_news(theme_ids=theme_ids, max_themes=max_themes))
        if include_stock_events:
            items.extend(self._collect_stock_events(codes=codes, max_codes=max_codes))
        deduped = self._dedupe_items(items)
        source_readiness = self._source_readiness(include_stock_events=include_stock_events)
        if include_stock_events:
            self._mark_observed_disclosure_readiness(source_readiness, deduped)
        return {
            "collected_at": _now_iso(self.now_provider),
            "collector_mode": "rule_based",
            "source_readiness": source_readiness,
            "items": deduped,
            "stats": {
                "theme_news_count": sum(1 for item in deduped if str(item.get("collector_type") or "") == "theme_news"),
                "stock_event_count": sum(1 for item in deduped if str(item.get("collector_type") or "") == "stock_event"),
                "total_count": len(deduped),
            },
        }

    def _source_readiness(self, *, include_stock_events: bool) -> dict[str, dict[str, Any]]:
        if not include_stock_events:
            return {}
        opendart_api_key = str(getattr(self.provider, "opendart_api_key", "") or "").strip()
        return {
            "kind_exchange_disclosures": {
                "source_name": "KIND",
                "topic_key": "issuer_notice_official",
                "enabled": True,
                "status": "ready",
                "message": "KIND exchange disclosures are available for issuer notice intake.",
            },
            "opendart_official_disclosures": {
                "source_name": "OpenDART",
                "topic_key": "issuer_filing_official",
                "enabled": bool(opendart_api_key),
                "status": "ready" if opendart_api_key else "missing_api_key",
                "message": (
                    "OpenDART disclosures are available for issuer filing intake."
                    if opendart_api_key
                    else "OPENDART_API_KEY is not configured."
                ),
            },
        }

    @staticmethod
    def _mark_observed_disclosure_readiness(
        source_readiness: dict[str, dict[str, Any]],
        items: list[dict[str, Any]],
    ) -> None:
        observed_counts: dict[str, int] = {"kind": 0, "opendart": 0}
        for item in items:
            if not isinstance(item, dict):
                continue
            if str(item.get("source_tier") or "").strip() != "disclosure":
                continue
            source_name = str(item.get("source_name") or "").strip()
            source_url = str(item.get("source_url") or "").strip()
            if _is_kind_source(source_name=source_name, source_url=source_url):
                observed_counts["kind"] += 1
            elif _is_opendart_source(source_name=source_name, source_url=source_url):
                observed_counts["opendart"] += 1

        readiness_map = {
            "kind": "kind_exchange_disclosures",
            "opendart": "opendart_official_disclosures",
        }
        for source_key, readiness_key in readiness_map.items():
            observed_count = int(observed_counts.get(source_key) or 0)
            if observed_count <= 0:
                continue
            readiness = source_readiness.get(readiness_key)
            if not isinstance(readiness, dict):
                continue
            source_name = str(readiness.get("source_name") or source_key).strip() or source_key
            topic_key = str(readiness.get("topic_key") or "").strip()
            readiness["enabled"] = True
            readiness["status"] = "ready"
            readiness["message"] = (
                f"{source_name} disclosures were observed in this scoped collect."
                if topic_key
                else f"{source_name} disclosures were observed in this collect."
            )

    def _collect_theme_news(self, *, theme_ids: list[str] | None, max_themes: int) -> list[dict[str, Any]]:
        requested = {str(theme_id).strip() for theme_id in (theme_ids or []) if str(theme_id).strip()}
        themes = [theme for theme in self.theme_taxonomy.get("themes") or [] if isinstance(theme, dict)]
        selected: list[dict[str, Any]] = []
        for theme in themes:
            theme_id = str(theme.get("theme_id") or "").strip()
            if not theme_id:
                continue
            if requested and theme_id not in requested:
                continue
            selected.append(theme)
        if not requested:
            selected = selected[: max(0, int(max_themes))]

        out: list[dict[str, Any]] = []
        for theme in selected:
            theme_id = str(theme.get("theme_id") or "").strip()
            theme_name = str(theme.get("theme_name") or theme_id).strip()
            linked_industries = _string_list(theme.get("linked_industries"))
            linked_sub_industries = _string_list(theme.get("linked_sub_industries"))
            queries = self._theme_queries(theme)
            for raw in self.provider.search_news(code="", name=theme_name, group_key=theme_id, queries=queries):
                title = str(raw.get("title") or "").strip()
                if not title:
                    continue
                out.append(
                    {
                        "issue_id": self._issue_id(
                            title=title,
                            source_url=str(raw.get("link") or raw.get("source_url") or "").strip(),
                            published_at=raw.get("published_at") or raw.get("pubDate"),
                            affected_codes=[],
                            affected_themes=[theme_id],
                        ),
                        "title": title,
                        "claim": title,
                        "summary": str(raw.get("description") or raw.get("summary") or "").strip(),
                        "source_name": str(raw.get("source") or "theme_news_search").strip(),
                        "source_url": str(raw.get("link") or raw.get("source_url") or "").strip(),
                        "source_tier": "major_news",
                        "published_at": raw.get("published_at") or raw.get("pubDate"),
                        "theme_id": theme_id,
                        "theme_name": theme_name,
                        "affected_themes": [theme_id],
                        "affected_industries": linked_industries,
                        "affected_sub_industries": linked_sub_industries,
                        "collector_type": "theme_news",
                        "status": "queued",
                    }
                )
        return out

    def _collect_stock_events(self, *, codes: list[str] | None, max_codes: int) -> list[dict[str, Any]]:
        selected_codes = [str(code).strip().upper() for code in (codes or []) if str(code).strip()]
        selected_codes = selected_codes[: max(0, int(max_codes))]
        out: list[dict[str, Any]] = []
        for code in selected_codes:
            meta = self.universe_by_code.get(code) or {}
            name = str(meta.get("name") or code).strip()
            group_key = meta.get("group_key")
            queries = build_news_queries(code=code, name=name, group_key=group_key, aliases=meta.get("aliases") or [])
            for raw in self.provider.search_news(code=code, name=name, group_key=group_key, queries=queries):
                title = str(raw.get("title") or "").strip()
                if not title:
                    continue
                out.append(
                    {
                        "issue_id": self._issue_id(
                            title=title,
                            source_url=str(raw.get("link") or raw.get("source_url") or "").strip(),
                            published_at=raw.get("published_at") or raw.get("pubDate"),
                            affected_codes=[code],
                            affected_themes=[],
                        ),
                        "title": title,
                        "claim": title,
                        "summary": str(raw.get("description") or raw.get("summary") or "").strip(),
                        "source_name": str(raw.get("source") or "stock_news_search").strip(),
                        "source_url": str(raw.get("link") or raw.get("source_url") or "").strip(),
                        "source_tier": "major_news",
                        "published_at": raw.get("published_at") or raw.get("pubDate"),
                        "affected_codes": [code],
                        "affected_industries": _string_list(meta.get("industry")),
                        "affected_sub_industries": _string_list(meta.get("sub_industry")),
                        "collector_type": "stock_event",
                        "status": "queued",
                    }
                )
            for raw in self.provider.search_disclosures(code=code, name=name, group_key=group_key):
                title = str(raw.get("title") or raw.get("report_nm") or "").strip()
                summary = str(raw.get("summary") or raw.get("body") or "").strip()
                corp_name = str(raw.get("corp_name") or "").strip()
                if not title:
                    continue
                source_name = str(raw.get("source_name") or raw.get("source") or "disclosure_search").strip()
                source_url = str(raw.get("link") or raw.get("source_url") or "").strip()
                official_topic_contract = _official_disclosure_topic_contract(source_name=source_name, source_url=source_url)
                out.append(
                    {
                        "issue_id": self._issue_id(
                            title=title,
                            source_url=source_url,
                            published_at=raw.get("published_at") or raw.get("rcept_dt"),
                            affected_codes=[code],
                            affected_themes=[],
                        ),
                        "title": title,
                        "claim": _compose_official_disclosure_claim(
                            title=title,
                            corp_name=corp_name,
                            summary=summary,
                            stock_code=code,
                        ),
                        "summary": summary,
                        "corp_name": corp_name,
                        "source_name": source_name,
                        "source_url": source_url,
                        "source_tier": "disclosure",
                        "published_at": raw.get("published_at") or raw.get("rcept_dt"),
                        "affected_codes": [code],
                        "affected_industries": _string_list(meta.get("industry")),
                        "affected_sub_industries": _string_list(meta.get("sub_industry")),
                        "collector_type": "stock_event",
                        "status": "queued",
                        **official_topic_contract,
                    }
                )
        return out

    @staticmethod
    def _theme_queries(theme: dict[str, Any]) -> list[str]:
        theme_name = str(theme.get("theme_name") or theme.get("theme_id") or "").strip()
        keywords = _string_list(theme.get("keywords_ko")) + _string_list(theme.get("keywords_en"))
        queries: list[str] = []
        if theme_name:
            queries.append(theme_name)
        for keyword in keywords[:4]:
            if keyword not in queries:
                queries.append(keyword)
        return queries[:4]

    @staticmethod
    def _dedupe_items(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        seen: set[str] = set()
        for item in items:
            key = "||".join(
                [
                    str(item.get("title") or "").strip(),
                    str(item.get("source_url") or "").strip(),
                    str(item.get("published_at") or "").strip(),
                    ",".join(_string_list(item.get("affected_codes"))),
                    ",".join(_string_list(item.get("affected_themes"))),
                ]
            )
            if key in seen:
                continue
            seen.add(key)
            out.append(item)
        return out

    @staticmethod
    def _issue_id(*, title: str, source_url: str, published_at: Any, affected_codes: list[str], affected_themes: list[str]) -> str:
        seed = "||".join(
            [
                str(title or "").strip().lower(),
                str(source_url or "").strip().lower(),
                str(published_at or "").strip().lower(),
                ",".join(str(code).strip().upper() for code in affected_codes if str(code).strip()),
                ",".join(str(theme).strip().lower() for theme in affected_themes if str(theme).strip()),
            ]
        )
        return f"issue-{hashlib.sha1(seed.encode('utf-8')).hexdigest()[:12]}"
