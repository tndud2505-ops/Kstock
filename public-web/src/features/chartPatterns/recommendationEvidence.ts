import type { PublicSignalRow } from "@shared/types/publicSignals";
import type { PublicStockChart } from "@shared/types/publicStocks";
import { CHART_FILTER_PRESETS, chartConditionsForRow, matchesRecommendation, formatChartSearchCondition as formatPublicChartCondition } from "./recommendationDefinitions";
import { DEFAULT_PATTERN_OPTIONS, SETUP_LABELS, candleDateKey, type PatternAnalysis } from "./patternPresentation";
import { factsMatchRow, type ChartFacts } from "./publishedAnalysis";
import { buildSearchChartEvidence, type SearchChartEvidence } from "./searchChartEvidence";
import { numericRuleToken, lineRuleToken, type NumericSearchRule } from "./searchRuleHistory";
import { parseNumericToken, parseLineToken } from "./searchConditionDrafts";
import { ruleSources } from "./recommendationSelection";
import { NUMERIC_FIELD_CONFIG, metricParameters, type NumericField } from "./searchConditionDefinitions";

const comparisonPriority = new Map(Object.entries(NUMERIC_FIELD_CONFIG).map(([field, config]) => {
  const family = metricParameters(field as NumericField).family;
  return [config.label, family === "regression" || family === "maChange" ? 1 : family === "volume" || field === "atr" ? 2 : 0];
}));
const orderedComparisons = (comparisons: NonNullable<SearchChartEvidence["comparisons"]>) =>
  [...new Map(comparisons.map(comparison => [JSON.stringify(comparison), comparison])).values()]
    .sort((a, b) => (comparisonPriority.get(a.label) ?? 0) - (comparisonPriority.get(b.label) ?? 0));

/** Keep callers compatible without erasing independently selected recommendations. */
export function combineRecommendationEvidence(items: SearchChartEvidence[]): SearchChartEvidence[] {
  const seen = new Set<string>();
  return items.filter(item => {
    if (seen.has(item.id)) return false;
    seen.add(item.id);
    return true;
  });
}

