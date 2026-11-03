from __future__ import annotations

import json
import os
import threading
import time
import urllib.error
import urllib.request
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Iterator, Mapping
from urllib.parse import unquote, urlsplit

import pandas as pd
import requests


KST = timezone(timedelta(hours=9))
AUTH_RETRY_RETURN_CODES = frozenset({8005, 8031, 8103})
RATE_LIMIT_RETURN_CODES = frozenset({1700})
READ_ONLY_API_TARGETS: dict[str, str] = {
    "ka10001": "/api/dostk/stkinfo",
    "ka10099": "/api/dostk/stkinfo",
    "ka10081": "/api/dostk/chart",
    "ka10059": "/api/dostk/stkinfo",
    "ka10008": "/api/dostk/frgnistt",
    "ka10014": "/api/dostk/shsa",
    "ka10015": "/api/dostk/stkinfo",
    "ka20068": "/api/dostk/slb",
    "ka90012": "/api/dostk/slb",
}
OFFICIAL_REST_HOSTS = frozenset({"api.kiwoom.com", "mockapi.kiwoom.com"})


class KiwoomRestError(RuntimeError):
    """Base error for the read-only Kiwoom REST market-data path."""


class KiwoomRestAuthenticationError(KiwoomRestError):
    pass


class KiwoomRestProtocolRedirectError(KiwoomRestAuthenticationError):
    classification = "oauth_protocol_redirect"

    def __init__(
        self,
        *,
        status_code: int,
        location_scheme: str,
        location_host: str,
        location_path: str,
        attempts: int,
    ) -> None:
        self.status_code = int(status_code)
        self.location_scheme = str(location_scheme)
        self.location_host = str(location_host)
        self.location_path = str(location_path)
        self.attempts = int(attempts)
        super().__init__(
            "Kiwoom REST OAuth protocol failure "
            f"(classification={self.classification} status={self.status_code} "
            f"location_scheme={self.location_scheme} "
            f"location_host={self.location_host} "
            f"location_path={self.location_path} attempts={self.attempts})"
        )


class KiwoomRestHttpError(KiwoomRestError):
    pass


class KiwoomRestNetworkError(KiwoomRestHttpError):
    pass


class KiwoomRestApiError(KiwoomRestError):
    def __init__(self, return_code: int, return_msg: str) -> None:
        super().__init__(f"Kiwoom REST error ({return_code}): {return_msg}")
        self.return_code = return_code
        self.return_msg = return_msg


class KiwoomRestReadOnlyViolation(KiwoomRestError):
    pass


def _truthy(value: Any) -> bool:
    return str(value or "").strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class KiwoomRestConfig:
    base_url: str
    app_key: str = field(repr=False)
    app_secret: str = field(repr=False)
    requests_per_second: float = 4.0
    timeout_seconds: float = 30.0
    max_retries: int = 3
    live_orders_enabled: bool = False

    def __post_init__(self) -> None:
        normalized_base_url = str(self.base_url or "").strip().rstrip("/")
        try:
            parsed_base_url = urlsplit(normalized_base_url)
            port = parsed_base_url.port
        except ValueError as exc:
            raise ValueError("KIWOOM_REST_BASE_URL is invalid") from exc
        if (
            parsed_base_url.scheme != "https"
            or parsed_base_url.hostname not in OFFICIAL_REST_HOSTS
            or port not in (None, 443)
            or parsed_base_url.username is not None
            or parsed_base_url.password is not None
            or parsed_base_url.path not in {"", "/"}
            or parsed_base_url.query
            or parsed_base_url.fragment
        ):
            raise ValueError("KIWOOM_REST_BASE_URL must be an official Kiwoom HTTPS origin")
        if not str(self.app_key or "").strip() or not str(self.app_secret or "").strip():
            raise ValueError("Kiwoom REST App Key and App Secret are required")
        if not 0.1 <= float(self.requests_per_second) <= 5.0:
            raise ValueError("KIWOOM_REST_REQUESTS_PER_SECOND must be between 0.1 and 5")
        if float(self.timeout_seconds) <= 0:
            raise ValueError("timeout_seconds must be positive")
        if int(self.max_retries) < 0:
            raise ValueError("max_retries must be zero or positive")
        if self.live_orders_enabled:
            raise KiwoomRestReadOnlyViolation("REST order access is disabled in the market-data client")
        object.__setattr__(self, "base_url", normalized_base_url)
        object.__setattr__(self, "app_key", str(self.app_key).strip())
        object.__setattr__(self, "app_secret", str(self.app_secret).strip())

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> "KiwoomRestConfig":
        env = environ if environ is not None else os.environ
        return cls(
            base_url=str(env.get("KIWOOM_REST_BASE_URL") or "https://api.kiwoom.com"),
            app_key=str(env.get("KIWOOM_REST_APP_KEY") or ""),
            app_secret=str(env.get("KIWOOM_REST_APP_SECRET") or ""),
            requests_per_second=float(str(env.get("KIWOOM_REST_REQUESTS_PER_SECOND") or "4")),
            timeout_seconds=float(str(env.get("KIWOOM_REST_TIMEOUT_SECONDS") or "30")),
            max_retries=int(str(env.get("KIWOOM_REST_MAX_RETRIES") or "3")),
            live_orders_enabled=_truthy(env.get("KIWOOM_REST_LIVE_ORDERS")),
        )


