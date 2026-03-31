from __future__ import annotations

import html
import re
from datetime import datetime, timezone, timedelta
from typing import Any, Iterable

_KST = timezone(timedelta(hours=9))


_EVENT_RULES: list[dict[str, Any]] = [
    {"pattern": r"유상증자|제3자배정", "event_type": "dilution", "direction": "negative", "severity": 90, "tag": "희석우려"},
    {"pattern": r"전환사채|CB|신주인수권부사채|BW", "event_type": "convertible", "direction": "negative", "severity": 80, "tag": "잠재희석"},
    {"pattern": r"자기주식\s*취득|자사주\s*매입|자사주\s*소각", "event_type": "buyback", "direction": "positive", "severity": 45, "tag": "자사주"},
    {"pattern": r"실적\s*하향|가이던스\s*하향|영업이익\s*하향|목표가\s*하향|적자", "event_type": "earnings_cut", "direction": "negative", "severity": 78, "tag": "실적우려"},
    {"pattern": r"리콜|화재|생산중단|영업정지|사고", "event_type": "operations_issue", "direction": "negative", "severity": 88, "tag": "생산차질"},
    {"pattern": r"소송|피소|가처분|조사|제재|검찰", "event_type": "legal_issue", "direction": "negative", "severity": 76, "tag": "법적리스크"},
    {"pattern": r"단일판매|공급계약|수주|계약체결|승인|허가|파트너십", "event_type": "contract_or_approval", "direction": "positive", "severity": 58, "tag": "수주/승인"},
    {"pattern": r"증설|신공장|양산|출시", "event_type": "capacity_or_launch", "direction": "positive", "severity": 50, "tag": "증설/출시"},
]

_MACRO_KEYWORDS = ("금리", "환율", "관세", "정책", "지수", "물가", "고용", "연준")
_SECTOR_KEYWORDS: dict[str, tuple[str, ...]] = {
    "semiconductor": ("반도체", "메모리", "DRAM", "낸드", "HBM", "파운드리"),
    "battery": ("배터리", "양극재", "전해액", "리튬", "IRA"),
    "bio": ("바이오", "임상", "FDA", "허가", "신약"),
    "auto": ("자동차", "완성차", "EV", "전기차", "차량용"),
}

_EVENT_TEMPLATES: dict[str, str] = {
    "dilution": "희석 가능성 이벤트 확인. 단기 수급 부담 가능성.",
    "convertible": "잠재 희석 이벤트 확인. 오버행 가능성 점검 필요.",
    "buyback": "자사주 관련 이벤트 확인. 주주환원 측면은 긍정적.",
    "earnings_cut": "실적/가이던스 약화 이슈 확인. 단기 센티먼트 악화 가능성.",
    "operations_issue": "생산·영업 차질 이슈 확인. 변동성 확대 주의.",
    "legal_issue": "법적/규제 리스크 이슈 확인. 불확실성 확대 가능성.",
    "contract_or_approval": "수주·승인 성격 이벤트 확인. 단기 모멘텀에는 우호적일 수 있음.",
    "capacity_or_launch": "증설·출시 성격 이벤트 확인. 중기 기대감은 긍정적일 수 있음.",
    "other": "관련 이벤트 확인. 추가 확인 필요.",
}


def _clean_text(text: str) -> str:
    text = html.unescape(text or "")
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _extract_numbers(text: str) -> dict[str, list[str]]:
    return {
        "pct": re.findall(r"(\d+(?:\.\d+)?)\s*%", text),
        "amount_eok": re.findall(r"(\d[\d,]*)\s*억", text),
        "shares": re.findall(r"(\d[\d,]*)\s*주", text),
    }


def _classify_event_text(text: str) -> dict[str, Any]:
    for rule in _EVENT_RULES:
        if re.search(rule["pattern"], text, flags=re.IGNORECASE):
            return {
                "event_type": rule["event_type"],
                "direction": rule["direction"],
                "severity": int(rule["severity"]),
                "tag": rule["tag"],
            }
    return {"event_type": "other", "direction": "neutral", "severity": 25, "tag": "일반"}


def _resolve_scope(*, text: str, name: str, group_key: str | None) -> str:
    clean_name = (name or "").strip()
    if clean_name and clean_name in text:
        return "direct"
    if group_key:
        for kw in _SECTOR_KEYWORDS.get(group_key, ()):
            if kw and kw in text:
                return "sector"
    if any(kw in text for kw in _MACRO_KEYWORDS):
        return "macro"
    return "direct" if clean_name else "macro"


def _summary_line(event_type: str) -> str:
    return _EVENT_TEMPLATES.get(event_type, _EVENT_TEMPLATES["other"])


