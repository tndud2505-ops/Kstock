import { useDeferredValue, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link, useLocation, useSearchParams } from "react-router-dom";
import { PageMeta } from "../../app/PageMeta";
import { fetchScannerSnapshot, PUBLIC_SCAN_SNAPSHOT_QUERY_KEY } from "../../api/signalsApi";
import { loadStaticParameterDefaults } from "../../api/staticFallback";
import { DEFAULT_PATTERN_OPTIONS, PATTERN_LABELS as CLASSIC_PATTERN_LABELS, readPatternOptions, writePatternOptions, matchingPattern, patternStageLabel, displayPatternDate, type PatternOptions } from "../../features/chartPatterns/classicPatterns";
import { usePatternScan } from "../../features/chartPatterns/usePatternScan";
import { PatternFilterPanel, PatternProgress, PatternResult } from "../../features/chartPatterns/PatternControls";
import { DailyLeadLagDataError } from "@shared/utils/dailyLeadLagScore";
import { Panel } from "@shared/components/Panel";
import { PublicControlShell } from "@shared/components/PublicControlShell";
import { PublicInfoHint } from "@shared/components/PublicInfoHint";
import { ScannerPublicOverview } from "@shared/components/ScannerPublicOverview";
import { SignalSnapshotStrip } from "@shared/components/SignalSnapshotStrip";
import { StatusBadge } from "@shared/components/StatusBadge";
import type {
  PublicChartTypeScores,
  PublicQualityDetailWeights,
  PublicSignalRow,
  PublicUserScoreState,
  PublicUserScoreWeights,
} from "@shared/types/publicSignals";
import { formatInteger, formatNumber } from "@shared/utils/formatters";
import { formatPublicChartCondition, formatPublicIndustryLabel, formatPublicSignalReason } from "@shared/utils/publicLabels";
import {
  DEFAULT_CHART_TYPE_SCORES,
  DEFAULT_MAIN_WEIGHTS,
  DEFAULT_QUALITY_WEIGHTS,
  USER_SCORE_PRESETS,
  createDefaultUserScoreState,
  effectiveLeadLagScore,
  normalizeChartTypeScores,
  normalizeWeightMap,
  qualityScoreBreakdown,
} from "@shared/utils/userScore";
import {
  anomalySettingsFromScoreParameters,
  anomalySettingsProfileFingerprint,
  type PublicAnomalySimulationSettings,
} from "@shared/utils/anomalySimulationSettings";
import {
  PUBLIC_PARAMETER_SETTINGS_EVENT,
  effectivePublicScore,
  readPublicParameterSettings,
  type PublicParameterSettings,
} from "@shared/utils/publicParameterSettings";

const SCANNER_PAGE_SIZE = 20;
const PAGE_NUMBER_WINDOW = 5;
const INDUSTRY_COLLAPSED_LIMIT = 6;
const PRIMARY_SORT_KEYS = ["total_score", "rs_score", "chart_type_score", "trend_structure_score", "quality_score"] as const;
const DEFAULT_ANOMALY_MAX_PENALTY = 0;

function parameterEvidenceLabel(status?: string | null) {
  return status === "deployment_gpt_profile_applied"
    || status === "validated_runtime_profile_automatically_applied"
    ? "배포 프로필"
    : "검증 기본값";
}

type NumericField =
  | "chart_type_score"
  | "trend_structure_score"
  | "current_price"
  | "gap5"
  | "rs_score"
  | "similarity"
  | "gap20"
  | "gap60"
  | "ma120"
  | "slope20"
  | "slope60"
  | "ma20_slope"
  | "ma60_slope"
  | "box_width_pct"
  | "breakout_proximity_pct"
  | "recent_large_drop_pct_20d"
  | "recent_large_drop_pct_60d"
  | "ma20_ma60_gap_pct"
  | "pullback20"
  | "rebound20"
  | "vol_ratio"
  | "atr"
  | "total_score"
  | "quality_score"
  | "bullish_score"
  | "bearish_score"
  | "breakdown_score";

type RuleOperator = ">=" | ">" | "<=" | "<";
type ConditionOrigin = "quick" | "metric" | "comparison" | "score";

type NumericRule = {
  field: NumericField;
  operator: RuleOperator;
  value: number;
  origin?: ConditionOrigin;
  sourceKey?: string;
};

type NumericFieldOption = {
  value: NumericField;
  label: string;
  unit: "점" | "%" | "배" | "원";
  defaultOperator: RuleOperator;
  defaultValue: number;
  inputStep: number;
  inputScale?: number;
  detail: string;
};

type ComparisonField = "current_price" | "ma5" | "ma20" | "ma60" | "ma120";
type ComparisonOperator = ">" | "<" | "cross_up" | "cross_down" | "cross_up_above" | "cross_down_below";
type ComparisonRule = {
  left: ComparisonField;
  operator: ComparisonOperator;
  right: Exclude<ComparisonField, "current_price">;
  withinDays: 3 | 5 | 10 | 20 | null;
  origin?: ConditionOrigin;
  sourceKey?: string;
};

type QuickPatternRule = {
  patternName: string;
  sourceKey: string;
};

type SortKey = NumericField | "scanned_at" | "user_score" | "anomaly_penalty";
type SortDirection = "asc" | "desc";
type ScannerRouteState = {
  query: string;
  groupKey: string;
  patternName: string;
  classicPattern: PatternOptions;
  quickPatternRules: QuickPatternRule[];
  selectedChartConditions: string[];
  metricRules: NumericRule[];
  comparisonRules: ComparisonRule[];
  sortBy: SortKey;
  sortDirection: SortDirection;
  currentPage: number;
};

type ConditionTone = "stock" | "chart" | "quick" | "metric" | "comparison" | "score";
type ActiveFilterChip = {
  key: string;
  label: string;
  sourceLabel: string;
  tone: ConditionTone;
  clear: () => void;
};

const SCORE_FIELD_OPTIONS: NumericFieldOption[] = [
  {
    value: "total_score",
    label: "종합 비교점수",
    unit: "점",
    defaultOperator: ">=",
    defaultValue: 50,
    inputStep: 1,
    detail: "선행·후행·차트 유형·추세·가격 위치·거래 품질을 합산하고 공매도·대차 감점을 뺀 0~100점입니다. 50점 이상은 넓게, 60점 이상은 엄격하게 찾는 시작값입니다.",
  },
  {
    value: "rs_score",
    label: "선행·후행 점수",
    unit: "점",
    defaultOperator: ">=",
    defaultValue: 60,
    inputStep: 1,
    detail: "업종조정 수익률의 1~5거래일 시차와 이후 반응을 비교한 0~100점입니다. 유효한 선행·후행 역할 점수 중 높은 하나를 반영하며 상승확률은 아닙니다.",
  },
  {
    value: "quality_score",
    label: "거래 품질 점수",
    unit: "점",
    defaultOperator: ">=",
    defaultValue: 50,
    inputStep: 1,
    detail: "14일 ATR과 5일/20일 평균 거래량 비율로 계산한 0~100점입니다. 거래량 비율은 1.2배에 가까울수록 높게 평가하며 이동평균 값은 포함하지 않습니다.",
  },
  {
    value: "chart_type_score",
    label: "차트 유형 점수",
    unit: "점",
    defaultOperator: ">=",
    defaultValue: 60,
    inputStep: 1,
    detail: "TIGHT_BASE, BREAKOUT_READY, UP_CHANNEL, EARLY_TURN 등 분류된 유형 자체에 부여한 0~100점입니다.",
  },
  {
    value: "trend_structure_score",
    label: "추세·가격 위치 점수",
    unit: "점",
    defaultOperator: ">=",
    defaultValue: 50,
    inputStep: 1,
    detail: "20·60일선 기울기와 이격, 눌림·반등 위치만 계산한 0~100점입니다. ATR과 거래량은 포함하지 않습니다.",
  },
  {
    value: "bullish_score",
    label: "상승 흐름 점수",
    unit: "점",
    defaultOperator: ">=",
    defaultValue: 45,
    inputStep: 1,
    detail: "차트 유형 점수에 이동평균선 상승 상태를 더한 사이트 내부 0~100점입니다. 45점 이상부터 상승 후보로 분류하지만 상승확률은 아닙니다.",
  },
  {
    value: "bearish_score",
    label: "하락 부담 점수",
    unit: "점",
    defaultOperator: ">=",
    defaultValue: 40,
    inputStep: 1,
    detail: "하락 기울기, 이동평균선 아래 위치, 큰 낙폭과 변동성을 합친 0~100점입니다. 40점 이상은 하락 주의 후보이며, 제외하려면 40점 미만으로 설정합니다.",
  },
  {
    value: "breakdown_score",
    label: "하단 이탈 점수",
    unit: "점",
    defaultOperator: ">=",
    defaultValue: 35,
    inputStep: 1,
    detail: "40일 가격 범위 하단과 20·60일선 하향 이탈 등을 합친 0~100점입니다. 35점 이상은 하단 이탈 후보이며, 제외하려면 35점 미만으로 설정합니다.",
  },
];

const POSITION_FIELD_OPTIONS: NumericFieldOption[] = [
  {
    value: "current_price",
    label: "현재가",
    unit: "원",
    defaultOperator: ">=",
    defaultValue: 10000,
    inputStep: 100,
    detail: "최근 공개 스냅샷의 현재가입니다. 가격대 검색에 사용합니다.",
  },
  {
    value: "gap5",
    label: "5일선 거리",
    unit: "%",
    defaultOperator: "<=",
    defaultValue: 2,
    inputStep: 0.1,
    detail: "현재가가 5일 이동평균선에서 떨어진 거리입니다. 선 근처는 아래·위 범위를 함께 지정합니다.",
  },
  {
    value: "gap20",
    label: "20일선 거리",
    unit: "%",
    defaultOperator: "<=",
    defaultValue: 3,
    inputStep: 0.1,
    detail: "현재가가 20일 이동평균선에서 떨어진 거리입니다. +3%는 선보다 3% 위, -2%는 2% 아래이며, 근처 후보는 -2% 이상과 +3% 이하를 함께 추가합니다.",
  },
  {
    value: "gap60",
    label: "60일선 거리",
    unit: "%",
    defaultOperator: ">=",
    defaultValue: 0,
    inputStep: 0.1,
    detail: "현재가가 60일 이동평균선에서 떨어진 거리입니다. 0% 이상은 60일선 위, 0% 미만은 60일선 아래라는 뜻입니다.",
  },
  {
    value: "pullback20",
    label: "20거래일 최고 종가 대비 조정폭",
    unit: "%",
    defaultOperator: ">=",
    defaultValue: 3,
    inputStep: 0.1,
    detail: "최신 일봉을 포함한 20거래일의 최고 종가 대비 하락률입니다. 장중 고가는 제외합니다. 3~12% 범위는 3% 이상과 12% 이하를 함께 추가합니다.",
  },
  {
    value: "rebound20",
    label: "20거래일 최저 종가 대비 반등폭",
    unit: "%",
    defaultOperator: ">=",
    defaultValue: 5,
    inputStep: 0.1,
    detail: "최신 일봉을 포함한 20거래일의 최저 종가 대비 상승률입니다. 장중 저가는 제외합니다.",
  },
  {
    value: "breakout_proximity_pct",
    label: "40일 박스 상단까지 거리",
    unit: "%",
    defaultOperator: "<=",
    defaultValue: 3,
    inputStep: 0.1,
    detail: "현재가에서 40일 박스 상단까지 남은 거리입니다. 0% 부근은 상단 근처이며 음수는 이미 상단을 넘은 상태입니다.",
  },
  {
    value: "ma20_ma60_gap_pct",
    label: "20·60일선 간격",
    unit: "%",
    defaultOperator: "<=",
    defaultValue: 2,
    inputStep: 0.1,
    detail: "20일선이 60일선에서 떨어진 비율입니다. 0% 근처는 두 선이 모인 상태입니다.",
  },
];

const ACTIVITY_FIELD_OPTIONS: NumericFieldOption[] = [
  {
    value: "vol_ratio",
    label: "최근 거래량 비율",
    unit: "배",
    defaultOperator: ">=",
    defaultValue: 1.2,
    inputStep: 0.1,
    detail: "최근 5일 평균 거래량을 20일 평균으로 나눈 값입니다. 1배는 비슷함, 1.2배는 20% 증가, 1.5배는 50% 증가입니다.",
  },
  {
    value: "atr",
    label: "14일 평균 변동폭",
    unit: "%",
    defaultOperator: "<=",
    defaultValue: 4,
    inputStep: 0.1,
    detail: "최근 14일의 하루 가격 변동폭을 현재가 대비 비율로 나타낸 ATR입니다. 낮을수록 비교적 조용하고, 5% 이상이면 흔들림이 큰 편입니다.",
  },
  {
    value: "slope20",
    label: "20거래일 종가 추세 기울기",
    unit: "%",
    defaultOperator: ">",
    defaultValue: 0,
    inputStep: 0.1,
    detail: "최근 20거래일 종가에 직선을 맞춘 회귀 기울기입니다. 0% 초과는 기간 전체의 상승 방향이며 매일 상승했다는 뜻은 아닙니다.",
  },
  {
    value: "slope60",
    label: "60거래일 종가 추세 기울기",
    unit: "%",
    defaultOperator: ">",
    defaultValue: 0,
    inputStep: 0.1,
    detail: "최근 60거래일 종가에 직선을 맞춘 회귀 기울기입니다. 0% 초과는 기간 전체의 상승 방향이며 매일 상승했다는 뜻은 아닙니다.",
  },
  {
    value: "ma20_slope",
    label: "20일선 전일 대비 변화율",
    unit: "%",
    defaultOperator: ">",
    defaultValue: 0,
    inputStep: 0.1,
    detail: "(최신 20일 이동평균÷직전 거래일 20일 이동평균−1)×100입니다. 종가의 기간 회귀 기울기와 다릅니다.",
  },
  {
    value: "ma60_slope",
    label: "60일선 전일 대비 변화율",
    unit: "%",
    defaultOperator: ">",
    defaultValue: 0,
    inputStep: 0.1,
    detail: "(최신 60일 이동평균÷직전 거래일 60일 이동평균−1)×100입니다. 종가의 기간 회귀 기울기와 다릅니다.",
  },
  {
    value: "box_width_pct",
    label: "40일 박스 폭",
    unit: "%",
    defaultOperator: "<=",
    defaultValue: 15,
    inputStep: 0.1,
    detail: "최근 40거래일 고가 82백분위와 저가 18백분위로 정한 박스의 폭입니다. (상단−하단)÷하단×100이며 박스 성립 조건을 충족한 경우만 계산합니다.",
  },
  {
    value: "recent_large_drop_pct_20d",
    label: "20거래일 종가 범위",
    unit: "%",
    defaultOperator: ">=",
    defaultValue: 12,
    inputStep: 0.1,
    detail: "최근 20거래일 (최고 종가−최저 종가)÷최고 종가×100입니다. 고점·저점의 발생 순서는 보지 않으며 최대 낙폭(MDD)이 아닙니다.",
  },
  {
    value: "recent_large_drop_pct_60d",
    label: "60거래일 종가 범위",
    unit: "%",
    defaultOperator: ">=",
    defaultValue: 18,
    inputStep: 0.1,
    detail: "최근 60거래일 (최고 종가−최저 종가)÷최고 종가×100입니다. 고점·저점의 발생 순서는 보지 않으며 최대 낙폭(MDD)이 아닙니다.",
  },
];

const NUMERIC_FIELD_OPTIONS: NumericFieldOption[] = [
  ...POSITION_FIELD_OPTIONS,
  ...ACTIVITY_FIELD_OPTIONS,
  ...SCORE_FIELD_OPTIONS,
];

const NUMERIC_FIELD_CONFIG = Object.fromEntries(
  NUMERIC_FIELD_OPTIONS.map((option) => [option.value, option]),
) as Record<NumericField, NumericFieldOption>;

