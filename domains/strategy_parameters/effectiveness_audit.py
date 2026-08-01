from __future__ import annotations

import json
from collections import defaultdict
from typing import Any, Callable


Evaluator = Callable[
    [list[dict[str, Any]], dict[str, Any]],
    dict[str, Any],
]


CONSUMER_TRACE: tuple[dict[str, str], ...] = (
    {
        "parameter_path": "shortterm.scoring.rs.*",
        "consumer": "domains.rs.rs_logic_domain.compute_rs_follow_score",
        "verification": "tests/test_scoring_parameter_effectiveness.py",
    },
    {
        "parameter_path": "shortterm.scoring.pattern.*",
        "consumer": "domains.scan.analysis_logic_domain.score_pattern",
        "verification": "tests/test_scoring_parameter_effectiveness.py",
    },
    {
        "parameter_path": "shortterm.scoring.quality.*",
        "consumer": "domains.recommendation.scoring_logic_domain.compute_quality_score",
        "verification": "tests/test_scoring_parameter_effectiveness.py",
    },
    {
        "parameter_path": "shortterm.scoring.final.*",
        "consumer": "domains.strategy_parameters.evaluation_harness.evaluate_shortterm_profile",
        "verification": "tests/test_strategy_parameter_evaluation_harness.py",
    },
    {
        "parameter_path": "shortterm.trade.*",
        "consumer": "domains.strategy_parameters.evaluation_harness.evaluate_shortterm_profile",
        "verification": "tests/test_strategy_parameter_evaluation_harness.py",
    },
    {
        "parameter_path": "anomaly.short_window_weights",
        "consumer": "domains.anomaly.scoring_policy.compute_anomaly_risk_score",
        "verification": "tests/test_anomaly_scoring_policy.py",
    },
    {
        "parameter_path": "anomaly.composite_weights",
        "consumer": "domains.anomaly.scoring_policy.compute_anomaly_risk_score",
        "verification": "tests/test_anomaly_scoring_policy.py",
    },
    {
        "parameter_path": "anomaly.risk_range_scale",
        "consumer": "domains.anomaly.scoring_policy.compute_anomaly_risk_score",
        "verification": "tests/test_anomaly_scoring_policy.py",
    },
    {
        "parameter_path": "anomaly.max_penalty",
        "consumer": "domains.recommendation.scoring_logic_domain.compute_total_score",
        "verification": "tests/test_anomaly_scoring_policy.py",
    },
    {
        "parameter_path": "longterm.scoring.*",
        "consumer": "domains.longterm.scoring_policy.compute_longterm_score",
        "verification": "tests/test_longterm_parameter_policy.py",
    },
    {
        "parameter_path": "longterm.portfolio.*",
        "consumer": "domains.longterm.rebalance_logic_domain.build_rebalance_plan",
        "verification": "tests/test_longterm_parameter_policy.py",
    },
    {
        "parameter_path": "allocation.market_strength.*",
        "consumer": "domains.risk.premarket_parameter_policy.derive_market_strength",
        "verification": "tests/test_premarket_parameter_policy.py",
    },
    {
        "parameter_path": "allocation.curve.*",
        "consumer": "domains.risk.premarket_parameter_policy.interpolate_allocation_parameters",
        "verification": "tests/test_premarket_parameter_policy.py",
    },
    {
        "parameter_path": "allocation.ramp.*",
        "consumer": "domains.risk.regime_deployment_policy.build_continuous_deployment_plan",
        "verification": "tests/test_regime_deployment_policy.py",
    },
    {
        "parameter_path": "premarket.required_readiness",
        "consumer": "domains.risk.premarket_parameter_policy.build_premarket_parameter_policy",
        "verification": "tests/test_premarket_parameter_policy.py",
    },
)


def build_consumer_trace() -> list[dict[str, str]]:
    return [dict(row) for row in CONSUMER_TRACE]


def _signature(result: dict[str, Any]) -> str:
    relevant = {
        key: result.get(key)
        for key in (
            "objective",
            "trade_count",
            "candidate_count",
            "selected_codes",
            "selected_total_scores",
            "average_net_return_pct",
            "average_benchmark_excess_return_pct",
            "turnover_ratio",
            "action_counts",
        )
        if key in result
    }
    return json.dumps(
        relevant,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def audit_profile_effects(
    *,
    observations: list[dict[str, Any]],
    profiles: list[dict[str, Any]],
    evaluator: Evaluator,
) -> dict[str, Any]:
    if not profiles:
        return {
            "status": "no_profiles",
            "dead_parameter_paths": [],
            "paths": [],
        }
    base = next(
        (
            profile
            for profile in profiles
            if not profile.get("mutation_paths")
        ),
        profiles[0],
    )
    if not observations:
        paths = sorted(
            {
                str(path)
                for profile in profiles
                for path in profile.get("mutation_paths", [])
            }
        )
        return {
            "status": "needs_runtime_observations",
            "dead_parameter_paths": [],
            "untested_parameter_paths": paths,
            "paths": [
                {
                    "parameter_path": path,
                    "status": "untested_no_observations",
                }
                for path in paths
            ],
        }
    baseline_signature = _signature(evaluator(observations, base))
    signatures: dict[str, set[str]] = defaultdict(set)
    profile_counts: dict[str, int] = defaultdict(int)
    for profile in profiles:
        paths = [
            str(path)
            for path in list(profile.get("mutation_paths") or [])
            if str(path)
        ]
        if not paths:
            continue
        if len(paths) != 1:
            continue
        result_signature = _signature(evaluator(observations, profile))
        for path in paths:
            token = path
            profile_counts[token] += 1
            signatures[token].add(result_signature)
    rows: list[dict[str, Any]] = []
    dead: list[str] = []
    for path in sorted(signatures):
        changed = any(
            signature != baseline_signature
            for signature in signatures[path]
        )
        status = "effective" if changed else "no_observed_effect"
        if not changed:
            dead.append(path)
        rows.append(
            {
                "parameter_path": path,
                "status": status,
                "candidate_profile_count": profile_counts[path],
                "distinct_result_count": len(signatures[path]),
            }
        )
    return {
        "status": "effective" if not dead else "dead_parameters_detected",
        "dead_parameter_paths": dead,
        "untested_parameter_paths": [],
        "paths": rows,
    }
