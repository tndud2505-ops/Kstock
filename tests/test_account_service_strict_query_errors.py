import unittest

from domains.execution.account_service_application import AccountService


class _FailingAccountClient:
    def __init__(self, *, strict: bool) -> None:
        self.strict_account_query_errors = strict

    def get_account_numbers(self) -> list[str]:
        return ["1234567890"]

    def get_account_overview(self, *, account_no: str, password: str = "") -> dict:
        raise RuntimeError("overview unavailable")

    def get_account_holdings(self, *, account_no: str, password: str = "") -> list[dict]:
        raise RuntimeError("holdings unavailable")

    def get_open_orders(self, *, account_no: str) -> list[dict]:
        raise RuntimeError("open orders unavailable")

    def get_recent_order_history(
        self,
        *,
        account_no: str,
        password: str = "",
        order_date: str | None = None,
    ) -> list[dict]:
        raise RuntimeError("order history unavailable")


class AccountServiceStrictQueryErrorsTests(unittest.TestCase):
    def test_strict_client_propagates_every_account_query_failure(self) -> None:
        service = AccountService(_FailingAccountClient(strict=True), account_no="1234567890")

        with self.assertRaisesRegex(RuntimeError, "overview unavailable"):
            service.get_snapshot()
        with self.assertRaisesRegex(RuntimeError, "holdings unavailable"):
            service.get_holdings()
        with self.assertRaisesRegex(RuntimeError, "open orders unavailable"):
            service.get_open_orders()
        with self.assertRaisesRegex(RuntimeError, "order history unavailable"):
            service.get_recent_order_history()

    def test_legacy_client_keeps_existing_empty_fallbacks(self) -> None:
        service = AccountService(_FailingAccountClient(strict=False), account_no="1234567890")

        self.assertIsNone(service.get_snapshot())
        self.assertEqual(service.get_holdings(), [])
        self.assertEqual(service.get_open_orders(), [])
        self.assertEqual(service.get_recent_order_history(), [])


if __name__ == "__main__":
    unittest.main()
