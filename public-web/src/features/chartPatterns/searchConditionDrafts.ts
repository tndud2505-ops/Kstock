import {
  NUMERIC_FIELD_CONFIG, NUMERIC_FIELD_OPTIONS, SCORE_FIELD_OPTIONS,
  COMPARISON_FIELD_LABELS, COMPARISON_OPERATOR_LABELS,
  type NumericField, type RuleOperator, type ComparisonField, type ComparisonOperator,
} from "./searchConditionDefinitions";
import { numericRuleToken, lineRuleToken, tokenTiming, type NumericSearchRule, type LineSearchRule } from "./searchRuleHistory";
import { DEFAULT_EVENT_RULE, EVENT_WINDOWS, eventRuleToken, parseEventRule, type SearchEventRule, type EventWindow } from "./searchEvents";

export type ConditionBuilderTab = "general" | "events" | "score";
export type ConditionOrigin = "quick" | "metric" | "comparison" | "score";
export type StoredNumericRule = NumericSearchRule & { origin?: ConditionOrigin; sourceKey?: string };
export type StoredLineRule = LineSearchRule & { withinDays: EventWindow | null; origin?: ConditionOrigin; sourceKey?: string };
export type LegacyDraft = { kind: "metric" | "comparison"; token: string };
export type ConditionDrafts = {
  tab: ConditionBuilderTab; generalItem: "metric" | "line";
  metric: StoredNumericRule; score: StoredNumericRule; comparison: StoredLineRule;
  event: SearchEventRule; legacy: LegacyDraft[];
};
export const CONDITION_DRAFTS_KEY = "kstock.search-condition-drafts.v2";
export const LEGACY_DRAFTS_KEY = "kstock.search-condition-drafts.v1";
const origins = new Set<ConditionOrigin>(["quick", "metric", "comparison", "score"]);
const numericOperators = new Set<RuleOperator>([">=", ">", "<=", "<", "between"]);
export const isScoreField = (field: NumericField) => SCORE_FIELD_OPTIONS.some((f) => f.value === field);

export function parseNumericToken(raw: string, draft = false): StoredNumericRule | null {
  if (raw.length > 500) return null;
  const parts = raw.split(":"), [fieldText, operatorText, numericText, originText, sourceKey] = parts;
  const field = fieldText as NumericField, operator = operatorText as RuleOperator;
  const value = numericText === "" || numericText === undefined ? NaN : Number(numericText);
  if (!NUMERIC_FIELD_OPTIONS.some((f) => f.value === field) || !numericOperators.has(operator) || !draft && !Number.isFinite(value)) return null;
  const timing = tokenTiming(parts, true), score = isScoreField(field);
  if (!draft && operator === "between" && (!Number.isFinite(timing.upper) || value > timing.upper!)) return null;
  const origin = origins.has(originText as ConditionOrigin) ? originText as ConditionOrigin : score ? "score" : "metric";
  return { ...timing, ...(score ? { recentDays: undefined, requireCurrent: false } : {}), field, operator, value, origin, ...(origin === "quick" && sourceKey ? { sourceKey } : {}) };
}

export function parseLineToken(raw: string): StoredLineRule | null {
  if (raw.length > 500) return null;
  const parts = raw.split(":"), [leftText, operatorText, rightText, window, originText, sourceKey] = parts;
  const left = leftText as ComparisonField, right = rightText as StoredLineRule["right"], operator = operatorText as ComparisonOperator;
  if (!Object.prototype.hasOwnProperty.call(COMPARISON_FIELD_LABELS, left) || !Object.prototype.hasOwnProperty.call(COMPARISON_FIELD_LABELS, right)
    || rightText === "current_price" || leftText === rightText || !Object.prototype.hasOwnProperty.call(COMPARISON_OPERATOR_LABELS, operator)) return null;
  const origin = origins.has(originText as ConditionOrigin) ? originText as ConditionOrigin : "comparison";
  return { ...tokenTiming(parts, false), left, operator, right,
    withinDays: operator.startsWith("cross_") && EVENT_WINDOWS.includes(Number(window) as EventWindow) ? Number(window) as EventWindow : null,
    origin, ...(origin === "quick" && sourceKey ? { sourceKey } : {}) };
}

