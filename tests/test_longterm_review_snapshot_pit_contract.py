from __future__ import annotations

import json
import pickle
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from domains.longterm.research_service_application import (
    LONGTERM_POINT_IN_TIME_RAW_FIELDS,
    LongTermResearchService,
)
from shared.models.recommendation import RecommendationRowData
from domains.strategy_parameters.evidence_adapters import (
    build_longterm_point_in_time_evidence,
)


KST = timezone(timedelta(hours=9))


class _Series:
    def __init__(self, values: list[Any]) -> None:
        self.values = values

    def map(self, function: Any) -> "_Series":
        return _Series([function(value) for value in self.values])

    def dropna(self) -> "_Series":
        return _Series([value for value in self.values if value is not None])

    def tolist(self) -> list[Any]:
        return list(self.values)


class _Frame:
    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self.rows = rows
        self.columns = ["date", "close", "volume", "trading_value"]

    def copy(self) -> "_Frame":
        return _Frame([dict(row) for row in self.rows])

    def sort_values(self, *, by: str, ascending: bool) -> "_Frame":
        self.rows.sort(key=lambda row: row[by], reverse=not ascending)
        return self

    def __getitem__(self, key: str) -> _Series:
        return _Series([row[key] for row in self.rows])


class _Journal:
    def __init__(self) -> None:
        self.entries: list[dict[str, Any]] = []

    def append(self, entry: dict[str, Any]) -> dict[str, Any]:
        self.entries.append(entry)
        return {"schema_version": 1, "reviews": list(self.entries)}


def _write_daily_cache(path: Path, code: str) -> None:
    path.mkdir(parents=True, exist_ok=True)
    start = date(2026, 1, 2) - timedelta(days=259)
    frame = _Frame(
        [
            {
                "date": (start + timedelta(days=index)).isoformat(),
                "close": 100.0 + index * 0.2,
                "volume": 1_000_000 + index,
                "trading_value": 10_000_000_000 + index,
            }
            for index in range(260)
        ]
    )
    with (path / f"{code}.pkl").open("wb") as target:
        pickle.dump(frame, target)


def _row() -> RecommendationRowData:
    return RecommendationRowData(
        rank=1,
        total_score=70,
        signal_state="RESEARCH_ONLY",
        code="005930",
        name="Samsung Electronics",
        group_key="semiconductor",
        pattern_name="LONGTERM_UNIVERSE",
        pattern_score=50,
        rs_score=64,
        quality_score=70,
        reason="fixture",
        gap20=2.0,
        gap60=4.0,
        atr=2.5,
        vol_ratio=1.2,
        scanned_at="2026-01-02T16:00:00+09:00",
    )


def _service(tmp_path: Path) -> LongTermResearchService:
    return LongTermResearchService(
        daily_cache_dir=tmp_path / "daily",
        taxonomy_path=None,
        theme_taxonomy_path=None,
        news_topic_taxonomy_path=None,
        issue_policy_path=None,
        now_provider=lambda: datetime(2026, 1, 2, 17, 0, tzinfo=KST),
    )


def _build_board(tmp_path: Path) -> tuple[LongTermResearchService, dict[str, Any]]:
    _write_daily_cache(tmp_path / "daily", "005930")
    service = _service(tmp_path)
    service._classification_for_row = lambda row: {
        "is_classified": True,
        "confidence": 0.95,
        "source": "fixture",
        "industry": "semiconductor",
        "sector": "semiconductor",
        "sub_industry": "memory",
        "value_chain": "chip",
        "theme_tags": [],
        "review_reason": "",
    }
    board = service.build_board(
        rows=[_row()],
        evidence_items=[],
        snapshot_scanned_at="2026-01-02T16:00:00+09:00",
    )
    return service, board


