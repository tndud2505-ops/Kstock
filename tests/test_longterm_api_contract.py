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

    def test_manual_group_contract_rejects_stale_longterm_cache(self) -> None:
        self.assertFalse(
            api_server._longterm_board_respects_manual_group_contract(
                {
                    "candidates": [
                        {
                            "code": "005930",
                            "group_key": "semiconductor",
                            "sector": "semiconductor",
                            "classification": {"sector": "broadcast_equipment"},
                        }
                    ]
                }
            )
        )
        self.assertTrue(
            api_server._longterm_board_respects_manual_group_contract(
                {
                    "candidates": [
                        {
                            "code": "005930",
                            "group_key": "semiconductor",
                            "sector": "semiconductor",
                            "classification": {"sector": "semiconductor"},
                        }
                    ]
                }
            )
        )

    def test_build_longterm_universe_audit_returns_manual_only_contract(self) -> None:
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
            ):
                report = api_server._build_longterm_universe_audit()

        self.assertEqual(report["universe_policy"], "manual_universe_only")
        self.assertEqual(report["manual_universe_count"], 1)
        self.assertNotIn("phase_target_1500", report)
        self.assertNotIn("mapping_expansion_linkage", report)
        self.assertEqual(report["source_files"]["manual_universe_cache"], str(universe_path))

    def test_longterm_universe_audit_log_batch_export_is_removed(self) -> None:
        with self.assertRaises(Exception) as ctx:
            api_server.longterm_universe_audit_log_batch_export(api_server._LongTermBatchExportLogBody(batch_key="legacy", row_count=1))
        self.assertEqual(getattr(ctx.exception, "error", None), "LEGACY_LONGTERM_BATCH_EXPORT_REMOVED")

    def test_longterm_issue_queue_response_omits_phase1500_legacy_fields(self) -> None:
        payload = api_server._longterm_issue_queue_response({"items": []}, api_server._build_longterm_issue_classifier())

        for token in (
            "last_mapping_apply_impact",
            "mapping_apply_impact_history",
            "mapping_apply_impact_summary",
            "phase1500_batch_export_history",
            "operator_weekly_scorecard",
        ):
            self.assertNotIn(token, payload)

    def test_legacy_longterm_snapshot_cache_is_rebuilt_from_manual_universe(self) -> None:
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
            ):
                payload = api_server._load_or_build_longterm_universe_snapshot_payload(force_refresh=False)

        self.assertEqual(payload["manual_universe_count"], 1)
        self.assertEqual(payload["item_count"], 1)
        self.assertEqual(payload["items"][0]["code"], "000020")
        self.assertEqual(payload["items"][0]["universe_source"], "manual_universe")
        self.assertNotIn("expansion_count", payload)
        self.assertNotIn("current_universe_count", payload)

    def test_longterm_snapshot_falls_back_when_runtime_universe_cache_is_absent(self) -> None:
        with TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            (tmp_path / "data").mkdir()
            (tmp_path / "data" / "manual_universe_kr.json").write_text(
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

            with (
                mock.patch.object(api_server, "_ROOT", tmp_path),
                mock.patch.object(api_server, "_UNIVERSE_CACHE_PATH", tmp_path / "missing-universe.json"),
                mock.patch.object(api_server, "_LONGTERM_UNIVERSE_SNAPSHOT_PATH", snapshot_path),
                mock.patch.object(api_server, "_LONGTERM_TAXONOMY_PATH", taxonomy_path),
                mock.patch.object(api_server, "_DAILY_CACHE_DIR", tmp_path / "daily"),
            ):
                payload = api_server._load_or_build_longterm_universe_snapshot_payload(force_refresh=False)

        self.assertEqual(payload["manual_universe_count"], 1)
        self.assertEqual(payload["item_count"], 1)
        self.assertEqual(payload["items"][0]["code"], "000020")


if __name__ == "__main__":
    unittest.main()
