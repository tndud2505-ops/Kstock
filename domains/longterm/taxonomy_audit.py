from __future__ import annotations

import hashlib
import json
import pickle
import re
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .research_service_application import STRATEGY_SCOPE


DAILY_CACHE_MIN_12M_BARS = 253
DAILY_CACHE_CLOSE_COLUMNS = ("close", "종가", "현재가")
AUDIT_SCHEMA_VERSION = 1
LONGTERM_UNIVERSE_SNAPSHOT_SCHEMA_VERSION = 2
KST = timezone(timedelta(hours=9))

PRODUCT_NAME_PATTERNS = (
    "ETF",
    "ETN",
    "KODEX",
    "TIGER",
    "ACE",
    "RISE",
    "SOL ",
    "PLUS ",
    "KOSEF",
    "ARIRANG",
    "KBSTAR",
    "HANARO",
    "KIWOOM ",
    "KINDEX",
    "DAISHIN",
    "WON ",
    "BNK ",
    "ITF ",
    "KCGI ",
    "1Q ",
    "KOACT",
    "UNICORN ",
    "TIMEFOLIO",
    "TREX",
    "FOCUS ",
)


def load_json_file(path: str | Path) -> Any:
    with Path(path).open("r", encoding="utf-8") as handle:
        return json.load(handle)


def classify_listing_type(code: str, name: str) -> str:
    code_text = str(code or "").strip()
    name_text = str(name or "").strip()
    upper_name = name_text.upper()

    if not code_text.isdigit():
        return "exchange_traded_product"
    if any(pattern in upper_name for pattern in PRODUCT_NAME_PATTERNS):
        return "exchange_traded_product"
    if re.search(r"\b(?:K200|S&P500|NASDAQ|200TR)\b", upper_name):
        return "exchange_traded_product"
    if "스팩" in name_text or "SPAC" in upper_name:
        return "spac"
    if "리츠" in name_text or "REIT" in upper_name:
        return "reit"
    # Preferred-share names use a terminal marker such as ``우``, ``1우`` or
    # ``2우B``.  Treating every name containing the syllable ``우`` as a
    # preferred share incorrectly excludes ordinary companies such as
    # 성우테크론, 우원개발 and 크라우드웍스.
    if re.search(r"(?:\d)?우(?:B)?$", name_text):
        return "preferred_stock"
    return "common_equity"


def _items_from_universe(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, dict):
        items = payload.get("items")
        if isinstance(items, list):
            return [item for item in items if isinstance(item, dict)]
        codes = payload.get("codes")
        if isinstance(codes, list):
            return [{"code": code} for code in codes]
    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, dict)]
    return []


def _allowed_group_keys(taxonomy: dict[str, Any]) -> set[str]:
    aliases = taxonomy.get("sector_aliases") if isinstance(taxonomy, dict) else {}
    if isinstance(aliases, dict) and aliases:
        return {str(key).strip() for key in aliases.keys() if str(key).strip()}
    try:
        import universe_kr_template as universe_template
    except Exception:
        return set()
    labels = getattr(universe_template, "GROUP_LABELS", {})
    if isinstance(labels, dict):
        return {str(key).strip() for key in labels.keys() if str(key).strip()}
    return set()


def _industry_keyword_overrides(taxonomy: dict[str, Any]) -> dict[str, dict[str, Any]]:
    overrides = taxonomy.get("industry_keyword_overrides") if isinstance(taxonomy, dict) else {}
    if not isinstance(overrides, dict):
        return {}
    return {
        str(keyword).strip(): value
        for keyword, value in overrides.items()
        if str(keyword).strip() and isinstance(value, dict)
    }


