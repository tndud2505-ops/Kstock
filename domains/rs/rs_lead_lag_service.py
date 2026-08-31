from __future__ import annotations

import json
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd

from domains.rs.rs_industry_taxonomy import audit_rs_industry_coverage, resolve_rs_industry
from domains.rs.rs_lead_lag_domain import compute_industry_lead_lag
from domains.rs.rs_lead_lag_store import (
    RS_LEAD_LAG_SCHEMA_VERSION,
    write_rs_lead_lag_payload,
)
from domains.universe.tradable_core import (
    TRADABLE_CORE_SNAPSHOT_PATH,
    load_tradable_core_reference_rows,
    load_tradable_core_universe,
    tradable_core_membership_identity,
)
from shared.models.market import SymbolMeta
from shared.models.rs_lead_lag import rs_lead_lag_default_weights


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DAILY_CACHE_DIR = ROOT / "cache" / "daily"
DEFAULT_OUTPUT_PATH = ROOT / "cache" / "latest_rs_analysis.json"
DEFAULT_RS_INDUSTRY_REFERENCE_PATH = ROOT / "data" / "rs_industry_reference_kr.json"


def _snapshot_context(snapshot_path: Path) -> tuple[str | None, str | None]:
    payload = json.loads(Path(snapshot_path).read_text(encoding="utf-8-sig"))
    snapshot = payload.get("snapshot") if isinstance(payload, dict) else None
    rows = payload.get("rows") if isinstance(payload, dict) else None
    scanned_at = str((snapshot or {}).get("scanned_at") or "").strip() or None
    if scanned_at is None and isinstance(rows, list):
        observed = {
            str(row.get("scanned_at") or "").strip()
            for row in rows
            if isinstance(row, dict) and str(row.get("scanned_at") or "").strip()
        }
        scanned_at = next(iter(observed)) if len(observed) == 1 else None
    if scanned_at is None:
        return None, None
    parsed = datetime.fromisoformat(scanned_at)
    return scanned_at, parsed.date().isoformat()


def _snapshot_rows(snapshot_path: Path) -> list[dict[str, Any]]:
    payload = json.loads(Path(snapshot_path).read_text(encoding="utf-8-sig"))
    rows = payload.get("rows") if isinstance(payload, dict) else None
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        raise RuntimeError("RS snapshot must contain stock rows.")
    return [dict(row) for row in rows]


def _snapshot_industry(row: dict[str, Any]) -> str:
    direct = str(row.get("industry") or "").strip()
    if direct:
        return direct
    rs_group_key = str(row.get("rs_group_key") or "").strip()
    if rs_group_key.startswith("industry:"):
        return rs_group_key.removeprefix("industry:").strip()
    return ""


def _load_analysis_universe(snapshot_path: Path, reference_path: Path) -> list[SymbolMeta]:
    rows = _snapshot_rows(snapshot_path)
    has_snapshot_industry_contract = any(
        str(row.get("rs_group_key") or "").startswith("industry:")
        or bool(str(row.get("industry") or "").strip())
        for row in rows
    )
    if not has_snapshot_industry_contract:
        return load_tradable_core_universe(
            snapshot_path=Path(snapshot_path),
            reference_path=Path(reference_path),
        )

    reference_rows = load_tradable_core_reference_rows(reference_path)
    reference_by_code = {
        str(row.get("code") or "").strip(): row for row in reference_rows
    }
    if len(reference_by_code) != len(reference_rows):
        raise RuntimeError("RS industry reference contains an empty or duplicate stock code.")

    metas: list[SymbolMeta] = []
    seen: set[str] = set()
    for row in rows:
        code = str(row.get("code") or "").strip()
        reference = reference_by_code.get(code) or {}
        industry = _snapshot_industry(row) or str(reference.get("industry") or "").strip()
        if not code or code in seen:
            raise RuntimeError("RS snapshot contains an empty or duplicate stock code.")
        seen.add(code)
        if not industry:
            continue
        metas.append(
            SymbolMeta(
                code=code,
                name=str(row.get("name") or "").strip(),
                market=str(row.get("market") or "").strip() or None,
                industry=industry or None,
                sub_industry=str(row.get("sub_industry") or "").strip() or None,
                is_etf=bool(row.get("is_etf", False)),
                group_key=str(row.get("group_key") or "other").strip() or "other",
            )
        )
    return metas


