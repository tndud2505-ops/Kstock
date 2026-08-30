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
    TRADABLE_CORE_REFERENCE_PATH,
    TRADABLE_CORE_SNAPSHOT_PATH,
    load_tradable_core_universe,
    tradable_core_membership_identity,
)
from shared.models.rs_lead_lag import rs_lead_lag_default_weights


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DAILY_CACHE_DIR = ROOT / "cache" / "daily"
DEFAULT_OUTPUT_PATH = ROOT / "cache" / "latest_rs_analysis.json"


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


def _load_daily_frames(codes: list[str], daily_cache_dir: Path) -> dict[str, pd.DataFrame]:
    frames: dict[str, pd.DataFrame] = {}
    for code in codes:
        path = Path(daily_cache_dir) / f"{code}.pkl"
        if not path.is_file():
            frames[code] = pd.DataFrame(columns=["date", "close", "volume"])
            continue
        try:
            frame = pd.read_pickle(path)
        except (OSError, ValueError, TypeError):
            frame = pd.DataFrame(columns=["date", "close", "volume"])
        frames[code] = frame if isinstance(frame, pd.DataFrame) else pd.DataFrame()
    return frames


def build_rs_lead_lag_payload(
    *,
    snapshot_path: Path = TRADABLE_CORE_SNAPSHOT_PATH,
    reference_path: Path = TRADABLE_CORE_REFERENCE_PATH,
    daily_cache_dir: Path = DEFAULT_DAILY_CACHE_DIR,
) -> dict[str, Any]:
    metas = load_tradable_core_universe(
        snapshot_path=Path(snapshot_path),
        reference_path=Path(reference_path),
    )
    audit = audit_rs_industry_coverage(metas)
    if audit["coverage_ratio"] != 1.0 or audit["undersized_buckets"]:
        raise RuntimeError("RS industry taxonomy does not satisfy the production coverage contract.")

    codes = [str(meta.code) for meta in metas]
    identity = tradable_core_membership_identity(codes)
    source_scanned_at, as_of_date = _snapshot_context(Path(snapshot_path))
    frames = _load_daily_frames(codes, Path(daily_cache_dir))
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
                "universe_fingerprint": identity["fingerprint"],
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
        "universe_fingerprint": identity["fingerprint"],
        "universe_count": identity["count"],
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
    reference_path: Path = TRADABLE_CORE_REFERENCE_PATH,
    daily_cache_dir: Path = DEFAULT_DAILY_CACHE_DIR,
) -> dict[str, Any]:
    payload = build_rs_lead_lag_payload(
        snapshot_path=snapshot_path,
        reference_path=reference_path,
        daily_cache_dir=daily_cache_dir,
    )
    write_rs_lead_lag_payload(Path(output_path), payload)
    return payload
