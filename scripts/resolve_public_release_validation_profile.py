from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from shared.analysis.chart_factors import SOURCE_PATHS


SENSITIVE_PREFIXES = (
    "public-web/public/data/",
    "domains/",
    "platform/api/",
    "platform/persistence/",
    "shared/models/",
    "ui-shared/types/publicSignals.ts",
    "ui-shared/types/publicParameters.ts",
    "ui-shared/adapters/",
    "ui-shared/lib/",
    "ui-shared/utils/anomalySimulationSettings.ts",
    "ui-shared/utils/publicParameterSettings.ts",
    "ui-shared/utils/userScore.mjs",
    "ui-shared/utils/userScore.ts",
    "scripts/export_public_pages_static_snapshots.py",
    "scripts/export_public_pages_static_snapshots.ps1",
    "scripts/verify_public_data_quality.py",
    "scripts/precompute_public_chart_analysis.py",
    "scripts/precompute_public_chart_analysis.mjs",
    "scripts/verify_chart_analysis.py",
    "scripts/quarantine_public_pages_dist.py",
    "shared/analysis/chart_setups.py",
    "public-web/scripts/verify-chart-delivery.mjs",
    "scripts/public_partial_release_policy.py",
    "scripts/export_trading_parameter_defaults.py",
)


def _git(root: Path, *args: str, check: bool = True) -> str:
    completed = subprocess.run(
        ["git", "-C", str(root), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if check and completed.returncode != 0:
        raise RuntimeError(completed.stderr.strip() or f"git {' '.join(args)} failed")
    return completed.stdout.strip() if completed.returncode == 0 else ""


def _status_paths(raw: str) -> list[str]:
    paths: list[str] = []
    for line in raw.splitlines():
        if len(line) < 4:
            continue
        path = line[3:].strip().strip('"').replace("\\", "/")
        if " -> " in path:
            path = path.split(" -> ", 1)[1].strip().strip('"')
        if path:
            paths.append(path)
    return paths


def _is_sensitive(path: str) -> bool:
    normalized = path.replace("\\", "/").lstrip("./")
    return normalized in SOURCE_PATHS or any(
        normalized == prefix.rstrip("/") or normalized.startswith(prefix)
        for prefix in SENSITIVE_PREFIXES
    )


def _sha256_tree(root: Path) -> str:
    digest = hashlib.sha256()
    files = [path for path in root.rglob("*") if path.is_file()]
    for path in sorted(files, key=lambda item: item.relative_to(root).as_posix()):
        relative = path.relative_to(root).as_posix().encode("utf-8")
        digest.update(len(relative).to_bytes(4, "big"))
        digest.update(relative)
        size = path.stat().st_size
        digest.update(size.to_bytes(8, "big"))
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
    return digest.hexdigest()


def resolve_profile(root: Path, requested: str, receipt_path: Path | None = None,
                    data_root: Path | None = None) -> dict[str, object]:
    root = root.resolve()
    head = _git(root, "rev-parse", "HEAD")
    branch = _git(root, "rev-parse", "--abbrev-ref", "HEAD")
    if receipt_path is None:
        receipt_path = root / "tmp" / "public_pages_last_deployed_release.json"
    receipt_path = receipt_path.resolve()
    comparison_base = ""
    receipt: dict[str, object] = {}
    if receipt_path.is_file():
        try:
            loaded = json.loads(receipt_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                receipt = loaded
        except (OSError, json.JSONDecodeError):
            receipt = {}
    receipt_commit = str(receipt.get("git_commit") or "")
    if receipt_commit and _git(root, "cat-file", "-e", f"{receipt_commit}^{{commit}}", check=False) == "":
        # cat-file -e succeeds without stdout; resolve through rev-parse instead.
        receipt_commit = _git(root, "rev-parse", "--verify", f"{receipt_commit}^{{commit}}", check=False)
    if receipt_commit:
        comparison_base = receipt_commit

    data_root = (data_root or root / "public-web" / "public" / "data").resolve()
    current_data_sha256 = _sha256_tree(data_root) if data_root.is_dir() else ""
    receipt_data_sha256 = str(receipt.get("source_data_sha256") or receipt.get("data_sha256") or "")
    data_identical = bool(current_data_sha256 and receipt_data_sha256 and current_data_sha256 == receipt_data_sha256)
    previous_partial_release = (
        str(receipt.get("partial_release_status") or "").lower() == "partial"
        or int(receipt.get("partial_release_rejected_count") or 0) > 0
    )

    changed_paths: set[str] = set()
    if comparison_base:
        changed_paths.update(
            path.strip().replace("\\", "/")
            for path in _git(root, "diff", "--name-only", comparison_base, "HEAD").splitlines()
            if path.strip()
        )
    changed_paths.update(_status_paths(_git(root, "status", "--porcelain")))
    sensitive_paths = sorted(path for path in changed_paths if _is_sensitive(path))
    comparison_unavailable = not comparison_base or not receipt_data_sha256
    effective = (
        "full"
        if requested == "full" or comparison_unavailable or not data_identical or sensitive_paths
        else "ui-fast"
    )
    return {
        "requested_profile": requested,
        "effective_profile": effective,
        "comparison_base": comparison_base,
        "head": head,
        "branch": branch,
        "sensitive_change_count": len(sensitive_paths),
        "sensitive_paths": sensitive_paths,
        "comparison_unavailable": comparison_unavailable,
        "comparison_receipt": str(receipt_path),
        "receipt_data_sha256": receipt_data_sha256,
        "current_data_sha256": current_data_sha256,
        "data_identical": data_identical,
        "previous_partial_release": previous_partial_release,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Resolve KSTOCK public release validation scope.")
    parser.add_argument("--project-root", type=Path, required=True)
    parser.add_argument("--requested-profile", choices=("auto", "ui-fast", "full"), default="auto")
    parser.add_argument("--receipt", type=Path, default=None)
    parser.add_argument("--data-root", type=Path, default=None)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    try:
        result = resolve_profile(args.project_root, args.requested_profile, args.receipt, args.data_root)
    except Exception as exc:  # noqa: BLE001 - profile uncertainty must fail closed.
        print(f"{type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(result, ensure_ascii=False))
    else:
        print(result["effective_profile"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
