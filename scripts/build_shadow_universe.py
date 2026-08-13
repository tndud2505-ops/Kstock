from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from domains.strategy_parameters.promotion_policy import write_json_atomic
from domains.universe.shadow_universe import (
    build_pinned_active_common_equity_evidence,
    build_shadow_universe,
    verify_legacy_common_equity_evidence,
)
from domains.universe.symbol_exclusion_policy import public_data_exclusion_codes
from domains.universe.tradable_core import (
    TRADABLE_CORE_REFERENCE_PATH,
    load_tradable_core_reference_codes,
    resolve_tradable_core_reference_path,
)


DEFAULT_SHADOW_ROOT = ROOT / "cache" / "shadow-universe"
LEGACY_COMMON_EQUITY_REFERENCE = (
    ROOT
    / "data"
    / "reference"
    / "manual_universe_kr_common_equity_candidates_reference.json"
)


def _load_source(path: Path, *, label: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"{label} is unreadable") from exc
    if not isinstance(payload, dict):
        raise ValueError(f"{label} must be an object")
    source = payload.get("source")
    rows = payload.get("rows")
    if not isinstance(source, dict) or not isinstance(rows, list) or not all(
        isinstance(row, dict) for row in rows
    ):
        raise ValueError(f"{label} must contain source and rows")
    return source, rows


def _load_legacy_common_equity_reference() -> dict[str, Any]:
    try:
        payload = json.loads(
            LEGACY_COMMON_EQUITY_REFERENCE.read_text(encoding="utf-8")
        )
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError("legacy common-equity reference is unreadable") from exc
    if not isinstance(payload, dict):
        raise ValueError("legacy common-equity reference must be an object")
    return verify_legacy_common_equity_evidence(payload)


def _load_active_common_equity_reference() -> dict[str, Any]:
    return build_pinned_active_common_equity_evidence(
        codes=load_tradable_core_reference_codes(TRADABLE_CORE_REFERENCE_PATH),
        source_bytes=TRADABLE_CORE_REFERENCE_PATH.read_bytes(),
    )


def _is_link_or_junction(path: Path) -> bool:
    if path.is_symlink():
        return True
    try:
        return bool(path.stat().st_file_attributes & 0x400)
    except (AttributeError, OSError):
        return False


def _shadow_output(as_of: str) -> Path:
    if len(as_of) != 8 or not as_of.isdigit():
        raise ValueError("shadow universe output as_of is invalid")
    cache_root = ROOT / "cache"
    shadow_root = DEFAULT_SHADOW_ROOT
    for path in (cache_root, shadow_root):
        if path.exists() and _is_link_or_junction(path):
            raise ValueError("shadow universe output root must not be a link or junction")
    resolved_cache = cache_root.resolve()
    resolved_root = shadow_root.resolve()
    if resolved_cache not in resolved_root.parents:
        raise ValueError("shadow universe output root escaped the repository cache")
    as_of_root = resolved_root / as_of
    if as_of_root.exists() and _is_link_or_junction(as_of_root):
        raise ValueError("shadow universe dated output root must not be a link or junction")
    resolved_as_of_root = as_of_root.resolve()
    if resolved_root not in resolved_as_of_root.parents:
        raise ValueError("shadow universe dated output root escaped the shadow cache")
    return resolved_as_of_root / "shadow_universe.json"


def main() -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Build a sealed maximum-safe research-only universe of up to "
            "2,000 codes from offline sources."
        )
    )
    parser.add_argument("--kiwoom-master", type=Path, required=True)
    parser.add_argument("--krx-master", type=Path, required=True)
    parser.add_argument("--history", type=Path, required=True)
    parser.add_argument("--selection-session", required=True)
    parser.add_argument("--target-count", type=int, default=2_000)
    args = parser.parse_args()
    kiwoom_source, kiwoom_rows = _load_source(
        args.kiwoom_master,
        label="Kiwoom master source",
    )
    krx_source, krx_rows = _load_source(
        args.krx_master,
        label="KRX master source",
    )
    history_source, history_rows = _load_source(
        args.history,
        label="daily history source",
    )
    output = _shadow_output(str(kiwoom_source.get("as_of") or ""))
    report = build_shadow_universe(
        kiwoom_rows=kiwoom_rows,
        krx_rows=krx_rows,
        history_rows=history_rows,
        active_codes=load_tradable_core_reference_codes(
            resolve_tradable_core_reference_path()
        ),
        kiwoom_source=kiwoom_source,
        krx_source=krx_source,
        history_source=history_source,
        selection_session=args.selection_session,
        explicit_exclusion_codes=public_data_exclusion_codes(),
        active_common_equity_evidence=_load_active_common_equity_reference(),
        legacy_common_equity_evidence=_load_legacy_common_equity_reference(),
        target_count=args.target_count,
    )
    write_json_atomic(output, report)
    print(
        json.dumps(
            {
                "status": "shadow_universe_built",
                "output": str(output),
                "target_count": report["target_count"],
                "actual_count": report["actual_count"],
                "target_reached": report["target_reached"],
                "target_shortfall": report["target_shortfall"],
                "membership_fingerprint": report["membership_fingerprint"],
                "live_authority": False,
                "activation_allowed": False,
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
