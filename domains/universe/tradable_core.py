from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path
from typing import TYPE_CHECKING, Any, Iterable

if TYPE_CHECKING:
    from shared.models import SymbolMeta


ROOT = Path(__file__).resolve().parents[2]
TRADABLE_CORE_REFERENCE_PATH = ROOT / "data" / "tradable_core_reference_kr.json"
TRADABLE_CORE_SNAPSHOT_PATH = ROOT / "public-web" / "public" / "data" / "scan-snapshot.json"

TRADABLE_CORE_ID = "public_scan_common_equity_v1"


def resolve_tradable_core_reference_path(
    reference_path: Path | None = None,
    *,
    project_root: Path | None = None,
) -> Path:
    if reference_path is not None:
        return Path(reference_path)
    from domains.universe.active_universe import configured_active_universe_path

    if project_root is None:
        active_path = configured_active_universe_path()
        fallback_path = TRADABLE_CORE_REFERENCE_PATH
    else:
        root = Path(project_root)
        configured = str(os.environ.get("KIWOM_ACTIVE_UNIVERSE_PATH") or "").strip()
        active_path = Path(configured) if configured else root / "cache" / "active-universe" / "current.json"
        fallback_path = root / "data" / TRADABLE_CORE_REFERENCE_PATH.name
    return active_path if active_path.exists() else fallback_path


def tradable_core_membership_identity(codes: Iterable[Any]) -> dict[str, Any]:
    normalized = [str(code or "").strip() for code in codes]
    if not normalized:
        raise RuntimeError("Tradable-core membership must not be empty.")
    if len(normalized) != len(set(normalized)):
        raise RuntimeError("Tradable-core membership contains duplicate codes.")
    if any(re.fullmatch(r"\d{6}", code) is None for code in normalized):
        raise RuntimeError("Tradable-core membership contains an invalid stock code.")
    ordered = tuple(sorted(normalized))
    return {
        "codes": ordered,
        "count": len(ordered),
        "fingerprint": hashlib.sha256(
            "\n".join(ordered).encode("ascii")
        ).hexdigest(),
    }


def require_exact_tradable_core_membership(
    actual_codes: Iterable[Any],
    expected_codes: Iterable[Any],
    *,
    actual_label: str,
) -> dict[str, Any]:
    actual = tradable_core_membership_identity(actual_codes)
    expected = tradable_core_membership_identity(expected_codes)
    if actual["codes"] != expected["codes"]:
        raise RuntimeError(
            f"{actual_label} does not match the exact active tradable-core membership. "
            f"actual_count={actual['count']} expected_count={expected['count']}"
        )
    return expected


def _read_json(path: Path) -> Any:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, TypeError) as exc:
        raise RuntimeError(f"Tradable-core source is unreadable: {path}") from exc


def load_tradable_core_codes(
    snapshot_path: Path = TRADABLE_CORE_SNAPSHOT_PATH,
    *,
    minimum_count: int = 1,
    maximum_count: int | None = None,
) -> list[str]:
    payload = _read_json(Path(snapshot_path))
    rows = payload.get("rows") if isinstance(payload, dict) else None
    if not isinstance(rows, list):
        raise RuntimeError("Tradable-core snapshot must contain a rows list.")

    codes = [str(row.get("code") or "").strip() for row in rows if isinstance(row, dict)]
    if len(codes) != len(rows):
        raise RuntimeError("Tradable-core snapshot contains a non-object row.")
    if len(codes) != len(set(codes)):
        raise RuntimeError("Tradable-core snapshot contains duplicate codes.")
    if any(re.fullmatch(r"\d{6}", code) is None for code in codes):
        raise RuntimeError("Tradable-core snapshot contains an invalid stock code.")
    if len(codes) < minimum_count or (maximum_count is not None and len(codes) > maximum_count):
        allowed = f">={minimum_count}" if maximum_count is None else f"{minimum_count}..{maximum_count}"
        raise RuntimeError(
            "Tradable-core size is outside the production contract. "
            f"actual={len(codes)} allowed={allowed}"
        )
    return codes


def _reference_rows(reference_path: Path | None = None) -> tuple[Path, list[dict[str, Any]]]:
    path = resolve_tradable_core_reference_path(reference_path)
    payload = _read_json(path)
    if isinstance(payload, dict):
        from domains.universe.active_universe import verify_active_universe

        verified = verify_active_universe(payload)
        rows = verified.get("rows")
    else:
        rows = payload
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        raise RuntimeError("Tradable-core reference payload must contain stock rows.")
    return path, [dict(row) for row in rows]