def build_event_items(
    *,
    code: str,
    name: str,
    group_key: str | None = None,
    disclosure_items: Iterable[dict[str, Any]] | None = None,
    news_items: Iterable[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []

    for raw in disclosure_items or []:
        title = _clean_text(str(raw.get("title") or raw.get("report_nm") or ""))
        body = _clean_text(str(raw.get("summary") or raw.get("body") or ""))
        text = f"{title} {body}".strip()
        base = _classify_event_text(text)
        scope = _resolve_scope(text=text, name=name, group_key=group_key)
        out.append({
            "source": "disclosure",
            "code": code,
            "name": name,
            "scope": scope,
            "title": title,
            "summary_source": body,
            "event_type": base["event_type"],
            "direction": base["direction"],
            "severity": base["severity"] + (10 if scope == "direct" else 0),
            "tag": base["tag"],
            "numbers": _extract_numbers(text),
            "published_at": raw.get("published_at") or raw.get("rcept_dt"),
            "summary": _summary_line(base["event_type"]),
        })

    for raw in news_items or []:
        title = _clean_text(str(raw.get("title") or ""))
        body = _clean_text(str(raw.get("description") or raw.get("summary") or ""))
        text = f"{title} {body}".strip()
        base = _classify_event_text(text)
        scope = _resolve_scope(text=text, name=name, group_key=group_key)
        out.append({
            "source": "news",
            "code": code,
            "name": name,
            "scope": scope,
            "title": title,
            "summary_source": body,
            "event_type": base["event_type"],
            "direction": base["direction"],
            "severity": base["severity"] + (10 if scope == "direct" else 0),
            "tag": base["tag"],
            "numbers": _extract_numbers(text),
            "published_at": raw.get("published_at") or raw.get("pubDate"),
            "summary": _summary_line(base["event_type"]),
        })

    out.sort(key=lambda x: (x.get("severity") or 0), reverse=True)
    return out


def build_stock_event_payload(
    *,
    code: str,
    name: str,
    group_key: str | None = None,
    disclosure_items: Iterable[dict[str, Any]] | None = None,
    news_items: Iterable[dict[str, Any]] | None = None,
) -> dict[str, Any]:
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

    risk_tags: list[str] = []
    catalyst_tags: list[str] = []
    for x in items:
        tag = str(x.get("tag") or "").strip()
        if not tag:
            continue
        if x.get("direction") == "negative":
            if tag not in risk_tags:
                risk_tags.append(tag)
        elif x.get("direction") == "positive":
            if tag not in catalyst_tags:
                catalyst_tags.append(tag)

    top_event = items[0] if items else None
    last_summary = top_event.get("summary") if top_event else ""
    last_direction = top_event.get("direction") if top_event else None
    last_severity = top_event.get("severity") if top_event else None
    last_updated = top_event.get("published_at") if top_event else None

    return {
        "code": code,
        "name": name,
        "last_updated_at": last_updated,
        "last_event_summary": last_summary,
        "event_direction": last_direction,
        "event_severity": last_severity,
        "direct_events": direct_events,
        "sector_events": sector_events,
        "macro_events": macro_events,
        "top_risks": risk_tags[:4],
        "top_catalysts": catalyst_tags[:4],
        "total_events": len(items),
    }


def attach_event_summary_to_watchlist_entry(
    entry: dict[str, Any],
    *,
    code: str,
    name: str,
    group_key: str | None = None,
    disclosure_items: Iterable[dict[str, Any]] | None = None,
    news_items: Iterable[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    payload = build_stock_event_payload(
        code=code,
        name=name,
        group_key=group_key,
        disclosure_items=disclosure_items,
        news_items=news_items,
    )
    entry.update({
        "last_event_summary": payload.get("last_event_summary", ""),
        "event_direction": payload.get("event_direction"),
        "event_severity": payload.get("event_severity"),
        "event_updated_at": payload.get("last_updated_at"),
        "top_risks": payload.get("top_risks", []),
        "top_catalysts": payload.get("top_catalysts", []),
    })
    return entry


def sample_samsung_event_payload() -> dict[str, Any]:
    return build_stock_event_payload(
        code="005930",
        name="삼성전자",
        group_key="semiconductor",
        disclosure_items=[
            {"report_nm": "자기주식취득결정", "summary": "주주가치 제고 목적"},
            {"report_nm": "단일판매ㆍ공급계약체결", "summary": "대형 공급계약 체결 공시"},
        ],
        news_items=[
            {"title": "삼성전자 실적 전망 하향", "description": "메모리 업황 둔화 우려"},
            {"title": "삼성전자 목표가 하향", "description": "증권가, 단기 수익성 부담 반영"},
            {"title": "반도체 업황 회복 지연", "description": "HBM 외 메모리 회복 속도 둔화"},
            {"title": "환율 급등", "description": "원달러 환율 변동성 확대"},
        ],
    )
