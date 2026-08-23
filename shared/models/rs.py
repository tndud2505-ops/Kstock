from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class RSItem:
    code: str
    name: str
    group_key: str
    leader_code: str | None
    leader_name: str | None
    rs_value: float | None
    rs_gap: float | None
    similarity: float | None
    trend_score: float | None
    total_score: float | None
    leader_rs_value: float | None = None
    is_leader: bool = False
    is_laggard_candidate: bool = False
    notes: list[str] = field(default_factory=list)


@dataclass
class RSGroupResult:
    group_key: str
    leader_code: str | None
    leader_name: str | None
    items: list[RSItem] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


@dataclass
class RSComputedData:
    groups: list[RSGroupResult] = field(default_factory=list)
    by_code: dict[str, RSItem] = field(default_factory=dict)
