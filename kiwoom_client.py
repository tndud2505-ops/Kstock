from __future__ import annotations

import json
import pickle
import time
import struct
import sys
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Optional, Sequence

import pandas as pd

_KIWOOM_AVAILABLE = False

try:
    from pykiwoom.kiwoom import Kiwoom
    _KIWOOM_AVAILABLE = True
except AttributeError as e:
    # QAxWidget 속성 오류 = 32비트 Python 아님
    if "QAxWidget" in str(e) or "OnReceiveTrData" in str(e):
        print("=" * 70)
        print("❌ FATAL: Kiwoom COM 컴포넌트 로드 실패")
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
    print(f"⚠️  Warning: Kiwoom 로드 실패 - Mock 모드로 동작합니다 ({e})")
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

from common.debug_utils import append_jsonl_debug


class KiwoomClient:
    """Kiwoom OpenAPI wrapper. Main-thread usage only."""

    def __init__(self) -> None:
        self.kiwoom = None
        self._last_tr_ts = 0.0
        self._min_tr_interval = 0.30
        root = Path(__file__).resolve().parent / "cache"
        self._daily_cache_dir = root / "daily"
        self._daily_cache_dir.mkdir(parents=True, exist_ok=True)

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
            self._repair_openapi_core_files()
            self.kiwoom = Kiwoom()
        return self.kiwoom

    def is_connected(self) -> bool:
        try:
            return int(self._api().GetConnectState()) == 1
        except Exception:
            return False

    def login(self, timeout_sec: float = 60.0) -> None:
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
                    append_jsonl_debug("kiwoom_client", "login_ok", {"ret": ret})
                    return
            except Exception:
                pass
            time.sleep(0.2)
        raise RuntimeError(f"Login timeout. GetConnectState={last_state}, CommConnect_ret={ret}")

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

    def _block_request_df(self, trcode: str, output: str, **kwargs: Any) -> pd.DataFrame:
        self.ensure_login()
        self._throttle()
        df = self._api().block_request(trcode, output=output, next=0, **kwargs)
        return df if isinstance(df, pd.DataFrame) else pd.DataFrame()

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