export function defaultConditionDrafts(): ConditionDrafts {
  const numeric = (field: NumericField): StoredNumericRule => ({ field, operator: NUMERIC_FIELD_CONFIG[field].defaultOperator, value: NUMERIC_FIELD_CONFIG[field].defaultValue });
  return { tab: "general", generalItem: "metric", metric: numeric("gap20"), score: numeric("total_score"),
    comparison: { left: "current_price", operator: ">", right: "ma20", withinDays: null }, event: { ...DEFAULT_EVENT_RULE }, legacy: [] };
}

function object(raw: string | null): Record<string, unknown> | null {
  try { const value = JSON.parse(raw || "null"); return value && typeof value === "object" && !Array.isArray(value) ? value : null; } catch { return null; }
}

/** Draft migration changes editor grouping, never applies or reinterprets an old URL. */
export function decodeConditionDrafts(current: string | null, old: string | null): ConditionDrafts {
  const defaults = defaultConditionDrafts(), v2 = object(current), legacy = v2?.version === 2 ? null : object(old), saved = v2?.version === 2 ? v2 : legacy;
  if (!saved) return defaults;
  const metric = typeof saved.metric === "string" ? parseNumericToken(saved.metric, true) : null;
  const score = typeof saved.score === "string" ? parseNumericToken(saved.score, true) : null;
  const line = typeof saved.comparison === "string" ? parseLineToken(saved.comparison) : null;
  const isCross = Boolean(line?.operator.startsWith("cross_"));
  const preserved: LegacyDraft[] = [];
  if (legacy) {
    if (metric?.recentDays && typeof saved.metric === "string") preserved.push({ kind: "metric", token: saved.metric });
    if (line && (line.recentDays || isCross) && typeof saved.comparison === "string") preserved.push({ kind: "comparison", token: saved.comparison });
  } else if (Array.isArray(saved.legacy)) {
    for (const entry of saved.legacy.slice(0, 2)) {
      if (entry && typeof entry === "object" && typeof entry.token === "string"
        && (entry.kind === "metric" ? parseNumericToken(entry.token, true) : entry.kind === "comparison" ? parseLineToken(entry.token) : false)) preserved.push({ kind: entry.kind, token: entry.token });
    }
  }
  let event = typeof saved.event === "string" ? parseEventRule(saved.event, true) : null;
  if (!event && legacy && line && isCross) event = { version: 3, kind: "cross", left: line.left, right: line.right, direction: line.operator.includes("up") ? "up" : "down", window: line.withinDays ?? 5 };
  const migratedTab: ConditionBuilderTab = saved.tab === "score" ? "score" : saved.tab === "comparison" && isCross ? "events" : "general";
  return {
    tab: legacy ? migratedTab : ["general", "events", "score"].includes(String(saved.tab)) ? saved.tab as ConditionBuilderTab : defaults.tab,
    generalItem: legacy ? saved.tab === "comparison" && !isCross ? "line" : "metric" : saved.generalItem === "line" ? "line" : "metric",
    metric: metric && !isScoreField(metric.field) ? { ...metric, version: 2, recentDays: undefined, requireCurrent: false } : defaults.metric,
    score: score && isScoreField(score.field) ? score : defaults.score,
    comparison: line ? { ...line, operator: line.operator.includes("down") || line.operator === "<" ? "<" : ">", version: 2, withinDays: null, recentDays: undefined, requireCurrent: false } : defaults.comparison,
    event: event || defaults.event, legacy: preserved,
  };
}

export function encodeConditionDrafts(drafts: ConditionDrafts): string {
  return JSON.stringify({ version: 2, tab: drafts.tab, generalItem: drafts.generalItem,
    metric: numericRuleToken(drafts.metric), score: numericRuleToken(drafts.score), comparison: lineRuleToken(drafts.comparison),
    event: eventRuleToken(drafts.event), legacy: drafts.legacy });
}

export function readConditionDrafts(): ConditionDrafts {
  try { return decodeConditionDrafts(window.localStorage.getItem(CONDITION_DRAFTS_KEY), window.localStorage.getItem(LEGACY_DRAFTS_KEY)); }
  catch { return defaultConditionDrafts(); }
}
