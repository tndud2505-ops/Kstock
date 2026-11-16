from __future__ import annotations

from dataclasses import dataclass, field
import math


# Selected follower pair and calculation context, exposed for display only.
LEAD_LAG_EVIDENCE_FIELDS = (
    "industry", "leader_code", "leader_name", "follower_code", "follower_name",
    "optimal_lag", "lag_correlation", "reverse_lag_correlation", "same_day_correlation",
    "direction_asymmetry", "mean_car_3d", "positive_car_ratio", "valid_event_count",
    "sample_count", "spread_20d", "spread_zscore", "follower_volume_ratio_5_20",
    "stability_score", "short_term_response_delta", "historical_relation_score",
    "current_response_score", "follower_score", "relation_confirmed", "status",
    "correlation_60", "correlation_120",
    "direction_observation_count", "direction_match_count",
    "lag_correlations", "reverse_lag_correlations",
    "schema_version", "as_of_date", "correlation_lookback", "stability_lookback",
    "event_car_sessions", "positive_event_count", "leader_role_score", "follower_role_score",
)


def public_lead_lag_evidence(value: object) -> dict[str, object] | None:
    """Project optional display evidence without publishing arbitrary nested data."""
    if not isinstance(value, dict):
        return None
    evidence = {
        key: (None if isinstance(item, float) and not math.isfinite(item) else item)
        for key, item in value.items()
        if key in LEAD_LAG_EVIDENCE_FIELDS
        and key not in {"lag_correlations", "reverse_lag_correlations"}
        and (item is None or isinstance(item, (str, int, float, bool)))
    }
    for key in ("lag_correlations", "reverse_lag_correlations"):
        correlations = value.get(key)
        if isinstance(correlations, dict):
            evidence[key] = {
                str(lag): (None if isinstance(item, float) and not math.isfinite(item) else item)
                for lag, item in correlations.items()
                if not isinstance(lag, bool) and isinstance(lag, (int, str))
                and str(lag) in {"1", "2", "3", "4", "5"}
                and (item is None or (not isinstance(item, bool) and isinstance(item, (int, float))))
            }
    return evidence or None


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
    rs_scoring_version: str | None = None
    lead_lag_status: str | None = None
    lead_lag_days: int | None = None
    # Display provenance only; never an input to role selection or scoring.
    lead_lag_evidence: dict[str, object] | None = None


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
