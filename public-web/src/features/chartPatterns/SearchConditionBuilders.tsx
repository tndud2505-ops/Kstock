import type { ReactNode } from "react";
import { PublicInfoHint } from "./ConditionInfoHint";
import {
  COMPARISON_FIELD_LABELS, MA_PERIODS, EXTREME_PERIODS, METRIC_FAMILIES, metricParameters, metricField,
  NUMERIC_FIELD_CONFIG, OPERATOR_LABELS,
  type NumericField, type ComparisonField, type RuleOperator,
} from "./searchConditionDefinitions";
import type { NumericSearchRule, LineSearchRule } from "./searchRuleHistory";
import "./searchResults.css";
import {
  DEFAULT_EVENT_RULE, EVENT_WINDOWS, eventRuleHelp,
  type SearchEventRule, type NumericEventRule, type EventWindow,
} from "./searchEvents";
import { eventRuleValidationMessage } from "./searchConditionValidation";

export function RuleHelp({ detail, label = "계산 방법 도움말" }: { detail: ReactNode; label?: string }) {
  return <PublicInfoHint label={label} detail={detail}>
    <button type="button" data-public-info-trigger="true" className="search-rule-info" aria-label={label}>?</button>
  </PublicInfoHint>;
}

function MetricParameters({ field, onChange }: { field: NumericField; onChange: (field: NumericField) => void }) {
  const p = metricParameters(field);
  const parameter = (patch: Partial<typeof p>) => onChange(metricField({ ...p, ...patch }));
  const periodSelect = (label: string, periods: readonly number[], key: "period" | "second" | "lag", line = false) =>
    <label className="field-block"><span>{label}</span><select aria-label={label} value={p[key]} onChange={(e) => {
      const n = Number(e.target.value);
      parameter({ [key]: n, ...(p.family === "spread" && key === "period" && n === p.second ? { second: MA_PERIODS.find((other) => other !== n) } : {}) });
    }}>{periods.map((n) => <option key={n} value={n}>{n}{line ? "일선" : "거래일"}{n === 250 ? " (약 1년)" : ""}</option>)}</select></label>;
  return <>
    {p.family === "gap" && <span className="search-inline-word">현재가와</span>}
    {["gap", "spread", "maChange"].includes(p.family) && periodSelect(p.family === "spread" ? "첫 번째 선" : "이평선", MA_PERIODS, "period", true)}
    {p.family === "spread" && <span className="search-inline-word" aria-hidden="true">↔</span>}
    {p.family === "spread" && periodSelect("두 번째 선", MA_PERIODS.filter((n) => n !== p.period), "second", true)}
    {p.family === "maChange" && periodSelect("거래일 전 대비", [1, 5, 20, 60], "lag")}
    {p.family === "extreme" && <label className="field-block"><span>비교 기준</span><select aria-label="고점·저점 기준" value={p.extreme} onChange={(e) => parameter({ extreme: e.target.value as "pullback" | "rebound" })}><option value="pullback">최고 종가 대비 하락률</option><option value="rebound">최저 종가 대비 상승률</option></select></label>}
    {["extreme", "regression", "range"].includes(p.family) && periodSelect("계산 기간", p.family === "extreme" ? EXTREME_PERIODS : [5, 20, 60], "period")}
    {["boxDistance", "boxWidth"].includes(p.family) && periodSelect("박스 계산 기간", [20, 40, 60], "period")}
    {p.family === "volume" && <label className="field-block"><span>평균 기간 비교</span><select aria-label="평균 거래량 기간" value={`${p.period}/${p.second}`} onChange={(e) => { const [period, second] = e.target.value.split("/").map(Number); parameter({ period, second }); }}><option value="5/20">5일 / 20일</option><option value="5/60">5일 / 60일</option><option value="20/60">20일 / 60일</option></select></label>}
    {["atr", "rsi"].includes(p.family) && <div className="field-block search-rule-fixed-setting"><span>계산 기간</span><strong>14거래일 고정</strong></div>}
    <span className="search-inline-word">{{ price: "현재가", gap: "거리", spread: "간격", maChange: "전 대비", extreme: "기준", regression: "종가 회귀선 기울기", volume: "평균 거래량 비율", boxDistance: "박스 상단 거리", boxWidth: "박스 폭", range: "최고·최저 종가 차이", atr: "ATR", rsi: "RSI · 0~100", macd: "MACD · 12·26·9", macd_histogram: "MACD−신호선 · 12·26·9", bbw: "밴드 폭 · 20일·2배" }[p.family]}</span>
  </>;
}

