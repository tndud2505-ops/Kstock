from __future__ import annotations

import json
import re
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from shared.models import SymbolMeta


ROOT = Path(__file__).resolve().parents[2]
MASTER_UNIVERSE_PATH = ROOT / "data" / "manual_universe_kr.json"
TRADABLE_CORE_SNAPSHOT_PATH = ROOT / "public-web" / "public" / "data" / "scan-snapshot.json"

TRADABLE_CORE_ID = "public_scan_common_equity_v1"
TRADABLE_CORE_TARGET_COUNT = 948
TRADABLE_CORE_MIN_COUNT = 900


def _read_json(path: Path) -> Any:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, TypeError) as exc:
        raise RuntimeError(f"Tradable-core source is unreadable: {path}") from exc


def load_tradable_core_codes(
    snapshot_path: Path = TRADABLE_CORE_SNAPSHOT_PATH,
    *,
    minimum_count: int = TRADABLE_CORE_MIN_COUNT,
    maximum_count: int = TRADABLE_CORE_TARGET_COUNT,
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
    if not minimum_count <= len(codes) <= maximum_count:
        raise RuntimeError(
            "Tradable-core size is outside the production contract. "
            f"actual={len(codes)} allowed={minimum_count}..{maximum_count}"
        )
    return codes


def tradable_core_count(snapshot_path: Path = TRADABLE_CORE_SNAPSHOT_PATH) -> int:
    return len(load_tradable_core_codes(snapshot_path))


def load_tradable_core_rows(
    *,
    snapshot_path: Path = TRADABLE_CORE_SNAPSHOT_PATH,
    master_path: Path = MASTER_UNIVERSE_PATH,
    minimum_count: int = TRADABLE_CORE_MIN_COUNT,
    maximum_count: int = TRADABLE_CORE_TARGET_COUNT,
) -> list[dict[str, Any]]:
    codes = load_tradable_core_codes(
        snapshot_path,
        minimum_count=minimum_count,
        maximum_count=maximum_count,
    )
    master_payload = _read_json(Path(master_path))
    if not isinstance(master_payload, list):
        raise RuntimeError("Master universe payload must be a list.")

    master_by_code: dict[str, dict[str, Any]] = {}
    for raw in master_payload:
        if not isinstance(raw, dict):
            raise RuntimeError("Master universe contains a non-object row.")
        code = str(raw.get("code") or "").strip()
        if code in master_by_code:
            raise RuntimeError(f"Master universe contains a duplicate code: {code}")
        master_by_code[code] = dict(raw)

    missing = [code for code in codes if code not in master_by_code]
    if missing:
        raise RuntimeError(
            "Tradable-core codes are missing from the master universe: "
            + ", ".join(missing[:10])
        )
    return [master_by_code[code] for code in codes]


def load_tradable_core_universe(
    *,
    snapshot_path: Path = TRADABLE_CORE_SNAPSHOT_PATH,
    master_path: Path = MASTER_UNIVERSE_PATH,
    minimum_count: int = TRADABLE_CORE_MIN_COUNT,
    maximum_count: int = TRADABLE_CORE_TARGET_COUNT,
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
        for row in load_tradable_core_rows(
            snapshot_path=snapshot_path,
            master_path=master_path,
            minimum_count=minimum_count,
            maximum_count=maximum_count,
        )
    ]
