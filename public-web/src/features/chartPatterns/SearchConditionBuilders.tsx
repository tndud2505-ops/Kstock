import { PublicInfoHint } from "@shared/components/PublicInfoHint";
import {
  COMPARISON_FIELD_LABELS, MA_PERIODS, METRIC_FAMILIES, metricParameters, metricField,
  NUMERIC_FIELD_CONFIG, SCORE_FIELD_OPTIONS, OPERATOR_LABELS,
  type NumericField, type ComparisonField, type RuleOperator,
} from "./searchConditionDefinitions";
import type { NumericSearchRule, LineSearchRule } from "./searchRuleHistory";
import "./searchResults.css";
import {
  DEFAULT_EVENT_RULE, EVENT_WINDOWS, eventRuleHelp, eventRuleToken, parseEventRule,
  type SearchEventRule, type NumericEventRule, type EventWindow,
} from "./searchEvents";

export function RuleHelp({ detail, label = "계산 방법 도움말" }: { detail: string; label?: string }) {
  return <PublicInfoHint label={label} detail={detail}>
    <button type="button" data-public-info-trigger="true" className="search-rule-info" aria-label={label}>?</button>
  </PublicInfoHint>;
}

function MetricOptions() {
  return <>{["가격·위치", "추세·변화", "거래량·변동폭"].map((group) => <optgroup key={group} label={group}>
    {METRIC_FAMILIES.filter((family) => family.group === group).map((family) => <option key={family.value} value={family.value}>{family.label}</option>)}
  </optgroup>)}</>;
}

function MetricParameters({ field, onChange }: { field: NumericField; onChange: (field: NumericField) => void }) {
  const p = metricParameters(field);
  const parameter = (patch: Partial<typeof p>) => onChange(metricField({ ...p, ...patch }));
  const periodSelect = (label: string, periods: readonly number[], key: "period" | "second" | "lag", line = false) =>
    <label className="field-block"><span>{label}</span><select aria-label={label} value={p[key]} onChange={(e) => {
      const n = Number(e.target.value);
      parameter({ [key]: n, ...(p.family === "spread" && key === "period" && n === p.second ? { second: MA_PERIODS.find((other) => other !== n) } : {}) });
    }}>{periods.map((n) => <option key={n} value={n}>{n}{line ? "일선" : "거래일"}</option>)}</select></label>;
  return <>
    {["gap", "spread", "maChange"].includes(p.family) && periodSelect(p.family === "spread" ? "첫 번째 선" : "이평선", MA_PERIODS, "period", true)}
    {p.family === "spread" && periodSelect("두 번째 선", MA_PERIODS.filter((n) => n !== p.period), "second", true)}
    {p.family === "maChange" && periodSelect("거래일 전 대비", [1, 5, 20, 60], "lag")}
    {p.family === "extreme" && <label className="field-block"><span>비교 기준</span><select aria-label="고점·저점 기준" value={p.extreme} onChange={(e) => parameter({ extreme: e.target.value as "pullback" | "rebound" })}><option value="pullback">최고 종가 대비 하락률</option><option value="rebound">최저 종가 대비 상승률</option></select></label>}
    {["extreme", "regression", "range"].includes(p.family) && periodSelect("계산 기간", [5, 20, 60], "period")}
    {["boxDistance", "boxWidth"].includes(p.family) && periodSelect("박스 계산 기간", [20, 40, 60], "period")}
    {p.family === "volume" && <label className="field-block"><span>평균 기간 비교</span><select aria-label="평균 거래량 기간" value={`${p.period}/${p.second}`} onChange={(e) => { const [period, second] = e.target.value.split("/").map(Number); parameter({ period, second }); }}><option value="5/20">5일 / 20일</option><option value="5/60">5일 / 60일</option><option value="20/60">20일 / 60일</option></select></label>}
    {p.family === "atr" && <div className="field-block search-rule-fixed-setting"><span>계산 기간</span><strong>14거래일</strong></div>}
  </>;
}

