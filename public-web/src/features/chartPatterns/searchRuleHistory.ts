import type { NumericField, RuleOperator, ComparisonField, ComparisonOperator } from "./searchConditionDefinitions";

export type RuleTiming = { recentDays?: number; requireCurrent?: boolean; version?: 2 };
export type NumericSearchRule = RuleTiming & { field: NumericField; operator: RuleOperator; value: number; upper?: number };
export type LineSearchRule = RuleTiming & { left: ComparisonField; right: Exclude<ComparisonField, "current_price">; operator: ComparisonOperator; withinDays: number | null };
/** Columnar, export-time values. Dates are ascending and include one prior bar for crossings. */
export type SearchHistory = { dates: string[]; columns: Record<string, Array<number | null>> };
export type RuleMatch = { date: string; value: number; right?: number };
export type RuleEvaluation = { matches: RuleMatch[]; current: boolean; included: boolean; insufficient: boolean };
export const finite = (value: unknown): value is number => typeof value === "number" && Number.isFinite(value);
export function satisfies(value: unknown, rule: Pick<NumericSearchRule, "operator" | "value" | "upper">): boolean {
  if (!finite(value)) return false;
  switch (rule.operator) {
    case ">=": return value >= rule.value;
    case ">": return value > rule.value;
    case "<=": return value <= rule.value;
    case "<": return value < rule.value;
    case "between": return finite(rule.upper) && rule.value <= rule.upper && value >= rule.value && value <= rule.upper;
  }
}
export function evaluateHistory(history: SearchHistory | undefined, rule: NumericSearchRule | LineSearchRule): RuleEvaluation {
  const result: RuleEvaluation = { matches: [], current: false, included: false, insufficient: false };
  if (!history?.dates.length) return { ...result, insufficient: true };
  const end = history.dates.length - 1;
  const numeric = "field" in rule;
  const cross = !numeric && rule.operator.startsWith("cross_");
  const days = cross ? rule.withinDays ?? 5 : rule.recentDays ?? 1;
  // Legacy URLs used an inclusive age bound (0..N). New controls use N sessions (0..N-1).
  const count = cross && rule.version !== 2 ? days + 1 : days;
  result.insufficient = history.dates.length < count + (cross ? 1 : 0);
  const start = Math.max(0, end - count + 1);
  const read = (field: string, i: number) => history.columns[field]?.[i];
  const up = !numeric && (rule.operator === ">" || rule.operator.includes("up"));
  const side = (i: number) => {
    if (numeric) return satisfies(read(rule.field, i), rule);
    const a = read(rule.left, i), b = read(rule.right, i);
    return finite(a) && finite(b) && (up ? a > b : a < b);
  };
  result.current = side(end);
  for (let i = end; i >= start; i--) {
    const a = read(numeric ? rule.field : rule.left, i);
    const b = numeric ? undefined : read(rule.right, i);
    const priorA = !numeric && cross ? read(rule.left, i - 1) : undefined;
    const priorB = !numeric && cross ? read(rule.right, i - 1) : undefined;
    if (!finite(a) || !numeric && !finite(b) || cross && (!finite(priorA) || !finite(priorB))) {
      result.insufficient = true; continue;
    }
    if (!side(i)) continue;
    if (cross && !(up ? priorA! <= priorB! : priorA! >= priorB!)) continue;
    result.matches.push({ date: history.dates[i], value: a, ...(!numeric ? { right: b! } : {}) });
  }
  const currentRequired = rule.requireCurrent || !numeric && ["cross_up_above", "cross_down_below"].includes(rule.operator);
  result.included = result.matches.length > 0 && (!currentRequired || result.current);
  return result;
}
export function numericRuleToken(rule: NumericSearchRule & { origin?: string; sourceKey?: string }) {
  return [rule.field, rule.operator, rule.value, rule.origin || "metric", rule.sourceKey || "", rule.upper ?? "", rule.recentDays ?? "", rule.requireCurrent ? "1" : "", rule.version === 2 ? "2" : ""].join(":");
}
export function lineRuleToken(rule: LineSearchRule & { origin?: string; sourceKey?: string }) {
  return [rule.left, rule.operator, rule.right, rule.withinDays ?? "", rule.origin || "comparison", rule.sourceKey || "", rule.recentDays ?? "", rule.requireCurrent ? "1" : "", rule.version === 2 ? "2" : ""].join(":");
}
export function tokenTiming(parts: string[], numeric: boolean): RuleTiming & { upper?: number } {
  const recent = Number(parts[6]);
  return { ...(numeric && parts[5] !== undefined && parts[5] !== "" && finite(Number(parts[5])) ? { upper: Number(parts[5]) } : {}),
    ...([3, 5, 10, 20].includes(recent) ? { recentDays: recent } : {}),
    ...(parts[7] === "1" ? { requireCurrent: true } : {}), ...(parts[8] === "2" ? { version: 2 as const } : {}) };
}
export function validSearchHistory(value: unknown): value is SearchHistory {
  if (!value || typeof value !== "object") return false;
  const h = value as SearchHistory;
  return Array.isArray(h.dates) && h.dates.length <= 22 && h.dates.every((d, i) => typeof d === "string" && /^\d{8}$/.test(d) && (!i || h.dates[i - 1] < d))
    && Boolean(h.columns) && typeof h.columns === "object" && Object.values(h.columns).every((values) => Array.isArray(values) && values.length === h.dates.length && values.every((v) => v === null || finite(v)));
}
