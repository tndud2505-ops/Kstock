from __future__ import annotations

import argparse
import hashlib
import heapq
import json
import math
import os
import re
import shutil
import stat
import sys
import uuid
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

import pandas as pd

try:
    import fcntl
except ImportError:  # Windows unit-test fallback.
    fcntl = None  # type: ignore[assignment]


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from domains.recommendation.shortterm_feature_tape import (
    DEFAULT_BLOCK_SESSION_COUNT,
    MAX_TAPE_SESSION_COUNT,
    iter_feature_tape_rows,
    read_feature_tape_manifest,
    write_feature_tape,
)
from domains.recommendation.shortterm_feature_tape_set import (
    MAX_GLOBAL_UNIVERSE_COUNT,
    MAX_PARTITION_UNIVERSE_COUNT,
    iter_feature_tape_set_rows,
    read_feature_tape_set_manifest,
    write_feature_tape_set_manifest,
)
from domains.recommendation.simulation_service import (
    build_shortterm_simulation_base,
    simulation_calculation_identity,
    validate_shortterm_simulation_base_identity,
)
from domains.risk.premarket_parameter_policy import (
    load_premarket_parameter_config,
)
from domains.strategy_parameters.profile_search import (
    build_default_shortterm_profile,
)
from domains.universe.shadow_universe import verify_shadow_universe
from domains.rs.daily_lead_lag_cache import calculation_identity
RECEIPT_SCHEMA_VERSION = "partitioned-shortterm-feature-tape-build-v1"
INCREMENTAL_RECEIPT_SCHEMA_VERSION = "partitioned-shortterm-feature-tape-build-v2"
RECEIPT_SCHEMA_VERSIONS = (
    RECEIPT_SCHEMA_VERSION,
    INCREMENTAL_RECEIPT_SCHEMA_VERSION,
)
RECEIPT_FILENAME = "set-build-receipt.json"
MINIMUM_DAILY_ROWS = 252
DEFAULT_AWS_PARTITION_UNIVERSE_COUNT = 625
DEFAULT_HEAVY_OPERATION_LOCK = ROOT / "tmp" / "partitioned_heavy_work.lock"
_CODE = re.compile(r"[0-9]{6}")
_REPLAY_FLOAT_FIELDS = (
    "open",
    "high",
    "low",
    "close",
    "total_score",
    "pattern_score",
    "rs_score",
    "rs_gap",
    "similarity",
    "quality_score",
    "lead_lag_score",
    "chart_type_score",
    "trend_structure_score",
    "atr",
    "gap20",
    "gap60",
    "vol_ratio",
    "stop_loss",
    "target_1",
)
_REPLAY_TEXT_FIELDS = ("trade_setup", "trade_side", "lead_lag_status", "score_model_version")
_OHLC_FIELDS = ("open", "high", "low", "close")
_PRICE_SCALE_FIELDS = (*_OHLC_FIELDS, "stop_loss", "target_1")
_POINT_IN_TIME_BOUNDARY_DRIFT_FIELDS = frozenset(
    {"vol_ratio", "quality_score", "total_score"}
)
_PRICE_SCALE_BOUNDARY_DRIFT_FIELDS = frozenset(
    {
        *_POINT_IN_TIME_BOUNDARY_DRIFT_FIELDS,
        "atr",
        "gap20",
        "gap60",
        "rs_gap",
        "similarity",
        "stop_loss",
        "target_1",
    }
)
_ALLOWED_CORPORATE_ACTION_PRICE_SCALES = (
    0.1,
    0.2,
    0.25,
    0.5,
    10.0 / 11.0,
    2.0,
    4.0,
    5.0,
    10.0,
)
# KRX-adjusted history can round each OHLC value independently to whole won.
_CORPORATE_ACTION_SCALE_MATCH_REL_TOL = 5e-4
_CORPORATE_ACTION_SCALE_UNIFORM_REL_TOL = 1.5e-4
# Data-provider corporate-action rebases can round historical prices by a few
# won. Keep that allowance proportional at low prices and hard-capped at 5 won.
_CORPORATE_ACTION_HISTORY_REL_TOL = 3e-4
_CORPORATE_ACTION_ROUNDED_PRICE_BASE_ABS_TOL = 3.0
_CORPORATE_ACTION_ROUNDED_PRICE_MAX_ABS_TOL = 5.0
_OPERATOR_CONFIRMED_SCALE_MATCH_REL_TOL = 1e-6
_ANOMALY_FIELDS = (
    "short_trade_ratio",
    "short_trade_ratio_5d",
    "short_trade_ratio_20d",
    "short_trade_value_ratio",
    "short_trade_value_40d_multiple",
    "loan_change_5d_pct",
)


def _is_scaled_history_price_match(expected: float, observed: float) -> bool:
    rounded_expected = float(round(expected))
    allowed_delta = min(
        _CORPORATE_ACTION_ROUNDED_PRICE_MAX_ABS_TOL,
        max(
            _CORPORATE_ACTION_ROUNDED_PRICE_BASE_ABS_TOL,
            abs(rounded_expected) * _CORPORATE_ACTION_HISTORY_REL_TOL,
        ),
    )
    return abs(observed - rounded_expected) <= allowed_delta


def _missing_history_validation_codes(
    row_counts: Mapping[str, int],
) -> list[str]:
    return sorted(code for code, count in row_counts.items() if count <= 0)


class IncrementalTapeLineageIncompatibleError(ValueError):
    """The sealed public tape cannot safely retain a revised source prefix."""


def _is_allowed_volume_pattern_drift(changed_fields: set[str]) -> bool:
    return (
        changed_fields.difference(_POINT_IN_TIME_BOUNDARY_DRIFT_FIELDS)
        == {"pattern_score"}
        and "vol_ratio" in changed_fields
    )


def _is_allowed_corporate_action_boundary_drift(
    changed_fields: set[str],
) -> bool:
    """Allow recomputed numeric drift when historical prices were rebased.

    The incremental tape keeps the already-sealed point-in-time scores and only
    rebases historical price fields.  Recomputing the predecessor session from
    newly adjusted KRX history can legitimately change every derived numeric
    score, so those values are audited but are not copied into retained rows.
    Text strategy decisions must remain unchanged.
    """
    return bool(changed_fields.intersection(_OHLC_FIELDS)) and not changed_fields.difference(
        _REPLAY_FLOAT_FIELDS
    )


def _canonical_bytes(value: Any) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def _daily_prefix_fingerprint(
    frames: Mapping[str, pd.DataFrame],
    *,
    through_session: str,
) -> str:
    digest = hashlib.sha256()
    for code in sorted(frames):
        frame = frames[code]
        rows = frame.loc[frame["date"].astype(str) <= through_session]
        if rows.empty or str(rows["date"].iloc[-1]) != through_session:
            raise ValueError("partitioned feature-tape daily prefix is incomplete")
        for row in rows.itertuples(index=False):
            payload = {
                "code": code,
                "date": str(getattr(row, "date")),
                "open": float(getattr(row, "open")),
                "high": float(getattr(row, "high")),
                "low": float(getattr(row, "low")),
                "close": float(getattr(row, "close")),
                "volume": float(getattr(row, "volume")),
            }
            digest.update(_canonical_bytes(payload))
            digest.update(b"\n")
    return digest.hexdigest()


def _sha256(value: bytes | Any) -> str:
    raw = value if isinstance(value, bytes) else _canonical_bytes(value)
    return hashlib.sha256(raw).hexdigest()


def current_daily_tape_inputs(tape_root: Path, daily_cache_root: Path) -> dict[str, Any]:
    """Compare actual daily bytes, not only dates, before exact tape reuse."""
    manifest = read_feature_tape_set_manifest(Path(tape_root) / "manifest.json")
    session = str(manifest["sessions"][-1])
    prefixes = []
    for partition in manifest["partitions"]:
        child = read_feature_tape_manifest(Path(tape_root) / partition["path"])
        frames = {code: _read_daily_frame(Path(daily_cache_root), code, as_of=session,
                                         allow_later_sessions=True) for code in child["codes"]}
        prefixes.append(_daily_prefix_fingerprint(frames, through_session=session))
    return {"daily_score_calculation_identity": calculation_identity(),
            "simulation_calculation_identity": simulation_calculation_identity(),
            "daily_partition_prefix_fingerprints": prefixes}


def _progress(stage: str, **values: Any) -> None:
    print(
        json.dumps(
            {"progress": True, "stage": stage, **values},
            ensure_ascii=False,
            sort_keys=True,
        ),
        file=sys.stderr,
        flush=True,
    )


def _membership_fingerprint(codes: Iterable[str]) -> str:
    return hashlib.sha256("\n".join(sorted(codes)).encode("ascii")).hexdigest()


def _is_reparse(path: Path) -> bool:
    try:
        info = path.lstat()
    except OSError:
        return True
    return bool(
        path.is_symlink()
        or (
            getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
            and getattr(info, "st_file_attributes", 0)
            & stat.FILE_ATTRIBUTE_REPARSE_POINT
        )
    )


