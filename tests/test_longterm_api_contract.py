from __future__ import annotations

import json
import sys
import unittest
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

_API_SERVER_PATH = ROOT / "platform" / "api" / "api_server.py"
_API_SERVER_SPEC = spec_from_file_location("kiwom_api_server_longterm_contract", _API_SERVER_PATH)
if _API_SERVER_SPEC is None or _API_SERVER_SPEC.loader is None:
    raise RuntimeError(f"Unable to load api_server from {_API_SERVER_PATH}")
api_server = module_from_spec(_API_SERVER_SPEC)
_API_SERVER_SPEC.loader.exec_module(api_server)


class LongTermApiContractTest(unittest.TestCase):
    def test_longterm_source_uses_sealed_active_universe_rows(self) -> None:
        with TemporaryDirectory() as temp_dir:
            active_path = Path(temp_dir) / "current.json"
            active_path.write_text(
                json.dumps(
                    {
                        "schema_version": "active-tradable-core-universe-v2",
                        "rows": [{"code": "000001", "name": "one"}],
                    }
                ),
                encoding="utf-8",
            )
            rows = [{"code": "000001", "name": "one", "group_key": "other"}]
            with (
                mock.patch.object(
                    api_server,
                    "resolve_tradable_core_reference_path",
                    return_value=active_path,
                ),
                mock.patch.object(
                    api_server,
                    "load_tradable_core_reference_rows",
                    return_value=rows,
                ) as load_active_rows,
                mock.patch.object(api_server, "load_tradable_core_rows") as load_snapshot_rows,
            ):
                payload = api_server._load_longterm_universe_source_payload()

        load_active_rows.assert_called_once_with(active_path)
        load_snapshot_rows.assert_not_called()
        self.assertEqual(payload["items"], rows)
        self.assertEqual(payload["common_universe_count"], 1)

    def test_longterm_common_rows_keep_fresh_short_and_loan_risk_overlay(self) -> None:
        payload = {
            "generated_at": "2026-07-28T16:30:00+09:00",
            "items": [
                {
                    "code": "005930",
                    "name": "Samsung Electronics",
                    "group_key": "semiconductor",
                }
            ],
        }
        anomaly_risk = {
            "005930": {
                "short_sale_risk_score": 62.5,
                "loan_risk_score": 41.0,
                "anomaly_risk_penalty": 6.2,
                "anomaly_risk_flags": ["short_sale_pressure", "loan_balance_pressure"],
                "short_trade_ratio": 18.4,
                "loan_change_5d_pct": 22.1,
                "anomaly_as_of_date": "2026-07-28",
                "anomaly_risk_scoring_version": "short-loan-risk-overlay-v1",
            }
        }

        with (
            mock.patch.object(
                api_server,
                "_load_or_build_longterm_universe_snapshot_payload",
                return_value=payload,
            ),
            mock.patch.object(
                api_server,
                "load_anomaly_risk_by_code",
                return_value=anomaly_risk,
                create=True,
            ) as risk_loader,
            mock.patch.object(
                api_server,
                "load_current_runtime_profile",
                return_value={"lanes": {"longterm": {"profile": {
                    "profile_id": "long-anomaly-candidate",
                    "max_penalty": 7,
                    "anomaly_parameters": {
                        "short_window_weights": {
                            "today": 60,
                            "five_day": 30,
                            "twenty_day": 10,
                        },
                        "composite_weights": {
                            "short_flow": 90,
                            "loan_balance": 10,
                        },
                    },
                }}}},
            ),
        ):
            rows, scanned_at = api_server._longterm_rows_from_latest_snapshot()

        self.assertEqual(scanned_at, payload["generated_at"])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].anomaly_risk_penalty, 6.2)
        self.assertEqual(rows[0].short_sale_risk_score, 62.5)
        self.assertEqual(rows[0].loan_risk_score, 41.0)
        self.assertEqual(
            rows[0].anomaly_risk_flags,
            ["short_sale_pressure", "loan_balance_pressure"],
        )
        self.assertEqual(rows[0].anomaly_as_of_date, "2026-07-28")
        risk_loader.assert_called_once()
        self.assertEqual(
            risk_loader.call_args.kwargs["score_parameters"][
                "short_window_weights"
            ]["today"],
            60,
        )

    def test_longterm_state_endpoint_wraps_engine_state_with_operator_scope(self) -> None:
        class FakeService:
            def get_state(self):
                return {
                    "engine_state": "STOPPED",
                    "is_active": False,
                    "strategy_scope": "longterm",
                    "start_available": True,
                    "stop_available": False,
                }

        with mock.patch.object(api_server, "_get_longterm_engine_service", return_value=FakeService()):
            payload = api_server.longterm_state()

        self.assertEqual(payload["ok"], True)
        self.assertEqual(payload["data"]["engine_state"], "STOPPED")
        self.assertEqual(payload["data"]["strategy_scope"], "longterm")

    def test_autotrade_state_includes_longterm_section(self) -> None:
        class FakeWebShell:
            def get_autotrade_state(self):
                return {"engine_state": "STOPPED", "mode": "real"}

        class FakeLongTerm:
            def get_state(self):
                return {"engine_state": "SCHEDULED", "strategy_scope": "longterm"}

        with (
            mock.patch.object(api_server, "_get_web_shell_service", return_value=FakeWebShell()),
            mock.patch.object(api_server, "_get_longterm_engine_service", return_value=FakeLongTerm()),
        ):
            payload = api_server.autotrade_state()

        self.assertEqual(payload["data"]["engine_state"], "STOPPED")
        self.assertEqual(payload["data"]["longterm"]["engine_state"], "SCHEDULED")
        self.assertEqual(payload["data"]["longterm"]["strategy_scope"], "longterm")

    def test_load_or_build_longterm_board_force_refresh_bypasses_stale_cache(self) -> None:
        class FakeService:
            def __init__(self) -> None:
                self.refresh_calls = 0
                self.last_rows = None

            def load_cached_board(self) -> dict[str, object]:
                return {
                    "candidates": [
                        {
                            "code": "005930",
                            "group_key": "semiconductor",
                            "sector": "semiconductor",
                            "classification": {"sector": "broadcast_equipment"},
                        }
                    ],
                    "diagnostics": {"input_rows": 1},
                }

            def refresh_board(self, *, rows, evidence_items, snapshot_scanned_at):
                self.refresh_calls += 1
                self.last_rows = rows
                return {"candidates": [{"code": "005930", "group_key": "semiconductor", "sector": "semiconductor", "classification": {"sector": "semiconductor"}}]}

            def build_board(self, *, rows, evidence_items, snapshot_scanned_at):
                raise AssertionError("build_board should not run when force_refresh=True")

        service = FakeService()
        rows = [type("Row", (), {"code": "005930"})()]
        with (
            mock.patch.object(api_server, "_longterm_rows_from_latest_snapshot", return_value=(rows, "2026-06-24T10:00:00+09:00")),
            mock.patch.object(api_server, "_longterm_evidence_from_config_file", return_value=[]),
            mock.patch.object(api_server, "_default_longterm_evidence_items", return_value=[]),
            mock.patch.object(api_server, "_attach_longterm_review_delta", side_effect=lambda board, service=None: board),
        ):
            payload = api_server._load_or_build_longterm_board(service, force_refresh=True)

        self.assertEqual(service.refresh_calls, 1)
        self.assertEqual(payload["candidates"][0]["classification"]["sector"], "semiconductor")

    def test_industry_group_contract_rejects_internally_consistent_old_group_cache(self) -> None:
        rows = [type("Row", (), {"code": "005930", "industry": "반도체 제조업"})()]
        self.assertFalse(
            api_server._longterm_board_respects_industry_groups(
                {
                    "candidates": [
                        {
                            "code": "005930",
                            "group_key": "semiconductor",
                            "sector": "semiconductor",
                            "classification": {"sector": "semiconductor"},
                            "industry": "old label",
                        }
                    ]
                }, rows
            )
        )
        self.assertTrue(
            api_server._longterm_board_respects_industry_groups(
                {
                    "candidates": [
                        {
                            "code": "005930",
                            "group_key": "semiconductor",
                            "sector": "semiconductor",
                            "classification": {"sector": "semiconductor"},
                            "industry": "반도체",
                            "sub_industry": "반도체 제조업",
                        }
                    ]
                }, rows
            )
        )

    def test_build_longterm_universe_audit_uses_shared_tradable_core_contract(self) -> None:
        with TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            universe_path = tmp_path / "universe_today.json"
            taxonomy_path = tmp_path / "taxonomy.json"
            universe_path.write_text(
                json.dumps(
                    {
                        "generated_at": "2026-06-24T09:00:00+09:00",
                        "items": [
                            {
                                "code": "000020",
                                "name": "동화약품",
                                "group_key": "pharma",
                                "industry": "제약",
                                "sub_industry": None,
                                "market": "KOSPI",
                                "is_etf": False,
                            }
                        ],
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            taxonomy_path.write_text(
                json.dumps({"sector_aliases": {"pharma": {"sector": "pharma"}}}, ensure_ascii=False),
                encoding="utf-8",
            )
            with (
                mock.patch.object(api_server, "_UNIVERSE_CACHE_PATH", universe_path),
                mock.patch.object(api_server, "_LONGTERM_TAXONOMY_PATH", taxonomy_path),
                mock.patch.object(api_server, "_DAILY_CACHE_DIR", tmp_path / "daily"),
                mock.patch.object(api_server, "_LONGTERM_ISSUE_QUEUE_PATH", tmp_path / "queue.json"),
                mock.patch.object(
                    api_server,
                    "_load_longterm_universe_source_payload",
                    return_value={
                        "items": json.loads(universe_path.read_text(encoding="utf-8"))["items"],
                        "source": "shared_tradable_core",
                        "universe_id": "public_scan_common_equity_v1",
                        "common_universe_count": 1,
                        "membership_fingerprint": "fixture",
                        "reference_master_source": "tradable_core_reference_kr.json",
                    },
                ) as source_loader,
            ):
                report = api_server._build_longterm_universe_audit()

        source_loader.assert_called_once_with()
        self.assertEqual(report["universe_policy"], "shared_tradable_core")
        self.assertEqual(report["universe_id"], "public_scan_common_equity_v1")
        self.assertEqual(report["common_universe_count"], 1)
        self.assertNotIn("phase_target_1500", report)
        self.assertNotIn("mapping_expansion_linkage", report)
        self.assertIn("common_core_snapshot", report["source_files"])
        self.assertIn("reference_master", report["source_files"])

    def test_longterm_universe_audit_log_batch_export_is_removed(self) -> None:
        with self.assertRaises(Exception) as ctx:
            api_server.longterm_universe_audit_log_batch_export(api_server._LongTermBatchExportLogBody(batch_key="legacy", row_count=1))
        self.assertEqual(getattr(ctx.exception, "error", None), "LEGACY_LONGTERM_BATCH_EXPORT_REMOVED")

    def test_longterm_issue_queue_response_omits_phase1500_legacy_fields(self) -> None:
        with mock.patch.object(api_server, "_longterm_universe_meta_by_code", return_value={}):
            payload = api_server._longterm_issue_queue_response({"items": []}, api_server._build_longterm_issue_classifier())

        for token in (
            "last_mapping_apply_impact",
            "mapping_apply_impact_history",
            "mapping_apply_impact_summary",
            "phase1500_batch_export_history",
            "operator_weekly_scorecard",
        ):
            self.assertNotIn(token, payload)

    def test_legacy_longterm_snapshot_cache_is_rebuilt_from_shared_tradable_core(self) -> None:
        with TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            universe_path = tmp_path / "universe_today.json"
            snapshot_path = tmp_path / "longterm_universe_snapshot.json"
            taxonomy_path = tmp_path / "taxonomy.json"
            daily_cache_dir = tmp_path / "daily"
            daily_cache_dir.mkdir()
            universe_path.write_text(
                json.dumps(
                    {
                        "generated_at": "2026-06-24T09:00:00+09:00",
                        "items": [
                            {
                                "code": "000020",
                                "name": "동화약품",
                                "group_key": "pharma",
                                "industry": "제약",
                                "sub_industry": None,
                                "market": "KOSPI",
                                "is_etf": False,
                            }
                        ],
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            snapshot_path.write_text(
                json.dumps(
                    {
                        "generated_at": "2026-06-17T10:49:40+09:00",
                        "item_count": 2500,
                        "current_universe_count": 1140,
                        "expansion_count": 1360,
                        "taxonomy_review_required_count": 1360,
                        "items": [
                            {
                                "code": "039010",
                                "name": "legacy",
                                "group_key": "other",
                            }
                        ],
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            taxonomy_path.write_text(json.dumps({"sector_aliases": {}}, ensure_ascii=False), encoding="utf-8")

            with (
                mock.patch.object(api_server, "_UNIVERSE_CACHE_PATH", universe_path),
                mock.patch.object(api_server, "_LONGTERM_UNIVERSE_SNAPSHOT_PATH", snapshot_path),
                mock.patch.object(api_server, "_LONGTERM_TAXONOMY_PATH", taxonomy_path),
                mock.patch.object(api_server, "_DAILY_CACHE_DIR", daily_cache_dir),
                mock.patch.object(
                    api_server,
                    "_load_longterm_universe_source_payload",
                    return_value={
                        "items": json.loads(universe_path.read_text(encoding="utf-8"))["items"],
                        "source": "shared_tradable_core",
                        "universe_id": "public_scan_common_equity_v1",
                        "common_universe_count": 1,
                        "membership_fingerprint": "fixture",
                        "reference_master_source": "tradable_core_reference_kr.json",
                    },
                ),
            ):
                payload = api_server._load_or_build_longterm_universe_snapshot_payload(force_refresh=False)

        self.assertEqual(payload["common_universe_count"], 1)
        self.assertEqual(payload["universe_id"], "public_scan_common_equity_v1")
        self.assertEqual(payload["item_count"], 1)
        self.assertEqual(payload["items"][0]["code"], "000020")
        self.assertEqual(payload["items"][0]["universe_source"], "shared_tradable_core")
        self.assertEqual(payload["items"][0]["taxonomy_resolution_method"], "tradable_core_reference")
        self.assertNotIn("expansion_count", payload)
        self.assertNotIn("current_universe_count", payload)

    def test_metadata_repair_invalidates_same_membership_universe_cache(self) -> None:
        row = {"code": "059100", "group_key": "unclassified_059100", "industry": None,
               "universe_source": "shared_tradable_core", "taxonomy_resolution_method": "tradable_core_reference"}
        payload = {"universe_id": api_server.TRADABLE_CORE_ID, "common_universe_count": 1,
                   "item_count": 1, "membership_fingerprint": "same", "items": [row]}
        source = {"membership_fingerprint": "same", "items": [dict(row)]}
        with mock.patch.object(api_server, "_load_longterm_universe_source_payload", return_value=source):
            self.assertTrue(api_server._cached_longterm_universe_snapshot_is_current_common_core(payload))
            source["items"][0]["industry"] = "전자부품 제조업"
            self.assertFalse(api_server._cached_longterm_universe_snapshot_is_current_common_core(payload))

    def test_longterm_snapshot_fails_closed_when_common_core_snapshot_is_absent(self) -> None:
        with TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            (tmp_path / "data").mkdir()
            (tmp_path / "data" / "tradable_core_reference_kr.json").write_text(
                json.dumps(
                    [
                        {
                            "code": "000020",
                            "name": "?숉솕?쏀뭹",
                            "group_key": "pharma",
                            "industry": "?쒖빟",
                            "sub_industry": None,
                            "market": "KOSPI",
                            "is_etf": False,
                        }
                    ],
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            taxonomy_path = tmp_path / "taxonomy.json"
            taxonomy_path.write_text(json.dumps({"sector_aliases": {}}, ensure_ascii=False), encoding="utf-8")
            snapshot_path = tmp_path / "longterm_universe_snapshot.json"

            with self.assertRaisesRegex(RuntimeError, "Tradable-core source is unreadable"):
                with (
                    mock.patch.object(api_server, "_ROOT", tmp_path),
                    mock.patch.object(api_server, "_UNIVERSE_CACHE_PATH", tmp_path / "missing-universe.json"),
                    mock.patch.object(api_server, "_LONGTERM_UNIVERSE_SNAPSHOT_PATH", snapshot_path),
                    mock.patch.object(api_server, "_LONGTERM_TAXONOMY_PATH", taxonomy_path),
                    mock.patch.object(api_server, "_DAILY_CACHE_DIR", tmp_path / "daily"),
                ):
                    api_server._load_or_build_longterm_universe_snapshot_payload(force_refresh=False)


if __name__ == "__main__":
    unittest.main()
