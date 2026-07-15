from __future__ import annotations

from datetime import datetime
from typing import Any

import pandas as pd

from common.debug_utils import append_jsonl_debug
from shared.models import CollectedSymbolData, SymbolMeta
from universe_kr_template import build_default_universe as build_template_universe


class MarketDataCollector:
    """키움 원천 데이터를 수집/정규화/검증하는 레이어."""

    def __init__(self, client: Any):
        self.client = client

    def _failure_kind(self, error: Any) -> str:
        text = str(error or "").strip().lower()
        if not text:
            return "unknown"
        overload_markers = (
            "gateway_request_queue_full",
            "request queue is full",
            "timed out",
            "timeout",
            "too many requests",
            "rate limit",
            "status=429",
            "(1700)",
            "조회제한",
        )
        if any(marker in text for marker in overload_markers):
            return "provider_overload"
        if "login" in text:
            return "login"
        return "collector_error"

    def collect_daily(
        self,
        code: str,
        end_yyyymmdd: str | None = None,
        *,
        meta: SymbolMeta | None = None,
        force_refresh: bool = False,
    ) -> CollectedSymbolData:
        end = end_yyyymmdd or datetime.now().strftime("%Y%m%d")
        resolved_meta = meta or self._build_meta(code)
        warnings: list[str] = []
        debug_info: dict[str, Any] = {
            "source": "tr",
            "end_yyyymmdd": end,
            "force_refresh": bool(force_refresh),
        }

        try:
            if hasattr(self.client, "ensure_login"):
                self.client.ensure_login()
        except Exception as exc:
            warnings.append(f"ensure_login_failed:{exc}")
            append_jsonl_debug("collector", "ensure_login_failed", {"code": code, "error": str(exc)})

        try:
            try:
                raw = self.client.get_daily(code, end_yyyymmdd=end, force_refresh=force_refresh)
            except TypeError:
                raw = self.client.get_daily(code, end_yyyymmdd=end)
        except Exception as exc:
            error = f"get_daily_failed:{exc}"
            append_jsonl_debug(
                "collector",
                "get_daily_failed",
                {
                    "code": code,
                    "name": resolved_meta.name,
                    "error": str(exc),
                    "failure_kind": self._failure_kind(exc),
                    "force_refresh": bool(force_refresh),
                    "end_yyyymmdd": end,
                },
            )
            return CollectedSymbolData(
                code=code,
                name=resolved_meta.name,
                meta=resolved_meta,
                daily_df=pd.DataFrame(),
                ok=False,
                error=error,
                warnings=warnings,
                debug_info=debug_info,
            )

        df, normalize_warnings = self._normalize_daily_df(raw)
        warnings.extend(normalize_warnings)
        ok, error = self._validate_daily_df(df, warnings)
        debug_info.update({"rows": int(len(df)) if hasattr(df, "__len__") else None, "columns": list(df.columns)[:20] if hasattr(df, "columns") else []})

        event = "daily_ok" if ok else "daily_invalid"
        append_jsonl_debug(
            "collector",
            event,
            {
                "code": code,
                "name": resolved_meta.name,
                "error": error,
                "warnings": warnings[:10],
                **debug_info,
            },
        )

        return CollectedSymbolData(
            code=code,
            name=resolved_meta.name,
            meta=resolved_meta,
            daily_df=df,
            ok=ok,
            error=error,
            warnings=warnings,
            debug_info=debug_info,
        )

    def build_default_universe(self) -> list[SymbolMeta]:
        return build_template_universe()

    def _build_meta(self, code: str) -> SymbolMeta:
        name = self._safe_name(code)
        market = None
        if hasattr(self.client, "get_market"):
            try:
                market = self.client.get_market(code)
            except Exception:
                market = None
        meta = SymbolMeta(code=code, name=name, market=market, group_key=None)
        if hasattr(self.client, "get_meta_map"):
            try:
                raw = self.client.get_meta_map([code]).get(code, {})
                meta.industry = raw.get("industry")
                meta.sub_industry = raw.get("sub_industry")
                meta.is_etf = bool(raw.get("is_etf", False))
                meta.group_key = raw.get("group_key")
                meta.market = raw.get("market", meta.market)
                meta.name = raw.get("name", meta.name)
            except Exception:
                pass
        return meta

    def _safe_name(self, code: str) -> str:
        try:
            return str(self.client.get_name(code) or "")
        except Exception:
            return ""

    def _normalize_daily_df(self, raw: Any) -> tuple[pd.DataFrame, list[str]]:
        warnings: list[str] = []
        if raw is None:
            warnings.append("raw_none")
            return pd.DataFrame(), warnings
        if not isinstance(raw, pd.DataFrame):
            try:
                raw = pd.DataFrame(raw)
                warnings.append("coerced_to_dataframe")
            except Exception:
                warnings.append("dataframe_coercion_failed")
                return pd.DataFrame(), warnings

        df = raw.copy()
        if len(df) == 0:
            warnings.append("empty_dataframe")
            return df, warnings

        rename_map = {}
        alias_groups = {
            "date": ["일자", "날짜", "date", "Date"],
            "open": ["시가", "open", "Open"],
            "high": ["고가", "high", "High"],
            "low": ["저가", "low", "Low"],
            "close": ["현재가", "종가", "close", "Close"],
            "volume": ["거래량", "volume", "Volume"],
        }
        for canonical, aliases in alias_groups.items():
            found = next((c for c in aliases if c in df.columns), None)
            if found and found != canonical:
                rename_map[found] = canonical
        if rename_map:
            df = df.rename(columns=rename_map)

        if "date" in df.columns:
            df["date"] = df["date"].astype(str).str.strip()
        else:
            warnings.append("missing_date_col")

        for col in ["open", "high", "low", "close", "volume"]:
            if col in df.columns:
                df[col] = pd.to_numeric(
                    df[col].astype(str).str.replace(",", "", regex=False).str.replace("+", "", regex=False).str.replace(" ", "", regex=False),
                    errors="coerce",
                ).abs()
            elif col != "volume":
                warnings.append(f"missing_{col}_col")

        if "date" in df.columns:
            before = len(df)
            df = df.dropna(subset=["date"]).drop_duplicates(subset=["date"], keep="last").sort_values("date").reset_index(drop=True)
            if len(df) != before:
                warnings.append("dedup_or_dropna_applied")
        return df, warnings

    def _validate_daily_df(self, df: pd.DataFrame, warnings: list[str]) -> tuple[bool, str | None]:
        if df is None or len(df) == 0:
            return False, "empty_daily_df"
        required = ["date", "close"]
        missing = [c for c in required if c not in df.columns]
        if missing:
            warnings.extend([f"missing_required:{m}" for m in missing])
            return False, "missing_required_columns"
        if df["close"].isna().all():
            warnings.append("close_all_nan")
            return False, "close_all_nan"
        last_close = df["close"].dropna().iloc[-1] if not df["close"].dropna().empty else 0.0
        if float(last_close) <= 0.0:
            warnings.append("last_close_non_positive")
            return False, "last_close_non_positive"
        if len(df) < 20:
            warnings.append("rows_lt_20")
        if "high" in df.columns and "low" in df.columns:
            bad_hilo = int((df["high"] < df["low"]).sum())
            if bad_hilo > 0:
                warnings.append(f"high_lt_low_rows:{bad_hilo}")
        if "open" in df.columns and "high" in df.columns and "low" in df.columns:
            bad_open = int((((df["open"] > df["high"]) | (df["open"] < df["low"]))).sum())
            if bad_open > 0:
                warnings.append(f"open_out_of_range_rows:{bad_open}")
        return True, None
