import { PeriodPatternControls } from "./PeriodPatternControls";
import { periodFilterLabel, type PeriodPatternFilter } from "./timeframeSearch";
import { useEffect, useId, useRef, useState, type KeyboardEvent } from "react";
import { SavedSearchMenu, SavedCombinationSave } from "../savedResearch/SavedSearchMenu";
import { combinationLabel, combinationOwnedKeys, presetModified, removeCombinationCriteria } from "../savedResearch/savedCombinations";
import { eventRuleValidationMessage } from "./searchConditionValidation";
import { useBrowserResearch } from "../savedResearch/useBrowserResearch";
import { scannerIndustryLabel } from "../publicComparisonIndustry";
import { formatChartSearchCondition as formatPublicChartCondition } from "./recommendationDefinitions";
import { GeneralRuleBuilder, EventRuleBuilder, ScoreRuleBuilder, PresetCrossRuleBuilder, selectEventItem, RuleHelp } from "./SearchConditionBuilders";
import { CONDITION_ITEMS } from "./SearchConditionPicker";
import { METRIC_FAMILIES, NUMERIC_FIELD_CONFIG, OPERATOR_LABELS, metricParameters, metricChipLabel, comparisonChipLabel, type NumericField } from "./searchConditionDefinitions";
import { readConditionDrafts, encodeConditionDrafts, CONDITION_DRAFTS_KEY, parseNumericToken, parseLineToken, isScoreField, type StoredNumericRule, type StoredLineRule } from "./searchConditionDrafts";
import { eventRuleHelp, eventRuleLabel, eventRuleToken, parseEventRule, type SearchEventRule } from "./searchEvents";
import { DEFAULT_PATTERN_OPTIONS, SETUP_LABELS, PATTERN_LABELS, type PatternOptions } from "./patternPresentation";
import { SETUP_DETAILS } from "./patternExplanations";
import { PatternFilterPanel } from "./PatternControls";
import "./conditionSearchDialog.css";
import { mergeRecommendationRules, ruleIdentity, ruleSources, withSources, recommendationKeys, conflictingRuleIds, MANUAL_SOURCE, type ConditionSources } from "./recommendationSelection";

