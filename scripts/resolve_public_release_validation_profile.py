from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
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

# These files are not shipped or executed by a static UI release. Their presence
# in main does not attest that an AWS publisher has installed them.
PUBLISHER_ONLY_FILES = frozenset({
    "scripts/run_linux_morning_pipeline.py", "scripts/public_static_release_receipt.py",
    "scripts/aws_public_source_snapshot.py", "scripts/run_aws_public_source_handoff.py",
    "tests/test_linux_morning_pipeline.py", "tests/test_public_static_release_receipt.py",
    "tests/test_scheduled_public_source.py",
})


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


def _commit(value: object) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{40}", value):
        raise RuntimeError("Source authority requires exact Git commit identities")
    return value


def _retained_paths(value: object) -> list[str]:
    from scripts.aws_public_source_snapshot import is_public_path

    if not isinstance(value, list) or any(not isinstance(p, str) for p in value):
        raise RuntimeError("Invalid retained source paths")
    if len(value) != len(set(value)) or any(
        not p or "\\" in p or any(part in ("", ".", "..") for part in p.split("/"))
        or ":" in p or is_public_path(p) or p.startswith("ui-shared/") or p in SOURCE_PATHS
        or (p.startswith(("shared/", "scripts/")) and _is_sensitive(p))
        for p in value
    ):
        raise RuntimeError("Projection retains public UI or calculation source, or unsafe paths")
    return value


def _projection_commit(tree: str, approved: str, baseline: str, stamp: str, iso: str) -> str:
    # Same immutable commit recipe as aws_public_source_snapshot.prepare_source.
    offset = iso[-6:].replace(":", "")
    if not stamp.isdigit() or not re.fullmatch(r"[+-][0-9]{4}", offset):
        raise RuntimeError("Invalid public projection timestamp")
    person = f"Kstock public publisher <publisher@localhost> {stamp} {offset}"
    content = (f"tree {tree}\nparent {baseline}\nauthor {person}\ncommitter {person}\n\n"
               f"Public projection of {approved}; private runtime retained at {baseline}\n").encode()
    return hashlib.sha1(b"commit " + str(len(content)).encode() + b"\0" + content).hexdigest()


def resolve_source_baseline(root: Path, receipt: dict, head: str) -> str:
    """Resolve source authority without changing the actual production identity."""
    published = _commit(receipt.get("git_commit"))
    if "approved_main_commit" in receipt:
        # The caller obtains this from the production HTTPS marker or its sealed
        # receipt, just like git_commit/data_sha256. Only the image-proof-checked
        # sealer emits it; it is never a user-selected baseline override.
        approved = _commit(receipt["approved_main_commit"])
        _git(root, "merge-base", "--is-ancestor", approved, head)
        return approved
    if _git(root, "rev-parse", "--verify", f"{published}^{{commit}}", check=False) == published:
        try:
            _git(root, "merge-base", "--is-ancestor", published, head)
            return published
        except RuntimeError:
            pass  # A locally available projection still needs canonical authority.

    candidates = []
    # Existing retained handoff receipts only; no recursive search, override or SSH.
    for path in sorted((root / "tmp/source-handoff-prep").glob("apply-receipt-*.json")):
        try:
            report = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(report, dict) or not isinstance(report.get("source"), dict):
            continue
        source = report.get("source", {})
        if source.get("effective_commit") != published:
            continue
        approved = _commit(source.get("approved_main_commit"))
        if (report.get("status") != "source_promoted" or report.get("apply") is not True
            or report.get("target_commit") != approved
            or report.get("image_verification", {}).get("public_identity") != [published, "main"]
            or source.get("retained_runtime_paths") != []):
            raise RuntimeError("Legacy projection lacks a successful equivalent-tree handoff")
        baseline = _commit(report.get("before", {}).get("commit"))
        _git(root, "merge-base", "--is-ancestor", baseline, approved)
        _git(root, "merge-base", "--is-ancestor", approved, head)
        tree, stamp, iso = _git(root, "show", "-s", "--format=%T%n%ct%n%cI", approved).splitlines()
        if _projection_commit(tree, approved, baseline, stamp, iso) != published:
            raise RuntimeError("Legacy public projection does not match approved main tree")
        candidates.append(approved)
    if not candidates or len(set(candidates)) != 1:
        raise RuntimeError("Production source has no unambiguous canonical-main authority")
    return candidates[0]


def image_source_authority(root: Path, commit: str) -> dict:
    """Admit approved-main identity only from the existing immutable image proof."""
    if not os.environ.get("KSTOCK_PUBLIC_SOURCE_GIT_DIR"):
        return {}
    from scripts import public_release_source as source
    from scripts.aws_public_source_snapshot import validate_public_paths

    environment = source.public_git_environment(root, os.environ)
    proof = json.loads((source.PUBLIC_GIT_PATH.parent / "public-source.json").read_text(encoding="utf-8"))
    approved = _commit(proof.get("approved_main_commit"))
    baseline = _commit(proof.get("calculation_source_commit"))
    retained = _retained_paths(proof.get("retained_runtime_paths"))
    if (proof.get("version") != 1 or proof.get("private_source_unchanged") is not True
        or proof.get("public_source_commit") != commit
        or source.IMAGE_COMMIT_PATH.read_text(encoding="utf-8").strip() != commit):
        raise RuntimeError("Release source does not match image-owned authority")
    validate_public_paths(proof["changed_paths"])
    if approved == commit and not retained:
        return {}  # An ordinary canonical commit needs no projection mapping.
    result = subprocess.run(["git", "show", "-s", "--format=%T%n%ct%n%cI", _commit(commit)],
                            cwd=root, env=environment, capture_output=True, text=True, check=True)
    tree, stamp, iso = result.stdout.strip().splitlines()
    if _projection_commit(tree, approved, baseline, stamp, iso) != commit:
        raise RuntimeError("Image commit does not bind its approved main proof")
    return {"approved_main_commit": approved}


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
    if receipt.get("git_commit"):
        try:
            comparison_base = resolve_source_baseline(root, receipt, head)
        except (RuntimeError, ValueError, TypeError):
            pass  # Uncertain comparison cannot qualify for ui-fast.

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
