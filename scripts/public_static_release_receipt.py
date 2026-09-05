"""Seal or verify the complete static public-data tree without network access."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from domains.universe.tradable_core import tradable_core_membership_identity
from scripts.public_partial_release_policy import PartialReleaseBlocked, assess_partial_release


ROOT = Path(__file__).resolve().parents[1]
RECEIPT_VERSION = "public-static-release-v2"
PUBLIC_ARTIFACT_MAX_BYTES = 24 * 1024 * 1024
ROOT_DATA_FILES = {
    "anomaly-summary.json",
    "candidate-weight-policy.json",
    "longterm-evidence.json",
    "longterm-summary.json",
    "longterm-taxonomy.json",
    "longterm-theme-map.json",
    "manifest.json",
    "parameter-defaults.json",
    "scan-snapshot.json",
    "shortterm-simulation-summary.json",
}


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, TypeError, ValueError) as exc:
        raise RuntimeError(f"static release JSON is unreadable: {path}") from exc


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _static_files(data_root: Path) -> list[Path]:
    entries = list(data_root.rglob("*"))
    links = [path.relative_to(data_root).as_posix() for path in entries if path.is_symlink()]
    if links:
        raise RuntimeError(f"static release data tree contains symbolic links: {', '.join(links[:10])}")
    files = sorted(
        (path for path in entries if path.is_file()),
        key=lambda path: path.relative_to(data_root).as_posix(),
    )
    if not files:
        raise RuntimeError(f"static release data tree is empty: {data_root}")
    return files


def _validate_private_field_boundary(files: list[Path]) -> None:
    from scripts.verify_public_data_quality import FORBIDDEN_PUBLIC_TRADING_FIELD_PATTERN

    for path in files:
        try:
            if path.name.endswith(".json.gz"):
                with gzip.open(path, "rt", encoding="utf-8-sig") as handle:
                    raw = handle.read()
            elif path.suffix == ".json":
                raw = path.read_text(encoding="utf-8-sig")
            else:
                continue
        except (OSError, UnicodeError) as exc:
            raise RuntimeError(f"static release JSON is unreadable: {path}") from exc
        match = FORBIDDEN_PUBLIC_TRADING_FIELD_PATTERN.search(raw)
        if match:
            field = match.group(0).split(":", 1)[0]
            raise RuntimeError(f"static release contains private trading field {field}: {path}")


def _validate_partial_release(
    manifest: dict[str, Any],
    source_codes: list[str],
    accepted_codes: list[str],
) -> None:
    declared = manifest.get("partial_release")
    if declared is not None and not isinstance(declared, dict):
        raise RuntimeError("static release partial release metadata must be an object")

    rejected = declared.get("rejected", ()) if isinstance(declared, dict) else ()
    minimum = declared.get("minimum_coverage_ratio", 0.0) if isinstance(declared, dict) else 0.0
    try:
        decision = assess_partial_release(
            source_codes,
            accepted_codes,
            rejected=rejected if isinstance(rejected, list) else (),
            minimum_coverage_ratio=minimum,
        )
    except (PartialReleaseBlocked, TypeError, ValueError) as exc:
        raise RuntimeError(str(exc)) from exc

    if declared is None:
        if set(accepted_codes) != set(source_codes):
            raise RuntimeError("static release partial release metadata is missing")
        return
    expected = decision.to_manifest(include_codes="accepted_codes" in declared)
    for field, value in expected.items():
        if declared.get(field) != value:
            raise RuntimeError(f"static release partial release metadata mismatch: {field}")


def build_receipt(
    data_root: Path,
    *,
    allow_oversized_legacy_replay: bool = False,
) -> dict[str, Any]:
    root = data_root.resolve()
    scan = _read_json(root / "scan-snapshot.json")
    rows = scan.get("rows") if isinstance(scan, dict) else None
    if not isinstance(rows, list):
        raise RuntimeError("static release scan-snapshot.json must contain rows")
    source_codes = [
        str(row.get("code") or "").strip()
        for row in rows
        if isinstance(row, dict)
    ]
    membership = tradable_core_membership_identity(source_codes)

    anomaly = _read_json(root / "anomaly-summary.json")
    snapshot = anomaly.get("snapshot") if isinstance(anomaly, dict) else None
    if not isinstance(snapshot, dict):
        raise RuntimeError("static release anomaly-summary.json is missing snapshot")
    if int(snapshot.get("universe_count") or 0) != int(membership["count"]):
        raise RuntimeError("static release anomaly universe count does not match scanner membership")
    if str(snapshot.get("universe_fingerprint") or "") != str(membership["fingerprint"]):
        raise RuntimeError("static release anomaly fingerprint does not match scanner membership")

    manifest = _read_json(root / "manifest.json")
    if not isinstance(manifest, dict):
        raise RuntimeError("static release manifest.json must be an object")
    exports = manifest.get("stock_exports")
    if not isinstance(exports, list):
        raise RuntimeError("static release manifest is missing stock_exports")
    if any(not isinstance(row, dict) for row in exports):
        raise RuntimeError("static release manifest contains a non-object stock export")
    manifest_codes = [str(row.get("code") or "").strip() for row in exports]
    if len(manifest_codes) != len(set(manifest_codes)):
        raise RuntimeError("static release manifest contains duplicate stock exports")
    _validate_partial_release(manifest, source_codes, manifest_codes)
    for row in exports:
        code = str(row.get("code") or "").strip()
        if row.get("detail") != f"data/stocks/{code}.json":
            raise RuntimeError(f"static release manifest detail path is invalid: {code}")
        if row.get("chart") != f"data/stocks/{code}-chart.json":
            raise RuntimeError(f"static release manifest chart path is invalid: {code}")
        for kind in ("detail", "chart"):
            relative = str(row[kind]).removeprefix("data/")
            path = root / relative
            if not path.is_file():
                raise RuntimeError(f"static release stock artifact is missing: {relative}")
            if int(row.get(f"{kind}_bytes") or -1) != path.stat().st_size:
                raise RuntimeError(f"static release stock artifact size mismatch: {relative}")
            if str(row.get(f"{kind}_sha256") or "") != _sha256(path):
                raise RuntimeError(f"static release stock artifact hash mismatch: {relative}")

    replay = manifest.get("simulation_replay")
    feature_set = manifest.get("simulation_feature_tape_set")
    simulation_paths: set[str] = set()
    if isinstance(replay, dict) and feature_set is None:
        replay_public_path = str(replay.get("path") or "")
        if not replay_public_path.startswith("data/simulation/shortterm-replay-"):
            raise RuntimeError("static release simulation replay path is invalid")
        replay_relative_path = replay_public_path.removeprefix("data/")
        replay_path = root / replay_relative_path
        if not replay_path.is_file():
            raise RuntimeError("static release simulation replay artifact is missing")
        if int(replay.get("bytes") or -1) != replay_path.stat().st_size:
            raise RuntimeError("static release simulation replay size mismatch")
        if str(replay.get("sha256") or "") != _sha256(replay_path):
            raise RuntimeError("static release simulation replay hash mismatch")
        simulation_paths.add(replay_relative_path)
    elif isinstance(feature_set, dict) and replay is None:
        objects = feature_set.get("objects")
        if (
            feature_set.get("schema_version") != "public-shortterm-feature-tape-set-v1"
            or feature_set.get("public_simulation_only") is not True
            or feature_set.get("orders_authorized") is not False
            or not isinstance(objects, list)
            or not objects
        ):
            raise RuntimeError("static release feature-tape set is invalid")
        for row in objects:
            if not isinstance(row, dict):
                raise RuntimeError("static release feature-tape object is invalid")
            public_path = str(row.get("path") or "")
            if not public_path.startswith("data/simulation/feature-tape-sets/"):
                raise RuntimeError("static release feature-tape object path is invalid")
            relative_path = public_path.removeprefix("data/")
            if relative_path in simulation_paths:
                raise RuntimeError("static release feature-tape object is duplicated")
            path = root / relative_path
            if (
                not path.is_file()
                or int(row.get("bytes") or -1) != path.stat().st_size
                or str(row.get("sha256") or "") != _sha256(path)
            ):
                raise RuntimeError("static release feature-tape object mismatch")
            simulation_paths.add(relative_path)
    else:
        raise RuntimeError("static release manifest simulation delivery is ambiguous")

    file_rows: list[dict[str, Any]] = []
    tree_digest = hashlib.sha256()
    files = _static_files(root)
    actual_paths = {path.relative_to(root).as_posix() for path in files}
    expected_paths = set(ROOT_DATA_FILES)
    for code in manifest_codes:
        expected_paths.add(f"stocks/{code}.json")
        expected_paths.add(f"stocks/{code}-chart.json")
    expected_paths.update(simulation_paths)
    if actual_paths != expected_paths:
        unexpected = sorted(actual_paths - expected_paths)
        missing = sorted(expected_paths - actual_paths)
        raise RuntimeError(
            "static release file inventory mismatch. "
            f"unexpected={unexpected[:10]} missing={missing[:10]}"
        )
    _validate_private_field_boundary(files)
    for path in files:
        relative = path.relative_to(root).as_posix()
        size = path.stat().st_size
        legacy_replay_allowed = bool(
            allow_oversized_legacy_replay
            and re.fullmatch(r"simulation/shortterm-replay-[0-9a-f]{16}\.json", relative)
        )
        if size > PUBLIC_ARTIFACT_MAX_BYTES and not legacy_replay_allowed:
            raise RuntimeError(
                "static release artifact exceeds the Cloudflare Pages per-file limit: "
                f"{relative}={size}>{PUBLIC_ARTIFACT_MAX_BYTES}"
            )
        digest = _sha256(path)
        file_rows.append({"path": relative, "size": size, "sha256": digest})
        tree_digest.update(f"{relative}\0{size}\0{digest}\n".encode("utf-8"))
    return {
        "version": RECEIPT_VERSION,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "file_count": len(file_rows),
        "tree_sha256": tree_digest.hexdigest(),
        "universe_count": membership["count"],
        "universe_fingerprint": membership["fingerprint"],
        "anomaly_snapshot_id": str(snapshot.get("snapshot_id") or ""),
        "anomaly_as_of_date": str(snapshot.get("as_of_date") or ""),
        "files": file_rows,
    }


def write_receipt(data_root: Path, receipt_path: Path) -> dict[str, Any]:
    payload = build_receipt(data_root)
    target = receipt_path.resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(target.suffix + ".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, target)
    return payload


def verify_receipt(
    data_root: Path,
    receipt_path: Path,
    *,
    allow_oversized_legacy_replay: bool = False,
) -> dict[str, Any]:
    expected = _read_json(receipt_path.resolve())
    if not isinstance(expected, dict) or expected.get("version") != RECEIPT_VERSION:
        raise RuntimeError("static release receipt version is invalid")
    observed = build_receipt(
        data_root,
        allow_oversized_legacy_replay=allow_oversized_legacy_replay,
    )
    for field in (
        "file_count",
        "tree_sha256",
        "universe_count",
        "universe_fingerprint",
        "anomaly_snapshot_id",
        "anomaly_as_of_date",
        "files",
    ):
        if observed.get(field) != expected.get(field):
            raise RuntimeError(f"static release receipt mismatch: {field}")
    return observed


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("write", "verify"))
    parser.add_argument("--data-root", type=Path, required=True)
    parser.add_argument(
        "--receipt",
        type=Path,
        default=ROOT / "cache" / "public_static_release_receipt.json",
    )
    parser.add_argument("--allow-oversized-legacy-replay", action="store_true")
    args = parser.parse_args()
    payload = (
        write_receipt(args.data_root, args.receipt)
        if args.action == "write"
        else verify_receipt(
            args.data_root,
            args.receipt,
            allow_oversized_legacy_replay=bool(args.allow_oversized_legacy_replay),
        )
    )
    print(
        json.dumps(
            {
                "ok": True,
                "action": args.action,
                "receipt": str(args.receipt.resolve()),
                "file_count": payload["file_count"],
                "tree_sha256": payload["tree_sha256"],
                "universe_count": payload["universe_count"],
                "universe_fingerprint": payload["universe_fingerprint"],
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
