from __future__ import annotations

from typing import Any, List

import matplotlib
import matplotlib.patches as patches
from matplotlib.figure import Figure

for _fn in ["Malgun Gothic", "NanumGothic", "AppleGothic", "Noto Sans KR"]:
    try:
        matplotlib.font_manager.findfont(_fn, fallback_to_default=False)
        matplotlib.rcParams["font.family"] = _fn
        break
    except Exception:
        pass

matplotlib.rcParams["axes.unicode_minus"] = False


class ChartRenderer:
    def __init__(self) -> None:
        self.lookback = 120
        self.offset = 0
        self.min_lookback = 20
        self.max_lookback = 300

    def _clamp_lookback(self) -> None:
        self.lookback = max(self.min_lookback, min(self.max_lookback, int(self.lookback)))

    def get_max_offset(self, total_rows: int) -> int:
        total = max(0, int(total_rows))
        self._clamp_lookback()
        visible = min(self.lookback, total)
        return max(0, total - visible)

    def set_offset(self, offset: int, total_rows: int) -> None:
        self.offset = max(0, min(int(offset), self.get_max_offset(total_rows)))

    def zoom_in(self) -> None:
        self.lookback = max(self.min_lookback, int(self.lookback * 0.8))
        self._clamp_lookback()

    def zoom_out(self) -> None:
        self.lookback = min(self.max_lookback, int(self.lookback * 1.25))
        self._clamp_lookback()

    def pan_left(self, step: int = 20) -> None:
        self.offset += max(1, int(step))

    def pan_right(self, step: int = 20) -> None:
        self.offset = max(0, self.offset - max(1, int(step)))

    def reset_view(self, lookback: int = 120) -> None:
        self.lookback = max(self.min_lookback, min(self.max_lookback, int(lookback)))
        self.offset = 0

    def _draw_empty(self, fig: Figure, message: str) -> None:
        fig.clear()
        ax = fig.add_subplot(111)
        ax.axis("off")
        ax.text(0.5, 0.5, message, ha="center", va="center", fontsize=12)
        fig.canvas.draw_idle()

    def _resolve_series(self, df: Any, candidates: List[str]) -> list[float] | None:
        cols = list(getattr(df, "columns", []))
        target = next((c for c in candidates if c in cols), None)
        if not target:
            return None

        try:
            raw = df[target].tolist()
        except Exception:
            return None

        out: list[float] = []
        for x in raw:
            s = str(x).replace(",", "").replace("+", "").strip()
            try:
                out.append(float(s))
            except Exception:
                out.append(float("nan"))
        return out

    def _resolve_dates(self, df: Any) -> list[str]:
        cols = list(getattr(df, "columns", []))
        target = next((c for c in ["date", "일자", "날짜", "Date"] if c in cols), None)
        if not target:
            return [str(i) for i in range(len(df))]
        try:
            return [str(v).strip() for v in df[target].tolist()]
        except Exception:
            return [str(i) for i in range(len(df))]

    def _sma(self, values: list[float], window: int) -> list[float]:
        if window <= 1:
            return values[:]
        out = [float("nan")] * len(values)
        for i in range(window - 1, len(values)):
            chunk = [v for v in values[i - window + 1 : i + 1] if v == v]
            if chunk:
                out[i] = sum(chunk) / len(chunk)
        return out

    def _get_window_bounds(self, total_rows: int) -> tuple[int, int]:
        n = max(0, int(total_rows))
        self.set_offset(self.offset, n)
        end_idx = max(0, n - self.offset)
        start_idx = max(0, end_idx - self.lookback)

        if start_idx >= end_idx:
            start_idx = max(0, n - self.lookback)
            end_idx = n
            self.offset = 0

        return start_idx, end_idx

    def _format_overlay_value(self, key: str, value: Any) -> str | None:
        if value is None:
            return None
        if key in {"foreign_avg", "foreign_gap_pct"} and isinstance(value, dict):
            order = ["5", "20", "40"]
            parts: list[str] = []
            for subkey in order:
                subvalue = value.get(subkey)
                if subvalue is None:
                    continue
                if isinstance(subvalue, (int, float)) and subvalue == subvalue:
                    if key == "foreign_avg":
                        parts.append(f"{subkey}:{subvalue:,.0f}")
                    else:
                        parts.append(f"{subkey}:{subvalue:.2f}%")
            return f"{key}: {' | '.join(parts)}" if parts else None
        if isinstance(value, float) and value == value:
            if abs(value) >= 1000:
                return f"{key}: {value:,.0f}"
            return f"{key}: {value:.4f}".rstrip("0").rstrip(".")
        return f"{key}: {value}"

    def render(self, fig: Figure, df: Any, title: str, feat: Any = None) -> None:
        if df is None:
            self._draw_empty(fig, "차트 데이터가 없습니다.")
            return

        try:
            if len(df) == 0:
                self._draw_empty(fig, "차트 데이터가 비어 있습니다.")
                return
        except Exception:
            self._draw_empty(fig, "차트 데이터 형식을 확인하세요.")
            return

        try:
            df2 = df.copy()
        except Exception:
            self._draw_empty(fig, "차트 데이터 복사에 실패했습니다.")
            return

        if "date" in getattr(df2, "columns", []):
            df2 = df2.sort_values("date")
        elif "일자" in getattr(df2, "columns", []):
            df2 = df2.sort_values("일자")

        open_all = self._resolve_series(df2, ["open", "시가", "Open"])
        high_all = self._resolve_series(df2, ["high", "고가", "High"])
        low_all = self._resolve_series(df2, ["low", "저가", "Low"])
        close_all = self._resolve_series(df2, ["close", "현재가", "종가", "Close"])
        volume_all = self._resolve_series(df2, ["volume", "거래량", "Volume"]) or [0.0] * len(df2)
        foreign_avg_all = self._resolve_series(df2, ["foreign_avg", "외국인평단가", "foreign_avg_price"])
        dates_all = self._resolve_dates(df2)

        if not all([open_all, high_all, low_all, close_all]):
            self._draw_empty(fig, "차트 필수 컬럼(open/high/low/close)이 없습니다.")
            return

        ma5_all = self._sma(close_all, 5)
        ma20_all = self._sma(close_all, 20)
        ma60_all = self._sma(close_all, 60)
        ma120_all = self._sma(close_all, 120)
        vol20_all = self._sma(volume_all, 20)

        start_idx, end_idx = self._get_window_bounds(len(df2))
        if start_idx >= end_idx:
            self._draw_empty(fig, "표시할 차트 구간이 없습니다.")
            return

        open_ = open_all[start_idx:end_idx]
        high = high_all[start_idx:end_idx]
        low = low_all[start_idx:end_idx]
        close = close_all[start_idx:end_idx]
        volume = volume_all[start_idx:end_idx]
        foreign_avg = foreign_avg_all[start_idx:end_idx] if foreign_avg_all else None
        dates = dates_all[start_idx:end_idx]
        ma5 = ma5_all[start_idx:end_idx]
        ma20 = ma20_all[start_idx:end_idx]
        ma60 = ma60_all[start_idx:end_idx]
        ma120 = ma120_all[start_idx:end_idx]
        vol20 = vol20_all[start_idx:end_idx]

        fig.clear()
        gs = fig.add_gridspec(2, 1, height_ratios=[3, 1], hspace=0.05)
        ax = fig.add_subplot(gs[0])
        axv = fig.add_subplot(gs[1], sharex=ax)

        ax.set_title(f"{title} | bars={len(df2)} | lookback={self.lookback} | offset={self.offset}", fontsize=10)

        width = 0.6
        for i in range(len(close)):
            o, h, l, c = open_[i], high[i], low[i], close[i]
            ax.vlines(i, l, h, linewidth=1)
            y0 = min(o, c)
            hgt = abs(c - o) or 0.1
            rising = c >= o
            rect = patches.Rectangle(
                (i - width / 2, y0),
                width,
                hgt,
                fill=rising,
                linewidth=1,
                alpha=0.35 if rising else 0.15,
            )
            ax.add_patch(rect)

        ax.plot(ma5, linewidth=1, label="MA5")
        ax.plot(ma20, linewidth=1, label="MA20")
        ax.plot(ma60, linewidth=1, label="MA60")
        ax.plot(ma120, linewidth=1, label="MA120")

        if foreign_avg and any(v == v for v in foreign_avg):
            ax.plot(foreign_avg, linewidth=1.2, linestyle="--", label="ForeignAvg")

        info = feat.to_dict() if hasattr(feat, "to_dict") else (feat if isinstance(feat, dict) else {})
        foreign_avg_info = info.get("foreign_avg") if isinstance(info, dict) else None
        if isinstance(foreign_avg_info, dict):
            ref_lines = [
                ("5", "ForeignAvg5", "#9467bd"),
                ("20", "ForeignAvg20", "#8c564b"),
                ("40", "ForeignAvg40", "#e377c2"),
            ]
            for key, label, color in ref_lines:
                value = foreign_avg_info.get(key)
                if isinstance(value, (int, float)) and value == value:
                    ax.axhline(float(value), linewidth=1.0, linestyle=":", color=color, alpha=0.8, label=label)

        ax.legend(loc="upper left", fontsize=8)
        ax.grid(True, linewidth=0.3)

        axv.bar(range(len(volume)), volume, width=0.6)
        axv.plot(vol20, linewidth=1, label="Vol20MA")
        axv.legend(loc="upper left", fontsize=8)
        axv.grid(True, linewidth=0.3)

        ax.tick_params(axis="x", labelbottom=False)

        if len(dates) > 1:
            tick_idx = list(range(0, len(dates), max(1, len(dates) // 6)))
            if tick_idx[-1] != len(dates) - 1:
                tick_idx.append(len(dates) - 1)
            axv.set_xticks(tick_idx)
            axv.set_xticklabels([dates[i] for i in tick_idx], fontsize=8)

        fig.canvas.draw_idle()