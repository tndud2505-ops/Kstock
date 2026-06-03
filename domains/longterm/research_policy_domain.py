from __future__ import annotations

from urllib.parse import urlparse

from .research_models import ResearchEvidence


OFFICIAL_SOURCE_TIERS = frozenset({"official", "semi_official", "government", "exchange", "disclosure"})
NEWS_SOURCE_TIERS = frozenset({"major_news"})
THEME_TYPE_ALIASES = {
    "verified_policy": "official_policy_theme",
    "news_theme": "news_watch_theme",
}

OFFICIAL_DOMAINS = frozenset(
    {
        "data.krx.co.kr",
        "kind.krx.co.kr",
        "opendart.fss.or.kr",
        "dart.fss.or.kr",
        "fsc.go.kr",
        "mss.go.kr",
        "motie.go.kr",
        "msit.go.kr",
        "moef.go.kr",
        "korea.kr",
    }
)


def _official_tier_from_host(source_url: str | None) -> str | None:
    host = urlparse(str(source_url or "")).netloc.lower()
    host = host[4:] if host.startswith("www.") else host
    matched_domain = next((domain for domain in OFFICIAL_DOMAINS if host == domain or host.endswith(f".{domain}")), None)
    if matched_domain is None:
        return None
    if matched_domain in {"data.krx.co.kr", "kind.krx.co.kr"}:
        return "exchange"
    if matched_domain in {"opendart.fss.or.kr", "dart.fss.or.kr"}:
        return "disclosure"
    return "government"


def normalize_source_tier(source_tier: str | None, source_url: str | None = None) -> str:
    tier = str(source_tier or "").strip().lower()
    derived_tier = _official_tier_from_host(source_url)
    if derived_tier is not None:
        return derived_tier
    if tier in NEWS_SOURCE_TIERS:
        return tier
    return "other"


def normalize_theme_type(theme_type: str | None) -> str:
    value = str(theme_type or "none").strip().lower()
    if not value:
        return "none"
    return THEME_TYPE_ALIASES.get(value, value)


def strict_bool(value: object) -> bool | None:
    if isinstance(value, bool):
        return value
    if value is None:
        return None
    if isinstance(value, (int, float)) and value in {0, 1}:
        return bool(value)
    if isinstance(value, str):
        text = value.strip().lower()
        if text in {"true", "1", "yes", "y"}:
            return True
        if text in {"false", "0", "no", "n", ""}:
            return False
    return False


def is_score_eligible(evidence: ResearchEvidence) -> bool:
    explicit = strict_bool(evidence.score_eligible)
    if evidence.score_eligible is not None:
        return bool(explicit) and normalize_source_tier(evidence.source_tier, evidence.source_url) in OFFICIAL_SOURCE_TIERS
    return normalize_source_tier(evidence.source_tier, evidence.source_url) in OFFICIAL_SOURCE_TIERS


def theme_risk(theme_type: str | None) -> str:
    value = normalize_theme_type(theme_type)
    if value == "official_policy_theme":
        return "policy_verified_watch"
    if value == "news_watch_theme":
        return "news_only_watch"
    if value == "political_watch_theme":
        return "political_watch_only"
    if value == "structural_theme":
        return "structural_watch"
    if value in {"contract_order_theme", "earnings_revision_theme", "supply_chain_theme"}:
        return "official_event_candidate"
    if value == "data_insufficient":
        return "data_insufficient_watch"
    if value == "rumor_theme":
        return "rumor_no_order"
    return "none"
