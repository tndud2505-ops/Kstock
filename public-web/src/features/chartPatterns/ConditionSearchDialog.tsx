import { PeriodPatternControls } from "./PeriodPatternControls";
import { periodFilterLabel, type PeriodPatternFilter } from "./timeframeSearch";
import { useEffect, useId, useMemo, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { fetchScannerSnapshot, PUBLIC_SCAN_SNAPSHOT_QUERY_KEY } from "../../api/signalsApi";
import { SavedSearchMenu } from "../savedResearch/SavedSearchMenu";
import { readBrowserResearch } from "../savedResearch/browserResearchStorage";
import { useBrowserResearch } from "../savedResearch/useBrowserResearch";
import { scannerIndustryLabel } from "../publicComparisonIndustry";
import { RECOMMENDATION_SUMMARIES, formatChartSearchCondition as formatPublicChartCondition } from "./recommendationDefinitions";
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
  query: string; groupKeys: string[]; watchOnly: boolean;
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
type SettingsTab = "filters" | "saved" | "watchlist";
const SETTINGS_TABS: { key: SettingsTab; label: string }[] = [
  { key: "filters", label: "필터" }, { key: "saved", label: "저장 필터" }, { key: "watchlist", label: "관심종목" },
];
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
const SECTIONS: { key: Section; label: string }[] = [
  { key: "quick", label: "추천 조합" }, { key: "general", label: "조건" },
  { key: "events", label: "이벤트" }, { key: "chart", label: "차트 모양" }, { key: "score", label: "점수" },
  { key: "category", label: "테마·산업군" },
];
// Presentation groups only: each choice keeps its original selection handler and identity.
const RECOMMENDATION_GROUPS = [
  { key: "trend", label: "추세", choices: ["setup:UP_CHANNEL", "preset:bullish_alignment"] },
  { key: "pullback", label: "눌림", choices: ["preset:trend_pullback", "setup:TIGHT_BASE"] },
  { key: "recovery", label: "회복", choices: ["setup:EARLY_TURN", "preset:early_turn", "preset:support_check"] },
  { key: "position", label: "가격 위치", choices: ["setup:BREAKOUT_READY", "preset:breakout_watch", "condition:BOX_TOP_NEAR"] },
];
const VOLUME_CHOICE = "condition:VOLUME_EXPANSION";
const RISK_CHOICES = ["condition:EXTENDED", "condition:VOLATILITY_EXPANSION"];
type RecommendationOption = {
  id: string; label: string; detail: string; inheritedSetup?: string;
  selected: boolean; onSelect: () => void;
};
function RecommendationChoice({ option }: { option: RecommendationOption }) {
  const summary = RECOMMENDATION_SUMMARIES[option.id];
  const summaryId = `recommendation-summary-${option.id}`;
  return <div className={`condition-recommendation-choice${option.selected ? " is-selected" : ""}`}>
    <button type="button" className="condition-recommendation-toggle" aria-label={option.label}
      aria-describedby={summary ? summaryId : undefined} aria-pressed={option.selected} onClick={option.onSelect}>
      <span className="condition-recommendation-mark" aria-hidden="true">{option.selected ? "✓" : "+"}</span>
      <span><strong>{option.label}</strong>{summary && <span id={summaryId} className="condition-recommendation-summary">{summary}</span>}</span>
    </button>
    <details className="condition-recommendation-help">
      <summary aria-label={`${option.label} 조건 전체 보기`}>조건 전체</summary>
      <p>{option.detail}</p>
      {option.inheritedSetup && <p><strong>함께 적용되는 {SETUP_LABELS[option.inheritedSetup]} 조건</strong>{SETUP_DETAILS[option.inheritedSetup]}</p>}
    </details>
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

function WatchlistSettings({ only, onOnlyChange }: { only: boolean; onOnlyChange: (only: boolean) => void }) {
  const { watchlist, error, toggleWatchlist } = useBrowserResearch();
  // Observe names already loaded by the scanner; opening settings never fetches another snapshot.
  const { data: snapshot } = useQuery({ queryKey: PUBLIC_SCAN_SNAPSHOT_QUERY_KEY, queryFn: fetchScannerSnapshot, enabled: false });
  const names = useMemo(() => new Map(snapshot?.rows.map(row => [row.code, row.name]) ?? []), [snapshot]);
  const [query, setQuery] = useState("");
  const [undo, setUndo] = useState<{ code: string; name: string } | null>(null);
  const searchRef = useRef<HTMLInputElement>(null);
  const id = useId();
  const searchTerm = query.trim().normalize("NFKC").toLowerCase().replace(/\s+/g, "");
  const visibleCodes = watchlist.filter(code => `${code}${names.get(code) ?? ""}`.normalize("NFKC").toLowerCase().replace(/\s+/g, "").includes(searchTerm));
  return <div className="condition-watchlist-manager">
    <div className="condition-watchlist-search">
      <label htmlFor={`${id}-search`}>관심종목 검색</label>
      <input ref={searchRef} id={`${id}-search`} className="condition-settings-search-input" type="search" value={query}
        placeholder="종목명·코드 검색" autoComplete="off" onChange={event => setQuery(event.target.value)} />
    </div>
    <label className="condition-watchlist-filter"><input type="checkbox" checked={only} onChange={event => onOnlyChange(event.target.checked)} />
      <span>관심종목만 보기</span><span className="condition-watchlist-count">{watchlist.length.toLocaleString("ko-KR")}개</span>
    </label>
    {error && <p className="kstock-saved-research-error" role="alert">{error}</p>}
    {visibleCodes.length > 0 ? <ul className="condition-watchlist-list" aria-label="저장된 관심종목">
      {visibleCodes.map(code => <li key={code}>
        <button type="button" className="kstock-watchlist-button" aria-label={`${names.get(code) || code} 관심종목 해제`} aria-pressed="true"
          onClick={() => {
            if (readBrowserResearch().watchlist.includes(code) && toggleWatchlist(code)) setUndo({ code, name: names.get(code) || code });
            searchRef.current?.focus();
          }}>
          <svg viewBox="0 0 24 24" aria-hidden="true" focusable="false">
            <path d="m12 3 2.78 5.63L21 9.54l-4.5 4.39 1.06 6.2L12 17.2l-5.56 2.93 1.06-6.2L3 9.54l6.22-.91L12 3Z" />
          </svg>
        </button>
        <strong>{names.get(code) || code}</strong><span>{names.get(code) ? code : "종목명 미확인"}</span>
      </li>)}
    </ul> : <p className="condition-watchlist-empty" role="status">{watchlist.length ? "일치하는 관심종목이 없습니다." : "종목명 옆 별표를 눌러 관심종목을 추가하세요."}</p>}
    {undo && <div className="kstock-saved-research-undo" role="status">
      <span>{undo.name} 관심종목을 해제했습니다.</span>
      <button type="button" onClick={() => {
        if (readBrowserResearch().watchlist.includes(undo.code) || toggleWatchlist(undo.code)) {
          setUndo(null); setQuery(""); searchRef.current?.focus();
        }
      }}>실행 취소</button>
    </div>}
  </div>;
}

export function ConditionSearchDialog({ initial, presets, quickConditions, themes, industries, onApply, onClose, comparison = false,
  savedSearchQuery, onLoadSavedSearch, hasCustomSort }: {
  initial: ConditionSelection; presets: SearchPreset[]; quickConditions: { key: string; label: string; detail: string }[];
  themes: { query: string; label: string }[]; industries: { value: string; label: string; count: number; children?: { value: string; label: string; count: number }[] }[];
  onApply: (value: ConditionSelection, resetSort: boolean) => void; onClose: () => void; comparison?: boolean;
  savedSearchQuery: (value: ConditionSelection, resetSort: boolean) => string; onLoadSavedSearch: (query: string) => void;
  hasCustomSort: boolean;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [settingsTab, setSettingsTab] = useState<SettingsTab>("filters");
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
  const chosenPresets = presets.filter(preset => presetKeys.has(preset.key));
  const conflicts = conflictingRuleIds(entries.flatMap(entry => entry.kind === "event" ? [] : [entry.value]));
  const primaryTypes = [...new Set([selection.patternName, ...selection.quickPatternRules.map(rule => rule.patternName)].filter(Boolean))];
  const patternConflict = primaryTypes.length > 1;
  const volatilityConflict = selection.selectedChartConditions.includes("VOLATILITY_EXPANSION") && [...primaryTypes, ...selection.classicPattern.setups].some(type => ["EARLY_TURN", "TIGHT_BASE"].includes(type));
  const selectedTheme = themes.find(theme => theme.query === selection.query);
  const count = mergeRecommendationRules(entries.filter(e => e.kind !== "event").map(e => e.value as StoredNumericRule | StoredLineRule)).length + entries.filter(e => e.kind === "event").length + selection.selectedChartConditions.length + patternRows.length + primaryTypes.length + Number(Boolean(selection.query.trim())) + selection.groupKeys.length;
  const invalid = entries.some(entry => !validEntry(entry));
  const currentSelection = (): ConditionSelection => ({ ...selection,
    metricRules: mergeRecommendationRules(entries.flatMap(e => e.kind === "metric" ? [e.value] : [])),
    comparisonRules: mergeRecommendationRules(entries.flatMap(e => e.kind === "line" ? [e.value] : [])),
    eventRules: entries.flatMap(e => e.kind === "event" ? [e.value] : []),
  });
  const clearSelection = () => {
    setEntries([]); setActiveId(null); setResetSort(true);
    setSelection({ query: "", groupKeys: [], watchOnly: false, patternName: "", classicPattern: { ...DEFAULT_PATTERN_OPTIONS },
      quickPatternRules: [], selectedChartConditions: [], conditionSources: {}, metricRules: [], comparisonRules: [], eventRules: [] });
  };
  const apply = () => {
    if (invalid) return;
    try { localStorage.setItem(CONDITION_DRAFTS_KEY, encodeConditionDrafts({ ...saved, legacy })); } catch { /* Optional storage. */ }
    onApply(currentSelection(), resetSort);
  };
  const activeHelp = active ? conditionHelp(active, comparison) : "";
  const items = section === "general" || section === "events" || section === "score" ? CONDITION_ITEMS[section] : [];
  const recommendationOptions: RecommendationOption[] = [
    ...presets.map(item => ({ id: `preset:${item.key}`, label: item.label, detail: item.detail,
      inheritedSetup: SETUP_DETAILS[item.patternName] ? item.patternName : undefined,
      selected: presetKeys.has(item.key), onSelect: () => choosePreset(item) })),
    ...quickConditions.map(item => ({ id: `condition:${item.key}`, label: item.label, detail: item.detail,
      selected: directConditions.includes(item.key), onSelect: () => chooseQuick(item.key) })),
    ...Object.entries(SETUP_LABELS).map(([key, label]) => ({ id: `setup:${key}`, label, detail: SETUP_DETAILS[key],
      selected: pattern.setups.includes(key), onSelect: () => setSelection(prev => ({ ...prev, classicPattern: { ...prev.classicPattern,
        setups: prev.classicPattern.setups.includes(key) ? prev.classicPattern.setups.filter(value => value !== key) : [...prev.classicPattern.setups, key] } })) })),
  ];
  const optionsFor = (ids: string[]) => ids.flatMap(id => recommendationOptions.find(option => option.id === id) ?? []);
  const selectedRecommendations = recommendationOptions.filter(option => option.selected);
  const volumeOption = recommendationOptions.find(option => option.id === VOLUME_CHOICE);
  const riskOptions = optionsFor(RISK_CHOICES);
  const groupedIds = new Set([...RECOMMENDATION_GROUPS.flatMap(group => group.choices), VOLUME_CHOICE, ...RISK_CHOICES]);
  const otherOptions = recommendationOptions.filter(option => !groupedIds.has(option.id));
  return <dialog ref={dialog} className="condition-search-dialog" aria-labelledby="condition-dialog-title"
    onCancel={event => { event.preventDefault(); onClose(); }} onClick={event => { if (event.target === event.currentTarget) onClose(); }}>
    <header className="condition-dialog-header"><h2 id="condition-dialog-title">검색 설정</h2><button type="button" aria-label="검색 설정 닫기" onClick={onClose}>×</button></header>
    <div className="condition-settings-tabs" role="tablist" aria-label="검색 설정" onKeyDown={navigateTabs}>
      {SETTINGS_TABS.map(item => <button key={item.key} type="button" role="tab" id={`condition-settings-${item.key}`}
        aria-selected={settingsTab === item.key} aria-controls={`condition-settings-panel-${item.key}`}
        tabIndex={settingsTab === item.key ? 0 : -1} onClick={() => setSettingsTab(item.key)}>{item.label}</button>)}
    </div>
    <div className="condition-dialog-body" id="condition-settings-panel-filters" role="tabpanel" aria-labelledby="condition-settings-filters" hidden={settingsTab !== "filters"}>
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
          <input className="condition-item-search" type="search" aria-label="테마·산업군 찾기" placeholder="테마·산업군 찾기" value={query} onChange={event => setQuery(event.target.value)} />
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
        {section === "quick" && <div className="condition-recommendations">
          {selectedRecommendations.length > 0 && <div className="condition-recommendation-selected" role="group" aria-label="선택한 추천·보조·주의 조건">
            <span>선택 {selectedRecommendations.length}개</span>
            {selectedRecommendations.map(option => <button key={option.id} type="button" aria-label={`${option.label} 선택 해제`} onClick={event => {
              const next = event.currentTarget.nextElementSibling ?? event.currentTarget.previousElementSibling;
              option.onSelect();
              (next instanceof HTMLButtonElement ? next : document.getElementById("condition-nav-quick"))?.focus();
            }}>
              {option.label}<span aria-hidden="true">×</span>
            </button>)}
          </div>}
          {RECOMMENDATION_GROUPS.map(group => {
            const [primary, ...variants] = optionsFor(group.choices);
            if (!primary) return null;
            const selectedVariants = variants.filter(option => option.selected).length;
            return <section className="condition-recommendation-group" aria-labelledby={`recommendation-group-${group.key}`} key={group.key}>
              <h3 id={`recommendation-group-${group.key}`}>{group.label}</h3>
              <RecommendationChoice option={primary} />
              {variants.length > 0 && <details className="condition-recommendation-variants">
                <summary>{group.label}의 다른 조합 {variants.length}개{selectedVariants > 0 && <span className="condition-recommendation-selected-count"> · {selectedVariants}개 선택</span>}</summary>
                {variants.map(option => <RecommendationChoice key={option.id} option={option} />)}
              </details>}
            </section>;
          })}
          {volumeOption && <section className="condition-recommendation-group" aria-labelledby="recommendation-volume-title">
            <h3 id="recommendation-volume-title">거래량 보조 조건</h3>
            <RecommendationChoice option={volumeOption} />
          </section>}
          {otherOptions.length > 0 && <section className="condition-recommendation-group" aria-labelledby="recommendation-other-title">
            <h3 id="recommendation-other-title">다른 추천 조합</h3>
            {otherOptions.map(option => <RecommendationChoice key={option.id} option={option} />)}
          </section>}
          {riskOptions.length > 0 && <button type="button" className="condition-risk-link" onClick={() => {
            changeSection("general"); document.getElementById("condition-nav-general")?.focus();
          }}>이격·변동폭 주의 상태 조건 보기 →</button>}
        </div>}
        {section === "general" && riskOptions.length > 0 && <section className="condition-recommendation-group condition-risk-conditions" aria-labelledby="recommendation-risk-title">
          <h3 id="recommendation-risk-title">주의 상태 조건</h3>
          <p className="condition-recommendation-note">선택하면 해당 주의 상태의 종목만 찾습니다. 다른 조건과 함께 선택하면 결과가 없을 수 있습니다.</p>
          {riskOptions.map(option => <RecommendationChoice key={option.id} option={option} />)}
        </section>}
        {items.length > 0 && <>
          <input className="condition-item-search" type="search" aria-label="항목 검색" placeholder="항목 검색" value={query} onChange={event => setQuery(event.target.value)} />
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
          {!validEntry(active) && <p className="condition-input-error" role="alert">유효한 값을 입력하세요. 하한은 상한 이하여야 합니다.</p>}
        </div>}
        {section === "chart" && <>
          <PeriodPatternControls value={selection.periodPattern ?? null} onChange={periodPattern => setSelection(prev => ({ ...prev, periodPattern, classicPattern: periodPattern ? { ...DEFAULT_PATTERN_OPTIONS } : prev.classicPattern }))} />
          {!selection.periodPattern && <PatternFilterPanel embedded comparison={comparison} options={pattern} onChange={classicPattern => setSelection(prev => ({ ...prev, classicPattern }))}
          legacyName={selection.patternName || undefined} onClearLegacy={() => setSelection(prev => ({ ...prev, patternName: "" }))} />}</>}
        {count > 0 && <section className="condition-selected" aria-label="선택한 조건">
          <div className="condition-selected-heading"><span>선택한 조건</span></div>
          {(patternConflict || volatilityConflict || conflicts.size > 0) && <p className="condition-conflict" role="status">함께 충족할 수 없는 조건이 있습니다. 선택은 유지되며 검색 결과가 없을 수 있습니다.</p>}
          {selection.query.trim() && <div className="condition-selected-row"><span className="condition-selected-type">{selectedTheme ? "테마" : "검색어"}</span><span>{selectedTheme?.label || selection.query}</span><button type="button" aria-label={selectedTheme ? "테마 해제" : "검색어 해제"} onClick={() => setSelection(prev => ({ ...prev, query: "" }))}>×</button></div>}
          {selection.groupKeys.map(key => <div key={key} className="condition-selected-row"><span className="condition-selected-type">산업군</span><span>{industryLabel(key)}</span><button type="button" aria-label={`${industryLabel(key)} 해제`} onClick={() => toggleIndustry(key)}>×</button></div>)}
          {chosenPresets.map(preset => <div className="condition-selected-row" key={preset.key}><span className="condition-selected-type">추천 조합</span><details className="condition-composition"><summary>{preset.label}{patternConflict && preset.patternName ? " · 검색 조합 조건 충돌" : ""}</summary>
            <ul>{entries.filter(entry => entry.kind !== "event" && ruleSources(entry.value).includes(preset.key)).map(entry => <li key={entry.id}><button type="button" onClick={() => { setSection(sectionOf(entry)); setActiveId(entry.id); setQuery(""); }}>{entryLabel(entry)}</button>{entry.kind !== "event" && conflicts.has(ruleIdentity(entry.value)) && <span className="condition-conflict"> · 조건 충돌</span>}</li>)}
              {selection.quickPatternRules.filter(rule => rule.sourceKey === preset.key).map(rule => <li key={rule.patternName}>{SETUP_LABELS[rule.patternName] || rule.patternName} · 검색 조합 조건 <button type="button" aria-label={`${preset.label}의 검색 조합 조건 해제`} onClick={() => setSelection(prev => ({ ...prev, quickPatternRules: prev.quickPatternRules.filter(item => item !== rule) }))}>해제</button></li>)}
              {selection.selectedChartConditions.filter(key => sourcesFor(key).includes(preset.key)).map(key => <li key={key}>{formatPublicChartCondition(key)} <button type="button" aria-label={`${preset.label}의 ${formatPublicChartCondition(key)} 조건 해제`} onClick={() => setSelection(prev => {
                const owners = (prev.conditionSources?.[key] ?? [MANUAL_SOURCE]).filter(owner => owner !== preset.key);
                return { ...prev, conditionSources: { ...prev.conditionSources, [key]: owners }, selectedChartConditions: owners.length ? prev.selectedChartConditions : prev.selectedChartConditions.filter(item => item !== key) };
              })}>해제</button></li>)}
            </ul></details><button type="button" aria-label={`${preset.label} 해제`} onClick={() => removePreset(preset.key)}>×</button></div>)}
          {directConditions.map(key => <div className="condition-selected-row" key={key}><span className="condition-selected-type">{RISK_CHOICES.includes(`condition:${key}`) ? "주의 상태" : `condition:${key}` === VOLUME_CHOICE ? "거래량 보조" : "추천 조합"}</span><span>{formatPublicChartCondition(key)}{volatilityConflict && key === "VOLATILITY_EXPANSION" ? " · 변동폭 조건 충돌" : ""}</span><button type="button" aria-label={`${formatPublicChartCondition(key)} 해제`} onClick={() => chooseQuick(key)}>×</button></div>)}
          {patternRows.map(row => <div className="condition-selected-row" key={row.key}><span className="condition-selected-type">{row.key.startsWith("setup") ? "추천 조합" : "차트 모양"}</span>{row.key.startsWith("setup-") ? <details className="condition-composition"><summary>{row.label}</summary><p>{SETUP_DETAILS[row.key.slice(6)]}</p></details> : <span>{row.label}</span>}<button type="button" aria-label={`${row.label} 해제`} onClick={row.remove}>×</button></div>)}
          {selection.patternName && <div className="condition-selected-row"><span className="condition-selected-type">이전 조건</span><span>{selection.patternName}</span><button type="button" aria-label="이전 조건 해제" onClick={() => setSelection(prev => ({ ...prev, patternName: "" }))}>×</button></div>}
          {entries.filter(entry => section !== "quick" || entry.kind === "event" || ruleSources(entry.value).includes(MANUAL_SOURCE)).map(entry => <div className={`condition-selected-row${validEntry(entry) ? "" : " is-invalid"}`} key={entry.id}>
            <span className="condition-selected-type">{SECTIONS.find(s => s.key === sectionOf(entry))!.label}</span>
            <button type="button" className="condition-selected-edit" onClick={() => { setSection(sectionOf(entry)); setActiveId(entry.id); setQuery(""); }}>{validEntry(entry) ? entryLabel(entry) : "기준값 확인 필요"}</button>
            {entry.kind !== "event" && conflicts.has(ruleIdentity(entry.value)) && <span className="condition-conflict">조건 충돌</span>}
            <button type="button" className="condition-copy" aria-label={`${entryLabel(entry)} 복제`} onClick={() => { const copy = { ...entry, id: nextId.current++, value: entry.kind === "event" ? { ...entry.value } : withSources(entry.value, [MANUAL_SOURCE]) } as Entry; setEntries(prev => [...prev, copy]); setSection(sectionOf(copy)); setActiveId(copy.id); }}>복제</button>
            <button type="button" aria-label={`${entryLabel(entry)} 해제`} onClick={() => removeEntry(entry.id)}>×</button>
          </div>)}
        </section>}
        {legacy.length > 0 && <details className="search-legacy-drafts"><summary>이전 입력 {legacy.length}개</summary>{legacy.map(entry => <button type="button" key={entry.kind} onClick={() => {
          const value = entry.kind === "metric" ? parseNumericToken(entry.token) : parseLineToken(entry.token); if (!value) return;
          const row = { id: nextId.current++, kind: entry.kind === "metric" ? "metric" : "line", value } as Entry;
          setEntries(prev => [...prev, row]); setLegacy(prev => prev.filter(item => item !== entry));
        }}>{entry.kind === "metric" ? "이전 수치 조건 선택" : "이전 선 관계 선택"}</button>)}</details>}
      </div>
    </div>
    <div className="condition-settings-content" id="condition-settings-panel-saved" role="tabpanel" aria-labelledby="condition-settings-saved" tabIndex={0} hidden={settingsTab !== "saved"}>
      <SavedSearchMenu query={savedSearchQuery(currentSelection(), resetSort)} onApply={onLoadSavedSearch} canSave={!invalid} />
    </div>
    <div className="condition-settings-content" id="condition-settings-panel-watchlist" role="tabpanel" aria-labelledby="condition-settings-watchlist" tabIndex={0} hidden={settingsTab !== "watchlist"}>
      <WatchlistSettings only={selection.watchOnly} onOnlyChange={watchOnly => setSelection(prev => ({ ...prev, watchOnly }))} />
    </div>
    <footer className="condition-dialog-footer">
      <button type="button" className="condition-reset" disabled={!count && !selection.watchOnly && !(hasCustomSort && !resetSort)} onClick={clearSelection}>초기화</button>
      <span aria-live="polite">{count + Number(selection.watchOnly) > 0 && <>선택 <strong>{count + Number(selection.watchOnly)}</strong>개</>}{invalid && <span className="condition-input-error"> · 기준값 확인 필요</span>}</span>
      <button type="button" onClick={onClose}>취소</button><button type="button" className="condition-apply" disabled={invalid} onClick={apply}>검색에 적용</button>
    </footer>
  </dialog>;
}