def load_tradable_core_reference_codes(
    reference_path: Path | None = None,
    *,
    minimum_count: int = 1,
    maximum_count: int | None = None,
) -> list[str]:
    """Load the canonical collection membership, independent of prior output."""
    _, rows = _reference_rows(reference_path)
    codes = [str(row.get("code") or "").strip() for row in rows]
    if len(codes) != len(set(codes)):
        raise RuntimeError("Tradable-core reference contains duplicate codes.")
    if any(re.fullmatch(r"\d{6}", code) is None for code in codes):
        raise RuntimeError("Tradable-core reference contains an invalid stock code.")
    if len(codes) < minimum_count or (maximum_count is not None and len(codes) > maximum_count):
        allowed = f">={minimum_count}" if maximum_count is None else f"{minimum_count}..{maximum_count}"
        raise RuntimeError(
            "Tradable-core reference size is outside the production contract. "
            f"actual={len(codes)} allowed={allowed}"
        )
    return codes


def load_runtime_tradable_core_codes(
    *,
    project_root: Path | None = None,
    snapshot_path: Path | None = None,
    minimum_count: int = 1,
    maximum_count: int | None = None,
) -> list[str]:
    """Load the live canonical membership without relying on baked site data.

    Dynamic production universes are sealed under cache/active-universe and are
    mounted into runtime containers.  Older deployments may not have that
    artifact, so they retain the checked-in/public snapshot fallback.
    """
    root = ROOT if project_root is None else Path(project_root)
    reference_path = resolve_tradable_core_reference_path(project_root=root)
    if reference_path.exists():
        return load_tradable_core_reference_codes(
            reference_path,
            minimum_count=minimum_count,
            maximum_count=maximum_count,
        )
    resolved_snapshot = (
        Path(snapshot_path)
        if snapshot_path is not None
        else root / "public-web" / "public" / "data" / "scan-snapshot.json"
    )
    return load_tradable_core_codes(
        resolved_snapshot,
        minimum_count=minimum_count,
        maximum_count=maximum_count,
    )


def tradable_core_reference_count(reference_path: Path | None = None) -> int:
    return len(load_tradable_core_reference_codes(reference_path))


def load_tradable_core_reference_rows(
    reference_path: Path | None = None,
) -> list[dict[str, Any]]:
    _, rows = _reference_rows(reference_path)
    codes = load_tradable_core_reference_codes(reference_path)
    if [str(row.get("code") or "").strip() for row in rows] != codes:
        raise RuntimeError("Tradable-core reference rows changed while loading.")
    return rows


def load_tradable_core_reference_universe(
    reference_path: Path | None = None,
) -> list[SymbolMeta]:
    from shared.models import SymbolMeta

    return [
        SymbolMeta(
            code=str(row["code"]),
            name=str(row["name"]),
            market=str(row.get("market") or "") or None,
            industry=str(row.get("industry") or "") or None,
            sub_industry=str(row.get("sub_industry") or "") or None,
            is_etf=bool(row.get("is_etf", False)),
            group_key=str(row.get("group_key") or "other"),
        )
        for row in load_tradable_core_reference_rows(reference_path)
    ]


def tradable_core_count(snapshot_path: Path = TRADABLE_CORE_SNAPSHOT_PATH) -> int:
    return len(load_tradable_core_codes(snapshot_path))


def load_tradable_core_rows(
    *,
    snapshot_path: Path = TRADABLE_CORE_SNAPSHOT_PATH,
    reference_path: Path | None = None,
    minimum_count: int = 1,
    maximum_count: int | None = None,
) -> list[dict[str, Any]]:
    codes = load_tradable_core_codes(
        snapshot_path,
        minimum_count=minimum_count,
        maximum_count=maximum_count,
    )
    _, reference_payload = _reference_rows(reference_path)

    reference_by_code: dict[str, dict[str, Any]] = {}
    for raw in reference_payload:
        if not isinstance(raw, dict):
            raise RuntimeError("Tradable-core reference contains a non-object row.")
        code = str(raw.get("code") or "").strip()
        if code in reference_by_code:
            raise RuntimeError(f"Tradable-core reference contains a duplicate code: {code}")
        reference_by_code[code] = dict(raw)

    missing = [code for code in codes if code not in reference_by_code]
    if missing:
        raise RuntimeError(
            "Tradable-core codes are missing from the tradable-core reference: "
            + ", ".join(missing[:10])
        )
    return [reference_by_code[code] for code in codes]


def load_tradable_core_universe(
    *,
    snapshot_path: Path | None = None,
    reference_path: Path | None = None,
    minimum_count: int = 1,
    maximum_count: int | None = None,
) -> list[SymbolMeta]:
    from shared.models import SymbolMeta

    rows = (
        load_tradable_core_reference_rows(reference_path)
        if snapshot_path is None
        else load_tradable_core_rows(
            snapshot_path=snapshot_path,
            reference_path=reference_path,
            minimum_count=minimum_count,
            maximum_count=maximum_count,
        )
    )
    return [
        SymbolMeta(
            code=str(row["code"]),
            name=str(row["name"]),
            market=str(row.get("market") or "") or None,
            industry=str(row.get("industry") or "") or None,
            sub_industry=str(row.get("sub_industry") or "") or None,
            is_etf=bool(row.get("is_etf", False)),
            group_key=str(row.get("group_key") or "other"),
        )
        for row in rows
    ]
