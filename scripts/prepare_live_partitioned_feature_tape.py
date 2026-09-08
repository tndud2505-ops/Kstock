from __future__ import annotations

import argparse
from collections import Counter
from datetime import date, datetime
import hashlib
import json
import math
import os
import re
import shutil
import stat
import subprocess
import sys
import uuid
from pathlib import Path
from typing import Any, Mapping

import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from domains.risk.premarket_parameter_policy import load_premarket_parameter_config
from domains.recommendation.simulation_service import (
    SHORTTERM_RS_SCORING_VERSION,
    SHORTTERM_SIMULATION_LOGIC_VERSION,
)
from domains.recommendation.shortterm_feature_tape_set import read_feature_tape_set_manifest
from domains.strategy_parameters.profile_search import build_default_shortterm_profile
from domains.strategy_parameters.promotion_policy import write_json_atomic
from domains.universe.active_universe import (
    configured_active_universe_path,
    load_active_universe,
    resolve_active_source_shadow_path,
)
from domains.universe.shadow_universe import verify_shadow_universe
from scripts.build_partitioned_shortterm_feature_tape import (
    DEFAULT_AWS_PARTITION_UNIVERSE_COUNT,
    IncrementalTapeLineageIncompatibleError,
    RECEIPT_FILENAME,
    RECEIPT_SCHEMA_VERSIONS,
    adopt_unsealed_partitioned_shortterm_feature_tape_source,
    build_partitioned_shortterm_feature_tape,
    increment_partitioned_shortterm_feature_tape,
    resolve_shadow_symbol_metadata,
    current_daily_tape_inputs,
)
from scripts.package_public_feature_tape_set import (
    DEFAULT_DESCRIPTOR,
    package_public_feature_tape_set,
)


SCHEMA_VERSION = "live-partitioned-feature-tape-preparation-v1"
DEFAULT_RELEASE_ROOT = ROOT / "cache" / "live-feature-tape-sets" / "releases"
DEFAULT_STATUS = ROOT / "tmp" / "live_partitioned_feature_tape.last.json"
DEFAULT_PRECOMPUTED_INBOX = ROOT / "tmp" / "public-feature-tape-inbox"
BUILD_POLICY_REUSE_ONLY = "reuse-only"
BUILD_POLICY_INCREMENTAL = "incremental"
BUILD_POLICY_BOOTSTRAP = "bootstrap"
BUILD_POLICY_ADOPT_UNSEALED = "adopt-unsealed"
BUILD_POLICY_REBASE = "rebase"
BUILD_POLICIES = (
    BUILD_POLICY_REUSE_ONLY,
    BUILD_POLICY_INCREMENTAL,
    BUILD_POLICY_BOOTSTRAP,
    BUILD_POLICY_ADOPT_UNSEALED,
    BUILD_POLICY_REBASE,
)
MAX_INCREMENTAL_CATCHUP_SESSIONS = 5
DAILY_CACHE_CALENDAR_MISMATCH_EXIT_CODE = 42


class DailyCacheCalendarMismatchError(ValueError):
    def __init__(self, *, sessions_by_code: Mapping[str, str]) -> None:
        counts = Counter(sessions_by_code.values())
        modal_session, modal_count = max(
            counts.items(), key=lambda item: (item[1], item[0])
        )
        mismatched = sorted(
            code for code, session in sessions_by_code.items() if session != modal_session
        )
        self.modal_session = modal_session
        self.modal_count = modal_count
        self.mismatched_count = len(mismatched)
        self.mismatched_sample = mismatched[:20]
        self.session_counts = dict(sorted(counts.items()))
        super().__init__("live feature-tape daily cache calendars do not agree")


def _normalize_price_scale_confirmations(
    values: Mapping[str, Any] | None,
) -> dict[str, float]:
    normalized: dict[str, float] = {}
    for raw_code, raw_factor in dict(values or {}).items():
        code = str(raw_code).strip()
        try:
            factor = float(raw_factor)
        except (TypeError, ValueError) as exc:
            raise ValueError("live feature-tape price-scale confirmation is invalid") from exc
        if (
            len(code) != 6
            or not code.isdigit()
            or not math.isfinite(factor)
            or factor <= 0.0
            or math.isclose(factor, 1.0)
        ):
            raise ValueError("live feature-tape price-scale confirmation is invalid")
        normalized[code] = factor
    return normalized


def _parse_price_scale_confirmation_args(values: list[str]) -> dict[str, float]:
    parsed: dict[str, Any] = {}
    for value in values:
        code, separator, factor = str(value or "").strip().partition("=")
        if not separator or code in parsed:
            raise ValueError(
                "--confirm-price-scale must use a unique six-digit CODE=FACTOR"
            )
        parsed[code] = factor
    return _normalize_price_scale_confirmations(parsed)


