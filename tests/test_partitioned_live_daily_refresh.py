from __future__ import annotations

import pytest

from scripts.refresh_public_longterm_daily_partitioned_via_rest import (
    SCHEMA_VERSION,
    combine_partition_reports,
)


def _report(count: int, *, end_date: str = "20260811", insufficient: int = 0):
    return {
        "ok": True,
        "end_date": end_date,
        "expected_count": count,
        "accounted_count": count,
        "refreshed_count": count - insufficient,
        "reused_count": 0,
        "failure_count": 0,
        "failures": [],
        "insufficient_history_count": insufficient,
        "insufficient_history": [
            {"code": f"{index:06d}", "rows": 10} for index in range(insufficient)
        ],
        "quarantined_count": 0,
        "public_chart_fallback_count": 0,
    }


def test_partitioned_daily_reports_form_one_exact_membership() -> None:
    combined = combine_partition_reports(
        [_report(1000, insufficient=3), _report(985, insufficient=2)],
        expected_count=1985,
        partition_limit=1000,
        max_insufficient_history=10,
    )
    assert combined["schema_version"] == SCHEMA_VERSION
    assert combined["partition_counts"] == [1000, 985]
    assert combined["expected_count"] == 1985
    assert combined["accounted_count"] == 1985
    assert combined["partitions_processed_sequentially"] is True
    assert combined["partition_results_combined"] is False


def test_partitioned_daily_rejects_session_or_global_allowance_mismatch() -> None:
    with pytest.raises(RuntimeError, match="different sessions"):
        combine_partition_reports(
            [_report(1000), _report(985, end_date="20260808")],
            expected_count=1985,
            partition_limit=1000,
        )
    with pytest.raises(RuntimeError, match="failure allowance"):
        combine_partition_reports(
            [_report(1000, insufficient=6), _report(985, insufficient=5)],
            expected_count=1985,
            partition_limit=1000,
            max_insufficient_history=10,
        )
