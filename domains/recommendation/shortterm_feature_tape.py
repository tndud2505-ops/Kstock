from __future__ import annotations

import gzip
import hashlib
import io
import json
import math
import re
import shutil
import struct
import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import Any, Iterable, Iterator, Mapping


LEGACY_SCHEMA_VERSION = "shortterm-feature-tape-v1"
ANOMALY_VALUE_SCHEMA_VERSION = "shortterm-feature-tape-v2"
DAILY_SCHEMA_VERSION = "shortterm-feature-tape-v3"
SCHEMA_VERSION = "shortterm-feature-tape-v4"
SUPPORTED_SCHEMA_VERSIONS = {
    LEGACY_SCHEMA_VERSION,
    ANOMALY_VALUE_SCHEMA_VERSION,
    DAILY_SCHEMA_VERSION,
    SCHEMA_VERSION,
}
BLOCK_MAGIC_BY_SCHEMA = {
    LEGACY_SCHEMA_VERSION: b"KSTFTB1\0",
    ANOMALY_VALUE_SCHEMA_VERSION: b"KSTFTB2\0",
    DAILY_SCHEMA_VERSION: b"KSTFTB3\0",
    SCHEMA_VERSION: b"KSTFTB4\0",
}
BLOCK_MAGIC = BLOCK_MAGIC_BY_SCHEMA[SCHEMA_VERSION]
MAX_TAPE_UNIVERSE_COUNT = 2_500
MAX_TAPE_SESSION_COUNT = 252
MAX_BLOCK_COMPRESSED_BYTES = 32 * 1024 * 1024
MAX_BLOCK_UNCOMPRESSED_BYTES = 64 * 1024 * 1024
MAX_MANIFEST_BYTES = 2 * 1024 * 1024
DEFAULT_BLOCK_SESSION_COUNT = 21
LEGACY_ANOMALY_RAW_COLUMNS = (
    "short_trade_ratio",
    "short_trade_ratio_5d",
    "short_trade_ratio_20d",
    "loan_change_5d_pct",
)
ANOMALY_RAW_COLUMNS = (
    "short_trade_ratio",
    "short_trade_ratio_5d",
    "short_trade_ratio_20d",
    "short_trade_value_ratio",
    "short_trade_value_40d_multiple",
    "loan_change_5d_pct",
)

LEGACY_REQUIRED_FLOAT_COLUMNS = (
    "open",
    "high",
    "low",
    "close",
    "total_score",
    "pattern_score",
)
REQUIRED_FLOAT_COLUMNS = tuple(name for name in LEGACY_REQUIRED_FLOAT_COLUMNS if name != "total_score")
LEGACY_NULLABLE_FLOAT_COLUMNS = (
    "rs_score",
    "rs_gap",
    "similarity",
    "quality_score",
    "atr",
    "gap20",
    "gap60",
    "vol_ratio",
    "stop_loss",
    "target_1",
    "short_trade_ratio",
    "short_trade_ratio_5d",
    "short_trade_ratio_20d",
    "loan_change_5d_pct",
)
ANOMALY_VALUE_NULLABLE_FLOAT_COLUMNS = (
    *LEGACY_NULLABLE_FLOAT_COLUMNS[:-1],
    "short_trade_value_ratio",
    "short_trade_value_40d_multiple",
    LEGACY_NULLABLE_FLOAT_COLUMNS[-1],
)
DAILY_NULLABLE_FLOAT_COLUMNS = (
    *ANOMALY_VALUE_NULLABLE_FLOAT_COLUMNS,
    "lead_lag_score",
)
NULLABLE_FLOAT_COLUMNS = (*DAILY_NULLABLE_FLOAT_COLUMNS, "total_score", "chart_type_score", "trend_structure_score")
LEGACY_ENUM_COLUMNS = {
    "trade_setup": {
        "none": 0,
        "pullback": 1,
        "breakout": 2,
        "rebound": 3,
        "breakdown_follow": 4,
    },
    "trade_side": {"": 0, "long": 1, "short_like": 2, "avoid": 3},
    "anomaly_availability_status": {
        "unavailable": 0,
        "point_in_time_verified": 1,
        "derived_unverified": 2,
    },
}
DAILY_ENUM_COLUMNS = {
    **LEGACY_ENUM_COLUMNS,
    "lead_lag_status": {
        "": 0,
        "insufficient_sample": 1,
        "relationship_unconfirmed": 2,
        "relationship_departed": 3,
        "waiting": 4,
        "reaction_start": 5,
        "caught_up": 6,
        "leader": 7,
    },
}
ENUM_COLUMNS = {**DAILY_ENUM_COLUMNS, "score_model_version": {"": 0, "candidate-four-factor-v2": 1}}


