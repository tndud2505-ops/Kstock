from __future__ import annotations

from copy import deepcopy

import pytest

from domains.execution.execution_cost_learning import (
    build_execution_cost_report,
    validate_execution_cost_report,
)


def _orders() -> list[dict[str, object]]:
    return [
        {
            "order_no": "buy-1",
            "action": "BUY",
            "status": "FILLED",
            "filled_qty": 10,
            "submitted_price": 100.0,
            "fill_price": 100.5,
            "fees": 1.0,
            "filled_at": "2026-08-07T09:10:00+09:00",
        },
        {
            "order_no": "sell-1",
            "action": "SELL",
            "status": "FILLED",
            "filled_qty": 10,
            "submitted_price": 100.0,
            "fill_price": 99.5,
            "fees": 1.0,
            "filled_at": "2026-08-07T14:10:00+09:00",
        },
        {
            "order_no": "cancelled",
            "action": "BUY",
            "status": "CANCELLED",
            "filled_qty": 0,
            "submitted_price": 100.0,
            "fill_price": 101.0,
        },
    ]


def test_execution_cost_learning_blends_real_fills_with_safe_prior() -> None:
    report = build_execution_cost_report(
        _orders(),
        generated_at="2026-08-10T20:45:00+09:00",
    )

    assert report["status"] == "provisional"
    assert report["sample_count"] == 2
    assert report["side_counts"] == {"BUY": 1, "SELL": 1}
    assert report["observed_round_trip_cost_bps"] == pytest.approx(120.0005)
    assert report["effective_round_trip_cost_bps"] == pytest.approx(47.272773)
    assert report["orders_authorized"] is False
    assert report["evaluation_only"] is True
    validate_execution_cost_report(report)


def test_execution_cost_learning_keeps_default_without_fills() -> None:
    report = build_execution_cost_report(
        [],
        generated_at="2026-08-10T20:45:00+09:00",
    )

    assert report["status"] == "no_evidence"
    assert report["sample_count"] == 0
    assert report["observed_round_trip_cost_bps"] is None
    assert report["effective_round_trip_cost_bps"] == 40.0


def test_execution_cost_report_rejects_self_inconsistent_tampering() -> None:
    report = build_execution_cost_report(
        _orders(),
        generated_at="2026-08-10T20:45:00+09:00",
    )
    tampered = deepcopy(report)
    tampered["effective_round_trip_cost_bps"] = 1.0

    with pytest.raises(ValueError, match="fingerprint"):
        validate_execution_cost_report(tampered)


def test_execution_cost_learning_rejects_unbounded_order_input() -> None:
    with pytest.raises(ValueError, match="row cap"):
        build_execution_cost_report(
            _orders(),
            maximum_order_rows=2,
            generated_at="2026-08-10T20:45:00+09:00",
        )