def test_board_and_review_writer_preserve_verified_point_in_time_identity(
    tmp_path: Path,
) -> None:
    service, board = _build_board(tmp_path)
    source = board["point_in_time_provenance"]

    assert source["point_in_time_membership"] is True
    assert source["point_in_time_features"] is True
    assert source["point_in_time_price"] is True
    assert source["lookahead_free"] is True
    assert source["membership_count"] == 1
    for key in (
        "membership_fingerprint",
        "feature_snapshot_fingerprint",
        "price_snapshot_fingerprint",
        "source_snapshot_fingerprint",
    ):
        assert len(source[key]) == 64

    journal = _Journal()
    entry = service.capture_review_snapshot(board=board, journal=journal)

    assert entry["provenance"]["verification_status"] == "verified"
    assert entry["provenance"]["lookahead_free"] is True
    assert len(entry["review_snapshot_fingerprint"]) == 64
    assert journal.entries == [entry]
    candidate = entry["candidates"][0]
    assert candidate["price_as_of_date"] == "2026-01-02"
    assert candidate["feature_as_of_date"] == "2026-01-02"
    assert candidate["base_close"] > 0
    assert candidate["benchmark_code"] == "KOSPI"
    assert all(field in candidate for field in LONGTERM_POINT_IN_TIME_RAW_FIELDS)
    assert all(
        candidate[field] is not None
        for field in LONGTERM_POINT_IN_TIME_RAW_FIELDS
    )


def test_review_writer_recomputes_fingerprints_and_rejects_tampering(
    tmp_path: Path,
) -> None:
    service, board = _build_board(tmp_path)
    board["candidates"][0]["close"] = 1.0
    board["candidates"][0]["industry_return_3m"] = 999.0

    entry = service.capture_review_snapshot(board=board, journal=_Journal())

    assert entry["provenance"]["point_in_time_membership"] is True
    assert entry["provenance"]["point_in_time_features"] is False
    assert entry["provenance"]["point_in_time_price"] is False
    assert entry["provenance"]["lookahead_free"] is False
    assert entry["provenance"]["verification_status"] == "fail_closed"


def test_review_writer_never_promotes_self_declared_booleans_without_identity(
    tmp_path: Path,
) -> None:
    service, board = _build_board(tmp_path)
    board["point_in_time_provenance"] = {
        "point_in_time_membership": True,
        "point_in_time_features": True,
        "point_in_time_price": True,
        "lookahead_free": True,
    }

    entry = service.capture_review_snapshot(board=board, journal=_Journal())

    assert entry["provenance"]["point_in_time_membership"] is False
    assert entry["provenance"]["point_in_time_features"] is False
    assert entry["provenance"]["point_in_time_price"] is False
    assert entry["provenance"]["lookahead_free"] is False
    assert entry["provenance"]["verification_status"] == "fail_closed"


def test_daily_metrics_exposes_exact_price_session_or_none(tmp_path: Path) -> None:
    service = _service(tmp_path)
    _write_daily_cache(tmp_path / "daily", "005930")

    assert service._daily_metrics("005930")["price_as_of_date"] == "2026-01-02"
    assert service._daily_metrics("000000").get("price_as_of_date") is None


def test_writer_entry_is_consumed_by_longterm_evidence_adapter_end_to_end(
    tmp_path: Path,
) -> None:
    service, board = _build_board(tmp_path)
    entry = service.capture_review_snapshot(board=board, journal=_Journal())
    review_log = tmp_path / "longterm_review_log.json"
    review_log.write_text(
        json.dumps({"schema_version": 1, "reviews": [entry]}),
        encoding="utf-8",
    )

    start = date(2026, 1, 2) - timedelta(days=259)
    candidate_rows = [
        {
            "date": (start + timedelta(days=index)).isoformat(),
            "close": 100.0 + index * 0.2,
            "volume": 1_000_000 + index,
            "trading_value": 10_000_000_000 + index,
        }
        for index in range(386)
    ]
    benchmark_rows = [
        {
            "date": (start + timedelta(days=index)).isoformat(),
            "close": 200.0 + index * 0.1,
            "volume": 1,
            "trading_value": 1,
        }
        for index in range(386)
    ]
    with (tmp_path / "daily" / "005930.pkl").open("wb") as target:
        pickle.dump(_Frame(candidate_rows), target)
    with (tmp_path / "daily" / "KOSPI.pkl").open("wb") as target:
        pickle.dump(_Frame(benchmark_rows), target)

    artifact = build_longterm_point_in_time_evidence(
        review_log,
        daily_cache_dir=tmp_path / "daily",
    )

    assert artifact["status"] == "ready"
    assert artifact["observation_count"] == 1
    observation = artifact["observations"][0]
    assert observation["session"] == "2026-01-02"
    assert observation["code"] == "005930"
    assert observation["point_in_time_membership"] is True
    assert observation["point_in_time_features"] is True
    assert observation["point_in_time_price"] is True
    assert observation["lookahead_free"] is True
    for horizon in ("1m", "3m", "6m"):
        assert observation[f"future_return_{horizon}_pct"] is not None
        assert observation[f"benchmark_return_{horizon}_pct"] is not None
