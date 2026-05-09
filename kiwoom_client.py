from __future__ import annotations

import json
import os
import pickle
import queue
import time
import struct
import sys
import shutil
import threading
import contextlib
from collections import deque
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Optional, Sequence

import pandas as pd

_KIWOOM_AVAILABLE = False
_KIWOOM_IMPORT_ERROR = ""
_QT_APP = None
_CHEJAN_FIELD_MAP = {
    9201: "account_no",
    9203: "order_no",
    904: "original_order_no",
    9001: "code",
    302: "name",
    913: "order_status",
    900: "order_qty",
    901: "order_price",
    902: "unfilled_qty",
    903: "cum_fill_amount",
    905: "order_gubun",
    906: "trade_gubun",
    908: "order_time",
    909: "fill_no",
    910: "fill_price",
    911: "fill_qty",
    10: "current_price",
    27: "best_ask",
    28: "best_bid",
    914: "unit_fill_price",
    915: "unit_fill_qty",
    9205: "manager_no",
    912: "business_type",
    938: "fee_today",
    939: "tax_today",
    930: "holding_qty",
    931: "avg_price",
    932: "total_buy_amount",
    933: "orderable_qty",
    945: "today_net_qty",
    946: "trade_side",
    950: "estimated_cash",
    951: "deposit",
    8019: "pnl_pct",
}


def _set_qt_plugin_path() -> None:
    try:
        import PyQt5

        qt5_plugins = os.path.join(os.path.dirname(PyQt5.__file__), "Qt5", "plugins")
        if os.path.isdir(qt5_plugins):
            os.environ.setdefault(
                "QT_QPA_PLATFORM_PLUGIN_PATH",
                os.path.join(qt5_plugins, "platforms"),
            )
            os.environ.setdefault("QT_PLUGIN_PATH", qt5_plugins)
    except Exception:
        pass


_set_qt_plugin_path()

try:
    from pykiwoom.kiwoom import Kiwoom
    from pykiwoom import parser as _pykiwoom_parser
    import pythoncom as _pykiwoom_pythoncom
    _KIWOOM_AVAILABLE = True
except AttributeError as e:
    # QAxWidget 속성 오류 = 32비트 Python 아님
    if "QAxWidget" in str(e) or "OnReceiveTrData" in str(e):
        print("=" * 70)
        print("[FATAL] Kiwoom COM 컴포넌트 로드 실패")
        print("=" * 70)
        print(f"원인: {struct.calcsize('P')*8}-bit Python은(는) 32-bit Kiwoom 지원 불가")
        print("\n해결방법:")
        print("1. 명령 프롬프트를 관리자 권한으로 열기")
        print("2. 아래 명령어 실행:")
        print("  py -3.11 -m venv .venv")
        print("  .venv\\Scripts\\Activate.ps1")
        print("  pip install PyQt5 pykiwoom pandas numpy<2")
        print("=" * 70)
        sys.exit(1)
    raise

except Exception as e:
    # 기타 오류: Mock 모드로 폴백
    _KIWOOM_IMPORT_ERROR = str(e)
    print(f"[WARN] Kiwoom 로드 실패 - Mock 모드로 동작합니다 ({e})")
    class Kiwoom:  # type: ignore[override]
        def __init__(self, *args, **kwargs):
            self._connected = 0
        def CommConnect(self, block=True):
            self._connected = 1
            return 0
        def GetConnectState(self):
            return self._connected
        def GetCodeListByMarket(self, market):
            return []
        def GetMasterCodeName(self, code):
            return ""
        def block_request(self, *args, **kwargs):
            return pd.DataFrame()
    _pykiwoom_parser = None
    _pykiwoom_pythoncom = None

from common.debug_utils import append_jsonl_debug


def _ensure_qt_application_main_thread() -> Any | None:
    global _QT_APP
    try:
        from PyQt5.QtWidgets import QApplication
    except Exception:
        return None

    app = QApplication.instance()
    if app is None:
        app = QApplication([])
        app.setQuitOnLastWindowClosed(False)
    _QT_APP = app
    return app


