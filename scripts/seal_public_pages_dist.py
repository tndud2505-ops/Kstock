from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from scripts.resolve_public_release_validation_profile import image_source_authority


RECEIPT_VERSION = 1
RELEASE_MARKER_NAME = "release-marker.json"


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _sha256_tree(root: Path, *, excluded: set[Path]) -> tuple[str, int]:
    digest = hashlib.sha256()
    files = [path for path in root.rglob("*") if path.is_file() and path.resolve() not in excluded]
    for path in sorted(files, key=lambda item: item.relative_to(root).as_posix()):
        relative = path.relative_to(root).as_posix().encode("utf-8")
        digest.update(len(relative).to_bytes(4, "big"))
        digest.update(relative)
        size = path.stat().st_size
        digest.update(size.to_bytes(8, "big"))
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
    return digest.hexdigest(), len(files)


def _asset_inventory(dist_root: Path) -> tuple[str, list[dict[str, Any]]]:
    candidates = []
    index_path = dist_root / "index.html"
    if index_path.is_file():
        candidates.append(index_path)
    assets_root = dist_root / "assets"
    if assets_root.is_dir():
        candidates.extend(path for path in assets_root.rglob("*") if path.is_file())
    if not candidates:
        raise FileNotFoundError("release assets are missing")
    digest = hashlib.sha256()
    descriptors: list[dict[str, Any]] = []
    for path in sorted(candidates, key=lambda item: item.relative_to(dist_root).as_posix()):
        relative = path.relative_to(dist_root).as_posix()
        content_sha256 = _sha256_file(path)
        size = path.stat().st_size
        encoded = relative.encode("utf-8")
        digest.update(len(encoded).to_bytes(4, "big"))
        digest.update(encoded)
        digest.update(size.to_bytes(8, "big"))
        digest.update(bytes.fromhex(content_sha256))
        descriptors.append({"path": relative, "bytes": size, "sha256": content_sha256})
    return digest.hexdigest(), descriptors


