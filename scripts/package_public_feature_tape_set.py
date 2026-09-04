from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import stat
import sys
import tempfile
from pathlib import Path, PurePosixPath
from typing import Any, Mapping, Sequence


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from domains.recommendation.shortterm_feature_tape import read_feature_tape_manifest
from domains.recommendation.shortterm_feature_tape_set import (
    iter_feature_tape_set_rows,
    read_feature_tape_set_manifest,
)
from domains.recommendation.simulation_service import (
    validate_shortterm_simulation_base_identity,
)
from domains.strategy_parameters.promotion_policy import write_json_atomic
from domains.universe.active_universe import load_active_universe
from scripts.build_partitioned_shortterm_feature_tape import (
    RECEIPT_FILENAME,
    RECEIPT_SCHEMA_VERSIONS,
)


SCHEMA_VERSION = "public-shortterm-feature-tape-set-v1"
DELIVERY = "pages-feature-tape-set-v1"
DEFAULT_DESCRIPTOR = ROOT / "cache" / "public_feature_tape_set_descriptor.json"
DEFAULT_LEGACY_BASE = ROOT / "cache" / "public_shortterm_simulation_base.json"
MAX_OBJECT_BYTES = 64 * 1024 * 1024
MAX_OBJECT_COUNT = 128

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
    "gap20",
    "gap60",
    "atr",
    "vol_ratio",
    "stop_loss",
    "target_1",
)
_ANOMALY_FLOAT_FIELDS = (
    "short_trade_ratio",
    "short_trade_ratio_5d",
    "short_trade_ratio_20d",
    "short_trade_value_ratio",
    "short_trade_value_40d_multiple",
    "loan_change_5d_pct",
)


def _canonical_bytes(value: Any) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def _sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _sha256_file(path: Path) -> tuple[int, str]:
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(1024 * 1024)
            if not chunk:
                break
            size += len(chunk)
            if size > MAX_OBJECT_BYTES:
                raise ValueError("public feature-tape object exceeds its byte cap")
            digest.update(chunk)
    return size, digest.hexdigest()


def _is_link_or_reparse(path: Path) -> bool:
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


def _safe_relative(value: str) -> str:
    path = PurePosixPath(str(value))
    if path.is_absolute() or ".." in path.parts or not path.parts:
        raise ValueError("public feature-tape object path is unsafe")
    return path.as_posix()


