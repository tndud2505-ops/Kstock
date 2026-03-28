from __future__ import annotations

from typing import Any

import pandas as pd

from services.models import ChartPayload


class ChartService:
    def _to_chart_df(self, df: Any) -> pd.DataFrame | None:
        if df is None or not isinstance(df, pd.DataFrame) or df.empty:
            return None

        out = df.copy()
        required = ["date", "open", "high", "low", "close"]
        if not all(c in out.columns for c in required):
            return None

        out["date"] = pd.to_datetime(out["date"], errors="coerce")
        out = out.dropna(subset=["date", "open", "high", "low", "close"])
        out = out.reset_index(drop=True)

        if out.empty:
            return None

        return out

    def from_collected(self, collected) -> ChartPayload:
        df = self._to_chart_df(getattr(collected, "daily_df", None))
        meta = getattr(collected, "meta", None)
        code = getattr(collected, "code", "")
        name = getattr(collected, "name", "")
        warnings = list(getattr(collected, "warnings", []) or [])

        if df is None:
            return ChartPayload(
                code=code,
                name=name,
                title=f"{code} {name}".strip(),
                meta=meta,
                daily_df=None,
                feature_dict={},
                warnings=warnings,
                message="차트용 데이터가 없거나 컬럼이 부족합니다.",
                valid=False,
                row_count=0,
                last_date=None,
                last_close=None,
            )

        last_date = str(df["date"].iloc[-1].date()) if len(df) else None
        last_close = float(df["close"].iloc[-1]) if len(df) else None

        return ChartPayload(
            code=code,
            name=name,
            title=f"{code} {name}".strip(),
            meta=meta,
            daily_df=df,
            feature_dict={},
            warnings=warnings,
            message="차트 렌더 완료",
            valid=True,
            row_count=len(df),
            last_date=last_date,
            last_close=last_close,
        )

    def from_analysis(self, result) -> ChartPayload:
        df = self._to_chart_df(getattr(result, "daily_df", None))
        meta = getattr(result, "meta", None)
        code = getattr(result, "code", "")
        name = getattr(result, "name", "")
        feature_dict = dict(getattr(result, "feature_dict", {}) or {})
        warnings = list(getattr(result, "warnings", []) or [])

        if df is None:
            return ChartPayload(
                code=code,
                name=name,
                title=f"{code} {name}".strip(),
                meta=meta,
                daily_df=None,
                feature_dict=feature_dict,
                warnings=warnings,
                message="분석 결과는 있으나 차트용 데이터가 없습니다.",
                valid=False,
                row_count=0,
                last_date=None,
                last_close=None,
            )

        last_date = str(df["date"].iloc[-1].date()) if len(df) else None
        last_close = float(df["close"].iloc[-1]) if len(df) else None

        return ChartPayload(
            code=code,
            name=name,
            title=f"{code} {name}".strip(),
            meta=meta,
            daily_df=df,
            feature_dict=feature_dict,
            warnings=warnings,
            message="차트 렌더 완료",
            valid=True,
            row_count=len(df),
            last_date=last_date,
            last_close=last_close,
        )