const SORT_ACCESSORS: Record<string, (row: PublicSignalRow) => number> = {
  total_score: (row) => row.total_score ?? Number.NEGATIVE_INFINITY,
  bullish_score: (row) => row.bullish_score ?? Number.NEGATIVE_INFINITY,
  bearish_score: (row) => row.bearish_score ?? Number.NEGATIVE_INFINITY,
  breakdown_score: (row) => row.breakdown_score ?? Number.NEGATIVE_INFINITY,
  rs_score: (row) => row.rs_score ?? Number.NEGATIVE_INFINITY,
  quality_score: (row) => row.quality_score ?? Number.NEGATIVE_INFINITY,
  chart_type_score: (row) => row.chart_type_score ?? Number.NEGATIVE_INFINITY,
  trend_structure_score: (row) => row.trend_structure_score ?? Number.NEGATIVE_INFINITY,
  similarity: (row) => row.similarity ?? Number.NEGATIVE_INFINITY,
  gap20: (row) => row.gap20 ?? Number.NEGATIVE_INFINITY,
  gap60: (row) => row.gap60 ?? Number.NEGATIVE_INFINITY,
  ma120: (row) => row.ma120 ?? Number.NEGATIVE_INFINITY,
  atr: (row) => row.atr ?? Number.NEGATIVE_INFINITY,
  vol_ratio: (row) => row.vol_ratio ?? Number.NEGATIVE_INFINITY,
  pullback20: (row) => row.pullback20 ?? Number.NEGATIVE_INFINITY,
  rebound20: (row) => row.rebound20 ?? Number.NEGATIVE_INFINITY,
  scanned_at: (row) => (row.scanned_at ? new Date(row.scanned_at).getTime() : Number.NEGATIVE_INFINITY),
};

const PATTERN_LABELS: Record<string, string> = {
  BREAKOUT_READY: "20거래일 최고 종가 근처",
  EARLY_TURN: "단기 흐름 회복 후보",
  TIGHT_BASE: "눌림목 후보",
  UP_CHANNEL: "20·60거래일 종가 상승 추세",
  WEAK_MIXED: "방향성 혼조",
  EXTENDED: "이평선에서 멀어짐",
  NONE: "차트 상태 미분류",
};

const PATTERN_HELP: Record<string, string> = {
  BREAKOUT_READY: "최근 20거래일 최고 종가보다 0~4% 낮은 후보입니다. 고점 돌파 확정은 아닙니다.",
  EARLY_TURN: "이평선 혼조 상태에서 최근 20거래일 최저 종가 대비 5% 이상 반등하고 기울기·이격·ATR 조건을 충족한 후보입니다. 추세전환 확정은 아닙니다.",
  TIGHT_BASE: "20일선 대비 -2~+3%, 최근 20거래일 최고 종가 대비 3~12% 낮은 후보입니다. 기울기·ATR 조건도 적용하며 지지·반등 확정은 아닙니다.",
  UP_CHANNEL: "20·60거래일 종가의 회귀 기울기가 각각 0.03%·0.01% 초과, 20일선 거리 -1.5~8%, 14일 ATR 3.8% 미만인 후보입니다. 매일 상승하거나 채널선이 확인됐다는 뜻은 아닙니다.",
  WEAK_MIXED: "이동평균선 배열이 섞여 방향이 뚜렷하지 않은 후보입니다. 실제 박스권 판정은 아닙니다.",
};

const CHART_CONDITION_HELP: Record<string, string> = {
  EXTENDED: "20일선보다 10% 초과 또는 60일선보다 18% 초과 높은 후보입니다. 과열 여부 확인용입니다.",
  VOLUME_EXPANSION: "최근 5일 평균 거래량이 20일 평균의 1.5배 이상인 후보입니다. 상승 방향을 뜻하지는 않습니다.",
  VOLATILITY_EXPANSION: "14일 ATR이 현재가의 3.5% 이상인 후보입니다. 가격 흔들림이 큰 종목을 따로 봅니다.",
  BOX_TOP_NEAR: "40거래일 박스 상단까지 거리 -1~3%, 또는 박스 폭 16% 이하이면서 20거래일 최고 종가 대비 조정폭 0~3%인 후보입니다. 상단 돌파 확정은 아닙니다.",
};

const CHART_TYPE_VALUES = ["BREAKOUT_READY", "EARLY_TURN", "TIGHT_BASE", "UP_CHANNEL"];

const DEFAULT_CHART_CONDITIONS = [
  "EXTENDED",
  "VOLUME_EXPANSION",
  "VOLATILITY_EXPANSION",
  "BOX_TOP_NEAR",
];

const COMPARISON_FIELD_LABELS: Record<ComparisonField, string> = {
  current_price: "현재가",
  ma5: "5일선",
  ma20: "20일선",
  ma60: "60일선",
  ma120: "120일선",
};

const COMPARISON_OPERATOR_LABELS: Record<ComparisonOperator, string> = {
  ">": "위",
  "<": "아래",
  cross_up: "상향 돌파",
  cross_down: "하향 이탈",
  cross_up_above: "상향 돌파 후 현재 위",
  cross_down_below: "하향 이탈 후 현재 아래",
};

const COMPARISON_OPERATOR_HELP: Record<ComparisonOperator, string> = {
  ">": "현재 시점에 왼쪽 값이 오른쪽 값보다 높은 종목을 찾습니다.",
  "<": "현재 시점에 왼쪽 값이 오른쪽 값보다 낮은 종목을 찾습니다.",
  cross_up: "왼쪽 값이 오른쪽 값을 아래에서 위로 지난 종목을 찾습니다.",
  cross_down: "왼쪽 값이 오른쪽 값을 위에서 아래로 지난 종목을 찾습니다.",
  cross_up_above: "지정 기간 안에 상향 돌파했고 최신 값도 기준선 위인 종목입니다. 기간 내내 위에 있었다는 뜻은 아닙니다.",
  cross_down_below: "지정 기간 안에 하향 이탈했고 최신 값도 기준선 아래인 종목입니다. 기간 내내 아래에 있었다는 뜻은 아닙니다.",
};

const COMPARISON_FIELDS: ComparisonField[] = ["current_price", "ma5", "ma20", "ma60", "ma120"];
const COMPARISON_RIGHT_FIELDS: Array<Exclude<ComparisonField, "current_price">> = ["ma5", "ma20", "ma60", "ma120"];
const RECENT_DAY_OPTIONS: Array<3 | 5 | 10 | 20> = [3, 5, 10, 20];

function comparisonOperatorOptions(left: ComparisonField): ComparisonOperator[] {
  return left === "current_price" || left === "ma5" || left === "ma20"
    ? [">", "<", "cross_up", "cross_down", "cross_up_above", "cross_down_below"]
    : [">", "<"];
}

function comparisonRightOptions(left: ComparisonField, operator: ComparisonOperator) {
  if (operator.startsWith("cross_")) {
    if (left === "current_price") return ["ma5", "ma20"] as Array<Exclude<ComparisonField, "current_price">>;
    if (left === "ma5") return ["ma20"] as Array<Exclude<ComparisonField, "current_price">>;
    if (left === "ma20") return ["ma60"] as Array<Exclude<ComparisonField, "current_price">>;
    return [];
  }
  return COMPARISON_RIGHT_FIELDS.filter((field) => field !== left);
}

type ChartFilterPreset = {
  key: string;
  label: string;
  detail: string;
  patternName: string;
  chartConditions?: string[];
  metricRules: NumericRule[];
  comparisonRules: ComparisonRule[];
};

const CHART_FILTER_PRESETS: ChartFilterPreset[] = [
  {
    key: "trend_pullback",
    label: "상승 추세 눌림",
    detail: "현재가가 20일선 -2~+3%이고 20거래일 최고 종가 대비 3~12% 낮은 후보입니다. 종가 회귀 기울기는 20거래일 양수·60거래일 0 이상이며 20일선 > 60일선입니다. 선행 상승폭이나 지지 확인 조건은 아닙니다.",
    patternName: "",
    metricRules: [
      { field: "gap20", operator: ">=", value: -2 },
      { field: "gap20", operator: "<=", value: 3 },
      { field: "pullback20", operator: ">=", value: 3 },
      { field: "pullback20", operator: "<=", value: 12 },
      { field: "slope20", operator: ">", value: 0 },
      { field: "slope60", operator: ">=", value: 0 },
    ],
    comparisonRules: [{ left: "ma20", operator: ">", right: "ma60", withinDays: null }],
  },
  {
    key: "bullish_alignment",
    label: "정배열 상승",
    detail: "현재가 > 5일선 > 20일선 > 60일선 > 120일선이고 20·60거래일 종가 상승 추세 조건을 충족한 후보입니다. 현재 배열이며 120거래일 연속 상승을 뜻하지 않습니다.",
    patternName: "UP_CHANNEL",
    metricRules: [
      { field: "slope20", operator: ">", value: 0 },
      { field: "slope60", operator: ">", value: 0 },
    ],
    comparisonRules: [
      { left: "current_price", operator: ">", right: "ma5", withinDays: null },
      { left: "ma5", operator: ">", right: "ma20", withinDays: null },
      { left: "ma20", operator: ">", right: "ma60", withinDays: null },
      { left: "ma60", operator: ">", right: "ma120", withinDays: null },
    ],
  },
  {
    key: "early_turn",
    label: "상승 전환 초기",
    detail: "단기 흐름 회복형 중 최근 10거래일 안에 5일선이 20일선을 상향 돌파하고, 최근 20거래일 최저 종가 대비 5% 이상 반등한 후보입니다. 전환 확정은 아닙니다.",
    patternName: "EARLY_TURN",
    metricRules: [{ field: "rebound20", operator: ">=", value: 5 }],
    comparisonRules: [{ left: "ma5", operator: "cross_up", right: "ma20", withinDays: 10 }],
  },
  {
    key: "breakout_watch",
    label: "고점 돌파 대기",
    detail: "20거래일 최고 종가 대비 조정폭 0~4%, 40거래일 박스 상단까지 거리 -1~4%이며 박스 상단 근처 조건도 충족한 후보입니다. 돌파 확정은 아닙니다.",
    patternName: "BREAKOUT_READY",
    chartConditions: ["BOX_TOP_NEAR"],
    metricRules: [
      { field: "breakout_proximity_pct", operator: ">=", value: -1 },
      { field: "breakout_proximity_pct", operator: "<=", value: 4 },
    ],
    comparisonRules: [],
  },
  {
    key: "support_check",
    label: "20일선 재돌파 후 근접",
    detail: "최근 10거래일 안에 종가가 20일선을 상향 돌파했고 지금은 20일선 -2~+2%인 후보입니다. 현재 선 아래일 수도 있으며 지지 확인 조건은 아닙니다.",
    patternName: "",
    metricRules: [
      { field: "gap20", operator: ">=", value: -2 },
      { field: "gap20", operator: "<=", value: 2 },
    ],
    comparisonRules: [{ left: "current_price", operator: "cross_up", right: "ma20", withinDays: 10 }],
  },
];

type ChartTypeShapeSpec = {
  price: string;
  guide?: string;
  secondaryGuide?: string;
  endX: number;
  endY: number;
};

const CHART_TYPE_SHAPES: Record<string, ChartTypeShapeSpec> = {
  ALL: {
    price: "M4 25 L15 20 L25 23 L37 13 L49 18 L61 10 L79 13",
    guide: "M4 29 C28 27 54 20 80 8",
    secondaryGuide: "M4 12 C22 16 44 12 80 18",
    endX: 79,
    endY: 13,
  },
  BREAKOUT_READY: {
    price: "M4 28 L15 25 L25 26 L36 20 L47 17 L58 13 L68 11 L79 10",
    guide: "M4 7.5 H80",
    endX: 79,
    endY: 10,
  },
  EARLY_TURN: {
    price: "M4 10 C15 12 22 21 33 25 C43 28 51 23 58 18 C65 13 72 10 80 9",
    guide: "M4 19 C24 21 46 21 80 13",
    endX: 80,
    endY: 9,
  },
  TIGHT_BASE: {
    price: "M4 27 L15 19 L25 11 L35 15 L45 17 L56 14 L67 15 L79 11",
    guide: "M4 29 L80 17",
    endX: 79,
    endY: 11,
  },
  UP_CHANNEL: {
    price: "M4 25 L15 20 L25 22 L36 16 L47 18 L58 12 L69 14 L80 8",
    guide: "M4 28 C27 27 51 19 80 7",
    secondaryGuide: "M4 31 C30 30 57 25 80 17",
    endX: 80,
    endY: 8,
  },
  WEAK_MIXED: {
    price: "M4 18 L14 12 L25 22 L36 15 L47 23 L58 13 L69 20 L80 17",
    guide: "M4 14 C25 18 55 18 80 20",
    secondaryGuide: "M4 23 C29 18 54 16 80 14",
    endX: 80,
    endY: 17,
  },
};

function ScannerChartTypeShape({ type }: { type: string }) {
  const shape = CHART_TYPE_SHAPES[type] || CHART_TYPE_SHAPES.ALL;
  return (
    <svg className="scanner-chart-type-shape" viewBox="0 0 84 34" aria-hidden="true" focusable="false">
      <path className="scanner-chart-type-axis" d="M3 31.5 H81" />
      {shape.guide ? <path className="scanner-chart-type-guide" d={shape.guide} /> : null}
      {shape.secondaryGuide ? <path className="scanner-chart-type-guide is-secondary" d={shape.secondaryGuide} /> : null}
      <path className="scanner-chart-type-price" d={shape.price} />
      <circle className="scanner-chart-type-end" cx={shape.endX} cy={shape.endY} r="2.2" />
    </svg>
  );
}

const SEARCH_ALIASES: Record<string, string[]> = {
  "삼전": ["삼성전자", "005930"],
  "삼성": ["삼성전자", "005930"],
  "하닉": ["SK하이닉스", "000660"],
  "하이닉스": ["SK하이닉스", "000660"],
  "네이버": ["NAVER", "035420"],
  "카카오": ["Kakao", "035720"],
  "현차": ["현대차", "005380"],
  "기아차": ["기아", "000270"],
  "셀트": ["셀트리온", "068270", "091990"],
  "엘전": ["LG전자", "066570"],
  "엘지엔솔": ["LG에너지솔루션", "373220"],
  "lg엔솔": ["LG에너지솔루션", "373220"],
  "현대일렉": ["HD현대일렉트릭", "267260", "전력기기"],
  "현일렉": ["HD현대일렉트릭", "267260", "전력기기"],
  "전력": ["전력/유틸리티", "HD현대일렉트릭", "LS ELECTRIC", "효성중공업", "제룡전기", "일진전기", "산일전기", "가온전선", "대한전선"],
  "전력기기": ["전력/유틸리티", "HD현대일렉트릭", "LS ELECTRIC", "효성중공업", "제룡전기", "일진전기", "산일전기", "가온전선", "대한전선"],
  "전선": ["대한전선", "가온전선", "일진전기", "산일전기", "전력/유틸리티"],
  "변압기": ["HD현대일렉트릭", "효성중공업", "제룡전기", "일진전기", "전력기기"],
  "전력망": ["전력/유틸리티", "AI 전력 인프라", "HD현대일렉트릭", "LS ELECTRIC", "효성중공업", "대한전선"],
  "금융": ["은행", "보험", "증권", "KB금융", "신한지주", "하나금융지주", "우리금융지주", "금융지주"],
  "헬스케어": ["바이오", "제약", "의료기기", "삼성바이오로직스", "셀트리온"],
  "의료": ["바이오", "제약", "의료기기"],
  "플랫폼": ["인터넷", "NAVER", "카카오", "플랫폼"],
  "엔터": ["엔터테인먼트", "콘텐츠", "게임"],
  "콘텐츠": ["엔터테인먼트", "게임", "방송"],
  "조선기자재": ["조선", "STX엔진", "한국카본", "오리엔탈정공"],
  "로봇": ["기계", "자동화", "유진로봇", "로봇"],
  "ai": ["AI", "반도체", "소프트웨어", "데이터센터", "AI 반도체"],
  "데이터센터": ["AI", "전력망", "반도체", "소프트웨어", "전력/유틸리티"],
};

const TOPIC_QUICK_SEARCHES = [
  { label: "반도체", query: "반도체" },
  { label: "반도체 장비", query: "반도체 장비" },
  { label: "전력기기", query: "전력기기" },
  { label: "전선/변압기", query: "변압기" },
  { label: "2차전지", query: "2차전지" },
  { label: "헬스케어", query: "헬스케어" },
  { label: "금융", query: "금융" },
  { label: "플랫폼", query: "플랫폼" },
  { label: "조선기자재", query: "조선기자재" },
  { label: "방산", query: "방산" },
  { label: "AI/데이터센터", query: "데이터센터" },
  { label: "로봇", query: "로봇" },
];

const PUBLIC_INDUSTRY_OVERRIDES_BY_CODE: Record<string, string> = {
  "000500": "전선",
  "001440": "전선",
  "033100": "전력기기",
  "062040": "전력기기",
  "103590": "전력기기",
  "189860": "전력기기",
  "267260": "전력기기",
  "298040": "전력기기",
};