/** Render the scanner's saved inputs; never infer missing flags or crossing dates from candles. */
export function buildRecommendationEvidence(chart: PublicStockChart | null | undefined, facts: ChartFacts | undefined,
  analysis: PatternAnalysis, row: PublicSignalRow | undefined, lookback: 60 | 120 | 240, selectedKeys?: string[]): SearchChartEvidence[] {
  if (analysis.status === "invalid" || !facts || !row || !factsMatchRow(facts, row)) return [];
  const options = { ...DEFAULT_PATTERN_OPTIONS, lookback };
  const items: SearchChartEvidence[] = [];
  const grouped = new Set<string>();
  const finite = (value: unknown): value is number => typeof value === "number" && Number.isFinite(value);
  const price = (value: number) => `${value.toLocaleString("ko-KR", { maximumFractionDigits: 2 })}원`;
  const distance = (value: number) => value === 0 ? "같은 가격" : `${Math.abs(value).toFixed(2)}% ${value < 0 ? "위" : "아래"}`;
  const proximity = (field: "pullback20" | "breakout_proximity_pct", part?: SearchChartEvidence) => {
    const value = row[field];
    // Only quote a price anchor after the shared evidence builder verifies candle alignment.
    const points = part?.overlay?.paths[0]?.points;
    const reference = points?.[points.length - 1]?.price;
    return { label: field === "pullback20" ? "20일 최고 종가" : "40일 추정 상단",
      value: finite(value) ? `${finite(reference) ? `${price(reference)} · ` : ""}${distance(value)}` : "수치 확인 필요" };
  };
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
  const boxHelp = "40일 박스 상단까지 거리 −1~3%, 또는 박스 폭 16% 이하이면서 20일 최고 종가 대비 조정폭 0~3%인 조건입니다.";
  const boxComparisons = () => evidence([
    { field: "breakout_proximity_pct", operator: "between", value: -1, upper: 3 },
    { field: "box_width_pct", operator: "<=", value: 16 },
    { field: "pullback20", operator: "between", value: 0, upper: 3 },
  ]).flatMap((part, index) => (part.comparisons || []).map(comparison => ({ ...comparison,
    label: `${index === 0 ? "상단 근접 분기" : "좁은 가격대 분기"} · ${comparison.label}`,
    criterion: `${comparison.criterion} · ${index === 0 ? "또는 좁은 가격대 분기" : "좁은 가격대의 두 기준 모두 (상단 근접과 OR)"}`,
  })));
  const add = (key: string, label: string, parts: SearchChartEvidence[], help?: string, caution = false,
    presentation?: Pick<SearchChartEvidence, "observations" | "details" | "compactSummary" | "comparisons">) => {
    const id = `analysis:recommendation:${key}`;
    const overlays = parts.flatMap(part => part.overlay ? [part.overlay] : []);
    const unique = <T,>(values: T[]) => [...new Map(values.map(value => [JSON.stringify(value), value])).values()];
    items.push({ id, label, help, caution, components: parts, explanation: "조건 충족",
      overlay: overlays.length ? { id, label, search: true, color: caution ? "#a16207" : "#2563eb",
        // The components retain their full geometry for detailed explanations.
        // The parent draws price references/events, not every regression or
        // same-session distance arrow superimposed on the current candle.
        paths: unique(overlays.flatMap(overlay => overlay.slope ? [] : overlay.paths)), marks: unique(overlays.flatMap(overlay => overlay.marks)),
        measurements: unique(overlays.flatMap(overlay => (overlay.measurements || []).filter(measurement =>
          candleDateKey(measurement.from.date) !== candleDateKey(measurement.to.date)))),
        scalePrices: unique(overlays.flatMap(overlay => overlay.scalePrices || [])),
        bands: unique(overlays.flatMap(overlay => overlay.bands || [])),
        readouts: unique(overlays.flatMap(overlay => overlay.readouts || [])) } : null, ...presentation,
      comparisons: orderedComparisons(presentation?.comparisons ?? [...parts.filter(part => !part.id.startsWith("state:")), ...parts.filter(part => part.id.startsWith("state:"))]
        .flatMap(part => part.comparisons || [])) });
  };
  {
    for (const preset of CHART_FILTER_PRESETS) if ((!selectedKeys || selectedKeys.includes(preset.key)) && matchesRecommendation(row, preset)) {
      if (preset.key === "breakout_watch") {
        const parts = evidence([{ field: "pullback20", operator: "between", value: 0, upper: 4 }, ...preset.metricRules]);
        const setup = evidence([], [], ["BREAKOUT_READY"])[0];
        if (setup) parts.push({ id: "state:BREAKOUT_READY", label: "공개 검색 분류", explanation: setup.label,
          comparisons: setup.comparisons, overlay: null, components: [setup] });
        const branch = finite(row.breakout_proximity_pct) && row.breakout_proximity_pct >= -1 && row.breakout_proximity_pct <= 3
          ? "40일 추정 상단보다 3% 아래~1% 위 조건 충족."
          : finite(row.box_width_pct) && row.box_width_pct <= 16 && finite(row.pullback20) && row.pullback20 >= 0 && row.pullback20 <= 3
            ? `40일 박스 폭 ${row.box_width_pct.toFixed(2)}% (16% 이하)·20일 최고 종가보다 0~3% 아래 조건 충족.`
            : "저장된 40일 조건은 충족했으나 세부 수치를 확인할 수 없습니다.";
        add(preset.key, preset.label, parts, `${preset.detail}\n${boxHelp}\n${branch}`, false,
          { observations: [proximity("pullback20", parts[0]), proximity("breakout_proximity_pct", parts[1])],
            comparisons: [...parts.flatMap(part => part.comparisons || []), ...boxComparisons()], details: undefined });
        grouped.add("BREAKOUT_READY"); grouped.add("BOX_TOP_NEAR");
        continue;
      }
      const parts = evidence(preset.metricRules, preset.comparisonRules.map(lineRuleToken));
      if (preset.patternName) {
        const setup = evidence([], [], [preset.patternName])[0];
        parts.unshift({ id: `state:${preset.patternName}`, label: "공개 검색 분류",
          explanation: SETUP_LABELS[preset.patternName] || preset.patternName,
          comparisons: setup?.comparisons, components: setup ? [setup] : undefined, overlay: null });
      }
      if (preset.chartConditions?.length) parts.push({ id: `flags:${preset.key}`, label: "함께 충족한 조건",
        explanation: preset.chartConditions.map(formatPublicChartCondition).join(" · "), overlay: null });
      add(preset.key, preset.label, parts, preset.detail);
    }
    const conditions = chartConditionsForRow(row);
    const quick: { key: string; rules: NumericSearchRule[]; help: string; caution?: boolean }[] = [
      { key: "BOX_TOP_NEAR", rules: [],
        help: boxHelp },
      { key: "EXTENDED", rules: [{ field: "gap20", operator: ">", value: 10 }, { field: "gap60", operator: ">", value: 18 }],
        help: "20일선보다 10% 초과 또는 60일선보다 18% 초과 높은 상태입니다. 가격 이격 주의 조건입니다.", caution: true },
      { key: "VOLATILITY_EXPANSION", rules: [{ field: "atr", operator: ">=", value: 3.5 }],
        help: "14일 ATR이 종가의 3.5% 이상인 상태입니다. 변동폭 주의 조건입니다.", caution: true },
      { key: "VOLUME_EXPANSION", rules: [{ field: "vol_ratio", operator: ">=", value: 1.5 }],
        help: "최근 5일 평균 거래량이 20일 평균 거래량의 1.5배 이상인 상태입니다." },
    ];
    for (const condition of quick) if ((!selectedKeys || selectedKeys.includes(condition.key)) && conditions.includes(condition.key) && !grouped.has(condition.key)) {
      if (condition.key === "BOX_TOP_NEAR") {
        const near = finite(row.breakout_proximity_pct) && row.breakout_proximity_pct >= -1 && row.breakout_proximity_pct <= 3;
        const narrow = finite(row.box_width_pct) && row.box_width_pct <= 16 && finite(row.pullback20) && row.pullback20 >= 0 && row.pullback20 <= 3;
        const rules: NumericSearchRule[] = near ? [{ field: "breakout_proximity_pct", operator: "between", value: -1, upper: 3 }]
          : narrow ? [{ field: "box_width_pct", operator: "<=", value: 16 }, { field: "pullback20", operator: "between", value: 0, upper: 3 }] : [];
        const parts = evidence(rules);
        const observations = near ? [proximity("breakout_proximity_pct", parts[0])] : narrow
          ? [{ label: "40일 박스 폭", value: `${row.box_width_pct!.toFixed(2)}% · 기준 16% 이하` }, proximity("pullback20", parts[1])] : [];
        const lower = facts.source.box40_lower ?? facts.source.box_lower;
        const boxDetail = `40일 고가의 82백분위·저가의 18백분위로 추정한 구간입니다. 횡보나 반복 저항을 확인한 박스는 아닙니다.${finite(lower) ? ` 하단 ${price(lower)}.` : ""}${finite(row.box_width_pct) ? ` 폭 ${row.box_width_pct.toFixed(2)}% (하단 기준).` : ""}`;
        add(condition.key, near ? "40일 추정 상단 근처" : narrow ? "좁은 가격대·20일 최고 종가 근접" : formatPublicChartCondition(condition.key),
          parts, `${condition.help}\n${boxDetail}`, false, { observations, comparisons: boxComparisons(), details: undefined,
            compactSummary: near || narrow ? undefined : "저장된 조건 · 세부 수치 확인 필요" });
        continue;
      }
      // OR branches are observations, not extra requirements for the saved condition flag.
      const rules = condition.key === "EXTENDED" ? condition.rules.filter(rule =>
        typeof row[rule.field as keyof PublicSignalRow] === "number" && Number(row[rule.field as keyof PublicSignalRow]) > rule.value) : condition.rules;
      const parts = evidence(rules);
      add(condition.key, formatPublicChartCondition(condition.key), parts, condition.help, condition.caution,
        condition.key === "EXTENDED" ? { comparisons: evidence(condition.rules).flatMap(part => (part.comparisons || []).map(comparison => ({
          ...comparison, criterion: `${comparison.criterion} · 둘 중 하나 (OR)`,
        }))) } : undefined);
    }
  }
  for (const setup of facts.status === "ok" ? facts.setups : []) if ((!selectedKeys || selectedKeys.includes(setup)) && (!grouped.has(setup) || selectedKeys?.includes(setup)) && Object.prototype.hasOwnProperty.call(SETUP_LABELS, setup)) {
    const parts = evidence([], [], [setup]);
    add(setup, SETUP_LABELS[setup], parts, parts[0]?.help);
  }
  return items;
}

