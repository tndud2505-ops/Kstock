from __future__ import annotations

import hashlib
import json
import math
import pickle
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from collections import Counter
from statistics import mean, pstdev
from typing import Any, Callable, Iterable
from urllib.parse import urlparse

from shared.models.recommendation import RecommendationRowData

from .research_models import ResearchEvidence
from .research_policy_domain import is_score_eligible, normalize_source_tier, normalize_theme_type, strict_bool, theme_risk
from .research_store_infra import LongTermResearchStore, LongTermReviewJournal
from .execution_policy_domain import current_holding_qty, is_longterm_owned
from .entry_risk_policy import ADJUSTED_DAILY_BASIS, positive, session_date
from .industry_groups import comparison_industry
from .rebalance_logic_domain import holding_sessions_for_position
from .scoring_policy import (
    DEFAULT_LONGTERM_PORTFOLIO_PROFILE,
    DEFAULT_LONGTERM_SCORE_PROFILE,
    LongTermPortfolioProfile,
    LongTermScoreProfile,
    compute_industry_turnaround_score,
    compute_liquidity_risk_score,
    compute_longterm_score,
    compute_stock_recovery_score,
)
from .state_cycle_domain import (
    price_sell_confirmation,
    TRADE_DECISION_BUY_OR_ADD,
    TRADE_DECISION_BUY_OR_HOLD,
    TRADE_DECISION_SMALL_NEW_BUY,
    classify_industry_state,
    classify_stock_state,
    classify_trade_decision,
    industry_state_label,
    normalize_industry_state,
    normalize_stock_state,
    normalize_trade_decision,
    stock_state_label,
    trade_decision_label,
    trade_decision_weight_multiplier,
    scenario_trade_weight_multiplier,
)


KST = timezone(timedelta(hours=9))
RESEARCH_INTERVAL_DAYS = 7
SNAPSHOT_STALE_HOURS = 96
OFFICIAL_EVENT_SCORE_MAX_AGE_DAYS = 180
ISSUE_HEAT_MAX_AGE_DAYS = 30
ISSUE_HEAT_SCALE = 25.0
STRATEGY_SCOPE = "longterm_research_only"
DEFAULT_INDUSTRY_TAXONOMY_PATH = Path("config/longterm_industry_taxonomy.json")
DEFAULT_THEME_TAXONOMY_PATH = Path("config/longterm_theme_taxonomy.json")
DEFAULT_NEWS_TOPIC_TAXONOMY_PATH = Path("config/longterm_news_topic_taxonomy.json")
DEFAULT_ISSUE_CLASSIFICATION_POLICY_PATH = Path("config/longterm_issue_classification_policy.json")
UNCLASSIFIED_SECTORS = {"", "unset", "none", "null", "nan", "other"}
DATA_CHECK_SCORE_CAP = 39.9
MIN_CLASSIFICATION_CONFIDENCE = 0.70
LONGTERM_SCENARIO_HARD_RISK_FLAGS = frozenset(
    {
        "daily_cache_missing",
        "industry_classification_missing",
        "insufficient_12m_history",
        "low_classification_confidence",
        "sub_industry_missing",
        "value_chain_missing",
        "manual_review_required",
        "high_atr",
        "thin_volume",
        "overheated_3m",
        "overheated_12m",
        "extended_momentum_chase_risk",
    }
)
SOURCE_REGISTRY = [
    {
        "name": "KRX 시장데이터",
        "source_tier": "exchange",
        "url": "https://data.krx.co.kr/contents/MDC/MAIN/main/index.cmd",
        "usage": "산업지수, 시장 폭, 거래대금 확인",
        "score_eligible": True,
    },
    {
        "name": "KIND",
        "source_tier": "exchange",
        "url": "https://kind.krx.co.kr/",
        "usage": "상장사 공시와 거래소 공지 확인",
        "score_eligible": True,
    },
    {
        "name": "OpenDART",
        "source_tier": "disclosure",
        "url": "https://opendart.fss.or.kr/intro/main.do",
        "usage": "기업 공시와 정기보고서 확인",
        "score_eligible": True,
    },
    {
        "name": "금융위 정책자료",
        "source_tier": "government",
        "url": "https://www.fsc.go.kr/eng/pr010101",
        "usage": "정책 이벤트와 자본시장 제도 변경 확인",
        "score_eligible": True,
    },
]

LONGTERM_DATA_NOTES = [
    "장기 보드는 longterm_universe_snapshot 기준으로 다시 만들며 자동매매 후보를 쓰지 않습니다.",
    "3/6/12개월 수익률은 캐시와 일봉 데이터가 준비된 경우에만 채워집니다.",
    "리스크 지표는 매수/매도 권한이 아니라 검토 라벨입니다.",
    "리서치 최신성과 스캔 최신성은 따로 추적합니다.",
    "뉴스와 정치 테마는 관찰 문맥으로만 표시합니다.",
    "점수 허용 연한을 넘긴 공식 이벤트는 계속 보이지만 점수 입력에는 쓰지 않습니다.",
]

LEGACY_LONGTERM_TEXT_MAP = {
    "KRX Data": "KRX 시장데이터",
    "FSC policy releases": "금융위 정책자료",
    "KRX Data is the official lane for sector/index, trading value, and breadth-style market facts.": "KRX 시장데이터는 산업지수, 거래대금, 시장 폭 성격의 시장 팩트를 확인하는 공식 출처입니다.",
    "Use as source data for industry rotation, not as a standalone buy signal.": "산업 로테이션 판단의 공식 원자료로만 사용하고, 단독 매수 신호로 쓰지 않습니다.",
    "KIND is the KRX disclosure channel for listed-company disclosures and market notices.": "KIND는 상장사 공시와 거래소 공지를 확인하는 KRX 공식 채널입니다.",
    "Use to verify exchange notices before any score-eligible event is added.": "점수 반영 후보를 넣기 전, 거래소 공지를 먼저 확인합니다.",
    "OpenDART provides official disclosure report metadata and documents for Korean corporations.": "OpenDART는 국내 상장사의 공식 공시 메타데이터와 원문 문서를 제공합니다.",
    "Use to verify filings and issuer-specific events.": "발행사 공시와 종목별 이벤트를 확인하는 데 사용합니다.",
    "Corporate Value-up policy is a verified policy theme, but remains watch-only until issuer-level official evidence is mapped.": "기업 밸류업 정책은 검증된 정책 테마이지만, 발행사 단위 공식 근거가 연결되기 전까지는 관찰 전용입니다.",
    "Industry momentum is a documented research hypothesis, but academic evidence is methodology support, not score-eligible live evidence.": "산업 모멘텀은 문헌 근거가 있는 연구 가설이지만, 학술 자료는 방법론 참고이지 점수 반영용 실시간 근거는 아닙니다.",
    "Moskowitz and Grinblatt document industry momentum as a component of stock momentum.": "Moskowitz와 Grinblatt는 산업 모멘텀이 개별 종목 모멘텀의 일부라고 설명합니다.",
    "Intermediate-term stock momentum supports reviewing 3 to 12 month trend windows, but is not a direct order trigger.": "중기 주가 모멘텀은 3~12개월 추세 검토에는 도움이 되지만, 직접 주문 트리거로 쓰지 않습니다.",
    "Jegadeesh and Titman document positive returns over three- to twelve-month holding periods; keep as methodology-only evidence.": "Jegadeesh와 Titman은 3~12개월 보유 구간의 양의 수익 특성을 설명하며, 여기서는 방법론 참고로만 둡니다.",
    "Momentum can suffer crash-like losses after market declines and high volatility, so high drawdown and volatility remain review risks.": "모멘텀 전략은 급락장과 고변동성 구간에서 급락형 손실을 겪을 수 있어, 낙폭과 변동성은 계속 리스크로 점검해야 합니다.",
    "Verified policy theme; do not connect directly to orders.": "검증된 정책 테마지만 주문과 직접 연결하지 않습니다.",
    "Daniel and Moskowitz support treating drawdown and volatility as risk-review labels, not buy signals.": "Daniel과 Moskowitz는 낙폭과 변동성을 매수 신호가 아니라 리스크 검토 라벨로 다루는 접근을 뒷받침합니다.",
    "Business-cycle sector rotation can help drawdown review, but nowcasting uncertainty makes it unsuitable for automatic scoring in v1.": "경기순환 기반 산업 로테이션은 낙폭 검토에는 도움이 될 수 있지만, 현재 시점 추정의 불확실성이 커서 v1 자동 점수화에는 부적합합니다.",
    "Use macro regime research as watch context until official data mapping and outcome evidence exist.": "공식 데이터 매핑과 성과 검증이 준비될 때까지는 매크로 국면 연구를 관찰 문맥으로만 사용합니다.",
}

SCENARIO_POLICIES = [
    {
        "scenario_id": "quality_core_monthly",
        "label": "품질 코어 종가형",
        "objective": "일봉 종가 기준으로 산업군 우선 + 종목 회복 후보를 매일 재평가합니다.",
        "rebalance_interval": "daily_close_review_next_session_execution",
        "allowed_buckets": {"core_review", "watch_review"},
        "allow_soft_risk_review": True,
        "min_score": 58.0,
        "max_positions": 10,
        "max_sector_weight_pct": 30.0,
        "max_single_weight_pct": 10.0,
        "estimated_round_trip_cost_bps": 30.0,
    },
    {
        "scenario_id": "defensive_core_quarterly",
        "label": "방어 코어 종가형",
        "objective": "핵심 후보만 남기고 매일 종가에 편중과 회전율을 더 보수적으로 점검합니다.",
        "rebalance_interval": "daily_close_review_next_session_execution",
        "allowed_buckets": {"core_review"},
        "allow_soft_risk_review": False,
        "min_score": 70.0,
        "max_positions": 8,
        "max_sector_weight_pct": 25.0,
        "max_single_weight_pct": 8.0,
        "estimated_round_trip_cost_bps": 15.0,
    },
    {
        "scenario_id": "broad_rotation_watch",
        "label": "분산 로테이션 감시",
        "objective": "여러 산업의 중상위 후보를 넓게 관찰하되 주문은 연결하지 않습니다.",
        "rebalance_interval": "daily_close_watch_only",
        "allowed_buckets": {"core_review", "watch_review"},
        "allow_soft_risk_review": True,
        "min_score": 58.0,
        "max_positions": 16,
        "max_sector_weight_pct": 25.0,
        "max_single_weight_pct": 6.25,
        "estimated_round_trip_cost_bps": 20.0,
    },
]

COST_MODEL_LIMITATIONS = [
    "taxes_not_included",
    "slippage_not_included",
    "spread_not_included",
    "rank_weight_change_not_included",
    "liquidity_specific_cost_not_included",
]
COST_STRESS_MULTIPLIER = 3.0
DEFAULT_OUTCOME_BENCHMARK_CODE = "KOSPI"
DEFAULT_OUTCOME_BENCHMARK_LABEL = "KOSPI"
DEFAULT_OUTCOME_EXCESS_HURDLE_PCT = {"1m": 0.5, "3m": 1.5, "6m": 3.0}
LONGTERM_POINT_IN_TIME_RAW_FIELDS = (
    "industry_return_3m",
    "industry_return_6m",
    "industry_return_12m",
    "industry_breadth_positive",
    "industry_long_ma_above",
    "industry_rs_score",
    "stock_return_3m",
    "stock_return_6m",
    "stock_return_12m",
    "above_ma120",
    "cycle_phase",
    "stock_rs_score",
    "gap20",
    "gap60",
    "vol_ratio",
    "atr",
    "has_average_trading_value",
)
DEFAULT_SOURCE_CLASSES = ("official_policy", "official_contract", "issuer_event", "sector_news", "rumor_watch")
DEFAULT_MAPPING_TIERS = ("direct_beneficiary", "value_chain_beneficiary", "reference_only")
SECTOR_OUTCOME_BENCHMARKS = {
    "semiconductor": {"code": "KRX_SEMICONDUCTOR", "label": "KRX 반도체"},
    "반도체": {"code": "KRX_SEMICONDUCTOR", "label": "KRX 반도체"},
    "software": {"code": "KRX_SOFTWARE", "label": "KRX 소프트웨어"},
    "소프트웨어": {"code": "KRX_SOFTWARE", "label": "KRX 소프트웨어"},
    "battery": {"code": "KRX_BATTERY", "label": "KRX 2차전지"},
    "2차전지": {"code": "KRX_BATTERY", "label": "KRX 2차전지"},
    "bio": {"code": "KRX_HEALTHCARE", "label": "KRX 헬스케어"},
    "healthcare": {"code": "KRX_HEALTHCARE", "label": "KRX 헬스케어"},
    "bank": {"code": "KRX_BANKS", "label": "KRX 은행"},
    "banks": {"code": "KRX_BANKS", "label": "KRX 은행"},
    "auto": {"code": "KRX_AUTOS", "label": "KRX 자동차"},
    "automobile": {"code": "KRX_AUTOS", "label": "KRX 자동차"},
}


def _now_iso(now_provider: Callable[[], datetime]) -> str:
    return now_provider().astimezone(KST).isoformat(timespec="seconds")


