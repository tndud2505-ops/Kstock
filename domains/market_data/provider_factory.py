from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Mapping

from .kiwoom_rest_client import KiwoomRestConfig, KiwoomRestMarketDataClient, KiwoomRestTransport


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_REST_ENV_PATH = ROOT / "kiwoom.rest.env"
SUPPORTED_MARKET_DATA_PROVIDERS = {"rest", "openapi_gateway", "openapi_inprocess"}


class ReadOnlyMarketDataAdapter:
    """Narrow a legacy broker client to the scanner's market-data surface."""

    __slots__ = ("_client", "_source")

    def __init__(self, client: Any, *, source: str) -> None:
        self._client = client
        self._source = str(source).strip() or "legacy_market_data"

    def ensure_login(self) -> None:
        self._client.ensure_login()

    def backend_status(self) -> dict[str, Any]:
        raw = dict(self._client.backend_status() or {})
        raw_capabilities = dict(raw.get("capabilities") or {})
        return {
            "ok": bool(raw.get("ok", True)),
            "source": self._source,
            "connected": bool(raw.get("connected")),
            "backend": raw.get("backend"),
            "server_mode": raw.get("server_mode"),
            "live_orders_enabled": False,
            "upstream_live_orders_enabled": bool(raw.get("live_orders_enabled")),
            "capabilities": {
                "quotes": bool(raw_capabilities.get("quotes", True)),
                "daily_bars": bool(raw_capabilities.get("daily_bars", True)),
                "foreign_avg_prices": bool(raw_capabilities.get("foreign_avg_prices", True)),
                "foreign_avg_price_source": bool(raw_capabilities.get("foreign_avg_price_source", True)),
                "order_submit": False,
                "order_cancel": False,
            },
        }

    def get_daily(
        self,
        code: str,
        end_yyyymmdd: str | None = None,
        *,
        force_refresh: bool = False,
    ) -> Any:
        try:
            return self._client.get_daily(
                code,
                end_yyyymmdd=end_yyyymmdd,
                force_refresh=force_refresh,
            )
        except TypeError:
            return self._client.get_daily(code, end_yyyymmdd=end_yyyymmdd)

    def get_current_price(self, code: str) -> float | None:
        return self._client.get_current_price(code)

    def get_foreign_avg_prices(
        self,
        code: str,
        end_yyyymmdd: str,
        windows: tuple[int, int, int] = (5, 20, 40),
    ) -> dict[str, float | None]:
        return self._client.get_foreign_avg_prices(
            code,
            end_yyyymmdd=end_yyyymmdd,
            windows=windows,
        )

    def get_foreign_avg_price_source(
        self,
        code: str,
        end_yyyymmdd: str,
        count: int = 200,
    ) -> Any:
        return self._client.get_foreign_avg_price_source(
            code,
            end_yyyymmdd=end_yyyymmdd,
            count=count,
        )

    def get_market(self, code: str) -> Any:
        method = getattr(self._client, "get_market", None)
        return method(code) if callable(method) else None

    def get_meta_map(self, codes: list[str]) -> dict[str, dict[str, Any]]:
        method = getattr(self._client, "get_meta_map", None)
        if not callable(method):
            return {}
        return dict(method(codes) or {})

    def get_name(self, code: str) -> str:
        method = getattr(self._client, "get_name", None)
        return str(method(code) or "") if callable(method) else ""


def load_key_value_env(
    path: Path,
    *,
    required: bool = False,
    override: bool = False,
    environ: dict[str, str] | None = None,
) -> tuple[str, ...]:
    target = Path(path)
    if not target.is_file():
        if required:
            raise FileNotFoundError(f"market-data env file was not found: {target}")
        return ()
    env = environ if environ is not None else os.environ
    loaded: list[str] = []
    for raw_line in target.read_text(encoding="utf-8-sig").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, value = line.split("=", 1)
        normalized_name = name.strip()
        if not normalized_name or not normalized_name.replace("_", "").isalnum():
            raise ValueError(f"invalid environment variable name in {target}")
        if override or normalized_name not in env:
            env[normalized_name] = value.strip()
            loaded.append(normalized_name)
    return tuple(loaded)


def create_market_data_client(
    provider: str | None = None,
    *,
    env_file: Path | None = None,
    cache_dir: Path | None = None,
    environ: Mapping[str, str] | None = None,
) -> Any:
    env = environ if environ is not None else os.environ
    selected = str(provider or env.get("KIWOOM_MARKET_DATA_PROVIDER") or "rest").strip().lower()
    if selected not in SUPPORTED_MARKET_DATA_PROVIDERS:
        raise ValueError(f"unsupported market-data provider: {selected}")

    if selected == "rest":
        selected_env_file = Path(env_file or env.get("KIWOOM_REST_ENV_FILE") or DEFAULT_REST_ENV_PATH)
        if environ is None:
            load_key_value_env(selected_env_file, required=True)
            return KiwoomRestMarketDataClient.from_env(cache_dir=cache_dir)
        merged_env = dict(env)
        load_key_value_env(selected_env_file, required=True, environ=merged_env)
        config = KiwoomRestConfig.from_env(merged_env)
        return KiwoomRestMarketDataClient(KiwoomRestTransport(config), cache_dir=cache_dir)

    if selected == "openapi_gateway":
        from domains.execution.kiwoom_gateway_client import KiwoomGatewayClient

        gateway_url = str(env.get("KIWOOM_SESSION_GATEWAY_URL") or "http://127.0.0.1:18765").strip()
        return ReadOnlyMarketDataAdapter(
            KiwoomGatewayClient(base_url=gateway_url),
            source="external_session_gateway_read_only",
        )

    from kiwoom_client import KiwoomClient

    return ReadOnlyMarketDataAdapter(
        KiwoomClient(),
        source="inprocess_openapi_read_only",
    )
