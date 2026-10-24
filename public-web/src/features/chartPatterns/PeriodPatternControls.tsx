import { PATTERN_LABELS, isStructureKind, type PatternKind } from "./patternPresentation";
import { PERIOD_STAGES, PERIOD_SEARCH_HELP, type PeriodPatternFilter } from "./timeframeSearch";
import { PublicInfoHint } from "./ConditionInfoHint";

export function PeriodPatternControls({ value, onChange }: { value: PeriodPatternFilter | null; onChange: (value: PeriodPatternFilter | null) => void }) {
  return <div className="period-pattern-controls">
    <div className="chart-interval-controls" role="group" aria-label="패턴 봉 기준">
      {(["day", "week", "month"] as const).map(interval => <button type="button" key={interval}
        aria-pressed={(value?.interval ?? "day") === interval}
        onClick={() => onChange(interval === "day" ? null : { interval, kind: value?.kind ?? "", stage: value?.stage ?? "active" })}>
        {{ day: "일", week: "주", month: "월" }[interval]}</button>)}
      <PublicInfoHint label="패턴 봉 기준" detail={PERIOD_SEARCH_HELP}><span aria-hidden="true">ⓘ</span></PublicInfoHint>
    </div>
    {value && <div className="period-pattern-fields">
      <label>패턴<select aria-label="주·월봉 패턴" value={value.kind} onChange={event => onChange({ ...value, kind: event.target.value as PatternKind | "", stage: "active" })}>
        <option value="">선택하세요</option>{Object.entries(PATTERN_LABELS).map(([kind, label]) => <option key={kind} value={kind}>{label}</option>)}
      </select></label>
      {value.kind && !isStructureKind(value.kind) && <label>상태<select aria-label="주·월봉 패턴 상태" value={value.stage} onChange={event => onChange({ ...value, stage: event.target.value as PeriodPatternFilter["stage"] })}>
        {Object.entries(PERIOD_STAGES).map(([stage, label]) => <option key={stage} value={stage}>{label}</option>)}
      </select></label>}
    </div>}
  </div>;
}
