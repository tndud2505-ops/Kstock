from __future__ import annotations

import pandas as pd

from common.debug_utils import append_jsonl_debug
from domains.rs.rs_logic_domain import LaggardConfig
from domains.rs.daily_lead_lag_score import DAILY_LEAD_LAG_SCORE_VERSION, compute_daily_lead_lag_groups
from domains.rs.grouping import resolve_rs_group_key
from domains.rs.daily_lead_lag_cache import DailyLeadLagCache, DEFAULT_DAILY_SCORE_CACHE_DIR
from shared.models import CollectedSymbolData, RSComputedData, RSGroupResult, RSItem, SymbolMeta


class RSService:
    def __init__(self, cfg: LaggardConfig | None = None, *, score_cache_dir=DEFAULT_DAILY_SCORE_CACHE_DIR):
        # Legacy constructor retained for callers. Daily model internals are fixed;
        # only recommendation outer weights are configurable/trainable.
        self.cfg = cfg or LaggardConfig()
        self.score_cache_dir = score_cache_dir
        self.last_score_cache_stats = {}

    def _is_usable_price_df(self, df: object) -> bool:
        if not isinstance(df, pd.DataFrame) or df.empty:
            return False
        if "date" not in df.columns or "close" not in df.columns:
            return False
        # Keep short histories in the universe; the model emits insufficient_sample
        # and zero contribution instead of excluding them or reusing legacy RS.
        return len(df) >= 2

    def _build_inputs(self, collected_by_code: dict[str, CollectedSymbolData]) -> tuple[dict[str, pd.DataFrame], dict[str, SymbolMeta], dict[str, str]]:
        price_map: dict[str, pd.DataFrame] = {}
        meta_map: dict[str, SymbolMeta] = {}
        skipped: dict[str, str] = {}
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

    def compute_from_collected(self, collected_by_code: dict[str, CollectedSymbolData]) -> RSComputedData:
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

        cache = DailyLeadLagCache(self.score_cache_dir) if self.score_cache_dir is not None else None
        groups = compute_daily_lead_lag_groups(price_map=price_map, meta_map=meta_map, cache=cache)
        self.last_score_cache_stats = dict(cache.stats) if cache is not None else {}
        # Full-universe scan rows retain unavailable symbols. Give those rows an
        # explicit zero/insufficient result from this computation, not a legacy
        # score or an invented relation. Collection/publication readiness gates
        # still decide whether missing data is tolerable.
        groups_by_key = {group.group_key: group for group in groups}
        for code, reason in skipped.items():
            collected = collected_by_code[code]
            meta = getattr(collected, "meta", None) or SymbolMeta(
                code=code, name=getattr(collected, "name", code),
            )
            group_key = resolve_rs_group_key(meta)
            group = groups_by_key.get(group_key)
            if group is None:
                group = RSGroupResult(group_key=group_key, leader_code=None, leader_name=None)
                groups.append(group)
                groups_by_key[group_key] = group
            group.items.append(RSItem(
                code=code, name=meta.name, group_key=group_key,
                leader_code=None, leader_name=None,
                rs_value=None, rs_gap=None, similarity=None, trend_score=None,
                total_score=0.0, rs_scoring_version=DAILY_LEAD_LAG_SCORE_VERSION,
                lead_lag_status="insufficient_sample",
                notes=[DAILY_LEAD_LAG_SCORE_VERSION, "insufficient_sample", str(reason)],
            ))
        return RSComputedData(groups=groups, by_code=self._index_results(groups))
