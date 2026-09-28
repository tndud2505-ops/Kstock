import { useEffect, useRef, useState } from "react";
import { PublicInfoHint } from "@shared/components/PublicInfoHint";
import { formatPublicChartCondition } from "@shared/utils/publicLabels";
import { GeneralRuleBuilder, EventRuleBuilder, ScoreRuleBuilder, selectEventItem } from "./SearchConditionBuilders";
import { CONDITION_ITEMS } from "./SearchConditionPicker";
import { METRIC_FAMILIES, NUMERIC_FIELD_CONFIG, OPERATOR_LABELS, metricParameters, metricChipLabel, comparisonChipLabel, type NumericField } from "./searchConditionDefinitions";
import { readConditionDrafts, encodeConditionDrafts, CONDITION_DRAFTS_KEY, parseNumericToken, parseLineToken, isScoreField, type StoredNumericRule, type StoredLineRule } from "./searchConditionDrafts";
import { eventRuleHelp, eventRuleLabel, eventRuleToken, parseEventRule, type SearchEventRule } from "./searchEvents";
import { DEFAULT_PATTERN_OPTIONS, SETUP_LABELS, PATTERN_LABELS, type PatternOptions } from "./patternPresentation";
import { SETUP_DETAILS } from "./patternExplanations";
import { PatternFilterPanel } from "./PatternControls";
import "./conditionSearchDialog.css";

export type ConditionSelection = {
  patternName: string; classicPattern: PatternOptions;
  quickPatternRules: { sourceKey: string; patternName: string }[];
  selectedChartConditions: string[]; metricRules: StoredNumericRule[];
  comparisonRules: StoredLineRule[]; eventRules: SearchEventRule[];
};
export type SearchPreset = {
  key: string; label: string; detail: string; patternName: string;
  chartConditions?: string[]; metricRules: StoredNumericRule[]; comparisonRules: StoredLineRule[];
};
type Section = "quick" | "general" | "events" | "chart" | "score";
type Entry = { id: number } & (
  { kind: "metric"; value: StoredNumericRule } | { kind: "line"; value: StoredLineRule } | { kind: "event"; value: SearchEventRule }
);
const SECTIONS: { key: Section; label: string }[] = [
  { key: "quick", label: "추천 조합" }, { key: "general", label: "조건" },
  { key: "events", label: "이벤트" }, { key: "chart", label: "차트 모양" }, { key: "score", label: "점수" },
];
const sectionOf = (entry: Entry): Section => entry.kind === "event" || entry.kind === "line" && entry.value.operator.startsWith("cross_")
  ? "events" : entry.kind === "metric" && isScoreField(entry.value.field) ? "score" : "general";
const itemOf = (entry: Entry) => entry.kind === "event" ? entry.value.kind === "numeric" ? metricParameters(entry.value.field).family : entry.value.kind
  : entry.kind === "line" ? entry.value.operator.startsWith("cross_") ? "cross" : "line" : isScoreField(entry.value.field) ? entry.value.field : metricParameters(entry.value.field).family;
const entryLabel = (entry: Entry) => entry.kind === "event" ? eventRuleLabel(entry.value)
  : (entry.kind === "line" ? comparisonChipLabel(entry.value) : metricChipLabel(entry.value)).replace(/ · 최신 (일봉|자료) 기준$/, "");
const validEntry = (entry: Entry) => entry.kind === "event" ? Boolean(parseEventRule(eventRuleToken(entry.value)))
  : entry.kind === "line" || Number.isFinite(entry.value.value) && (entry.value.operator !== "between" || Number.isFinite(entry.value.upper) && entry.value.value <= entry.value.upper!);
