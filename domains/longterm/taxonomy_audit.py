from __future__ import annotations

import json
import pickle
import re
from collections import Counter
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any

from .research_service_application import STRATEGY_SCOPE


DAILY_CACHE_MIN_12M_BARS = 253
DAILY_CACHE_CLOSE_COLUMNS = ("close", "종가", "현재가")
DEFAULT_BACKFILL_BATCH_SIZE = 200
AUDIT_SCHEMA_VERSION = 1
LONGTERM_UNIVERSE_SNAPSHOT_SCHEMA_VERSION = 1
PHASE_TARGET_COUNT = 1500
DEFAULT_LONGTERM_UNIVERSE_MAX_ITEMS = 2500
DEFAULT_KIND_CORP_CACHE_PATH = Path("cache/kind_corp_list.json")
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
    "파워 ",
    "마이티",
    "마이다스",
    "에셋플러스 ",
    "흥국 ",
    "우리 ",
    "신한 ",
    "삼성 ",
    "유진 ",
    "히어로즈",
    "HK ",
    "레버리지",
    "인버스",
    "선물",
    "채권",
    "커버드콜",
    "액티브",
    "합성",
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
    if any(token in name_text for token in ("코스피100", "코스닥150", "국고채", "통안채")):
        return "exchange_traded_product"
    if "스팩" in name_text or "SPAC" in upper_name:
        return "spac"
    if "리츠" in name_text or "REIT" in upper_name:
        return "reit"
    if "우선주" in name_text or re.search(r"(?:\d)?우B?$", name_text):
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


def _load_kind_meta_by_code(path: str | Path | None = None) -> dict[str, dict[str, Any]]:
    cache_path = Path(path or DEFAULT_KIND_CORP_CACHE_PATH)
    if not cache_path.is_file():
        return {}
    try:
        payload = load_json_file(cache_path)
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return {}

    rows: list[dict[str, Any]] = []
    if isinstance(payload, dict):
        items = payload.get("items")
        if isinstance(items, list):
            rows = [item for item in items if isinstance(item, dict)]
        else:
            for code, value in payload.items():
                if isinstance(value, dict):
                    rows.append({"code": code, **value})
    elif isinstance(payload, list):
        rows = [item for item in payload if isinstance(item, dict)]

    results: dict[str, dict[str, Any]] = {}
    for item in rows:
        code = str(item.get("code") or "").strip()
        if not code:
            continue
        results[code] = {
            "group_key": item.get("group_key"),
            "industry": item.get("industry"),
            "sub_industry": item.get("sub_industry"),
            "products": item.get("products"),
            "market": item.get("market"),
            "meta_source": item.get("meta_source") or "kind_corp_list",
            "source_tier": item.get("source_tier") or "exchange",
            "meta_source_url": item.get("meta_source_url"),
        }
    return results


def _infer_sparse_group_key(code: str, name: str) -> str:
    code_text = str(code or "").strip()
    name_text = str(name or "").strip()
    if not code_text or not name_text:
        return ""
    try:
        import universe_kr_template as universe_template
    except Exception:
        return ""
    classify_group = getattr(universe_template, "_classify_group", None)
    curated_group_by_code = getattr(universe_template, "_curated_group_by_code", None)
    if not callable(classify_group):
        return ""
    curated_map = curated_group_by_code() if callable(curated_group_by_code) else {}
    inferred = str(classify_group(code_text, name_text, curated_map) or "").strip()
    if not inferred or inferred == "other":
        return ""
    return inferred


@lru_cache(maxsize=1)
def _trusted_current_universe_group_codes() -> set[str]:
    try:
        import universe_kr_template as universe_template
    except Exception:
        return set()

    trusted: set[str] = set()

    curated_group_by_code = getattr(universe_template, "_curated_group_by_code", None)
    if callable(curated_group_by_code):
        try:
            curated = curated_group_by_code() or {}
        except Exception:
            curated = {}
        if isinstance(curated, dict):
            trusted.update(str(code).strip() for code in curated.keys() if str(code).strip())

    load_manual_universe = getattr(universe_template, "_load_manual_universe", None)
    if callable(load_manual_universe):
        try:
            manual_rows = load_manual_universe() or []
        except Exception:
            manual_rows = []
        for item in manual_rows:
            code = str(getattr(item, "code", "") or "").strip()
            if code:
                trusted.add(code)

    return trusted