def _daily_cache_bar_count(path: Path) -> tuple[int, str]:
    if not path.is_file():
        return 0, "daily_cache_missing"
    try:
        with path.open("rb") as handle:
            payload = pickle.load(handle)
    except (OSError, pickle.PickleError, EOFError, AttributeError, ImportError, ValueError, TypeError):
        return 0, "daily_cache_unreadable"

    if not hasattr(payload, "copy") or not hasattr(payload, "columns"):
        return 0, "daily_cache_not_dataframe"
    columns = [str(column) for column in getattr(payload, "columns", [])]
    close_col = next((column for column in columns if column in DAILY_CACHE_CLOSE_COLUMNS), None)
    if close_col is None:
        return 0, "daily_cache_close_missing"
    try:
        close_values = payload[close_col].dropna()
        bar_count = len(close_values)
    except (KeyError, TypeError, AttributeError):
        return 0, "daily_cache_close_missing"
    if bar_count <= 0:
        return 0, "daily_cache_empty"
    if bar_count < DAILY_CACHE_MIN_12M_BARS:
        return bar_count, "insufficient_12m_history"
    return bar_count, "ready"


def _daily_cache_readiness(items: list[dict[str, Any]], daily_cache_dir: str | Path | None, *, sample_size: int) -> dict[str, Any]:
    cache_dir = Path(daily_cache_dir) if daily_cache_dir is not None else None
    samples: list[dict[str, Any]] = []
    reason_counts: Counter[str] = Counter()
    ready_count = 0
    missing_count = 0
    short_history_count = 0
    unreadable_count = 0
    close_missing_count = 0

    for item in items:
        code = str(item.get("code") or "").strip()
        name = str(item.get("name") or "").strip()
        if not code:
            continue
        bar_count, reason = _daily_cache_bar_count(cache_dir / f"{code}.pkl") if cache_dir is not None else (0, "daily_cache_missing")
        reason_counts[reason] += 1
        if reason == "ready":
            ready_count += 1
            continue
        if reason == "daily_cache_missing":
            missing_count += 1
        elif reason == "insufficient_12m_history":
            short_history_count += 1
        elif reason == "daily_cache_close_missing":
            close_missing_count += 1
        else:
            unreadable_count += 1
        if len(samples) < max(0, sample_size):
            samples.append(
                {
                    "code": code,
                    "name": name,
                    "bar_count": bar_count,
                    "reason": reason,
                }
            )

    total_count = len(items)
    unready_count = max(0, total_count - ready_count)
    ready_pct = round((ready_count / total_count * 100.0) if total_count else 0.0, 2)
    return {
        "daily_cache_dir_configured": cache_dir is not None,
        "min_12m_bars": DAILY_CACHE_MIN_12M_BARS,
        "total_count": total_count,
        "ready_count": ready_count,
        "missing_count": missing_count,
        "short_history_count": short_history_count,
        "unreadable_count": unreadable_count,
        "close_missing_count": close_missing_count,
        "unready_count": unready_count,
        "ready_pct": ready_pct,
        "reason_counts": dict(reason_counts.most_common()),
        "sample_unready": samples,
    }


def _build_tradable_core_snapshot_item(
    item: dict[str, Any],
    *,
    daily_cache_dir: str | Path | None,
) -> dict[str, Any] | None:
    code = str(item.get("code") or "").strip()
    name = str(item.get("name") or "").strip()
    if not code or not name:
        return None

    is_etf = bool(item.get("is_etf"))
    listing_type = "exchange_traded_product" if is_etf else classify_listing_type(code, name)

    bar_count, daily_cache_status = _daily_cache_bar_count(Path(daily_cache_dir) / f"{code}.pkl") if daily_cache_dir is not None else (0, "daily_cache_missing")
    return {
        "code": code,
        "name": name,
        "group_key": str(item.get("group_key") or "").strip(),
        "industry": item.get("industry"),
        "sub_industry": item.get("sub_industry"),
        "market": item.get("market"),
        "listing_type": listing_type,
        "is_etf": is_etf,
        "universe_source": "shared_tradable_core",
        "universe_id": "public_scan_common_equity_v1",
        "taxonomy_resolution_method": "tradable_core_reference",
        "taxonomy_resolution_source": "tradable_core_reference_kr.json",
        "taxonomy_resolution_source_tier": "internal",
        "taxonomy_resolution_review_required": False,
        "daily_cache_bars": bar_count,
        "daily_cache_required_bars": DAILY_CACHE_MIN_12M_BARS,
        "daily_cache_ready": daily_cache_status == "ready",
        "daily_cache_status": daily_cache_status,
    }


