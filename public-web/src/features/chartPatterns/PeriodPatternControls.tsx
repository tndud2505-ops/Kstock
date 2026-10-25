import { useState } from "react";
import { PATTERN_LABELS, isStructureKind, type PatternKind } from "./patternPresentation";
import { PATTERN_EXPLANATIONS } from "./patternExplanations";
import { PatternSchematic } from "./PatternControls";
import { PERIOD_STAGES, PERIOD_SEARCH_HELP, type PeriodPatternFilter } from "./timeframeSearch";
import { PublicInfoHint } from "./ConditionInfoHint";

export function PeriodPatternControls({ value, onChange }: { value: PeriodPatternFilter | null; onChange: (value: PeriodPatternFilter | null) => void }) {
  const [category, setCategory] = useState<"facts" | "patterns">(value?.kind && !isStructureKind(value.kind) ? "patterns" : "facts");
  return <div className="period-pattern-controls">
    <div className="chart-interval-controls">
      <select aria-label="패턴 봉 기준" value={value?.interval ?? "day"}
        onChange={event => onChange(event.target.value === "day" ? null : { interval: event.target.value as "week" | "month", kind: value?.kind ?? "", stage: value?.stage ?? "active" })}>
        <option value="day">일봉</option><option value="week">주봉</option><option value="month">월봉</option>
      </select>
      <PublicInfoHint label="패턴 봉 기준" detail={PERIOD_SEARCH_HELP}><span aria-hidden="true">ⓘ</span></PublicInfoHint>
    </div>
    {value && <div className="period-pattern-fields">
      <div className="chart-analysis-tabs" role="tablist" aria-label="주·월봉 패턴 범주" onKeyDown={event => {
        if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
        event.preventDefault(); const next = event.key === "Home" ? "facts" : event.key === "End" ? "patterns" : category === "facts" ? "patterns" : "facts";
        setCategory(next); document.getElementById(`period-category-${next}`)?.focus();
      }}>{(["facts", "patterns"] as const).map(tab => <button key={tab} id={`period-category-${tab}`} role="tab" type="button" aria-controls="period-pattern-choices" aria-selected={category === tab} tabIndex={category === tab ? 0 : -1} onClick={() => setCategory(tab)}>{tab === "facts" ? "추세·위치" : "패턴 구조"}</button>)}</div>
      {[category === "facts"].map(structure => <section id="period-pattern-choices" role="tabpanel" aria-labelledby={`period-category-${category}`} key={String(structure)} className="period-pattern-family">
        <div className="pattern-family-grid" aria-label={structure ? "주·월봉 추세와 가격 위치" : "주·월봉 패턴"}>
          {(Object.keys(PATTERN_LABELS) as PatternKind[]).filter(kind => isStructureKind(kind) === structure).map(kind =>
            <PublicInfoHint key={kind} label={PATTERN_LABELS[kind]} detail={PATTERN_EXPLANATIONS[kind]} focusable={false}>
              <button type="button" value={kind} aria-label={PATTERN_LABELS[kind]} aria-pressed={value.kind === kind} className={value.kind === kind ? "is-selected" : ""}
                onClick={() => onChange({ ...value, kind: value.kind === kind ? "" : kind, stage: "active" })}>
                <PatternSchematic kind={kind} compact /><strong>{PATTERN_LABELS[kind]}</strong>
              </button>
            </PublicInfoHint>)}
        </div>
      </section>)}
      {value.kind && !isStructureKind(value.kind) && <label>상태<select aria-label="주·월봉 패턴 상태" value={value.stage} onChange={event => onChange({ ...value, stage: event.target.value as PeriodPatternFilter["stage"] })}>
        {Object.entries(PERIOD_STAGES).map(([stage, label]) => <option key={stage} value={stage}>{label}</option>)}
      </select></label>}
    </div>}
  </div>;
}
