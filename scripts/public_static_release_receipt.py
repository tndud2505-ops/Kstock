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
# https://developers.cloudflare.com/pages/platform/limits/#file-size
PUBLIC_ARTIFACT_MAX_BYTES = 25 * 1024 * 1024
ROOT_DATA_FILES = {
    "anomaly-summary.json",
    "longterm-evidence.json",
    "longterm-summary.json",
    "longterm-taxonomy.json",
    "longterm-theme-map.json",
    "manifest.json",
    "parameter-defaults.json",
    "scan-snapshot.json",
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
                raw = path.read_text(encoding="utf-8-sig", errors="replace" if path.parent.name == "disclosures" else "strict")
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


def _core_identity(root: Path) -> tuple[list[str], dict[str, Any], dict[str, Any]]:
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
    return source_codes, membership, snapshot


def _file_inventory(root: Path, files: list[Path]) -> tuple[list[dict[str, Any]], str]:
    rows = []
    digest = hashlib.sha256()
    for path in files:
        relative = path.relative_to(root).as_posix()
        size = path.stat().st_size
        if size > PUBLIC_ARTIFACT_MAX_BYTES:
            raise RuntimeError(
                "static release artifact exceeds the Cloudflare Pages per-file limit: "
                f"{relative}={size}>{PUBLIC_ARTIFACT_MAX_BYTES}"
            )
        content_hash = _sha256(path)
        rows.append({"path": relative, "size": size, "sha256": content_hash})
        digest.update(f"{relative}\0{size}\0{content_hash}\n".encode("utf-8"))
    return rows, digest.hexdigest()


def build_receipt(
    data_root: Path,
    *,
    allow_oversized_legacy_replay: bool = False,
) -> dict[str, Any]:
    root = data_root.resolve()
    source_codes, membership, snapshot = _core_identity(root)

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

    files = _static_files(root)
    actual_paths = {path.relative_to(root).as_posix() for path in files}
    expected_paths = set(ROOT_DATA_FILES)
    from scripts.export_public_stock_disclosures import DISCLOSURE_INDEX_PATH, inspect_disclosure_artifacts
    disclosures = inspect_disclosure_artifacts(root, manifest, manifest_codes)
    if DISCLOSURE_INDEX_PATH in (manifest.get("artifact_hashes") or {}):
        expected_paths.add("disclosures/index.json")
    # Seal optional quarantined bytes too so the verified dist can safely remove
    # them after the quality pass, without weakening declared hash integrity.
    expected_paths.update(path.removeprefix("data/") for path in disclosures["accepted"])
    expected_paths.update(row["artifact"].removeprefix("data/") for row in disclosures["quarantined"])
    company_descriptor = (manifest.get("artifact_hashes") or {}).get("data/company-fundamentals.json")
    if company_descriptor is not None:
        from scripts.verify_public_data_quality import _validate_artifact_descriptor
        from domains.market_data.public_company_fundamentals import validate_public_company_fundamentals

        _validate_artifact_descriptor(root, company_descriptor, expected_public_path="data/company-fundamentals.json")
        validate_public_company_fundamentals(_read_json(root / "company-fundamentals.json"), manifest_codes)
        expected_paths.add("company-fundamentals.json")
    company_descriptor = (manifest.get("artifact_hashes") or {}).get("data/company-financials.json")
    if company_descriptor is not None:
        from scripts.verify_public_data_quality import _validate_artifact_descriptor
        from domains.market_data.public_company_financials import validate_public_company_financials

        _validate_artifact_descriptor(root, company_descriptor, expected_public_path="data/company-financials.json")
        validate_public_company_financials(_read_json(root / "company-financials.json"), manifest_codes)
        expected_paths.add("company-financials.json")
    from domains.market_data.public_chart_history import validate_exported_histories
    expected_paths.update(validate_exported_histories(root, manifest))
    if manifest.get("chart_analysis") is not None:
        from scripts.verify_chart_analysis import validate_chart_analysis
        from scripts.verify_public_data_quality import _validate_artifact_descriptor

        try:
            analysis = manifest["chart_analysis"]
            descriptor = analysis["descriptor"]
            if descriptor != manifest["artifact_hashes"]["data/chart-analysis.json"]:
                raise ValueError("chart analysis index descriptors disagree")
            _validate_artifact_descriptor(
                root, descriptor, expected_public_path="data/chart-analysis.json",
            )
            # Reuse the exporter contract for membership, immutable detail paths,
            # hashes and input identity. Unavailable stocks remain admissible.
            validate_chart_analysis(root)
            expected_paths.add("chart-analysis.json")
            if analysis.get("search_history"):
                expected_paths.add(analysis["search_history"]["path"].removeprefix("data/"))
            expected_paths.update(
                row["path"].removeprefix("data/") for row in analysis["details"]
            )
        except (ValueError, KeyError, TypeError, AttributeError, OSError) as exc:
            raise RuntimeError(f"static release chart analysis is invalid: {exc}") from exc
    for code in manifest_codes:
        expected_paths.add(f"stocks/{code}.json")
        expected_paths.add(f"stocks/{code}-chart.json")
    if actual_paths != expected_paths:
        unexpected = sorted(actual_paths - expected_paths)
        missing = sorted(expected_paths - actual_paths)
        raise RuntimeError(
            "static release file inventory mismatch. "
            f"unexpected={unexpected[:10]} missing={missing[:10]}"
        )
    _validate_private_field_boundary(files)
    file_rows, tree_digest = _file_inventory(root, files)
    return {
        "version": RECEIPT_VERSION,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "file_count": len(file_rows),
        "tree_sha256": tree_digest,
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
    # This receipt was produced by the fully validating writer. Verify exact
    # bytes instead of recomputing every stock's chart geometry on each copy.
    # Source-quality validation remains responsible for full calculation QA.
    root = data_root.resolve()
    files = _static_files(root)
    actual_paths = {path.relative_to(root).as_posix() for path in files}
    if not ROOT_DATA_FILES.issubset(actual_paths):
        raise RuntimeError("static release is missing required core indexes")
    file_rows, tree_digest = _file_inventory(root, files)
    # Comparing enumerated actual paths also rejects unsafe or duplicate receipt
    # paths without ever opening a path supplied by the receipt.
    if file_rows != expected.get("files"):
        raise RuntimeError("static release receipt mismatch: files")
    _validate_private_field_boundary(files)
    _, membership, snapshot = _core_identity(root)
    observed = {
        "version": RECEIPT_VERSION,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "file_count": len(file_rows),
        "tree_sha256": tree_digest,
        "universe_count": membership["count"],
        "universe_fingerprint": membership["fingerprint"],
        "anomaly_snapshot_id": str(snapshot.get("snapshot_id") or ""),
        "anomaly_as_of_date": str(snapshot.get("as_of_date") or ""),
        "files": file_rows,
    }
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
                "anomaly_snapshot_id": payload["anomaly_snapshot_id"],
                "anomaly_as_of_date": payload["anomaly_as_of_date"],
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