export type ConditionSelection = {
  query: string; groupKeys: string[]; watchOnly: boolean; savedCombinationId?: string;
  patternName: string; classicPattern: PatternOptions; periodPattern?: PeriodPatternFilter | null;
  quickPatternRules: { sourceKey: string; patternName: string }[];
  selectedChartConditions: string[]; metricRules: StoredNumericRule[];
  conditionSources?: ConditionSources;
  comparisonRules: StoredLineRule[]; eventRules: SearchEventRule[];
};
export type SearchPreset = {
  key: string; label: string; detail: string; patternName: string;
  chartConditions?: string[]; metricRules: StoredNumericRule[]; comparisonRules: StoredLineRule[];
};
type Section = "quick" | "general" | "events" | "chart" | "score" | "category";
function navigateTabs(event: KeyboardEvent<HTMLDivElement>) {
  if (!["ArrowDown", "ArrowUp", "ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
  const buttons = Array.from(event.currentTarget.querySelectorAll<HTMLButtonElement>('[role="tab"]'));
  const index = buttons.indexOf(document.activeElement as HTMLButtonElement);
  if (index < 0) return;
  const next = event.key === "Home" ? 0 : event.key === "End" ? buttons.length - 1
    : (index + (["ArrowDown", "ArrowRight"].includes(event.key) ? 1 : -1) + buttons.length) % buttons.length;
  event.preventDefault(); buttons[next].focus(); buttons[next].click();
}
type Entry = { id: number } & (
  { kind: "metric"; value: StoredNumericRule } | { kind: "line"; value: StoredLineRule } | { kind: "event"; value: SearchEventRule }
);
type SelectedRow = {
  key: string; criterionKey: string; label: string; type: string; owners: string[];
  remove: () => void; removeOwner?: (owner: string) => void; edit?: () => void;
  detail?: string; invalid?: boolean; conflict?: boolean;
};
const entryCriterionKey = (entry: Entry) => entry.kind === "event" ? `event:${eventRuleToken(entry.value)}`
  : `${entry.kind === "metric" ? "metric" : "compare"}:${ruleIdentity(entry.value)}`;
function SelectedFilterRow({ row, nested = false, onRemove = row.remove }: { row: SelectedRow; nested?: boolean; onRemove?: () => void }) {
  return <div className={`condition-selected-row${row.invalid ? " is-invalid" : ""}`}>
    {!nested && <span className="condition-selected-type">{row.type}</span>}
    {row.edit ? <button type="button" className="condition-selected-edit" onClick={row.edit}>{row.invalid ? "기준값 확인 필요" : row.label}</button>
      : row.detail ? <details className="condition-composition"><summary>{row.label}</summary><p>{row.detail}</p></details> : <span className="condition-selected-label">{row.label}</span>}
    {row.conflict && <span className="condition-conflict">조건 충돌</span>}
    <button type="button" aria-label={`${row.label} 해제`} onClick={onRemove}>×</button>
  </div>;
}
const SECTIONS: { key: Section; label: string }[] = [
  { key: "quick", label: "저장된 조합" }, { key: "general", label: "조건" },
  { key: "events", label: "이벤트" }, { key: "chart", label: "차트 모양" }, { key: "score", label: "점수" },
  { key: "category", label: "테마·산업군" },
];
const VOLUME_CHOICE = "condition:VOLUME_EXPANSION";
const RISK_CHOICES = ["condition:EXTENDED", "condition:VOLATILITY_EXPANSION"];
type RecommendationOption = { id: string; label: string; selected: boolean; onSelect: () => void };
function RecommendationChoice({ option }: { option: RecommendationOption }) {
  return <div className={`condition-recommendation-choice${option.selected ? " is-selected" : ""}`}>
    <button type="button" className="condition-recommendation-toggle" aria-label={option.label}
      aria-pressed={option.selected} onClick={option.onSelect}>
      <span><strong>{option.label}</strong><small>기본</small></span>
      <span className="condition-recommendation-mark" aria-hidden="true">{option.selected ? "✓" : "+"}</span>
    </button>
  </div>;
}
const sectionOf = (entry: Entry): Section => entry.kind === "event" || entry.kind === "line" && entry.value.operator.startsWith("cross_")
  ? "events" : entry.kind === "metric" && isScoreField(entry.value.field) ? "score" : "general";
const itemOf = (entry: Entry) => entry.kind === "event" ? entry.value.kind === "numeric" ? metricParameters(entry.value.field).family : entry.value.kind
  : entry.kind === "line" ? entry.value.operator.startsWith("cross_") ? "cross" : "line" : isScoreField(entry.value.field) ? entry.value.field : metricParameters(entry.value.field).family;
const entryLabel = (entry: Entry) => entry.kind === "event" ? eventRuleLabel(entry.value)
  : (entry.kind === "line" ? comparisonChipLabel(entry.value) : metricChipLabel(entry.value)).replace(/ · 최신 (일봉|자료) 기준$/, "");
const validEntry = (entry: Entry) => entry.kind === "event" ? Boolean(parseEventRule(eventRuleToken(entry.value)))
  : entry.kind === "line" || Number.isFinite(entry.value.value) && (entry.value.operator !== "between" || Number.isFinite(entry.value.upper) && entry.value.value <= entry.value.upper!);
function scoreFieldHelp(field: NumericField, _comparison = false) {
  return `${NUMERIC_FIELD_CONFIG[field].detail}${isScoreField(field) ? " 조건은 화면 반올림 전 점수로 비교합니다." : ""}`;
}
function conditionHelp(entry: Entry, comparison = false) {
  if (entry.kind === "event") return eventRuleHelp(entry.value);
  if (entry.kind === "line") return `${comparisonChipLabel(entry.value)}. ${entry.value.operator.startsWith("cross_") || entry.value.recentDays ? "이전 링크의 조건과 기간을 그대로 유지합니다. 과거의 현재가는 해당 거래일의 종가입니다." : "위는 초과(>), 아래는 미만(<)이며 같은 값은 포함하지 않습니다. 최신 확정 일봉 기준이며 현재가는 해당 일봉의 종가입니다."}`;
  const rule = entry.value, parameters = metricParameters(rule.field);
  const meaning = parameters.family === "rsi" ? "14거래일 종가의 상승·하락 강도(0~100)입니다. 예: 30 미만은 낮은 RSI 종목을 찾습니다. 매수·매도 신호는 아닙니다."
    : parameters.family === "gap" && Number.isFinite(rule.value)
    ? `현재가가 ${parameters.period}일선보다 얼마나 높거나 낮은지 찾습니다. +3%는 3% 높은 가격, −3%는 3% 낮은 가격입니다. 선택한 범위는 ${rule.operator === "between" ? `${rule.value}~${rule.upper}%` : `${rule.value}% ${OPERATOR_LABELS[rule.operator]}`}입니다.`
    : scoreFieldHelp(rule.field, comparison);
  return `${meaning} ${rule.recentDays ? "선택한 과거 기간의 조건 충족 여부를 확인합니다. 현재가는 해당 거래일의 종가입니다." : isScoreField(rule.field) ? "최신 공개 점수 기준입니다." : "최신 확정 일봉 기준입니다."}${rule.operator === "between" ? " 범위는 양 끝값을 포함합니다." : ""}`;
}

export function ConditionSearchDialog({ initial, presets, quickConditions, themes, industries, onApply, onClose, comparison = false,
  savedSearchQuery, readSavedSearch, hasCustomSort }: {
  initial: ConditionSelection; presets: SearchPreset[]; quickConditions: { key: string; label: string; detail: string }[];
  themes: { query: string; label: string }[]; industries: { value: string; label: string; count: number; children?: { value: string; label: string; count: number }[] }[];
  onApply: (value: ConditionSelection, resetSort: boolean, savedQuery?: string) => void; onClose: () => void; comparison?: boolean;
  savedSearchQuery: (value: ConditionSelection, resetSort: boolean, savedQuery?: string) => string; readSavedSearch: (query: string) => ConditionSelection;
  hasCustomSort: boolean;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const { searches } = useBrowserResearch();
  const selectedPanelId = useId();
  const [selectedExpanded, setSelectedExpanded] = useState(() => {
    try { return localStorage.getItem("kstock.condition-selected-expanded") !== "false"; } catch { return true; }
  });
  const toggleSelected = () => setSelectedExpanded(previous => {
    try { localStorage.setItem("kstock.condition-selected-expanded", String(!previous)); } catch { /* Optional preference. */ }
    return !previous;
  });
  const [savedSortQuery, setSavedSortQuery] = useState<string>();
  const [resetSort, setResetSort] = useState(false);
  const nextId = useRef(0);
  const [saved, setSaved] = useState(readConditionDrafts);
  const [section, setSection] = useState<Section>(() => {
    try { const last = localStorage.getItem("kstock.condition-section"); if (SECTIONS.some(s => s.key === last)) return last as Section; } catch { /* Optional preference. */ }
    return "quick";
  });
  const [selection, setSelection] = useState(() => structuredClone(initial));
  const [entries, setEntries] = useState<Entry[]>(() => [
    ...mergeRecommendationRules(initial.metricRules).map(value => ({ id: nextId.current++, kind: "metric" as const, value: { ...value } })),
    ...mergeRecommendationRules(initial.comparisonRules).map(value => ({ id: nextId.current++, kind: "line" as const, value: { ...value } })),
    ...initial.eventRules.map(value => ({ id: nextId.current++, kind: "event" as const, value: { ...value } })),
  ]);
  const [activeId, setActiveId] = useState<number | null>(null);
  const editorRef = useRef<HTMLDivElement>(null);
  const [query, setQuery] = useState("");
  const [categoryKind, setCategoryKind] = useState<"industry" | "theme">("industry");
  const categoryMatches = (label: string) => label.toLowerCase().includes(query.trim().toLowerCase());
  const visibleIndustries = industries.filter(item => categoryMatches(item.label) || item.children?.some(child => categoryMatches(child.label)));
  const allIndustryChoices = industries.flatMap(item => [item, ...(item.children || [])]);
  const industryLabel = (key: string) => allIndustryChoices.find(item => item.value === key)?.label || scannerIndustryLabel(key);
  const toggleIndustry = (key: string) => setSelection(prev => ({ ...prev, groupKeys: prev.groupKeys.includes(key) ? prev.groupKeys.filter(value => value !== key) : [...prev.groupKeys, key] }));
  const [legacy, setLegacy] = useState(saved.legacy);
  const active = entries.find(entry => entry.id === activeId && sectionOf(entry) === section);
  useEffect(() => {
    const element = dialog.current!, previous = document.activeElement as HTMLElement | null;
    const overflow = document.body.style.overflow;
    element.showModal(); document.body.style.overflow = "hidden";
    return () => { element.close(); document.body.style.overflow = overflow; previous?.focus({ preventScroll: true }); };
  }, []);
  useEffect(() => { try { localStorage.setItem("kstock.condition-section", section); } catch { /* Optional preference. */ } }, [section]);
  useEffect(() => { editorRef.current?.scrollIntoView({ block: "nearest" }); }, [activeId]);
  useEffect(() => {
    try { localStorage.setItem(CONDITION_DRAFTS_KEY, encodeConditionDrafts(saved)); } catch { /* Search works without storage. */ }
  }, [saved]);
  const changeSection = (value: Section) => { setSection(value); setActiveId(null); setQuery(""); };
  const removeEntry = (id: number) => { setEntries(prev => prev.filter(entry => entry.id !== id)); if (activeId === id) setActiveId(null); };
  const removeEntryOwner = (id: number, owner: string) => {
    setEntries(prev => prev.flatMap(entry => {
      if (entry.id !== id || entry.kind === "event") return [entry];
      const owners = ruleSources(entry.value).filter(value => value !== owner);
      return owners.length ? [{ ...entry, value: withSources(entry.value, owners) } as Entry] : [];
    }));
    if (activeId === id) setActiveId(null);
  };
  const selectItem = (item: string) => {
    const existing = entries.find(entry => sectionOf(entry) === section && itemOf(entry) === item);
    if (existing) { setActiveId(existing.id); return; }
    const id = nextId.current++;
    let entry: Entry;
    if (section === "events") {
      const savedItem = saved.event.kind === "numeric" ? metricParameters(saved.event.field).family : saved.event.kind;
      entry = { id, kind: "event", value: item === savedItem ? { ...saved.event } : selectEventItem(saved.event, item) };
    } else if (item === "line") entry = { id, kind: "line", value: { ...saved.comparison, version: 2, recentDays: undefined, requireCurrent: false, withinDays: null, origin: "comparison" } };
    else {
      const previous = section === "score" ? saved.score : saved.metric;
      const field = section === "score" ? item as NumericField : METRIC_FAMILIES.find(f => f.value === item)!.defaultField;
      const config = NUMERIC_FIELD_CONFIG[field];
      const remembered = section === "score" ? previous.field === field : metricParameters(previous.field).family === item;
      entry = { id, kind: "metric", value: { ...(remembered ? previous : { field, operator: config.defaultOperator, value: config.defaultValue }),
        recentDays: undefined, requireCurrent: false, version: 2, origin: section === "score" ? "score" : "metric" } };
    }
    setEntries(prev => [...prev, entry]); setActiveId(id);
  };
  const update = (entry: Entry) => {
    setEntries(prev => prev.map(row => row.id === entry.id ? entry : row));
    setSaved(prev => entry.kind === "event" ? { ...prev, tab: "events", event: entry.value }
      : entry.kind === "line" ? { ...prev, tab: "general", generalItem: "line", comparison: entry.value }
      : isScoreField(entry.value.field) ? { ...prev, tab: "score", score: entry.value }
      : { ...prev, tab: "general", generalItem: "metric", metric: entry.value });
  };
  const sourcesFor = (key: string) => selection.conditionSources?.[key] ?? [MANUAL_SOURCE];
  const presetKeys = recommendationKeys(entries.flatMap(e => e.kind === "event" ? [] : [e.value]), selection.quickPatternRules, selection.conditionSources ?? {});
  const removePreset = (key: string) => {
    setEntries(prev => prev.flatMap(entry => {
      if (entry.kind === "event") return [entry];
      const owners = ruleSources(entry.value).filter(owner => owner !== key);
      return owners.length ? [{ ...entry, value: withSources(entry.value, owners) } as Entry] : [];
    }));
    setSelection(prev => {
      const conditionSources = Object.fromEntries(prev.selectedChartConditions.map(condition => [condition, (prev.conditionSources?.[condition] ?? [MANUAL_SOURCE]).filter(owner => owner !== key)]));
      return { ...prev, quickPatternRules: prev.quickPatternRules.filter(rule => rule.sourceKey !== key), conditionSources,
        selectedChartConditions: prev.selectedChartConditions.filter(condition => conditionSources[condition].length) };
    });
  };
  const choosePreset = (value: SearchPreset) => {
    if (presetKeys.has(value.key)) { removePreset(value.key); return; }
    const additions: Entry[] = [
      ...value.metricRules.map(rule => ({ id: nextId.current++, kind: "metric" as const, value: withSources(rule, [value.key]) })),
      ...value.comparisonRules.map(rule => ({ id: nextId.current++, kind: "line" as const, value: withSources(rule, [value.key]) })),
    ];
    setEntries(prev => {
      const result = [...prev];
      for (const addition of additions) {
        const index = result.findIndex(entry => entry.kind !== "event" && addition.kind !== "event" && entry.kind === addition.kind && ruleIdentity(entry.value) === ruleIdentity(addition.value));
        if (index < 0) result.push(addition);
        else { const existing = result[index]; if (existing.kind !== "event" && addition.kind !== "event") result[index] = { ...existing, value: withSources(existing.value, [...ruleSources(existing.value), value.key]) } as Entry; }
      }
      return result;
    });
    setSelection(prev => ({ ...prev, quickPatternRules: [...prev.quickPatternRules, ...(value.patternName ? [{ sourceKey: value.key, patternName: value.patternName }] : [])],
      selectedChartConditions: [...new Set([...prev.selectedChartConditions, ...value.chartConditions ?? []])],
      conditionSources: { ...prev.conditionSources, ...Object.fromEntries((value.chartConditions ?? []).map(key => [key,
        [...new Set([...(prev.conditionSources?.[key] ?? (prev.selectedChartConditions.includes(key) ? [MANUAL_SOURCE] : [])), value.key])]])) } }));
  };
  const chooseQuick = (key: string) => setSelection(prev => {
    const current = prev.conditionSources?.[key] ?? (prev.selectedChartConditions.includes(key) ? [MANUAL_SOURCE] : []);
    const owners = current.includes(MANUAL_SOURCE) ? current.filter(owner => owner !== MANUAL_SOURCE) : [...current, MANUAL_SOURCE];
    return { ...prev, conditionSources: { ...prev.conditionSources, [key]: owners },
      selectedChartConditions: owners.length ? [...new Set([...prev.selectedChartConditions, key])] : prev.selectedChartConditions.filter(condition => condition !== key) };
  });
  const pattern = selection.classicPattern;
  const patternRows = [
    ...(selection.periodPattern?.kind ? [{ key: "period-pattern", label: periodFilterLabel(selection.periodPattern), remove: () => setSelection(prev => ({ ...prev, periodPattern: null })) }] : []),
    ...pattern.setups.map(key => ({ key: `setup-${key}`, label: SETUP_LABELS[key], remove: () => setSelection(prev => ({ ...prev, classicPattern: { ...prev.classicPattern, setups: prev.classicPattern.setups.filter(v => v !== key) } })) })),
    ...pattern.facts.map(key => ({ key: `fact-${key}`, label: `${PATTERN_LABELS[key]} · ${comparison ? 120 : pattern.lookback}봉`, remove: () => setSelection(prev => ({ ...prev, classicPattern: { ...prev.classicPattern, facts: prev.classicPattern.facts.filter(v => v !== key) } })) })),
    ...(pattern.kind ? [{ key: "pattern", label: `${PATTERN_LABELS[pattern.kind]} · ${comparison ? 120 : pattern.lookback}봉 / 최근 ${pattern.recent}봉`, remove: () => setSelection(prev => ({ ...prev, classicPattern: { ...prev.classicPattern, kind: "", volume: false } })) }] : []),
  ];
  const directConditions = selection.selectedChartConditions.filter(key => sourcesFor(key).includes(MANUAL_SOURCE));
  const conflicts = conflictingRuleIds(entries.flatMap(entry => entry.kind === "event" ? [] : [entry.value]));
  const primaryTypes = [...new Set([selection.patternName, ...selection.quickPatternRules.map(rule => rule.patternName)].filter(Boolean))];
  const patternConflict = primaryTypes.length > 1;
  const volatilityConflict = selection.selectedChartConditions.includes("VOLATILITY_EXPANSION") && [...primaryTypes, ...selection.classicPattern.setups].some(type => ["EARLY_TURN", "TIGHT_BASE"].includes(type));
  const selectedTheme = themes.find(theme => theme.query === selection.query);
  const count = mergeRecommendationRules(entries.filter(e => e.kind !== "event").map(e => e.value as StoredNumericRule | StoredLineRule)).length + entries.filter(e => e.kind === "event").length + selection.selectedChartConditions.length + patternRows.length + primaryTypes.length + Number(Boolean(selection.query.trim())) + selection.groupKeys.length;
  const invalid = entries.some(entry => !validEntry(entry));
  const currentSelection = (): ConditionSelection => {
    const value = { ...selection,
      metricRules: mergeRecommendationRules(entries.flatMap(e => e.kind === "metric" ? [e.value] : [])),
      comparisonRules: mergeRecommendationRules(entries.flatMap(e => e.kind === "line" ? [e.value] : [])),
      eventRules: entries.flatMap(e => e.kind === "event" ? [e.value] : []),
    };
    const named = searches.find(search => search.id === value.savedCombinationId);
    if (!named || !combinationOwnedKeys(value, readSavedSearch(named.query)).size) value.savedCombinationId = undefined;
    return value;
  };
  const clearSelection = () => {
    setEntries([]); setActiveId(null); setResetSort(true); setSavedSortQuery(undefined);
    setSelection({ query: "", groupKeys: [], watchOnly: false, patternName: "", classicPattern: { ...DEFAULT_PATTERN_OPTIONS },
      quickPatternRules: [], selectedChartConditions: [], conditionSources: {}, metricRules: [], comparisonRules: [], eventRules: [] });
  };
  const apply = () => {
    if (invalid) return;
    try { localStorage.setItem(CONDITION_DRAFTS_KEY, encodeConditionDrafts({ ...saved, legacy })); } catch { /* Optional storage. */ }
    onApply(currentSelection(), resetSort, savedSortQuery);
  };
  const draft = currentSelection();
  const loadedSearch = searches.find(search => search.id === draft.savedCombinationId);
  const loadedCriteria = loadedSearch ? readSavedSearch(loadedSearch.query) : null;
  const loadedLabel = loadedSearch && loadedCriteria ? combinationLabel(loadedSearch.name, draft, loadedCriteria) : "";
  const replaceDraft = (value: ConditionSelection) => {
    const previousIds = new Map(entries.map(entry => [entryCriterionKey(entry), entry.id]));
    const nextEntries: Entry[] = [
      ...mergeRecommendationRules(value.metricRules).map(value => ({ id: -1, kind: "metric" as const, value: { ...value } })),
      ...mergeRecommendationRules(value.comparisonRules).map(value => ({ id: -1, kind: "line" as const, value: { ...value } })),
      ...value.eventRules.map(value => ({ id: -1, kind: "event" as const, value: { ...value } })),
    ];
    setSelection(value);
    setEntries(nextEntries.map(entry => ({ ...entry, id: previousIds.get(entryCriterionKey(entry)) ?? nextId.current++ })));
    setActiveId(null);
  };
  const loadDraft = (savedQuery: string, id: string) => {
    const value = readSavedSearch(savedQuery);
    replaceDraft({ ...value, savedCombinationId: id }); setSavedSortQuery(savedQuery); setResetSort(false);
  };
  const activeHelp = active ? conditionHelp(active, comparison) : "";
  const items = section === "general" || section === "events" || section === "score" ? CONDITION_ITEMS[section] : [];
  const recommendationOptions: RecommendationOption[] = [
    ...presets.map(item => ({ id: `preset:${item.key}`, label: `${item.label}${presetKeys.has(item.key) && presetModified(draft, item) ? " · 수정됨" : ""}`,
      selected: presetKeys.has(item.key), onSelect: () => choosePreset(item) })),
    ...quickConditions.map(item => ({ id: `condition:${item.key}`, label: item.label,
      selected: directConditions.includes(item.key), onSelect: () => chooseQuick(item.key) })),
    ...Object.entries(SETUP_LABELS).map(([key, label]) => ({ id: `setup:${key}`, label,
      selected: pattern.setups.includes(key), onSelect: () => setSelection(prev => ({ ...prev, classicPattern: { ...prev.classicPattern,
        setups: prev.classicPattern.setups.includes(key) ? prev.classicPattern.setups.filter(value => value !== key) : [...prev.classicPattern.setups, key] } })) })),
  ];
  const removeConditionOwner = (key: string, owner: string) => setSelection(prev => {
    const owners = (prev.conditionSources?.[key] ?? [MANUAL_SOURCE]).filter(value => value !== owner);
    return { ...prev, selectedChartConditions: owners.length ? prev.selectedChartConditions : prev.selectedChartConditions.filter(value => value !== key),
      conditionSources: { ...prev.conditionSources, [key]: owners } };
  });
  const rows: SelectedRow[] = [
    ...(selection.watchOnly ? [{ key: "watchlist", criterionKey: "watchlist", label: "관심종목만 보기 · 이전 저장 조건", type: "종목", owners: [], remove: () => setSelection(prev => ({ ...prev, watchOnly: false })) }] : []),
    ...(selection.query.trim() ? [{ key: "query", criterionKey: "query", label: selectedTheme?.label || selection.query, type: selectedTheme ? "테마" : "검색어", owners: [], remove: () => setSelection(prev => ({ ...prev, query: "" })) }] : []),
    ...selection.groupKeys.map(key => ({ key: `industry:${key}`, criterionKey: "group", label: industryLabel(key), type: "산업군", owners: [], remove: () => toggleIndustry(key) })),
    ...selection.selectedChartConditions.map(key => ({ key: `condition-${key}`, criterionKey: `condition-${key}`, label: formatPublicChartCondition(key),
      type: RISK_CHOICES.includes(`condition:${key}`) ? "주의 상태" : `condition:${key}` === VOLUME_CHOICE ? "거래량 보조" : "조합", owners: sourcesFor(key),
      remove: () => removeConditionOwner(key, MANUAL_SOURCE), removeOwner: (owner: string) => removeConditionOwner(key, owner) })),
    ...patternRows.map(row => ({ key: row.key, criterionKey: row.key === "pattern" ? "classic-pattern" : row.key, label: row.label,
      type: row.key.startsWith("setup") ? "조합" : "차트 모양", owners: [], detail: row.key.startsWith("setup-") ? SETUP_DETAILS[row.key.slice(6)] : undefined, remove: row.remove })),
    ...selection.quickPatternRules.map(rule => ({ key: `quick-${rule.sourceKey}:${rule.patternName}`, criterionKey: `quick-pattern:${rule.sourceKey}:${rule.patternName}`,
      label: SETUP_LABELS[rule.patternName] || rule.patternName, type: "조합", owners: [rule.sourceKey], detail: SETUP_DETAILS[rule.patternName],
      remove: () => setSelection(prev => ({ ...prev, quickPatternRules: prev.quickPatternRules.filter(item => item.sourceKey !== rule.sourceKey || item.patternName !== rule.patternName) })) })),
    ...(selection.patternName ? [{ key: "legacy-pattern", criterionKey: "pattern", label: selection.patternName, type: "이전 조건", owners: [], remove: () => setSelection(prev => ({ ...prev, patternName: "" })) }] : []),
    ...entries.map(entry => ({ key: `entry-${entry.id}`, criterionKey: entryCriterionKey(entry), label: entryLabel(entry),
      type: SECTIONS.find(item => item.key === sectionOf(entry))!.label, owners: entry.kind === "event" ? [] : ruleSources(entry.value),
      invalid: !validEntry(entry), conflict: entry.kind !== "event" && conflicts.has(ruleIdentity(entry.value)),
      edit: () => { setSection(sectionOf(entry)); setActiveId(entry.id); setQuery(""); },
      remove: () => entry.kind === "event" ? removeEntry(entry.id) : removeEntryOwner(entry.id, MANUAL_SOURCE),
      removeOwner: (owner: string) => removeEntryOwner(entry.id, owner),
    })),
  ];
  const loadedKeys = loadedCriteria ? combinationOwnedKeys(draft, loadedCriteria) : new Set<string>();
  const loadedRows = rows.filter(row => loadedKeys.has(row.criterionKey));
  const inheritedPresets = loadedCriteria ? recommendationKeys([...loadedCriteria.metricRules, ...loadedCriteria.comparisonRules], loadedCriteria.quickPatternRules, loadedCriteria.conditionSources ?? {}) : new Set<string>();
  const selectedPresets = presets.filter(preset => presetKeys.has(preset.key) && !inheritedPresets.has(preset.key));
  const visiblePresetKeys = new Set(selectedPresets.map(preset => preset.key));
  const separateRows = rows.filter(row => !loadedKeys.has(row.criterionKey)
    && (row.owners.length === 0 || row.owners.includes(MANUAL_SOURCE) || !row.owners.some(owner => visiblePresetKeys.has(owner))));
  const separateGroups = new Map<string, SelectedRow[]>();
  for (const row of separateRows) separateGroups.set(row.type, [...(separateGroups.get(row.type) ?? []), row]);
  const displayCount = Number(loadedRows.length > 0) + selectedPresets.length + separateRows.length;
  const removeSeparateRow = (row: SelectedRow) => {
    if (row.removeOwner && row.owners.length && !row.owners.includes(MANUAL_SOURCE)) row.owners.forEach(row.removeOwner);
    else row.remove();
  };
  const removeSavedRow = (row: SelectedRow) => {
    if (!loadedCriteria) return;
    if (row.key.startsWith("industry:")) { row.remove(); return; }
    const value = removeCombinationCriteria(draft, loadedCriteria, row.criterionKey);
    if (!combinationOwnedKeys(value, loadedCriteria).size) value.savedCombinationId = undefined;
    replaceDraft(value);
  };
  const group = (key: string, label: string, children: SelectedRow[], remove: () => void, removeChild: (row: SelectedRow) => void, kind: "combination" | "type" = "combination") =>
    <section key={key} className="condition-selected-group" aria-label={`${label} 선택 ${kind === "type" ? "필터" : "조합"}`}>
      <details open={kind === "type" || undefined}><summary>{label}</summary><div className="condition-selected-group-body">
        {children.map(row => <SelectedFilterRow key={row.key} row={row} nested onRemove={() => removeChild(row)} />)}
      </div></details>
      <button type="button" className="condition-group-remove" aria-label={`${label} 선택 해제`} onClick={remove}>×</button>
    </section>;
  return <dialog ref={dialog} className="condition-search-dialog" aria-labelledby="condition-dialog-title"
    onCancel={event => { event.preventDefault(); onClose(); }} onClick={event => { if (event.target === event.currentTarget) onClose(); }}>
    <header className="condition-dialog-header"><h2 id="condition-dialog-title">검색 설정</h2><button type="button" aria-label="검색 설정 닫기" onClick={onClose}>×</button></header>
    <div className="condition-dialog-tools">
      <button type="button" className="condition-selected-toggle" aria-expanded={selectedExpanded} aria-controls={selectedPanelId}
        onClick={toggleSelected}>선택한 필터 <strong>{displayCount}</strong><span aria-hidden="true">{selectedExpanded ? "◀" : "▶"}</span></button>
      {section !== "chart" && <input className="condition-filter-search" type="search" aria-label={section === "quick" ? "저장된 조합 검색" : section === "category" ? "테마·산업군 찾기" : "항목 검색"}
        placeholder="항목 검색" value={query} onChange={event => setQuery(event.target.value)} />}
    </div>
    <div className={`condition-dialog-body${selectedExpanded ? " has-selected-panel" : ""}`}>
        <section id={selectedPanelId} className="condition-selected" aria-label="선택한 필터" hidden={!selectedExpanded}>
          {!displayCount && <p className="condition-selection-empty">필터를 선택하세요.</p>}
          {(patternConflict || volatilityConflict || conflicts.size > 0) && <p className="condition-conflict" role="status">함께 충족할 수 없는 조건이 있습니다. 선택은 유지되며 검색 결과가 없을 수 있습니다.</p>}
          {loadedSearch && loadedCriteria && loadedRows.length > 0 && group(`saved-${loadedSearch.id}`, loadedLabel, loadedRows,
            () => replaceDraft(removeCombinationCriteria(draft, loadedCriteria)), removeSavedRow)}
          {selectedPresets.map(preset => group(`preset-${preset.key}`, `${preset.label}${presetModified(draft, preset) ? " · 수정됨" : ""}`,
            rows.filter(row => row.owners.includes(preset.key)), () => removePreset(preset.key),
            row => row.removeOwner ? row.removeOwner(preset.key) : row.remove()))}
          {[...separateGroups].map(([type, children]) => type === "점수" || children.length > 1
            ? group(`type-${type}`, type, children, () => children.forEach(removeSeparateRow), removeSeparateRow, "type")
            : <SelectedFilterRow key={children[0].key} row={children[0]} onRemove={() => removeSeparateRow(children[0])} />)}
        </section>
      <div className="condition-dialog-nav" role="tablist" aria-label="검색 조건 종류" aria-orientation="vertical"
        onKeyDown={navigateTabs}>
        {SECTIONS.map(item => <button key={item.key} type="button" role="tab" id={`condition-nav-${item.key}`} aria-selected={section === item.key}
          aria-controls="condition-dialog-content" tabIndex={section === item.key ? 0 : -1} onClick={() => changeSection(item.key)}>{item.label}</button>)}
      </div>
      <div className="condition-dialog-content" id="condition-dialog-content" role="tabpanel" aria-labelledby={`condition-nav-${section}`}>
        {section === "category" && <div className="condition-category-list">
          <div className="condition-category-switch" aria-label="분류 선택">
            <button type="button" aria-pressed={categoryKind === "industry"} onClick={() => { setCategoryKind("industry"); setQuery(""); }}>산업군</button>
            <button type="button" aria-pressed={categoryKind === "theme"} onClick={() => { setCategoryKind("theme"); setQuery(""); }}>테마</button>
          </div>
          {categoryKind === "theme" && <section aria-label="테마 선택"><p className="condition-category-note">관련 키워드로 찾기</p>
            {themes.filter(theme => theme.label.toLowerCase().includes(query.trim().toLowerCase())).map(theme => <label key={theme.query}>
              <input type="checkbox" checked={selectedTheme?.query === theme.query} onChange={() => setSelection(prev => ({ ...prev, query: prev.query === theme.query ? "" : theme.query }))} />
              <span>{theme.label}</span>
            </label>)}
          </section>}
          {categoryKind === "industry" && <section aria-label="산업군 선택"><p className="condition-category-note">장기 산업군과 같은 분류</p>
            {selection.groupKeys.filter(key => !allIndustryChoices.some(item => item.value === key)).map(key => <label key={key}>
              <input type="checkbox" checked onChange={() => toggleIndustry(key)} />
              <span>{industryLabel(key)}</span><small>기존 선택</small>
            </label>)}
            {visibleIndustries.map(industry => <div key={industry.value} className="condition-industry-group"><label>
              <input type="checkbox" checked={selection.groupKeys.includes(industry.value)} onChange={() => toggleIndustry(industry.value)} />
              <span>{industry.label}</span><small>{industry.count.toLocaleString("ko-KR")}개</small>
            </label>{Boolean(industry.children?.length) && <details open={Boolean(query.trim()) || industry.children?.some(child => selection.groupKeys.includes(child.value)) || undefined}>
              <summary>{industry.children?.some(child => selection.groupKeys.includes(child.value)) ? `세부 업종 · ${industry.children?.filter(child => selection.groupKeys.includes(child.value)).length}개 선택` : "세부 업종"}</summary>
              {industry.children?.filter(child => categoryMatches(industry.label) || categoryMatches(child.label)).map(child => <label key={child.value}>
                <input type="checkbox" checked={selection.groupKeys.includes(child.value)} onChange={() => toggleIndustry(child.value)} />
                <span>{child.label}</span><small>{child.count.toLocaleString("ko-KR")}개</small>
              </label>)}
            </details>}</div>)}
          </section>}
          {query && (categoryKind === "theme" ? !themes.some(item => categoryMatches(item.label)) : !visibleIndustries.length) && <p role="status">일치하는 항목이 없습니다.</p>}
        </div>}
        {section === "quick" && <SavedSearchMenu searchTerm={query} selectedId={draft.savedCombinationId} modified={Boolean(loadedSearch && loadedLabel !== loadedSearch.name)}
          onApply={(savedQuery, search) => loadDraft(savedQuery, search.id)}>
          {recommendationOptions.filter(option => categoryMatches(option.label)).map(option => <RecommendationChoice key={option.id} option={option} />)}
        </SavedSearchMenu>}
        {items.length > 0 && <>
          <div className="condition-choice-grid" aria-label={`${SECTIONS.find(s => s.key === section)!.label} 항목`}>
            {items.filter(item => `${item.label} ${item.group}`.toLowerCase().includes(query.trim().toLowerCase())).map(item => {
              const selected = entries.filter(entry => sectionOf(entry) === section && itemOf(entry) === item.value);
              const field = METRIC_FAMILIES.find(f => f.value === item.value)?.defaultField ?? (section === "score" ? item.value as NumericField : undefined);
              const detail = field ? scoreFieldHelp(field, comparison) : item.value === "line" ? "현재가 또는 이동평균선이 기준선보다 위·아래인지 비교합니다." : eventRuleHelp(selectEventItem(saved.event, item.value));
              return <div key={item.value} className={`condition-item${active && itemOf(active) === item.value ? " is-editing" : ""}${selected.length ? " is-selected" : ""}`}>
                  <button type="button" aria-label={`${item.label} 설정`} aria-describedby={`condition-help-${section}-${item.value}`} aria-expanded={Boolean(active && itemOf(active) === item.value)} aria-controls="condition-active-editor" onClick={() => selectItem(item.value)}>{item.label}</button>
                  <span id={`condition-help-${section}-${item.value}`} className="condition-assistive-help">{detail}</span>
                  <input type="checkbox" aria-label={`${item.label} 선택`} aria-describedby={`condition-help-${section}-${item.value}`} checked={selected.length > 0} onChange={event => {
                    if (event.target.checked) selectItem(item.value); else { const ids = new Set(selected.map(e => e.id)); setEntries(prev => prev.filter(e => !ids.has(e.id))); setActiveId(null); }
                  }} />
                </div>;
            })}
          </div>
          {query && !items.some(item => `${item.label} ${item.group}`.toLowerCase().includes(query.trim().toLowerCase())) && <p role="status">일치하는 항목이 없습니다.</p>}
        </>}
        {active && <div ref={editorRef} className="condition-active-editor" id="condition-active-editor">
            <div className="search-rule-builder condition-inline-editor">
              {active.kind === "line" && active.value.operator.startsWith("cross_") ? <PresetCrossRuleBuilder value={active.value} onChange={value => update({ ...active, value: { ...active.value, ...value } as StoredLineRule })} />
                : active.kind === "event" ? <EventRuleBuilder value={active.value} onChange={value => update({ ...active, value })} />
                : active.kind === "metric" && isScoreField(active.value.field) ? <ScoreRuleBuilder value={active.value} onChange={value => update({ ...active, value: { ...active.value, ...value } })} />
                : <GeneralRuleBuilder item={active.kind === "line" ? "line" : "metric"}
                    value={active.kind === "metric" ? active.value : saved.metric} line={active.kind === "line" ? active.value : saved.comparison}
                    onChange={value => { if (active.kind === "metric") update({ ...active, value: { ...active.value, ...value } }); }}
                    onLineChange={value => { if (active.kind === "line") update({ ...active, value: { ...active.value, ...value, withinDays: active.value.withinDays } }); }} />}
              <RuleHelp label="조건 설명" detail={activeHelp} />
            </div>
          {active.kind === "event" && eventRuleValidationMessage(active.value) && <p className="condition-input-error" role="alert">{eventRuleValidationMessage(active.value)}</p>}
          {active.kind === "metric" && !validEntry(active) && <p className="condition-input-error" role="alert">유효한 값을 입력하세요. 하한은 상한 이하여야 합니다.</p>}
        </div>}
        {section === "chart" && <>
          <PeriodPatternControls value={selection.periodPattern ?? null} onChange={periodPattern => setSelection(prev => ({ ...prev, periodPattern, classicPattern: periodPattern ? { ...DEFAULT_PATTERN_OPTIONS } : prev.classicPattern }))} />
          {!selection.periodPattern && <PatternFilterPanel embedded comparison={comparison} options={pattern} onChange={classicPattern => setSelection(prev => ({ ...prev, classicPattern }))}
          legacyName={selection.patternName || undefined} onClearLegacy={() => setSelection(prev => ({ ...prev, patternName: "" }))} />}</>}
        {legacy.length > 0 && <details className="search-legacy-drafts"><summary>이전 입력 {legacy.length}개</summary>{legacy.map(entry => <button type="button" key={entry.kind} onClick={() => {
          const value = entry.kind === "metric" ? parseNumericToken(entry.token) : parseLineToken(entry.token); if (!value) return;
          const row = { id: nextId.current++, kind: entry.kind === "metric" ? "metric" : "line", value } as Entry;
          setEntries(prev => [...prev, row]); setLegacy(prev => prev.filter(item => item !== entry));
        }}>{entry.kind === "metric" ? "이전 수치 조건 선택" : "이전 선 관계 선택"}</button>)}</details>}
      </div>
    </div>
    <footer className="condition-dialog-footer">
      <button type="button" className="condition-reset" disabled={!count && !selection.watchOnly && !(hasCustomSort && !resetSort)} onClick={clearSelection}>초기화</button>
      <SavedCombinationSave query={savedSearchQuery(draft, resetSort, savedSortQuery)} canSave={!invalid && count + Number(selection.watchOnly) > 0}
        onSaved={search => setSelection(prev => ({ ...prev, savedCombinationId: search.id }))} />
      {invalid && <span className="condition-input-error" role="status">기준값 확인 필요</span>}
      <button type="button" onClick={onClose}>취소</button><button type="button" className="condition-apply" disabled={invalid} onClick={apply}>검색에 적용</button>
    </footer>
  </dialog>;
}
