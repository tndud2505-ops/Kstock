from __future__ import annotations

import math
import os
import re
import threading
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Mapping

from domains.universe.symbol_exclusion_policy import is_autotrade_entry_blocked

KST = timezone(timedelta(hours=9))
LIVE_REST_BASE_URL = "https://api.kiwoom.com"
ACCOUNT_PATH = "/api/dostk/acnt"
ORDER_PATH = "/api/dostk/ordr"
STOCK_INFO_PATH = "/api/dostk/stkinfo"
TOKEN_INVALID_RETURN_CODE = 8005
TOKEN_INVALID_MESSAGE_PATTERN = re.compile(
    rf"\[\s*{TOKEN_INVALID_RETURN_CODE}(?:\s*:|\s*\])"
)
READ_API_TARGETS = frozenset(
    {
        ("ka00001", ACCOUNT_PATH),
        ("kt00001", ACCOUNT_PATH),
        ("kt00018", ACCOUNT_PATH),
        ("ka10075", ACCOUNT_PATH),
        ("ka10076", ACCOUNT_PATH),
        ("kt00007", ACCOUNT_PATH),
        ("ka10001", STOCK_INFO_PATH),
    }
)


class KiwoomRestExecutionError(RuntimeError):
    """Base error for the live-only Kiwoom REST execution boundary."""


class KiwoomRestExecutionAuthenticationError(KiwoomRestExecutionError):
    pass


class KiwoomRestExecutionHttpError(KiwoomRestExecutionError):
    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = int(status_code)


class KiwoomRestExecutionApiError(KiwoomRestExecutionError):
    def __init__(self, return_code: int, return_msg: str) -> None:
        super().__init__(f"Kiwoom REST execution error ({return_code}): {return_msg}")
        self.return_code = int(return_code)
        self.return_msg = str(return_msg)


def _truthy(value: Any) -> bool:
    return str(value or "").strip().lower() in {"1", "true", "yes", "on"}