@dataclass(frozen=True)
class KiwoomRestResponse:
    body: dict[str, Any]
    headers: dict[str, str]
    cont_yn: str | None
    next_key: str | None

    @property
    def has_next(self) -> bool:
        return self.cont_yn == "Y" and bool(self.next_key)


class _UrllibResponse:
    def __init__(self, status_code: int, headers: Mapping[str, str], body: bytes) -> None:
        self.status_code = int(status_code)
        self.headers = dict(headers)
        self._body = body

    @property
    def content(self) -> bytes:
        """Expose the raw body for sanitized protocol diagnostics."""
        return self._body

    def json(self) -> dict[str, Any]:
        payload = json.loads(self._body.decode("utf-8-sig"))
        if not isinstance(payload, dict):
            raise ValueError("response JSON must be an object")
        return payload


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: Any,
        code: int,
        msg: str,
        headers: Mapping[str, str],
        newurl: str,
    ) -> None:
        return None


class _RequestsSession:
    def __init__(self) -> None:
        self._session = requests.Session()

    def request(self, *, allow_redirects: bool = False, **kwargs: Any) -> requests.Response:
        if allow_redirects:
            raise KiwoomRestHttpError("Kiwoom REST redirects must remain disabled")
        try:
            return self._session.request(allow_redirects=False, **kwargs)
        except requests.exceptions.RequestException:
            # Requests exceptions may retain credential-bearing request details.
            raise KiwoomRestNetworkError("Kiwoom REST network request failed") from None


class _UrllibSession:
    def request(
        self,
        *,
        method: str,
        url: str,
        headers: Mapping[str, str],
        json: Mapping[str, Any],
        timeout: float,
        allow_redirects: bool = False,
    ) -> _UrllibResponse:
        if allow_redirects:
            raise KiwoomRestHttpError("Kiwoom REST redirects must remain disabled")
        encoded = json_module_dumps(json).encode("utf-8")
        request = urllib.request.Request(url=url, data=encoded, headers=dict(headers), method=method)
        opener = urllib.request.build_opener(_NoRedirectHandler())
        try:
            with opener.open(request, timeout=timeout) as response:
                return _UrllibResponse(response.status, response.headers, response.read())
        except urllib.error.HTTPError as exc:
            return _UrllibResponse(exc.code, exc.headers or {}, exc.read())
        except urllib.error.URLError as exc:
            raise KiwoomRestNetworkError(f"Kiwoom REST network request failed: {exc.reason}") from exc