def _enrich_sparse_stock_metadata(
    raw: dict[str, Any],
    *,
    code_override_entries: dict[str, dict[str, Any]] | None = None,
    kind_meta_by_code: dict[str, dict[str, Any]] | None = None,
    industry_overrides: dict[str, dict[str, Any]] | None = None,
    aliases: set[str] | None = None,
) -> dict[str, Any]:
    code = str(raw.get("code") or "").strip()
    name = str(raw.get("name") or "").strip()
    group_key = str(raw.get("group_key") or "").strip()
    industry = raw.get("industry")
    sub_industry = raw.get("sub_industry")
    if group_key:
        trusted_current_codes = _trusted_current_universe_group_codes()
        review_required = code not in trusted_current_codes
        return {
            "code": code,
            "name": name,
            "group_key": group_key,
            "industry": industry,
            "sub_industry": sub_industry,
            "market": raw.get("market"),
            "taxonomy_resolution_method": "current_universe_group_key" if review_required else "raw_group_key",
            "taxonomy_resolution_source": "current_universe" if review_required else "all_stocks",
            "taxonomy_resolution_source_tier": "internal",
            "taxonomy_resolution_review_required": review_required,
        }
    override = (code_override_entries or {}).get(code) if code else None
    override_sector = str((override or {}).get("sector") or "").strip()
    if override_sector and (not aliases or override_sector in aliases):
        confidence = float((override or {}).get("confidence") or 0.0)
        review_required = bool((override or {}).get("review_required")) if "review_required" in (override or {}) else confidence < 0.95
        return {
            "code": code,
            "name": name,
            "group_key": override_sector,
            "industry": industry or str((override or {}).get("industry") or override_sector),
            "sub_industry": sub_industry or (override or {}).get("sub_industry"),
            "market": raw.get("market"),
            "taxonomy_resolution_method": str((override or {}).get("source") or "manual_code_override"),
            "taxonomy_resolution_source": str((override or {}).get("reason") or (override or {}).get("source") or "manual_code_override"),
            "taxonomy_resolution_source_tier": str((override or {}).get("source_tier") or "internal"),
            "taxonomy_resolution_source_url": (override or {}).get("source_url"),
            "taxonomy_resolution_review_required": review_required,
        }
    inferred_group_key = _infer_sparse_group_key(code, name)
    if inferred_group_key:
        try:
            import universe_kr_template as universe_template
        except Exception:
            industry_label = inferred_group_key
        else:
            group_labels = getattr(universe_template, "GROUP_LABELS", {})
            industry_label = str(group_labels.get(inferred_group_key) or inferred_group_key)
        return {
            "code": code,
            "name": name,
            "group_key": inferred_group_key,
            "industry": industry or industry_label,
            "sub_industry": sub_industry,
            "market": raw.get("market"),
            "taxonomy_resolution_method": "name_code_heuristic",
            "taxonomy_resolution_source": "universe_kr_template",
            "taxonomy_resolution_source_tier": "internal",
            "taxonomy_resolution_review_required": True,
        }
    kind_meta = (kind_meta_by_code or {}).get(code) if code else None
    kind_industry = (kind_meta or {}).get("industry")
    kind_sub_industry = (kind_meta or {}).get("sub_industry")
    kind_products = (kind_meta or {}).get("products")
    kind_group_key = str((kind_meta or {}).get("group_key") or "").strip()
    if kind_group_key and kind_group_key != "other":
        return {
            "code": code,
            "name": name,
            "group_key": kind_group_key,
            "industry": industry or kind_industry,
            "sub_industry": sub_industry or kind_sub_industry,
            "market": raw.get("market") or (kind_meta or {}).get("market"),
            "taxonomy_resolution_method": "kind_corp_bridge",
            "taxonomy_resolution_source": str((kind_meta or {}).get("meta_source") or "kind_corp_list"),
            "taxonomy_resolution_source_tier": str((kind_meta or {}).get("source_tier") or "exchange"),
            "taxonomy_resolution_source_url": (kind_meta or {}).get("meta_source_url"),
            "taxonomy_resolution_review_required": True,
        }
    keyword_group_key, matched_keyword, keyword_review_required = _resolve_group_key_from_industry_text(
        kind_industry or industry,
        kind_sub_industry or sub_industry,
        products=kind_products,
        industry_overrides=industry_overrides,
        aliases=aliases,
    )
    if keyword_group_key:
        return {
            "code": code,
            "name": name,
            "group_key": keyword_group_key,
            "industry": industry or kind_industry,
            "sub_industry": sub_industry or kind_sub_industry,
            "market": raw.get("market") or (kind_meta or {}).get("market"),
            "taxonomy_resolution_method": "kind_industry_keyword_bridge" if kind_meta else "industry_keyword_bridge",
            "taxonomy_resolution_source": matched_keyword,
            "taxonomy_resolution_source_tier": str((kind_meta or {}).get("source_tier") or "exchange")
            if kind_meta
            else "internal",
            "taxonomy_resolution_source_url": (kind_meta or {}).get("meta_source_url"),
            "taxonomy_resolution_review_required": keyword_review_required,
        }
    return {
        "code": code,
        "name": name,
        "group_key": group_key,
        "industry": industry or kind_industry,
        "sub_industry": sub_industry or kind_sub_industry,
        "market": raw.get("market") or (kind_meta or {}).get("market"),
        "taxonomy_resolution_method": "unresolved",
        "taxonomy_resolution_source": str((kind_meta or {}).get("meta_source") or "none"),
        "taxonomy_resolution_source_tier": str((kind_meta or {}).get("source_tier") or "none"),
        "taxonomy_resolution_source_url": (kind_meta or {}).get("meta_source_url"),
        "taxonomy_resolution_review_required": True,
    }


def _taxonomy_aliases(taxonomy: dict[str, Any]) -> set[str]:
    aliases = taxonomy.get("sector_aliases") if isinstance(taxonomy, dict) else {}
    return {str(key) for key in aliases.keys()} if isinstance(aliases, dict) else set()


def _taxonomy_code_overrides(taxonomy: dict[str, Any]) -> set[str]:
    return set(_taxonomy_code_override_entries(taxonomy).keys())


def _taxonomy_code_override_entries(taxonomy: dict[str, Any]) -> dict[str, dict[str, Any]]:
    overrides = taxonomy.get("code_overrides") if isinstance(taxonomy, dict) else {}
    return {str(key): value for key, value in overrides.items() if isinstance(value, dict)} if isinstance(overrides, dict) else {}


def _industry_keyword_overrides(taxonomy: dict[str, Any]) -> dict[str, dict[str, Any]]:
    overrides = taxonomy.get("industry_keyword_overrides") if isinstance(taxonomy, dict) else {}
    return {str(key): value for key, value in overrides.items() if isinstance(value, dict)} if isinstance(overrides, dict) else {}


