import type { ConditionSelection, SearchPreset } from "../chartPatterns/ConditionSearchDialog";
import { DEFAULT_PATTERN_OPTIONS } from "../chartPatterns/patternPresentation";
import { ruleIdentity, ruleSources, withSources, MANUAL_SOURCE } from "../chartPatterns/recommendationSelection";
import { eventRuleToken } from "../chartPatterns/searchEvents";

/** Display identity only. Matching and evaluation remain with the scanner. */
export function combinationCriteria(selection: ConditionSelection): Map<string, string> {
  const criteria = new Map<string, string>();
  const add = (key: string, value: unknown) => criteria.set(key, JSON.stringify(value));
  if (selection.query.trim()) add("query", selection.query.trim());
  if (selection.watchOnly) add("watchlist", true); // Existing v1 searches retain their meaning.
  if (selection.groupKeys.length) add("group", [...new Set(selection.groupKeys)].sort());
  if (selection.patternName) add("pattern", selection.patternName);
  for (const rule of selection.metricRules) add(`metric:${ruleIdentity(rule)}`, true);
  for (const rule of selection.comparisonRules) add(`compare:${ruleIdentity(rule)}`, true);
  for (const rule of selection.eventRules) add(`event:${eventRuleToken(rule)}`, true);
  for (const key of selection.selectedChartConditions) add(`condition-${key}`, true);
  for (const rule of selection.quickPatternRules) add(`quick-pattern:${rule.sourceKey}:${rule.patternName}`, true);
  const pattern = selection.classicPattern;
  for (const key of pattern.setups) add(`setup-${key}`, true);
  for (const key of pattern.facts) add(`fact-${key}`, [pattern.lookback, pattern.recent, pattern.stage, pattern.volume]);
  if (pattern.kind) add("classic-pattern", [pattern.kind, pattern.lookback, pattern.recent, pattern.stage, pattern.volume]);
  if (selection.periodPattern?.kind) {
    const { interval, kind, stage } = selection.periodPattern;
    add("period-pattern", [interval, kind, stage]);
  }
  return criteria;
}

export function sameCombinationCriteria(a: ConditionSelection, b: ConditionSelection): boolean {
  const left = combinationCriteria(a), right = combinationCriteria(b);
  return left.size === right.size && [...left].every(([key, value]) => right.get(key) === value);
}

export function combinationLabel(name: string, current: ConditionSelection, saved: ConditionSelection): string {
  const unchanged = sameCombinationCriteria(current, saved) && ownedCriteria(current, saved).size === combinationCriteria(saved).size;
  return `${name}${unchanged ? "" : " · 수정됨"}`;
}

/** Prefer unchanged criteria, then pair edited rules by their selected field.
 * This keeps a changed threshold inside its named combination while leaving
 * additional rules visible; ownership is bounded by the original rule count. */
function ownedCriteria(current: ConditionSelection, saved: ConditionSelection): Map<string, string> {
  const criteria = combinationCriteria(current), baseline = combinationCriteria(saved);
  type Rule = ConditionSelection["metricRules"][number] | ConditionSelection["comparisonRules"][number];
  const rules = (selection: ConditionSelection) => new Map<string, Rule>([
    ...selection.metricRules.map(rule => [`metric:${ruleIdentity(rule)}`, rule] as const),
    ...selection.comparisonRules.map(rule => [`compare:${ruleIdentity(rule)}`, rule] as const),
  ]);
  const currentRules = rules(current), savedRules = rules(saved);
  const belongs = (key: string, originalKey = key) => {
    const actual = currentRules.get(key), original = savedRules.get(originalKey);
    if (actual && original) return ruleSources(actual).some(owner => ruleSources(original).includes(owner));
    if (key.startsWith("condition-")) {
      const condition = key.slice(10);
      return (current.conditionSources?.[condition] ?? [MANUAL_SOURCE])
        .some(owner => (saved.conditionSources?.[condition] ?? [MANUAL_SOURCE]).includes(owner));
    }
    return true;
  };
  const owned = new Map([...criteria.keys()].filter(key => baseline.get(key) === criteria.get(key) && belongs(key)).map(key => [key, key]));
  for (const key of ["query", "group", "pattern", "classic-pattern", "period-pattern", ...current.classicPattern.facts.map(key => `fact-${key}`)]) {
    if (criteria.has(key) && baseline.has(key)) owned.set(key, key);
  }
  function pair<T>(currentRules: T[], savedRules: T[], key: (rule: T) => string, field: (rule: T) => string) {
    const unpaired = savedRules.filter(rule => !owned.has(key(rule)));
    for (const original of unpaired) {
      const edited = currentRules.find(rule => !owned.has(key(rule)) && field(rule) === field(original) && belongs(key(rule), key(original)));
      if (edited) owned.set(key(edited), key(original));
    }
  }
  pair(current.metricRules, saved.metricRules, rule => `metric:${ruleIdentity(rule)}`, rule => rule.field);
  pair(current.comparisonRules, saved.comparisonRules, rule => `compare:${ruleIdentity(rule)}`, rule => rule.left);
  pair(current.eventRules, saved.eventRules, rule => `event:${eventRuleToken(rule)}`,
    rule => rule.kind === "numeric" ? `${rule.kind}:${rule.field}` : rule.kind === "cross" || rule.kind === "recross" ? `${rule.kind}:${rule.left}` : rule.kind);
  return owned;
}

export function combinationOwnedKeys(current: ConditionSelection, saved: ConditionSelection): Set<string> {
  return new Set(ownedCriteria(current, saved).keys());
}

