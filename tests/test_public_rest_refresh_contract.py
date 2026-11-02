from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import refresh_public_longterm_daily_via_rest as longterm_refresh
from scripts import refresh_public_longterm_research as longterm_research
from scripts import refresh_public_scan_via_rest as scan_refresh


def _write_daily_cache(path: Path, *, end_date: str, rows: int = 20) -> pd.DataFrame:
    end = datetime.strptime(end_date, "%Y%m%d")
    dates = [(end - timedelta(days=rows - index - 1)).strftime("%Y%m%d") for index in range(rows)]
    frame = pd.DataFrame(
        {
            "date": dates,
            "open": [100.0] * rows,
            "high": [102.0] * rows,
            "low": [99.0] * rows,
            "close": [101.0] * rows,
            "volume": [1000.0] * rows,
        }
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_pickle(path)
    return frame


class _FakeRestClient:
    def __init__(self, cache_root: Path, *, fail_codes: set[str] | None = None) -> None:
        self.cache_root = cache_root
        self.fail_codes = set(fail_codes or ())
        self.login_calls = 0
        self.daily_calls: list[tuple[str, str, bool]] = []
        self.transport = SimpleNamespace(
            config=SimpleNamespace(app_key="key-value", app_secret="secret-value"),
            _token="access-token-value",
        )

    def ensure_login(self) -> None:
        self.login_calls += 1

    def backend_status(self) -> dict[str, object]:
        return {
            "ok": True,
            "backend": "kiwoom_rest_read_only",
            "connected": True,
            "live_orders_enabled": False,
            "capabilities": {"daily_bars": True, "order_submit": False, "order_cancel": False},
        }

    def get_daily(self, code: str, end_yyyymmdd: str, *, force_refresh: bool = False) -> pd.DataFrame:
        self.daily_calls.append((code, end_yyyymmdd, force_refresh))
        if code in self.fail_codes:
            raise RuntimeError(f"failed with secret-value, key-value, and access-token-value for {code}")
        return _write_daily_cache(self.cache_root / f"{code}.pkl", end_date=end_yyyymmdd)


class _ClosedSessionRestClient(_FakeRestClient):
    def get_daily(self, code: str, end_yyyymmdd: str, *, force_refresh: bool = False) -> pd.DataFrame:
        self.daily_calls.append((code, end_yyyymmdd, force_refresh))
        return _write_daily_cache(self.cache_root / f"{code}.pkl", end_date="20260717")


class PublicRestScanRefreshContractTest(unittest.TestCase):
    def test_public_projection_and_scan_snapshot_require_exact_code_coverage(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = root / "scan-snapshot.json"
            source.write_text(
                json.dumps({"rows": [{"code": "005930"}, {"code": "000660"}]}),
                encoding="utf-8",
            )
            codes = scan_refresh.load_public_codes(source, 2)
            self.assertEqual(codes, ["005930", "000660"])

            reference = root / "tradable_core_reference_kr.json"
            reference.write_text(
                json.dumps([{"code": "005930"}, {"code": "000660"}]),
                encoding="utf-8",
            )
            self.assertEqual(
                scan_refresh.load_public_codes(reference, 2),
                ["005930", "000660"],
            )

            candidate = root / "candidate.json"
            candidate.write_text(
                json.dumps(
                    {
                        "scanned_at": "2026-07-15T08:00:00+09:00",
                        "items": [{"code": "005930"}, {"code": "000660"}],
                    }
                ),
                encoding="utf-8",
            )
            cache_root = root / "daily"
            cache_root.mkdir()
            for code in codes:
                (cache_root / f"{code}.pkl").write_bytes(b"cache")

            payload = scan_refresh.validate_snapshot(candidate, codes, cache_root=cache_root)
            self.assertEqual(len(payload["items"]), 2)

            (cache_root / "000660.pkl").unlink()
            filtered = scan_refresh.validate_snapshot(
                candidate,
                codes,
                cache_root=cache_root,
                max_missing_data_exclusions=1,
            )
            self.assertEqual([item["code"] for item in filtered["items"]], ["005930"])
            self.assertEqual(filtered["snapshot"]["total_scanned"], 1)
            self.assertEqual(filtered["excluded_missing_data_codes"], ["000660"])

            runtime_filtered = scan_refresh.validate_snapshot(
                candidate,
                codes,
                cache_root=cache_root,
                runtime_unavailable_codes={"005930"},
                max_missing_data_exclusions=2,
            )
            self.assertEqual(runtime_filtered["items"], [])
            self.assertEqual(runtime_filtered["excluded_missing_data_codes"], ["000660", "005930"])

            stale_self_exclusion = root / "stale-self-exclusion.json"
            stale_self_exclusion.write_text(
                json.dumps(
                    {
                        "scanned_at": "2026-07-15T08:00:00+09:00",
                        "items": [{"code": "005930"}],
                        "excluded_missing_data_codes": ["000660"],
                    }
                ),
                encoding="utf-8",
            )
            _write_daily_cache(cache_root / "000660.pkl", end_date="20260715")
            with self.assertRaisesRegex(RuntimeError, "code mismatch"):
                scan_refresh.validate_snapshot(stale_self_exclusion, codes, cache_root=cache_root)

    def test_scan_entry_runs_rest_provider_to_temporary_output_and_atomically_promotes(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = root / "public.json"
            output = root / "cache" / "latest_scan.json"
            env_file = root / "kiwoom.rest.env"
            source.write_text(
                json.dumps({"rows": [{"code": "005930"}, {"code": "000660"}]}),
                encoding="utf-8",
            )
            output.parent.mkdir(parents=True)
            output.write_text('{"old": true}', encoding="utf-8")
            env_file.write_text("KIWOOM_REST_APP_KEY=test\nKIWOOM_REST_APP_SECRET=test\n", encoding="utf-8")
            captured_argv: list[str] = []

            def fake_scan_main() -> int:
                captured_argv.extend(sys.argv)
                self.assertEqual(os.environ.get("KIWOOM_SCAN_AUTO_REFRESH_PUBLIC_WEB"), "0")
                temporary = Path(sys.argv[sys.argv.index("--output-path") + 1])
                temporary.parent.mkdir(parents=True, exist_ok=True)
                temporary.write_text(
                    json.dumps(
                        {
                            "scanned_at": "2026-07-15T08:00:00+09:00",
                            "items": [{"code": "005930"}, {"code": "000660"}],
                        }
                    ),
                    encoding="utf-8",
                )
                temporary.with_name(f"{temporary.stem}.bak{temporary.suffix}").write_text(
                    "backup",
                    encoding="utf-8",
                )
                cache_root = root / "cache" / "daily"
                cache_root.mkdir(parents=True, exist_ok=True)
                for code in ("005930", "000660"):
                    (cache_root / f"{code}.pkl").write_bytes(b"cache")
                return 0

            argv = [
                "refresh_public_scan_via_rest.py",
                "--env-file",
                str(env_file),
                "--expected-count",
                "2",
                "--source-snapshot",
                str(source),
                "--output-snapshot",
                str(output),
                "--min-success-ratio",
                "1.0",
            ]
            with (
                mock.patch.object(scan_refresh, "ROOT", root),
                mock.patch.object(scan_refresh.run_real_scan, "main", side_effect=fake_scan_main),
                mock.patch.object(sys, "argv", argv),
                mock.patch.dict(os.environ, {"KIWOOM_SCAN_AUTO_REFRESH_PUBLIC_WEB": "keep"}),
            ):
                self.assertEqual(scan_refresh.main(), 0)
                self.assertEqual(os.environ["KIWOOM_SCAN_AUTO_REFRESH_PUBLIC_WEB"], "keep")

            self.assertIn("--provider", captured_argv)
            self.assertEqual(captured_argv[captured_argv.index("--provider") + 1], "rest")
            self.assertIn("--env-file", captured_argv)
            self.assertIn("--include-foreign-metrics", captured_argv)
            self.assertIn("--allow-insufficient-history", captured_argv)
            self.assertEqual(captured_argv[captured_argv.index("--progress-every") + 1], "100")
            self.assertEqual(json.loads(output.read_text(encoding="utf-8"))["items"][0]["code"], "005930")
            self.assertFalse(any((root / "tmp").glob("public-rest-scan-*.json")))
            self.assertFalse(any(output.parent.glob(".latest_scan.json.*.bak.tmp")))


class PublicRestLongTermRefreshContractTest(unittest.TestCase):
    def test_provider_session_probe_falls_back_when_multiple_anchors_confirm_a_closure(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            cache_root = Path(temp_dir) / "daily"
            client = _ClosedSessionRestClient(cache_root)

            resolved, evidence = longterm_refresh.resolve_provider_session_date(
                client,
                ["005930", "000660", "035420"],
                cache_root=cache_root,
                requested_end_date="20260720",
                min_rows=20,
                probe_count=3,
            )

            self.assertEqual(resolved, "20260717")
            self.assertEqual(evidence["resolution"], "provider_confirmed_prior_session")
            self.assertEqual(evidence["successful_probes"], 3)

    def test_provider_session_probe_does_not_invent_a_closure_during_close_settlement(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            cache_root = Path(temp_dir) / "daily"
            client = _ClosedSessionRestClient(cache_root)

            with self.assertRaisesRegex(RuntimeError, "prior-session fallback is not allowed yet"):
                longterm_refresh.resolve_provider_session_date(
                    client,
                    ["005930", "000660", "035420"],
                    cache_root=cache_root,
                    requested_end_date="20260720",
                    min_rows=20,
                    probe_count=3,
                    allow_prior_session=False,
                )

    def test_provider_session_probe_uses_current_cache_without_rest_calls(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            cache_root = Path(temp_dir) / "daily"
            _write_daily_cache(cache_root / "005930.pkl", end_date="20260720")
            client = _FakeRestClient(cache_root)

            resolved, evidence = longterm_refresh.resolve_provider_session_date(
                client,
                ["005930", "000660"],
                cache_root=cache_root,
                requested_end_date="20260720",
                min_rows=20,
                probe_count=2,
            )

            self.assertEqual(resolved, "20260720")
            self.assertEqual(evidence["resolution"], "current_cache_confirmed")
            self.assertEqual(client.daily_calls, [])

    def test_longterm_research_main_runs_without_ignored_universe_cache(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            universe_path = root / "manual.json"
            universe_path.write_text(
                json.dumps(
                    [
                        {"code": "005930", "name": "A", "group_key": "semi", "market": "KOSPI"},
                        {"code": "000660", "name": "B", "group_key": "semi", "market": "KOSPI"},
                    ]
                ),
                encoding="utf-8",
            )
            ignored_universe_path = root / "cache" / "universe_today.json"

            class FakeService:
                def refresh_board(self, *, rows, evidence_items, snapshot_scanned_at):
                    candidates = [
                        {
                            **dict(row),
                            "return_3m_pct": 1.0,
                            "return_6m_pct": 2.0,
                            "return_12m_pct": 3.0,
                        }
                        for row in rows
                    ]
                    board = {
                        "candidates": candidates,
                        "snapshot_scanned_at": snapshot_scanned_at,
                        "research_updated_at": "2026-07-15T06:20:00+09:00",
                        "freshness_status": "fresh",
                        "research_only": True,
                        "autotrade_eligible": False,
                        "order_enabled": False,
                    }
                    output = root / "cache" / "longterm_research.json"
                    output.parent.mkdir(parents=True, exist_ok=True)
                    output.write_text(json.dumps(board), encoding="utf-8")
                    return board

            class FakeApiServer:
                _UNIVERSE_CACHE_PATH = ignored_universe_path

                def _build_longterm_service(self):
                    return FakeService()

                def _longterm_rows_from_latest_snapshot(self, *, force_refresh: bool):
                    self.assert_temporary_universe(force_refresh)
                    payload = json.loads(self._UNIVERSE_CACHE_PATH.read_text(encoding="utf-8"))
                    return payload["items"], "2026-07-15T06:19:00+09:00"

                def assert_temporary_universe(self, force_refresh: bool) -> None:
                    if not force_refresh or self._UNIVERSE_CACHE_PATH == ignored_universe_path:
                        raise AssertionError("tracked universe was not materialized for this run")

                def _longterm_evidence_from_config_file(self):
                    return []

                def _default_longterm_evidence_items(self):
                    return []

            fake_api_server = FakeApiServer()
            argv = [
                "refresh_public_longterm_research.py",
                "--expected-count",
                "2",
                "--min-return-coverage",
                "2",
                "--universe-path",
                str(universe_path),
            ]
            with (
                mock.patch.object(longterm_research, "ROOT", root),
                mock.patch.object(longterm_research, "_load_api_server", return_value=fake_api_server),
                mock.patch.object(sys, "argv", argv),
            ):
                self.assertEqual(longterm_research.main(), 0)

            self.assertEqual(fake_api_server._UNIVERSE_CACHE_PATH, ignored_universe_path)
            self.assertFalse(ignored_universe_path.exists())
            self.assertFalse(any((root / "tmp").glob("public-longterm-universe-*.json")))

    def test_longterm_research_restores_previous_cache_when_validation_fails(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            universe_path = root / "manual.json"
            universe_path.write_text(
                json.dumps(
                    [{"code": "005930", "name": "A", "group_key": "semi", "market": "KOSPI"}]
                ),
                encoding="utf-8",
            )
            output = root / "cache" / "longterm_research.json"
            output.parent.mkdir(parents=True, exist_ok=True)
            previous_payload = {"candidates": [{"code": "000660"}], "marker": "previous_valid"}
            output.write_text(json.dumps(previous_payload), encoding="utf-8")

            class FakeService:
                def refresh_board(self, *, rows, evidence_items, snapshot_scanned_at):
                    invalid_board = {
                        "candidates": [{**dict(rows[0]), "return_3m_pct": None, "return_6m_pct": None}],
                        "research_only": True,
                        "autotrade_eligible": False,
                        "order_enabled": False,
                    }
                    output.write_text(json.dumps(invalid_board), encoding="utf-8")
                    return invalid_board

            class FakeApiServer:
                _UNIVERSE_CACHE_PATH = root / "cache" / "universe_today.json"

                def _build_longterm_service(self):
                    return FakeService()

                def _longterm_rows_from_latest_snapshot(self, *, force_refresh: bool):
                    payload = json.loads(self._UNIVERSE_CACHE_PATH.read_text(encoding="utf-8"))
                    return payload["items"], "2026-07-28T06:19:00+09:00"

                def _longterm_evidence_from_config_file(self):
                    return []

                def _default_longterm_evidence_items(self):
                    return []

            argv = [
                "refresh_public_longterm_research.py",
                "--expected-count",
                "1",
                "--min-return-coverage",
                "1",
                "--universe-path",
                str(universe_path),
            ]
            with (
                mock.patch.object(longterm_research, "ROOT", root),
                mock.patch.object(longterm_research, "_load_api_server", return_value=FakeApiServer()),
                mock.patch.object(sys, "argv", argv),
                self.assertRaisesRegex(RuntimeError, "return coverage is incomplete"),
            ):
                longterm_research.main()

            self.assertEqual(json.loads(output.read_text(encoding="utf-8")), previous_payload)

    def test_longterm_research_seeds_from_tracked_manual_universe_without_cache_state(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            universe_path = root / "manual.json"
            universe_path.write_text(
                json.dumps(
                    [
                        {"code": "005930", "name": "A", "group_key": "반도체", "industry": "반도체", "market": "KOSPI", "is_etf": False},
                        {"code": "000660", "name": "B", "group_key": "반도체", "industry": "반도체", "market": "KOSPI", "is_etf": False},
                    ],
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            items = longterm_research.load_tracked_manual_universe(universe_path, 2)
            with mock.patch.object(longterm_research, "ROOT", root):
                temporary = longterm_research.materialize_temporary_universe(items)
                payload = json.loads(temporary.read_text(encoding="utf-8"))
                temporary.unlink()

            self.assertEqual(payload["final"], 2)
            self.assertEqual(payload["codes"], ["005930", "000660"])
            self.assertEqual(len(payload["items"]), 2)

    def test_longterm_research_rejects_missing_or_duplicate_tracked_codes(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            universe_path = Path(temp_dir) / "manual.json"
            universe_path.write_text(
                json.dumps([{"code": "005930"}, {"code": "005930"}]),
                encoding="utf-8",
            )

            with self.assertRaisesRegex(RuntimeError, "Tracked tradable-core universe mismatch"):
                longterm_research.load_tracked_manual_universe(universe_path, 2)

    def test_longterm_research_dynamic_count_rejects_non_object_rows(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            universe_path = Path(temp_dir) / "active.json"
            universe_path.write_text(
                json.dumps([{"code": "005930", "name": "A"}, "corrupt-row"]),
                encoding="utf-8",
            )

            with self.assertRaisesRegex(RuntimeError, "non-object row"):
                longterm_research._load_tracked_source_items(universe_path, None)

    def test_manual_universe_requires_exact_unique_six_digit_codes(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "manual.json"
            path.write_text(
                json.dumps([{"code": "005930", "name": "A"}, {"code": "000660", "name": "B"}]),
                encoding="utf-8",
            )
            self.assertEqual(longterm_refresh.load_manual_codes(path, 2), ["005930", "000660"])

            path.write_text(
                json.dumps([{"code": "005930", "name": "A"}, {"code": "005930", "name": "B"}]),
                encoding="utf-8",
            )
            with self.assertRaisesRegex(RuntimeError, "unique six-digit tradable-core codes"):
                longterm_refresh.load_manual_codes(path, 2)

    def test_daily_refresh_dynamic_count_rejects_non_object_rows(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "active.json"
            path.write_text(
                json.dumps([{"code": "005930", "name": "A"}, None]),
                encoding="utf-8",
            )

            with self.assertRaisesRegex(RuntimeError, "non-object row"):
                longterm_refresh.load_manual_codes(path, None)

    def test_longterm_refresh_reuses_current_cache_and_refreshes_missing_cache(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            universe = root / "manual.json"
            cache_root = root / "cache" / "daily"
            report = root / "tmp" / "report.json"
            env_file = root / "kiwoom.rest.env"
            universe.write_text(
                json.dumps([{"code": "005930", "name": "A"}, {"code": "000660", "name": "B"}]),
                encoding="utf-8",
            )
            env_file.write_text("KIWOOM_REST_APP_KEY=test\nKIWOOM_REST_APP_SECRET=test\n", encoding="utf-8")
            _write_daily_cache(cache_root / "005930.pkl", end_date="20260715")
            client = _FakeRestClient(cache_root)
            argv = [
                "refresh_public_longterm_daily_via_rest.py",
                "--env-file",
                str(env_file),
                "--universe-path",
                str(universe),
                "--cache-root",
                str(cache_root),
                "--end-date",
                "20260715",
                "--report",
                str(report),
                "--progress-every",
                "1",
                "--max-insufficient-history",
                "0",
                "--reuse-current-cache",
            ]
            with (
                mock.patch.object(longterm_refresh, "create_market_data_client", return_value=client),
                mock.patch.object(sys, "argv", argv),
            ):
                self.assertEqual(longterm_refresh.main(), 0)

            payload = json.loads(report.read_text(encoding="utf-8"))
            self.assertTrue(payload["ok"])
            self.assertEqual(payload["candidate_count"], 2)
            self.assertEqual(payload["reused_count"], 1)
            self.assertEqual(payload["refreshed_count"], 1)
            self.assertEqual(client.daily_calls, [("000660", "20260715", True)])
            self.assertFalse(list(report.parent.glob(f".{report.name}.*.tmp")))

    def test_longterm_default_reuses_a_valid_current_cache(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            universe = root / "manual.json"
            cache_root = root / "cache" / "daily"
            report = root / "report.json"
            env_file = root / "kiwoom.rest.env"
            universe.write_text(json.dumps([{"code": "005930", "name": "A"}]), encoding="utf-8")
            env_file.write_text("KIWOOM_REST_APP_KEY=test\nKIWOOM_REST_APP_SECRET=test\n", encoding="utf-8")
            _write_daily_cache(cache_root / "005930.pkl", end_date="20260715")
            client = _FakeRestClient(cache_root)
            argv = [
                "refresh_public_longterm_daily_via_rest.py",
                "--env-file",
                str(env_file),
                "--universe-path",
                str(universe),
                "--cache-root",
                str(cache_root),
                "--end-date",
                "20260715",
                "--report",
                str(report),
                "--max-insufficient-history",
                "0",
            ]
            with (
                mock.patch.object(longterm_refresh, "create_market_data_client", return_value=client),
                mock.patch.object(sys, "argv", argv),
            ):
                self.assertEqual(longterm_refresh.main(), 0)

            payload = json.loads(report.read_text(encoding="utf-8"))
            self.assertEqual(client.daily_calls, [])
            self.assertEqual(payload["reused_count"], 1)
            self.assertEqual(payload["refresh_mode"], "append")

    def test_same_session_capture_is_refreshed_once_and_kept_when_refresh_fails(self) -> None:
        for fail in (False, True):
            with self.subTest(fail=fail), tempfile.TemporaryDirectory() as temp_dir:
                root = Path(temp_dir)
                universe = root / "manual.json"
                cache_root = root / "cache" / "daily"
                report = root / "report.json"
                env_file = root / "kiwoom.rest.env"
                universe.write_text(json.dumps([{"code": "005930", "name": "A"}, {"code": "000660", "name": "B"}]), encoding="utf-8")
                env_file.write_text("KIWOOM_REST_APP_KEY=test\nKIWOOM_REST_APP_SECRET=test\n", encoding="utf-8")
                _write_daily_cache(cache_root / "005930.pkl", end_date="20260715")
                _write_daily_cache(cache_root / "000660.pkl", end_date="20260715")
                same_session = datetime(2026, 7, 15, 16, 25, tzinfo=longterm_refresh.KST).timestamp()
                next_morning = datetime(2026, 7, 16, 6, 25, tzinfo=longterm_refresh.KST).timestamp()
                os.utime(cache_root / "005930.pkl", (same_session, same_session))
                os.utime(cache_root / "000660.pkl", (next_morning, next_morning))
                client = _FakeRestClient(cache_root, fail_codes={"005930"} if fail else None)
                argv = ["refresh_public_longterm_daily_via_rest.py", "--env-file", str(env_file), "--universe-path",
                        str(universe), "--cache-root", str(cache_root), "--end-date", "20260715", "--report",
                        str(report), "--max-insufficient-history", "0", "--max-failures", "0"]
                with (
                    mock.patch.object(longterm_refresh, "create_market_data_client", return_value=client),
                    mock.patch.object(sys, "argv", argv),
                ):
                    self.assertEqual(longterm_refresh.main(), 0)
                payload = json.loads(report.read_text(encoding="utf-8"))
                self.assertEqual(client.daily_calls, [("005930", "20260715", True)])
                self.assertEqual(payload["failure_count"], 0)
                if fail:
                    self.assertEqual((payload["reused_count"], payload["provisional_refreshed_count"]), (2, 0))
                    self.assertEqual(payload["provisional_kept"][0]["code"], "005930")
                else:
                    self.assertEqual((payload["reused_count"], payload["refreshed_count"], payload["provisional_refreshed_count"]), (1, 1, 1))

    def test_force_full_refresh_bypasses_a_valid_current_cache(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            universe = root / "manual.json"
            cache_root = root / "cache" / "daily"
            report = root / "report.json"
            env_file = root / "kiwoom.rest.env"
            universe.write_text(json.dumps([{"code": "005930", "name": "A"}]), encoding="utf-8")
            env_file.write_text("KIWOOM_REST_APP_KEY=test\nKIWOOM_REST_APP_SECRET=test\n", encoding="utf-8")
            _write_daily_cache(cache_root / "005930.pkl", end_date="20260715")
            client = _FakeRestClient(cache_root)
            argv = [
                "refresh_public_longterm_daily_via_rest.py",
                "--env-file",
                str(env_file),
                "--universe-path",
                str(universe),
                "--cache-root",
                str(cache_root),
                "--end-date",
                "20260715",
                "--report",
                str(report),
                "--max-insufficient-history",
                "0",
                "--force-full-refresh",
            ]
            with (
                mock.patch.object(longterm_refresh, "create_market_data_client", return_value=client),
                mock.patch.object(sys, "argv", argv),
            ):
                self.assertEqual(longterm_refresh.main(), 0)

            payload = json.loads(report.read_text(encoding="utf-8"))
            self.assertEqual(client.daily_calls, [("005930", "20260715", True)])
            self.assertEqual(payload["refresh_mode"], "full")

    def test_corrupt_daily_cache_is_quarantined_then_repaired(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            universe = root / "manual.json"
            cache_root = root / "cache" / "daily"
            report = root / "report.json"
            env_file = root / "kiwoom.rest.env"
            universe.write_text(json.dumps([{"code": "005930", "name": "A"}]), encoding="utf-8")
            env_file.write_text("KIWOOM_REST_APP_KEY=test\nKIWOOM_REST_APP_SECRET=test\n", encoding="utf-8")
            corrupt = _write_daily_cache(cache_root / "005930.pkl", end_date="20260715")
            corrupt.loc[1, "date"] = corrupt.loc[0, "date"]
            corrupt.to_pickle(cache_root / "005930.pkl")
            client = _FakeRestClient(cache_root)
            argv = [
                "refresh_public_longterm_daily_via_rest.py",
                "--env-file",
                str(env_file),
                "--universe-path",
                str(universe),
                "--cache-root",
                str(cache_root),
                "--end-date",
                "20260715",
                "--report",
                str(report),
                "--max-insufficient-history",
                "0",
            ]
            with (
                mock.patch.object(longterm_refresh, "create_market_data_client", return_value=client),
                mock.patch.object(sys, "argv", argv),
            ):
                self.assertEqual(longterm_refresh.main(), 0)

            payload = json.loads(report.read_text(encoding="utf-8"))
            self.assertEqual(client.daily_calls, [("005930", "20260715", True)])
            self.assertEqual(payload["quarantined_count"], 1)
            self.assertTrue(list((cache_root / "quarantine").rglob("005930.duplicate_dates.*.pkl")))

    def test_longterm_failure_threshold_is_fail_closed_and_redacts_secrets(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            universe = root / "manual.json"
            cache_root = root / "daily"
            report = root / "report.json"
            env_file = root / "kiwoom.rest.env"
            universe.write_text(json.dumps([{"code": "005930", "name": "A"}]), encoding="utf-8")
            env_file.write_text("KIWOOM_REST_APP_KEY=test\nKIWOOM_REST_APP_SECRET=test\n", encoding="utf-8")
            client = _FakeRestClient(cache_root, fail_codes={"005930"})
            argv = [
                "refresh_public_longterm_daily_via_rest.py",
                "--env-file",
                str(env_file),
                "--universe-path",
                str(universe),
                "--cache-root",
                str(cache_root),
                "--end-date",
                "20260715",
                "--report",
                str(report),
                "--max-failures",
                "0",
                "--max-insufficient-history",
                "0",
            ]
            with (
                mock.patch.object(longterm_refresh, "create_market_data_client", return_value=client),
                mock.patch.object(sys, "argv", argv),
            ):
                self.assertEqual(longterm_refresh.main(), 1)

            report_text = report.read_text(encoding="utf-8")
            payload = json.loads(report_text)
            self.assertFalse(payload["ok"])
            self.assertEqual(payload["failure_count"], 1)
            self.assertNotIn("secret-value", report_text)
            self.assertNotIn("key-value", report_text)
            self.assertNotIn("access-token-value", report_text)

    def test_insufficient_daily_rows_are_reported_separately_from_transport_failures(self) -> None:
        self.assertTrue(
            longterm_refresh._is_insufficient_history_error(
                "Kiwoom REST error (-1): ka10081 returned insufficient daily rows for 012510"
            )
        )
        self.assertFalse(longterm_refresh._is_insufficient_history_error("HTTP 500 from Kiwoom REST"))

    def test_tracked_public_chart_fallback_remains_in_scan_membership(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            report = Path(temp_dir) / "daily-refresh.json"
            report.write_text(
                json.dumps(
                    {
                        "ok": True,
                        "insufficient_history": [
                            {"code": "269620", "public_chart_fallback": True},
                            {"code": "999999", "public_chart_fallback": False},
                        ],
                    }
                ),
                encoding="utf-8",
            )

            self.assertEqual(
                scan_refresh.load_runtime_unavailable_codes(report),
                {"999999"},
            )

    def test_insufficient_history_can_seed_a_tracked_public_chart_cache(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            chart_path = root / "public-web" / "public" / "data" / "stocks" / "057050-chart.json"
            chart_path.parent.mkdir(parents=True, exist_ok=True)
            chart_path.write_text(
                json.dumps(
                    {
                        "code": "057050",
                        "candles": [
                            {
                                "date": f"202607{index:02d}",
                                "open": 100,
                                "high": 101,
                                "low": 99,
                                "close": 100,
                                "volume": 0,
                            }
                            for index in range(1, 21)
                        ],
                    }
                ),
                encoding="utf-8",
            )
            cache_path = root / "cache" / "daily" / "057050.pkl"
            with mock.patch.object(longterm_refresh, "ROOT", root):
                self.assertTrue(longterm_refresh._seed_cache_from_public_chart("057050", cache_path, min_rows=20, target_as_of="20260720"))
            self.assertEqual(len(pd.read_pickle(cache_path)), 20)

    def test_public_chart_fallback_preserves_existing_history_and_columns(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            dates = pd.bdate_range("2025-01-02", periods=300).strftime("%Y%m%d")
            history = pd.DataFrame({"date": dates, "open": 100., "high": 101.,
                                    "low": 99., "close": 100., "volume": 20., "trade_value": 2000.})
            cache_path = root / "cache/daily/057050.pkl"
            cache_path.parent.mkdir(parents=True)
            history.to_pickle(cache_path)
            before = cache_path.read_bytes()
            chart_path = root / "public-web/public/data/stocks/057050-chart.json"
            chart_path.parent.mkdir(parents=True)
            chart_path.write_text(json.dumps({"code": "057050", "candles":
                history.tail(120).drop(columns="trade_value").to_dict("records")}), encoding="utf-8")
            with mock.patch.object(longterm_refresh, "ROOT", root):
                self.assertTrue(longterm_refresh._seed_cache_from_public_chart("057050", cache_path, min_rows=20, target_as_of=str(history["date"].iloc[-1])))
            self.assertEqual(cache_path.read_bytes(), before)

    def test_public_chart_fallback_cannot_reprice_or_replace_existing_valid_history(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            history = pd.DataFrame({"date": pd.bdate_range("2025-01-02", periods=300).strftime("%Y%m%d"),
                                    "open": 100., "high": 101., "low": 99., "close": 100., "volume": 20.})
            cache_path = root / "cache/daily/057050.pkl"
            cache_path.parent.mkdir(parents=True)
            history.to_pickle(cache_path)
            before = cache_path.read_bytes()
            chart = history.tail(120).copy()
            chart.loc[chart.index[-1], "close"] = 100.5
            chart_path = root / "public-web/public/data/stocks/057050-chart.json"
            chart_path.parent.mkdir(parents=True)
            chart_path.write_text(json.dumps({"code": "057050", "candles": chart.to_dict("records")}), encoding="utf-8")
            with mock.patch.object(longterm_refresh, "ROOT", root):
                self.assertFalse(longterm_refresh._seed_cache_from_public_chart("057050", cache_path, min_rows=20, target_as_of=str(history["date"].iloc[-1])))
            self.assertEqual(cache_path.read_bytes(), before)

    def test_public_chart_fallback_can_extend_exactly_matching_history(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            all_rows = pd.DataFrame({"date": pd.bdate_range("2025-01-02", periods=305).strftime("%Y%m%d"),
                                     "open": 100., "high": 101., "low": 99., "close": 100., "volume": 20.})
            history = all_rows.iloc[:300].copy()
            history["trade_value"] = 2000.
            cache_path = root / "cache/daily/057050.pkl"
            cache_path.parent.mkdir(parents=True)
            history.to_pickle(cache_path)
            chart_path = root / "public-web/public/data/stocks/057050-chart.json"
            chart_path.parent.mkdir(parents=True)
            chart_path.write_text(json.dumps({"code": "057050", "candles": all_rows.tail(120).to_dict("records")}), encoding="utf-8")
            with mock.patch.object(longterm_refresh, "ROOT", root):
                self.assertTrue(longterm_refresh._seed_cache_from_public_chart("057050", cache_path, min_rows=20, target_as_of=str(all_rows["date"].iloc[-1])))
            restored = pd.read_pickle(cache_path)
            pd.testing.assert_frame_equal(restored.iloc[:300].reset_index(drop=True), history)
            self.assertEqual(restored["date"].tolist(), all_rows["date"].tolist())

    def test_public_chart_fallback_respects_requested_historical_cutoff(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            cache_path = root / "cache/daily/057050.pkl"
            history = _write_daily_cache(cache_path, end_date="20260715", rows=300)
            before = cache_path.read_bytes()
            chart_path = root / "public-web/public/data/stocks/057050-chart.json"
            chart_path.parent.mkdir(parents=True)
            projected = pd.concat([history.tail(119), pd.DataFrame([{
                "date": "20260716", "open": 100., "high": 102., "low": 99., "close": 101., "volume": 1000.}])])
            chart_path.write_text(json.dumps({"code": "057050", "candles": projected.to_dict("records")}), encoding="utf-8")
            with mock.patch.object(longterm_refresh, "ROOT", root):
                self.assertTrue(longterm_refresh._seed_cache_from_public_chart("057050", cache_path, min_rows=20, target_as_of="20260715"))
            self.assertEqual(cache_path.read_bytes(), before)

    def test_no_rows_refresh_keeps_full_history_and_reports_insufficient_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            cache_root = root / "cache/daily"
            cache_path = cache_root / "057050.pkl"
            history = _write_daily_cache(cache_path, end_date="20260715", rows=300)
            before = cache_path.read_bytes()
            chart_path = root / "public-web/public/data/stocks/057050-chart.json"
            chart_path.parent.mkdir(parents=True)
            chart_path.write_text(json.dumps({"code": "057050", "candles": history.tail(120).to_dict("records")}), encoding="utf-8")
            universe, report, env_file = root / "manual.json", root / "report.json", root / "rest.env"
            universe.write_text(json.dumps([{"code": "057050", "name": "A"}]), encoding="utf-8")
            env_file.write_text("KIWOOM_REST_APP_KEY=test\nKIWOOM_REST_APP_SECRET=test\n", encoding="utf-8")
            client = _FakeRestClient(cache_root)
            argv = ["refresh", "--env-file", str(env_file), "--universe-path", str(universe),
                    "--cache-root", str(cache_root), "--report", str(report), "--end-date", "20260715",
                    "--force-full-refresh", "--max-insufficient-history", "0"]
            with mock.patch.object(longterm_refresh, "ROOT", root), \
                 mock.patch.object(longterm_refresh, "create_market_data_client", return_value=client), \
                 mock.patch.object(client, "get_daily", side_effect=RuntimeError("Kiwoom REST error (-1): ka10081 returned insufficient daily rows for 057050")), \
                 mock.patch.object(sys, "argv", argv):
                self.assertEqual(longterm_refresh.main(), 1)
            self.assertEqual(cache_path.read_bytes(), before)
            payload = json.loads(report.read_text())
            self.assertTrue(payload["insufficient_history"][0]["public_chart_fallback"])
            self.assertFalse(payload["ok"])

    def test_short_rest_history_keeps_rest_rows_and_prepends_public_chart(self) -> None:
        # November2: delisting symbols 008290/006380 returned two REST rows
        # after close; without a fallback the scan dropped them and every
        # post-close retry failed with "would shrink the active universe".
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            cache_root = root / "cache/daily"
            cache_path = cache_root / "008290.pkl"
            history = _write_daily_cache(root / "history.pkl", end_date="20261102", rows=40)
            chart = history.copy()
            chart.loc[chart.index[-1], ["open", "high", "low", "close", "volume"]] = [25.0, 25.0, 25.0, 25.0, 0.0]
            chart_path = root / "public-web/public/data/stocks/008290-chart.json"
            chart_path.parent.mkdir(parents=True)
            chart_path.write_text(json.dumps({"code": "008290", "candles": chart.to_dict("records")}), encoding="utf-8")
            fresh = history.tail(2).reset_index(drop=True)

            def short_daily(code, end_yyyymmdd, *, force_refresh=False):
                cache_path.parent.mkdir(parents=True, exist_ok=True)
                fresh.to_pickle(cache_path)
                return fresh

            universe, report, env_file = root / "manual.json", root / "report.json", root / "rest.env"
            universe.write_text(json.dumps([{"code": "008290", "name": "A"}]), encoding="utf-8")
            env_file.write_text("KIWOOM_REST_APP_KEY=test\nKIWOOM_REST_APP_SECRET=test\n", encoding="utf-8")
            client = _FakeRestClient(cache_root)
            argv = ["refresh", "--env-file", str(env_file), "--universe-path", str(universe),
                    "--cache-root", str(cache_root), "--report", str(report), "--end-date", "20261102",
                    "--force-full-refresh", "--max-insufficient-history", "10"]
            with mock.patch.object(longterm_refresh, "ROOT", root), \
                 mock.patch.object(longterm_refresh, "create_market_data_client", return_value=client), \
                 mock.patch.object(client, "get_daily", side_effect=short_daily), \
                 mock.patch.object(sys, "argv", argv):
                longterm_refresh.main()
            payload = json.loads(report.read_text())
            self.assertEqual(payload["insufficient_history"], [
                {"code": "008290", "rows": 2, "public_chart_fallback": True, "cache_available": True}])
            stored = pd.read_pickle(cache_path)
            self.assertEqual(len(stored), 40)
            pd.testing.assert_frame_equal(stored.tail(2).reset_index(drop=True), fresh)  # REST rows win over the chart
            self.assertFalse(scan_refresh.load_runtime_unavailable_codes(report))

    def test_short_current_rest_history_without_chart_prefix_stays_scannable(self) -> None:
        # The actual November2 symbols have no older chart history either:
        # both the REST cache and the public chart hold only 20261030/20261102.
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            cache_root = root / "cache/daily"
            cache_path = cache_root / "008290.pkl"
            fresh = _write_daily_cache(root / "fresh.pkl", end_date="20261102", rows=2)
            stale = _write_daily_cache(root / "stale.pkl", end_date="20261030", rows=2)
            chart_path = root / "public-web/public/data/stocks/008290-chart.json"
            chart_path.parent.mkdir(parents=True)
            chart_path.write_text(json.dumps({"code": "008290", "candles": fresh.to_dict("records")}), encoding="utf-8")
            universe, env_file = root / "manual.json", root / "rest.env"
            universe.write_text(json.dumps([{"code": "008290", "name": "A"}]), encoding="utf-8")
            env_file.write_text("KIWOOM_REST_APP_KEY=test\nKIWOOM_REST_APP_SECRET=test\n", encoding="utf-8")
            for frame, expected in ((fresh, True), (stale, False)):
                report = root / f"report-{expected}.json"

                def short_daily(code, end_yyyymmdd, *, force_refresh=False, frame=frame):
                    cache_path.parent.mkdir(parents=True, exist_ok=True)
                    frame.to_pickle(cache_path)
                    return frame

                client = _FakeRestClient(cache_root)
                argv = ["refresh", "--env-file", str(env_file), "--universe-path", str(universe),
                        "--cache-root", str(cache_root), "--report", str(report), "--end-date", "20261102",
                        "--force-full-refresh", "--max-insufficient-history", "10"]
                with mock.patch.object(longterm_refresh, "ROOT", root), \
                     mock.patch.object(longterm_refresh, "create_market_data_client", return_value=client), \
                     mock.patch.object(client, "get_daily", side_effect=short_daily), \
                     mock.patch.object(sys, "argv", argv):
                    longterm_refresh.main()
                row = json.loads(report.read_text())["insufficient_history"][0]
                self.assertEqual((row["rows"], row["public_chart_fallback"], row["cache_available"]), (2, False, expected))
                # Only a current cache keeps the symbol in the scan; a stale one is still missing.
                self.assertEqual(scan_refresh.load_runtime_unavailable_codes(report), set() if expected else {"008290"})


if __name__ == "__main__":
    unittest.main()
