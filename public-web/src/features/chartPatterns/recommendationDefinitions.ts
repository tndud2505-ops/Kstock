import type { PublicSignalRow } from "@shared/types/publicSignals";
import { formatPublicChartCondition as sharedChartConditionLabel } from "@shared/utils/publicLabels";
import type { StoredNumericRule, StoredLineRule } from "./searchConditionDrafts";
import type { NumericField, ComparisonField } from "./searchConditionDefinitions";
import { satisfies } from "./searchRuleHistory";

export const RECOMMENDATION_SUMMARIES: Record<string, string> = {
  "setup:UP_CHANNEL": "20·60일 종가 상승 추세 · 20일선 거리·변동폭 조건",
  "preset:bullish_alignment": "종가 상승 추세형 · 현재가 > 5일선 > 20일선 > 60일선 > 120일선",
  "preset:trend_pullback": "20일선 근처 · 20일 최고 종가 대비 조정 · 종가 상승 추세 · 20일선 > 60일선",
  "setup:TIGHT_BASE": "20일선 근처 · 20일 최고 종가 대비 조정 · 작은 변동폭",
  "setup:EARLY_TURN": "이평선 혼조 · 종가 흐름 회복 · 20일 최저 종가 대비 반등",
  "preset:early_turn": "단기 흐름 회복형 · 5·20일선 상향 교차(기준일로부터 0~10거래일 전) · 20일 최저 종가 대비 반등",
  "preset:support_check": "종가의 20일선 상향 돌파(기준일로부터 0~10거래일 전) · 현재 20일선 대비 -2~+2%",
  "setup:BREAKOUT_READY": "20일 최고 종가 근처 · 종가 추세·20일선 거리·거래량 조건",
  "preset:breakout_watch": "20일 최고 종가 근접형 · 40일 상단 거리 -1~4% · 상단 근접 또는 (좁은 가격대·20일 최고 종가 근접)",
  "condition:BOX_TOP_NEAR": "40일 상단 거리 -1~3% 또는 (박스 폭 ≤16% · 20일 최고 종가 대비 하락률 0~3%)",
  "condition:VOLUME_EXPANSION": "5일 평균 거래량이 20일 평균의 1.5배 이상",
  "condition:EXTENDED": "현재가가 20일선보다 10% 초과 또는 60일선보다 18% 초과 높음",
  "condition:VOLATILITY_EXPANSION": "14일 ATR이 종가의 3.5% 이상",
};

/** Public search names describe the full saved OR predicate. */
export function formatChartSearchCondition(key: string) {
  return key === "BOX_TOP_NEAR" ? "40일 추정 상단 근접 또는 (좁은 가격대·20일 최고 종가 근접)" : sharedChartConditionLabel(key);
}

export type ChartFilterPreset = {
  key: string;
  label: string;
  detail: string;
  patternName: string;
  chartConditions?: string[];
  metricRules: StoredNumericRule[];
  comparisonRules: StoredLineRule[];
};

export const CHART_FILTER_PRESETS: ChartFilterPreset[] = [
  {
    key: "trend_pullback",
    label: "상승 추세 눌림",
    detail: "현재가는 20일선 대비 -2~+3%이고 20거래일 최고 종가 대비 3~12% 낮은 조건입니다. 종가 회귀선 기울기는 20거래일 양수·60거래일 0 이상이며 20일선 > 60일선입니다.",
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
    detail: "종가 상승 추세형 중 현재가 > 5일선 > 20일선 > 60일선 > 120일선이며, 20·60거래일 종가 회귀선 기울기가 모두 0%/일 초과인 조건입니다.",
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
    label: "5·20일선 상향 교차·저점 반등",
    detail: "단기 흐름 회복형 중 기준일로부터 0~10거래일 전에 5일선이 20일선을 상향 교차했고, 최근 20거래일 최저 종가 대비 5% 이상 반등한 조건입니다.",
    patternName: "EARLY_TURN",
    metricRules: [{ field: "rebound20", operator: ">=", value: 5 }],
    comparisonRules: [{ left: "ma5", operator: "cross_up", right: "ma20", withinDays: 10 }],
  },
  {
    key: "breakout_watch",
    label: "20일 최고 종가·40일 상단 동시 근접",
    detail: "20일 최고 종가 근접형 중 40일 추정 상단보다 4% 아래~1% 위이며, 상단 근접 또는 (좁은 가격대·20일 최고 종가 근접) 조건을 함께 충족합니다. 20일 조건은 최고 종가·추세·거래량을 함께 보고, 40일 상단은 고가·저가의 통계적 구간으로 추정합니다.",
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
    label: "20일선 돌파 후 근접",
    detail: "기준일로부터 0~10거래일 전에 종가가 20일선을 상향 돌파했고, 현재가는 20일선 대비 -2~+2%인 조건입니다.",
    patternName: "",
    metricRules: [
      { field: "gap20", operator: ">=", value: -2 },
      { field: "gap20", operator: "<=", value: 2 },
    ],
    comparisonRules: [{ left: "current_price", operator: "cross_up", right: "ma20", withinDays: 10 }],
  },
];

export function primaryChartState(row: PublicSignalRow) {
  return row.primary_chart_state || row.pattern_name || "NONE";
}

export function chartConditionsForRow(row: PublicSignalRow) {
  const conditions = new Set<string>((row.chart_conditions || []).filter(Boolean));
  if ((row.gap20 ?? 0) > 10 || (row.gap60 ?? 0) > 18) conditions.add("EXTENDED");
  if ((row.vol_ratio ?? 0) >= 1.5) conditions.add("VOLUME_EXPANSION");
  if ((row.atr ?? 0) >= 3.5) conditions.add("VOLATILITY_EXPANSION");
  return Array.from(conditions);
}

export function recommendationNumericValue(row: PublicSignalRow, field: NumericField) {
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
  const value = (row as unknown as Record<string, unknown>)[field];
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

export function comparisonFieldValue(row: PublicSignalRow, field: ComparisonField) {
  if (field === "current_price") return recommendationNumericValue(row, "current_price");
  const value = (row as unknown as Record<string, unknown>)[field];
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

export function comparisonEventDays(row: PublicSignalRow, rule: StoredLineRule) {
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

export function evaluateComparisonRule(row: PublicSignalRow, rule: StoredLineRule) {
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


/** The same latest-state predicates used when applying a recommendation in the scanner. */
export function matchesRecommendation(row: PublicSignalRow, preset: ChartFilterPreset): boolean {
  return (!preset.patternName || primaryChartState(row) === preset.patternName)
    && (preset.chartConditions || []).every(condition => chartConditionsForRow(row).includes(condition))
    && preset.metricRules.every(rule => satisfies(recommendationNumericValue(row, rule.field), rule))
    && preset.comparisonRules.every(rule => evaluateComparisonRule(row, rule));
}