function conditionHelp(entry: Entry) {
  if (entry.kind === "event") return `${eventRuleLabel(entry.value)}. ${eventRuleHelp(entry.value)}`;
  if (entry.kind === "line") return `${comparisonChipLabel(entry.value)}. ${entry.value.operator.startsWith("cross_") || entry.value.recentDays ? "이전 링크의 조건과 기간을 그대로 유지합니다. 과거의 현재가는 해당 거래일의 종가입니다." : "위는 초과(>), 아래는 미만(<)이며 같은 값은 포함하지 않습니다. 최신 확정 일봉 기준이며 현재가는 해당 일봉의 종가입니다."}`;
  const rule = entry.value, parameters = metricParameters(rule.field);
  const meaning = parameters.family === "gap" && Number.isFinite(rule.value)
    ? `현재가가 ${parameters.period}일선보다 얼마나 높거나 낮은지 찾습니다. +3%는 3% 높은 가격, −3%는 3% 낮은 가격입니다. 선택한 범위는 ${rule.operator === "between" ? `${rule.value}~${rule.upper}%` : `${rule.value}% ${OPERATOR_LABELS[rule.operator]}`}입니다.`
    : `${metricChipLabel(rule)}.`;
  return `${meaning} ${NUMERIC_FIELD_CONFIG[rule.field].detail} ${rule.recentDays ? `${metricChipLabel(rule)}. 이전 링크의 충족 기간과 현재 상태 제한을 유지합니다. 과거의 현재가는 해당 거래일의 종가입니다.` : isScoreField(rule.field) ? "최신 공개 점수 기준입니다." : "최신 확정 일봉 기준이며 현재가는 해당 일봉의 종가입니다."}`;
}

