import type { PublicSignalRow } from "@shared/types/publicSignals";
import type { PublicStockChart } from "@shared/types/publicStocks";
import { formatPublicChartCondition } from "@shared/utils/publicLabels";
import { CHART_FILTER_PRESETS, chartConditionsForRow, matchesRecommendation } from "./recommendationDefinitions";
import { DEFAULT_PATTERN_OPTIONS, SETUP_LABELS, type PatternAnalysis } from "./patternPresentation";
import { factsMatchRow, type ChartFacts } from "./publishedAnalysis";
import { buildSearchChartEvidence, type SearchChartEvidence } from "./searchChartEvidence";
import { numericRuleToken, lineRuleToken, type NumericSearchRule } from "./searchRuleHistory";
import { NUMERIC_FIELD_CONFIG } from "./searchConditionDefinitions";

/** Render the scanner's saved inputs; never infer missing flags or crossing dates from candles. */
export function buildRecommendationEvidence(chart: PublicStockChart | null | undefined, facts: ChartFacts | undefined,
  analysis: PatternAnalysis, row: PublicSignalRow | undefined, lookback: 60 | 120 | 240): SearchChartEvidence[] {
  if (analysis.status === "invalid" || !facts || !row || !factsMatchRow(facts, row)) return [];
  const options = { ...DEFAULT_PATTERN_OPTIONS, lookback };
  const items: SearchChartEvidence[] = [];
  const evidence = (rules: NumericSearchRule[], comparisons: string[] = [], setups: string[] = []) => {
    const params = new URLSearchParams();
    // A preset's inclusive lower/upper bounds describe one measured value.
    // Matching still uses the original preset; only its explanation is grouped.
    const presented = new Set<NumericSearchRule>();
    rules.forEach(rule => {
      if (presented.has(rule)) return;
      const lower = rules.find(other => other.field === rule.field && other.operator === ">=");
      const upper = rules.find(other => other.field === rule.field && other.operator === "<=");
      if (lower && upper && lower.value <= upper.value && (rule === lower || rule === upper)) {
        params.append("rule", numericRuleToken({ ...lower, operator: "between", upper: upper.value }));
        presented.add(lower); presented.add(upper);
      } else params.append("rule", numericRuleToken(rule));
    });
    comparisons.forEach(rule => params.append("compare", rule));
    return buildSearchChartEvidence(chart, facts, analysis, { ...options, setups }, params,
      { values: row ? { ...row } : facts.source }).items;
  };
  const add = (key: string, label: string, parts: SearchChartEvidence[], help?: string, caution = false) => {
    const id = `analysis:recommendation:${key}`;
    const overlays = parts.flatMap(part => part.overlay ? [part.overlay] : []);
    const unique = <T,>(values: T[]) => [...new Map(values.map(value => [JSON.stringify(value), value])).values()];
    items.push({ id, label, help, caution, explanation: "조건 충족",
      details: parts.map(part => `${part.label}\n${part.explanation}${part.details ? `\n${part.details}` : ""}`).join("\n\n"),
      overlay: overlays.length ? { id, label, search: true, color: caution ? "#a16207" : "#2563eb",
        paths: unique(overlays.flatMap(overlay => overlay.paths)), marks: unique(overlays.flatMap(overlay => overlay.marks)),
        measurements: unique(overlays.flatMap(overlay => overlay.measurements || [])),
        bands: unique(overlays.flatMap(overlay => overlay.bands || [])),
        readouts: unique(overlays.flatMap(overlay => overlay.readouts || [])) } : null });
  };
  {
    for (const preset of CHART_FILTER_PRESETS) if (matchesRecommendation(row, preset)) {
      const parts = evidence(preset.metricRules, preset.comparisonRules.map(lineRuleToken));
      if (preset.patternName) parts.unshift({ id: `state:${preset.patternName}`, label: "공개 검색 분류",
        explanation: SETUP_LABELS[preset.patternName] || preset.patternName, overlay: null });
      if (preset.chartConditions?.length) parts.push({ id: `flags:${preset.key}`, label: "함께 충족한 조건",
        explanation: preset.chartConditions.map(formatPublicChartCondition).join(" · "), overlay: null });
      add(preset.key, preset.label, parts, preset.detail);
    }
    const conditions = chartConditionsForRow(row);
    const quick: { key: string; rules: NumericSearchRule[]; help: string; caution?: boolean }[] = [
      { key: "BOX_TOP_NEAR", rules: [{ field: "breakout_proximity_pct", operator: ">=", value: -1 },
        { field: "box_width_pct", operator: ">=", value: 0 }, { field: "pullback20", operator: ">=", value: 0 }],
        help: "40일 박스 상단까지 거리 −1~3%, 또는 박스 폭 16% 이하이면서 20일 최고 종가 대비 조정폭 0~3%인 조건입니다." },
      { key: "EXTENDED", rules: [{ field: "gap20", operator: ">", value: 10 }, { field: "gap60", operator: ">", value: 18 }],
        help: "20일선보다 10% 초과 또는 60일선보다 18% 초과 높은 상태입니다. 가격 이격 주의 조건입니다.", caution: true },
      { key: "VOLATILITY_EXPANSION", rules: [{ field: "atr", operator: ">=", value: 3.5 }],
        help: "14일 ATR이 종가의 3.5% 이상인 상태입니다. 변동폭 주의 조건입니다.", caution: true },
      { key: "VOLUME_EXPANSION", rules: [{ field: "vol_ratio", operator: ">=", value: 1.5 }],
        help: "최근 5일 평균 거래량이 20일 평균 거래량의 1.5배 이상인 상태입니다." },
    ];
    for (const condition of quick) if (conditions.includes(condition.key)) {
      // OR branches are observations, not extra requirements for the saved condition flag.
      const rules = condition.key === "EXTENDED" ? condition.rules.filter(rule =>
        typeof row[rule.field as keyof PublicSignalRow] === "number" && Number(row[rule.field as keyof PublicSignalRow]) > rule.value) : condition.rules;
      const parts = condition.key === "BOX_TOP_NEAR" ? rules.flatMap(rule => {
        const value = row[rule.field as keyof PublicSignalRow];
        return typeof value === "number" && Number.isFinite(value)
          ? evidence([{ ...rule, value }]).map(part => ({ ...part, label: NUMERIC_FIELD_CONFIG[rule.field].label })) : [];
      }) : evidence(rules);
      add(condition.key, formatPublicChartCondition(condition.key), parts, condition.help, condition.caution);
    }
  }
  for (const setup of facts.status === "ok" ? facts.setups : []) if (Object.prototype.hasOwnProperty.call(SETUP_LABELS, setup)) {
    add(setup, SETUP_LABELS[setup], evidence([], [], [setup]));
  }
  return items;
}