def _resolve_group_key_from_industry_text(
    industry: Any,
    sub_industry: Any,
    *,
    products: Any = None,
    industry_overrides: dict[str, dict[str, Any]] | None = None,
    aliases: set[str] | None = None,
) -> tuple[str, str, bool]:
    industry_text = " ".join(
        part.strip()
        for part in (str(industry or ""), str(sub_industry or ""), str(products or ""))
        if part and str(part).strip()
    ).strip()
    if not industry_text:
        return "", "", False
    for keyword, override in (industry_overrides or {}).items():
        sector = str((override or {}).get("sector") or "").strip()
        if not keyword or keyword not in industry_text or not sector:
            continue
        if aliases and sector not in aliases:
            continue
        confidence = float((override or {}).get("confidence") or 0.0)
        review_required = confidence < 0.9
        return sector, keyword, review_required
    return "", "", False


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


def build_longterm_universe_snapshot(
    *,
    current_universe: Any,
    all_stocks: Any,
    taxonomy: dict[str, Any],
    daily_cache_dir: str | Path | None = None,
    max_items: int = DEFAULT_LONGTERM_UNIVERSE_MAX_ITEMS,
    generated_at: str | None = None,
    kind_meta_by_code: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    aliases = _taxonomy_aliases(taxonomy)
    code_override_entries = _taxonomy_code_override_entries(taxonomy)
    industry_overrides = _industry_keyword_overrides(taxonomy)
    kind_meta_by_code = kind_meta_by_code or _load_kind_meta_by_code()
    cache_dir = Path(daily_cache_dir) if daily_cache_dir is not None else None
    snapshot_items: list[dict[str, Any]] = []
    seen_codes: set[str] = set()
    current_count = 0
    expansion_count = 0

    def _daily_cache_payload(code: str) -> tuple[int, str]:
        if cache_dir is None:
            return 0, "daily_cache_missing"
        return _daily_cache_bar_count(cache_dir / f"{code}.pkl")

    def _append_item(raw: dict[str, Any], *, universe_source: str) -> None:
        nonlocal current_count, expansion_count
        code = str(raw.get("code") or "").strip()
        name = str(raw.get("name") or "").strip()
        if not code or code in seen_codes:
            return
        if classify_listing_type(code, name) != "common_equity":
            return
        enriched = _enrich_sparse_stock_metadata(
            raw,
            code_override_entries=code_override_entries,
            kind_meta_by_code=kind_meta_by_code,
            industry_overrides=industry_overrides,
            aliases=aliases,
        )
        bars, daily_cache_status = _daily_cache_payload(code)
        snapshot_items.append(
            {
                "code": code,
                "name": name,
                "group_key": str(enriched.get("group_key") or "").strip(),
                "industry": enriched.get("industry"),
                "sub_industry": enriched.get("sub_industry"),
                "market": enriched.get("market"),
                "listing_type": "common_equity",
                "is_etf": False,
                "universe_source": universe_source,
                "taxonomy_resolution_method": enriched.get("taxonomy_resolution_method"),
                "taxonomy_resolution_source": enriched.get("taxonomy_resolution_source"),
                "taxonomy_resolution_source_tier": enriched.get("taxonomy_resolution_source_tier"),
                "taxonomy_resolution_source_url": enriched.get("taxonomy_resolution_source_url"),
                "taxonomy_resolution_review_required": bool(enriched.get("taxonomy_resolution_review_required")),
                "daily_cache_bars": bars,
                "daily_cache_required_bars": DAILY_CACHE_MIN_12M_BARS,
                "daily_cache_ready": daily_cache_status == "ready",
                "daily_cache_status": daily_cache_status,
            }
        )
        seen_codes.add(code)
        if universe_source == "current_universe":
            current_count += 1
        else:
            expansion_count += 1

    for raw in _items_from_universe(current_universe):
        _append_item(raw, universe_source="current_universe")
        if len(snapshot_items) >= max_items:
            break

    if len(snapshot_items) < max_items:
        for raw in _items_from_universe(all_stocks):
            _append_item(raw, universe_source="all_stocks_expansion")
            if len(snapshot_items) >= max_items:
                break

    taxonomy_review_required_count = sum(1 for item in snapshot_items if item.get("taxonomy_resolution_review_required"))
    daily_cache_ready_count = sum(1 for item in snapshot_items if item.get("daily_cache_ready"))
    generated_at = generated_at or datetime.now(KST).isoformat(timespec="seconds")
    return {
        "schema_version": LONGTERM_UNIVERSE_SNAPSHOT_SCHEMA_VERSION,
        "strategy_scope": STRATEGY_SCOPE,
        "research_only": True,
        "paper_only": True,
        "order_enabled": False,
        "autotrade_eligible": False,
        "live_trading_approved": False,
        "generated_at": generated_at,
        "max_items_requested": int(max_items),
        "item_count": len(snapshot_items),
        "current_universe_count": current_count,
        "expansion_count": expansion_count,
        "taxonomy_review_required_count": taxonomy_review_required_count,
        "daily_cache_ready_count": daily_cache_ready_count,
        "daily_cache_blocked_count": max(0, len(snapshot_items) - daily_cache_ready_count),
        "items": snapshot_items,
    }


def _daily_cache_readiness(
    items: list[dict[str, Any]],
    daily_cache_dir: str | Path | None,
    *,
    sample_size: int,
) -> dict[str, Any]:
    total = len(items)
    result = {
        "daily_cache_dir_configured": bool(daily_cache_dir),
        "min_12m_bars": DAILY_CACHE_MIN_12M_BARS,
        "total_count": total,
        "ready_count": 0,
        "missing_count": 0,
        "short_history_count": 0,
        "unreadable_count": 0,
        "close_missing_count": 0,
        "unready_count": total,
        "ready_pct": 0.0,
        "reason_counts": {},
        "sample_unready": [],
    }
    if not daily_cache_dir:
        result["reason_counts"] = {"daily_cache_dir_not_configured": total} if total else {}
        result["sample_unready"] = [
            {
                "code": str(item.get("code") or ""),
                "name": str(item.get("name") or ""),
                "bar_count": 0,
                "reason": "daily_cache_dir_not_configured",
            }
            for item in items[: max(0, sample_size)]
        ]
        return result

    cache_dir = Path(daily_cache_dir)
    reason_counts: Counter[str] = Counter()
    sample_unready: list[dict[str, Any]] = []
    for item in items:
        code = str(item.get("code") or "").strip()
        if not code:
            reason = "code_missing"
            bar_count = 0
        else:
            bar_count, reason = _daily_cache_bar_count(cache_dir / f"{code}.pkl")
        reason_counts[reason] += 1
        if reason == "ready":
            result["ready_count"] += 1
            continue
        if reason == "daily_cache_missing":
            result["missing_count"] += 1
        elif reason == "insufficient_12m_history":
            result["short_history_count"] += 1
        elif reason == "daily_cache_close_missing":
            result["close_missing_count"] += 1
        else:
            result["unreadable_count"] += 1
        if len(sample_unready) < max(0, sample_size):
            sample_unready.append(
                {
                    "code": code,
                    "name": str(item.get("name") or ""),
                    "bar_count": bar_count,
                    "reason": reason,
                }
            )

    result["unready_count"] = total - int(result["ready_count"])
    result["ready_pct"] = round((int(result["ready_count"]) / total * 100.0) if total else 0.0, 2)
    result["reason_counts"] = dict(reason_counts.most_common())
    result["sample_unready"] = sample_unready
    return result


def _daily_cache_backfill_plan(
    items: list[dict[str, Any]],
    daily_cache_dir: str | Path | None,
    *,
    sample_size: int,
    batch_size: int = DEFAULT_BACKFILL_BATCH_SIZE,
    batch_number: int = 1,
) -> dict[str, Any]:
    unready_items: list[dict[str, Any]] = []
    if daily_cache_dir:
        cache_dir = Path(daily_cache_dir)
        for item in items:
            code = str(item.get("code") or "").strip()
            if not code:
                bar_count, reason = 0, "code_missing"
            else:
                bar_count, reason = _daily_cache_bar_count(cache_dir / f"{code}.pkl")
            if reason != "ready":
                unready_items.append(
                    {
                        "code": code,
                        "name": str(item.get("name") or ""),
                        "bar_count": bar_count,
                        "reason": reason,
                    }
                )
    else:
        unready_items = [
            {
                "code": str(item.get("code") or ""),
                "name": str(item.get("name") or ""),
                "bar_count": 0,
                "reason": "daily_cache_dir_not_configured",
            }
            for item in items
        ]

    pending_count = len(unready_items)
    safe_batch_size = max(1, int(batch_size or DEFAULT_BACKFILL_BATCH_SIZE))
    safe_batch_number = max(1, int(batch_number or 1))
    batch_count = (pending_count + safe_batch_size - 1) // safe_batch_size
    start_index = max(0, (safe_batch_number - 1) * safe_batch_size)
    end_index = min(pending_count, start_index + max(0, sample_size))
    return {
        "paper_only": True,
        "order_enabled": False,
        "autotrade_eligible": False,
        "purpose": "prepare_12m_daily_cache_before_scoring",
        "batch_size": safe_batch_size,
        "batch_number": safe_batch_number,
        "pending_count": pending_count,
        "batch_count": batch_count,
        "start_index": start_index,
        "end_index": end_index,
        "has_previous_batch": safe_batch_number > 1 and pending_count > 0,
        "has_next_batch": end_index < pending_count,
        "next_batch_sample": unready_items[start_index:end_index],
        "score_blocked_until_ready": True,
    }


def _annotate_backfill_sample_with_taxonomy(
    plan: dict[str, Any],
    candidates: list[dict[str, Any]],
    *,
    aliases: set[str],
    overrides: set[str],
) -> dict[str, Any]:
    by_code = {str(item.get("code") or ""): item for item in candidates}
    annotated: list[dict[str, Any]] = []
    for row in plan.get("next_batch_sample") or []:
        if not isinstance(row, dict):
            continue
        code = str(row.get("code") or "")
        source = by_code.get(code, {})
        group_key = str(source.get("group_key") or "").strip()
        taxonomy_ready = bool((group_key and group_key in aliases) or code in overrides)
        blockers = [str(row.get("reason") or "daily_cache_missing")]
        if not taxonomy_ready:
            blockers.append("taxonomy_missing")
        annotated.append(
            {
                **row,
                "group_key": group_key,
                "industry": source.get("industry"),
                "sub_industry": source.get("sub_industry"),
                "taxonomy_ready": taxonomy_ready,
                "taxonomy_resolution_method": source.get("taxonomy_resolution_method"),
                "taxonomy_resolution_source": source.get("taxonomy_resolution_source"),
                "taxonomy_resolution_source_tier": source.get("taxonomy_resolution_source_tier"),
                "taxonomy_resolution_source_url": source.get("taxonomy_resolution_source_url"),
                "taxonomy_resolution_review_required": bool(source.get("taxonomy_resolution_review_required")),
                "score_entry_blockers": blockers,
                "readiness_status": "taxonomy_mapped_pending_daily_cache"
                if taxonomy_ready
                else "taxonomy_review_required_before_daily_cache",
                "next_action": "prepare_daily_cache" if taxonomy_ready else "review_taxonomy_then_prepare_daily_cache",
            }
        )
    return {
        **plan,
        "next_batch_sample": annotated,
        "sample_taxonomy_ready_count": sum(1 for row in annotated if row.get("taxonomy_ready")),
        "sample_taxonomy_missing_count": sum(1 for row in annotated if not row.get("taxonomy_ready")),
    }


def _phase_target_1500_summary(
    *,
    current_count: int,
    expansion_candidates: list[dict[str, Any]],
    aliases: set[str],
    overrides: set[str],
    daily_cache_dir: str | Path | None,
    batch_size: int,
    sample_size: int,
) -> dict[str, Any]:
    target_gap = max(0, PHASE_TARGET_COUNT - current_count)
    safe_batch_size = max(1, int(batch_size or DEFAULT_BACKFILL_BATCH_SIZE))
    ready_now_count = 0
    blocked_taxonomy_count = 0
    blocked_daily_cache_count = 0
    ready_for_daily_cache_count = 0
    remaining_unresolved_taxonomy_count = 0
    review_required_ready_now_count = 0
    review_required_daily_cache_count = 0
    kind_bridge_daily_cache_count = 0
    heuristic_daily_cache_count = 0
    ready_now_sample: list[dict[str, Any]] = []
    taxonomy_review_sample: list[dict[str, Any]] = []
    daily_cache_prep_sample: list[dict[str, Any]] = []
    remaining_unresolved_taxonomy_codes: list[str] = []
    daily_cache_bridge_method_counts: Counter[str] = Counter()
    daily_cache_block_reason_counts: Counter[str] = Counter()
    daily_cache_priority_lane_map: dict[tuple[str, str], dict[str, Any]] = {}

    def _daily_cache_priority_lane(row_payload: dict[str, Any]) -> dict[str, Any]:
        sub_industry_value = str(row_payload.get("sub_industry") or "").strip()
        industry_value = str(row_payload.get("industry") or "").strip()
        group_value = str(row_payload.get("group_key") or "").strip()
        if sub_industry_value:
            lane_type = "sub_industry"
            lane_label = sub_industry_value
        elif industry_value:
            lane_type = "industry"
            lane_label = industry_value
        elif group_value:
            lane_type = "group_key"
            lane_label = group_value
        else:
            lane_type = "unclassified"
            lane_label = "UNSET"
        lane_key = (lane_type, lane_label)
        lane = daily_cache_priority_lane_map.get(lane_key)
        if lane is None:
            lane = {
                "lane_type": lane_type,
                "lane_label": lane_label,
                "group_key": group_value or None,
                "industry": industry_value or None,
                "sub_industry": sub_industry_value or None,
                "count": 0,
                "review_required_count": 0,
                "kind_bridge_count": 0,
                "heuristic_count": 0,
                "reason_counts": Counter(),
                "bridge_method_counts": Counter(),
                "sample_codes": [],
                "sample_names": [],
                "batch_rows": [],
            }
            daily_cache_priority_lane_map[lane_key] = lane
        return lane

    cache_dir = Path(daily_cache_dir) if daily_cache_dir else None
    for item in expansion_candidates:
        code = str(item.get("code") or "").strip()
        name = str(item.get("name") or "")
        group_key = str(item.get("group_key") or "").strip()
        industry = item.get("industry")
        sub_industry = item.get("sub_industry")
        taxonomy_ready = bool((group_key and group_key in aliases) or code in overrides)
        row = {
            "code": code,
            "name": name,
            "group_key": group_key,
            "industry": industry,
            "sub_industry": sub_industry,
            "taxonomy_ready": taxonomy_ready,
            "taxonomy_resolution_method": item.get("taxonomy_resolution_method"),
            "taxonomy_resolution_source": item.get("taxonomy_resolution_source"),
            "taxonomy_resolution_source_tier": item.get("taxonomy_resolution_source_tier"),
            "taxonomy_resolution_source_url": item.get("taxonomy_resolution_source_url"),
            "taxonomy_resolution_review_required": bool(item.get("taxonomy_resolution_review_required")),
        }
        if not taxonomy_ready:
            blocked_taxonomy_count += 1
            if str(row.get("taxonomy_resolution_method") or "") == "unresolved":
                remaining_unresolved_taxonomy_count += 1
                if code:
                    remaining_unresolved_taxonomy_codes.append(code)
            if len(taxonomy_review_sample) < safe_batch_size:
                taxonomy_review_sample.append(
                    {
                        **row,
                        "bar_count": 0,
                        "reason": "taxonomy_missing",
                        "score_entry_blockers": ["taxonomy_missing"],
                        "readiness_status": "taxonomy_review_required_before_daily_cache",
                        "next_action": "review_taxonomy_then_prepare_daily_cache",
                    }
                )
            continue
        if cache_dir is None:
            ready_for_daily_cache_count += 1
            blocked_daily_cache_count += 1
            daily_cache_block_reason_counts["daily_cache_dir_not_configured"] += 1
            if len(daily_cache_prep_sample) < safe_batch_size:
                daily_cache_prep_sample.append(
                    {
                        **row,
                        "bar_count": 0,
                        "reason": "daily_cache_dir_not_configured",
                        "score_entry_blockers": ["daily_cache_dir_not_configured"],
                        "readiness_status": "taxonomy_mapped_pending_daily_cache",
                        "next_action": "prepare_daily_cache",
                    }
                )
            continue
        bar_count, daily_reason = _daily_cache_bar_count(cache_dir / f"{code}.pkl")
        if daily_reason == "ready":
            ready_now_count += 1
            if row.get("taxonomy_resolution_review_required"):
                review_required_ready_now_count += 1
            if len(ready_now_sample) < safe_batch_size:
                ready_now_sample.append(
                    {
                        **row,
                        "bar_count": bar_count,
                        "reason": "ready",
                        "score_entry_blockers": [],
                        "readiness_status": "ready_for_score_input_review",
                        "next_action": "promote_ready_name_into_score_input_review",
                    }
                )
        else:
            ready_for_daily_cache_count += 1
            blocked_daily_cache_count += 1
            daily_cache_block_reason_counts[daily_reason] += 1
            method_key = str(row.get("taxonomy_resolution_method") or "unresolved")
            daily_cache_bridge_method_counts[method_key] += 1
            daily_cache_row = {
                **row,
                "bar_count": bar_count,
                "reason": daily_reason,
                "score_entry_blockers": [daily_reason],
                "readiness_status": "taxonomy_mapped_pending_daily_cache",
                "next_action": "prepare_daily_cache",
            }
            lane = _daily_cache_priority_lane(row)
            lane["count"] += 1
            lane["reason_counts"][daily_reason] += 1
            lane["bridge_method_counts"][method_key] += 1
            if row.get("taxonomy_resolution_review_required"):
                review_required_daily_cache_count += 1
                lane["review_required_count"] += 1
            if method_key.startswith("kind_"):
                kind_bridge_daily_cache_count += 1
                lane["kind_bridge_count"] += 1
            if method_key == "name_code_heuristic":
                heuristic_daily_cache_count += 1
                lane["heuristic_count"] += 1
            if code and len(lane["sample_codes"]) < 5:
                lane["sample_codes"].append(code)
            if name and len(lane["sample_names"]) < 5:
                lane["sample_names"].append(name)
            if len(lane["batch_rows"]) < safe_batch_size:
                lane["batch_rows"].append(daily_cache_row)
            if len(daily_cache_prep_sample) < safe_batch_size:
                daily_cache_prep_sample.append(daily_cache_row)

    ready_now_fill_count = min(target_gap, ready_now_count)
    remaining_gap_after_ready_now = max(0, target_gap - ready_now_fill_count)
    if ready_now_sample:
        recommended_batch_key = "ready_now"
        recommended_batch_reason = "Promote already-ready names first because they can close the 1500 gap without more taxonomy or daily-cache prep."
        recommended_batch_count = len(ready_now_sample)
    elif taxonomy_review_sample and blocked_taxonomy_count >= ready_for_daily_cache_count:
        recommended_batch_key = "taxonomy_review"
        recommended_batch_reason = "Taxonomy blockers are still the main bottleneck, so fix classification before spending more time on daily-cache prep."
        recommended_batch_count = len(taxonomy_review_sample)
    elif daily_cache_prep_sample:
        recommended_batch_key = "daily_cache_prep"
        recommended_batch_reason = "These names are already taxonomy-mapped, so daily-cache prep is the fastest next move toward score-input readiness."
        recommended_batch_count = len(daily_cache_prep_sample)
    else:
        recommended_batch_key = "monitor"
        recommended_batch_reason = "No actionable phase-1 batch is currently available."
        recommended_batch_count = 0
    dominant_daily_cache_bridge_method = None
    dominant_daily_cache_bridge_count = 0
    if daily_cache_bridge_method_counts:
        dominant_daily_cache_bridge_method, dominant_daily_cache_bridge_count = daily_cache_bridge_method_counts.most_common(1)[0]
    dominant_daily_cache_block_reason = None
    dominant_daily_cache_block_reason_count = 0
    if daily_cache_block_reason_counts:
        dominant_daily_cache_block_reason, dominant_daily_cache_block_reason_count = daily_cache_block_reason_counts.most_common(1)[0]
    daily_cache_priority_lanes: list[dict[str, Any]] = []
    for lane in sorted(
        daily_cache_priority_lane_map.values(),
        key=lambda item: (
            -int(item.get("count") or 0),
            -int(item.get("review_required_count") or 0),
            str(item.get("lane_label") or ""),
        ),
    ):
        lane_reason_counts: Counter[str] = lane["reason_counts"]
        lane_bridge_counts: Counter[str] = lane["bridge_method_counts"]
        dominant_lane_reason = None
        dominant_lane_reason_count = 0
        if lane_reason_counts:
            dominant_lane_reason, dominant_lane_reason_count = lane_reason_counts.most_common(1)[0]
        dominant_lane_bridge = None
        dominant_lane_bridge_count = 0
        if lane_bridge_counts:
            dominant_lane_bridge, dominant_lane_bridge_count = lane_bridge_counts.most_common(1)[0]
        daily_cache_priority_lanes.append(
            {
                "lane_type": lane["lane_type"],
                "lane_label": lane["lane_label"],
                "group_key": lane["group_key"],
                "industry": lane["industry"],
                "sub_industry": lane["sub_industry"],
                "count": int(lane["count"] or 0),
                "review_required_count": int(lane["review_required_count"] or 0),
                "kind_bridge_count": int(lane["kind_bridge_count"] or 0),
                "heuristic_count": int(lane["heuristic_count"] or 0),
                "dominant_reason": dominant_lane_reason,
                "dominant_reason_count": int(dominant_lane_reason_count or 0),
                "dominant_bridge_method": dominant_lane_bridge,
                "dominant_bridge_count": int(dominant_lane_bridge_count or 0),
                "sample_codes": list(lane["sample_codes"]),
                "sample_names": list(lane["sample_names"]),
                "batch_key": "daily_cache_prep",
                "batch_row_count": len(lane["batch_rows"]),
                "remaining_after_batch_count": max(0, int(lane["count"] or 0) - len(lane["batch_rows"])),
                "batch_rows": list(lane["batch_rows"]),
            }
        )
    return {
        "target_count": PHASE_TARGET_COUNT,
        "current_count": current_count,
        "target_gap": target_gap,
        "current_progress_pct": round((current_count / PHASE_TARGET_COUNT * 100.0) if PHASE_TARGET_COUNT else 0.0, 2),
        "ready_now_count": ready_now_count,
        "ready_now_fill_count": ready_now_fill_count,
        "ready_now_fill_pct_of_gap": round((ready_now_fill_count / target_gap * 100.0) if target_gap else 100.0, 2),
        "remaining_gap_after_ready_now": remaining_gap_after_ready_now,
        "blocked_taxonomy_count": blocked_taxonomy_count,
        "blocked_daily_cache_count": blocked_daily_cache_count,
        "ready_for_daily_cache_count": ready_for_daily_cache_count,
        "remaining_unresolved_taxonomy_count": remaining_unresolved_taxonomy_count,
        "remaining_unresolved_taxonomy_codes": remaining_unresolved_taxonomy_codes[:sample_size],
        "review_required_ready_now_count": review_required_ready_now_count,
        "review_required_daily_cache_count": review_required_daily_cache_count,
        "kind_bridge_daily_cache_count": kind_bridge_daily_cache_count,
        "heuristic_daily_cache_count": heuristic_daily_cache_count,
        "daily_cache_block_reason_counts": dict(daily_cache_block_reason_counts.most_common()),
        "dominant_daily_cache_block_reason": dominant_daily_cache_block_reason,
        "dominant_daily_cache_block_reason_count": int(dominant_daily_cache_block_reason_count or 0),
        "daily_cache_bridge_method_counts": dict(daily_cache_bridge_method_counts.most_common()),
        "dominant_daily_cache_bridge_method": dominant_daily_cache_bridge_method,
        "dominant_daily_cache_bridge_count": int(dominant_daily_cache_bridge_count or 0),
        "daily_cache_priority_lanes": daily_cache_priority_lanes[:sample_size],
        "estimated_batches_to_target": (target_gap + safe_batch_size - 1) // safe_batch_size if target_gap else 0,
        "batch_size": safe_batch_size,
        "ready_now_batch_count": len(ready_now_sample),
        "taxonomy_review_batch_count": len(taxonomy_review_sample),
        "daily_cache_prep_batch_count": len(daily_cache_prep_sample),
        "recommended_batch_key": recommended_batch_key,
        "recommended_batch_count": recommended_batch_count,
        "recommended_batch_reason": recommended_batch_reason,
        "ready_now_codes": [str(item.get("code") or "") for item in ready_now_sample if str(item.get("code") or "").strip()],
        "taxonomy_review_codes": [str(item.get("code") or "") for item in taxonomy_review_sample if str(item.get("code") or "").strip()],
        "daily_cache_prep_codes": [str(item.get("code") or "") for item in daily_cache_prep_sample if str(item.get("code") or "").strip()],
        "ready_now_batch": ready_now_sample,
        "taxonomy_review_batch": taxonomy_review_sample,
        "daily_cache_prep_batch": daily_cache_prep_sample,
        "ready_now_sample": ready_now_sample[:sample_size],
        "taxonomy_review_sample": taxonomy_review_sample[:sample_size],
        "daily_cache_prep_sample": daily_cache_prep_sample[:sample_size],
        "paper_only": True,
        "order_enabled": False,
        "autotrade_eligible": False,
    }


def audit_longterm_universe(
    *,
    current_universe: Any,
    all_stocks: Any,
    taxonomy: dict[str, Any],
    daily_cache_dir: str | Path | None = None,
    sample_size: int = 20,
    backfill_batch_size: int = DEFAULT_BACKFILL_BATCH_SIZE,
    backfill_batch_number: int = 1,
    kind_meta_by_code: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    current_items = _items_from_universe(current_universe)
    current_codes = {str(item.get("code") or "") for item in current_items if item.get("code")}
    aliases = _taxonomy_aliases(taxonomy)
    override_entries = _taxonomy_code_override_entries(taxonomy)
    overrides = _taxonomy_code_overrides(taxonomy)
    industry_overrides = _industry_keyword_overrides(taxonomy)
    kind_meta_lookup = kind_meta_by_code if kind_meta_by_code is not None else _load_kind_meta_by_code()

    group_counts = Counter(str(item.get("group_key") or "UNSET") for item in current_items)
    missing_group_counts: Counter[str] = Counter()
    for item in current_items:
        code = str(item.get("code") or "")
        group = str(item.get("group_key") or "UNSET")
        if code in overrides:
            continue
        if group == "UNSET" or group not in aliases:
            missing_group_counts[group] += 1
    classified_count = sum(1 for item in current_items if str(item.get("group_key") or "") in aliases or str(item.get("code") or "") in overrides)
    sub_industry_null_count = sum(1 for item in current_items if item.get("sub_industry") is None)
    industry_keyword_corrections: list[dict[str, str]] = []
    alias_payload = taxonomy.get("sector_aliases") if isinstance(taxonomy, dict) else {}
    alias_payload = alias_payload if isinstance(alias_payload, dict) else {}
    for item in current_items:
        industry_text = " ".join(str(item.get(key) or "") for key in ("industry", "sub_industry")).strip()
        if not industry_text:
            continue
        raw_group = str(item.get("group_key") or "UNSET")
        raw_alias = alias_payload.get(raw_group) or alias_payload.get(raw_group.lower())
        raw_sector = str(raw_alias.get("sector") if isinstance(raw_alias, dict) else raw_group)
        for keyword, override in industry_overrides.items():
            override_sector = str(override.get("sector") or "")
            if keyword in industry_text and override_sector and override_sector != raw_sector:
                industry_keyword_corrections.append(
                    {
                        "code": str(item.get("code") or ""),
                        "name": str(item.get("name") or ""),
                        "raw_group": raw_group,
                        "industry": industry_text,
                        "corrected_sector": override_sector,
                    }
                )
                break

    all_items = _items_from_universe(all_stocks)
    listing_counts: Counter[str] = Counter()
    expansion_candidates: list[dict[str, str]] = []
    for raw in all_items:
        code = str(raw.get("code") or "")
        name = str(raw.get("name") or "")
        listing_type = classify_listing_type(code, name)
        listing_counts[listing_type] += 1
        if listing_type == "common_equity" and code and code not in current_codes:
            enriched = _enrich_sparse_stock_metadata(
                raw,
                code_override_entries=override_entries,
                kind_meta_by_code=kind_meta_lookup,
                industry_overrides=industry_overrides,
                aliases=aliases,
            )
            expansion_candidates.append(
                {
                    "code": code,
                    "name": name,
                    "group_key": str(enriched.get("group_key") or ""),
                    "industry": enriched.get("industry"),
                    "sub_industry": enriched.get("sub_industry"),
                    "market": enriched.get("market"),
                    "taxonomy_resolution_method": enriched.get("taxonomy_resolution_method"),
                    "taxonomy_resolution_source": enriched.get("taxonomy_resolution_source"),
                    "taxonomy_resolution_source_tier": enriched.get("taxonomy_resolution_source_tier"),
                    "taxonomy_resolution_source_url": enriched.get("taxonomy_resolution_source_url"),
                    "taxonomy_resolution_review_required": bool(enriched.get("taxonomy_resolution_review_required")),
                }
            )

    current_count = len(current_items)
    coverage = (classified_count / current_count * 100.0) if current_count else 0.0
    normal_equity_count = listing_counts.get("common_equity", 0)
    recommend_target = min(3000, normal_equity_count)
    current_daily_readiness = _daily_cache_readiness(current_items, daily_cache_dir, sample_size=sample_size)
    expansion_daily_readiness = _daily_cache_readiness(expansion_candidates, daily_cache_dir, sample_size=sample_size)
    expansion_backfill_plan = _daily_cache_backfill_plan(
        expansion_candidates,
        daily_cache_dir,
        sample_size=sample_size,
        batch_size=backfill_batch_size,
        batch_number=backfill_batch_number,
    )
    expansion_backfill_plan = _annotate_backfill_sample_with_taxonomy(
        expansion_backfill_plan,
        expansion_candidates,
        aliases=aliases,
        overrides=overrides,
    )
    phase_target_1500 = _phase_target_1500_summary(
        current_count=current_count,
        expansion_candidates=expansion_candidates,
        aliases=aliases,
        overrides=overrides,
        daily_cache_dir=daily_cache_dir,
        batch_size=backfill_batch_size,
        sample_size=sample_size,
    )

    return {
        "schema_version": AUDIT_SCHEMA_VERSION,
        "strategy_scope": STRATEGY_SCOPE,
        "paper_only": True,
        "order_enabled": False,
        "autotrade_eligible": False,
        "universe_policy": "do_not_blindly_expand_to_3000",
        "daily_cache_min_12m_bars": DAILY_CACHE_MIN_12M_BARS,
        "current_universe": {
            "count": current_count,
            "group_key_count": sum(1 for item in current_items if item.get("group_key")),
            "sub_industry_null_count": sub_industry_null_count,
            "taxonomy_alias_coverage_pct": round(coverage, 2),
            "industry_keyword_override_count": len(industry_keyword_corrections),
            "sample_industry_keyword_corrections": industry_keyword_corrections[: max(0, sample_size)],
            "daily_cache_readiness": current_daily_readiness,
            "group_counts": dict(group_counts.most_common()),
            "missing_group_keys": dict(missing_group_counts.most_common()),
        },
        "all_stocks": {
            "raw_count": len(all_items),
            "listing_type_counts": dict(listing_counts.most_common()),
            "common_equity_like_count": normal_equity_count,
        },
        "phase_target_1500": phase_target_1500,
        "expansion_review": {
            "target_after_filters": recommend_target,
            "additional_common_equity_candidates": len(expansion_candidates),
            "daily_cache_readiness": expansion_daily_readiness,
            "daily_cache_backfill_plan": expansion_backfill_plan,
            "sample_candidates": expansion_candidates[: max(0, sample_size)],
            "required_before_expansion": [
                "exclude_exchange_traded_products",
                "exclude_spac_preferred_or_reit_unless_explicitly_enabled",
                "prepare_12m_daily_cache",
                "map_industry_taxonomy",
                "keep_order_and_autotrade_disconnected",
            ],
        },
    }
