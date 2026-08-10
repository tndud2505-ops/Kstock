from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import pytest

from scripts import run_partitioned_research_pipeline as pipeline


KST = timezone(timedelta(hours=9))


def test_selection_session_uses_fresh_weekday_scan_across_weekend(tmp_path: Path) -> None:
    scan = tmp_path / "latest_scan.json"
    scan.write_text(
        json.dumps({"scanned_at": "2026-08-14T19:00:00+09:00"}),
        encoding="utf-8",
    )

    assert pipeline.resolve_selection_session(
        scan,
        now=datetime(2026, 8, 16, 12, 30, tzinfo=KST),
    ) == "20260814"

    with pytest.raises(ValueError, match="stale"):
        pipeline.resolve_selection_session(
            scan,
            now=datetime(2026, 8, 20, 12, 30, tzinfo=KST),
        )


def test_selected_daily_cache_is_exact_and_missing_code_fails(tmp_path: Path) -> None:
    source = tmp_path / "source"
    source.mkdir()
    for code in ("000001", "000002"):
        (source / f"{code}.pkl").write_bytes(code.encode("ascii"))

    receipt = pipeline.materialize_selected_daily_cache(
        source,
        tmp_path / "selected",
        codes=["000001", "000002"],
    )

    assert receipt["count"] == 2
    assert sorted(path.name for path in (tmp_path / "selected").iterdir()) == [
        "000001.pkl",
        "000002.pkl",
    ]
    with pytest.raises(ValueError, match="missing"):
        pipeline.materialize_selected_daily_cache(
            source,
            tmp_path / "missing",
            codes=["000001", "000003"],
        )


def test_partitioned_run_seals_research_only_result_and_never_promotes(
    tmp_path: Path,
) -> None:
    project = tmp_path / "project"
    research = tmp_path / "research"
    (project / "data").mkdir(parents=True)
    (project / "cache" / "daily").mkdir(parents=True)
    (project / "data" / "tradable_core_reference_kr.json").write_text(
        json.dumps(
            [
                {"code": "000001", "name": "One", "group_key": "g1"},
                {"code": "000002", "name": "Two", "group_key": "g2"},
            ]
        ),
        encoding="utf-8",
    )
    scan = project / "cache" / "latest_scan.json"
    scan.write_text(
        json.dumps({"scanned_at": "2026-08-14T19:00:00+09:00"}),
        encoding="utf-8",
    )
    rest_env = tmp_path / "kiwoom.rest.env"
    rest_env.write_text("test-only\n", encoding="utf-8")

    def fake_collect(**kwargs):
        source_root = Path(kwargs["source_root_base"]) / kwargs["as_of"]
        report_root = Path(kwargs["report_root_base"]) / kwargs["as_of"]
        daily = source_root / "daily"
        daily.mkdir(parents=True)
        for code in ("000001", "000002"):
            (daily / f"{code}.pkl").write_bytes(code.encode("ascii"))
        (source_root / "kiwoom-master.json").write_text(
            json.dumps(
                {
                    "rows": [
                        {"code": "000001", "name": "One"},
                        {"code": "000002", "name": "Two"},
                    ]
                }
            ),
            encoding="utf-8",
        )
        report_root.mkdir(parents=True)
        shadow_path = report_root / "shadow_universe.json"
        shadow_path.write_text(
            json.dumps(
                {
                    "codes": ["000001", "000002"],
                    "actual_count": 2,
                    "membership_fingerprint": "1" * 64,
                    "artifact_fingerprint": "2" * 64,
                }
            ),
            encoding="utf-8",
        )
        return {"report_path": str(shadow_path)}

    shadow_report = {
        "report_id": "5" * 64,
        "selected_net_positive": False,
        "promotion_blockers": [
            "point_in_time_membership_history_required",
            "selected_net_return_not_positive",
        ],
    }
    with mock.patch.object(
        pipeline,
        "collect_shadow_universe",
        side_effect=fake_collect,
    ) as collected, mock.patch.object(
        pipeline,
        "build_partitioned_shortterm_feature_tape",
        return_value={"set_id": "3" * 64, "receipt_id": "4" * 64},
    ) as built, mock.patch.object(
        pipeline,
        "run_partitioned_internal_shadow",
        return_value=shadow_report,
    ):
        result = pipeline.run_partitioned_research(
            project_root=project,
            research_root=research,
            rest_env_file=rest_env,
            scan_path=scan,
            now=datetime(2026, 8, 16, 12, 30, tzinfo=KST),
            target_count=2,
            partition_limit=1,
        )

    assert collected.call_args.kwargs["source_root_base"] == research / "sources"
    assert built.call_args.kwargs["daily_cache_root"].parent.name.startswith(
        "20260816-20260814-"
    )
    assert result["status"] == "complete"
    assert result["universe_count"] == 2
    assert result["live_apply_allowed"] is False
    assert result["promotion_allowed"] is False
    assert result["orders_authorized"] is False
    assert result["partition_returns_combined"] is False
    assert "selected_net_return_not_positive" in result["promotion_blockers"]
    latest = json.loads((research / "latest.json").read_text(encoding="utf-8"))
    assert latest["receipt_id"] == result["receipt_id"]


def test_partitioned_run_rejects_checkout_output(tmp_path: Path) -> None:
    project = tmp_path / "project"
    project.mkdir()
    with pytest.raises(ValueError, match="outside"):
        pipeline.run_partitioned_research(
            project_root=project,
            research_root=project / "cache" / "research",
            rest_env_file=tmp_path / "env",
            scan_path=tmp_path / "scan.json",
            now=datetime(2026, 8, 16, 12, 30, tzinfo=KST),
        )


def test_partitioned_run_rejects_research_root_reparse_after_creation(
    tmp_path: Path,
) -> None:
    project = tmp_path / "project"
    research = tmp_path / "research"
    project.mkdir()
    with mock.patch.object(
        pipeline,
        "_is_link_or_reparse",
        side_effect=lambda path: Path(path) == research and research.exists(),
    ), pytest.raises(ValueError, match="links or reparses"):
        pipeline.run_partitioned_research(
            project_root=project,
            research_root=research,
            rest_env_file=tmp_path / "env",
            scan_path=tmp_path / "scan.json",
            now=datetime(2026, 8, 16, 12, 30, tzinfo=KST),
        )


def test_compose_connects_research_only_to_morning_scheduler() -> None:
    root = Path(__file__).resolve().parents[1]
    compose = (root / "compose.yaml").read_text(encoding="utf-8")
    morning = compose.split("  morning-pipeline:", 1)[1].split(
        "  public-research-scheduler:", 1
    )[0]
    trading = compose.split("  trading-scheduler:", 1)[1]

    assert 'KIWOM_PARTITIONED_RESEARCH_ENABLED: "1"' in morning
    assert "KSTOCK_PARTITIONED_RESEARCH_ROOT" in morning
    assert "KIWOM_PARTITIONED_RESEARCH_MAX_RSS_MIB" in morning
    assert "KSTOCK_PARTITIONED_RESEARCH_ROOT" not in trading


def test_partitioned_runner_has_no_order_or_runtime_promotion_surface() -> None:
    source = Path(pipeline.__file__).read_text(encoding="utf-8")
    lowered = source.lower()
    assert "submit_order" not in lowered
    assert "cancel_order" not in lowered
    assert '"live_apply_allowed": true' not in lowered
    assert '"orders_authorized": true' not in lowered