def _load_json(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError("public feature-tape JSON is unreadable") from exc
    if not isinstance(payload, dict):
        raise ValueError("public feature-tape JSON must be an object")
    return payload


def _materialized_simulation_base_payload(
    *,
    source_root: Path,
) -> tuple[dict[str, Any], dict[str, Any]]:
    manifest_path = Path(source_root).resolve() / "manifest.json"
    manifest = read_feature_tape_set_manifest(manifest_path)
    identity = dict(manifest["global_base_identity"])
    meta = dict(manifest["global_simulation_meta"])
    symbol_meta = [dict(row) for row in manifest["global_symbol_meta"]]
    codes = [str(row["code"]) for row in symbol_meta]
    names = {str(row["code"]): str(row.get("name") or "") for row in symbol_meta}
    replay_rows: dict[str, list[dict[str, Any]]] = {code: [] for code in codes}
    anomaly_rows: dict[str, list[dict[str, Any]]] = {code: [] for code in codes}
    decoded_count = 0
    decoded_anomaly_count = 0
    for raw in iter_feature_tape_set_rows(
        manifest_path,
        expected_set_id=str(manifest["set_id"]),
    ):
        code = str(raw.get("code") or "")
        if code not in replay_rows:
            raise ValueError("public feature-tape row membership is invalid")
        replay_rows[code].append(
            {
                "date": str(raw["session"]),
                **{field: raw.get(field) for field in _REPLAY_FLOAT_FIELDS},
                "trade_setup": str(raw.get("trade_setup") or "none"),
                "trade_side": str(raw.get("trade_side") or ""),
            }
        )
        decoded_count += 1
        anomaly_status = str(raw.get("anomaly_availability_status") or "")
        if anomaly_status != "unavailable":
            anomaly_rows[code].append(
                {
                    "date": str(raw["session"]),
                    **{
                        field: raw.get(field)
                        for field in _ANOMALY_FLOAT_FIELDS
                        if field in raw
                    },
                    "net_short_as_of_date": None,
                    "net_short_balance_ratio": None,
                    "net_short_balance_change_5d_pct": None,
                    "availability_status": anomaly_status,
                }
            )
            decoded_anomaly_count += 1
    expected_rows = int(manifest["row_count"])
    if (
        decoded_count != expected_rows
        or decoded_count != int(meta.get("replay_row_count") or -1)
        or any(not replay_rows[code] for code in codes)
    ):
        raise ValueError("materialized simulation replay coverage mismatch")
    if decoded_anomaly_count != int(meta.get("anomaly_history_row_count") or 0):
        raise ValueError("materialized simulation anomaly coverage mismatch")
    payload = {
        "schema_version": int(identity["schema_version"]),
        "base_id": str(identity["base_id"]),
        "max_window": "1y",
        "symbol_meta": symbol_meta,
        "replays": [
            {"code": code, "name": names[code], "rows": replay_rows[code]}
            for code in codes
        ],
        "anomaly_history": [
            {"code": code, "rows": anomaly_rows[code]}
            for code in codes
            if anomaly_rows[code]
        ],
        "meta": meta,
    }
    sealed = validate_shortterm_simulation_base_identity(payload)
    for field in (
        "base_id",
        "schema_version",
        "simulation_logic_version",
        "rs_scoring_version",
        "universe_id",
        "universe_count",
        "membership_fingerprint",
        "snapshot_scanned_at",
    ):
        if sealed.get(field) != identity.get(field):
            raise ValueError("materialized simulation base identity mismatch")
    return payload, sealed


def materialize_public_shortterm_simulation_base(
    *,
    source_root: Path,
    destination_path: Path,
) -> dict[str, Any]:
    payload, sealed = _materialized_simulation_base_payload(source_root=source_root)
    destination = Path(destination_path)
    if destination.is_file():
        try:
            current = _load_json(destination)
            current_seal = validate_shortterm_simulation_base_identity(current)
        except ValueError:
            current_seal = {}
        if (
            current_seal.get("canonical_payload_sha256")
            == sealed["canonical_payload_sha256"]
        ):
            return {**sealed, "path": str(destination), "materialized": False}
    write_json_atomic(destination, payload)
    verified = _load_json(destination)
    verified_seal = validate_shortterm_simulation_base_identity(verified)
    if verified != payload or verified_seal != sealed:
        raise ValueError("materialized simulation base post-write verification failed")
    return {**sealed, "path": str(destination), "materialized": True}


def _expected_inventory(source_root: Path, manifest: Mapping[str, Any]) -> list[str]:
    paths = ["manifest.json", RECEIPT_FILENAME]
    for partition in manifest.get("partitions") or []:
        if not isinstance(partition, Mapping):
            raise ValueError("public feature-tape partition descriptor is invalid")
        partition_path = _safe_relative(str(partition.get("path") or ""))
        child_root = source_root / Path(partition_path)
        child = read_feature_tape_manifest(
            child_root,
            expected_tape_id=str(partition.get("tape_id") or ""),
        )
        paths.append(f"{partition_path}/manifest.json")
        for block in child.get("blocks") or []:
            paths.append(f"{partition_path}/{_safe_relative(str(block['path']))}")
    normalized = sorted(set(paths))
    if len(normalized) != len(paths) or len(normalized) > MAX_OBJECT_COUNT:
        raise ValueError("public feature-tape inventory is invalid")
    observed = sorted(
        path.relative_to(source_root).as_posix()
        for path in source_root.rglob("*")
        if path.is_file()
    )
    if observed != normalized:
        raise ValueError("public feature-tape source inventory is not exact")
    for path in source_root.rglob("*"):
        if _is_link_or_reparse(path):
            raise ValueError("public feature-tape source contains a link or reparse")
    return normalized


def build_public_feature_tape_set_descriptor(
    *,
    manifest: Mapping[str, Any],
    objects: Sequence[Mapping[str, Any]],
    active: Mapping[str, Any],
    public_prefix: str,
    source_shadow_artifact_fingerprint: str,
) -> dict[str, Any]:
    set_id = str(manifest.get("set_id") or "")
    membership = str(manifest.get("ordered_codes_sha256") or "")
    if (
        int(manifest.get("universe_count") or 0)
        != int(active.get("universe_count") or 0)
        or membership != active.get("membership_fingerprint")
    ):
        raise ValueError("public feature-tape active membership mismatch")
    normalized_objects = [dict(row) for row in objects]
    if not normalized_objects or normalized_objects[0].get("relative_path") != "manifest.json":
        raise ValueError("public feature-tape manifest object is missing")
    prefix = public_prefix.rstrip("/")
    descriptor: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "delivery": DELIVERY,
        "public_simulation_only": True,
        "orders_authorized": False,
        "set_id": set_id,
        "active_universe_artifact_id": active.get("artifact_id"),
        "source_shadow_artifact_fingerprint": source_shadow_artifact_fingerprint,
        "universe_count": int(manifest["universe_count"]),
        "membership_fingerprint": membership,
        "session_count": int(manifest["session_count"]),
        "row_count": int(manifest["row_count"]),
        "partition_count": len(manifest.get("partitions") or []),
        "partition_semantics": "storage_only_global_session_reducer_required",
        "objects": [
            {
                **row,
                "path": f"{prefix}/{row['relative_path']}",
            }
            for row in normalized_objects
        ],
    }
    feature_tape_schema_version = manifest.get("feature_tape_schema_version")
    if feature_tape_schema_version is not None:
        descriptor["feature_tape_schema_version"] = str(
            feature_tape_schema_version
        )
    descriptor["descriptor_id"] = _sha256_bytes(_canonical_bytes(descriptor))
    return descriptor


