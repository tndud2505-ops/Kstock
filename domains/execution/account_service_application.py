from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from common.debug_utils import append_jsonl_debug
from domains.execution.kiwoom_session_port import KiwoomSessionPort


@dataclass
class AccountSnapshot:
    account_no: str
    deposit: float | None
    orderable_cash: float | None
    withdrawable_cash: float | None
    d2_estimated_cash: float | None
    total_eval_amount: float | None
    total_buy_amount: float | None
    total_pnl_amount: float | None
    total_return_pct: float | None


class AccountService:
    def __init__(
        self, client: KiwoomSessionPort | Any, account_no: str | None = None,
        password: str = "", *, account_numbers: list[str] | None = None,
    ) -> None:
        self.client = client
        self.account_no = account_no
        self.password = password
        # A single read bundle may reuse its freshly queried account identity.
        # Ordinary/long-lived services still resolve against the client each time.
        self._account_numbers = tuple(account_numbers) if account_numbers is not None else None
        self.last_snapshot_error: str | None = None

    def _strict_query_errors(self) -> bool:
        return bool(
            getattr(self.client, "external_session_gateway", False)
            or getattr(self.client, "strict_account_query_errors", False)
        )

    def _resolve_account_no(self) -> str | None:
        accounts = (
            list(self._account_numbers)
            if self._account_numbers is not None
            else self.client.get_account_numbers()
        )
        hint = str(self.account_no or "").strip()
        append_jsonl_debug(
            "account_service",
            "resolve_start",
            {
                "hint": self.account_no,
                "hint_len": len(str(self.account_no).strip()) if self.account_no else 0,
                "accounts": accounts,
                "account_lens": [len(x) for x in accounts],
            },
        )
        if not accounts:
            if len(hint) >= 8 and hint.isdigit():
                self.account_no = hint
                append_jsonl_debug(
                    "account_service",
                    "resolve_fallback_explicit_account",
                    {"resolved": self.account_no},
                )
                return self.account_no
            append_jsonl_debug("account_service", "resolve_failed_no_accounts", {"hint": self.account_no})
            return None

        if hint:
            if len(hint) >= 10 and hint in accounts:
                self.account_no = hint
                append_jsonl_debug("account_service", "resolve_exact_match", {"resolved": self.account_no})
                return self.account_no

            prefix_matches = [acc for acc in accounts if acc.startswith(hint)]
            if len(prefix_matches) == 1:
                self.account_no = prefix_matches[0]
                append_jsonl_debug(
                    "account_service",
                    "resolve_prefix_match",
                    {"hint": hint, "resolved": self.account_no},
                )
                return self.account_no

            contains_matches = [acc for acc in accounts if hint in acc]
            if len(contains_matches) == 1:
                self.account_no = contains_matches[0]
                append_jsonl_debug(
                    "account_service",
                    "resolve_contains_match",
                    {"hint": hint, "resolved": self.account_no},
                )
                return self.account_no

            append_jsonl_debug(
                "account_service",
                "resolve_failed_hint_mismatch",
                {
                    "hint": hint,
                    "prefix_matches": prefix_matches,
                    "contains_matches": contains_matches,
                    "accounts": accounts,
                },
            )
            return None

        if len(accounts) == 1:
            self.account_no = accounts[0]
            append_jsonl_debug("account_service", "resolve_single_account", {"resolved": self.account_no})
            return self.account_no

        append_jsonl_debug("account_service", "resolve_failed_missing_hint", {"accounts": accounts})
        return None

    def resolve_account_no(self) -> str | None:
        return self._resolve_account_no()

    def _normalized_password(self) -> str | None:
        pw = str(self.password or "").strip()
        if len(pw) == 4 and pw.isdigit():
            return pw
        return None

    def _candidate_passwords(self) -> list[str]:
        normalized = self._normalized_password()
        if normalized is not None:
            # Some Kiwoom sessions only return account overview values after
            # the account password window has registered AUTO. In that mode
            # the TR may require an empty password even when a runtime password
            # is stored, so try the explicit password first, then AUTO.
            return [normalized, ""]
        # Kiwoom can sometimes use the account-window registered password
        # even when the runtime password is empty. We allow a blank fallback
        # probe so auth/overview can recover after a server restart.
        return [""]

    def get_snapshot(self) -> AccountSnapshot | None:
        account_no = self._resolve_account_no()
        if not account_no:
            append_jsonl_debug("account_service", "snapshot_skipped_no_account")
            self.last_snapshot_error = "Unable to resolve account number."
            if self._strict_query_errors():
                raise RuntimeError(self.last_snapshot_error)
            return None
        last_error: str | None = None
        last_exception: Exception | None = None
        for candidate_pw in self._candidate_passwords():
            try:
                info = self.client.get_account_overview(account_no=account_no, password=candidate_pw)
            except Exception as exc:
                last_exception = exc
                last_error = str(exc)
                append_jsonl_debug(
                    "account_service",
                    "snapshot_attempt_failed",
                    {
                        "account_no": account_no,
                        "password_len": len(candidate_pw),
                        "error": last_error,
                    },
                )
                continue
            financial_values = (
                info.get("deposit"),
                info.get("orderable_cash"),
                info.get("withdrawable_cash"),
                info.get("d2_estimated_cash"),
                info.get("total_eval_amount"),
                info.get("total_buy_amount"),
                info.get("total_pnl_amount"),
            )
            if all(value is None for value in financial_values):
                last_error = "Account overview returned empty financial fields."
                self.last_snapshot_error = last_error
                append_jsonl_debug(
                    "account_service",
                    "snapshot_attempt_empty",
                    {
                        "account_no": account_no,
                        "password_len": len(candidate_pw),
                        "error": last_error,
                    },
                )
                continue
            append_jsonl_debug(
                "account_service",
                "snapshot_loaded",
                {
                    "account_no": account_no,
                    "password_len": len(candidate_pw),
                    "deposit": info.get("deposit"),
                    "orderable_cash": info.get("orderable_cash"),
                    "total_eval_amount": info.get("total_eval_amount"),
                },
            )
            self.last_snapshot_error = None
            return AccountSnapshot(
                account_no=account_no,
                deposit=info.get("deposit"),
                orderable_cash=info.get("orderable_cash"),
                withdrawable_cash=info.get("withdrawable_cash"),
                d2_estimated_cash=info.get("d2_estimated_cash"),
                total_eval_amount=info.get("total_eval_amount"),
                total_buy_amount=info.get("total_buy_amount"),
                total_pnl_amount=info.get("total_pnl_amount"),
                total_return_pct=info.get("total_return_pct"),
            )
        append_jsonl_debug(
            "account_service",
            "snapshot_failed_all_candidates",
            {
                "account_no": account_no,
                "configured_password_len": len(str(self.password or "").strip()),
                "last_error": last_error,
            },
        )
        self.last_snapshot_error = last_error
        if self._strict_query_errors():
            if last_exception is not None:
                raise last_exception
            raise RuntimeError(last_error or "Account overview query failed for all password candidates.")
        return None

    def get_holdings(self) -> list[dict[str, Any]]:
        account_no = self._resolve_account_no()
        if not account_no:
            append_jsonl_debug("account_service", "holdings_skipped_no_account")
            if self._strict_query_errors():
                raise RuntimeError("Unable to resolve account number for holdings query.")
            return []
        last_error: str | None = None
        last_exception: Exception | None = None
        for candidate_pw in self._candidate_passwords():
            try:
                rows = list(self.client.get_account_holdings(account_no=account_no, password=candidate_pw) or [])
            except Exception as exc:
                last_exception = exc
                last_error = str(exc)
                append_jsonl_debug(
                    "account_service",
                    "holdings_attempt_failed",
                    {"account_no": account_no, "password_len": len(candidate_pw), "error": last_error},
                )
                continue

            append_jsonl_debug(
                "account_service",
                "holdings_loaded",
                {"account_no": account_no, "password_len": len(candidate_pw), "count": len(rows)},
            )
            return rows
        append_jsonl_debug("account_service", "holdings_failed", {"account_no": account_no, "error": last_error})
        if self._strict_query_errors():
            if last_exception is not None:
                raise last_exception
            raise RuntimeError(last_error or "Holdings query failed for all password candidates.")
        return []

    def get_open_orders(self) -> list[dict[str, Any]]:
        account_no = self._resolve_account_no()
        if not account_no:
            append_jsonl_debug("account_service", "open_orders_skipped_no_account")
            if self._strict_query_errors():
                raise RuntimeError("Unable to resolve account number for open-orders query.")
            return []

        try:
            if hasattr(self.client, "get_open_orders"):
                rows = list(self.client.get_open_orders(account_no=account_no) or [])
            elif hasattr(self.client, "get_account_open_orders"):
                rows = list(self.client.get_account_open_orders(account_no=account_no) or [])
            else:
                if self._strict_query_errors():
                    raise RuntimeError("Account client does not provide an open-orders query.")
                rows = []
        except Exception as exc:
            append_jsonl_debug("account_service", "open_orders_failed", {"account_no": account_no, "error": str(exc)})
            if self._strict_query_errors():
                raise
            return []

        append_jsonl_debug(
            "account_service",
            "open_orders_loaded",
            {"account_no": account_no, "count": len(rows)},
        )
        return rows

    def get_recent_order_history(self, *, order_date: str | None = None) -> list[dict[str, Any]]:
        account_no = self._resolve_account_no()
        if not account_no:
            append_jsonl_debug("account_service", "recent_order_history_skipped_no_account")
            if self._strict_query_errors():
                raise RuntimeError("Unable to resolve account number for recent-order-history query.")
            return []
        last_error: str | None = None
        last_exception: Exception | None = None
        for candidate_pw in self._candidate_passwords():
            try:
                rows = list(
                    self.client.get_recent_order_history(
                        account_no=account_no,
                        password=candidate_pw,
                        order_date=order_date,
                    )
                    or []
                )
            except Exception as exc:
                last_exception = exc
                last_error = str(exc)
                append_jsonl_debug(
                    "account_service",
                    "recent_order_history_attempt_failed",
                    {"account_no": account_no, "password_len": len(candidate_pw), "error": last_error},
                )
                continue
            append_jsonl_debug(
                "account_service",
                "recent_order_history_loaded",
                {"account_no": account_no, "password_len": len(candidate_pw), "count": len(rows), "order_date": order_date},
            )
            return rows
        append_jsonl_debug("account_service", "recent_order_history_failed", {"account_no": account_no, "error": last_error})
        if self._strict_query_errors():
            if last_exception is not None:
                raise last_exception
            raise RuntimeError(last_error or "Recent-order-history query failed for all password candidates.")
        return []