/** Share the same verified recommendation and overlay across search and analysis.
 * Only consume the complete preset's own rules; manual or historical rules survive.
 */
export function groupRecommendationSearchEvidence(items: SearchChartEvidence[], chart: PublicStockChart | null | undefined,
  facts: ChartFacts | undefined, analysis: PatternAnalysis, row: PublicSignalRow | undefined,
  lookback: 60 | 120 | 240, params: URLSearchParams): SearchChartEvidence[] {
  const rules = params.getAll("rule").map(raw => ({ raw, rule: parseNumericToken(raw) }));
  const comparisons = params.getAll("compare").map(raw => ({ raw, rule: parseLineToken(raw) }));
  const selectedConditions = params.getAll("condition");
  const complete = CHART_FILTER_PRESETS.filter(preset =>
    (!preset.patternName || params.getAll("quick_pattern").includes(`${preset.key}:${preset.patternName}`))
    && (preset.chartConditions || []).every(key => selectedConditions.includes(key))
    && preset.metricRules.every(expected => rules.some(({ rule }) => rule && ruleSources(rule).includes(preset.key)
      && !rule.recentDays && !rule.requireCurrent && rule.field === expected.field
      && rule.operator === expected.operator && rule.value === expected.value && rule.upper === expected.upper))
    && preset.comparisonRules.every(expected => comparisons.some(({ rule }) => rule && ruleSources(rule).includes(preset.key)
      && !rule.recentDays && !rule.requireCurrent && rule.left === expected.left && rule.operator === expected.operator
      && rule.right === expected.right && rule.withinDays === expected.withinDays)));
  const selectedSetups = params.getAll("setup").filter(key => Object.prototype.hasOwnProperty.call(SETUP_LABELS, key));
  const keys = [...complete.map(preset => preset.key), ...selectedConditions, ...selectedSetups];
  const grouped = buildRecommendationEvidence(chart, facts, analysis, row, lookback, keys);
  if (!grouped.length) return items;
  const representedPresets = complete.filter(preset => grouped.some(item => item.id === `analysis:recommendation:${preset.key}`));
  const owners = new Set(representedPresets.map(preset => preset.key));
  const consumed = new Set([
    ...selectedSetups.filter(key => grouped.some(item => item.id === `analysis:recommendation:${key}`)).map(key => `setup:${key}`),
    ...rules.filter(({ rule }) => rule && !rule.recentDays && !rule.requireCurrent
      && ruleSources(rule).every(key => owners.has(key))
      && representedPresets.some(preset => preset.metricRules.some(expected => rule.field === expected.field
        && rule.operator === expected.operator && rule.value === expected.value && rule.upper === expected.upper)))
      .map(({ raw }) => `metric:${raw}`),
    ...comparisons.filter(({ rule }) => rule && !rule.recentDays && !rule.requireCurrent
      && ruleSources(rule).every(key => owners.has(key))
      && representedPresets.some(preset => preset.comparisonRules.some(expected => rule.left === expected.left
        && rule.operator === expected.operator && rule.right === expected.right && rule.withinDays === expected.withinDays)))
      .map(({ raw }) => `compare:${raw}`),
  ]);
  const removed = items.filter(item => consumed.has(item.id));
  return [...grouped.map(item => {
    const key = item.id.slice("analysis:recommendation:".length);
    const preset = representedPresets.find(preset => preset.key === key);
    const represented = removed.filter(part => {
      if (part.id === `setup:${key}`) return true;
      const rule = part.id.startsWith("metric:") ? parseNumericToken(part.id.slice(7)) : part.id.startsWith("compare:") ? parseLineToken(part.id.slice(8)) : null;
      return Boolean(preset && rule && ruleSources(rule).includes(key));
    });
    return { ...item, representedLabels: [...new Set([item.label,
      ...represented.map(part => part.label), ...(preset ? [preset.label, ...(preset.chartConditions || []).map(formatPublicChartCondition)] : []),
      ...(selectedConditions.includes(key) ? [formatPublicChartCondition(key)] : [])])],
    compactSummary: item.id === "analysis:recommendation:breakout_watch" ? "두 기준 근접 · 조건 충족" : item.label === "40일 추정 상단 근처"
      ? `상단 거리 분기로 충족 · ${item.observations?.[0]?.value || "수치 확인 필요"}`
      : item.label === "좁은 가격대·20일 최고 종가 근접" ? "좁은 가격대·20일 최고 종가 분기로 충족" : item.compactSummary };
  }),
    ...items.filter(item => !consumed.has(item.id))];
}
