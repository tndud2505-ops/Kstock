from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable, Iterable, Protocol
from urllib.parse import quote_plus
from urllib.request import Request, urlopen
import xml.etree.ElementTree as ET

from domains.events.domain.event_summary import (
    attach_event_summary_to_watchlist_entry,
    build_stock_event_payload,
)


class EventSearchProvider(Protocol):
    def search_news(self, *, code: str, name: str, group_key: str | None, queries: list[str]) -> list[dict[str, Any]]: ...
    def search_disclosures(self, *, code: str, name: str, group_key: str | None) -> list[dict[str, Any]]: ...


class CallableSearchProvider:
    """외부 API 바인딩을 나중에 꽂기 위한 최소 provider.

    search_news_fn(query, code, name, group_key) -> list[dict]
    search_disclosure_fn(code, name, group_key) -> list[dict]
    """
    def __init__(
        self,
        *,
        search_news_fn: Callable[[str, str, str, str | None], list[dict[str, Any]]] | None = None,
        search_disclosure_fn: Callable[[str, str, str | None], list[dict[str, Any]]] | None = None,
    ) -> None:
        self._search_news_fn = search_news_fn
        self._search_disclosure_fn = search_disclosure_fn

    def search_news(self, *, code: str, name: str, group_key: str | None, queries: list[str]) -> list[dict[str, Any]]:
        if self._search_news_fn is None:
            return []
        out: list[dict[str, Any]] = []
        seen: set[str] = set()
        for query in queries:
            for item in self._search_news_fn(query, code, name, group_key) or []:
                key = str(item.get("title") or "").strip()
                if not key or key in seen:
                    continue
                seen.add(key)
                out.append(item)
        return out

    def search_disclosures(self, *, code: str, name: str, group_key: str | None) -> list[dict[str, Any]]:
        if self._search_disclosure_fn is None:
            return []
        return self._search_disclosure_fn(code, name, group_key) or []


class SampleSamsungProvider:
    def search_news(self, *, code: str, name: str, group_key: str | None, queries: list[str]) -> list[dict[str, Any]]:
        return [
            {"title": "삼성전자 실적 전망 하향", "description": "메모리 업황 둔화 우려", "published_at": "2026-03-31T09:10:00+09:00"},
            {"title": "삼성전자 목표가 하향", "description": "증권가, 단기 수익성 부담 반영", "published_at": "2026-03-31T08:40:00+09:00"},
            {"title": "반도체 업황 회복 지연", "description": "HBM 외 메모리 회복 속도 둔화", "published_at": "2026-03-31T07:20:00+09:00"},
            {"title": "환율 급등", "description": "원달러 환율 변동성 확대", "published_at": "2026-03-31T06:55:00+09:00"},
        ]

    def search_disclosures(self, *, code: str, name: str, group_key: str | None) -> list[dict[str, Any]]:
        return [
            {"report_nm": "자기주식취득결정", "summary": "주주가치 제고 목적", "rcept_dt": "20260331"},
            {"report_nm": "단일판매ㆍ공급계약체결", "summary": "대형 공급계약 체결 공시", "rcept_dt": "20260331"},
        ]