def _canonical_fingerprint(value: Any) -> str:
    def normalize(item: Any) -> Any:
        if isinstance(item, dict):
            return {
                str(key): normalize(nested)
                for key, nested in item.items()
            }
        if isinstance(item, (list, tuple)):
            return [normalize(nested) for nested in item]
        if isinstance(item, float) and not math.isfinite(item):
            return None
        return item

    body = json.dumps(
        normalize(value),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def _normalize_legacy_longterm_text(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    return LEGACY_LONGTERM_TEXT_MAP.get(text, text)


def _parse_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    text = str(value).strip()
    if not text:
        return None
    try:
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        parsed = datetime.fromisoformat(text)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=KST)
        return parsed.astimezone(KST)
    except ValueError:
        return None


def _safe_float(value: Any) -> float | None:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(result) or math.isinf(result):
        return None
    return result


def _round(value: Any, digits: int = 2) -> float | None:
    result = _safe_float(value)
    if result is None:
        return None
    return round(result, digits)


def _clamp(value: float, minimum: float = 0.0, maximum: float = 100.0) -> float:
    return max(minimum, min(maximum, float(value)))


def _avg(values: Iterable[float | None]) -> float | None:
    cleaned = [float(v) for v in values if v is not None and not math.isnan(float(v))]
    if not cleaned:
        return None
    return mean(cleaned)


def _max_drawdown_pct(values: list[float]) -> float | None:
    cleaned = [float(value) for value in values if value and value > 0]
    if len(cleaned) < 2:
        return None
    peak = cleaned[0]
    worst = 0.0
    for value in cleaned:
        peak = max(peak, value)
        if peak > 0:
            worst = min(worst, (value / peak - 1.0) * 100.0)
    return worst


def _volatility_pct(values: list[float], lookback: int = 60) -> float | None:
    window = [float(value) for value in values[-(lookback + 1) :] if value and value > 0]
    if len(window) < 3:
        return None
    returns = [(window[index] / window[index - 1] - 1.0) * 100.0 for index in range(1, len(window))]
    if not returns:
        return None
    return pstdev(returns) * math.sqrt(252)


def _trend_consistency_score(values: list[float], lookback: int = 60) -> float | None:
    window = [float(value) for value in values[-(lookback + 1) :] if value and value > 0]
    if len(window) < 3:
        return None
    up_days = sum(1 for index in range(1, len(window)) if window[index] > window[index - 1])
    return up_days / (len(window) - 1) * 100.0


def _score_from_return(value: float | None) -> float | None:
    if value is None:
        return None
    return _clamp(50.0 + float(value) * 1.35)


def _normalize_code(code: str | None) -> str:
    text = str(code or "").strip().upper()
    return text[1:] if text.startswith("A") and len(text) > 1 else text


def _sector_key(value: Any) -> str:
    return str(value or "").strip().lower().replace(" ", "").replace("_", "").replace("-", "")


def _is_unclassified_sector(value: Any) -> bool:
    return _sector_key(value) in UNCLASSIFIED_SECTORS


def _coerce_datetime(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        parsed = value
    elif hasattr(value, "to_pydatetime"):
        parsed = value.to_pydatetime()
    else:
        parsed = _parse_datetime(str(value or ""))
    if parsed is None:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=KST)
    return parsed.astimezone(KST)


def _business_sessions_between_dates(start: str, end: str) -> int | None:
    try:
        start_date = datetime.fromisoformat(str(start)[:10]).date()
        end_date = datetime.fromisoformat(str(end)[:10]).date()
    except (TypeError, ValueError):
        return None
    if end_date < start_date:
        return None
    cursor = start_date
    sessions = 0
    while cursor < end_date:
        cursor += timedelta(days=1)
        if cursor.weekday() < 5:
            sessions += 1
    return sessions


class LongTermResearchService:
    def __init__(
        self,
        *,
        daily_cache_dir: str | Path = "cache/daily",
        taxonomy_path: str | Path | None = DEFAULT_INDUSTRY_TAXONOMY_PATH,
        theme_taxonomy_path: str | Path | None = DEFAULT_THEME_TAXONOMY_PATH,
        news_topic_taxonomy_path: str | Path | None = DEFAULT_NEWS_TOPIC_TAXONOMY_PATH,
        issue_policy_path: str | Path | None = DEFAULT_ISSUE_CLASSIFICATION_POLICY_PATH,
        store: LongTermResearchStore | None = None,
        now_provider: Callable[[], datetime] | None = None,
        score_profile: LongTermScoreProfile | None = None,
        portfolio_profile: LongTermPortfolioProfile | None = None,
        runtime_profile_metadata: dict[str, Any] | None = None,
    ) -> None:
        self.daily_cache_dir = Path(daily_cache_dir)
        self.taxonomy_path = Path(taxonomy_path) if taxonomy_path else None
        self.taxonomy = self._load_taxonomy(self.taxonomy_path)
        self.theme_taxonomy_path = Path(theme_taxonomy_path) if theme_taxonomy_path else None
        self.theme_taxonomy = self._load_theme_taxonomy(self.theme_taxonomy_path)
        self.news_topic_taxonomy_path = Path(news_topic_taxonomy_path) if news_topic_taxonomy_path else None
        self.news_topic_taxonomy = self._load_news_topic_taxonomy(self.news_topic_taxonomy_path)
        self.issue_policy_path = Path(issue_policy_path) if issue_policy_path else None
        self.issue_policy = self._load_issue_policy(self.issue_policy_path)
        self.store = store or LongTermResearchStore()
        self.now_provider = now_provider or (lambda: datetime.now(KST))
        self.score_profile = score_profile or DEFAULT_LONGTERM_SCORE_PROFILE
        self.portfolio_profile = (
            portfolio_profile or DEFAULT_LONGTERM_PORTFOLIO_PROFILE
        )
        self.runtime_profile_metadata = dict(runtime_profile_metadata or {})

    @staticmethod
    def _load_taxonomy(path: Path | None) -> dict[str, Any]:
        if path is None or not path.is_file():
            return {"schema_version": 2, "industries": [], "code_overrides": {}, "industry_keyword_overrides": {}, "sector_aliases": {}}
        try:
            with path.open("r", encoding="utf-8") as f:
                payload = json.load(f)
        except (OSError, json.JSONDecodeError, TypeError, ValueError):
            return {"schema_version": 2, "industries": [], "code_overrides": {}, "industry_keyword_overrides": {}, "sector_aliases": {}}
        if not isinstance(payload, dict):
            return {"schema_version": 2, "industries": [], "code_overrides": {}, "industry_keyword_overrides": {}, "sector_aliases": {}}
        code_overrides = payload.get("code_overrides") if isinstance(payload.get("code_overrides"), dict) else {}
        industry_keyword_overrides = payload.get("industry_keyword_overrides") if isinstance(payload.get("industry_keyword_overrides"), dict) else {}
        sector_aliases = payload.get("sector_aliases") if isinstance(payload.get("sector_aliases"), dict) else {}
        industries = payload.get("industries") if isinstance(payload.get("industries"), list) else []
        return {
            "schema_version": int(_safe_float(payload.get("schema_version")) or 2),
            "industries": [item for item in industries if isinstance(item, dict)],
            "code_overrides": code_overrides,
            "industry_keyword_overrides": industry_keyword_overrides,
            "sector_aliases": sector_aliases,
        }

    @staticmethod
    def _load_theme_taxonomy(path: Path | None) -> dict[str, Any]:
        if path is None or not path.is_file():
            return {"schema_version": 1, "themes": []}
        try:
            with path.open("r", encoding="utf-8") as handle:
                payload = json.load(handle)
        except (OSError, json.JSONDecodeError, TypeError, ValueError):
            return {"schema_version": 1, "themes": []}
        if not isinstance(payload, dict):
            return {"schema_version": 1, "themes": []}
        raw_themes = payload.get("themes") if isinstance(payload.get("themes"), list) else []
        return {
            "schema_version": int(_safe_float(payload.get("schema_version")) or 1),
            "themes": [item for item in raw_themes if isinstance(item, dict)],
        }

    @staticmethod
    def _load_news_topic_taxonomy(path: Path | None) -> dict[str, Any]:
        if path is None or not path.is_file():
            return {"schema_version": 1, "news_topics": []}
        try:
            with path.open("r", encoding="utf-8") as handle:
                payload = json.load(handle)
        except (OSError, json.JSONDecodeError, TypeError, ValueError):
            return {"schema_version": 1, "news_topics": []}
        if not isinstance(payload, dict):
            return {"schema_version": 1, "news_topics": []}
        raw_topics = payload.get("news_topics") if isinstance(payload.get("news_topics"), list) else []
        return {
            "schema_version": int(_safe_float(payload.get("schema_version")) or 1),
            "news_topics": [item for item in raw_topics if isinstance(item, dict)],
        }

    @staticmethod
    def _load_issue_policy(path: Path | None) -> dict[str, Any]:
        default_payload = {
            "schema_version": 1,
            "source_classes": [{"source_class": value, "score_candidate_eligible": value in {"official_policy", "official_contract", "issuer_event"}} for value in DEFAULT_SOURCE_CLASSES],
            "mapping_tiers": [{"mapping_tier": value, "score_input_review_eligible": value == "direct_beneficiary"} for value in DEFAULT_MAPPING_TIERS],
        }
        if path is None or not path.is_file():
            return default_payload
        try:
            with path.open("r", encoding="utf-8") as handle:
                payload = json.load(handle)
        except (OSError, json.JSONDecodeError, TypeError, ValueError):
            return default_payload
        if not isinstance(payload, dict):
            return default_payload
        source_classes = payload.get("source_classes") if isinstance(payload.get("source_classes"), list) else []
        mapping_tiers = payload.get("mapping_tiers") if isinstance(payload.get("mapping_tiers"), list) else []
        return {
            **default_payload,
            **payload,
            "schema_version": int(_safe_float(payload.get("schema_version")) or 1),
            "source_classes": [item for item in source_classes if isinstance(item, dict)] or default_payload["source_classes"],
            "mapping_tiers": [item for item in mapping_tiers if isinstance(item, dict)] or default_payload["mapping_tiers"],
        }

    @staticmethod
    def _normalized_text_tokens(*values: Any) -> set[str]:
        tokens: set[str] = set()
        for value in values:
            text = str(value or "").strip()
            if not text:
                continue
            tokens.add(_sector_key(text))
            tokens.add(text.lower())
            for part in re.split(r"[\s,./()\-:;·]+", text):
                cleaned = str(part or "").strip()
                if not cleaned:
                    continue
                tokens.add(cleaned.lower())
                tokens.add(_sector_key(cleaned))
        return {token for token in tokens if token}

    @staticmethod
    def _confidence_value(value: Any, default: float) -> float:
        confidence = _safe_float(value)
        if confidence is None:
            return default
        return confidence if confidence <= 1.0 else confidence / 100.0

    def _policy_source_classes(self) -> set[str]:
        items = self.issue_policy.get("source_classes") if isinstance(self.issue_policy, dict) else []
        values = {str(item.get("source_class") or "").strip() for item in items or [] if isinstance(item, dict)}
        return values or set(DEFAULT_SOURCE_CLASSES)

    def _policy_mapping_tiers(self) -> set[str]:
        items = self.issue_policy.get("mapping_tiers") if isinstance(self.issue_policy, dict) else []
        values = {str(item.get("mapping_tier") or "").strip() for item in items or [] if isinstance(item, dict)}
        return values or set(DEFAULT_MAPPING_TIERS)

    def _score_candidate_source_classes(self) -> set[str]:
        items = self.issue_policy.get("source_classes") if isinstance(self.issue_policy, dict) else []
        values = {
            str(item.get("source_class") or "").strip()
            for item in items or []
            if isinstance(item, dict) and bool(strict_bool(item.get("score_candidate_eligible")))
        }
        return values or {"official_policy", "official_contract", "issuer_event"}

    def _score_candidate_mapping_tiers(self) -> set[str]:
        items = self.issue_policy.get("mapping_tiers") if isinstance(self.issue_policy, dict) else []
        values = {
            str(item.get("mapping_tier") or "").strip()
            for item in items or []
            if isinstance(item, dict) and bool(strict_bool(item.get("score_input_review_eligible")))
        }
        return values or {"direct_beneficiary"}

    def _issue_policy_summary(self) -> dict[str, Any]:
        return {
            "schema_version": int(_safe_float((self.issue_policy or {}).get("schema_version")) or 1),
            "source_classes": sorted(self._policy_source_classes()),
            "mapping_tiers": sorted(self._policy_mapping_tiers()),
            "score_candidate_source_classes": sorted(self._score_candidate_source_classes()),
            "score_candidate_mapping_tiers": sorted(self._score_candidate_mapping_tiers()),
        }

    def _normalize_source_class(
        self,
        source_class: Any,
        *,
        source_tier: str,
        theme_type: str,
        affected_codes: list[str],
    ) -> str:
        value = str(source_class or "").strip()
        valid = self._policy_source_classes()
        if value in valid:
            return value
        normalized_theme_type = normalize_theme_type(theme_type)
        normalized_tier = str(source_tier or "").strip().lower()
        if normalized_theme_type == "official_policy_theme":
            return "official_policy"
        if normalized_theme_type in {"political_watch_theme", "rumor_theme"}:
            return "rumor_watch"
        if normalized_theme_type == "news_watch_theme" or normalized_tier == "major_news":
            return "sector_news"
        if normalized_theme_type in {"contract_order_theme", "earnings_revision_theme", "supply_chain_theme"}:
            return "official_contract"
        if affected_codes and normalized_tier in {"official", "semi_official", "government", "exchange", "disclosure"}:
            return "issuer_event"
        if normalized_tier in {"official", "semi_official", "government", "exchange", "disclosure"}:
            return "official_contract"
        return "sector_news"

    def _normalize_mapping_tier(
        self,
        mapping_tier: Any,
        *,
        affected_sector: str | None,
        affected_industries: list[str],
        affected_sub_industries: list[str],
        affected_themes: list[str],
        affected_codes: list[str],
        reference_codes: list[str],
    ) -> str:
        value = str(mapping_tier or "").strip()
        valid = self._policy_mapping_tiers()
        if value in valid:
            return value
        if affected_codes:
            return "direct_beneficiary"
        if (
            str(affected_sector or "").strip()
            or [str(item).strip() for item in affected_industries if str(item).strip()]
            or [str(item).strip() for item in affected_sub_industries if str(item).strip()]
            or [str(item).strip() for item in affected_themes if str(item).strip()]
        ):
            return "direct_beneficiary"
        if reference_codes:
            return "reference_only"
        return "reference_only"

    @staticmethod
    def _mapping_tier_priority(value: str | None) -> int:
        tier = str(value or "reference_only")
        return {
            "direct_beneficiary": 3,
            "value_chain_beneficiary": 2,
            "reference_only": 1,
        }.get(tier, 0)

    @staticmethod
    def _classification_record(
        *,
        sector: str,
        raw_sector: str | None,
        industry_group: str,
        theme_tags: list[str],
        source: str,
        confidence: float,
        industry: str = "",
        sub_industry: str = "",
        value_chain: str = "",
        v2_enforced: bool = False,
        manual_review_requested: bool = False,
    ) -> dict[str, Any]:
        normalized_confidence = round(confidence, 3)
        normalized_industry = industry or industry_group or sector
        review_reason = ""
        needs_manual_review = False
        if _is_unclassified_sector(sector):
            review_reason = "industry_classification_missing"
            needs_manual_review = True
        elif normalized_confidence < MIN_CLASSIFICATION_CONFIDENCE:
            review_reason = "low_classification_confidence"
            needs_manual_review = True
        elif v2_enforced and not sub_industry:
            review_reason = "sub_industry_missing"
            needs_manual_review = True
        elif v2_enforced and not value_chain:
            review_reason = "value_chain_missing"
            needs_manual_review = True
        elif manual_review_requested:
            review_reason = "manual_review_required"
            needs_manual_review = True
        return {
            "sector": sector,
            "raw_sector": raw_sector,
            "industry_group": industry_group,
            "theme_tags": [str(item) for item in theme_tags if str(item).strip()],
            "source": source,
            "confidence": normalized_confidence,
            "is_classified": not _is_unclassified_sector(sector),
            "industry": normalized_industry,
            "sub_industry": sub_industry,
            "value_chain": value_chain,
            "classification_sources": [source],
            "needs_manual_review": needs_manual_review,
            "review_reason": review_reason,
            "v2_enforced": v2_enforced,
        }

    def _taxonomy_entry_for_row(self, row: RecommendationRowData, sector: str) -> dict[str, Any]:
        taxonomy_industries = self.taxonomy.get("industries") if isinstance(self.taxonomy, dict) else []
        if not isinstance(taxonomy_industries, list):
            return {}
        row_tokens = self._normalized_text_tokens(
            row.code,
            sector,
            getattr(row, "industry", None),
            getattr(row, "sub_industry", None),
        )
        code = _normalize_code(row.code)
        for industry_item in taxonomy_industries:
            if not isinstance(industry_item, dict):
                continue
            industry_name = str(industry_item.get("industry") or "")
            industry_keys = self._normalized_text_tokens(industry_item.get("industry_key"), *(industry_item.get("aliases") or []), *(industry_item.get("sector_keys") or []))
            sub_items = industry_item.get("sub_industries") if isinstance(industry_item.get("sub_industries"), list) else []
            for sub_item in sub_items:
                if not isinstance(sub_item, dict):
                    continue
                sub_name = str(sub_item.get("sub_industry") or "")
                sub_keys = self._normalized_text_tokens(sub_item.get("sub_industry_key"), *(sub_item.get("aliases") or []), *(sub_item.get("sector_keys") or []))
                value_items = sub_item.get("value_chains") if isinstance(sub_item.get("value_chains"), list) else []
                for value_item in value_items:
                    if not isinstance(value_item, dict):
                        continue
                    value_name = str(value_item.get("value_chain") or "")
                    value_keys = self._normalized_text_tokens(value_item.get("value_chain_key"), *(value_item.get("aliases") or []), *(value_item.get("sector_keys") or []))
                    codes = {_normalize_code(item) for item in value_item.get("codes") or []}
                    matched = bool(code and code in codes)
                    if not matched:
                        combined_keys = row_tokens & (industry_keys | sub_keys | value_keys)
                        matched = bool(combined_keys)
                    if not matched:
                        continue
                    return {
                        "industry": industry_name,
                        "sub_industry": sub_name,
                        "value_chain": value_name,
                        "theme_tags": [str(item) for item in value_item.get("theme_ids") or sub_item.get("theme_ids") or industry_item.get("theme_ids") or []],
                    }
                if row_tokens & (industry_keys | sub_keys):
                    return {
                        "industry": industry_name,
                        "sub_industry": sub_name,
                        "value_chain": "",
                        "theme_tags": [str(item) for item in sub_item.get("theme_ids") or industry_item.get("theme_ids") or []],
                    }
            if row_tokens & industry_keys:
                return {
                    "industry": industry_name,
                    "sub_industry": "",
                    "value_chain": "",
                    "theme_tags": [str(item) for item in industry_item.get("theme_ids") or []],
                }
        return {}

    def _classification_for_row(self, row: RecommendationRowData) -> dict[str, Any]:
        # Keep per-stock research metadata and its review requirements. Only the
        # comparison/cohort identity comes from the definition shared with the UI.
        classification = self._research_classification_for_row(row)
        key, label, official = comparison_industry(row)
        return self._classification_record(
            sector=key,
            raw_sector=classification.get("raw_sector"),
            industry_group=key,
            theme_tags=classification.get("theme_tags") or [],
            source=classification["source"],
            confidence=classification["confidence"],
            industry=label,
            sub_industry=official,
            value_chain=classification.get("value_chain") or "",
            v2_enforced=classification.get("v2_enforced", False),
            manual_review_requested=(
                strict_bool(getattr(row, "taxonomy_resolution_review_required", False))
                or classification.get("review_reason") == "manual_review_required"
            ),
        )

    def _research_classification_for_row(self, row: RecommendationRowData) -> dict[str, Any]:
        code = _normalize_code(row.code)
        raw_sector = str(row.group_key or "").strip()
        snapshot_review_required = strict_bool(getattr(row, "taxonomy_resolution_review_required", False))
        code_overrides = self.taxonomy.get("code_overrides") if isinstance(self.taxonomy, dict) else {}
        industry_keyword_overrides = self.taxonomy.get("industry_keyword_overrides") if isinstance(self.taxonomy, dict) else {}
        sector_aliases = self.taxonomy.get("sector_aliases") if isinstance(self.taxonomy, dict) else {}
        # Preserve the original metadata rules for the legacy "other" key;
        # the canonical wrapper separately marks missing official industries.
        manual_sector_locked = _sector_key(raw_sector) == "other" or not _is_unclassified_sector(raw_sector)
        override = code_overrides.get(code) if isinstance(code_overrides, dict) else None
        if isinstance(override, dict):
            sector = str(raw_sector if manual_sector_locked else (override.get("sector") or raw_sector or "UNSET")).strip() or "UNSET"
            taxonomy_match = self._taxonomy_entry_for_row(row, sector)
            return self._classification_record(
                sector=sector,
                raw_sector=raw_sector or None,
                industry_group=str(override.get("industry_group") or sector),
                theme_tags=[str(item) for item in override.get("theme_tags") or taxonomy_match.get("theme_tags") or []],
                source=str(override.get("source") or "manual_code"),
                confidence=self._confidence_value(override.get("confidence"), 0.95),
                industry=str(override.get("industry") or taxonomy_match.get("industry") or override.get("industry_group") or sector),
                sub_industry=str(override.get("sub_industry") or taxonomy_match.get("sub_industry") or ""),
                value_chain=str(override.get("value_chain") or taxonomy_match.get("value_chain") or ""),
                v2_enforced=bool(override.get("industry") or override.get("sub_industry") or override.get("value_chain") or taxonomy_match),
            )

        industry_text = " ".join(
            str(value)
            for value in (
                getattr(row, "industry", None),
                getattr(row, "sub_industry", None),
            )
            if value
        )
        if isinstance(industry_keyword_overrides, dict) and industry_text and not manual_sector_locked:
            for keyword, industry_override in industry_keyword_overrides.items():
                if str(keyword) in industry_text and isinstance(industry_override, dict):
                    sector = str(industry_override.get("sector") or raw_sector or "UNSET").strip() or "UNSET"
                    taxonomy_match = self._taxonomy_entry_for_row(row, sector)
                    return self._classification_record(
                        sector=sector,
                        raw_sector=raw_sector or None,
                        industry_group=str(industry_override.get("industry_group") or sector),
                        theme_tags=[str(item) for item in industry_override.get("theme_tags") or taxonomy_match.get("theme_tags") or []],
                        source=str(industry_override.get("source") or "industry_keyword"),
                        confidence=self._confidence_value(industry_override.get("confidence"), 0.88),
                        industry=str(industry_override.get("industry") or taxonomy_match.get("industry") or industry_override.get("industry_group") or sector),
                        sub_industry=str(industry_override.get("sub_industry") or taxonomy_match.get("sub_industry") or ""),
                        value_chain=str(industry_override.get("value_chain") or taxonomy_match.get("value_chain") or ""),
                        v2_enforced=bool(industry_override.get("industry") or industry_override.get("sub_industry") or industry_override.get("value_chain") or taxonomy_match),
                        manual_review_requested=snapshot_review_required,
                    )

        alias = None
        if isinstance(sector_aliases, dict) and raw_sector:
            alias = sector_aliases.get(raw_sector) or sector_aliases.get(raw_sector.lower())
        if isinstance(alias, dict):
            sector = str(raw_sector if manual_sector_locked else (alias.get("sector") or raw_sector or "UNSET")).strip() or "UNSET"
            taxonomy_match = self._taxonomy_entry_for_row(row, sector)
            primary_industry = str(taxonomy_match.get("industry") or raw_sector or alias.get("industry_group") or sector)
            return self._classification_record(
                sector=sector,
                raw_sector=raw_sector,
                industry_group=str(alias.get("industry_group") or sector),
                theme_tags=[str(item) for item in alias.get("theme_tags") or taxonomy_match.get("theme_tags") or []],
                source=str(alias.get("source") or "manual_alias"),
                confidence=self._confidence_value(alias.get("confidence"), 0.85),
                industry=primary_industry,
                sub_industry=str(alias.get("sub_industry") or taxonomy_match.get("sub_industry") or ""),
                value_chain=str(alias.get("value_chain") or taxonomy_match.get("value_chain") or ""),
                v2_enforced=bool(alias.get("industry") or alias.get("sub_industry") or alias.get("value_chain") or taxonomy_match),
                manual_review_requested=snapshot_review_required,
            )

        if _sector_key(raw_sector) != "other" and _is_unclassified_sector(raw_sector):
            return self._classification_record(
                sector="UNSET",
                raw_sector=raw_sector or None,
                industry_group="UNSET",
                theme_tags=[],
                source="missing",
                confidence=0.0,
            )
        taxonomy_match = self._taxonomy_entry_for_row(row, raw_sector)
        return self._classification_record(
            sector=raw_sector,
            raw_sector=raw_sector,
            industry_group=raw_sector,
            theme_tags=[str(item) for item in taxonomy_match.get("theme_tags") or []],
            source="scan_group",
            confidence=0.7,
            industry=str(taxonomy_match.get("industry") or raw_sector),
            sub_industry=str(taxonomy_match.get("sub_industry") or ""),
            value_chain=str(taxonomy_match.get("value_chain") or ""),
            v2_enforced=bool(taxonomy_match),
            manual_review_requested=snapshot_review_required,
        )

    @staticmethod
    def _classification_diagnostics(classification_by_code: dict[str, dict[str, Any]]) -> dict[str, Any]:
        items = [item for item in classification_by_code.values() if isinstance(item, dict)]
        total = len(items)
        classified_count = sum(1 for item in items if item.get("is_classified"))
        manual_count = sum(1 for item in items if str(item.get("source") or "").startswith("manual"))
        source_counts = Counter(str(item.get("source") or "unknown") for item in items)
        low_confidence_count = sum(1 for item in items if (_safe_float(item.get("confidence")) or 0.0) < MIN_CLASSIFICATION_CONFIDENCE)
        manual_review_count = sum(1 for item in items if item.get("needs_manual_review"))
        return {
            "input_count": total,
            "classified_count": classified_count,
            "missing_count": max(0, total - classified_count),
            "coverage_pct": round(classified_count / total * 100.0, 2) if total else 0.0,
            "manual_count": manual_count,
            "low_confidence_count": low_confidence_count,
            "manual_review_count": manual_review_count,
            "source_counts": dict(source_counts),
        }

    def load_cached_board(self) -> dict[str, Any] | None:
        payload = self.store.load()
        if not isinstance(payload, dict):
            return None
        return self._with_staleness(payload)

    def refresh_board(
        self,
        *,
        rows: list[RecommendationRowData],
        evidence_items: list[ResearchEvidence] | None = None,
        snapshot_scanned_at: str | None = None,
    ) -> dict[str, Any]:
        board = self.build_board(
            rows=rows,
            evidence_items=evidence_items or [],
            research_updated_at=_now_iso(self.now_provider),
            snapshot_scanned_at=snapshot_scanned_at,
        )
        self.store.save(board)
        return board

    @staticmethod
    def _review_evidence_session_date(
        candidates: list[dict[str, Any]],
    ) -> str | None:
        sessions = {
            str(candidate.get("price_as_of_date") or "").strip()[:10]
            for candidate in candidates
            if str(candidate.get("price_as_of_date") or "").strip()
        }
        return next(iter(sessions)) if len(sessions) == 1 else None

    def _review_position_engine_context(
        self,
        *,
        candidate: dict[str, Any],
        positions: list[dict[str, Any]] | None,
        engine_context: dict[str, Any] | None,
        as_of: str,
    ) -> dict[str, Any]:
        normalized_code = _normalize_code(str(candidate.get("code") or ""))
        positions_ready = isinstance(positions, list)
        longterm_positions = [
            row
            for row in list(positions or [])
            if isinstance(row, dict)
            and is_longterm_owned(row)
            and current_holding_qty(row) > 0
        ]
        held_position = next(
            (
                row
                for row in longterm_positions
                if _normalize_code(str(row.get("code") or ""))
                == normalized_code
            ),
            None,
        )
        held = bool(positions_ready and held_position is not None)

        engine = engine_context if isinstance(engine_context, dict) else {}
        cycle_summary = (
            engine.get("last_cycle_summary")
            if isinstance(engine.get("last_cycle_summary"), dict)
            else {}
        )
        cadence = next(
            (
                value
                for value in (
                    engine.get("rebalance_cadence"),
                    engine.get("last_rebalance_cadence"),
                    cycle_summary.get("rebalance_cadence"),
                )
                if isinstance(value, dict)
            ),
            {},
        )
        plan = (
            engine.get("last_rebalance_plan")
            if isinstance(engine.get("last_rebalance_plan"), dict)
            else {}
        )
        candidate_session = str(
            candidate.get("price_as_of_date") or ""
        ).strip()[:10]
        plan_session = str(
            plan.get("source_session_date")
            or plan.get("generated_at")
            or ""
        ).strip()[:10]
        plan_is_current = bool(
            candidate_session
            and plan_session
            and candidate_session == plan_session
        )
        action = next(
            (
                row
                for row in list(plan.get("actions") or [])
                if isinstance(row, dict)
                and _normalize_code(str(row.get("code") or ""))
                == normalized_code
            ),
            None,
        ) if plan_is_current else None
        sell_guard = (
            action.get("sell_guard")
            if isinstance(action, dict)
            and isinstance(action.get("sell_guard"), dict)
            else {}
        )

        holding_sessions = (
            holding_sessions_for_position(held_position, as_of=as_of)
            if held_position is not None
            else (0 if positions_ready else None)
        )
        trade_decision = normalize_trade_decision(
            candidate.get("trade_decision")
        )

        def price_trigger(field: str, active_decision: str) -> bool | None:
            explicit = candidate.get(field)
            if isinstance(explicit, bool):
                return explicit
            if positions_ready and not held:
                return False
            guard_key = str(sell_guard.get("plan_price_trigger_key") or "")
            if guard_key == field and isinstance(
                sell_guard.get("plan_price_trigger_confirmed"), bool
            ):
                return bool(sell_guard["plan_price_trigger_confirmed"])
            if held and action is not None and trade_decision != active_decision:
                return False
            return None

        price_exit_confirmed = price_trigger("price_exit_confirmed", "exit")
        price_trim_confirmed = price_trigger(
            "price_trim_confirmed", "trim_hold"
        )
        rebalance_due = cadence.get("rebalance_due")
        sessions_since_rebalance = cadence.get("sessions_since_rebalance")
        try:
            raw_sessions_since_rebalance = float(
                sessions_since_rebalance
            )
            parsed_sessions_since_rebalance = (
                int(raw_sessions_since_rebalance)
                if math.isfinite(raw_sessions_since_rebalance)
                and raw_sessions_since_rebalance >= 0
                and raw_sessions_since_rebalance.is_integer()
                else None
            )
        except (TypeError, ValueError):
            parsed_sessions_since_rebalance = None
        previous_rebalance_session = str(
            engine.get("last_rebalance_session_date")
            or cadence.get("previous_rebalance_session_date")
            or ""
        ).strip()
        evidence_session = str(
            candidate.get("price_as_of_date") or ""
        ).strip()
        derived_sessions = _business_sessions_between_dates(
            previous_rebalance_session,
            evidence_session,
        )
        if derived_sessions is not None:
            parsed_sessions_since_rebalance = derived_sessions
            rebalance_sessions = int(
                _safe_float(cadence.get("rebalance_sessions"))
                or _safe_float(
                    (
                        engine.get("portfolio_parameters")
                        if isinstance(
                            engine.get("portfolio_parameters"), dict
                        )
                        else {}
                    ).get("rebalance_sessions")
                )
                or self.portfolio_profile.rebalance_sessions
            )
            rebalance_due = derived_sessions >= max(
                1, rebalance_sessions
            )
            cadence = {
                **cadence,
                "cadence_basis": (
                    "derived_from_engine_last_rebalance_session"
                ),
            }

        blockers: list[str] = []
        if not positions_ready:
            blockers.append("position_snapshot_missing")
        if held and holding_sessions is None:
            blockers.append("holding_sessions_missing")
        if not isinstance(price_exit_confirmed, bool):
            blockers.append("price_exit_confirmation_missing")
        if not isinstance(price_trim_confirmed, bool):
            blockers.append("price_trim_confirmation_missing")
        if not isinstance(rebalance_due, bool):
            blockers.append("rebalance_due_missing")
        if parsed_sessions_since_rebalance is None:
            blockers.append("sessions_since_rebalance_missing")
        return {
            "held": held if positions_ready else None,
            "holding_sessions": holding_sessions,
            "price_exit_confirmed": price_exit_confirmed,
            "price_trim_confirmed": price_trim_confirmed,
            "rebalance_due": rebalance_due if isinstance(rebalance_due, bool) else None,
            "sessions_since_rebalance": parsed_sessions_since_rebalance,
            "position_engine_context_ready": not blockers,
            "position_engine_context_blockers": blockers,
            "position_engine_context_source": {
                "positions": (
                    "web_shell_position_service"
                    if positions_ready
                    else "missing"
                ),
                "engine": (
                    "longterm_engine_state" if engine else "missing"
                ),
                "cadence_basis": cadence.get("cadence_basis"),
                "action_id": (
                    action.get("action_id")
                    if isinstance(action, dict)
                    else None
                ),
                "plan_session_date": plan_session or None,
                "plan_is_current": plan_is_current,
            },
        }

    def capture_review_snapshot(
        self,
        *,
        board: dict[str, Any],
        journal: LongTermReviewJournal | None = None,
        note: str = "",
        max_candidates: int | None = 30,
        positions: list[dict[str, Any]] | None = None,
        engine_context: dict[str, Any] | None = None,
        review_mode: str = "manual_monthly_review_only",
        deduplicate_evidence_session: bool = False,
    ) -> dict[str, Any]:
        normalized = self._with_staleness(board)
        created_at = _now_iso(self.now_provider)
        all_candidates = [item for item in normalized.get("candidates") or [] if isinstance(item, dict)]
        eligible_candidates = [candidate for candidate in all_candidates if self._is_outcome_eligible_candidate(candidate)]
        candidates = (
            eligible_candidates
            if max_candidates is None
            else eligible_candidates[: max(0, int(max_candidates))]
        )
        excluded_counts = Counter(
            self._outcome_exclusion_reason(candidate)
            for candidate in all_candidates
            if not self._is_outcome_eligible_candidate(candidate)
        )
        excluded_counts.pop("", None)
        warnings = list((normalized.get("portfolio_review") or {}).get("warnings") or [])
        if excluded_counts and "outcome_excluded_data_check_candidates" not in warnings:
            warnings.append("outcome_excluded_data_check_candidates")
        review_id = f"{created_at[:7]}-{created_at.replace(':', '').replace('-', '').replace('+', '')}"
        candidate_snapshots = []
        for candidate in candidates:
            if not isinstance(candidate, dict):
                continue
            snapshot = self._review_candidate_snapshot(candidate)
            position_engine_context = self._review_position_engine_context(
                candidate=candidate,
                positions=positions,
                engine_context=engine_context,
                as_of=str(normalized.get("generated_at") or created_at),
            )
            snapshot.update(position_engine_context)
            context_ready = bool(
                position_engine_context["position_engine_context_ready"]
            )
            raw_score_inputs_ready = all(
                snapshot.get(field) is not None
                for field in LONGTERM_POINT_IN_TIME_RAW_FIELDS
            )
            price_identity_ready = bool(
                _safe_float(snapshot.get("base_close"))
                and str(snapshot.get("price_as_of_date") or "").strip()
                and str(snapshot.get("feature_as_of_date") or "").strip()
            )
            original_data_ready = candidate.get("data_ready")
            original_score_input_ready = candidate.get("score_input_ready")
            snapshot["data_ready"] = bool(
                context_ready
                and raw_score_inputs_ready
                and price_identity_ready
                and original_data_ready is not False
            )
            snapshot["score_input_ready"] = bool(
                snapshot["data_ready"]
                and original_score_input_ready is not False
                and candidate.get("score_blocked") is not True
                and candidate.get("rank_eligible") is not False
            )
            candidate_snapshots.append(snapshot)
        evidence_session_date = self._review_evidence_session_date(
            candidate_snapshots
        )
        effective_journal = journal or LongTermReviewJournal()
        if deduplicate_evidence_session and evidence_session_date:
            existing = next(
                (
                    item
                    for item in effective_journal.load().get("reviews", [])
                    if isinstance(item, dict)
                    and str(item.get("evidence_session_date") or "")
                    == evidence_session_date
                    and str(item.get("review_mode") or "")
                    == str(review_mode or "")
                    and (
                        item.get("provenance")
                        if isinstance(item.get("provenance"), dict)
                        else {}
                    ).get("lookahead_free")
                    is True
                    and int(
                        _safe_float(
                            item.get("position_engine_context_blocked_count")
                        )
                        or 0
                    )
                    == 0
                    and int(
                        _safe_float(
                            item.get("evidence_blocked_candidate_count")
                        )
                        or 0
                    )
                    == 0
                ),
                None,
            )
            if existing is not None:
                return {
                    **existing,
                    "deduplicated": True,
                    "duplicate_evidence_session_date": evidence_session_date,
                }
        provenance = self._verified_review_point_in_time_provenance(
            normalized,
            review_created_at=created_at,
        )
        entry = {
            "schema_version": 1,
            "review_id": review_id,
            "created_at": created_at,
            "review_month": created_at[:7],
            "review_mode": str(review_mode or "manual_monthly_review_only"),
            "evidence_session_date": evidence_session_date,
            "strategy_scope": STRATEGY_SCOPE,
            "research_only": True,
            "paper_only": True,
            "order_enabled": False,
            "autotrade_eligible": False,
            "live_trading_approved": False,
            "note": str(note or ""),
            "board_generated_at": normalized.get("generated_at"),
            "research_updated_at": normalized.get("research_updated_at"),
            "snapshot_scanned_at": normalized.get("snapshot_scanned_at"),
            "research_stale": bool(normalized.get("research_stale")),
            "snapshot_stale": bool(normalized.get("snapshot_stale")),
            "provenance": provenance,
            "capture_policy": (
                "all_dynamic_outcome_eligible_candidates"
                if max_candidates is None
                else "bounded_outcome_ready_candidates"
            ),
            "board_candidate_count": len(all_candidates),
            "eligible_candidate_count": len(eligible_candidates),
            "outcome_excluded_count": sum(excluded_counts.values()),
            "outcome_excluded_counts": dict(excluded_counts),
            "candidate_count": len(candidates),
            "captured_eligible_membership_count": len(candidate_snapshots),
            "captured_eligible_membership_fingerprint": (
                hashlib.sha256(
                    "\n".join(
                        sorted(
                            _normalize_code(str(item.get("code") or ""))
                            for item in candidate_snapshots
                            if _normalize_code(str(item.get("code") or ""))
                        )
                    ).encode("utf-8")
                ).hexdigest()
                if candidate_snapshots
                else None
            ),
            "position_engine_context_ready_count": sum(
                1
                for item in candidate_snapshots
                if item.get("position_engine_context_ready") is True
            ),
            "position_engine_context_blocked_count": sum(
                1
                for item in candidate_snapshots
                if item.get("position_engine_context_ready") is not True
            ),
            "evidence_ready_candidate_count": sum(
                1
                for item in candidate_snapshots
                if item.get("data_ready") is True
                and item.get("score_input_ready") is True
            ),
            "evidence_blocked_candidate_count": sum(
                1
                for item in candidate_snapshots
                if item.get("data_ready") is not True
                or item.get("score_input_ready") is not True
            ),
            "source_quality": dict((normalized.get("portfolio_review") or {}).get("source_quality") or {}),
            "warnings": warnings,
            "portfolio_review": normalized.get("portfolio_review") or {},
            "benchmark_readiness": self._review_benchmark_readiness_snapshot(normalized.get("benchmark_readiness")),
            "capture_readiness": self._capture_readiness_snapshot(normalized.get("capture_readiness")),
            "candidates": candidate_snapshots,
            "outcome_policy": {
                "horizons": {"1m": 21, "3m": 63, "6m": 126},
                "benchmark": DEFAULT_OUTCOME_BENCHMARK_LABEL,
                "benchmark_code": DEFAULT_OUTCOME_BENCHMARK_CODE,
                "benchmark_mode": "sector_cache_or_kospi",
                "excess_hurdle_pct": dict(DEFAULT_OUTCOME_EXCESS_HURDLE_PCT),
                "order_link": "none",
            },
        }
        entry["review_snapshot_fingerprint"] = _canonical_fingerprint(
            {
                "created_at": created_at,
                "review_id": review_id,
                "provenance": provenance,
                "outcome_policy": entry["outcome_policy"],
                "candidates": candidate_snapshots,
            }
        )
        if deduplicate_evidence_session and evidence_session_date and hasattr(
            effective_journal, "replace_evidence_session"
        ):
            effective_journal.replace_evidence_session(entry)
        else:
            effective_journal.append(entry)
        return entry

    @staticmethod
    def _outcome_exclusion_reason(candidate: dict[str, Any]) -> str:
        if candidate.get("position_engine_context_ready") is False:
            return "position_engine_context_not_ready"
        if candidate.get("data_ready") is False:
            return "candidate_data_not_ready"
        if candidate.get("score_input_ready") is False:
            return "candidate_score_input_not_ready"
        if strict_bool(candidate.get("score_blocked")):
            return str(candidate.get("score_block_reason") or "score_blocked")
        if candidate.get("rank_eligible") is not None and not strict_bool(candidate.get("rank_eligible")):
            return "rank_not_eligible"
        if str(candidate.get("review_bucket") or "") == "data_check":
            return "data_check"
        return ""

    @classmethod
    def _is_outcome_eligible_candidate(cls, candidate: dict[str, Any]) -> bool:
        return not bool(cls._outcome_exclusion_reason(candidate))

    @staticmethod
    def _review_segment_status(candidate_horizons: list[dict[str, Any]]) -> str:
        statuses = {
            str(item.get("status") or "")
            for item in candidate_horizons
            if isinstance(item, dict) and str(item.get("status") or "").strip()
        }
        if "available" in statuses:
            return "available"
        if "pending" in statuses:
            return "pending"
        if "missing_price" in statuses:
            return "missing_price"
        return "pending"

    def _review_segment_group(
        self,
        *,
        dimension: str,
        label: str,
        candidates: list[dict[str, Any]],
        horizon_days: dict[str, int],
        excess_hurdles: dict[str, Any],
        key_extractor: Callable[[dict[str, Any]], list[str]],
        overlap_allowed: bool = False,
    ) -> dict[str, Any]:
        buckets: dict[str, list[dict[str, Any]]] = {}
        for candidate in candidates:
            raw_keys = [str(value).strip() for value in key_extractor(candidate) if str(value).strip()]
            unique_keys = list(dict.fromkeys(raw_keys))
            for key in unique_keys:
                buckets.setdefault(key, []).append(candidate)

        rows: list[dict[str, Any]] = []
        for key, items in buckets.items():
            horizons: dict[str, dict[str, Any]] = {}
            for horizon_label, days in horizon_days.items():
                excess_hurdle = _safe_float(excess_hurdles.get(horizon_label))
                if excess_hurdle is None:
                    excess_hurdle = DEFAULT_OUTCOME_EXCESS_HURDLE_PCT[horizon_label]
                candidate_horizons = [
                    item.get("horizons", {}).get(horizon_label)
                    for item in items
                    if isinstance(item.get("horizons", {}).get(horizon_label), dict)
                ]
                returns = [
                    _safe_float(horizon.get("return_pct"))
                    for horizon in candidate_horizons
                    if isinstance(horizon, dict) and horizon.get("status") == "available"
                ]
                cleaned = [value for value in returns if value is not None]
                horizons[horizon_label] = self._review_horizon_summary(
                    status=self._review_segment_status(candidate_horizons),
                    days=days,
                    returns=cleaned,
                    excess_hurdle_pct=excess_hurdle,
                    candidate_horizons=candidate_horizons,
                )
            rows.append(
                {
                    "key": key,
                    "label": key,
                    "sample_count": len(items),
                    "horizons": horizons,
                }
            )

        if dimension == "by_score_state":
            priority = {"score_input_ready": 0, "official_but_not_ready": 1, "watch_only": 2, "data_check": 3}
            rows.sort(key=lambda item: (priority.get(str(item.get("key") or ""), 99), str(item.get("label") or "")))
        elif dimension == "by_evidence_tier":
            priority = {"code": 0, "sub_industry": 1, "theme": 2, "industry": 3, "sector": 4, "none": 5}
            rows.sort(key=lambda item: (priority.get(str(item.get("key") or ""), 99), str(item.get("label") or "")))
        else:
            rows.sort(key=lambda item: (-int(item.get("sample_count") or 0), str(item.get("label") or "")))

        return {
            "dimension": dimension,
            "label": label,
            "overlap_allowed": overlap_allowed,
            "rows": rows,
        }

    def _review_segment_groups(
        self,
        candidates: list[dict[str, Any]],
        horizon_days: dict[str, int],
        excess_hurdles: dict[str, Any],
    ) -> dict[str, dict[str, Any]]:
        return {
            "by_score_state": self._review_segment_group(
                dimension="by_score_state",
                label="score_state",
                candidates=candidates,
                horizon_days=horizon_days,
                excess_hurdles=excess_hurdles,
                key_extractor=lambda candidate: [str(candidate.get("score_state") or "watch_only")],
            ),
            "by_evidence_tier": self._review_segment_group(
                dimension="by_evidence_tier",
                label="evidence_tier",
                candidates=candidates,
                horizon_days=horizon_days,
                excess_hurdles=excess_hurdles,
                key_extractor=lambda candidate: [str(candidate.get("official_evidence_tier") or "none")],
            ),
            "by_industry": self._review_segment_group(
                dimension="by_industry",
                label="industry",
                candidates=candidates,
                horizon_days=horizon_days,
                excess_hurdles=excess_hurdles,
                key_extractor=lambda candidate: [str(candidate.get("industry") or candidate.get("sector") or "").strip()],
            ),
            "by_sub_industry": self._review_segment_group(
                dimension="by_sub_industry",
                label="sub_industry",
                candidates=candidates,
                horizon_days=horizon_days,
                excess_hurdles=excess_hurdles,
                key_extractor=lambda candidate: [str(candidate.get("sub_industry") or "").strip()],
            ),
            "by_value_chain": self._review_segment_group(
                dimension="by_value_chain",
                label="value_chain",
                candidates=candidates,
                horizon_days=horizon_days,
                excess_hurdles=excess_hurdles,
                key_extractor=lambda candidate: [str(candidate.get("value_chain") or "").strip()],
            ),
            "by_theme": self._review_segment_group(
                dimension="by_theme",
                label="theme",
                candidates=candidates,
                horizon_days=horizon_days,
                excess_hurdles=excess_hurdles,
                key_extractor=lambda candidate: [str(value).strip() for value in candidate.get("linked_themes") or [] if str(value).strip()],
                overlap_allowed=True,
            ),
        }

    def evaluate_review_outcomes(self, entry: dict[str, Any]) -> dict[str, Any]:
        created_at = _parse_datetime(str(entry.get("created_at") or ""))
        now = self.now_provider().astimezone(KST)
        age_days = None if created_at is None else max(0.0, (now - created_at).total_seconds() / 86400.0)
        horizon_days = {"1m": 21, "3m": 63, "6m": 126}
        outcome_policy = entry.get("outcome_policy") if isinstance(entry.get("outcome_policy"), dict) else {}
        benchmark_code = str(outcome_policy.get("benchmark_code") or DEFAULT_OUTCOME_BENCHMARK_CODE)
        benchmark_label = str(outcome_policy.get("benchmark") or DEFAULT_OUTCOME_BENCHMARK_LABEL)
        excess_hurdles = outcome_policy.get("excess_hurdle_pct") if isinstance(outcome_policy.get("excess_hurdle_pct"), dict) else {}
        review_candidates = [item for item in entry.get("candidates") or [] if isinstance(item, dict)]
        excluded_counts = Counter(
            self._outcome_exclusion_reason(candidate)
            for candidate in review_candidates
            if not self._is_outcome_eligible_candidate(candidate)
        )
        excluded_counts.pop("", None)
        candidates = [candidate for candidate in review_candidates if self._is_outcome_eligible_candidate(candidate)]
        evaluated_candidates = [
            self._evaluate_review_candidate(
                candidate,
                created_at,
                age_days,
                horizon_days,
                default_benchmark_code=benchmark_code,
                default_benchmark_label=benchmark_label,
                excess_hurdles=excess_hurdles,
            )
            for candidate in candidates
        ]
        cohorts = self._review_segment_groups(evaluated_candidates, horizon_days, excess_hurdles)
        horizon_summary: dict[str, dict[str, Any]] = {}
        for label, days in horizon_days.items():
            excess_hurdle = _safe_float(excess_hurdles.get(label))
            if excess_hurdle is None:
                excess_hurdle = DEFAULT_OUTCOME_EXCESS_HURDLE_PCT[label]
            candidate_horizons = [
                candidate.get("horizons", {}).get(label)
                for candidate in evaluated_candidates
                if isinstance(candidate.get("horizons", {}).get(label), dict)
            ]
            returns = [
                _safe_float(candidate.get("horizons", {}).get(label, {}).get("return_pct"))
                for candidate in evaluated_candidates
                if candidate.get("horizons", {}).get(label, {}).get("status") == "available"
            ]
            cleaned = [value for value in returns if value is not None]
            status = "available" if cleaned else ("pending" if age_days is None or age_days < days else "missing_price")
            horizon_summary[label] = self._review_horizon_summary(
                status=status,
                days=days,
                returns=cleaned,
                benchmark_code=benchmark_code,
                benchmark_label=benchmark_label,
                excess_hurdle_pct=excess_hurdle,
                candidate_horizons=candidate_horizons,
            )
        return {
            "schema_version": 1,
            "review_id": entry.get("review_id"),
            "review_month": entry.get("review_month"),
            "strategy_scope": STRATEGY_SCOPE,
            "order_enabled": False,
            "autotrade_eligible": False,
            "created_at": entry.get("created_at"),
            "evaluated_at": _now_iso(self.now_provider),
            "age_days": _round(age_days),
            "review_candidate_count": len(review_candidates),
            "outcome_excluded_count": sum(excluded_counts.values()),
            "outcome_excluded_counts": dict(excluded_counts),
            "candidate_count": len(evaluated_candidates),
            "horizons": horizon_summary,
            "cohorts": cohorts,
            "candidates": evaluated_candidates,
        }

    def build_paper_validation_gate(self, review_log: dict[str, Any] | list[dict[str, Any]]) -> dict[str, Any]:
        if isinstance(review_log, list):
            raw_reviews = review_log
        else:
            raw_reviews = review_log.get("reviews") if isinstance(review_log, dict) else []
        normalized_reviews = [self.normalize_review_entry(item) for item in raw_reviews or [] if isinstance(item, dict)]
        duplicate_review_month_entries = False
        reviews_by_month: dict[str, tuple[datetime | None, dict[str, Any]]] = {}
        for review in normalized_reviews:
            review_month = str(review.get("review_month") or "")
            created_at = _parse_datetime(str(review.get("created_at") or ""))
            existing = reviews_by_month.get(review_month)
            if existing is None:
                reviews_by_month[review_month] = (created_at, review)
                continue
            duplicate_review_month_entries = True
            existing_created_at, _ = existing
            if existing_created_at is None or (created_at is not None and created_at >= existing_created_at):
                reviews_by_month[review_month] = (created_at, review)
        evaluated_reviews: list[dict[str, Any]] = []
        effective_reviews = [
            item[1]
            for item in sorted(
                reviews_by_month.values(),
                key=lambda item: (str(item[1].get("review_month") or ""), str(item[1].get("review_id") or "")),
            )
        ]
        for review in effective_reviews:
            outcome = review.get("outcome") if isinstance(review.get("outcome"), dict) else None
            if outcome is None:
                outcome = self.evaluate_review_outcomes(review)
            evaluated_reviews.append({"review": review, "outcome": outcome})

        min_monthly_baselines = 3
        min_outcome_candidates = 5
        min_3m_outcomes = 3
        min_3m_positive_count = 2

        horizon_days = {"1m": 21, "3m": 63, "6m": 126}
        horizon_labels = ("1m", "3m", "6m")
        horizon_summary: dict[str, dict[str, Any]] = {}
        for label in horizon_labels:
            available_items = [
                item["outcome"].get("horizons", {}).get(label)
                for item in evaluated_reviews
                if isinstance(item["outcome"].get("horizons", {}).get(label), dict)
                and item["outcome"].get("horizons", {}).get(label, {}).get("status") == "available"
            ]
            positive_items = [
                item
                for item in available_items
                if str(item.get("paper_verdict") or "") in {"benchmark_positive_watch", "positive_watch"}
            ]
            benchmark_positive_items = [
                item for item in available_items if str(item.get("paper_verdict") or "") == "benchmark_positive_watch"
            ]
            weak_items = [
                item
                for item in available_items
                if str(item.get("paper_verdict") or "") in {"benchmark_weak_watch", "hurdle_missed_watch", "weak_watch"}
            ]
            excess_values = [_safe_float(item.get("excess_return_pct")) for item in available_items]
            hurdle_values = [_safe_float(item.get("hurdle_adjusted_excess_return_pct")) for item in available_items]
            hit_rates = [_safe_float(item.get("hit_rate_pct")) for item in available_items]
            horizon_summary[label] = {
                "available_review_count": len(available_items),
                "positive_verdict_count": len(positive_items),
                "benchmark_positive_count": len(benchmark_positive_items),
                "weak_verdict_count": len(weak_items),
                "avg_excess_return_pct": _round(_avg([value for value in excess_values if value is not None])),
                "avg_hurdle_adjusted_excess_return_pct": _round(_avg([value for value in hurdle_values if value is not None])),
                "avg_hit_rate_pct": _round(_avg([value for value in hit_rates if value is not None])),
            }

        baseline_count = len(evaluated_reviews)
        raw_review_count = len(normalized_reviews)
        unique_review_month_count = len(reviews_by_month)
        outcome_ready_baseline_count = sum(
            1 for item in evaluated_reviews if int(_safe_float(item["outcome"].get("candidate_count")) or 0) >= min_outcome_candidates
        )
        excluded_candidate_count = sum(int(_safe_float(item["outcome"].get("outcome_excluded_count")) or 0) for item in evaluated_reviews)
        total_outcome_candidate_count = sum(int(_safe_float(item["outcome"].get("candidate_count")) or 0) for item in evaluated_reviews)
        evaluated_candidates = [
            candidate
            for item in evaluated_reviews
            for candidate in (
                item["outcome"].get("candidates")
                if isinstance(item["outcome"].get("candidates"), list) and item["outcome"].get("candidates")
                else item["review"].get("candidates") or []
            )
            if isinstance(candidate, dict)
        ]
        segment_outcomes = self._review_segment_groups(evaluated_candidates, dict(horizon_days), dict(DEFAULT_OUTCOME_EXCESS_HURDLE_PCT))
        score_state_rows = {
            str(row.get("key") or ""): row
            for row in (segment_outcomes.get("by_score_state") or {}).get("rows") or []
            if isinstance(row, dict)
        }
        score_input_ready_horizon = (
            (score_state_rows.get("score_input_ready") or {}).get("horizons", {}).get("3m")
            if isinstance(score_state_rows.get("score_input_ready"), dict)
            else None
        )
        score_input_ready_edge_confirmed = (
            isinstance(score_input_ready_horizon, dict)
            and str(score_input_ready_horizon.get("status") or "") == "available"
            and str(score_input_ready_horizon.get("paper_verdict") or "") == "benchmark_positive_watch"
        )
        available_3m = horizon_summary["3m"]["available_review_count"]
        positive_3m = horizon_summary["3m"]["positive_verdict_count"]
        benchmark_positive_3m = horizon_summary["3m"]["benchmark_positive_count"]
        weak_3m = horizon_summary["3m"]["weak_verdict_count"]
        available_6m = horizon_summary["6m"]["available_review_count"]
        positive_6m = horizon_summary["6m"]["positive_verdict_count"]
        benchmark_positive_6m = horizon_summary["6m"]["benchmark_positive_count"]

        blockers: list[str] = []
        warnings: list[str] = []
        if baseline_count < min_monthly_baselines:
            blockers.append("insufficient_monthly_baselines")
        if baseline_count >= min_monthly_baselines and outcome_ready_baseline_count < min_monthly_baselines:
            blockers.append("insufficient_outcome_ready_baselines")
        if outcome_ready_baseline_count >= min_monthly_baselines and available_3m < min_3m_outcomes:
            blockers.append("insufficient_3m_outcomes")
        if available_3m >= min_3m_outcomes and (positive_3m < min_3m_positive_count or benchmark_positive_3m < 1):
            blockers.append("paper_edge_not_confirmed")
        if available_3m >= min_3m_outcomes and not score_input_ready_edge_confirmed:
            blockers.append("score_input_ready_edge_not_confirmed")
        if available_3m >= min_3m_outcomes and weak_3m >= 2:
            blockers.append("too_many_weak_3m_outcomes")
        if excluded_candidate_count:
            warnings.append("excluded_candidates_present")
        if duplicate_review_month_entries:
            warnings.append("duplicate_review_month_entries")
        scored_evidence_candidates = [
            candidate
            for candidate in evaluated_candidates
            if str(candidate.get("score_state") or "") == "score_input_ready"
            or int(_safe_float(candidate.get("official_evidence_count")) or 0) > 0
        ]
        if scored_evidence_candidates and not any(
            str(candidate.get("official_evidence_tier") or "none") in {"code", "sub_industry"}
            for candidate in scored_evidence_candidates
        ):
            warnings.append("no_issuer_tier_evidence")
        if horizon_summary["6m"]["available_review_count"] == 0:
            warnings.append("six_month_outcomes_not_ready")

        if "insufficient_monthly_baselines" in blockers:
            promotion_status = "collect_monthly_baselines"
            decision_label = "월간 기준 저장 필요"
        elif "insufficient_outcome_ready_baselines" in blockers:
            promotion_status = "collect_clean_baselines"
            decision_label = "데이터 통과 기준 부족"
        elif "insufficient_3m_outcomes" in blockers:
            promotion_status = "wait_for_3m_outcomes"
            decision_label = "3개월 paper 결과 대기"
        elif blockers:
            promotion_status = "needs_more_paper_edge"
            decision_label = "성과 우위 미확인"
        else:
            promotion_status = "paper_review_candidate"
            decision_label = "paper 검토 후보"

        if available_6m >= min_3m_outcomes and positive_6m >= min_3m_positive_count and benchmark_positive_6m >= 1:
            maturity_stage = "six_month_confirmed"
            maturity_label = "6개월 확인"
        elif available_3m >= min_3m_outcomes:
            maturity_stage = "three_month_checkpoint"
            maturity_label = "3개월 중간검토"
        elif outcome_ready_baseline_count >= min_monthly_baselines:
            maturity_stage = "waiting_forward_outcomes"
            maturity_label = "성과 대기"
        else:
            maturity_stage = "baseline_collection"
            maturity_label = "기준 수집"

        next_actions_by_status = {
            "collect_monthly_baselines": [
                "월 1회 같은 기준으로 검토 기록을 최소 3회 저장하세요.",
                "확장 종목은 12개월 일봉 캐시와 taxonomy가 준비될 때까지 점수에서 제외하세요.",
            ],
            "collect_clean_baselines": [
                "각 월간 기준에 outcome-ready 후보가 최소 5개 이상 남도록 데이터 준비를 먼저 끝내세요.",
                "data_check, score_blocked, rank_not_eligible 제외 사유를 줄이세요.",
            ],
            "wait_for_3m_outcomes": [
                "저장된 기준이 3개월 뒤 가격/벤치마크와 비교될 때까지 기다리세요.",
                "중간에는 신규 매수 판단이 아니라 데이터 품질과 근거팩 보강만 진행하세요.",
            ],
            "needs_more_paper_edge": [
                "3개월 성과가 벤치마크와 최소 초과허들을 넘는지 추가 월간 샘플을 모으세요.",
                "약한 결과가 반복되면 점수 가중치나 후보 필터를 재검토하세요.",
            ],
            "paper_review_candidate": [
                "이 상태는 실전 승인 아님입니다. 별도 사람 리뷰와 리스크/주문 설계가 필요합니다.",
                "6개월 결과가 나오면 같은 게이트에서 약세 전환 여부를 다시 확인하세요.",
            ],
        }

        return {
            "schema_version": 1,
            "strategy_scope": STRATEGY_SCOPE,
            "paper_only": True,
            "order_enabled": False,
            "autotrade_eligible": False,
            "live_trading_approved": False,
            "promotion_status": promotion_status,
            "decision_label": decision_label,
            "evaluated_at": _now_iso(self.now_provider),
            "policy": {
                "min_monthly_baselines": min_monthly_baselines,
                "min_outcome_candidates_per_baseline": min_outcome_candidates,
                "min_available_3m_outcomes": min_3m_outcomes,
                "min_3m_positive_count": min_3m_positive_count,
                "requires_benchmark_positive_3m": True,
                "requires_6m_before_live_review": True,
                "full_validation_horizon": "6m",
                "live_order_link": "none",
            },
            "metrics": {
                "baseline_count": baseline_count,
                "raw_review_count": raw_review_count,
                "unique_review_month_count": unique_review_month_count,
                "outcome_ready_baseline_count": outcome_ready_baseline_count,
                "total_outcome_candidate_count": total_outcome_candidate_count,
                "excluded_candidate_count": excluded_candidate_count,
            },
            "maturity": {
                "stage": maturity_stage,
                "label": maturity_label,
                "available_3m_outcomes": available_3m,
                "available_6m_outcomes": available_6m,
                "note": "3개월 통과는 중간 paper 검토이며, 6개월 결과 전에는 실전 검토로 올리지 않습니다.",
            },
            "horizons": horizon_summary,
            "segment_outcomes": segment_outcomes,
            "blockers": blockers,
            "warnings": warnings,
            "next_actions": next_actions_by_status[promotion_status],
        }

    @staticmethod
    def _review_horizon_summary(
        *,
        status: str,
        days: int,
        returns: list[float],
        benchmark_return_pct: float | None = None,
        benchmark_code: str | None = None,
        benchmark_label: str | None = None,
        excess_hurdle_pct: float | None = None,
        candidate_horizons: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        evaluated_count = len(returns)
        winner_count = sum(1 for value in returns if value > 0.0)
        loser_count = sum(1 for value in returns if value < 0.0)
        avg_return = _round(_avg(returns)) if returns else None
        hit_rate = _round(winner_count / evaluated_count * 100.0) if evaluated_count else None
        excess_hurdle = _safe_float(excess_hurdle_pct)
        horizon_items = [item for item in candidate_horizons or [] if isinstance(item, dict) and item.get("status") == "available"]
        benchmark_values = [_safe_float(item.get("benchmark_return_pct")) for item in horizon_items]
        benchmark_values = [value for value in benchmark_values if value is not None]
        excess_values = [_safe_float(item.get("excess_return_pct")) for item in horizon_items]
        excess_values = [value for value in excess_values if value is not None]
        hurdle_adjusted_values = [_safe_float(item.get("hurdle_adjusted_excess_return_pct")) for item in horizon_items]
        hurdle_adjusted_values = [value for value in hurdle_adjusted_values if value is not None]
        benchmark_return = _safe_float(benchmark_return_pct)
        if benchmark_values:
            benchmark_return = _round(_avg(benchmark_values))
        excess_return = _round(_avg(excess_values)) if excess_values else (None if avg_return is None or benchmark_return is None else _round(avg_return - benchmark_return))
        hurdle_adjusted_excess = None if excess_return is None or excess_hurdle is None else _round(excess_return - excess_hurdle)
        if hurdle_adjusted_values:
            hurdle_adjusted_excess = _round(_avg(hurdle_adjusted_values))
        outperform_count = sum(1 for value in excess_values if value > 0.0)
        underperform_count = sum(1 for value in excess_values if value < 0.0)
        if not excess_values and benchmark_return is not None:
            outperform_count = sum(1 for value in returns if value > benchmark_return)
            underperform_count = sum(1 for value in returns if value < benchmark_return)
        hurdle_outperform_count = sum(1 for value in hurdle_adjusted_values if value > 0.0)
        if not hurdle_adjusted_values and benchmark_return is not None and excess_hurdle is not None:
            hurdle_outperform_count = sum(1 for value in returns if value > benchmark_return + excess_hurdle)
        excess_hit_rate = _round(outperform_count / evaluated_count * 100.0) if evaluated_count and benchmark_return is not None else None
        hurdle_hit_rate = _round(hurdle_outperform_count / evaluated_count * 100.0) if evaluated_count and benchmark_return is not None and excess_hurdle is not None else None
        benchmark_source_counts = Counter(str(item.get("benchmark_source") or "unknown") for item in horizon_items if item.get("benchmark_return_pct") is not None)
        sample_warning = "small_sample" if 0 < evaluated_count < 5 else None
        if status != "available":
            paper_verdict = status
        elif sample_warning:
            paper_verdict = "needs_more_samples"
        elif hurdle_adjusted_excess is not None and hurdle_hit_rate is not None and hurdle_adjusted_excess > 0.0 and hurdle_hit_rate >= 50.0:
            paper_verdict = "benchmark_positive_watch"
        elif excess_return is not None and excess_hit_rate is not None and (excess_return < 0.0 or excess_hit_rate < 40.0):
            paper_verdict = "benchmark_weak_watch"
        elif hurdle_adjusted_excess is not None and (hurdle_adjusted_excess < 0.0 or (hurdle_hit_rate is not None and hurdle_hit_rate < 50.0)):
            paper_verdict = "hurdle_missed_watch"
        elif avg_return is not None and hit_rate is not None and avg_return > 0.0 and hit_rate >= 50.0:
            paper_verdict = "positive_watch"
        elif avg_return is not None and hit_rate is not None and (avg_return < 0.0 or hit_rate < 40.0):
            paper_verdict = "weak_watch"
        else:
            paper_verdict = "mixed_watch"
        return {
            "status": status,
            "days": days,
            "avg_return_pct": avg_return,
            "winner_count": winner_count,
            "loser_count": loser_count,
            "hit_rate_pct": hit_rate,
            "benchmark_code": benchmark_code,
            "benchmark_label": benchmark_label,
            "benchmark_return_pct": _round(benchmark_return),
            "benchmark_source_counts": dict(benchmark_source_counts),
            "excess_return_pct": excess_return,
            "excess_hurdle_pct": _round(excess_hurdle),
            "hurdle_adjusted_excess_return_pct": hurdle_adjusted_excess,
            "outperform_count": outperform_count,
            "underperform_count": underperform_count,
            "hurdle_outperform_count": hurdle_outperform_count,
            "excess_hit_rate_pct": excess_hit_rate,
            "hurdle_hit_rate_pct": hurdle_hit_rate,
            "best_return_pct": _round(max(returns)) if returns else None,
            "worst_return_pct": _round(min(returns)) if returns else None,
            "evaluated_count": evaluated_count,
            "sample_warning": sample_warning,
            "paper_verdict": paper_verdict,
        }

    def _benchmark_horizon_return(
        self,
        code: str,
        created_at: datetime | None,
        age_days: float | None,
        trading_days: int,
    ) -> float | None:
        if age_days is None or age_days < trading_days:
            return None
        points = self._daily_price_points(code)
        if not points or created_at is None:
            return None
        start_index = None
        for index, (date_value, _) in enumerate(points):
            if date_value.date() >= created_at.date():
                start_index = index
                break
        if start_index is None:
            return None
        target_index = start_index + int(trading_days)
        if target_index >= len(points):
            return None
        base_close = _safe_float(points[start_index][1])
        horizon_close = _safe_float(points[target_index][1])
        if base_close is None or base_close <= 0.0 or horizon_close is None:
            return None
        return _round((horizon_close / base_close - 1.0) * 100.0)

    def normalize_review_entry(self, entry: dict[str, Any]) -> dict[str, Any]:
        copied = dict(entry)
        copied["schema_version"] = max(int(_safe_float(copied.get("schema_version")) or 1), 1)
        fallback_created_at = str(copied.get("created_at") or copied.get("board_generated_at") or _now_iso(self.now_provider))
        fallback_review_month = str(copied.get("review_month") or fallback_created_at[:7])
        fallback_review_id = str(copied.get("review_id") or f"{fallback_review_month}-legacy")
        copied["review_id"] = fallback_review_id
        copied["review_month"] = fallback_review_month
        copied["created_at"] = fallback_created_at
        copied["review_mode"] = str(copied.get("review_mode") or "manual_monthly_review_only")
        copied["strategy_scope"] = STRATEGY_SCOPE
        copied["order_enabled"] = False
        copied["autotrade_eligible"] = False
        copied["note"] = str(copied.get("note") or "")
        copied.pop("trade_plan", None)
        raw_candidates = copied.get("candidates") if isinstance(copied.get("candidates"), list) else []
        copied["candidates"] = [
            self._normalize_review_candidate_snapshot(candidate)
            for candidate in raw_candidates
            if isinstance(candidate, dict)
        ]
        copied["candidate_count"] = len(copied["candidates"])
        copied["capture_policy"] = str(copied.get("capture_policy") or "legacy_all_candidates")
        copied["board_candidate_count"] = int(_safe_float(copied.get("board_candidate_count")) or copied["candidate_count"])
        copied["eligible_candidate_count"] = int(_safe_float(copied.get("eligible_candidate_count")) or copied["candidate_count"])
        raw_excluded_counts = copied.get("outcome_excluded_counts") if isinstance(copied.get("outcome_excluded_counts"), dict) else {}
        copied["outcome_excluded_counts"] = {str(key): int(_safe_float(value) or 0) for key, value in raw_excluded_counts.items()}
        copied["outcome_excluded_count"] = int(_safe_float(copied.get("outcome_excluded_count")) or sum(copied["outcome_excluded_counts"].values()))
        copied["warnings"] = [str(item) for item in copied.get("warnings") or []]
        benchmark_readiness = self._review_benchmark_readiness_snapshot(copied.get("benchmark_readiness"))
        if benchmark_readiness is not None:
            copied["benchmark_readiness"] = benchmark_readiness
        else:
            copied.pop("benchmark_readiness", None)
        capture_readiness = self._capture_readiness_snapshot(copied.get("capture_readiness"))
        if capture_readiness is not None:
            copied["capture_readiness"] = capture_readiness
        else:
            copied.pop("capture_readiness", None)
        return copied

    def build_scenario_review(self, board: dict[str, Any], latest_delta: dict[str, Any] | None = None) -> dict[str, Any]:
        normalized = self._with_staleness(board)
        return self._build_scenario_review(normalized, latest_delta=latest_delta)

    def compare_board_to_review(self, *, board: dict[str, Any], review_entry: dict[str, Any] | None) -> dict[str, Any]:
        normalized = self._with_staleness(board)
        current_candidates = [
            item
            for item in normalized.get("candidates") or []
            if isinstance(item, dict) and self._is_outcome_eligible_candidate(item)
        ]
        previous_candidates = [
            item
            for item in (review_entry or {}).get("candidates") or []
            if isinstance(item, dict) and self._is_outcome_eligible_candidate(item)
        ]
        current_by_code = {_normalize_code(str(item.get("code") or "")): item for item in current_candidates if item.get("code")}
        previous_by_code = {_normalize_code(str(item.get("code") or "")): item for item in previous_candidates if item.get("code")}

        new_candidate_items = [
            self._delta_candidate(item)
            for code, item in current_by_code.items()
            if code and code not in previous_by_code
        ]
        removed_candidate_items = [
            self._delta_candidate(item)
            for code, item in previous_by_code.items()
            if code and code not in current_by_code
        ]
        new_candidates = new_candidate_items[:20]
        removed_candidates = removed_candidate_items[:20]
        changed_candidate_count = max(len(new_candidate_items), len(removed_candidate_items))
        turnover_denominator = max(len(current_candidates), len(previous_candidates), 1)
        turnover_pct = round(changed_candidate_count / turnover_denominator * 100.0, 2)

        score_changes: list[dict[str, Any]] = []
        rank_changes: list[dict[str, Any]] = []
        bucket_changes: list[dict[str, Any]] = []
        for code, current in current_by_code.items():
            previous = previous_by_code.get(code)
            if not previous:
                continue
            current_rank = _safe_float(current.get("rank"))
            previous_rank = _safe_float(previous.get("rank"))
            current_score = _safe_float(current.get("longterm_score"))
            previous_score = _safe_float(previous.get("longterm_score"))
            if current_score is not None and previous_score is not None and abs(current_score - previous_score) >= 8.0:
                score_changes.append(
                    {
                        "code": current.get("code"),
                        "name": current.get("name") or previous.get("name"),
                        "previous_score": _round(previous_score),
                        "current_score": _round(current_score),
                        "delta": _round(current_score - previous_score),
                    }
                )
            if current_rank is not None and previous_rank is not None and abs(current_rank - previous_rank) >= 10:
                rank_changes.append(
                    {
                        "code": current.get("code"),
                        "name": current.get("name") or previous.get("name"),
                        "previous_rank": int(previous_rank),
                        "current_rank": int(current_rank),
                        "delta": int(current_rank - previous_rank),
                    }
                )
            previous_bucket = str(previous.get("review_bucket") or "")
            current_bucket = str(current.get("review_bucket") or "")
            if previous_bucket and current_bucket and previous_bucket != current_bucket:
                bucket_changes.append(
                    {
                        "code": current.get("code"),
                        "name": current.get("name") or previous.get("name"),
                        "previous_bucket": previous_bucket,
                        "current_bucket": current_bucket,
                        "direction": self._bucket_change_direction(previous_bucket, current_bucket),
                    }
                )

        warnings: list[str] = []
        if new_candidates:
            warnings.append("new_candidates")
        if removed_candidates:
            warnings.append("removed_candidates")
        if any(item.get("direction") == "worse" for item in bucket_changes):
            warnings.append("risk_bucket_worsened")
        if len(previous_candidates) >= 5 and turnover_pct >= 35.0:
            warnings.append("high_candidate_turnover")
        if normalized.get("snapshot_stale"):
            warnings.append("scan_snapshot_stale")
        if normalized.get("research_stale"):
            warnings.append("research_stale")

        return {
            "schema_version": 1,
            "strategy_scope": STRATEGY_SCOPE,
            "research_only": True,
            "paper_only": True,
            "order_enabled": False,
            "autotrade_eligible": False,
            "live_trading_approved": False,
            "baseline_review_id": (review_entry or {}).get("review_id"),
            "baseline_review_month": (review_entry or {}).get("review_month"),
            "compared_at": _now_iso(self.now_provider),
            "current_candidate_count": len(current_candidates),
            "baseline_candidate_count": len(previous_candidates),
            "changed_candidate_count": changed_candidate_count,
            "turnover_pct": turnover_pct,
            "new_candidates": new_candidates,
            "removed_candidates": removed_candidates,
            "score_changes": sorted(score_changes, key=lambda item: abs(float(item.get("delta") or 0.0)), reverse=True)[:20],
            "rank_changes": sorted(rank_changes, key=lambda item: abs(int(item.get("delta") or 0)), reverse=True)[:20],
            "bucket_changes": bucket_changes[:20],
            "warnings": warnings,
        }

    @staticmethod
    def _point_in_time_candidate_payloads(
        candidates: list[dict[str, Any]],
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
        eligible_candidates = [
            candidate
            for candidate in candidates
            if candidate.get("rank_eligible") is not False
            and candidate.get("score_blocked") is not True
        ]
        feature_payload = [
            {
                "code": _normalize_code(str(candidate.get("code") or "")),
                "feature_as_of_date": candidate.get("feature_as_of_date"),
                **{
                    field: candidate.get(field)
                    for field in LONGTERM_POINT_IN_TIME_RAW_FIELDS
                },
            }
            for candidate in eligible_candidates
        ]
        price_payload = [
            {
                "code": _normalize_code(str(candidate.get("code") or "")),
                "price_as_of_date": candidate.get("price_as_of_date"),
                "base_close": candidate.get("close"),
            }
            for candidate in eligible_candidates
        ]
        return eligible_candidates, feature_payload, price_payload

    @classmethod
    def _board_point_in_time_provenance(
        cls,
        *,
        rows: list[RecommendationRowData],
        candidates: list[dict[str, Any]],
        generated_at: str,
        snapshot_scanned_at: str | None,
    ) -> dict[str, Any]:
        captured_at = _parse_datetime(generated_at)
        source_snapshot_at = _parse_datetime(snapshot_scanned_at)
        row_codes = [
            _normalize_code(row.code)
            for row in rows
            if _normalize_code(row.code)
        ]
        row_times = [
            _parse_datetime(row.scanned_at)
            for row in rows
        ]
        membership_ready = bool(
            captured_at is not None
            and source_snapshot_at is not None
            and source_snapshot_at <= captured_at
            and row_codes
            and len(row_codes) == len(set(row_codes))
            and all(
                row_time is not None
                and row_time == source_snapshot_at
                for row_time in row_times
            )
        )
        membership_fingerprint = hashlib.sha256(
            "\n".join(sorted(row_codes)).encode("utf-8")
        ).hexdigest() if row_codes else None
        eligible_candidates, feature_payload, price_payload = (
            cls._point_in_time_candidate_payloads(candidates)
        )
        feature_dates = [
            _parse_datetime(str(candidate.get("feature_as_of_date") or ""))
            for candidate in eligible_candidates
        ]
        price_dates = [
            _parse_datetime(str(candidate.get("price_as_of_date") or ""))
            for candidate in eligible_candidates
        ]
        point_in_time_features = bool(
            membership_ready
            and eligible_candidates
            and all(
                value is not None and value <= captured_at
                for value in feature_dates
            )
        )
        point_in_time_price = bool(
            membership_ready
            and eligible_candidates
            and all(
                value is not None
                and value <= captured_at
                and _safe_float(candidate.get("close")) is not None
                and float(candidate.get("close")) > 0.0
                for value, candidate in zip(price_dates, eligible_candidates)
            )
        )
        feature_fingerprint = (
            _canonical_fingerprint(feature_payload)
            if feature_payload
            else None
        )
        price_fingerprint = (
            _canonical_fingerprint(price_payload)
            if price_payload
            else None
        )
        source_snapshot_fingerprint = _canonical_fingerprint(
            {
                "created_at": generated_at,
                "snapshot_scanned_at": snapshot_scanned_at,
                "membership_fingerprint": membership_fingerprint,
                "feature_snapshot_fingerprint": feature_fingerprint,
                "price_snapshot_fingerprint": price_fingerprint,
            }
        )
        return {
            "schema_version": 1,
            "source_kind": "longterm_board_point_in_time_v1",
            "created_at": generated_at,
            "snapshot_scanned_at": snapshot_scanned_at,
            "membership_count": len(row_codes),
            "membership_fingerprint": membership_fingerprint,
            "feature_snapshot_fingerprint": feature_fingerprint,
            "price_snapshot_fingerprint": price_fingerprint,
            "source_snapshot_fingerprint": source_snapshot_fingerprint,
            "point_in_time_membership": membership_ready,
            "point_in_time_features": point_in_time_features,
            "point_in_time_price": point_in_time_price,
            "lookahead_free": bool(
                membership_ready
                and point_in_time_features
                and point_in_time_price
            ),
        }

    @classmethod
    def _verified_review_point_in_time_provenance(
        cls,
        board: dict[str, Any],
        *,
        review_created_at: str,
    ) -> dict[str, Any]:
        source = (
            board.get("point_in_time_provenance")
            if isinstance(board.get("point_in_time_provenance"), dict)
            else {}
        )
        candidates = [
            candidate
            for candidate in board.get("candidates") or []
            if isinstance(candidate, dict)
        ]
        candidate_codes = [
            _normalize_code(str(candidate.get("code") or ""))
            for candidate in candidates
            if _normalize_code(str(candidate.get("code") or ""))
        ]
        membership_fingerprint = (
            hashlib.sha256(
                "\n".join(sorted(candidate_codes)).encode("utf-8")
            ).hexdigest()
            if candidate_codes
            else None
        )
        _, feature_payload, price_payload = (
            cls._point_in_time_candidate_payloads(candidates)
        )
        feature_fingerprint = (
            _canonical_fingerprint(feature_payload)
            if feature_payload
            else None
        )
        price_fingerprint = (
            _canonical_fingerprint(price_payload)
            if price_payload
            else None
        )
        expected_source_fingerprint = _canonical_fingerprint(
            {
                "created_at": source.get("created_at"),
                "snapshot_scanned_at": source.get("snapshot_scanned_at"),
                "membership_fingerprint": source.get("membership_fingerprint"),
                "feature_snapshot_fingerprint": source.get(
                    "feature_snapshot_fingerprint"
                ),
                "price_snapshot_fingerprint": source.get(
                    "price_snapshot_fingerprint"
                ),
            }
        )
        source_created_at = _parse_datetime(str(source.get("created_at") or ""))
        source_snapshot_at = _parse_datetime(
            str(source.get("snapshot_scanned_at") or "")
        )
        captured_at = _parse_datetime(review_created_at)
        source_time_valid = bool(
            source_created_at is not None
            and source_snapshot_at is not None
            and captured_at is not None
            and source_snapshot_at <= source_created_at <= captured_at
        )
        source_kind_valid = (
            str(source.get("source_kind") or "")
            == "longterm_board_point_in_time_v1"
        )
        membership_ready = bool(
            source_kind_valid
            and source_time_valid
            and source.get("point_in_time_membership") is True
            and candidate_codes
            and len(candidate_codes) == len(set(candidate_codes))
            and int(_safe_float(source.get("membership_count")) or -1)
            == len(candidate_codes)
            and source.get("membership_fingerprint")
            == membership_fingerprint
        )
        features_ready = bool(
            membership_ready
            and source.get("point_in_time_features") is True
            and source.get("feature_snapshot_fingerprint")
            == feature_fingerprint
        )
        price_ready = bool(
            membership_ready
            and source.get("point_in_time_price") is True
            and source.get("price_snapshot_fingerprint")
            == price_fingerprint
        )
        source_identity_ready = bool(
            re.fullmatch(
                r"[0-9a-f]{64}",
                str(source.get("source_snapshot_fingerprint") or ""),
            )
            and source.get("source_snapshot_fingerprint")
            == expected_source_fingerprint
        )
        lookahead_free = bool(
            membership_ready
            and features_ready
            and price_ready
            and source_identity_ready
            and source.get("lookahead_free") is True
        )
        return {
            "schema_version": 1,
            "source_kind": source.get("source_kind"),
            "created_at": source.get("created_at"),
            "snapshot_scanned_at": source.get("snapshot_scanned_at"),
            "membership_count": source.get("membership_count"),
            "membership_fingerprint": source.get("membership_fingerprint"),
            "feature_snapshot_fingerprint": source.get(
                "feature_snapshot_fingerprint"
            ),
            "price_snapshot_fingerprint": source.get(
                "price_snapshot_fingerprint"
            ),
            "source_snapshot_fingerprint": source.get(
                "source_snapshot_fingerprint"
            ),
            "point_in_time_membership": membership_ready,
            "point_in_time_features": features_ready,
            "point_in_time_price": price_ready,
            "lookahead_free": lookahead_free,
            "verification_status": (
                "verified" if lookahead_free else "fail_closed"
            ),
        }

    def build_board(
        self,
        *,
        rows: list[RecommendationRowData],
        evidence_items: list[ResearchEvidence] | None = None,
        research_updated_at: str | None = None,
        snapshot_scanned_at: str | None = None,
    ) -> dict[str, Any]:
        generated_at = _now_iso(self.now_provider)
        research_time = research_updated_at or generated_at
        evidence = [self._serialize_evidence(item) for item in (evidence_items or [])]
        metrics_by_code = {row.code: self._daily_metrics(row.code) for row in rows}
        classification_by_code = {_normalize_code(row.code): self._classification_for_row(row) for row in rows}
        sectors = self._build_sectors(rows, metrics_by_code, evidence, classification_by_code)
        sector_lookup = {item["sector"]: item for item in sectors}
        candidates = self._build_candidates(rows, metrics_by_code, sector_lookup, evidence, classification_by_code)
        price_sessions = [
            value.date().isoformat()
            for candidate in candidates
            if (value := _parse_datetime(str(candidate.get("price_as_of_date") or ""))) is not None
        ]
        source_session = max(price_sessions) if price_sessions else ""
        for candidate in candidates:
            candidate.update(price_sell_confirmation(candidate, source_session_date=source_session))
        point_in_time_provenance = self._board_point_in_time_provenance(
            rows=rows,
            candidates=candidates,
            generated_at=generated_at,
            snapshot_scanned_at=snapshot_scanned_at,
        )
        themes = self._build_themes(evidence)
        taxonomy = self._taxonomy_payload(candidates=candidates, themes=themes)
        theme_map = self._build_theme_map(themes, candidates)
        evidence_board = self._build_evidence_board(evidence)
        return self._with_staleness(
            {
                "schema_version": 2,
                "strategy_scope": STRATEGY_SCOPE,
                "research_only": True,
                "paper_only": True,
                "order_enabled": False,
                "autotrade_eligible": False,
                "live_trading_approved": False,
                "generated_at": generated_at,
                "source_session_date": max(price_sessions) if price_sessions else None,
                "score_calculation_profile_fingerprint": (
                    self.runtime_profile_metadata.get("profile_fingerprint")
                ),
                "snapshot_scanned_at": snapshot_scanned_at,
                "point_in_time_provenance": point_in_time_provenance,
                "research_updated_at": research_time,
                "refresh_policy": {
                    "research_interval_days": RESEARCH_INTERVAL_DAYS,
                    "snapshot_stale_after_hours": SNAPSHOT_STALE_HOURS,
                    "manual_refresh_enabled": True,
                    "rebalance_interval": "daily_close_review_next_session_execution",
                },
                "score_policy": {
                    "primary_strategy": "industry_state_cycle",
                    "industry_turnaround": 60,
                    "stock_recovery": 25,
                    "liquidity_risk": 15,
                    "official_event": 0,
                    "classification_quality": 0,
                    "news_and_politics": "watch_only",
                    "official_event_max_age_days": OFFICIAL_EVENT_SCORE_MAX_AGE_DAYS,
                    "risk_metrics": ["60d volatility", "6m max drawdown", "trend consistency", "classification coverage"],
                },
                "candidate_ordering": self._candidate_ordering_policy(),
                "source_policy": {
                    "score_eligible": ["official", "semi_official", "government", "exchange", "disclosure"],
                    "watch_only": ["major_news", "other", "rumor_theme"],
                    "source_classes": self._issue_policy_summary()["source_classes"],
                    "score_candidate_source_classes": self._issue_policy_summary()["score_candidate_source_classes"],
                    "mapping_tiers": self._issue_policy_summary()["mapping_tiers"],
                    "score_candidate_mapping_tiers": self._issue_policy_summary()["score_candidate_mapping_tiers"],
                },
                "issue_policy": self._issue_policy_summary(),
                "source_registry": SOURCE_REGISTRY,
                "data_notes": list(LONGTERM_DATA_NOTES),
                "sectors": sectors,
                "candidates": candidates,
                "evidence": evidence,
                "themes": themes,
                "taxonomy": taxonomy,
                "theme_map": theme_map,
                "evidence_board": evidence_board,
                "diagnostics": {
                    "input_rows": len(rows),
                    "sector_count": len(sectors),
                    "candidate_count": len(candidates),
                    "classification": self._classification_diagnostics(classification_by_code),
                    "score_eligible_evidence_count": sum(1 for item in evidence if item["score_eligible"]),
                    "score_input_ready_evidence_count": sum(1 for item in evidence if item.get("score_input_ready")),
                    "watch_only_evidence_count": sum(1 for item in evidence if not item["score_eligible"]),
                    "daily_metric_count": sum(1 for item in metrics_by_code.values() if item.get("available")),
                },
            }
        )

    def _with_staleness(self, payload: dict[str, Any]) -> dict[str, Any]:
        copied = dict(payload)
        stored_runtime_profile = (
            copied.get("runtime_parameter_profile")
            if isinstance(copied.get("runtime_parameter_profile"), dict)
            else {}
        )
        calculated_profile_fingerprint = str(
            copied.get("score_calculation_profile_fingerprint")
            or stored_runtime_profile.get("profile_fingerprint")
            or ""
        ).strip()
        active_profile_fingerprint = str(
            self.runtime_profile_metadata.get("profile_fingerprint") or ""
        ).strip()
        has_cached_candidates = bool(
            isinstance(copied.get("candidates"), list)
            and copied.get("candidates")
        )
        score_recalculation_required = bool(
            has_cached_candidates
            and active_profile_fingerprint
            and calculated_profile_fingerprint
            != active_profile_fingerprint
        )
        copied["score_calculation_profile_fingerprint"] = (
            calculated_profile_fingerprint
            or active_profile_fingerprint
            or None
        )
        copied["schema_version"] = max(int(_safe_float(copied.get("schema_version")) or 1), 2)
        copied["strategy_scope"] = STRATEGY_SCOPE
        copied["research_only"] = True
        copied["paper_only"] = True
        copied["order_enabled"] = False
        copied["autotrade_eligible"] = False
        copied["live_trading_approved"] = False
        copied["runtime_parameter_profile"] = {
            "lane": "longterm",
            "source": str(
                self.runtime_profile_metadata.get("source")
                or "checked_in_default"
            ),
            "status": self.runtime_profile_metadata.get("status"),
            "session_date": self.runtime_profile_metadata.get("session_date"),
            "profile_id": self.runtime_profile_metadata.get("profile_id"),
            "profile_fingerprint": self.runtime_profile_metadata.get(
                "profile_fingerprint"
            ),
            "runtime_profile_fingerprint": self.runtime_profile_metadata.get(
                "runtime_profile_fingerprint"
            ),
            "fallback_used": bool(
                self.runtime_profile_metadata.get("fallback_used", True)
            ),
            "fallback_reasons": [
                str(item)
                for item in self.runtime_profile_metadata.get(
                    "fallback_reasons",
                    [],
                )
                if str(item)
            ],
            "score_recalculation_required": score_recalculation_required,
            "calculation_profile_fingerprint": (
                calculated_profile_fingerprint or None
            ),
            "orders_authorized": False,
            "broker_live_authority_changed": False,
        }
        copied["portfolio_parameters"] = self.portfolio_profile.as_dict()
        if isinstance(copied.get("candidates"), list):
            copied["candidates"] = [self._normalize_cached_candidate(item) for item in copied["candidates"] if isinstance(item, dict)]
            self._rerank_candidates(copied["candidates"])
        else:
            copied["candidates"] = []
        copied["sectors"] = list(copied.get("sectors") or []) if isinstance(copied.get("sectors"), list) else []
        copied["evidence"] = self._normalize_cached_evidence_list(copied.get("evidence"))
        copied["themes"] = self._normalize_cached_themes(copied.get("themes"), copied["evidence"])
        copied["taxonomy"] = self._taxonomy_payload(candidates=copied["candidates"], themes=copied["themes"])
        copied["theme_map"] = self._build_theme_map(copied["themes"], copied["candidates"])
        copied["evidence_board"] = self._build_evidence_board(copied["evidence"])
        copied["source_registry"] = [dict(item) for item in SOURCE_REGISTRY]
        copied["issue_policy"] = self._issue_policy_summary()
        copied.setdefault(
            "refresh_policy",
            {
                "research_interval_days": RESEARCH_INTERVAL_DAYS,
                "snapshot_stale_after_hours": SNAPSHOT_STALE_HOURS,
                "manual_refresh_enabled": True,
                "rebalance_interval": "daily_close_review_next_session_execution",
            },
        )
        if isinstance(copied.get("refresh_policy"), dict):
            copied["refresh_policy"]["research_interval_days"] = RESEARCH_INTERVAL_DAYS
            copied["refresh_policy"]["snapshot_stale_after_hours"] = SNAPSHOT_STALE_HOURS
            copied["refresh_policy"].setdefault("manual_refresh_enabled", True)
            copied["refresh_policy"]["rebalance_interval"] = (
                "daily_close_review_next_session_execution"
            )
            copied["refresh_policy"]["rebalance_sessions"] = (
                self.portfolio_profile.rebalance_sessions
            )
            copied["refresh_policy"]["minimum_holding_sessions"] = (
                self.portfolio_profile.minimum_holding_sessions
            )
        copied.setdefault(
            "score_policy",
            {
                "primary_strategy": "industry_state_cycle",
                "industry_turnaround": 60,
                "stock_recovery": 25,
                "liquidity_risk": 15,
                "official_event": 0,
                "classification_quality": 0,
                "news_and_politics": "watch_only",
                "official_event_max_age_days": OFFICIAL_EVENT_SCORE_MAX_AGE_DAYS,
                "risk_metrics": ["60d volatility", "6m max drawdown", "trend consistency", "classification coverage"],
            },
        )
        copied["score_policy"].update(
            {
                **self.score_profile.percentage_weights(),
                "industry_turnaround": self.score_profile.percentage_weights()[
                    "industry_turnaround_weight"
                ],
                "stock_recovery": self.score_profile.percentage_weights()[
                    "stock_recovery_weight"
                ],
                "liquidity_risk": self.score_profile.percentage_weights()[
                    "liquidity_risk_weight"
                ],
                "portfolio_parameters": self.portfolio_profile.as_dict(),
                "runtime_profile_source": copied[
                    "runtime_parameter_profile"
                ]["source"],
                "runtime_profile_fingerprint": copied[
                    "runtime_parameter_profile"
                ]["runtime_profile_fingerprint"],
            }
        )
        copied["candidate_ordering"] = self._candidate_ordering_policy()
        copied.setdefault(
            "source_policy",
            {
                "score_eligible": ["official", "semi_official", "government", "exchange", "disclosure"],
                "watch_only": ["major_news", "other", "rumor_theme"],
                "source_classes": self._issue_policy_summary()["source_classes"],
                "score_candidate_source_classes": self._issue_policy_summary()["score_candidate_source_classes"],
                "mapping_tiers": self._issue_policy_summary()["mapping_tiers"],
                "score_candidate_mapping_tiers": self._issue_policy_summary()["score_candidate_mapping_tiers"],
            },
        )
        copied["data_notes"] = list(LONGTERM_DATA_NOTES)
        copied["benchmark_readiness"] = self._build_benchmark_readiness(copied)
        copied["diagnostics"] = self._normalize_cached_diagnostics(copied)
        research_time = _parse_datetime(str(copied.get("research_updated_at") or ""))
        now = self.now_provider().astimezone(KST)
        stale = research_time is None or (now - research_time).total_seconds() > RESEARCH_INTERVAL_DAYS * 24 * 60 * 60
        copied["research_stale"] = bool(stale)
        copied["research_age_days"] = None if research_time is None else round((now - research_time).total_seconds() / 86400, 2)
        snapshot_time = _parse_datetime(str(copied.get("snapshot_scanned_at") or ""))
        snapshot_age_minutes = None if snapshot_time is None else round((now - snapshot_time).total_seconds() / 60.0, 1)
        copied["snapshot_age_minutes"] = snapshot_age_minutes
        copied["snapshot_age_days"] = None if snapshot_age_minutes is None else round(snapshot_age_minutes / 1440.0, 2)
        copied["snapshot_stale"] = snapshot_age_minutes is None or snapshot_age_minutes > SNAPSHOT_STALE_HOURS * 60
        copied.update(self._freshness_contract(copied))
        copied["portfolio_review"] = self._build_portfolio_review(copied)
        copied["capture_readiness"] = self._build_capture_readiness(copied)
        copied["scenario_review"] = self._build_scenario_review(copied, latest_delta=copied.get("latest_review_delta"))
        return copied

    def _freshness_contract(self, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        source = payload or {}
        research_stale = True if source.get("research_stale") is None else bool(source.get("research_stale"))
        snapshot_stale = True if source.get("snapshot_stale") is None else bool(source.get("snapshot_stale"))
        if research_stale and snapshot_stale:
            freshness_status = "both_stale"
        elif research_stale:
            freshness_status = "research_stale"
        elif snapshot_stale:
            freshness_status = "snapshot_stale"
        else:
            freshness_status = "fresh"
        return {
            "research_stale": research_stale,
            "snapshot_stale": snapshot_stale,
            "freshness_status": freshness_status,
            "requires_refresh_before_interpretation": freshness_status != "fresh",
        }

    def _build_benchmark_readiness(self, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        payload = payload or {}
        sector_keys = {
            _sector_key(item.get("sector"))
            for item in payload.get("candidates", []) or []
            if isinstance(item, dict) and item.get("sector")
        }
        sector_keys.update(
            _sector_key(item.get("sector"))
            for item in payload.get("sectors", []) or []
            if isinstance(item, dict) and item.get("sector")
        )
        sector_keys = {key for key in sector_keys if key}
        unique_sector_benchmarks: dict[str, dict[str, Any]] = {}
        for mapped_key, config in SECTOR_OUTCOME_BENCHMARKS.items():
            code = _normalize_code(str(config.get("code") or ""))
            if not code:
                continue
            entry = unique_sector_benchmarks.setdefault(
                code,
                {
                    "code": code,
                    "label": str(config.get("label") or code),
                    "mapped_keys": [],
                    "source": "local_daily_cache",
                },
            )
            entry["mapped_keys"].append(str(mapped_key))

        sector_benchmarks: list[dict[str, Any]] = []
        for entry in sorted(unique_sector_benchmarks.values(), key=lambda item: str(item["label"])):
            code = str(entry["code"])
            available = bool(self._daily_price_points(code))
            mapped_keys = sorted(set(str(key) for key in entry["mapped_keys"]))
            normalized_mapped_keys = {_sector_key(key) for key in mapped_keys}
            relevant = any(
                mapped_key and sector_key and (mapped_key in sector_key or sector_key in mapped_key)
                for mapped_key in normalized_mapped_keys
                for sector_key in sector_keys
            )
            sector_benchmarks.append(
                {
                    "code": code,
                    "label": str(entry["label"]),
                    "mapped_keys": mapped_keys,
                    "source": "local_daily_cache",
                    "available": available,
                    "relevant": relevant,
                }
            )

        default_available = bool(self._daily_price_points(DEFAULT_OUTCOME_BENCHMARK_CODE))
        relevant_sector_benchmarks = [item for item in sector_benchmarks if item["relevant"]]
        sector_available_count = sum(1 for item in relevant_sector_benchmarks if item["available"])
        sector_missing_count = len(relevant_sector_benchmarks) - sector_available_count
        configured_sector_available_count = sum(1 for item in sector_benchmarks if item["available"])
        configured_sector_missing_count = len(sector_benchmarks) - configured_sector_available_count
        warnings: list[str] = []
        if not default_available:
            warnings.append("default_benchmark_cache_missing")
        if sector_missing_count:
            warnings.append("sector_benchmark_cache_missing")
        return {
            "strategy_scope": STRATEGY_SCOPE,
            "order_enabled": False,
            "autotrade_eligible": False,
            "default_benchmark": {
                "code": DEFAULT_OUTCOME_BENCHMARK_CODE,
                "label": DEFAULT_OUTCOME_BENCHMARK_LABEL,
                "source": "local_daily_cache",
                "available": default_available,
            },
            "sector_benchmarks": sector_benchmarks,
            "sector_total_count": len(relevant_sector_benchmarks),
            "sector_available_count": sector_available_count,
            "sector_missing_count": sector_missing_count,
            "configured_sector_total_count": len(sector_benchmarks),
            "configured_sector_available_count": configured_sector_available_count,
            "configured_sector_missing_count": configured_sector_missing_count,
            "available_count": sector_available_count + (1 if default_available else 0),
            "missing_count": sector_missing_count + (0 if default_available else 1),
            "warnings": warnings,
        }

    @staticmethod
    def _capture_readiness_display(status: str) -> tuple[str, str]:
        mapping = {
            "ready_now": ("\uc800\uc7a5 \uc785\ub825 \uc900\ube44", "positive"),
            "refresh_first": ("\uc800\uc7a5 \uc804 \uac31\uc2e0 \ud544\uc694", "warning"),
            "capture_with_caution": ("\uc800\uc7a5 \uc8fc\uc758", "warning"),
            "hold_off": ("\uc800\uc7a5 \ubcf4\ub958", "danger"),
        }
        return mapping.get(status, ("\uc800\uc7a5 \uc0c1\ud0dc \ud655\uc778", "muted"))

    @classmethod
    def _capture_readiness_snapshot(cls, value: Any) -> dict[str, Any] | None:
        if not isinstance(value, dict):
            return None
        status = str(value.get("status") or "")
        label, tone = cls._capture_readiness_display(status)
        return {
            "strategy_scope": STRATEGY_SCOPE,
            "research_only": True,
            "paper_only": True,
            "order_enabled": False,
            "autotrade_eligible": False,
            "live_trading_approved": False,
            "status": status,
            "recommended_action": str(value.get("recommended_action") or ""),
            "label": str(value.get("label") or label),
            "tone": str(value.get("tone") or tone),
            "eligible_candidate_count": int(_safe_float(value.get("eligible_candidate_count")) or 0),
            "minimum_candidate_count_for_gate": int(_safe_float(value.get("minimum_candidate_count_for_gate")) or 0),
            "score_input_ready_count": int(_safe_float(value.get("score_input_ready_count")) or 0),
            "missing_benchmark_count": int(_safe_float(value.get("missing_benchmark_count")) or 0),
            "warnings": [str(item) for item in value.get("warnings") or []],
        }

    @staticmethod
    def _review_benchmark_readiness_snapshot(value: Any) -> dict[str, Any] | None:
        if not isinstance(value, dict):
            return None
        default_benchmark = value.get("default_benchmark") if isinstance(value.get("default_benchmark"), dict) else {}
        sector_benchmarks: list[dict[str, Any]] = []
        for item in value.get("sector_benchmarks") or []:
            if not isinstance(item, dict):
                continue
            sector_benchmarks.append(
                {
                    "code": _normalize_code(str(item.get("code") or "")),
                    "label": str(item.get("label") or item.get("code") or ""),
                    "mapped_keys": [str(key) for key in item.get("mapped_keys") or []],
                    "source": str(item.get("source") or "local_daily_cache"),
                    "available": bool(strict_bool(item.get("available"))),
                    "relevant": bool(strict_bool(item.get("relevant"))),
                }
            )
        return {
            "strategy_scope": STRATEGY_SCOPE,
            "research_only": True,
            "paper_only": True,
            "order_enabled": False,
            "autotrade_eligible": False,
            "live_trading_approved": False,
            "default_benchmark": {
                "code": _normalize_code(str(default_benchmark.get("code") or DEFAULT_OUTCOME_BENCHMARK_CODE)),
                "label": str(default_benchmark.get("label") or DEFAULT_OUTCOME_BENCHMARK_LABEL),
                "source": str(default_benchmark.get("source") or "local_daily_cache"),
                "available": bool(strict_bool(default_benchmark.get("available"))),
            },
            "sector_benchmarks": sector_benchmarks,
            "sector_total_count": int(_safe_float(value.get("sector_total_count")) or 0),
            "sector_available_count": int(_safe_float(value.get("sector_available_count")) or 0),
            "sector_missing_count": int(_safe_float(value.get("sector_missing_count")) or 0),
            "configured_sector_total_count": int(_safe_float(value.get("configured_sector_total_count")) or len(sector_benchmarks)),
            "configured_sector_available_count": int(_safe_float(value.get("configured_sector_available_count")) or 0),
            "configured_sector_missing_count": int(_safe_float(value.get("configured_sector_missing_count")) or 0),
            "available_count": int(_safe_float(value.get("available_count")) or 0),
            "missing_count": int(_safe_float(value.get("missing_count")) or 0),
            "warnings": [str(item) for item in value.get("warnings") or []],
        }

    def _normalize_cached_candidate(self, candidate: dict[str, Any]) -> dict[str, Any]:
        copied = dict(candidate)
        risk_flags = [str(flag) for flag in copied.get("risk_flags") or []]
        bucket, reason = self._review_bucket(
            _safe_float(copied.get("longterm_score")) or 0.0,
            risk_flags,
        )
        score_blockers = [str(item) for item in copied.get("score_entry_blockers") or []]
        if bucket == "data_check":
            for flag in risk_flags:
                if flag in {"daily_cache_missing", "industry_classification_missing", "insufficient_12m_history", "value_chain_missing", "manual_review_required"} and flag not in score_blockers:
                    score_blockers.append(flag)
        score_blocked = bucket == "data_check" or bool(strict_bool(copied.get("score_blocked")))
        normalized_score = _round(copied.get("longterm_score")) or 0.0
        if score_blocked:
            normalized_score = min(normalized_score, DATA_CHECK_SCORE_CAP)
        theme_score_context = copied.get("theme_score_context") or {
            "score_input_ready": int(_safe_float(copied.get("official_evidence_count")) or 0),
            "official_but_not_ready": 0,
            "watch_only": int(_safe_float(copied.get("watch_evidence_count")) or 0),
            "direct_beneficiary": 0,
            "value_chain_beneficiary": 0,
            "reference_only": 0,
        }
        if isinstance(theme_score_context, dict):
            theme_score_context.setdefault("direct_beneficiary", 0)
            theme_score_context.setdefault("value_chain_beneficiary", 0)
            theme_score_context.setdefault("reference_only", 0)
        score_state = self._candidate_score_state(
            score_blocked=score_blocked,
            review_bucket=bucket,
            theme_score_context=theme_score_context,
            official_evidence_count=int(_safe_float(copied.get("official_evidence_count")) or 0),
        )
        copied.update(
            {
                "strategy_scope": STRATEGY_SCOPE,
                "research_only": True,
                "paper_only": True,
                "order_enabled": False,
                "autotrade_eligible": False,
                "live_trading_approved": False,
                "rank_eligible": bool(strict_bool(copied.get("rank_eligible"))) if copied.get("rank_eligible") is not None else not score_blocked,
                "score_blocked": score_blocked,
                "score_block_reason": str(copied.get("score_block_reason") or ("data_readiness_block" if score_blocked else "")),
                "score_entry_blockers": score_blockers,
                "rank": int(_safe_float(copied.get("rank")) or 0),
                "code": copied.get("code"),
                "name": copied.get("name") or copied.get("code") or "",
                "sector": copied.get("sector") or "UNSET",
                "industry": str(copied.get("industry") or copied.get("sector") or "UNSET"),
                "sub_industry": str(copied.get("sub_industry") or ""),
                "value_chain": str(copied.get("value_chain") or ""),
                "score_state": score_state,
                "linked_themes": [str(item) for item in copied.get("linked_themes") or [] if str(item).strip()],
                "theme_types": [str(item) for item in copied.get("theme_types") or [] if str(item).strip()],
                "matched_source_classes": [str(item) for item in copied.get("matched_source_classes") or [] if str(item).strip()],
                "matched_mapping_tiers": [str(item) for item in copied.get("matched_mapping_tiers") or [] if str(item).strip()],
                "theme_score_context": theme_score_context,
                "official_evidence_count": int(_safe_float(copied.get("official_evidence_count")) or 0),
                "official_evidence_tier": str(copied.get("official_evidence_tier") or "none"),
                "official_mapping_tier": str(copied.get("official_mapping_tier") or "none"),
                "watch_evidence_count": int(_safe_float(copied.get("watch_evidence_count")) or 0),
                "longterm_score": normalized_score,
                "sector_rotation_score": _round(copied.get("sector_rotation_score")) or 0.0,
                "industry_turnaround_score": _round(copied.get("industry_turnaround_score") or copied.get("sector_rotation_score")) or 0.0,
                "stock_trend_score": _round(copied.get("stock_trend_score")) or 0.0,
                "stock_recovery_score": _round(copied.get("stock_recovery_score") or copied.get("stock_trend_score")) or 0.0,
                "liquidity_risk_score": _round(copied.get("liquidity_risk_score")) or 0.0,
                "official_event_score": _round(copied.get("official_event_score")) or 0.0,
                "classification_quality_score": _round(copied.get("classification_quality_score")) or 0.0,
                "classification_confidence": _round(copied.get("classification_confidence")),
                "classification_review_reason": str(copied.get("classification_review_reason") or ""),
                "industry_state": normalize_industry_state(copied.get("industry_state") or copied.get("cycle_phase") or "legacy_unknown"),
                "industry_state_label": industry_state_label(copied.get("industry_state") or copied.get("cycle_phase") or "legacy_unknown"),
                "stock_state": normalize_stock_state(copied.get("stock_state")),
                "stock_state_label": stock_state_label(copied.get("stock_state")),
                "trade_decision": normalize_trade_decision(copied.get("trade_decision")),
                "trade_decision_label": trade_decision_label(copied.get("trade_decision")),
                "trade_weight_multiplier": _round(
                    trade_decision_weight_multiplier(copied.get("trade_decision"))
                )
                or 0.0,
                "cycle_phase": normalize_industry_state(copied.get("industry_state") or copied.get("cycle_phase") or "legacy_unknown"),
                "return_5d_pct": copied.get("return_5d_pct"),
                "return_1m_pct": copied.get("return_1m_pct"),
                "return_3m_pct": copied.get("return_3m_pct"),
                "return_6m_pct": copied.get("return_6m_pct"),
                "return_12m_pct": copied.get("return_12m_pct"),
                "history_bar_count": copied.get("history_bar_count"),
                "horizon_availability": copied.get("horizon_availability") or {},
                "close": copied.get("close"),
                "above_ma120": copied.get("above_ma120"),
                "classification": copied.get("classification")
                or {
                    "sector": copied.get("sector") or "UNSET",
                    "raw_sector": copied.get("sector") or None,
                    "industry_group": copied.get("sector") or "UNSET",
                    "theme_tags": [],
                    "source": "legacy_cache",
                    "confidence": 0.0 if _is_unclassified_sector(copied.get("sector")) else 0.5,
                    "is_classified": not _is_unclassified_sector(copied.get("sector")),
                },
                "rs_score": copied.get("rs_score"),
                "gap20": copied.get("gap20"),
                "gap60": copied.get("gap60"),
                "atr": copied.get("atr"),
                "vol_ratio": copied.get("vol_ratio"),
                "volatility_60d_pct": copied.get("volatility_60d_pct"),
                "max_drawdown_6m_pct": copied.get("max_drawdown_6m_pct"),
                "trend_consistency_score": copied.get("trend_consistency_score"),
                "review_bucket": bucket,
                "review_bucket_reason": reason,
                "portfolio_score_action": self._portfolio_score_action(
                    normalized_score
                ),
                "risk_flags": risk_flags,
                "watch_reason": str(copied.get("watch_reason") or ""),
                "research_note": str(copied.get("research_note") or ""),
                "data_quality": str(copied.get("data_quality") or "legacy_cache"),
                "score_breakdown": copied.get("score_breakdown")
                or {
                    "primary_strategy": "industry_state_cycle",
                    "industry_turnaround_weight": 60,
                    "stock_recovery_weight": 25,
                    "classification_quality_weight": 0,
                    "sector_rotation_weight": 60,
                    "stock_trend_weight": 25,
                    "liquidity_risk_weight": 15,
                    "official_event_weight": 0,
                },
            }
        )
        copied.pop("trade_plan", None)
        return copied

    @staticmethod
    def _candidate_score_state(
        *,
        score_blocked: bool,
        review_bucket: str,
        theme_score_context: dict[str, Any] | None,
        official_evidence_count: int,
    ) -> str:
        context = theme_score_context or {}
        if int(_safe_float(context.get("score_input_ready")) or official_evidence_count or 0) > 0:
            return "score_input_ready"
        if int(_safe_float(context.get("official_but_not_ready")) or 0) > 0:
            return "official_but_not_ready"
        if int(_safe_float(context.get("watch_only")) or 0) > 0:
            return "watch_only"
        if score_blocked or review_bucket == "data_check":
            return "data_check"
        return "watch_only"

    def _review_candidate_snapshot(self, candidate: dict[str, Any]) -> dict[str, Any]:
        benchmark = self._benchmark_for_candidate(
            candidate,
            default_benchmark_code=DEFAULT_OUTCOME_BENCHMARK_CODE,
            default_benchmark_label=DEFAULT_OUTCOME_BENCHMARK_LABEL,
        )
        snapshot = {
            "strategy_scope": STRATEGY_SCOPE,
            "research_only": True,
            "paper_only": True,
            "order_enabled": False,
            "autotrade_eligible": False,
            "live_trading_approved": False,
            "rank_eligible": candidate.get("rank_eligible"),
            "score_blocked": candidate.get("score_blocked"),
            "score_block_reason": candidate.get("score_block_reason"),
            "score_entry_blockers": list(candidate.get("score_entry_blockers") or []),
            "rank": candidate.get("rank"),
            "code": candidate.get("code"),
            "name": candidate.get("name"),
            "sector": candidate.get("sector"),
            "industry": candidate.get("industry"),
            "sub_industry": candidate.get("sub_industry"),
            "value_chain": candidate.get("value_chain"),
            "score_state": candidate.get("score_state"),
            "linked_themes": list(candidate.get("linked_themes") or []),
            "theme_types": list(candidate.get("theme_types") or []),
            "matched_source_classes": list(candidate.get("matched_source_classes") or []),
            "matched_mapping_tiers": list(candidate.get("matched_mapping_tiers") or []),
            "theme_score_context": dict(candidate.get("theme_score_context") or {}),
            "official_evidence_count": candidate.get("official_evidence_count"),
            "official_evidence_tier": candidate.get("official_evidence_tier"),
            "official_mapping_tier": candidate.get("official_mapping_tier"),
            "watch_evidence_count": candidate.get("watch_evidence_count"),
            "base_close": candidate.get("close"),
            "price_as_of_date": candidate.get("price_as_of_date"),
            "feature_as_of_date": candidate.get("feature_as_of_date"),
            "benchmark_code": benchmark["code"],
            "benchmark_label": benchmark["label"],
            "benchmark_source": benchmark["source"],
            "longterm_score": candidate.get("longterm_score"),
            "review_bucket": candidate.get("review_bucket"),
            "risk_flags": list(candidate.get("risk_flags") or []),
            "return_5d_pct": candidate.get("return_5d_pct"),
            "return_1m_pct": candidate.get("return_1m_pct"),
            "return_3m_pct": candidate.get("return_3m_pct"),
            "return_6m_pct": candidate.get("return_6m_pct"),
            "return_12m_pct": candidate.get("return_12m_pct"),
            **{
                field: candidate.get(field)
                for field in LONGTERM_POINT_IN_TIME_RAW_FIELDS
            },
            "data_quality": candidate.get("data_quality"),
            "industry_state": candidate.get("industry_state"),
            "industry_state_label": candidate.get("industry_state_label"),
            "stock_state": candidate.get("stock_state"),
            "stock_state_label": candidate.get("stock_state_label"),
            "trade_decision": candidate.get("trade_decision"),
            "trade_decision_label": candidate.get("trade_decision_label"),
            "trade_weight_multiplier": candidate.get("trade_weight_multiplier"),
            "cycle_phase": candidate.get("cycle_phase"),
            "classification_confidence": candidate.get("classification_confidence"),
            "classification_review_reason": candidate.get("classification_review_reason"),
            "classification": candidate.get("classification"),
        }
        snapshot.pop("trade_plan", None)
        return snapshot

    @staticmethod
    def _normalize_review_candidate_snapshot(candidate: dict[str, Any]) -> dict[str, Any]:
        copied = dict(candidate)
        review_bucket = str(copied.get("review_bucket") or "data_check")
        risk_flags = [str(item) for item in copied.get("risk_flags") or []]
        score_blockers = [str(item) for item in copied.get("score_entry_blockers") or []]
        if review_bucket == "data_check":
            for flag in risk_flags:
                if flag in {"daily_cache_missing", "industry_classification_missing", "insufficient_12m_history"} and flag not in score_blockers:
                    score_blockers.append(flag)
        score_blocked = review_bucket == "data_check" or bool(strict_bool(copied.get("score_blocked")))
        longterm_score = _safe_float(copied.get("longterm_score"))
        if score_blocked and longterm_score is not None:
            longterm_score = min(longterm_score, DATA_CHECK_SCORE_CAP)
        official_evidence_count = int(_safe_float(copied.get("official_evidence_count")) or 0)
        watch_evidence_count = int(_safe_float(copied.get("watch_evidence_count")) or 0)
        raw_theme_score_context = copied.get("theme_score_context") if isinstance(copied.get("theme_score_context"), dict) else {}
        theme_score_context = {
            "score_input_ready": int(_safe_float(raw_theme_score_context.get("score_input_ready")) or official_evidence_count or 0),
            "official_but_not_ready": int(_safe_float(raw_theme_score_context.get("official_but_not_ready")) or 0),
            "watch_only": int(_safe_float(raw_theme_score_context.get("watch_only")) or watch_evidence_count or 0),
        }
        score_state = str(
            copied.get("score_state")
            or LongTermResearchService._candidate_score_state(
                score_blocked=score_blocked,
                review_bucket=review_bucket,
                theme_score_context=theme_score_context,
                official_evidence_count=official_evidence_count,
            )
        )
        copied.update(
            {
                "strategy_scope": STRATEGY_SCOPE,
                "research_only": True,
                "paper_only": True,
                "order_enabled": False,
                "autotrade_eligible": False,
                "live_trading_approved": False,
                "rank_eligible": bool(strict_bool(copied.get("rank_eligible"))) if copied.get("rank_eligible") is not None else not score_blocked,
                "score_blocked": score_blocked,
                "score_block_reason": str(copied.get("score_block_reason") or ("data_readiness_block" if score_blocked else "")),
                "score_entry_blockers": score_blockers,
                "rank": copied.get("rank"),
                "code": copied.get("code"),
                "name": copied.get("name") or copied.get("code") or "",
                "sector": copied.get("sector") or "UNSET",
                "industry": copied.get("industry") or copied.get("sector") or "UNSET",
                "sub_industry": copied.get("sub_industry") or "",
                "value_chain": copied.get("value_chain") or "",
                "score_state": score_state,
                "linked_themes": [str(item) for item in copied.get("linked_themes") or [] if str(item).strip()],
                "theme_types": [str(item) for item in copied.get("theme_types") or [] if str(item).strip()],
                "theme_score_context": theme_score_context,
                "official_evidence_count": official_evidence_count,
                "official_evidence_tier": str(copied.get("official_evidence_tier") or "none"),
                "watch_evidence_count": watch_evidence_count,
                "base_close": copied.get("base_close"),
                "longterm_score": _round(longterm_score) if longterm_score is not None else copied.get("longterm_score"),
                "review_bucket": review_bucket,
                "risk_flags": [str(flag) for flag in copied.get("risk_flags") or []],
                "return_5d_pct": copied.get("return_5d_pct"),
                "return_1m_pct": copied.get("return_1m_pct"),
                "return_3m_pct": copied.get("return_3m_pct"),
                "return_6m_pct": copied.get("return_6m_pct"),
                "return_12m_pct": copied.get("return_12m_pct"),
                "data_quality": copied.get("data_quality") or "unknown",
                "industry_state": normalize_industry_state(copied.get("industry_state") or copied.get("cycle_phase") or "unknown"),
                "industry_state_label": industry_state_label(copied.get("industry_state") or copied.get("cycle_phase") or "unknown"),
                "stock_state": normalize_stock_state(copied.get("stock_state")),
                "stock_state_label": stock_state_label(copied.get("stock_state")),
                "trade_decision": normalize_trade_decision(copied.get("trade_decision")),
                "trade_decision_label": trade_decision_label(copied.get("trade_decision")),
                "trade_weight_multiplier": _round(
                    trade_decision_weight_multiplier(copied.get("trade_decision"))
                )
                or 0.0,
                "cycle_phase": normalize_industry_state(copied.get("industry_state") or copied.get("cycle_phase") or "unknown"),
                "classification_confidence": _round(copied.get("classification_confidence")),
                "classification_review_reason": str(copied.get("classification_review_reason") or ""),
                "classification": copied.get("classification") or {},
            }
        )
        copied.pop("trade_plan", None)
        return copied

    @staticmethod
    def _delta_candidate(candidate: dict[str, Any]) -> dict[str, Any]:
        result = {
            "strategy_scope": STRATEGY_SCOPE,
            "research_only": True,
            "paper_only": True,
            "order_enabled": False,
            "autotrade_eligible": False,
            "live_trading_approved": False,
            "rank": candidate.get("rank"),
            "code": candidate.get("code"),
            "name": candidate.get("name"),
            "sector": candidate.get("sector"),
            "industry": candidate.get("industry"),
            "sub_industry": candidate.get("sub_industry"),
            "value_chain": candidate.get("value_chain"),
            "linked_themes": list(candidate.get("linked_themes") or []),
            "theme_types": list(candidate.get("theme_types") or []),
            "longterm_score": candidate.get("longterm_score"),
            "review_bucket": candidate.get("review_bucket"),
            "risk_flags": list(candidate.get("risk_flags") or []),
        }
        result.pop("trade_plan", None)
        return result

    @staticmethod
    def _bucket_change_direction(previous_bucket: str, current_bucket: str) -> str:
        severity = {
            "core_review": 0,
            "watch_review": 1,
            "low_priority": 2,
            "data_check": 3,
            "risk_review": 4,
        }
        previous_score = severity.get(previous_bucket, 2)
        current_score = severity.get(current_bucket, 2)
        if current_score > previous_score:
            return "worse"
        if current_score < previous_score:
            return "better"
        return "changed"

    def _evaluate_review_candidate(
        self,
        candidate: dict[str, Any],
        created_at: datetime | None,
        age_days: float | None,
        horizon_days: dict[str, int],
        *,
        default_benchmark_code: str,
        default_benchmark_label: str,
        excess_hurdles: dict[str, Any],
    ) -> dict[str, Any]:
        copied = dict(candidate)
        copied["strategy_scope"] = STRATEGY_SCOPE
        copied["research_only"] = True
        copied["paper_only"] = True
        copied["order_enabled"] = False
        copied["autotrade_eligible"] = False
        copied["live_trading_approved"] = False
        copied.pop("trade_plan", None)
        metrics = self._daily_metrics(str(copied.get("code") or ""))
        current_close = _safe_float(metrics.get("close"))
        base_close = _safe_float(copied.get("base_close"))
        benchmark = self._benchmark_for_candidate(
            copied,
            default_benchmark_code=default_benchmark_code,
            default_benchmark_label=default_benchmark_label,
        )
        horizons: dict[str, dict[str, Any]] = {}
        for label, days in horizon_days.items():
            excess_hurdle = _safe_float(excess_hurdles.get(label))
            if excess_hurdle is None:
                excess_hurdle = DEFAULT_OUTCOME_EXCESS_HURDLE_PCT[label]
            if age_days is None or age_days < days:
                horizons[label] = {
                    "status": "pending",
                    "days": days,
                    "return_pct": None,
                    "benchmark_code": benchmark["code"],
                    "benchmark_label": benchmark["label"],
                    "benchmark_source": benchmark["source"],
                    "excess_hurdle_pct": _round(excess_hurdle),
                }
                continue
            horizon_close = self._horizon_close(str(copied.get("code") or ""), created_at, days)
            if base_close is None or base_close <= 0 or horizon_close is None:
                horizons[label] = {
                    "status": "missing_price",
                    "days": days,
                    "return_pct": None,
                    "benchmark_code": benchmark["code"],
                    "benchmark_label": benchmark["label"],
                    "benchmark_source": benchmark["source"],
                    "excess_hurdle_pct": _round(excess_hurdle),
                }
            else:
                return_pct = _round((horizon_close / base_close - 1.0) * 100.0)
                benchmark_return = self._benchmark_horizon_return(str(benchmark["code"]), created_at, age_days, days)
                excess_return = None if return_pct is None or benchmark_return is None else _round(return_pct - benchmark_return)
                hurdle_adjusted = None if excess_return is None else _round(excess_return - excess_hurdle)
                horizons[label] = {
                    "status": "available",
                    "days": days,
                    "return_pct": return_pct,
                    "benchmark_code": benchmark["code"],
                    "benchmark_label": benchmark["label"],
                    "benchmark_source": benchmark["source"],
                    "benchmark_return_pct": benchmark_return,
                    "excess_return_pct": excess_return,
                    "excess_hurdle_pct": _round(excess_hurdle),
                    "hurdle_adjusted_excess_return_pct": hurdle_adjusted,
                }
        copied["current_close"] = _round(current_close, 4)
        copied["horizons"] = horizons
        return copied

    def _benchmark_for_candidate(
        self,
        candidate: dict[str, Any],
        *,
        default_benchmark_code: str,
        default_benchmark_label: str,
    ) -> dict[str, str]:
        sector = _sector_key(candidate.get("sector"))
        for key, config in SECTOR_OUTCOME_BENCHMARKS.items():
            if key in sector:
                code = str(config["code"])
                label = str(config["label"])
                if self._daily_price_points(code):
                    return {"code": code, "label": label, "source": "sector"}
                break
        return {
            "code": _normalize_code(default_benchmark_code),
            "label": str(default_benchmark_label or _normalize_code(default_benchmark_code)),
            "source": "default",
        }

    def _horizon_close(self, code: str, created_at: datetime | None, trading_days: int) -> float | None:
        if created_at is None:
            return None
        points = self._daily_price_points(code)
        if not points:
            return None
        start_index = None
        for index, (date_value, _) in enumerate(points):
            if date_value.date() >= created_at.date():
                start_index = index
                break
        if start_index is None:
            return None
        target_index = start_index + int(trading_days)
        if target_index >= len(points):
            return None
        return _safe_float(points[target_index][1])

    def _daily_price_points(self, code: str) -> list[tuple[datetime, float]]:
        path = self.daily_cache_dir / f"{_normalize_code(code)}.pkl"
        if not path.is_file():
            return []
        try:
            with path.open("rb") as f:
                frame = pickle.load(f)
        except (OSError, pickle.PickleError, EOFError, AttributeError, ImportError, ValueError):
            return []
        if not hasattr(frame, "copy") or not hasattr(frame, "columns"):
            return []
        df = frame.copy()
        date_col = self._first_column(df, ["date", "일자"])
        close_col = self._first_column(df, ["close", "종가", "현재가"])
        if date_col is None or close_col is None:
            return []
        df = df.sort_values(by=date_col, ascending=True)
        points: list[tuple[datetime, float]] = []
        for raw_date, raw_close in zip(df[date_col].tolist(), df[close_col].tolist()):
            date_value = _coerce_datetime(raw_date)
            close_value = _safe_float(raw_close)
            if date_value is None or close_value is None or close_value <= 0:
                continue
            points.append((date_value, abs(float(close_value))))
        return points

    def _normalize_cached_evidence_list(self, value: Any) -> list[dict[str, Any]]:
        if not isinstance(value, list):
            return []
        normalized: list[dict[str, Any]] = []
        for item in value:
            if not isinstance(item, dict):
                continue
            normalized.append(
                self._serialize_evidence(
                    ResearchEvidence(
                        claim=_normalize_legacy_longterm_text(item.get("claim")),
                        source_url=str(item.get("source_url") or ""),
                        source_tier=str(item.get("source_tier") or "other"),
                        published_at=item.get("published_at"),
                        evidence_id=str(item.get("evidence_id") or ""),
                        source_name=_normalize_legacy_longterm_text(item.get("source_name")),
                        source_domain=str(item.get("source_domain") or ""),
                        title=_normalize_legacy_longterm_text(item.get("title")),
                        summary=_normalize_legacy_longterm_text(item.get("summary")),
                        corp_name=_normalize_legacy_longterm_text(item.get("corp_name")),
                        affected_sector=item.get("affected_sector"),
                        affected_industries=[str(value) for value in item.get("affected_industries") or [] if str(value).strip()],
                        affected_sub_industries=[str(value) for value in item.get("affected_sub_industries") or [] if str(value).strip()],
                        affected_themes=[str(value) for value in item.get("affected_themes") or [] if str(value).strip()],
                        affected_codes=[str(code) for code in item.get("affected_codes") or []],
                        reference_codes=[str(code) for code in item.get("reference_codes") or []],
                        confidence=_safe_float(item.get("confidence")) or 0.0,
                        score_eligible=strict_bool(item.get("score_eligible")),
                        source_eligible=strict_bool(item.get("source_eligible")),
                        source_class=str(item.get("source_class") or ""),
                        theme_id=str(item.get("theme_id") or ""),
                        theme_name=_normalize_legacy_longterm_text(item.get("theme_name")),
                        theme_type=str(item.get("theme_type") or "none"),
                        mapping_tier=str(item.get("mapping_tier") or ""),
                        watch_reason=_normalize_legacy_longterm_text(item.get("watch_reason")),
                        research_note=_normalize_legacy_longterm_text(item.get("research_note")),
                    )
                )
            )
        return normalized

    def _normalize_cached_themes(self, raw_themes: Any, evidence: list[dict[str, Any]]) -> list[dict[str, Any]]:
        evidence_themes = self._build_themes(evidence)
        if not isinstance(raw_themes, list):
            return evidence_themes
        extra_evidence: list[dict[str, Any]] = []
        for item in raw_themes:
            if not isinstance(item, dict):
                continue
            extra_evidence.append(
                self._serialize_evidence(
                    ResearchEvidence(
                        claim=_normalize_legacy_longterm_text(item.get("claim")),
                        source_url=str(item.get("source_url") or ""),
                        source_tier=str(item.get("source_tier") or "other"),
                        published_at=item.get("published_at"),
                        evidence_id=str(item.get("evidence_id") or ""),
                        source_name=_normalize_legacy_longterm_text(item.get("source_name")),
                        source_domain=str(item.get("source_domain") or ""),
                        title=_normalize_legacy_longterm_text(item.get("title")),
                        summary=_normalize_legacy_longterm_text(item.get("summary")),
                        corp_name=_normalize_legacy_longterm_text(item.get("corp_name")),
                        affected_sector=item.get("affected_sector"),
                        affected_industries=[str(value) for value in item.get("affected_industries") or [] if str(value).strip()],
                        affected_sub_industries=[str(value) for value in item.get("affected_sub_industries") or [] if str(value).strip()],
                        affected_themes=[str(value) for value in item.get("affected_themes") or [] if str(value).strip()],
                        affected_codes=[str(code) for code in item.get("affected_codes") or []],
                        reference_codes=[str(code) for code in item.get("reference_codes") or []],
                        confidence=_safe_float(item.get("confidence")) or 0.0,
                        score_eligible=strict_bool(item.get("score_eligible")),
                        source_eligible=strict_bool(item.get("source_eligible")),
                        source_class=str(item.get("source_class") or ""),
                        theme_id=str(item.get("theme_id") or ""),
                        theme_name=_normalize_legacy_longterm_text(item.get("theme_name")),
                        theme_type=str(item.get("theme_type") or "none"),
                        mapping_tier=str(item.get("mapping_tier") or ""),
                        watch_reason=_normalize_legacy_longterm_text(item.get("watch_reason") or item.get("claim")),
                        research_note=_normalize_legacy_longterm_text(item.get("research_note")),
                    )
                )
            )
        merged = evidence_themes + self._build_themes(extra_evidence)
        seen: set[tuple[str, ...]] = set()
        unique: list[dict[str, Any]] = []
        for theme in merged:
            theme_id = str(theme.get("theme_id") or "").strip()
            theme_name = str(theme.get("theme_name") or theme.get("claim") or "").strip()
            if theme_id:
                key = ("theme_id", theme_id)
            else:
                key = (
                    "legacy",
                    str(theme.get("source_url") or ""),
                    str(theme.get("claim") or ""),
                    theme_name,
                    str(theme.get("theme_type") or ""),
                )
            if key in seen:
                continue
            seen.add(key)
            theme["research_only"] = True
            theme["paper_only"] = True
            theme["order_enabled"] = False
            theme["autotrade_eligible"] = False
            theme["live_trading_approved"] = False
            unique.append(theme)
        return unique

    @staticmethod
    def _normalize_cached_diagnostics(payload: dict[str, Any]) -> dict[str, Any]:
        existing = payload.get("diagnostics") if isinstance(payload.get("diagnostics"), dict) else {}
        candidates = payload.get("candidates") if isinstance(payload.get("candidates"), list) else []
        sectors = payload.get("sectors") if isinstance(payload.get("sectors"), list) else []
        evidence = payload.get("evidence") if isinstance(payload.get("evidence"), list) else []
        diagnostics = dict(existing)
        diagnostics.update(
            {
                "input_rows": int(_safe_float(diagnostics.get("input_rows")) or len(candidates)),
                "sector_count": len(sectors),
                "candidate_count": len(candidates),
                "classification": diagnostics.get("classification")
                or LongTermResearchService._classification_diagnostics(
                    {
                        str(item.get("code") or index): item.get("classification") or {}
                        for index, item in enumerate(candidates)
                        if isinstance(item, dict)
                    }
                ),
                "score_eligible_evidence_count": sum(1 for item in evidence if isinstance(item, dict) and item.get("score_eligible")),
                "score_input_ready_evidence_count": sum(1 for item in evidence if isinstance(item, dict) and item.get("score_input_ready")),
                "watch_only_evidence_count": sum(1 for item in evidence if isinstance(item, dict) and not item.get("score_eligible")),
                "daily_metric_count": int(_safe_float(diagnostics.get("daily_metric_count")) or 0),
            }
        )
        return diagnostics

    @staticmethod
    def _build_portfolio_review(payload: dict[str, Any]) -> dict[str, Any]:
        candidates = payload.get("candidates") if isinstance(payload.get("candidates"), list) else []
        evidence = payload.get("evidence") if isinstance(payload.get("evidence"), list) else []
        top_n = min(20, len(candidates))
        top_candidates = candidates[:top_n]
        sector_counts = Counter(str(item.get("sector") or "UNSET") for item in top_candidates if isinstance(item, dict))
        theme_counts: Counter[str] = Counter()
        value_chain_counts: Counter[str] = Counter()
        for item in top_candidates:
            if not isinstance(item, dict):
                continue
            value_chain = str(item.get("value_chain") or "").strip()
            if value_chain:
                value_chain_counts[value_chain] += 1
            theme_counts.update(str(theme).strip() for theme in item.get("linked_themes") or [] if str(theme).strip())
        bucket_counts = Counter(str(item.get("review_bucket") or "unknown") for item in candidates if isinstance(item, dict))
        data_quality_counts = Counter(str(item.get("data_quality") or "unknown") for item in candidates if isinstance(item, dict))
        risk_flag_counts: Counter[str] = Counter()
        for item in candidates:
            if not isinstance(item, dict):
                continue
            risk_flag_counts.update(str(flag) for flag in item.get("risk_flags") or [])

        top_sector_name = None
        top_sector_count = 0
        if sector_counts:
            top_sector_name, top_sector_count = sector_counts.most_common(1)[0]
        top_sector_pct = round(top_sector_count / top_n * 100.0, 2) if top_n else 0.0
        concentration_warning = bool(top_n >= 5 and top_sector_pct >= 45.0)
        top_theme_name = None
        top_theme_count = 0
        if theme_counts:
            top_theme_name, top_theme_count = theme_counts.most_common(1)[0]
        top_theme_pct = round(top_theme_count / top_n * 100.0, 2) if top_n else 0.0
        theme_concentration_warning = bool(top_n >= 5 and top_theme_pct >= 50.0)
        top_value_chain_name = None
        top_value_chain_count = 0
        if value_chain_counts:
            top_value_chain_name, top_value_chain_count = value_chain_counts.most_common(1)[0]
        top_value_chain_pct = round(top_value_chain_count / top_n * 100.0, 2) if top_n else 0.0
        value_chain_concentration_warning = bool(top_n >= 5 and top_value_chain_pct >= 45.0)

        warnings: list[str] = []
        action_items: list[str] = []
        if not candidates:
            warnings.append("empty_board")
            action_items.append("최신 스캔을 만든 뒤 장기 리서치 보드를 갱신합니다.")
        if payload.get("snapshot_stale"):
            warnings.append("scan_snapshot_stale")
            action_items.append("월간 검토 전에 스캔 스냅샷을 먼저 갱신합니다.")
        if payload.get("research_stale"):
            warnings.append("research_stale")
            action_items.append("공식 근거팩을 주간 기준으로 갱신합니다.")
        if concentration_warning:
            warnings.append("top_sector_concentration")
            action_items.append("상위 후보가 한 산업에 몰려 있어 산업 분산 여부를 수동 확인합니다.")
        if theme_concentration_warning:
            warnings.append("top_theme_concentration")
            action_items.append(
                "\uC0C1\uC704 \uD6C4\uBCF4\uAC00 \uAC19\uC740 \uD14C\uB9C8\uC5D0 \uBAB0\uB824 \uC788\uC5B4 \uD14C\uB9C8\uC8FC \uB85C\uD14C\uC774\uC158\uACFC \uBD84\uC0B0 \uC5EC\uBD80\uB97C \uC218\uB3D9\uC73C\uB85C \uD655\uC778\uD569\uB2C8\uB2E4."
            )
            action_items.append("?곸쐞 ?꾨낫媛 媛숈? ?뚮쭏??紐곕젮 ?덉뼱 ?뚮쭏二쇱쓽 ?쇰뜲?댁뀡/愿?깆쑝濡?遺꾩궛 ?щ?瑜??섎룞 ?뺤씤?⑸땲??")
        if value_chain_concentration_warning:
            warnings.append("top_value_chain_concentration")
            action_items.append(
                "\uC0C1\uC704 \uD6C4\uBCF4\uAC00 \uAC19\uC740 \uBC38\uB958\uCCB4\uC778\uC5D0 \uBAB0\uB824 \uC788\uC5B4 \uC218\uC8FC\uCC98\u00B7\uC5D4\uB4DC\uB9C8\uCF13 \uC3E0\uB9BC \uC0AC\uC720\uB97C \uC218\uB3D9\uC73C\uB85C \uD655\uC778\uD569\uB2C8\uB2E4."
            )
            action_items.append("?곸쐞 ?꾨낫媛 媛숈? 諛몃쪟泥댁씤??紐곕젮 ?덉뼱 ?듦툒?泥??뚰듃?앹? ?ㅼ젙 ?댁쑀瑜??ㅽ겕由??섎룞 ?뺤씤?⑸땲??")
        if bucket_counts.get("risk_review", 0) > 0:
            warnings.append("risk_review_candidates")
            action_items.append("낙폭, 과열, 변동성, 유동성 플래그가 있는 후보를 먼저 제외/보류 검토합니다.")
        if bucket_counts.get("data_check", 0) > 0:
            warnings.append("data_check_candidates")
            action_items.append("일봉 12개월 데이터나 산업 분류가 부족한 후보는 장기 점수 해석을 보류합니다.")
        classification = payload.get("diagnostics", {}).get("classification") if isinstance(payload.get("diagnostics"), dict) else {}
        classification_coverage = _safe_float((classification or {}).get("coverage_pct"))
        if classification_coverage is not None and classification_coverage < 95.0:
            warnings.append("classification_coverage_low")
            action_items.append("키움 업종이 비어 있거나 너무 넓은 후보는 수동 taxonomy 파일로 산업/테마를 보강합니다.")
        benchmark_readiness = payload.get("benchmark_readiness") if isinstance(payload.get("benchmark_readiness"), dict) else {}
        default_benchmark = (
            benchmark_readiness.get("default_benchmark") if isinstance(benchmark_readiness.get("default_benchmark"), dict) else {}
        )
        if default_benchmark.get("available") is False:
            warnings.append("default_benchmark_cache_missing")
            action_items.append("성과 비교 전에 KOSPI 일봉 벤치마크 캐시를 먼저 준비합니다.")
        if _safe_float(benchmark_readiness.get("sector_missing_count")):
            warnings.append("sector_benchmark_cache_missing")
            action_items.append("업종 로테이션 검토 전 누락된 KRX 업종 벤치마크 캐시를 채웁니다.")

        score_eligible_count = sum(1 for item in evidence if isinstance(item, dict) and item.get("score_eligible"))
        score_input_ready_count = sum(1 for item in evidence if isinstance(item, dict) and item.get("score_input_ready"))
        watch_only_count = sum(1 for item in evidence if isinstance(item, dict) and not item.get("score_eligible"))
        score_block_reason_counts = Counter(
            str(item.get("score_block_reason") or "unknown")
            for item in evidence
            if isinstance(item, dict) and item.get("score_eligible") and not item.get("score_input_ready")
        )
        if score_input_ready_count == 0:
            warnings.append("no_score_input_evidence")
            action_items.append("공식 날짜/영향 매핑까지 갖춘 점수 입력 근거가 아직 없어 official-event 버킷은 0점 상태로 해석합니다.")
        if score_eligible_count > score_input_ready_count:
            warnings.append("score_input_not_ready")
            action_items.append(
                "공식 출처라도 게시 시각과 영향 산업/종목 매핑이 없는 근거는 점수 반영 전에 보완합니다."
            )
        return {
            "review_mode": "manual_monthly_review_only",
            "strategy_scope": STRATEGY_SCOPE,
            "order_enabled": False,
            "autotrade_eligible": False,
            "candidate_count": len(candidates),
            "top_n": top_n,
            "top_sector": {
                "sector": top_sector_name,
                "count": top_sector_count,
                "pct": top_sector_pct,
            },
            "concentration_warning": concentration_warning,
            "top_theme": {
                "theme": top_theme_name,
                "count": top_theme_count,
                "pct": top_theme_pct,
            },
            "top_value_chain": {
                "value_chain": top_value_chain_name,
                "count": top_value_chain_count,
                "pct": top_value_chain_pct,
            },
            "theme_concentration_warning": theme_concentration_warning,
            "value_chain_concentration_warning": value_chain_concentration_warning,
            "bucket_counts": dict(bucket_counts),
            "risk_flag_counts": dict(risk_flag_counts),
            "data_quality_counts": dict(data_quality_counts),
            "source_quality": {
                "score_eligible": score_eligible_count,
                "score_input_ready": score_input_ready_count,
                "score_blocked": max(0, score_eligible_count - score_input_ready_count),
                "score_block_reason_counts": dict(score_block_reason_counts),
                "watch_only": watch_only_count,
            },
            "warnings": warnings,
            "action_items": action_items,
        }

    def _build_capture_readiness(self, payload: dict[str, Any]) -> dict[str, Any]:
        candidates = [item for item in payload.get("candidates") or [] if isinstance(item, dict)]
        benchmark_readiness = payload.get("benchmark_readiness") if isinstance(payload.get("benchmark_readiness"), dict) else {}
        portfolio_review = payload.get("portfolio_review") if isinstance(payload.get("portfolio_review"), dict) else {}
        source_quality = portfolio_review.get("source_quality") if isinstance(portfolio_review.get("source_quality"), dict) else {}

        eligible_candidate_count = sum(1 for candidate in candidates if self._is_outcome_eligible_candidate(candidate))
        score_input_ready_count = int(_safe_float(source_quality.get("score_input_ready")) or 0)
        missing_benchmark_count = int(
            (0 if (benchmark_readiness.get("default_benchmark") or {}).get("available") else 1)
            + int(_safe_float(benchmark_readiness.get("sector_missing_count")) or 0)
        )
        minimum_candidate_count_for_gate = 5

        warnings: list[str] = []
        if payload.get("snapshot_stale"):
            warnings.append("scan_snapshot_stale")
        if payload.get("research_stale"):
            warnings.append("research_stale")
        if missing_benchmark_count > 0:
            if not (benchmark_readiness.get("default_benchmark") or {}).get("available"):
                warnings.append("default_benchmark_cache_missing")
            if int(_safe_float(benchmark_readiness.get("sector_missing_count")) or 0) > 0:
                warnings.append("sector_benchmark_cache_missing")
        if score_input_ready_count == 0:
            warnings.append("no_score_input_evidence")
        if eligible_candidate_count == 0:
            warnings.append("no_outcome_ready_candidates")
        elif eligible_candidate_count < minimum_candidate_count_for_gate:
            warnings.append("thin_baseline_sample")

        if eligible_candidate_count == 0:
            status = "hold_off"
            recommended_action = "collect_more_eligible_candidates"
        elif payload.get("snapshot_stale") or payload.get("research_stale"):
            status = "refresh_first"
            recommended_action = "refresh_before_capture"
        elif warnings:
            status = "capture_with_caution"
            recommended_action = "save_with_review"
        else:
            status = "ready_now"
            recommended_action = "save_baseline_now"
        label, tone = self._capture_readiness_display(status)

        return {
            "strategy_scope": STRATEGY_SCOPE,
            "order_enabled": False,
            "autotrade_eligible": False,
            "status": status,
            "recommended_action": recommended_action,
            "label": label,
            "tone": tone,
            "eligible_candidate_count": eligible_candidate_count,
            "minimum_candidate_count_for_gate": minimum_candidate_count_for_gate,
            "score_input_ready_count": score_input_ready_count,
            "missing_benchmark_count": missing_benchmark_count,
            "warnings": warnings,
        }

    def _build_scenario_review(self, payload: dict[str, Any], latest_delta: dict[str, Any] | None = None) -> dict[str, Any]:
        candidates = [item for item in payload.get("candidates") or [] if isinstance(item, dict)]
        portfolio_review = payload.get("portfolio_review") if isinstance(payload.get("portfolio_review"), dict) else {}
        delta = latest_delta if isinstance(latest_delta, dict) else None
        if delta is None and isinstance(payload.get("latest_review_delta"), dict):
            delta = payload.get("latest_review_delta")
        reported_turnover_pct = _round((delta or {}).get("turnover_pct"))
        has_review_baseline = bool((delta or {}).get("baseline_review_id"))
        turnover_pct_for_cost = reported_turnover_pct if has_review_baseline else None

        global_warnings: list[str] = []

        def add_global_warning(warning: str) -> None:
            if warning and warning not in global_warnings:
                global_warnings.append(warning)

        if not has_review_baseline:
            add_global_warning("no_review_baseline")
        for warning in portfolio_review.get("warnings") or []:
            add_global_warning(str(warning))
        for warning in (delta or {}).get("warnings") or []:
            if str(warning) == "high_candidate_turnover":
                add_global_warning("high_candidate_turnover")

        scenarios: list[dict[str, Any]] = []
        for base_policy in SCENARIO_POLICIES:
            policy = dict(base_policy)
            policy.update(
                {
                    "min_score": (
                        self.portfolio_profile.core_score
                        if str(policy.get("scenario_id"))
                        == "defensive_core_quarterly"
                        else self.portfolio_profile.watch_score
                    ),
                    "max_positions": self.portfolio_profile.maximum_positions,
                    "max_sector_weight_pct": (
                        round(
                            self.portfolio_profile.maximum_sector_ratio
                            * 100.0,
                            4,
                        )
                    ),
                    "max_single_weight_pct": (
                        round(
                            self.portfolio_profile.maximum_single_position_ratio
                            * 100.0,
                            4,
                        )
                    ),
                    "rebalance_sessions": (
                        self.portfolio_profile.rebalance_sessions
                    ),
                    "minimum_holding_sessions": (
                        self.portfolio_profile.minimum_holding_sessions
                    ),
                }
            )
            min_score = float(policy["min_score"])
            allowed_buckets = set(policy["allowed_buckets"])
            allow_soft_risk_review = bool(policy.get("allow_soft_risk_review"))
            max_positions = int(policy["max_positions"])
            max_sector_weight_pct = float(policy["max_sector_weight_pct"])
            max_single_weight_pct = float(policy["max_single_weight_pct"])
            max_sector_count = max(1, math.floor(max_positions * max_sector_weight_pct / 100.0))
            excluded_counts: Counter[str] = Counter()
            eligible: list[dict[str, Any]] = []

            for candidate in candidates:
                risk_flags = [str(flag) for flag in candidate.get("risk_flags") or []]
                hard_risk_flags = sorted(
                    set(risk_flags) & LONGTERM_SCENARIO_HARD_RISK_FLAGS
                )
                soft_risk_flags = sorted(set(risk_flags) - set(hard_risk_flags))
                score = _safe_float(candidate.get("longterm_score")) or 0.0
                data_quality = str(candidate.get("data_quality") or "")
                bucket = str(candidate.get("review_bucket") or "")
                if data_quality != "daily_cache":
                    excluded_counts["data_not_daily_cache"] += 1
                    continue
                if hard_risk_flags:
                    excluded_counts["hard_risk_flags"] += 1
                    continue
                if bucket not in allowed_buckets and not (
                    allow_soft_risk_review
                    and bucket == "risk_review"
                    and soft_risk_flags
                ):
                    excluded_counts["review_bucket"] += 1
                    continue
                if score < min_score:
                    excluded_counts["score_below_min"] += 1
                    continue
                trade_decision = normalize_trade_decision(candidate.get("trade_decision"))
                if trade_decision not in {
                    TRADE_DECISION_BUY_OR_HOLD,
                    TRADE_DECISION_SMALL_NEW_BUY,
                    TRADE_DECISION_BUY_OR_ADD,
                }:
                    excluded_counts["trade_decision"] += 1
                    continue
                portfolio_score_action = str(
                    candidate.get("portfolio_score_action")
                    or self._portfolio_score_action(score)
                ).strip().lower()
                if portfolio_score_action != "add":
                    excluded_counts["portfolio_score_action_not_add"] += 1
                    continue
                eligible.append(
                    {
                        **candidate,
                        "portfolio_score_action": portfolio_score_action,
                        "scenario_risk_tier": (
                            "soft_review" if soft_risk_flags else "clear"
                        ),
                        "scenario_hard_risk_flags": hard_risk_flags,
                        "scenario_soft_risk_flags": soft_risk_flags,
                    }
                )

            eligible.sort(
                key=lambda item: (
                    _safe_float(item.get("longterm_score")) or 0.0,
                    -(_safe_float(item.get("rank")) or 9999.0),
                ),
                reverse=True,
            )

            selected: list[dict[str, Any]] = []
            sector_counts: Counter[str] = Counter()
            sector_cap_binding = False
            for candidate in eligible:
                if len(selected) >= max_positions:
                    break
                sector = str(candidate.get("sector") or "UNSET")
                if sector_counts[sector] >= max_sector_count:
                    sector_cap_binding = True
                    continue
                selected.append(candidate)
                sector_counts[sector] += 1

            base_weight_pct = min(max_single_weight_pct, 100.0 / len(selected)) if selected else 0.0
            allocations: list[dict[str, Any]] = []
            allocated_candidates: list[dict[str, Any]] = []
            sector_weights: dict[str, float] = {}
            for candidate in selected:
                sector = str(candidate.get("sector") or "UNSET")
                trade_weight_multiplier = scenario_trade_weight_multiplier(
                    candidate.get("trade_decision"), candidate.get("scenario_risk_tier")
                )
                requested_weight = base_weight_pct * trade_weight_multiplier
                remaining_sector_weight = max(
                    0.0,
                    max_sector_weight_pct
                    - float(sector_weights.get(sector) or 0.0),
                )
                effective_weight = min(
                    max_single_weight_pct,
                    requested_weight,
                    remaining_sector_weight,
                )
                if effective_weight <= 0.0:
                    sector_cap_binding = True
                    continue
                if effective_weight < requested_weight:
                    sector_cap_binding = True
                allocation = self._scenario_allocation(
                    {
                        **candidate,
                        "scenario_trade_weight_multiplier": trade_weight_multiplier,
                    },
                    effective_weight,
                )
                allocations.append(allocation)
                allocated_candidates.append(candidate)
                sector_weights[sector] = _round(
                    (sector_weights.get(sector) or 0.0)
                    + (_safe_float(allocation.get("paper_weight_pct")) or 0.0)
                ) or 0.0
            selected = allocated_candidates
            allocated_pct = sum(_safe_float(item.get("paper_weight_pct")) or 0.0 for item in allocations)
            cash_weight_pct = _round(max(0.0, 100.0 - allocated_pct)) or 0.0
            estimated_cost_drag_pct = (
                None
                if turnover_pct_for_cost is None
                else _round(float(turnover_pct_for_cost) * float(policy["estimated_round_trip_cost_bps"]) / 10000.0, 3)
            )
            stress_cost_drag_pct = None if estimated_cost_drag_pct is None else _round(float(estimated_cost_drag_pct) * COST_STRESS_MULTIPLIER, 3)
            recent_diagnostic = self._scenario_recent_diagnostic(
                selected,
                estimated_cost_drag_pct=estimated_cost_drag_pct,
                stress_cost_drag_pct=stress_cost_drag_pct,
            )

            warnings = ["paper_model_only", "rough_cost_model", "candidate_turnover_only"]
            if not selected:
                warnings.append("no_eligible_candidates")
            if sector_cap_binding:
                warnings.append("sector_cap_binding")
            if turnover_pct_for_cost is not None and turnover_pct_for_cost >= 35.0:
                warnings.append("high_turnover_cost_check")
            if not has_review_baseline:
                warnings.append("no_review_baseline")
            if selected and cash_weight_pct >= 20.0:
                warnings.append("high_cash_due_to_filters")
            if payload.get("snapshot_stale") or payload.get("research_stale"):
                warnings.append("stale_input_paper_only")
            if payload.get("snapshot_stale"):
                warnings.append("scan_snapshot_stale")
            if payload.get("research_stale"):
                warnings.append("research_stale")
            operator_action = self._scenario_operator_action(
                selected=selected,
                recent_diagnostic=recent_diagnostic,
                scenario_warnings=warnings,
                has_review_baseline=has_review_baseline,
            )

            scenarios.append(
                {
                    "scenario_id": policy["scenario_id"],
                    "label": policy["label"],
                    "objective": policy["objective"],
                    "rebalance_interval": policy["rebalance_interval"],
                    "paper_only": True,
                    "order_enabled": False,
                    "autotrade_eligible": False,
                    "allow_soft_risk_review": allow_soft_risk_review,
                    "min_score": min_score,
                    "max_positions": max_positions,
                    "max_sector_weight_pct": max_sector_weight_pct,
                    "max_single_weight_pct": max_single_weight_pct,
                    "rebalance_sessions": int(policy["rebalance_sessions"]),
                    "minimum_holding_sessions": int(
                        policy["minimum_holding_sessions"]
                    ),
                    "portfolio_parameters": self.portfolio_profile.as_dict(),
                    "estimated_round_trip_cost_bps": float(policy["estimated_round_trip_cost_bps"]),
                    "estimated_cost_drag_pct": estimated_cost_drag_pct,
                    "cost_stress": {
                        "multiplier": COST_STRESS_MULTIPLIER,
                        "stress_cost_drag_pct": stress_cost_drag_pct,
                    },
                    "cost_assumption": {
                        "turnover_pct": turnover_pct_for_cost,
                        "reported_turnover_pct": reported_turnover_pct,
                        "has_review_baseline": has_review_baseline,
                        "turnover_basis": "candidate_membership_delta",
                        "round_trip_cost_bps": float(policy["estimated_round_trip_cost_bps"]),
                        "limitations": COST_MODEL_LIMITATIONS,
                    },
                    "eligible_count": len(eligible),
                    "eligible_codes": [str(item.get("code") or "") for item in eligible],
                    "eligible_risk_tiers": {
                        str(item.get("code") or ""): item.get("scenario_risk_tier")
                        for item in eligible
                    },
                    "soft_review_eligible_count": sum(
                        1
                        for candidate in eligible
                        if candidate.get("scenario_risk_tier") == "soft_review"
                    ),
                    "selected_count": len(selected),
                    "cash_weight_pct": cash_weight_pct,
                    "sector_weights_pct": sector_weights,
                    "excluded_counts": dict(excluded_counts),
                    "recent_diagnostic": recent_diagnostic,
                    "operator_action": operator_action,
                    "common_risk_notes": [
                        "sector_cap_only_not_theme_group",
                        "supply_chain_and_policy_factor_not_detected",
                    ],
                    "warnings": warnings,
                    "allocations": allocations,
                }
            )

        return {
            "schema_version": 1,
            "strategy_scope": STRATEGY_SCOPE,
            "order_enabled": False,
            "autotrade_eligible": False,
            "paper_only": True,
            "latest_turnover_pct": reported_turnover_pct,
            "cost_model": {
                "turnover_basis": "candidate_membership_delta",
                "has_review_baseline": has_review_baseline,
                "limitations": COST_MODEL_LIMITATIONS,
            },
            "global_warnings": global_warnings,
            "scenarios": scenarios,
        }

    @staticmethod
    def _scenario_operator_action(
        *,
        selected: list[dict[str, Any]],
        recent_diagnostic: dict[str, Any],
        scenario_warnings: list[str],
        has_review_baseline: bool,
    ) -> dict[str, Any]:
        warning_set = set(scenario_warnings)
        diagnostic_status = str(recent_diagnostic.get("status") or "")
        reasons: list[str] = []
        if "scan_snapshot_stale" in warning_set:
            reasons.append("scan_snapshot_stale")
        if "research_stale" in warning_set:
            reasons.append("research_stale")
        if not selected:
            reasons.append("no_eligible_candidates")
        if diagnostic_status in {"weak_watch", "risk_review"}:
            reasons.append(f"recent_{diagnostic_status}")
        cost_stress_warnings = {
            "cost_stress_3m_negative",
            "cost_stress_6m_negative",
            "cost_stress_12m_negative",
        }
        if cost_stress_warnings.intersection(set(recent_diagnostic.get("warnings") or [])):
            reasons.append("cost_stress_fragile")
        if diagnostic_status == "needs_data":
            reasons.append("diagnostic_data_missing")
        if not has_review_baseline:
            reasons.append("no_review_baseline")

        if "scan_snapshot_stale" in warning_set or "research_stale" in warning_set:
            action = "refresh_first"
            label = "갱신 먼저"
            tone = "warning"
        elif not selected or diagnostic_status in {"weak_watch", "risk_review"} or "cost_stress_fragile" in reasons:
            action = "hold_off"
            label = "보류"
            tone = "warning"
        elif diagnostic_status == "needs_data":
            action = "collect_data"
            label = "데이터 보강"
            tone = "muted"
        elif not has_review_baseline:
            action = "save_review_baseline"
            label = "기준 저장"
            tone = "info"
        else:
            action = "paper_watch"
            label = "페이퍼 관찰"
            tone = "positive"

        return {
            "action": action,
            "label": label,
            "tone": tone,
            "reasons": reasons,
            "order_enabled": False,
            "autotrade_eligible": False,
        }

    @staticmethod
    def _scenario_recent_diagnostic(
        selected: list[dict[str, Any]],
        *,
        estimated_cost_drag_pct: float | None,
        stress_cost_drag_pct: float | None,
    ) -> dict[str, Any]:
        if not selected:
            return {
                "status": "no_candidates",
                "coverage_pct": 0.0,
                "profit_quality_score": None,
                "avg_return_3m_pct": None,
                "avg_return_6m_pct": None,
                "avg_return_12m_pct": None,
                "net_return_3m_after_cost_pct": None,
                "net_return_6m_after_cost_pct": None,
                "net_return_12m_after_cost_pct": None,
                "stress_net_return_3m_after_cost_pct": None,
                "stress_net_return_6m_after_cost_pct": None,
                "stress_net_return_12m_after_cost_pct": None,
                "win_rate_3m_pct": None,
                "avg_max_drawdown_6m_pct": None,
                "avg_volatility_60d_pct": None,
                "warnings": ["no_eligible_candidates"],
            }

        returns_3m = [_safe_float(item.get("return_3m_pct")) for item in selected if _safe_float(item.get("return_3m_pct")) is not None]
        returns_6m = [_safe_float(item.get("return_6m_pct")) for item in selected if _safe_float(item.get("return_6m_pct")) is not None]
        returns_12m = [_safe_float(item.get("return_12m_pct")) for item in selected if _safe_float(item.get("return_12m_pct")) is not None]
        drawdowns = [_safe_float(item.get("max_drawdown_6m_pct")) for item in selected if _safe_float(item.get("max_drawdown_6m_pct")) is not None]
        volatilities = [_safe_float(item.get("volatility_60d_pct")) for item in selected if _safe_float(item.get("volatility_60d_pct")) is not None]

        coverage_pct = round(len(returns_3m) / max(1, len(selected)) * 100.0, 2)
        avg_3m = _round(_avg(returns_3m))
        avg_6m = _round(_avg(returns_6m))
        avg_12m = _round(_avg(returns_12m))
        cost = _safe_float(estimated_cost_drag_pct)
        net_3m = None if avg_3m is None or cost is None else _round(avg_3m - cost)
        net_6m = None if avg_6m is None or cost is None else _round(avg_6m - cost)
        net_12m = None if avg_12m is None or cost is None else _round(avg_12m - cost)
        stress_cost = _safe_float(stress_cost_drag_pct)
        stress_net_3m = None if avg_3m is None or stress_cost is None else _round(avg_3m - stress_cost)
        stress_net_6m = None if avg_6m is None or stress_cost is None else _round(avg_6m - stress_cost)
        stress_net_12m = None if avg_12m is None or stress_cost is None else _round(avg_12m - stress_cost)
        win_rate_3m = _round(sum(1 for value in returns_3m if value is not None and value > 0.0) / len(returns_3m) * 100.0) if returns_3m else None
        avg_drawdown = _round(_avg(drawdowns))
        avg_volatility = _round(_avg(volatilities))
        profit_quality_score = LongTermResearchService._profit_quality_score(
            net_return_6m_pct=net_6m,
            net_return_12m_pct=net_12m,
            win_rate_3m_pct=win_rate_3m,
            avg_max_drawdown_6m_pct=avg_drawdown,
            avg_volatility_60d_pct=avg_volatility,
        )

        warnings: list[str] = []
        if coverage_pct < 80.0:
            warnings.append("low_diagnostic_coverage")
        if cost is None:
            warnings.append("cost_baseline_missing")
        if net_3m is not None and net_3m < 0.0:
            warnings.append("negative_3m_after_cost")
        if net_6m is not None and net_6m < 0.0:
            warnings.append("negative_6m_after_cost")
        if net_12m is not None and net_12m < 0.0:
            warnings.append("negative_12m_after_cost")
        if stress_net_3m is not None and stress_net_3m < 0.0:
            warnings.append("cost_stress_3m_negative")
        if stress_net_6m is not None and stress_net_6m < 0.0:
            warnings.append("cost_stress_6m_negative")
        if stress_net_12m is not None and stress_net_12m < 0.0:
            warnings.append("cost_stress_12m_negative")
        if win_rate_3m is not None and win_rate_3m < 50.0:
            warnings.append("low_3m_win_rate")
        if profit_quality_score is not None and profit_quality_score < 55.0:
            warnings.append("low_profit_quality_score")
        if avg_drawdown is not None and avg_drawdown <= -18.0:
            warnings.append("high_avg_drawdown")
        if avg_volatility is not None and avg_volatility >= 45.0:
            warnings.append("high_avg_volatility")

        if coverage_pct < 80.0:
            status = "needs_data"
        elif "high_avg_drawdown" in warnings or "high_avg_volatility" in warnings:
            status = "risk_review"
        elif (
            "negative_3m_after_cost" in warnings
            or "negative_6m_after_cost" in warnings
            or "cost_stress_3m_negative" in warnings
            or "cost_stress_6m_negative" in warnings
            or "cost_stress_12m_negative" in warnings
            or "low_3m_win_rate" in warnings
        ):
            status = "weak_watch"
        elif (
            net_3m is not None
            and net_6m is not None
            and net_12m is not None
            and stress_net_3m is not None
            and stress_net_6m is not None
            and stress_net_12m is not None
            and net_3m > 0.0
            and net_6m > 0.0
            and net_12m > 0.0
            and stress_net_3m > 0.0
            and stress_net_6m > 0.0
            and stress_net_12m > 0.0
            and (win_rate_3m or 0.0) >= 60.0
            and (profit_quality_score or 0.0) >= 60.0
        ):
            status = "positive_watch"
        else:
            status = "neutral_watch"

        return {
            "status": status,
            "coverage_pct": coverage_pct,
            "profit_quality_score": profit_quality_score,
            "avg_return_3m_pct": avg_3m,
            "avg_return_6m_pct": avg_6m,
            "avg_return_12m_pct": avg_12m,
            "net_return_3m_after_cost_pct": net_3m,
            "net_return_6m_after_cost_pct": net_6m,
            "net_return_12m_after_cost_pct": net_12m,
            "stress_net_return_3m_after_cost_pct": stress_net_3m,
            "stress_net_return_6m_after_cost_pct": stress_net_6m,
            "stress_net_return_12m_after_cost_pct": stress_net_12m,
            "win_rate_3m_pct": win_rate_3m,
            "avg_max_drawdown_6m_pct": avg_drawdown,
            "avg_volatility_60d_pct": avg_volatility,
            "warnings": warnings,
        }

    @staticmethod
    def _profit_quality_score(
        *,
        net_return_6m_pct: float | None,
        net_return_12m_pct: float | None,
        win_rate_3m_pct: float | None,
        avg_max_drawdown_6m_pct: float | None,
        avg_volatility_60d_pct: float | None,
    ) -> float | None:
        components = [
            net_return_6m_pct,
            net_return_12m_pct,
            win_rate_3m_pct,
            avg_max_drawdown_6m_pct,
            avg_volatility_60d_pct,
        ]
        if all(value is None for value in components):
            return None
        score = 50.0
        if net_return_6m_pct is not None:
            score += max(-20.0, min(30.0, float(net_return_6m_pct))) * 0.7
        if net_return_12m_pct is not None:
            score += max(-30.0, min(80.0, float(net_return_12m_pct))) * 0.22
        if win_rate_3m_pct is not None:
            score += (float(win_rate_3m_pct) - 50.0) * 0.18
        if avg_max_drawdown_6m_pct is not None:
            score += max(-35.0, min(0.0, float(avg_max_drawdown_6m_pct))) * 0.65
        if avg_volatility_60d_pct is not None:
            score -= max(0.0, float(avg_volatility_60d_pct) - 25.0) * 0.22
        return _round(_clamp(score), 1)

    @staticmethod
    def _scenario_allocation(candidate: dict[str, Any], paper_weight_pct: float) -> dict[str, Any]:
        return {
            "strategy_scope": STRATEGY_SCOPE,
            "order_enabled": False,
            "autotrade_eligible": False,
            "rank": int(_safe_float(candidate.get("rank")) or 0),
            "code": candidate.get("code"),
            "name": candidate.get("name") or candidate.get("code") or "",
            "sector": candidate.get("sector") or "UNSET",
            "review_bucket": candidate.get("review_bucket") or "",
            "longterm_score": _round(candidate.get("longterm_score")) or 0.0,
            "paper_weight_pct": _round(paper_weight_pct) or 0.0,
            "target_weight_pct": _round(paper_weight_pct) or 0.0,
            "risk_flags": [str(flag) for flag in candidate.get("risk_flags") or []],
            "scenario_risk_tier": candidate.get("scenario_risk_tier") or "clear",
            "scenario_hard_risk_flags": list(candidate.get("scenario_hard_risk_flags") or []),
            "scenario_soft_risk_flags": list(candidate.get("scenario_soft_risk_flags") or []),
            "data_quality": str(candidate.get("data_quality") or ""),
            "industry_state": candidate.get("industry_state"),
            "industry_state_label": candidate.get("industry_state_label"),
            "stock_state": candidate.get("stock_state"),
            "stock_state_label": candidate.get("stock_state_label"),
            "trade_decision": candidate.get("trade_decision"),
            "trade_decision_label": candidate.get("trade_decision_label"),
            "trade_weight_multiplier": _round(
                candidate.get("scenario_trade_weight_multiplier")
                if candidate.get("scenario_trade_weight_multiplier") is not None
                else candidate.get("trade_weight_multiplier")
            ) or 0.0,
            "portfolio_score_action": candidate.get("portfolio_score_action"),
        }

    def _daily_metrics(self, code: str) -> dict[str, Any]:
        path = self.daily_cache_dir / f"{_normalize_code(code)}.pkl"
        if not path.is_file():
            return {"available": False, "reason": "daily_cache_missing"}
        try:
            with path.open("rb") as f:
                frame = pickle.load(f)
        except (OSError, pickle.PickleError, EOFError, AttributeError, ImportError, ValueError):
            return {"available": False, "reason": "daily_cache_unreadable"}
        if not hasattr(frame, "copy") or not hasattr(frame, "columns"):
            return {"available": False, "reason": "daily_cache_not_dataframe"}

        df = frame.copy()
        date_col = self._first_column(df, ["date", "일자"])
        close_col = self._first_column(df, ["close", "종가", "현재가"])
        volume_col = self._first_column(df, ["volume", "거래량"])
        value_col = self._first_column(df, ["trading_value", "거래대금"])
        if close_col is None:
            return {"available": False, "reason": "daily_cache_close_missing"}

        if date_col is not None:
            df = df.sort_values(by=date_col, ascending=True)
        closes = [abs(float(v)) for v in df[close_col].map(_safe_float).dropna().tolist()]
        if len(closes) < 2:
            return {"available": False, "reason": "daily_cache_too_short"}

        current = closes[-1]
        price_as_of_date = None
        if date_col is not None:
            for raw_date, raw_close in reversed(
                list(zip(df[date_col].tolist(), df[close_col].tolist()))
            ):
                close_value = _safe_float(raw_close)
                if close_value is None:
                    continue
                parsed_date = _coerce_datetime(raw_date)
                if parsed_date is not None:
                    price_as_of_date = parsed_date.date().isoformat()
                break

        def pct_change(days: int) -> float | None:
            if len(closes) <= days or closes[-days - 1] == 0:
                return None
            return (current / closes[-days - 1] - 1.0) * 100.0

        ma120 = _avg(closes[-120:]) if len(closes) >= 120 else None
        ma200 = _avg(closes[-200:]) if len(closes) >= 200 else None
        max_drawdown_6m = _max_drawdown_pct(closes[-126:])
        volatility_60d = _volatility_pct(closes, 60)
        trend_consistency = _trend_consistency_score(closes, 60)
        avg_volume_20 = None
        if volume_col is not None:
            volumes = [abs(float(v)) for v in df[volume_col].map(_safe_float).dropna().tolist()]
            avg_volume_20 = _avg(volumes[-20:])
        avg_value_20 = None
        if value_col is not None:
            values = [abs(float(v)) for v in df[value_col].map(_safe_float).dropna().tolist()]
            avg_value_20 = _avg(values[-20:])

        return {
            "available": True,
            "close": _round(current, 4),
            "price_as_of_date": price_as_of_date,
            **self._entry_price_provenance(df, date_col, close_col, price_as_of_date),
            "history_bar_count": len(closes),
            "horizon_availability": {
                "5d": len(closes) > 5,
                "1m": len(closes) > 21,
                "3m": len(closes) > 63,
                "6m": len(closes) > 126,
                "12m": len(closes) > 252,
            },
            "return_5d_pct": _round(pct_change(5)),
            "return_1m_pct": _round(pct_change(21)),
            "return_3m_pct": _round(pct_change(63)),
            "return_6m_pct": _round(pct_change(126)),
            "return_12m_pct": _round(pct_change(252)),
            "ma120": _round(ma120, 4),
            "ma200": _round(ma200, 4),
            "above_ma120": bool(ma120 is not None and current >= ma120),
            "above_ma200": bool(ma200 is not None and current >= ma200),
            "volatility_60d_pct": _round(volatility_60d),
            "max_drawdown_6m_pct": _round(max_drawdown_6m),
            "trend_consistency_score": _round(trend_consistency),
            "avg_volume_20": _round(avg_volume_20, 0),
            "avg_trading_value_20": _round(avg_value_20, 0),
        }

    @staticmethod
    def _entry_price_provenance(frame: Any, date_col: str | None,
                                close_col: str, anchor_date: str | None) -> dict[str, Any]:
        """Copy provenance from the original daily fetch, never infer adjustment."""
        missing = {"price_basis": None, "source_close": None,
                   "price_basis_reason": "price_adjustment_basis_unverified"}
        attrs = dict(getattr(frame, "attrs", {}) or {})
        if date_col is None or attrs.get("price_basis") != ADJUSTED_DAILY_BASIS:
            return missing
        dates = [session_date(value) for value in frame[date_col].tolist()]
        first = session_date(attrs.get("basis_verified_from"))
        last = session_date(attrs.get("basis_verified_through"))
        if (not dates or any(not value for value in dates)
                or len(dates) != len(set(dates)) or dates != sorted(dates)
                or dates[-1] != anchor_date or not first or not last
                or not first <= dates[-1] <= last):
            return {**missing, "price_basis_reason": "adjustment_anchor_unverified"}
        anchor = positive(frame[close_col].tolist()[-1])
        if anchor is None:
            return {**missing, "price_basis_reason": "source_close_invalid"}
        if "price_basis" in frame.columns and frame["price_basis"].tolist()[-1] != ADJUSTED_DAILY_BASIS:
            return {**missing, "price_basis_reason": "price_adjustment_basis_mismatch"}
        return {"price_basis": ADJUSTED_DAILY_BASIS, "source_close": anchor,
                "basis_verified_from": first, "basis_verified_through": last,
                "price_basis_reason": "original_daily_fetch_verified"}

    @staticmethod
    def _first_column(frame: Any, names: list[str]) -> str | None:
        columns = {str(column).lower(): str(column) for column in frame.columns}
        for name in names:
            if name.lower() in columns:
                return columns[name.lower()]
        return None

    def _build_sectors(
        self,
        rows: list[RecommendationRowData],
        metrics_by_code: dict[str, dict[str, Any]],
        evidence: list[dict[str, Any]],
        classification_by_code: dict[str, dict[str, Any]],
    ) -> list[dict[str, Any]]:
        grouped: dict[str, list[RecommendationRowData]] = {}
        for row in rows:
            sector = classification_by_code[_normalize_code(row.code)]["sector"]
            # Missing classifications share a display bucket, not a peer group.
            # Unrelated companies must not create an industry BUY/SELL signal.
            if _is_unclassified_sector(sector):
                continue
            grouped.setdefault(sector, []).append(row)

        results: list[dict[str, Any]] = []
        for sector, sector_rows in grouped.items():
            row_count = len(sector_rows)
            metrics = [metrics_by_code.get(row.code, {}) for row in sector_rows]
            rs_score = _avg([_safe_float(row.rs_score) for row in sector_rows]) or 0.0
            return_5d = _avg([_safe_float(item.get("return_5d_pct")) for item in metrics])
            return_1m = _avg([_safe_float(item.get("return_1m_pct")) for item in metrics])
            return_3m = _avg([_safe_float(item.get("return_3m_pct")) for item in metrics])
            return_6m = _avg([_safe_float(item.get("return_6m_pct")) for item in metrics])
            return_12m = _avg([_safe_float(item.get("return_12m_pct")) for item in metrics])
            available_metrics = [item for item in metrics if item.get("available")]
            if available_metrics:
                positive_count = sum(1 for item in available_metrics if (_safe_float(item.get("return_3m_pct")) or 0.0) > 0.0)
                long_ma_count = sum(1 for item in available_metrics if item.get("above_ma120"))
                breadth_positive = positive_count / len(available_metrics) * 100.0
                long_ma_above = long_ma_count / len(available_metrics) * 100.0
            else:
                positive_count = sum(1 for row in sector_rows if (_safe_float(row.gap20) or 0.0) > 0.0)
                long_ma_count = sum(1 for row in sector_rows if (_safe_float(row.gap60) or 0.0) > 0.0)
                breadth_positive = positive_count / row_count * 100.0 if row_count else 0.0
                long_ma_above = long_ma_count / row_count * 100.0 if row_count else 0.0

            return_scores = [_score_from_return(value) for value in [return_3m, return_6m, return_12m]]
            return_score = _avg(return_scores)
            if return_score is None:
                gap_proxy = _avg([_safe_float(row.gap20) for row in sector_rows] + [_safe_float(row.gap60) for row in sector_rows])
                return_score = _clamp(50.0 + float(gap_proxy or 0.0))
            legacy_momentum_score = _clamp((rs_score * 0.42) + (return_score * 0.34) + (breadth_positive * 0.14) + (long_ma_above * 0.10))
            turnaround_score = self._industry_turnaround_score(
                return_3m=return_3m,
                return_6m=return_6m,
                return_12m=return_12m,
                breadth_positive=breadth_positive,
                long_ma_above=long_ma_above,
                rs_score=rs_score,
            )
            persistence_score = self._industry_persistence_score(return_3m, return_6m, return_12m)
            industry_state = classify_industry_state(
                return_5d=return_5d,
                return_1m=return_1m,
                return_3m=return_3m,
                return_6m=return_6m,
                return_12m=return_12m,
                persistence_score=persistence_score,
                turnaround_score=turnaround_score,
                leader_ratio=breadth_positive,
                leader_count=positive_count,
            )
            classifications = [
                classification_by_code.get(_normalize_code(row.code), {})
                for row in sector_rows
            ]
            classified_count = sum(1 for item in classifications if item.get("is_classified"))
            classification_source_counts = Counter(str(item.get("source") or "unknown") for item in classifications)
            matched_evidence_by_id: dict[str, dict[str, Any]] = {}
            anonymous_evidence_items: list[dict[str, Any]] = []
            for row in sector_rows:
                classification = classification_by_code.get(_normalize_code(row.code), {})
                research_sector = str(classification.get("sector") or row.group_key or "UNSET").strip() or "UNSET"
                for item in self._matching_evidence_items(
                    row,
                    evidence,
                    sector=research_sector,
                    classification=classification,
                ):
                    evidence_id = str(item.get("evidence_id") or "").strip()
                    if evidence_id:
                        matched_evidence_by_id.setdefault(evidence_id, item)
                    elif item not in anonymous_evidence_items:
                        anonymous_evidence_items.append(item)
            matched_evidence = list(matched_evidence_by_id.values()) + anonymous_evidence_items
            official_events = [item for item in matched_evidence if self._is_scoreable_official_event(item)]
            news_watch = [item for item in matched_evidence if not item["score_eligible"]]
            top_rows = sorted(sector_rows, key=lambda row: _safe_float(row.rs_score) or 0.0, reverse=True)[:3]
            results.append(
                {
                    "sector": sector,
                    "member_count": row_count,
                    "sector_rotation_score": round(turnaround_score, 2),
                    "industry_turnaround_score": round(turnaround_score, 2),
                    "legacy_momentum_score": round(legacy_momentum_score, 2),
                    "cycle_phase": industry_state,
                    "industry_state": industry_state,
                    "industry_state_label": industry_state_label(industry_state),
                    "persistence_3m_score": persistence_score,
                    "rs_score": _round(rs_score),
                    "return_5d_pct": _round(return_5d),
                    "return_1m_pct": _round(return_1m),
                    "return_3m_pct": _round(return_3m),
                    "return_6m_pct": _round(return_6m),
                    "return_12m_pct": _round(return_12m),
                    "breadth_positive_pct": _round(breadth_positive),
                    "long_ma_above_pct": _round(long_ma_above),
                    "official_event_count": len(official_events),
                    "news_watch_count": len(news_watch),
                    "classification_coverage_pct": round(classified_count / row_count * 100.0, 2) if row_count else 0.0,
                    "classification_source_counts": dict(classification_source_counts),
                    "top_codes": [{"code": row.code, "name": row.name} for row in top_rows],
                    "data_quality": "daily_cache" if available_metrics else "scan_snapshot_proxy",
                }
            )
        results.sort(key=lambda item: item["sector_rotation_score"], reverse=True)
        return results

    def _build_candidates(
        self,
        rows: list[RecommendationRowData],
        metrics_by_code: dict[str, dict[str, Any]],
        sector_lookup: dict[str, dict[str, Any]],
        evidence: list[dict[str, Any]],
        classification_by_code: dict[str, dict[str, Any]],
    ) -> list[dict[str, Any]]:
        candidates: list[dict[str, Any]] = []
        for row in rows:
            classification = classification_by_code.get(_normalize_code(row.code), {})
            group_key = str(classification.get("sector") or "other")
            research_sector = group_key
            metrics = metrics_by_code.get(row.code, {})
            sector_metrics = sector_lookup.get(group_key, {})
            sector_score = float(sector_metrics.get("sector_rotation_score") or 0.0)
            trend_score = self._stock_trend_score(row, metrics)
            recovery_score = self._stock_recovery_score(row, metrics)
            liquidity_score = self._liquidity_risk_score(row, metrics)
            anomaly_risk_penalty = _clamp(
                _safe_float(getattr(row, "anomaly_risk_penalty", 0.0)) or 0.0,
                0.0,
                10.0,
            )
            official_event_score = self._official_event_score(row, evidence, sector=research_sector, classification=classification)
            classification_quality_score = self._classification_quality_score(classification)
            industry_state = str(sector_metrics.get("industry_state") or sector_metrics.get("cycle_phase") or "").strip().lower() or "mixed"
            stock_state = classify_stock_state(
                industry_state=industry_state,
                return_5d=_safe_float(metrics.get("return_5d_pct")),
                return_1m=_safe_float(metrics.get("return_1m_pct")),
                return_3m=_safe_float(metrics.get("return_3m_pct")),
                above_ma120=metrics.get("above_ma120"),
                max_drawdown_6m_pct=_safe_float(metrics.get("max_drawdown_6m_pct")),
                volatility_60d_pct=_safe_float(metrics.get("volatility_60d_pct")),
                industry_return_5d=_safe_float(sector_metrics.get("return_5d_pct")),
                industry_return_1m=_safe_float(sector_metrics.get("return_1m_pct")),
                industry_return_3m=_safe_float(sector_metrics.get("return_3m_pct")),
            )
            trade_decision = classify_trade_decision(
                industry_state=industry_state,
                stock_state=stock_state,
            )
            trade_weight_multiplier = trade_decision_weight_multiplier(trade_decision)
            longterm_score_raw = compute_longterm_score(
                industry_turnaround_score=sector_score,
                stock_recovery_score=recovery_score,
                liquidity_risk_score=liquidity_score,
                anomaly_risk_penalty=anomaly_risk_penalty,
                profile=self.score_profile,
            )
            score_profile_weights = self.score_profile.percentage_weights()
            matching_evidence = self._matching_evidence_items(row, evidence, sector=research_sector, classification=classification)
            candidate_industry = str(classification.get("industry") or "").strip()
            candidate_sub_industry = str(classification.get("sub_industry") or "").strip()
            candidate_themes = {str(item).strip() for item in classification.get("theme_tags") or [] if str(item).strip()}
            code = _normalize_code(row.code)
            score_state_evidence_matches = []
            for item in matching_evidence:
                match_weight, match_tier = self._candidate_official_event_match_details(
                    item,
                    code=code,
                    sector=research_sector,
                    candidate_industry=candidate_industry,
                    candidate_sub_industry=candidate_sub_industry,
                    candidate_themes=candidate_themes,
                )
                if match_weight > 0:
                    score_state_evidence_matches.append((item, match_weight, match_tier))
            evidence_match_details = {id(item): (match_weight, match_tier) for item, match_weight, match_tier in score_state_evidence_matches}
            score_state_evidence = [item for item, _, _ in score_state_evidence_matches]
            linked_themes = sorted(
                {
                    str(item).strip()
                    for item in list(classification.get("theme_tags") or [])
                    + [theme for evidence_item in matching_evidence for theme in evidence_item.get("affected_themes") or []]
                    if str(item).strip()
                }
            )
            official_evidence_count = sum(1 for item in score_state_evidence if item.get("score_input_ready"))
            watch_evidence_count = sum(1 for item in matching_evidence if not item.get("score_input_ready"))
            official_evidence_tier = "none"
            if score_state_evidence_matches:
                official_evidence_tier = max(
                    score_state_evidence_matches,
                    key=lambda item: (self._evidence_match_tier_priority(item[2]), item[1]),
                )[2]
            matched_source_classes = sorted({str(item.get("source_class") or "").strip() for item in matching_evidence if str(item.get("source_class") or "").strip()})
            matched_mapping_tiers = sorted(
                {str(item.get("mapping_tier") or "").strip() for item in matching_evidence if str(item.get("mapping_tier") or "").strip()},
                key=self._mapping_tier_priority,
                reverse=True,
            )
            official_mapping_tier = "none"
            if score_state_evidence_matches:
                official_mapping_tier = max(
                    score_state_evidence_matches,
                    key=lambda item: self._mapping_tier_priority(str(item[0].get("mapping_tier") or "")),
                )[0].get("mapping_tier") or "none"
            theme_types = sorted({str(item.get("theme_type") or "none") for item in matching_evidence if str(item.get("theme_type") or "").strip()})
            watch_context = self._watch_context(row, evidence, sector=research_sector, classification=classification)
            risk_flags = self._risk_flags(row, metrics, classification=classification)
            for anomaly_flag in list(getattr(row, "anomaly_risk_flags", []) or []):
                normalized_flag = str(anomaly_flag or "").strip()
                if normalized_flag and normalized_flag not in risk_flags:
                    risk_flags.append(normalized_flag)
            review_bucket, review_bucket_reason = self._review_bucket(longterm_score_raw, risk_flags)
            portfolio_score_action = self._portfolio_score_action(
                longterm_score_raw
            )
            score_blockers = [
                flag
                for flag in risk_flags
                if flag
                in {
                    "daily_cache_missing",
                    "industry_classification_missing",
                    "insufficient_12m_history",
                    "low_classification_confidence",
                    "sub_industry_missing",
                    "value_chain_missing",
                    "manual_review_required",
                }
            ]
            score_blocked = review_bucket == "data_check"
            longterm_score = min(longterm_score_raw, DATA_CHECK_SCORE_CAP) if score_blocked else longterm_score_raw
            if "low_classification_confidence" in score_blockers:
                score_block_reason = "classification_confidence_block"
            elif "sub_industry_missing" in score_blockers:
                score_block_reason = "manual_review_block"
            elif score_blocked:
                score_block_reason = "data_readiness_block"
            else:
                score_block_reason = ""
            theme_score_context = {
                "score_input_ready": official_evidence_count,
                "official_but_not_ready": sum(1 for item in score_state_evidence if item.get("score_eligible") and not item.get("score_input_ready")),
                "watch_only": sum(1 for item in matching_evidence if not item.get("score_eligible")),
                "direct_beneficiary": sum(1 for item in matching_evidence if str(item.get("mapping_tier") or "") == "direct_beneficiary"),
                "value_chain_beneficiary": sum(1 for item in matching_evidence if str(item.get("mapping_tier") or "") == "value_chain_beneficiary"),
                "reference_only": sum(1 for item in matching_evidence if str(item.get("mapping_tier") or "") == "reference_only"),
            }
            score_state = self._candidate_score_state(
                score_blocked=score_blocked,
                review_bucket=review_bucket,
                theme_score_context=theme_score_context,
                official_evidence_count=official_evidence_count,
            )
            issue_heat_metrics = self._candidate_issue_heat_metrics(
                matching_evidence=matching_evidence,
                evidence_match_details=evidence_match_details,
            )
            candidates.append(
                {
                    "strategy_scope": STRATEGY_SCOPE,
                    "research_only": True,
                    "paper_only": True,
                    "order_enabled": False,
                    "autotrade_eligible": False,
                    "live_trading_approved": False,
                    "rank_eligible": not score_blocked,
                    "score_blocked": score_blocked,
                    "score_block_reason": score_block_reason,
                    "score_entry_blockers": score_blockers,
                    "rank": 0,
                    "code": row.code,
                    "name": row.name,
                    "group_key": group_key,
                    "sector": group_key,
                    "industry": str(classification.get("industry") or group_key),
                    "sub_industry": str(classification.get("sub_industry") or ""),
                    "value_chain": str(classification.get("value_chain") or ""),
                    "score_state": score_state,
                    "linked_themes": linked_themes,
                    "theme_types": theme_types,
                    "matched_source_classes": matched_source_classes,
                    "matched_mapping_tiers": matched_mapping_tiers,
                    "theme_score_context": theme_score_context,
                    "official_evidence_count": official_evidence_count,
                    "official_evidence_tier": official_evidence_tier,
                    "official_mapping_tier": str(official_mapping_tier or "none"),
                    "watch_evidence_count": watch_evidence_count,
                    "issue_heat_score": issue_heat_metrics["issue_heat_score"],
                    "recent_issue_count_7d": issue_heat_metrics["recent_issue_count_7d"],
                    "official_issue_count_30d": issue_heat_metrics["official_issue_count_30d"],
                    "independent_source_count_7d": issue_heat_metrics["independent_source_count_7d"],
                    "longterm_score": round(longterm_score, 2),
                    "sector_rotation_score": round(sector_score, 2),
                    "industry_turnaround_score": round(sector_score, 2),
                    "stock_trend_score": round(trend_score, 2),
                    "stock_recovery_score": round(recovery_score, 2),
                    "liquidity_risk_score": round(liquidity_score, 2),
                    "short_sale_risk_score": _round(getattr(row, "short_sale_risk_score", 0.0)) or 0.0,
                    "loan_risk_score": _round(getattr(row, "loan_risk_score", 0.0)) or 0.0,
                    "anomaly_risk_score": _round(getattr(row, "anomaly_risk_score", None)),
                    "anomaly_risk_coverage_ratio": _round(getattr(row, "anomaly_risk_coverage_ratio", None), 4),
                    "anomaly_risk_confidence": getattr(row, "anomaly_risk_confidence", None),
                    "anomaly_risk_penalty": round(anomaly_risk_penalty, 2),
                    "anomaly_risk_flags": list(getattr(row, "anomaly_risk_flags", []) or []),
                    "short_trade_ratio": _round(getattr(row, "short_trade_ratio", None)),
                    "short_trade_ratio_5d": _round(getattr(row, "short_trade_ratio_5d", None)),
                    "short_trade_ratio_20d": _round(getattr(row, "short_trade_ratio_20d", None)),
                    "short_trade_qty": getattr(row, "short_trade_qty", None),
                    "short_trade_qty_5d": getattr(row, "short_trade_qty_5d", None),
                    "short_trade_qty_20d": getattr(row, "short_trade_qty_20d", None),
                    "short_trade_value_krw": _round(getattr(row, "short_trade_value_krw", None), 0),
                    "short_trade_value_ratio": _round(getattr(row, "short_trade_value_ratio", None)),
                    "short_trade_value_40d_avg_krw": _round(getattr(row, "short_trade_value_40d_avg_krw", None), 0),
                    "short_trade_value_40d_multiple": _round(getattr(row, "short_trade_value_40d_multiple", None)),
                    "short_avg_price_krw": _round(getattr(row, "short_avg_price_krw", None), 0),
                    "net_short_balance_ratio": _round(getattr(row, "net_short_balance_ratio", None), 4),
                    "net_short_balance_change_5d_pct": _round(getattr(row, "net_short_balance_change_5d_pct", None)),
                    "net_short_as_of_date": getattr(row, "net_short_as_of_date", None),
                    "loan_balance": getattr(row, "loan_balance", None),
                    "loan_change_5d_pct": _round(getattr(row, "loan_change_5d_pct", None)),
                    "short_component_status": getattr(row, "short_component_status", None),
                    "net_short_component_status": getattr(row, "net_short_component_status", None),
                    "loan_component_status": getattr(row, "loan_component_status", None),
                    "anomaly_as_of_date": getattr(row, "anomaly_as_of_date", None),
                    "anomaly_risk_scoring_version": getattr(row, "anomaly_risk_scoring_version", None),
                    "official_event_score": round(official_event_score, 2),
                    "classification_quality_score": round(classification_quality_score, 2),
                    "industry_state": industry_state,
                    "industry_state_label": industry_state_label(industry_state),
                    "stock_state": stock_state,
                    "stock_state_label": stock_state_label(stock_state),
                    "trade_decision": trade_decision,
                    "trade_decision_label": trade_decision_label(trade_decision),
                    "trade_weight_multiplier": round(trade_weight_multiplier, 4),
                    "classification_confidence": _round(classification.get("confidence")),
                    "classification_review_reason": str(classification.get("review_reason") or ""),
                    "cycle_phase": industry_state,
                    "feature_as_of_date": metrics.get("price_as_of_date"),
                    "price_as_of_date": metrics.get("price_as_of_date"),
                    "industry_return_3m": sector_metrics.get("return_3m_pct"),
                    "industry_return_6m": sector_metrics.get("return_6m_pct"),
                    "industry_return_12m": sector_metrics.get("return_12m_pct"),
                    "industry_breadth_positive": sector_metrics.get(
                        "breadth_positive_pct"
                    ),
                    "industry_long_ma_above": sector_metrics.get(
                        "long_ma_above_pct"
                    ),
                    "industry_rs_score": sector_metrics.get("rs_score"),
                    "stock_return_3m": metrics.get("return_3m_pct"),
                    "stock_return_6m": metrics.get("return_6m_pct"),
                    "stock_return_12m": metrics.get("return_12m_pct"),
                    "stock_rs_score": _round(row.rs_score),
                    "has_average_trading_value": bool(
                        (_safe_float(metrics.get("avg_trading_value_20")) or 0.0)
                        > 0.0
                    ),
                    "return_5d_pct": metrics.get("return_5d_pct"),
                    "return_1m_pct": metrics.get("return_1m_pct"),
                    "return_3m_pct": metrics.get("return_3m_pct"),
                    "return_6m_pct": metrics.get("return_6m_pct"),
                    "return_12m_pct": metrics.get("return_12m_pct"),
                    "history_bar_count": metrics.get("history_bar_count"),
                    "horizon_availability": metrics.get("horizon_availability") or {},
                    "close": metrics.get("close"),
                    "source_close": metrics.get("source_close"),
                    "price_basis": metrics.get("price_basis"),
                    "basis_verified_from": metrics.get("basis_verified_from"),
                    "basis_verified_through": metrics.get("basis_verified_through"),
                    "price_basis_reason": metrics.get("price_basis_reason"),
                    "above_ma120": metrics.get("above_ma120"),
                    "classification": classification,
                    "rs_score": _round(row.rs_score),
                    "gap20": _round(row.gap20),
                    "gap60": _round(row.gap60),
                    "atr": _round(row.atr),
                    "atr_definition": getattr(row, "atr_definition", None),
                    "vol_ratio": _round(row.vol_ratio),
                    "avg_volume_20": metrics.get("avg_volume_20"),
                    "avg_trading_value_20": metrics.get("avg_trading_value_20"),
                    "volatility_60d_pct": metrics.get("volatility_60d_pct"),
                    "max_drawdown_6m_pct": metrics.get("max_drawdown_6m_pct"),
                    "trend_consistency_score": metrics.get("trend_consistency_score"),
                    "review_bucket": review_bucket,
                    "review_bucket_reason": review_bucket_reason,
                    "portfolio_score_action": portfolio_score_action,
                    "risk_flags": risk_flags,
                    "watch_reason": watch_context["watch_reason"],
                    "research_note": watch_context["research_note"],
                    "score_breakdown": {
                        "primary_strategy": "industry_state_cycle",
                        **score_profile_weights,
                        "anomaly_risk_penalty": round(anomaly_risk_penalty, 2),
                        "anomaly_risk_mode": "shared_short_loan_overlay",
                        "official_event_weight": 0,
                        "classification_quality_weight": 0,
                        "sector_rotation_weight": score_profile_weights[
                            "industry_turnaround_weight"
                        ],
                        "stock_trend_weight": score_profile_weights[
                            "stock_recovery_weight"
                        ],
                    },
                    "data_quality": "daily_cache" if metrics.get("available") else "scan_snapshot_proxy",
                }
            )
        self._rerank_candidates(candidates)
        return candidates

    @staticmethod
    def _issue_heat_source_key(item: dict[str, Any]) -> str:
        source_domain = str(item.get("source_domain") or "").strip().lower()
        if source_domain:
            return source_domain
        source_url = str(item.get("source_url") or "").strip()
        parsed = urlparse(source_url)
        if parsed.netloc:
            return parsed.netloc.lower()
        return str(item.get("source_name") or item.get("source_tier") or "unknown").strip().lower()

    @staticmethod
    def _issue_heat_source_weight(item: dict[str, Any]) -> float:
        tier = normalize_source_tier(item.get("source_tier"), item.get("source_url"))
        if tier in {"official", "exchange", "disclosure", "government"}:
            return 1.0
        if tier == "semi_official":
            return 0.72
        if tier == "major_news":
            return 0.45
        return 0.25

    @staticmethod
    def _issue_heat_mapping_tier_weight(mapping_tier: str) -> float:
        return {
            "direct_beneficiary": 1.0,
            "value_chain_beneficiary": 0.72,
            "reference_only": 0.45,
        }.get(str(mapping_tier or "").strip(), 0.35)

    @staticmethod
    def _issue_heat_recency_weight(age_days: float) -> float:
        if age_days <= 1:
            return 1.0
        if age_days <= 3:
            return 0.9
        if age_days <= 7:
            return 0.78
        if age_days <= 14:
            return 0.62
        if age_days <= ISSUE_HEAT_MAX_AGE_DAYS:
            return 0.45
        return 0.0

    def _candidate_issue_heat_metrics(
        self,
        *,
        matching_evidence: list[dict[str, Any]],
        evidence_match_details: dict[int, tuple[float, str]],
    ) -> dict[str, Any]:
        raw_heat = 0.0
        recent_issue_count_7d = 0
        official_issue_count_30d = 0
        independent_sources_7d: set[str] = set()
        seen_source_counts: dict[str, int] = {}
        now = self.now_provider().astimezone(KST)
        for item in matching_evidence:
            published_at = _parse_datetime(str(item.get("published_at") or ""))
            if published_at is None:
                continue
            age_days = max(0.0, (now - published_at).total_seconds() / 86400.0)
            if age_days > ISSUE_HEAT_MAX_AGE_DAYS:
                continue
            source_key = self._issue_heat_source_key(item)
            if age_days <= 7:
                recent_issue_count_7d += 1
                independent_sources_7d.add(source_key)
            if bool(item.get("score_eligible")):
                official_issue_count_30d += 1
            match_weight, _ = evidence_match_details.get(id(item), (0.35, "fallback"))
            source_weight = self._issue_heat_source_weight(item)
            mapping_tier_weight = self._issue_heat_mapping_tier_weight(str(item.get("mapping_tier") or ""))
            recency_weight = self._issue_heat_recency_weight(age_days)
            prior_count = int(seen_source_counts.get(source_key) or 0)
            uniqueness_weight = 1.0 if prior_count == 0 else 0.35
            seen_source_counts[source_key] = prior_count + 1
            raw_heat += source_weight * match_weight * mapping_tier_weight * recency_weight * uniqueness_weight
        return {
            "issue_heat_score": round(_clamp(raw_heat * ISSUE_HEAT_SCALE), 2),
            "recent_issue_count_7d": recent_issue_count_7d,
            "official_issue_count_30d": official_issue_count_30d,
            "independent_source_count_7d": len(independent_sources_7d),
        }

    def _matching_evidence_items(
        self,
        row: RecommendationRowData,
        evidence: list[dict[str, Any]],
        *,
        sector: str,
        classification: dict[str, Any],
    ) -> list[dict[str, Any]]:
        code = _normalize_code(row.code)
        candidate_industry = str(classification.get("industry") or "").strip()
        candidate_sub_industry = str(classification.get("sub_industry") or "").strip()
        candidate_themes = {str(item).strip() for item in classification.get("theme_tags") or [] if str(item).strip()}
        matches: list[dict[str, Any]] = []
        for item in evidence:
            affected_codes = {_normalize_code(value) for value in item.get("affected_codes") or []}
            reference_codes = {_normalize_code(value) for value in item.get("reference_codes") or []}
            affected_industries = {str(value).strip() for value in item.get("affected_industries") or [] if str(value).strip()}
            affected_sub_industries = {str(value).strip() for value in item.get("affected_sub_industries") or [] if str(value).strip()}
            affected_themes = {str(value).strip() for value in item.get("affected_themes") or [] if str(value).strip()}
            affected_sector = str(item.get("affected_sector") or "").strip()
            if (
                (affected_codes and code in affected_codes)
                or (reference_codes and code in reference_codes)
                or (affected_themes and candidate_themes.intersection(affected_themes))
                or (affected_sub_industries and candidate_sub_industry in affected_sub_industries)
                or (affected_industries and candidate_industry in affected_industries)
                or (affected_sector and affected_sector == sector)
            ):
                matches.append(item)
        return matches

    @staticmethod
    def _candidate_bucket_priority(candidate: dict[str, Any]) -> int:
        bucket = str(candidate.get("review_bucket") or "")
        return {
            "core_review": 4,
            "watch_review": 3,
            "risk_review": 2,
            "low_priority": 1,
            "data_check": 0,
        }.get(bucket, 1)

    @staticmethod
    def _candidate_ordering_policy() -> dict[str, Any]:
        return {
            "basis": "review_bucket_priority_then_score_state_then_score",
            "label": "검토 구분 우선 -> 장투 점수",
            "priority": ["core_review", "watch_review", "risk_review", "low_priority", "data_check"],
            "score_state_priority": ["score_input_ready", "official_but_not_ready", "watch_only", "data_check"],
            "notes": [
                "표시 순서는 raw score보다 수동 검토 구분을 우선합니다.",
                "data_check 행은 차단 상태로 맨 아래에 유지합니다.",
            ],
        }

    @staticmethod
    def _candidate_score_state_priority(item: dict[str, Any]) -> int:
        score_state = str(item.get("score_state") or "watch_only")
        return {
            "score_input_ready": 3,
            "official_but_not_ready": 2,
            "watch_only": 1,
            "data_check": 0,
        }.get(score_state, 1)

    @staticmethod
    def _evidence_match_tier_priority(value: str | None) -> int:
        tier = str(value or "none")
        return {
            "code": 5,
            "reference_code": 4,
            "sub_industry": 3,
            "theme": 2,
            "industry": 1,
            "sector": 0,
            "none": 0,
        }.get(tier, 0)

    def _rerank_candidates(self, candidates: list[dict[str, Any]]) -> None:
        candidates.sort(
            key=lambda item: (
                bool(item.get("rank_eligible")),
                self._candidate_bucket_priority(item),
                self._candidate_score_state_priority(item),
                float(_safe_float(item.get("longterm_score")) or 0.0),
            ),
            reverse=True,
        )
        for rank, item in enumerate(candidates, 1):
            item["rank"] = rank

    @staticmethod
    def _cycle_phase(
        return_3m: float | None,
        return_6m: float | None,
        return_12m: float | None,
        *,
        return_1m: float | None = None,
        return_5d: float | None = None,
    ) -> str:
        if return_3m is None or return_6m is None or return_12m is None:
            return "data_insufficient"
        monthly_3m = return_3m / 3.0
        monthly_12m = return_12m / 12.0
        if return_12m >= 70.0 and return_3m >= 10.0:
            return "extended_momentum"
        if return_12m >= 20.0 and return_3m <= -8.0:
            return "rollover"
        if return_12m <= 18.0 and return_3m > 0.0 and return_6m <= 0.0:
            return "early_turn"
        if return_12m <= 18.0 and return_3m <= 0.0 and return_6m <= 0.0 and (return_1m or 0.0) > 0.0 and (return_5d or 0.0) > 0.0:
            return "early_turn"
        if return_12m <= 18.0 and return_6m > 0.0 and return_3m > 0.0:
            return "confirmed_recovery"
        if return_6m > 10.0 and return_3m > 0.0 and monthly_3m >= monthly_12m:
            return "confirmed_recovery"
        if return_12m < -20.0 and return_3m <= 0.0:
            return "laggard"
        return "neutral"

    @staticmethod
    def _industry_persistence_score(return_3m: float | None, return_6m: float | None, return_12m: float | None) -> int | None:
        if return_3m is None and return_6m is None and return_12m is None:
            return None
        score = 0
        if return_3m is not None and return_3m > 0.0:
            score += 1
        if return_6m is not None and return_6m > 0.0:
            score += 1
        if return_3m is not None and return_12m is not None and return_3m > return_12m:
            score += 1
        return score

    @classmethod
    def _industry_trend_phase(
        cls,
        *,
        return_3m: float | None,
        return_6m: float | None,
        return_12m: float | None,
        return_1m: float | None = None,
        return_5d: float | None = None,
        persistence_score: int | float | None = None,
        industry_turnaround_score: float | None = None,
        leader_ratio: float | None = None,
        leader_count: int | float | None = None,
    ) -> str:
        if return_3m is None and return_6m is None and return_12m is None:
            return "data_insufficient"

        r5 = return_5d
        r1 = return_1m
        r3 = return_3m
        r6 = return_6m
        r12 = return_12m
        persistence = persistence_score
        has_leader_confirmation = (leader_count or 0.0) >= 3.0 or (leader_ratio or 0.0) >= 20.0
        has_turnaround_confirmation = (industry_turnaround_score or 0.0) >= 40.0
        has_recovery_confirmation = (persistence or 0.0) >= 1.0 or has_leader_confirmation
        has_early_confirmation = has_turnaround_confirmation or has_leader_confirmation

        if (r3 or -1.0) > 0.0 and (r6 or -1.0) > 0.0 and (r12 or -1.0) > 0.0 and (persistence or 0.0) >= 2.0 and has_leader_confirmation:
            return "extended_momentum"
        if (r3 or -1.0) > 0.0 and (r6 or 0.0) <= 0.0 and (r12 or 0.0) <= 0.0 and has_early_confirmation:
            return "early_turn"
        if (r3 or 0.0) <= 0.0 and (r6 or 0.0) <= 0.0 and (r12 or 0.0) <= 18.0 and (r1 or 0.0) > 0.0 and (r5 or 0.0) > 0.0 and has_early_confirmation:
            return "early_turn"
        if (r3 or 0.0) < 0.0 and (r6 or -1.0) > 0.0 and (r12 or -1.0) > 0.0:
            return "rollover"
        if (r3 or 1.0) < 0.0 and (r6 or 1.0) < 0.0 and (r12 or 1.0) < 0.0:
            return "laggard"
        if (r3 or -1.0) > 0.0 and (r6 or -1.0) > 0.0 and ((r12 or 0.0) <= 0.0 or has_recovery_confirmation):
            return "confirmed_recovery"
        return "neutral"

    def _industry_turnaround_score(
        self,
        *,
        return_3m: float | None,
        return_6m: float | None,
        return_12m: float | None,
        breadth_positive: float,
        long_ma_above: float,
        rs_score: float,
    ) -> float:
        return compute_industry_turnaround_score(
            return_3m=return_3m,
            return_6m=return_6m,
            return_12m=return_12m,
            breadth_positive=breadth_positive,
            long_ma_above=long_ma_above,
            rs_score=rs_score,
            profile=self.score_profile.industry,
        )

    @staticmethod
    def _classification_quality_score(classification: dict[str, Any]) -> float:
        if not classification or not classification.get("is_classified"):
            return 0.0
        confidence = _safe_float(classification.get("confidence"))
        if confidence is None:
            return 65.0
        if confidence <= 1.0:
            return _clamp(confidence * 100.0)
        return _clamp(confidence)

    def _stock_recovery_score(self, row: RecommendationRowData, metrics: dict[str, Any]) -> float:
        return_3m = _safe_float(metrics.get("return_3m_pct"))
        return_6m = _safe_float(metrics.get("return_6m_pct"))
        return_12m = _safe_float(metrics.get("return_12m_pct"))
        cycle_phase = None
        if return_3m is not None and return_6m is not None and return_12m is not None:
            cycle_phase = self._cycle_phase(
                return_3m,
                return_6m,
                return_12m,
                return_1m=_safe_float(metrics.get("return_1m_pct")),
                return_5d=_safe_float(metrics.get("return_5d_pct")),
            )
        return compute_stock_recovery_score(
            return_3m=return_3m,
            return_6m=return_6m,
            return_12m=return_12m,
            above_ma120=bool(metrics.get("above_ma120")),
            cycle_phase=cycle_phase,
            rs_score=_safe_float(row.rs_score) or 50.0,
            gap20=_safe_float(row.gap20) or 0.0,
            gap60=_safe_float(row.gap60) or 0.0,
            profile=self.score_profile.recovery,
        )

    def _stock_trend_score(self, row: RecommendationRowData, metrics: dict[str, Any]) -> float:
        scores = [
            _score_from_return(_safe_float(metrics.get("return_3m_pct"))),
            _score_from_return(_safe_float(metrics.get("return_6m_pct"))),
            _score_from_return(_safe_float(metrics.get("return_12m_pct"))),
        ]
        daily_score = _avg(scores)
        if daily_score is not None:
            ma_bonus = 6.0 if metrics.get("above_ma120") else -4.0
            return _clamp(daily_score + ma_bonus)
        rs_component = _safe_float(row.rs_score) or 50.0
        gap20_component = _clamp(50.0 + (_safe_float(row.gap20) or 0.0))
        gap60_component = _clamp(50.0 + (_safe_float(row.gap60) or 0.0))
        return _clamp(rs_component * 0.45 + gap20_component * 0.25 + gap60_component * 0.30)

    def _liquidity_risk_score(self, row: RecommendationRowData, metrics: dict[str, Any]) -> float:
        return compute_liquidity_risk_score(
            vol_ratio=_safe_float(row.vol_ratio),
            atr=_safe_float(row.atr),
            has_average_trading_value=metrics.get("avg_trading_value_20")
            is not None,
            profile=self.score_profile.liquidity,
        )

    def _official_event_score(
        self,
        row: RecommendationRowData,
        evidence: list[dict[str, Any]],
        *,
        sector: str | None = None,
        classification: dict[str, Any] | None = None,
    ) -> float:
        sector = str(sector if sector is not None else row.group_key or "")
        classification = classification or self._classification_for_row(row)
        code = _normalize_code(row.code)
        candidate_industry = str(classification.get("industry") or "").strip()
        candidate_sub_industry = str(classification.get("sub_industry") or "").strip()
        candidate_themes = {str(item).strip() for item in classification.get("theme_tags") or [] if str(item).strip()}
        matched_scores: list[float] = []
        for item in self._matching_evidence_items(row, evidence, sector=sector, classification=classification):
            if not self._is_scoreable_official_event(item):
                continue
            confidence_score = (_safe_float(item.get("confidence")) or 0.0) * 100.0
            match_weight = self._candidate_official_event_match_weight(
                item,
                code=code,
                sector=sector,
                candidate_industry=candidate_industry,
                candidate_sub_industry=candidate_sub_industry,
                candidate_themes=candidate_themes,
            )
            if match_weight > 0:
                matched_scores.append(confidence_score * match_weight)
        return _clamp(max(matched_scores) if matched_scores else 0.0)

    @staticmethod
    def _candidate_official_event_match_details(
        item: dict[str, Any],
        *,
        code: str,
        sector: str,
        candidate_industry: str,
        candidate_sub_industry: str,
        candidate_themes: set[str],
    ) -> tuple[float, str]:
        affected_codes = {_normalize_code(value) for value in item.get("affected_codes") or []}
        reference_codes = {_normalize_code(value) for value in item.get("reference_codes") or []}
        affected_industries = {str(value).strip() for value in item.get("affected_industries") or [] if str(value).strip()}
        affected_sub_industries = {str(value).strip() for value in item.get("affected_sub_industries") or [] if str(value).strip()}
        affected_themes = {str(value).strip() for value in item.get("affected_themes") or [] if str(value).strip()}
        affected_sector = str(item.get("affected_sector") or "").strip()
        if affected_codes:
            return (1.0, "code") if code in affected_codes else (0.0, "none")
        if reference_codes and code in reference_codes:
            return 0.35, "reference_code"
        if affected_sub_industries and candidate_sub_industry in affected_sub_industries:
            return 0.92, "sub_industry"
        if affected_themes and candidate_themes.intersection(affected_themes):
            return 0.88, "theme"
        if affected_industries and candidate_industry in affected_industries:
            return 0.84, "industry"
        if affected_sector and affected_sector == sector:
            return 0.80, "sector"
        return 0.0, "none"

    @staticmethod
    def _candidate_official_event_match_weight(
        item: dict[str, Any],
        *,
        code: str,
        sector: str,
        candidate_industry: str,
        candidate_sub_industry: str,
        candidate_themes: set[str],
    ) -> float:
        weight, _ = LongTermResearchService._candidate_official_event_match_details(
            item,
            code=code,
            sector=sector,
            candidate_industry=candidate_industry,
            candidate_sub_industry=candidate_sub_industry,
            candidate_themes=candidate_themes,
        )
        return weight

    @staticmethod
    def _is_scoreable_official_event(item: dict[str, Any]) -> bool:
        if "score_input_ready" in item:
            return bool(item.get("score_input_ready"))
        if not item.get("score_eligible"):
            return False
        if _parse_datetime(str(item.get("published_at") or "")) is None:
            return False
        return bool(
            item.get("affected_codes")
            or item.get("affected_sector")
            or item.get("affected_industries")
            or item.get("affected_sub_industries")
            or item.get("affected_themes")
        )

    def _score_input_state(
        self,
        *,
        score_eligible: bool,
        published_at: str | None,
        affected_sector: str | None,
        affected_industries: list[str],
        affected_sub_industries: list[str],
        affected_themes: list[str],
        affected_codes: list[str],
        theme_type: str | None = None,
        source_eligible: bool | None = None,
        source_class: str | None = None,
        mapping_tier: str | None = None,
        needs_manual_review: bool = False,
    ) -> tuple[bool, str, float | None, list[str]]:
        blocked_reasons: list[str] = []
        theme_type_value = normalize_theme_type(theme_type)
        normalized_source_class = str(source_class or "").strip()
        normalized_mapping_tier = str(mapping_tier or "").strip()
        if not score_eligible:
            blocked_reasons.append("source_not_allowlisted")
        if theme_type_value == "news_watch_theme":
            blocked_reasons.append("watch_only_news")
        if theme_type_value in {"political_watch_theme", "rumor_theme"}:
            blocked_reasons.append("political_or_rumor_theme")
        if normalized_source_class and normalized_source_class not in self._score_candidate_source_classes():
            blocked_reasons.append("source_class_watch_only")
        if normalized_mapping_tier and normalized_mapping_tier not in self._score_candidate_mapping_tiers():
            blocked_reasons.append("mapping_tier_not_direct")
        published_time = _parse_datetime(str(published_at or ""))
        if published_time is None:
            blocked_reasons.append("missing_published_at")
            if needs_manual_review:
                blocked_reasons.append("manual_review_required")
            return False, "watch_only_source" if not score_eligible else "missing_published_at", None, list(dict.fromkeys(blocked_reasons))
        age_days = max(0.0, (self.now_provider().astimezone(KST) - published_time).total_seconds() / 86400.0)
        if age_days > OFFICIAL_EVENT_SCORE_MAX_AGE_DAYS:
            blocked_reasons.append("official_event_stale")
        has_mapping = bool(
            affected_codes
            or str(affected_sector or "").strip()
            or [str(item).strip() for item in affected_industries if str(item).strip()]
            or [str(item).strip() for item in affected_sub_industries if str(item).strip()]
            or [str(item).strip() for item in affected_themes if str(item).strip()]
        )
        if not has_mapping:
            blocked_reasons.append("missing_affected_mapping")
        if source_eligible is False:
            blocked_reasons.append("source_not_allowlisted")
        if needs_manual_review:
            blocked_reasons.append("manual_review_required")
        blocked_reasons = list(dict.fromkeys(blocked_reasons))
        if blocked_reasons:
            if not score_eligible:
                primary_reason = "watch_only_source"
            elif "missing_published_at" in blocked_reasons:
                primary_reason = "missing_published_at"
            elif "official_event_stale" in blocked_reasons:
                primary_reason = "official_event_stale"
            elif "missing_affected_mapping" in blocked_reasons:
                primary_reason = "missing_affected_mapping"
            elif "mapping_tier_not_direct" in blocked_reasons:
                primary_reason = "mapping_tier_not_direct"
            elif "source_class_watch_only" in blocked_reasons:
                primary_reason = "source_class_watch_only"
            elif "watch_only_news" in blocked_reasons:
                primary_reason = "watch_only_news"
            elif "political_or_rumor_theme" in blocked_reasons:
                primary_reason = "political_or_rumor_theme"
            else:
                primary_reason = blocked_reasons[0]
            return False, primary_reason, round(age_days, 2), blocked_reasons
        return True, "ready", round(age_days, 2), []

    def _watch_context(
        self,
        row: RecommendationRowData,
        evidence: list[dict[str, Any]],
        *,
        sector: str | None = None,
        classification: dict[str, Any] | None = None,
    ) -> dict[str, str]:
        sector = str(sector if sector is not None else row.group_key or "")
        classification = classification or self._classification_for_row(row)
        notes: list[str] = []
        reasons: list[str] = []
        for item in self._matching_evidence_items(row, evidence, sector=sector, classification=classification):
            note = str(item.get("summary") or item.get("research_note") or item.get("claim") or "").strip()
            if note:
                notes.append(note)
            blocked_reasons = [str(reason).strip() for reason in item.get("blocked_reasons") or [] if str(reason).strip()]
            if not item.get("score_eligible"):
                reason = str(item.get("watch_reason") or note or "watch-only evidence").strip()
                if reason:
                    reasons.append(reason)
            elif not item.get("score_input_ready"):
                if blocked_reasons:
                    reasons.append(", ".join(blocked_reasons[:3]))
                else:
                    block_reason = str(item.get("score_block_reason") or "score_input_not_ready").strip()
                    if block_reason:
                        reasons.append(block_reason)
        return {
            "watch_reason": " / ".join(reasons[:3]),
            "research_note": " / ".join(notes[:3]),
        }
    @staticmethod
    def _risk_flags(row: RecommendationRowData, metrics: dict[str, Any], *, classification: dict[str, Any] | None = None) -> list[str]:
        flags: list[str] = []
        atr = _safe_float(row.atr)
        vol_ratio = _safe_float(row.vol_ratio)
        if atr is not None and atr >= 9.0:
            flags.append("high_atr")
        if vol_ratio is not None and vol_ratio < 0.7:
            flags.append("thin_volume")
        if not classification or not classification.get("is_classified"):
            flags.append("industry_classification_missing")
        elif classification.get("v2_enforced"):
            confidence = _safe_float(classification.get("confidence")) or 0.0
            if confidence < MIN_CLASSIFICATION_CONFIDENCE:
                flags.append("low_classification_confidence")
            if not str(classification.get("sub_industry") or "").strip():
                flags.append("sub_industry_missing")
            if not str(classification.get("value_chain") or "").strip():
                flags.append("value_chain_missing")
            if classification.get("needs_manual_review"):
                flags.append("manual_review_required")
        if metrics.get("available") is False:
            flags.append("daily_cache_missing")
        if metrics.get("available") and metrics.get("return_12m_pct") is None:
            flags.append("insufficient_12m_history")
        if metrics.get("return_12m_pct") is not None and (_safe_float(metrics.get("return_12m_pct")) or 0.0) < -20.0:
            flags.append("weak_12m_trend")
        if (
            metrics.get("return_12m_pct") is not None
            and metrics.get("return_3m_pct") is not None
            and (_safe_float(metrics.get("return_12m_pct")) or 0.0) >= 20.0
            and (_safe_float(metrics.get("return_3m_pct")) or 0.0) <= -8.0
        ):
            flags.append("trend_rollover_3m")
        if metrics.get("max_drawdown_6m_pct") is not None and (_safe_float(metrics.get("max_drawdown_6m_pct")) or 0.0) <= -25.0:
            flags.append("high_drawdown_6m")
        if metrics.get("return_3m_pct") is not None and (_safe_float(metrics.get("return_3m_pct")) or 0.0) >= 80.0:
            flags.append("overheated_3m")
        if metrics.get("return_12m_pct") is not None and (_safe_float(metrics.get("return_12m_pct")) or 0.0) >= 220.0:
            flags.append("overheated_12m")
        if (
            metrics.get("return_12m_pct") is not None
            and metrics.get("return_3m_pct") is not None
            and (_safe_float(metrics.get("return_12m_pct")) or 0.0) >= 70.0
            and (_safe_float(metrics.get("return_3m_pct")) or 0.0) >= 10.0
        ):
            flags.append("extended_momentum_chase_risk")
        if metrics.get("volatility_60d_pct") is not None and (_safe_float(metrics.get("volatility_60d_pct")) or 0.0) >= 70.0:
            flags.append("high_volatility_60d")
        return flags

    def _portfolio_score_action(self, longterm_score: float) -> str:
        score = float(longterm_score)
        profile = self.portfolio_profile
        if score >= profile.add_score:
            return "add"
        if score >= profile.hold_score:
            return "hold"
        if score >= profile.trim_score:
            return "trim"
        if score <= profile.exit_score:
            return "exit"
        return "trim"

    def _review_bucket(
        self,
        longterm_score: float,
        risk_flags: list[str],
    ) -> tuple[str, str]:
        flag_set = set(risk_flags)
        if flag_set & {"daily_cache_missing", "industry_classification_missing", "insufficient_12m_history", "low_classification_confidence", "sub_industry_missing", "value_chain_missing", "manual_review_required"}:
            return "data_check", "taxonomy, history, or evidence mapping needs manual review before ranking."
        risk_review_flags = {
            "high_atr",
            "thin_volume",
            "weak_12m_trend",
            "high_drawdown_6m",
            "trend_rollover_3m",
            "overheated_3m",
            "overheated_12m",
            "extended_momentum_chase_risk",
            "high_volatility_60d",
        }
        if flag_set & risk_review_flags:
            return "risk_review", "drawdown, overheating, volatility, or chase-risk needs caution."
        if longterm_score >= self.portfolio_profile.core_score:
            return "core_review", "industry, stock, and evidence quality are strong enough for priority review."
        if longterm_score >= self.portfolio_profile.watch_score:
            return "watch_review", "setup is usable but still needs more official evidence or follow-up review."
        return "low_priority", "long-term review priority is currently low."
    def _serialize_evidence(self, item: ResearchEvidence) -> dict[str, Any]:
        tier = normalize_source_tier(item.source_tier, item.source_url)
        eligible = is_score_eligible(item)
        raw_theme_type = str(item.theme_type or "none")
        theme_type_value = normalize_theme_type(raw_theme_type)
        display_theme_type = raw_theme_type if raw_theme_type in {"verified_policy", "news_theme", "rumor_theme", "none"} else theme_type_value
        source_domain = str(item.source_domain or urlparse(str(item.source_url or "")).netloc.lower()).strip()
        source_domain = source_domain[4:] if source_domain.startswith("www.") else source_domain
        affected_codes = [_normalize_code(value) for value in item.affected_codes]
        reference_codes = [_normalize_code(value) for value in item.reference_codes]
        affected_industries = [str(value).strip() for value in item.affected_industries if str(value).strip()]
        affected_sub_industries = [str(value).strip() for value in item.affected_sub_industries if str(value).strip()]
        affected_themes = [str(value).strip() for value in item.affected_themes if str(value).strip()]
        source_class = self._normalize_source_class(
            item.source_class,
            source_tier=tier,
            theme_type=raw_theme_type,
            affected_codes=affected_codes,
        )
        mapping_tier = self._normalize_mapping_tier(
            item.mapping_tier,
            affected_sector=item.affected_sector,
            affected_industries=affected_industries,
            affected_sub_industries=affected_sub_industries,
            affected_themes=affected_themes,
            affected_codes=affected_codes,
            reference_codes=reference_codes,
        )
        theme_id, theme_name, affected_themes = self._resolve_theme_identity(
            theme_id=str(item.theme_id or ""),
            theme_name=str(item.theme_name or ""),
            claim=str(item.claim or ""),
            title=str(item.title or ""),
            summary=str(item.summary or ""),
            watch_reason=str(item.watch_reason or ""),
            affected_themes=affected_themes,
        )
        news_topic_id, news_topic_name, matched_aliases, bridge_path = self._resolve_news_topic_identity(
            news_topic_id=str(item.news_topic_id or ""),
            news_topic_name=str(item.news_topic_name or ""),
            claim=str(item.claim or ""),
            title=str(item.title or ""),
            summary=str(item.summary or ""),
            watch_reason=str(item.watch_reason or ""),
            affected_sector=str(item.affected_sector or ""),
            affected_industries=affected_industries,
            affected_sub_industries=affected_sub_industries,
            affected_themes=affected_themes,
            matched_aliases=list(item.matched_aliases or []),
            bridge_path=list(item.bridge_path or []),
        )
        score_input_ready, score_block_reason, score_input_age_days, blocked_reasons = self._score_input_state(
            score_eligible=bool(eligible),
            published_at=item.published_at,
            affected_sector=item.affected_sector,
            affected_industries=affected_industries,
            affected_sub_industries=affected_sub_industries,
            affected_themes=affected_themes,
            affected_codes=affected_codes,
            theme_type=theme_type_value,
            source_eligible=item.source_eligible,
            source_class=source_class,
            mapping_tier=mapping_tier,
        )
        stale = bool(score_input_age_days is not None and score_input_age_days > OFFICIAL_EVENT_SCORE_MAX_AGE_DAYS)
        return {
            "evidence_id": str(item.evidence_id or _sector_key(item.claim or item.source_url or "evidence")),
            "claim": item.claim,
            "title": str(item.title or item.claim or ""),
            "summary": str(item.summary or item.research_note or item.claim or ""),
            "corp_name": str(item.corp_name or "").strip() or None,
            "source_name": str(item.source_name or source_domain or tier).strip(),
            "source_url": item.source_url,
            "source_domain": source_domain,
            "source_tier": tier,
            "published_at": item.published_at,
            "affected_sector": item.affected_sector,
            "affected_industries": affected_industries,
            "affected_sub_industries": affected_sub_industries,
            "affected_themes": affected_themes,
            "affected_codes": affected_codes,
            "reference_codes": reference_codes,
            "confidence": _round(_clamp(float(item.confidence or 0.0), 0.0, 1.0), 3),
            "score_eligible": bool(eligible),
            "source_eligible": bool(eligible) if item.source_eligible is None else bool(strict_bool(item.source_eligible)),
            "source_class": source_class,
            "score_input_ready": bool(score_input_ready),
            "score_block_reason": score_block_reason,
            "score_input_age_days": score_input_age_days,
            "blocked_reasons": blocked_reasons,
            "stale": stale,
            "days_old": score_input_age_days or 0.0,
            "theme_id": theme_id or (affected_themes[0] if affected_themes else ""),
            "theme_name": theme_name or (affected_themes[0] if affected_themes else ""),
            "theme_type": display_theme_type,
            "news_topic_id": news_topic_id,
            "news_topic_name": news_topic_name,
            "matched_aliases": matched_aliases,
            "bridge_path": bridge_path,
            "entity_match_method": str(item.entity_match_method or ""),
            "matched_company_aliases": [str(value).strip() for value in item.matched_company_aliases if str(value).strip()],
            "mapping_audit_status": str(item.mapping_audit_status or ""),
            "mapping_audited_at": item.mapping_audited_at,
            "mapping_tier": mapping_tier,
            "theme_risk": theme_risk(theme_type_value),
            "watch_reason": item.watch_reason,
            "research_note": item.research_note,
        }

    def _resolve_theme_identity(
        self,
        *,
        theme_id: str,
        theme_name: str,
        claim: str,
        title: str,
        summary: str,
        watch_reason: str,
        affected_themes: list[str],
    ) -> tuple[str, str, list[str]]:
        normalized_theme_id = str(theme_id or "").strip()
        normalized_theme_name = str(theme_name or "").strip()
        normalized_themes = [str(value).strip() for value in affected_themes if str(value).strip()]
        taxonomy_items = self.theme_taxonomy.get("themes") if isinstance(self.theme_taxonomy, dict) else []
        taxonomy_by_id = {
            str(item.get("theme_id") or "").strip(): item
            for item in taxonomy_items or []
            if isinstance(item, dict) and str(item.get("theme_id") or "").strip()
        }
        direct_match = taxonomy_by_id.get(normalized_theme_id)
        if direct_match:
            resolved_name = normalized_theme_name or str(direct_match.get("theme_name") or normalized_theme_id)
            return normalized_theme_id, resolved_name, normalized_themes or [normalized_theme_id]

        evidence_tokens = self._normalized_text_tokens(normalized_theme_id, normalized_theme_name, claim, title, summary, watch_reason)
        inferred_match: dict[str, Any] | None = None
        inferred_score = 0
        for taxonomy_item in taxonomy_items or []:
            if not isinstance(taxonomy_item, dict):
                continue
            candidate_theme_id = str(taxonomy_item.get("theme_id") or "").strip()
            if not candidate_theme_id:
                continue
            taxonomy_tokens = self._normalized_text_tokens(
                candidate_theme_id,
                taxonomy_item.get("theme_name"),
                *(taxonomy_item.get("keywords_ko") or []),
                *(taxonomy_item.get("keywords_en") or []),
            )
            overlap = len(evidence_tokens & taxonomy_tokens)
            if overlap > inferred_score:
                inferred_match = taxonomy_item
                inferred_score = overlap

        if inferred_match and inferred_score > 1:
            inferred_theme_id = str(inferred_match.get("theme_id") or "").strip()
            inferred_theme_name = str(inferred_match.get("theme_name") or inferred_theme_id).strip()
            if not normalized_theme_name or normalized_theme_name == claim.strip() or len(normalized_theme_name) > 24:
                normalized_theme_name = inferred_theme_name
            normalized_theme_id = normalized_theme_id or inferred_theme_id
            if not normalized_themes or any(len(value) > 24 for value in normalized_themes):
                normalized_themes = [inferred_theme_id]
            elif inferred_theme_id not in normalized_themes and normalized_theme_id == inferred_theme_id:
                normalized_themes.append(inferred_theme_id)

        if normalized_theme_id and not normalized_themes:
            normalized_themes = [normalized_theme_id]
        return normalized_theme_id, normalized_theme_name, normalized_themes

    def _resolve_news_topic_identity(
        self,
        *,
        news_topic_id: str,
        news_topic_name: str,
        claim: str,
        title: str,
        summary: str,
        watch_reason: str,
        affected_sector: str,
        affected_industries: list[str],
        affected_sub_industries: list[str],
        affected_themes: list[str],
        matched_aliases: list[str],
        bridge_path: list[str],
    ) -> tuple[str, str, list[str], list[str]]:
        normalized_topic_id = str(news_topic_id or "").strip()
        normalized_topic_name = str(news_topic_name or "").strip()
        normalized_aliases = [str(value).strip() for value in matched_aliases if str(value).strip()]
        normalized_bridge = [str(value).strip() for value in bridge_path if str(value).strip()]
        taxonomy_items = self.news_topic_taxonomy.get("news_topics") if isinstance(self.news_topic_taxonomy, dict) else []
        taxonomy_by_id = {
            str(item.get("news_topic_id") or "").strip(): item
            for item in taxonomy_items or []
            if isinstance(item, dict) and str(item.get("news_topic_id") or "").strip()
        }
        direct_match = taxonomy_by_id.get(normalized_topic_id)
        if direct_match:
            resolved_name = normalized_topic_name or str(direct_match.get("news_topic_name") or normalized_topic_id)
            resolved_aliases = normalized_aliases or [value for value in (direct_match.get("aliases_ko") or []) if str(value).strip()][:2]
            resolved_bridge = normalized_bridge or self._news_topic_bridge_path(direct_match)
            return normalized_topic_id, resolved_name, resolved_aliases, resolved_bridge

        evidence_tokens = self._normalized_text_tokens(
            normalized_topic_id,
            normalized_topic_name,
            claim,
            title,
            summary,
            watch_reason,
            affected_sector,
            *affected_industries,
            *affected_sub_industries,
            *affected_themes,
        )
        inferred_match: dict[str, Any] | None = None
        inferred_score = 0
        inferred_aliases: list[str] = []
        for taxonomy_item in taxonomy_items or []:
            if not isinstance(taxonomy_item, dict):
                continue
            candidate_topic_id = str(taxonomy_item.get("news_topic_id") or "").strip()
            if not candidate_topic_id:
                continue
            alias_values = [
                candidate_topic_id,
                taxonomy_item.get("news_topic_name"),
                *(taxonomy_item.get("aliases_ko") or []),
                *(taxonomy_item.get("aliases_en") or []),
                *(taxonomy_item.get("keywords_ko") or []),
                *(taxonomy_item.get("keywords_en") or []),
            ]
            taxonomy_tokens = self._normalized_text_tokens(*alias_values)
            overlap_tokens = evidence_tokens & taxonomy_tokens
            overlap = len(overlap_tokens)
            if overlap > inferred_score:
                inferred_match = taxonomy_item
                inferred_score = overlap
                inferred_aliases = [
                    str(value).strip()
                    for value in [
                        *(taxonomy_item.get("aliases_ko") or []),
                        *(taxonomy_item.get("aliases_en") or []),
                        *(taxonomy_item.get("keywords_ko") or []),
                        *(taxonomy_item.get("keywords_en") or []),
                    ]
                    if str(value).strip() and self._normalized_text_tokens(value) & overlap_tokens
                ][:3]

        if inferred_match and inferred_score > 1:
            inferred_topic_id = str(inferred_match.get("news_topic_id") or "").strip()
            inferred_topic_name = str(inferred_match.get("news_topic_name") or inferred_topic_id).strip()
            if not normalized_topic_name or normalized_topic_name == claim.strip() or len(normalized_topic_name) > 32:
                normalized_topic_name = inferred_topic_name
            normalized_topic_id = normalized_topic_id or inferred_topic_id
            normalized_aliases = normalized_aliases or inferred_aliases
            normalized_bridge = normalized_bridge or self._news_topic_bridge_path(inferred_match)

        return normalized_topic_id, normalized_topic_name, normalized_aliases, normalized_bridge

    @staticmethod
    def _news_topic_bridge_path(item: dict[str, Any]) -> list[str]:
        parts: list[str] = []
        mapped_theme_ids = [str(value).strip() for value in item.get("mapped_theme_ids") or [] if str(value).strip()]
        mapped_industries = [str(value).strip() for value in item.get("mapped_industries") or [] if str(value).strip()]
        mapped_sub_industries = [str(value).strip() for value in item.get("mapped_sub_industries") or [] if str(value).strip()]
        mapped_value_chains = [str(value).strip() for value in item.get("mapped_value_chains") or [] if str(value).strip()]
        if mapped_theme_ids:
            parts.append(f"theme:{mapped_theme_ids[0]}")
        if mapped_industries:
            parts.append(f"industry:{mapped_industries[0]}")
        if mapped_sub_industries:
            parts.append(f"sub:{mapped_sub_industries[0]}")
        if mapped_value_chains:
            parts.append(f"chain:{mapped_value_chains[0]}")
        return parts

    def _build_themes(self, evidence: list[dict[str, Any]]) -> list[dict[str, Any]]:
        taxonomy_items = self.theme_taxonomy.get("themes") if isinstance(self.theme_taxonomy, dict) else []
        taxonomy_by_id = {
            str(item.get("theme_id") or "").strip(): item
            for item in taxonomy_items or []
            if isinstance(item, dict) and str(item.get("theme_id") or "").strip()
        }
        grouped: dict[str, dict[str, Any]] = {}

        def _ensure_theme(theme_id: str, seed: dict[str, Any] | None = None) -> dict[str, Any]:
            seed = seed or {}
            taxonomy_item = taxonomy_by_id.get(theme_id, {})
            theme_type_value = normalize_theme_type(seed.get("theme_type") or taxonomy_item.get("theme_type"))
            entry = grouped.setdefault(
                theme_id,
                {
                    "theme_id": theme_id,
                    "theme_name": str(seed.get("theme_name") or taxonomy_item.get("theme_name") or theme_id),
                    "theme_type": theme_type_value,
                    "theme_type_raw": str(seed.get("theme_type") or taxonomy_item.get("theme_type") or theme_type_value),
                    "linked_industries": [str(item) for item in taxonomy_item.get("linked_industries") or [] if str(item).strip()],
                    "linked_sub_industries": [str(item) for item in taxonomy_item.get("linked_sub_industries") or [] if str(item).strip()],
                    "linked_value_chains": [str(item) for item in taxonomy_item.get("linked_value_chains") or [] if str(item).strip()],
                    "linked_codes": [str(item) for item in taxonomy_item.get("linked_codes") or [] if str(item).strip()],
                    "reference_codes": [],
                    "evidence_items": [],
                    "official_evidence_count": 0,
                    "watch_evidence_count": 0,
                    "source_class_counts": {},
                    "mapping_tier_counts": {},
                    "score_input_ready": False,
                    "official_but_not_ready": False,
                    "watch_only": True,
                    "score_allowed": False,
                    "blocked_reasons": [],
                    "last_updated_at": None,
                    "reason": str(seed.get("reason") or taxonomy_item.get("score_policy") or "watch_until_official_evidence_ready"),
                    "research_only": True,
                    "paper_only": True,
                    "order_enabled": False,
                    "autotrade_eligible": False,
                    "live_trading_approved": False,
                },
            )
            seed_name = str(seed.get("theme_name") or "").strip()
            if seed_name and (not str(entry.get("theme_name") or "").strip() or len(str(entry.get("theme_name") or "").strip()) > 24):
                entry["theme_name"] = seed_name
            seed_reason = str(seed.get("reason") or "").strip()
            if seed_reason and str(entry.get("reason") or "").strip() == "watch_until_official_evidence_ready":
                entry["reason"] = seed_reason
            if seed.get("theme_type"):
                entry["theme_type_raw"] = str(seed.get("theme_type") or entry.get("theme_type_raw") or theme_type_value)
                entry["theme_type"] = theme_type_value
            return entry

        for theme_id, taxonomy_item in taxonomy_by_id.items():
            _ensure_theme(theme_id, taxonomy_item)

        for item in evidence:
            raw_theme_type = str(item.get("theme_type") or "none")
            theme_type_value = normalize_theme_type(raw_theme_type)
            theme_ids = [str(value).strip() for value in item.get("affected_themes") or [] if str(value).strip()]
            if str(item.get("theme_id") or "").strip():
                theme_ids.insert(0, str(item.get("theme_id") or "").strip())
            if not theme_ids and theme_type_value == "none":
                continue
            if not theme_ids:
                theme_ids = [_sector_key(str(item.get("claim") or "theme")) or "data_insufficient"]
            for theme_id in list(dict.fromkeys(theme_ids)):
                entry = _ensure_theme(
                    theme_id,
                    {
                        "theme_name": item.get("theme_name") or theme_id,
                        "theme_type": raw_theme_type,
                        "reason": item.get("watch_reason") or item.get("score_block_reason") or "watch_until_official_evidence_ready",
                    },
                )
                entry["linked_industries"] = sorted(
                    set(entry["linked_industries"]) | {str(value).strip() for value in item.get("affected_industries") or [] if str(value).strip()}
                )
                entry["linked_sub_industries"] = sorted(
                    set(entry["linked_sub_industries"]) | {str(value).strip() for value in item.get("affected_sub_industries") or [] if str(value).strip()}
                )
                entry["linked_codes"] = sorted(set(entry["linked_codes"]) | {_normalize_code(value) for value in item.get("affected_codes") or [] if _normalize_code(value)})
                entry["reference_codes"] = sorted(set(entry.get("reference_codes") or []) | {_normalize_code(value) for value in item.get("reference_codes") or [] if _normalize_code(value)})
                evidence_id = str(item.get("evidence_id") or item.get("claim") or theme_id).strip()
                if evidence_id and evidence_id not in entry["evidence_items"]:
                    entry["evidence_items"].append(evidence_id)
                source_class = str(item.get("source_class") or "").strip() or "unknown"
                mapping_tier = str(item.get("mapping_tier") or "").strip() or "reference_only"
                entry["source_class_counts"][source_class] = int(entry["source_class_counts"].get(source_class, 0) or 0) + 1
                entry["mapping_tier_counts"][mapping_tier] = int(entry["mapping_tier_counts"].get(mapping_tier, 0) or 0) + 1
                if item.get("score_input_ready"):
                    entry["score_input_ready"] = True
                    entry["official_evidence_count"] += 1
                elif item.get("score_eligible"):
                    entry["official_but_not_ready"] = True
                    entry["official_evidence_count"] += 1
                    entry["watch_evidence_count"] += 1
                else:
                    entry["watch_evidence_count"] += 1
                entry["blocked_reasons"] = sorted(set(entry["blocked_reasons"]) | {str(value) for value in item.get("blocked_reasons") or [] if str(value).strip()})
                published_at = str(item.get("published_at") or "").strip()
                if published_at and (entry["last_updated_at"] is None or published_at > str(entry["last_updated_at"])):
                    entry["last_updated_at"] = published_at

        order = {
            "official_policy_theme": 0,
            "contract_order_theme": 1,
            "earnings_revision_theme": 2,
            "supply_chain_theme": 3,
            "structural_theme": 4,
            "data_insufficient": 5,
            "news_watch_theme": 6,
            "political_watch_theme": 7,
            "rumor_theme": 8,
        }
        results: list[dict[str, Any]] = []
        for theme in grouped.values():
            theme_type_value = normalize_theme_type(theme.get("theme_type"))
            theme_type_raw = str(theme.get("theme_type_raw") or theme_type_value)
            display_theme_type = theme_type_raw if theme_type_raw in {"verified_policy", "news_theme", "rumor_theme", "none"} else theme_type_value
            score_allowed = bool(theme.get("score_input_ready")) and theme_type_value not in {"news_watch_theme", "political_watch_theme", "rumor_theme", "data_insufficient"}
            results.append(
                {
                    **theme,
                    "theme_type": display_theme_type,
                    "score_eligible": score_allowed,
                    "score_allowed": score_allowed,
                    "watch_only": not score_allowed,
                    "status": "score_input_ready"
                    if theme.get("score_input_ready")
                    else ("official_but_not_ready" if theme.get("official_evidence_count") else "watch_only"),
                }
            )
        results.sort(
            key=lambda item: (
                0 if item.get("evidence_items") else 1,
                order.get(str(item.get("theme_type") or "data_insufficient"), 9),
                str(item.get("theme_name") or ""),
            )
        )
        return results

    def _taxonomy_payload(self, candidates: list[dict[str, Any]] | None = None, themes: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        taxonomy = dict(self.taxonomy) if isinstance(self.taxonomy, dict) else {}
        return {
            "schema_version": int(_safe_float(taxonomy.get("schema_version")) or 1),
            "research_only": True,
            "paper_only": True,
            "order_enabled": False,
            "autotrade_eligible": False,
            "live_trading_approved": False,
            "industries": self._taxonomy_industry_hierarchy(
                list(taxonomy.get("industries") or []),
                candidates or [],
                themes or [],
            ),
            "news_topics": self._taxonomy_news_topics(
                list((self.news_topic_taxonomy or {}).get("news_topics") or []),
                candidates or [],
                themes or [],
            ),
            "sector_aliases": dict(taxonomy.get("sector_aliases") or {}),
            "code_overrides": dict(taxonomy.get("code_overrides") or {}),
            "industry_keyword_overrides": dict(taxonomy.get("industry_keyword_overrides") or {}),
        }

    def _taxonomy_news_topics(
        self,
        news_topics: list[dict[str, Any]],
        candidates: list[dict[str, Any]],
        themes: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        theme_index = {
            str(item.get("theme_id") or "").strip(): item
            for item in themes
            if isinstance(item, dict) and str(item.get("theme_id") or "").strip()
        }
        rows: list[dict[str, Any]] = []
        for topic in news_topics:
            if not isinstance(topic, dict):
                continue
            topic_id = str(topic.get("news_topic_id") or "").strip()
            if not topic_id:
                continue
            mapped_theme_ids = [str(value).strip() for value in topic.get("mapped_theme_ids") or [] if str(value).strip()]
            mapped_industries = [str(value).strip() for value in topic.get("mapped_industries") or [] if str(value).strip()]
            mapped_sub_industries = [str(value).strip() for value in topic.get("mapped_sub_industries") or [] if str(value).strip()]
            mapped_value_chains = [str(value).strip() for value in topic.get("mapped_value_chains") or [] if str(value).strip()]
            matched_candidates = [
                candidate
                for candidate in candidates
                if isinstance(candidate, dict)
                and (
                    bool(set(candidate.get("linked_themes") or []) & set(mapped_theme_ids))
                    or str(candidate.get("industry") or "").strip() in mapped_industries
                    or str(candidate.get("sub_industry") or "").strip() in mapped_sub_industries
                    or str(candidate.get("value_chain") or "").strip() in mapped_value_chains
                )
            ]
            sample_codes = [
                _normalize_code(candidate.get("code"))
                for candidate in matched_candidates
                if _normalize_code(candidate.get("code"))
            ][:6]
            linked_theme_names = [
                str(theme_index.get(theme_id, {}).get("theme_name") or theme_id).strip()
                for theme_id in mapped_theme_ids
            ]
            rows.append(
                {
                    "news_topic_id": topic_id,
                    "news_topic_name": str(topic.get("news_topic_name") or topic_id).strip(),
                    "aliases_ko": [str(value).strip() for value in topic.get("aliases_ko") or [] if str(value).strip()],
                    "aliases_en": [str(value).strip() for value in topic.get("aliases_en") or [] if str(value).strip()],
                    "mapped_theme_ids": mapped_theme_ids,
                    "mapped_theme_names": linked_theme_names,
                    "mapped_industries": mapped_industries,
                    "mapped_sub_industries": mapped_sub_industries,
                    "mapped_value_chains": mapped_value_chains,
                    "candidate_count": len(matched_candidates),
                    "sample_codes": sample_codes,
                    "bridge_path": self._news_topic_bridge_path(topic),
                }
            )
        rows.sort(key=lambda item: (-int(item.get("candidate_count") or 0), str(item.get("news_topic_name") or "")))
        return rows

    @staticmethod
    def _empty_score_state_counts() -> dict[str, int]:
        return {
            "score_input_ready": 0,
            "official_but_not_ready": 0,
            "watch_only": 0,
            "data_check": 0,
        }

    def _taxonomy_industry_hierarchy(
        self,
        industry_items: list[dict[str, Any]],
        candidates: list[dict[str, Any]],
        themes: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        theme_index = {
            str(item.get("theme_id") or "").strip(): item
            for item in themes
            if isinstance(item, dict) and str(item.get("theme_id") or "").strip()
        }
        ordered_industries: list[dict[str, Any]] = []
        industry_lookup: dict[str, dict[str, Any]] = {}

        def ensure_industry(industry_key: str, industry_name: str, *, derived: bool) -> dict[str, Any]:
            key = industry_key or (_sector_key(industry_name) or "industry_review_required")
            entry = industry_lookup.get(key)
            if entry is None:
                entry = {
                    "industry_key": key,
                    "industry": industry_name or "산업 확인 필요",
                    "derived": derived,
                    "candidate_count": 0,
                    "_score_sum": 0.0,
                    "avg_score": 0.0,
                    "official_evidence_count": 0,
                    "watch_evidence_count": 0,
                    "score_state_counts": self._empty_score_state_counts(),
                    "review_bucket_counts": {},
                    "sample_codes": [],
                    "linked_theme_ids": [],
                    "sub_industries": [],
                    "_sub_lookup": {},
                }
                industry_lookup[key] = entry
                ordered_industries.append(entry)
            return entry

        def ensure_sub(industry_entry: dict[str, Any], sub_key: str, sub_name: str, *, derived: bool) -> dict[str, Any]:
            lookup = industry_entry["_sub_lookup"]
            key = sub_key or (_sector_key(sub_name) or f"{industry_entry['industry_key']}_review_required")
            entry = lookup.get(key)
            if entry is None:
                entry = {
                    "sub_industry_key": key,
                    "sub_industry": sub_name or "세부 산업 검토 필요",
                    "derived": derived,
                    "candidate_count": 0,
                    "_score_sum": 0.0,
                    "avg_score": 0.0,
                    "official_evidence_count": 0,
                    "watch_evidence_count": 0,
                    "score_state_counts": self._empty_score_state_counts(),
                    "review_bucket_counts": {},
                    "sample_codes": [],
                    "linked_theme_ids": [],
                    "value_chains": [],
                    "_chain_lookup": {},
                }
                lookup[key] = entry
                industry_entry["sub_industries"].append(entry)
            return entry

        def ensure_chain(sub_entry: dict[str, Any], chain_key: str, chain_name: str, theme_ids: Iterable[str], *, derived: bool) -> dict[str, Any]:
            lookup = sub_entry["_chain_lookup"]
            key = chain_key or (_sector_key(chain_name) or f"{sub_entry['sub_industry_key']}_review_required")
            entry = lookup.get(key)
            if entry is None:
                entry = {
                    "value_chain_key": key,
                    "value_chain": chain_name or "밸류체인 검토 필요",
                    "derived": derived,
                    "candidate_count": 0,
                    "_score_sum": 0.0,
                    "avg_score": 0.0,
                    "official_evidence_count": 0,
                    "watch_evidence_count": 0,
                    "score_state_counts": self._empty_score_state_counts(),
                    "review_bucket_counts": {},
                    "sample_codes": [],
                    "linked_theme_ids": sorted({str(item).strip() for item in theme_ids if str(item).strip()}),
                }
                lookup[key] = entry
                sub_entry["value_chains"].append(entry)
            return entry

        for industry_item in industry_items:
            if not isinstance(industry_item, dict):
                continue
            industry_entry = ensure_industry(
                str(industry_item.get("industry_key") or _sector_key(str(industry_item.get("industry") or "")) or ""),
                str(industry_item.get("industry") or ""),
                derived=False,
            )
            for sub_item in industry_item.get("sub_industries") or []:
                if not isinstance(sub_item, dict):
                    continue
                sub_entry = ensure_sub(
                    industry_entry,
                    str(sub_item.get("sub_industry_key") or _sector_key(str(sub_item.get("sub_industry") or "")) or ""),
                    str(sub_item.get("sub_industry") or ""),
                    derived=False,
                )
                for chain_item in sub_item.get("value_chains") or []:
                    if not isinstance(chain_item, dict):
                        continue
                    ensure_chain(
                        sub_entry,
                        str(chain_item.get("value_chain_key") or _sector_key(str(chain_item.get("value_chain") or "")) or ""),
                        str(chain_item.get("value_chain") or ""),
                        chain_item.get("theme_ids") or [],
                        derived=False,
                    )

        for candidate in candidates:
            if not isinstance(candidate, dict):
                continue
            industry_name = str(candidate.get("industry") or candidate.get("sector") or "산업 확인 필요")
            sub_name = str(candidate.get("sub_industry") or "세부 산업 검토 필요")
            chain_name = str(candidate.get("value_chain") or "밸류체인 검토 필요")
            industry_entry = ensure_industry(_sector_key(industry_name) or "", industry_name, derived=True)
            sub_entry = ensure_sub(industry_entry, _sector_key(sub_name) or "", sub_name, derived=True)
            chain_entry = ensure_chain(sub_entry, _sector_key(chain_name) or "", chain_name, candidate.get("linked_themes") or [], derived=True)
            score_value = float(_safe_float(candidate.get("longterm_score")) or 0.0)
            official_evidence_count = int(_safe_float(candidate.get("official_evidence_count")) or 0)
            watch_evidence_count = int(_safe_float(candidate.get("watch_evidence_count")) or 0)
            score_state = str(candidate.get("score_state") or "watch_only")
            review_bucket = str(candidate.get("review_bucket") or "watch_review")
            sample_code = _normalize_code(candidate.get("code"))
            linked_themes = sorted({str(item).strip() for item in candidate.get("linked_themes") or [] if str(item).strip()})
            for node in (industry_entry, sub_entry, chain_entry):
                node["candidate_count"] += 1
                node["_score_sum"] += score_value
                node["official_evidence_count"] += official_evidence_count
                node["watch_evidence_count"] += watch_evidence_count
                node["score_state_counts"][score_state] = int(node["score_state_counts"].get(score_state) or 0) + 1
                node["review_bucket_counts"][review_bucket] = int(node["review_bucket_counts"].get(review_bucket) or 0) + 1
                node["linked_theme_ids"] = sorted(set(node.get("linked_theme_ids") or []) | set(linked_themes))
                if sample_code and sample_code not in node["sample_codes"] and len(node["sample_codes"]) < 6:
                    node["sample_codes"].append(sample_code)

        def finalize_chain(chain_entry: dict[str, Any]) -> dict[str, Any]:
            count = int(chain_entry.get("candidate_count") or 0)
            chain_entry["avg_score"] = round((chain_entry.pop("_score_sum", 0.0) / count), 2) if count else 0.0
            chain_entry["linked_theme_ids"] = sorted(
                {
                    theme_id
                    for theme_id in chain_entry.get("linked_theme_ids") or []
                    if theme_id and (theme_id in theme_index or theme_id)
                }
            )
            return {key: value for key, value in chain_entry.items() if not str(key).startswith("_")}

        def finalize_sub(sub_entry: dict[str, Any]) -> dict[str, Any]:
            value_chains = [finalize_chain(chain) for chain in sub_entry.get("value_chains") or []]
            value_chains.sort(key=lambda item: (-int(item.get("candidate_count") or 0), str(item.get("value_chain") or "")))
            count = int(sub_entry.get("candidate_count") or 0)
            sub_entry["avg_score"] = round((sub_entry.pop("_score_sum", 0.0) / count), 2) if count else 0.0
            sub_entry["linked_theme_ids"] = sorted(
                set(sub_entry.get("linked_theme_ids") or [])
                | {theme_id for chain in value_chains for theme_id in chain.get("linked_theme_ids") or []}
            )
            sub_entry["value_chains"] = value_chains
            return {key: value for key, value in sub_entry.items() if not str(key).startswith("_")}

        finalized_industries: list[dict[str, Any]] = []
        for industry_entry in ordered_industries:
            sub_industries = [finalize_sub(sub_entry) for sub_entry in industry_entry.get("sub_industries") or []]
            sub_industries.sort(key=lambda item: (-int(item.get("candidate_count") or 0), str(item.get("sub_industry") or "")))
            count = int(industry_entry.get("candidate_count") or 0)
            industry_entry["avg_score"] = round((industry_entry.pop("_score_sum", 0.0) / count), 2) if count else 0.0
            industry_entry["linked_theme_ids"] = sorted(
                set(industry_entry.get("linked_theme_ids") or [])
                | {theme_id for sub in sub_industries for theme_id in sub.get("linked_theme_ids") or []}
            )
            industry_entry["sub_industries"] = sub_industries
            finalized_industries.append({key: value for key, value in industry_entry.items() if not str(key).startswith("_")})

        finalized_industries.sort(key=lambda item: (-int(item.get("candidate_count") or 0), str(item.get("industry") or "")))
        return finalized_industries

    @staticmethod
    def _build_theme_map(themes: list[dict[str, Any]], candidates: list[dict[str, Any]]) -> dict[str, Any]:
        theme_rows: list[dict[str, Any]] = []
        candidate_by_theme: dict[str, set[str]] = {}
        for candidate in candidates:
            if not isinstance(candidate, dict):
                continue
            code = _normalize_code(candidate.get("code"))
            for theme_id in candidate.get("linked_themes") or []:
                if not str(theme_id).strip():
                    continue
                candidate_by_theme.setdefault(str(theme_id), set()).add(code)
        for theme in themes:
            if not isinstance(theme, dict):
                continue
            theme_id = str(theme.get("theme_id") or "")
            candidate_codes = sorted(candidate_by_theme.get(theme_id, set()))
            reference_codes = sorted(
                set(list(theme.get("reference_codes") or []))
                | set(list(theme.get("linked_codes") or []))
            )
            blocked_reason_counts = dict(Counter(str(reason) for reason in theme.get("blocked_reasons") or [] if str(reason).strip()))
            theme_rows.append(
                {
                    "theme_id": theme_id,
                    "theme_name": str(theme.get("theme_name") or theme_id),
                    "theme_type": str(theme.get("theme_type") or "data_insufficient"),
                    "linked_industries": list(theme.get("linked_industries") or []),
                    "linked_sub_industries": list(theme.get("linked_sub_industries") or []),
                    "linked_value_chains": list(theme.get("linked_value_chains") or []),
                    "linked_codes": sorted(set(reference_codes) | set(candidate_codes)),
                    "reference_codes": reference_codes,
                    "candidate_codes": candidate_codes,
                    "source_class_counts": dict(theme.get("source_class_counts") or {}),
                    "mapping_tier_counts": dict(theme.get("mapping_tier_counts") or {}),
                    "candidate_count": len(candidate_codes),
                    "official_evidence_count": int(_safe_float(theme.get("official_evidence_count")) or 0),
                    "watch_evidence_count": int(_safe_float(theme.get("watch_evidence_count")) or 0),
                    "blocked_reason_counts": blocked_reason_counts,
                    "last_updated_at": theme.get("last_updated_at"),
                    "reason": str(theme.get("reason") or ""),
                    "status": str(theme.get("status") or "watch_only"),
                    "score_allowed": bool(theme.get("score_allowed")),
                    "watch_only": bool(theme.get("watch_only")),
                }
            )
        return {
            "research_only": True,
            "paper_only": True,
            "order_enabled": False,
            "autotrade_eligible": False,
            "live_trading_approved": False,
            "themes": theme_rows,
        }

    @staticmethod
    def _build_evidence_board(evidence: list[dict[str, Any]]) -> dict[str, Any]:
        score_input_ready = [item for item in evidence if isinstance(item, dict) and item.get("score_input_ready")]
        official_but_not_ready = [
            item
            for item in evidence
            if isinstance(item, dict) and item.get("score_eligible") and not item.get("score_input_ready")
        ]
        watch_only = [item for item in evidence if isinstance(item, dict) and not item.get("score_eligible")]
        return {
            "research_only": True,
            "paper_only": True,
            "order_enabled": False,
            "autotrade_eligible": False,
            "live_trading_approved": False,
            "groups": {
                "score_input_ready": score_input_ready,
                "official_but_not_ready": official_but_not_ready,
                "watch_only": watch_only,
            },
            "counts": {
                "score_input_ready": len(score_input_ready),
                "official_but_not_ready": len(official_but_not_ready),
                "watch_only": len(watch_only),
            },
        }