def _acquire_heavy_operation_lock(path: Path) -> tuple[Any, Path, bool]:
    lock_path = Path(path)
    fallback = fcntl is None
    if fallback:
        lock_path = lock_path.with_name(f"{lock_path.name}.windows")
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    if not fallback:
        handle = lock_path.open("a+", encoding="utf-8")
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            handle.close()
            raise ValueError("partitioned heavy operation lock is already held") from exc
        handle.seek(0)
        handle.truncate()
        handle.write(f"{os.getpid()}\n")
        handle.flush()
        return handle, lock_path, False
    try:
        handle = lock_path.open("x", encoding="utf-8")
    except FileExistsError:
        stale = True
        try:
            pid = int(lock_path.read_text(encoding="utf-8").strip())
            if os.name == "nt":
                import ctypes

                process = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)
                if process:
                    ctypes.windll.kernel32.CloseHandle(process)
                    stale = False
            else:
                os.kill(pid, 0)
                stale = False
        except PermissionError:
            stale = False
        except (OSError, ValueError):
            pass
        if not stale:
            raise ValueError("partitioned heavy operation lock is already held")
        lock_path.unlink(missing_ok=True)
        handle = lock_path.open("x", encoding="utf-8")
    handle.write(f"{os.getpid()}\n")
    handle.flush()
    return handle, lock_path, True


def _release_heavy_operation_lock(lock: tuple[Any, Path, bool]) -> None:
    handle, lock_path, fallback = lock
    try:
        if not fallback:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    finally:
        handle.close()
        if fallback:
            lock_path.unlink(missing_ok=True)


def _cleanup_orphan_staging_directories(destination: Path) -> None:
    parent = destination.parent.resolve()
    for candidate in destination.parent.glob(".t-????????"):
        if re.fullmatch(r"\.t-[0-9a-f]{8}", candidate.name) is None:
            continue
        if _is_reparse(candidate) or not candidate.is_dir():
            raise ValueError("partitioned feature-tape orphan staging path is unsafe")
        resolved = candidate.resolve()
        if resolved.parent != parent:
            raise ValueError("partitioned feature-tape orphan staging escaped its parent")
        shutil.rmtree(resolved)


def _validated_codes(values: Iterable[Any]) -> list[str]:
    codes = [str(value or "").strip() for value in values]
    if (
        not codes
        or codes != sorted(set(codes))
        or len(codes) > MAX_GLOBAL_UNIVERSE_COUNT
        or any(_CODE.fullmatch(code) is None for code in codes)
    ):
        raise ValueError("partitioned feature-tape codes are invalid")
    return codes