def build_longterm_universe_snapshot(
    *,
    current_universe: Any,
    all_stocks: Any = None,
    taxonomy: dict[str, Any],
    daily_cache_dir: str | Path | None = None,
    max_items: int | None = None,
    generated_at: str | None = None,
    kind_meta_by_code: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    del all_stocks, taxonomy, kind_meta_by_code

    items: list[dict[str, Any]] = []
    seen_codes: set[str] = set()
    for raw in _items_from_universe(current_universe):
        snapshot_item = _build_tradable_core_snapshot_item(raw, daily_cache_dir=daily_cache_dir)
        if snapshot_item is None:
            continue
        code = str(snapshot_item.get("code") or "").strip()
        if not code or code in seen_codes:
            continue
        seen_codes.add(code)
        items.append(snapshot_item)
        if max_items is not None and len(items) >= max(0, int(max_items)):
            break

    generated_at = generated_at or datetime.now(KST).isoformat(timespec="seconds")
    membership_fingerprint = hashlib.sha256(
        "\n".join(str(item["code"]) for item in items).encode("ascii")
    ).hexdigest()
    return {
        "schema_version": LONGTERM_UNIVERSE_SNAPSHOT_SCHEMA_VERSION,
        "strategy_scope": STRATEGY_SCOPE,
        "research_only": True,
        "paper_only": True,
        "order_enabled": False,
        "autotrade_eligible": False,
        "live_trading_approved": False,
        "generated_at": generated_at,
        "universe_policy": "shared_tradable_core",
        "universe_id": "public_scan_common_equity_v1",
        "membership_source": "public scan common core",
        "reference_master_source": "tradable_core_reference_kr.json",
        "membership_fingerprint": membership_fingerprint,
        "common_universe_count": len(items),
        "daily_cache_ready_count": sum(1 for item in items if item.get("daily_cache_ready")),
        "item_count": len(items),
        "items": items,
    }


def audit_longterm_universe(
    *,
    current_universe: Any,
    all_stocks: Any = None,
    taxonomy: dict[str, Any],
    daily_cache_dir: str | Path | None = None,
    sample_size: int = 20,
    backfill_batch_size: int = 0,
    backfill_batch_number: int = 0,
    kind_meta_by_code: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    del all_stocks, backfill_batch_size, backfill_batch_number, kind_meta_by_code

    current_items = _items_from_universe(current_universe)
    allowed_group_keys = _allowed_group_keys(taxonomy)
    industry_overrides = _industry_keyword_overrides(taxonomy)

    group_counts: Counter[str] = Counter()
    missing_group_counts: Counter[str] = Counter()
    invalid_group_counts: Counter[str] = Counter()
    duplicate_codes: list[str] = []
    missing_required_fields: list[dict[str, Any]] = []
    industry_keyword_corrections: list[dict[str, str]] = []
    seen_codes: set[str] = set()
    classified_count = 0

    for item in current_items:
        code = str(item.get("code") or "").strip()
        name = str(item.get("name") or "").strip()
        group_key = str(item.get("group_key") or "").strip()
        industry = str(item.get("industry") or "").strip()
        market = str(item.get("market") or "").strip()
        sub_industry = item.get("sub_industry")

        if code:
            if code in seen_codes:
                duplicate_codes.append(code)
            seen_codes.add(code)

        if group_key:
            group_counts[group_key] += 1
        else:
            group_counts["UNSET"] += 1

        missing_fields: list[str] = []
        if not code:
            missing_fields.append("code")
        if not name:
            missing_fields.append("name")
        if not group_key:
            missing_fields.append("group_key")
            missing_group_counts["UNSET"] += 1
        if not industry:
            missing_fields.append("industry")
        if not market:
            missing_fields.append("market")
        if "is_etf" not in item:
            missing_fields.append("is_etf")

        if missing_fields and len(missing_required_fields) < max(0, sample_size):
            missing_required_fields.append(
                {
                    "code": code,
                    "name": name,
                    "missing_fields": missing_fields,
                }
            )

        if group_key and allowed_group_keys and group_key not in allowed_group_keys:
            invalid_group_counts[group_key] += 1
            missing_group_counts[group_key] += 1
        elif group_key:
            classified_count += 1

        industry_text = " ".join(
            part.strip()
            for part in (industry, str(sub_industry or "").strip())
            if part and part.strip()
        )
        if not industry_text or not group_key:
            continue
        for keyword, override in industry_overrides.items():
            override_sector = str((override or {}).get("sector") or "").strip()
            if keyword and keyword in industry_text and override_sector and override_sector != group_key:
                if len(industry_keyword_corrections) < max(0, sample_size):
                    industry_keyword_corrections.append(
                        {
                            "code": code,
                            "name": name,
                            "raw_group": group_key,
                            "industry": industry_text,
                            "corrected_sector": override_sector,
                        }
                    )
                break

    current_count = len(current_items)
    coverage = round((classified_count / current_count * 100.0) if current_count else 0.0, 2)
    readiness = _daily_cache_readiness(current_items, daily_cache_dir, sample_size=sample_size)

    generated_at = datetime.now(KST).isoformat(timespec="seconds")
    last_manual_universe_sync_at = None
    if isinstance(current_universe, dict):
        raw_sync_at = current_universe.get("generated_at") or current_universe.get("updated_at")
        if raw_sync_at:
            last_manual_universe_sync_at = str(raw_sync_at)

    return {
        "schema_version": AUDIT_SCHEMA_VERSION,
        "strategy_scope": STRATEGY_SCOPE,
        "paper_only": True,
        "order_enabled": False,
        "autotrade_eligible": False,
        "universe_policy": "shared_tradable_core",
        "universe_id": "public_scan_common_equity_v1",
        "generated_at": generated_at,
        "last_reference_master_sync_at": last_manual_universe_sync_at,
        "daily_cache_min_12m_bars": DAILY_CACHE_MIN_12M_BARS,
        "common_universe_count": current_count,
        "reference_master_source": "tradable_core_reference_kr.json",
        "group_counts": dict(group_counts.most_common()),
        "current_universe": {
            "count": current_count,
            "group_key_count": sum(1 for item in current_items if str(item.get("group_key") or "").strip()),
            "sub_industry_null_count": sum(1 for item in current_items if item.get("sub_industry") is None),
            "taxonomy_alias_coverage_pct": coverage,
            "industry_keyword_override_count": len(industry_keyword_corrections),
            "sample_industry_keyword_corrections": industry_keyword_corrections,
            "daily_cache_readiness": readiness,
            "group_counts": dict(group_counts.most_common()),
            "missing_group_keys": dict(missing_group_counts.most_common()),
            "duplicate_codes": duplicate_codes[: max(0, sample_size)],
            "invalid_group_keys": dict(invalid_group_counts.most_common()),
            "missing_required_fields": missing_required_fields,
        },
        "integrity": {
            "duplicate_code_count": len(duplicate_codes),
            "invalid_group_key_count": sum(invalid_group_counts.values()),
            "missing_required_field_count": len(
                [
                    item
                    for item in current_items
                    if not str(item.get("code") or "").strip()
                    or not str(item.get("name") or "").strip()
                    or not str(item.get("group_key") or "").strip()
                    or not str(item.get("industry") or "").strip()
                    or not str(item.get("market") or "").strip()
                    or "is_etf" not in item
                ]
            ),
        },
    }
