from __future__ import annotations

import json
from pathlib import Path

from domains.execution.order_store_infra import OrderStore


def test_pre_submission_attempts_are_compacted_without_becoming_orders(tmp_path: Path) -> None:
    store = OrderStore(tmp_path / "orders.json")
    payload = {
        "ts": "2026-08-07T09:01:00+09:00",
        "action": "BUY",
        "code": "104700",
        "status": "ORDER_NOT_AUTHORIZED",
        "reason": "authorizer rejected",
        "broker_mode": "real",
        "qty": 1,
        "submitted_price": 1000,
    }

    store.add(payload)
    store.add({**payload, "ts": "2026-08-07T09:02:00+09:00"})

    rows = store.list_all()
    assert len(rows) == 1
    assert rows[0]["attempt_count"] == 2
    assert rows[0]["last_attempt_at"] == "2026-08-07T09:02:00+09:00"

    data = json.loads((tmp_path / "orders.json").read_text(encoding="utf-8"))
    assert len(data["orders"]) == 1


def test_recent_sessions_stops_at_requested_session_count(tmp_path: Path) -> None:
    store = OrderStore(tmp_path / "orders.json")
    for day in range(1, 5):
        store.add(
            {
                "ts": f"2026-08-0{day}T09:00:00+09:00",
                "action": "BUY",
                "code": f"10{day:04d}",
                "status": "FILLED",
            }
        )

    rows = store.list_recent_sessions(2)
    assert [str(row["ts"])[:10] for row in rows] == ["2026-08-03", "2026-08-04"]
