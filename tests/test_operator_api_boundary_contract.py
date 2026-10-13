from __future__ import annotations

import asyncio
import hashlib
import json
import sys
import unittest
from datetime import datetime, timedelta, timezone
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

API_SERVER_PATH = ROOT / "platform" / "api" / "api_server.py"
PUBLIC_API_PATH = ROOT / "platform" / "api" / "public_api.py"
WEB_SHELL_SERVICE_PATH = ROOT / "platform" / "api" / "web_shell_service.py"


def _load_module(module_name: str, path: Path):
    spec = spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise AssertionError(f"failed to load module spec for {path}")
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class OperatorApiBoundaryContractTest(unittest.TestCase):
    def test_autotrade_state_derived_endpoints_recursively_mask_accounts(self) -> None:
        module = _load_module(
            "kiwom_operator_api_autotrade_privacy_contract",
            API_SERVER_PATH,
        )
        account_no = "0000000000"

        def state_payload() -> dict:
            return {
                "mode": "real",
                "readiness": {
                    "account": {
                        "account_no": account_no,
                        "accounts": [account_no],
                        "account_options": [
                            {
                                "value": account_no,
                                "label": f"Primary {account_no}",
                                "masked": "5364****0210",
                            }
                        ],
                    }
                },
            }

        class Service:
            def get_autotrade_state(self) -> dict:
                return state_payload()

            def set_autotrade_mode(self, *, mode: str) -> dict:
                return state_payload()

            def start_autotrade(
                self,
                *,
                mode: str | None,
                confirm_live: bool,
            ) -> dict:
                return state_payload()

            def get_autotrade_summary(self, *, limit: int) -> dict:
                return {"state": state_payload(), "limit": limit}

            def set_context_brake_enabled(self, **_kwargs) -> dict:
                return state_payload()

        class LongTermService:
            def get_state(self) -> dict:
                return {"engine_state": "STOPPED"}

        with (
            mock.patch.object(
                module,
                "_get_web_shell_service",
                return_value=Service(),
            ),
            mock.patch.object(
                module,
                "_get_longterm_engine_service",
                return_value=LongTermService(),
            ),
        ):
            responses = (
                module.autotrade_state(),
                module.autotrade_mode(module._AutotradeModeBody(mode="real")),
                module.autotrade_start(
                    module._AutotradeStartBody(mode="real", confirm_live=True)
                ),
                module.autotrade_summary(limit=10),
                module.autotrade_context_brake(
                    module._AutotradeContextBrakeBody(enabled=True)
                ),
                module.strategy_context_brake(
                    module._AutotradeContextBrakeBody(enabled=True)
                ),
            )

        for response in responses:
            with self.subTest(response=response):
                serialized = json.dumps(response, ensure_ascii=False)
                self.assertNotIn(account_no, serialized)
                self.assertNotIn("5364****0210", serialized)
                self.assertIn("******0210", serialized)
                self.assertIn("****0210", serialized)

    def test_premarket_weights_endpoint_forwards_optional_prepared_fingerprint(
        self,
    ) -> None:
        module = _load_module(
            "kiwom_operator_api_premarket_fingerprint_contract",
            API_SERVER_PATH,
        )
        calls: list[str | None] = []

        class Service:
            def optimize_candidate_weights_before_market(
                self,
                *,
                expected_profile_fingerprint: str | None = None,
            ) -> dict:
                calls.append(expected_profile_fingerprint)
                return {
                    "ok": True,
                    "expected_profile_fingerprint": expected_profile_fingerprint,
                }

        fingerprint = "a" * 64
        body = module._AutotradePremarketWeightsBody(
            prepared_profile_fingerprint=fingerprint,
        )
        with mock.patch.object(
            module,
            "_get_web_shell_service",
            return_value=Service(),
        ):
            sealed = module.autotrade_premarket_weights(body)
            legacy = module.autotrade_premarket_weights(None)

        self.assertEqual(calls, [fingerprint, None])
        self.assertEqual(
            sealed["data"]["expected_profile_fingerprint"],
            fingerprint,
        )
        self.assertIsNone(legacy["data"]["expected_profile_fingerprint"])

    def test_premarket_weights_actual_http_keeps_legacy_no_body_compatible(
        self,
    ) -> None:
        module = _load_module(
            "kiwom_operator_api_premarket_no_body_contract",
            API_SERVER_PATH,
        )
        calls: list[str | None] = []

        class Service:
            def optimize_candidate_weights_before_market(
                self,
                *,
                expected_profile_fingerprint: str | None = None,
            ) -> dict:
                calls.append(expected_profile_fingerprint)
                return {"ok": True, "status": "ready"}

        messages: list[dict] = []
        request_sent = False

        async def receive() -> dict:
            nonlocal request_sent
            if not request_sent:
                request_sent = True
                return {
                    "type": "http.request",
                    "body": b"",
                    "more_body": False,
                }
            return {"type": "http.disconnect"}

        async def send(message: dict) -> None:
            messages.append(message)

        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": "POST",
            "scheme": "http",
            "path": "/api/autotrade/premarket/weights",
            "raw_path": b"/api/autotrade/premarket/weights",
            "query_string": b"",
            "headers": [(b"host", b"testserver")],
            "client": ("127.0.0.1", 50000),
            "server": ("testserver", 80),
            "root_path": "",
        }

        with mock.patch.object(
            module,
            "_get_web_shell_service",
            return_value=Service(),
        ):
            asyncio.run(module.app(scope, receive, send))

        response_start = next(
            message
            for message in messages
            if message["type"] == "http.response.start"
        )
        response_body = b"".join(
            message.get("body", b"")
            for message in messages
            if message["type"] == "http.response.body"
        )
        self.assertEqual(response_start["status"], 200)
        self.assertEqual(calls, [None])
        self.assertTrue(json.loads(response_body)["data"]["ok"])

    def test_operator_api_keeps_operator_only_routes(self) -> None:
        module = _load_module("kiwom_operator_api_contract", API_SERVER_PATH)
        routes = {getattr(route, "path", "") for route in module.app.routes}

        expected_operator_routes = {
            "/",
            "/index.html",
            "/manifest.webmanifest",
            "/sw.js",
            "/{frontend_path:path}",
            "/api/dashboard",
            "/api/account/auth-status",
            "/api/watchlist/{user_id}",
            "/api/watchlist/{user_id}/signals",
            "/api/longterm/groups",
            "/api/longterm/issues",
            "/api/longterm/reviews",
            "/api/longterm/universe-audit",
            "/api/gateway/status",
            "/api/account/overview",
            "/api/autotrade/status",
            "/api/research/strategy-parameters/shortterm-candidates",
            "/api/research/strategy-parameters/longterm-candidates",
            "/api/strategy/config",
        }
        for route in expected_operator_routes:
            self.assertIn(route, routes, f"operator API must retain route {route}")

    def test_operator_api_removes_ai_lab_route(self) -> None:
        module = _load_module("kiwom_operator_api_contract_no_ai_lab", API_SERVER_PATH)
        routes = {getattr(route, "path", "") for route in module.app.routes}

        self.assertNotIn("/api/research-lab/summary", routes)

    def test_operator_api_still_supersets_public_read_only_routes(self) -> None:
        operator_module = _load_module("kiwom_operator_api_contract_public_subset", API_SERVER_PATH)
        public_module = _load_module("kiwom_public_api_contract_public_subset", PUBLIC_API_PATH)

        operator_routes = {getattr(route, "path", "") for route in operator_module.app.routes}
        public_routes = {getattr(route, "path", "") for route in public_module.app.routes}

        public_whitelist = {
            "/health",
            "/api/meta/snapshot",
            "/api/meta/filters",
            "/api/signals/bullish",
            "/api/signals/bearish",
            "/api/signals/breakdown",
            "/api/signals/search",
            "/api/scan/results",
            "/api/stocks/{code}",
            "/api/stocks/{code}/chart",
            "/api/longterm/summary",
            "/api/longterm/taxonomy",
            "/api/longterm/themes",
            "/api/longterm/theme-map",
            "/api/longterm/evidence",
        }
        self.assertTrue(public_whitelist.issubset(public_routes), "public API whitelist drifted")
        self.assertTrue(public_whitelist.issubset(operator_routes), "operator API must still serve the public-safe subset")

    def test_operator_api_does_not_expose_public_simulation(self) -> None:
        module = _load_module("kiwom_operator_api_contract_no_public_simulation", API_SERVER_PATH)
        routes = {getattr(route, "path", "") for route in module.app.routes}

        self.assertNotIn("/api/simulation/shortterm/summary", routes)
        self.assertFalse(hasattr(module, "shortterm_simulation_summary"))

    def test_public_api_source_does_not_delegate_to_operator_only_handlers(self) -> None:
        content = PUBLIC_API_PATH.read_text(encoding="utf-8")
        forbidden_handler_tokens = (
            '_delegate("dashboard"',
            '_delegate("account_auth_status"',
            '_delegate("fetchWatchlist"',
            '_delegate("research_lab_summary"',
            '_delegate("longterm_shared_groups"',
            '_delegate("longterm_reviews"',
            '_delegate("longterm_issue_queue"',
            '_delegate("longterm_universe_audit"',
            '_delegate("gateway_status"',
            '_delegate("account_overview"',
            '_delegate("fetchAutoTradeStatus"',
            '_delegate("strategy_health"',
            '_delegate("fetchLongTermSharedGroups"',
        )
        for token in forbidden_handler_tokens:
            self.assertNotIn(token, content, f"public API must not delegate operator-only handler token {token}")

    @staticmethod
    def _fresh_candidate_snapshot(count: int) -> dict:
        now = datetime.now(timezone(timedelta(hours=9)))
        candidates = [
            {
                "code": f"{index:06d}",
                "name": f"candidate-{index}",
                "total_score": round(55.0 + index / 100.0, 2),
                "trade_plan": {"action": "NO_ORDER", "reason": "research-fixture"},
            }
            for index in range(1, count + 1)
        ]
        source_codes = sorted(row["code"] for row in candidates) or ["999999"]
        source_membership_fingerprint = hashlib.sha256(
            "\n".join(source_codes).encode("ascii")
        ).hexdigest()
        scanned_at = (now - timedelta(minutes=1)).isoformat(timespec="seconds")
        signal_counts = {"BULLISH_CANDIDATE": len(candidates)}
        scan_fingerprint = hashlib.sha256(
            json.dumps(
                {
                    "scanned_at": scanned_at,
                    "total_items": len(source_codes),
                    "signal_counts": signal_counts,
                    "universe_fingerprint": source_membership_fingerprint,
                    "row_scores": [[code, "fixture-four-factor", 60.0] for code in source_codes],
                },
                sort_keys=True,
                separators=(",", ":"),
            ).encode("utf-8")
        ).hexdigest()
        return {
            "built_at": now.isoformat(timespec="seconds"),
            "scanned_at": scanned_at,
            "source_path": "cache/snapshot_latest.json",
            "source_kind": "default",
            "source_stale": False,
            "runtime_parameter_profile_fingerprint": "a" * 64,
            "daily_overlay_fingerprint": "b" * 64,
            "candidate_score_weights": {"rs": 50, "pattern": 35, "quality": 15},
            "anomaly_risk_weights": {"max_penalty": 10},
            "anomaly_risk_scoring_version": "fixture-v1",
            "candidate_count": len(candidates),
            "candidates": candidates,
            "source_scan_status": "complete",
            "source_scan_complete": True,
            "source_candidate_signal_count": len(candidates),
            "source_signal_counts": signal_counts,
            "source_universe_count": len(source_codes),
            "source_universe_codes": source_codes,
            "source_universe_membership_fingerprint": (
                source_membership_fingerprint
            ),
            "source_scan_fingerprint": scan_fingerprint,
        }

    @staticmethod
    def _research_service(module, snapshot: dict):
        class ReadOnlyStateStore:
            def __init__(self, payload: dict):
                self.payload = payload
                self.load_calls = 0

            def load(self) -> dict:
                self.load_calls += 1
                return self.payload

            def save(self, _payload: dict) -> None:
                raise AssertionError("research endpoint must not mutate state")

        service = object.__new__(module.WebShellService)
        snapshot["source_path"] = str(module.DEFAULT_SNAPSHOT_PATH)
        module.get_snapshot_meta = mock.Mock(return_value={
            "scanned_at": snapshot.get("scanned_at"),
            "total_items": snapshot.get("source_universe_count"),
            "signal_counts": snapshot.get("source_signal_counts"),
            "universe_codes": snapshot.get("source_universe_codes"),
            "rows_match_scanned_at": True,
            "universe_fingerprint": snapshot.get("source_universe_membership_fingerprint"),
            "scan_fingerprint": snapshot.get("source_scan_fingerprint"),
        })
        service.state_store = ReadOnlyStateStore({"candidate_snapshot": snapshot})
        service._load_candidate_snapshot = mock.Mock(
            side_effect=AssertionError("research endpoint must not refresh candidates")
        )
        service._save_state_patch = mock.Mock(
            side_effect=AssertionError("research endpoint must not write state")
        )
        service.client = mock.Mock()
        service.order_store = mock.Mock()
        service.execution_service = mock.Mock()
        return service

    def test_research_candidate_contract_returns_all_rows_beyond_100_without_side_effects(self) -> None:
        web_shell = _load_module(
            "kiwom_web_shell_research_candidate_contract",
            WEB_SHELL_SERVICE_PATH,
        )
        service = self._research_service(web_shell, self._fresh_candidate_snapshot(137))

        payload = web_shell.WebShellService.get_shortterm_candidate_research_snapshot(service)

        self.assertEqual(payload["candidate_count"], 137)
        self.assertEqual(len(payload["candidates"]), 137)
        self.assertEqual(payload["membership_codes"][0], "000001")
        self.assertEqual(payload["membership_codes"][-1], "000137")
        self.assertEqual(service.state_store.load_calls, 1)
        service._load_candidate_snapshot.assert_not_called()
        service._save_state_patch.assert_not_called()
        service.client.assert_not_called()
        service.order_store.assert_not_called()
        service.execution_service.assert_not_called()
        self.assertEqual(payload["safety"]["orders_submitted"], 0)
        self.assertFalse(payload["safety"]["broker_read_performed"])

    def test_research_candidate_contract_has_exact_membership_and_payload_fingerprints(self) -> None:
        web_shell = _load_module(
            "kiwom_web_shell_research_candidate_fingerprint_contract",
            WEB_SHELL_SERVICE_PATH,
        )
        snapshot = self._fresh_candidate_snapshot(103)
        service = self._research_service(web_shell, snapshot)

        payload = web_shell.WebShellService.get_shortterm_candidate_research_snapshot(service)

        expected_codes = sorted(row["code"] for row in snapshot["candidates"])
        expected_membership = hashlib.sha256(
            "\n".join(expected_codes).encode("ascii")
        ).hexdigest()
        expected_payload = hashlib.sha256(
            json.dumps(
                snapshot["candidates"],
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
                allow_nan=False,
            ).encode("utf-8")
        ).hexdigest()
        self.assertEqual(payload["membership_codes"], expected_codes)
        self.assertEqual(payload["membership_fingerprint"], expected_membership)
        self.assertEqual(payload["candidate_payload_fingerprint"], expected_payload)
        self.assertEqual(payload["candidates"], snapshot["candidates"])
        self.assertEqual(len(payload["source_fingerprint"]), 64)

    def test_research_candidate_contract_accepts_proven_complete_zero(self) -> None:
        web_shell = _load_module(
            "kiwom_web_shell_research_candidate_complete_zero_contract",
            WEB_SHELL_SERVICE_PATH,
        )
        zero_snapshot = self._fresh_candidate_snapshot(1)
        zero_snapshot["candidate_count"] = 0
        zero_snapshot["candidates"] = []
        zero_snapshot["source_candidate_signal_count"] = 0
        zero_snapshot["source_signal_counts"]["BULLISH_CANDIDATE"] = 0
        zero_snapshot["source_scan_fingerprint"] = hashlib.sha256(
            json.dumps(
                {
                    "scanned_at": zero_snapshot["scanned_at"],
                    "total_items": zero_snapshot["source_universe_count"],
                    "signal_counts": zero_snapshot["source_signal_counts"],
                    "universe_fingerprint": zero_snapshot[
                        "source_universe_membership_fingerprint"
                    ],
                    "row_scores": [[code, "fixture-four-factor", 60.0] for code in zero_snapshot["source_universe_codes"]],
                },
                sort_keys=True,
                separators=(",", ":"),
            ).encode("utf-8")
        ).hexdigest()

        service = self._research_service(web_shell, zero_snapshot)
        payload = web_shell.WebShellService.get_shortterm_candidate_research_snapshot(
            service
        )

        empty_fingerprint = hashlib.sha256(b"").hexdigest()
        expected_payload_fingerprint = hashlib.sha256(b"[]").hexdigest()
        self.assertEqual(payload["status"], "complete")
        self.assertEqual(payload["candidate_count"], 0)
        self.assertEqual(payload["membership_codes"], [])
        self.assertEqual(payload["membership_fingerprint"], empty_fingerprint)
        self.assertEqual(
            payload["candidate_payload_fingerprint"],
            expected_payload_fingerprint,
        )

    def test_research_candidate_contract_fails_closed_for_incomplete_zero_or_stale(self) -> None:
        web_shell = _load_module(
            "kiwom_web_shell_research_candidate_failclosed_contract",
            WEB_SHELL_SERVICE_PATH,
        )
        zero_snapshot = self._fresh_candidate_snapshot(1)
        zero_snapshot["candidate_count"] = 0
        zero_snapshot["candidates"] = []
        zero_snapshot["source_candidate_signal_count"] = 0
        zero_snapshot["source_signal_counts"]["BULLISH_CANDIDATE"] = 0
        zero_snapshot["source_scan_status"] = "incomplete"
        zero_snapshot["source_scan_complete"] = False
        stale_snapshot = self._fresh_candidate_snapshot(1)
        stale_snapshot["scanned_at"] = (
            datetime.now(timezone(timedelta(hours=9))) - timedelta(hours=4)
        ).isoformat(timespec="seconds")

        for snapshot in (zero_snapshot, stale_snapshot):
            service = self._research_service(web_shell, snapshot)
            with self.assertRaises(ValueError):
                web_shell.WebShellService.get_shortterm_candidate_research_snapshot(service)
            self.assertEqual(service.state_store.load_calls, 1)
            service._load_candidate_snapshot.assert_not_called()
            service._save_state_patch.assert_not_called()

    def test_research_candidate_contract_rejects_source_membership_mismatch(self) -> None:
        web_shell = _load_module(
            "kiwom_web_shell_research_candidate_source_mismatch_contract",
            WEB_SHELL_SERVICE_PATH,
        )
        snapshot = self._fresh_candidate_snapshot(2)
        snapshot["source_universe_codes"] = ["000001", "000001"]
        service = self._research_service(web_shell, snapshot)

        with self.assertRaises(ValueError):
            web_shell.WebShellService.get_shortterm_candidate_research_snapshot(
                service
            )

    def test_research_candidate_contract_rejects_replaced_scan_proof(self) -> None:
        web_shell = _load_module(
            "kiwom_web_shell_research_candidate_replaced_proof",
            WEB_SHELL_SERVICE_PATH,
        )
        for key, changed in (
            ("scan_fingerprint", "d" * 64),
            ("scanned_at", "2020-01-01T00:00:00+09:00"),
            ("rows_match_scanned_at", False),
            ("total_items", 0),
            ("signal_counts", {"BULLISH_CANDIDATE": 0}),
            ("universe_codes", ["999999"]),
        ):
            with self.subTest(changed_field=key):
                service = self._research_service(web_shell, self._fresh_candidate_snapshot(2))
                web_shell.get_snapshot_meta.return_value[key] = changed
                with self.assertRaises(ValueError):
                    service.get_shortterm_candidate_research_snapshot()
                service._load_candidate_snapshot.assert_not_called()
                service._save_state_patch.assert_not_called()

    def test_research_candidate_contract_rejects_unrelated_source_path(self) -> None:
        web_shell = _load_module(
            "kiwom_web_shell_research_candidate_source_path",
            WEB_SHELL_SERVICE_PATH,
        )
        snapshot = self._fresh_candidate_snapshot(2)
        service = self._research_service(web_shell, snapshot)
        snapshot["source_path"] = "cache/unrelated.json"
        with self.assertRaises(ValueError):
            service.get_shortterm_candidate_research_snapshot()
        web_shell.get_snapshot_meta.assert_not_called()

    def test_research_candidate_contract_rejects_runtime_overlay_as_full_proof(self) -> None:
        web_shell = _load_module("kiwom_research_partial_proof", WEB_SHELL_SERVICE_PATH)
        snapshot = self._fresh_candidate_snapshot(2)
        snapshot["source_path"] = str(web_shell._RUNTIME_PARTIAL_SNAPSHOT_PATH)
        snapshot["source_kind"] = "runtime_partial"
        service = self._research_service(web_shell, snapshot)
        with self.assertRaisesRegex(ValueError, "source path"):
            service.get_shortterm_candidate_research_snapshot()
        web_shell.get_snapshot_meta.assert_not_called()
        service._load_candidate_snapshot.assert_not_called()
        service._save_state_patch.assert_not_called()

    def test_research_candidate_api_wraps_exact_total_and_unready_503(self) -> None:
        module = _load_module(
            "kiwom_operator_api_research_candidate_contract",
            API_SERVER_PATH,
        )
        web_shell = _load_module(
            "kiwom_web_shell_research_candidate_api_contract",
            WEB_SHELL_SERVICE_PATH,
        )
        service = self._research_service(web_shell, self._fresh_candidate_snapshot(121))
        with mock.patch.object(module, "_get_web_shell_service", return_value=service):
            response = module.strategy_parameter_shortterm_candidates()
        self.assertTrue(response["ok"])
        self.assertEqual(response["total"], 121)
        self.assertEqual(response["data"]["candidate_count"], 121)

        class UnreadyService:
            def get_shortterm_candidate_research_snapshot(self):
                raise ValueError("Current short-term candidate snapshot is stale.")

        with mock.patch.object(module, "_get_web_shell_service", return_value=UnreadyService()):
            with self.assertRaises(module.ApiError) as exc_info:
                module.strategy_parameter_shortterm_candidates()
        self.assertEqual(exc_info.exception.status_code, 503)
        self.assertEqual(
            exc_info.exception.error,
            "SHORTTERM_CANDIDATE_RESEARCH_SNAPSHOT_NOT_READY",
        )

    @staticmethod
    def _fresh_longterm_board(*, universe_count: int, eligible_count: int) -> dict:
        if eligible_count > universe_count:
            raise ValueError("eligible_count cannot exceed universe_count")
        now = datetime.now(timezone(timedelta(hours=9)))
        generated_at = now.isoformat(timespec="seconds")
        scanned_at = (now - timedelta(minutes=2)).isoformat(timespec="seconds")
        candidates = [
            {
                "code": f"{index:06d}",
                "name": f"longterm-{index}",
                "rank": index,
                "rank_eligible": index <= eligible_count,
                "score_blocked": index > eligible_count,
                "longterm_score": round(80.0 - index / 100.0, 2),
            }
            for index in range(1, universe_count + 1)
        ]
        universe_codes = sorted(row["code"] for row in candidates)
        universe_membership_fingerprint = hashlib.sha256(
            "\n".join(universe_codes).encode("ascii")
        ).hexdigest()
        feature_fingerprint = "d" * 64 if eligible_count else None
        price_fingerprint = "e" * 64 if eligible_count else None
        source_identity = {
            "created_at": generated_at,
            "snapshot_scanned_at": scanned_at,
            "membership_fingerprint": universe_membership_fingerprint,
            "feature_snapshot_fingerprint": feature_fingerprint,
            "price_snapshot_fingerprint": price_fingerprint,
        }
        source_scan_fingerprint = hashlib.sha256(
            json.dumps(
                source_identity,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
                allow_nan=False,
            ).encode("utf-8")
        ).hexdigest()
        return {
            "generated_at": generated_at,
            "snapshot_scanned_at": scanned_at,
            "research_updated_at": generated_at,
            "research_stale": False,
            "snapshot_stale": False,
            "freshness_status": "fresh",
            "score_calculation_profile_fingerprint": "f" * 64,
            "candidates": candidates,
            "diagnostics": {
                "input_rows": universe_count,
                "candidate_count": universe_count,
            },
            "point_in_time_provenance": {
                "source_kind": "longterm_board_point_in_time_v1",
                "created_at": generated_at,
                "snapshot_scanned_at": scanned_at,
                "membership_count": universe_count,
                "membership_fingerprint": universe_membership_fingerprint,
                "feature_snapshot_fingerprint": feature_fingerprint,
                "price_snapshot_fingerprint": price_fingerprint,
                "source_snapshot_fingerprint": source_scan_fingerprint,
                "point_in_time_membership": True,
                "point_in_time_features": bool(eligible_count),
                "point_in_time_price": bool(eligible_count),
                "lookahead_free": bool(eligible_count),
            },
        }

    def test_longterm_research_contract_returns_full_dynamic_eligible_set_beyond_100(self) -> None:
        module = _load_module(
            "kiwom_operator_api_longterm_research_full_contract",
            API_SERVER_PATH,
        )
        board = self._fresh_longterm_board(universe_count=137, eligible_count=121)

        class ReadOnlyService:
            def __init__(self):
                self.load_calls = 0

            def load_cached_board(self):
                self.load_calls += 1
                return board

        service = ReadOnlyService()
        payload = module._strategy_parameter_longterm_candidate_snapshot(service)

        expected_universe_codes = sorted(row["code"] for row in board["candidates"])
        expected_eligible = board["candidates"][:121]
        expected_payload_fingerprint = hashlib.sha256(
            json.dumps(
                expected_eligible,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
                allow_nan=False,
            ).encode("utf-8")
        ).hexdigest()
        self.assertEqual(service.load_calls, 1)
        self.assertEqual(payload["candidate_count"], 121)
        self.assertEqual(payload["candidates"], expected_eligible)
        self.assertEqual(
            payload["candidate_payload_fingerprint"],
            expected_payload_fingerprint,
        )
        self.assertEqual(
            payload["source"]["source_universe_codes"],
            expected_universe_codes,
        )
        self.assertEqual(payload["source"]["source_universe_count"], 137)
        self.assertEqual(payload["point_in_time"]["status"], "verified")
        self.assertFalse(payload["safety"]["broker_read_performed"])
        self.assertEqual(payload["safety"]["orders_submitted"], 0)

    def test_longterm_research_contract_accepts_proven_complete_zero(self) -> None:
        module = _load_module(
            "kiwom_operator_api_longterm_research_zero_contract",
            API_SERVER_PATH,
        )
        board = self._fresh_longterm_board(universe_count=7, eligible_count=0)

        class ReadOnlyService:
            def load_cached_board(self):
                return board

        payload = module._strategy_parameter_longterm_candidate_snapshot(
            ReadOnlyService()
        )

        self.assertEqual(payload["status"], "complete")
        self.assertEqual(payload["candidate_count"], 0)
        self.assertEqual(payload["membership_fingerprint"], hashlib.sha256(b"").hexdigest())
        self.assertEqual(
            payload["point_in_time"]["status"],
            "membership_verified_empty_candidate_set",
        )
        self.assertEqual(payload["source"]["source_universe_count"], 7)

    def test_longterm_research_contract_fails_closed_for_incomplete_stale_or_duplicate(self) -> None:
        module = _load_module(
            "kiwom_operator_api_longterm_research_failclosed_contract",
            API_SERVER_PATH,
        )
        incomplete = self._fresh_longterm_board(universe_count=3, eligible_count=0)
        incomplete["diagnostics"]["input_rows"] = 2
        stale = self._fresh_longterm_board(universe_count=3, eligible_count=1)
        stale["snapshot_stale"] = True
        stale["freshness_status"] = "snapshot_stale"
        duplicate = self._fresh_longterm_board(universe_count=3, eligible_count=1)
        duplicate["candidates"][1]["code"] = duplicate["candidates"][0]["code"]

        class ReadOnlyService:
            def __init__(self, board):
                self.board = board

            def load_cached_board(self):
                return self.board

        for board in (incomplete, stale, duplicate):
            with self.assertRaises(ValueError):
                module._strategy_parameter_longterm_candidate_snapshot(
                    ReadOnlyService(board)
                )

    def test_longterm_research_api_maps_unready_to_503_without_refresh(self) -> None:
        module = _load_module(
            "kiwom_operator_api_longterm_research_route_contract",
            API_SERVER_PATH,
        )
        board = self._fresh_longterm_board(universe_count=4, eligible_count=2)

        class ReadOnlyService:
            def load_cached_board(self):
                return board

        with mock.patch.object(module, "_build_longterm_service", return_value=ReadOnlyService()):
            response = module.strategy_parameter_longterm_candidates()
        self.assertEqual(response["total"], 2)

        class MissingService:
            def load_cached_board(self):
                return None

        with mock.patch.object(module, "_build_longterm_service", return_value=MissingService()):
            with self.assertRaises(module.ApiError) as exc_info:
                module.strategy_parameter_longterm_candidates()
        self.assertEqual(exc_info.exception.status_code, 503)
        self.assertEqual(
            exc_info.exception.error,
            "LONGTERM_CANDIDATE_RESEARCH_SNAPSHOT_NOT_READY",
        )


if __name__ == "__main__":
    unittest.main()
