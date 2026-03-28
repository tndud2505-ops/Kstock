from __future__ import annotations

from typing import Dict

import pandas as pd

from common.debug_utils import append_jsonl_debug
from logic.rs_laggard import LaggardConfig, compute_rs
from services.models import CollectedSymbolData, RSComputedData, RSGroupResult, RSItem, SymbolMeta


class RSService:
    def __init__(self, cfg: LaggardConfig | None = None):
        self.cfg = cfg or LaggardConfig()

    def _is_usable_price_df(self, df: object) -> bool:
        if not isinstance(df, pd.DataFrame) or df.empty:
            return False
        if "date" not in df.columns or "close" not in df.columns:
            return False
        min_rows = max(self.cfg.ma_window, self.cfg.rs_window, self.cfg.corr_lookback) + 5
        return len(df) >= min_rows

    def _build_inputs(
        self,
        collected_by_code: Dict[str, CollectedSymbolData],
    ) -> tuple[Dict[str, pd.DataFrame], Dict[str, SymbolMeta], Dict[str, str]]:
        price_map: Dict[str, pd.DataFrame] = {}
        meta_map: Dict[str, SymbolMeta] = {}
        skipped: Dict[str, str] = {}

        for code, collected in collected_by_code.items():
            df = getattr(collected, "daily_df", None)
            if not getattr(collected, "ok", False):
                skipped[code] = getattr(collected, "error", None) or "invalid_collected"
                continue
            if not self._is_usable_price_df(df):
                skipped[code] = "invalid_price_df"
                continue
            price_map[code] = df
            meta_map[code] = getattr(collected, "meta", None) or SymbolMeta(code=code, name=getattr(collected, "name", code))

        return price_map, meta_map, skipped

    def _index_results(self, groups: list[RSGroupResult]) -> dict[str, RSItem]:
        indexed: dict[str, RSItem] = {}
        for group in groups:
            for item in group.items:
                indexed[item.code] = item
        return indexed

    def compute_from_collected(self, collected_by_code: Dict[str, CollectedSymbolData]) -> RSComputedData:
        price_map, meta_map, skipped = self._build_inputs(collected_by_code)
        if not price_map:
            raise RuntimeError("RS 계산용 데이터가 없습니다. 먼저 스캔을 수행하세요.")

        sample_codes = list(price_map.keys())[:10]
        append_jsonl_debug(
            "rs_service",
            "compute_input_summary",
            {
                "price_map_count": len(price_map),
                "meta_map_count": len(meta_map),
                "sample": [
                    {
                        "code": code,
                        "name": meta_map[code].name,
                        "group_key": meta_map[code].group_key,
                        "industry": meta_map[code].industry,
                        "sub_industry": meta_map[code].sub_industry,
                    }
                    for code in sample_codes
                ],
                "skipped": skipped,
            },
        )

        groups = compute_rs(price_map=price_map, meta_map=meta_map, config=self.cfg)
        return RSComputedData(groups=groups, by_code=self._index_results(groups))