def json_module_dumps(payload: Mapping[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


def _normalize_return_code(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    text = str(value).strip()
    if not text or not text.lstrip("-").isdigit():
        return None
    return int(text)


def _header(headers: Mapping[str, Any], name: str) -> str | None:
    target = name.lower()
    for key, value in headers.items():
        if str(key).lower() == target:
            text = str(value or "").strip()
            return text or None
    return None


def _redirect_location_parts(value: Any) -> tuple[str, str, str]:
    raw_location = str(value or "").strip()
    if not raw_location:
        return "unknown", "unknown", "unknown"
    try:
        parsed = urlsplit(raw_location)
        scheme = str(parsed.scheme or "relative").lower()
        host = str(parsed.hostname or "relative").lower()
        path = unquote(parsed.path or "/")
    except (UnicodeError, ValueError):
        return "invalid", "invalid", "invalid"
    return scheme[:16], host[:253], path[:300]


class KiwoomRestTransport:
    """OAuth, rate limiting, retry, and continuation for verified read-only TRs."""

    def __init__(
        self,
        config: KiwoomRestConfig,
        *,
        session: Any | None = None,
        sleeper: Callable[[float], None] = time.sleep,
        monotonic: Callable[[], float] = time.monotonic,
        now: Callable[[], datetime] | None = None,
    ) -> None:
        self.config = config
        self._session = session if session is not None else _RequestsSession()
        self._sleeper = sleeper
        self._monotonic = monotonic
        self._now = now or (lambda: datetime.now(KST))
        self._token: str | None = None
        self._token_expires_at: datetime | None = None
        self._auth_lock = threading.Lock()
        self._rate_lock = threading.Lock()
        self._retry_lock = threading.Lock()
        self._last_request_at = 0.0
        self._retry_total = 0
        self._retry_by_api: dict[str, int] = {}

    def __repr__(self) -> str:
        return (
            f"{self.__class__.__name__}(base_url={self.config.base_url!r}, "
            f"requests_per_second={self.config.requests_per_second!r}, read_only=True)"
        )

    def token_is_valid(self) -> bool:
        if not self._token or self._token_expires_at is None:
            return False
        return self._now() + timedelta(minutes=10) < self._token_expires_at

    def ensure_token(self, *, force_refresh: bool = False) -> str:
        with self._auth_lock:
            if not force_refresh and self.token_is_valid():
                assert self._token is not None
                return self._token
            self._token = None
            self._token_expires_at = None
            response = None
            payload: dict[str, Any] = {}
            redirect_confirmations = 0
            for attempt in range(self.config.max_retries + 1):
                try:
                    response = self._session.request(
                        method="POST",
                        url=f"{self.config.base_url}/oauth2/token",
                        headers={"Content-Type": "application/json;charset=UTF-8"},
                        json={
                            "grant_type": "client_credentials",
                            "appkey": self.config.app_key,
                            "secretkey": self.config.app_secret,
                        },
                        timeout=self.config.timeout_seconds,
                        allow_redirects=False,
                    )
                except KiwoomRestNetworkError as exc:
                    if attempt >= self.config.max_retries:
                        raise KiwoomRestAuthenticationError(
                            "Kiwoom REST token network request failed after retries"
                        ) from exc
                    self._record_retry("oauth2")
                    self._sleeper(self._retry_delay({}, attempt))
                    continue
                try:
                    response_status = int(getattr(response, "status_code", 0) or 0)
                except (TypeError, ValueError):
                    response_status = 0
                if 300 <= response_status < 400:
                    if redirect_confirmations < 1 and attempt < self.config.max_retries:
                        redirect_confirmations += 1
                        self._record_retry("oauth2")
                        self._sleeper(self._retry_delay(response.headers, attempt))
                        continue
                    location_scheme, location_host, location_path = _redirect_location_parts(
                        _header(getattr(response, "headers", {}) or {}, "Location")
                    )
                    raise KiwoomRestProtocolRedirectError(
                        status_code=response_status,
                        location_scheme=self._safe_message(location_scheme),
                        location_host=self._safe_message(location_host),
                        location_path=self._safe_message(location_path),
                        attempts=attempt + 1,
                    )
                try:
                    payload = self._safe_json(response)
                except KiwoomRestHttpError as exc:
                    try:
                        malformed_status = int(
                            getattr(response, "status_code", 0) or 0
                        )
                    except (TypeError, ValueError):
                        malformed_status = 0
                    retryable_malformed_response = (
                        malformed_status < 400
                        or malformed_status == 429
                        or malformed_status >= 500
                    )
                    if (
                        retryable_malformed_response
                        and attempt < self.config.max_retries
                    ):
                        self._record_retry("oauth2")
                        self._sleeper(
                            self._retry_delay(response.headers, attempt)
                        )
                        continue
                    raise KiwoomRestAuthenticationError(
                        "Kiwoom REST token response was not valid JSON "
                        f"after {attempt + 1} attempt(s): {exc}"
                    ) from exc
                code = _normalize_return_code(payload.get("return_code"))
                if response.status_code not in {429} and response.status_code < 500 and code not in RATE_LIMIT_RETURN_CODES:
                    break
                if attempt >= self.config.max_retries:
                    break
                self._record_retry("oauth2")
                self._sleeper(self._retry_delay(response.headers, attempt))
            assert response is not None
            code = _normalize_return_code(payload.get("return_code"))
            if response.status_code >= 400 or code not in (None, 0):
                message = self._safe_message(payload.get("return_msg") or "token issuance failed")
                raise KiwoomRestAuthenticationError(
                    f"Kiwoom REST token issuance failed (status={response.status_code}, return_code={code}): {message}"
                )
            token = str(payload.get("token") or "").strip()
            expires_text = str(payload.get("expires_dt") or "").strip()
            if not token or not expires_text:
                raise KiwoomRestAuthenticationError("Kiwoom REST token response is missing token or expires_dt")
            try:
                expires_at = datetime.strptime(expires_text, "%Y%m%d%H%M%S").replace(tzinfo=KST)
            except ValueError as exc:
                raise KiwoomRestAuthenticationError("Kiwoom REST token expiry has an invalid format") from exc
            self._token = token
            self._token_expires_at = expires_at
            return token

    def request(
        self,
        api_id: str,
        path: str,
        body: Mapping[str, Any],
        *,
        cont_yn: str | None = None,
        next_key: str | None = None,
        timeout_seconds: float | None = None,
        max_retries: int | None = None,
    ) -> KiwoomRestResponse:
        self._assert_read_only_target(api_id, path)
        effective_timeout = (
            float(self.config.timeout_seconds)
            if timeout_seconds is None
            else max(0.1, float(timeout_seconds))
        )
        effective_max_retries = (
            int(self.config.max_retries)
            if max_retries is None
            else max(0, int(max_retries))
        )
        auth_retried = False
        force_token_refresh = False
        retry_count = 0
        while True:
            token = self.ensure_token(force_refresh=force_token_refresh)
            force_token_refresh = False
            headers = {
                "Content-Type": "application/json;charset=UTF-8",
                "Accept": "application/json",
                "api-id": api_id,
                "authorization": f"Bearer {token}",
            }
            if cont_yn is not None:
                headers["cont-yn"] = cont_yn
            if next_key is not None:
                headers["next-key"] = next_key
            self._wait_for_rate_limit()
            try:
                response = self._session.request(
                    method="POST",
                    url=f"{self.config.base_url}{path}",
                    headers=headers,
                    json=dict(body),
                    timeout=effective_timeout,
                    allow_redirects=False,
                )
            except KiwoomRestNetworkError:
                if retry_count >= effective_max_retries:
                    raise
                self._record_retry(api_id)
                self._sleeper(self._retry_delay({}, retry_count))
                retry_count += 1
                continue
            payload = self._safe_json(response)
            return_code = _normalize_return_code(payload.get("return_code"))
            if (response.status_code == 401 or return_code in AUTH_RETRY_RETURN_CODES) and not auth_retried:
                auth_retried = True
                force_token_refresh = True
                self._record_retry(api_id)
                continue
            retryable = response.status_code == 429 or response.status_code >= 500 or return_code in RATE_LIMIT_RETURN_CODES
            if retryable and retry_count < effective_max_retries:
                self._record_retry(api_id)
                self._sleeper(self._retry_delay(response.headers, retry_count))
                retry_count += 1
                continue
            if response.status_code >= 400:
                message = self._safe_message(payload.get("return_msg") or "request failed")
                raise KiwoomRestHttpError(
                    f"Kiwoom REST HTTP request failed (status={response.status_code}, api_id={api_id}): {message}"
                )
            if return_code not in (None, 0):
                raise KiwoomRestApiError(return_code, self._safe_message(payload.get("return_msg") or "request failed"))
            response_headers = {str(key): str(value) for key, value in dict(response.headers).items()}
            return KiwoomRestResponse(
                body=payload,
                headers=response_headers,
                cont_yn=_header(response_headers, "cont-yn"),
                next_key=_header(response_headers, "next-key"),
            )

    def _record_retry(self, api_id: str) -> None:
        key = str(api_id or "unknown")
        with self._retry_lock:
            self._retry_total += 1
            self._retry_by_api[key] = self._retry_by_api.get(key, 0) + 1

    def retry_metrics(self) -> dict[str, Any]:
        with self._retry_lock:
            return {"total": self._retry_total, "by_api": dict(self._retry_by_api)}

    def iter_pages(
        self,
        api_id: str,
        path: str,
        body: Mapping[str, Any],
        *,
        max_pages: int = 10,
        page_delay_seconds: float = 0.0,
    ) -> Iterator[KiwoomRestResponse]:
        if max_pages <= 0:
            raise ValueError("max_pages must be positive")
        cont_yn: str | None = None
        next_key: str | None = None
        for page_index in range(max_pages):
            response = self.request(api_id, path, body, cont_yn=cont_yn, next_key=next_key)
            yield response
            if not response.has_next:
                return
            cont_yn = response.cont_yn or "Y"
            next_key = response.next_key
            if page_delay_seconds > 0 and page_index + 1 < max_pages:
                self._sleeper(page_delay_seconds)
        raise KiwoomRestApiError(-1, f"continuation exceeded max_pages={max_pages} for {api_id}")

    def collect_list(
        self,
        api_id: str,
        path: str,
        body: Mapping[str, Any],
        list_key: str,
        *,
        max_pages: int = 10,
        stop_after_rows: int | None = None,
        require_list_key: bool = False,
    ) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for response in self.iter_pages(api_id, path, body, max_pages=max_pages):
            if require_list_key and list_key not in response.body:
                raise KiwoomRestApiError(-1, f"{api_id} response is missing field {list_key}")
            records = response.body.get(list_key)
            if not require_list_key:
                records = records or []
            if not isinstance(records, list):
                raise KiwoomRestApiError(-1, f"{api_id} response field {list_key} must be a list")
            if require_list_key and any(not isinstance(record, dict) for record in records):
                raise KiwoomRestApiError(-1, f"{api_id} response field {list_key} contains invalid rows")
            rows.extend(record for record in records if isinstance(record, dict))
            if stop_after_rows is not None and len(rows) >= stop_after_rows:
                break
        return rows

    def _assert_read_only_target(self, api_id: str, path: str) -> None:
        expected_path = READ_ONLY_API_TARGETS.get(str(api_id))
        if expected_path is None or expected_path != str(path):
            raise KiwoomRestReadOnlyViolation(f"Kiwoom REST TR is not in the read-only allowlist: {api_id} {path}")

    def _wait_for_rate_limit(self) -> None:
        interval = 1.0 / float(self.config.requests_per_second)
        with self._rate_lock:
            now = self._monotonic()
            wait_seconds = max(0.0, self._last_request_at + interval - now)
            if wait_seconds > 0:
                self._sleeper(wait_seconds)
                now += wait_seconds
            self._last_request_at = now

    def _retry_delay(self, headers: Mapping[str, Any], attempt: int) -> float:
        retry_after = _header(headers, "Retry-After")
        if retry_after is not None:
            try:
                return max(0.0, min(60.0, float(retry_after)))
            except ValueError:
                pass
        return min(30.0, 0.5 * (2**attempt))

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
            raise KiwoomRestHttpError(
                "Kiwoom REST response was not valid JSON "
                f"(status={getattr(response, 'status_code', 'unknown')} "
                f"content_type={content_type or 'unknown'} bytes={len(body)})"
            ) from exc
        if not isinstance(payload, dict):
            raise KiwoomRestHttpError("Kiwoom REST response JSON must be an object")
        return payload

    def _safe_message(self, value: Any) -> str:
        text = str(value or "").strip()[:500]
        for secret in (self.config.app_key, self.config.app_secret, self._token or ""):
            if secret:
                text = text.replace(secret, "[redacted]")
        return text


def _numeric(value: Any, *, absolute: bool = False) -> float | None:
    text = str(value or "").strip().replace(",", "").replace(" ", "")
    if not text:
        return None
    try:
        result = float(text)
    except ValueError:
        return None
    return abs(result) if absolute else result


_DAILY_REVISION_FIELDS = ("open", "high", "low", "close", "volume")


def _daily_now() -> datetime:
    return datetime.now(KST)


def _drop_unfinished_no_trade_rows(frame: pd.DataFrame | None) -> pd.DataFrame | None:
    """Remove zero-volume rows dated after the latest completed KRX session.

    Before the open, ka10081 can return a placeholder row for today (volume 0,
    OHLC equal to the prior close), observed for delisting/halted symbols on
    November 2. Such a row is not a completed bar: it would define a false
    market date for every consumer and make the cache look current, so the
    real bar is never fetched. Intraday rows with actual volume are kept.
    """
    if frame is None or frame.empty or "date" not in frame.columns or "volume" not in frame.columns:
        return frame
    from scripts.market_data_lifecycle import latest_completed_session_date

    latest = latest_completed_session_date(_daily_now())
    volume = pd.to_numeric(frame["volume"], errors="coerce").fillna(0.0)
    placeholder = (frame["date"].astype(str).str.strip() > latest) & (volume <= 0)
    if not bool(placeholder.any()):
        return frame
    attrs = dict(frame.attrs)
    kept = frame.loc[~placeholder].reset_index(drop=True)
    kept.attrs.update(attrs)
    return kept


def _daily_bar_revisions(cached: pd.DataFrame, fresh: pd.DataFrame) -> list[dict[str, Any]]:
    """Stored dates whose OHLCV the provider now reports differently."""
    fields = [name for name in _DAILY_REVISION_FIELDS if name in cached.columns and name in fresh.columns]
    if "date" not in cached.columns or "date" not in fresh.columns or not fields:
        return []
    old = cached.assign(date=cached["date"].astype(str)).drop_duplicates("date", keep="last").set_index("date")
    new = fresh.assign(date=fresh["date"].astype(str)).drop_duplicates("date", keep="last").set_index("date")
    revisions: list[dict[str, Any]] = []
    for date in sorted(set(old.index) & set(new.index)):
        changes = {}
        for name in fields:
            before, after = old.at[date, name], new.at[date, name]
            if pd.isna(before) and pd.isna(after):
                continue
            if pd.isna(before) or pd.isna(after) or abs(float(before) - float(after)) > 1e-9:
                changes[name] = [None if pd.isna(before) else float(before), None if pd.isna(after) else float(after)]
        if changes:
            revisions.append({"date": date, "changes": changes})
    return revisions


class KiwoomRestMarketDataClient:
    """Duck-typed market-data client for existing scanner and research services."""

    def __init__(self, transport: KiwoomRestTransport, *, cache_dir: Path | None = None) -> None:
        self.transport = transport
        self.cache_dir = Path(cache_dir or Path(__file__).resolve().parents[2] / "cache" / "daily")
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.last_daily_revisions: dict[str, Any] | None = None
        self._stock_by_code: dict[str, dict[str, Any]] = {}
        self._foreign_source_cache: dict[tuple[str, str, int], list[dict[str, Any]]] = {}

    @classmethod
    def from_env(cls, *, cache_dir: Path | None = None) -> "KiwoomRestMarketDataClient":
        return cls(KiwoomRestTransport(KiwoomRestConfig.from_env()), cache_dir=cache_dir)

    def ensure_login(self) -> None:
        self.transport.ensure_token()

    def is_connected(self) -> bool:
        return self.transport.token_is_valid()

    def backend_status(self) -> dict[str, Any]:
        return {
            "ok": True,
            "backend": "kiwoom_rest_read_only",
            "connected": self.is_connected(),
            "base_url": self.transport.config.base_url,
            "requests_per_second": self.transport.config.requests_per_second,
            "live_orders_enabled": False,
            "capabilities": {
                "quotes": True,
            "daily_bars": True,
            "stock_list": True,
            "foreign_avg_prices": True,
            "foreign_avg_price_source": True,
            "short_sale": True,
                "stock_lending": True,
                "order_submit": False,
                "order_cancel": False,
            },
        }

    def retry_metrics(self) -> dict[str, Any]:
        return self.transport.retry_metrics()

    def get_current_price(self, code: str) -> float | None:
        normalized_code = self._normalize_code(code)
        request_limits: dict[str, Any] = {}
        transport_config = getattr(self.transport, "config", None)
        if isinstance(transport_config, KiwoomRestConfig):
            request_limits = {
                "timeout_seconds": min(float(transport_config.timeout_seconds), 5.0),
                "max_retries": 0,
            }
        response = self.transport.request(
            "ka10001",
            "/api/dostk/stkinfo",
            {"stk_cd": normalized_code},
            **request_limits,
        )
        price = _numeric(response.body.get("cur_prc"), absolute=True)
        if price is None or price <= 0:
            return None
        return float(price)

    def get_current_prices(self, codes: list[str]) -> dict[str, float | None]:
        normalized_codes = list(dict.fromkeys(self._normalize_code(code) for code in codes))
        return {code: self.get_current_price(code) for code in normalized_codes}

    def get_daily(
        self,
        code: str,
        end_yyyymmdd: str | None = None,
        *,
        force_refresh: bool = False,
    ) -> pd.DataFrame:
        normalized_code = self._normalize_code(code)
        end_date = str(end_yyyymmdd or datetime.now(KST).strftime("%Y%m%d"))
        cache_path = self.cache_dir / f"{normalized_code}.pkl"
        self.last_daily_revisions = None
        cached = _drop_unfinished_no_trade_rows(self._read_daily_cache(cache_path))
        if cached is not None and cached.empty:
            cached = None
        if (
            not force_refresh
            and cached is not None
            and self._cache_covers_end_date(cached, end_date)
        ):
            return cached
        rows = self.transport.collect_list(
            "ka10081",
            "/api/dostk/chart",
            {"stk_cd": normalized_code, "base_dt": end_date, "upd_stkpc_tp": "1"},
            "stk_dt_pole_chart_qry",
            max_pages=5,
            stop_after_rows=360,
        )
        frame = _drop_unfinished_no_trade_rows(self._normalize_daily_rows(rows))
        if frame.empty or len(frame) < 2:
            raise KiwoomRestApiError(-1, f"ka10081 returned insufficient daily rows for {normalized_code}")
        # Only the fresh adjusted response certifies a common basis. A merged
        # older prefix must not inherit this assertion outside the fresh range.
        from domains.longterm.entry_risk_policy import ADJUSTED_DAILY_BASIS
        basis = {"price_basis": ADJUSTED_DAILY_BASIS,
                 "basis_verified_from": str(frame["date"].min()),
                 "basis_verified_through": str(frame["date"].max()),
                 # Lets evidence tell a settled close from an intraday capture.
                 "basis_fetched_at": _daily_now().isoformat(timespec="seconds")}
        revisions: list[dict[str, Any]] = []
        if cached is not None and force_refresh:
            revisions = _daily_bar_revisions(cached, frame)
            frame = self._merge_daily_frames(cached, frame)
        frame.attrs.update(basis)
        self._write_daily_cache_atomic(cache_path, frame)
        if revisions:
            self.last_daily_revisions = {"code": normalized_code, "end_date": end_date,
                                         "count": len(revisions), "latest": revisions[-3:]}
            self._append_daily_revision_log(self.last_daily_revisions)
        return frame

    def _append_daily_revision_log(self, record: dict[str, Any]) -> None:
        """Append-only evidence that a stored bar changed; never a collection gate."""
        try:
            observed = datetime.now(KST)
            path = self.cache_dir / "revisions" / f"{observed.date().isoformat()}.jsonl"
            path.parent.mkdir(parents=True, exist_ok=True)
            line = json.dumps({"observed_at": observed.isoformat(timespec="seconds"),
                               "api": "ka10081", "basis": "KRX", **record}, ensure_ascii=False)
            with path.open("a", encoding="utf-8") as stream:
                stream.write(line + "\n")
        except (OSError, TypeError, ValueError):
            pass

    def get_public_chart_history(self, code: str, end_date: str, start_date: str, *, warmup: int = 300) -> tuple[list[dict], bool, int]:
        """Read an isolated archive prefix; never write the shared daily cache."""
        rows: list[dict] = []
        seen: set[str] = set()
        pages = 0
        exhausted = False
        for response in self.transport.iter_pages(
            "ka10081", "/api/dostk/chart",
            {"stk_cd": self._normalize_code(code), "base_dt": end_date, "upd_stkpc_tp": "1"},
            max_pages=50,
        ):
            pages += 1
            raw = response.body.get("stk_dt_pole_chart_qry") or []
            frame = self._normalize_daily_rows(raw)
            current = frame.to_dict("records") if not frame.empty else []
            new_dates = {r["date"] for r in current} - seen
            if not new_dates and response.has_next:
                raise ValueError("history pagination did not advance")
            seen.update(new_dates)
            rows.extend(current)
            exhausted = not response.has_next
            if exhausted or (seen and min(seen) <= start_date and len({d for d in seen if d < start_date}) >= warmup):
                break
        if not exhausted and not (seen and min(seen) <= start_date and len({d for d in seen if d < start_date}) >= warmup):
            raise ValueError("history pagination limit reached before coverage was verified")
        return rows, exhausted, pages

    def get_foreign_avg_price_source(
        self,
        code: str,
        end_yyyymmdd: str,
        count: int = 200,
    ) -> list[dict[str, Any]]:
        """Return daily gross foreign-buy amount and quantity from ka10059.

        Kiwoom reports investor amount in KRW millions and quantity in the unit
        selected by ``unit_tp``.  Both requests use gross buys (``trde_tp=1``),
        so their ratio is a period buy VWAP, not a current-holdings cost basis.
        """
        normalized_code = self._normalize_code(code)
        requested_count = max(1, min(int(count), 200))
        cache_key = (normalized_code, str(end_yyyymmdd or "").strip(), requested_count)
        cached = self._foreign_source_cache.get(cache_key)
        if cached is not None:
            return [dict(row) for row in cached]
        end_date = str(end_yyyymmdd or "").strip()
        common_body = {
            "dt": end_date,
            "stk_cd": normalized_code,
            "trde_tp": "1",
            "unit_tp": "1",
        }
        amount_rows = self.transport.collect_list(
            "ka10059",
            "/api/dostk/stkinfo",
            {**common_body, "amt_qty_tp": "1"},
            "stk_invsr_orgn",
            max_pages=10,
            stop_after_rows=requested_count,
        )
        quantity_rows = self.transport.collect_list(
            "ka10059",
            "/api/dostk/stkinfo",
            {**common_body, "amt_qty_tp": "2"},
            "stk_invsr_orgn",
            max_pages=10,
            stop_after_rows=requested_count,
        )

        amount_by_date: dict[str, float] = {}
        close_by_date: dict[str, float] = {}
        for raw in amount_rows:
            date = str(raw.get("dt") or "").strip()
            if len(date) != 8 or not date.isdigit() or (end_date and date > end_date):
                continue
            amount_million = _numeric(raw.get("frgnr_invsr"), absolute=True)
            if amount_million is None:
                continue
            amount_by_date[date] = float(amount_million) * 1_000_000.0
            close = _numeric(raw.get("cur_prc"), absolute=True)
            if close is not None:
                close_by_date[date] = float(close)

        quantity_by_date: dict[str, float] = {}
        for raw in quantity_rows:
            date = str(raw.get("dt") or "").strip()
            if len(date) != 8 or not date.isdigit() or (end_date and date > end_date):
                continue
            quantity = _numeric(raw.get("frgnr_invsr"), absolute=True)
            if quantity is not None:
                quantity_by_date[date] = float(quantity)

        dates = sorted(set(amount_by_date).intersection(quantity_by_date))[-requested_count:]
        rows = [
            {
                "date": date,
                "close": close_by_date.get(date),
                "foreign_buy_qty": quantity_by_date[date],
                "foreign_buy_amt": amount_by_date[date],
                "source_api_id": "ka10059",
                "source_method": "gross_foreign_buy_vwap_v1",
            }
            for date in dates
        ]
        self._foreign_source_cache[cache_key] = [dict(row) for row in rows]
        return rows

    def get_foreign_avg_prices(
        self,
        code: str,
        end_yyyymmdd: str,
        windows: tuple[int, int, int] = (5, 20, 40),
    ) -> dict[str, float | None]:
        from shared.analysis.price_features import compute_foreign_avg_prices

        source_rows = self.get_foreign_avg_price_source(code, end_yyyymmdd, count=max(windows))
        if not source_rows:
            return {str(window): None for window in windows}
        averages = compute_foreign_avg_prices(
            pd.DataFrame(source_rows),
            self.get_daily(code, end_yyyymmdd),
            windows=windows,
        )[: len(windows)]
        return {str(window): value for window, value in zip(windows, averages)}

    def list_stocks(self, market_types: tuple[str, ...] = ("0", "10")) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for market_type in market_types:
            rows.extend(
                self.transport.collect_list(
                    "ka10099",
                    "/api/dostk/stkinfo",
                    {"mrkt_tp": market_type},
                    "list",
                    max_pages=10,
                )
            )
        unique: dict[str, dict[str, Any]] = {}
        for row in rows:
            code = str(row.get("code") or "").strip()[:6]
            if len(code) == 6 and code.isdigit():
                unique[code] = dict(row)
        self._stock_by_code.update(unique)
        return list(unique.values())

    def get_name(self, code: str) -> str:
        normalized = self._normalize_code(code)
        self._ensure_stock_map()
        return str(self._stock_by_code.get(normalized, {}).get("name") or "")

    def get_market(self, code: str) -> str | None:
        normalized = self._normalize_code(code)
        self._ensure_stock_map()
        raw = str(self._stock_by_code.get(normalized, {}).get("marketName") or "").strip()
        return raw or None

    def get_meta_map(self, codes: list[str]) -> dict[str, dict[str, Any]]:
        self._ensure_stock_map()
        output: dict[str, dict[str, Any]] = {}
        for raw_code in codes:
            code = self._normalize_code(raw_code)
            row = self._stock_by_code.get(code, {})
            market_name = str(row.get("marketName") or "").strip() or None
            output[code] = {
                "name": str(row.get("name") or ""),
                "market": market_name,
                "industry": str(row.get("upName") or ""),
                "sub_industry": "",
                "group_key": None,
                "is_etf": False,
            }
        return output

    def get_lending_market_snapshot(self, date: str, market_type: str) -> list[dict[str, Any]]:
        if market_type not in {"001", "101"}:
            raise ValueError("market_type must be 001 (KOSPI) or 101 (KOSDAQ)")
        return self.transport.collect_list(
            "ka90012",
            "/api/dostk/slb",
            {"dt": str(date), "mrkt_tp": market_type},
            "dbrt_trde_prps",
            max_pages=50,
        )

    def get_lending_trend(self, code: str, start_date: str, end_date: str) -> list[dict[str, Any]]:
        return self.transport.collect_list(
            "ka20068",
            "/api/dostk/slb",
            {
                "strt_dt": str(start_date),
                "end_dt": str(end_date),
                "all_tp": "0",
                "stk_cd": self._normalize_code(code),
            },
            "dbrt_trde_trnsn",
            max_pages=10,
        )

    def get_short_sale_trend(self, code: str, start_date: str, end_date: str) -> list[dict[str, Any]]:
        return self.transport.collect_list(
            "ka10014",
            "/api/dostk/shsa",
            {
                "stk_cd": self._normalize_code(code),
                "tm_tp": "1",
                "strt_dt": str(start_date),
                "end_dt": str(end_date),
            },
            "shrts_trnsn",
            max_pages=10,
            require_list_key=True,
        )

    def get_daily_trade_details(self, code: str, start_date: str) -> list[dict[str, Any]]:
        """Return official same-symbol daily turnover rows used as value-ratio denominator."""

        return self.transport.collect_list(
            "ka10015",
            "/api/dostk/stkinfo",
            {
                "stk_cd": self._normalize_code(code),
                "strt_dt": str(start_date),
            },
            "daly_trde_dtl",
            max_pages=10,
        )

    def _ensure_stock_map(self) -> None:
        if not self._stock_by_code:
            self.list_stocks()

    def _normalize_code(self, code: Any) -> str:
        normalized = str(code or "").strip().upper()
        if len(normalized) == 7 and normalized.startswith("A"):
            normalized = normalized[1:]
        if len(normalized) != 6 or not normalized.isdigit():
            raise ValueError(f"invalid domestic stock code: {normalized!r}")
        return normalized

    def _cache_written_today(self, path: Path) -> bool:
        if not path.is_file():
            return False
        modified = datetime.fromtimestamp(path.stat().st_mtime, tz=KST).date()
        return modified >= datetime.now(KST).date()

    def _cache_covers_end_date(self, frame: pd.DataFrame, end_date: str, *, max_age_days: int = 7) -> bool:
        try:
            requested = datetime.strptime(str(end_date), "%Y%m%d").date()
        except ValueError:
            return False
        dates = pd.to_datetime(frame["date"].astype(str).str.strip(), format="%Y%m%d", errors="coerce").dropna()
        if dates.empty:
            return False
        age_days = (requested - dates.max().date()).days
        return -1 <= age_days <= max_age_days

    def _read_daily_cache(self, path: Path) -> pd.DataFrame | None:
        if not path.is_file():
            return None
        try:
            frame = pd.read_pickle(path)
        except Exception:
            return None
        if not isinstance(frame, pd.DataFrame) or frame.empty or not {"date", "close"}.issubset(frame.columns):
            return None
        return frame

    def _normalize_daily_rows(self, rows: list[dict[str, Any]]) -> pd.DataFrame:
        normalized: list[dict[str, Any]] = []
        for row in rows:
            date = str(row.get("dt") or "").strip()
            if len(date) != 8 or not date.isdigit():
                continue
            normalized.append(
                {
                    "date": date,
                    "open": _numeric(row.get("open_pric"), absolute=True),
                    "high": _numeric(row.get("high_pric"), absolute=True),
                    "low": _numeric(row.get("low_pric"), absolute=True),
                    "close": _numeric(row.get("cur_prc"), absolute=True),
                    "volume": _numeric(row.get("trde_qty"), absolute=True),
                    "trade_value": _numeric(row.get("trde_prica"), absolute=True),
                }
            )
        frame = pd.DataFrame(normalized)
        if frame.empty:
            return frame
        frame = frame.dropna(subset=["date", "close"])
        frame = frame.drop_duplicates(subset=["date"], keep="last").sort_values("date").reset_index(drop=True)
        return frame

    def _merge_daily_frames(self, cached: pd.DataFrame, fresh: pd.DataFrame) -> pd.DataFrame:
        merged = pd.concat([cached, fresh], ignore_index=True)
        return merged.drop_duplicates(subset=["date"], keep="last").sort_values("date").reset_index(drop=True)

    def _write_daily_cache_atomic(self, path: Path, frame: pd.DataFrame) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
        try:
            frame.to_pickle(temporary)
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)