def _return_code(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    text = str(value).strip()
    if not text or not text.lstrip("-").isdigit():
        return None
    return int(text)


def _is_token_invalid_response(return_code: int | None, return_msg: Any) -> bool:
    if return_code == TOKEN_INVALID_RETURN_CODE:
        return True
    return bool(TOKEN_INVALID_MESSAGE_PATTERN.search(str(return_msg or "")))


def _header(headers: Mapping[str, Any], name: str) -> str | None:
    target = name.lower()
    for key, value in headers.items():
        if str(key).lower() == target:
            text = str(value or "").strip()
            return text or None
    return None


def _text(value: Any) -> str:
    return str(value or "").strip()


def _number(value: Any, *, absolute: bool = False) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    text = str(value).strip().replace(",", "").replace(" ", "")
    if not text:
        return None
    try:
        result = float(text)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(result):
        return None
    return abs(result) if absolute else result


def _positive_int(value: Any) -> int | None:
    number = _number(value)
    if number is None or not number.is_integer() or number <= 0:
        return None
    return int(number)


def _nonnegative_int(value: Any) -> int | None:
    number = _number(value, absolute=True)
    if number is None or not number.is_integer():
        return None
    return int(number)


def _strict_nonnegative_int(value: Any) -> int | None:
    number = _number(value)
    if number is None or not number.is_integer() or number < 0:
        return None
    return int(number)


def _first_number(payload: Mapping[str, Any], *keys: str, absolute: bool = False) -> float | None:
    for key in keys:
        if key in payload:
            value = _number(payload.get(key), absolute=absolute)
            if value is not None:
                return value
    return None


STALE_QUOTE_STATUSES = frozenset({"not_traded_today", "outside_today_range"})


def _quote_freshness(payload: Mapping[str, Any], price: float | None, *, observed_at: datetime) -> dict[str, Any]:
    """Classify a ka10001 quote with its own same-day fields only.

    Right after the open, ka10001 can still return a previous traded value as
    cur_prc before today's first regular trade is reflected. An explicit zero
    for today's volume or open, or a price outside the reported same-day
    high/low, is therefore not today's traded price. Missing or malformed
    fields keep the previous behavior so an unknown schema never blocks a stop.
    """
    volume = _first_number(payload, "trde_qty", absolute=True)
    open_price = _first_number(payload, "open_pric", absolute=True)
    high = _first_number(payload, "high_pric", absolute=True)
    low = _first_number(payload, "low_pric", absolute=True)
    base = _first_number(payload, "base_pric", absolute=True)
    if price is None or price <= 0:
        status = "no_price"
    elif volume == 0 or open_price == 0:
        status = "not_traded_today"
    elif high is not None and low is not None and high >= low > 0 and not (low <= price <= high):
        status = "outside_today_range"
    elif volume is None and open_price is None and high is None and low is None:
        status = "unverified"
    else:
        status = "today_traded"
    return {
        "status": status,
        "price": price,
        "volume": volume,
        "open": open_price,
        "high": high,
        "low": low,
        "base": base,
        "observed_at": observed_at.astimezone(KST).isoformat(timespec="seconds"),
    }


def _normalize_code(value: Any) -> str:
    text = _text(value).upper()
    if text.startswith("A") and len(text) == 7:
        text = text[1:]
    if len(text) != 6 or not text.isdigit():
        raise ValueError(f"invalid domestic stock code: {text!r}")
    return text


def _normalize_account_no(value: Any) -> str:
    text = re.sub(r"[-\s]", "", _text(value))
    if len(text) < 8 or len(text) > 12 or not text.isdigit():
        raise ValueError("a valid domestic account number is required")
    return text


def _normalize_action(*values: Any) -> str:
    texts = [_text(value).lower() for value in values if _text(value)]
    for text in texts:
        korean_buy = "\ub9e4\uc218" in text
        korean_sell = "\ub9e4\ub3c4" in text
        if korean_buy and korean_sell:
            return ""
        if text.startswith("+") or "buy" in text or korean_buy or text in {"2", "b"}:
            return "buy"
        if text.startswith("-") or "sell" in text or korean_sell or text in {"1", "s"}:
            return "sell"
    return ""


def _safe_error_text(value: Any, *secrets: str) -> str:
    text = _text(value)[:500]
    for secret in secrets:
        if secret:
            text = text.replace(secret, "[redacted]")
    return text


@dataclass(frozen=True)
class KiwoomRestExecutionConfig:
    """Dedicated live-trading configuration, separate from market-data keys."""

    app_key: str = field(repr=False)
    app_secret: str = field(repr=False)
    base_url: str = LIVE_REST_BASE_URL
    timeout_seconds: float = 15.0
    live_orders_enabled: bool = False
    max_buy_notional: int = 100_000
    max_order_qty: int = 1
    max_new_buys_per_cycle: int = 1
    execution_mode: str = "pilot"

    def __post_init__(self) -> None:
        base_url = _text(self.base_url).rstrip("/")
        if base_url != LIVE_REST_BASE_URL:
            raise ValueError("Kiwoom REST execution requires the live Kiwoom HTTPS origin")
        app_key = _text(self.app_key)
        app_secret = _text(self.app_secret)
        if not app_key:
            raise ValueError("Kiwoom REST trading App Key is required")
        if not app_secret:
            raise ValueError("Kiwoom REST trading App Secret is required")
        if type(self.live_orders_enabled) is not bool:
            raise ValueError("live_orders_enabled must be a boolean")
        timeout_seconds = float(self.timeout_seconds)
        if not math.isfinite(timeout_seconds) or timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        if isinstance(self.max_buy_notional, bool) or not float(self.max_buy_notional).is_integer():
            raise ValueError("max_buy_notional must be a whole-won integer")
        if not 1 <= int(self.max_buy_notional) <= 100_000_000:
            raise ValueError("max_buy_notional must be between 1 and 100000000")
        execution_mode = _text(self.execution_mode).lower() or "pilot"
        if execution_mode not in {"pilot", "general"}:
            raise ValueError("execution_mode must be pilot or general")
        if isinstance(self.max_order_qty, bool) or not float(self.max_order_qty).is_integer():
            raise ValueError("max_order_qty must be a whole integer")
        if not 1 <= int(self.max_order_qty) <= 100_000:
            raise ValueError("max_order_qty must be between 1 and 100000")
        if isinstance(self.max_new_buys_per_cycle, bool) or not float(self.max_new_buys_per_cycle).is_integer():
            raise ValueError("max_new_buys_per_cycle must be a whole integer")
        if not 1 <= int(self.max_new_buys_per_cycle) <= 100:
            raise ValueError("max_new_buys_per_cycle must be between 1 and 100")
        object.__setattr__(self, "base_url", base_url)
        object.__setattr__(self, "app_key", app_key)
        object.__setattr__(self, "app_secret", app_secret)
        object.__setattr__(self, "timeout_seconds", timeout_seconds)
        object.__setattr__(self, "max_buy_notional", int(self.max_buy_notional))
        object.__setattr__(self, "max_order_qty", int(self.max_order_qty))
        object.__setattr__(self, "max_new_buys_per_cycle", int(self.max_new_buys_per_cycle))
        object.__setattr__(self, "execution_mode", execution_mode)

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> "KiwoomRestExecutionConfig":
        env = environ if environ is not None else os.environ
        return cls(
            app_key=_text(env.get("KIWOOM_REST_TRADING_APP_KEY")),
            app_secret=_text(env.get("KIWOOM_REST_TRADING_APP_SECRET")),
            base_url=_text(env.get("KIWOOM_REST_TRADING_BASE_URL")) or LIVE_REST_BASE_URL,
            timeout_seconds=float(_text(env.get("KIWOOM_REST_TRADING_TIMEOUT_SECONDS")) or "15"),
            live_orders_enabled=_truthy(env.get("KIWOOM_REST_TRADING_LIVE_ORDERS")),
            max_buy_notional=int(_text(env.get("KIWOOM_REST_TRADING_MAX_BUY_NOTIONAL")) or "100000"),
            max_order_qty=int(_text(env.get("KIWOOM_REST_TRADING_MAX_ORDER_QTY")) or "1"),
            max_new_buys_per_cycle=int(_text(env.get("KIWOOM_REST_TRADING_MAX_NEW_BUYS_PER_CYCLE")) or "1"),
            execution_mode=_text(env.get("KIWOOM_REST_TRADING_MODE")) or "pilot",
        )


@dataclass(frozen=True, slots=True)
class KiwoomRestPilotOrderContext:
    arm_nonce: str
    strategy: str
    stop_loss: int
    planned_loss: int
    is_preclose: bool
    is_topup: bool
    is_reentry: bool
    ctx_enabled: bool
    ctx_entry_allowed: bool

    def __post_init__(self) -> None:
        if not _text(self.arm_nonce):
            raise ValueError("arm_nonce is required")
        if not _text(self.strategy):
            raise ValueError("strategy is required")
        if type(self.stop_loss) is not int or self.stop_loss <= 0:
            raise ValueError("stop_loss must be a positive whole-won integer")
        if type(self.planned_loss) is not int or self.planned_loss < 0:
            raise ValueError("planned_loss must be a nonnegative whole-won integer")
        for name in ("is_preclose", "is_topup", "is_reentry", "ctx_enabled", "ctx_entry_allowed"):
            if type(getattr(self, name)) is not bool:
                raise ValueError(f"{name} must be a boolean")
        object.__setattr__(self, "arm_nonce", _text(self.arm_nonce))
        object.__setattr__(self, "strategy", _text(self.strategy).lower())


@dataclass(frozen=True, slots=True)
class KiwoomRestOrderIntent:
    account_no: str
    code: str
    side: str
    qty: int
    price: int
    hoga: str
    order_no: str
    idempotency_key: str
    pilot_context: KiwoomRestPilotOrderContext | None = None
    entry_context: dict[str, Any] | None = None


@dataclass(frozen=True, slots=True)
class KiwoomRestAuthorizedOrderIntent:
    intent: KiwoomRestOrderIntent
    authorization_id: str

    def __post_init__(self) -> None:
        if not isinstance(self.intent, KiwoomRestOrderIntent):
            raise TypeError("intent must be a KiwoomRestOrderIntent")
        if not _text(self.authorization_id):
            raise ValueError("authorization_id is required")
        object.__setattr__(self, "authorization_id", _text(self.authorization_id))


IdempotencyGuard = Callable[[str, dict[str, Any]], bool]
OrderAuthorizer = Callable[[KiwoomRestOrderIntent], KiwoomRestAuthorizedOrderIntent | None]
OrderResultRecorder = Callable[[KiwoomRestAuthorizedOrderIntent, dict[str, Any]], None]
PreSubmitGuard = Callable[[KiwoomRestAuthorizedOrderIntent], bool]


class KiwoomRestExecutionAdapter:
    """KiwoomSessionPort-compatible REST adapter with fail-closed order gates.

    The adapter performs no automatic transport retry. An allowlisted read
    that returns broker code 8005, either directly or inside Kiwoom's wrapped
    error message, gets one token re-authentication retry. Order and cancel
    requests are never resent by this boundary; an ambiguous result remains
    RECONCILIATION_REQUIRED.
    """

    kiwoom_session_port = True
    kiwoom_rest_execution_adapter = True
    kiwoom_rest_pilot = True
    interactive_login_required = False
    account_password_required = False
    strict_account_query_errors = True

    def __init__(
        self,
        config: KiwoomRestExecutionConfig,
        *,
        session: Any,
        idempotency_guard: IdempotencyGuard | None = None,
        order_authorizer: OrderAuthorizer | None = None,
        order_result_recorder: OrderResultRecorder | None = None,
        pre_submit_guard: PreSubmitGuard | None = None,
        market_data_client: Any | None = None,
        now: Callable[[], datetime] | None = None,
    ) -> None:
        if session is None or not callable(getattr(session, "post", None)):
            raise ValueError("an injected HTTP session with post() is required")
        self.config = config
        self._session = session
        self._idempotency_guard = idempotency_guard
        self._order_authorizer = order_authorizer
        self._order_result_recorder = order_result_recorder
        self._pre_submit_guard = pre_submit_guard
        self._market_data_client = market_data_client
        self._now = now or (lambda: datetime.now(KST))
        self._token: str | None = None
        self._token_expires_at: datetime | None = None
        self._auth_lock = threading.Lock()
        self._quote_evidence: dict[str, dict[str, Any]] = {}
        self._quote_event_keys: set[tuple[str, str, str]] = set()

    def __repr__(self) -> str:
        return (
            f"{self.__class__.__name__}(base_url={self.config.base_url!r}, "
            f"live_orders_enabled={self.config.live_orders_enabled!r}, cash_only=True)"
        )

    @property
    def raw_client(self) -> Any:
        return self._market_data_client

    def token_is_valid(self) -> bool:
        if not self._token or self._token_expires_at is None:
            return False
        return self._now() + timedelta(minutes=10) < self._token_expires_at

    def _invalidate_token(self, token: str | None = None) -> None:
        expected = _text(token)
        with self._auth_lock:
            if expected and self._token != expected:
                return
            self._token = None
            self._token_expires_at = None

    def is_connected(self) -> bool:
        return self.token_is_valid()

    def ensure_login(self) -> None:
        self._ensure_token()

    def login(self, timeout_sec: float = 60.0) -> None:
        if float(timeout_sec) <= 0:
            raise ValueError("timeout_sec must be positive")
        self._ensure_token()

    def get_server_gubun(self) -> str:
        return "0"

    def backend_status(self) -> dict[str, Any]:
        guarded_orders = bool(
            self.config.live_orders_enabled
            and self._idempotency_guard is not None
            and self._order_authorizer is not None
            and self._order_result_recorder is not None
            and self._pre_submit_guard is not None
        )
        return {
            "ok": True,
            "provider": "kiwoom_rest",
            "backend": "kiwoom_rest_execution",
            "server_mode": "real",
            "connected": self.is_connected(),
            "base_url": self.config.base_url,
            "live_orders_enabled": bool(self.config.live_orders_enabled),
            "cash_only": True,
            "market": "KRX",
            "max_buy_qty": self.config.max_order_qty,
            "max_buy_notional": self.config.max_buy_notional,
            "max_new_buys_per_cycle": self.config.max_new_buys_per_cycle,
            "execution_mode": self.config.execution_mode,
            "idempotency_guard_configured": self._idempotency_guard is not None,
            "order_authorizer_configured": self._order_authorizer is not None,
            "order_result_recorder_configured": self._order_result_recorder is not None,
            "pre_submit_guard_configured": self._pre_submit_guard is not None,
            "capabilities": {
                "account_numbers": True,
                "account_overview": True,
                "holdings": True,
                "open_orders": True,
                "recent_fills": True,
                "current_price": True,
                "daily_bars": self._market_data_client is not None,
                "interactive_login": False,
                "account_password_required": False,
                "strict_account_query_errors": True,
                "buy_submit": guarded_orders,
                "sell_submit": guarded_orders,
                "order_submit": guarded_orders,
                "order_cancel": guarded_orders,
                "order_modify": False,
            },
        }

    def get_account_numbers(self) -> list[str]:
        payload, _ = self._post_api("ka00001", ACCOUNT_PATH, {})
        return self._account_numbers_from_payload(payload)

    def _account_numbers_from_payload(self, payload: Mapping[str, Any]) -> list[str]:
        raw = payload.get("acctNo")
        if raw is None:
            raw = payload.get("acctno")
        if raw is None:
            raw = payload.get("acnt_no")
        if raw is None:
            raise KiwoomRestExecutionError("ka00001 response is missing acctNo")
        values: list[Any]
        if isinstance(raw, (list, tuple)):
            values = list(raw)
        elif isinstance(raw, Mapping):
            raise KiwoomRestExecutionError("ka00001 acctNo must not be an object")
        else:
            values = [value for value in re.split(r"[;,|\s]+", _text(raw)) if _text(value)]
        if not values:
            raise KiwoomRestExecutionError("ka00001 returned no account entries")
        accounts: list[str] = []
        seen: set[str] = set()
        for value in values:
            if isinstance(value, Mapping):
                raise KiwoomRestExecutionError("ka00001 returned an unsupported account entry")
            normalized = re.sub(r"[-\s]", "", _text(value))
            if not (8 <= len(normalized) <= 12 and normalized.isdigit()):
                raise KiwoomRestExecutionError("ka00001 returned an invalid account entry")
            if normalized in seen:
                raise KiwoomRestExecutionError("ka00001 returned a duplicate account entry")
            seen.add(normalized)
            accounts.append(normalized)
        return accounts

    def get_account_overview(self, *, account_no: str, password: str = "") -> dict[str, Any]:
        _normalize_account_no(account_no)
        cash, _ = self._post_api("kt00001", ACCOUNT_PATH, {"qry_tp": "3"})
        evaluation, _ = self._post_api(
            "kt00018",
            ACCOUNT_PATH,
            {"qry_tp": "1", "dmst_stex_tp": "KRX"},
        )
        krw_cash = self._krw_cash_row(cash)
        return {
            "deposit": self._first_available_number(cash, krw_cash, "entr", "entra", "fx_entr"),
            "orderable_cash": self._first_available_number(
                cash,
                krw_cash,
                "ord_alow_amt",
                "ord_alowa",
                "ord_alow_amt_entr",
                "100stk_ord_alow_amt",
            ),
            "withdrawable_cash": self._first_available_number(
                cash,
                krw_cash,
                "wthd_alowa",
                "pymn_alow_amt",
                "pymn_alow_amt_entr",
                "wrap_pymn_alow_amt",
            ),
            "d2_estimated_cash": self._first_available_number(
                cash,
                krw_cash,
                "d2_entra",
                "d2entra",
                "d2_fx_entr",
            ),
            "total_eval_amount": _first_number(evaluation, "tot_evlt_amt", absolute=True),
            "total_buy_amount": _first_number(evaluation, "tot_pur_amt", absolute=True),
            "total_pnl_amount": _first_number(evaluation, "tot_evlt_pl"),
            "total_return_pct": _first_number(evaluation, "tot_prft_rt"),
        }

    def get_account_holdings(self, *, account_no: str, password: str = "") -> list[dict[str, Any]]:
        account = _normalize_account_no(account_no)
        raw_rows = self._collect_list(
            "kt00018",
            ACCOUNT_PATH,
            {"qry_tp": "1", "dmst_stex_tp": "KRX"},
            "acnt_evlt_remn_indv_tot",
        )
        rows: list[dict[str, Any]] = []
        for raw in raw_rows:
            try:
                code = _normalize_code(raw.get("stk_cd") or raw.get("stk_no"))
            except ValueError as exc:
                raise KiwoomRestExecutionError("kt00018 returned an invalid holding code") from exc
            qty_raw = raw.get("rmnd_qty") if "rmnd_qty" in raw else raw.get("qty")
            qty = _strict_nonnegative_int(qty_raw)
            if qty is None:
                raise KiwoomRestExecutionError("kt00018 returned an invalid holding quantity")
            if qty <= 0:
                continue
            sellable_raw = (
                raw.get("trde_able_qty")
                if "trde_able_qty" in raw
                else raw.get("sellable_qty")
            )
            sellable = _strict_nonnegative_int(sellable_raw)
            if sellable is None:
                raise KiwoomRestExecutionError("kt00018 returned an invalid sellable quantity")
            if sellable > qty:
                raise KiwoomRestExecutionError("kt00018 sellable quantity exceeds the holding quantity")
            rows.append(
                {
                    "source": "kt00018",
                    "account_no": account,
                    "code": code,
                    "name": _text(raw.get("stk_nm")) or code,
                    "qty": qty,
                    "sellable_qty": sellable,
                    "avg_price": _first_number(raw, "pur_pric", "avg_price", absolute=True),
                    "current_price": _first_number(raw, "cur_prc", "current_price", absolute=True),
                    "unrealized_pct": _first_number(raw, "prft_rt", "unrealized_pct"),
                    "unrealized_pnl": _first_number(raw, "evltv_prft", "unrealized_pnl"),
                    "credit_type": _text(raw.get("crd_tp")),
                }
            )
        return rows

    def get_open_orders(self, *, account_no: str) -> list[dict[str, Any]]:
        account = _normalize_account_no(account_no)
        raw_rows = self._collect_list(
            "ka10075",
            ACCOUNT_PATH,
            {"all_stk_tp": "0", "trde_tp": "0", "stk_cd": "", "stex_tp": "1"},
            "oso",
        )
        return [row for raw in raw_rows if (row := self._normalize_order_row(raw, account, source="ka10075"))]

    def get_account_open_orders(self, *, account_no: str) -> list[dict[str, Any]]:
        return self.get_open_orders(account_no=account_no)

    def get_recent_order_history(
        self,
        *,
        account_no: str,
        password: str = "",
        order_date: str | None = None,
    ) -> list[dict[str, Any]]:
        account = _normalize_account_no(account_no)
        requested_order_date = _text(order_date)
        if requested_order_date and (len(requested_order_date) != 8 or not requested_order_date.isdigit()):
            raise KiwoomRestExecutionError("order_date must be YYYYMMDD")
        query_session = self._now().astimezone(KST).strftime("%Y%m%d")
        if requested_order_date and requested_order_date != query_session:
            # ka10076 has no date input. Relabeling its current-day response
            # with a historical date can reconcile a different order cycle.
            return self.get_order_history_details(account_no=account, order_date=requested_order_date)
        raw_rows = self._collect_list(
            "ka10076",
            ACCOUNT_PATH,
            {"stk_cd": "", "qry_tp": "0", "sell_tp": "0", "ord_no": "", "stex_tp": "1"},
            "cntr",
        )
        if self._now().astimezone(KST).strftime("%Y%m%d") != query_session:
            raise KiwoomRestExecutionError("Order history crossed a KST session boundary; retry the dated query")
        return [
            row
            for raw in raw_rows
            if (
                row := self._normalize_order_row(
                    raw,
                    account,
                    source="ka10076",
                    order_date=requested_order_date or None,
                )
            )
        ]

    def get_order_history_details(
        self, *, account_no: str, order_date: str
    ) -> list[dict[str, Any]]:
        """Dated terminal evidence, including confirmed unfilled cancellations."""
        account = _normalize_account_no(account_no)
        requested_date = _text(order_date)
        if len(requested_date) != 8 or not requested_date.isdigit():
            raise KiwoomRestExecutionError("order_date must be YYYYMMDD")
        raw_rows = self._collect_list(
            "kt00007", ACCOUNT_PATH,
            {"ord_dt": requested_date, "qry_tp": "1", "stk_bond_tp": "1",
             "sell_tp": "0", "dmst_stex_tp": "KRX", "stk_cd": "", "fr_ord_no": ""},
            "acnt_ord_cntr_prps_dtl",
        )
        result = []
        for raw in raw_rows:
            qty = _strict_nonnegative_int(raw.get("ord_qty"))
            filled = _strict_nonnegative_int(raw.get("cntr_qty"))
            remaining = _strict_nonnegative_int(raw.get("ord_remnq"))
            if qty is None or qty <= 0 or filled is None or remaining is None or filled + remaining > qty:
                raise KiwoomRestExecutionError("kt00007 returned contradictory order quantities")
            status = ""
            if _text(raw.get("mdfy_cncl")) == "\ucde8\uc18c\ud655\uc778":
                confirmed = _strict_nonnegative_int(raw.get("cnfm_qty"))
                original = _text(raw.get("ori_ord"))
                if confirmed != qty or remaining != 0 or filled != 0 or not original.isdigit() or int(original) <= 0:
                    continue
                status = "CANCEL_CONFIRMED"
            elif filled > 0 and filled + remaining == qty:
                status = "FILLED" if remaining == 0 else "PARTIAL"
            else:
                # An accepted row with zero remainder alone is not a fill/cancel.
                continue
            payload = dict(raw)
            payload.update(oso_qty=remaining, orig_ord_no=raw.get("ori_ord"),
                           ord_stt=status, cntr_pric=raw.get("cntr_uv"))
            row = self._normalize_order_row(payload, account, source="kt00007", order_date=requested_date)
            if row:
                # The request is scoped to KRX. Its ordinary day-valid orders
                # can establish a fill session, never an exact execution time.
                row["exchange"] = "KRX"
                result.append(row)
        return result

    def get_current_price(self, code: str) -> float | None:
        normalized = _normalize_code(code)
        if (
            not self.config.live_orders_enabled
            and self._market_data_client is not None
            and hasattr(self._market_data_client, "get_current_price")
        ):
            return self._market_data_client.get_current_price(normalized)
        payload, _ = self._post_api("ka10001", STOCK_INFO_PATH, {"stk_cd": normalized})
        price = _first_number(payload, "cur_prc", "current_price", "lastprice", absolute=True)
        evidence = _quote_freshness(payload, price, observed_at=self._now())
        self._record_quote_evidence(normalized, evidence)
        if evidence["status"] in STALE_QUOTE_STATUSES:
            # Not today's traded price: report no live price so every consumer
            # keeps its existing "no live quote" behavior and retries next cycle.
            return None
        return price

    def get_quote_evidence(self, code: str) -> dict[str, Any] | None:
        evidence = self._quote_evidence.get(_normalize_code(code))
        return dict(evidence) if evidence else None

    def _record_quote_evidence(self, code: str, evidence: dict[str, Any]) -> None:
        previous = self._quote_evidence.get(code)
        self._quote_evidence[code] = evidence
        session_date = str(evidence.get("observed_at") or "")[:10]
        status = str(evidence.get("status") or "")
        if status in STALE_QUOTE_STATUSES:
            event = "stale_quote_rejected"
        elif previous and previous.get("status") in STALE_QUOTE_STATUSES:
            event = "quote_recovered_after_stale"
        else:
            return
        key = (session_date, code, event if event != "stale_quote_rejected" else status)
        if key in self._quote_event_keys:
            return
        self._quote_event_keys.add(key)
        try:
            from common.debug_utils import append_runtime_event

            append_runtime_event(
                "kiwoom_rest_quote",
                event,
                {"code": code, "severity": "WARN" if event == "stale_quote_rejected" else "INFO", **evidence},
            )
        except Exception:
            pass

    def get_current_prices(self, codes: list[str]) -> dict[str, float | None]:
        normalized_codes = [_normalize_code(code) for code in codes]
        if (
            not self.config.live_orders_enabled
            and self._market_data_client is not None
            and hasattr(self._market_data_client, "get_current_prices")
        ):
            return dict(self._market_data_client.get_current_prices(normalized_codes) or {})
        return {code: self.get_current_price(code) for code in normalized_codes}

    def get_daily(self, code: str, end_yyyymmdd: str | None = None) -> Any:
        normalized = _normalize_code(code)
        if self._market_data_client is None or not hasattr(self._market_data_client, "get_daily"):
            raise NotImplementedError("daily bars require an explicit read-only market-data client delegate")
        return self._market_data_client.get_daily(normalized, end_yyyymmdd=end_yyyymmdd)

    def drain_chejan_events(self, *, limit: int = 200) -> list[dict[str, Any]]:
        if int(limit) <= 0:
            return []
        return []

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
        pilot_context: KiwoomRestPilotOrderContext | None = None,
        entry_context: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if not self.config.live_orders_enabled:
            return self._blocked_order(
                "LIVE_SUBMIT_BLOCKED",
                "Kiwoom REST live orders are disabled by configuration.",
            )

        normalized_side = _text(side).lower()
        if normalized_side not in {"buy", "sell", "cancel_buy", "cancel_sell"}:
            return self._blocked_order("REJECTED", f"Unsupported order side: {side}")
        try:
            account = _normalize_account_no(account_no)
            normalized_code = _normalize_code(code)
        except ValueError as exc:
            return self._blocked_order("REJECTED", str(exc))

        if normalized_side == "buy" and is_autotrade_entry_blocked(normalized_code):
            return self._blocked_order(
                "SYMBOL_AUTOTRADE_BLOCKED",
                "New autotrade entry is blocked by the explicit symbol exclusion policy.",
            )

        normalized_qty = _positive_int(qty)
        if normalized_qty is None:
            return self._blocked_order("REJECTED", "Order quantity must be a positive integer.")

        normalized_hoga = _text(hoga) or "00"
        order_price = _number(price)
        if order_price is None:
            return self._blocked_order("REJECTED", "Order price must be numeric.")

        if normalized_side == "buy":
            if self.config.execution_mode == "pilot" and normalized_qty != 1:
                return self._blocked_order("REJECTED", "Pilot BUY quantity must be exactly 1 share.")
            if normalized_qty > self.config.max_order_qty:
                return self._blocked_order(
                    "REJECTED",
                    f"BUY quantity exceeds {self.config.max_order_qty} shares.",
                )
            if self.config.execution_mode == "general" and normalized_hoga != "00":
                return self._blocked_order(
                    "REJECTED",
                    "General REST BUY supports limit orders only (hoga=00).",
                )
            if normalized_hoga not in {"00", "03"}:
                return self._blocked_order("REJECTED", "BUY hoga must be 00 (limit) or 03 (market).")
            if normalized_hoga == "00":
                if order_price <= 0 or not order_price.is_integer():
                    return self._blocked_order("REJECTED", "Limit BUY price must be a positive whole-won amount.")
                if normalized_qty * int(order_price) > self.config.max_buy_notional:
                    return self._blocked_order(
                        "REJECTED",
                        f"BUY notional exceeds {self.config.max_buy_notional} KRW cap.",
                    )
            elif order_price != 0:
                return self._blocked_order("REJECTED", "Market BUY price must be zero.")
            if _text(order_no):
                return self._blocked_order("REJECTED", "A new BUY must not include an original order number.")
        elif normalized_side == "sell":
            if normalized_hoga not in {"00", "03"}:
                return self._blocked_order("REJECTED", "SELL hoga must be 00 (limit) or 03 (market).")
            if normalized_hoga == "00" and (order_price <= 0 or not order_price.is_integer()):
                return self._blocked_order("REJECTED", "Limit SELL price must be a positive whole-won amount.")
            if normalized_hoga == "03" and order_price != 0:
                return self._blocked_order("REJECTED", "Market SELL price must be zero.")
            if _text(order_no):
                return self._blocked_order("REJECTED", "A new SELL must not include an original order number.")
        else:
            original_order_no = _text(order_no)
            if not original_order_no or not original_order_no.isdigit():
                return self._blocked_order("REJECTED", "Original numeric order number is required for cancellation.")
            if order_price != 0 or normalized_hoga != "00":
                return self._blocked_order("REJECTED", "Cancellation price must be zero and hoga must be 00.")

        idempotency_key = _text(rqname)
        if not idempotency_key:
            return self._blocked_order(
                "IDEMPOTENCY_KEY_REQUIRED",
                "An explicit persistent idempotency key is required in rqname.",
            )
        if self._idempotency_guard is None:
            return self._blocked_order(
                "IDEMPOTENCY_GUARD_REQUIRED",
                "A persistent idempotency reservation guard is required for live orders.",
                request_name=idempotency_key,
            )
        if pilot_context is not None and not isinstance(pilot_context, KiwoomRestPilotOrderContext):
            return self._blocked_order(
                "PILOT_CONTEXT_INVALID",
                "pilot_context must be a KiwoomRestPilotOrderContext.",
                request_name=idempotency_key,
            )
        if self._order_result_recorder is None:
            return self._blocked_order(
                "ORDER_RESULT_RECORDER_REQUIRED",
                "A persistent order result recorder is required for live orders.",
                request_name=idempotency_key,
            )
        if self._pre_submit_guard is None:
            return self._blocked_order(
                "PRE_SUBMIT_GUARD_REQUIRED",
                "A final freshness and approval guard is required for live orders.",
                request_name=idempotency_key,
            )

        intent = KiwoomRestOrderIntent(
            account_no=account,
            code=normalized_code,
            side=normalized_side,
            qty=normalized_qty,
            price=int(order_price),
            hoga=normalized_hoga,
            order_no=_text(order_no),
            idempotency_key=idempotency_key,
            pilot_context=pilot_context,
            entry_context=dict(entry_context) if entry_context else None,
        )
        if self._order_authorizer is None:
            return self._blocked_order(
                "ORDER_AUTHORIZER_REQUIRED",
                "A sealed order authorizer is required for every live order.",
                request_name=idempotency_key,
            )
        try:
            authorized_intent = self._order_authorizer(intent)
        except Exception as exc:
            return self._blocked_order(
                "ORDER_AUTHORIZER_FAILED",
                f"Order authorization failed: {_safe_error_text(exc)}",
                request_name=idempotency_key,
            )
        if authorized_intent is None:
            return self._blocked_order(
                "ORDER_NOT_AUTHORIZED",
                "The live order authorizer rejected this intent.",
                request_name=idempotency_key,
            )
        if (
            not isinstance(authorized_intent, KiwoomRestAuthorizedOrderIntent)
            or authorized_intent.intent != intent
            or not authorized_intent.authorization_id
        ):
            return self._blocked_order(
                "ORDER_AUTHORIZATION_MISMATCH",
                "The authorizer did not return this exact sealed normalized intent.",
                request_name=idempotency_key,
            )

        api_id, body = self._order_target_from_intent(authorized_intent.intent)

        reservation = {
            "idempotency_key": idempotency_key,
            "api_id": api_id,
            "path": ORDER_PATH,
            "account_no": account,
            "side": normalized_side,
            "code": normalized_code,
            "qty": normalized_qty,
            "price": int(order_price),
            "market": "KRX",
            "cash_only": True,
            "authorization_id": authorized_intent.authorization_id,
            "body": dict(body),
            "entry_context": dict(entry_context or {}),
        }
        try:
            reserved = self._idempotency_guard(idempotency_key, reservation)
        except Exception as exc:
            return self._blocked_order(
                "IDEMPOTENCY_GUARD_FAILED",
                f"Idempotency reservation failed: {_safe_error_text(exc)}",
                request_name=idempotency_key,
            )
        if reserved is not True:
            if reserved is not False:
                return self._blocked_order(
                    "IDEMPOTENCY_GUARD_FAILED",
                    "The idempotency guard did not confirm a persistent reservation.",
                    request_name=idempotency_key,
                )
            return self._blocked_order(
                "IDEMPOTENCY_KEY_CONFLICT",
                "The idempotency key has already been reserved.",
                request_name=idempotency_key,
            )

        def record_not_sent(status: str, reason: str) -> dict[str, Any]:
            # Only this pre-transport path may finish a reservation as NOT_SENT.
            # Never infer it from an exception/response after the order POST.
            result = {
                **self._blocked_order(status, reason, request_name=idempotency_key),
                "idempotency_key": idempotency_key,
                "authorization_id": authorized_intent.authorization_id,
                "api_id": api_id,
                "order_transport_started": False,
            }
            try:
                self._order_result_recorder(authorized_intent, {
                    **result, "status": "NOT_SENT", "blocked_status": status,
                })
            except Exception as exc:
                return {
                    **self._blocked_order(
                        "RECONCILIATION_REQUIRED",
                        f"Order was not sent but its reservation could not be closed: {_safe_error_text(exc)}",
                        request_name=idempotency_key,
                    ),
                    "idempotency_key": idempotency_key,
                    "authorization_id": authorized_intent.authorization_id,
                    "order_transport_started": False,
                }
            return result

        try:
            verified_token = self._ensure_token()
            account_payload, _ = self._post_api(
                "ka00001",
                ACCOUNT_PATH,
                {},
                access_token=verified_token,
            )
            verified_token = self._ensure_token()
            token_accounts = self._account_numbers_from_payload(account_payload)
        except Exception as exc:
            return record_not_sent(
                "ACCOUNT_SCOPE_CHECK_FAILED",
                f"Unable to verify the active trading token account scope: {_safe_error_text(exc)}",
            )
        if token_accounts != [account]:
            return record_not_sent(
                "ACCOUNT_SCOPE_MISMATCH",
                "The active trading token must contain exactly the requested account.",
            )

        try:
            final_guard_passed = self._pre_submit_guard(authorized_intent)
        except Exception as exc:
            return record_not_sent(
                "PRE_SUBMIT_GUARD_FAILED",
                f"Final live-order guard failed: {_safe_error_text(exc)}",
            )
        if final_guard_passed is not True:
            return record_not_sent(
                "PRE_SUBMIT_REVALIDATION_REQUIRED",
                "Live account state or approval expired before network submit; no order was sent.",
            )

        try:
            response = self._session.post(
                f"{self.config.base_url}{ORDER_PATH}",
                headers={
                    "Content-Type": "application/json;charset=UTF-8",
                    "Accept": "application/json",
                    "authorization": f"Bearer {verified_token}",
                    "api-id": api_id,
                },
                json=dict(body),
                timeout=self.config.timeout_seconds,
            )
        except Exception as exc:
            return self._reconciliation_required(
                idempotency_key,
                api_id,
                exc,
                access_token=verified_token,
            )

        try:
            payload = self._safe_json(response)
        except Exception as exc:
            return self._reconciliation_required(
                idempotency_key,
                api_id,
                exc,
                access_token=verified_token,
            )
        status_code = int(getattr(response, "status_code", 0) or 0)
        return_code = _return_code(payload.get("return_code"))
        if _is_token_invalid_response(return_code, payload.get("return_msg")):
            self._invalidate_token(verified_token)
        response_message = _safe_error_text(
            payload.get("return_msg") or "request failed",
            self.config.app_key,
            self.config.app_secret,
            verified_token,
        )
        def record_rejection() -> dict[str, Any]:
            # A contradictory order number must not release the reservation.
            if _text(payload.get("ord_no")) or _text(payload.get("order_no")):
                return self._reconciliation_required(
                    idempotency_key, api_id,
                    RuntimeError("rejection response contains an order number"),
                    access_token=verified_token,
                )
            result = {
                **self._blocked_order(
                    "REJECTED", response_message, request_name=idempotency_key,
                    ret_code=return_code,
                ),
                "idempotency_key": idempotency_key,
                "authorization_id": authorized_intent.authorization_id,
                "api_id": api_id,
                "http_status": status_code,
            }
            try:
                self._order_result_recorder(authorized_intent, dict(result))
            except Exception as exc:
                return self._reconciliation_required(
                    idempotency_key, api_id,
                    RuntimeError(f"rejected order result could not be persisted: {_safe_error_text(exc)}"),
                    access_token=verified_token,
                )
            return result

        if 400 <= status_code < 500:
            if status_code != 408 and return_code is not None and return_code != 0:
                return record_rejection()
            return self._reconciliation_required(
                idempotency_key,
                api_id,
                RuntimeError(f"ambiguous HTTP status {status_code}: {response_message}"),
                access_token=verified_token,
            )
        if not 200 <= status_code < 300:
            return self._reconciliation_required(
                idempotency_key,
                api_id,
                RuntimeError(f"ambiguous HTTP status {status_code}: {response_message}"),
                access_token=verified_token,
            )
        if return_code is None:
            return self._reconciliation_required(
                idempotency_key,
                api_id,
                RuntimeError("Kiwoom order response is missing a valid return_code"),
                access_token=verified_token,
            )
        if return_code != 0:
            return record_rejection()

        raw_order_number = payload.get("ord_no")
        order_number = raw_order_number.strip() if isinstance(raw_order_number, str) else ""
        if (
            not order_number
            or not order_number.isdigit()
            or len(order_number) > 20
            or int(order_number) <= 0
        ):
            return self._reconciliation_required(
                idempotency_key,
                api_id,
                RuntimeError("Kiwoom accepted the request without a valid numeric ord_no"),
                access_token=verified_token,
            )
        result = {
            "accepted": True,
            "submitted": True,
            "status": "SUBMITTED",
            "ord_no": order_number,
            "order_no": order_number,
            "request_name": order_number,
            "request_id": idempotency_key,
            "idempotency_key": idempotency_key,
            "authorization_id": authorized_intent.authorization_id,
            "ret_code": return_code,
            "reason": _safe_error_text(
                payload.get("return_msg") or "Kiwoom REST order submitted.",
                self.config.app_key,
                self.config.app_secret,
                verified_token,
            ),
            "api_id": api_id,
            "dmst_stex_tp": _text(payload.get("dmst_stex_tp")) or "KRX",
        }
        try:
            self._order_result_recorder(authorized_intent, dict(result))
        except Exception as exc:
            return {
                **self._reconciliation_required(
                    idempotency_key,
                    api_id,
                    RuntimeError(f"accepted order result could not be persisted: {_safe_error_text(exc)}"),
                    access_token=verified_token,
                ),
                "ord_no": order_number,
                "order_no": order_number,
                "authorization_id": authorized_intent.authorization_id,
            }
        return result

    def _ensure_token(self) -> str:
        with self._auth_lock:
            if self.token_is_valid():
                assert self._token is not None
                return self._token
            self._token = None
            self._token_expires_at = None
            try:
                response = self._session.post(
                    f"{self.config.base_url}/oauth2/token",
                    headers={"Content-Type": "application/json;charset=UTF-8"},
                    json={
                        "grant_type": "client_credentials",
                        "appkey": self.config.app_key,
                        "secretkey": self.config.app_secret,
                    },
                    timeout=self.config.timeout_seconds,
                )
            except Exception as exc:
                raise KiwoomRestExecutionAuthenticationError(
                    "Kiwoom REST trading token request failed: "
                    f"{_safe_error_text(exc, self.config.app_key, self.config.app_secret)}"
                ) from None
            payload = self._safe_json(response)
            status_code = int(getattr(response, "status_code", 0) or 0)
            return_code = _return_code(payload.get("return_code"))
            if status_code >= 400 or return_code != 0:
                message = _safe_error_text(
                    payload.get("return_msg") or "token issuance failed",
                    self.config.app_key,
                    self.config.app_secret,
                )
                raise KiwoomRestExecutionAuthenticationError(
                    f"Kiwoom REST trading token issuance failed (status={status_code}, "
                    f"return_code={return_code}): {message}"
                )
            token = _text(payload.get("token"))
            expires_text = _text(payload.get("expires_dt"))
            if not token or not expires_text:
                raise KiwoomRestExecutionAuthenticationError(
                    "Kiwoom REST trading token response is missing token or expires_dt"
                )
            try:
                expires_at = datetime.strptime(expires_text, "%Y%m%d%H%M%S").replace(tzinfo=KST)
            except ValueError as exc:
                raise KiwoomRestExecutionAuthenticationError(
                    "Kiwoom REST trading token expiry has an invalid format"
                ) from exc
            self._token = token
            self._token_expires_at = expires_at
            return token

    def _post_api(
        self,
        api_id: str,
        path: str,
        body: Mapping[str, Any],
        *,
        cont_yn: str | None = None,
        next_key: str | None = None,
        access_token: str | None = None,
        _auth_retry_allowed: bool = True,
    ) -> tuple[dict[str, Any], dict[str, str]]:
        if (str(api_id), str(path)) not in READ_API_TARGETS:
            raise KiwoomRestExecutionError(
                f"Kiwoom REST target is not in the execution read allowlist: {api_id} {path}"
            )
        token = _text(access_token) or self._ensure_token()
        headers = {
            "Content-Type": "application/json;charset=UTF-8",
            "Accept": "application/json",
            "authorization": f"Bearer {token}",
            "api-id": str(api_id),
        }
        if cont_yn is not None:
            headers["cont-yn"] = str(cont_yn)
        if next_key is not None:
            headers["next-key"] = str(next_key)
        response = self._session.post(
            f"{self.config.base_url}{path}",
            headers=headers,
            json=dict(body),
            timeout=self.config.timeout_seconds,
        )
        payload = self._safe_json(response)
        status_code = int(getattr(response, "status_code", 0) or 0)
        response_headers = {
            str(key): str(value)
            for key, value in dict(getattr(response, "headers", {}) or {}).items()
        }
        return_code = _return_code(payload.get("return_code"))
        if _is_token_invalid_response(return_code, payload.get("return_msg")):
            self._invalidate_token(token)
            if _auth_retry_allowed:
                return self._post_api(
                    api_id,
                    path,
                    body,
                    cont_yn=cont_yn,
                    next_key=next_key,
                    access_token=None,
                    _auth_retry_allowed=False,
                )
            message = _safe_error_text(
                payload.get("return_msg") or "trading token is invalid",
                self.config.app_key,
                self.config.app_secret,
                token,
            )
            raise KiwoomRestExecutionApiError(return_code, message)
        if status_code >= 400:
            message = _safe_error_text(
                payload.get("return_msg") or "request failed",
                self.config.app_key,
                self.config.app_secret,
                token,
            )
            raise KiwoomRestExecutionHttpError(
                status_code,
                f"Kiwoom REST HTTP request failed (status={status_code}, api_id={api_id}): {message}",
            )
        if return_code is None:
            raise KiwoomRestExecutionApiError(-1, "Kiwoom REST response is missing return_code")
        if return_code != 0:
            message = _safe_error_text(
                payload.get("return_msg") or "request failed",
                self.config.app_key,
                self.config.app_secret,
                token,
            )
            raise KiwoomRestExecutionApiError(return_code, message)
        return payload, response_headers

    def _collect_list(
        self,
        api_id: str,
        path: str,
        body: Mapping[str, Any],
        list_key: str,
        *,
        max_pages: int = 20,
    ) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        cont_yn: str | None = None
        next_key: str | None = None
        for _ in range(max_pages):
            payload, headers = self._post_api(
                api_id,
                path,
                body,
                cont_yn=cont_yn,
                next_key=next_key,
            )
            if list_key not in payload:
                raise KiwoomRestExecutionError(f"{api_id} response is missing required field {list_key}")
            records = payload.get(list_key)
            if not isinstance(records, list):
                raise KiwoomRestExecutionError(f"{api_id} response field {list_key} must be a list")
            if any(not isinstance(record, Mapping) for record in records):
                raise KiwoomRestExecutionError(f"{api_id} response field {list_key} contains an invalid row")
            rows.extend(dict(record) for record in records)
            response_cont = _header(headers, "cont-yn")
            response_next = _header(headers, "next-key")
            if response_cont != "Y" or not response_next:
                return rows
            cont_yn = "Y"
            next_key = response_next
        raise KiwoomRestExecutionError(f"{api_id} continuation exceeded max_pages={max_pages}")

    def _safe_json(self, response: Any) -> dict[str, Any]:
        try:
            payload = response.json()
        except Exception as exc:
            headers = getattr(response, "headers", {}) or {}
            content_type = str(
                headers.get("Content-Type")
                if hasattr(headers, "get")
                else ""
            )[:80]
            body = getattr(response, "content", b"") or b""
            raise KiwoomRestExecutionHttpError(
                int(getattr(response, "status_code", 0) or 0),
                "Kiwoom REST response was not valid JSON "
                f"(status={getattr(response, 'status_code', 'unknown')} "
                f"content_type={content_type or 'unknown'} bytes={len(body)})",
            ) from exc
        if not isinstance(payload, dict):
            raise KiwoomRestExecutionHttpError(
                int(getattr(response, "status_code", 0) or 0),
                "Kiwoom REST response JSON must be an object",
            )
        return payload

    def _krw_cash_row(self, payload: Mapping[str, Any]) -> Mapping[str, Any]:
        rows = payload.get("stk_entr_prst") or []
        if not isinstance(rows, list):
            return {}
        for row in rows:
            if not isinstance(row, Mapping):
                continue
            currency = _text(row.get("crnc_cd")).upper()
            if currency in {"KRW", "KRW000", "410"}:
                return row
        return {}

    def _first_available_number(
        self,
        primary: Mapping[str, Any],
        secondary: Mapping[str, Any],
        *keys: str,
    ) -> float | None:
        value = _first_number(primary, *keys)
        if value is not None:
            return value
        return _first_number(secondary, *keys)

    def _normalize_order_row(
        self,
        raw: Mapping[str, Any],
        account_no: str,
        *,
        source: str,
        order_date: str | None = None,
    ) -> dict[str, Any] | None:
        try:
            code = _normalize_code(raw.get("stk_cd"))
        except ValueError as exc:
            raise KiwoomRestExecutionError(f"{source} returned an invalid order code") from exc
        order_no = _text(raw.get("ord_no"))
        if not order_no or not order_no.isdigit() or len(order_no) > 20:
            raise KiwoomRestExecutionError(f"{source} returned an invalid order number")
        order_qty = _strict_nonnegative_int(raw.get("ord_qty"))
        if order_qty is None:
            raise KiwoomRestExecutionError(f"{source} returned an invalid order quantity")
        remaining_qty = _strict_nonnegative_int(
            raw.get("oso_qty")
            if "oso_qty" in raw
            else raw.get("osop_qty")
        )
        if remaining_qty is None:
            raise KiwoomRestExecutionError(f"{source} returned an invalid remaining quantity")
        if remaining_qty > order_qty:
            raise KiwoomRestExecutionError(f"{source} remaining quantity exceeds the order quantity")
        fill_qty_raw = raw.get("cntr_qty")
        if fill_qty_raw is None and source != "ka10076":
            fill_qty = 0
        else:
            fill_qty = _strict_nonnegative_int(fill_qty_raw)
            if fill_qty is None:
                raise KiwoomRestExecutionError(f"{source} returned an invalid fill quantity")
        if fill_qty > order_qty:
            raise KiwoomRestExecutionError(
                f"{source} fill quantity exceeds the order quantity"
            )
        action = _normalize_action(raw.get("io_tp_nm"), raw.get("sell_tp"))
        if action not in {"buy", "sell"}:
            raise KiwoomRestExecutionError(f"{source} returned an unknown order side")
        filled_qty_total = (
            fill_qty
            if source in {"ka10076", "kt00007"}
            else max(order_qty - remaining_qty, 0)
        )
        status = _text(raw.get("ord_stt") or raw.get("status"))
        row = {
            "source": source,
            "account_no": _text(raw.get("acnt_no")) or account_no,
            "order_no": order_no,
            "original_order_no": _text(raw.get("orig_ord_no")),
            "code": code,
            "name": _text(raw.get("stk_nm")) or code,
            "action": action,
            "status": status,
            "order_status": status,
            "order_qty": order_qty,
            "remaining_qty": remaining_qty,
            "filled_qty_total": filled_qty_total,
            "submitted_price": _first_number(raw, "ord_pric", "ord_uv", absolute=True),
            "fill_price": _first_number(raw, "cntr_pric", "unit_cntr_pric", absolute=True),
            "last_fill_qty": fill_qty,
            "order_time": _text(raw.get("ord_tm") or raw.get("tm")),
        }
        if order_date:
            row["order_date"] = order_date
        return row

    def _regular_order_body(
        self,
        code: str,
        qty: int,
        price: int,
        trade_type: str,
    ) -> dict[str, str]:
        return {
            "dmst_stex_tp": "KRX",
            "stk_cd": code,
            "ord_qty": str(qty),
            "ord_uv": "" if trade_type == "3" else str(price),
            "trde_tp": trade_type,
            "cond_uv": "",
        }

    def _order_target_from_intent(
        self,
        intent: KiwoomRestOrderIntent,
    ) -> tuple[str, dict[str, str]]:
        if intent.side == "buy":
            trade_type = "3" if intent.hoga == "03" else "0"
            return "kt10000", self._regular_order_body(intent.code, intent.qty, intent.price, trade_type)
        if intent.side == "sell":
            trade_type = "0" if intent.hoga == "00" else "3"
            return "kt10001", self._regular_order_body(intent.code, intent.qty, intent.price, trade_type)
        return "kt10003", {
            "dmst_stex_tp": "KRX",
            "orig_ord_no": intent.order_no,
            "stk_cd": intent.code,
            "cncl_qty": str(intent.qty),
        }

    def _blocked_order(
        self,
        status: str,
        reason: str,
        *,
        request_name: str = "",
        ret_code: int | None = None,
    ) -> dict[str, Any]:
        return {
            "accepted": False,
            "submitted": False,
            "status": status,
            "ord_no": "",
            "order_no": "",
            "request_name": request_name,
            "request_id": request_name,
            "ret_code": ret_code,
            "reason": _safe_error_text(
                reason,
                self.config.app_key,
                self.config.app_secret,
                self._token or "",
            ),
        }

    def _reconciliation_required(
        self,
        request_name: str,
        api_id: str,
        error: BaseException,
        *,
        access_token: str = "",
    ) -> dict[str, Any]:
        return {
            "accepted": False,
            "submitted": True,
            "status": "RECONCILIATION_REQUIRED",
            "ord_no": "",
            "order_no": "",
            "request_name": request_name,
            "request_id": request_name,
            "ret_code": None,
            "reason": (
                "Kiwoom REST order outcome is ambiguous; do not resend. "
                "Reconcile open orders and recent fills first: "
                f"{_safe_error_text(error, self.config.app_key, self.config.app_secret, access_token, self._token or '')}"
            ),
            "api_id": api_id,
        }


__all__ = [
    "IdempotencyGuard",
    "KST",
    "LIVE_REST_BASE_URL",
    "KiwoomRestAuthorizedOrderIntent",
    "KiwoomRestExecutionAdapter",
    "KiwoomRestExecutionApiError",
    "KiwoomRestExecutionAuthenticationError",
    "KiwoomRestExecutionConfig",
    "KiwoomRestExecutionError",
    "KiwoomRestExecutionHttpError",
    "KiwoomRestOrderIntent",
    "KiwoomRestPilotOrderContext",
    "OrderAuthorizer",
    "OrderResultRecorder",
    "PreSubmitGuard",
]