export function ConditionSearchDialog({ initial, presets, quickConditions, onApply, onClose }: {
  initial: ConditionSelection; presets: SearchPreset[]; quickConditions: { key: string; label: string; detail: string }[];
  onApply: (value: ConditionSelection) => void; onClose: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const nextId = useRef(0);
  const [saved, setSaved] = useState(readConditionDrafts);
  const [section, setSection] = useState<Section>(() => {
    try { const last = localStorage.getItem("kstock.condition-section"); if (SECTIONS.some(s => s.key === last)) return last as Section; } catch { /* Optional preference. */ }
    return "quick";
  });
  const [selection, setSelection] = useState(() => structuredClone(initial));
  const [entries, setEntries] = useState<Entry[]>(() => [
    ...initial.metricRules.filter(r => r.origin !== "quick").map(value => ({ id: nextId.current++, kind: "metric" as const, value: { ...value } })),
    ...initial.comparisonRules.filter(r => r.origin !== "quick").map(value => ({ id: nextId.current++, kind: "line" as const, value: { ...value } })),
    ...initial.eventRules.map(value => ({ id: nextId.current++, kind: "event" as const, value: { ...value } })),
  ]);
  const [activeId, setActiveId] = useState<number | null>(null);
  const editorRef = useRef<HTMLDivElement>(null);
  const [query, setQuery] = useState("");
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
  const clearQuick = () => setSelection(prev => ({ ...prev, quickPatternRules: [], selectedChartConditions: [],
    metricRules: prev.metricRules.filter(r => r.origin !== "quick"), comparisonRules: prev.comparisonRules.filter(r => r.origin !== "quick") }));
  const presetKey = selection.metricRules.find(r => r.origin === "quick")?.sourceKey
    || selection.comparisonRules.find(r => r.origin === "quick")?.sourceKey || selection.quickPatternRules[0]?.sourceKey;
  const preset = presets.find(p => p.key === presetKey);
  const choosePreset = (value: SearchPreset) => {
    if (presetKey === value.key) { clearQuick(); return; }
    setSelection(prev => ({ ...prev, quickPatternRules: value.patternName ? [{ sourceKey: value.key, patternName: value.patternName }] : [],
      selectedChartConditions: value.chartConditions ?? [], metricRules: value.metricRules.map(r => ({ ...r, origin: "quick", sourceKey: value.key })),
      comparisonRules: value.comparisonRules.map(r => ({ ...r, origin: "quick", sourceKey: value.key })) }));
  };
  const quickUnavailable = (key: string) => key === "VOLATILITY_EXPANSION" && ["EARLY_TURN", "TIGHT_BASE"].includes(selection.patternName);
  const chooseQuick = (key: string) => { if (quickUnavailable(key)) return; setSelection(prev => ({ ...prev, quickPatternRules: [], metricRules: [], comparisonRules: [],
    selectedChartConditions: !presetKey && prev.selectedChartConditions.length === 1 && prev.selectedChartConditions[0] === key ? [] : [key] }));
  };
  const pattern = selection.classicPattern;
  const patternRows = [
    ...pattern.setups.map(key => ({ key: `setup-${key}`, label: SETUP_LABELS[key], remove: () => setSelection(prev => ({ ...prev, classicPattern: { ...prev.classicPattern, setups: prev.classicPattern.setups.filter(v => v !== key) } })) })),
    ...pattern.facts.map(key => ({ key: `fact-${key}`, label: `${PATTERN_LABELS[key]} · ${pattern.lookback}봉`, remove: () => setSelection(prev => ({ ...prev, classicPattern: { ...prev.classicPattern, facts: prev.classicPattern.facts.filter(v => v !== key) } })) })),
    ...(pattern.kind ? [{ key: "pattern", label: `${PATTERN_LABELS[pattern.kind]} · ${pattern.lookback}봉 / 최근 ${pattern.recent}봉`, remove: () => setSelection(prev => ({ ...prev, classicPattern: { ...prev.classicPattern, kind: "", volume: false } })) }] : []),
  ];
  const quickLabels = preset ? [preset.label] : selection.selectedChartConditions.map(formatPublicChartCondition);
  const count = entries.length + quickLabels.length + patternRows.length + Number(Boolean(selection.patternName));
  const invalid = entries.some(entry => !validEntry(entry));
  const apply = () => {
    if (invalid) return;
    try { localStorage.setItem(CONDITION_DRAFTS_KEY, encodeConditionDrafts({ ...saved, legacy })); } catch { /* Optional storage. */ }
    onApply({ ...selection,
      metricRules: [...entries.flatMap(e => e.kind === "metric" ? [e.value] : []), ...selection.metricRules.filter(r => r.origin === "quick")],
      comparisonRules: [...entries.flatMap(e => e.kind === "line" ? [e.value] : []), ...selection.comparisonRules.filter(r => r.origin === "quick")],
      eventRules: entries.flatMap(e => e.kind === "event" ? [e.value] : []),
    });
  };
  const activeHelp = active ? conditionHelp(active) : "";
  const items = section === "general" || section === "events" || section === "score" ? CONDITION_ITEMS[section] : [];
  return <dialog ref={dialog} className="condition-search-dialog" aria-labelledby="condition-dialog-title"
    onCancel={event => { event.preventDefault(); onClose(); }} onClick={event => { if (event.target === event.currentTarget) onClose(); }}>
    <header className="condition-dialog-header"><h2 id="condition-dialog-title">조건 검색</h2><button type="button" aria-label="조건 검색 닫기" onClick={onClose}>×</button></header>
    <div className="condition-dialog-body">
      <div className="condition-dialog-nav" role="tablist" aria-label="검색 조건 종류" aria-orientation="vertical"
        onKeyDown={event => {
          if (!["ArrowDown", "ArrowUp", "ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
          const buttons = Array.from(event.currentTarget.querySelectorAll<HTMLButtonElement>('[role="tab"]'));
          const index = buttons.indexOf(document.activeElement as HTMLButtonElement); if (index < 0) return;
          const next = event.key === "Home" ? 0 : event.key === "End" ? buttons.length - 1 : (index + (["ArrowDown", "ArrowRight"].includes(event.key) ? 1 : -1) + buttons.length) % buttons.length;
          event.preventDefault(); buttons[next].focus(); buttons[next].click();
        }}>
        {SECTIONS.map(item => <button key={item.key} type="button" role="tab" id={`condition-nav-${item.key}`} aria-selected={section === item.key}
          aria-controls="condition-dialog-content" tabIndex={section === item.key ? 0 : -1} onClick={() => changeSection(item.key)}>{item.label}</button>)}
      </div>
      <div className="condition-dialog-content" id="condition-dialog-content" role="tabpanel" aria-labelledby={`condition-nav-${section}`}>
        {section === "quick" && <div className="condition-choice-grid condition-preset-grid">
          {presets.map(item => <PublicInfoHint key={item.key} label={item.label} detail={item.detail} focusable={false}>
            <button type="button" className="condition-choice" aria-label={`${item.label}. ${item.detail}`} aria-pressed={presetKey === item.key} onClick={() => choosePreset(item)}>{item.label}<span aria-hidden="true">{presetKey === item.key ? "✓" : "+"}</span></button>
          </PublicInfoHint>)}
          {quickConditions.map(item => <PublicInfoHint key={item.key} label={item.label} detail={quickUnavailable(item.key) ? "이전 링크에서 선택한 차트 유형의 변동성 범위와 함께 사용할 수 없습니다." : item.detail} focusable={false}>
            <button type="button" className="condition-choice" aria-label={`${item.label}. ${item.detail}`} disabled={quickUnavailable(item.key)} aria-pressed={!preset && selection.selectedChartConditions.includes(item.key)} onClick={() => chooseQuick(item.key)}>{item.label}<span aria-hidden="true">{!preset && selection.selectedChartConditions.includes(item.key) ? "✓" : "+"}</span></button>
          </PublicInfoHint>)}
          {Object.entries(SETUP_LABELS).map(([key, label]) => <PublicInfoHint key={key} label={label} detail={SETUP_DETAILS[key]} focusable={false}>
            <button type="button" className="condition-choice" aria-label={`${label}. ${SETUP_DETAILS[key]}`} aria-pressed={pattern.setups.includes(key)} onClick={() => setSelection(prev => ({ ...prev, classicPattern: { ...prev.classicPattern, setups: prev.classicPattern.setups.includes(key) ? prev.classicPattern.setups.filter(v => v !== key) : [...prev.classicPattern.setups, key] } }))}>{label}<span aria-hidden="true">{pattern.setups.includes(key) ? "✓" : "+"}</span></button>
          </PublicInfoHint>)}
        </div>}
        {items.length > 0 && <>
          <input className="condition-item-search" type="search" aria-label="항목 검색" placeholder="항목 검색" value={query} onChange={event => setQuery(event.target.value)} />
          <div className="condition-choice-grid" aria-label={`${SECTIONS.find(s => s.key === section)!.label} 항목`}>
            {items.filter(item => `${item.label} ${item.group}`.toLowerCase().includes(query.trim().toLowerCase())).map(item => {
              const selected = entries.filter(entry => sectionOf(entry) === section && itemOf(entry) === item.value);
              const field = METRIC_FAMILIES.find(f => f.value === item.value)?.defaultField ?? (section === "score" ? item.value as NumericField : undefined);
              const detail = field ? NUMERIC_FIELD_CONFIG[field].detail : item.value === "line" ? "현재가 또는 이동평균선이 기준선보다 위·아래인지 비교합니다." : eventRuleHelp(selectEventItem(saved.event, item.value));
              return <PublicInfoHint key={item.value} label={item.label} detail={selected.length ? selected.map(conditionHelp).join("\n") : detail} focusable={false}>
                <div className={`condition-item${active && itemOf(active) === item.value ? " is-editing" : ""}${selected.length ? " is-selected" : ""}`}>
                  <button type="button" aria-label={`${item.label} 설정`} aria-describedby={`condition-help-${section}-${item.value}`} aria-expanded={Boolean(active && itemOf(active) === item.value)} aria-controls="condition-active-editor" onClick={() => selectItem(item.value)}>{item.label}</button>
                  <span id={`condition-help-${section}-${item.value}`} className="condition-assistive-help">{selected.length ? selected.map(conditionHelp).join("\n") : detail}</span>
                  <input type="checkbox" aria-label={`${item.label} 선택`} aria-describedby={`condition-help-${section}-${item.value}`} checked={selected.length > 0} onChange={event => {
                    if (event.target.checked) selectItem(item.value); else { const ids = new Set(selected.map(e => e.id)); setEntries(prev => prev.filter(e => !ids.has(e.id))); setActiveId(null); }
                  }} />
                </div>
              </PublicInfoHint>;
            })}
          </div>
          {query && !items.some(item => `${item.label} ${item.group}`.toLowerCase().includes(query.trim().toLowerCase())) && <p role="status">일치하는 항목이 없습니다.</p>}
        </>}
        {active && <div ref={editorRef} className="condition-active-editor" id="condition-active-editor">
          <PublicInfoHint label={entryLabel(active)} detail={activeHelp}>
            <div className="search-rule-builder condition-inline-editor">
              {active.kind === "line" && active.value.operator.startsWith("cross_") ? <span>{entryLabel(active)}</span>
                : active.kind === "event" ? <EventRuleBuilder value={active.value} onChange={value => update({ ...active, value })} />
                : active.kind === "metric" && isScoreField(active.value.field) ? <ScoreRuleBuilder value={active.value} onChange={value => update({ ...active, value: { ...active.value, ...value } })} />
                : <GeneralRuleBuilder item={active.kind === "line" ? "line" : "metric"}
                    value={active.kind === "metric" ? active.value : saved.metric} line={active.kind === "line" ? active.value : saved.comparison}
                    onChange={value => { if (active.kind === "metric") update({ ...active, value: { ...active.value, ...value } }); }}
                    onLineChange={value => { if (active.kind === "line") update({ ...active, value: { ...active.value, ...value, withinDays: active.value.withinDays } }); }} />}
            </div>
          </PublicInfoHint>
          {!validEntry(active) && <p className="condition-input-error" role="alert">유효한 값을 입력하세요. 하한은 상한 이하여야 합니다.</p>}
        </div>}
        {section === "chart" && <PatternFilterPanel embedded options={pattern} onChange={classicPattern => setSelection(prev => ({ ...prev, classicPattern }))}
          legacyName={selection.patternName || undefined} onClearLegacy={() => setSelection(prev => ({ ...prev, patternName: "" }))} />}
        {count > 0 && <section className="condition-selected" aria-label="선택한 조건">
          <div className="condition-selected-heading"><span>선택한 조건 <strong>{count}</strong></span><button type="button" onClick={() => {
            setEntries([]); setActiveId(null); setSelection({ patternName: "", classicPattern: { ...DEFAULT_PATTERN_OPTIONS }, quickPatternRules: [], selectedChartConditions: [], metricRules: [], comparisonRules: [], eventRules: [] });
          }}>전체 해제</button></div>
          {quickLabels.map(label => <div className="condition-selected-row" key={label}><span className="condition-selected-type">추천 조합</span><span>{label}</span><button type="button" aria-label={`${label} 해제`} onClick={clearQuick}>×</button></div>)}
          {patternRows.map(row => <div className="condition-selected-row" key={row.key}><span className="condition-selected-type">{row.key.startsWith("setup") ? "추천 조합" : "차트 모양"}</span><span>{row.label}</span><button type="button" aria-label={`${row.label} 해제`} onClick={row.remove}>×</button></div>)}
          {selection.patternName && <div className="condition-selected-row"><span className="condition-selected-type">이전 조건</span><span>{selection.patternName}</span><button type="button" aria-label="이전 조건 해제" onClick={() => setSelection(prev => ({ ...prev, patternName: "" }))}>×</button></div>}
          {entries.map(entry => <div className={`condition-selected-row${validEntry(entry) ? "" : " is-invalid"}`} key={entry.id}>
            <span className="condition-selected-type">{SECTIONS.find(s => s.key === sectionOf(entry))!.label}</span>
            <PublicInfoHint label={entryLabel(entry)} detail={conditionHelp(entry)} focusable={false}><button type="button" className="condition-selected-edit" onClick={() => { setSection(sectionOf(entry)); setActiveId(entry.id); setQuery(""); }}>{validEntry(entry) ? entryLabel(entry) : "기준값 확인 필요"}</button></PublicInfoHint>
            <button type="button" className="condition-copy" aria-label={`${entryLabel(entry)} 복제`} onClick={() => { const copy = { ...entry, id: nextId.current++, value: { ...entry.value } } as Entry; setEntries(prev => [...prev, copy]); setSection(sectionOf(copy)); setActiveId(copy.id); }}>복제</button>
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
    <footer className="condition-dialog-footer"><span aria-live="polite">선택한 조건 <strong>{count}</strong>개{invalid && <span className="condition-input-error"> · 기준값 확인 필요</span>}</span>
      <button type="button" onClick={onClose}>취소</button><button type="button" className="condition-apply" disabled={invalid} onClick={apply}>검색에 적용</button>
    </footer>
  </dialog>;
}
