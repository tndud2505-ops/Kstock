import type { StoredNumericRule, StoredLineRule } from "./searchConditionDrafts";

type Rule = StoredNumericRule | StoredLineRule;
export type ConditionSources = Record<string, string[]>;
export const MANUAL_SOURCE = "manual";
export const ruleSources = (rule: Rule) => rule.origin === "quick" && rule.sourceKey ? rule.sourceKey.split(",") : [MANUAL_SOURCE];
export function ruleIdentity(rule: Rule): string {
  const timing = [rule.recentDays || 0, Boolean(rule.requireCurrent), rule.version || 1];
  return JSON.stringify("field" in rule
    ? [rule.field, rule.operator, rule.value, rule.operator === "between" ? rule.upper : null, ...timing]
    : [rule.left, rule.operator, rule.right, rule.withinDays, ...timing]);
}
export function withSources<T extends Rule>(rule: T, sources: string[]): T {
  const unique = [...new Set(sources)];
  return { ...rule, origin: unique.some(key => key !== MANUAL_SOURCE) ? "quick" : "field" in rule ? rule.origin === "score" ? "score" : "metric" : "comparison",
    sourceKey: unique.some(key => key !== MANUAL_SOURCE) ? unique.join(",") : undefined };
}
export function mergeRecommendationRules<T extends Rule>(rules: T[]): T[] {
  const unique = new Map<string, T>();
  for (const rule of rules) {
    const key = ruleIdentity(rule), previous = unique.get(key);
    unique.set(key, previous ? withSources(previous, [...ruleSources(previous), ...ruleSources(rule)]) : rule);
  }
  return [...unique.values()];
}
export function removeRuleSource<T extends Rule>(rules: T[], source: string): T[] {
  return rules.flatMap(rule => {
    const sources = ruleSources(rule).filter(key => key !== source);
    return sources.length ? [withSources(rule, sources)] : [];
  });
}
export function recommendationKeys(rules: Rule[], patterns: { sourceKey: string }[], sources: ConditionSources): Set<string> {
  return new Set([...rules.flatMap(ruleSources), ...patterns.map(rule => rule.sourceKey), ...Object.values(sources).flat()].filter(key => key !== MANUAL_SOURCE));
}
/** Only report provable latest-state contradictions; past events may occur on different dates. */
export function conflictingRuleIds(rules: Rule[]): Set<string> {
  const conflicts = new Set<string>();
  const current = rules.filter(rule => !rule.recentDays && !("left" in rule && rule.operator.startsWith("cross_")));
  const interval = (rule: StoredNumericRule) => ({ low: [">", ">=", "between"].includes(rule.operator) ? rule.value : -Infinity,
    high: rule.operator === "between" ? rule.upper! : ["<", "<="].includes(rule.operator) ? rule.value : Infinity,
    openLow: rule.operator === ">", openHigh: rule.operator === "<" });
  for (let i = 0; i < current.length; i++) for (const b of current.slice(i + 1)) {
    const a = current[i]; let conflict = false;
    if ("field" in a && "field" in b && a.field === b.field) {
      const x = interval(a), y = interval(b);
      conflict = x.low > y.high || y.low > x.high || x.low === y.high && (x.openLow || y.openHigh) || y.low === x.high && (y.openLow || x.openHigh);
    } else if ("left" in a && "left" in b) {
      conflict = a.left === b.left && a.right === b.right && a.operator !== b.operator
        || a.left === b.right && a.right === b.left && a.operator === b.operator;
    }
    if (conflict) { conflicts.add(ruleIdentity(a)); conflicts.add(ruleIdentity(b)); }
  }
  return conflicts;
}
