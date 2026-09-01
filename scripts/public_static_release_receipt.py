"""Seal or verify the complete static public-data tree without network access."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from domains.universe.tradable_core import tradable_core_membership_identity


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
    membership = tradable_core_membership_identity(
        str(row.get("code") or "").strip()
        for row in rows
        if isinstance(row, dict)
    )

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
    if set(manifest_codes) != set(membership["codes"]):
        raise RuntimeError("static release manifest membership does not match scanner membership")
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

    disclosure_paths: set[str] = set()
    disclosure_summary = manifest.get("disclosures")
    if isinstance(disclosure_summary, dict) and disclosure_summary.get("status") == "available":
        if int(disclosure_summary.get("symbol_count") or 0) != int(membership["count"]):
            raise RuntimeError("static release disclosure membership count mismatch")
        disclosure_manifest = _read_json(root / "disclosures" / "manifest.json")
        if (
            not isinstance(disclosure_manifest, dict)
            or disclosure_manifest.get("source") != "OpenDART"
            or int(disclosure_manifest.get("symbol_count") or 0) != int(membership["count"])
        ):
            raise RuntimeError("static release disclosure manifest mismatch")
        disclosure_paths.add("disclosures/manifest.json")
        for code in membership["codes"]:
            relative = f"disclosures/{code}.json"
            payload = _read_json(root / relative)
            if not isinstance(payload, dict) or str(payload.get("code") or "") != code:
                raise RuntimeError(f"static release disclosure identity mismatch: {code}")
            disclosure_paths.add(relative)

    replay = manifest.get("simulation_replay")
    feature_set = manifest.get("simulation_feature_tape_set")
    simulation_paths: set[str] = set()
    rs_paths: set[str] = set()
    artifact_hashes = manifest.get("artifact_hashes")
    if isinstance(artifact_hashes, dict):
        for public_path, descriptor in artifact_hashes.items():
            if not str(public_path).startswith("data/rs-analysis"):
                continue
            if (
                not isinstance(descriptor, dict)
                or descriptor.get("path") != public_path
                or re.fullmatch(r"data/rs-analysis(?:\.json|/[a-z0-9_]+\.json)", str(public_path)) is None
            ):
                raise RuntimeError("static release RS lead-lag descriptor is invalid")
            relative = str(public_path).removeprefix("data/")
            path = root / relative
            if (
                not path.is_file()
                or int(descriptor.get("bytes") or -1) != path.stat().st_size
                or str(descriptor.get("sha256") or "") != _sha256(path)
            ):
                raise RuntimeError(f"static release RS lead-lag artifact mismatch: {relative}")
            rs_paths.add(relative)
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
    for code in membership["codes"]:
        expected_paths.add(f"stocks/{code}.json")
        expected_paths.add(f"stocks/{code}-chart.json")
    expected_paths.update(disclosure_paths)
    expected_paths.update(rs_paths)
    expected_paths.update(simulation_paths)
    if actual_paths != expected_paths:
        unexpected = sorted(actual_paths - expected_paths)
        missing = sorted(expected_paths - actual_paths)
        raise RuntimeError(
            "static release file inventory mismatch. "
            f"unexpected={unexpected[:10]} missing={missing[:10]}"
        )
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
