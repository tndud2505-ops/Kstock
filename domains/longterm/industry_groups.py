"""The public comparison and long-term trading cohorts share one definition."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any


_GROUPS = json.loads(
    (Path(__file__).resolve().parents[2] / "config" / "industry_groups.json")
    .read_text(encoding="utf-8")
)
_BY_INDUSTRY = {
    industry: (group["key"], group["label"])
    for group in _GROUPS
    for industry in group["industries"]
}


def comparison_industry(row: Any) -> tuple[str, str, str]:
    """Return parent key, parent label and the exact official sub-industry.

    Input rows and their short-term group_key are never modified. RS uses the
    same whitespace normalization when building its official industry identity.
    Unknown official labels stay separate, just as in the public reader.
    """
    identity = str(getattr(row, "rs_group_key", None) or "").strip()
    official = identity[9:].strip() if identity.startswith("industry:") else ""
    if not official:
        raw_group = str(getattr(row, "group_key", "") or "").strip()
        official = raw_group[9:] if raw_group.startswith("industry:") else str(getattr(row, "industry", "") or "")
    official = re.sub(r"\s+", " ", official.strip())
    if not official:
        return "other", "기타/미분류", ""
    key, label = _BY_INDUSTRY.get(official, (official, official))
    return key, label, official