def package_public_feature_tape_set(
    *,
    source_root: Path,
    public_data_root: Path,
    active_universe_path: Path,
    descriptor_path: Path,
    legacy_base_path: Path | None = None,
) -> dict[str, Any]:
    source = Path(source_root).resolve()
    if not source.is_dir() or _is_link_or_reparse(source):
        raise ValueError("public feature-tape source root is unsafe")
    manifest = read_feature_tape_set_manifest(source / "manifest.json")
    active = load_active_universe(active_universe_path)
    if (
        int(manifest.get("universe_count") or 0) != int(active["universe_count"])
        or manifest.get("ordered_codes_sha256") != active["membership_fingerprint"]
    ):
        raise ValueError("public feature-tape set does not match the active universe")
    receipt = _load_json(source / RECEIPT_FILENAME)
    receipt_body = dict(receipt)
    receipt_id = str(receipt_body.pop("receipt_id", ""))
    source_shadow_fingerprint = str(
        receipt_body.get("shadow_universe_artifact_fingerprint") or ""
    )
    if (
        receipt_body.get("schema_version") not in RECEIPT_SCHEMA_VERSIONS
        or receipt_id != _sha256_bytes(_canonical_bytes(receipt_body))
        or receipt_body.get("set_id") != manifest.get("set_id")
        or int(receipt_body.get("universe_count") or 0) != active["universe_count"]
        or receipt_body.get("shadow_membership_fingerprint")
        != active["membership_fingerprint"]
        or source_shadow_fingerprint
        != active["source_shadow_artifact_fingerprint"]
        or len(source_shadow_fingerprint) != 64
        or any(value not in "0123456789abcdef" for value in source_shadow_fingerprint)
    ):
        raise ValueError("public feature-tape build receipt is invalid")
    inventory = _expected_inventory(source, manifest)
    if legacy_base_path is None:
        row_count = sum(1 for _ in iter_feature_tape_set_rows(source / "manifest.json"))
        if row_count != int(manifest.get("row_count") or -1):
            raise ValueError("public feature-tape decoded row count mismatch")
    else:
        # Materialization fully decodes and seals every row.  Reuse that pass so
        # large adopted sets are not decoded twice during packaging.
        materialize_public_shortterm_simulation_base(
            source_root=source,
            destination_path=legacy_base_path,
        )

    set_id = str(manifest["set_id"])
    relative_prefix = f"simulation/feature-tape-sets/{set_id}"
    destination = Path(public_data_root).resolve() / Path(relative_prefix)
    destination.parent.mkdir(parents=True, exist_ok=True)
    objects: list[dict[str, Any]] = []
    for relative in inventory:
        size, sha256 = _sha256_file(source / Path(relative))
        objects.append(
            {
                "relative_path": relative,
                "bytes": size,
                "sha256": sha256,
            }
        )
    objects.sort(key=lambda row: (row["relative_path"] != "manifest.json", row["relative_path"]))

    if destination.exists():
        observed = sorted(
            path.relative_to(destination).as_posix()
            for path in destination.rglob("*")
            if path.is_file()
        )
        if observed != sorted(str(row["relative_path"]) for row in objects):
            raise ValueError("public feature-tape immutable inventory conflicts")
        for row in objects:
            target = destination / Path(str(row["relative_path"]))
            size, sha256 = _sha256_file(target)
            if size != row["bytes"] or sha256 != row["sha256"]:
                raise ValueError("public feature-tape immutable destination conflicts")
    else:
        with tempfile.TemporaryDirectory(
            prefix=".feature-tape-set-", dir=destination.parent
        ) as temporary_dir:
            # The temporary directory is already unique. Keeping the 64-byte set
            # identity out of the staging path also avoids legacy Windows path
            # length failures while preserving the immutable final namespace.
            staging = Path(temporary_dir) / "s"
            for row in objects:
                relative = Path(str(row["relative_path"]))
                output = staging / relative
                output.parent.mkdir(parents=True, exist_ok=True)
                with (source / relative).open("rb") as reader, output.open("xb") as writer:
                    shutil.copyfileobj(reader, writer, length=1024 * 1024)
            os.rename(staging, destination)
    descriptor = build_public_feature_tape_set_descriptor(
        manifest=manifest,
        objects=objects,
        active=active,
        public_prefix=f"data/{relative_prefix}",
        source_shadow_artifact_fingerprint=source_shadow_fingerprint,
    )
    write_json_atomic(descriptor_path, descriptor)
    return descriptor


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", type=Path, required=True)
    parser.add_argument("--public-data-root", type=Path, required=True)
    parser.add_argument("--active-universe", type=Path, required=True)
    parser.add_argument("--descriptor", type=Path, default=DEFAULT_DESCRIPTOR)
    parser.add_argument("--legacy-base", type=Path, default=DEFAULT_LEGACY_BASE)
    args = parser.parse_args()
    descriptor = package_public_feature_tape_set(
        source_root=args.source_root,
        public_data_root=args.public_data_root,
        active_universe_path=args.active_universe,
        descriptor_path=args.descriptor,
        legacy_base_path=args.legacy_base,
    )
    print(json.dumps(descriptor, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
