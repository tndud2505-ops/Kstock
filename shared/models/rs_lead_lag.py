from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal


RS_LEAD_LAG_SCHEMA_VERSION = 1
INDUSTRY_LEAD_LAG_MODEL_VERSION = "industry_lead_lag_v1"

RsLeadLagPairStatus = Literal[
    "insufficient_sample",
    "relationship_unconfirmed",
    "relationship_departed",
    "waiting",
    "reaction_start",
    "caught_up",
]


DEFAULT_RS_LEAD_LAG_WEIGHTS: dict[str, dict[str, float]] = {
    "current_strength": {
        "return_20d_rank_score": 60.0,
        "return_60d_rank_score": 25.0,
        "volume_confirmation_score": 15.0,
    },
    "historical_lead": {
        "relationship_coverage_score": 30.0,
        "lag_correlation_score": 25.0,
        "direction_asymmetry_score": 20.0,
        "mean_car_3d_score": 15.0,
        "stability_score": 10.0,
    },
    "leader": {
        "current_strength_score": 50.0,
        "historical_lead_score": 50.0,
    },
    "historical_relation": {
        "lag_correlation_score": 30.0,
        "direction_asymmetry_score": 25.0,
        "mean_car_3d_score": 20.0,
        "positive_car_ratio_score": 15.0,
        "stability_score": 10.0,
    },
    "current_response": {
        "positive_spread_opportunity_score": 50.0,
        "volume_confirmation_score": 30.0,
        "short_response_turn_score": 20.0,
    },
    "follower": {
        "historical_relation_score": 70.0,
        "current_response_score": 30.0,
    },
    "role_bonus_caps": {
        "leader": 3.0,
        "follower": 3.0,
        "maximum": 5.0,
    },
}


@dataclass(frozen=True)
class RsLeadLagConfig:
    minimum_trading_days: int = 141
    minimum_observation_ratio: float = 0.95
    correlation_lookback: int = 120
    stability_lookback: int = 60
    lag_sessions: tuple[int, ...] = (1, 2, 3, 4, 5)
    event_return_threshold: float = 0.02
    event_volume_ratio_minimum: float = 1.2
    event_volume_lookback: int = 20
    event_car_sessions: int = 3
    minimum_event_count: int = 8
    minimum_lag_correlation: float = 0.20
    minimum_direction_asymmetry: float = 0.05
    minimum_positive_car_ratio: float = 0.55
    spread_return_window: int = 20
    spread_history_count: int = 120
    volume_short_window: int = 5
    volume_base_window: int = 20
    maximum_leaders: int = 3


@dataclass(frozen=True)
class RsLeadLagLeader:
    code: str
    name: str
    industry: str
    current_strength_score: float | None
    historical_lead_score: float | None
    leader_score: float | None
    confirmed_follower_count: int
    coverage_pct: float
    volume_ratio_5_20: float | None
    adjusted_return_20d: float | None
    adjusted_return_60d: float | None
    components: dict[str, float | None] = field(default_factory=dict)
    is_valid: bool = False


@dataclass(frozen=True)
class RsLeadLagPair:
    industry: str
    leader_code: str
    leader_name: str
    follower_code: str
    follower_name: str
    optimal_lag: int | None
    lag_correlation: float | None
    reverse_lag_correlation: float | None
    same_day_correlation: float | None
    direction_asymmetry: float | None
    mean_car_3d: float | None
    positive_car_ratio: float | None
    valid_event_count: int
    sample_count: int
    spread_20d: float | None
    spread_zscore: float | None
    follower_volume_ratio_5_20: float | None
    stability_score: float | None
    short_term_response_delta: float | None
    historical_relation_score: float | None
    current_response_score: float | None
    follower_score: float | None
    relation_confirmed: bool
    status: RsLeadLagPairStatus
    components: dict[str, float | None] = field(default_factory=dict)
    lag_correlations: dict[int, float | None] = field(default_factory=dict)
    reverse_lag_correlations: dict[int, float | None] = field(default_factory=dict)
    correlation_60: float | None = None
    correlation_120: float | None = None
    event_cars_3d: tuple[float, ...] = ()