type Threshold = Pick<NumericSearchRule, "field" | "operator" | "value" | "upper">;
function ThresholdInputs({ value, onChange }: { value: Threshold; onChange: (patch: Partial<Threshold>) => void }) {
  const config = NUMERIC_FIELD_CONFIG[value.field];
  return <>
    <label className="field-block"><span>{value.operator === "between" ? "하한" : "기준값"}{config.unit ? ` (${config.unit})` : ""}</span>
      <input type="number" aria-label="기준값" step={config.inputStep} value={Number.isFinite(value.value) ? value.value : ""} onChange={(e) => onChange({ value: e.target.value === "" ? NaN : Number(e.target.value) })} />
    </label>
    {value.operator === "between" && <span className="search-inline-word" aria-hidden="true">~</span>}
    {value.operator === "between" && <label className="field-block"><span>상한{config.unit ? ` (${config.unit})` : ""}</span>
      <input type="number" aria-label="상한" step={config.inputStep} value={Number.isFinite(value.upper) ? value.upper : ""} onChange={(e) => onChange({ upper: e.target.value === "" ? undefined : Number(e.target.value) })} />
    </label>}
    {config.unit && <span className="search-inline-word">{config.unit}</span>}
  </>;
}

function PredicateSelect({ value, onChange }: { value: Threshold; onChange: (patch: Partial<Threshold>) => void }) {
  return <label className="field-block"><span>조건</span><select aria-label="수치 비교 조건" value={value.operator} onChange={(e) => onChange({ operator: e.target.value as RuleOperator, upper: e.target.value === "between" ? value.upper ?? value.value : undefined })}>
    {Object.entries(OPERATOR_LABELS).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
  </select></label>;
}

function LinePairInputs({ left, right, onChange, relation }: {
  left: ComparisonField; right: Exclude<ComparisonField, "current_price">;
  onChange: (left: ComparisonField, right: Exclude<ComparisonField, "current_price">) => void;
  relation?: React.ReactNode;
}) {
  const fields = Object.keys(COMPARISON_FIELD_LABELS) as ComparisonField[];
  return <>
    <label className="field-block"><span>비교 대상</span><select aria-label="왼쪽 비교 기준" value={left} onChange={(e) => {
      const next = e.target.value as ComparisonField;
      onChange(next, next === right ? (next === "ma20" ? "ma60" : "ma20") : right);
    }}>{fields.map((field) => <option key={field} value={field}>{COMPARISON_FIELD_LABELS[field]}</option>)}</select></label>
    {relation}
    <label className="field-block"><span>기준선</span><select aria-label="오른쪽 비교 기준" value={right} onChange={(e) => onChange(left, e.target.value as typeof right)}>
      {fields.filter((field) => field !== "current_price" && field !== left).map((field) => <option key={field} value={field}>{COMPARISON_FIELD_LABELS[field]}</option>)}
    </select></label>
  </>;
}

function SubmitRule({ invalid, onAdd, latest, errorMessage }: { invalid: boolean; onAdd?: () => void; latest?: string; errorMessage?: string | null }) {
  if (!onAdd) return null;
  return <div className="search-rule-submit">
    {latest && <span className="search-fixed-period">{latest}</span>}
    {invalid && <span className="search-rule-error" role="status">{errorMessage || "유효한 기준값을 입력하세요. 하한은 상한 이하여야 합니다."}</span>}
    <button type="button" disabled={invalid} className="scanner-rule-apply" onClick={onAdd}>조건 추가</button>
  </div>;
}
export function PresetCrossRuleBuilder({ value, onChange }: { value: LineSearchRule; onChange: (value: LineSearchRule) => void }) {
  return <>
    <LinePairInputs left={value.left} right={value.right} onChange={(left, right) => onChange({ ...value, left, right })} />
    <label className="field-block"><span>교차 방향</span><select aria-label="교차 방향" value={value.operator} onChange={event => onChange({ ...value, operator: event.target.value as LineSearchRule["operator"] })}>
      <option value="cross_up">상향 돌파</option><option value="cross_down">하향 이탈</option>
      <option value="cross_up_above">상향 돌파 · 현재 위</option><option value="cross_down_below">하향 이탈 · 현재 아래</option>
    </select></label>
    <span className="search-inline-word">최근</span>
    <label className="field-block"><span>교차 발생 기간</span><select aria-label="교차 발생 기간" value={value.withinDays ?? 5} onChange={event => onChange({ ...value, withinDays: Number(event.target.value) })}>
      {EVENT_WINDOWS.map(days => <option key={days} value={days}>{days + (value.version === 2 ? 0 : 1)}거래일</option>)}
    </select></label>
  </>;
}
const invalidThreshold = (rule: Threshold) => !Number.isFinite(rule.value) || rule.operator === "between" && (!Number.isFinite(rule.upper) || rule.value > rule.upper!);

export function GeneralRuleBuilder({ value, onChange, line, onLineChange, item, onAdd }: {
  value: NumericSearchRule; onChange: (next: NumericSearchRule) => void;
  line: LineSearchRule; onLineChange: (next: LineSearchRule) => void;
  item: "metric" | "line"; onAdd?: () => void;
}) {
  return <>
    {onAdd && <div className="search-rule-heading"><strong>계산 설정</strong></div>}
    <div className="search-rule-calculation">
      {item === "metric" ? <>
        <MetricParameters field={value.field} onChange={(field) => onChange({ ...value, field })} />
        <ThresholdInputs value={value} onChange={(patch) => onChange({ ...value, ...patch })} />
        <PredicateSelect value={value} onChange={(patch) => onChange({ ...value, ...patch })} />
        {onAdd && <RuleHelp detail={`${NUMERIC_FIELD_CONFIG[value.field].detail} 최신 확정 일봉에서만 판단합니다. 범위는 하한·상한을 모두 포함하며 같은 일봉에서 동시에 충족해야 합니다.`} />}
      </> : <>
        <LinePairInputs left={line.left} right={line.right} onChange={(left, right) => onLineChange({ ...line, left, right })}
          relation={<label className="field-block"><span>관계</span><select aria-label="비교 관계" value={line.operator} onChange={(e) => onLineChange({ ...line, operator: e.target.value as ">" | "<" })}><option value=">">위에 있음</option><option value="<">아래에 있음</option></select></label>} />
        {onAdd && <RuleHelp detail="최신 확정 일봉의 왼쪽 값과 오른쪽 이동평균선 값을 비교합니다. 위는 초과(>), 아래는 미만(<)이며 같은 값은 포함하지 않습니다. 과거 교차 발생은 이벤트 탭에서 별도로 추가하세요." />}
      </>}
    </div>
    <SubmitRule invalid={item === "metric" && invalidThreshold(value)} onAdd={onAdd} latest="최신 확정 일봉 기준" />
  </>;
}

export function ScoreRuleBuilder({ value, onChange, onAdd }: { value: NumericSearchRule; onChange: (next: NumericSearchRule) => void; onAdd?: () => void }) {
  return <>
    {onAdd && <div className="search-rule-heading"><strong>점수 조건</strong></div>}
    <div className="search-rule-calculation">
      <ThresholdInputs value={value} onChange={(patch) => onChange({ ...value, ...patch })} />
      <PredicateSelect value={value} onChange={(patch) => onChange({ ...value, ...patch })} />
      {onAdd && <RuleHelp detail={`${NUMERIC_FIELD_CONFIG[value.field].detail} 화면 반올림 전의 최신 공개 점수로 비교합니다. 과거 가격 차트에서 점수 이력을 추정하지 않습니다.`} />}
    </div>
    <SubmitRule invalid={invalidThreshold(value)} onAdd={onAdd} latest="최신 자료 기준" />
  </>;
}

export function selectEventItem(value: SearchEventRule, selected: string): SearchEventRule {
    const base = { version: 3 as const, window: value.window };
    if (selected === "cross" || selected === "recross") return { ...base, kind: selected, left: "current_price", right: "ma20", direction: "up" };
    else if (selected === "rebound") return { ...base, kind: selected, drop: 10, rebound: 5 };
    else if (selected === "breakout") return { ...base, kind: selected, period: 40 };
    else {
      const family = METRIC_FAMILIES.find((f) => f.value === selected);
      if (family) { const c = NUMERIC_FIELD_CONFIG[family.defaultField]; return { ...DEFAULT_EVENT_RULE, ...base, field: family.defaultField, operator: ">=", value: c.defaultValue, upper: undefined }; }
    }
    return value;
}

export function EventRuleBuilder({ value, onChange, onAdd }: { value: SearchEventRule; onChange: (next: SearchEventRule) => void; onAdd?: () => void }) {
  const hasParameters = value.kind !== "numeric" || metricParameters(value.field).family !== "price";
  const validationMessage = eventRuleValidationMessage(value);
  const patchNumeric = (patch: Partial<NumericEventRule>) => { if (value.kind === "numeric") onChange({ ...value, ...patch }); };
  return <>
    {onAdd && hasParameters && <div className="search-rule-heading"><strong>계산 설정</strong><RuleHelp detail={eventRuleHelp(value)} label="이벤트 계산 방법 도움말" /></div>}
    {hasParameters &&
    <div className="search-rule-calculation">
      {value.kind === "numeric" && <MetricParameters field={value.field} onChange={(field) => patchNumeric({ field })} />}
      {(value.kind === "cross" || value.kind === "recross") && <LinePairInputs left={value.left} right={value.right} relation={<span className="search-inline-word">→</span>} onChange={(left, right) => onChange({ ...value, left, right })} />}
      {value.kind === "breakout" && <span className="search-inline-word">박스 돌파 후 재이탈</span>}{value.kind === "breakout" && <label className="field-block"><span>박스 계산 기간</span><select aria-label="박스 계산 기간" value={value.period} onChange={(e) => onChange({ ...value, period: Number(e.target.value) as 20 | 40 | 60 })}>{[20,40,60].map(n => <option key={n} value={n}>{n}거래일</option>)}</select></label>}
      {value.kind === "rebound" && <><span className="search-inline-word">하락</span>
        <label className="field-block"><span>선행 하락률 (%)</span><input type="number" aria-label="선행 하락률" min="0.01" max="99.99" step="0.1" value={Number.isFinite(value.drop) ? value.drop : ""} onChange={(e) => onChange({ ...value, drop: e.target.value === "" ? NaN : Number(e.target.value) })} /></label>
        <span className="search-inline-word">% 후 반등</span><label className="field-block"><span>후속 반등률 (%)</span><input type="number" aria-label="후속 반등률" min="0.01" step="0.1" value={Number.isFinite(value.rebound) ? value.rebound : ""} onChange={(e) => onChange({ ...value, rebound: e.target.value === "" ? NaN : Number(e.target.value) })} /></label><span className="search-inline-word">%</span>
      </>}
    </div>}
    {onAdd && <div className={`search-rule-heading${hasParameters ? " search-event-heading" : ""}`}><strong>발생 조건</strong>{!hasParameters && <RuleHelp detail={eventRuleHelp(value)} label="이벤트 계산 방법 도움말" />}</div>}
    <div className="search-rule-calculation search-event-transition">
      {value.kind === "numeric" && <>
        <label className="field-block search-event-change"><span>변화</span><select aria-label="이벤트 변화" value={value.operator === "between" ? value.transition : value.operator} onChange={(e) => {
          const range = e.target.value === "enter" || e.target.value === "exit";
          patchNumeric({ operator: range ? "between" : e.target.value as RuleOperator, transition: e.target.value === "exit" ? "exit" : "enter", upper: range ? value.upper ?? value.value : undefined });
        }}><option value=">=">기준값 이상으로 상승</option><option value=">">기준값 초과로 상승</option><option value="<=">기준값 이하로 하락</option><option value="<">기준값 미만으로 하락</option><option value="enter">범위 진입</option><option value="exit">범위 이탈</option></select></label>
        <ThresholdInputs value={value} onChange={patchNumeric} />
      </>}
      {(value.kind === "cross" || value.kind === "recross") && <label className="field-block"><span>{value.kind === "recross" ? "첫 교차 방향" : "변화"}</span><select aria-label="교차 방향" value={value.direction} onChange={(e) => onChange({ ...value, direction: e.target.value as "up" | "down" })}><option value="up">{value.kind === "recross" ? "상향 교차 후 하향 재교차" : "상향 교차"}</option><option value="down">{value.kind === "recross" ? "하향 교차 후 상향 재교차" : "하향 교차"}</option></select></label>}
      <label className="field-block search-event-window"><span>발생 기간</span><select aria-label="이벤트 발생 기간" value={value.window} onChange={(e) => onChange({ ...value, window: Number(e.target.value) as EventWindow })}>{EVENT_WINDOWS.map(n => <option key={n} value={n}>최근 {n}거래일</option>)}</select></label>
    </div>
    <SubmitRule invalid={validationMessage !== null} errorMessage={validationMessage} onAdd={onAdd} />
  </>;
}
