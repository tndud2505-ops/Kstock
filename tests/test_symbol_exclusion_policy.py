from __future__ import annotations

import unittest

from domains.execution.kiwoom_rest_execution_adapter import KiwoomRestExecutionAdapter, KiwoomRestExecutionConfig
from domains.universe.symbol_exclusion_policy import (
    autotrade_blocked_codes,
    filter_public_codes,
    is_autotrade_entry_blocked,
    public_data_exclusion_codes,
)


class _NoNetworkSession:
    def post(self, *_args, **_kwargs):
        raise AssertionError("blocked symbol must not reach the HTTP session")


class SymbolExclusionPolicyTest(unittest.TestCase):
    def test_delisted_symbol_is_removed_from_public_data_and_blocked_from_entries(self) -> None:
        self.assertIn("269620", public_data_exclusion_codes())
        self.assertIn("269620", autotrade_blocked_codes())
        self.assertEqual(filter_public_codes(["005930", "269620"]), ["005930"])
        self.assertTrue(is_autotrade_entry_blocked("A269620"))

    def test_configured_symbol_stays_public_but_is_blocked_from_autotrade_entries(self) -> None:
        self.assertNotIn("012510", public_data_exclusion_codes())
        self.assertIn("012510", autotrade_blocked_codes())
        self.assertEqual(filter_public_codes(["005930", "012510"]), ["005930", "012510"])
        self.assertTrue(is_autotrade_entry_blocked("A012510"))

    def test_execution_boundary_blocks_new_entry_before_network_submit(self) -> None:
        adapter = KiwoomRestExecutionAdapter(
            KiwoomRestExecutionConfig(
                app_key="key",
                app_secret="secret",
                live_orders_enabled=True,
            ),
            session=_NoNetworkSession(),
        )
        result = adapter.submit_stock_order(
            account_no="12345678",
            code="012510",
            side="buy",
            qty=1,
            price=10000,
        )
        self.assertFalse(result["accepted"])
        self.assertEqual(result["status"], "SYMBOL_AUTOTRADE_BLOCKED")
        self.assertFalse(result["submitted"])


if __name__ == "__main__":
    unittest.main()
