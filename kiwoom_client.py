from __future__ import annotations

import os
import pickle
import queue
import time
import struct
import sys
import shutil
import threading
import contextlib
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Optional, Sequence

import pandas as pd

_WIN32_GUI_AVAILABLE = False
_WIN32_GUI_IMPORT_ERROR = ""
try:
    import win32api as _win32api
    import win32con as _win32con
    import win32gui as _win32gui

    _WIN32_GUI_AVAILABLE = True
except Exception as exc:
    _WIN32_GUI_IMPORT_ERROR = str(exc)
    _win32api = None
    _win32con = None
    _win32gui = None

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
        def CommConnect(self, _block=True):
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


def _normalize_window_text(value: Any) -> str:
    text = str(value or "").strip().lower()
    return (
        text.replace(" ", "")
        .replace("\t", "")
        .replace("&", "")
        .replace("_", "")
        .replace("-", "")
    )


def _safe_window_text(hwnd: int) -> str:
    if not _WIN32_GUI_AVAILABLE:
        return ""
    with contextlib.suppress(Exception):
        return str(_win32gui.GetWindowText(hwnd) or "")
    return ""


def _safe_class_name(hwnd: int) -> str:
    if not _WIN32_GUI_AVAILABLE:
        return ""
    with contextlib.suppress(Exception):
        return str(_win32gui.GetClassName(hwnd) or "")
    return ""


def _enum_top_windows() -> list[int]:
    if not _WIN32_GUI_AVAILABLE:
        return []
    handles: list[int] = []
    with contextlib.suppress(Exception):
        _win32gui.EnumWindows(lambda hwnd, acc: acc.append(int(hwnd)), handles)
    return handles


def _enum_child_windows(hwnd: int) -> list[int]:
    if not _WIN32_GUI_AVAILABLE:
        return []
    handles: list[int] = []
    with contextlib.suppress(Exception):
        _win32gui.EnumChildWindows(hwnd, lambda child, acc: acc.append(int(child)), handles)
    return handles


def _is_window_visible(hwnd: int) -> bool:
    if not _WIN32_GUI_AVAILABLE:
        return False
    with contextlib.suppress(Exception):
        return bool(_win32gui.IsWindowVisible(hwnd))
    return False


def _is_window_enabled(hwnd: int) -> bool:
    if not _WIN32_GUI_AVAILABLE:
        return False
    with contextlib.suppress(Exception):
        return bool(_win32gui.IsWindowEnabled(hwnd))
    return False


def _is_interactive_window(hwnd: int) -> bool:
    return _is_window_visible(hwnd) and _is_window_enabled(hwnd)


def _get_dlg_item(hwnd: int, control_id: int) -> int:
    if not _WIN32_GUI_AVAILABLE:
        return 0
    with contextlib.suppress(Exception):
        return int(_win32gui.GetDlgItem(hwnd, int(control_id)) or 0)
    return 0