class KiwoomClient:
    """Kiwoom OpenAPI wrapper. Main-thread usage only."""

    def __init__(self) -> None:
        self.kiwoom = None
        self._owner_thread_id = threading.get_ident()
        self._chejan_queue: queue.Queue[dict[str, Any]] = queue.Queue()
        self._backend = "real" if _KIWOOM_AVAILABLE else "mock"
        self._last_tr_ts = 0.0
        self._min_tr_interval = 0.30
        self._last_receive_msg: dict[str, Any] | None = None
        root = Path(__file__).resolve().parent / "cache"
        self._daily_cache_dir = root / "daily"
        self._daily_cache_dir.mkdir(parents=True, exist_ok=True)
        append_jsonl_debug(
            "kiwoom_client",
            "client_init",
            {
                "backend": self._backend,
                "kiwoom_available": _KIWOOM_AVAILABLE,
                "import_error": _KIWOOM_IMPORT_ERROR,
                "python_bits": struct.calcsize("P") * 8,
                "thread_name": threading.current_thread().name,
                "is_main_thread": threading.current_thread() is threading.main_thread(),
            },
        )
        if _KIWOOM_AVAILABLE:
            try:
                _ensure_qt_application_main_thread()
                self._api()
                append_jsonl_debug(
                    "kiwoom_client",
                    "client_prime_ok",
                    {
                        "thread_name": threading.current_thread().name,
                        "is_main_thread": threading.current_thread() is threading.main_thread(),
                    },
                )
            except Exception as exc:
                append_jsonl_debug(
                    "kiwoom_client",
                    "client_prime_failed",
                    {
                        "error": str(exc),
                        "thread_name": threading.current_thread().name,
                        "is_main_thread": threading.current_thread() is threading.main_thread(),
                    },
                )

    def backend_status(self) -> dict[str, Any]:
        return {
            "backend": self._backend,
            "kiwoom_available": _KIWOOM_AVAILABLE,
            "import_error": _KIWOOM_IMPORT_ERROR,
            "connected": self.is_connected(),
        }

    def _repair_openapi_core_files(self) -> None:
        """If updater left underscore backups, restore key binaries before COM load."""
        openapi_dir = Path("C:/OpenAPI")
        if not openapi_dir.exists():
            return
        for name in ["khopenapi.ocx", "opcommapi.dll", "opcomms.dll"]:
            src = openapi_dir / f"_{name}"
            dst = openapi_dir / name
            if not src.exists():
                continue
            try:
                if not dst.exists() or src.stat().st_mtime >= dst.stat().st_mtime or src.stat().st_size != dst.stat().st_size:
                    shutil.copy2(src, dst)
                    append_jsonl_debug("kiwoom_client", "openapi_core_restored", {"file": str(dst), "from": str(src)})
            except Exception as exc:
                append_jsonl_debug("kiwoom_client", "openapi_core_restore_failed", {"file": str(dst), "error": str(exc)})

    def _api(self):
        if self.kiwoom is None:
            if threading.get_ident() != self._owner_thread_id:
                raise RuntimeError(
                    "Kiwoom ActiveX must be initialized and used on its owning thread."
                )
            self._repair_openapi_core_files()
            append_jsonl_debug(
                "kiwoom_client",
                "api_init_attempt",
                {
                    "thread_name": threading.current_thread().name,
                    "is_main_thread": threading.current_thread() is threading.main_thread(),
                },
            )
            candidate = Kiwoom(chejan_dqueue=self._chejan_queue)
            ocx = getattr(candidate, "ocx", None)
            if ocx is None or not hasattr(ocx, "OnReceiveTrData"):
                raise RuntimeError(
                    "Kiwoom ActiveX initialization failed: missing OnReceiveTrData on QAxWidget"
                )
            with contextlib.suppress(Exception):
                ocx.OnReceiveMsg.connect(self._on_receive_msg_log)
            self.kiwoom = candidate
        return self.kiwoom

    def _on_receive_msg_log(self, screen: str, rqname: str, trcode: str, msg: str) -> None:
        payload = {
            "screen": str(screen or ""),
            "rqname": str(rqname or ""),
            "trcode": str(trcode or ""),
            "msg": str(msg or ""),
            "ts": datetime.now(timezone(timedelta(hours=9))).isoformat(timespec="seconds"),
        }
        self._last_receive_msg = payload
        append_jsonl_debug("kiwoom_client", "receive_msg", payload)

    def _clean_text(self, value: Any) -> str:
        return str(value or "").replace("\x00", "").strip()

    def _normalize_code(self, value: Any) -> str:
        text = self._clean_text(value).upper()
        if not text:
            return ""
        if text.startswith("A") and len(text) >= 7:
            text = text[1:]
        return text[-6:] if len(text) >= 6 else text

    def _normalize_order_action(self, *values: Any) -> str:
        for value in values:
            text = self._clean_text(value)
            upper = text.upper().replace("+", "").replace("-", "")
            if "매수" in text or "BUY" in upper:
                return "BUY"
            if "매도" in text or "SELL" in upper:
                return "SELL"
        return ""

    def _parse_chejan_queue_item(self, raw: Dict[str, Any]) -> Dict[str, Any]:
        event: Dict[str, Any] = {
            "event_at": datetime.now(timezone(timedelta(hours=9))).isoformat(timespec="seconds"),
            "gubun": self._clean_text(raw.get("gubun")),
            "event_type": "balance" if self._clean_text(raw.get("gubun")) == "1" else "order",
            "raw_fids": {},
        }
        for fid_text, value in raw.items():
            if fid_text == "gubun":
                continue
            event["raw_fids"][str(fid_text)] = value
            try:
                fid = int(str(fid_text))
            except ValueError:
                continue
            field_name = _CHEJAN_FIELD_MAP.get(fid)
            if field_name:
                event[field_name] = value

        event["code"] = self._normalize_code(event.get("code"))
        event["order_no"] = self._clean_text(event.get("order_no"))
        event["original_order_no"] = self._clean_text(event.get("original_order_no"))
        event["name"] = self._clean_text(event.get("name"))
        event["order_status"] = self._clean_text(event.get("order_status"))
        event["action"] = self._normalize_order_action(event.get("order_gubun"), event.get("trade_gubun"), event.get("trade_side"))

        numeric_fields = (
            "order_qty",
            "order_price",
            "unfilled_qty",
            "cum_fill_amount",
            "fill_price",
            "fill_qty",
            "current_price",
            "best_ask",
            "best_bid",
            "unit_fill_price",
            "unit_fill_qty",
            "holding_qty",
            "avg_price",
            "total_buy_amount",
            "orderable_qty",
            "today_net_qty",
            "estimated_cash",
            "deposit",
            "fee_today",
            "tax_today",
            "pnl_pct",
        )
        for key in numeric_fields:
            event[key] = self._coerce_numeric(event.get(key))

        order_qty = int(abs(event.get("order_qty") or 0))
        unfilled_qty = int(abs(event.get("unfilled_qty") or 0))
        fill_qty = int(abs(event.get("fill_qty") or 0))
        unit_fill_qty = int(abs(event.get("unit_fill_qty") or 0))
        event["order_qty"] = order_qty
        event["unfilled_qty"] = unfilled_qty
        event["fill_qty"] = fill_qty
        event["unit_fill_qty"] = unit_fill_qty
        event["filled_qty_total"] = max(order_qty - unfilled_qty, fill_qty, unit_fill_qty, 0)
        if event.get("fill_price") in (None, 0):
            event["fill_price"] = event.get("unit_fill_price")
        return event

    def drain_chejan_events(self, limit: int = 200) -> list[Dict[str, Any]]:
        drained: list[Dict[str, Any]] = []
        max_items = max(1, int(limit))
        while len(drained) < max_items:
            try:
                raw = self._chejan_queue.get_nowait()
            except queue.Empty:
                break
            try:
                drained.append(self._parse_chejan_queue_item(dict(raw)))
            except Exception as exc:
                append_jsonl_debug("kiwoom_client", "chejan_drain_parse_failed", {"error": str(exc), "raw": raw})
        if drained:
            append_jsonl_debug(
                "kiwoom_client",
                "chejan_drained",
                {
                    "count": len(drained),
                    "orders": sum(1 for item in drained if item.get("event_type") == "order"),
                    "balances": sum(1 for item in drained if item.get("event_type") == "balance"),
                },
            )
        return drained

    def is_connected(self) -> bool:
        try:
            return int(self._api().GetConnectState()) == 1
        except Exception:
            return False

    def koa_functions(self, function_name: str, param: str = "") -> str:
        """Call Kiwoom's KOA helper functions exposed by the OCX."""
        api = self._api()
        ocx = getattr(api, "ocx", None)
        if ocx is None:
            return ""
        try:
            result = ocx.dynamicCall(
                "KOA_Functions(QString, QString)",
                str(function_name or ""),
                str(param or ""),
            )
        except Exception as exc:
            append_jsonl_debug(
                "kiwoom_client",
                "koa_functions_failed",
                {"function_name": function_name, "param": param, "error": str(exc)},
            )
            return ""
        text = "" if result is None else str(result).strip()
        append_jsonl_debug(
            "kiwoom_client",
            "koa_functions",
            {"function_name": function_name, "param": param, "result": text},
        )
        return text

    def get_server_gubun(self) -> str:
        """Return Kiwoom server kind. '1' means simulation, others are real."""
        return self.koa_functions("GetServerGubun", "")

    def is_simulation_server(self) -> bool:
        return self.get_server_gubun() == "1"

    def is_real_server(self) -> bool:
        gubun = self.get_server_gubun()
        return bool(gubun) and gubun != "1"

    def show_account_window(self) -> None:
        """Open the KHOpenAPI account password / auto-login settings window."""
        append_jsonl_debug("kiwoom_client", "show_account_window_start", self.backend_status())
        self.koa_functions("ShowAccountWindow", "")
        append_jsonl_debug("kiwoom_client", "show_account_window_done", self.backend_status())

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
    ) -> Dict[str, Any]:
        normalized_side = str(side or "").strip().lower()
        order_type = {"buy": 1, "sell": 2}.get(normalized_side)
        if order_type is None:
            raise ValueError(f"Unsupported order side: {side}")
        normalized_account = str(account_no or "").strip()
        if len(normalized_account) < 8:
            raise ValueError("A resolved Kiwoom account number is required.")
        normalized_code = str(code or "").strip().upper()
        if not normalized_code:
            raise ValueError("A stock code is required.")
        normalized_qty = int(qty)
        if normalized_qty <= 0:
            raise ValueError("Order quantity must be positive.")
        normalized_hoga = str(hoga or "00").strip() or "00"
        normalized_price = int(round(float(price or 0)))
        if normalized_hoga == "03":
            normalized_price = 0
        if self._backend != "real":
            raise RuntimeError("Kiwoom real trading backend is not available in this runtime.")

        self.ensure_login()
        request_name = rqname or f"WEB_{normalized_side.upper()}_{normalized_code}"
        ret_code = int(
            self._api().SendOrder(
                request_name,
                str(screen_no or "8200"),
                normalized_account,
                order_type,
                normalized_code,
                normalized_qty,
                normalized_price,
                normalized_hoga,
                str(order_no or ""),
            )
        )
        accepted = ret_code == 0
        payload = {
            "accepted": accepted,
            "ret_code": ret_code,
            "request_name": request_name,
            "screen_no": str(screen_no or "8200"),
            "account_no": normalized_account,
            "code": normalized_code,
            "side": normalized_side,
            "qty": normalized_qty,
            "price": normalized_price,
            "hoga": normalized_hoga,
            "order_no": str(order_no or ""),
        }
        append_jsonl_debug("kiwoom_client", "submit_stock_order", payload)
        return payload

    def login(self, timeout_sec: float = 60.0) -> None:
        append_jsonl_debug("kiwoom_client", "login_start", self.backend_status())
        try:
            ret = self._api().CommConnect(block=True)
        except KeyboardInterrupt:
            # pykiwoom의 pythoncom.PumpWaitingMessages() 루프가
            # PyQt5 이벤트 루프와 충돌할 때 KeyboardInterrupt를 發생시킨다.
            # OnEventConnect 콜백은 이미 수신된 상태이므로 폴링으로 확인한다.
            ret = 0
        deadline = time.time() + timeout_sec
        last_state = None
        while time.time() < deadline:
            try:
                state = self._api().GetConnectState()
                last_state = state
                if state == 1:
                    append_jsonl_debug("kiwoom_client", "login_ok", {"ret": ret, **self.backend_status()})
                    return
            except Exception:
                pass
            time.sleep(0.2)
        append_jsonl_debug(
            "kiwoom_client",
            "login_timeout",
            {"ret": ret, "last_state": last_state, **self.backend_status()},
        )
        raise RuntimeError(f"Login timeout. GetConnectState={last_state}, CommConnect_ret={ret}")

    def request_login(self) -> None:
        append_jsonl_debug("kiwoom_client", "login_request_start", self.backend_status())
        self._api().CommConnect(block=False)

    def ensure_login(self) -> None:
        if not self.is_connected():
            self.login()

    def _throttle(self) -> None:
        now = time.time()
        delta = now - self._last_tr_ts
        if delta < self._min_tr_interval:
            time.sleep(self._min_tr_interval - delta)
        self._last_tr_ts = time.time()

    def get_codes_kospi_kosdaq(self) -> list[str]:
        api = self._api()
        kospi = api.GetCodeListByMarket("0")
        kosdaq = api.GetCodeListByMarket("10")
        return list(kospi) + list(kosdaq)

    def get_name(self, code: str) -> str:
        try:
            return self._api().GetMasterCodeName(code)
        except Exception:
            return ""

    def _validate_daily_df(self, df: Any) -> bool:
        try:
            if df is None or len(df) == 0:
                return False
            cols = list(getattr(df, "columns", []))
            if not cols:
                return False
            has_date = any(c in cols for c in ["일자", "날짜", "date", "Date"])
            has_close = any(c in cols for c in ["현재가", "종가", "close", "Close"])
            if not has_date or not has_close:
                return False
            close_col = next((c for c in ["현재가", "종가", "close", "Close"] if c in cols), None)
            if close_col is None:
                return False
            s = pd.to_numeric(
                df[close_col].astype(str).str.replace(",", "", regex=False).str.replace("+", "", regex=False).str.strip(),
                errors="coerce",
            ).abs()
            if len(s) == 0:
                return False
            v = float(s.iloc[-1]) if s.iloc[-1] == s.iloc[-1] else 0.0
            return v > 0.0
        except Exception:
            return False

    _KST = timezone(timedelta(hours=9))

    def _is_cache_fresh(self, cache_path: Path) -> bool:
        """캐시 파일이 오늘(KST 기준) 생성된 경우에만 유효."""
        try:
            mtime = cache_path.stat().st_mtime
            cached_date = datetime.fromtimestamp(mtime, tz=self._KST).date()
            today = datetime.now(self._KST).date()
            return cached_date >= today
        except Exception:
            return False

    def clear_daily_cache(self) -> int:
        """cache/daily/*.pkl 파일을 모두 삭제한다. 삭제된 파일 수를 반환."""
        count = 0
        for pkl in self._daily_cache_dir.glob("*.pkl"):
            try:
                pkl.unlink(missing_ok=True)
                count += 1
            except Exception as exc:
                append_jsonl_debug("kiwoom_client", "cache_delete_failed", {"path": str(pkl), "error": str(exc)})
        append_jsonl_debug("kiwoom_client", "daily_cache_cleared", {"deleted": count})
        return count

    def get_daily(self, code: str, end_yyyymmdd: str):
        cache_path = self._daily_cache_dir / f"{code}.pkl"
        if cache_path.exists():
            if not self._is_cache_fresh(cache_path):
                cache_path.unlink(missing_ok=True)
                append_jsonl_debug("kiwoom_client", "daily_cache_expired", {"code": code})
            else:
                try:
                    with cache_path.open("rb") as f:
                        obj = pickle.load(f)
                    if self._validate_daily_df(obj):
                        append_jsonl_debug("kiwoom_client", "daily_cache_hit", {"code": code})
                        return obj
                    cache_path.unlink(missing_ok=True)
                    append_jsonl_debug("kiwoom_client", "daily_cache_invalid", {"code": code, "path": str(cache_path)})
                except Exception as exc:
                    append_jsonl_debug("kiwoom_client", "daily_cache_read_failed", {"code": code, "error": str(exc)})
                    try:
                        cache_path.unlink(missing_ok=True)
                    except Exception:
                        pass
        self.ensure_login()
        self._throttle()
        df = self._api().block_request(
            "opt10081",
            종목코드=code,
            기준일자=end_yyyymmdd,
            수정주가구분=1,
            output="주식일봉차트조회",
            next=0,
        )
        if self._validate_daily_df(df):
            try:
                with cache_path.open("wb") as f:
                    pickle.dump(df, f, protocol=pickle.HIGHEST_PROTOCOL)
            except Exception as exc:
                append_jsonl_debug("kiwoom_client", "daily_cache_write_failed", {"code": code, "error": str(exc)})
        else:
            append_jsonl_debug("kiwoom_client", "daily_tr_invalid", {"code": code, "len": int(len(df)) if hasattr(df, "__len__") else None, "cols": list(getattr(df, "columns", []))[:20]})
        return df

    def get_current_price(self, code: str) -> Optional[int]:
        try:
            self.ensure_login()
            self._throttle()
            df = self._api().block_request("opt10001", 종목코드=code, output="주식기본정보", next=0)
            if isinstance(df, pd.DataFrame) and len(df) > 0:
                for c in ["현재가", "close", "종가"]:
                    if c in df.columns:
                        return int(abs(float(str(df[c].iloc[0]).replace(",", "").strip())))
        except Exception as exc:
            append_jsonl_debug("kiwoom_client", "current_price_failed", {"code": code, "error": str(exc)})
        return None

    def _coerce_numeric(self, value: Any) -> Optional[float]:
        try:
            text = str(value).replace(",", "").replace("+", "").strip()
            if not text:
                return None
            return float(text)
        except Exception:
            return None

    def _find_column(self, df: pd.DataFrame, candidates: Sequence[str]) -> Optional[str]:
        for candidate in candidates:
            if candidate in df.columns:
                return candidate
        normalized = {str(col).replace(" ", ""): col for col in df.columns}
        for candidate in candidates:
            match = normalized.get(candidate.replace(" ", ""))
            if match is not None:
                return match
        return None

    def _find_column_contains(self, df: pd.DataFrame, fragments: Sequence[str]) -> Optional[str]:
        wanted = [str(fragment or "").replace(" ", "") for fragment in fragments if str(fragment or "").strip()]
        if not wanted:
            return None
        for col in df.columns:
            normalized = str(col).replace(" ", "")
            if all(fragment in normalized for fragment in wanted):
                return str(col)
        return None

    def _extract_account_overview_cash_fields(self, df: pd.DataFrame) -> Dict[str, Optional[float]]:
        if df is None or df.empty:
            return {
                "deposit": None,
                "orderable_cash": None,
                "withdrawable_cash": None,
                "d2_estimated_cash": None,
            }
        cash_col = self._find_column(df, ["\uc608\uc218\uae08"]) or self._find_column_contains(df, ["\uc608\uc218\uae08"])
        orderable_col = self._find_column(
            df,
            ["\uc8fc\ubb38\uac00\ub2a5\uae08\uc561", "\uc8fc\ubb38\uac00\ub2a5\ud604\uae08", "\uc8fc\ubb38\uac00\ub2a5\uc608\uc218\uae08"],
        ) or self._find_column_contains(df, ["\uc8fc\ubb38\uac00\ub2a5", "\uae08\uc561"])
        withdrawable_col = self._find_column(
            df,
            ["\ucd9c\uae08\uac00\ub2a5\uae08\uc561", "\ucd9c\uae08\uac00\ub2a5\ud604\uae08"],
        ) or self._find_column_contains(df, ["\ucd9c\uae08\uac00\ub2a5", "\uae08\uc561"])
        d2_col = self._find_column(
            df,
            ["d+2\ucd94\uc815\uc608\uc218\uae08", "D+2\ucd94\uc815\uc608\uc218\uae08"],
        ) or self._find_column_contains(df, ["d+2", "\uc608\uc218\uae08"])
        row = df.iloc[0]
        return {
            "deposit": self._coerce_numeric(row[cash_col]) if cash_col else None,
            "orderable_cash": self._coerce_numeric(row[orderable_col]) if orderable_col else None,
            "withdrawable_cash": self._coerce_numeric(row[withdrawable_col]) if withdrawable_col else None,
            "d2_estimated_cash": self._coerce_numeric(row[d2_col]) if d2_col else None,
        }

    def _extract_account_overview_eval_fields(self, df: pd.DataFrame) -> Dict[str, Optional[float]]:
        if df is None or df.empty:
            return {
                "total_buy_amount": None,
                "total_eval_amount": None,
                "total_pnl_amount": None,
                "total_return_pct": None,
            }
        buy_col = self._find_column(df, ["\ucd1d\ub9e4\uc785\uae08\uc561"]) or self._find_column_contains(df, ["\ucd1d\ub9e4\uc785", "\uae08\uc561"])
        eval_col = self._find_column(df, ["\ucd1d\ud3c9\uac00\uae08\uc561"]) or self._find_column_contains(df, ["\ucd1d\ud3c9\uac00", "\uae08\uc561"])
        pnl_col = self._find_column(
            df,
            ["\ucd1d\ud3c9\uac00\uc190\uc775\uae08\uc561", "\ucd1d\uc190\uc775\uae08\uc561"],
        ) or self._find_column_contains(df, ["\uc190\uc775", "\uae08\uc561"])
        return_pct_col = self._find_column(
            df,
            ["\ucd1d\uc218\uc775\ub960(%)", "\ucd1d\uc218\uc775\ub960"],
        ) or self._find_column_contains(df, ["\uc218\uc775\ub960"])
        row = df.iloc[0]
        return {
            "total_buy_amount": self._coerce_numeric(row[buy_col]) if buy_col else None,
            "total_eval_amount": self._coerce_numeric(row[eval_col]) if eval_col else None,
            "total_pnl_amount": self._coerce_numeric(row[pnl_col]) if pnl_col else None,
            "total_return_pct": self._coerce_numeric(row[return_pct_col]) if return_pct_col else None,
        }

    def _block_request_df(self, trcode: str, output: str, **kwargs: Any) -> pd.DataFrame:
        self.ensure_login()
        self._throttle()
        api = self._api()
        normalized_trcode = str(trcode or "").strip().lower()
        timeout_sec = float(kwargs.pop("_timeout_sec", 15.0) or 15.0)
        started_at = time.time()

        if _pykiwoom_parser is None or _pykiwoom_pythoncom is None:
            df = api.block_request(normalized_trcode, output=output, next=0, **kwargs)
            return df if isinstance(df, pd.DataFrame) else pd.DataFrame()

        try:
            lines = _pykiwoom_parser.read_enc(normalized_trcode)
            api.tr_items = _pykiwoom_parser.parse_dat(normalized_trcode, lines)
            api.tr_record = output
            for field_name, field_value in kwargs.items():
                api.SetInputValue(field_name, field_value)
            api.received = False
            api.tr_remained = False
            api.tr_data = None

            append_jsonl_debug(
                "kiwoom_client",
                "tr_request_dispatch",
                {
                    "trcode": normalized_trcode,
                    "output": output,
                    "timeout_sec": timeout_sec,
                },
            )
            ret = api.CommRqData(normalized_trcode, normalized_trcode, 0, "0101")
            append_jsonl_debug(
                "kiwoom_client",
                "tr_request_start",
                {
                    "trcode": normalized_trcode,
                    "output": output,
                    "timeout_sec": timeout_sec,
                    "ret": ret,
                },
            )
            if int(ret or 0) != 0:
                raise RuntimeError(f"CommRqData failed for {normalized_trcode}: ret={ret}")

            deadline = time.monotonic() + timeout_sec
            while not bool(getattr(api, "received", False)):
                _pykiwoom_pythoncom.PumpWaitingMessages()
                if time.monotonic() >= deadline:
                    raise TimeoutError(f"TR timeout for {normalized_trcode} after {timeout_sec:.1f} seconds")
                time.sleep(0.01)

            df = api.tr_data if isinstance(api.tr_data, pd.DataFrame) else pd.DataFrame()
            append_jsonl_debug(
                "kiwoom_client",
                "tr_request_done",
                {
                    "trcode": normalized_trcode,
                    "output": output,
                    "rows": int(len(df)),
                    "elapsed_sec": round(time.time() - started_at, 3),
                    "tr_remained": bool(getattr(api, "tr_remained", False)),
                },
            )
            return df
        except Exception as exc:
            append_jsonl_debug(
                "kiwoom_client",
                "tr_request_failed",
                {
                    "trcode": normalized_trcode,
                    "output": output,
                    "elapsed_sec": round(time.time() - started_at, 3),
                    "error": str(exc),
                },
            )
            raise

    def _df_preview(self, df: pd.DataFrame, limit: int = 3) -> Dict[str, Any]:
        if not isinstance(df, pd.DataFrame):
            return {"type": type(df).__name__}
        return {
            "rows": int(len(df)),
            "columns": [str(col) for col in df.columns.tolist()],
            "head": df.head(limit).to_dict(orient="records"),
        }

    def get_foreign_avg_prices(self, code: str, end_yyyymmdd: str, windows: Sequence[int] = (5, 20, 40)) -> Dict[str, Optional[float]]:
        end_dt = datetime.strptime(end_yyyymmdd, "%Y%m%d")
        results: Dict[str, Optional[float]] = {str(window): None for window in windows}
        tried_inputs: list[dict[str, str]] = []

        for window in windows:
            start_yyyymmdd = (end_dt - timedelta(days=max(30, int(window) * 3))).strftime("%Y%m%d")
            candidate_inputs = [
                {
                    "종목코드": code,
                    "시작일자": start_yyyymmdd,
                    "종료일자": end_yyyymmdd,
                    "기관추정단가구분": "1",
                    "외인추정단가구분": "1",
                    "누적기간": str(window),
                    "기간구분": "0",
                },
                {
                    "종목코드": code,
                    "시작일자": start_yyyymmdd,
                    "종료일자": end_yyyymmdd,
                    "기관추정단가구분": "1",
                    "외인추정단가구분": "1",
                    "누적기간": str(window),
                    "기간구분": "1",
                },
                {
                    "종목코드": code,
                    "시작일자": start_yyyymmdd,
                    "종료일자": end_yyyymmdd,
                    "기관추정단가구분": "",
                    "외인추정단가구분": "",
                    "누적기간": str(window),
                    "기간구분": "0",
                },
            ]

            for request_input in candidate_inputs:
                tried_inputs.append(dict(request_input))
                try:
                    df = self._block_request_df("opt10045", "기관추정평균가", **request_input)
                    append_jsonl_debug(
                        "kiwoom_client",
                        "foreign_avg_price_raw",
                        {"code": code, "window": window, "input": request_input, "preview": self._df_preview(df)},
                    )
                    if df.empty:
                        continue
                    foreign_avg_col = self._find_column(df, ["외인추정평균가"])
                    if foreign_avg_col is None:
                        append_jsonl_debug(
                            "kiwoom_client",
                            "foreign_avg_price_missing_column",
                            {"code": code, "window": window, "columns": list(df.columns)},
                        )
                        continue
                    value = self._coerce_numeric(df.iloc[0][foreign_avg_col])
                    if value is None or value <= 0:
                        continue
                    results[str(window)] = value
                    break
                except Exception as exc:
                    append_jsonl_debug(
                        "kiwoom_client",
                        "foreign_avg_price_request_failed",
                        {"code": code, "window": window, "input": request_input, "error": str(exc)},
                    )

        append_jsonl_debug(
            "kiwoom_client",
            "foreign_avg_price_result",
            {"code": code, "date": end_yyyymmdd, "results": results, "tried_inputs": tried_inputs[:6]},
        )
        return results

    def get_foreign_avg_price_source(self, code: str, end_yyyymmdd: str, count: int = 200) -> pd.DataFrame:
        start_yyyymmdd = (datetime.strptime(end_yyyymmdd, "%Y%m%d") - timedelta(days=max(30, count * 3))).strftime("%Y%m%d")
        candidate_inputs = [
            {
                "종목코드": code,
                "시작일자": start_yyyymmdd,
                "종료일자": end_yyyymmdd,
                "기관추정단가구분": "1",
                "외인추정단가구분": "1",
                "누적기간": str(count),
                "기간구분": "0",
            },
            {
                "종목코드": code,
                "시작일자": start_yyyymmdd,
                "종료일자": end_yyyymmdd,
                "기관추정단가구분": "1",
                "외인추정단가구분": "1",
                "누적기간": str(count),
                "기간구분": "1",
            },
        ]

        for request_input in candidate_inputs:
            try:
                df = self._block_request_df("opt10045", "종목별기관매매추이", **request_input)
                append_jsonl_debug(
                    "kiwoom_client",
                    "foreign_source_raw",
                    {"code": code, "count": count, "input": request_input, "preview": self._df_preview(df)},
                )
                if df.empty:
                    continue
                date_col = self._find_column(df, ["일자"])
                close_col = self._find_column(df, ["종가", "현재가"])
                foreign_cum_col = self._find_column(df, ["외인기간누적"])
                foreign_qty_col = self._find_column(df, ["외인일별순매매수량"])
                limit_ratio_col = self._find_column(df, ["한도소진율"])
                if date_col is None or foreign_qty_col is None:
                    continue

                out = pd.DataFrame()
                out["date"] = df[date_col].astype(str).str.strip()
                if close_col is not None:
                    out["close"] = pd.to_numeric(df[close_col].astype(str).str.replace(",", "", regex=False).str.replace("+", "", regex=False).str.strip(), errors="coerce").abs()
                out["foreign_net_qty"] = pd.to_numeric(df[foreign_qty_col].astype(str).str.replace(",", "", regex=False).str.replace("+", "", regex=False).str.strip(), errors="coerce")
                if foreign_cum_col is not None:
                    out["foreign_cum_net_qty"] = pd.to_numeric(df[foreign_cum_col].astype(str).str.replace(",", "", regex=False).str.replace("+", "", regex=False).str.strip(), errors="coerce")
                if limit_ratio_col is not None:
                    out["foreign_limit_ratio"] = pd.to_numeric(df[limit_ratio_col].astype(str).str.replace(",", "", regex=False).str.replace("+", "", regex=False).str.strip(), errors="coerce")
                out["foreign_net_amt"] = pd.NA
                return out.sort_values("date").reset_index(drop=True)
            except Exception as exc:
                append_jsonl_debug(
                    "kiwoom_client",
                    "foreign_source_request_failed",
                    {"code": code, "count": count, "date": end_yyyymmdd, "input": request_input, "error": str(exc)},
                )

        append_jsonl_debug("kiwoom_client", "foreign_source_unavailable", {"code": code, "count": count, "date": end_yyyymmdd})
        return pd.DataFrame(columns=["date", "foreign_net_qty", "foreign_net_amt"])

    def get_meta_map(self, codes: list[str]) -> Dict[str, Dict[str, Any]]:
        out: Dict[str, Dict[str, Any]] = {}
        for code in codes:
            out[str(code)] = {"name": self.get_name(str(code)), "industry": "", "sub_industry": "", "is_etf": False}
        return out

    def get_account_numbers(self) -> list[str]:
        try:
            connected_before = self.is_connected()
            if not connected_before:
                append_jsonl_debug("kiwoom_client", "account_no_not_connected", self.backend_status())
                # Recover from transient disconnect state when caller expects account list.
                try:
                    self.ensure_login()
                except Exception as exc:
                    append_jsonl_debug("kiwoom_client", "account_no_relogin_failed", {"error": str(exc)})
                    return []

                if not self.is_connected():
                    append_jsonl_debug("kiwoom_client", "account_no_still_disconnected", self.backend_status())
                    return []

            acc = self._api().GetLoginInfo("ACCNO")
            accounts: list[str] = []

            if isinstance(acc, str):
                accounts = [x.strip() for x in acc.split(";") if x.strip()]
            elif isinstance(acc, (list, tuple)):
                accounts = [str(x).strip() for x in acc if str(x).strip()]
            elif acc is None:
                accounts = []
            else:
                text = str(acc).strip()
                if ";" in text:
                    accounts = [x.strip() for x in text.split(";") if x.strip()]
                elif text:
                    accounts = [text]

            append_jsonl_debug(
                "kiwoom_client",
                "account_no_loaded",
                {
                    "backend": self._backend,
                    "connected_before": connected_before,
                    "connected_after": self.is_connected(),
                    "acc_type": type(acc).__name__,
                    "acc_raw": repr(acc),
                    "accounts": accounts,
                    "account_lens": [len(x) for x in accounts],
                },
            )
            return accounts
        except Exception as exc:
            append_jsonl_debug("kiwoom_client", "account_no_failed", {"error": str(exc)})
        return []

    def _find_first_numeric(self, df: pd.DataFrame, candidates: Sequence[str]) -> Optional[float]:
        col = self._find_column(df, candidates)
        if col is None or len(df) == 0:
            return None
        return self._coerce_numeric(df.iloc[0][col])

    def _clean_code(self, value: Any) -> str:
        return str(value or "").strip().replace("A", "")[-6:]

    def _normalize_side(self, order_kind: Any, trade_kind: Any = None) -> str:
        order_text = str(order_kind or "").strip()
        trade_text = str(trade_kind or "").strip()
        merged = f"{order_text} {trade_text}".lower()
        if "매수" in merged or "buy" in merged:
            return "BUY"
        if "매도" in merged or "sell" in merged:
            return "SELL"
        return ""

    def _normalize_order_status(self, status: Any, *, remaining_qty: int, filled_qty: int) -> str:
        status_text = str(status or "").strip()
        lowered = status_text.lower()
        if "거부" in status_text or "reject" in lowered:
            return "REJECTED"
        if "취소" in status_text or "cancel" in lowered:
            return "CANCELLED"
        if remaining_qty <= 0 and filled_qty > 0:
            return "FILLED"
        if filled_qty > 0 and remaining_qty > 0:
            return "PARTIAL"
        return "SUBMITTED"

    def poll_chejan_events(self, *, limit: int = 50) -> list[Dict[str, Any]]:
        events: list[Dict[str, Any]] = []
        for _ in range(max(0, int(limit))):
            try:
                raw = self._chejan_queue.get_nowait()
            except queue.Empty:
                break
            parsed = self._parse_chejan_event(raw)
            if parsed:
                events.append(parsed)
        if events:
            append_jsonl_debug("kiwoom_client", "chejan_events_polled", {"count": len(events), "events": events[:10]})
        return events

    def _parse_chejan_event(self, raw: Dict[str, Any]) -> Dict[str, Any] | None:
        if not isinstance(raw, dict):
            return None
        gubun = str(raw.get("gubun") or "").strip()
        code = self._clean_code(raw.get("9001"))
        order_no = str(raw.get("9203") or "").strip()
        side = self._normalize_side(raw.get("905"), raw.get("907"))
        order_qty = int(abs(self._coerce_numeric(raw.get("900")) or 0))
        remaining_qty = int(abs(self._coerce_numeric(raw.get("902")) or 0))
        filled_qty = int(abs(self._coerce_numeric(raw.get("911")) or 0))
        parsed = {
            "gubun": gubun,
            "code": code,
            "name": str(raw.get("302") or "").strip(),
            "order_no": order_no,
            "original_order_no": str(raw.get("904") or "").strip(),
            "side": side,
            "order_status": self._normalize_order_status(raw.get("913"), remaining_qty=remaining_qty, filled_qty=filled_qty),
            "order_status_raw": str(raw.get("913") or "").strip(),
            "order_qty": order_qty,
            "order_price": self._coerce_numeric(raw.get("901")),
            "filled_qty": filled_qty,
            "remaining_qty": remaining_qty,
            "fill_price": self._coerce_numeric(raw.get("910")),
            "filled_at": str(raw.get("908") or "").strip(),
            "current_price": self._coerce_numeric(raw.get("10")),
            "best_ask": self._coerce_numeric(raw.get("27")),
            "best_bid": self._coerce_numeric(raw.get("28")),
            "holding_qty": int(abs(self._coerce_numeric(raw.get("930")) or 0)),
            "sellable_qty": int(abs(self._coerce_numeric(raw.get("933")) or 0)),
            "avg_price": self._coerce_numeric(raw.get("931")),
            "raw": raw,
        }
        if not parsed["code"] and not parsed["order_no"]:
            return None
        return parsed

    def get_account_overview(self, *, account_no: str, password: str = "") -> Dict[str, Optional[float]]:
        """Account financial snapshot via OPW00001 and OPW00018."""
        result: Dict[str, Optional[float]] = {
            "deposit": None,
            "orderable_cash": None,
            "withdrawable_cash": None,
            "d2_estimated_cash": None,
            "total_eval_amount": None,
            "total_buy_amount": None,
            "total_pnl_amount": None,
            "total_return_pct": None,
        }

        append_jsonl_debug(
            "kiwoom_client",
            "account_overview_start_v3",
            {
                "backend": self._backend,
                "account_no": account_no,
                "account_no_len": len(str(account_no or "")),
                "password_empty": (str(password or "") == ""),
            },
        )

        request_kwargs = {
            "\uacc4\uc88c\ubc88\ud638": account_no,
            "\ube44\ubc00\ubc88\ud638": password,
            "\ube44\ubc00\ubc88\ud638\uc785\ub825\ub9e4\uccb4\uad6c\ubd84": "00",
            "\uc870\ud68c\uad6c\ubd84": "2",
        }

        try:
            df1 = self._block_request_df(
                "opw00001",
                "\uc608\uc218\uae08\uc0c1\uc138\ud604\ud669",
                _timeout_sec=25.0,
                **request_kwargs,
            )
            result.update(self._extract_account_overview_cash_fields(df1))
            append_jsonl_debug("kiwoom_client", "account_overview_opw00001_v3", {"account_no": account_no, "preview": self._df_preview(df1)})
        except Exception as exc:
            append_jsonl_debug("kiwoom_client", "account_overview_opw00001_failed_v3", {"account_no": account_no, "error": str(exc)})

        try:
            df2 = self._block_request_df(
                "opw00018",
                "\uacc4\uc88c\ud3c9\uac00\uacb0\uacfc",
                _timeout_sec=30.0,
                **request_kwargs,
            )
            result.update(self._extract_account_overview_eval_fields(df2))
            append_jsonl_debug("kiwoom_client", "account_overview_opw00018_v3", {"account_no": account_no, "preview": self._df_preview(df2)})
        except Exception as exc:
            append_jsonl_debug("kiwoom_client", "account_overview_opw00018_failed_v3", {"account_no": account_no, "error": str(exc)})

        return result

    def get_account_holdings(self, *, account_no: str, password: str = "") -> list[Dict[str, Any]]:
        self.ensure_login()
        df = self._block_request_df(
            "opw00018",
            "계좌평가결과",
            계좌번호=account_no,
            비밀번호=password,
            비밀번호입력매체구분="00",
            조회구분="2",
            거래소구분="0",
        )
        append_jsonl_debug(
            "kiwoom_client",
            "account_holdings_raw",
            {"account_no": account_no, "preview": self._df_preview(df)},
        )
        if df is None or df.empty:
            return []

        code_col = self._find_column(df, ["종목번호", "종목코드", "코드"])
        name_col = self._find_column(df, ["종목명", "한글명", "종목이름"])
        qty_col = self._find_column(df, ["보유수량", "수량"])
        avg_col = self._find_column(df, ["평균단가", "매입가", "매입단가"])
        current_col = self._find_column(df, ["현재가", "종가"])
        pnl_pct_col = self._find_column(df, ["수익률(%)", "수익률", "손익률"])
        pnl_amt_col = self._find_column(df, ["평가손익", "평가손익금액", "손익금액"])

        if code_col is None or qty_col is None:
            return []

        rows: list[Dict[str, Any]] = []
        for _, raw in df.iterrows():
            raw_code = str(raw.get(code_col, "") or "").strip()
            if not raw_code:
                continue
            normalized_code = raw_code.replace("A", "").strip()[-6:]
            qty_value = self._coerce_numeric(raw.get(qty_col))
            qty = int(abs(qty_value or 0))
            if not normalized_code or qty <= 0:
                continue

            rows.append(
                {
                    "code": normalized_code,
                    "name": str(raw.get(name_col, "") or normalized_code).strip() if name_col else normalized_code,
                    "qty": qty,
                    "avg_price": self._coerce_numeric(raw.get(avg_col)) if avg_col else None,
                    "current_price": self._coerce_numeric(raw.get(current_col)) if current_col else None,
                    "unrealized_pct": self._coerce_numeric(raw.get(pnl_pct_col)) if pnl_pct_col else None,
                    "unrealized_pnl": self._coerce_numeric(raw.get(pnl_amt_col)) if pnl_amt_col else None,
                }
            )

        append_jsonl_debug(
            "kiwoom_client",
            "account_holdings_loaded",
            {"account_no": account_no, "count": len(rows)},
        )
        return rows

    def get_account_holdings(self, *, account_no: str, password: str = "") -> list[Dict[str, Any]]:
        self.ensure_login()
        df = self._block_request_df(
            "opw00018",
            "계좌평가결과",
            계좌번호=account_no,
            비밀번호=password,
            비밀번호입력매체구분="00",
            조회구분="2",
        )
        append_jsonl_debug(
            "kiwoom_client",
            "account_holdings_raw_v2",
            {"account_no": account_no, "preview": self._df_preview(df)},
        )
        if df is None or df.empty:
            return []

        code_col = self._find_column(df, ["종목번호", "종목코드", "코드"])
        name_col = self._find_column(df, ["종목명", "한글명", "종목이름"])
        qty_col = self._find_column(df, ["보유수량", "수량"])
        sellable_qty_col = self._find_column(df, ["매도가능수량", "주문가능수량", "매매가능수량"])
        avg_col = self._find_column(df, ["평균단가", "매입가", "매입단가"])
        current_col = self._find_column(df, ["현재가", "종가"])
        pnl_pct_col = self._find_column(df, ["수익률(%)", "수익률", "손익률"])
        pnl_amt_col = self._find_column(df, ["평가손익", "평가손익금액", "손익금액"])

        if code_col is None or qty_col is None:
            return []

        rows: list[Dict[str, Any]] = []
        for _, raw in df.iterrows():
            raw_code = str(raw.get(code_col, "") or "").strip()
            if not raw_code:
                continue
            normalized_code = raw_code.replace("A", "").strip()[-6:]
            qty = int(abs(self._coerce_numeric(raw.get(qty_col)) or 0))
            sellable_qty = int(abs(self._coerce_numeric(raw.get(sellable_qty_col)) or qty)) if sellable_qty_col else qty
            if not normalized_code or qty <= 0:
                continue

            rows.append(
                {
                    "code": normalized_code,
                    "name": str(raw.get(name_col, "") or normalized_code).strip() if name_col else normalized_code,
                    "qty": qty,
                    "sellable_qty": min(sellable_qty, qty),
                    "avg_price": self._coerce_numeric(raw.get(avg_col)) if avg_col else None,
                    "current_price": self._coerce_numeric(raw.get(current_col)) if current_col else None,
                    "unrealized_pct": self._coerce_numeric(raw.get(pnl_pct_col)) if pnl_pct_col else None,
                    "unrealized_pnl": self._coerce_numeric(raw.get(pnl_amt_col)) if pnl_amt_col else None,
                }
            )

        append_jsonl_debug(
            "kiwoom_client",
            "account_holdings_loaded_v2",
            {"account_no": account_no, "count": len(rows)},
        )
        return rows

    def get_account_holdings(self, *, account_no: str, password: str = "") -> list[Dict[str, Any]]:
        self.ensure_login()
        df = self._block_request_df(
            "opw00018",
            "\uacc4\uc88c\ud3c9\uac00\uc794\uace0\uac1c\ubcc4\ud569\uc0b0",
            **{
                "\uacc4\uc88c\ubc88\ud638": account_no,
                "\ube44\ubc00\ubc88\ud638": password,
                "\ube44\ubc00\ubc88\ud638\uc785\ub825\ub9e4\uccb4\uad6c\ubd84": "00",
                "\uc870\ud68c\uad6c\ubd84": "2",
            },
        )
        append_jsonl_debug(
            "kiwoom_client",
            "account_holdings_raw_v3",
            {"account_no": account_no, "preview": self._df_preview(df)},
        )
        if df is None or df.empty:
            return []

        code_col = self._find_column(df, ["\uc885\ubaa9\ubc88\ud638", "\uc885\ubaa9\ucf54\ub4dc", "\ucf54\ub4dc"])
        name_col = self._find_column(df, ["\uc885\ubaa9\uba85", "\uc885\ubaa9\uc774\ub984"])
        qty_col = self._find_column(df, ["\ubcf4\uc720\uc218\ub7c9", "\uc218\ub7c9"])
        sellable_qty_col = self._find_column(df, ["\ub9e4\ub9e4\uac00\ub2a5\uc218\ub7c9", "\ub9e4\ub3c4\uac00\ub2a5\uc218\ub7c9", "\uc8fc\ubb38\uac00\ub2a5\uc218\ub7c9"])
        avg_col = self._find_column(df, ["\ud3c9\uade0\ub2e8\uac00", "\ub9e4\uc785\uac00", "\ub9e4\uc785\ub2e8\uac00"])
        current_col = self._find_column(df, ["\ud604\uc7ac\uac00", "\uc885\uac00"])
        pnl_pct_col = self._find_column(df, ["\uc218\uc775\ub960(%)", "\uc218\uc775\ub960"])
        pnl_amt_col = self._find_column(df, ["\ud3c9\uac00\uc190\uc775", "\ud3c9\uac00\uc190\uc775\uae08\uc561", "\uc190\uc775\uae08\uc561"])

        if code_col is None or qty_col is None:
            return []

        rows: list[Dict[str, Any]] = []
        for _, raw in df.iterrows():
            raw_code = str(raw.get(code_col, "") or "").strip()
            if not raw_code:
                continue
            normalized_code = raw_code.replace("A", "").strip()[-6:]
            qty = int(abs(self._coerce_numeric(raw.get(qty_col)) or 0))
            sellable_qty = int(abs(self._coerce_numeric(raw.get(sellable_qty_col)) or qty)) if sellable_qty_col else qty
            if not normalized_code or qty <= 0:
                continue

            rows.append(
                {
                    "code": normalized_code,
                    "name": str(raw.get(name_col, "") or normalized_code).strip() if name_col else normalized_code,
                    "qty": qty,
                    "sellable_qty": min(sellable_qty, qty),
                    "avg_price": self._coerce_numeric(raw.get(avg_col)) if avg_col else None,
                    "current_price": self._coerce_numeric(raw.get(current_col)) if current_col else None,
                    "unrealized_pct": self._coerce_numeric(raw.get(pnl_pct_col)) if pnl_pct_col else None,
                    "unrealized_pnl": self._coerce_numeric(raw.get(pnl_amt_col)) if pnl_amt_col else None,
                }
            )

        append_jsonl_debug(
            "kiwoom_client",
            "account_holdings_loaded_v3",
            {"account_no": account_no, "count": len(rows)},
        )
        return rows

    def get_open_orders(self, *, account_no: str) -> list[Dict[str, Any]]:
        self.ensure_login()
        df = self._block_request_df(
            "opt10075",
            "미체결",
            계좌번호=account_no,
            전체종목구분="0",
            매매구분="0",
            종목코드="",
            체결구분="0",
            거래소구분="0",
        )
        append_jsonl_debug(
            "kiwoom_client",
            "open_orders_raw",
            {"account_no": account_no, "preview": self._df_preview(df)},
        )
        if df is None or df.empty:
            return []

        rows: list[Dict[str, Any]] = []
        for _, raw in df.iterrows():
            code = self._normalize_code(raw.get(self._find_column(df, ["종목코드"])))
            order_no = self._clean_text(raw.get(self._find_column(df, ["주문번호"])))
            action = self._normalize_order_action(raw.get(self._find_column(df, ["주문구분"])), raw.get(self._find_column(df, ["매매구분"])))
            remaining_qty = int(abs(self._coerce_numeric(raw.get(self._find_column(df, ["미체결수량"]))) or 0))
            order_qty = int(abs(self._coerce_numeric(raw.get(self._find_column(df, ["주문수량"]))) or 0))
            filled_qty = max(order_qty - remaining_qty, 0)
            if not code or not order_no:
                continue
            rows.append(
                {
                    "source": "opt10075",
                    "account_no": account_no,
                    "order_no": order_no,
                    "original_order_no": self._clean_text(raw.get(self._find_column(df, ["원주문번호"]))),
                    "code": code,
                    "name": self._clean_text(raw.get(self._find_column(df, ["종목명"]))) or code,
                    "action": action,
                    "order_status": self._clean_text(raw.get(self._find_column(df, ["주문상태"]))),
                    "order_qty": order_qty,
                    "remaining_qty": remaining_qty,
                    "filled_qty_total": filled_qty,
                    "submitted_price": self._coerce_numeric(raw.get(self._find_column(df, ["주문가격"]))),
                    "fill_price": self._coerce_numeric(raw.get(self._find_column(df, ["체결가", "단위체결가"]))),
                    "last_fill_qty": self._coerce_numeric(raw.get(self._find_column(df, ["체결량", "단위체결량"]))),
                    "order_time": self._clean_text(raw.get(self._find_column(df, ["시간"]))),
                }
            )
        append_jsonl_debug("kiwoom_client", "open_orders_loaded", {"account_no": account_no, "count": len(rows)})
        return rows

    def get_recent_order_history(self, *, account_no: str, password: str = "", order_date: str | None = None) -> list[Dict[str, Any]]:
        self.ensure_login()
        rows: list[Dict[str, Any]] = []

        df_exec = self._block_request_df(
            "opt10076",
            "체결",
            종목코드="",
            조회구분="0",
            매도수구분="0",
            계좌번호=account_no,
            비밀번호=password,
            주문번호="",
            체결구분="0",
            거래소구분="0",
        )
        append_jsonl_debug(
            "kiwoom_client",
            "recent_order_history_raw_opt10076",
            {"account_no": account_no, "preview": self._df_preview(df_exec)},
        )
        if isinstance(df_exec, pd.DataFrame) and not df_exec.empty:
            for _, raw in df_exec.iterrows():
                code = self._normalize_code(raw.get(self._find_column(df_exec, ["종목코드"])))
                order_no = self._clean_text(raw.get(self._find_column(df_exec, ["주문번호"])))
                if not code or not order_no:
                    continue
                order_qty = int(abs(self._coerce_numeric(raw.get(self._find_column(df_exec, ["주문수량"]))) or 0))
                filled_qty = int(abs(self._coerce_numeric(raw.get(self._find_column(df_exec, ["체결량"]))) or 0))
                remaining_qty = int(abs(self._coerce_numeric(raw.get(self._find_column(df_exec, ["미체결수량"]))) or 0))
                rows.append(
                    {
                        "source": "opt10076",
                        "account_no": account_no,
                        "order_no": order_no,
                        "original_order_no": self._clean_text(raw.get(self._find_column(df_exec, ["원주문번호"]))),
                        "code": code,
                        "name": self._clean_text(raw.get(self._find_column(df_exec, ["종목명"]))) or code,
                        "action": self._normalize_order_action(raw.get(self._find_column(df_exec, ["주문구분"])), raw.get(self._find_column(df_exec, ["매매구분"]))),
                        "order_status": self._clean_text(raw.get(self._find_column(df_exec, ["주문상태"]))),
                        "order_qty": order_qty,
                        "remaining_qty": remaining_qty,
                        "filled_qty_total": max(filled_qty, order_qty - remaining_qty, 0),
                        "submitted_price": self._coerce_numeric(raw.get(self._find_column(df_exec, ["주문가격"]))),
                        "fill_price": self._coerce_numeric(raw.get(self._find_column(df_exec, ["체결가"]))),
                        "last_fill_qty": filled_qty,
                        "order_time": self._clean_text(raw.get(self._find_column(df_exec, ["주문시간"]))),
                    }
                )

        trade_date = str(order_date or datetime.now(timezone(timedelta(hours=9))).strftime("%Y%m%d"))
        df_detail = self._block_request_df(
            "opw00007",
            "계좌별주문체결내역상세",
            주문일자=trade_date,
            계좌번호=account_no,
            비밀번호=password,
            비밀번호입력매체구분="00",
            조회구분="4",
            주식채권구분="0",
            매도수구분="0",
            종목코드="",
            시작주문번호="",
            거래소구분="0",
        )
        append_jsonl_debug(
            "kiwoom_client",
            "recent_order_history_raw_opw00007",
            {"account_no": account_no, "order_date": trade_date, "preview": self._df_preview(df_detail)},
        )
        if isinstance(df_detail, pd.DataFrame) and not df_detail.empty:
            for _, raw in df_detail.iterrows():
                code = self._normalize_code(raw.get(self._find_column(df_detail, ["종목번호"])))
                order_no = self._clean_text(raw.get(self._find_column(df_detail, ["주문번호"])))
                if not code or not order_no:
                    continue
                order_qty = int(abs(self._coerce_numeric(raw.get(self._find_column(df_detail, ["주문수량"]))) or 0))
                filled_qty = int(abs(self._coerce_numeric(raw.get(self._find_column(df_detail, ["체결수량"]))) or 0))
                remaining_qty = int(abs(self._coerce_numeric(raw.get(self._find_column(df_detail, ["주문잔량"]))) or 0))
                rows.append(
                    {
                        "source": "opw00007",
                        "account_no": account_no,
                        "order_no": order_no,
                        "original_order_no": self._clean_text(raw.get(self._find_column(df_detail, ["원주문"]))),
                        "code": code,
                        "name": self._clean_text(raw.get(self._find_column(df_detail, ["종목명"]))) or code,
                        "action": self._normalize_order_action(raw.get(self._find_column(df_detail, ["주문구분"])), raw.get(self._find_column(df_detail, ["매매구분"]))),
                        "order_status": self._clean_text(raw.get(self._find_column(df_detail, ["접수구분"]))),
                        "order_qty": order_qty,
                        "remaining_qty": remaining_qty,
                        "filled_qty_total": max(filled_qty, order_qty - remaining_qty, 0),
                        "submitted_price": self._coerce_numeric(raw.get(self._find_column(df_detail, ["주문단가"]))),
                        "fill_price": self._coerce_numeric(raw.get(self._find_column(df_detail, ["체결단가"]))),
                        "last_fill_qty": filled_qty,
                        "order_time": self._clean_text(raw.get(self._find_column(df_detail, ["주문시간"]))),
                    }
                )

        deduped: Dict[str, Dict[str, Any]] = {}
        for row in rows:
            key = f"{row.get('order_no')}::{row.get('code')}::{row.get('action')}"
            existing = deduped.get(key)
            if existing is None:
                deduped[key] = row
                continue
            if int(row.get("filled_qty_total") or 0) >= int(existing.get("filled_qty_total") or 0):
                merged = dict(existing)
                merged.update({k: v for k, v in row.items() if v not in (None, "", 0)})
                deduped[key] = merged
        result = list(deduped.values())
        append_jsonl_debug("kiwoom_client", "recent_order_history_loaded", {"account_no": account_no, "count": len(result)})
        return result

    def get_account_open_orders(self, *, account_no: str) -> list[Dict[str, Any]]:
        self.ensure_login()
        df = self._block_request_df(
            "opt10075",
            "미체결",
            계좌번호=account_no,
            전체종목구분="0",
            매매구분="0",
            종목코드="",
            체결구분="0",
            거래소구분="0",
        )
        append_jsonl_debug(
            "kiwoom_client",
            "account_open_orders_raw",
            {"account_no": account_no, "preview": self._df_preview(df)},
        )
        if df is None or df.empty:
            return []

        order_no_col = self._find_column(df, ["주문번호"])
        code_col = self._find_column(df, ["종목코드"])
        name_col = self._find_column(df, ["종목명"])
        status_col = self._find_column(df, ["주문상태"])
        side_col = self._find_column(df, ["주문구분", "매매구분"])
        order_qty_col = self._find_column(df, ["주문수량"])
        order_price_col = self._find_column(df, ["주문가격"])
        remaining_qty_col = self._find_column(df, ["미체결수량"])
        filled_qty_col = self._find_column(df, ["체결량"])
        fill_price_col = self._find_column(df, ["체결가", "단위체결가"])
        time_col = self._find_column(df, ["시간"])

        rows: list[Dict[str, Any]] = []
        for _, raw in df.iterrows():
            order_no = str(raw.get(order_no_col, "") or "").strip() if order_no_col else ""
            code = self._clean_code(raw.get(code_col)) if code_col else ""
            if not order_no and not code:
                continue
            order_qty = int(abs(self._coerce_numeric(raw.get(order_qty_col)) or 0)) if order_qty_col else 0
            remaining_qty = int(abs(self._coerce_numeric(raw.get(remaining_qty_col)) or 0)) if remaining_qty_col else 0
            filled_qty = int(abs(self._coerce_numeric(raw.get(filled_qty_col)) or 0)) if filled_qty_col else max(0, order_qty - remaining_qty)
            rows.append(
                {
                    "order_no": order_no,
                    "code": code,
                    "name": str(raw.get(name_col, "") or code).strip() if name_col else code,
                    "side": self._normalize_side(raw.get(side_col), raw.get(side_col)),
                    "order_status_raw": str(raw.get(status_col, "") or "").strip() if status_col else "",
                    "order_status": self._normalize_order_status(raw.get(status_col), remaining_qty=remaining_qty, filled_qty=filled_qty),
                    "order_qty": order_qty,
                    "order_price": self._coerce_numeric(raw.get(order_price_col)) if order_price_col else None,
                    "remaining_qty": remaining_qty,
                    "filled_qty": filled_qty,
                    "fill_price": self._coerce_numeric(raw.get(fill_price_col)) if fill_price_col else None,
                    "time": str(raw.get(time_col, "") or "").strip() if time_col else "",
                }
            )

        append_jsonl_debug("kiwoom_client", "account_open_orders_loaded", {"account_no": account_no, "count": len(rows)})
        return rows