/** A single criterion edits the loaded combination; its name can then show modified. */
export function removeCombinationCriteria(current: ConditionSelection, saved: ConditionSelection, criterionKey?: string): ConditionSelection {
  const owned = new Map([...ownedCriteria(current, saved)].filter(([key]) => criterionKey === undefined || key === criterionKey));
  const owns = (key: string) => owned.has(key);
  function keepOtherOwners<T extends ConditionSelection["metricRules"][number] | ConditionSelection["comparisonRules"][number]>(rules: T[], originals: T[], prefix: string): T[] {
    return rules.flatMap(rule => {
      const originalKey = owned.get(`${prefix}:${ruleIdentity(rule)}`);
      if (!originalKey) return [rule];
      const original = originals.find(item => `${prefix}:${ruleIdentity(item)}` === originalKey);
      const removedOwners = original ? ruleSources(original) : ruleSources(rule);
      const remainingOwners = ruleSources(rule).filter(owner => !removedOwners.includes(owner));
      return remainingOwners.length ? [withSources(rule, remainingOwners)] : [];
    });
  }
  const conditionSources = Object.fromEntries(current.selectedChartConditions.map(key => {
    const owners = current.conditionSources?.[key] ?? [MANUAL_SOURCE];
    const removedOwners = owns(`condition-${key}`) ? saved.conditionSources?.[key] ?? [MANUAL_SOURCE] : [];
    return [key, owners.filter(owner => !removedOwners.includes(owner))];
  }).filter(([, owners]) => owners.length));
  return { ...current, savedCombinationId: criterionKey === undefined ? undefined : current.savedCombinationId,
    query: owns("query") ? "" : current.query,
    watchOnly: owns("watchlist") ? false : current.watchOnly,
    groupKeys: owns("group") ? [] : current.groupKeys,
    patternName: owns("pattern") ? "" : current.patternName,
    metricRules: keepOtherOwners(current.metricRules, saved.metricRules, "metric"),
    comparisonRules: keepOtherOwners(current.comparisonRules, saved.comparisonRules, "compare"),
    eventRules: current.eventRules.filter(rule => !owns(`event:${eventRuleToken(rule)}`)),
    selectedChartConditions: current.selectedChartConditions.filter(key => conditionSources[key]?.length),
    conditionSources,
    quickPatternRules: current.quickPatternRules.filter(rule => !owns(`quick-pattern:${rule.sourceKey}:${rule.patternName}`)),
    classicPattern: { ...current.classicPattern,
      ...(owns("classic-pattern") ? { kind: "", volume: false } : {}),
      setups: current.classicPattern.setups.filter(key => !owns(`setup-${key}`)),
      facts: current.classicPattern.facts.filter(key => !owns(`fact-${key}`)),
    },
    periodPattern: owns("period-pattern") ? null : current.periodPattern,
  };
}

/** Additional manual criteria stay visible alongside a named combination. */
export function combinationOwnsChip(key: string, current: ConditionSelection, saved: ConditionSelection): boolean {
  const keys = (selection: ConditionSelection): string[] => {
    if (key.startsWith("metric-")) {
      const rule = selection.metricRules.filter(item => ruleSources(item).includes(MANUAL_SOURCE))[Number(key.slice(7))];
      return rule ? [`metric:${ruleIdentity(rule)}`] : [];
    }
    if (key.startsWith("compare-")) {
      const rule = selection.comparisonRules.filter(item => ruleSources(item).includes(MANUAL_SOURCE))[Number(key.slice(8))];
      return rule ? [`compare:${ruleIdentity(rule)}`] : [];
    }
    if (key.startsWith("event-")) {
      const rule = selection.eventRules[Number(key.slice(6))];
      return rule ? [`event:${eventRuleToken(rule)}`] : [];
    }
    if (key.startsWith("quick-preset-")) {
      const source = key.slice(13);
      return [
        ...selection.metricRules.filter(rule => ruleSources(rule).includes(source)).map(rule => `metric:${ruleIdentity(rule)}`),
        ...selection.comparisonRules.filter(rule => ruleSources(rule).includes(source)).map(rule => `compare:${ruleIdentity(rule)}`),
        ...selection.quickPatternRules.filter(rule => rule.sourceKey === source).map(rule => `quick-pattern:${source}:${rule.patternName}`),
        ...selection.selectedChartConditions.filter(condition => selection.conditionSources?.[condition]?.includes(source)).map(condition => `condition-${condition}`),
      ];
    }
    return [key];
  };
  const keysInChip = keys(current), owned = ownedCriteria(current, saved);
  return keysInChip.length > 0 && keysInChip.every(item => owned.has(item));
}

export function presetModified(selection: ConditionSelection, preset: SearchPreset): boolean {
  const expected: ConditionSelection = {
    query: "", watchOnly: false, groupKeys: [], patternName: "", classicPattern: { ...DEFAULT_PATTERN_OPTIONS },
    quickPatternRules: preset.patternName ? [{ sourceKey: preset.key, patternName: preset.patternName }] : [],
    selectedChartConditions: preset.chartConditions ?? [], metricRules: preset.metricRules, comparisonRules: preset.comparisonRules, eventRules: [],
  };
  return !sameCombinationCriteria(expected, { ...expected,
    metricRules: selection.metricRules.filter(rule => ruleSources(rule).includes(preset.key)),
    comparisonRules: selection.comparisonRules.filter(rule => ruleSources(rule).includes(preset.key)),
    quickPatternRules: selection.quickPatternRules.filter(rule => rule.sourceKey === preset.key),
    selectedChartConditions: selection.selectedChartConditions.filter(key => selection.conditionSources?.[key]?.includes(preset.key)),
  });
}
