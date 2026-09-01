from __future__ import annotations

import copy
import pandas as pd

from common.debug_utils import append_jsonl_debug
from domains.rs.rs_logic_domain import (
    INDUSTRY_MOMENTUM_MODEL_VERSION,
    LEGACY_RS_MODEL_VERSION,
    IndustryMomentumConfig,
    LaggardConfig,
    compute_rs_groups,
)
from domains.rs.rs_model_policy import RSModelPolicy, load_rs_model_policy
from shared.models import CollectedSymbolData, RSComputedData, RSGroupResult, RSItem, SymbolMeta


class RSService:
    def __init__(
        self,
        cfg: LaggardConfig | None = None,
        *,
        industry_cfg: IndustryMomentumConfig | None = None,
        model_policy: RSModelPolicy | None = None,
    ):
        self.cfg = cfg or LaggardConfig()
        self.industry_cfg = industry_cfg or IndustryMomentumConfig()
        self.model_policy = model_policy or load_rs_model_policy()

    def _is_usable_price_df(self, df: object) -> bool:
        if not isinstance(df, pd.DataFrame) or df.empty:
            return False
        if "date" not in df.columns or "close" not in df.columns:
            return False
        min_rows = max(
            self.cfg.ma_window,
            self.cfg.rs_window,
            self.cfg.corr_lookback,
            self.industry_cfg.return_window_long,
            self.industry_cfg.volume_base_window,
        ) + 5
        return len(df) >= min_rows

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

    @staticmethod
    def _merge_model_items(
        active_groups: list[RSGroupResult],
        shadow_groups: list[RSGroupResult],
        *,
        active_model: str,
        shadow_model: str,
    ) -> tuple[list[RSGroupResult], dict[str, RSItem]]:
        active_by_code = {
            item.code: item
            for group in active_groups
            for item in group.items
        }
        shadow_by_code = {
            item.code: item
            for group in shadow_groups
            for item in group.items
        }
        merged_by_code: dict[str, RSItem] = {}
        for code in sorted(set(active_by_code) | set(shadow_by_code)):
            active = active_by_code.get(code)
            shadow = shadow_by_code.get(code)
            source = active or shadow
            if source is None:
                continue
            merged = copy.deepcopy(source)
            legacy = active if active_model == LEGACY_RS_MODEL_VERSION else shadow
            industry = active if active_model == INDUSTRY_MOMENTUM_MODEL_VERSION else shadow
            merged.rs_model_version = active_model
            merged.shadow_rs_model_version = shadow_model
            merged.legacy_total_score = getattr(legacy, "total_score", None)
            merged.shadow_total_score = getattr(shadow, "total_score", None)
            if legacy is not None:
                merged.rs_gap = getattr(legacy, "rs_gap", None)
                merged.similarity = getattr(legacy, "similarity", None)
                merged.trend_score = getattr(legacy, "trend_score", None)
            if industry is not None:
                for field_name in (
                    "rs_industry_key",
                    "rs_industry_label",
                    "industry_momentum_score",
                    "stock_leadership_score",
                    "industry_return_20d",
                    "industry_return_60d",
                    "stock_return_20d",
                    "stock_return_60d",
                    "industry_breadth_20d",
                    "volume_ratio_5_20",
                    "volume_confirmation_score",
                    "leader_confidence",
                ):
                    setattr(merged, field_name, getattr(industry, field_name, None))
                if active_model == INDUSTRY_MOMENTUM_MODEL_VERSION:
                    merged.leader_code = industry.leader_code
                    merged.leader_name = industry.leader_name
                    merged.is_leader = industry.is_leader
                    merged.is_laggard_candidate = False
            merged_by_code[code] = merged

        merged_groups = copy.deepcopy(active_groups)
        for group in merged_groups:
            group.items = [merged_by_code[item.code] for item in group.items if item.code in merged_by_code]
        return merged_groups, merged_by_code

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

        active_model = self.model_policy.active_model
        shadow_model = self.model_policy.shadow_model
        active_groups = compute_rs_groups(
            price_map=price_map,
            meta_map=meta_map,
            config=self.cfg,
            model_version=active_model,
            industry_config=self.industry_cfg,
        )
        shadow_groups = compute_rs_groups(
            price_map=price_map,
            meta_map=meta_map,
            config=self.cfg,
            model_version=shadow_model,
            industry_config=self.industry_cfg,
        )
        groups, by_code = self._merge_model_items(
            active_groups,
            shadow_groups,
            active_model=active_model,
            shadow_model=shadow_model,
        )
        return RSComputedData(
            groups=groups,
            by_code=by_code,
            active_model_version=active_model,
            shadow_model_version=shadow_model,
        )