const SORT_LABELS: Record<string, string> = {
  total_score: "종합 비교점수",
  bullish_score: "상승 흐름 점수",
  bearish_score: "하락 부담 점수",
  breakdown_score: "하단 이탈 점수",
  rs_score: "선행·후행 점수",
  quality_score: "거래 품질 점수",
  chart_type_score: "차트 유형 점수",
  trend_structure_score: "추세·가격 위치 점수",
  anomaly_penalty: "공매도·대차 감점",
  similarity: "리더 일간수익률 상관",
  gap20: "20일선 거리",
  gap60: "60일선 거리",
  ma120: "120일 평균가격",
  atr: "14일 평균 변동폭",
  vol_ratio: "최근 거래량 비율",
  pullback20: "20거래일 최고 종가 대비 조정폭",
  rebound20: "20거래일 최저 종가 대비 반등폭",
};

const OPERATOR_LABELS: Record<RuleOperator, string> = {
  ">=": "이상",
  ">": "초과",
  "<=": "이하",
  "<": "미만",
};

const RULE_OPERATORS = new Set<RuleOperator>([">=", ">", "<=", "<"]);
const CONDITION_ORIGINS = new Set<ConditionOrigin>(["quick", "metric", "comparison", "score"]);
const ROUTE_SORT_KEYS = new Set<SortKey>([
  "chart_type_score",
  "trend_structure_score",
  "rs_score",
  "similarity",
  "gap20",
  "gap60",
  "ma120",
  "pullback20",
  "rebound20",
  "vol_ratio",
  "atr",
  "total_score",
  "quality_score",
  "bullish_score",
  "bearish_score",
  "breakdown_score",
  "scanned_at",
  "user_score",
  "anomaly_penalty",
]);

function parseRouteRule(value: string): NumericRule | null {
  const [fieldValue, operatorValue, numericValue, originValue, sourceKeyValue] = value.split(":");
  const field = fieldValue as NumericField;
  const operator = operatorValue as RuleOperator;
  const numeric = Number(numericValue);
  if (!NUMERIC_FIELD_OPTIONS.some((option) => option.value === field)) return null;
  if (!RULE_OPERATORS.has(operator) || !Number.isFinite(numeric)) return null;
  const fallbackOrigin: ConditionOrigin = SCORE_FIELD_OPTIONS.some((option) => option.value === field) ? "score" : "metric";
  const origin = CONDITION_ORIGINS.has(originValue as ConditionOrigin) ? originValue as ConditionOrigin : fallbackOrigin;
  return { field, operator, value: numeric, origin, sourceKey: origin === "quick" && sourceKeyValue ? sourceKeyValue : undefined };
}

function parseComparisonRule(value: string): ComparisonRule | null {
  const [leftValue, operatorValue, rightValue, withinDaysValue, originValue, sourceKeyValue] = value.split(":");
  const left = leftValue as ComparisonField;
  const operator = operatorValue as ComparisonOperator;
  const right = rightValue as Exclude<ComparisonField, "current_price">;
  const withinDaysNumber = Number(withinDaysValue);
  const withinDays = RECENT_DAY_OPTIONS.includes(withinDaysNumber as 3 | 5 | 10 | 20)
    ? withinDaysNumber as 3 | 5 | 10 | 20
    : null;
  if (!COMPARISON_FIELDS.includes(left)) return null;
  if (!Object.prototype.hasOwnProperty.call(COMPARISON_OPERATOR_LABELS, operator)) return null;
  if (!COMPARISON_RIGHT_FIELDS.includes(right) || left === right) return null;
  const origin = CONDITION_ORIGINS.has(originValue as ConditionOrigin) ? originValue as ConditionOrigin : "comparison";
  return {
    left,
    operator,
    right,
    withinDays: operator.startsWith("cross_") ? withinDays : null,
    origin,
    sourceKey: origin === "quick" && sourceKeyValue ? sourceKeyValue : undefined,
  };
}

function parseQuickPatternRule(value: string): QuickPatternRule | null {
  const [sourceKey, patternName] = value.split(":");
  if (!sourceKey || !CHART_FILTER_PRESETS.some((preset) => preset.key === sourceKey)) return null;
  if (!CHART_TYPE_VALUES.includes(patternName)) return null;
  return { sourceKey, patternName };
}

function readScannerRouteState(searchParams: URLSearchParams): ScannerRouteState {
  const routeSort = searchParams.get("sort") as SortKey | null;
  const routePage = Number(searchParams.get("page"));
  const routePattern = searchParams.get("pattern") || "";
  const parsedQuickPatternRules = searchParams.getAll("quick_pattern").map(parseQuickPatternRule).filter((rule): rule is QuickPatternRule => Boolean(rule));
  const parsedChartConditions = uniqueValues(searchParams.getAll("condition"));
  const parsedMetricRules = searchParams.getAll("rule").map(parseRouteRule).filter((rule): rule is NumericRule => Boolean(rule));
  const parsedComparisonRules = searchParams.getAll("compare").map(parseComparisonRule).filter((rule): rule is ComparisonRule => Boolean(rule));
  const quickSourceKeys = [
    ...parsedQuickPatternRules.map((rule) => rule.sourceKey),
    ...parsedMetricRules.filter((rule) => rule.origin === "quick").map((rule) => rule.sourceKey || ""),
    ...parsedComparisonRules.filter((rule) => rule.origin === "quick").map((rule) => rule.sourceKey || ""),
  ].filter(Boolean);
  const quickPreset = CHART_FILTER_PRESETS.find((preset) => preset.key === quickSourceKeys[quickSourceKeys.length - 1]);
  return {
    query: searchParams.get("q") || "",
    groupKey: searchParams.get("industry") || "",
    patternName: CHART_TYPE_VALUES.includes(routePattern) ? routePattern : "",
    classicPattern: readPatternOptions(searchParams),
    quickPatternRules: quickPreset?.patternName ? [{ sourceKey: quickPreset.key, patternName: quickPreset.patternName }] : [],
    selectedChartConditions: quickPreset ? (quickPreset.chartConditions ?? []) : parsedChartConditions.slice(-1),
    metricRules: [
      ...parsedMetricRules.filter((rule) => rule.origin !== "quick"),
      ...(quickPreset?.metricRules ?? []).map((rule) => ({ ...rule, origin: "quick" as const, sourceKey: quickPreset?.key })),
    ],
    comparisonRules: [
      ...parsedComparisonRules.filter((rule) => rule.origin !== "quick"),
      ...(quickPreset?.comparisonRules ?? []).map((rule) => ({ ...rule, origin: "quick" as const, sourceKey: quickPreset?.key })),
    ],
    sortBy: routeSort && ROUTE_SORT_KEYS.has(routeSort) ? routeSort : "total_score",
    sortDirection: searchParams.get("order") === "asc" ? "asc" : "desc",
    currentPage: Number.isInteger(routePage) && routePage > 0 ? routePage : 1,
  };
}

function writeScannerRouteState(state: ScannerRouteState) {
  const nextParams = new URLSearchParams();
  const query = state.query.trim();
  if (query) nextParams.set("q", query);
  if (state.groupKey) nextParams.set("industry", state.groupKey);
  if (state.patternName) nextParams.set("pattern", state.patternName);
  state.quickPatternRules.forEach((rule) => nextParams.append("quick_pattern", `${rule.sourceKey}:${rule.patternName}`));
  state.selectedChartConditions.forEach((condition) => nextParams.append("condition", condition));
  state.metricRules.forEach((rule) => nextParams.append("rule", `${rule.field}:${rule.operator}:${rule.value}:${rule.origin ?? "metric"}:${rule.sourceKey ?? ""}`));
  state.comparisonRules.forEach((rule) => nextParams.append("compare", `${rule.left}:${rule.operator}:${rule.right}:${rule.withinDays ?? ""}:${rule.origin ?? "comparison"}:${rule.sourceKey ?? ""}`));
  if (state.sortBy !== "total_score") nextParams.set("sort", state.sortBy);
  if (state.sortDirection === "asc") nextParams.set("order", "asc");
  if (state.currentPage > 1) nextParams.set("page", String(state.currentPage));
  writePatternOptions(nextParams, state.classicPattern);
  return nextParams;
}

function normalizeSearchToken(value: string | null | undefined) {
  return String(value || "")
    .trim()
    .toLowerCase()
    .replace(/[\s._-]+/g, "");
}

function buildSearchQueries(value: string) {
  const query = value.trim().toLowerCase();
  const compact = normalizeSearchToken(query);
  const aliases = SEARCH_ALIASES[compact] ?? SEARCH_ALIASES[query] ?? [];
  const allQueries = [query, compact, ...aliases.map((alias) => alias.toLowerCase()), ...aliases.map(normalizeSearchToken)];
  return uniqueValues(allQueries);
}

function formatPatternLabel(value: string | null | undefined) {
  if (!value) return "차트 상태 미분류";
  return PATTERN_LABELS[value] || value;
}

function formatCompactPatternLabel(value: string | null | undefined) {
  const label = formatPatternLabel(value);
  if (label === "20거래일 최고 종가 근처") return "20일 최고 종가 근처";
  if (label === "단기 흐름 회복 후보") return "흐름 회복 후보";
  if (label === "20·60거래일 종가 상승 추세") return "20·60일 종가 상승";
  return label;
}

function mobileSignalLabel(value: string | null | undefined) {
  const labels: Record<string, string> = {
    BULLISH_CANDIDATE: "상승형 분류",
    NEUTRAL: "중립",
    BEARISH_WATCH: "주의형 분류",
    BREAKDOWN: "범위 이탈",
  };
  return value ? labels[value] || value : "중립";
}

function primaryChartState(row: PublicSignalRow) {
  return row.primary_chart_state || row.pattern_name || "NONE";
}

function chartConditionsForRow(row: PublicSignalRow) {
  const conditions = new Set<string>((row.chart_conditions || []).filter(Boolean));
  if ((row.gap20 ?? 0) > 10 || (row.gap60 ?? 0) > 18) conditions.add("EXTENDED");
  if ((row.vol_ratio ?? 0) >= 1.5) conditions.add("VOLUME_EXPANSION");
  if ((row.atr ?? 0) >= 3.5) conditions.add("VOLATILITY_EXPANSION");
  return Array.from(conditions);
}

function formatCategoryLabel(value: string | null | undefined) {
  return formatPublicIndustryLabel(value);
}

function formatRowCategoryLabel(row: PublicSignalRow) {
  return PUBLIC_INDUSTRY_OVERRIDES_BY_CODE[row.code] || formatCategoryLabel(row.group_key);
}

function formatSortLabel(value: string, fallback?: string | null) {
  return SORT_LABELS[value] || fallback || value;
}

function numericFieldLabel(value: NumericField) {
  return NUMERIC_FIELD_OPTIONS.find((item) => item.value === value)?.label || value;
}

function defaultNumericRule(field: NumericField): NumericRule {
  const config = NUMERIC_FIELD_CONFIG[field];
  return { field, operator: config.defaultOperator, value: config.defaultValue };
}

function numericRuleDisplayValue(field: NumericField, value: number) {
  return value * (NUMERIC_FIELD_CONFIG[field].inputScale ?? 1);
}

function numericRuleInternalValue(field: NumericField, value: number) {
  return value / (NUMERIC_FIELD_CONFIG[field].inputScale ?? 1);
}

function numericRuleValueLabel(field: NumericField, value: number) {
  const config = NUMERIC_FIELD_CONFIG[field];
  const displayValue = numericRuleDisplayValue(field, value);
  const digits = Number.isInteger(displayValue) ? 0 : config.unit === "배" ? 2 : 1;
  return `${formatNumber(displayValue === 0 ? 0 : displayValue, digits)}${config.unit}`;
}

type DisplayScoreContext = {
  rsScoreByCode?: Map<string, number>;
  chartTypeScoreByCode?: Map<string, number>;
  totalScoreByCode?: Map<string, number>;
  qualityScoreByCode?: Map<string, number>;
};

function anomalyPenalty(penalty: number | null | undefined) {
  return penalty == null ? 0 : Math.max(0, penalty);
}

function anomalyPenaltyTone(penalty: number | null | undefined, maxPenalty: number): "danger" | "warning" | "muted" {
  if (penalty == null || maxPenalty <= 0) return "muted";
  if (penalty >= maxPenalty * 0.7) return "danger";
  if (penalty > 0) return "warning";
  return "muted";
}