type Threshold = Pick<NumericSearchRule, "field" | "operator" | "value" | "upper">;
function ThresholdInputs({ value, onChange }: { value: Threshold; onChange: (patch: Partial<Threshold>) => void }) {
  const config = NUMERIC_FIELD_CONFIG[value.field];
  return <>
    <label className="field-block"><span>{value.operator === "between" ? `하한 (${config.unit})` : `기준값 (${config.unit})`}</span>
      <input type="number" aria-label="기준값" step={config.inputStep} value={Number.isFinite(value.value) ? value.value : ""} onChange={(e) => onChange({ value: e.target.value === "" ? NaN : Number(e.target.value) })} />
    </label>
    {value.operator === "between" && <label className="field-block"><span>상한 ({config.unit})</span>
      <input type="number" aria-label="상한" step={config.inputStep} value={Number.isFinite(value.upper) ? value.upper : ""} onChange={(e) => onChange({ upper: e.target.value === "" ? undefined : Number(e.target.value) })} />
    </label>}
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

function SubmitRule({ invalid, onAdd, latest }: { invalid: boolean; onAdd: () => void; latest?: string }) {
  return <div className="search-rule-submit">
    {latest && <span className="search-fixed-period">{latest}</span>}
    {invalid && <span className="search-rule-error" role="status">유효한 기준값을 입력하세요. 하한은 상한 이하여야 합니다.</span>}
    <button type="button" disabled={invalid} className="scanner-rule-apply" onClick={onAdd}>조건 추가</button>
  </div>;
}
const invalidThreshold = (rule: Threshold) => !Number.isFinite(rule.value) || rule.operator === "between" && (!Number.isFinite(rule.upper) || rule.value > rule.upper!);

export function GeneralRuleBuilder({ value, onChange, line, onLineChange, item, onItemChange, onAdd }: {
  value: NumericSearchRule; onChange: (next: NumericSearchRule) => void;
  line: LineSearchRule; onLineChange: (next: LineSearchRule) => void;
  item: "metric" | "line"; onItemChange: (item: "metric" | "line") => void; onAdd: () => void;
}) {
  const changeField = (field: NumericField) => {
    const c = NUMERIC_FIELD_CONFIG[field];
    onChange({ field, operator: c.defaultOperator, value: c.defaultValue, version: 2 });
  };
  return <>
    <div className="search-rule-selection">
      <label className="field-block search-rule-family"><span>항목</span><select aria-label="일반 항목" value={item === "line" ? "line" : metricParameters(value.field).family} onChange={(e) => {
        onItemChange(e.target.value === "line" ? "line" : "metric");
        const family = METRIC_FAMILIES.find((f) => f.value === e.target.value);
        if (family) changeField(family.defaultField);
      }}><MetricOptions /><optgroup label="선 관계"><option value="line">현재가·이평선 위·아래</option></optgroup></select></label>
      <RuleHelp detail={item === "metric"
        ? `${NUMERIC_FIELD_CONFIG[value.field].detail} 최신 확정 일봉에서만 판단합니다. 범위는 하한·상한을 모두 포함하며 같은 일봉에서 동시에 충족해야 합니다.`
        : "최신 확정 일봉의 왼쪽 값과 오른쪽 이동평균선 값을 비교합니다. 위는 초과(>), 아래는 미만(<)이며 같은 값은 포함하지 않습니다. 과거 교차 발생은 이벤트 탭에서 별도로 추가하세요."} />
    </div>
    <div className="search-rule-calculation">
      {item === "metric" ? <>
        <MetricParameters field={value.field} onChange={(field) => onChange({ ...value, field })} />
        <ThresholdInputs value={value} onChange={(patch) => onChange({ ...value, ...patch })} />
        <PredicateSelect value={value} onChange={(patch) => onChange({ ...value, ...patch })} />
      </> : <>
        <LinePairInputs left={line.left} right={line.right} onChange={(left, right) => onLineChange({ ...line, left, right })}
          relation={<label className="field-block"><span>관계</span><select aria-label="비교 관계" value={line.operator} onChange={(e) => onLineChange({ ...line, operator: e.target.value as ">" | "<" })}><option value=">">위에 있음</option><option value="<">아래에 있음</option></select></label>} />
      </>}
    </div>
    <SubmitRule invalid={item === "metric" && invalidThreshold(value)} onAdd={onAdd} latest="최신 확정 일봉 기준" />
  </>;
}

export function ScoreRuleBuilder({ value, onChange, onAdd }: { value: NumericSearchRule; onChange: (next: NumericSearchRule) => void; onAdd: () => void }) {
  return <>
    <div className="search-rule-selection">
      <label className="field-block search-rule-family"><span>항목</span><select aria-label="점수 항목" value={value.field} onChange={(e) => {
        const field = e.target.value as NumericField, c = NUMERIC_FIELD_CONFIG[field];
        onChange({ field, operator: c.defaultOperator, value: c.defaultValue });
      }}>{SCORE_FIELD_OPTIONS.map((f) => <option key={f.value} value={f.value}>{f.label}</option>)}</select></label>
      <RuleHelp detail={`${NUMERIC_FIELD_CONFIG[value.field].detail} 최신 공개 점수만 사용합니다. 과거 가격 차트에서 점수 이력을 추정하지 않습니다.`} />
    </div>
    <div className="search-rule-calculation">
      <ThresholdInputs value={value} onChange={(patch) => onChange({ ...value, ...patch })} />
      <PredicateSelect value={value} onChange={(patch) => onChange({ ...value, ...patch })} />
    </div>
    <SubmitRule invalid={invalidThreshold(value)} onAdd={onAdd} latest="최신 자료 기준" />
  </>;
}

export function EventRuleBuilder({ value, onChange, onAdd }: { value: SearchEventRule; onChange: (next: SearchEventRule) => void; onAdd: () => void }) {
  const selection = value.kind === "numeric" ? metricParameters(value.field).family : value.kind;
  const choose = (selected: string) => {
    const base = { version: 3 as const, window: value.window };
    if (selected === "cross" || selected === "recross") onChange({ ...base, kind: selected, left: "current_price", right: "ma20", direction: "up" });
    else if (selected === "rebound") onChange({ ...base, kind: selected, drop: 10, rebound: 5 });
    else if (selected === "breakout") onChange({ ...base, kind: selected, period: 40 });
    else {
      const family = METRIC_FAMILIES.find((f) => f.value === selected);
      if (family) { const c = NUMERIC_FIELD_CONFIG[family.defaultField]; onChange({ ...DEFAULT_EVENT_RULE, ...base, field: family.defaultField, operator: ">=", value: c.defaultValue, upper: undefined }); }
    }
  };
  const patchNumeric = (patch: Partial<NumericEventRule>) => { if (value.kind === "numeric") onChange({ ...value, ...patch }); };
  return <>
    <div className="search-rule-selection">
      <label className="field-block search-rule-family"><span>항목</span><select aria-label="이벤트 항목" value={selection} onChange={(e) => choose(e.target.value)}>
        <MetricOptions /><optgroup label="교차·연속 이벤트"><option value="cross">현재가·이평선 교차</option><option value="rebound">하락 후 반등</option><option value="breakout">돌파 후 재이탈</option><option value="recross">교차 후 역교차</option></optgroup>
      </select></label>
      <RuleHelp detail={eventRuleHelp(value)} label="이벤트 계산 방법 도움말" />
    </div>
    <div className="search-rule-calculation search-rule-parameters">
      {value.kind === "numeric" && <MetricParameters field={value.field} onChange={(field) => patchNumeric({ field })} />}
      {(value.kind === "cross" || value.kind === "recross") && <LinePairInputs left={value.left} right={value.right} onChange={(left, right) => onChange({ ...value, left, right })} />}
      {value.kind === "breakout" && <label className="field-block"><span>박스 계산 기간</span><select aria-label="박스 계산 기간" value={value.period} onChange={(e) => onChange({ ...value, period: Number(e.target.value) as 20 | 40 | 60 })}>{[20,40,60].map(n => <option key={n} value={n}>{n}거래일</option>)}</select></label>}
      {value.kind === "rebound" && <>
        <label className="field-block"><span>선행 하락률 (%)</span><input type="number" aria-label="선행 하락률" min="0.01" max="99.99" step="0.1" value={Number.isFinite(value.drop) ? value.drop : ""} onChange={(e) => onChange({ ...value, drop: e.target.value === "" ? NaN : Number(e.target.value) })} /></label>
        <label className="field-block"><span>후속 반등률 (%)</span><input type="number" aria-label="후속 반등률" min="0.01" step="0.1" value={Number.isFinite(value.rebound) ? value.rebound : ""} onChange={(e) => onChange({ ...value, rebound: e.target.value === "" ? NaN : Number(e.target.value) })} /></label>
      </>}
    </div>
    <div className="search-rule-calculation search-event-transition">
      {value.kind === "numeric" && <>
        <label className="field-block search-event-change"><span>변화</span><select aria-label="이벤트 변화" value={value.operator === "between" ? value.transition : value.operator} onChange={(e) => {
          const range = e.target.value === "enter" || e.target.value === "exit";
          patchNumeric({ operator: range ? "between" : e.target.value as RuleOperator, transition: e.target.value === "exit" ? "exit" : "enter", upper: range ? value.upper ?? value.value : undefined });
        }}><option value=">=">기준값 이상으로 상승</option><option value=">">기준값 초과로 상승</option><option value="<=">기준값 이하로 하락</option><option value="<">기준값 미만으로 하락</option><option value="enter">범위 진입</option><option value="exit">범위 이탈</option></select></label>
        <ThresholdInputs value={value} onChange={patchNumeric} />
      </>}
      {(value.kind === "cross" || value.kind === "recross") && <label className="field-block"><span>{value.kind === "recross" ? "첫 교차 방향" : "변화"}</span><select aria-label="교차 방향" value={value.direction} onChange={(e) => onChange({ ...value, direction: e.target.value as "up" | "down" })}><option value="up">상향 교차</option><option value="down">하향 교차</option></select></label>}
      <label className="field-block search-event-window"><span>발생 기간</span><select aria-label="이벤트 발생 기간" value={value.window} onChange={(e) => onChange({ ...value, window: Number(e.target.value) as EventWindow })}>{EVENT_WINDOWS.map(n => <option key={n} value={n}>최근 {n}거래일</option>)}</select></label>
    </div>
    <SubmitRule invalid={!parseEventRule(eventRuleToken(value))} onAdd={onAdd} />
  </>;
}