def _load_json(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError("live feature-tape input is unreadable") from exc
    if not isinstance(payload, dict):
        raise ValueError("live feature-tape input must be an object")
    return payload


def _load_current_scan_timestamp(
    active_universe_path: Path,
    *,
    expected_codes: list[str],
    scan_snapshot_path: Path | None = None,
) -> str:
    scan_path = (
        Path(scan_snapshot_path).resolve()
        if scan_snapshot_path is not None
        else Path(active_universe_path).resolve().parents[1] / "latest_scan.json"
    )
    payload = _load_json(scan_path)
    items = payload.get("items")
    if not isinstance(items, list):
        raise ValueError("live feature-tape scan items are invalid")
    observed_codes = [str(row.get("code") or "") for row in items if isinstance(row, dict)]
    if (
        len(observed_codes) != len(items)
        or len(set(observed_codes)) != len(observed_codes)
        or sorted(observed_codes) != expected_codes
    ):
        raise ValueError("live feature-tape scan membership mismatch")
    scanned_at = str(payload.get("scanned_at") or "").strip()
    try:
        parsed = datetime.fromisoformat(scanned_at.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("live feature-tape scan timestamp is invalid") from exc
    if parsed.tzinfo is None:
        raise ValueError("live feature-tape scan timestamp is invalid")
    return scanned_at


def _canonical_bytes(value: Any) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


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


def _parse_session(value: Any) -> date:
    token = str(value or "").strip()
    if len(token) != 8 or not token.isdigit():
        raise ValueError("live feature-tape session is invalid")
    try:
        return date(int(token[:4]), int(token[4:6]), int(token[6:8]))
    except ValueError as exc:
        raise ValueError("live feature-tape session is invalid") from exc


def _daily_cache_sessions(root: Path, *, code: str) -> list[str]:
    path = root / f"{code}.pkl"
    if path.is_symlink() or path.resolve().parent != root:
        raise ValueError("live feature-tape daily cache path is unsafe")
    try:
        frame = pd.read_pickle(path)
    except Exception as exc:
        raise ValueError(f"live feature-tape daily cache is unreadable: {code}") from exc
    if not isinstance(frame, pd.DataFrame) or "date" not in frame.columns or frame.empty:
        raise ValueError(f"live feature-tape daily cache schema is invalid: {code}")
    sessions = [str(value).strip() for value in frame["date"]]
    if len(set(sessions)) != len(sessions) or sessions != sorted(sessions):
        raise ValueError(f"live feature-tape daily cache calendar is invalid: {code}")
    for session in sessions:
        _parse_session(session)
    return sessions


def _daily_cache_latest_session(root: Path, *, code: str) -> str:
    path = root / f"{code}.pkl"
    if path.is_symlink() or path.resolve().parent != root:
        raise ValueError("live feature-tape daily cache path is unsafe")
    try:
        frame = pd.read_pickle(path)
    except Exception as exc:
        raise ValueError(f"live feature-tape daily cache is unreadable: {code}") from exc
    if not isinstance(frame, pd.DataFrame) or "date" not in frame.columns or frame.empty:
        raise ValueError(f"live feature-tape daily cache schema is invalid: {code}")
    session = str(frame["date"].iloc[-1]).strip()
    _parse_session(session)
    return session


def _latest_daily_cache_session(source_root: Path, *, codes: list[str]) -> str:
    root = Path(source_root).resolve()
    if not root.is_dir() or root.is_symlink():
        raise ValueError("live feature-tape daily cache root is unsafe")
    observed = {path.stem for path in root.glob("*.pkl")}
    if not set(codes).issubset(observed):
        raise ValueError("live feature-tape daily cache inventory mismatch")
    sessions_by_code = {
        code: _daily_cache_latest_session(root, code=code) for code in codes
    }
    if not sessions_by_code:
        raise ValueError("live feature-tape daily cache is empty")
    if len(set(sessions_by_code.values())) != 1:
        raise DailyCacheCalendarMismatchError(sessions_by_code=sessions_by_code)
    return next(iter(sessions_by_code.values()))


def _missing_increment_sessions(
    source_root: Path,
    *,
    codes: list[str],
    previous_session: str,
    expected_session: str,
) -> list[str]:
    root = Path(source_root).resolve()
    expected_tail: list[str] | None = None
    for code in codes:
        sessions = _daily_cache_sessions(root, code=code)
        try:
            previous_index = sessions.index(previous_session)
        except ValueError as exc:
            raise ValueError(
                f"live feature-tape daily cache predecessor is missing: {code}"
            ) from exc
        tail = sessions[previous_index + 1 :]
        if expected_tail is None:
            expected_tail = tail
        elif tail != expected_tail:
            raise ValueError("live feature-tape daily cache calendars do not agree")
    if not expected_tail or expected_tail[-1] != expected_session:
        raise ValueError("live feature-tape daily cache catch-up calendar is invalid")
    return expected_tail


def _incremental_catchup_sessions(
    source_root: Path,
    *,
    codes: list[str],
    previous_session: str,
    expected_session: str,
) -> list[str]:
    previous_date = _parse_session(previous_session)
    expected_date = _parse_session(expected_session)
    if previous_date >= expected_date:
        raise ValueError("live feature-tape incremental session range is invalid")
    root = Path(source_root).resolve()
    expected: list[str] | None = None
    for code in codes:
        path = root / f"{code}.pkl"
        if path.is_symlink() or path.resolve().parent != root:
            raise ValueError("live feature-tape incremental daily cache path is unsafe")
        try:
            frame = pd.read_pickle(path)
        except Exception as exc:
            raise ValueError(
                f"live feature-tape incremental daily cache is unreadable: {code}"
            ) from exc
        if not isinstance(frame, pd.DataFrame) or "date" not in frame.columns or frame.empty:
            raise ValueError(
                f"live feature-tape incremental daily cache schema is invalid: {code}"
            )
        sessions = [str(value).strip() for value in frame["date"].tolist()]
        if sessions != sorted(set(sessions)):
            raise ValueError("live feature-tape incremental daily calendar is invalid")
        for session in sessions:
            _parse_session(session)
        if previous_session not in sessions:
            raise ValueError("live feature-tape incremental predecessor session is missing")
        catchup = [
            session
            for session in sessions
            if previous_session < session <= expected_session
        ]
        if not catchup or catchup[-1] != expected_session:
            raise ValueError("live feature-tape incremental daily calendars do not reach the target")
        if expected is None:
            expected = catchup
        elif catchup != expected:
            raise ValueError("live feature-tape incremental daily calendars mismatch")
    if not expected:
        raise ValueError("live feature-tape incremental session range is empty")
    if len(expected) > MAX_INCREMENTAL_CATCHUP_SESSIONS:
        raise ValueError(
            "live feature-tape incremental catch-up exceeds the bounded session limit"
        )
    return expected


def _reusable_tape_session(
    tape_root: Path,
    *,
    active: dict[str, Any],
    expected_session: str,
    require_exact_session: bool = True,
) -> date | None:
    try:
        if not tape_root.is_dir() or tape_root.is_symlink():
            return None
        manifest = read_feature_tape_set_manifest(tape_root / "manifest.json")
        receipt = _load_json(tape_root / RECEIPT_FILENAME)
        body = dict(receipt)
        receipt_id = str(body.pop("receipt_id", ""))
        resolved_meta, _ = resolve_shadow_symbol_metadata(active["rows"], metadata_references=[active["rows"]])
        expected_symbol_meta = [
            {
                "code": str(row["code"]),
                "name": str(row["name"]),
                "group_key": str(row["group_key"]),
                "rs_group_key": str(row["rs_group_key"]),
            }
            for row in resolved_meta
        ]
        observed_symbol_meta = [
            {
                "code": str(row.get("code") or ""),
                "name": str(row.get("name") or ""),
                "group_key": str(row.get("group_key") or ""),
                "rs_group_key": str(row.get("rs_group_key") or ""),
            }
            for row in manifest.get("global_symbol_meta") or []
        ]
        identity = dict(manifest.get("global_base_identity") or {})
        metadata_audit = dict(body.get("metadata_audit") or {})
        if (
            body.get("schema_version") not in RECEIPT_SCHEMA_VERSIONS
            or hashlib.sha256(_canonical_bytes(body)).hexdigest() != receipt_id
            or int(manifest.get("universe_count") or 0)
            != int(active["universe_count"])
            or manifest.get("ordered_codes_sha256")
            != active["membership_fingerprint"]
            or body.get("shadow_membership_fingerprint")
            != active["membership_fingerprint"]
            or body.get("shadow_universe_artifact_fingerprint")
            != active["source_shadow_artifact_fingerprint"]
            or body.get("set_id") != manifest.get("set_id")
            or observed_symbol_meta != expected_symbol_meta
            or metadata_audit.get("metadata_reference_sha256")
            != [hashlib.sha256(_canonical_bytes(active["rows"])).hexdigest()]
            or identity.get("simulation_logic_version")
            != SHORTTERM_SIMULATION_LOGIC_VERSION
            or identity.get("rs_scoring_version") != SHORTTERM_RS_SCORING_VERSION
        ):
            return None
        tape_session = _parse_session(body.get("daily_cache_as_of"))
        expected_date = _parse_session(expected_session)
        if require_exact_session and tape_session != expected_date:
            return None
        if not require_exact_session and tape_session >= expected_date:
            return None
        if not manifest.get("sessions") or str(manifest["sessions"][-1]) != tape_session.strftime("%Y%m%d"):
            return None
        return tape_session
    except (OSError, ValueError):
        return None


def _find_reusable_tape_root(
    release_root: Path,
    *,
    active: dict[str, Any],
    expected_session: str,
    require_exact_session: bool = True,
) -> Path | None:
    root = Path(release_root)
    if not root.is_dir() or root.is_symlink():
        return None
    candidates: list[tuple[date, str, Path]] = []
    for release in root.iterdir():
        if not release.is_dir() or release.is_symlink():
            continue
        tape_roots = [release / "tape-set"]
        tape_roots.extend(
            path
            for path in release.glob("g-*")
            if path.is_dir()
            and not path.is_symlink()
            and re.fullmatch(r"g-[0-9]{8}(?:-[0-9a-f]{12})?", path.name)
        )
        for tape_root in tape_roots:
            tape_session = _reusable_tape_session(
                tape_root,
                active=active,
                expected_session=expected_session,
                require_exact_session=require_exact_session,
            )
            if tape_session is not None:
                candidates.append((tape_session, release.name, tape_root))
    if not candidates:
        return None
    return max(
        candidates,
        key=lambda row: (row[0], (row[2] / RECEIPT_FILENAME).stat().st_mtime_ns, row[1], row[2].name),
    )[2]


def _tape_source_artifact_id(tape_root: Path, release_root: Path) -> str:
    try:
        relative = Path(tape_root).resolve().relative_to(Path(release_root).resolve())
    except ValueError as exc:
        raise ValueError("live feature-tape source is outside the release root") from exc
    if not relative.parts:
        raise ValueError("live feature-tape source artifact is missing")
    return relative.parts[0]


def _materialize_exact_cache_view(
    source_root: Path,
    destination: Path,
    *,
    codes: list[str],
) -> None:
    parent = destination.parent.resolve()
    if destination.exists():
        if _is_link_or_reparse(destination) or not destination.is_dir():
            raise ValueError("live feature-tape cache view is unsafe")
        if destination.resolve().parent != parent:
            raise ValueError("live feature-tape cache view escaped its parent")
        shutil.rmtree(destination.resolve())
    for orphan in destination.parent.glob(".d-????????"):
        if (
            len(orphan.name) != 11
            or any(value not in "0123456789abcdef" for value in orphan.name[3:])
            or _is_link_or_reparse(orphan)
            or not orphan.is_dir()
            or orphan.resolve().parent != parent
        ):
            raise ValueError("live feature-tape cache staging path is unsafe")
        shutil.rmtree(orphan.resolve())
    staging = destination.with_name(f".d-{uuid.uuid4().hex[:8]}")
    try:
        staging.mkdir(parents=True, exist_ok=False)
        for code in codes:
            source = source_root / f"{code}.pkl"
            output = staging / f"{code}.pkl"
            if (
                not source.is_file()
                or _is_link_or_reparse(source)
                or source.resolve().parent != source_root.resolve()
            ):
                raise ValueError(f"live feature-tape daily cache is missing: {code}")
            try:
                os.link(source, output)
            except OSError:
                with source.open("rb") as reader, output.open("xb") as writer:
                    shutil.copyfileobj(reader, writer, length=1024 * 1024)
        observed = sorted(path.stem for path in staging.glob("*.pkl"))
        if observed != codes:
            raise ValueError("live feature-tape cache view conflicts")
        os.rename(staging, destination)
    except Exception:
        if staging.exists() and not _is_link_or_reparse(staging):
            shutil.rmtree(staging.resolve())
        raise


def _runtime_source_commit() -> str:
    embedded = Path("/opt/kstock/source-commit")
    try:
        value = embedded.read_text(encoding="utf-8").strip()
    except OSError:
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        value = result.stdout.strip() if result.returncode == 0 else ""
    if len(value) != 40 or any(character not in "0123456789abcdef" for character in value):
        raise ValueError("live feature-tape runtime source commit is invalid")
    return value


def _try_adopt_precomputed_transfer(
    *,
    inbox_root: Path,
    expected_source_commit: str,
    active_universe_path: Path,
    daily_cache_root: Path,
    release_root: Path,
    partition_limit: int,
) -> dict[str, Any]:
    from scripts.public_feature_tape_handoff import (
        TRANSFER_ARCHIVE_NAME,
        TRANSFER_RECEIPT_NAME,
        TransferPackageRejected,
        adopt_transfer_package,
        verify_transfer_package,
    )

    commit_root = Path(inbox_root) / expected_source_commit
    if not commit_root.is_dir() or _is_link_or_reparse(commit_root):
        return {"status": "not_available", "candidate_count": 0}
    try:
        candidates = sorted(
            (
                path
                for path in commit_root.iterdir()
                if path.is_dir()
                and not _is_link_or_reparse(path)
                and len(path.name) == 64
                and all(value in "0123456789abcdef" for value in path.name)
            ),
            key=lambda path: path.name,
        )
    except OSError as exc:
        return {
            "status": "rejected_fallback",
            "candidate_count": 0,
            "reasons": [str(exc)[:500]],
        }
    if not candidates:
        return {"status": "not_available", "candidate_count": 0}
    reasons: list[str] = []
    for candidate in candidates:
        try:
            candidate_receipt = verify_transfer_package(
                candidate / TRANSFER_RECEIPT_NAME,
                candidate / TRANSFER_ARCHIVE_NAME,
                expected_source_commit=expected_source_commit,
            )
            if str(candidate_receipt.get("package_id") or "") != candidate.name:
                raise TransferPackageRejected(
                    "feature-tape inbox package directory identity mismatch"
                )
            result = adopt_transfer_package(
                receipt_path=candidate / TRANSFER_RECEIPT_NAME,
                archive_path=candidate / TRANSFER_ARCHIVE_NAME,
                expected_source_commit=expected_source_commit,
                active_universe_path=active_universe_path,
                daily_cache_root=daily_cache_root,
                release_root=release_root,
                selected_profile=build_default_shortterm_profile(
                    load_premarket_parameter_config()
                ),
                partition_limit=partition_limit,
            )
        except (OSError, ValueError, TransferPackageRejected) as exc:
            reasons.append(str(exc)[:500])
            continue
        return {
            "status": "accepted" if result.get("adopted") else "reused",
            "candidate_count": len(candidates),
            "package_id": result["package_id"],
            "set_id": result["set_id"],
            "tape_root": result["tape_root"],
        }
    return {
        "status": "rejected_fallback",
        "candidate_count": len(candidates),
        "reasons": reasons,
    }


def prepare_live_partitioned_feature_tape(
    *,
    active_universe_path: Path,
    daily_cache_root: Path,
    release_root: Path,
    public_data_root: Path,
    descriptor_path: Path,
    partition_limit: int,
    build_policy: str = BUILD_POLICY_INCREMENTAL,
    confirmed_active_universe_artifact_id: str | None = None,
    confirmed_expensive_full_build: bool = False,
    confirmed_unsealed_previous_set_id: str | None = None,
    confirmed_price_scales: Mapping[str, float] | None = None,
    precomputed_inbox_root: Path | None = None,
    expected_source_commit: str | None = None,
    scan_snapshot_path: Path | None = None,
) -> dict[str, Any]:
    active = load_active_universe(active_universe_path)
    source_shadow_path = resolve_active_source_shadow_path(
        active,
        active_path=active_universe_path,
    )
    source_shadow = _load_json(source_shadow_path)
    shadow_fingerprint = str(source_shadow.get("artifact_fingerprint") or "")
    shadow = verify_shadow_universe(source_shadow)
    codes = [str(code) for code in active["codes"]]
    if (
        shadow_fingerprint != active["source_shadow_artifact_fingerprint"]
        or shadow.get("membership_fingerprint") != active["membership_fingerprint"]
        or list(shadow.get("codes") or []) != codes
    ):
        raise ValueError("live feature-tape source shadow does not match the active universe")
    releases = Path(release_root)
    release = releases / str(active["artifact_id"])
    cache_view = release / "daily"
    requested_tape_root = release / "tape-set"
    expected_session = _latest_daily_cache_session(
        Path(daily_cache_root),
        codes=codes,
    )
    safe_policy = str(build_policy or "").strip()
    if safe_policy not in BUILD_POLICIES:
        raise ValueError("live feature-tape build policy is invalid")
    price_scale_confirmations = _normalize_price_scale_confirmations(
        confirmed_price_scales
    )
    if price_scale_confirmations and safe_policy != BUILD_POLICY_INCREMENTAL:
        raise ValueError(
            "price-scale confirmation is allowed only for incremental preparation"
        )
    incremented = False
    incremented_sessions: list[str] = []
    rebased = False
    recovery_mode = "reuse"
    source_seal_adopted = False
    precomputed_transfer: dict[str, Any] = {
        "status": "not_applicable",
        "candidate_count": 0,
    }
    if safe_policy == BUILD_POLICY_ADOPT_UNSEALED:
        if confirmed_active_universe_artifact_id or confirmed_expensive_full_build:
            raise ValueError("source-seal adoption must not carry bootstrap confirmation")
        previous_tape_root = _find_reusable_tape_root(
            releases,
            active=active,
            expected_session=expected_session,
        )
        if previous_tape_root is None:
            raise ValueError("source-seal adoption predecessor is unavailable")
        tape_root = release / f"g-{expected_session}"
        release.mkdir(parents=True, exist_ok=True)
        adopt_unsealed_partitioned_shortterm_feature_tape_source(
            shadow_payload={**shadow, "artifact_fingerprint": shadow_fingerprint},
            metadata_references=[active["rows"]],
            daily_cache_root=Path(daily_cache_root).resolve(),
            previous_tape_root=previous_tape_root,
            destination=tape_root,
            selected_profile=build_default_shortterm_profile(
                load_premarket_parameter_config()
            ),
            confirmed_unsealed_previous_set_id=str(
                confirmed_unsealed_previous_set_id or ""
            ),
            partition_limit=partition_limit,
        )
        built = False
        source_seal_adopted = True
        recovery_mode = "source_seal_adoption"
    elif safe_policy == BUILD_POLICY_REBASE:
        if confirmed_unsealed_previous_set_id:
            raise ValueError("explicit rebase must not carry predecessor confirmation")
        if str(confirmed_active_universe_artifact_id or "").strip() != str(
            active["artifact_id"]
        ):
            raise ValueError("live feature-tape rebase confirmation mismatch")
        if confirmed_expensive_full_build is not True:
            raise ValueError("live feature-tape expensive full build is not confirmed")
        tape_root = release / f"g-{expected_session}"
        if tape_root.exists():
            raise ValueError("live feature-tape rebase destination already exists")
        release.mkdir(parents=True, exist_ok=True)
        cache_view = release / f".r-{uuid.uuid4().hex[:8]}"
        try:
            _materialize_exact_cache_view(
                Path(daily_cache_root).resolve(),
                cache_view,
                codes=codes,
            )
            build_partitioned_shortterm_feature_tape(
                shadow_payload={**shadow, "artifact_fingerprint": shadow_fingerprint},
                metadata_references=[active["rows"]],
                daily_cache_root=cache_view,
                destination=tape_root,
                selected_profile=build_default_shortterm_profile(
                    load_premarket_parameter_config()
                ),
                snapshot_scanned_at=_load_current_scan_timestamp(
                    active_universe_path,
                    expected_codes=codes,
                    scan_snapshot_path=scan_snapshot_path,
                ),
                as_of_session=expected_session,
                partition_limit=partition_limit,
            )
        finally:
            if cache_view.exists():
                if (
                    _is_link_or_reparse(cache_view)
                    or not cache_view.is_dir()
                    or cache_view.resolve().parent != release.resolve()
                ):
                    raise ValueError("live feature-tape rebase cache view is unsafe")
                shutil.rmtree(cache_view.resolve())
        built = True
        rebased = True
        recovery_mode = "explicit_operator_rebase"
    elif safe_policy in {BUILD_POLICY_REUSE_ONLY, BUILD_POLICY_INCREMENTAL}:
        if confirmed_active_universe_artifact_id:
            raise ValueError("daily preparation must not carry a bootstrap confirmation")
        if confirmed_expensive_full_build:
            raise ValueError("daily preparation must not confirm an expensive full build")
        tape_root = _find_reusable_tape_root(
            releases,
            active=active,
            expected_session=expected_session,
        )
        if tape_root is not None:
            if price_scale_confirmations:
                raise ValueError("live feature-tape price-scale confirmation was not used")
            current_inputs = current_daily_tape_inputs(tape_root, Path(daily_cache_root))
            existing_receipt_root = tape_root
            existing_receipt = _load_json(tape_root / RECEIPT_FILENAME)
            if any(existing_receipt.get(key) != value for key, value in current_inputs.items()):
                if safe_policy == BUILD_POLICY_REUSE_ONLY:
                    raise ValueError("daily tape inputs changed; reuse-only cannot rebuild")
                # Same-day correction or calculation update: keep the prior
                # release intact and build a content-keyed replacement. Fixed
                # factors survive this rebuild in the shared daily score cache.
                token = hashlib.sha256(_canonical_bytes(current_inputs)).hexdigest()[:12]
                tape_root = release / f"g-{expected_session}-{token}"
                cache_view = release / f".r-{uuid.uuid4().hex[:8]}"
                release.mkdir(parents=True, exist_ok=True)
                try:
                    _materialize_exact_cache_view(Path(daily_cache_root).resolve(), cache_view, codes=codes)
                    # A replacement requires every partition to finish history
                    # validation. Never turn an early boundary error into a
                    # rebuild that could conceal an unsafe later partition.
                    increment_partitioned_shortterm_feature_tape(
                        shadow_payload={**shadow, "artifact_fingerprint": shadow_fingerprint},
                        metadata_references=[active["rows"]], daily_cache_root=cache_view,
                        previous_tape_root=Path(existing_receipt_root),
                        destination=release / f".validate-{uuid.uuid4().hex[:8]}",
                        selected_profile=build_default_shortterm_profile(load_premarket_parameter_config()),
                        new_session=expected_session,
                        snapshot_scanned_at=_load_current_scan_timestamp(
                            active_universe_path, expected_codes=codes, scan_snapshot_path=scan_snapshot_path,
                        ),
                        partition_limit=partition_limit, history_validation_only=True,
                    )
                    build_partitioned_shortterm_feature_tape(
                        shadow_payload={**shadow, "artifact_fingerprint": shadow_fingerprint},
                        metadata_references=[active["rows"]], daily_cache_root=cache_view,
                        destination=tape_root,
                        selected_profile=build_default_shortterm_profile(load_premarket_parameter_config()),
                        snapshot_scanned_at=_load_current_scan_timestamp(
                            active_universe_path, expected_codes=codes, scan_snapshot_path=scan_snapshot_path,
                        ),
                        as_of_session=expected_session, partition_limit=partition_limit,
                    )
                finally:
                    if cache_view.exists():
                        if _is_link_or_reparse(cache_view) or cache_view.resolve().parent != release.resolve():
                            raise ValueError("live feature-tape correction cache view is unsafe")
                        shutil.rmtree(cache_view.resolve())
                built = True
                rebased = True
                recovery_mode = "automatic_same_session_cached_rebase"
            else:
                built = False
            precomputed_transfer = {
                "status": "not_needed_exact_reuse",
                "candidate_count": 0,
            }
        elif safe_policy == BUILD_POLICY_REUSE_ONLY:
            raise ValueError(
                "daily full rebuild is forbidden; use a sealed tape or an explicitly confirmed bootstrap"
            )
        else:
            try:
                precomputed_transfer = _try_adopt_precomputed_transfer(
                    inbox_root=(
                        Path(precomputed_inbox_root)
                        if precomputed_inbox_root is not None
                        else DEFAULT_PRECOMPUTED_INBOX
                    ),
                    expected_source_commit=(
                        str(expected_source_commit)
                        if expected_source_commit is not None
                        else _runtime_source_commit()
                    ),
                    active_universe_path=active_universe_path,
                    daily_cache_root=Path(daily_cache_root).resolve(),
                    release_root=releases,
                    partition_limit=partition_limit,
                )
            except (OSError, RuntimeError, ValueError) as exc:
                precomputed_transfer = {
                    "status": "rejected_fallback",
                    "candidate_count": 0,
                    "reasons": [str(exc)[:500]],
                }
            tape_root = _find_reusable_tape_root(
                releases,
                active=active,
                expected_session=expected_session,
            )
            if tape_root is not None:
                if price_scale_confirmations:
                    raise ValueError(
                        "live feature-tape price-scale confirmation was not used"
                    )
                built = False
                recovery_mode = "precomputed_transfer_adopted"
            else:
                previous_tape_root = _find_reusable_tape_root(
                    releases,
                    active=active,
                    expected_session=expected_session,
                    require_exact_session=False,
                )
                if previous_tape_root is None:
                    raise ValueError(
                        "daily incremental predecessor is unavailable; full rebuild remains forbidden"
                    )
                release.mkdir(parents=True, exist_ok=True)
                snapshot_scanned_at = _load_current_scan_timestamp(
                    active_universe_path,
                    expected_codes=codes,
                    scan_snapshot_path=scan_snapshot_path,
                )
                previous_receipt = _load_json(previous_tape_root / RECEIPT_FILENAME)
                previous_session = str(previous_receipt.get("daily_cache_as_of") or "")
                missing_sessions = _incremental_catchup_sessions(
                    Path(daily_cache_root),
                    codes=codes,
                    previous_session=previous_session,
                    expected_session=expected_session,
                )
                selected_profile = build_default_shortterm_profile(
                    load_premarket_parameter_config()
                )
                tape_root = previous_tape_root
                pending_price_scale_confirmations = dict(price_scale_confirmations)
                try:
                    for new_session in missing_sessions:
                        destination = release / f"g-{new_session}"
                        increment_receipt = increment_partitioned_shortterm_feature_tape(
                            shadow_payload={
                                **shadow,
                                "artifact_fingerprint": shadow_fingerprint,
                            },
                            metadata_references=[active["rows"]],
                            daily_cache_root=Path(daily_cache_root).resolve(),
                            previous_tape_root=tape_root,
                            destination=destination,
                            selected_profile=selected_profile,
                            new_session=new_session,
                            snapshot_scanned_at=snapshot_scanned_at,
                            confirmed_unsealed_previous_set_id=(
                                confirmed_unsealed_previous_set_id
                                if not incremented_sessions
                                else None
                            ),
                            confirmed_price_scales=pending_price_scale_confirmations,
                            allow_later_cache_sessions=new_session != expected_session,
                            partition_limit=partition_limit,
                        )
                        if pending_price_scale_confirmations:
                            observed_confirmations = dict(
                                increment_receipt.get(
                                    "operator_confirmed_price_scales"
                                )
                                or {}
                            )
                            if observed_confirmations != pending_price_scale_confirmations:
                                raise ValueError(
                                    "live feature-tape price-scale confirmation receipt mismatch"
                                )
                            pending_price_scale_confirmations = {}
                        tape_root = destination
                        incremented_sessions.append(new_session)
                except IncrementalTapeLineageIncompatibleError as exc:
                    if pending_price_scale_confirmations:
                        raise
                    unsafe_drift_tokens = (
                        "price scale is not allowed",
                        "price scale is invalid",
                        "price scale history",
                        "scaled boundary",
                        "history coverage",
                    )
                    if any(token in str(exc) for token in unsafe_drift_tokens):
                        raise
                    tape_root = release / f"g-{expected_session}"
                    rebase_cache_view = release / f"rebase-daily-{expected_session}"
                    _materialize_exact_cache_view(
                        Path(daily_cache_root).resolve(),
                        rebase_cache_view,
                        codes=codes,
                    )
                    try:
                        build_partitioned_shortterm_feature_tape(
                            shadow_payload={
                                **shadow,
                                "artifact_fingerprint": shadow_fingerprint,
                            },
                            metadata_references=[active["rows"]],
                            daily_cache_root=rebase_cache_view,
                            destination=tape_root,
                            selected_profile=selected_profile,
                            snapshot_scanned_at=snapshot_scanned_at,
                            as_of_session=expected_session,
                            partition_limit=partition_limit,
                        )
                    finally:
                        if (
                            rebase_cache_view.exists()
                            and not _is_link_or_reparse(rebase_cache_view)
                            and rebase_cache_view.resolve().parent == release.resolve()
                        ):
                            shutil.rmtree(rebase_cache_view.resolve())
                    incremented_sessions = []
                    rebased = True
                built = False
                incremented = bool(incremented_sessions)
                recovery_mode = (
                    "automatic_public_lineage_rebase"
                    if rebased
                    else (
                        "automatic_multi_session_catch_up"
                        if len(incremented_sessions) > 1
                        else "incremental"
                    )
                )
    else:
        if str(confirmed_active_universe_artifact_id or "").strip() != str(
            active["artifact_id"]
        ):
            raise ValueError("live feature-tape bootstrap confirmation mismatch")
        if confirmed_expensive_full_build is not True:
            raise ValueError("live feature-tape expensive full build is not confirmed")
        if expected_session != str(active.get("source_selection_session") or ""):
            raise ValueError("live feature-tape bootstrap source session is stale")
        observed_session = _reusable_tape_session(
            requested_tape_root,
            active=active,
            expected_session=expected_session,
        )
        if observed_session is None:
            if requested_tape_root.exists():
                raise ValueError("live feature-tape bootstrap destination is incomplete")
            release.mkdir(parents=True, exist_ok=True)
            _materialize_exact_cache_view(
                Path(daily_cache_root).resolve(),
                cache_view,
                codes=codes,
            )
            build_partitioned_shortterm_feature_tape(
                shadow_payload={**shadow, "artifact_fingerprint": shadow_fingerprint},
                metadata_references=[active["rows"]],
                daily_cache_root=cache_view,
                destination=requested_tape_root,
                selected_profile=build_default_shortterm_profile(
                    load_premarket_parameter_config()
                ),
                snapshot_scanned_at=_load_current_scan_timestamp(
                    active_universe_path,
                    expected_codes=codes,
                    scan_snapshot_path=scan_snapshot_path,
                ),
                partition_limit=partition_limit,
            )
            built = True
            recovery_mode = "confirmed_bootstrap"
        else:
            current_inputs = current_daily_tape_inputs(requested_tape_root, Path(daily_cache_root))
            existing_receipt = _load_json(requested_tape_root / RECEIPT_FILENAME)
            if any(existing_receipt.get(key) != value for key, value in current_inputs.items()):
                raise ValueError("existing bootstrap inputs changed; use incremental refresh")
            built = False
        tape_root = requested_tape_root
    descriptor = package_public_feature_tape_set(
        source_root=tape_root,
        public_data_root=public_data_root,
        active_universe_path=active_universe_path,
        descriptor_path=descriptor_path,
        legacy_base_path=(
            Path(descriptor_path).parent / "public_shortterm_simulation_base.json"
        ),
    )
    result = {
        "schema_version": SCHEMA_VERSION,
        "ok": True,
        "active_universe_artifact_id": active["artifact_id"],
        "tape_source_active_universe_artifact_id": _tape_source_artifact_id(
            tape_root,
            releases,
        ),
        "universe_count": active["universe_count"],
        "membership_fingerprint": active["membership_fingerprint"],
        "partition_limit": partition_limit,
        "partition_count": descriptor["partition_count"],
        "set_id": descriptor["set_id"],
        "descriptor_id": descriptor["descriptor_id"],
        "built": built,
        "incremented": incremented,
        "incremented_sessions": incremented_sessions,
        "rebased": rebased,
        "operator_confirmed_price_scales": price_scale_confirmations,
        "recovery_mode": recovery_mode,
        "source_seal_adopted": source_seal_adopted,
        "precomputed_transfer": precomputed_transfer,
        "server_compute_fallback": (
            safe_policy == BUILD_POLICY_INCREMENTAL
            and precomputed_transfer.get("status")
            in {"not_available", "rejected_fallback"}
            and recovery_mode != "precomputed_transfer_adopted"
        ),
        "build_policy": safe_policy,
        "daily_full_rebuild_allowed": False,
        "tape_as_of_session": expected_session,
        "public_simulation_only": True,
        "orders_authorized": False,
        "tape_root": str(tape_root),
        "descriptor_path": str(descriptor_path),
    }
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--active-universe",
        type=Path,
        default=configured_active_universe_path(),
    )
    parser.add_argument("--daily-cache-root", type=Path, default=ROOT / "cache" / "daily")
    parser.add_argument("--release-root", type=Path, default=DEFAULT_RELEASE_ROOT)
    parser.add_argument("--public-data-root", type=Path, default=ROOT / "public-web" / "public" / "data")
    parser.add_argument("--descriptor", type=Path, default=DEFAULT_DESCRIPTOR)
    parser.add_argument("--partition-limit", type=int, default=DEFAULT_AWS_PARTITION_UNIVERSE_COUNT)
    parser.add_argument("--build-policy", choices=BUILD_POLICIES, default=BUILD_POLICY_INCREMENTAL)
    parser.add_argument("--confirm-active-universe-artifact-id")
    parser.add_argument("--confirm-expensive-full-build", action="store_true")
    parser.add_argument("--confirm-unsealed-previous-set-id")
    parser.add_argument("--confirm-price-scale", action="append", default=[])
    parser.add_argument("--status", type=Path, default=DEFAULT_STATUS)
    parser.add_argument(
        "--attempt-status",
        type=Path,
        default=DEFAULT_STATUS.with_name("live_partitioned_feature_tape.attempt.json"),
    )
    parser.add_argument("--scan-snapshot", type=Path, default=None)
    args = parser.parse_args()
    if not 1 <= args.partition_limit <= 1000:
        parser.error("--partition-limit must be between 1 and 1000")
    try:
        confirmed_price_scales = _parse_price_scale_confirmation_args(
            args.confirm_price_scale
        )
    except ValueError as exc:
        parser.error(str(exc))
    try:
        result = prepare_live_partitioned_feature_tape(
            active_universe_path=args.active_universe.resolve(),
            daily_cache_root=args.daily_cache_root.resolve(),
            release_root=args.release_root.resolve(),
            public_data_root=args.public_data_root.resolve(),
            descriptor_path=args.descriptor.resolve(),
            partition_limit=args.partition_limit,
            build_policy=args.build_policy,
            confirmed_active_universe_artifact_id=args.confirm_active_universe_artifact_id,
            confirmed_expensive_full_build=args.confirm_expensive_full_build,
            confirmed_unsealed_previous_set_id=args.confirm_unsealed_previous_set_id,
            confirmed_price_scales=confirmed_price_scales,
            scan_snapshot_path=(args.scan_snapshot.resolve() if args.scan_snapshot is not None else None),
        )
    except DailyCacheCalendarMismatchError as exc:
        attempt = {
            "ok": False,
            "status": "failed",
            "error_code": "daily_cache_calendar_mismatch",
            "error": str(exc),
            "modal_session": exc.modal_session,
            "modal_count": exc.modal_count,
            "mismatched_count": exc.mismatched_count,
            "mismatched_sample": exc.mismatched_sample,
            "session_counts": exc.session_counts,
            "public_simulation_only": True,
            "orders_authorized": False,
        }
        write_json_atomic(args.attempt_status.resolve(), attempt)
        print(json.dumps(attempt, ensure_ascii=False, sort_keys=True))
        return DAILY_CACHE_CALENDAR_MISMATCH_EXIT_CODE
    write_json_atomic(args.status.resolve(), result)
    write_json_atomic(args.attempt_status.resolve(), result)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
