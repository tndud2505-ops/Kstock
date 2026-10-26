"""Strategy identity and entry filters; never account or order authority.

The two historical IDs retain their exact behavior. Additional instances select
an implemented family, not an import path. Shared risk/profile objects remain
owned by the account engine. A new family requires a reviewed adapter.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
import re
from typing import Any, Mapping

LEGACY = "legacy"
CHART = "chart-no-symmetric-v1"
BUILTIN_KINDS = {LEGACY: "existing_short_and_long", CHART: "chart_structure"}
KINDS = frozenset({"existing_short_and_long", "existing_shortterm", "chart_structure"})


def valid_id(value: Any) -> bool:
    return isinstance(value, str) and re.fullmatch(r"[a-z][a-z0-9_-]{0,63}", value) is not None


@dataclass(frozen=True)
class StrategyInstance:
    id: str
    kind: str
    new_buys: bool
    parameters: Mapping[str, Any]

    @property
    def is_chart(self) -> bool:
        return self.kind == "chart_structure"

    def entry_block(self, row: Mapping[str, Any], *, check_reward=True) -> str | None:
        signal = row.get("chart_signal") or {}
        plan = row.get("trade_plan") or row
        values = self.parameters
        score = signal.get("rank") if self.is_chart else row.get("runtime_total_score", row.get("total_score"))
        minimum = values.get("min_signal_rank" if self.is_chart else "min_total_score")
        if minimum is not None and (not _finite(score) or score < minimum):
            return "strategy_minimum_score"
        allowed = values.get("allowed_patterns" if self.is_chart else "allowed_setups")
        actual = signal.get("kind") if self.is_chart else plan.get("trade_setup")
        if allowed is not None and actual not in allowed:
            return "strategy_entry_filter"
        rr = plan.get("risk_reward_1")
        if check_reward and "min_reward_risk" in values and (not _finite(rr) or rr < values["min_reward_risk"]):
            return "strategy_minimum_reward_risk"
        return None


def _finite(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def resolve_instances(registry: Mapping[str, Any]) -> tuple[StrategyInstance, ...]:
    rows = registry.get("instances")
    if not isinstance(rows, list) or not rows:
        raise ValueError("strategy registry requires instances")
    result = []
    seen = set()
    for row in rows:
        if not isinstance(row, dict) or set(row) - {"id", "kind", "new_buys", "parameters"}:
            raise ValueError("unsupported strategy instance fields")
        owner = row.get("id")
        kind = row.get("kind", BUILTIN_KINDS.get(owner))
        if (not valid_id(owner) or owner == "longterm" or owner in seen or kind not in KINDS
                or type(row.get("new_buys")) is not bool
                or (owner in BUILTIN_KINDS and kind != BUILTIN_KINDS[owner])
                or (kind == "existing_short_and_long" and owner != LEGACY)):
            raise ValueError("invalid or duplicate strategy instance authority")
        parameters = row.get("parameters", {})
        if not isinstance(parameters, dict):
            raise ValueError("invalid strategy parameters")
        allowed = ({"min_signal_rank", "min_reward_risk", "allowed_patterns", "max_gap_pct"}
                   if kind == "chart_structure" else
                   {"min_total_score", "min_reward_risk", "allowed_setups"})
        if set(parameters) - allowed or (owner in BUILTIN_KINDS and parameters):
            raise ValueError("unsupported strategy parameters; preserve built-in policies")
        for key, value in parameters.items():
            if key.startswith("allowed_"):
                if (not isinstance(value, list) or not value or len(set(map(str, value))) != len(value)
                        or any(not valid_id(item) for item in value)):
                    raise ValueError("invalid strategy entry filter")
                if key == "allowed_setups" and set(value) - {"pullback", "breakout", "rebound"}:
                    raise ValueError("unsupported short-term setup")
            elif not _finite(value) or value < 0 or (key == "max_gap_pct" and value > 3):
                raise ValueError("invalid strategy numeric filter")
        # Copy nested values: callers cannot alter a composed instance by changing config.
        copied = {key: tuple(value) if isinstance(value, list) else value for key, value in parameters.items()}
        from types import MappingProxyType
        result.append(StrategyInstance(owner, kind, row["new_buys"], MappingProxyType(copied)))
        seen.add(owner)
    return tuple(result)


def resolve_instance(owner: str, registry: Mapping[str, Any] | None = None) -> StrategyInstance:
    if registry is None:
        if owner not in BUILTIN_KINDS:
            raise ValueError("unknown strategy instance")
        return StrategyInstance(owner, BUILTIN_KINDS[owner], True, {})
    for instance in resolve_instances(registry):
        if instance.id == owner:
            return instance
    raise ValueError("unknown strategy instance")
