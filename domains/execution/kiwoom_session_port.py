from __future__ import annotations

from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class KiwoomSessionPort(Protocol):
    """Boundary for Kiwoom session, account, quote, and order operations.

    Phase 1 keeps the implementation in-process. Later phases can replace this
    port with a long-lived gateway process without changing strategy callers.
    """

    kiwoom_session_port: bool

    @property
    def raw_client(self) -> Any:
        ...

    def is_connected(self) -> bool:
        ...

    def ensure_login(self) -> None:
        ...

    def login(self, timeout_sec: float = 60.0) -> None:
        ...

    def backend_status(self) -> dict[str, Any]:
        ...

    def get_account_numbers(self) -> list[str]:
        ...

    def get_server_gubun(self) -> str:
        ...

    def get_account_overview(self, *, account_no: str, password: str = "") -> dict[str, Any]:
        ...

    def get_account_holdings(self, *, account_no: str, password: str = "") -> list[dict[str, Any]]:
        ...

    def get_open_orders(self, *, account_no: str) -> list[dict[str, Any]]:
        ...

    def get_account_open_orders(self, *, account_no: str) -> list[dict[str, Any]]:
        ...

    def get_recent_order_history(
        self,
        *,
        account_no: str,
        password: str = "",
        order_date: str | None = None,
    ) -> list[dict[str, Any]]:
        ...

    def get_current_price(self, code: str) -> float | None:
        ...

    def get_current_prices(self, codes: list[str]) -> dict[str, float | None]:
        ...

    def get_daily(self, code: str, end_yyyymmdd: str | None = None) -> Any:
        ...

    def drain_chejan_events(self, *, limit: int = 200) -> list[dict[str, Any]]:
        ...

    def submit_stock_order(
        self,
        *,
        account_no: str,
        code: str,
        side: str,
        qty: int,
        price: int | float = 0,
        hoga: str = "00",
        screen_no: str = "8200",
        rqname: str | None = None,
        order_no: str = "",
        entry_context: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ...


class InProcessKiwoomSessionAdapter:
    kiwoom_session_port = True

    def __init__(self, client: Any) -> None:
        self._client = client

    @property
    def raw_client(self) -> Any:
        return self._client

    def is_connected(self) -> bool:
        return bool(self._client.is_connected())

    def ensure_login(self) -> None:
        return self._client.ensure_login()

    def login(self, timeout_sec: float = 60.0) -> None:
        return self._client.login(timeout_sec=timeout_sec)

    def backend_status(self) -> dict[str, Any]:
        return dict(self._client.backend_status())

    def get_account_numbers(self) -> list[str]:
        return list(self._client.get_account_numbers() or [])

    def get_server_gubun(self) -> str:
        return str(self._client.get_server_gubun() or "")

    def get_account_overview(self, *, account_no: str, password: str = "") -> dict[str, Any]:
        return dict(self._client.get_account_overview(account_no=account_no, password=password) or {})

    def get_account_holdings(self, *, account_no: str, password: str = "") -> list[dict[str, Any]]:
        return list(self._client.get_account_holdings(account_no=account_no, password=password) or [])

    def get_open_orders(self, *, account_no: str) -> list[dict[str, Any]]:
        if hasattr(self._client, "get_open_orders"):
            return list(self._client.get_open_orders(account_no=account_no) or [])
        if hasattr(self._client, "get_account_open_orders"):
            return list(self._client.get_account_open_orders(account_no=account_no) or [])
        return []

    def get_account_open_orders(self, *, account_no: str) -> list[dict[str, Any]]:
        if hasattr(self._client, "get_account_open_orders"):
            return list(self._client.get_account_open_orders(account_no=account_no) or [])
        return self.get_open_orders(account_no=account_no)

    def get_recent_order_history(
        self,
        *,
        account_no: str,
        password: str = "",
        order_date: str | None = None,
    ) -> list[dict[str, Any]]:
        return list(
            self._client.get_recent_order_history(
                account_no=account_no,
                password=password,
                order_date=order_date,
            )
            or []
        )

    def get_current_price(self, code: str) -> float | None:
        return self._client.get_current_price(code)

    def get_current_prices(self, codes: list[str]) -> dict[str, float | None]:
        if hasattr(self._client, "get_current_prices"):
            return dict(self._client.get_current_prices(codes) or {})
        return {
            str(code or "").strip().upper()[-6:]: self._client.get_current_price(code)
            for code in codes
            if str(code or "").strip()
        }

    def get_daily(self, code: str, end_yyyymmdd: str | None = None) -> Any:
        return self._client.get_daily(code, end_yyyymmdd=end_yyyymmdd)

    def drain_chejan_events(self, *, limit: int = 200) -> list[dict[str, Any]]:
        if not hasattr(self._client, "drain_chejan_events"):
            return []
        return list(self._client.drain_chejan_events(limit=limit) or [])

    def submit_stock_order(
        self,
        *,
        account_no: str,
        code: str,
        side: str,
        qty: int,
        price: int | float = 0,
        hoga: str = "00",
        screen_no: str = "8200",
        rqname: str | None = None,
        order_no: str = "",
        entry_context: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        return dict(
            self._client.submit_stock_order(
                account_no=account_no,
                code=code,
                side=side,
                qty=qty,
                price=price,
                hoga=hoga,
                screen_no=screen_no,
                rqname=rqname,
                order_no=order_no,
            )
            or {}
        )

    def __getattr__(self, name: str) -> Any:
        return getattr(self._client, name)


def ensure_kiwoom_session_port(client: Any) -> KiwoomSessionPort:
    if bool(getattr(client, "kiwoom_session_port", False)):
        return client
    return InProcessKiwoomSessionAdapter(client)
