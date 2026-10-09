import type { PublicSignalRow } from "@shared/types/publicSignals";
import { formatPublicChartCondition as sharedChartConditionLabel } from "@shared/utils/publicLabels";
import type { StoredNumericRule, StoredLineRule } from "./searchConditionDrafts";
import type { NumericField, ComparisonField } from "./searchConditionDefinitions";
import { satisfies } from "./searchRuleHistory";

/** Public search names describe the full saved OR predicate. */
export function formatChartSearchCondition(key: string) {
  return key === "BOX_TOP_NEAR" ? "40일 상단 근접 또는 좁은 가격대" : sharedChartConditionLabel(key);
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
    detail: "현재가가 20일선 -2~+3%이고 20거래일 최고 종가 대비 3~12% 낮은 후보입니다. 종가 회귀선 기울기는 20거래일 양수·60거래일 0 이상이며 20일선 > 60일선입니다. 선행 상승폭이나 지지 확인 조건은 아닙니다.",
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
    label: "20일 최고 종가·40일 상단 동시 근접",
    detail: "20일 최고 종가 근처 분류 중 40일 추정 상단보다 4% 아래~1% 위이며, 상단 근접 또는 좁은 가격대 조건도 충족한 후보입니다. 20일 조건은 최고 종가와 추세·거래량을 함께 보고, 40일 상단은 고가·저가의 통계적 구간으로 추정합니다. 돌파 여부를 예측하는 조건은 아닙니다.",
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
    label: "20일선 상향 돌파 후 현재 근접",
    detail: "최근 10거래일 안에 종가가 20일선을 상향 돌파했고 지금은 20일선 -2~+2%인 후보입니다. 현재 선 아래일 수도 있으며 지지 확인 조건은 아닙니다.",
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
