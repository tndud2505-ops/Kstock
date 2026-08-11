from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from domains.risk.premarket_parameter_policy import load_premarket_parameter_config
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
    build_partitioned_shortterm_feature_tape,
)
from scripts.package_public_feature_tape_set import (
    DEFAULT_DESCRIPTOR,
    package_public_feature_tape_set,
)


SCHEMA_VERSION = "live-partitioned-feature-tape-preparation-v1"
DEFAULT_RELEASE_ROOT = ROOT / "cache" / "live-feature-tape-sets" / "releases"
DEFAULT_STATUS = ROOT / "tmp" / "live_partitioned_feature_tape.last.json"


def _load_json(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError("live feature-tape input is unreadable") from exc
    if not isinstance(payload, dict):
        raise ValueError("live feature-tape input must be an object")
    return payload


def _materialize_exact_cache_view(
    source_root: Path,
    destination: Path,
    *,
    codes: list[str],
) -> None:
    if destination.exists():
        observed = sorted(path.stem for path in destination.glob("*.pkl"))
        if observed != codes:
            raise ValueError("live feature-tape cache view conflicts")
        return
    destination.mkdir(parents=True, exist_ok=False)
    for code in codes:
        source = source_root / f"{code}.pkl"
        output = destination / f"{code}.pkl"
        if not source.is_file() or source.is_symlink():
            raise ValueError(f"live feature-tape daily cache is missing: {code}")
        try:
            os.link(source, output)
        except OSError:
            with source.open("rb") as reader, output.open("xb") as writer:
                shutil.copyfileobj(reader, writer, length=1024 * 1024)


def prepare_live_partitioned_feature_tape(
    *,
    active_universe_path: Path,
    daily_cache_root: Path,
    release_root: Path,
    public_data_root: Path,
    descriptor_path: Path,
    partition_limit: int,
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
    release = Path(release_root) / str(active["artifact_id"])
    cache_view = release / "daily"
    tape_root = release / "tape-set"
    release.mkdir(parents=True, exist_ok=True)
    _materialize_exact_cache_view(
        Path(daily_cache_root).resolve(),
        cache_view,
        codes=codes,
    )
    built = False
    if not tape_root.exists():
        build_partitioned_shortterm_feature_tape(
            shadow_payload={**shadow, "artifact_fingerprint": shadow_fingerprint},
            metadata_references=[active["rows"]],
            daily_cache_root=cache_view,
            destination=tape_root,
            selected_profile=build_default_shortterm_profile(
                load_premarket_parameter_config()
            ),
            partition_limit=partition_limit,
        )
        built = True
    descriptor = package_public_feature_tape_set(
        source_root=tape_root,
        public_data_root=public_data_root,
        active_universe_path=active_universe_path,
        descriptor_path=descriptor_path,
    )
    result = {
        "schema_version": SCHEMA_VERSION,
        "ok": True,
        "active_universe_artifact_id": active["artifact_id"],
        "universe_count": active["universe_count"],
        "membership_fingerprint": active["membership_fingerprint"],
        "partition_limit": partition_limit,
        "partition_count": descriptor["partition_count"],
        "set_id": descriptor["set_id"],
        "descriptor_id": descriptor["descriptor_id"],
        "built": built,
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
    parser.add_argument("--status", type=Path, default=DEFAULT_STATUS)
    args = parser.parse_args()
    if not 1 <= args.partition_limit <= 1000:
        parser.error("--partition-limit must be between 1 and 1000")
    result = prepare_live_partitioned_feature_tape(
        active_universe_path=args.active_universe.resolve(),
        daily_cache_root=args.daily_cache_root.resolve(),
        release_root=args.release_root.resolve(),
        public_data_root=args.public_data_root.resolve(),
        descriptor_path=args.descriptor.resolve(),
        partition_limit=args.partition_limit,
    )
    write_json_atomic(args.status.resolve(), result)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
