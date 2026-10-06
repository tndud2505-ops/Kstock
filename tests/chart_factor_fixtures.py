"""Explicit component vectors for consumer contract tests (not detector tests)."""
from shared.analysis.chart_factors import SCORE_MODEL_VERSION, scoring_identity


def factor_fields(chart=50.0, trend=50.0, as_of="20260907"):
    return {"score_model_version": SCORE_MODEL_VERSION, "chart_type_score": chart,
            "trend_structure_score": trend, "chart_factor_evidence": {
                "status": "ok", "asOf": as_of, "input_id": "a" * 64,
                "calculation_id": scoring_identity(), "chartScore": chart, "trendScore": trend,
            }}