def _load_receipt(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("release receipt must be a JSON object")
    return payload


def _current_fingerprints(dist_root: Path, data_root: Path, receipt_path: Path) -> dict[str, Any]:
    manifest_path = data_root / "manifest.json"
    scan_path = data_root / "scan-snapshot.json"
    for required in (dist_root, manifest_path, scan_path):
        if not required.exists():
            raise FileNotFoundError(f"required release artifact is missing: {required}")
    dist_sha256, file_count = _sha256_tree(dist_root, excluded={receipt_path.resolve()})
    data_sha256, data_file_count = _sha256_tree(data_root, excluded=set())
    asset_sha256, asset_files = _asset_inventory(dist_root)
    return {
        "dist_sha256": dist_sha256,
        "file_count": file_count,
        "data_sha256": data_sha256,
        "data_file_count": data_file_count,
        "manifest_sha256": _sha256_file(manifest_path),
        "scan_snapshot_sha256": _sha256_file(scan_path),
        "asset_sha256": asset_sha256,
        "asset_file_count": len(asset_files),
        "asset_files": asset_files,
    }


def create_receipt(args: argparse.Namespace) -> dict[str, Any]:
    authority = image_source_authority(ROOT, args.git_commit)
    data_sha256, data_file_count = _sha256_tree(args.data_root, excluded=set())
    source_data_sha256 = ""
    source_data_file_count = 0
    if args.source_data_root is not None:
        if not args.source_data_root.is_dir():
            raise FileNotFoundError(f"source data root is missing: {args.source_data_root}")
        source_data_sha256, source_data_file_count = _sha256_tree(
            args.source_data_root,
            excluded=set(),
        )
    partial_release: dict[str, Any] = {}
    if args.quality_report is not None:
        quality_report = _load_receipt(args.quality_report)
        candidate = quality_report.get("partial_release")
        if quality_report.get("ok") is not True or not isinstance(candidate, dict):
            raise ValueError("quality report has no successful partial-release decision")
        partial_release = candidate
    partial_status = str(partial_release.get("status") or "complete")
    partial_accepted_count = int(partial_release.get("accepted_count") or data_file_count)
    partial_rejected_count = int(partial_release.get("rejected_count") or 0)
    asset_sha256, asset_files = _asset_inventory(args.dist_root)
    marker_path = args.dist_root / RELEASE_MARKER_NAME
    marker = {
        "version": RECEIPT_VERSION,
        **authority,
        "git_commit": args.git_commit,
        "deployment_mode": args.deployment_mode,
        "validation_profile": args.validation_profile,
        "data_sha256": data_sha256,
        "data_file_count": data_file_count,
        "asset_sha256": asset_sha256,
        "asset_file_count": len(asset_files),
        "asset_files": asset_files,
        "partial_release_status": partial_status,
        "partial_release_accepted_count": partial_accepted_count,
        "partial_release_rejected_count": partial_rejected_count,
    }
    marker_path.write_text(json.dumps(marker, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    fingerprints = _current_fingerprints(args.dist_root, args.data_root, args.receipt)
    payload = {
        "version": RECEIPT_VERSION,
        **authority,
        "git_commit": args.git_commit,
        "git_branch": args.git_branch,
        "deployment_mode": args.deployment_mode,
        "validation_profile": args.validation_profile,
        "static_only": bool(args.static_only),
        "built_at": datetime.now(timezone.utc).isoformat(),
        "source_data_sha256": source_data_sha256,
        "source_data_file_count": source_data_file_count,
        "partial_release": partial_release,
        "partial_release_status": partial_status,
        "partial_release_accepted_count": partial_accepted_count,
        "partial_release_rejected_count": partial_rejected_count,
        **fingerprints,
    }
    args.receipt.parent.mkdir(parents=True, exist_ok=True)
    args.receipt.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


def verify_receipt(args: argparse.Namespace) -> dict[str, Any]:
    if not args.receipt.is_file():
        raise FileNotFoundError(f"release receipt is missing: {args.receipt}")
    receipt = _load_receipt(args.receipt)
    if receipt.get("version") != RECEIPT_VERSION:
        raise ValueError(f"unsupported release receipt version: {receipt.get('version')}")
    if args.git_commit and receipt.get("git_commit") != args.git_commit:
        raise ValueError(
            f"git_commit mismatch: receipt={receipt.get('git_commit')} expected={args.git_commit}"
        )
    current = _current_fingerprints(args.dist_root, args.data_root, args.receipt)
    for field, actual in current.items():
        if receipt.get(field) != actual:
            raise ValueError(f"{field} mismatch: receipt={receipt.get(field)} actual={actual}")
    marker_path = args.dist_root / RELEASE_MARKER_NAME
    marker = _load_receipt(marker_path)
    for field in (
        "version",
        "git_commit",
        "approved_main_commit",
        "deployment_mode",
        "validation_profile",
        "data_sha256",
        "data_file_count",
        "asset_sha256",
        "asset_file_count",
        "asset_files",
        "partial_release_status",
        "partial_release_accepted_count",
        "partial_release_rejected_count",
    ):
        if marker.get(field) != receipt.get(field):
            raise ValueError(f"release marker {field} mismatch")
    return receipt


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Seal or verify a KSTOCK public release dist.")
    parser.add_argument("--verify", action="store_true")
    parser.add_argument("--dist-root", type=Path, required=True)
    parser.add_argument("--data-root", type=Path, required=True)
    parser.add_argument("--source-data-root", type=Path, default=None)
    parser.add_argument("--quality-report", type=Path, default=None)
    parser.add_argument("--receipt", type=Path, required=True)
    parser.add_argument("--git-commit", default="")
    parser.add_argument("--git-branch", default="")
    parser.add_argument("--deployment-mode", choices=("preview", "production"), default="preview")
    parser.add_argument("--validation-profile", choices=("ui-fast", "full"), default="full")
    parser.add_argument("--static-only", action="store_true")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    args.dist_root = args.dist_root.resolve()
    args.data_root = args.data_root.resolve()
    if args.source_data_root is not None:
        args.source_data_root = args.source_data_root.resolve()
    if args.quality_report is not None:
        args.quality_report = args.quality_report.resolve()
    args.receipt = args.receipt.resolve()
    try:
        payload = verify_receipt(args) if args.verify else create_receipt(args)
    except Exception as exc:  # noqa: BLE001 - one concise release-gate error is intentional.
        print(f"{type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(payload, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
