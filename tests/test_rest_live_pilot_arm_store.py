import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

from domains.execution.rest_live_pilot_arm_store import (
    SCHEMA_VERSION,
    RestLivePilotArmConflict,
    RestLivePilotArmStore,
    RestLivePilotArmStoreError,
    RestLivePilotAuthorityConflict,
)
from domains.execution.rest_live_pilot_policy import (
    RestLivePilotArm,
    RestLivePilotPolicy,
    RestLivePilotRequest,
    RestLivePilotState,
)


KST = timezone(timedelta(hours=9))
NOW = datetime(2026, 7, 16, 10, 0, tzinfo=KST)
ACCOUNT = "0000009999"
HOST = "pilot-server-1"
SYMBOL = "005930"
COMMIT = "0123456789abcdef"
NONCE = "pilot-20260716-005930-7f3d"


def policy() -> RestLivePilotPolicy:
    return RestLivePilotPolicy(
        account_allowlist=frozenset({ACCOUNT}),
        host_allowlist=frozenset({HOST}),
        symbol_allowlist=frozenset({SYMBOL}),
        expected_commit_hash=COMMIT,
    )


def arm(**updates) -> RestLivePilotArm:
    payload = {
        "armed": True,
        "consumed": False,
        "arm_date": date(2026, 7, 16),
        "expires_at": datetime(2026, 7, 16, 10, 10, tzinfo=KST),
        "account_no": ACCOUNT,
        "host_id": HOST,
        "symbol": SYMBOL,
        "commit_hash": COMMIT,
        "nonce": NONCE,
    }
    payload.update(updates)
    return RestLivePilotArm(**payload)


def request(**updates) -> RestLivePilotRequest:
    payload = {
        "action": "BUY",
        "account_no": ACCOUNT,
        "host_id": HOST,
        "symbol": SYMBOL,
        "qty": 1,
        "order_type": "LIMIT",
        "limit_price": Decimal("80000"),
        "venue": "KRX",
        "product_type": "CASH",
        "strategy": "pullback",
        "stop_loss": Decimal("76000"),
        "planned_loss": Decimal("4000"),
        "ctx_enabled": True,
        "ctx_entry_allowed": True,
        "is_preclose": False,
        "is_topup": False,
        "is_reentry": False,
        "arm_nonce": NONCE,
    }
    payload.update(updates)
    return RestLivePilotRequest(**payload)


def state(**updates) -> RestLivePilotState:
    payload = {
        "current_exposure": Decimal("0"),
        "working_buy_exposure": Decimal("0"),
        "working_order_count": 0,
        "position_count": 0,
        "new_buy_count_today": 0,
        "working_order_symbols": frozenset(),
        "position_symbols": frozenset(),
        "bought_symbols_today": frozenset(),
        "orderable_cash": Decimal("200000"),
        "observed_at": NOW,
        "pilot_authority_nonce": "",
        "pilot_position_symbol": "",
        "pilot_sellable_qty": 0,
        "pilot_working_orders": (),
        "account_no": ACCOUNT,
        "query_complete": True,
        "reconciliation_required": False,
    }
    payload.update(updates)
    return RestLivePilotState(**payload)


def authorize(store: RestLivePilotArmStore, **updates):
    payload = {
        "policy": policy(),
        "request": request(),
        "state": state(),
        "runtime_commit_hash": COMMIT,
        "now": NOW,
    }
    payload.update(updates)
    return store.authorize_and_reserve(**payload)


class RestLivePilotArmStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.db_path = Path(self.temp_dir.name) / "pilot-arm.sqlite3"
        self.store = RestLivePilotArmStore(self.db_path)
        self.store.initialize()

    def test_initialize_sets_version_and_explicit_arm_round_trips(self) -> None:
        connection = sqlite3.connect(self.db_path)
        try:
            version = connection.execute("PRAGMA user_version").fetchone()[0]
        finally:
            connection.close()
        self.assertEqual(version, SCHEMA_VERSION)

        saved = self.store.save_arm(arm(), created_at=NOW)

        self.assertEqual(saved, arm())
        self.assertEqual(self.store.load_arm(NONCE), arm())
        with self.assertRaises(RestLivePilotArmConflict):
            self.store.save_arm(arm(), created_at=NOW)

    def test_arm_lifetime_over_fifteen_minutes_is_rejected(self) -> None:
        with self.assertRaisesRegex(RestLivePilotArmStoreError, "no longer than 15 minutes"):
            self.store.save_arm(
                arm(expires_at=NOW + timedelta(minutes=16)),
                created_at=NOW,
            )

    def test_authorize_reserves_and_consumes_before_returning(self) -> None:
        self.store.save_arm(arm(), created_at=NOW)

        result = authorize(self.store)

        self.assertTrue(result.decision.accepted)
        self.assertTrue(result.network_permitted)
        self.assertIsNotNone(result.reservation)
        self.assertEqual(result.reservation.nonce, NONCE)
        self.assertEqual(
            result.reservation.fingerprint,
            result.decision.sealed_intent.fingerprint,
        )
        persisted = self.store.load_arm(NONCE)
        self.assertIsNotNone(persisted)
        self.assertTrue(persisted.consumed)
        self.assertIsNotNone(self.store.load_reservation_by_nonce(NONCE))

    def test_consumed_reservation_survives_reopen_and_cannot_be_replayed(self) -> None:
        self.store.save_arm(arm(), created_at=NOW)
        first = authorize(self.store)
        reopened = RestLivePilotArmStore(self.db_path)

        replay = authorize(reopened)

        self.assertTrue(first.decision.accepted)
        self.assertFalse(replay.decision.accepted)
        self.assertFalse(replay.network_permitted)
        self.assertIsNone(replay.reservation)
        self.assertIn("nonce_already_reserved", replay.decision.blockers)
        self.assertTrue(reopened.load_arm(NONCE).consumed)

    def test_sixteen_concurrent_connections_reserve_exactly_once(self) -> None:
        self.store.save_arm(arm(), created_at=NOW)

        def compete(_index: int):
            separate_connection_store = RestLivePilotArmStore(self.db_path)
            return authorize(separate_connection_store)

        with ThreadPoolExecutor(max_workers=16) as executor:
            results = list(executor.map(compete, range(16)))

        accepted = [result for result in results if result.decision.accepted]
        permitted = [result for result in results if result.network_permitted]
        reservations = [result for result in results if result.reservation is not None]
        self.assertEqual(len(accepted), 1)
        self.assertEqual(len(permitted), 1)
        self.assertEqual(len(reservations), 1)
        self.assertTrue(
            all(
                "nonce_already_reserved" in result.decision.blockers
                for result in results
                if not result.decision.accepted
            )
        )

    def test_same_nonce_with_different_fingerprint_is_a_hard_conflict(self) -> None:
        self.store.save_arm(arm(), created_at=NOW)
        first = authorize(self.store)

        conflict = authorize(
            RestLivePilotArmStore(self.db_path),
            request=request(
                limit_price=Decimal("79000"),
                stop_loss=Decimal("75000"),
                planned_loss=Decimal("4000"),
            ),
        )

        self.assertTrue(first.decision.accepted)
        self.assertFalse(conflict.decision.accepted)
        self.assertFalse(conflict.network_permitted)
        self.assertIsNone(conflict.reservation)
        self.assertIn("nonce_fingerprint_conflict", conflict.decision.blockers)

    def test_authority_survives_arm_expiry_and_is_bound_to_nonce_and_order(self) -> None:
        self.store.save_arm(arm(), created_at=NOW)
        accepted = authorize(self.store)
        fingerprint = accepted.reservation.fingerprint
        bound = self.store.bind_broker_order(
            nonce=NONCE,
            fingerprint=fingerprint,
            order_no="0000123",
            now=NOW + timedelta(minutes=1),
        )
        reopened = RestLivePilotArmStore(self.db_path)

        current = reopened.current_authority(
            account_no=ACCOUNT,
            host_id=HOST,
            symbol=SYMBOL,
        )
        by_nonce = reopened.load_authority(NONCE)
        by_order = reopened.load_authority_by_order("0000123")

        self.assertEqual(bound.nonce, NONCE)
        self.assertEqual(current, bound)
        self.assertEqual(by_nonce, bound)
        self.assertEqual(by_order, bound)
        self.assertEqual(bound.max_exit_qty, 1)
        self.assertEqual(bound.buy_order_no, "0000123")
        self.assertIsNone(reopened.load_authority_by_order("9999999"))
        self.assertLess(arm().expires_at, NOW + timedelta(hours=5))
        self.assertEqual(
            reopened.current_authority(
                account_no=ACCOUNT,
                host_id=HOST,
                symbol=SYMBOL,
            ),
            bound,
        )

    def test_broker_order_binding_is_idempotent_but_cannot_be_rebound(self) -> None:
        self.store.save_arm(arm(), created_at=NOW)
        accepted = authorize(self.store)
        fingerprint = accepted.reservation.fingerprint
        first = self.store.bind_broker_order(
            nonce=NONCE,
            fingerprint=fingerprint,
            order_no="0000123",
            now=NOW,
        )
        same = self.store.bind_broker_order(
            nonce=NONCE,
            fingerprint=fingerprint,
            order_no="0000123",
            now=NOW + timedelta(seconds=1),
        )

        self.assertEqual(first, same)
        with self.assertRaises(RestLivePilotAuthorityConflict):
            self.store.bind_broker_order(
                nonce=NONCE,
                fingerprint=fingerprint,
                order_no="0000456",
                now=NOW + timedelta(seconds=2),
            )
        with self.assertRaises(RestLivePilotAuthorityConflict):
            self.store.bind_broker_order(
                nonce=NONCE,
                fingerprint="0" * 64,
                order_no="0000123",
                now=NOW + timedelta(seconds=2),
            )

    def test_second_active_authority_is_blocked_even_with_an_empty_broker_snapshot(self) -> None:
        self.store.save_arm(arm(), created_at=NOW)
        first = authorize(self.store)
        second_nonce = "pilot-20260716-000660-aaaa"
        second_arm = arm(symbol="000660", nonce=second_nonce)
        self.store.save_arm(second_arm, created_at=NOW)
        second_policy = RestLivePilotPolicy(
            account_allowlist=frozenset({ACCOUNT}),
            host_allowlist=frozenset({HOST}),
            symbol_allowlist=frozenset({"000660"}),
            expected_commit_hash=COMMIT,
        )

        second = authorize(
            self.store,
            policy=second_policy,
            request=request(symbol="000660", arm_nonce=second_nonce),
        )

        self.assertTrue(first.decision.accepted)
        self.assertFalse(second.decision.accepted)
        self.assertIn("pilot_authority_already_active", second.decision.blockers)
        self.assertFalse(self.store.load_arm(second_nonce).consumed)

    def test_missing_uninitialized_or_corrupt_database_fails_closed(self) -> None:
        missing_path = Path(self.temp_dir.name) / "missing.sqlite3"
        missing = RestLivePilotArmStore(missing_path)

        missing_result = authorize(missing)

        self.assertFalse(missing_result.decision.accepted)
        self.assertFalse(missing_result.network_permitted)
        self.assertIn("arm_store_unavailable", missing_result.decision.blockers)
        self.assertFalse(missing_path.exists())
        with self.assertRaises(RestLivePilotArmStoreError):
            missing.load_arm(NONCE)

        empty_path = Path(self.temp_dir.name) / "empty.sqlite3"
        sqlite3.connect(empty_path).close()
        empty_result = authorize(RestLivePilotArmStore(empty_path))
        self.assertFalse(empty_result.network_permitted)
        self.assertIn("arm_store_schema_invalid", empty_result.decision.blockers)

        corrupt_path = Path(self.temp_dir.name) / "corrupt.sqlite3"
        corrupt_path.write_bytes(b"not a sqlite database")
        corrupt_store = RestLivePilotArmStore(corrupt_path)
        corrupt_result = authorize(corrupt_store)
        self.assertFalse(corrupt_result.network_permitted)
        self.assertIn("arm_store_unavailable", corrupt_result.decision.blockers)
        with self.assertRaises(RestLivePilotArmStoreError):
            corrupt_store.current_authority(account_no=ACCOUNT, host_id=HOST)


if __name__ == "__main__":
    unittest.main()