def _env_flag_enabled(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return bool(default)
    return str(raw).strip().lower() in {"1", "true", "yes", "y", "on"}


def _control_snapshot(hwnd: int) -> dict[str, Any]:
    visible = False
    enabled = False
    ctrl_id = None
    if _WIN32_GUI_AVAILABLE:
        visible = _is_window_visible(hwnd)
        enabled = _is_window_enabled(hwnd)
        with contextlib.suppress(Exception):
            ctrl_id = int(_win32gui.GetDlgCtrlID(hwnd))
    return {
        "hwnd": int(hwnd),
        "class_name": _safe_class_name(hwnd),
        "text": _safe_window_text(hwnd),
        "visible": visible,
        "enabled": enabled,
        "control_id": ctrl_id,
    }


def _dialog_controls(hwnd: int) -> list[dict[str, Any]]:
    return [_control_snapshot(child) for child in _enum_child_windows(hwnd)]


def _capture_debug_window_screenshot(prefix: str, hwnd: int = 0) -> str:
    output_dir = Path("C:/DeVelop/KIWOM/tmp/window_captures")
    with contextlib.suppress(Exception):
        output_dir.mkdir(parents=True, exist_ok=True)
        from PyQt5.QtWidgets import QApplication

        app = QApplication.instance()
        if app is None:
            return ""
        screen = app.primaryScreen()
        if screen is None:
            return ""
        target_hwnd = int(hwnd or 0)
        pixmap = screen.grabWindow(target_hwnd)
        if pixmap.isNull() and target_hwnd:
            pixmap = screen.grabWindow(0)
        if pixmap.isNull():
            return ""
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        path = output_dir / f"{prefix}_{stamp}.png"
        if pixmap.save(str(path), "PNG"):
            return str(path)
    return ""


def _attach_debug_screenshot(payload: dict[str, Any], prefix: str, hwnd: int = 0) -> None:
    screenshot_path = _capture_debug_window_screenshot(prefix, hwnd=hwnd)
    if screenshot_path:
        payload.setdefault("screenshots", []).append(screenshot_path)


def _is_account_dialog_structure(class_name: str, controls: list[dict[str, Any]]) -> bool:
    if class_name != "#32770":
        return False
    edit_count = sum(
        1 for item in controls
        if str(item.get("class_name") or "").lower() == "edit" and item.get("enabled")
    )
    combo_count = sum(
        1 for item in controls
        if str(item.get("class_name") or "").lower() == "combobox" and item.get("enabled")
    )
    button_texts = [
        str(item.get("text") or "")
        for item in controls
        if str(item.get("class_name") or "").lower() == "button" and item.get("enabled")
    ]
    normalized_button_texts = [_normalize_window_text(text) for text in button_texts]
    has_auto = any("auto" in text for text in normalized_button_texts)
    has_register = any(("save" in text) or ("등록" in raw_text) for text, raw_text in zip(normalized_button_texts, button_texts))
    return bool(edit_count >= 1 and combo_count >= 1 and has_auto and has_register)


def _find_window_by_caption(caption: str) -> int:
    if not _WIN32_GUI_AVAILABLE:
        return 0
    normalized_caption = _normalize_window_text(caption)
    with contextlib.suppress(Exception):
        hwnd = int(_win32gui.FindWindow(None, caption))
        if hwnd:
            return hwnd
    for hwnd in _enum_top_windows():
        title = _safe_window_text(hwnd)
        if normalized_caption and normalized_caption in _normalize_window_text(title):
            return int(hwnd)
    return 0


def _window_candidate_score(title: str, class_name: str, controls: list[dict[str, Any]]) -> int:
    normalized_title = _normalize_window_text(title)
    score = 0
    if class_name == "#32770":
        score += 2
    for keyword in ("계좌비밀번호", "계좌비번", "비밀번호저장", "accountpassword", "saveaccountpassword"):
        if keyword in normalized_title:
            score += 9
    if "openapi" in normalized_title or "openapi+" in normalized_title:
        score += 2
    if "계좌" in title and "비밀번호" in title:
        score += 6
    button_texts = [_normalize_window_text(item.get("text")) for item in controls if str(item.get("class_name") or "").lower() == "button"]
    if any("auto" in text for text in button_texts):
        score += 6
    if any(("등록" in str(item.get("text") or "")) or ("save" in _normalize_window_text(item.get("text"))) for item in controls):
        score += 4
    if any(str(item.get("class_name") or "").lower() == "edit" and item.get("enabled") for item in controls):
        score += 3
    return score


def _find_best_account_dialog() -> tuple[int | None, list[dict[str, Any]], list[dict[str, Any]]]:
    candidates: list[dict[str, Any]] = []
    for hwnd in _enum_top_windows():
        title = _safe_window_text(hwnd)
        class_name = _safe_class_name(hwnd)
        if not title and class_name != "#32770":
            continue
        controls = _dialog_controls(hwnd)
        score = _window_candidate_score(title, class_name, controls)
        if not _is_account_dialog_structure(class_name, controls) and score < 15:
            continue
        candidates.append(
            {
                "hwnd": int(hwnd),
                "title": title,
                "class_name": class_name,
                "score": score,
                "controls": controls,
            }
        )
    candidates.sort(key=lambda item: int(item.get("score", 0)), reverse=True)
    if not candidates:
        return None, [], []
    best = candidates[0]
    return int(best["hwnd"]), list(best.get("controls") or []), candidates[:5]


def _find_best_login_dialog() -> tuple[int | None, list[dict[str, Any]], list[dict[str, Any]]]:
    candidates: list[dict[str, Any]] = []
    for hwnd in _enum_top_windows():
        if not _is_interactive_window(hwnd):
            continue
        title = _safe_window_text(hwnd)
        class_name = _safe_class_name(hwnd)
        controls = _dialog_controls(hwnd)
        control_ids = {int(item.get("control_id") or 0) for item in controls if item.get("control_id") is not None}
        button_ids = {
            int(item.get("control_id") or 0)
            for item in controls
            if str(item.get("class_name") or "").lower() == "button"
        }
        edit_count = sum(
            1 for item in controls if str(item.get("class_name") or "").lower() == "edit" and item.get("enabled")
        )
        normalized_title = _normalize_window_text(title)
        has_named_login_window = any(token in normalized_title for token in ("openapi", "login", "kiwoom"))
        has_strong_login_controls = 0x3E8 in control_ids and 0x3E9 in control_ids and 0x1 in button_ids
        has_generic_login_shape = has_named_login_window and edit_count >= 2 and 0x1 in button_ids
        if not has_strong_login_controls and not has_generic_login_shape:
            continue
        score = 0
        if class_name == "#32770":
            score += 2
        if has_named_login_window:
            score += 4
        if 0x3E8 in control_ids and 0x3E9 in control_ids:
            score += 10
        if 0x3EA in control_ids:
            score += 2
        if 0x1 in button_ids:
            score += 4
        if edit_count:
            score += 2
        if score <= 0:
            continue
        candidates.append(
            {
                "hwnd": int(hwnd),
                "title": title,
                "class_name": class_name,
                "score": score,
                "controls": controls,
            }
        )
    candidates.sort(key=lambda item: int(item.get("score", 0)), reverse=True)
    if not candidates:
        return None, [], []
    best = candidates[0]
    return int(best["hwnd"]), list(best.get("controls") or []), candidates[:5]


def _top_window_snapshots(limit: int = 12) -> list[dict[str, Any]]:
    snapshots: list[dict[str, Any]] = []
    for hwnd in _enum_top_windows():
        title = _safe_window_text(hwnd)
        class_name = _safe_class_name(hwnd)
        if not title and class_name not in {"#32770", "Qt5152QWindowIcon"}:
            continue
        normalized_title = _normalize_window_text(title)
        if not (
            "open" in normalized_title
            or "api" in normalized_title
            or "login" in normalized_title
            or "kiwoom" in normalized_title
            or class_name in {"#32770", "Qt5152QWindowIcon"}
        ):
            continue
        snapshots.append(
            {
                "hwnd": int(hwnd),
                "title": title,
                "class_name": class_name,
                "visible": bool(_win32gui.IsWindowVisible(hwnd)) if _WIN32_GUI_AVAILABLE else False,
                "enabled": bool(_win32gui.IsWindowEnabled(hwnd)) if _WIN32_GUI_AVAILABLE else False,
                "controls": [
                    {
                        "control_id": item.get("control_id"),
                        "class_name": item.get("class_name"),
                        "text": item.get("text"),
                        "visible": item.get("visible"),
                        "enabled": item.get("enabled"),
                    }
                    for item in _dialog_controls(hwnd)[:20]
                ],
            }
        )
        if len(snapshots) >= max(1, int(limit)):
            break
    return snapshots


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

    strict_account_query_errors = True

    def __init__(self) -> None:
        self.kiwoom = None
        self._owner_thread_id = threading.get_ident()
        self._chejan_queue: queue.Queue[dict[str, Any]] = queue.Queue()
        self._backend = "real" if _KIWOOM_AVAILABLE else "mock"
        self._last_tr_ts = 0.0
        self._min_tr_interval = 0.30
        self._last_receive_msg: dict[str, Any] | None = None
        self._foreign_buy_source_cache: dict[tuple[str, str, int], pd.DataFrame] = {}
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
            "monotonic_ts": time.monotonic(),
        }
        self._last_receive_msg = payload
        append_jsonl_debug("kiwoom_client", "receive_msg", payload)

    def _recent_tr_failure_message(self, *, trcode: str, request_started_monotonic: float) -> str | None:
        payload = self._last_receive_msg if isinstance(self._last_receive_msg, dict) else None
        if not payload:
            return None
        try:
            msg_monotonic = float(payload.get("monotonic_ts") or 0.0)
        except (TypeError, ValueError):
            msg_monotonic = 0.0
        if msg_monotonic < float(request_started_monotonic or 0.0):
            return None
        payload_trcode = str(payload.get("trcode") or payload.get("rqname") or "").strip().lower()
        normalized_trcode = str(trcode or "").strip().lower()
        if payload_trcode and normalized_trcode and payload_trcode != normalized_trcode:
            return None
        message = str(payload.get("msg") or "").strip()
        normalized_message = _normalize_window_text(message)
        if not normalized_message:
            return None
        password_error_tokens = (
            "비밀번호오류",
            "비밀번호불일치",
            "계좌비밀번호오류",
            "계좌비밀번호없음",
            "계좌비밀번호를입력",
            "조회비밀번호",
            "비밀번호확인",
        )
        if "-301" in message or any(token in normalized_message for token in password_error_tokens):
            return "Account password was rejected by Kiwoom. Check the 4-digit inquiry password and the Kiwoom account password window AUTO setting."
        return None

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

    def _set_foreground_window(self, hwnd: int) -> None:
        if not _WIN32_GUI_AVAILABLE:
            return
        with contextlib.suppress(Exception):
            _win32gui.ShowWindow(hwnd, _win32con.SW_RESTORE)
        with contextlib.suppress(Exception):
            _win32gui.BringWindowToTop(hwnd)
        with contextlib.suppress(Exception):
            _win32gui.SetForegroundWindow(hwnd)

    def _process_qt_events(self) -> None:
        app = _ensure_qt_application_main_thread()
        if app is None:
            return
        with contextlib.suppress(Exception):
            app.processEvents()
        if _pykiwoom_pythoncom is not None:
            with contextlib.suppress(Exception):
                _pykiwoom_pythoncom.PumpWaitingMessages()

    def _set_edit_text(self, hwnd: int, value: str) -> None:
        if not _WIN32_GUI_AVAILABLE:
            return
        with contextlib.suppress(Exception):
            _win32gui.SendMessage(hwnd, _win32con.WM_SETTEXT, 0, str(value))
        with contextlib.suppress(Exception):
            _win32api.Sleep(120)

    def _click_button(self, hwnd: int) -> None:
        if not _WIN32_GUI_AVAILABLE:
            return
        with contextlib.suppress(Exception):
            _win32gui.SendMessage(hwnd, _win32con.BM_CLICK, 0, 0)
        with contextlib.suppress(Exception):
            _win32api.Sleep(220)

    def _combobox_item_count(self, hwnd: int) -> int:
        if not _WIN32_GUI_AVAILABLE:
            return 0
        with contextlib.suppress(Exception):
            count = int(_win32gui.SendMessage(hwnd, _win32con.CB_GETCOUNT, 0, 0))
            return max(0, count)
        return 0

    def _close_dialog_by_button(self, hwnd: int, controls: list[dict[str, Any]]) -> bool:
        closers = {"닫기", "close", "취소", "cancel", "확인", "ok"}
        button = next(
            (
                item for item in controls
                if str(item.get("class_name") or "").lower() == "button"
                and item.get("enabled")
                and _normalize_window_text(item.get("text")) in closers
            ),
            None,
        )
        if button is None:
            return False
        self._set_foreground_window(hwnd)
        self._click_button(int(button["hwnd"]))
        return True

    def _select_combobox_text(self, hwnd: int, account_hint: str) -> bool:
        if not _WIN32_GUI_AVAILABLE:
            return False
        if self._combobox_item_count(hwnd) <= 0:
            return False
        normalized_hint = str(account_hint or "").strip()
        if not normalized_hint:
            return False
        candidates = [normalized_hint]
        if len(normalized_hint) >= 4:
            candidates.append(normalized_hint[-4:])
        for candidate in candidates:
            with contextlib.suppress(Exception):
                index = int(_win32gui.SendMessage(hwnd, _win32con.CB_SELECTSTRING, -1, candidate))
                if index >= 0:
                    with contextlib.suppress(Exception):
                        control_id = int(_win32gui.GetDlgCtrlID(hwnd))
                        notify = (_win32con.CBN_SELCHANGE << 16) | (control_id & 0xFFFF)
                        _win32gui.SendMessage(_win32gui.GetParent(hwnd), _win32con.WM_COMMAND, notify, hwnd)
                    return True
        return False

    def _dismiss_modal_confirmations(self, *, exclude_hwnd: int | None = None, timeout_sec: float = 2.0) -> list[str]:
        dismissed: list[str] = []
        if not _WIN32_GUI_AVAILABLE:
            return dismissed
        deadline = time.time() + max(0.0, float(timeout_sec))
        while time.time() < deadline:
            found = False
            for hwnd in _enum_top_windows():
                if exclude_hwnd is not None and int(hwnd) == int(exclude_hwnd):
                    continue
                title = _safe_window_text(hwnd)
                class_name = _safe_class_name(hwnd)
                if class_name != "#32770":
                    continue
                controls = _dialog_controls(hwnd)
                button = next(
                    (
                        item for item in controls
                        if str(item.get("class_name") or "").lower() == "button"
                        and item.get("enabled")
                        and _normalize_window_text(item.get("text")) in {"확인", "ok", "예", "yes"}
                    ),
                    None,
                )
                if button is None:
                    continue
                self._set_foreground_window(hwnd)
                self._click_button(int(button["hwnd"]))
                dismissed.append(title or class_name or f"hwnd:{hwnd}")
                found = True
                break
            if not found:
                break
            time.sleep(0.25)
        return dismissed

    def _load_login_credentials(self) -> dict[str, str]:
        user_id = os.getenv("KIWOM_API_USER_ID", "").strip()
        user_password = os.getenv("KIWOM_API_USER_PASSWORD", "").strip()
        cert_password = os.getenv("KIWOM_API_CERT_PASSWORD", "").strip() or os.getenv("KIWOM_CERT_PASSWORD", "").strip()
        server_mode = (os.getenv("KIWOOM_API_LOGIN_SERVER", "real").strip() or "real").lower()
        return {
            "user_id": user_id,
            "user_password": user_password,
            "cert_password": cert_password,
            "server_mode": server_mode,
        }

    def _close_popup_if_matches(self, hwnd: int, title: str, controls: list[dict[str, Any]]) -> str | None:
        normalized_title = _normalize_window_text(title)
        body_text = " ".join(str(item.get("text") or "") for item in controls)
        normalized_body = _normalize_window_text(body_text)
        closers = {"확인", "ok", "예", "yes", "닫기", "close"}
        button = next(
            (
                item for item in controls
                if str(item.get("class_name") or "").lower() == "button"
                and item.get("enabled")
                and _normalize_window_text(item.get("text")) in closers
            ),
            None,
        )
        if "계좌비밀번호" in normalized_title or "계좌비밀번호" in normalized_body:
            if button is not None:
                self._set_foreground_window(hwnd)
                self._click_button(int(button["hwnd"]))
                return "dismissed_stale_account_password_window"
            return None
        stale_tokens = (
            "핸들값이없습니다",
            "프로그램을종료합니다",
            "통신연결이끊겼습니다",
            "재접속",
        )
        if any(token in normalized_body or token in normalized_title for token in stale_tokens):
            if button is not None:
                self._set_foreground_window(hwnd)
                self._click_button(int(button["hwnd"]))
                return "dismissed_stale_openapi_popup"
            return "stale_openapi_popup"
        fatal_tokens = (
            "횟수초과",
            "로그인제한",
            "이용정지",
            "접속불가",
            "비밀번호오류",
            "비밀번호불일치",
        )
        if any(token in normalized_body or token in normalized_title for token in fatal_tokens):
            if button is not None:
                self._set_foreground_window(hwnd)
                self._click_button(int(button["hwnd"]))
            return "fatal_login_popup"
        if button is None:
            return None
        if any(token in normalized_body or token in normalized_title for token in ("업그레이드확인", "버전처리", "안내", "notice")):
            self._set_foreground_window(hwnd)
            self._click_button(int(button["hwnd"]))
            return "dismissed_notice"
        if any(token in normalized_body or token in normalized_title for token in ("실패", "오류", "error")):
            self._set_foreground_window(hwnd)
            self._click_button(int(button["hwnd"]))
            return "dismissed_error"
        return None

    def _handle_login_popups(self) -> dict[str, Any]:
        payload: dict[str, Any] = {"fatal_error": None, "dismissed": []}
        if not _WIN32_GUI_AVAILABLE:
            return payload
        for hwnd in _enum_top_windows():
            title = _safe_window_text(hwnd)
            if not title:
                continue
            normalized_title = _normalize_window_text(title)
            if "openapilogin" in normalized_title:
                continue
            if _safe_class_name(hwnd) != "#32770":
                continue
            controls = _dialog_controls(hwnd)
            result = self._close_popup_if_matches(hwnd, title, controls)
            if result == "fatal_login_popup":
                payload["fatal_error"] = title or "fatal_login_popup"
                break
            if result:
                payload["dismissed"].append({"title": title, "result": result})
        return payload

    def automate_login_window(
        self,
        *,
        user_id: str,
        user_password: str,
        cert_password: str = "",
        prefer_real_server: bool = True,
        timeout_sec: float = 45.0,
        retry_interval_sec: float = 1.5,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "attempted": False,
            "success": False,
            "window_found": False,
            "credentials_filled": False,
            "login_clicked": False,
            "prefer_real_server": bool(prefer_real_server),
            "simulation_checkbox_found": False,
            "simulation_checkbox_checked_before": None,
            "simulation_checkbox_changed": False,
            "fatal_error": None,
            "dismissed_dialogs": [],
            "error": None,
            "top_candidates": [],
        }
        normalized_user_id = str(user_id or "").strip()
        normalized_user_password = str(user_password or "").strip()
        normalized_cert_password = str(cert_password or "").strip()
        if not _WIN32_GUI_AVAILABLE:
            payload["error"] = f"pywin32 is unavailable: {_WIN32_GUI_IMPORT_ERROR}"
            return payload
        if not normalized_user_id or not normalized_user_password:
            payload["error"] = "Kiwoom login credentials are missing."
            return payload
        payload["attempted"] = True
        deadline = time.time() + max(5.0, float(timeout_sec or 0.0))
        last_clicked_at = 0.0
        last_probe_logged_at = 0.0
        while time.time() < deadline:
            self._process_qt_events()
            if self.is_connected():
                payload["success"] = True
                return payload
            popup_result = self._handle_login_popups()
            if popup_result.get("dismissed"):
                payload["dismissed_dialogs"].extend(list(popup_result.get("dismissed") or []))
            if popup_result.get("fatal_error"):
                payload["fatal_error"] = str(popup_result["fatal_error"])
                payload["error"] = "Fatal Kiwoom login popup detected."
                return payload

            hwnd, controls, top_candidates = _find_best_login_dialog()
            payload["top_candidates"] = [
                {
                    "title": item.get("title"),
                    "class_name": item.get("class_name"),
                    "score": item.get("score"),
                }
                for item in top_candidates
            ]
            if hwnd is None:
                now_ts = time.time()
                if now_ts - last_probe_logged_at >= 5.0:
                    append_jsonl_debug(
                        "kiwoom_client",
                        "login_window_probe",
                        {
                            "top_candidates": payload["top_candidates"],
                            "windows": _top_window_snapshots(),
                        },
                    )
                    last_probe_logged_at = now_ts
                time.sleep(0.25)
                continue

            payload["window_found"] = True
            self._set_foreground_window(hwnd)
            edit_id = _get_dlg_item(hwnd, 0x3E8)
            edit_password = _get_dlg_item(hwnd, 0x3E9)
            edit_cert = _get_dlg_item(hwnd, 0x3EA)
            cert_toggle = _get_dlg_item(hwnd, 0x3ED)
            button_login = _get_dlg_item(hwnd, 0x1)

            if not edit_id or not edit_password or not button_login:
                payload["error"] = "Open API Login controls were not found."
                time.sleep(0.5)
                continue

            simulation_checkbox = next(
                (
                    item
                    for item in controls
                    if str(item.get("class_name") or "").lower() == "button"
                    and any(
                        token in _normalize_window_text(item.get("text"))
                        for token in ("모의", "mock", "simulation", "simulated")
                    )
                ),
                None,
            )
            if simulation_checkbox is not None:
                payload["simulation_checkbox_found"] = True
                with contextlib.suppress(Exception):
                    checkbox_hwnd = int(simulation_checkbox["hwnd"])
                    check_state = int(_win32gui.SendMessage(checkbox_hwnd, _win32con.BM_GETCHECK, 0, 0))
                    payload["simulation_checkbox_checked_before"] = check_state == _win32con.BST_CHECKED
                    should_be_checked = not bool(prefer_real_server)
                    if (check_state == _win32con.BST_CHECKED) != should_be_checked:
                        self._click_button(checkbox_hwnd)
                        payload["simulation_checkbox_changed"] = True
                        time.sleep(0.2)

            if cert_toggle:
                with contextlib.suppress(Exception):
                    cert_enabled = bool(_win32gui.IsWindowEnabled(edit_cert))
                    if normalized_cert_password and not cert_enabled:
                        self._click_button(cert_toggle)
                        time.sleep(0.2)
                    elif (not normalized_cert_password) and cert_enabled:
                        self._click_button(cert_toggle)
                        time.sleep(0.2)

            self._set_edit_text(edit_id, normalized_user_id)
            self._set_edit_text(edit_password, normalized_user_password)
            if normalized_cert_password and edit_cert:
                self._set_edit_text(edit_cert, normalized_cert_password)
            payload["credentials_filled"] = True

            now_ts = time.time()
            if now_ts - last_clicked_at >= max(0.8, float(retry_interval_sec or 0.0)):
                self._click_button(button_login)
                payload["login_clicked"] = True
                last_clicked_at = now_ts
            time.sleep(0.5)

        payload["error"] = "Login automation timed out."
        return payload

    def automate_account_password_window(
        self,
        *,
        password: str,
        account_hint: str = "",
        enable_auto: bool = True,
        timeout_sec: float = 12.0,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "attempted": False,
            "success": False,
            "window_found": False,
            "password_entered": False,
            "account_selected": False,
            "register_clicked": False,
            "auto_requested": bool(enable_auto),
            "auto_checked": False,
            "dismissed_dialogs": [],
            "error": None,
            "screenshots": [],
        }
        normalized_password = str(password or "").strip()
        normalized_hint = str(account_hint or "").strip()
        if self._backend != "real":
            payload["error"] = "Kiwoom real backend is not available."
            return payload
        if not _WIN32_GUI_AVAILABLE:
            payload["error"] = f"pywin32 is unavailable: {_WIN32_GUI_IMPORT_ERROR}"
            return payload
        if len(normalized_password) != 4 or not normalized_password.isdigit():
            payload["error"] = "Account password must be exactly 4 digits."
            return payload

        payload["attempted"] = True
        deadline = time.time() + max(1.0, float(timeout_sec or 0.0))
        hwnd: int | None = None
        controls: list[dict[str, Any]] = []
        top_candidates: list[dict[str, Any]] = []
        last_screenshot_at = 0.0
        while time.time() < deadline:
            hwnd, controls, top_candidates = _find_best_account_dialog()
            if hwnd is not None:
                payload["window_found"] = True
                break
            now_ts = time.time()
            if now_ts - last_screenshot_at >= 2.0:
                _attach_debug_screenshot(payload, "account_wait")
                last_screenshot_at = now_ts
            time.sleep(0.25)
        if hwnd is None:
            payload["error"] = "Account password window was not found."
            payload["top_candidates"] = top_candidates
            _attach_debug_screenshot(payload, "account_missing")
            append_jsonl_debug("kiwoom_client", "account_window_automation_missing", payload)
            return payload

        self._set_foreground_window(hwnd)
        _attach_debug_screenshot(payload, "account_window_found", hwnd=hwnd)
        payload["window_title"] = _safe_window_text(hwnd)
        payload["window_class_name"] = _safe_class_name(hwnd)
        payload["top_candidates"] = [
            {
                "title": item.get("title"),
                "class_name": item.get("class_name"),
                "score": item.get("score"),
            }
            for item in top_candidates
        ]
        payload["controls"] = [
            {
                "control_id": item.get("control_id"),
                "class_name": item.get("class_name"),
                "text": item.get("text"),
                "enabled": item.get("enabled"),
                "visible": item.get("visible"),
            }
            for item in controls[:30]
        ]

        combo_boxes = [
            item for item in controls
            if str(item.get("class_name") or "").lower() == "combobox" and item.get("enabled")
        ]
        combo_counts: list[int] = []
        for combo in combo_boxes:
            combo_count = self._combobox_item_count(int(combo["hwnd"]))
            combo_counts.append(combo_count)
            payload["account_combo_counts"] = combo_counts
            if combo_count <= 0:
                continue
            if self._select_combobox_text(int(combo["hwnd"]), normalized_hint):
                payload["account_selected"] = True
                payload["account_selector_id"] = combo.get("control_id")
                time.sleep(0.2)
                break
        if not combo_boxes or not any(count > 0 for count in combo_counts):
            payload["error"] = (
                "Account password window has no account choices. Close it and retry live-server login; "
                "Kiwoom has not loaded the account list into this dialog yet."
            )
            payload["window_closed"] = self._close_dialog_by_button(hwnd, controls)
            _attach_debug_screenshot(payload, "account_empty_combo", hwnd=hwnd)
            append_jsonl_debug("kiwoom_client", "account_window_empty_accounts", payload)
            return payload
        if normalized_hint and not payload["account_selected"]:
            payload["error"] = "Configured account was not found in the account password window."
            payload["window_closed"] = self._close_dialog_by_button(hwnd, controls)
            _attach_debug_screenshot(payload, "account_hint_missing", hwnd=hwnd)
            append_jsonl_debug("kiwoom_client", "account_window_hint_missing", payload)
            return payload

        edits = [
            item for item in controls
            if str(item.get("class_name") or "").lower() == "edit" and item.get("enabled")
        ]
        if not edits:
            payload["error"] = "No editable password field was found in the account window."
            _attach_debug_screenshot(payload, "account_no_edit", hwnd=hwnd)
            append_jsonl_debug("kiwoom_client", "account_window_automation_failed", payload)
            return payload
        target_edit = edits[0]
        self._set_edit_text(int(target_edit["hwnd"]), normalized_password)
        payload["password_entered"] = True
        payload["password_field_id"] = target_edit.get("control_id")
        time.sleep(0.2)
        _attach_debug_screenshot(payload, "account_password_filled", hwnd=hwnd)

        buttons = [
            item for item in controls
            if str(item.get("class_name") or "").lower() == "button" and item.get("enabled")
        ]
        register_button: dict[str, Any] | None = None
        auto_button: dict[str, Any] | None = None
        for button in buttons:
            normalized_text = _normalize_window_text(button.get("text"))
            if "auto" in normalized_text:
                auto_button = button
                continue
            if any(keyword in normalized_text for keyword in ("닫기", "취소", "cancel", "close")):
                continue
            if (
                ("전체" in str(button.get("text") or "") or "all" in normalized_text)
                and any(token in normalized_text for token in ("등록", "save"))
            ):
                if register_button is None or not payload["account_selected"]:
                    register_button = button
                    if not payload["account_selected"]:
                        break
            elif any(token in normalized_text for token in ("등록", "save")) and register_button is None:
                register_button = button
        if register_button is None:
            payload["error"] = "No registration button was found in the account window."
            _attach_debug_screenshot(payload, "account_no_register", hwnd=hwnd)
            append_jsonl_debug("kiwoom_client", "account_window_automation_failed", payload)
            return payload

        payload["register_button_text"] = register_button.get("text")
        payload["register_button_id"] = register_button.get("control_id")
        self._click_button(int(register_button["hwnd"]))
        payload["register_clicked"] = True
        time.sleep(0.4)
        _attach_debug_screenshot(payload, "account_register_clicked", hwnd=hwnd)
        payload["dismissed_dialogs"] = self._dismiss_modal_confirmations(exclude_hwnd=hwnd, timeout_sec=2.5)

        if enable_auto and auto_button is not None:
            with contextlib.suppress(Exception):
                check_state = int(_win32gui.SendMessage(int(auto_button["hwnd"]), _win32con.BM_GETCHECK, 0, 0))
                payload["auto_checked_before"] = check_state
                if check_state != _win32con.BST_CHECKED:
                    self._click_button(int(auto_button["hwnd"]))
                    time.sleep(0.2)
                    payload["dismissed_dialogs"].extend(
                        self._dismiss_modal_confirmations(exclude_hwnd=hwnd, timeout_sec=1.5)
                    )
                    _attach_debug_screenshot(payload, "account_auto_toggled", hwnd=hwnd)
                final_state = int(_win32gui.SendMessage(int(auto_button["hwnd"]), _win32con.BM_GETCHECK, 0, 0))
                payload["auto_checked"] = final_state == _win32con.BST_CHECKED
                payload["auto_control_id"] = auto_button.get("control_id")

        payload["success"] = bool(payload["password_entered"] and payload["register_clicked"] and (payload["auto_checked"] or not enable_auto))
        if not payload["success"] and payload["error"] is None:
            payload["error"] = "Account password window automation did not complete all steps."
        append_jsonl_debug(
            "kiwoom_client",
            "account_window_automation_done" if payload["success"] else "account_window_automation_failed",
            payload,
        )
        return payload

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
        order_type = {
            "buy": 1,
            "sell": 2,
            "cancel_buy": 3,
            "buy_cancel": 3,
            "cancel_sell": 4,
            "sell_cancel": 4,
        }.get(normalized_side)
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
        if normalized_hoga == "03" or order_type in {3, 4}:
            normalized_price = 0
        normalized_order_no = str(order_no or "").strip()
        if order_type in {3, 4} and not normalized_order_no:
            raise ValueError("Original order number is required for cancel orders.")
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
                normalized_order_no,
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
            "order_no": normalized_order_no,
        }
        append_jsonl_debug("kiwoom_client", "submit_stock_order", payload)
        return payload

    def login(self, timeout_sec: float = 60.0) -> None:
        append_jsonl_debug("kiwoom_client", "login_start", self.backend_status())
        deadline = time.time() + timeout_sec
        last_state = None
        last_ret = None
        attempt = 0
        commconnect_requests = 0
        credentials = self._load_login_credentials()
        auto_login_enabled = (
            _env_flag_enabled("KIWOOM_ENABLE_OPENAPI_LOGIN_AUTOMATION")
            and bool(credentials.get("user_id") and credentials.get("user_password"))
        )
        prefer_real_server = str(credentials.get("server_mode") or "real").lower() != "simulation"
        last_automation_payload: dict[str, Any] | None = None
        fatal_automation_error: str | None = None

        while time.time() < deadline:
            attempt += 1
            should_request_login = attempt == 1
            if (
                not should_request_login
                and auto_login_enabled
                and isinstance(last_automation_payload, dict)
                and not bool(last_automation_payload.get("credentials_filled"))
                and commconnect_requests < 3
            ):
                should_request_login = True
            if should_request_login:
                try:
                    ret = self._api().CommConnect(block=False)
                    commconnect_requests += 1
                    last_ret = ret
                    append_jsonl_debug(
                        "kiwoom_client",
                        "login_request_sent",
                        {
                            "attempt": attempt,
                            "request_count": commconnect_requests,
                            "ret": ret,
                            "auto_login_enabled": auto_login_enabled,
                            "prefer_real_server": prefer_real_server,
                        },
                    )
                except KeyboardInterrupt:
                    ret = 0
                    last_ret = ret
            else:
                ret = last_ret
                append_jsonl_debug(
                    "kiwoom_client",
                    "login_request_not_repeated",
                    {
                        "attempt": attempt,
                        "last_ret": last_ret,
                        "auto_login_enabled": auto_login_enabled,
                    },
                )
            if auto_login_enabled:
                automation_timeout = max(8.0, min(45.0, deadline - time.time()))
                result = self.automate_login_window(
                    user_id=str(credentials.get("user_id") or ""),
                    user_password=str(credentials.get("user_password") or ""),
                    cert_password=str(credentials.get("cert_password") or ""),
                    prefer_real_server=prefer_real_server,
                    timeout_sec=automation_timeout,
                    retry_interval_sec=min(3.0, 1.0 + (attempt * 0.3)),
                )
                last_automation_payload = result
                append_jsonl_debug(
                    "kiwoom_client",
                    "login_automation_result",
                    {
                        "attempt": attempt,
                        "success": bool(result.get("success")),
                        "window_found": bool(result.get("window_found")),
                        "credentials_filled": bool(result.get("credentials_filled")),
                        "login_clicked": bool(result.get("login_clicked")),
                        "fatal_error": result.get("fatal_error"),
                        "error": result.get("error"),
                        "simulation_checkbox_found": bool(result.get("simulation_checkbox_found")),
                        "simulation_checkbox_changed": bool(result.get("simulation_checkbox_changed")),
                        "top_candidates": result.get("top_candidates"),
                    },
                )
                if result.get("fatal_error"):
                    fatal_automation_error = str(result.get("fatal_error"))
            else:
                wait_deadline = min(deadline, time.time() + 20.0)
                while time.time() < wait_deadline:
                    self._process_qt_events()
                    popup_result = self._handle_login_popups()
                    if popup_result.get("fatal_error"):
                        fatal_automation_error = str(popup_result.get("fatal_error"))
                        break
                    with contextlib.suppress(Exception):
                        state = self._api().GetConnectState()
                        last_state = state
                        if state == 1:
                            if prefer_real_server and self.is_simulation_server():
                                fatal_automation_error = (
                                    "Kiwoom login connected to the simulation server; live server login is required."
                                )
                                append_jsonl_debug(
                                    "kiwoom_client",
                                    "login_simulation_blocked",
                                    {"ret": ret, "attempt": attempt, **self.backend_status()},
                                )
                                break
                            append_jsonl_debug(
                                "kiwoom_client",
                                "login_ok",
                                {"ret": ret, "attempt": attempt, **self.backend_status()},
                            )
                            return
                    time.sleep(0.2)

            settle_deadline = min(deadline, time.time() + 8.0)
            while time.time() < settle_deadline:
                self._process_qt_events()
                try:
                    state = self._api().GetConnectState()
                    last_state = state
                    if state == 1:
                        if prefer_real_server and self.is_simulation_server():
                            fatal_automation_error = (
                                "Kiwoom login connected to the simulation server; live server login is required."
                            )
                            append_jsonl_debug(
                                "kiwoom_client",
                                "login_simulation_blocked",
                                {"ret": ret, "attempt": attempt, **self.backend_status()},
                            )
                            break
                        append_jsonl_debug(
                            "kiwoom_client",
                            "login_ok",
                            {"ret": ret, "attempt": attempt, **self.backend_status()},
                        )
                        return
                except Exception:
                    pass
                time.sleep(0.2)

            if fatal_automation_error:
                break
            remaining = deadline - time.time()
            if remaining <= 0:
                break
            backoff = min(5.0, 1.0 + attempt)
            append_jsonl_debug(
                "kiwoom_client",
                "login_retry_wait",
                {
                    "attempt": attempt,
                    "backoff_sec": round(backoff, 2),
                    "remaining_sec": round(remaining, 2),
                    "auto_login_enabled": auto_login_enabled,
                },
            )
            time.sleep(min(backoff, remaining))
        append_jsonl_debug(
            "kiwoom_client",
            "login_timeout",
            {
                "ret": last_ret,
                "last_state": last_state,
                "attempts": attempt,
                "auto_login_enabled": auto_login_enabled,
                "fatal_automation_error": fatal_automation_error,
                "last_automation_error": (last_automation_payload or {}).get("error") if isinstance(last_automation_payload, dict) else None,
                **self.backend_status(),
            },
        )
        if fatal_automation_error:
            raise RuntimeError(f"Kiwoom login stopped: {fatal_automation_error}")
        raise RuntimeError(f"Login timeout. GetConnectState={last_state}, CommConnect_ret={last_ret}")

    def request_login(self) -> None:
        append_jsonl_debug("kiwoom_client", "login_request_start", self.backend_status())
        if self.is_connected():
            append_jsonl_debug("kiwoom_client", "login_request_noop_connected", self.backend_status())
            return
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

    def _load_cached_daily_df(self, cache_path: Path, code: str) -> pd.DataFrame | None:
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
            with contextlib.suppress(Exception):
                cache_path.unlink(missing_ok=True)
        return None

    def _merge_daily_cache_frames(self, cached_df: Any, fresh_df: Any) -> pd.DataFrame | None:
        frames: list[pd.DataFrame] = []
        for candidate in (cached_df, fresh_df):
            if not isinstance(candidate, pd.DataFrame) or len(candidate) == 0:
                continue
            frame = candidate.copy()
            if "date" not in frame.columns:
                continue
            frame["date"] = frame["date"].astype(str).str.strip()
            frames.append(frame)
        if not frames:
            return fresh_df if isinstance(fresh_df, pd.DataFrame) else None
        merged = pd.concat(frames, ignore_index=True)
        merged = merged.dropna(subset=["date"]).drop_duplicates(subset=["date"], keep="last").sort_values("date").reset_index(drop=True)
        return merged

    def _write_daily_cache_df(self, cache_path: Path, code: str, df: Any) -> None:
        if not self._validate_daily_df(df):
            return
        try:
            with cache_path.open("wb") as f:
                pickle.dump(df, f, protocol=pickle.HIGHEST_PROTOCOL)
        except Exception as exc:
            append_jsonl_debug("kiwoom_client", "daily_cache_write_failed", {"code": code, "error": str(exc)})

    def get_daily(self, code: str, end_yyyymmdd: str, *, force_refresh: bool = False):
        cache_path = self._daily_cache_dir / f"{code}.pkl"
        cached_df = None
        if cache_path.exists():
            if not self._is_cache_fresh(cache_path):
                cache_path.unlink(missing_ok=True)
                append_jsonl_debug("kiwoom_client", "daily_cache_expired", {"code": code})
            else:
                cached_df = self._load_cached_daily_df(cache_path, code)
                if cached_df is not None and not force_refresh:
                    return cached_df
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
            merged_df = self._merge_daily_cache_frames(cached_df, df) if force_refresh and cached_df is not None else df
            if force_refresh and cached_df is not None and self._validate_daily_df(merged_df):
                append_jsonl_debug(
                    "kiwoom_client",
                    "daily_cache_refreshed_incremental",
                    {
                        "code": code,
                        "cached_rows": int(len(cached_df)),
                        "fresh_rows": int(len(df)),
                        "merged_rows": int(len(merged_df)),
                    },
                )
            self._write_daily_cache_df(cache_path, code, merged_df)
            return merged_df
        append_jsonl_debug("kiwoom_client", "daily_tr_invalid", {"code": code, "len": int(len(df)) if hasattr(df, "__len__") else None, "cols": list(getattr(df, "columns", []))[:20]})
        return cached_df if cached_df is not None else df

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

    def _request_multi_code_df(
        self,
        codes: Sequence[str],
        *,
        timeout_sec: float = 15.0,
    ) -> pd.DataFrame:
        normalized_codes = [self._normalize_code(code) for code in codes if self._normalize_code(code)]
        if not normalized_codes:
            return pd.DataFrame()

        self.ensure_login()
        self._throttle()
        api = self._api()
        started_at = time.time()

        if (
            _pykiwoom_parser is None
            or _pykiwoom_pythoncom is None
            or not hasattr(api, "CommKwRqData")
        ):
            raise RuntimeError("CommKwRqData unavailable")

        try:
            lines = _pykiwoom_parser.read_enc("optkwfid")
            api.tr_items = _pykiwoom_parser.parse_dat("optkwfid", lines)
            outputs = list(api.tr_items.get("output") or [])
            if not outputs:
                raise RuntimeError("optkwfid output metadata unavailable")
            api.tr_record = str(list(outputs[0].keys())[0])
            api.received = False
            api.tr_remained = False
            api.tr_data = None

            code_list = ";".join(normalized_codes)
            ret = api.CommKwRqData(code_list, False, len(normalized_codes), 0, "OPTKWFID", "0101")
            append_jsonl_debug(
                "kiwoom_client",
                "kw_tr_request_start",
                {
                    "trcode": "optkwfid",
                    "code_count": len(normalized_codes),
                    "codes": normalized_codes,
                    "timeout_sec": timeout_sec,
                    "ret": ret,
                },
            )
            if int(ret or 0) != 0:
                raise RuntimeError(f"CommKwRqData failed: ret={ret}")

            deadline = time.monotonic() + timeout_sec
            while not bool(getattr(api, "received", False)):
                _pykiwoom_pythoncom.PumpWaitingMessages()
                if time.monotonic() >= deadline:
                    raise TimeoutError(f"TR timeout for optkwfid after {timeout_sec:.1f} seconds")
                time.sleep(0.01)

            df = api.tr_data if isinstance(api.tr_data, pd.DataFrame) else pd.DataFrame()
            append_jsonl_debug(
                "kiwoom_client",
                "kw_tr_request_done",
                {
                    "trcode": "optkwfid",
                    "code_count": len(normalized_codes),
                    "rows": int(len(df)),
                    "elapsed_sec": round(time.time() - started_at, 3),
                },
            )
            return df
        except Exception as exc:
            append_jsonl_debug(
                "kiwoom_client",
                "kw_tr_request_failed",
                {
                    "trcode": "optkwfid",
                    "code_count": len(normalized_codes),
                    "codes": normalized_codes,
                    "error": str(exc),
                },
            )
            raise

    def get_current_prices(self, codes: Sequence[str]) -> Dict[str, Optional[int]]:
        normalized_codes: list[str] = []
        seen: set[str] = set()
        for value in codes:
            code = self._normalize_code(value)
            if not code or code in seen:
                continue
            seen.add(code)
            normalized_codes.append(code)
        if not normalized_codes:
            return {}

        price_by_code: Dict[str, Optional[int]] = {code: None for code in normalized_codes}
        batch_size = 100
        for start in range(0, len(normalized_codes), batch_size):
            batch = normalized_codes[start : start + batch_size]
            try:
                df = self._request_multi_code_df(batch)
                if df.empty:
                    continue
                code_col = self._find_column(df, ["종목코드", "code"]) or self._find_column_contains(df, ["종목코드"])
                price_col = (
                    self._find_column(df, ["현재가", "종가", "close"])
                    or self._find_column_contains(df, ["현재가"])
                    or self._find_column_contains(df, ["종가"])
                )
                if code_col is None or price_col is None:
                    raise RuntimeError("optkwfid required columns unavailable")
                for _, row in df.iterrows():
                    code = self._normalize_code(row.get(code_col))
                    if not code or code not in price_by_code:
                        continue
                    numeric = self._coerce_numeric(row.get(price_col))
                    price_by_code[code] = int(abs(numeric)) if numeric is not None else None
            except Exception as exc:
                append_jsonl_debug(
                    "kiwoom_client",
                    "current_prices_batch_fallback",
                    {"codes": batch, "error": str(exc)},
                )
                for code in batch:
                    price_by_code[code] = self.get_current_price(code)
        return price_by_code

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
        require_dataframe = bool(kwargs.pop("_require_dataframe", False))
        response_label = str(kwargs.pop("_response_label", normalized_trcode) or normalized_trcode).strip()
        started_at = time.time()
        request_started_monotonic = time.monotonic()
        self._last_receive_msg = None

        if _pykiwoom_parser is None or _pykiwoom_pythoncom is None:
            df = api.block_request(normalized_trcode, output=output, next=0, **kwargs)
            if isinstance(df, pd.DataFrame):
                return df
            if require_dataframe:
                raise RuntimeError(f"Kiwoom {response_label} response is unavailable or invalid")
            return pd.DataFrame()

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
                failure_message = self._recent_tr_failure_message(
                    trcode=normalized_trcode,
                    request_started_monotonic=request_started_monotonic,
                )
                if failure_message:
                    raise RuntimeError(failure_message)
                if time.monotonic() >= deadline:
                    raise TimeoutError(f"TR timeout for {normalized_trcode} after {timeout_sec:.1f} seconds")
                time.sleep(0.01)

            if isinstance(api.tr_data, pd.DataFrame):
                df = api.tr_data
            elif require_dataframe:
                raise RuntimeError(f"Kiwoom {response_label} response is unavailable or invalid")
            else:
                df = pd.DataFrame()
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
        from shared.analysis.price_features import compute_foreign_avg_prices

        source = self.get_foreign_avg_price_source(code, end_yyyymmdd, count=max(windows))
        averages = compute_foreign_avg_prices(
            source,
            self.get_daily(code, end_yyyymmdd),
            windows=tuple(int(window) for window in windows),
        )[: len(windows)]
        return {str(window): value for window, value in zip(windows, averages)}

    def get_foreign_avg_price_source(self, code: str, end_yyyymmdd: str, count: int = 200) -> pd.DataFrame:
        """Return opt10059 gross foreign-buy amount and quantity by date.

        The classic OpenAPI response reports amount in KRW millions.  This
        method converts it to KRW before the period VWAP is calculated.
        Signed net-flow rows and opt10045 estimates are intentionally rejected.
        """
        cache_key = (str(code), str(end_yyyymmdd), int(count))
        cached = self._foreign_buy_source_cache.get(cache_key)
        if cached is not None:
            return cached.copy()

        common_input = {
            "일자": end_yyyymmdd,
            "종목코드": code,
            "매매구분": "1",
            "단위구분": "1",
        }

        def _request(measure_type: str) -> pd.DataFrame:
            return self._block_request_df(
                "opt10059",
                "종목별투자자기관별",
                **{**common_input, "금액수량구분": measure_type},
            )

        try:
            amount_df = _request("1")
            quantity_df = _request("2")
            append_jsonl_debug(
                "kiwoom_client",
                "foreign_gross_buy_source_raw",
                {
                    "code": code,
                    "count": count,
                    "amount": self._df_preview(amount_df),
                    "quantity": self._df_preview(quantity_df),
                },
            )
            amount_date = self._find_column(amount_df, ["일자"])
            amount_foreign = self._find_column(amount_df, ["외국인투자자", "외국인"])
            quantity_date = self._find_column(quantity_df, ["일자"])
            quantity_foreign = self._find_column(quantity_df, ["외국인투자자", "외국인"])
            if None in (amount_date, amount_foreign, quantity_date, quantity_foreign):
                raise ValueError("opt10059 foreign gross-buy columns are unavailable")

            amount = pd.DataFrame(
                {
                    "date": amount_df[amount_date].astype(str).str.strip(),
                    "foreign_buy_amt": pd.to_numeric(
                        amount_df[amount_foreign].astype(str).str.replace(",", "", regex=False).str.replace("+", "", regex=False).str.strip(),
                        errors="coerce",
                    ) * 1_000_000.0,
                }
            )
            quantity = pd.DataFrame(
                {
                    "date": quantity_df[quantity_date].astype(str).str.strip(),
                    "foreign_buy_qty": pd.to_numeric(
                        quantity_df[quantity_foreign].astype(str).str.replace(",", "", regex=False).str.replace("+", "", regex=False).str.strip(),
                        errors="coerce",
                    ),
                }
            )
            out = amount.merge(quantity, on="date", how="inner")
            out = out.dropna(subset=["foreign_buy_amt", "foreign_buy_qty"])
            out = out.sort_values("date").tail(max(1, int(count))).reset_index(drop=True)
            out["source_api_id"] = "opt10059"
            out["source_method"] = "gross_foreign_buy_vwap_v1"
            self._foreign_buy_source_cache[cache_key] = out.copy()
            return out
        except Exception as exc:
            append_jsonl_debug(
                "kiwoom_client",
                "foreign_gross_buy_source_unavailable",
                {"code": code, "count": count, "date": end_yyyymmdd, "error": str(exc)},
            )
            return pd.DataFrame(
                columns=[
                    "date",
                    "foreign_buy_qty",
                    "foreign_buy_amt",
                    "source_api_id",
                    "source_method",
                ]
            )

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
                _require_dataframe=True,
                _response_label="account-overview cash",
                **request_kwargs,
            )
            result.update(self._extract_account_overview_cash_fields(df1))
            append_jsonl_debug("kiwoom_client", "account_overview_opw00001_v3", {"account_no": account_no, "preview": self._df_preview(df1)})
        except Exception as exc:
            append_jsonl_debug("kiwoom_client", "account_overview_opw00001_failed_v3", {"account_no": account_no, "error": str(exc)})
            raise

        try:
            df2 = self._block_request_df(
                "opw00018",
                "\uacc4\uc88c\ud3c9\uac00\uacb0\uacfc",
                _timeout_sec=30.0,
                _require_dataframe=True,
                _response_label="account-overview evaluation",
                **request_kwargs,
            )
            result.update(self._extract_account_overview_eval_fields(df2))
            append_jsonl_debug("kiwoom_client", "account_overview_opw00018_v3", {"account_no": account_no, "preview": self._df_preview(df2)})
        except Exception as exc:
            append_jsonl_debug("kiwoom_client", "account_overview_opw00018_failed_v3", {"account_no": account_no, "error": str(exc)})
            raise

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
                "_require_dataframe": True,
            },
        )
        append_jsonl_debug(
            "kiwoom_client",
            "account_holdings_raw_v3",
            {"account_no": account_no, "preview": self._df_preview(df)},
        )
        if df is None:
            raise RuntimeError("Kiwoom opw00018 holdings response is unavailable")

        code_col = self._find_column(df, ["\uc885\ubaa9\ubc88\ud638", "\uc885\ubaa9\ucf54\ub4dc", "\ucf54\ub4dc"])
        name_col = self._find_column(df, ["\uc885\ubaa9\uba85", "\uc885\ubaa9\uc774\ub984"])
        qty_col = self._find_column(df, ["\ubcf4\uc720\uc218\ub7c9", "\uc218\ub7c9"])
        sellable_qty_col = self._find_column(df, ["\ub9e4\ub9e4\uac00\ub2a5\uc218\ub7c9", "\ub9e4\ub3c4\uac00\ub2a5\uc218\ub7c9", "\uc8fc\ubb38\uac00\ub2a5\uc218\ub7c9"])
        avg_col = self._find_column(df, ["\ud3c9\uade0\ub2e8\uac00", "\ub9e4\uc785\uac00", "\ub9e4\uc785\ub2e8\uac00"])
        current_col = self._find_column(df, ["\ud604\uc7ac\uac00", "\uc885\uac00"])
        pnl_pct_col = self._find_column(df, ["\uc218\uc775\ub960(%)", "\uc218\uc775\ub960"])
        pnl_amt_col = self._find_column(df, ["\ud3c9\uac00\uc190\uc775", "\ud3c9\uac00\uc190\uc775\uae08\uc561", "\uc190\uc775\uae08\uc561"])

        required_columns = {
            "code": code_col,
            "qty": qty_col,
            "sellable_qty": sellable_qty_col,
        }
        missing_columns = [name for name, column in required_columns.items() if column is None]
        if missing_columns:
            raise RuntimeError(
                "Kiwoom opw00018 holdings response is missing required columns: "
                + ", ".join(missing_columns)
            )
        if df.empty:
            return []

        rows: list[Dict[str, Any]] = []
        for _, raw in df.iterrows():
            raw_code = str(raw.get(code_col, "") or "").strip()
            if not raw_code:
                continue
            normalized_code = raw_code.replace("A", "").strip()[-6:]
            qty = int(abs(self._coerce_numeric(raw.get(qty_col)) or 0))
            sellable_value = self._coerce_numeric(raw.get(sellable_qty_col))
            if sellable_value is None:
                raise RuntimeError("Kiwoom opw00018 holdings response has an invalid sellable quantity")
            sellable_qty = int(abs(sellable_value))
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
            _require_dataframe=True,
            _response_label="open-orders",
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
        if df is None:
            raise RuntimeError("Kiwoom open-orders response is unavailable")

        order_no_col = self._find_column(df, ["주문번호"])
        code_col = self._find_column(df, ["종목코드"])
        order_action_col = self._find_column(df, ["주문구분"])
        trade_action_col = self._find_column(df, ["매매구분"])
        order_qty_col = self._find_column(df, ["주문수량"])
        remaining_qty_col = self._find_column(df, ["미체결수량"])
        required_columns = {
            "order_no": order_no_col,
            "code": code_col,
            "action": order_action_col or trade_action_col,
            "order_qty": order_qty_col,
            "remaining_qty": remaining_qty_col,
        }
        missing_columns = [name for name, column in required_columns.items() if column is None]
        if missing_columns:
            raise RuntimeError(
                "Kiwoom open-orders response is missing required columns: "
                + ", ".join(missing_columns)
            )
        if df.empty:
            return []

        rows: list[Dict[str, Any]] = []
        for _, raw in df.iterrows():
            code = self._normalize_code(raw.get(code_col))
            order_no = self._clean_text(raw.get(order_no_col))
            action = self._normalize_order_action(raw.get(order_action_col), raw.get(trade_action_col))
            remaining_qty = int(abs(self._coerce_numeric(raw.get(remaining_qty_col)) or 0))
            order_qty = int(abs(self._coerce_numeric(raw.get(order_qty_col)) or 0))
            filled_qty = max(order_qty - remaining_qty, 0)
            if not code or not order_no:
                raise RuntimeError("Kiwoom open-orders response has a row with invalid identity")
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
            _require_dataframe=True,
            _response_label="recent-order-history",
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
        if df_exec is None:
            raise RuntimeError("Kiwoom recent-order-history response is unavailable")
        exec_code_col = self._find_column(df_exec, ["종목코드"])
        exec_order_no_col = self._find_column(df_exec, ["주문번호"])
        exec_order_action_col = self._find_column(df_exec, ["주문구분"])
        exec_trade_action_col = self._find_column(df_exec, ["매매구분"])
        exec_order_qty_col = self._find_column(df_exec, ["주문수량"])
        exec_filled_qty_col = self._find_column(df_exec, ["체결량"])
        exec_remaining_qty_col = self._find_column(df_exec, ["미체결수량"])
        exec_required_columns = {
            "code": exec_code_col,
            "order_no": exec_order_no_col,
            "action": exec_order_action_col or exec_trade_action_col,
            "order_qty": exec_order_qty_col,
            "filled_qty": exec_filled_qty_col,
            "remaining_qty": exec_remaining_qty_col,
        }
        exec_missing_columns = [
            name for name, column in exec_required_columns.items() if column is None
        ]
        if exec_missing_columns:
            raise RuntimeError(
                "Kiwoom recent-order-history response is missing required columns for opt10076: "
                + ", ".join(exec_missing_columns)
            )
        if isinstance(df_exec, pd.DataFrame) and not df_exec.empty:
            for _, raw in df_exec.iterrows():
                code = self._normalize_code(raw.get(exec_code_col))
                order_no = self._clean_text(raw.get(exec_order_no_col))
                if not code or not order_no:
                    raise RuntimeError(
                        "Kiwoom recent-order-history opt10076 row has invalid identity"
                    )
                order_qty = int(abs(self._coerce_numeric(raw.get(exec_order_qty_col)) or 0))
                filled_qty = int(abs(self._coerce_numeric(raw.get(exec_filled_qty_col)) or 0))
                remaining_qty = int(abs(self._coerce_numeric(raw.get(exec_remaining_qty_col)) or 0))
                rows.append(
                    {
                        "source": "opt10076",
                        "account_no": account_no,
                        "order_no": order_no,
                        "original_order_no": self._clean_text(raw.get(self._find_column(df_exec, ["원주문번호"]))),
                        "code": code,
                        "name": self._clean_text(raw.get(self._find_column(df_exec, ["종목명"]))) or code,
                        "action": self._normalize_order_action(
                            raw.get(exec_order_action_col),
                            raw.get(exec_trade_action_col),
                        ),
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
            _require_dataframe=True,
            _response_label="recent-order-history",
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
        if df_detail is None:
            raise RuntimeError("Kiwoom recent-order-history response is unavailable")
        detail_code_col = self._find_column(df_detail, ["종목번호", "종목코드"])
        detail_order_no_col = self._find_column(df_detail, ["주문번호"])
        detail_order_action_col = self._find_column(df_detail, ["주문구분"])
        detail_trade_action_col = self._find_column(df_detail, ["매매구분"])
        detail_order_qty_col = self._find_column(df_detail, ["주문수량"])
        detail_filled_qty_col = self._find_column(df_detail, ["체결수량"])
        detail_remaining_qty_col = self._find_column(df_detail, ["주문잔량"])
        detail_required_columns = {
            "code": detail_code_col,
            "order_no": detail_order_no_col,
            "action": detail_order_action_col or detail_trade_action_col,
            "order_qty": detail_order_qty_col,
            "filled_qty": detail_filled_qty_col,
            "remaining_qty": detail_remaining_qty_col,
        }
        detail_missing_columns = [
            name for name, column in detail_required_columns.items() if column is None
        ]
        if detail_missing_columns:
            raise RuntimeError(
                "Kiwoom recent-order-history response is missing required columns for opw00007: "
                + ", ".join(detail_missing_columns)
            )
        if isinstance(df_detail, pd.DataFrame) and not df_detail.empty:
            for _, raw in df_detail.iterrows():
                code = self._normalize_code(raw.get(detail_code_col))
                order_no = self._clean_text(raw.get(detail_order_no_col))
                if not code or not order_no:
                    raise RuntimeError(
                        "Kiwoom recent-order-history opw00007 row has invalid identity"
                    )
                order_qty = int(abs(self._coerce_numeric(raw.get(detail_order_qty_col)) or 0))
                filled_qty = int(abs(self._coerce_numeric(raw.get(detail_filled_qty_col)) or 0))
                remaining_qty = int(abs(self._coerce_numeric(raw.get(detail_remaining_qty_col)) or 0))
                rows.append(
                    {
                        "source": "opw00007",
                        "account_no": account_no,
                        "order_no": order_no,
                        "original_order_no": self._clean_text(raw.get(self._find_column(df_detail, ["원주문"]))),
                        "code": code,
                        "name": self._clean_text(raw.get(self._find_column(df_detail, ["종목명"]))) or code,
                        "action": self._normalize_order_action(
                            raw.get(detail_order_action_col),
                            raw.get(detail_trade_action_col),
                        ),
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
            _require_dataframe=True,
            _response_label="account-open-orders",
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
        if df is None:
            raise RuntimeError("Kiwoom account-open-orders response is unavailable")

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
        required_columns = {
            "order_no": order_no_col,
            "code": code_col,
            "side": side_col,
            "order_qty": order_qty_col,
            "remaining_qty": remaining_qty_col,
        }
        missing_columns = [name for name, column in required_columns.items() if column is None]
        if missing_columns:
            raise RuntimeError(
                "Kiwoom account-open-orders response is missing required columns: "
                + ", ".join(missing_columns)
            )
        if df.empty:
            return []

        rows: list[Dict[str, Any]] = []
        for _, raw in df.iterrows():
            order_no = str(raw.get(order_no_col, "") or "").strip() if order_no_col else ""
            code = self._clean_code(raw.get(code_col)) if code_col else ""
            if not order_no or not code:
                raise RuntimeError(
                    "Kiwoom account-open-orders response has a row with invalid identity"
                )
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