def resolve_shadow_symbol_metadata(
    shadow_rows: Sequence[Mapping[str, Any]],
    *,
    metadata_references: Sequence[Sequence[Mapping[str, Any]]],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    if not isinstance(shadow_rows, Sequence) or not shadow_rows:
        raise ValueError("partitioned feature-tape shadow rows are missing")
    selected_by_code: dict[str, dict[str, Any]] = {}
    for raw in shadow_rows:
        if not isinstance(raw, Mapping):
            raise ValueError("partitioned feature-tape shadow row is invalid")
        code = str(raw.get("code") or "").strip()
        if _CODE.fullmatch(code) is None or code in selected_by_code:
            raise ValueError("partitioned feature-tape shadow membership is invalid")
        selected_by_code[code] = dict(raw)

    reference_by_code: dict[str, dict[str, Any]] = {}
    reference_hashes: list[str] = []
    for rows in metadata_references:
        normalized: list[dict[str, Any]] = []
        for raw in rows:
            if not isinstance(raw, Mapping):
                raise ValueError("partitioned feature-tape metadata row is invalid")
            code = str(raw.get("code") or "").strip()
            if _CODE.fullmatch(code) is None:
                raise ValueError("partitioned feature-tape metadata code is invalid")
            row = dict(raw)
            normalized.append(row)
            reference_by_code.setdefault(code, row)
        reference_hashes.append(_sha256(normalized))

    resolved: list[dict[str, Any]] = []
    unclassified: list[str] = []
    for code in sorted(selected_by_code):
        selected = selected_by_code[code]
        reference = reference_by_code.get(code) or {}
        group_key = str(reference.get("group_key") or "").strip()
        if not group_key:
            group_key = f"unclassified_{code}"
        rs_group_key = str(reference.get("rs_group_key") or "").strip()
        industry = re.sub(r"\s+", " ", str(reference.get("industry") or "").strip())
        if not rs_group_key and industry:
            rs_group_key = f"industry:{industry}"
        if rs_group_key and not rs_group_key.startswith(("industry:", "unclassified_")) and rs_group_key != "other":
            raise ValueError("partitioned feature-tape official rs_group_key is invalid")
        if not rs_group_key or rs_group_key == "other":
            rs_group_key = f"unclassified_{code}"
            unclassified.append(code)
        name = str(selected.get("name") or reference.get("name") or code).strip()
        if not name or len(name) > 200 or len(group_key) > 100:
            raise ValueError("partitioned feature-tape symbol metadata is incomplete")
        resolved.append(
            {
                "code": code,
                "name": name,
                "group_key": group_key,
                "rs_group_key": rs_group_key,
                "rs_score": 0.0,
            }
        )
    return resolved, {
        "metadata_reference_sha256": reference_hashes,
        "classified_count": len(resolved) - len(unclassified),
        "unclassified_count": len(unclassified),
        "unclassified_codes_sha256": _sha256(unclassified),
        "unclassified_rs_policy": "isolated_group_zero_point_in_time_rs",
    }


def partition_symbol_metadata_by_group(
    symbol_meta: Sequence[Mapping[str, Any]],
    *,
    partition_limit: int = DEFAULT_AWS_PARTITION_UNIVERSE_COUNT,
) -> list[list[dict[str, Any]]]:
    if not 1 <= int(partition_limit) <= MAX_PARTITION_UNIVERSE_COUNT:
        raise ValueError("partitioned feature-tape partition limit is invalid")
    codes = _validated_codes(row.get("code") for row in symbol_meta)
    if len(codes) != len(symbol_meta):
        raise ValueError("partitioned feature-tape symbol metadata is invalid")
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for raw in symbol_meta:
        row = dict(raw)
        # Storage boundaries must never divide the official comparison peers.
        # Display/product groups are unrelated to the temporal score formula.
        group_key = str(row.get("rs_group_key") or f"unclassified_{row['code']}").strip()
        if not group_key:
            raise ValueError("partitioned feature-tape group is missing")
        groups[group_key].append(row)
    if any(len(rows) > partition_limit for rows in groups.values()):
        raise ValueError("partitioned feature-tape group exceeds one partition")
    partition_count = math.ceil(len(codes) / partition_limit)
    if not 1 <= partition_count <= 4:
        raise ValueError("partitioned feature-tape partition count is invalid")
    partitions: list[list[dict[str, Any]]] = [[] for _ in range(partition_count)]
    for _, rows in sorted(groups.items(), key=lambda item: (-len(item[1]), item[0])):
        candidates = sorted(
            range(partition_count),
            key=lambda index: (len(partitions[index]), index),
        )
        target = next(
            (
                index
                for index in candidates
                if len(partitions[index]) + len(rows) <= partition_limit
            ),
            None,
        )
        if target is None:
            raise ValueError("partitioned feature-tape groups cannot fit safely")
        partitions[target].extend(dict(row) for row in rows)
    for rows in partitions:
        rows.sort(key=lambda row: str(row["code"]))
    if sorted(row["code"] for rows in partitions for row in rows) != codes:
        raise ValueError("partitioned feature-tape partition membership mismatch")
    return partitions


def _read_daily_frame(
    cache_root: Path,
    code: str,
    *,
    as_of: str,
    allow_later_sessions: bool = False,
) -> pd.DataFrame:
    root = cache_root.resolve()
    path = root / f"{code}.pkl"
    if _is_reparse(root) or _is_reparse(path) or root not in path.resolve().parents:
        raise ValueError("partitioned feature-tape daily cache path is unsafe")
    if not path.is_file():
        raise ValueError(f"partitioned feature-tape daily cache is missing: {code}")
    try:
        frame = pd.read_pickle(path)
    except Exception as exc:
        raise ValueError(f"partitioned feature-tape daily cache is unreadable: {code}") from exc
    required = {"date", "open", "high", "low", "close", "volume"}
    if not isinstance(frame, pd.DataFrame) or not required.issubset(frame.columns):
        raise ValueError(f"partitioned feature-tape daily cache schema is invalid: {code}")
    dates = frame["date"].astype(str).str.strip()
    if (
        len(frame) < MINIMUM_DAILY_ROWS
        or dates.str.fullmatch(r"[0-9]{8}", na=False).sum() != len(frame)
        or dates.duplicated().any()
        or list(dates) != sorted(dates)
    ):
        raise ValueError(f"partitioned feature-tape daily cache coverage is invalid: {code}")
    if allow_later_sessions:
        if as_of not in set(dates):
            raise ValueError(
                f"partitioned feature-tape daily cache coverage is invalid: {code}"
            )
        frame = frame.loc[dates <= as_of].copy()
        dates = frame["date"].astype(str).str.strip()
    elif str(dates.iloc[-1]) != as_of:
        raise ValueError(f"partitioned feature-tape daily cache coverage is invalid: {code}")
    for field in ("open", "high", "low", "close"):
        values = pd.to_numeric(frame[field], errors="coerce")
        if values.isna().any() or (values <= 0).any():
            raise ValueError(f"partitioned feature-tape daily cache prices are invalid: {code}")
    selected = frame.loc[dates <= as_of].copy()
    if len(selected) < MINIMUM_DAILY_ROWS or str(selected["date"].iloc[-1]) != as_of:
        raise ValueError(f"partitioned feature-tape daily cache coverage is invalid: {code}")
    return selected


def _attach_shadow_meta(
    base: dict[str, Any],
    *,
    snapshot_scanned_at: str,
    source_row_count: int,
) -> dict[str, Any]:
    meta = dict(base.get("meta") or {})
    meta.update(
        {
            "snapshot_scanned_at": snapshot_scanned_at,
            "simulation_filter_version": 5,
            "raw_row_count": source_row_count,
            "raw_bullish_count": 0,
            "included_row_count": source_row_count,
            "included_bullish_count": 0,
            "excluded_row_count": 0,
            "excluded_bullish_count": 0,
            "shadow_only": True,
            "point_in_time_membership": False,
            "orders_authorized": False,
        }
    )
    base["meta"] = meta
    return base


def _base_sessions(base: Mapping[str, Any]) -> list[str]:
    sessions = sorted(
        {
            str(row.get("date") or "")
            for group in base.get("replays") or []
            for row in group.get("rows") or []
            if isinstance(group, Mapping) and isinstance(row, Mapping)
        }
    )
    if not sessions or any(re.fullmatch(r"[0-9]{8}", value) is None for value in sessions):
        raise ValueError("partitioned feature-tape replay calendar is invalid")
    return sessions


def _iter_base_tape_rows(base: Mapping[str, Any]) -> Iterable[dict[str, Any]]:
    raw_replays = base.get("replays")
    if not isinstance(raw_replays, list) or not raw_replays:
        raise ValueError("partitioned feature-tape replays are missing")
    heap: list[tuple[str, str, int, int]] = []
    for group_index, group in enumerate(raw_replays):
        if not isinstance(group, Mapping) or not isinstance(group.get("rows"), list):
            raise ValueError("partitioned feature-tape replay group is invalid")
        code = str(group.get("code") or "")
        rows = group["rows"]
        if rows:
            first = rows[0]
            if not isinstance(first, Mapping):
                raise ValueError("partitioned feature-tape replay row is invalid")
            heapq.heappush(
                heap,
                (str(first.get("date") or ""), code, group_index, 0),
            )
    while heap:
        session, code, group_index, row_index = heapq.heappop(heap)
        group = raw_replays[group_index]
        raw = group["rows"][row_index]
        if not isinstance(raw, Mapping):
            raise ValueError("partitioned feature-tape replay row is invalid")
        yield {
            "session": session,
            "code": code,
            **{field: raw.get(field) for field in _REPLAY_FLOAT_FIELDS},
            **{field: raw.get(field) for field in _REPLAY_TEXT_FIELDS},
            **{field: None for field in _ANOMALY_FIELDS},
            "anomaly_availability_status": "unavailable",
        }
        next_index = row_index + 1
        rows = group["rows"]
        if next_index < len(rows):
            next_row = rows[next_index]
            if not isinstance(next_row, Mapping):
                raise ValueError("partitioned feature-tape replay row is invalid")
            heapq.heappush(
                heap,
                (str(next_row.get("date") or ""), code, group_index, next_index),
            )


def _write_and_verify_child_tape(
    *,
    base: Mapping[str, Any],
    child_root: Path,
    block_session_count: int,
) -> dict[str, Any]:
    identity = validate_shortterm_simulation_base_identity(dict(base))
    codes = [str(row.get("code") or "") for row in base.get("symbol_meta") or []]
    sessions = _base_sessions(base)
    manifest = write_feature_tape(
        child_root,
        base_identity=identity,
        simulation_meta=dict(base.get("meta") or {}),
        codes=codes,
        symbol_meta=base.get("symbol_meta") or [],
        sessions=sessions,
        rows=_iter_base_tape_rows(base),
        block_session_count=block_session_count,
    )
    observed_rows = sum(
        1
        for _ in iter_feature_tape_rows(
            child_root,
            expected_base_identity=identity,
            expected_simulation_meta=dict(base.get("meta") or {}),
            expected_tape_id=str(manifest["tape_id"]),
        )
    )
    if observed_rows != int(manifest["simulation_meta"]["replay_row_count"]):
        raise ValueError("partitioned feature-tape child row verification mismatch")
    return manifest


def _global_contract(
    *,
    child_manifests: Sequence[Mapping[str, Any]],
    symbol_meta: Sequence[Mapping[str, Any]],
    snapshot_scanned_at: str,
    shadow_artifact_fingerprint: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    codes = [str(row["code"]) for row in symbol_meta]
    membership = _membership_fingerprint(codes)
    child_identity = [dict(row["base_identity"]) for row in child_manifests]
    source_identity_sha256 = _sha256(
        {
            "contract": "partitioned-feature-source-v1",
            "shadow_artifact_fingerprint": shadow_artifact_fingerprint,
            "child_base_identity": child_identity,
            "ordered_codes": codes,
        }
    )
    base_id = _sha256(
        {
            "contract": "partitioned-global-base-v1",
            "source_identity_sha256": source_identity_sha256,
            "snapshot_scanned_at": snapshot_scanned_at,
        }
    )
    first_identity = child_manifests[0]["base_identity"]
    first_meta = child_manifests[0]["simulation_meta"]
    if any(child["simulation_meta"].get("simulation_calculation_identity")
           != first_meta.get("simulation_calculation_identity") for child in child_manifests):
        raise ValueError("partitioned simulation calculations are mixed")
    identity = {
        "base_id": base_id,
        "schema_version": int(first_identity["schema_version"]),
        "simulation_logic_version": first_identity["simulation_logic_version"],
        "rs_scoring_version": first_identity["rs_scoring_version"],
        "universe_id": first_identity["universe_id"],
        "universe_count": len(codes),
        "membership_fingerprint": membership,
        "snapshot_scanned_at": snapshot_scanned_at,
        "source_identity_kind": "streaming_feature_source_v1",
        "source_identity_sha256": source_identity_sha256,
    }
    replay_rows = sum(int(row["simulation_meta"]["replay_row_count"]) for row in child_manifests)
    rs_rows = sum(int(row["simulation_meta"]["rs_component_row_count"]) for row in child_manifests)
    meta = {
        "simulation_calculation_identity": first_meta.get("simulation_calculation_identity"),
        "replay_input_window": first_meta.get("replay_input_window"),
        "replay_input_fingerprints": {
            code: value for child in child_manifests
            for code, value in child["simulation_meta"].get("replay_input_fingerprints", {}).items()
        },
        **{
            field: first_meta[field]
            for field in (
                "simulation_logic_version",
                "rs_scoring_version",
                "universe_id",
                "membership_mode",
                "selection_mode",
                "signal_price_cutoff",
                "execution_price_basis",
                "anomaly_history_mode",
                "anomaly_scoring_version",
                "simulation_filter_version",
            )
        },
        "base_id": base_id,
        "universe_count": len(codes),
        "membership_fingerprint": membership,
        "snapshot_scanned_at": snapshot_scanned_at,
        "raw_row_count": sum(int(row["simulation_meta"]["raw_row_count"]) for row in child_manifests),
        "raw_bullish_count": sum(int(row["simulation_meta"]["raw_bullish_count"]) for row in child_manifests),
        "included_row_count": sum(int(row["simulation_meta"]["included_row_count"]) for row in child_manifests),
        "included_bullish_count": sum(int(row["simulation_meta"]["included_bullish_count"]) for row in child_manifests),
        "excluded_row_count": sum(int(row["simulation_meta"]["excluded_row_count"]) for row in child_manifests),
        "excluded_bullish_count": sum(int(row["simulation_meta"]["excluded_bullish_count"]) for row in child_manifests),
        "anomaly_history_row_count": sum(int(row["simulation_meta"]["anomaly_history_row_count"]) for row in child_manifests),
        "replay_row_count": replay_rows,
        "rs_component_row_count": rs_rows,
        "rs_component_coverage_ratio": round(rs_rows / replay_rows, 6) if replay_rows else 0.0,
        "shadow_only": True,
        "point_in_time_membership": False,
        "orders_authorized": False,
    }
    return identity, meta


def build_partitioned_shortterm_feature_tape(
    *,
    shadow_payload: Mapping[str, Any],
    metadata_references: Sequence[Sequence[Mapping[str, Any]]],
    daily_cache_root: Path,
    destination: Path,
    selected_profile: Mapping[str, Any],
    snapshot_scanned_at: str | None = None,
    as_of_session: str | None = None,
    partition_limit: int = MAX_PARTITION_UNIVERSE_COUNT,
    block_session_count: int = DEFAULT_BLOCK_SESSION_COUNT,
    heavy_operation_lock_path: Path = DEFAULT_HEAVY_OPERATION_LOCK,
) -> dict[str, Any]:
    shadow_artifact_fingerprint = str(
        shadow_payload.get("artifact_fingerprint") or ""
    )
    shadow = verify_shadow_universe(shadow_payload)
    if (
        shadow.get("research_only") is not True
        or shadow.get("live_authority") is not False
        or shadow.get("activation_allowed") is not False
        or shadow.get("point_in_time_membership") is not False
    ):
        raise ValueError("partitioned feature-tape shadow authority is invalid")
    codes = _validated_codes(shadow.get("codes") or [])
    if int(shadow.get("actual_count") or 0) != len(codes):
        raise ValueError("partitioned feature-tape shadow count mismatch")
    rows = shadow.get("rows")
    if not isinstance(rows, list) or [str(row.get("code") or "") for row in rows] != codes:
        raise ValueError("partitioned feature-tape shadow rows mismatch")
    symbol_meta, metadata_audit = resolve_shadow_symbol_metadata(
        rows,
        metadata_references=metadata_references,
    )
    partitions = partition_symbol_metadata_by_group(
        symbol_meta,
        partition_limit=partition_limit,
    )
    cache_root = Path(daily_cache_root).resolve()
    if not cache_root.is_dir() or _is_reparse(cache_root):
        raise ValueError("partitioned feature-tape daily cache root is unsafe")
    observed_cache_codes = sorted(path.stem for path in cache_root.glob("*.pkl"))
    if observed_cache_codes != codes:
        raise ValueError("partitioned feature-tape daily cache inventory mismatch")
    source_selection_session = str(shadow.get("selection_session") or "")
    as_of = str(as_of_session or source_selection_session)
    if (
        not re.fullmatch(r"[0-9]{8}", source_selection_session)
        or not re.fullmatch(r"[0-9]{8}", as_of)
        or as_of < source_selection_session
    ):
        raise ValueError("partitioned feature-tape selection session is invalid")
    history_source = dict((shadow.get("sources") or {}).get("history") or {})
    snapshot_scanned_at = str(
        snapshot_scanned_at or history_source.get("fetched_at") or ""
    ).strip()
    if not snapshot_scanned_at:
        raise ValueError("partitioned feature-tape source timestamp is missing")
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    heavy_lock = _acquire_heavy_operation_lock(heavy_operation_lock_path)
    # Keep the staging segment short enough for Windows test/worktree paths while
    # retaining an unpredictable create-only name next to the final directory.
    staging = destination.with_name(f".t-{uuid.uuid4().hex[:8]}")
    try:
        _cleanup_orphan_staging_directories(destination)
        if destination.exists():
            raise ValueError("partitioned feature-tape destination must be create-only")
        if staging.exists():
            raise ValueError("partitioned feature-tape staging path already exists")
        staging.mkdir()
        partition_root = staging / "partitions"
        partition_root.mkdir()
        child_roots: list[Path] = []
        child_manifests: list[dict[str, Any]] = []
        daily_prefix_fingerprints: list[str] = []
        profile = dict(selected_profile)
        if not str(profile.get("profile_id") or ""):
            raise ValueError("partitioned feature-tape selected profile is invalid")
        for index, partition in enumerate(partitions):
            _progress(
                "partition_build",
                partition_index=index,
                partition_count=len(partitions),
                universe_count=len(partition),
            )
            snapshot_rows = [dict(row) for row in partition]
            partition_frames = {
                str(row["code"]): _read_daily_frame(
                    cache_root,
                    str(row["code"]),
                    as_of=as_of,
                )
                for row in partition
            }
            daily_prefix_fingerprints.append(
                _daily_prefix_fingerprint(
                    partition_frames,
                    through_session=as_of,
                )
            )
            score_cache_stats = {}
            base = build_shortterm_simulation_base(
                snapshot_rows=snapshot_rows,
                load_daily_df=lambda code, frames=partition_frames: frames[code],
                max_window="1y",
                anomaly_history_by_code=None,
                score_cache_stats=score_cache_stats,
            )
            _progress("daily_score_cache", partition_index=index, **score_cache_stats)
            _attach_shadow_meta(
                base,
                snapshot_scanned_at=snapshot_scanned_at,
                source_row_count=len(partition),
            )
            child_root = partition_root / f"part-{index:04d}"
            child_manifest = _write_and_verify_child_tape(
                base=base,
                child_root=child_root,
                block_session_count=block_session_count,
            )
            child_roots.append(child_root)
            child_manifests.append(child_manifest)
            _progress(
                "partition_verified",
                partition_index=index,
                partition_count=len(partitions),
                tape_id=child_manifest["tape_id"],
                replay_row_count=child_manifest["simulation_meta"]["replay_row_count"],
            )
            del base
            del partition_frames

        global_identity, global_meta = _global_contract(
            child_manifests=child_manifests,
            symbol_meta=symbol_meta,
            snapshot_scanned_at=snapshot_scanned_at,
            shadow_artifact_fingerprint=shadow_artifact_fingerprint,
        )
        global_tape_symbol_meta = sorted(
            (
                dict(row)
                for child_manifest in child_manifests
                for row in child_manifest["symbol_meta"]
            ),
            key=lambda row: str(row["code"]),
        )
        set_manifest = write_feature_tape_set_manifest(
            staging / "manifest.json",
            partition_roots=child_roots,
            global_base_identity=global_identity,
            global_simulation_meta=global_meta,
            global_symbol_meta=global_tape_symbol_meta,
        )
        validated_set = read_feature_tape_set_manifest(
            staging / "manifest.json",
            expected_set_id=str(set_manifest["set_id"]),
        )
        row_count = sum(1 for _ in iter_feature_tape_set_rows(staging / "manifest.json"))
        if row_count != int(validated_set["row_count"]):
            raise ValueError("partitioned feature-tape row verification mismatch")
        receipt: dict[str, Any] = {
            "schema_version": RECEIPT_SCHEMA_VERSION,
            "authority_contract": "research_only_runtime_disconnected",
            "research_only": True,
            "live_authority": False,
            "activation_allowed": False,
            "runtime_connected": False,
            "orders_authorized": False,
            "point_in_time_membership": False,
            "shadow_universe_artifact_fingerprint": shadow_artifact_fingerprint,
            "shadow_membership_fingerprint": shadow.get("membership_fingerprint"),
            "universe_count": len(codes),
            "partition_count": len(partitions),
            "partition_counts": [len(partition) for partition in partitions],
            "group_aligned_partitions": True,
            "metadata_audit": metadata_audit,
            "source_selection_session": source_selection_session,
            "daily_cache_as_of": as_of,
            "daily_score_calculation_identity": calculation_identity(),
            "simulation_calculation_identity": simulation_calculation_identity(),
            "daily_partition_prefix_fingerprints": daily_prefix_fingerprints,
            "set_id": set_manifest["set_id"],
            "set_manifest_sha256": _sha256((staging / "manifest.json").read_bytes()),
            "child_tape_ids": [manifest["tape_id"] for manifest in child_manifests],
            "selected_profile_id": profile["profile_id"],
            "selected_profile_sha256": _sha256(profile),
            "row_count": row_count,
        }
        receipt["receipt_id"] = _sha256(receipt)
        (staging / RECEIPT_FILENAME).write_bytes(_canonical_bytes(receipt) + b"\n")
        _progress(
            "set_verified",
            set_id=set_manifest["set_id"],
            universe_count=len(codes),
            partition_count=len(partitions),
            row_count=row_count,
        )
        if destination.exists():
            raise ValueError("partitioned feature-tape destination appeared during build")
        os.rename(staging, destination)
        return receipt
    except Exception:
        if staging.exists() and not staging.is_symlink():
            shutil.rmtree(staging)
        raise
    finally:
        _release_heavy_operation_lock(heavy_lock)


def increment_partitioned_shortterm_feature_tape(
    *,
    shadow_payload: Mapping[str, Any],
    metadata_references: Sequence[Sequence[Mapping[str, Any]]],
    daily_cache_root: Path,
    previous_tape_root: Path,
    destination: Path,
    selected_profile: Mapping[str, Any],
    new_session: str,
    snapshot_scanned_at: str,
    confirmed_unsealed_previous_set_id: str | None = None,
    confirmed_price_scales: Mapping[str, float] | None = None,
    allow_later_cache_sessions: bool = False,
    partition_limit: int = DEFAULT_AWS_PARTITION_UNIVERSE_COUNT,
    block_session_count: int = DEFAULT_BLOCK_SESSION_COUNT,
    heavy_operation_lock_path: Path = DEFAULT_HEAVY_OPERATION_LOCK,
    history_validation_only: bool = False,
) -> dict[str, Any]:
    if re.fullmatch(r"[0-9]{8}", str(new_session or "")) is None:
        raise ValueError("partitioned feature-tape incremental session is invalid")
    shadow_artifact_fingerprint = str(
        shadow_payload.get("artifact_fingerprint") or ""
    )
    shadow = verify_shadow_universe(shadow_payload)
    codes = _validated_codes(shadow.get("codes") or [])
    operator_confirmed_price_scales: dict[str, float] = {}
    for raw_code, raw_factor in dict(confirmed_price_scales or {}).items():
        code = str(raw_code).strip()
        try:
            factor = float(raw_factor)
        except (TypeError, ValueError) as exc:
            raise ValueError(
                "partitioned feature-tape price-scale confirmation is invalid"
            ) from exc
        if (
            code not in codes
            or not math.isfinite(factor)
            or factor <= 0.0
            or math.isclose(factor, 1.0)
        ):
            raise ValueError("partitioned feature-tape price-scale confirmation is invalid")
        operator_confirmed_price_scales[code] = factor
    used_operator_confirmations: dict[str, float] = {}
    rows = shadow.get("rows")
    if (
        shadow.get("research_only") is not True
        or shadow.get("live_authority") is not False
        or shadow.get("activation_allowed") is not False
        or shadow.get("point_in_time_membership") is not False
        or int(shadow.get("actual_count") or 0) != len(codes)
        or not isinstance(rows, list)
        or [str(row.get("code") or "") for row in rows] != codes
    ):
        raise ValueError("partitioned feature-tape incremental shadow is invalid")
    symbol_meta, metadata_audit = resolve_shadow_symbol_metadata(
        rows,
        metadata_references=metadata_references,
    )
    expected_partitions = partition_symbol_metadata_by_group(
        symbol_meta,
        partition_limit=partition_limit,
    )

    previous_root = Path(previous_tape_root).resolve()
    previous_set = read_feature_tape_set_manifest(previous_root / "manifest.json")
    previous_receipt = _load_json(previous_root / RECEIPT_FILENAME)
    previous_body = dict(previous_receipt)
    previous_receipt_id = str(previous_body.pop("receipt_id", ""))
    previous_set_id = str(previous_set.get("set_id") or "")
    previous_session = str(previous_body.get("daily_cache_as_of") or "")
    previous_schema = str(previous_body.get("schema_version") or "")
    if (
        previous_schema not in RECEIPT_SCHEMA_VERSIONS
        or _sha256(previous_body) != previous_receipt_id
        or previous_body.get("set_id") != previous_set_id
        or previous_body.get("shadow_universe_artifact_fingerprint")
        != shadow_artifact_fingerprint
        or previous_body.get("shadow_membership_fingerprint")
        != shadow.get("membership_fingerprint")
        or int(previous_body.get("universe_count") or 0) != len(codes)
        or previous_set.get("ordered_codes_sha256")
        != shadow.get("membership_fingerprint")
        or not previous_session
        or previous_session > new_session
        or (previous_session == new_session and not history_validation_only)
        or (history_validation_only and previous_session != new_session)
    ):
        raise ValueError("partitioned feature-tape incremental predecessor is invalid")
    previous_sessions = [str(value) for value in previous_set.get("sessions") or []]
    calculation_changed = (
        previous_body.get("daily_score_calculation_identity") != calculation_identity()
        or previous_body.get("simulation_calculation_identity") != simulation_calculation_identity()
    )
    historical_score_changed = False
    if not previous_sessions or previous_sessions[-1] != previous_session:
        raise ValueError("partitioned feature-tape incremental calendar is invalid")
    retained_limit = MAX_TAPE_SESSION_COUNT if history_validation_only else MAX_TAPE_SESSION_COUNT - 1
    retained_sessions = previous_sessions[-retained_limit:]
    sessions = retained_sessions if history_validation_only else [*retained_sessions, new_session]
    expected_partition_codes = [
        [str(row["code"]) for row in partition]
        for partition in expected_partitions
    ]
    previous_partition_rows = list(previous_set.get("partitions") or [])
    if len(previous_partition_rows) != len(expected_partition_codes):
        raise ValueError("partitioned feature-tape incremental partition count changed")
    previous_child_roots: list[Path] = []
    previous_child_manifests: list[dict[str, Any]] = []
    for index, descriptor in enumerate(previous_partition_rows):
        child_root = previous_root / str(descriptor.get("path") or "")
        child_manifest = read_feature_tape_manifest(child_root)
        if (
            child_manifest.get("codes") != expected_partition_codes[index]
            or descriptor.get("tape_id") != child_manifest.get("tape_id")
        ):
            raise ValueError("partitioned feature-tape incremental partition changed")
        previous_child_roots.append(child_root)
        previous_child_manifests.append(child_manifest)

    prior_prefixes = previous_body.get("daily_partition_prefix_fingerprints")
    has_sealed_predecessor = (
        isinstance(prior_prefixes, list)
        and len(prior_prefixes) == len(previous_child_roots)
        and all(
            isinstance(value, str)
            and len(value) == 64
            and all(character in "0123456789abcdef" for character in value)
            for value in prior_prefixes
        )
    )
    if not has_sealed_predecessor and str(
        confirmed_unsealed_previous_set_id or ""
    ) != previous_set_id:
        raise ValueError(
            "partitioned feature-tape predecessor source is unsealed; exact set confirmation is required"
        )

    cache_root = Path(daily_cache_root).resolve()
    observed_cache_codes = {path.stem for path in cache_root.glob("*.pkl")}
    if (
        not cache_root.is_dir()
        or _is_reparse(cache_root)
        or not set(codes).issubset(observed_cache_codes)
    ):
        raise ValueError("partitioned feature-tape incremental daily cache is invalid")
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    heavy_lock = _acquire_heavy_operation_lock(heavy_operation_lock_path)
    staging = destination.with_name(f".t-{uuid.uuid4().hex[:8]}")
    try:
        _cleanup_orphan_staging_directories(destination)
        if destination.exists():
            raise ValueError("partitioned feature-tape destination must be create-only")
        staging.mkdir()
        partition_root = staging / "partitions"
        partition_root.mkdir()
        snapshot_scanned_at = str(snapshot_scanned_at or "").strip()
        try:
            parsed_snapshot_scanned_at = datetime.fromisoformat(
                snapshot_scanned_at.replace("Z", "+00:00")
            )
        except ValueError as exc:
            raise ValueError(
                "partitioned feature-tape incremental scan timestamp is invalid"
            ) from exc
        if parsed_snapshot_scanned_at.tzinfo is None:
            raise ValueError(
                "partitioned feature-tape incremental scan timestamp is invalid"
            )
        child_roots: list[Path] = []
        child_manifests: list[dict[str, Any]] = []
        daily_prefix_fingerprints: list[str] = []
        prefix_drift_audits: list[dict[str, Any]] = []
        retained_session_set = set(retained_sessions)

        for index, (partition, previous_child_root, previous_manifest) in enumerate(
            zip(expected_partitions, previous_child_roots, previous_child_manifests)
        ):
            _progress(
                "partition_increment",
                partition_index=index,
                partition_count=len(expected_partitions),
                universe_count=len(partition),
                previous_session=previous_session,
                new_session=new_session,
            )
            partition_frames = {
                str(row["code"]): _read_daily_frame(
                    cache_root,
                    str(row["code"]),
                    as_of=new_session,
                    allow_later_sessions=allow_later_cache_sessions,
                )
                for row in partition
            }
            if any(
                len(frame) < 2
                or str(frame["date"].iloc[-1 if history_validation_only else -2]) != previous_session
                for frame in partition_frames.values()
            ):
                raise ValueError(
                    "partitioned feature-tape incremental source is not exactly one appended session"
                )
            previous_prefix = _daily_prefix_fingerprint(
                partition_frames,
                through_session=previous_session,
            )
            prefix_changed = bool(
                has_sealed_predecessor and previous_prefix != prior_prefixes[index]
            )
            current_prefix = _daily_prefix_fingerprint(
                partition_frames,
                through_session=new_session,
            )
            daily_prefix_fingerprints.append(current_prefix)

            latest_base = build_shortterm_simulation_base(
                snapshot_rows=[dict(row) for row in partition],
                load_daily_df=lambda code, frames=partition_frames: frames[code],
                max_window="1y",
                anomaly_history_by_code=None,
                target_sessions=(
                    set(retained_sessions) | {new_session}
                    if prefix_changed
                    else {new_session}
                ),
            )
            _attach_shadow_meta(
                latest_base,
                snapshot_scanned_at=snapshot_scanned_at,
                source_row_count=len(partition),
            )
            computed_rows = list(_iter_base_tape_rows(latest_base))
            computed_by_key = {(str(row["session"]), str(row["code"])): row for row in computed_rows}
            latest_rows = [
                row for row in computed_rows if str(row.get("session") or "") == new_session
            ]
            computed_anchor_rows = [
                row
                for row in computed_rows
                if str(row.get("session") or "") == previous_session
            ]
            if (
                len(latest_rows) != len(partition)
                or any(str(row.get("session") or "") != new_session for row in latest_rows)
                or (prefix_changed and len(computed_anchor_rows) != len(partition))
            ):
                raise ValueError("partitioned feature-tape incremental latest rows are incomplete")

            retained_count = 0
            retained_rs_count = 0
            previous_anchor_rows: list[dict[str, Any]] = []
            for row in iter_feature_tape_rows(
                previous_child_root,
                expected_base_identity=previous_manifest["base_identity"],
                expected_simulation_meta=previous_manifest["simulation_meta"],
                expected_tape_id=str(previous_manifest["tape_id"]),
            ):
                if str(row["session"]) not in retained_session_set:
                    continue
                retained_count += 1
                if prefix_changed:
                    updated = computed_by_key.get((str(row["session"]), str(row["code"])))
                    if updated is None or row.get("rs_score") != updated.get("rs_score"):
                        historical_score_changed = True
                if row.get("rs_gap") is not None and row.get("similarity") is not None:
                    retained_rs_count += 1
                if str(row.get("session") or "") == previous_session:
                    previous_anchor_rows.append(row)
            price_scales: dict[str, float] = {}
            volume_pattern_drift_codes: set[str] = set()
            drift_fields: set[str] = set()
            if prefix_changed:
                previous_anchor_by_code = {
                    str(row["code"]): row for row in previous_anchor_rows
                }
                computed_anchor_by_code = {
                    str(row["code"]): row for row in computed_anchor_rows
                }
                if (
                    set(previous_anchor_by_code) != set(expected_partition_codes[index])
                    or set(computed_anchor_by_code) != set(expected_partition_codes[index])
                ):
                    raise IncrementalTapeLineageIncompatibleError(
                        "partitioned feature-tape incremental boundary anchor is incomplete"
                    )
                for code in expected_partition_codes[index]:
                    previous_anchor = previous_anchor_by_code[code]
                    computed_anchor = computed_anchor_by_code[code]
                    changed_fields = {
                        field
                        for field in (*_REPLAY_FLOAT_FIELDS, *_REPLAY_TEXT_FIELDS)
                        if previous_anchor.get(field) != computed_anchor.get(field)
                    }
                    drift_fields.update(changed_fields)
                    changed_ohlc = changed_fields.intersection(_OHLC_FIELDS)
                    if not changed_ohlc:
                        disallowed = changed_fields.difference(
                            _POINT_IN_TIME_BOUNDARY_DRIFT_FIELDS
                        )
                        allowed_rs_rounding_drift = bool(disallowed) and disallowed.issubset(
                            {"rs_gap", "similarity"}
                        ) and all(
                            abs(
                                float(computed_anchor.get(field) or 0.0)
                                - float(previous_anchor.get(field) or 0.0)
                            )
                            <= 0.02
                            for field in disallowed
                        )
                        if _is_allowed_volume_pattern_drift(changed_fields):
                            volume_pattern_drift_codes.add(code)
                        elif allowed_rs_rounding_drift:
                            continue
                        elif disallowed:
                            raise IncrementalTapeLineageIncompatibleError(
                                "partitioned feature-tape incremental boundary changed"
                            )
                        continue
                    ratios: list[float] = []
                    for field in _OHLC_FIELDS:
                        previous_value = float(previous_anchor.get(field) or 0.0)
                        computed_value = float(computed_anchor.get(field) or 0.0)
                        if previous_value <= 0.0 or computed_value <= 0.0:
                            raise IncrementalTapeLineageIncompatibleError(
                                "partitioned feature-tape incremental price scale is invalid"
                            )
                        ratios.append(computed_value / previous_value)
                    factor = sum(ratios) / len(ratios)
                    if any(
                        not math.isclose(
                            value,
                            factor,
                            rel_tol=_CORPORATE_ACTION_SCALE_UNIFORM_REL_TOL,
                            abs_tol=1e-6,
                        )
                        for value in ratios
                    ):
                        raise IncrementalTapeLineageIncompatibleError(
                            "partitioned feature-tape incremental price scale is not uniform"
                        )
                    if factor <= 0.0 or math.isclose(factor, 1.0):
                        raise IncrementalTapeLineageIncompatibleError(
                            "partitioned feature-tape incremental price scale is invalid"
                        )
                    canonical_factor = next(
                        (
                            allowed
                            for allowed in _ALLOWED_CORPORATE_ACTION_PRICE_SCALES
                            if math.isclose(
                                factor,
                                allowed,
                                rel_tol=_CORPORATE_ACTION_SCALE_MATCH_REL_TOL,
                                abs_tol=1e-6,
                            )
                        ),
                        None,
                    )
                    if canonical_factor is None:
                        confirmed_factor = operator_confirmed_price_scales.get(code)
                        if confirmed_factor is None:
                            raise IncrementalTapeLineageIncompatibleError(
                                "partitioned feature-tape incremental price scale is not allowed: "
                                f"code={code} factor={factor:.8f}"
                            )
                        if not math.isclose(
                            factor,
                            confirmed_factor,
                            rel_tol=_OPERATOR_CONFIRMED_SCALE_MATCH_REL_TOL,
                            abs_tol=1e-8,
                        ):
                            raise ValueError(
                                "partitioned feature-tape price-scale confirmation does not match: "
                                f"code={code} confirmed={confirmed_factor:.12g} "
                                f"observed={factor:.12g}"
                            )
                        used_operator_confirmations[code] = confirmed_factor
                    if not _is_allowed_corporate_action_boundary_drift(changed_fields):
                        raise IncrementalTapeLineageIncompatibleError(
                            "partitioned feature-tape incremental scaled boundary changed: "
                            + ",".join(sorted(changed_fields))
                        )
                    price_scales[code] = factor

                history_validation_codes = set(price_scales).union(
                    volume_pattern_drift_codes
                )
                validated_history_row_counts = {
                    code: 0 for code in history_validation_codes
                }
                if history_validation_codes:
                    frame_rows_by_code = {
                        code: {
                            str(row.date): row
                            for row in partition_frames[code].itertuples(index=False)
                        }
                        for code in history_validation_codes
                    }
                    for previous_row in iter_feature_tape_rows(
                        previous_child_root,
                        expected_base_identity=previous_manifest["base_identity"],
                        expected_simulation_meta=previous_manifest["simulation_meta"],
                        expected_tape_id=str(previous_manifest["tape_id"]),
                    ):
                        code = str(previous_row["code"])
                        if (
                            code not in history_validation_codes
                            or str(previous_row["session"]) not in retained_session_set
                        ):
                            continue
                        factor = price_scales.get(code, 1.0)
                        source_row = frame_rows_by_code[code].get(
                            str(previous_row["session"])
                        )
                        if source_row is None:
                            raise IncrementalTapeLineageIncompatibleError(
                                "partitioned feature-tape incremental price scale history is incomplete"
                            )
                        for field in _OHLC_FIELDS:
                            expected_value = float(previous_row[field]) * factor
                            observed_value = float(getattr(source_row, field))
                            if not _is_scaled_history_price_match(
                                expected_value,
                                observed_value,
                            ):
                                raise IncrementalTapeLineageIncompatibleError(
                                    "partitioned feature-tape incremental price scale history changed"
                                )
                        validated_history_row_counts[code] += 1
                    missing_history_codes = _missing_history_validation_codes(
                        validated_history_row_counts
                    )
                    if missing_history_codes:
                        raise IncrementalTapeLineageIncompatibleError(
                            "partitioned feature-tape incremental history coverage is missing: "
                            + ",".join(missing_history_codes)
                        )
                    incomplete_history_codes = sorted(
                        code
                        for code, count in validated_history_row_counts.items()
                        if count != len(retained_sessions)
                    )
                    if incomplete_history_codes:
                        raise IncrementalTapeLineageIncompatibleError(
                            "partitioned feature-tape incremental history coverage is incomplete: "
                            + ",".join(incomplete_history_codes)
                        )
                prefix_drift_audits.append(
                    {
                        "partition_index": index,
                        "previous_prefix": str(prior_prefixes[index]),
                        "current_previous_prefix": previous_prefix,
                        "point_in_time_score_rows_preserved": True,
                        "corporate_action_prices_rebased": bool(price_scales),
                        "boundary_drift_fields": sorted(drift_fields),
                        "corporate_action_price_scales": {
                            code: price_scales[code] for code in sorted(price_scales)
                        },
                        "operator_confirmed_price_scales": {
                            code: used_operator_confirmations[code]
                            for code in sorted(price_scales)
                            if code in used_operator_confirmations
                        },
                        "volume_pattern_drift_codes": sorted(
                            volume_pattern_drift_codes
                        ),
                        "validated_history_row_counts": {
                            code: validated_history_row_counts[code]
                            for code in sorted(validated_history_row_counts)
                        },
                    }
                )
            latest_rs_count = sum(
                1
                for row in latest_rows
                if row.get("rs_gap") is not None and row.get("similarity") is not None
            )
            replay_row_count = retained_count + len(latest_rows)
            rs_component_row_count = retained_rs_count + latest_rs_count
            source_identity_sha256 = _sha256(
                {
                    "contract": "partitioned-feature-incremental-source-v1",
                    "previous_tape_id": previous_manifest["tape_id"],
                    "previous_session": previous_session,
                    "new_session": new_session,
                    "daily_prefix_fingerprint": current_prefix,
                    "prefix_drift_audit": (
                        prefix_drift_audits[-1]
                        if prefix_drift_audits
                        and prefix_drift_audits[-1]["partition_index"] == index
                        else None
                    ),
                }
            )
            base_id = _sha256(
                {
                    "contract": "partitioned-feature-incremental-base-v1",
                    "source_identity_sha256": source_identity_sha256,
                    "snapshot_scanned_at": snapshot_scanned_at,
                }
            )
            previous_identity = dict(previous_manifest["base_identity"])
            previous_identity.pop("canonical_payload_sha256", None)
            identity = {
                **previous_identity,
                "base_id": base_id,
                "snapshot_scanned_at": snapshot_scanned_at,
                "source_identity_kind": "streaming_feature_source_v1",
                "source_identity_sha256": source_identity_sha256,
            }
            simulation_meta = {
                **dict(previous_manifest["simulation_meta"]),
                **{key: latest_base["meta"][key] for key in (
                    "simulation_calculation_identity", "replay_input_window", "replay_input_fingerprints"
                )},
                "base_id": base_id,
                "snapshot_scanned_at": snapshot_scanned_at,
                "replay_row_count": replay_row_count,
                "rs_component_row_count": rs_component_row_count,
                "rs_component_coverage_ratio": round(
                    rs_component_row_count / replay_row_count,
                    6,
                ) if replay_row_count else 0.0,
            }

            def combined_rows() -> Iterable[dict[str, Any]]:
                for previous_row in iter_feature_tape_rows(
                    previous_child_root,
                    expected_base_identity=previous_manifest["base_identity"],
                    expected_simulation_meta=previous_manifest["simulation_meta"],
                    expected_tape_id=str(previous_manifest["tape_id"]),
                ):
                    if str(previous_row["session"]) in retained_session_set:
                        factor = price_scales.get(str(previous_row["code"]))
                        if factor is None:
                            yield previous_row
                            continue
                        rebased_row = dict(previous_row)
                        for field in _PRICE_SCALE_FIELDS:
                            value = rebased_row.get(field)
                            if value is not None:
                                rebased_row[field] = float(value) * factor
                        yield rebased_row
                yield from latest_rows

            if history_validation_only:
                continue
            child_root = partition_root / f"part-{index:04d}"
            child_manifest = write_feature_tape(
                child_root,
                base_identity=identity,
                simulation_meta=simulation_meta,
                codes=list(previous_manifest["codes"]),
                symbol_meta=latest_base["symbol_meta"],
                sessions=sessions,
                rows=combined_rows(),
                block_session_count=block_session_count,
            )
            child_roots.append(child_root)
            child_manifests.append(child_manifest)
            del latest_base
            del latest_rows
            del partition_frames

        if history_validation_only:
            shutil.rmtree(staging)
            return {"history_validated": True, "orders_authorized": False}

        # Complete every partition's price/history validation before a rebase
        # request can leave this function. An early exception could mask an
        # unsafe corporate-action correction in a later partition.
        if calculation_changed or historical_score_changed:
            raise IncrementalTapeLineageIncompatibleError(
                "daily/simulation calculation or historical scores changed; cached rebase required"
            )

        global_symbol_meta = sorted(
            (
                dict(row)
                for child_manifest in child_manifests
                for row in child_manifest["symbol_meta"]
            ),
            key=lambda row: str(row["code"]),
        )
        global_identity, global_meta = _global_contract(
            child_manifests=child_manifests,
            symbol_meta=global_symbol_meta,
            snapshot_scanned_at=snapshot_scanned_at,
            shadow_artifact_fingerprint=shadow_artifact_fingerprint,
        )
        set_manifest = write_feature_tape_set_manifest(
            staging / "manifest.json",
            partition_roots=child_roots,
            global_base_identity=global_identity,
            global_simulation_meta=global_meta,
            global_symbol_meta=global_symbol_meta,
        )
        validated_set = read_feature_tape_set_manifest(
            staging / "manifest.json",
            expected_set_id=str(set_manifest["set_id"]),
        )
        profile = dict(selected_profile)
        if not str(profile.get("profile_id") or ""):
            raise ValueError("partitioned feature-tape selected profile is invalid")
        if set(used_operator_confirmations) != set(operator_confirmed_price_scales):
            raise ValueError(
                "partitioned feature-tape price-scale confirmation was not used"
            )
        receipt: dict[str, Any] = {
            "schema_version": INCREMENTAL_RECEIPT_SCHEMA_VERSION,
            "authority_contract": "research_only_runtime_disconnected",
            "research_only": True,
            "live_authority": False,
            "activation_allowed": False,
            "runtime_connected": False,
            "orders_authorized": False,
            "point_in_time_membership": False,
            "build_mode": "append_one_session_reencode_v2",
            "previous_set_id": previous_set_id,
            "previous_build_receipt_id": previous_receipt_id,
            "previous_session": previous_session,
            "previous_source_lineage_verified": has_sealed_predecessor,
            "operator_confirmed_unsealed_previous": not has_sealed_predecessor,
            "shadow_universe_artifact_fingerprint": shadow_artifact_fingerprint,
            "shadow_membership_fingerprint": shadow.get("membership_fingerprint"),
            "universe_count": len(codes),
            "partition_count": len(expected_partitions),
            "partition_counts": [len(partition) for partition in expected_partitions],
            "group_aligned_partitions": True,
            "metadata_audit": metadata_audit,
            "daily_cache_as_of": new_session,
            "daily_score_calculation_identity": calculation_identity(),
            "simulation_calculation_identity": simulation_calculation_identity(),
            "daily_partition_prefix_fingerprints": daily_prefix_fingerprints,
            "daily_prefix_drift_audits": prefix_drift_audits,
            "operator_confirmed_price_scales": {
                code: operator_confirmed_price_scales[code]
                for code in sorted(operator_confirmed_price_scales)
            },
            "set_id": set_manifest["set_id"],
            "set_manifest_sha256": _sha256((staging / "manifest.json").read_bytes()),
            "child_tape_ids": [manifest["tape_id"] for manifest in child_manifests],
            "selected_profile_id": profile["profile_id"],
            "selected_profile_sha256": _sha256(profile),
            "row_count": int(validated_set["row_count"]),
        }
        receipt["receipt_id"] = _sha256(receipt)
        (staging / RECEIPT_FILENAME).write_bytes(_canonical_bytes(receipt) + b"\n")
        if destination.exists():
            raise ValueError("partitioned feature-tape destination appeared during increment")
        os.rename(staging, destination)
        return receipt
    except Exception:
        if staging.exists() and not staging.is_symlink():
            shutil.rmtree(staging)
        raise
    finally:
        _release_heavy_operation_lock(heavy_lock)


def adopt_unsealed_partitioned_shortterm_feature_tape_source(
    *,
    shadow_payload: Mapping[str, Any],
    metadata_references: Sequence[Sequence[Mapping[str, Any]]],
    daily_cache_root: Path,
    previous_tape_root: Path,
    destination: Path,
    selected_profile: Mapping[str, Any],
    confirmed_unsealed_previous_set_id: str,
    partition_limit: int = DEFAULT_AWS_PARTITION_UNIVERSE_COUNT,
    heavy_operation_lock_path: Path = DEFAULT_HEAVY_OPERATION_LOCK,
) -> dict[str, Any]:
    """Seal one legacy full generation without recomputing its feature rows.

    This is an explicit, one-time migration.  The existing immutable tape files
    are hard-linked into a new generation while the current daily OHLCV prefix
    is fingerprinted per partition.  Subsequent unattended increments can then
    prove that history did not change.
    """

    shadow_artifact_fingerprint = str(
        shadow_payload.get("artifact_fingerprint") or ""
    )
    shadow = verify_shadow_universe(shadow_payload)
    codes = _validated_codes(shadow.get("codes") or [])
    rows = shadow.get("rows")
    if (
        shadow.get("research_only") is not True
        or shadow.get("live_authority") is not False
        or shadow.get("activation_allowed") is not False
        or shadow.get("point_in_time_membership") is not False
        or int(shadow.get("actual_count") or 0) != len(codes)
        or not isinstance(rows, list)
        or [str(row.get("code") or "") for row in rows] != codes
    ):
        raise ValueError("partitioned feature-tape source adoption shadow is invalid")
    symbol_meta, metadata_audit = resolve_shadow_symbol_metadata(
        rows,
        metadata_references=metadata_references,
    )
    expected_partitions = partition_symbol_metadata_by_group(
        symbol_meta,
        partition_limit=partition_limit,
    )

    previous_root = Path(previous_tape_root).resolve()
    previous_set = read_feature_tape_set_manifest(previous_root / "manifest.json")
    previous_receipt = _load_json(previous_root / RECEIPT_FILENAME)
    previous_body = dict(previous_receipt)
    previous_receipt_id = str(previous_body.pop("receipt_id", ""))
    previous_set_id = str(previous_set.get("set_id") or "")
    previous_session = str(previous_body.get("daily_cache_as_of") or "")
    if (
        previous_body.get("schema_version") not in RECEIPT_SCHEMA_VERSIONS
        or _sha256(previous_body) != previous_receipt_id
        or previous_body.get("set_id") != previous_set_id
        or previous_body.get("shadow_universe_artifact_fingerprint")
        != shadow_artifact_fingerprint
        or previous_body.get("shadow_membership_fingerprint")
        != shadow.get("membership_fingerprint")
        or int(previous_body.get("universe_count") or 0) != len(codes)
        or previous_set.get("ordered_codes_sha256")
        != shadow.get("membership_fingerprint")
        or str(confirmed_unsealed_previous_set_id or "") != previous_set_id
        or not re.fullmatch(r"[0-9]{8}", previous_session)
    ):
        raise ValueError("partitioned feature-tape source adoption predecessor is invalid")
    prior_prefixes = previous_body.get("daily_partition_prefix_fingerprints")
    if isinstance(prior_prefixes, list) and prior_prefixes:
        raise ValueError("partitioned feature-tape source is already sealed")
    expected_partition_codes = [
        [str(row["code"]) for row in partition]
        for partition in expected_partitions
    ]
    previous_partition_rows = list(previous_set.get("partitions") or [])
    if len(previous_partition_rows) != len(expected_partition_codes):
        raise ValueError("partitioned feature-tape source adoption partition count changed")
    for index, descriptor in enumerate(previous_partition_rows):
        child_root = previous_root / str(descriptor.get("path") or "")
        child_manifest = read_feature_tape_manifest(child_root)
        if (
            child_manifest.get("codes") != expected_partition_codes[index]
            or descriptor.get("tape_id") != child_manifest.get("tape_id")
        ):
            raise ValueError("partitioned feature-tape source adoption partition changed")

    cache_root = Path(daily_cache_root).resolve()
    observed_cache_codes = {path.stem for path in cache_root.glob("*.pkl")}
    if (
        not cache_root.is_dir()
        or _is_reparse(cache_root)
        or not set(codes).issubset(observed_cache_codes)
    ):
        raise ValueError("partitioned feature-tape source adoption daily cache is invalid")
    profile = dict(selected_profile)
    if not str(profile.get("profile_id") or ""):
        raise ValueError("partitioned feature-tape source adoption profile is invalid")
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    heavy_lock = _acquire_heavy_operation_lock(heavy_operation_lock_path)
    staging = destination.with_name(f".t-{uuid.uuid4().hex[:8]}")
    try:
        _cleanup_orphan_staging_directories(destination)
        if destination.exists():
            raise ValueError("partitioned feature-tape adoption destination must be create-only")
        daily_prefix_fingerprints: list[str] = []
        for partition in expected_partitions:
            frames = {
                str(row["code"]): _read_daily_frame(
                    cache_root,
                    str(row["code"]),
                    as_of=previous_session,
                )
                for row in partition
            }
            daily_prefix_fingerprints.append(
                _daily_prefix_fingerprint(
                    frames,
                    through_session=previous_session,
                )
            )
            del frames
        shutil.copytree(previous_root, staging, copy_function=os.link)
        adopted_manifest_path = staging / "manifest.json"
        adopted_receipt_path = staging / RECEIPT_FILENAME
        adopted_manifest_path.unlink()
        adopted_receipt_path.unlink()
        snapshot_scanned_at = str(
            previous_set["global_base_identity"].get("snapshot_scanned_at") or ""
        )
        source_identity_sha256 = _sha256(
            {
                "contract": "partitioned-feature-source-seal-adoption-v1",
                "previous_set_id": previous_set_id,
                "previous_build_receipt_id": previous_receipt_id,
                "daily_partition_prefix_fingerprints": daily_prefix_fingerprints,
            }
        )
        base_id = _sha256(
            {
                "contract": "partitioned-feature-source-seal-base-v1",
                "source_identity_sha256": source_identity_sha256,
                "snapshot_scanned_at": snapshot_scanned_at,
            }
        )
        global_identity = {
            **dict(previous_set["global_base_identity"]),
            "base_id": base_id,
            "snapshot_scanned_at": snapshot_scanned_at,
            "source_identity_kind": "streaming_feature_source_v1",
            "source_identity_sha256": source_identity_sha256,
        }
        global_meta = {
            **dict(previous_set["global_simulation_meta"]),
            "base_id": base_id,
            "snapshot_scanned_at": snapshot_scanned_at,
        }
        adopted_manifest = write_feature_tape_set_manifest(
            adopted_manifest_path,
            partition_roots=[
                staging / str(descriptor["path"])
                for descriptor in previous_partition_rows
            ],
            global_base_identity=global_identity,
            global_simulation_meta=global_meta,
            global_symbol_meta=list(previous_set["global_symbol_meta"]),
        )
        receipt = {
            **previous_body,
            "schema_version": INCREMENTAL_RECEIPT_SCHEMA_VERSION,
            "build_mode": "seal_existing_generation_source_v1",
            "previous_set_id": previous_set_id,
            "previous_build_receipt_id": previous_receipt_id,
            "previous_session": previous_session,
            "previous_source_lineage_verified": False,
            "operator_confirmed_unsealed_previous": True,
            "metadata_audit": metadata_audit,
            "daily_partition_prefix_fingerprints": daily_prefix_fingerprints,
            "set_id": adopted_manifest["set_id"],
            "set_manifest_sha256": _sha256(adopted_manifest_path.read_bytes()),
            "selected_profile_id": profile["profile_id"],
            "selected_profile_sha256": _sha256(profile),
        }
        receipt["receipt_id"] = _sha256(receipt)
        adopted_receipt_path.write_bytes(_canonical_bytes(receipt) + b"\n")
        validated_set = read_feature_tape_set_manifest(
            staging / "manifest.json",
            expected_set_id=str(adopted_manifest["set_id"]),
        )
        if int(validated_set.get("row_count") or 0) != int(receipt.get("row_count") or 0):
            raise ValueError("partitioned feature-tape source adoption row count changed")
        if destination.exists():
            raise ValueError("partitioned feature-tape adoption destination appeared")
        os.rename(staging, destination)
        return receipt
    except Exception:
        if staging.exists() and not staging.is_symlink():
            shutil.rmtree(staging)
        raise
    finally:
        _release_heavy_operation_lock(heavy_lock)


def _load_json(path: Path) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def _rows(payload: Any) -> list[dict[str, Any]]:
    rows = payload.get("rows") if isinstance(payload, Mapping) else payload
    if not isinstance(rows, list) or any(not isinstance(row, Mapping) for row in rows):
        raise ValueError("partitioned feature-tape metadata reference is invalid")
    return [dict(row) for row in rows]


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--shadow-universe", type=Path, required=True)
    parser.add_argument("--metadata-reference", type=Path, action="append", required=True)
    parser.add_argument("--daily-cache-root", type=Path, required=True)
    parser.add_argument("--destination", type=Path, required=True)
    parser.add_argument(
        "--partition-limit",
        type=int,
        default=DEFAULT_AWS_PARTITION_UNIVERSE_COUNT,
    )
    parser.add_argument("--block-session-count", type=int, default=DEFAULT_BLOCK_SESSION_COUNT)
    parser.add_argument("--heavy-operation-lock", type=Path, default=DEFAULT_HEAVY_OPERATION_LOCK)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    shadow = _load_json(args.shadow_universe)
    references = [_rows(_load_json(path)) for path in args.metadata_reference]
    profile = build_default_shortterm_profile(load_premarket_parameter_config())
    receipt = build_partitioned_shortterm_feature_tape(
        shadow_payload=shadow,
        metadata_references=references,
        daily_cache_root=args.daily_cache_root,
        destination=args.destination,
        selected_profile=profile,
        partition_limit=args.partition_limit,
        block_session_count=args.block_session_count,
        heavy_operation_lock_path=args.heavy_operation_lock,
    )
    print(json.dumps(receipt, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = [
    "RECEIPT_FILENAME",
    "RECEIPT_SCHEMA_VERSION",
    "INCREMENTAL_RECEIPT_SCHEMA_VERSION",
    "RECEIPT_SCHEMA_VERSIONS",
    "DEFAULT_AWS_PARTITION_UNIVERSE_COUNT",
    "DEFAULT_HEAVY_OPERATION_LOCK",
    "build_partitioned_shortterm_feature_tape",
    "increment_partitioned_shortterm_feature_tape",
    "adopt_unsealed_partitioned_shortterm_feature_tape_source",
    "partition_symbol_metadata_by_group",
    "resolve_shadow_symbol_metadata",
]