def _load_chart_frame(chart_path: Path) -> pd.DataFrame:
    if not chart_path.is_file():
        return pd.DataFrame(columns=["date", "close", "volume"])
    try:
        payload = json.loads(chart_path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return pd.DataFrame(columns=["date", "close", "volume"])
    candles = payload.get("candles") if isinstance(payload, dict) else None
    if not isinstance(candles, list):
        return pd.DataFrame(columns=["date", "close", "volume"])
    return pd.DataFrame([row for row in candles if isinstance(row, dict)])


def _merge_daily_frames(base: pd.DataFrame, overlay: pd.DataFrame) -> pd.DataFrame:
    usable: list[pd.DataFrame] = []
    for source in (base, overlay):
        if not isinstance(source, pd.DataFrame) or source.empty:
            continue
        frame = source.copy()
        if not {"date", "close", "volume"}.issubset(frame.columns):
            continue
        frame["date"] = pd.to_datetime(frame["date"], errors="coerce")
        frame["close"] = pd.to_numeric(frame["close"], errors="coerce")
        frame["volume"] = pd.to_numeric(frame["volume"], errors="coerce")
        frame = frame.dropna(subset=["date", "close", "volume"])
        usable.append(frame)
    if not usable:
        return pd.DataFrame(columns=["date", "close", "volume"])
    return (
        pd.concat(usable, ignore_index=True, sort=False)
        .sort_values("date")
        .drop_duplicates(subset=["date"], keep="last")
        .reset_index(drop=True)
    )


def _load_daily_frames(
    codes: list[str],
    daily_cache_dir: Path,
    *,
    chart_data_root: Path | None = None,
) -> dict[str, pd.DataFrame]:
    frames: dict[str, pd.DataFrame] = {}
    for code in codes:
        path = Path(daily_cache_dir) / f"{code}.pkl"
        if not path.is_file():
            frame = pd.DataFrame(columns=["date", "close", "volume"])
        else:
            try:
                frame = pd.read_pickle(path)
            except (OSError, ValueError, TypeError):
                frame = pd.DataFrame(columns=["date", "close", "volume"])
        overlay = (
            _load_chart_frame(Path(chart_data_root) / "stocks" / f"{code}-chart.json")
            if chart_data_root is not None
            else pd.DataFrame(columns=["date", "close", "volume"])
        )
        frames[code] = _merge_daily_frames(frame, overlay)
    return frames


def build_rs_lead_lag_payload(
    *,
    snapshot_path: Path = TRADABLE_CORE_SNAPSHOT_PATH,
    reference_path: Path = DEFAULT_RS_INDUSTRY_REFERENCE_PATH,
    daily_cache_dir: Path = DEFAULT_DAILY_CACHE_DIR,
    chart_data_root: Path | None = None,
) -> dict[str, Any]:
    snapshot_path = Path(snapshot_path)
    metas = _load_analysis_universe(snapshot_path, Path(reference_path))
    audit = audit_rs_industry_coverage(metas)
    if audit["coverage_ratio"] != 1.0 or audit["undersized_buckets"]:
        raise RuntimeError("RS industry taxonomy does not satisfy the production coverage contract.")

    codes = [str(meta.code) for meta in metas]
    analysis_identity = tradable_core_membership_identity(codes)
    source_rows = _snapshot_rows(snapshot_path)
    source_identity = tradable_core_membership_identity(row.get("code") for row in source_rows)
    included_codes = set(codes)
    excluded_symbols = [
        {
            "code": str(row.get("code") or "").strip(),
            "name": str(row.get("name") or "").strip(),
            "reason": "official_industry_unavailable",
        }
        for row in source_rows
        if str(row.get("code") or "").strip() not in included_codes
    ]
    source_scanned_at, as_of_date = _snapshot_context(snapshot_path)
    resolved_chart_root = (
        Path(chart_data_root)
        if chart_data_root is not None
        else snapshot_path.parent if (snapshot_path.parent / "stocks").is_dir() else None
    )
    frames = _load_daily_frames(
        codes,
        Path(daily_cache_dir),
        chart_data_root=resolved_chart_root,
    )
    meta_map = {str(meta.code): meta for meta in metas}
    assignments = {str(meta.code): resolve_rs_industry(meta) for meta in metas}
    result = compute_industry_lead_lag(
        frames,
        meta_map,
        assignments=assignments,
        as_of_date=as_of_date,
    )

    details: dict[str, dict[str, Any]] = {}
    selected_leader_codes: set[str] = set()
    for detail in result.industry_details:
        industry_selected_codes = {leader.code for leader in detail.leaders}
        selected_leader_codes.update(industry_selected_codes)
        detail_payload = asdict(detail)
        detail_payload["pairs"] = [
            asdict(pair)
            for pair in detail.pairs
            if pair.leader_code in industry_selected_codes
        ]
        detail_payload.update(
            {
                "schema_version": RS_LEAD_LAG_SCHEMA_VERSION,
                "analysis_model_version": result.analysis_model_version,
                "status": result.status,
                "as_of_date": result.as_of_date,
                "source_snapshot_scanned_at": source_scanned_at,
                "universe_fingerprint": source_identity["fingerprint"],
                "industry_taxonomy_version": audit["version"],
                "minimum_industry_size": audit["minimum_bucket_size"],
                "formula_fingerprint": result.formula_fingerprint,
            }
        )
        details[detail.industry_key] = detail_payload

    score_pairs = [
        pair for pair in result.pairs if pair.leader_code in selected_leader_codes
    ]
    pair_score_inputs = [
        {
            "leader_code": pair.leader_code,
            "leader_name": pair.leader_name,
            "follower_code": pair.follower_code,
            "follower_name": pair.follower_name,
            "historical_relation_score": pair.historical_relation_score,
            "current_response_score": pair.current_response_score,
            "follower_score": pair.follower_score,
            "relation_confirmed": pair.relation_confirmed,
            "status": pair.status,
            "components": pair.components,
        }
        for pair in score_pairs
    ]
    return {
        "schema_version": RS_LEAD_LAG_SCHEMA_VERSION,
        "analysis_model_version": result.analysis_model_version,
        "status": result.status,
        "as_of_date": result.as_of_date,
        "source_snapshot_scanned_at": source_scanned_at,
        "universe_fingerprint": source_identity["fingerprint"],
        "universe_count": source_identity["count"],
        "analysis_universe_fingerprint": analysis_identity["fingerprint"],
        "analysis_universe_count": analysis_identity["count"],
        "classification_coverage_ratio": round(
            analysis_identity["count"] / source_identity["count"], 6
        ),
        "excluded_symbols": excluded_symbols,
        "industry_taxonomy_version": audit["version"],
        "minimum_industry_size": audit["minimum_bucket_size"],
        "formula_fingerprint": result.formula_fingerprint,
        "default_weights": rs_lead_lag_default_weights(),
        "industries": [asdict(summary) for summary in result.industries],
        "score_inputs": {
            "leaders": [
                asdict(leader)
                for leader in result.leaders
                if leader.code in selected_leader_codes
            ],
            "pairs": pair_score_inputs,
        },
        "industry_details": details,
    }


def build_and_write_rs_lead_lag_analysis(
    *,
    output_path: Path = DEFAULT_OUTPUT_PATH,
    snapshot_path: Path = TRADABLE_CORE_SNAPSHOT_PATH,
    reference_path: Path = DEFAULT_RS_INDUSTRY_REFERENCE_PATH,
    daily_cache_dir: Path = DEFAULT_DAILY_CACHE_DIR,
    chart_data_root: Path | None = None,
) -> dict[str, Any]:
    payload = build_rs_lead_lag_payload(
        snapshot_path=snapshot_path,
        reference_path=reference_path,
        daily_cache_dir=daily_cache_dir,
        chart_data_root=chart_data_root,
    )
    write_rs_lead_lag_payload(Path(output_path), payload)
    return payload
