from __future__ import annotations

import json
import os
from io import BytesIO
from dataclasses import dataclass
from datetime import datetime, timezone
from datetime import timedelta
from html import unescape
from typing import Any, Callable, Iterable, Protocol
from urllib.parse import quote_plus
from urllib.parse import urlencode
from urllib.request import Request, urlopen
import xml.etree.ElementTree as ET
from zipfile import BadZipFile, ZipFile
import re

from domains.events.event_classifier_domain import classify_raw_item
from domains.events.event_summary_domain import (
    attach_event_summary_to_watchlist_entry,
    build_stock_event_payload,
    event_signal_level,
    event_sort_key,
    summary_line,
)


_MOJIBAKE_MARKERS = ("챙", "챘", "챠", "챗", "횂", "횄", "�")


class OpenDartFetchError(RuntimeError):
    """OpenDART retrieval failed before a complete result set was available."""


def _looks_broken_text(value: str) -> bool:
    text = str(value or "")
    if not text:
        return False
    if any(marker in text for marker in _MOJIBAKE_MARKERS):
        return True
    compact = text.replace(" ", "")
    return len(compact) >= 4 and compact.count("?") >= max(2, len(compact) // 4)


def _repair_text(value: str) -> str:
    text = str(value or "")
    if not text:
        return ""
    if not _looks_broken_text(text):
        return text
    try:
        repaired = text.encode("latin-1").decode("utf-8")
    except UnicodeError:
        repaired = text
    return repaired if repaired and not _looks_broken_text(repaired) else text


def _normalize_event_item(item: dict[str, Any], *, code: str, name: str, group_key: str | None) -> dict[str, Any]:
    normalized = dict(item)
    normalized["code"] = code
    normalized["name"] = name
    title = _repair_text(str(normalized.get("title") or "")).strip()
    summary_source = _repair_text(str(normalized.get("summary_source") or "")).strip()
    if _looks_broken_text(title):
        title = ""
    normalized["summary_source"] = "" if _looks_broken_text(summary_source) else summary_source
    reclassified = classify_raw_item(
        code=code,
        name=name,
        group_key=group_key,
        source=str(normalized.get("source") or "").strip() or "news",
        title=title or str(normalized.get("title") or ""),
        summary_source=normalized["summary_source"] or str(normalized.get("summary") or ""),
        published_at=normalized.get("published_at"),
    )
    normalized.update({
        "scope": reclassified.get("scope"),
        "event_type": reclassified.get("event_type"),
        "direction": reclassified.get("direction"),
        "severity": reclassified.get("severity"),
        "tag": reclassified.get("tag"),
        "sector_hits": reclassified.get("sector_hits"),
        "numbers": reclassified.get("numbers"),
    })
    normalized["title"] = title or reclassified.get("title") or ""
    normalized["summary"] = summary_line(str(normalized.get("event_type") or "other"))
    normalized["signal_level"] = event_signal_level(normalized.get("event_type"), normalized.get("severity"))
    return normalized


def _normalized_event_tags(values: Iterable[Any]) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for raw in values:
        text = _repair_text(str(raw or "")).strip()
        if not text or _looks_broken_text(text) or text in seen:
            continue
        seen.add(text)
        out.append(text)
    return out


def _normalize_event_payload(payload: dict[str, Any], *, req: "StockEventRequest") -> dict[str, Any]:
    normalized = dict(payload)
    normalized["code"] = req.code
    normalized["name"] = req.name
    for key in ("direct_events", "sector_events", "macro_events"):
        rows = normalized.get(key) or []
        normalized_rows = [
            _normalize_event_item(item, code=req.code, name=req.name, group_key=req.group_key)
            for item in rows
            if isinstance(item, dict)
        ]
        normalized_rows.sort(key=event_sort_key, reverse=True)
        normalized[key] = normalized_rows
    normalized["top_risks"] = _normalized_event_tags(normalized.get("top_risks") or [])
    normalized["top_catalysts"] = _normalized_event_tags(normalized.get("top_catalysts") or [])
    all_items = [
        item
        for key in ("direct_events", "sector_events", "macro_events")
        for item in normalized.get(key) or []
    ]
    all_items.sort(key=event_sort_key, reverse=True)
    top_event = all_items[0] if all_items else None
    normalized["last_event_summary"] = str((top_event or {}).get("summary") or "").strip()
    normalized["event_direction"] = (top_event or {}).get("direction")
    normalized["event_severity"] = (top_event or {}).get("severity")
    normalized["event_signal_level"] = (top_event or {}).get("signal_level")
    normalized["last_updated_at"] = (top_event or {}).get("published_at")
    normalized["total_events"] = int(
        normalized.get("total_events")
        or sum(len(normalized.get(key) or []) for key in ("direct_events", "sector_events", "macro_events"))
    )
    normalized["queries"] = [str(query or "").strip() for query in normalized.get("queries") or [] if str(query or "").strip()]
    return normalized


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
    """뉴스 RSS와 OpenDART/KIND 공시 provider.

    OpenDART 키가 없거나 일시 실패하면 KIND를 계속 시도한다.
    """

    def __init__(self, *, max_items_per_query: int = 6, timeout_sec: int = 5, max_queries_per_symbol: int = 2) -> None:
        self.max_items_per_query = max(1, int(max_items_per_query))
        self.timeout_sec = max(1, int(timeout_sec))
        self.max_queries_per_symbol = max(1, int(max_queries_per_symbol))
        self.now_provider = lambda: datetime.now(timezone.utc)
        self.opendart_api_key = str(os.getenv("OPENDART_API_KEY") or "").strip()
        self.disclosure_days_back = 14
        self.disclosure_page_count = 100
        self.disclosure_max_pages = 100
        self.disclosure_fetcher: Callable[..., list[dict[str, Any]]] | None = None
        self.corp_code_fetcher: Callable[..., dict[str, str]] | None = None
        self._corp_code_by_stock_code: dict[str, str] | None = None
        self.kind_lookup_fetcher: Callable[..., list[dict[str, Any]]] | None = None
        self.kind_disclosure_fetcher: Callable[..., str] | None = None
        self.kind_disclosure_page_size = 20

    @staticmethod
    def _default_kind_lookup_fetcher(*, code: str, timeout_sec: int) -> list[dict[str, Any]]:
        query = urlencode({"method": "searchCorpNameJson", "searchCorpName": code, "searchCodeType": "number"})
        req = Request(
            "https://kind.krx.co.kr/common/searchcorpname.do",
            data=query.encode("ascii"),
            headers={
                "User-Agent": "Mozilla/5.0",
                "Content-Type": "application/x-www-form-urlencoded; charset=EUC-KR",
            },
        )
        try:
            with urlopen(req, timeout=timeout_sec) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
        except Exception:
            return []
        return [item for item in payload if isinstance(item, dict)] if isinstance(payload, list) else []

    @staticmethod
    def _default_kind_disclosure_fetcher(
        *,
        rep_issu_srt_cd: str,
        corp_name: str,
        from_date: str,
        to_date: str,
        page_size: int,
        timeout_sec: int,
    ) -> str:
        query = urlencode(
            {
                "method": "searchDisclosureByCorpSub",
                "forward": "searchdisclosurebycorp_sub",
                "currentPageSize": max(1, int(page_size)),
                "pageIndex": 1,
                "orderIndex": 1,
                "orderMode": 1,
                "orderStat": "D",
                "repIsuSrtCd": rep_issu_srt_cd,
                "allRepIsuSrtCd": "",
                "searchCorpName": corp_name,
                "searchMode": "",
                "searchCodeType": "number",
                "reportNm": "",
                "reportCd": "",
                "fromDate": from_date,
                "toDate": to_date,
                "reportNmTemp": "",
                "lastReport": "",
            },
            encoding="euc-kr",
            errors="ignore",
        )
        req = Request(
            "https://kind.krx.co.kr/disclosure/searchdisclosurebycorp.do",
            data=query.encode("ascii"),
            headers={
                "User-Agent": "Mozilla/5.0",
                "Content-Type": "application/x-www-form-urlencoded; charset=EUC-KR",
            },
        )
        with urlopen(req, timeout=timeout_sec) as resp:
            return resp.read().decode("utf-8", "ignore")

    @staticmethod
    def _normalize_kind_datetime(value: str) -> str | None:
        text = (value or "").strip()
        if not text:
            return None
        try:
            dt = datetime.strptime(text, "%Y-%m-%d %H:%M:%S")
        except ValueError:
            try:
                dt = datetime.strptime(text, "%Y-%m-%d %H:%M")
            except ValueError:
                return None
        return dt.replace(tzinfo=timezone(timedelta(hours=9))).isoformat(timespec="seconds")

    @classmethod
    def _parse_kind_disclosure_html(cls, html: str) -> list[dict[str, Any]]:
        pattern = re.compile(
            r"<td class=\"txc\">(?P<published_at>[^<]+)</td>\s*"
            r"<td>.*?title='(?P<corp_name>[^']+)'>.*?</a>.*?</td>\s*"
            r"<td><a href=\"#viewer\" onclick=\"openDisclsViewer\('(?P<acptno>\d+)',''\)\" title='(?P<title>[^']+)'>",
            re.DOTALL,
        )
        out: list[dict[str, Any]] = []
        seen: set[str] = set()
        for match in pattern.finditer(html or ""):
            acptno = str(match.group("acptno") or "").strip()
            title = unescape(str(match.group("title") or "").strip())
            corp_name = unescape(str(match.group("corp_name") or "").strip())
            published_at = cls._normalize_kind_datetime(str(match.group("published_at") or ""))
            if not acptno or not title:
                continue
            key = f"{acptno}:{title}"
            if key in seen:
                continue
            seen.add(key)
            out.append(
                {
                    "report_nm": title,
                    "summary": title,
                    "published_at": published_at,
                    "corp_name": corp_name,
                    "link": f"https://kind.krx.co.kr/common/disclsviewer.do?method=search&acptno={acptno}",
                    "source": "KIND",
                    "source_name": "KIND",
                    "source_url": f"https://kind.krx.co.kr/common/disclsviewer.do?method=search&acptno={acptno}",
                    "acptno": acptno,
                }
            )
        return out

    @staticmethod
    def _default_open_dart_corp_code_fetcher(*, api_key: str, timeout_sec: int) -> dict[str, str]:
        query = urlencode({"crtfc_key": api_key})
        req = Request(
            f"https://opendart.fss.or.kr/api/corpCode.xml?{query}",
            headers={"User-Agent": "Mozilla/5.0"},
        )
        try:
            with urlopen(req, timeout=timeout_sec) as resp:
                archive_bytes = resp.read()
            with ZipFile(BytesIO(archive_bytes)) as archive:
                xml_name = next(
                    (name for name in archive.namelist() if name.lower().endswith(".xml")),
                    "",
                )
                if not xml_name:
                    return {}
                root = ET.fromstring(archive.read(xml_name))
        except (OSError, BadZipFile, ET.ParseError, StopIteration):
            return {}

        mapping: dict[str, str] = {}
        for item in root.findall(".//list"):
            stock_code = str(item.findtext("stock_code") or "").strip().upper().removeprefix("A")
            corp_code = str(item.findtext("corp_code") or "").strip()
            if re.fullmatch(r"\d{6}", stock_code) and re.fullmatch(r"\d{8}", corp_code):
                mapping[stock_code] = corp_code
        return mapping

    def _open_dart_corp_code(self, stock_code: str) -> str | None:
        if self._corp_code_by_stock_code is None:
            fetch = self.corp_code_fetcher or self._default_open_dart_corp_code_fetcher
            self._corp_code_by_stock_code = fetch(
                api_key=str(self.opendart_api_key or "").strip(),
                timeout_sec=self.timeout_sec,
            )
        corp_code = str(self._corp_code_by_stock_code.get(stock_code) or "").strip()
        return corp_code if re.fullmatch(r"\d{8}", corp_code) else None

    @staticmethod
    def _default_open_dart_fetcher(
        *,
        api_key: str,
        bgn_de: str,
        end_de: str,
        page_count: int,
        timeout_sec: int,
        corp_code: str | None = None,
        corp_cls: str | None = None,
        max_pages: int = 100,
        raise_on_error: bool = False,
    ) -> list[dict[str, Any]]:
        normalized_page_count = max(1, min(100, int(page_count)))
        normalized_max_pages = max(1, int(max_pages))
        rows: list[dict[str, Any]] = []
        page_no = 1

        while page_no <= normalized_max_pages:
            params = {
                "crtfc_key": api_key,
                "bgn_de": bgn_de,
                "end_de": end_de,
                "page_no": page_no,
                "page_count": normalized_page_count,
                "sort": "date",
                "sort_mth": "desc",
            }
            if corp_code:
                params["corp_code"] = corp_code
            elif corp_cls in {"Y", "K", "N", "E"}:
                params["corp_cls"] = corp_cls
            req = Request(
                f"https://opendart.fss.or.kr/api/list.json?{urlencode(params)}",
                headers={"User-Agent": "Mozilla/5.0"},
            )
            try:
                with urlopen(req, timeout=timeout_sec) as resp:
                    payload = json.loads(resp.read().decode("utf-8"))
            except Exception as exc:
                if raise_on_error:
                    raise OpenDartFetchError("OpenDART disclosure request failed") from exc
                return []
            if not isinstance(payload, dict):
                if raise_on_error:
                    raise OpenDartFetchError("OpenDART disclosure response was not an object")
                return []

            status = str(payload.get("status") or "").strip()
            if status == "013":
                return rows
            if status != "000":
                if raise_on_error:
                    raise OpenDartFetchError(f"OpenDART disclosure response status was {status or 'missing'}")
                return []

            page_rows = payload.get("list")
            if not isinstance(page_rows, list):
                if raise_on_error:
                    raise OpenDartFetchError("OpenDART disclosure rows were missing")
                return []
            rows.extend(item for item in page_rows if isinstance(item, dict))

            try:
                total_pages = max(1, int(payload.get("total_page") or 1))
            except (TypeError, ValueError):
                if raise_on_error:
                    raise OpenDartFetchError("OpenDART disclosure total_page was invalid")
                return []
            if total_pages > normalized_max_pages:
                if raise_on_error:
                    raise OpenDartFetchError(
                        f"OpenDART disclosure result exceeds the {normalized_max_pages}-page safety limit"
                    )
                return []
            if page_no >= total_pages:
                return rows
            page_no += 1

        return rows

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
        normalized_code = str(code or "").strip().upper().removeprefix("A")
        if not normalized_code:
            return []
        out: list[dict[str, Any]] = []
        seen: set[str] = set()

        def _push(row: dict[str, Any]) -> None:
            key = "||".join(
                [
                    str(row.get("source_name") or row.get("source") or "").strip(),
                    str(row.get("source_url") or row.get("link") or "").strip(),
                    str(row.get("report_nm") or row.get("title") or "").strip(),
                ]
            )
            if not key or key in seen:
                return
            seen.add(key)
            out.append(row)

        api_key = str(self.opendart_api_key or "").strip()
        now = self.now_provider()
        if now.tzinfo is None:
            now = now.replace(tzinfo=timezone.utc)
        end = now.astimezone(timezone.utc)
        start = end - timedelta(days=max(1, int(self.disclosure_days_back)))
        if api_key:
            fetch = self.disclosure_fetcher or self._default_open_dart_fetcher
            corp_code = None
            if self.disclosure_fetcher is None:
                corp_code = self._open_dart_corp_code(normalized_code)
            rows = (
                fetch(
                    api_key=api_key,
                    corp_code=corp_code,
                    bgn_de=start.strftime("%Y%m%d"),
                    end_de=end.strftime("%Y%m%d"),
                    page_count=max(1, int(self.disclosure_page_count)),
                    max_pages=max(1, int(self.disclosure_max_pages)),
                    timeout_sec=self.timeout_sec,
                )
                if self.disclosure_fetcher is not None or corp_code is not None
                else []
            )
            for raw in rows:
                stock_code = str(raw.get("stock_code") or "").strip().upper().removeprefix("A")
                receipt_no = str(raw.get("rcept_no") or "").strip()
                report_name = str(raw.get("report_nm") or "").strip()
                if stock_code != normalized_code or not receipt_no or not report_name:
                    continue
                _push(
                    {
                        "report_nm": report_name,
                        "summary": report_name,
                        "corp_name": str(raw.get("corp_name") or "").strip(),
                        "rcept_dt": str(raw.get("rcept_dt") or "").strip(),
                        "receipt_no": receipt_no,
                        "link": f"https://dart.fss.or.kr/dsaf001/main.do?rcpNo={receipt_no}",
                        "source": "OpenDART",
                        "source_name": "OpenDART",
                        "source_url": f"https://dart.fss.or.kr/dsaf001/main.do?rcpNo={receipt_no}",
                    }
                )
        kind_lookup = self.kind_lookup_fetcher or self._default_kind_lookup_fetcher
        kind_rows = kind_lookup(code=normalized_code, timeout_sec=self.timeout_sec)
        rep_issu_srt_cd = ""
        corp_name = str(name or "").strip()
        if kind_rows:
            first = kind_rows[0]
            rep_issu_srt_cd = str(first.get("repisusrtcd") or first.get("repIsuSrtCd") or "").strip()
            corp_name = str(first.get("comabbrv") or first.get("repisusrtkornm") or corp_name).strip() or corp_name
        if rep_issu_srt_cd:
            kind_fetch = self.kind_disclosure_fetcher or self._default_kind_disclosure_fetcher
            try:
                html = kind_fetch(
                    rep_issu_srt_cd=rep_issu_srt_cd,
                    corp_name=corp_name,
                    from_date=start.astimezone(timezone(timedelta(hours=9))).strftime("%Y%m%d"),
                    to_date=end.astimezone(timezone(timedelta(hours=9))).strftime("%Y%m%d"),
                    page_size=max(1, int(self.kind_disclosure_page_size)),
                    timeout_sec=self.timeout_sec,
                )
            except Exception:
                html = ""
            for row in self._parse_kind_disclosure_html(html):
                _push(row)
        return out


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
            return _normalize_event_payload(cached, req=req)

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
        return _normalize_event_payload(payload, req=req)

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
    payload = _normalize_event_payload(payload, req=req)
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