class GoogleNewsRssProvider:
    """API 키 없이 동작 가능한 뉴스 RSS provider.

    - 뉴스: Google News RSS 검색 사용
    - 공시: 외부 연동 전까지 빈 목록 반환
    """

    def __init__(self, *, max_items_per_query: int = 6, timeout_sec: int = 5, max_queries_per_symbol: int = 2) -> None:
        self.max_items_per_query = max(1, int(max_items_per_query))
        self.timeout_sec = max(1, int(timeout_sec))
        self.max_queries_per_symbol = max(1, int(max_queries_per_symbol))

    @staticmethod
    def _normalize_pubdate(value: str) -> str | None:
        text = (value or "").strip()
        if not text:
            return None
        # RFC 2822 형태 예: Tue, 02 Apr 2026 10:00:00 GMT
        try:
            dt = datetime.strptime(text, "%a, %d %b %Y %H:%M:%S %Z")
            return dt.replace(tzinfo=timezone.utc).isoformat(timespec="seconds")
        except Exception:
            return text

    def _fetch_rss_items(self, query: str) -> list[dict[str, Any]]:
        encoded = quote_plus(f"{query} when:7d")
        url = f"https://news.google.com/rss/search?q={encoded}&hl=ko&gl=KR&ceid=KR:ko"
        req = Request(url, headers={"User-Agent": "Mozilla/5.0"})
        try:
            with urlopen(req, timeout=self.timeout_sec) as resp:
                raw = resp.read()
        except Exception:
            return []

        try:
            root = ET.fromstring(raw)
        except Exception:
            return []

        out: list[dict[str, Any]] = []
        for item in root.findall("./channel/item")[: self.max_items_per_query]:
            title = (item.findtext("title") or "").strip()
            desc = (item.findtext("description") or "").strip()
            pub = self._normalize_pubdate(item.findtext("pubDate") or "")
            link = (item.findtext("link") or "").strip()
            if not title:
                continue
            out.append(
                {
                    "title": title,
                    "description": desc,
                    "published_at": pub,
                    "link": link,
                    "source": "google_news_rss",
                }
            )
        return out

    def search_news(self, *, code: str, name: str, group_key: str | None, queries: list[str]) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        seen: set[str] = set()
        for query in queries[: self.max_queries_per_symbol]:
            for item in self._fetch_rss_items(query):
                key = str(item.get("title") or "").strip()
                if not key or key in seen:
                    continue
                seen.add(key)
                out.append(item)
        return out

    def search_disclosures(self, *, code: str, name: str, group_key: str | None) -> list[dict[str, Any]]:
        return []


def build_news_queries(*, code: str, name: str, group_key: str | None, aliases: Iterable[str] | None = None) -> list[str]:
    names = [name.strip(), code.strip()]
    for alias in aliases or []:
        alias = str(alias).strip()
        if alias and alias not in names:
            names.append(alias)

    primary = next((x for x in names if x), code)
    queries = [
        primary,
        f"{primary} 실적 OR 공시 OR 가이던스 OR 목표가",
        f"{primary} 수주 OR 계약 OR 승인 OR 파트너십",
        f"{primary} 소송 OR 리콜 OR 생산중단 OR 영업정지",
    ]
    if group_key:
        queries.append(f"{primary} {group_key}")
    return [q for q in queries if q]


@dataclass
class StockEventRequest:
    code: str
    name: str
    group_key: str | None = None
    aliases: list[str] | None = None


def build_stock_event_payload_from_provider(
    req: StockEventRequest,
    *,
    provider: EventSearchProvider,
    cache_store: Any | None = None,
    max_age_minutes: int = 30,
    fetch_remote_if_missing: bool = True,
) -> dict[str, Any]:
    if cache_store is not None:
        cached = cache_store.get(req.code, max_age_minutes=max_age_minutes)
        if cached is not None:
            return cached

    queries = build_news_queries(code=req.code, name=req.name, group_key=req.group_key, aliases=req.aliases)
    if not fetch_remote_if_missing:
        payload = build_stock_event_payload(
            code=req.code,
            name=req.name,
            group_key=req.group_key,
            disclosure_items=[],
            news_items=[],
        )
        payload["queries"] = queries
        return payload

    disclosure_items = provider.search_disclosures(code=req.code, name=req.name, group_key=req.group_key)
    news_items = provider.search_news(code=req.code, name=req.name, group_key=req.group_key, queries=queries)

    payload = build_stock_event_payload(
        code=req.code,
        name=req.name,
        group_key=req.group_key,
        disclosure_items=disclosure_items,
        news_items=news_items,
    )

    payload["queries"] = queries
    if cache_store is not None:
        cache_store.set(req.code, payload)
    return payload


def build_watchlist_signal_entries_with_events(
    items: list[dict[str, Any]],
    *,
    provider: EventSearchProvider,
    cache_store: Any | None = None,
    max_age_minutes: int = 30,
    include_payload: bool = False,
    fetch_remote_if_missing: bool = True,
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for item in items:
        req = StockEventRequest(
            code=str(item.get("code") or "").upper(),
            name=str(item.get("name") or "").strip(),
            group_key=item.get("group_key"),
            aliases=item.get("aliases") or None,
        )
        payload = build_stock_event_payload_from_provider(
            req,
            provider=provider,
            cache_store=cache_store,
            max_age_minutes=max_age_minutes,
            fetch_remote_if_missing=fetch_remote_if_missing,
        )
        entry = dict(item)
        attach_event_summary_to_watchlist_entry(entry, payload)
        if include_payload:
            entry["event_payload"] = payload
        out.append(entry)
    return out