@dataclass(frozen=True)
class RsLeadLagFollowerRow:
    code: str
    name: str
    primary_leader_code: str | None
    primary_leader_name: str | None
    follower_score: float | None
    optimal_lag: int | None
    relationship_strength: float | None
    status: RsLeadLagPairStatus
    alternative_leader_codes: tuple[str, ...] = ()
    # Point-in-time follower observations used by the read-only stock detail.
    # These are optional so older saved analysis payloads remain readable.
    adjusted_return_20d: float | None = None
    adjusted_return_60d: float | None = None
    volume_ratio_5_20: float | None = None


@dataclass(frozen=True)
class RsLeadLagIndustrySummary:
    industry_key: str
    industry_label: str
    member_count: int
    eligible_member_count: int
    leaders: tuple[RsLeadLagLeader, ...] = ()
    confirmed_follower_count: int = 0
    industry_return_20d_pct: float | None = None
    industry_return_60d_pct: float | None = None
    breadth_positive_20d_pct: float | None = None
    industry_momentum_score: float | None = None


@dataclass(frozen=True)
class RsLeadLagIndustryAnalysis:
    industry_key: str
    industry_label: str
    members: tuple[str, ...]
    leader_candidates: tuple[RsLeadLagLeader, ...]
    leaders: tuple[RsLeadLagLeader, ...]
    followers: tuple[RsLeadLagFollowerRow, ...]
    pairs: tuple[RsLeadLagPair, ...]
    industry_return_20d_pct: float | None = None
    industry_return_60d_pct: float | None = None
    breadth_positive_20d_pct: float | None = None
    industry_momentum_score: float | None = None


@dataclass(frozen=True)
class RsLeadLagAnalysisResult:
    analysis_model_version: str
    as_of_date: str
    formula_fingerprint: str
    status: Literal["ready", "insufficient_data"]
    industries: tuple[RsLeadLagIndustrySummary, ...]
    leaders: tuple[RsLeadLagLeader, ...]
    pairs: tuple[RsLeadLagPair, ...]
    industry_details: tuple[RsLeadLagIndustryAnalysis, ...]


@dataclass(frozen=True)
class RsLeadLagManifest:
    schema_version: int
    analysis_model_version: str
    status: Literal["ready", "insufficient_data"]
    as_of_date: str
    source_snapshot_scanned_at: str | None
    universe_fingerprint: str
    universe_count: int
    analysis_universe_fingerprint: str
    analysis_universe_count: int
    classification_coverage_ratio: float
    excluded_symbols: tuple[dict[str, str], ...]
    industry_taxonomy_version: str
    minimum_industry_size: int
    formula_fingerprint: str
    default_weights: dict[str, dict[str, float]]
    industries: tuple[RsLeadLagIndustrySummary, ...]


@dataclass(frozen=True)
class RsLeadLagScoreInputs:
    leaders: tuple[RsLeadLagLeader, ...]
    pairs: tuple[RsLeadLagPair, ...]


@dataclass(frozen=True)
class RsLeadLagIndustryDetail:
    schema_version: int
    analysis_model_version: str
    status: Literal["ready", "insufficient_data"]
    as_of_date: str
    source_snapshot_scanned_at: str | None
    universe_fingerprint: str
    industry_taxonomy_version: str
    minimum_industry_size: int
    formula_fingerprint: str
    industry_key: str
    industry_label: str
    leaders: tuple[RsLeadLagLeader, ...]
    followers: tuple[RsLeadLagFollowerRow, ...]
    pairs: tuple[RsLeadLagPair, ...]
    industry_return_20d_pct: float | None = None
    industry_return_60d_pct: float | None = None
    breadth_positive_20d_pct: float | None = None
    industry_momentum_score: float | None = None


def rs_lead_lag_default_weights() -> dict[str, dict[str, float]]:
    """Return a mutation-safe copy suitable for JSON serialization."""
    return {
        group: {key: float(value) for key, value in values.items()}
        for group, values in DEFAULT_RS_LEAD_LAG_WEIGHTS.items()
    }


def rs_lead_lag_contract_dict() -> dict[str, Any]:
    """Expose stable wire constants without coupling callers to dataclasses."""
    return {
        "schema_version": RS_LEAD_LAG_SCHEMA_VERSION,
        "analysis_model_version": INDUSTRY_LEAD_LAG_MODEL_VERSION,
        "default_weights": rs_lead_lag_default_weights(),
    }
