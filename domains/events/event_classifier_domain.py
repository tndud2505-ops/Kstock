from __future__ import annotations

import html
import re
from typing import Any

from .event_rules_domain import EVENT_RULES, MACRO_KEYWORDS
from .sector_resolver_domain import match_sector_keywords


def clean_text(text: str) -> str:
    text = html.unescape(text or "")
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def extract_numbers(text: str) -> dict[str, list[str]]:
    return {
        "pct": re.findall(r"(\d+(?:\.\d+)?)\s*%", text),
        "amount_eok": re.findall(r"(\d[\d,]*)\s*억", text),
        "shares": re.findall(r"(\d[\d,]*)\s*주", text),
    }


def classify_event_text(text: str) -> dict[str, Any]:
    for rule in EVENT_RULES:
        if re.search(rule["pattern"], text, flags=re.IGNORECASE):
            return {
                "event_type": rule["event_type"],
                "direction": rule["direction"],
                "severity": int(rule["severity"]),
                "tag": rule["tag"],
            }
    return {"event_type": "other", "direction": "neutral", "severity": 25, "tag": "일반"}


def resolve_scope(*, text: str, name: str, group_key: str | None) -> tuple[str, list[str]]:
    clean_name = (name or "").strip()
    if clean_name and clean_name in text:
        return "direct", []

    sector_hits = match_sector_keywords(text, group_key)
    if sector_hits:
        return "sector", sector_hits

    if any(kw in text for kw in MACRO_KEYWORDS):
        return "macro", []

    return ("direct", []) if clean_name else ("macro", [])


def classify_raw_item(*, code: str, name: str, group_key: str | None, source: str, title: str, summary_source: str, published_at: str | None = None) -> dict[str, Any]:
    title = clean_text(title)
    summary_source = clean_text(summary_source)
    text = f"{title} {summary_source}".strip()
    base = classify_event_text(text)
    scope, sector_hits = resolve_scope(text=text, name=name, group_key=group_key)
    severity = int(base["severity"]) + (10 if scope == "direct" else 0)

    return {
        "source": source,
        "code": code,
        "name": name,
        "scope": scope,
        "title": title,
        "summary_source": summary_source,
        "event_type": base["event_type"],
        "direction": base["direction"],
        "severity": severity,
        "tag": base["tag"],
        "sector_hits": sector_hits,
        "numbers": extract_numbers(text),
        "published_at": published_at,
    }
