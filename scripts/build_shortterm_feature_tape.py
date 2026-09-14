#!/usr/bin/env python3
"""Build a sealed research-only feature tape from one canonical public base."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import shutil
import sys
import uuid
from collections import defaultdict
from pathlib import Path
from typing import Any, Iterable, Mapping

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from domains.recommendation.shortterm_feature_tape import (  # noqa: E402
    ANOMALY_RAW_COLUMNS,
    ANOMALY_VALUE_SCHEMA_VERSION,
    DEFAULT_BLOCK_SESSION_COUNT,
    LEGACY_ANOMALY_RAW_COLUMNS,
    LEGACY_SCHEMA_VERSION,
    SCHEMA_VERSION as FEATURE_TAPE_SCHEMA_VERSION,
    iter_feature_tape_rows,
    read_feature_tape_manifest,
    write_feature_tape,
)
from domains.recommendation.simulation_service import (  # noqa: E402
    validate_shortterm_simulation_base_identity,
)
from domains.strategy_parameters.evaluation_harness import (  # noqa: E402
    evaluate_shortterm_public_base_profile,
)


RECEIPT_SCHEMA_VERSION = "shortterm-feature-tape-build-receipt-v1"
RECEIPT_FILENAME = "build-receipt.json"
MAX_PUBLIC_CONVERTER_UNIVERSE_COUNT = 1_000
MAX_SOURCE_BYTES = 256 * 1024 * 1024
MAX_RECEIPT_BYTES = 256 * 1024
PROFILE_WINDOW_CHOICES = (21, 63, 126, 252)

REPLAY_FLOAT_FIELDS = (
    "open",
    "high",
    "low",
    "close",
    "total_score",
    "pattern_score",
    "rs_score",
    "lead_lag_score",
    "rs_gap",
    "similarity",
    "quality_score",
    "atr",
    "gap20",
    "gap60",
    "vol_ratio",
    "stop_loss",
    "target_1",
)
LEGACY_REPLAY_TEXT_FIELDS = ("trade_setup", "trade_side")
REPLAY_TEXT_FIELDS = (*LEGACY_REPLAY_TEXT_FIELDS, "lead_lag_status")
LEGACY_ANOMALY_FIELDS = LEGACY_ANOMALY_RAW_COLUMNS
ANOMALY_FIELDS = ANOMALY_RAW_COLUMNS


def _tape_projection_contract(schema_version: str) -> str:
    if schema_version == LEGACY_SCHEMA_VERSION:
        return "shortterm-feature-tape-semantic-projection-v1"
    if schema_version == ANOMALY_VALUE_SCHEMA_VERSION:
        return "shortterm-feature-tape-semantic-projection-v2"
    if schema_version == FEATURE_TAPE_SCHEMA_VERSION:
        return "shortterm-feature-tape-semantic-projection-v3"
    raise ValueError("feature-tape projection schema is unsupported")


def _anomaly_fields_for_tape_schema(schema_version: str) -> tuple[str, ...]:
    if schema_version == LEGACY_SCHEMA_VERSION:
        return LEGACY_ANOMALY_FIELDS
    if schema_version in {
        ANOMALY_VALUE_SCHEMA_VERSION,
        FEATURE_TAPE_SCHEMA_VERSION,
    }:
        return ANOMALY_FIELDS
    raise ValueError("feature-tape projection schema is unsupported")


def _replay_text_fields_for_tape_schema(schema_version: str) -> tuple[str, ...]:
    if schema_version in {LEGACY_SCHEMA_VERSION, ANOMALY_VALUE_SCHEMA_VERSION}:
        return LEGACY_REPLAY_TEXT_FIELDS
    if schema_version == FEATURE_TAPE_SCHEMA_VERSION:
        return REPLAY_TEXT_FIELDS
    raise ValueError("feature-tape projection schema is unsupported")


def _canonical_bytes(value: Any) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def _sha256(value: Any) -> str:
    digest = hashlib.sha256()
    encoder = json.JSONEncoder(
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )
    for chunk in encoder.iterencode(value):
        digest.update(chunk.encode("utf-8"))
    return digest.hexdigest()


def _read_json(path: Path, *, byte_cap: int) -> dict[str, Any]:
    path = Path(path)
    if not path.is_file() or path.is_symlink():
        raise ValueError(f"sealed JSON input is missing or symbolic: {path}")
    if path.stat().st_size < 2 or path.stat().st_size > byte_cap:
        raise ValueError(f"sealed JSON input exceeds its byte contract: {path}")
    try:
        if path.suffix.lower() == ".gz":
            with gzip.open(path, "rb") as source:
                raw = source.read(byte_cap + 1)
            if len(raw) > byte_cap:
                raise ValueError(
                    f"sealed JSON input exceeds its decompressed byte contract: {path}"
                )
            text = raw.decode("utf-8-sig")
        else:
            text = path.read_text(encoding="utf-8-sig")
        payload = json.loads(text)
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"sealed JSON input is invalid: {path}") from exc
    if not isinstance(payload, dict):
        raise ValueError(f"sealed JSON input must be an object: {path}")
    return payload


def _semantic_anomaly_status(raw: Mapping[str, Any]) -> str:
    status = str(raw.get("availability_status") or "derived_unverified")
    if status in {"derived_unverified", "derived_unverified_scored"}:
        return "derived_unverified"
    if status == "point_in_time_verified":
        return status
    raise ValueError("public base anomaly availability status is unsupported")


def _extract_source(
    base_payload: Mapping[str, Any],
    *,
    anomaly_fields: tuple[str, ...] = ANOMALY_FIELDS,
    replay_text_fields: tuple[str, ...] = REPLAY_TEXT_FIELDS,
) -> tuple[
    list[str],
    list[dict[str, Any]],
    list[str],
    list[dict[str, Any]],
    dict[str, int],
]:
    raw_symbols = base_payload.get("symbol_meta")
    raw_replays = base_payload.get("replays")
    raw_anomaly = base_payload.get("anomaly_history")
    if not isinstance(raw_symbols, list) or not isinstance(raw_replays, list):
        raise ValueError("public base replay sections are invalid")
    if not isinstance(raw_anomaly, list):
        raise ValueError("public base anomaly section is invalid")

    symbols = [dict(row) for row in raw_symbols if isinstance(row, Mapping)]
    for symbol in symbols:
        symbol["rs_group_key"] = str(
            symbol.get("rs_group_key") or symbol.get("group_key") or "other"
        ).strip()
    codes = [str(row.get("code") or "") for row in symbols]
    if len(symbols) != len(raw_symbols) or codes != sorted(set(codes)):
        raise ValueError("public base symbols must retain canonical code order")
    if len(codes) > MAX_PUBLIC_CONVERTER_UNIVERSE_COUNT:
        raise ValueError("public feature-tape converter accepts at most 1000 symbols")

    anomaly_by_key: dict[tuple[str, str], dict[str, Any]] = {}
    for group in raw_anomaly:
        if not isinstance(group, Mapping) or not isinstance(group.get("rows"), list):
            raise ValueError("public base anomaly group is invalid")
        code = str(group.get("code") or "")
        for raw in group["rows"]:
            if not isinstance(raw, Mapping):
                raise ValueError("public base anomaly row is invalid")
            date = str(raw.get("date") or "")
            key = (date, code)
            if key in anomaly_by_key:
                raise ValueError("public base anomaly rows must be unique")
            values = {field: raw.get(field) for field in anomaly_fields}
            status = _semantic_anomaly_status(raw)
            if status == "derived_unverified" and all(
                value is None for value in values.values()
            ):
                raise ValueError("derived public anomaly row has no scoring values")
            anomaly_by_key[key] = {
                **values,
                "anomaly_availability_status": status,
            }

    tape_rows: list[dict[str, Any]] = []
    replay_keys: set[tuple[str, str]] = set()
    for expected_code, group in zip(codes, raw_replays):
        if (
            not isinstance(group, Mapping)
            or str(group.get("code") or "") != expected_code
            or not isinstance(group.get("rows"), list)
        ):
            raise ValueError("public base replay membership/order is invalid")
        for raw in group["rows"]:
            if not isinstance(raw, Mapping):
                raise ValueError("public base replay row is invalid")
            date = str(raw.get("date") or "")
            key = (date, expected_code)
            if key in replay_keys:
                raise ValueError("public base replay rows must be unique")
            replay_keys.add(key)
            anomaly = anomaly_by_key.get(key)
            tape_rows.append(
                {
                    "session": date,
                    "code": expected_code,
                    **{field: raw.get(field) for field in REPLAY_FLOAT_FIELDS},
                    **{field: raw.get(field) for field in replay_text_fields},
                    **(
                        anomaly
                        if anomaly is not None
                        else {
                            **{field: None for field in anomaly_fields},
                            "anomaly_availability_status": "unavailable",
                        }
                    ),
                }
            )
    orphaned = set(anomaly_by_key) - replay_keys
    tape_rows.sort(key=lambda row: (str(row["session"]), str(row["code"])))
    sessions = sorted({str(row["session"]) for row in tape_rows})
    return (
        codes,
        symbols,
        sessions,
        tape_rows,
        {
            "source_anomaly_row_count": len(anomaly_by_key),
            "joined_anomaly_row_count": len(set(anomaly_by_key) & replay_keys),
            "non_scoring_orphan_anomaly_row_count": len(orphaned),
        },
    )


def _projection_from_base(
    base_payload: Mapping[str, Any],
    *,
    tape_schema_version: str = FEATURE_TAPE_SCHEMA_VERSION,
) -> tuple[dict[str, Any], dict[str, int]]:
    anomaly_fields = _anomaly_fields_for_tape_schema(tape_schema_version)
    replay_text_fields = _replay_text_fields_for_tape_schema(tape_schema_version)
    codes, symbols, sessions, tape_rows, anomaly_join_audit = _extract_source(
        base_payload,
        anomaly_fields=anomaly_fields,
        replay_text_fields=replay_text_fields,
    )
    return {
        "schema_version": _tape_projection_contract(tape_schema_version),
        "simulation_meta": dict(base_payload["meta"]),
        "codes": codes,
        "symbol_meta": symbols,
        "sessions": sessions,
        "rows": tape_rows,
    }, anomaly_join_audit


def _projection_from_tape_rows(
    *,
    manifest: Mapping[str, Any],
    rows: Iterable[Mapping[str, Any]],
) -> dict[str, Any]:
    return {
        "schema_version": _tape_projection_contract(
            str(manifest.get("schema_version") or "")
        ),
        "simulation_meta": dict(manifest["simulation_meta"]),
        "codes": list(manifest["codes"]),
        "symbol_meta": [dict(row) for row in manifest["symbol_meta"]],
        "sessions": list(manifest["sessions"]),
        "rows": [dict(row) for row in rows],
    }


def reconstruct_shortterm_public_base(
    source: Path,
    *,
    expected_base_identity: Mapping[str, Any],
    expected_simulation_meta: Mapping[str, Any],
    expected_tape_id: str,
) -> dict[str, Any]:
    manifest = read_feature_tape_manifest(
        source,
        expected_base_identity=expected_base_identity,
        expected_simulation_meta=expected_simulation_meta,
        expected_tape_id=expected_tape_id,
    )
    anomaly_fields = _anomaly_fields_for_tape_schema(
        str(manifest.get("schema_version") or "")
    )
    replay_text_fields = _replay_text_fields_for_tape_schema(
        str(manifest.get("schema_version") or "")
    )
    rows_by_code: dict[str, list[dict[str, Any]]] = defaultdict(list)
    anomaly_by_code: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for raw in iter_feature_tape_rows(
        source,
        expected_base_identity=expected_base_identity,
        expected_simulation_meta=expected_simulation_meta,
        expected_tape_id=expected_tape_id,
    ):
        row = dict(raw)
        code = str(row.pop("code"))
        date = str(row.pop("session"))
        anomaly_status = str(row.pop("anomaly_availability_status"))
        anomaly_values = {field: row.pop(field) for field in anomaly_fields}
        rows_by_code[code].append(
            {
                "date": date,
                "close": row["close"],
                "open": row["open"],
                "high": row["high"],
                "low": row["low"],
                "trade_setup": row["trade_setup"],
                "trade_side": row["trade_side"],
                **{
                    field: row[field]
                    for field in replay_text_fields
                    if field not in {"trade_setup", "trade_side"}
                },
                "total_score": row["total_score"],
                "pattern_score": row["pattern_score"],
                **{
                    field: row[field]
                    for field in REPLAY_FLOAT_FIELDS
                    if field
                    not in {
                        "close",
                        "open",
                        "high",
                        "low",
                        "total_score",
                        "pattern_score",
                    }
                },
            }
        )
        if anomaly_status != "unavailable":
            anomaly_by_code[code].append(
                {
                    "date": date,
                    **anomaly_values,
                    "availability_status": anomaly_status,
                }
            )
    identity = dict(expected_base_identity)
    base_id = str(identity["base_id"])
    codes = list(manifest["codes"])
    symbol_by_code = {row["code"]: row for row in manifest["symbol_meta"]}
    anomaly_history = [
        {"code": code, "rows": anomaly_by_code[code]}
        for code in codes
        if anomaly_by_code.get(code)
    ]
    return {
        "schema_version": int(identity["schema_version"]),
        "base_id": base_id,
        "max_window": "1y",
        "symbol_meta": [dict(symbol_by_code[code]) for code in codes],
        "replays": [
            {
                "code": code,
                "name": str(symbol_by_code[code]["name"]),
                "rows": rows_by_code[code],
            }
            for code in codes
        ],
        "anomaly_history": anomaly_history,
        "meta": dict(manifest["simulation_meta"]),
    }


def _receipt_body(receipt: Mapping[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in receipt.items() if key != "receipt_id"}


def _verify_with_validated_source(
    source: Path,
    *,
    base_payload: dict[str, Any],
    expected_base_identity: Mapping[str, Any],
    expected_tape_id: str,
    selected_profile: dict[str, Any],
    profile_window_sessions: int,
) -> dict[str, Any]:
    manifest = read_feature_tape_manifest(
        source,
        expected_base_identity=expected_base_identity,
        expected_simulation_meta=base_payload["meta"],
        expected_tape_id=expected_tape_id,
    )
    receipt = _read_json(Path(source) / RECEIPT_FILENAME, byte_cap=MAX_RECEIPT_BYTES)
    receipt_id = str(receipt.get("receipt_id") or "")
    if receipt_id != _sha256(_receipt_body(receipt)):
        raise ValueError("feature-tape build receipt identity mismatch")
    profile_id = str(selected_profile.get("profile_id") or "").strip()
    if (
        receipt.get("schema_version") != RECEIPT_SCHEMA_VERSION
        or receipt.get("base_identity") != dict(expected_base_identity)
        or receipt.get("tape_id") != expected_tape_id
        or receipt.get("tape_id") != manifest["tape_id"]
        or receipt.get("research_only") is not True
        or receipt.get("live_authority") is not False
        or receipt.get("activation_allowed") is not False
        or receipt.get("runtime_connected") is not False
        or receipt.get("tape_manifest_sha256")
        != hashlib.sha256((Path(source) / "manifest.json").read_bytes()).hexdigest()
        or receipt.get("selected_profile_id") != profile_id
        or receipt.get("selected_profile_sha256") != _sha256(selected_profile)
        or receipt.get("profile_window_sessions") != profile_window_sessions
    ):
        raise ValueError("feature-tape build receipt contract mismatch")
    # Fully consuming this iterator verifies every compressed/raw block hash,
    # row ordering, symbol index, and complete code/session coverage.
    decoded_rows = list(
        iter_feature_tape_rows(
            source,
            expected_base_identity=expected_base_identity,
            expected_simulation_meta=base_payload["meta"],
            expected_tape_id=expected_tape_id,
        )
    )
    source_projection, anomaly_join_audit = _projection_from_base(
        base_payload,
        tape_schema_version=str(manifest.get("schema_version") or ""),
    )
    tape_projection = _projection_from_tape_rows(
        manifest=manifest,
        rows=decoded_rows,
    )
    source_projection_sha256 = _sha256(source_projection)
    tape_projection_sha256 = _sha256(tape_projection)
    decoded_row_count = len(decoded_rows)
    if source_projection != tape_projection:
        raise ValueError("feature-tape verified row projection parity mismatch")
    del source_projection, tape_projection, decoded_rows
    reconstructed = reconstruct_shortterm_public_base(
        source,
        expected_base_identity=expected_base_identity,
        expected_simulation_meta=base_payload["meta"],
        expected_tape_id=expected_tape_id,
    )
    source_result = evaluate_shortterm_public_base_profile(
        base_payload,
        selected_profile,
        window_sessions=profile_window_sessions,
    )
    tape_result = evaluate_shortterm_public_base_profile(
        reconstructed,
        selected_profile,
        window_sessions=profile_window_sessions,
    )
    if source_result != tape_result:
        raise ValueError("feature-tape verified selected profile parity mismatch")
    expected_parity = {
        "row_projection_contract": _tape_projection_contract(
            str(manifest.get("schema_version") or "")
        ),
        "row_count": decoded_row_count,
        "source_projection_sha256": source_projection_sha256,
        "tape_projection_sha256": tape_projection_sha256,
        "row_projection_match": True,
        "selected_profile_result_sha256": _sha256(source_result),
        "selected_profile_match": True,
    }
    expected_anomaly_audit = {
        **anomaly_join_audit,
        "orphan_policy": "excluded_when_no_same_symbol_session_replay_row",
        "scoring_semantics_changed": False,
    }
    if (
        receipt.get("parity") != expected_parity
        or receipt.get("anomaly_join_audit") != expected_anomaly_audit
    ):
        raise ValueError("feature-tape receipt parity evidence mismatch")
    return receipt


def verify_shortterm_feature_tape_build(
    source: Path,
    *,
    base_payload: dict[str, Any],
    expected_base_identity: Mapping[str, Any],
    expected_tape_id: str,
    selected_profile: dict[str, Any],
    profile_window_sessions: int,
) -> dict[str, Any]:
    if profile_window_sessions not in PROFILE_WINDOW_CHOICES:
        raise ValueError("profile_window_sessions must be 21, 63, 126, or 252")
    validated_identity = validate_shortterm_simulation_base_identity(base_payload)
    if validated_identity != dict(expected_base_identity):
        raise ValueError("trusted base identity mismatch")
    return _verify_with_validated_source(
        source,
        base_payload=base_payload,
        expected_base_identity=validated_identity,
        expected_tape_id=expected_tape_id,
        selected_profile=selected_profile,
        profile_window_sessions=profile_window_sessions,
    )


def build_shortterm_feature_tape(
    *,
    base_payload: dict[str, Any],
    expected_base_identity: Mapping[str, Any],
    selected_profile: dict[str, Any],
    destination: Path,
    profile_window_sessions: int = 63,
    block_session_count: int = DEFAULT_BLOCK_SESSION_COUNT,
) -> dict[str, Any]:
    destination = Path(destination)
    if profile_window_sessions not in PROFILE_WINDOW_CHOICES:
        raise ValueError("profile_window_sessions must be 21, 63, 126, or 252")
    profile_id = str(selected_profile.get("profile_id") or "").strip()
    if not profile_id:
        raise ValueError("selected profile identity is missing")

    # This is deliberately the only source-base identity validation call.
    validated_identity = validate_shortterm_simulation_base_identity(base_payload)
    if validated_identity != dict(expected_base_identity):
        raise ValueError("trusted base identity mismatch")
    destination.parent.mkdir(parents=True, exist_ok=True)
    lock_path = destination.with_name(f".{destination.name}.create.lock")
    try:
        lock_fd = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError as exc:
        raise ValueError("feature tape create-only build lock already exists") from exc
    os.close(lock_fd)
    staging = destination.with_name(f".{destination.name}.tmp-{uuid.uuid4().hex}")
    try:
        if destination.exists():
            raise ValueError("feature tape destination must not already exist")
        if staging.exists():
            raise ValueError("feature tape staging path already exists")
        source_projection, anomaly_join_audit = _projection_from_base(
            base_payload,
            tape_schema_version=FEATURE_TAPE_SCHEMA_VERSION,
        )
        manifest = write_feature_tape(
            staging,
            base_identity=validated_identity,
            simulation_meta=base_payload["meta"],
            codes=source_projection["codes"],
            symbol_meta=source_projection["symbol_meta"],
            sessions=source_projection["sessions"],
            rows=source_projection["rows"],
            block_session_count=block_session_count,
        )
        tape_id = str(manifest["tape_id"])
        decoded_rows = list(
            iter_feature_tape_rows(
                staging,
                expected_base_identity=validated_identity,
                expected_simulation_meta=base_payload["meta"],
                expected_tape_id=tape_id,
            )
        )
        tape_projection = _projection_from_tape_rows(
            manifest=manifest,
            rows=decoded_rows,
        )
        source_projection_sha256 = _sha256(source_projection)
        tape_projection_sha256 = _sha256(tape_projection)
        if source_projection != tape_projection:
            raise ValueError("feature-tape row projection parity mismatch")

        reconstructed = reconstruct_shortterm_public_base(
            staging,
            expected_base_identity=validated_identity,
            expected_simulation_meta=base_payload["meta"],
            expected_tape_id=tape_id,
        )
        source_result = evaluate_shortterm_public_base_profile(
            base_payload,
            selected_profile,
            window_sessions=profile_window_sessions,
        )
        tape_result = evaluate_shortterm_public_base_profile(
            reconstructed,
            selected_profile,
            window_sessions=profile_window_sessions,
        )
        if source_result != tape_result:
            raise ValueError("feature-tape selected profile parity mismatch")
        profile_result_sha256 = _sha256(source_result)
        receipt: dict[str, Any] = {
            "schema_version": RECEIPT_SCHEMA_VERSION,
            "authority_contract": "research_only_runtime_disconnected",
            "research_only": True,
            "live_authority": False,
            "activation_allowed": False,
            "runtime_connected": False,
            "base_identity": validated_identity,
            "tape_id": tape_id,
            "tape_manifest_sha256": hashlib.sha256(
                (staging / "manifest.json").read_bytes()
            ).hexdigest(),
            "selected_profile_id": profile_id,
            "selected_profile_sha256": _sha256(selected_profile),
            "profile_window_sessions": profile_window_sessions,
            "anomaly_join_audit": {
                **anomaly_join_audit,
                "orphan_policy": "excluded_when_no_same_symbol_session_replay_row",
                "scoring_semantics_changed": False,
            },
            "parity": {
                "row_projection_contract": _tape_projection_contract(
                    FEATURE_TAPE_SCHEMA_VERSION
                ),
                "row_count": len(decoded_rows),
                "source_projection_sha256": source_projection_sha256,
                "tape_projection_sha256": tape_projection_sha256,
                "row_projection_match": True,
                "selected_profile_result_sha256": profile_result_sha256,
                "selected_profile_match": True,
            },
        }
        receipt["receipt_id"] = _sha256(receipt)
        del source_projection, tape_projection, decoded_rows
        del reconstructed, source_result, tape_result
        (staging / RECEIPT_FILENAME).write_bytes(_canonical_bytes(receipt) + b"\n")
        _verify_with_validated_source(
            staging,
            base_payload=base_payload,
            expected_base_identity=validated_identity,
            expected_tape_id=tape_id,
            selected_profile=selected_profile,
            profile_window_sessions=profile_window_sessions,
        )
        if destination.exists():
            raise ValueError("feature tape destination appeared during build")
        os.rename(staging, destination)
        return receipt
    except Exception:
        if staging.exists():
            shutil.rmtree(staging)
        raise
    finally:
        try:
            lock_path.unlink()
        except FileNotFoundError:
            pass


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    build = sub.add_parser("build")
    build.add_argument("--base", type=Path, required=True)
    build.add_argument("--expected-base-identity", type=Path, required=True)
    build.add_argument("--selected-profile", type=Path, required=True)
    build.add_argument("--destination", type=Path, required=True)
    build.add_argument("--profile-window-sessions", type=int, default=63)
    build.add_argument("--block-session-count", type=int, default=21)
    verify = sub.add_parser("verify")
    verify.add_argument("--base", type=Path, required=True)
    verify.add_argument("--destination", type=Path, required=True)
    verify.add_argument("--expected-base-identity", type=Path, required=True)
    verify.add_argument("--expected-tape-id", required=True)
    verify.add_argument("--selected-profile", type=Path, required=True)
    verify.add_argument("--profile-window-sessions", type=int, required=True)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        identity = _read_json(
            args.expected_base_identity,
            byte_cap=MAX_RECEIPT_BYTES,
        )
        if args.action == "build":
            result = build_shortterm_feature_tape(
                base_payload=_read_json(args.base, byte_cap=MAX_SOURCE_BYTES),
                expected_base_identity=identity,
                selected_profile=_read_json(
                    args.selected_profile,
                    byte_cap=MAX_RECEIPT_BYTES,
                ),
                destination=args.destination,
                profile_window_sessions=args.profile_window_sessions,
                block_session_count=args.block_session_count,
            )
        else:
            result = verify_shortterm_feature_tape_build(
                args.destination,
                base_payload=_read_json(args.base, byte_cap=MAX_SOURCE_BYTES),
                expected_base_identity=identity,
                expected_tape_id=str(args.expected_tape_id),
                selected_profile=_read_json(
                    args.selected_profile,
                    byte_cap=MAX_RECEIPT_BYTES,
                ),
                profile_window_sessions=args.profile_window_sessions,
            )
    except (OSError, ValueError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        return 1
    print(json.dumps({"ok": True, "receipt": result}, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = [
    "MAX_PUBLIC_CONVERTER_UNIVERSE_COUNT",
    "build_shortterm_feature_tape",
    "reconstruct_shortterm_public_base",
    "verify_shortterm_feature_tape_build",
]
