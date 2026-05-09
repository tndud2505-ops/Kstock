from __future__ import annotations

import json
from pathlib import Path
from typing import Iterable

from .event_rules_domain import DEFAULT_SECTOR_KEYWORDS


def _load_external_sector_keywords(config_path: str | Path | None = None) -> dict[str, tuple[str, ...]]:
    path = Path(config_path or "config/sector_keywords.json")
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}

    out: dict[str, tuple[str, ...]] = {}
    for key, values in data.items():
        if isinstance(values, list):
            clean = tuple(str(v).strip() for v in values if str(v).strip())
            if clean:
                out[str(key).strip()] = clean
    return out


def get_sector_keywords(group_key: str | None, config_path: str | Path | None = None) -> tuple[str, ...]:
    if not group_key:
        return ()
    external = _load_external_sector_keywords(config_path)
    if group_key in external:
        return external[group_key]
    return DEFAULT_SECTOR_KEYWORDS.get(group_key, ())


def match_sector_keywords(text: str, group_key: str | None, config_path: str | Path | None = None) -> list[str]:
    text = text or ""
    keywords = get_sector_keywords(group_key, config_path=config_path)
    return [kw for kw in keywords if kw and kw in text]