def _canonical_json_bytes(payload: Any) -> bytes:
    return json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def _sha256(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def _deterministic_gzip(payload: bytes) -> bytes:
    output = io.BytesIO()
    with gzip.GzipFile(
        filename="",
        mode="wb",
        fileobj=output,
        compresslevel=6,
        mtime=0,
    ) as target:
        target.write(payload)
    return output.getvalue()


def _ordered_fingerprint(values: Iterable[str]) -> str:
    return _sha256("\n".join(values).encode("utf-8"))


def _validate_session(value: str) -> str:
    if not re.fullmatch(r"[0-9]{8}", value):
        raise ValueError("feature tape session must use YYYYMMDD")
    try:
        datetime.strptime(value, "%Y%m%d")
    except ValueError as exc:
        raise ValueError("feature tape session is not a calendar date") from exc
    return value


def _normalized_float(value: Any, *, nullable: bool) -> float | None:
    if value is None and nullable:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError("feature tape numeric value is invalid") from exc
    if not math.isfinite(number):
        raise ValueError("feature tape numeric value must be finite")
    return number


def _validity_bitmap(values: list[float | None]) -> bytes:
    bitmap = bytearray((len(values) + 7) // 8)
    for index, value in enumerate(values):
        if value is not None:
            bitmap[index // 8] |= 1 << (index % 8)
    return bytes(bitmap)


def _is_valid(bitmap: bytes, index: int) -> bool:
    return bool(bitmap[index // 8] & (1 << (index % 8)))


def _pack_float_values(values: Iterable[float | None]) -> bytes:
    output = bytearray()
    for value in values:
        output.extend(struct.pack("<d", 0.0 if value is None else value))
    return bytes(output)


def _unpack_float_values(payload: bytes, count: int) -> list[float]:
    expected = count * 8
    if len(payload) != expected:
        raise ValueError("feature tape float column length mismatch")
    values = [row[0] for row in struct.iter_unpack("<d", payload)]
    if any(not math.isfinite(value) for value in values):
        raise ValueError("feature tape decoded float must be finite")
    return values


@dataclass
class _BlockBuffer:
    index: int
    sessions: list[str]
    session_indexes: list[int]
    symbol_indexes: list[int]
    required: dict[str, list[float]]
    nullable: dict[str, list[float | None]]
    enums: dict[str, bytearray]

    @classmethod
    def empty(cls, *, index: int, sessions: list[str]) -> "_BlockBuffer":
        return cls(
            index=index,
            sessions=sessions,
            session_indexes=[],
            symbol_indexes=[],
            required={column: [] for column in REQUIRED_FLOAT_COLUMNS},
            nullable={column: [] for column in NULLABLE_FLOAT_COLUMNS},
            enums={column: bytearray() for column in ENUM_COLUMNS},
        )

    def append(
        self,
        row: Mapping[str, Any],
        *,
        session: str,
        symbol_index: int,
    ) -> None:
        self.session_indexes.append(self.sessions.index(session))
        self.symbol_indexes.append(symbol_index)
        required_values: dict[str, float] = {}
        for column in REQUIRED_FLOAT_COLUMNS:
            value = _normalized_float(row.get(column), nullable=False)
            if value is None:
                raise ValueError(f"feature tape {column} is required")
            required_values[column] = value
            self.required[column].append(value)
        if any(
            required_values[column] < 0.0 or required_values[column] > 100.0
            for column in ("pattern_score",)
        ):
            raise ValueError("feature tape score is outside the canonical range")
        if (
            min(
                required_values["open"],
                required_values["high"],
                required_values["low"],
                required_values["close"],
            )
            <= 0.0
            or required_values["low"]
            > min(required_values["open"], required_values["close"])
            or required_values["high"]
            < max(required_values["open"], required_values["close"])
            or required_values["low"] > required_values["high"]
        ):
            raise ValueError("feature tape OHLC geometry is invalid")
        nullable_values = {
            column: _normalized_float(row.get(column), nullable=True)
            for column in NULLABLE_FLOAT_COLUMNS
        }
        for column in ("rs_score", "quality_score", "total_score", "chart_type_score", "trend_structure_score"):
            value = nullable_values[column]
            if value is not None and (value < 0.0 or value > 100.0):
                raise ValueError("feature tape score is outside the canonical range")
        for column, enum_values in ENUM_COLUMNS.items():
            token = str(row.get(column) or "")
            if column == "trade_setup":
                token = token or "none"
            elif column == "anomaly_availability_status":
                token = token or "unavailable"
            if token not in enum_values:
                raise ValueError(f"feature tape {column} enum is invalid")
            self.enums[column].append(enum_values[token])
        anomaly_status = str(row.get("anomaly_availability_status") or "unavailable")
        anomaly_values = [nullable_values[column] for column in ANOMALY_RAW_COLUMNS]
        if anomaly_status == "unavailable" and any(
            value is not None for value in anomaly_values
        ):
            raise ValueError("unavailable anomaly rows must not carry raw values")
        if anomaly_status == "point_in_time_verified" and any(
            nullable_values[column] is None
            for column in LEGACY_ANOMALY_RAW_COLUMNS
        ):
            raise ValueError("point-in-time anomaly rows require every core raw value")
        if anomaly_status == "derived_unverified" and all(
            value is None for value in anomaly_values
        ):
            raise ValueError("derived anomaly rows require at least one raw value")
        for column in NULLABLE_FLOAT_COLUMNS:
            self.nullable[column].append(nullable_values[column])

    def encode(self) -> bytes:
        row_count = len(self.symbol_indexes)
        header = {
            "schema_version": SCHEMA_VERSION,
            "block_index": self.index,
            "sessions": self.sessions,
            "row_count": row_count,
            "column_contract": _column_contract(),
        }
        header_bytes = _canonical_json_bytes(header)
        output = bytearray(BLOCK_MAGIC)
        output.extend(struct.pack("<I", len(header_bytes)))
        output.extend(header_bytes)
        for value in self.session_indexes:
            output.extend(struct.pack("<H", value))
        for value in self.symbol_indexes:
            output.extend(struct.pack("<I", value))
        for column in REQUIRED_FLOAT_COLUMNS:
            output.extend(_pack_float_values(self.required[column]))
        for column in NULLABLE_FLOAT_COLUMNS:
            values = self.nullable[column]
            output.extend(_validity_bitmap(values))
            output.extend(_pack_float_values(values))
        for column in ENUM_COLUMNS:
            output.extend(self.enums[column])
        if len(output) > MAX_BLOCK_UNCOMPRESSED_BYTES:
            raise ValueError("feature tape block exceeds the uncompressed byte cap")
        return bytes(output)


def _nullable_columns_for_schema(schema_version: str) -> tuple[str, ...]:
    if schema_version == LEGACY_SCHEMA_VERSION:
        return LEGACY_NULLABLE_FLOAT_COLUMNS
    if schema_version == ANOMALY_VALUE_SCHEMA_VERSION:
        return ANOMALY_VALUE_NULLABLE_FLOAT_COLUMNS
    if schema_version == DAILY_SCHEMA_VERSION:
        return DAILY_NULLABLE_FLOAT_COLUMNS
    if schema_version == SCHEMA_VERSION:
        return NULLABLE_FLOAT_COLUMNS
    raise ValueError("feature tape schema is invalid")


def _anomaly_columns_for_schema(schema_version: str) -> tuple[str, ...]:
    if schema_version == LEGACY_SCHEMA_VERSION:
        return LEGACY_ANOMALY_RAW_COLUMNS
    if schema_version in {ANOMALY_VALUE_SCHEMA_VERSION, DAILY_SCHEMA_VERSION, SCHEMA_VERSION}:
        return ANOMALY_RAW_COLUMNS
    raise ValueError("feature tape schema is invalid")


def _enum_columns_for_schema(schema_version: str) -> dict[str, dict[str, int]]:
    if schema_version in {LEGACY_SCHEMA_VERSION, ANOMALY_VALUE_SCHEMA_VERSION}:
        return LEGACY_ENUM_COLUMNS
    if schema_version == DAILY_SCHEMA_VERSION:
        return DAILY_ENUM_COLUMNS
    if schema_version == SCHEMA_VERSION:
        return ENUM_COLUMNS
    raise ValueError("feature tape schema is invalid")


def _anomaly_contract(schema_version: str) -> dict[str, Any]:
    return {
        "raw_components": list(_anomaly_columns_for_schema(schema_version)),
        "availability_status_required": True,
        "point_in_time_status": "point_in_time_verified",
        "derived_status": "derived_unverified",
    }


def _column_contract(schema_version: str = SCHEMA_VERSION) -> dict[str, Any]:
    required_columns = REQUIRED_FLOAT_COLUMNS if schema_version == SCHEMA_VERSION else LEGACY_REQUIRED_FLOAT_COLUMNS
    nullable_columns = _nullable_columns_for_schema(schema_version)
    enum_columns = _enum_columns_for_schema(schema_version)
    return {
        "block_layout": {
            "magic_hex": BLOCK_MAGIC_BY_SCHEMA[schema_version].hex(),
            "header_length": "uint32-le",
            "header": "canonical-json-utf8",
            "columns": "contiguous-in-physical_column_order",
            "nullable_column_layout": "validity-bitmap-then-float64-values",
        },
        "physical_column_order": [
            "session_index",
            "symbol_index",
            *required_columns,
            *nullable_columns,
            *enum_columns,
        ],
        "session_index": "uint16-le-block-local",
        "symbol_index": "uint32-le",
        "required_float64": list(required_columns),
        "nullable_float64": list(nullable_columns),
        "null_encoding": "validity-bitmap-lsb-first",
        "float_rounding": "none_raw_float64",
        "enum_uint8": {
            column: dict(values) for column, values in enum_columns.items()
        },
    }


def _session_blocks(
    sessions: list[str],
    *,
    block_session_count: int,
) -> list[list[str]]:
    remainder = len(sessions) % block_session_count
    first_size = remainder or block_session_count
    blocks = [sessions[:first_size]]
    cursor = first_size
    while cursor < len(sessions):
        blocks.append(sessions[cursor : cursor + block_session_count])
        cursor += block_session_count
    return blocks


def _validate_identity(base_identity: Mapping[str, Any]) -> dict[str, Any]:
    identity = dict(base_identity)
    for field in ("base_id", "membership_fingerprint"):
        token = str(identity.get(field) or "")
        if len(token) != 64 or any(value not in "0123456789abcdef" for value in token):
            raise ValueError(f"feature tape base identity {field} is invalid")
        identity[field] = token
    canonical_payload_sha256 = str(identity.get("canonical_payload_sha256") or "")
    streaming_source_sha256 = str(identity.get("source_identity_sha256") or "")
    if canonical_payload_sha256:
        source_identity_kind = "sanitized_payload_sha256_v1"
        source_identity_sha256 = canonical_payload_sha256
    else:
        source_identity_kind = str(identity.get("source_identity_kind") or "")
        source_identity_sha256 = streaming_source_sha256
        if source_identity_kind != "streaming_feature_source_v1":
            raise ValueError("feature tape streaming source identity kind is invalid")
    if len(source_identity_sha256) != 64 or any(
        value not in "0123456789abcdef" for value in source_identity_sha256
    ):
        raise ValueError("feature tape source identity sha256 is invalid")
    identity["source_identity_kind"] = source_identity_kind
    identity["source_identity_sha256"] = source_identity_sha256
    if int(identity.get("schema_version") or 0) < 1:
        raise ValueError("feature tape base identity schema_version is invalid")
    if int(identity.get("universe_count") or 0) < 1:
        raise ValueError("feature tape base identity universe_count is invalid")
    for field in (
        "simulation_logic_version",
        "rs_scoring_version",
        "universe_id",
    ):
        if not str(identity.get(field) or ""):
            raise ValueError(f"feature tape base identity {field} is missing")
    return identity


def _validate_simulation_meta(
    value: Mapping[str, Any],
    *,
    base_identity: Mapping[str, Any],
) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise ValueError("feature tape simulation_meta must be an object")
    simulation_meta = dict(value)
    try:
        _canonical_json_bytes(simulation_meta)
    except (TypeError, ValueError) as exc:
        raise ValueError("feature tape simulation_meta is not canonical JSON") from exc

    identity_links = {
        "base_id": "base_id",
        "simulation_logic_version": "simulation_logic_version",
        "rs_scoring_version": "rs_scoring_version",
        "universe_id": "universe_id",
        "universe_count": "universe_count",
        "membership_fingerprint": "membership_fingerprint",
        "snapshot_scanned_at": "snapshot_scanned_at",
    }
    for meta_field, identity_field in identity_links.items():
        if simulation_meta.get(meta_field) != base_identity.get(identity_field):
            raise ValueError(
                f"feature tape simulation_meta {meta_field} does not match base identity"
            )

    expected_modes = {
        "membership_mode": "current_core_replayed",
        "selection_mode": "date_local_full_universe",
        "signal_price_cutoff": "close",
        "execution_price_basis": "next_session_open",
    }
    for field, expected in expected_modes.items():
        if simulation_meta.get(field) != expected:
            raise ValueError(f"feature tape simulation_meta {field} is invalid")
    if simulation_meta.get("anomaly_history_mode") not in {
        "unavailable_not_scored",
        "derived_unverified_scored",
        "point_in_time_verified_scored",
    }:
        raise ValueError("feature tape simulation_meta anomaly_history_mode is invalid")

    for field in (
        "simulation_filter_version",
        "raw_row_count",
        "raw_bullish_count",
        "included_row_count",
        "included_bullish_count",
        "excluded_row_count",
        "excluded_bullish_count",
        "anomaly_history_row_count",
        "replay_row_count",
        "rs_component_row_count",
    ):
        number = simulation_meta.get(field)
        if isinstance(number, bool) or not isinstance(number, int) or number < 0:
            raise ValueError(f"feature tape simulation_meta {field} is invalid")
    if int(simulation_meta["simulation_filter_version"]) < 1:
        raise ValueError("feature tape simulation_meta simulation_filter_version is invalid")
    if (
        int(simulation_meta["included_row_count"])
        + int(simulation_meta["excluded_row_count"])
        != int(simulation_meta["raw_row_count"])
        or int(simulation_meta["included_bullish_count"])
        + int(simulation_meta["excluded_bullish_count"])
        != int(simulation_meta["raw_bullish_count"])
    ):
        raise ValueError("feature tape simulation_meta row accounting is inconsistent")
    coverage = simulation_meta.get("rs_component_coverage_ratio")
    if (
        isinstance(coverage, bool)
        or not isinstance(coverage, (int, float))
        or not math.isfinite(float(coverage))
        or float(coverage) < 0.0
        or float(coverage) > 1.0
    ):
        raise ValueError(
            "feature tape simulation_meta rs_component_coverage_ratio is invalid"
        )
    replay_count = int(simulation_meta["replay_row_count"])
    component_count = int(simulation_meta["rs_component_row_count"])
    if component_count > replay_count:
        raise ValueError("feature tape simulation_meta component count is invalid")
    expected_coverage = round(component_count / replay_count, 6) if replay_count else 0.0
    if float(coverage) != expected_coverage:
        raise ValueError("feature tape simulation_meta coverage ratio is inconsistent")
    return simulation_meta


def _symbol_dictionary(
    rows: Iterable[Mapping[str, Any]],
    *,
    ordered_codes: list[str],
) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for raw in rows:
        if not isinstance(raw, Mapping):
            raise ValueError("feature tape symbol metadata row must be an object")
        code = str(raw.get("code") or "")
        name = str(raw.get("name") or "").strip()
        group_key = str(raw.get("group_key") or "").strip()
        if not name or len(name) > 200 or not group_key or len(group_key) > 100:
            raise ValueError("feature tape symbol metadata is incomplete")
        rs_score = _normalized_float(raw.get("rs_score"), nullable=False)
        if rs_score is None:
            raise ValueError("feature tape symbol metadata rs_score is required")
        result.append(
            {
                "code": code,
                "name": name,
                "group_key": group_key,
                "rs_group_key": str(raw.get("rs_group_key") or group_key).strip(),
                "rs_score": rs_score,
            }
        )
    if [row["code"] for row in result] != ordered_codes:
        raise ValueError("feature tape symbol metadata must match ordered codes")
    return result


def write_feature_tape(
    destination: Path,
    *,
    base_identity: Mapping[str, Any],
    simulation_meta: Mapping[str, Any],
    codes: Iterable[str],
    symbol_meta: Iterable[Mapping[str, Any]],
    sessions: Iterable[str],
    rows: Iterable[Mapping[str, Any]],
    block_session_count: int = DEFAULT_BLOCK_SESSION_COUNT,
) -> dict[str, Any]:
    destination = Path(destination)
    if destination.exists():
        raise ValueError("feature tape destination must not already exist")
    ordered_codes = [str(value) for value in codes]
    ordered_sessions = [str(value) for value in sessions]
    if (
        not ordered_codes
        or len(ordered_codes) > MAX_TAPE_UNIVERSE_COUNT
        or ordered_codes != sorted(set(ordered_codes))
        or any(len(code) != 6 or not code.isdigit() for code in ordered_codes)
    ):
        raise ValueError("feature tape codes must be ordered unique six-digit values")
    if (
        not ordered_sessions
        or len(ordered_sessions) > MAX_TAPE_SESSION_COUNT
        or ordered_sessions != sorted(set(ordered_sessions))
    ):
        raise ValueError("feature tape sessions must be ordered and unique")
    for session in ordered_sessions:
        _validate_session(session)
    if block_session_count < 1 or block_session_count > DEFAULT_BLOCK_SESSION_COUNT:
        raise ValueError("feature tape block_session_count must be between 1 and 21")
    identity = _validate_identity(base_identity)
    validated_simulation_meta = _validate_simulation_meta(
        simulation_meta,
        base_identity=identity,
    )
    if int(identity.get("universe_count") or 0) != len(ordered_codes):
        raise ValueError("feature tape universe count does not match codes")
    if identity["membership_fingerprint"] != _ordered_fingerprint(ordered_codes):
        raise ValueError("feature tape membership fingerprint does not match codes")
    symbol_dictionary = _symbol_dictionary(
        symbol_meta,
        ordered_codes=ordered_codes,
    )
    code_indexes = {code: index for index, code in enumerate(ordered_codes)}
    session_blocks = _session_blocks(
        ordered_sessions,
        block_session_count=block_session_count,
    )
    block_by_session = {
        session: index
        for index, block in enumerate(session_blocks)
        for session in block
    }
    temporary = destination.with_name(
        f".{destination.name}.tmp-{uuid.uuid4().hex}"
    )
    blocks_dir = temporary / "blocks"
    manifests: list[dict[str, Any]] = []
    current: _BlockBuffer | None = None
    previous_key: tuple[str, str] | None = None
    seen_codes: set[str] = set()
    seen_sessions: set[str] = set()

    def flush() -> None:
        nonlocal current
        if current is None:
            return
        raw = current.encode()
        compressed = _deterministic_gzip(raw)
        if len(compressed) > MAX_BLOCK_COMPRESSED_BYTES:
            raise ValueError("feature tape block exceeds the compressed byte cap")
        relative_path = f"blocks/block-{current.index:04d}.bin.gz"
        (temporary / relative_path).write_bytes(compressed)
        manifests.append(
            {
                "index": current.index,
                "path": relative_path,
                "sessions": current.sessions,
                "session_fingerprint": _ordered_fingerprint(current.sessions),
                "row_count": len(current.symbol_indexes),
                "bytes": len(compressed),
                "sha256": _sha256(compressed),
                "uncompressed_bytes": len(raw),
                "uncompressed_sha256": _sha256(raw),
            }
        )
        current = None

    try:
        blocks_dir.mkdir(parents=True)
        for raw_row in rows:
            if not isinstance(raw_row, Mapping):
                raise ValueError("feature tape row must be an object")
            session = str(raw_row.get("session") or raw_row.get("date") or "")
            code = str(raw_row.get("code") or "")
            key = (session, code)
            if previous_key is not None and key <= previous_key:
                raise ValueError("feature tape rows must be ordered and unique")
            previous_key = key
            if code not in code_indexes or session not in block_by_session:
                raise ValueError("feature tape row is outside sealed membership or calendar")
            seen_codes.add(code)
            seen_sessions.add(session)
            block_index = block_by_session[session]
            if current is None or current.index != block_index:
                flush()
                current = _BlockBuffer.empty(
                    index=block_index,
                    sessions=session_blocks[block_index],
                )
            current.append(
                raw_row,
                session=session,
                symbol_index=code_indexes[code],
            )
        flush()
        if seen_codes != set(ordered_codes):
            raise ValueError("feature tape rows do not cover sealed membership")
        if seen_sessions != set(ordered_sessions):
            raise ValueError("feature tape rows do not cover sealed calendar")
        if len(manifests) != len(session_blocks):
            raise ValueError("feature tape must contain at least one row in every block")
        if int(validated_simulation_meta["replay_row_count"]) != sum(
            int(block["row_count"]) for block in manifests
        ):
            raise ValueError("feature tape simulation_meta replay_row_count is inconsistent")
        manifest = {
            "schema_version": SCHEMA_VERSION,
            "delivery": "session-blocked-columnar-gzip-v1",
            "authority_contract": "research_only_runtime_disconnected",
            "research_only": True,
            "live_authority": False,
            "activation_allowed": False,
            "base_identity": identity,
            "simulation_meta": validated_simulation_meta,
            "codes": ordered_codes,
            "symbol_meta": symbol_dictionary,
            "ordered_codes_sha256": _ordered_fingerprint(ordered_codes),
            "sessions": ordered_sessions,
            "session_fingerprint": _ordered_fingerprint(ordered_sessions),
            "universe_count": len(ordered_codes),
            "session_count": len(ordered_sessions),
            "warmup_bars": 120,
            "buffer_bars": 16,
            "anomaly_contract": _anomaly_contract(SCHEMA_VERSION),
            "block_session_count": block_session_count,
            "column_contract": _column_contract(),
            "blocks": manifests,
        }
        manifest_identity_payload = _canonical_json_bytes(manifest).decode("utf-8")
        manifest["manifest_identity_payload"] = manifest_identity_payload
        manifest["tape_id"] = _sha256(manifest_identity_payload.encode("utf-8"))
        manifest_bytes = _canonical_json_bytes(manifest) + b"\n"
        if len(manifest_bytes) > MAX_MANIFEST_BYTES:
            raise ValueError("feature tape manifest exceeds the byte cap")
        (temporary / "manifest.json").write_bytes(manifest_bytes)
        temporary.replace(destination)
        return manifest
    except Exception:
        if temporary.exists():
            shutil.rmtree(temporary)
        raise


def _read_capped_gzip(path: Path, *, expected_bytes: int) -> bytes:
    if expected_bytes < 1 or expected_bytes > MAX_BLOCK_UNCOMPRESSED_BYTES:
        raise ValueError("feature tape expected block length is invalid")
    if path.stat().st_size > MAX_BLOCK_COMPRESSED_BYTES:
        raise ValueError("feature tape block exceeds the compressed byte cap")
    with gzip.open(path, "rb") as source:
        payload = source.read(min(MAX_BLOCK_UNCOMPRESSED_BYTES, expected_bytes) + 1)
    if len(payload) != expected_bytes:
        raise ValueError("feature tape block uncompressed length mismatch")
    return payload


def _decode_block(
    payload: bytes,
    *,
    expected: Mapping[str, Any],
    expected_schema: str,
) -> Iterator[dict[str, Any]]:
    if len(payload) < 12:
        raise ValueError("feature tape block magic is invalid")
    raw_magic = payload[:8]
    if raw_magic not in BLOCK_MAGIC_BY_SCHEMA.values():
        raise ValueError("feature tape block magic is invalid")
    cursor = 8
    header_size = struct.unpack_from("<I", payload, cursor)[0]
    cursor += 4
    header_end = cursor + header_size
    try:
        header = json.loads(payload[cursor:header_end].decode("utf-8"))
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError("feature tape block header is invalid") from exc
    cursor = header_end
    if (
        not isinstance(header, dict)
        or header.get("schema_version") != expected_schema
        or expected_schema not in SUPPORTED_SCHEMA_VERSIONS
        or raw_magic != BLOCK_MAGIC_BY_SCHEMA[expected_schema]
    ):
        raise ValueError("feature tape block schema is invalid")
    nullable_columns = _nullable_columns_for_schema(expected_schema)
    anomaly_columns = _anomaly_columns_for_schema(expected_schema)
    enum_columns = _enum_columns_for_schema(expected_schema)
    if header.get("block_index") != expected.get("index") or header.get(
        "sessions"
    ) != expected.get("sessions"):
        raise ValueError("feature tape block identity mismatch")
    if header.get("column_contract") != _column_contract(expected_schema):
        raise ValueError("feature tape block column contract mismatch")
    row_count = int(header.get("row_count") or 0)
    if row_count != int(expected.get("row_count") or 0):
        raise ValueError("feature tape block row count mismatch")

    def take(size: int) -> bytes:
        nonlocal cursor
        end = cursor + size
        if end > len(payload):
            raise ValueError("feature tape block is truncated")
        value = payload[cursor:end]
        cursor = end
        return value

    session_indexes = [
        row[0] for row in struct.iter_unpack("<H", take(row_count * 2))
    ]
    symbol_indexes = [
        row[0] for row in struct.iter_unpack("<I", take(row_count * 4))
    ]
    required = {
        column: _unpack_float_values(take(row_count * 8), row_count)
        for column in (REQUIRED_FLOAT_COLUMNS if expected_schema == SCHEMA_VERSION else LEGACY_REQUIRED_FLOAT_COLUMNS)
    }
    nullable: dict[str, list[float | None]] = {}
    bitmap_size = (row_count + 7) // 8
    for column in nullable_columns:
        bitmap = take(bitmap_size)
        if row_count % 8 and bitmap and bitmap[-1] & ~((1 << (row_count % 8)) - 1):
            raise ValueError("feature tape validity bitmap padding is invalid")
        encoded_values = take(row_count * 8)
        values = _unpack_float_values(encoded_values, row_count)
        for index in range(row_count):
            if not _is_valid(bitmap, index) and encoded_values[
                index * 8 : (index + 1) * 8
            ] != b"\x00" * 8:
                raise ValueError("feature tape null slot is not canonical positive zero")
        nullable[column] = [
            value if _is_valid(bitmap, index) else None
            for index, value in enumerate(values)
        ]
    enums = {column: take(row_count) for column in enum_columns}
    if cursor != len(payload):
        raise ValueError("feature tape block has trailing bytes")
    reverse_enums = {
        column: {value: key for key, value in values.items()}
        for column, values in enum_columns.items()
    }
    sessions = list(header["sessions"])
    for index, symbol_index in enumerate(symbol_indexes):
        session_index = session_indexes[index]
        if session_index >= len(sessions):
            raise ValueError("feature tape session index is invalid")
        row = {"symbol_index": symbol_index}
        row.update({column: values[index] for column, values in required.items()})
        if (
            min(row["open"], row["high"], row["low"], row["close"]) <= 0.0
            or row["low"] > min(row["open"], row["close"])
            or row["high"] < max(row["open"], row["close"])
            or row["low"] > row["high"]
        ):
            raise ValueError("feature tape decoded OHLC geometry is invalid")
        row.update({column: values[index] for column, values in nullable.items()})
        if any(
            row[column] is not None and (row[column] < 0.0 or row[column] > 100.0)
            for column in ("total_score", "pattern_score")
        ) or any(
            row[column] is not None
            and (row[column] < 0.0 or row[column] > 100.0)
            for column in ("rs_score", "quality_score")
        ):
            raise ValueError("feature tape decoded score is outside the canonical range")
        for column, values in enums.items():
            encoded = values[index]
            if encoded not in reverse_enums[column]:
                raise ValueError("feature tape enum value is invalid")
            row[column] = reverse_enums[column][encoded]
        anomaly_values = [row[column] for column in anomaly_columns]
        anomaly_status = row["anomaly_availability_status"]
        if anomaly_status == "unavailable" and any(
            value is not None for value in anomaly_values
        ):
            raise ValueError("feature tape decoded unavailable anomaly row has raw values")
        if anomaly_status == "point_in_time_verified" and any(
            row[column] is None for column in LEGACY_ANOMALY_RAW_COLUMNS
        ):
            raise ValueError("feature tape decoded point-in-time anomaly row is incomplete")
        if anomaly_status == "derived_unverified" and all(
            value is None for value in anomaly_values
        ):
            raise ValueError("feature tape decoded derived anomaly row has no raw values")
        row["session"] = sessions[session_index]
        yield row


def read_feature_tape_manifest(
    source: Path,
    *,
    expected_base_identity: Mapping[str, Any] | None = None,
    expected_simulation_meta: Mapping[str, Any] | None = None,
    expected_tape_id: str | None = None,
) -> dict[str, Any]:
    manifest_path = Path(source) / "manifest.json"
    try:
        if (
            not manifest_path.is_file()
            or manifest_path.is_symlink()
            or manifest_path.stat().st_size > MAX_MANIFEST_BYTES
        ):
            raise ValueError("feature tape manifest exceeds the byte cap")
    except OSError as exc:
        raise ValueError("feature tape manifest is unreadable") from exc
    try:
        payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError("feature tape manifest is unreadable") from exc
    if not isinstance(payload, dict):
        raise ValueError("feature tape manifest schema is invalid")
    schema_version = str(payload.get("schema_version") or "")
    if schema_version not in SUPPORTED_SCHEMA_VERSIONS:
        raise ValueError("feature tape manifest schema is invalid")
    tape_id = str(payload.get("tape_id") or "")
    identity_payload = payload.get("manifest_identity_payload")
    body = {
        key: value
        for key, value in payload.items()
        if key not in {"tape_id", "manifest_identity_payload"}
    }
    if not isinstance(identity_payload, str) or len(identity_payload.encode("utf-8")) > MAX_MANIFEST_BYTES:
        raise ValueError("feature tape manifest identity payload is invalid")
    try:
        identity_body = json.loads(identity_payload)
    except json.JSONDecodeError as exc:
        raise ValueError("feature tape manifest identity payload is invalid") from exc
    if (
        not isinstance(identity_body, dict)
        or identity_body != body
        or _canonical_json_bytes(identity_body).decode("utf-8") != identity_payload
        or tape_id != _sha256(identity_payload.encode("utf-8"))
    ):
        raise ValueError("feature tape manifest identity mismatch")
    if expected_tape_id is not None and tape_id != expected_tape_id:
        raise ValueError("feature tape expected tape identity mismatch")
    if payload.get("delivery") != "session-blocked-columnar-gzip-v1":
        raise ValueError("feature tape delivery contract is invalid")
    if payload.get("authority_contract") != "research_only_runtime_disconnected":
        raise ValueError("feature tape authority contract is invalid")
    if (
        payload.get("research_only") is not True
        or payload.get("live_authority") is not False
        or payload.get("activation_allowed") is not False
    ):
        raise ValueError("feature tape authority flags are invalid")
    codes = [str(value) for value in payload.get("codes") or []]
    sessions = [str(value) for value in payload.get("sessions") or []]
    if (
        not codes
        or len(codes) > MAX_TAPE_UNIVERSE_COUNT
        or codes != sorted(set(codes))
        or any(len(code) != 6 or not code.isdigit() for code in codes)
    ):
        raise ValueError("feature tape manifest codes are invalid")
    if (
        not sessions
        or len(sessions) > MAX_TAPE_SESSION_COUNT
        or sessions != sorted(set(sessions))
    ):
        raise ValueError("feature tape manifest sessions are invalid")
    for session in sessions:
        _validate_session(session)
    if int(payload.get("universe_count") or 0) != len(codes) or int(
        payload.get("session_count") or 0
    ) != len(sessions):
        raise ValueError("feature tape manifest geometry is invalid")
    if payload.get("ordered_codes_sha256") != _ordered_fingerprint(codes) or payload.get(
        "session_fingerprint"
    ) != _ordered_fingerprint(sessions):
        raise ValueError("feature tape manifest membership identity is invalid")
    identity = payload.get("base_identity")
    if not isinstance(identity, Mapping):
        raise ValueError("feature tape manifest base identity is missing")
    validated_identity = _validate_identity(identity)
    if expected_base_identity is not None and validated_identity != _validate_identity(
        expected_base_identity
    ):
        raise ValueError("feature tape expected base identity mismatch")
    if int(validated_identity.get("universe_count") or 0) != len(codes) or validated_identity[
        "membership_fingerprint"
    ] != _ordered_fingerprint(codes):
        raise ValueError("feature tape manifest base identity is inconsistent")
    simulation_meta = payload.get("simulation_meta")
    if not isinstance(simulation_meta, Mapping):
        raise ValueError("feature tape manifest simulation_meta is missing")
    validated_simulation_meta = _validate_simulation_meta(
        simulation_meta,
        base_identity=validated_identity,
    )
    if expected_simulation_meta is not None:
        validated_expected_meta = _validate_simulation_meta(
            expected_simulation_meta,
            base_identity=validated_identity,
        )
        if _canonical_json_bytes(validated_simulation_meta) != _canonical_json_bytes(
            validated_expected_meta
        ):
            raise ValueError("feature tape expected simulation_meta mismatch")
    symbol_meta = payload.get("symbol_meta")
    if not isinstance(symbol_meta, list) or _symbol_dictionary(
        symbol_meta,
        ordered_codes=codes,
    ) != symbol_meta:
        raise ValueError("feature tape manifest symbol metadata is invalid")
    if payload.get("warmup_bars") != 120 or payload.get("buffer_bars") != 16:
        raise ValueError("feature tape manifest history geometry is invalid")
    if payload.get("anomaly_contract") != _anomaly_contract(schema_version):
        raise ValueError("feature tape anomaly contract is invalid")
    if payload.get("column_contract") != _column_contract(schema_version):
        raise ValueError("feature tape manifest column contract mismatch")
    block_session_count = int(payload.get("block_session_count") or 0)
    if block_session_count < 1 or block_session_count > DEFAULT_BLOCK_SESSION_COUNT:
        raise ValueError("feature tape manifest block size is invalid")
    expected_blocks = _session_blocks(
        sessions,
        block_session_count=block_session_count,
    )
    blocks = payload.get("blocks")
    if not isinstance(blocks, list) or len(blocks) != len(expected_blocks):
        raise ValueError("feature tape manifest blocks are incomplete")
    for index, (block, expected_sessions) in enumerate(zip(blocks, expected_blocks)):
        if not isinstance(block, Mapping):
            raise ValueError("feature tape block descriptor is invalid")
        expected_path = f"blocks/block-{index:04d}.bin.gz"
        path_token = str(block.get("path") or "")
        if (
            block.get("index") != index
            or block.get("sessions") != expected_sessions
            or block.get("session_fingerprint")
            != _ordered_fingerprint(expected_sessions)
            or path_token != expected_path
            or PurePosixPath(path_token).is_absolute()
            or ".." in PurePosixPath(path_token).parts
        ):
            raise ValueError("feature tape block descriptor identity is invalid")
        compressed_bytes = int(block.get("bytes") or 0)
        uncompressed_bytes = int(block.get("uncompressed_bytes") or 0)
        if (
            int(block.get("row_count") or 0) < 1
            or int(block.get("row_count") or 0)
            > len(expected_sessions) * len(codes)
            or compressed_bytes < 1
            or compressed_bytes > MAX_BLOCK_COMPRESSED_BYTES
            or uncompressed_bytes < 1
            or uncompressed_bytes > MAX_BLOCK_UNCOMPRESSED_BYTES
        ):
            raise ValueError("feature tape block descriptor geometry is invalid")
        for field in ("sha256", "uncompressed_sha256"):
            token = str(block.get(field) or "")
            if len(token) != 64 or any(value not in "0123456789abcdef" for value in token):
                raise ValueError("feature tape block descriptor hash is invalid")
    if int(validated_simulation_meta["replay_row_count"]) != sum(
        int(block["row_count"]) for block in blocks
    ):
        raise ValueError("feature tape simulation_meta replay_row_count is inconsistent")
    return payload


def iter_feature_tape_rows(
    source: Path,
    *,
    expected_base_identity: Mapping[str, Any] | None = None,
    expected_simulation_meta: Mapping[str, Any] | None = None,
    expected_tape_id: str | None = None,
) -> Iterator[dict[str, Any]]:
    source = Path(source).resolve()
    manifest = read_feature_tape_manifest(
        source,
        expected_base_identity=expected_base_identity,
        expected_simulation_meta=expected_simulation_meta,
        expected_tape_id=expected_tape_id,
    )
    codes = list(manifest.get("codes") or [])
    previous_key: tuple[str, str] | None = None
    seen_codes: set[str] = set()
    seen_sessions: set[str] = set()
    for block in manifest.get("blocks") or []:
        if not isinstance(block, Mapping):
            raise ValueError("feature tape block descriptor is invalid")
        path = source / str(block.get("path") or "")
        if path.is_symlink() or source not in path.resolve().parents:
            raise ValueError("feature tape block path is unsafe")
        if path.stat().st_size > MAX_BLOCK_COMPRESSED_BYTES:
            raise ValueError("feature tape block exceeds the compressed byte cap")
        compressed = path.read_bytes()
        if len(compressed) != int(block.get("bytes") or -1) or _sha256(
            compressed
        ) != str(block.get("sha256") or ""):
            raise ValueError("feature tape compressed block mismatch")
        raw = _read_capped_gzip(
            path,
            expected_bytes=int(block.get("uncompressed_bytes") or -1),
        )
        if _sha256(raw) != str(block.get("uncompressed_sha256") or ""):
            raise ValueError("feature tape uncompressed block mismatch")
        for row in _decode_block(
            raw,
            expected=block,
            expected_schema=str(manifest.get("schema_version") or ""),
        ):
            symbol_index = int(row.pop("symbol_index"))
            if symbol_index < 0 or symbol_index >= len(codes):
                raise ValueError("feature tape symbol index is invalid")
            row["code"] = codes[symbol_index]
            key = (str(row.get("session") or ""), row["code"])
            if previous_key is not None and key <= previous_key:
                raise ValueError("feature tape decoded rows are not ordered and unique")
            previous_key = key
            seen_sessions.add(key[0])
            seen_codes.add(key[1])
            yield row
    if seen_codes != set(codes) or seen_sessions != set(manifest["sessions"]):
        raise ValueError("feature tape decoded coverage is incomplete")


__all__ = [
    "ANOMALY_RAW_COLUMNS",
    "ANOMALY_VALUE_SCHEMA_VERSION",
    "DEFAULT_BLOCK_SESSION_COUNT",
    "LEGACY_ANOMALY_RAW_COLUMNS",
    "LEGACY_SCHEMA_VERSION",
    "MAX_TAPE_SESSION_COUNT",
    "MAX_TAPE_UNIVERSE_COUNT",
    "SCHEMA_VERSION",
    "SUPPORTED_SCHEMA_VERSIONS",
    "iter_feature_tape_rows",
    "read_feature_tape_manifest",
    "write_feature_tape",
]
