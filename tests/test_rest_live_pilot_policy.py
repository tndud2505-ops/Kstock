import unittest
from dataclasses import FrozenInstanceError
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from domains.execution.rest_live_pilot_policy import (
    RestLivePilotArm,
    RestLivePilotPolicy,
    RestLivePilotRequest,
    RestLivePilotState,
    RestLivePilotWorkingOrder,
    evaluate_rest_live_pilot,
)


KST = timezone(timedelta(hours=9))
NOW = datetime(2026, 7, 16, 10, 0, tzinfo=KST)
ACCOUNT = "0000009999"
HOST = "pilot-server-1"
SYMBOL = "005930"
COMMIT = "0123456789abcdef"
NONCE = "pilot-20260716-005930-7f3d"


def policy(**updates) -> RestLivePilotPolicy:
    payload = {
        "account_allowlist": frozenset({ACCOUNT}),
        "host_allowlist": frozenset({HOST}),
        "symbol_allowlist": frozenset({SYMBOL}),
        "expected_commit_hash": COMMIT,
    }
    payload.update(updates)
    return RestLivePilotPolicy(**payload)


def arm(**updates) -> RestLivePilotArm:
    payload = {
        "armed": True,
        "consumed": False,
        "arm_date": date(2026, 7, 16),
        "expires_at": datetime(2026, 7, 16, 14, 31, tzinfo=KST),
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


def empty_state(**updates) -> RestLivePilotState:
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


def evaluate(
    *,
    candidate: RestLivePilotRequest | None = None,
    pilot_policy: RestLivePilotPolicy | None = None,
    pilot_state: RestLivePilotState | None = None,
    pilot_arm: RestLivePilotArm | None = None,
    now: datetime = NOW,
    runtime_commit_hash: str = COMMIT,
):
    return evaluate_rest_live_pilot(
        policy=pilot_policy or policy(),
        request=candidate or request(),
        state=empty_state(observed_at=now) if pilot_state is None else pilot_state,
        arm=pilot_arm,
        now=now,
        runtime_commit_hash=runtime_commit_hash,
    )


class RestLivePilotPolicyTests(unittest.TestCase):
    def test_buy_has_no_default_arm_and_fails_closed(self) -> None:
        result = evaluate()

        self.assertFalse(result.accepted)
        self.assertEqual(result.status, "BLOCKED")
        self.assertIn("arm_missing", result.blockers)
        self.assertFalse(result.arm_consumed)
        self.assertIsNone(result.next_arm)

    def test_buy_fails_closed_when_runtime_state_or_allowlist_is_missing(self) -> None:
        missing_state = evaluate_rest_live_pilot(
            policy=policy(),
            request=request(),
            arm=arm(),
            now=NOW,
            runtime_commit_hash=COMMIT,
        )
        empty_allowlists = evaluate(
            pilot_policy=policy(
                account_allowlist=frozenset(),
                host_allowlist=frozenset(),
                symbol_allowlist=frozenset(),
            ),
            pilot_arm=arm(),
        )

        self.assertIn("state_missing", missing_state.blockers)
        self.assertFalse(missing_state.accepted)
        self.assertIn("account_allowlist_empty", empty_allowlists.blockers)
        self.assertIn("host_allowlist_empty", empty_allowlists.blockers)
        self.assertIn("symbol_allowlist_empty", empty_allowlists.blockers)
        self.assertFalse(empty_allowlists.accepted)

    def test_accepts_only_the_explicitly_armed_one_share_pullback(self) -> None:
        result = evaluate(pilot_arm=arm())

        self.assertTrue(result.accepted)
        self.assertEqual(result.status, "BUY_ACCEPTED_ARM_CONSUMED")
        self.assertEqual(result.requested_notional, Decimal("80000"))
        self.assertEqual(result.total_exposure_after, Decimal("80000"))
        self.assertTrue(result.arm_consumed)
        self.assertIsNotNone(result.next_arm)
        self.assertTrue(result.next_arm.consumed)
        self.assertFalse(arm().consumed)
        self.assertIsNotNone(result.sealed_intent)
        self.assertEqual(result.sealed_intent.symbol, SYMBOL)
        self.assertEqual(result.sealed_intent.qty, 1)
        self.assertEqual(result.sealed_intent.limit_price, Decimal("80000"))
        self.assertEqual(result.sealed_intent.authority_nonce, NONCE)
        self.assertEqual(len(result.sealed_intent.fingerprint), 64)

    def test_consumed_arm_cannot_be_replayed_for_another_buy(self) -> None:
        first = evaluate(pilot_arm=arm())
        replay = evaluate(pilot_arm=first.next_arm)

        self.assertFalse(replay.accepted)
        self.assertIn("arm_consumed", replay.blockers)
        self.assertFalse(replay.arm_consumed)

    def test_wrong_account_host_disarmed_and_expired_buy_are_blocked(self) -> None:
        cases = {
            "wrong account": (
                request(account_no="1111111111"),
                arm(account_no="1111111111"),
                NOW,
                "wrong_account",
            ),
            "wrong host": (
                request(host_id="other-host"),
                arm(host_id="other-host"),
                NOW,
                "wrong_host",
            ),
            "disarmed": (request(), arm(armed=False), NOW, "arm_disarmed"),
            "expired": (
                request(),
                arm(expires_at=NOW - timedelta(seconds=1)),
                NOW,
                "arm_expired",
            ),
        }
        for label, (candidate, pilot_arm, now, blocker) in cases.items():
            with self.subTest(label=label):
                result = evaluate(candidate=candidate, pilot_arm=pilot_arm, now=now)
                self.assertFalse(result.accepted)
                self.assertIn(blocker, result.blockers)

    def test_buy_quantity_and_notional_caps_are_hard_limits(self) -> None:
        too_many = evaluate(candidate=request(qty=2), pilot_arm=arm())
        too_large = evaluate(
            candidate=request(limit_price=Decimal("100001")),
            pilot_arm=arm(),
        )
        boundary = evaluate(
            candidate=request(
                limit_price=Decimal("100000"),
                stop_loss=Decimal("95000"),
                planned_loss=Decimal("5000"),
            ),
            pilot_arm=arm(),
        )

        self.assertIn("buy_qty_must_equal_one", too_many.blockers)
        self.assertIn("order_notional_exceeds_100000", too_many.blockers)
        self.assertEqual(too_many.requested_notional, Decimal("160000"))
        self.assertIn("order_notional_exceeds_100000", too_large.blockers)
        self.assertTrue(boundary.accepted)

    def test_fractional_price_and_weekend_are_blocked(self) -> None:
        fractional = evaluate(
            candidate=request(
                limit_price=Decimal("80000.5"),
                stop_loss=Decimal("76000.5"),
                planned_loss=Decimal("4000"),
            ),
            pilot_arm=arm(),
        )
        weekend = evaluate(
            pilot_arm=arm(
                arm_date=date(2026, 7, 18),
                expires_at=datetime(2026, 7, 18, 14, 31, tzinfo=KST),
            ),
            now=datetime(2026, 7, 18, 10, 0, tzinfo=KST),
        )

        self.assertIn("limit_price_must_be_integer", fractional.blockers)
        self.assertIn("non_trading_weekday", weekend.blockers)

    def test_total_exposure_cannot_exceed_100000(self) -> None:
        result = evaluate(
            candidate=request(limit_price=Decimal("40001")),
            pilot_state=empty_state(current_exposure=Decimal("60000")),
            pilot_arm=arm(),
        )

        self.assertFalse(result.accepted)
        self.assertIn("total_exposure_exceeds_100000", result.blockers)

    def test_buy_requires_zero_existing_work_position_and_new_buy_counts(self) -> None:
        cases = {
            "working order": (
                empty_state(
                    working_order_count=1,
                    working_order_symbols=frozenset({"000660"}),
                ),
                "working_order_limit_reached",
            ),
            "position": (
                empty_state(position_count=1, position_symbols=frozenset({"000660"})),
                "position_limit_reached",
            ),
            "daily buy": (
                empty_state(new_buy_count_today=1, bought_symbols_today=frozenset({"000660"})),
                "daily_new_buy_limit_reached",
            ),
            "same symbol working": (
                empty_state(
                    working_order_count=1,
                    working_order_symbols=frozenset({SYMBOL}),
                ),
                "symbol_working_order_exists",
            ),
            "same symbol position": (
                empty_state(position_count=1, position_symbols=frozenset({SYMBOL})),
                "symbol_position_exists",
            ),
            "same symbol already bought": (
                empty_state(new_buy_count_today=1, bought_symbols_today=frozenset({SYMBOL})),
                "symbol_already_bought_today",
            ),
        }
        for label, (pilot_state, blocker) in cases.items():
            with self.subTest(label=label):
                result = evaluate(pilot_state=pilot_state, pilot_arm=arm())
                self.assertFalse(result.accepted)
                self.assertIn(blocker, result.blockers)

    def test_only_krx_cash_product_is_allowed(self) -> None:
        wrong_venue = evaluate(candidate=request(venue="NASDAQ"), pilot_arm=arm())
        wrong_product = evaluate(candidate=request(product_type="MARGIN"), pilot_arm=arm())
        malformed_symbol = evaluate(
            candidate=request(symbol="junk005930"),
            pilot_arm=arm(symbol="junk005930"),
        )

        self.assertIn("venue_must_be_krx", wrong_venue.blockers)
        self.assertIn("product_must_be_cash", wrong_product.blockers)
        self.assertIn("symbol_invalid", malformed_symbol.blockers)

    def test_only_normal_pullback_entry_is_allowed(self) -> None:
        cases = {
            "breakout": (request(strategy="breakout"), "strategy_must_be_pullback"),
            "rebound": (request(strategy="rebound"), "strategy_must_be_pullback"),
            "preclose": (request(is_preclose=True), "preclose_forbidden"),
            "topup": (request(is_topup=True), "topup_forbidden"),
            "reentry": (request(is_reentry=True), "reentry_forbidden"),
        }
        for label, (candidate, blocker) in cases.items():
            with self.subTest(label=label):
                result = evaluate(candidate=candidate, pilot_arm=arm())
                self.assertFalse(result.accepted)
                self.assertIn(blocker, result.blockers)

    def test_ctx_must_be_enabled_and_allow_the_entry(self) -> None:
        disabled = evaluate(candidate=request(ctx_enabled=False), pilot_arm=arm())
        denied = evaluate(candidate=request(ctx_entry_allowed=False), pilot_arm=arm())

        self.assertIn("ctx_must_be_enabled", disabled.blockers)
        self.assertIn("ctx_entry_not_allowed", denied.blockers)

    def test_buy_window_is_0930_through_1430_kst_inclusive(self) -> None:
        at_open = evaluate(
            pilot_arm=arm(),
            now=datetime(2026, 7, 16, 9, 30, tzinfo=KST),
        )
        at_close = evaluate(
            pilot_arm=arm(),
            now=datetime(2026, 7, 16, 14, 30, tzinfo=KST),
        )
        before = evaluate(
            pilot_arm=arm(),
            now=datetime(2026, 7, 16, 9, 29, 59, tzinfo=KST),
        )
        after = evaluate(
            pilot_arm=arm(expires_at=datetime(2026, 7, 16, 15, 0, tzinfo=KST)),
            now=datetime(2026, 7, 16, 14, 30, 1, tzinfo=KST),
        )

        self.assertTrue(at_open.accepted)
        self.assertTrue(at_close.accepted)
        self.assertIn("outside_buy_window", before.blockers)
        self.assertIn("outside_buy_window", after.blockers)

    def test_planned_loss_must_be_positive_and_at_most_5000(self) -> None:
        missing_stop = evaluate(candidate=request(stop_loss=None, planned_loss=None), pilot_arm=arm())
        zero = evaluate(candidate=request(stop_loss=Decimal("80000"), planned_loss=Decimal("0")), pilot_arm=arm())
        too_large = evaluate(
            candidate=request(stop_loss=Decimal("74999.99"), planned_loss=Decimal("5000.01")),
            pilot_arm=arm(),
        )
        mismatch = evaluate(candidate=request(planned_loss=Decimal("1")), pilot_arm=arm())
        boundary = evaluate(
            candidate=request(stop_loss=Decimal("75000"), planned_loss=Decimal("5000")),
            pilot_arm=arm(),
        )

        self.assertIn("stop_loss_required", missing_stop.blockers)
        self.assertIn("stop_loss_must_be_below_limit_price", zero.blockers)
        self.assertIn("planned_loss_exceeds_5000", too_large.blockers)
        self.assertIn("planned_loss_mismatch", mismatch.blockers)
        self.assertTrue(boundary.accepted)

    def test_buy_requires_fresh_broker_state_and_10000_cash_headroom(self) -> None:
        stale = evaluate(
            pilot_state=empty_state(observed_at=NOW - timedelta(seconds=31)),
            pilot_arm=arm(),
        )
        low_cash = evaluate(
            pilot_state=empty_state(orderable_cash=Decimal("89999")),
            pilot_arm=arm(),
        )

        self.assertIn("state_snapshot_stale", stale.blockers)
        self.assertIn("cash_headroom_below_10000", low_cash.blockers)

    def test_buy_requires_allowlisted_symbol_matching_arm_date_commit_and_nonce(self) -> None:
        cases = {
            "symbol": (
                request(symbol="000660"),
                arm(symbol="000660"),
                COMMIT,
                "symbol_not_allowlisted",
            ),
            "arm date": (
                request(),
                arm(arm_date=date(2026, 7, 15)),
                COMMIT,
                "arm_date_mismatch",
            ),
            "expiry date": (
                request(),
                arm(expires_at=datetime(2026, 7, 17, 10, 0, tzinfo=KST)),
                COMMIT,
                "arm_expiry_date_mismatch",
            ),
            "arm commit": (
                request(),
                arm(commit_hash="different"),
                COMMIT,
                "arm_commit_mismatch",
            ),
            "runtime commit": (
                request(),
                arm(),
                "different",
                "runtime_commit_mismatch",
            ),
            "nonce": (
                request(arm_nonce="wrong"),
                arm(),
                COMMIT,
                "arm_nonce_mismatch",
            ),
        }
        for label, (candidate, pilot_arm, runtime_commit, blocker) in cases.items():
            with self.subTest(label=label):
                result = evaluate(
                    candidate=candidate,
                    pilot_arm=pilot_arm,
                    runtime_commit_hash=runtime_commit,
                )
                self.assertFalse(result.accepted)
                self.assertIn(blocker, result.blockers)

    def test_naive_clock_or_expiry_cannot_authorize_a_buy(self) -> None:
        naive_clock = evaluate(pilot_arm=arm(), now=datetime(2026, 7, 16, 10, 0))
        naive_expiry = evaluate(
            pilot_arm=arm(expires_at=datetime(2026, 7, 16, 14, 31)),
        )

        self.assertIn("now_not_timezone_aware", naive_clock.blockers)
        self.assertIn("arm_expiry_not_timezone_aware", naive_expiry.blockers)
        self.assertFalse(naive_clock.accepted)
        self.assertFalse(naive_expiry.accepted)

    def test_sell_and_cancel_exit_authority_survives_buy_arm_gates(self) -> None:
        outside_window = datetime(2026, 7, 16, 18, 0, tzinfo=KST)
        unusable_arm = arm(
            armed=False,
            consumed=True,
            expires_at=datetime(2026, 7, 16, 9, 0, tzinfo=KST),
        )
        occupied = empty_state(
            observed_at=outside_window,
            current_exposure=Decimal("500000"),
            working_order_count=3,
            position_count=4,
            new_buy_count_today=2,
            working_order_symbols=frozenset({SYMBOL}),
            position_symbols=frozenset({SYMBOL}),
            bought_symbols_today=frozenset({SYMBOL}),
            pilot_authority_nonce=NONCE,
            pilot_position_symbol=SYMBOL,
            pilot_sellable_qty=1,
            pilot_working_orders=(
                RestLivePilotWorkingOrder(
                    order_no="0000123",
                    symbol=SYMBOL,
                    side="BUY",
                    remaining_qty=1,
                ),
            ),
        )
        cases = {
            "SELL": request(
                action="SELL",
                qty=1,
                limit_price=None,
                order_type="MARKET",
                venue="KRX",
                product_type="CASH",
                strategy="",
                stop_loss=None,
                planned_loss=None,
                ctx_enabled=False,
                ctx_entry_allowed=False,
                arm_nonce="",
            ),
            "CANCEL": request(
                action="CANCEL",
                qty=1,
                limit_price=None,
                order_type="CANCEL",
                order_no="0000123",
                cancel_side="BUY",
                venue="KRX",
                product_type="CASH",
                strategy="",
                stop_loss=None,
                planned_loss=None,
                ctx_enabled=False,
                ctx_entry_allowed=False,
                arm_nonce="",
            ),
        }
        for action, candidate in cases.items():
            with self.subTest(action=action):
                result = evaluate(
                    candidate=candidate,
                    pilot_state=occupied,
                    pilot_arm=unusable_arm,
                    now=outside_window,
                    runtime_commit_hash="different",
                )
                self.assertTrue(result.accepted)
                self.assertEqual(result.status, "EXIT_AUTHORIZED")
                self.assertFalse(result.arm_consumed)
                self.assertIs(result.next_arm, unusable_arm)
                self.assertIsNotNone(result.sealed_intent)
                self.assertEqual(result.sealed_intent.authority_nonce, NONCE)

    def test_exit_authority_is_bounded_to_pilot_owned_symbol_qty_and_order(self) -> None:
        state = empty_state(
            pilot_authority_nonce=NONCE,
            pilot_position_symbol=SYMBOL,
            pilot_sellable_qty=1,
            pilot_working_orders=(
                RestLivePilotWorkingOrder(
                    order_no="0000123",
                    symbol=SYMBOL,
                    side="BUY",
                    remaining_qty=1,
                ),
            ),
        )
        unrelated_sell = evaluate(
            candidate=request(
                action="SELL",
                symbol="000660",
                qty=1,
                order_type="MARKET",
                limit_price=None,
                venue="KRX",
                product_type="CASH",
            ),
            pilot_state=state,
        )
        zero_sell = evaluate(
            candidate=request(
                action="SELL",
                qty=0,
                order_type="MARKET",
                limit_price=None,
                venue="KRX",
                product_type="CASH",
            ),
            pilot_state=state,
        )
        unrelated_cancel = evaluate(
            candidate=request(
                action="CANCEL",
                qty=1,
                order_type="CANCEL",
                limit_price=None,
                order_no="9999999",
                cancel_side="BUY",
                venue="KRX",
                product_type="CASH",
            ),
            pilot_state=state,
        )

        self.assertIn("symbol_not_allowlisted", unrelated_sell.blockers)
        self.assertIn("exit_qty_must_equal_one", zero_sell.blockers)
        self.assertIn("cancel_order_not_pilot_owned", unrelated_cancel.blockers)

    def test_wrong_account_or_host_still_blocks_exit_authority(self) -> None:
        wrong_account = evaluate(
            candidate=request(action="SELL", account_no="1111111111"),
            pilot_arm=None,
        )
        wrong_host = evaluate(
            candidate=request(action="CANCEL", host_id="other-host"),
            pilot_arm=None,
        )

        self.assertIn("wrong_account", wrong_account.blockers)
        self.assertIn("wrong_host", wrong_host.blockers)
        self.assertFalse(wrong_account.accepted)
        self.assertFalse(wrong_host.accepted)

    def test_policy_arm_state_and_result_are_immutable(self) -> None:
        pilot_policy = policy()
        pilot_arm = arm()
        pilot_state = empty_state()
        result = evaluate(pilot_policy=pilot_policy, pilot_arm=pilot_arm)

        with self.assertRaises(FrozenInstanceError):
            pilot_policy.expected_commit_hash = "changed"
        with self.assertRaises(FrozenInstanceError):
            pilot_arm.consumed = True
        with self.assertRaises(FrozenInstanceError):
            pilot_state.position_count = 1
        with self.assertRaises(FrozenInstanceError):
            result.accepted = False
        with self.assertRaises(AttributeError):
            pilot_policy.symbol_allowlist.add("000660")


if __name__ == "__main__":
    unittest.main()