function numericValue(row: PublicSignalRow, field: NumericField, displayScores?: DisplayScoreContext) {
  if (field === "rs_score") {
    const value = displayScores?.rsScoreByCode?.get(row.code) ?? row.rs_score;
    return typeof value === "number" && Number.isFinite(value) ? value : null;
  }
  if (field === "chart_type_score") {
    const value = displayScores?.chartTypeScoreByCode?.get(row.code) ?? row.chart_type_score;
    return typeof value === "number" && Number.isFinite(value) ? value : null;
  }
  if (field === "total_score") {
    const value = displayScores?.totalScoreByCode?.get(row.code) ?? row.total_score;
    return typeof value === "number" && Number.isFinite(value) ? value : null;
  }
  if (field === "quality_score") {
    const value = displayScores?.qualityScoreByCode?.get(row.code) ?? row.quality_score;
    return typeof value === "number" && Number.isFinite(value) ? value : null;
  }
  if (field === "current_price") {
    const direct = row.current_price;
    if (typeof direct === "number" && Number.isFinite(direct)) return direct;
    if (typeof row.ma20 === "number" && typeof row.gap20 === "number") {
      return row.ma20 * (1 + row.gap20 / 100);
    }
    return null;
  }
  if (field === "ma20_ma60_gap_pct") {
    if (typeof row.ma20 !== "number" || typeof row.ma60 !== "number" || row.ma60 === 0) return null;
    return (row.ma20 - row.ma60) / row.ma60 * 100;
  }
  const value = row[field];
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function formatMetricParts(parts: Array<{ label: string; value: number | null | undefined; digits?: number }>) {
  const visibleParts = parts.flatMap(({ label, value, digits = 1 }) =>
    typeof value === "number" && Number.isFinite(value) ? [`${label} ${formatNumber(value, digits)}`] : [],
  );
  return visibleParts.length ? visibleParts.join(" · ") : null;
}

type ScannerScoreDetailRow = {
  label: string;
  value: ReactNode;
};

function ScannerScoreDetail({ title, rows, footer }: { title: string; rows: ScannerScoreDetailRow[]; footer?: string }) {
  return (
    <div className="scanner-score-detail">
      <strong className="scanner-score-detail-title">{title}</strong>
      <dl>
        {rows.map((row) => (
          <div key={`${row.label}-${String(row.value)}`}>
            <dt>{row.label}</dt>
            <dd>{row.value}</dd>
          </div>
        ))}
      </dl>
      {footer ? <strong className="scanner-score-detail-footer">{footer}</strong> : null}
    </div>
  );
}

function qualityRawValueLabel(key: keyof PublicQualityDetailWeights, value: number) {
  if (key === "atr") return `${formatNumber(value, 2)}%`;
  return `${formatNumber(value, 2)}배`;
}

function qualityDetailRows(row: PublicSignalRow, weights: PublicQualityDetailWeights): ScannerScoreDetailRow[] {
  const labels: Record<keyof PublicQualityDetailWeights, string> = {
    atr: "14일 ATR(%)",
    vol_ratio: "거래량",
  };
  return qualityScoreBreakdown(row, weights).items.map((item) => ({
    label: labels[item.key],
    value: item.rawValue === null || item.componentScore === null || item.contribution === null
      ? "미관측"
      : `${qualityRawValueLabel(item.key, item.rawValue)} → ${formatNumber(item.componentScore, 1)}점 × ${formatNumber(item.weight, 0)}% = ${formatNumber(item.contribution, 1)}점`,
  }));
}

function weightedScoreDetail(score: number | null | undefined, weight: number) {
  if (typeof score !== "number" || !Number.isFinite(score)) return "미관측";
  return `${formatNumber(score, 1)} × ${formatNumber(weight, 0)}% = ${formatNumber(score * weight / 100, 1)}점`;
}

function ScannerHoverHint({ label, detail, children }: { label: string; detail: ReactNode; children: ReactNode }) {
  return <PublicInfoHint label={label} detail={detail}>{children}</PublicInfoHint>;
}

function evaluateNumericRule(row: PublicSignalRow, rule: NumericRule | null, displayScores?: DisplayScoreContext) {
  if (!rule) return true;
  const left = numericValue(row, rule.field, displayScores);
  if (left === null) return false;
  if (rule.operator === ">=") return left >= rule.value;
  if (rule.operator === ">") return left > rule.value;
  if (rule.operator === "<=") return left <= rule.value;
  return left < rule.value;
}

function metricChipLabel(rule: NumericRule) {
  return `${numericFieldLabel(rule.field)} ${numericRuleValueLabel(rule.field, rule.value)} ${OPERATOR_LABELS[rule.operator]}`;
}

function comparisonFieldValue(row: PublicSignalRow, field: ComparisonField) {
  if (field === "current_price") return numericValue(row, "current_price");
  const value = row[field];
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function comparisonEventDays(row: PublicSignalRow, rule: ComparisonRule) {
  const eventOperator = rule.operator === "cross_up_above" ? "cross_up" : rule.operator === "cross_down_below" ? "cross_down" : rule.operator;
  const eventKey = `${rule.left}:${eventOperator}:${rule.right}`;
  const events: Record<string, number | null | undefined> = {
    "ma5:cross_up:ma20": row.days_since_ma5_cross_ma20,
    "ma20:cross_up:ma60": row.days_since_ma20_cross_ma60,
    "current_price:cross_up:ma5": row.days_since_price_cross_above_ma5,
    "current_price:cross_up:ma20": row.days_since_price_cross_above_ma20,
    "ma5:cross_down:ma20": row.days_since_ma5_cross_down_ma20,
    "ma20:cross_down:ma60": row.days_since_ma20_cross_down_ma60,
    "current_price:cross_down:ma5": row.days_since_price_cross_below_ma5,
    "current_price:cross_down:ma20": row.days_since_price_cross_below_ma20,
  };
  const value = events[eventKey];
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function evaluateComparisonRule(row: PublicSignalRow, rule: ComparisonRule) {
  if (rule.operator.startsWith("cross_")) {
    const days = comparisonEventDays(row, rule);
    if (days === null || (rule.withinDays !== null && days > rule.withinDays)) return false;
    if (rule.operator === "cross_up_above" || rule.operator === "cross_down_below") {
      const left = comparisonFieldValue(row, rule.left);
      const right = comparisonFieldValue(row, rule.right);
      if (left === null || right === null) return false;
      return rule.operator === "cross_up_above" ? left > right : left < right;
    }
    return true;
  }
  const left = comparisonFieldValue(row, rule.left);
  const right = comparisonFieldValue(row, rule.right);
  if (left === null || right === null) return false;
  return rule.operator === ">" ? left > right : left < right;
}

function comparisonChipLabel(rule: ComparisonRule) {
  const base = `${COMPARISON_FIELD_LABELS[rule.left]} ${COMPARISON_OPERATOR_LABELS[rule.operator]} ${COMPARISON_FIELD_LABELS[rule.right]}`;
  return rule.withinDays ? `${base} · 최근 ${rule.withinDays}거래일` : base;
}

function rowStructureSummary(row: PublicSignalRow) {
  const parts: string[] = [];
  if (typeof row.gap20 === "number") parts.push(`20일선 ${row.gap20 >= 0 ? "+" : ""}${formatNumber(row.gap20, 1)}%`);
  if (typeof row.ma20 === "number" && typeof row.ma60 === "number") parts.push(row.ma20 > row.ma60 ? "20일선 > 60일선" : "20일선 < 60일선");
  if (typeof row.days_since_price_cross_above_ma20 === "number" && row.days_since_price_cross_above_ma20 <= 10) {
    parts.push(`20일선 상향 돌파 ${row.days_since_price_cross_above_ma20}일`);
  }
  return parts.slice(0, 3).join(" · ");
}

function formatSimilarityPercent(value: number) {
  return `${formatNumber(value * 100, 0)}%`;
}

function buildRowSearchText(row: PublicSignalRow) {
  return [
    row.code,
    row.name,
    row.group_key,
    formatCategoryLabel(row.group_key),
    formatRowCategoryLabel(row),
    primaryChartState(row),
    formatPatternLabel(primaryChartState(row)),
    ...chartConditionsForRow(row).map(formatPublicChartCondition),
    row.ma_status,
    row.signal_state,
    ...(row.signal_reasons || []).map(formatPublicSignalReason),
  ]
    .filter(Boolean)
    .join(" ");
}

function rowMatchesSearch(row: PublicSignalRow, queryText: string, compactQuery: string, queryVariants = buildSearchQueries(queryText)) {
  if (!queryText) return true;
  const searchText = buildRowSearchText(row).toLowerCase();
  const compactSearchText = normalizeSearchToken(searchText);
  return queryVariants.some((query) => Boolean(query) && (searchText.includes(query) || compactSearchText.includes(normalizeSearchToken(query)))) || compactSearchText.includes(compactQuery);
}

function rankSearchMatch(row: PublicSignalRow, queryText: string, compactQuery: string, queryVariants = buildSearchQueries(queryText)) {
  const code = normalizeSearchToken(row.code);
  const name = normalizeSearchToken(row.name);
  const normalizedQueries = queryVariants.map(normalizeSearchToken).filter(Boolean);
  const rawGroup = normalizeSearchToken(row.group_key);
  const group = normalizeSearchToken(formatRowCategoryLabel(row));
  const pattern = normalizeSearchToken(`${primaryChartState(row)} ${formatPatternLabel(primaryChartState(row))} ${chartConditionsForRow(row).map(formatPublicChartCondition).join(" ")}`);
  if (normalizedQueries.some((query) => code === query || name === query)) return 0;
  if (normalizedQueries.some((query) => rawGroup === query || group === query)) return 1;
  if (normalizedQueries.some((query) => group.includes(query) || (query.length >= 3 && rawGroup.includes(query)))) return 2;
  if (normalizedQueries.some((query) => code.startsWith(query) || name.startsWith(query))) return 3;
  if (normalizedQueries.some((query) => pattern.startsWith(query))) return 4;
  if (buildRowSearchText(row).toLowerCase().includes(queryText)) return 3;
  return 4;
}

function uniqueValues(values: Array<string | null | undefined>) {
  return Array.from(new Set(values.map((value) => String(value || "").trim()).filter(Boolean)));
}

function userScoreStateFromPublicSettings(
  settings: PublicParameterSettings,
  previous?: PublicUserScoreState,
): PublicUserScoreState {
  return {
    ...createDefaultUserScoreState(
      settings.mainWeights,
      settings.qualityWeights,
      settings.chartTypeScores,
    ),
    panelOpen: previous?.panelOpen ?? false,
    preset: settings.customActive.score ? "custom" : "default",
    customActive: settings.customActive.score,
  };
}

export function ScannerPage() {
  const location = useLocation();
  const [searchParams, setSearchParams] = useSearchParams();
  const initialRouteStateRef = useRef<ScannerRouteState | null>(null);
  if (initialRouteStateRef.current === null) {
    initialRouteStateRef.current = readScannerRouteState(searchParams);
  }
  const initialRouteState = initialRouteStateRef.current;
  const lastSyncedSearchRef = useRef(searchParams.toString());
  const applyingRouteStateRef = useRef(false);
  const [query, setQuery] = useState(initialRouteState.query);
  const [groupKey, setGroupKey] = useState(initialRouteState.groupKey);
  const [patternName, setPatternName] = useState(initialRouteState.patternName);
  const [classicPattern, setClassicPattern] = useState(initialRouteState.classicPattern);
  const [quickPatternRules, setQuickPatternRules] = useState<QuickPatternRule[]>(initialRouteState.quickPatternRules);
  const [selectedChartConditions, setSelectedChartConditions] = useState<string[]>(initialRouteState.selectedChartConditions);
  const [sortBy, setSortBy] = useState<SortKey>(initialRouteState.sortBy);
  const [sortDirection, setSortDirection] = useState<SortDirection>(initialRouteState.sortDirection);
  // Disclosure state is independent of the filter URL: restoring a selection
  // must not reopen long option lists and push the results below the fold.
  const [isCategoryFilterOpen, setIsCategoryFilterOpen] = useState(false);
  const categorySummaryRef = useRef<HTMLElement>(null);
  const [categoryTab, setCategoryTab] = useState<"theme" | "industry">(initialRouteState.groupKey ? "industry" : "theme");
  const [isChartFilterOpen, setIsChartFilterOpen] = useState(false);
  const [isConditionFilterOpen, setIsConditionFilterOpen] = useState(false);
  const [showAllIndustries, setShowAllIndustries] = useState(false);
  const [currentPage, setCurrentPage] = useState(initialRouteState.currentPage);
  const [conditionBuilderTab, setConditionBuilderTab] = useState<"metric" | "comparison" | "score">("metric");
  const [metricDraft, setMetricDraft] = useState<NumericRule>(() => defaultNumericRule("gap20"));
  const metricDraftConfig = NUMERIC_FIELD_CONFIG[metricDraft.field];
  const [scoreDraft, setScoreDraft] = useState<NumericRule>(() => defaultNumericRule("total_score"));
  const scoreDraftConfig = NUMERIC_FIELD_CONFIG[scoreDraft.field];
  const [metricRules, setMetricRules] = useState<NumericRule[]>(initialRouteState.metricRules);
  const [comparisonDraft, setComparisonDraft] = useState<ComparisonRule>({
    left: "current_price",
    operator: ">",
    right: "ma20",
    withinDays: null,
  });
  const [comparisonRules, setComparisonRules] = useState<ComparisonRule[]>(initialRouteState.comparisonRules);
  const initialParameterSettingsRef = useRef(readPublicParameterSettings());
  const [userScore, setUserScore] = useState<PublicUserScoreState>(
    () => userScoreStateFromPublicSettings(initialParameterSettingsRef.current),
  );
  const [anomalySettings, setAnomalySettings] = useState<PublicAnomalySimulationSettings>(
    () => initialParameterSettingsRef.current.anomaly,
  );
  const deferredQuery = useDeferredValue(query.trim().toLowerCase());
  const compactQuery = useMemo(() => normalizeSearchToken(deferredQuery), [deferredQuery]);
  const queryVariants = useMemo(() => buildSearchQueries(deferredQuery), [deferredQuery]);

  const snapshotQuery = useQuery({
    queryKey: PUBLIC_SCAN_SNAPSHOT_QUERY_KEY,
    queryFn: fetchScannerSnapshot,
  });
  const parameterDefaultsQuery = useQuery({
    queryKey: ["public", "parameter-defaults"],
    queryFn: loadStaticParameterDefaults,
    staleTime: Infinity,
    retry: false,
  });

  const rows = snapshotQuery.data?.rows ?? [];
  const snapshotMeta = snapshotQuery.data?.snapshot;
  const filters = snapshotQuery.data?.filters;
  const parameterDefaults = parameterDefaultsQuery.data ?? null;
  const parameterProfileLabel = parameterEvidenceLabel(parameterDefaults?.selection.status);
  const hasDataConnectionIssue = snapshotQuery.isError && rows.length === 0;
  const hasModelDataIssue = hasDataConnectionIssue && snapshotQuery.error instanceof DailyLeadLagDataError;
  const baselineWeights = useMemo<PublicUserScoreWeights>(
    () => ({
      lead_lag: parameterDefaults?.shortterm.score.outer.lead_lag ?? snapshotMeta?.weights?.lead_lag ?? DEFAULT_MAIN_WEIGHTS.lead_lag,
      chart_type: parameterDefaults?.shortterm.score.outer.chart_type ?? snapshotMeta?.weights?.chart_type ?? DEFAULT_MAIN_WEIGHTS.chart_type,
      trend_structure: parameterDefaults?.shortterm.score.outer.trend_structure ?? snapshotMeta?.weights?.trend_structure ?? DEFAULT_MAIN_WEIGHTS.trend_structure,
      quality: parameterDefaults?.shortterm.score.outer.quality ?? snapshotMeta?.weights?.quality ?? DEFAULT_MAIN_WEIGHTS.quality,
    }),
    [
      parameterDefaults?.shortterm.score.outer.chart_type,
      parameterDefaults?.shortterm.score.outer.lead_lag,
      parameterDefaults?.shortterm.score.outer.quality,
      parameterDefaults?.shortterm.score.outer.trend_structure,
      snapshotMeta?.weights?.chart_type,
      snapshotMeta?.weights?.lead_lag,
      snapshotMeta?.weights?.quality,
      snapshotMeta?.weights?.trend_structure,
    ],
  );
  const baselineChartTypeScores = useMemo<PublicChartTypeScores>(
    () => normalizeChartTypeScores(
      parameterDefaults?.shortterm.score.chart_type?.type_scores as Partial<PublicChartTypeScores> | undefined,
      DEFAULT_CHART_TYPE_SCORES,
    ),
    [parameterDefaults?.shortterm.score.chart_type?.type_scores],
  );
  const baselineQualityWeights = useMemo<PublicQualityDetailWeights>(
    () => ({
      atr: parameterDefaults?.shortterm.score.quality.component_weights.atr ?? DEFAULT_QUALITY_WEIGHTS.atr,
      vol_ratio: parameterDefaults?.shortterm.score.quality.component_weights.volume ?? DEFAULT_QUALITY_WEIGHTS.vol_ratio,
    }),
    [
      parameterDefaults?.shortterm.score.quality.component_weights.atr,
      parameterDefaults?.shortterm.score.quality.component_weights.volume,
    ],
  );
  const baselineAnomalySettings = useMemo<PublicAnomalySimulationSettings>(
    () => anomalySettingsFromScoreParameters(
      parameterDefaults?.anomaly.score_parameters,
      parameterDefaults?.anomaly.max_penalty ?? DEFAULT_ANOMALY_MAX_PENALTY,
      parameterDefaults?.anomaly.risk_scoring_version,
    ),
    [parameterDefaults?.anomaly.max_penalty, parameterDefaults?.anomaly.risk_scoring_version, parameterDefaults?.anomaly.score_parameters],
  );
  const anomalyProfileFingerprint = anomalySettingsProfileFingerprint(
    parameterDefaults?.selection.effective_profile_id ?? parameterDefaults?.profile_id,
    parameterDefaults?.config_fingerprint,
  );
  const deployedParameterSettings = useMemo<PublicParameterSettings>(() => ({
    mainWeights: baselineWeights,
    qualityWeights: baselineQualityWeights,
    chartTypeScores: baselineChartTypeScores,
    anomaly: baselineAnomalySettings,
    customActive: { score: false, anomaly: false },
  }), [baselineAnomalySettings, baselineChartTypeScores, baselineQualityWeights, baselineWeights]);

  useEffect(() => {
    const syncSharedParameterSettings = () => {
      const sharedSettings = readPublicParameterSettings(
        deployedParameterSettings,
        anomalyProfileFingerprint,
      );
      setUserScore((previous) => userScoreStateFromPublicSettings(sharedSettings, previous));
      setAnomalySettings(sharedSettings.anomaly);
    };
    syncSharedParameterSettings();
    window.addEventListener(PUBLIC_PARAMETER_SETTINGS_EVENT, syncSharedParameterSettings);
    window.addEventListener("storage", syncSharedParameterSettings);
    return () => {
      window.removeEventListener(PUBLIC_PARAMETER_SETTINGS_EVENT, syncSharedParameterSettings);
      window.removeEventListener("storage", syncSharedParameterSettings);
    };
  }, [anomalyProfileFingerprint, deployedParameterSettings]);

  const rsDisplayScoreByCode = useMemo(
    () => new Map(rows.map((row) => [row.code, effectiveLeadLagScore(row)])),
    [rows],
  );
  const effectiveScores = useMemo(() => new Map(rows.map((row) => [row.code,
    effectivePublicScore(row, {
      mainWeights: userScore.customActive ? userScore.mainWeights : baselineWeights,
      qualityWeights: userScore.customActive ? userScore.qualityWeights : baselineQualityWeights,
      chartTypeScores: userScore.customActive ? userScore.chartTypeScores : baselineChartTypeScores,
      anomaly: anomalySettings,
      customActive: { score: userScore.customActive, anomaly: false },
    }),
  ])), [anomalySettings, baselineChartTypeScores, baselineQualityWeights, baselineWeights, rows, userScore]);
  const anomalyPenaltyByCode = useMemo(
    () => new Map([...effectiveScores].map(([code, score]) => [code, score.anomalyPenalty])), [effectiveScores]);
  const displayTotalScoreByCode = useMemo(
    () => new Map([...effectiveScores].map(([code, score]) => [code, score.totalScore])), [effectiveScores]);
  const qualityScoreByCode = useMemo(
    () => new Map([...effectiveScores].map(([code, score]) => [code, score.qualityScore])), [effectiveScores]);
  const chartTypeScoreByCode = useMemo(
    () => new Map([...effectiveScores].map(([code, score]) => [code, score.chartTypeScore])), [effectiveScores]);
  const derivedScoreByCode = displayTotalScoreByCode;
  const currentPrimaryScoreLabel = userScore.customActive ? "사용자 점수" : "비교점수";
  const activeMainWeights = userScore.customActive ? userScore.mainWeights : baselineWeights;
  const activeQualityWeights = userScore.customActive ? userScore.qualityWeights : baselineQualityWeights;
  const includeUserScore = userScore.customActive;
  const sortKeyOptions = useMemo(() => [...PRIMARY_SORT_KEYS, ...(includeUserScore ? ["user_score"] : []), "anomaly_penalty"] as SortKey[], [includeUserScore]);

  useEffect(() => {
    // Keep the default scanner order aligned with the active score basis.
    if (userScore.customActive && sortBy === "total_score") {
      setSortBy("user_score");
      setSortDirection("desc");
      return;
    }
    if (!userScore.customActive && sortBy === "user_score") {
      setSortBy("total_score");
      setSortDirection("desc");
    }
  }, [sortBy, userScore.customActive]);

  useEffect(() => {
    const currentSearch = searchParams.toString();
    if (currentSearch === lastSyncedSearchRef.current) return;

    applyingRouteStateRef.current = true;
    lastSyncedSearchRef.current = currentSearch;
    const routeState = readScannerRouteState(searchParams);
    setQuery(routeState.query);
    setGroupKey(routeState.groupKey);
    setPatternName(routeState.patternName);
    setClassicPattern(routeState.classicPattern);
    setQuickPatternRules(routeState.quickPatternRules);
    setSelectedChartConditions(routeState.selectedChartConditions);
    setMetricRules(routeState.metricRules);
    setComparisonRules(routeState.comparisonRules);
    setSortBy(routeState.sortBy);
    setSortDirection(routeState.sortDirection);
    setCurrentPage(routeState.currentPage);
  }, [searchParams]);

  useEffect(() => {
    if (applyingRouteStateRef.current) {
      applyingRouteStateRef.current = false;
      return;
    }

    const nextParams = writeScannerRouteState({
      query,
      groupKey,
      patternName,
      classicPattern,
      quickPatternRules,
      selectedChartConditions,
      metricRules,
      comparisonRules,
      sortBy,
      sortDirection,
      currentPage,
    });
    const nextSearch = nextParams.toString();
    if (nextSearch === searchParams.toString()) {
      lastSyncedSearchRef.current = nextSearch;
      return;
    }
    lastSyncedSearchRef.current = nextSearch;
    setSearchParams(nextParams, { replace: true });
  }, [
    currentPage,
    classicPattern,
    comparisonRules,
    groupKey,
    metricRules,
    patternName,
    query,
    quickPatternRules,
    searchParams,
    selectedChartConditions,
    setSearchParams,
    sortBy,
    sortDirection,
  ]);

  useEffect(() => {
    if (!sortKeyOptions.includes(sortBy)) {
      setSortBy("total_score");
    }
  }, [sortBy, sortKeyOptions]);

  useEffect(() => {
    if (!(["EARLY_TURN", "TIGHT_BASE"].includes(patternName))) return;
    setSelectedChartConditions((current) => current.includes("VOLATILITY_EXPANSION")
      ? current.filter((condition) => condition !== "VOLATILITY_EXPANSION")
      : current);
  }, [patternName]);

  const baseFilteredRows = useMemo(() => {
    return [...rows]
      .filter((row) => {
        if (groupKey && (row.group_key || "") !== groupKey) return false;
        if (patternName && primaryChartState(row) !== patternName) return false;
        if (!quickPatternRules.every((rule) => primaryChartState(row) === rule.patternName)) return false;
        if (selectedChartConditions.length) {
          const rowConditions = chartConditionsForRow(row);
          if (!selectedChartConditions.every((condition) => rowConditions.includes(condition))) return false;
        }
        if (!rowMatchesSearch(row, deferredQuery, compactQuery, queryVariants)) return false;
        if (!metricRules.every((rule) => evaluateNumericRule(row, rule, {
          rsScoreByCode: rsDisplayScoreByCode,
          chartTypeScoreByCode,
          totalScoreByCode: displayTotalScoreByCode,
          qualityScoreByCode,
        }))) return false;
        if (!comparisonRules.every((rule) => evaluateComparisonRule(row, rule))) return false;
        return true;
      })
      .sort((left, right) => {
        if (deferredQuery) {
          const rankDelta = rankSearchMatch(left, deferredQuery, compactQuery, queryVariants) - rankSearchMatch(right, deferredQuery, compactQuery, queryVariants);
          if (rankDelta !== 0) return rankDelta;
        }
        if (sortBy === "user_score") {
          const delta = (derivedScoreByCode.get(right.code) ?? Number.NEGATIVE_INFINITY) - (derivedScoreByCode.get(left.code) ?? Number.NEGATIVE_INFINITY);
          const directedDelta = sortDirection === "asc" ? -delta : delta;
          if (Number.isFinite(directedDelta) && directedDelta !== 0) return directedDelta;
          return left.code.localeCompare(right.code);
        }
        if (sortBy === "anomaly_penalty") {
          const leftPenalty = anomalyPenaltyByCode.get(left.code);
          const rightPenalty = anomalyPenaltyByCode.get(right.code);
          if (leftPenalty == null && rightPenalty == null) return left.code.localeCompare(right.code);
          if (leftPenalty == null) return 1;
          if (rightPenalty == null) return -1;
          const delta = rightPenalty - leftPenalty;
          const directedDelta = sortDirection === "asc" ? -delta : delta;
          return directedDelta || left.code.localeCompare(right.code);
        }
        const rightValue =
          sortBy === "rs_score"
            ? rsDisplayScoreByCode.get(right.code) ?? SORT_ACCESSORS.rs_score(right)
            : sortBy === "total_score"
              ? displayTotalScoreByCode.get(right.code) ?? SORT_ACCESSORS.total_score(right)
              : sortBy === "chart_type_score" ? chartTypeScoreByCode.get(right.code) ?? SORT_ACCESSORS.chart_type_score(right)
              : sortBy === "quality_score" ? qualityScoreByCode.get(right.code) ?? SORT_ACCESSORS.quality_score(right)
              : (SORT_ACCESSORS[sortBy] ?? SORT_ACCESSORS.total_score)(right);
        const leftValue =
          sortBy === "rs_score"
            ? rsDisplayScoreByCode.get(left.code) ?? SORT_ACCESSORS.rs_score(left)
            : sortBy === "total_score"
              ? displayTotalScoreByCode.get(left.code) ?? SORT_ACCESSORS.total_score(left)
              : sortBy === "chart_type_score" ? chartTypeScoreByCode.get(left.code) ?? SORT_ACCESSORS.chart_type_score(left)
              : sortBy === "quality_score" ? qualityScoreByCode.get(left.code) ?? SORT_ACCESSORS.quality_score(left)
              : (SORT_ACCESSORS[sortBy] ?? SORT_ACCESSORS.total_score)(left);
        const delta = rightValue - leftValue;
        const directedDelta = sortDirection === "asc" ? -delta : delta;
        if (Number.isFinite(directedDelta) && directedDelta !== 0) return directedDelta;
        return left.code.localeCompare(right.code);
      });
  }, [anomalyPenaltyByCode, chartTypeScoreByCode, compactQuery, comparisonRules, deferredQuery, derivedScoreByCode, displayTotalScoreByCode, groupKey, metricRules, patternName, qualityScoreByCode, queryVariants, quickPatternRules, rows, rsDisplayScoreByCode, selectedChartConditions, sortBy, sortDirection]);

  const patternScan = usePatternScan(baseFilteredRows, classicPattern, String(snapshotQuery.dataUpdatedAt));
  const filteredRows = useMemo(() => classicPattern.kind
    ? baseFilteredRows.filter((row) => Boolean(matchingPattern(patternScan.results.get(row.code), classicPattern)))
    : baseFilteredRows, [baseFilteredRows, classicPattern, patternScan.results]);

  const paginationResetKey = useMemo(
    () =>
      JSON.stringify({
        deferredQuery,
        groupKey,
        patternName,
        classicPattern,
        quickPatternRules,
        selectedChartConditions,
        metricRules,
        comparisonRules,
        sortBy,
        sortDirection,
        userScore: userScore.customActive
          ? {
              preset: userScore.preset,
              mainWeights: userScore.mainWeights,
              qualityWeights: userScore.qualityWeights,
            }
          : "default",
      }),
    [classicPattern, comparisonRules, deferredQuery, groupKey, metricRules, patternName, quickPatternRules, selectedChartConditions, sortBy, sortDirection, userScore.customActive, userScore.mainWeights, userScore.preset, userScore.qualityWeights],
  );
  const previousPaginationResetKeyRef = useRef<string | null>(null);

  useEffect(() => {
    if (previousPaginationResetKeyRef.current === null) {
      previousPaginationResetKeyRef.current = paginationResetKey;
      return;
    }
    if (previousPaginationResetKeyRef.current === paginationResetKey) return;
    previousPaginationResetKeyRef.current = paginationResetKey;
    setCurrentPage(1);
  }, [paginationResetKey]);

  const groupCounts = useMemo(() => {
    const counts = new Map<string, number>();
    rows.forEach((row) => {
      const key = String(row.group_key || "").trim();
      if (!key) return;
      counts.set(key, (counts.get(key) || 0) + 1);
    });
    return Array.from(counts.entries())
      .map(([value, count]) => ({ value, count }))
      .sort((left, right) => {
        if (right.count !== left.count) return right.count - left.count;
        return formatCategoryLabel(left.value).localeCompare(formatCategoryLabel(right.value), "ko");
      });
  }, [rows]);
  const populatedGroups = groupCounts.map((group) => group.value);
  const industryOptions = uniqueValues([...(filters?.industry_options ?? []), ...(filters?.group_keys ?? []), ...populatedGroups]);
  const compactIndustryButtons = groupCounts.filter((group, index) => index < INDUSTRY_COLLAPSED_LIMIT || group.value === groupKey);
  const visibleIndustryButtons = showAllIndustries ? groupCounts : compactIndustryButtons;
  const selectedTheme = TOPIC_QUICK_SEARCHES.find((topic) => normalizeSearchToken(query) === normalizeSearchToken(topic.query));
  const matchedIndustry = deferredQuery
    ? industryOptions.find((industry) => normalizeSearchToken(industry) === compactQuery || normalizeSearchToken(industry).includes(compactQuery))
    : null;
  const matchedIndustryLabel = matchedIndustry ? formatCategoryLabel(matchedIndustry) : null;
  const isKnownEmptyIndustry = Boolean(deferredQuery && matchedIndustry && filteredRows.length === 0);
  const totalPages = Math.max(1, Math.ceil(filteredRows.length / SCANNER_PAGE_SIZE));
  const safePage = Math.min(currentPage, totalPages);
  const pageStart = (safePage - 1) * SCANNER_PAGE_SIZE;
  const visibleRows = filteredRows.slice(pageStart, pageStart + SCANNER_PAGE_SIZE);
  const pageNumbers = useMemo(() => {
    const windowStart = Math.max(1, Math.min(safePage - Math.floor(PAGE_NUMBER_WINDOW / 2), totalPages - PAGE_NUMBER_WINDOW + 1));
    const windowEnd = Math.min(totalPages, windowStart + PAGE_NUMBER_WINDOW - 1);
    return Array.from({ length: windowEnd - windowStart + 1 }, (_, index) => windowStart + index);
  }, [safePage, totalPages]);
  const chartTypeOptions = uniqueValues([...(filters?.primary_chart_states ?? []), ...(filters?.pattern_names ?? []), ...CHART_TYPE_VALUES]).filter((value) =>
    CHART_TYPE_VALUES.includes(value),
  );
  const chartConditionOptions = uniqueValues([...(filters?.chart_condition_options ?? []), ...DEFAULT_CHART_CONDITIONS]).filter(
    (value) => DEFAULT_CHART_CONDITIONS.includes(value),
  );
  const appliedPresetKeys = new Set(CHART_FILTER_PRESETS.filter((preset) => {
    const hasPattern = !preset.patternName || quickPatternRules.some((rule) => rule.sourceKey === preset.key && rule.patternName === preset.patternName);
    const hasChartConditions = (preset.chartConditions ?? []).every((condition) => selectedChartConditions.includes(condition));
    const hasMetricRules = preset.metricRules.every((rule) => metricRules.some((candidate) => (
      candidate.origin === "quick"
      && candidate.sourceKey === preset.key
      && candidate.field === rule.field
      && candidate.operator === rule.operator
      && candidate.value === rule.value
    )));
    const hasComparisonRules = preset.comparisonRules.every((rule) => comparisonRules.some((candidate) => (
      candidate.origin === "quick"
      && candidate.sourceKey === preset.key
      && candidate.left === rule.left
      && candidate.operator === rule.operator
      && candidate.right === rule.right
      && candidate.withinDays === rule.withinDays
    )));
    return hasPattern && hasChartConditions && hasMetricRules && hasComparisonRules;
  }).map((preset) => preset.key));
  const activeQuickPreset = CHART_FILTER_PRESETS.find((preset) => appliedPresetKeys.has(preset.key));
  const quickMetricConditionCount = metricRules.filter((rule) => rule.origin === "quick").length;
  const quickComparisonConditionCount = comparisonRules.filter((rule) => rule.origin === "quick").length;
  const quickConditionCount = quickPatternRules.length
    || selectedChartConditions.length
    || quickMetricConditionCount
    || quickComparisonConditionCount
    ? 1
    : 0;
  const scoreConditionCount = metricRules.filter((rule) => rule.origin === "score").length;
  const metricConditionCount = metricRules.filter((rule) => rule.origin !== "quick" && rule.origin !== "score").length;
  const comparisonConditionCount = comparisonRules.filter((rule) => rule.origin !== "quick").length;
  const conditionFilterCount = metricConditionCount + scoreConditionCount + comparisonConditionCount;
  const clearQuickFilter = () => {
    setQuickPatternRules([]);
    setSelectedChartConditions([]);
    setMetricRules((prev) => prev.filter((rule) => rule.origin !== "quick"));
    setComparisonRules((prev) => prev.filter((rule) => rule.origin !== "quick"));
  };
  const activeChips = [
    classicPattern.kind ? { key: "classic-pattern", label: `모양: ${CLASSIC_PATTERN_LABELS[classicPattern.kind]} · ${classicPattern.lookback}봉 / 최근 ${classicPattern.recent}봉${classicPattern.volume ? " · 거래량 1.5배" : ""}`, sourceLabel: "패턴", tone: "chart" as const, clear: () => setClassicPattern({ ...DEFAULT_PATTERN_OPTIONS }) } : null,
    groupKey ? { key: "group", label: `산업군: ${formatCategoryLabel(groupKey)}`, sourceLabel: "종목", tone: "stock" as const, clear: () => setGroupKey("") } : null,
    deferredQuery ? { key: "query", label: `검색: ${query}`, sourceLabel: "종목", tone: "stock" as const, clear: () => setQuery("") } : null,
    patternName ? { key: "pattern", label: `차트 유형: ${formatPatternLabel(patternName)}`, sourceLabel: "차트", tone: "chart" as const, clear: () => setPatternName("") } : null,
    activeQuickPreset ? {
      key: `quick-preset-${activeQuickPreset.key}`,
      label: activeQuickPreset.label,
      sourceLabel: "빠른",
      tone: "quick" as const,
      clear: clearQuickFilter,
    } : null,
    ...(!activeQuickPreset ? selectedChartConditions : []).map((condition) => ({
      key: `condition-${condition}`,
      label: formatPublicChartCondition(condition),
      sourceLabel: "빠른",
      tone: "quick" as const,
      clear: clearQuickFilter,
    })),
    ...metricRules.filter((rule) => rule.origin !== "quick").map((rule, index) => {
      const tone: ConditionTone = rule.origin === "score" ? "score" : "metric";
      const sourceLabel = tone === "score" ? "점수" : "수치";
      return { key: `metric-${index}`, label: metricChipLabel(rule), sourceLabel, tone, clear: () => setMetricRules((prev) => prev.filter((candidate) => candidate !== rule)) };
    }),
    ...comparisonRules.filter((rule) => rule.origin !== "quick").map((rule, index) => ({
      key: `compare-${index}`,
      label: comparisonChipLabel(rule),
      sourceLabel: "선 관계",
      tone: "comparison" as ConditionTone,
      clear: () => setComparisonRules((prev) => prev.filter((candidate) => candidate !== rule)),
    })),
    userScore.customActive
      ? {
          key: "user-score",
          label: `사용자 기준 점수: ${USER_SCORE_PRESETS.find((item) => item.value === userScore.preset)?.label || "직접 조정"}`,
          sourceLabel: "점수 설정",
          tone: "score" as const,
          clear: () => {
            setUserScore((prev) => ({
              ...createDefaultUserScoreState(
                baselineWeights,
                baselineQualityWeights,
                baselineChartTypeScores,
              ),
              panelOpen: prev.panelOpen,
            }));
            setSortBy("total_score");
            setSortDirection("desc");
          },
        }
      : null,
  ].filter((chip): chip is ActiveFilterChip => Boolean(chip));
  const hasResettableState = Boolean(
    query.trim() ||
      classicPattern.kind ||
      groupKey ||
      patternName ||
      quickPatternRules.length ||
      selectedChartConditions.length ||
      metricRules.length ||
      comparisonRules.length ||
      sortBy !== "total_score" ||
      sortDirection !== "desc" ||
      userScore.customActive,
  );
  const scannerEmptyDescription = snapshotQuery.isLoading
    ? "데이터를 불러오는 중입니다."
    : classicPattern.kind && patternScan.running
      ? "공개 일봉을 검사하고 있습니다. 아직 읽지 않은 종목은 검색 결과에 포함되지 않습니다."
    : classicPattern.kind && patternScan.paused
      ? "패턴 검사가 중지되었습니다. 남은 자료 검사를 재개하거나 모양 필터를 해제하세요."
    : hasModelDataIssue
      ? "선행·후행 일봉 분석으로 다시 계산한 자료가 필요합니다. 구형 RS 결과는 대신 표시하지 않습니다."
    : hasDataConnectionIssue
      ? "잠시 후 다시 확인해주세요."
      : "검색어나 필터를 바꿔 다시 확인해보세요.";
  const showResultCounts = !snapshotQuery.isLoading && !hasDataConnectionIssue && !(classicPattern.kind && patternScan.running);

  const resolvedScannerEmptyDescription =
    isKnownEmptyIndustry && matchedIndustryLabel
      ? `${matchedIndustryLabel} 산업군은 현재 종목검색 결과가 없습니다.`
      : scannerEmptyDescription;
  const stockDetailReturnLocation = `${location.pathname}${location.search}${location.hash}`;
  const stockDetailState = (row: PublicSignalRow) => {
    const scoreContext = { rsScoreByCode: rsDisplayScoreByCode, chartTypeScoreByCode, totalScoreByCode: displayTotalScoreByCode, qualityScoreByCode };
    const values = metricRules.map((rule) => {
      const actual = numericValue(row, rule.field, scoreContext);
      return { label: metricChipLabel(rule), value: actual === null ? "미관측" : numericRuleValueLabel(rule.field, actual) };
    });
    comparisonRules.forEach((rule) => {
      const left = comparisonFieldValue(row, rule.left);
      const right = comparisonFieldValue(row, rule.right);
      const days = comparisonEventDays(row, rule);
      values.push({ label: comparisonChipLabel(rule), value: `${left === null ? "미관측" : formatNumber(left, 2)} / ${right === null ? "미관측" : formatNumber(right, 2)}${rule.operator.startsWith("cross_") && days !== null ? ` · ${days}거래일 전` : ""}` });
    });
    if (patternName || quickPatternRules.length || selectedChartConditions.length) {
      values.push({ label: "차트 유형", value: formatPatternLabel(primaryChartState(row)) });
      (["gap20", "pullback20", "rebound20", "slope20", "slope60", "breakout_proximity_pct", "box_width_pct", "atr", "vol_ratio"] as NumericField[]).forEach((field) => {
        if (metricRules.some((rule) => rule.field === field)) return;
        const actual = numericValue(row, field, scoreContext);
        if (actual !== null) values.push({ label: numericFieldLabel(field), value: numericRuleValueLabel(field, actual) });
      });
    }
    const matchedShape = matchingPattern(patternScan.results.get(row.code), classicPattern);
    if (matchedShape) {
      values.push({ label: "실제 일봉 모양", value: `${CLASSIC_PATTERN_LABELS[matchedShape.kind]} · ${patternStageLabel(matchedShape)}` });
      values.push({ label: "패턴 데이터 기준", value: displayPatternDate(matchedShape.asOf) });
      values.push({ label: "극점 인식 가능일", value: displayPatternDate(matchedShape.knownAt) });
    }
    return {
      from: stockDetailReturnLocation,
      scannerMatch: activeChips.length ? { code: row.code, scannedAt: row.scanned_at ?? null, conditions: activeChips.map((chip) => chip.label), values } : null,
    };
  };
  const stockFullChartPath = (code: string) => {
    const shapeQuery = writePatternOptions(new URLSearchParams(), classicPattern).toString();
    return `/stocks/${code}${shapeQuery ? `?${shapeQuery}` : ""}`;
  };
  const applyChartPreset = (preset: ChartFilterPreset) => {
    if (appliedPresetKeys.has(preset.key)) return;
    setQuickPatternRules(preset.patternName
      ? [{ sourceKey: preset.key, patternName: preset.patternName }]
      : []);
    setSelectedChartConditions(preset.chartConditions ?? []);
    setMetricRules((prev) => [
      ...prev.filter((rule) => rule.origin !== "quick"),
      ...preset.metricRules.map((rule) => ({ ...rule, origin: "quick" as const, sourceKey: preset.key })),
    ]);
    setComparisonRules((prev) => [
      ...prev.filter((rule) => rule.origin !== "quick"),
      ...preset.comparisonRules.map((rule) => ({ ...rule, origin: "quick" as const, sourceKey: preset.key })),
    ]);
  };

  const applyQuickChartCondition = (condition: string) => {
    const isOnlyActiveQuickFilter = selectedChartConditions.length === 1
      && selectedChartConditions[0] === condition
      && quickPatternRules.length === 0
      && quickMetricConditionCount === 0
      && quickComparisonConditionCount === 0;
    setQuickPatternRules([]);
    setSelectedChartConditions(isOnlyActiveQuickFilter ? [] : [condition]);
    setMetricRules((prev) => prev.filter((rule) => rule.origin !== "quick"));
    setComparisonRules((prev) => prev.filter((rule) => rule.origin !== "quick"));
  };

  const clearAllFilters = () => {
    setQuery("");
    setGroupKey("");
    setPatternName("");
    setClassicPattern({ ...DEFAULT_PATTERN_OPTIONS });
    setQuickPatternRules([]);
    setSelectedChartConditions([]);
    setSortBy("total_score");
    setSortDirection("desc");
    setMetricRules([]);
    setComparisonRules([]);
  };

  const renderSortHeader = (field: SortKey, label: string) => {
    const active = sortBy === field;
    const nextDirection: SortDirection = active && sortDirection === "desc" ? "asc" : "desc";
    const nextDirectionLabel = nextDirection === "asc" ? "낮은 순" : "높은 순";
    return (
      <button
        type="button"
        className={active ? "table-sort-button is-active" : "table-sort-button"}
        aria-label={`${label} ${nextDirectionLabel}으로 정렬`}
        aria-pressed={active}
        onClick={() => {
          setSortBy(field);
          setSortDirection(nextDirection);
        }}
      >
        <span>{label}</span>
        {active ? <span aria-hidden="true">{sortDirection === "desc" ? "↓" : "↑"}</span> : null}
      </button>
    );
  };

  const mobileSortLabels: Partial<Record<SortKey, string>> = {
    total_score: "비교점수",
    user_score: "사용자 점수",
    rs_score: "선행·후행",
    quality_score: "거래 품질",
    chart_type_score: "차트 유형",
    trend_structure_score: "추세·위치",
    anomaly_penalty: "공매도 감점",
  };
  const mobileSortKeyOptions = sortKeyOptions.filter((key) => (
    userScore.customActive ? key !== "total_score" : key !== "user_score"
  ));
  const mobileSortControls = (
    <div className="scanner-mobile-sort-controls" aria-label="검색 결과 정렬">
      <label>
        <span>정렬</span>
        <select
          value={sortBy}
          onChange={(event) => {
            const nextSort = event.target.value as SortKey;
            setSortBy(nextSort);
            setSortDirection("desc");
            setCurrentPage(1);
          }}
        >
          {mobileSortKeyOptions.map((key) => (
            <option key={key} value={key}>{mobileSortLabels[key] || formatSortLabel(key)}</option>
          ))}
        </select>
      </label>
      <button
        type="button"
        aria-label={sortDirection === "desc" ? "낮은 순으로 변경" : "높은 순으로 변경"}
        onClick={() => {
          setSortDirection((current) => (current === "desc" ? "asc" : "desc"));
          setCurrentPage(1);
        }}
      >
        {sortDirection === "desc" ? "높은 순" : "낮은 순"}
      </button>
    </div>
  );

  return (
    <div className="page-grid">
      <PageMeta
        title="한국 주식 종목검색 | K Stock"
        description="한국 주식 종목을 코드, 이름, 산업군, 차트 유형, 변동성 필터로 검색하고 공개 스냅샷 기준으로 비교합니다."
      />
      <Panel title="" hideHeader className="scanner-page-panel">
        <PublicControlShell
          className="scanner-public-control-shell"
          search={(
            <section className="scanner-command" aria-label="종목 검색">
              <div className="scanner-command-main">
                <div className="field-block scanner-search-field">
                  <div className="scanner-search-heading">
                    <label htmlFor="scanner-search-input">종목명·코드·키워드</label>
                  </div>
                  <div className="scanner-search-input-row">
                    <input
                      id="scanner-search-input"
                      value={query}
                      onChange={(event) => setQuery(event.target.value)}
                      placeholder="예: 삼성전자, 005930, 조선"
                      aria-label="종목명·코드·테마 검색"
                      autoComplete="off"
                    />
                    {hasResettableState ? (
                      <button type="button" onClick={clearAllFilters}>
                        초기화
                      </button>
                    ) : null}
                  </div>
                </div>
              </div>
            </section>
          )}
          meta={(
            <div className="scanner-toolbar-meta" aria-live="polite">
              {showResultCounts ? (
                <SignalSnapshotStrip rows={filteredRows} snapshotMeta={snapshotMeta} />
              ) : null}
              <span className="scanner-toolbar-context">
                <PublicInfoHint
                  label="선행·후행 기준"
                  detail="일봉의 1~5거래일 시차와 이벤트 이후 반응으로 계산합니다. 실시간 신호나 상승확률은 아닙니다."
                >
                  <span>일봉 선행·후행</span>
                </PublicInfoHint>
                <span aria-hidden="true">·</span>
                <span>{parameterProfileLabel}</span>
              </span>
            </div>
          )}
          notices={hasDataConnectionIssue && !hasModelDataIssue ? <p className="scanner-control-notice is-warning">공개 데이터를 확인 중입니다.</p> : null}
          headerChildren={(
            <>
              {activeChips.length ? (
                <div className="scanner-selection-summary">
                  <span className="scanner-selection-count">적용 조건 <strong>{activeChips.length}</strong></span>
                  <div className="scanner-chip-row" aria-label="적용된 검색 조건">
                    {activeChips.map((chip) => (
                      <button
                        key={chip.key}
                        type="button"
                        data-tone={chip.tone}
                        aria-label={`${chip.sourceLabel} · ${chip.label} 해제`}
                        onClick={chip.clear}
                      >
                        <span className="scanner-chip-label">{chip.label}</span>
                        <span className="scanner-chip-remove" aria-hidden="true">×</span>
                      </button>
                    ))}
                  </div>
                </div>
              ) : null}
              <section className="scanner-representative-presets" aria-label="빠른 조건">
                <div className="scanner-representative-heading">
                  <strong>빠른 조건</strong>
                  <span>{quickConditionCount ? "1개 적용 중 · 다른 조건 선택 시 교체" : "하나 선택 · 세부 조건은 추가"}</span>
                </div>
                <div className="scanner-preset-row scanner-chart-filter-presets">
                  {CHART_FILTER_PRESETS.map((preset) => (
                    <PublicInfoHint key={preset.key} label={preset.label} detail={preset.detail} focusable={false} touchEnabled={false}>
                      <button
                        type="button"
                        className={appliedPresetKeys.has(preset.key) ? "is-active" : ""}
                        aria-label={`${preset.label}. ${preset.detail}`}
                        aria-pressed={appliedPresetKeys.has(preset.key)}
                        onClick={() => applyChartPreset(preset)}
                      >
                        {preset.label}
                      </button>
                    </PublicInfoHint>
                  ))}
                </div>
                <div className="scanner-preset-row scanner-trade-filter-presets">
                  {chartConditionOptions.map((condition) => {
                    const active = !activeQuickPreset && selectedChartConditions.includes(condition);
                    const label = formatPublicChartCondition(condition);
                    const detail = CHART_CONDITION_HELP[condition] || "차트 유형과 함께 확인하는 보조 조건입니다.";
                    const disabled = condition === "VOLATILITY_EXPANSION" && ["EARLY_TURN", "TIGHT_BASE"].includes(patternName);
                    return (
                      <PublicInfoHint key={condition} label={label} detail={detail} focusable={false} touchEnabled={false}>
                        <button
                          type="button"
                          aria-label={`${label}. ${detail}`}
                          className={active ? "is-active" : ""}
                          aria-pressed={active}
                          disabled={disabled}
                          title={disabled ? "선택한 차트 유형의 변동성 범위와 함께 사용할 수 없습니다." : undefined}
                          onClick={() => applyQuickChartCondition(condition)}
                        >
                          {label}
                        </button>
                      </PublicInfoHint>
                    );
                  })}
                </div>
              </section>
            </>
          )}
          mobileSort={mobileSortControls}
        >

          <details
            className="scanner-advanced-panel scanner-category-filter-panel"
            open={isCategoryFilterOpen}
            onToggle={(event) => setIsCategoryFilterOpen(event.currentTarget.open)}
            onKeyDown={(event) => {
              if (event.key !== "Escape" || !isCategoryFilterOpen) return;
              event.preventDefault();
              setIsCategoryFilterOpen(false);
              categorySummaryRef.current?.focus();
            }}
          >
            <summary ref={categorySummaryRef} aria-label={`테마·산업군 ${isCategoryFilterOpen ? "접기" : "펼치기"}`}>
              <span className="scanner-section-summary-title">테마·산업군</span>
              <span className={`scanner-section-value${selectedTheme || groupKey ? " is-selected" : ""}`}>
                {[selectedTheme ? `테마: ${selectedTheme.label}` : "", groupKey ? `산업군: ${formatCategoryLabel(groupKey)}` : ""].filter(Boolean).join(" · ") || "전체"}
              </span>
            </summary>
            <div className="scanner-workbench-panel">
              <div
                className="scanner-category-tabs"
                role="tablist"
                aria-label="테마·산업군 분류"
                onKeyDown={(event) => {
                  if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
                  const tabs = Array.from(event.currentTarget.querySelectorAll<HTMLButtonElement>('[role="tab"]'));
                  const current = tabs.indexOf(document.activeElement as HTMLButtonElement);
                  if (current < 0) return;
                  const next = event.key === "Home" ? 0 : event.key === "End" ? tabs.length - 1
                    : (current + (event.key === "ArrowRight" ? 1 : -1) + tabs.length) % tabs.length;
                  event.preventDefault();
                  tabs[next].focus();
                  tabs[next].click();
                }}
              >
                <button
                  type="button"
                  role="tab"
                  id="scanner-category-tab-theme"
                  aria-selected={categoryTab === "theme"}
                  aria-controls="scanner-theme-options"
                  tabIndex={categoryTab === "theme" ? 0 : -1}
                  onClick={() => setCategoryTab("theme")}
                >
                  테마{selectedTheme ? <span className="scanner-category-applied">1</span> : null}
                </button>
                <button
                  type="button"
                  role="tab"
                  id="scanner-category-tab-industry"
                  aria-selected={categoryTab === "industry"}
                  aria-controls="scanner-industry-panel"
                  tabIndex={categoryTab === "industry" ? 0 : -1}
                  onClick={() => setCategoryTab("industry")}
                >
                  산업군{groupKey ? <span className="scanner-category-applied">1</span> : null}
                </button>
              </div>
              <div
                id="scanner-theme-options"
                className="scanner-category-options"
                role="tabpanel"
                aria-labelledby="scanner-category-tab-theme"
                hidden={categoryTab !== "theme"}
                tabIndex={0}
              >
                <p className="scanner-category-help">테마를 고르면 검색창에 반영됩니다. 산업군도 선택하면 두 조건을 모두 적용합니다.</p>
                <div className="scanner-topic-buttons" role="group" aria-label="테마 선택">
                  {TOPIC_QUICK_SEARCHES.map((topic) => (
                    <button
                      key={topic.query}
                      type="button"
                      className={selectedTheme?.query === topic.query ? "is-active" : ""}
                      aria-pressed={selectedTheme?.query === topic.query}
                      onClick={() => setQuery(topic.query)}
                    >
                      <strong>{topic.label}</strong>
                    </button>
                  ))}
                </div>
              </div>
              <div
                id="scanner-industry-panel"
                className="scanner-category-options"
                role="tabpanel"
                aria-labelledby="scanner-category-tab-industry"
                hidden={categoryTab !== "industry"}
                tabIndex={0}
              >
                <p className="scanner-category-help">하나의 산업군으로 좁힙니다. 개수는 다른 조건을 적용하기 전의 전체 종목 수입니다.</p>
              <div className="scanner-topic-buttons" id="scanner-industry-options" role="group" aria-label="산업군 선택">
                {visibleIndustryButtons.map(({ value: industry, count }) => (
                  <button
                    key={industry}
                    type="button"
                    className={groupKey === industry ? "is-active" : ""}
                    aria-pressed={groupKey === industry}
                    onClick={() => setGroupKey((current) => current === industry ? "" : industry)}
                  >
                    <strong>{formatCategoryLabel(industry)}</strong>
                    <span>{`${formatInteger(count)}개`}</span>
                  </button>
                ))}
                {groupCounts.length > INDUSTRY_COLLAPSED_LIMIT ? (
                  <button
                    type="button"
                    className="scanner-industry-more"
                    aria-expanded={showAllIndustries}
                    aria-controls="scanner-industry-options"
                    onClick={() => setShowAllIndustries((value) => !value)}
                  >
                    <strong>{showAllIndustries ? "간단히 보기" : `전체 ${formatInteger(groupCounts.length)}개 보기`}</strong>
                    <span>{showAllIndustries ? "접기" : `+${formatInteger(groupCounts.length - compactIndustryButtons.length)}개`}</span>
                  </button>
                ) : null}
              </div>
              </div>
            </div>
          </details>

        <PatternFilterPanel options={classicPattern} onChange={setClassicPattern} />
        {classicPattern.kind && !snapshotQuery.isLoading ? <PatternProgress scan={patternScan} matchCount={filteredRows.length} /> : null}

        <details
          className="scanner-advanced-panel scanner-chart-filter-panel"
          open={isChartFilterOpen}
          onToggle={(event) => setIsChartFilterOpen(event.currentTarget.open)}
        >
          <summary aria-label={`차트 유형 ${isChartFilterOpen ? "접기" : "펼치기"}`}>
            <span className="scanner-section-summary-title">차트 유형</span>
            <span className={`scanner-section-value${patternName ? " is-selected" : ""}`}>{patternName ? formatPatternLabel(patternName) : "전체"}</span>
          </summary>
          <div className="scanner-workbench-panel">
            <section className="scanner-condition-filter" aria-label="차트 유형">
                <div className="scanner-condition-buttons scanner-chart-type-options">
                  <PublicInfoHint
                    label="전체 종목"
                    detail="차트 유형을 제한하지 않고 모든 종목을 표시합니다."
                    focusable={false}
                    touchEnabled={false}
                  >
                    <button
                      type="button"
                      aria-label="전체 종목. 차트 유형을 제한하지 않고 모든 종목을 표시합니다."
                      aria-pressed={!patternName}
                      className={`scanner-chart-type-button${!patternName ? " is-active" : ""}`}
                      onClick={() => setPatternName("")}
                    >
                      <ScannerChartTypeShape type="ALL" />
                      <span className="scanner-chart-type-label">전체 종목</span>
                    </button>
                  </PublicInfoHint>
                  {chartTypeOptions.map((pattern) => {
                    const active = patternName === pattern;
                    const label = formatPatternLabel(pattern);
                    const detail = PATTERN_HELP[pattern] || "최근 가격 흐름을 분류한 후보입니다. 매수 신호나 확정 예측은 아닙니다.";
                    return (
                      <PublicInfoHint key={pattern} label={label} detail={detail} focusable={false} touchEnabled={false}>
                        <button
                          type="button"
                          aria-label={`${label}. ${detail}`}
                          aria-pressed={active}
                          className={`scanner-chart-type-button${active ? " is-active" : ""}`}
                          onClick={() => setPatternName((prev) => (prev === pattern ? "" : pattern))}
                        >
                          <ScannerChartTypeShape type={pattern} />
                          <span className="scanner-chart-type-label">{label}</span>
                        </button>
                      </PublicInfoHint>
                    );
                  })}
                </div>
            </section>
          </div>
        </details>

        <details
          className="scanner-advanced-panel scanner-condition-filter-panel"
          open={isConditionFilterOpen}
          onToggle={(event) => setIsConditionFilterOpen(event.currentTarget.open)}
        >
          <summary aria-label={`세부 조건 추가 ${isConditionFilterOpen ? "접기" : "펼치기"}`}>
            <span className="scanner-section-summary-title">세부 조건</span>
            <span className={`scanner-section-value${conditionFilterCount ? " is-selected" : ""}`}>{conditionFilterCount ? `${conditionFilterCount}개 적용 중` : "선택 없음"}</span>
          </summary>
          <div className="scanner-workbench-panel">
            <section className="scanner-condition-filter scanner-condition-builder" aria-label="조건 선택">
              <div
                className="scanner-condition-builder-tabs"
                role="tablist"
                aria-label="조건 종류"
                onKeyDown={(event) => {
                  if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
                  const tabs = Array.from(event.currentTarget.querySelectorAll<HTMLButtonElement>('[role="tab"]'));
                  const current = tabs.indexOf(document.activeElement as HTMLButtonElement);
                  if (current < 0) return;
                  const next = event.key === "Home" ? 0 : event.key === "End" ? tabs.length - 1
                    : (current + (event.key === "ArrowRight" ? 1 : -1) + tabs.length) % tabs.length;
                  event.preventDefault();
                  tabs[next].focus();
                  tabs[next].click();
                }}
              >
                <button
                  type="button"
                  role="tab"
                  data-tone="metric"
                  id="scanner-tab-metric"
                  tabIndex={conditionBuilderTab === "metric" ? 0 : -1}
                  aria-selected={conditionBuilderTab === "metric"}
                  aria-controls="scanner-metric-builder"
                  aria-label="수치·위치. 이동평균선 거리, 고점·저점, 거래량 또는 변동성 기준값을 지정합니다."
                  className={conditionBuilderTab === "metric" ? "is-active" : ""}
                  onClick={() => setConditionBuilderTab("metric")}
                >
                  수치·위치{metricConditionCount ? <span>{metricConditionCount}</span> : null}
                </button>
                <button
                  type="button"
                  role="tab"
                  data-tone="comparison"
                  id="scanner-tab-comparison"
                  tabIndex={conditionBuilderTab === "comparison" ? 0 : -1}
                  aria-selected={conditionBuilderTab === "comparison"}
                  aria-controls="scanner-comparison-builder"
                  aria-label="선 관계·교차. 현재가와 이동평균선의 위·아래 관계 또는 최근 교차를 지정합니다."
                  className={conditionBuilderTab === "comparison" ? "is-active" : ""}
                  onClick={() => setConditionBuilderTab("comparison")}
                >
                  선 관계·교차{comparisonConditionCount ? <span>{comparisonConditionCount}</span> : null}
                </button>
                <button
                  type="button"
                  role="tab"
                  data-tone="score"
                  id="scanner-tab-score"
                  tabIndex={conditionBuilderTab === "score" ? 0 : -1}
                  aria-selected={conditionBuilderTab === "score"}
                  aria-controls="scanner-score-builder"
                  aria-label="점수 조건. 종합 비교점수 또는 구성 점수의 기준값을 지정합니다."
                  className={conditionBuilderTab === "score" ? "is-active" : ""}
                  onClick={() => setConditionBuilderTab("score")}
                >
                  점수{scoreConditionCount ? <span>{scoreConditionCount}</span> : null}
                </button>
              </div>

              {conditionBuilderTab === "metric" ? (
                <div id="scanner-metric-builder" role="tabpanel" aria-labelledby="scanner-tab-metric" className="scanner-rule-builder scanner-condition-builder-panel">
                  <label className="field-block">
                    <span>항목</span>
                    <div className="scanner-rule-field-hint">
                      <PublicInfoHint label={metricDraftConfig.label} detail={metricDraftConfig.detail} focusable={false} touchEnabled={false}>
                        <select
                          value={metricDraft.field}
                          aria-label={`위치·거래 조건 항목. 현재 ${metricDraftConfig.label}. ${metricDraftConfig.detail}`}
                          onChange={(event) => setMetricDraft(defaultNumericRule(event.target.value as NumericField))}
                        >
                          <optgroup label="현재 위치">
                            {POSITION_FIELD_OPTIONS.map((item) => <option key={item.value} value={item.value}>{item.label}</option>)}
                          </optgroup>
                          <optgroup label="거래 특성">
                            {ACTIVITY_FIELD_OPTIONS.map((item) => <option key={item.value} value={item.value}>{item.label}</option>)}
                          </optgroup>
                        </select>
                      </PublicInfoHint>
                    </div>
                  </label>
                  <label className="field-block">
                    <span>조건</span>
                    <select value={metricDraft.operator} onChange={(event) => setMetricDraft((prev) => ({ ...prev, operator: event.target.value as RuleOperator }))}>
                      {Object.entries(OPERATOR_LABELS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
                    </select>
                  </label>
                  <label className="field-block">
                    <span>{`기준값 (${metricDraftConfig.unit})`}</span>
                    <div className="scanner-rule-value-control">
                      <input
                        type="number"
                        step={metricDraftConfig.inputStep}
                        value={numericRuleDisplayValue(metricDraft.field, metricDraft.value)}
                        aria-label={`${metricDraftConfig.label} 기준값 ${metricDraftConfig.unit}`}
                        onChange={(event) => setMetricDraft((prev) => ({
                          ...prev,
                          value: numericRuleInternalValue(prev.field, Number(event.target.value || 0)),
                        }))}
                      />
                      <span aria-hidden="true">{metricDraftConfig.unit}</span>
                    </div>
                  </label>
                  <button type="button" className="scanner-rule-apply" onClick={() => setMetricRules((prev) => [...prev, { ...metricDraft, origin: "metric" }])}>
                    조건 추가
                  </button>
                </div>
              ) : conditionBuilderTab === "comparison" ? (
              <div
                id="scanner-comparison-builder"
                role="tabpanel"
                aria-labelledby="scanner-tab-comparison"
                className={`scanner-rule-builder scanner-comparison-builder scanner-condition-builder-panel${comparisonDraft.operator.startsWith("cross_") ? " has-time-field" : ""}`}
              >
                <label className="field-block">
                  <span>왼쪽</span>
                  <div className="scanner-rule-field-hint">
                    <PublicInfoHint label={`왼쪽: ${COMPARISON_FIELD_LABELS[comparisonDraft.left]}`} detail="비교의 기준이 되는 현재가 또는 이동평균선입니다." focusable={false} touchEnabled={false}>
                      <select
                        value={comparisonDraft.left}
                        aria-label={`왼쪽 비교 기준. 현재 ${COMPARISON_FIELD_LABELS[comparisonDraft.left]}. 비교의 기준이 되는 현재가 또는 이동평균선입니다.`}
                        onChange={(event) => {
                          const left = event.target.value as ComparisonField;
                          const operators = comparisonOperatorOptions(left);
                          const operator = operators.includes(comparisonDraft.operator) ? comparisonDraft.operator : operators[0];
                          const rights = comparisonRightOptions(left, operator);
                          setComparisonDraft((current) => ({ ...current, left, operator, right: rights.includes(current.right) ? current.right : rights[0] ?? "ma20", withinDays: operator.startsWith("cross_") ? current.withinDays ?? 10 : null }));
                        }}
                      >
                        {COMPARISON_FIELDS.map((field) => <option key={field} value={field}>{COMPARISON_FIELD_LABELS[field]}</option>)}
                      </select>
                    </PublicInfoHint>
                  </div>
                </label>
                <label className="field-block">
                  <span>관계</span>
                  <div className="scanner-rule-field-hint">
                    <PublicInfoHint label={`관계: ${COMPARISON_OPERATOR_LABELS[comparisonDraft.operator]}`} detail={COMPARISON_OPERATOR_HELP[comparisonDraft.operator]} focusable={false} touchEnabled={false}>
                      <select
                        value={comparisonDraft.operator}
                        aria-label={`비교 관계. 현재 ${COMPARISON_OPERATOR_LABELS[comparisonDraft.operator]}. ${COMPARISON_OPERATOR_HELP[comparisonDraft.operator]}`}
                        onChange={(event) => {
                          const operator = event.target.value as ComparisonOperator;
                          const rights = comparisonRightOptions(comparisonDraft.left, operator);
                          setComparisonDraft((current) => ({ ...current, operator, right: rights.includes(current.right) ? current.right : rights[0] ?? "ma20", withinDays: operator.startsWith("cross_") ? current.withinDays ?? 10 : null }));
                        }}
                      >
                        {comparisonOperatorOptions(comparisonDraft.left).map((operator) => <option key={operator} value={operator}>{COMPARISON_OPERATOR_LABELS[operator]}</option>)}
                      </select>
                    </PublicInfoHint>
                  </div>
                </label>
                <label className="field-block">
                  <span>오른쪽</span>
                  <div className="scanner-rule-field-hint">
                    <PublicInfoHint label={`오른쪽: ${COMPARISON_FIELD_LABELS[comparisonDraft.right]}`} detail="왼쪽 값과 비교할 이동평균선입니다." focusable={false} touchEnabled={false}>
                      <select
                        value={comparisonDraft.right}
                        aria-label={`오른쪽 비교 기준. 현재 ${COMPARISON_FIELD_LABELS[comparisonDraft.right]}. 왼쪽 값과 비교할 이동평균선입니다.`}
                        onChange={(event) => setComparisonDraft((current) => ({ ...current, right: event.target.value as ComparisonRule["right"] }))}
                      >
                        {comparisonRightOptions(comparisonDraft.left, comparisonDraft.operator).map((field) => <option key={field} value={field}>{COMPARISON_FIELD_LABELS[field]}</option>)}
                      </select>
                    </PublicInfoHint>
                  </div>
                </label>
                {comparisonDraft.operator.startsWith("cross_") ? (
                  <label className="field-block">
                    <span>발생 시점</span>
                    <div className="scanner-rule-field-hint">
                      <PublicInfoHint label="발생 시점" detail="교차가 최근 몇 거래일 안에 발생했는지 지정합니다. 위·아래 관계에는 적용되지 않습니다." focusable={false} touchEnabled={false}>
                        <select
                          value={comparisonDraft.withinDays ?? 10}
                          aria-label={`교차 발생 시점. 현재 최근 ${comparisonDraft.withinDays ?? 10}거래일. 교차가 최근 몇 거래일 안에 발생했는지 지정합니다.`}
                          onChange={(event) => setComparisonDraft((current) => ({ ...current, withinDays: Number(event.target.value) as 3 | 5 | 10 | 20 }))}
                        >
                          {RECENT_DAY_OPTIONS.map((days) => <option key={days} value={days}>최근 {days}거래일</option>)}
                        </select>
                      </PublicInfoHint>
                    </div>
                  </label>
                ) : null}
                <button type="button" className="scanner-rule-apply" onClick={() => setComparisonRules((prev) => [...prev, { ...comparisonDraft, origin: "comparison" }])}>
                  조건 추가
                </button>
              </div>
              ) : (
                <div id="scanner-score-builder" role="tabpanel" aria-labelledby="scanner-tab-score" className="scanner-rule-builder scanner-condition-builder-panel">
                  <label className="field-block">
                    <span>항목</span>
                    <div className="scanner-rule-field-hint">
                      <PublicInfoHint
                        label={scoreDraftConfig.label}
                        detail={scoreDraftConfig.detail}
                        focusable={false}
                        touchEnabled={false}
                      >
                        <select
                          value={scoreDraft.field}
                          aria-label={`점수 조건 항목. 현재 ${scoreDraftConfig.label}. ${scoreDraftConfig.detail}`}
                          onChange={(event) => setScoreDraft(defaultNumericRule(event.target.value as NumericField))}
                        >
                          {SCORE_FIELD_OPTIONS.map((item) => (
                            <option key={item.value} value={item.value}>
                              {item.label}
                            </option>
                          ))}
                        </select>
                      </PublicInfoHint>
                    </div>
                  </label>
                  <label className="field-block">
                    <span>조건</span>
                    <select value={scoreDraft.operator} onChange={(event) => setScoreDraft((prev) => ({ ...prev, operator: event.target.value as RuleOperator }))}>
                      {Object.entries(OPERATOR_LABELS).map(([value, label]) => (
                        <option key={value} value={value}>
                          {label}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label className="field-block">
                    <span>{`기준값 (${scoreDraftConfig.unit})`}</span>
                    <div className="scanner-rule-value-control">
                      <input
                        type="number"
                        step={scoreDraftConfig.inputStep}
                        value={numericRuleDisplayValue(scoreDraft.field, scoreDraft.value)}
                        aria-label={`${scoreDraftConfig.label} 기준값 ${scoreDraftConfig.unit}`}
                        onChange={(event) => setScoreDraft((prev) => ({
                          ...prev,
                          value: numericRuleInternalValue(prev.field, Number(event.target.value || 0)),
                        }))}
                      />
                      <span aria-hidden="true">{scoreDraftConfig.unit}</span>
                    </div>
                  </label>
                  <button type="button" className="scanner-rule-apply" onClick={() => setMetricRules((prev) => [...prev, { ...scoreDraft, origin: "score" }])}>
                    조건 추가
                  </button>
                </div>
              )}
            </section>
          </div>
        </details>

        </PublicControlShell>

        <ScannerPublicOverview
          rows={visibleRows}
          summaryRows={filteredRows}
          snapshotMeta={snapshotMeta}
          showStateColumn={false}
          showSnapshotStrip={false}
          labels={{ code: "코드", name: "종목", state: "상태", total: currentPrimaryScoreLabel, pattern: "차트 유형" }}
          tableClassName="data-table scanner-data-table"
          tableShellClassName="scanner-data-table-shell"
          enableColumnResize
          headerHelp={{
            code: "거래소 종목코드입니다. 종목명과 같은 상세 화면으로 연결됩니다.",
            name: "종목명과 공식 산업 분류를 함께 표시합니다.",
            total: "선행·후행, 차트 유형, 가격·거래 안정성을 가중 합산하고 공매도·대차 감점을 뺀 비교값입니다. 예: 기본 72.0점 - 감점 1.5점 = 70.5점.",
            pattern: "최근 일봉의 가격 위치·추세·거래량 조건을 분류한 차트 유형입니다. 상승확률이나 매수 확정 신호는 아닙니다.",
          }}
          columnWidths={{ code: 80, name: 128, total: 140, pattern: 124 }}
          mobileVariant="decision"
          mobileRankOffset={pageStart}
          renderTotalHeader={renderSortHeader(userScore.customActive ? "user_score" : "total_score", currentPrimaryScoreLabel)}
          renderPatternHeader={classicPattern.kind ? <span>검출된 모양</span> : renderSortHeader("chart_type_score", "차트 유형")}
          renderCodeCell={(row) => <Link to={stockFullChartPath(row.code)} state={stockDetailState(row)}>{row.code}</Link>}
          renderNameCell={(row) => (
            <div className="cell-stack">
              <Link to={stockFullChartPath(row.code)} state={stockDetailState(row)}>{row.name || row.code}</Link>
              <span className="cell-subtle">{formatRowCategoryLabel(row)}</span>
            </div>
          )}
          renderTotalCell={(row) => {
            const finalScore = userScore.customActive
              ? derivedScoreByCode.get(row.code)
              : displayTotalScoreByCode.get(row.code);
            const appliedDeduction = anomalyPenalty(anomalyPenaltyByCode.get(row.code));
            const baseRecommendationScore = finalScore != null
              ? finalScore + appliedDeduction
              : null;
            const normalizedMainWeights = normalizeWeightMap(activeMainWeights);
            const rsScore = rsDisplayScoreByCode.get(row.code);
            const qualityScore = qualityScoreByCode.get(row.code);
            return (
              <ScannerHoverHint
                label={`${currentPrimaryScoreLabel} 상세`}
                detail={(
                  <ScannerScoreDetail
                    title={`${currentPrimaryScoreLabel} ${formatNumber(finalScore, 1)}`}
                    rows={[
                      { label: "선행·후행", value: weightedScoreDetail(rsScore, normalizedMainWeights.lead_lag) },
                      { label: "차트 유형", value: weightedScoreDetail(chartTypeScoreByCode.get(row.code), normalizedMainWeights.chart_type) },
                      { label: "추세·가격 위치", value: weightedScoreDetail(row.trend_structure_score, normalizedMainWeights.trend_structure) },
                      { label: "거래 품질", value: weightedScoreDetail(qualityScore, normalizedMainWeights.quality) },
                      { label: "공매도·대차", value: `-${formatNumber(appliedDeduction, 1)}점` },
                    ]}
                    footer={baseRecommendationScore != null
                      ? `기본 ${formatNumber(baseRecommendationScore, 1)} - 감점 ${formatNumber(appliedDeduction, 1)} = 최종 ${formatNumber(finalScore, 1)}`
                      : undefined}
                  />
                )}
              >
                <div className="cell-stack">
                  <strong className="table-emphasis">
                    {userScore.customActive
                      ? `사용자 점수 ${formatNumber(finalScore, 1)}`
                      : `${currentPrimaryScoreLabel} ${formatNumber(finalScore, 1)}`}
                  </strong>
                </div>
              </ScannerHoverHint>
            );
          }}
          renderPatternCell={(row) => {
            const matchedShape = matchingPattern(patternScan.results.get(row.code), classicPattern);
            if (matchedShape) return <PatternResult match={matchedShape} />;
            const patternMetrics = formatMetricParts([
              { label: "유형점수", value: chartTypeScoreByCode.get(row.code) },
            ]);
            const structureSummary = rowStructureSummary(row);
            const chartConditions = chartConditionsForRow(row).slice(0, 3).map(formatPublicChartCondition).filter(Boolean).join(" · ");
            return (
              <ScannerHoverHint
                label="차트 유형 구성"
                detail={(
                  <ScannerScoreDetail
                    title={formatPatternLabel(primaryChartState(row))}
                    rows={[
                      { label: "차트 유형 점수", value: `${formatNumber(chartTypeScoreByCode.get(row.code), 1)}점` },
                      { label: "조건", value: chartConditions || "해당 없음" },
                    ]}
                  />
                )}
              >
                <div className="cell-stack">
                  <strong className="scanner-single-line">{formatCompactPatternLabel(primaryChartState(row))}</strong>
                  {structureSummary || patternMetrics ? <span className="cell-subtle scanner-single-line">{structureSummary || patternMetrics}</span> : null}
                </div>
              </ScannerHoverHint>
            );
          }}
          renderMobileSummary={(row) => {
            const matchedShape = matchingPattern(patternScan.results.get(row.code), classicPattern);
            if (matchedShape) return <PatternResult match={matchedShape} />;
            const primaryReason = (row.signal_reasons || []).map(formatPublicSignalReason).filter(Boolean)[0];
            const structureSummary = rowStructureSummary(row);
            return (
              <>
                <strong>{formatPatternLabel(primaryChartState(row))}</strong>
                <small>{structureSummary || primaryReason || "분류 사유 미관측"}</small>
              </>
            );
          }}
          renderMobileBadge={(row) => {
            const appliedDeduction = anomalyPenalty(anomalyPenaltyByCode.get(row.code));
            const penaltySource = anomalyPenaltyByCode.get(row.code);
            return (
              <>
                <StatusBadge tone="info">{mobileSignalLabel(row.signal_state)}</StatusBadge>
                {penaltySource == null ? <StatusBadge tone="muted">공매도 미관측</StatusBadge> : null}
                {penaltySource != null && appliedDeduction > 0 ? (
                  <StatusBadge tone={anomalyPenaltyTone(penaltySource, anomalySettings.maxPenalty)}>
                    {`공매도 감점 -${formatNumber(appliedDeduction, 1)}점`}
                  </StatusBadge>
                ) : null}
              </>
            );
          }}
          renderMobilePrimaryMetric={(row) =>
            userScore.customActive
              ? formatNumber(derivedScoreByCode.get(row.code), 1)
              : formatNumber(displayTotalScoreByCode.get(row.code), 1)
          }
          renderMobileSecondaryMetric={(row) =>
            formatMetricParts([
              { label: "선행·후행", value: rsDisplayScoreByCode.get(row.code) },
              { label: "차트 유형", value: chartTypeScoreByCode.get(row.code) },
              { label: "추세·가격 위치", value: row.trend_structure_score },
              { label: "거래 품질", value: qualityScoreByCode.get(row.code) },
            ])
          }
          renderMobileExplanation={(row) => {
            const finalScore = userScore.customActive
              ? derivedScoreByCode.get(row.code)
              : displayTotalScoreByCode.get(row.code);
            const appliedDeduction = anomalyPenalty(anomalyPenaltyByCode.get(row.code));
            const baseRecommendationScore = finalScore != null
              ? finalScore + appliedDeduction
              : null;
            const normalizedMainWeights = normalizeWeightMap(activeMainWeights);
            const rsScore = rsDisplayScoreByCode.get(row.code);
            const qualityScore = qualityScoreByCode.get(row.code);
            const chartConditions = chartConditionsForRow(row).slice(0, 3).map(formatPublicChartCondition).filter(Boolean).join(" · ");
            return (
              <>
                <p className="mobile-result-score-boundary">
                  현재 스냅샷의 비교·정렬값입니다. 매수 신호·상승확률·수익 예측이 아닙니다.
                </p>
                <ScannerScoreDetail
                  title={`비교점수 ${formatNumber(finalScore, 1)}`}
                  rows={[
                    { label: "선행·후행", value: weightedScoreDetail(rsScore, normalizedMainWeights.lead_lag) },
                    { label: "차트 유형", value: weightedScoreDetail(chartTypeScoreByCode.get(row.code), normalizedMainWeights.chart_type) },
                    { label: "추세·가격 위치", value: weightedScoreDetail(row.trend_structure_score, normalizedMainWeights.trend_structure) },
                    { label: "거래 품질", value: weightedScoreDetail(qualityScore, normalizedMainWeights.quality) },
                    { label: "공매도·대차", value: `-${formatNumber(appliedDeduction, 1)}점` },
                  ]}
                  footer={baseRecommendationScore != null
                    ? `기본 ${formatNumber(baseRecommendationScore, 1)} - 감점 ${formatNumber(appliedDeduction, 1)} = 최종 ${formatNumber(finalScore, 1)}`
                    : undefined}
                />
                <ScannerScoreDetail
                  title={formatPatternLabel(primaryChartState(row))}
                  rows={[
                    { label: "차트 유형 점수", value: `${formatNumber(chartTypeScoreByCode.get(row.code), 1)}점` },
                    { label: "20일선 거리", value: typeof row.gap20 === "number" && Number.isFinite(row.gap20) ? `${formatNumber(row.gap20, 2)}%` : "미관측" },
                    { label: "조건", value: chartConditions || "해당 없음" },
                  ]}
                />
                <ScannerScoreDetail
                  title={`거래 품질 ${formatNumber(qualityScore, 1)}`}
                  rows={qualityDetailRows(row, activeQualityWeights)}
                  footer={`가중 합산 ${formatNumber(qualityScore, 1)}점`}
                />
              </>
            );
          }}
          mobilePrimaryLabel={userScore.customActive ? "사용자 점수" : "비교점수"}
          mobileSecondaryLabel="구성 점수"
          renderMobileDetailHref={(row) => stockFullChartPath(row.code)}
          renderMobileTitleLink={(href, row, _normalized, children) => (
            <Link className="mobile-result-title-link" to={href} state={stockDetailState(row)}>
              {children}
            </Link>
          )}
          renderMobileDetailLink={(href, row) => (
            <Link
              className="mobile-result-action"
              to={href}
              state={stockDetailState(row)}
            >
              상세
            </Link>
          )}
          trailingColumns={[
            {
              header: renderSortHeader("trend_structure_score", "추세·가격 위치"),
              dataLabel: "추세·가격 위치",
              help: "20·60일선 기울기와 이격, 최근 20거래일 최고 종가 대비 조정폭과 최저 종가 대비 반등폭을 합친 0~100점입니다. 상승확률은 아닙니다.",
              initialWidth: 124,
              renderCell: (row) => (
                <div className="cell-stack">
                  <strong>{formatNumber(row.trend_structure_score, 1)}</strong>
                  <span className="cell-subtle">20·60일선 · 눌림·반등</span>
                </div>
              ),
            },
            {
              header: renderSortHeader("rs_score", "선행·후행"),
              dataLabel: "선행·후행",
              help: "공식 업종 안에서 선행 역할점수와 확인된 후행 역할점수 중 높은 하나입니다. 예: 선행 64점, 유효 후행 82점이면 82점만 한 번 반영합니다.",
              initialWidth: 110,
              renderCell: (row) => (
                <div className="cell-stack">
                  <strong>{formatNumber(rsDisplayScoreByCode.get(row.code), 1)}</strong>
                  <span className="cell-subtle">일봉 1~5일 시차</span>
                </div>
              ),
            },
            {
              header: renderSortHeader("anomaly_penalty", "공매도·대차 감점"),
              dataLabel: "공매도·대차 감점",
              help: "공매도 체결 흐름과 대차잔고 변화로 계산한 연구용 감점입니다. 예: 위험점수 30, 최대 감점 10점이면 3점 감점입니다. 실매매에는 적용하지 않습니다.",
              initialWidth: 116,
              renderCell: (row) => {
                const penalty = anomalyPenaltyByCode.get(row.code);
                if (penalty == null) {
                  return (
                    <div className="cell-stack">
                      <strong>—</strong>
                      <span className="cell-subtle">미관측</span>
                    </div>
                  );
                }
                return (
                  <div className="cell-stack">
                    <strong>{penalty > 0 ? `-${formatNumber(penalty, 1)}점` : "0.0점"}</strong>
                    <span className="cell-subtle">종합점수 반영값</span>
                  </div>
                );
              },
            },
            {
              header: renderSortHeader("quality_score", "거래 품질"),
              dataLabel: "거래 품질",
              help: "14일 ATR과 5일/20일 평균 거래량 비율을 가중 합산한 0~100점입니다. 거래량 비율은 1.2배에 가까울수록 높게 평가합니다.",
              initialWidth: 170,
              renderCell: (row) => {
                const qualityScore = qualityScoreByCode.get(row.code);
                const stabilityMetrics = formatMetricParts([
                  { label: "14일 ATR(%)", value: row.atr, digits: 2 },
                  { label: "거래량", value: row.vol_ratio, digits: 2 },
                ]);
                return (
                  <ScannerHoverHint
                    label="거래 품질 구성"
                    detail={(
                      <ScannerScoreDetail
                        title={`거래 품질 ${formatNumber(qualityScore, 1)}`}
                        rows={qualityDetailRows(row, activeQualityWeights)}
                        footer={`가중 합산 ${formatNumber(qualityScore, 1)}점`}
                      />
                    )}
                  >
                    <div className="cell-stack">
                      {typeof qualityScore === "number" && Number.isFinite(qualityScore) ? <strong>{formatNumber(qualityScore, 1)}</strong> : null}
                      {stabilityMetrics ? <span className="cell-subtle scanner-single-line">{stabilityMetrics}</span> : null}
                    </div>
                  </ScannerHoverHint>
                );
              },
            },
            {
              header: "다음",
              dataLabel: "다음",
              help: "종목 상세 차트와 공매도·대차, 산업군 정보를 여는 링크입니다. 주문은 실행하지 않습니다.",
              initialWidth: 92,
              renderCell: (row) => (
                <Link className="table-action-link" to={stockFullChartPath(row.code)} state={stockDetailState(row)}>
                  상세
                </Link>
              ),
            },
          ]}
          emptyTitle={snapshotQuery.isLoading ? "불러오는 중" : classicPattern.kind && patternScan.running ? "일봉 검사 중" : hasModelDataIssue ? "새 분석 자료 필요" : hasDataConnectionIssue ? "연결 확인 필요" : "결과 없음"}
          emptyDescription={resolvedScannerEmptyDescription}
        />
        {totalPages > 1 ? (
          <div className="scanner-pagination" aria-label="종목검색 페이지 이동">
            <div className="scanner-page-number-group">
              <button type="button" className="scanner-page-nav" disabled={safePage <= 1} onClick={() => setCurrentPage((page) => Math.max(1, page - 1))}>
                이전
              </button>
              {pageNumbers[0] > 1 ? (
                <>
                  <button type="button" className="scanner-page-number" onClick={() => setCurrentPage(1)}>
                    1
                  </button>
                  {pageNumbers[0] > 2 ? <span className="scanner-page-gap">…</span> : null}
                </>
              ) : null}
              {pageNumbers.map((page) => (
                <button key={page} type="button" className={`scanner-page-number${page === safePage ? " active" : ""}`} onClick={() => setCurrentPage(page)}>
                  {page}
                </button>
              ))}
              {pageNumbers[pageNumbers.length - 1] < totalPages ? (
                <>
                  {pageNumbers[pageNumbers.length - 1] < totalPages - 1 ? <span className="scanner-page-gap">…</span> : null}
                  <button type="button" className="scanner-page-number" onClick={() => setCurrentPage(totalPages)}>
                    {totalPages}
                  </button>
                </>
              ) : null}
              <button
                type="button"
                className="scanner-page-nav"
                disabled={safePage >= totalPages}
                onClick={() => setCurrentPage((page) => Math.min(totalPages, page + 1))}
              >
                다음
              </button>
            </div>
          </div>
        ) : null}
      </Panel>
    </div>
  );
}
