import { PublicInfoHint } from "@shared/components/PublicInfoHint";
import { HISTORICAL_PRICE_HELP, MA_PERIODS, EXTREME_PERIODS, RECENT_PERIODS, METRIC_FAMILIES, metricParameters, metricField, NUMERIC_FIELD_CONFIG, SCORE_FIELD_OPTIONS, OPERATOR_LABELS, type NumericField, type MetricFamily, type RuleOperator } from "./searchConditionDefinitions";
import type { NumericSearchRule, RuleTiming } from "./searchRuleHistory";

export function SearchTiming({ value, onChange, cross }: { value: RuleTiming; onChange: (next: RuleTiming) => void; cross?: "up" | "down" }) {
  return <div className="search-rule-timing">
    <label className="field-block"><span>{cross ? "교차 발생 기간" : "충족 시점"}</span>
      {cross ? <select aria-label="교차 발생 기간" value={value.recentDays ?? 5} onChange={(e) => onChange({ ...value, recentDays: Number(e.target.value), version: 2 })}>
        {RECENT_PERIODS.map((n) => <option key={n} value={n}>최근 {n}거래일</option>)}
      </select> : <select aria-label="충족 시점" value={value.recentDays ? "recent" : "latest"} onChange={(e) => onChange({ version: 2, recentDays: e.target.value === "recent" ? 5 : undefined, requireCurrent: false })}>
        <option value="latest">최신 일봉 기준</option><option value="recent">최근 기간 내 충족</option>
      </select>}
    </label>
    {!cross && value.recentDays ? <label className="field-block"><span>충족 기간</span><select aria-label="충족 기간" value={value.recentDays} onChange={(e) => onChange({ ...value, recentDays: Number(e.target.value), version: 2 })}>
      {RECENT_PERIODS.map((n) => <option key={n} value={n}>최근 {n}거래일</option>)}
    </select></label> : null}
    {(cross || value.recentDays) && <label className="search-current-check"><input type="checkbox" checked={Boolean(value.requireCurrent)} onChange={(e) => onChange({ ...value, requireCurrent: e.target.checked, version: 2 })} />
      {cross ? `현재도 기준선 ${cross === "up" ? "위" : "아래"}인 종목만` : "현재도 충족하는 종목만"}
    </label>}
    <PublicInfoHint label="검색 시점 안내" detail={`${HISTORICAL_PRICE_HELP} 현재 상태 체크를 끄면 이전에 충족했지만 최신 일봉에서 미충족인 종목도 포함합니다.`}><button type="button" data-public-info-trigger="true" aria-label="검색 시점 도움말" className="search-rule-info">?</button></PublicInfoHint>
  </div>;
}

export function NumericRuleBuilder({ value, onChange, onAdd, score = false }: { value: NumericSearchRule; onChange: (next: NumericSearchRule) => void; onAdd: () => void; score?: boolean }) {
  const config = NUMERIC_FIELD_CONFIG[value.field], p = metricParameters(value.field);
  const changeField = (field: NumericField) => {
    const c = NUMERIC_FIELD_CONFIG[field];
    onChange({ ...value, field, operator: c.defaultOperator, value: c.defaultValue, upper: undefined, version: 2 });
  };
  const parameter = (patch: Partial<typeof p>) => changeField(metricField({ ...p, ...patch }));
  const periodSelect = (label: string, periods: readonly number[], key: "period" | "second" | "lag", line = false) => <label className="field-block"><span>{label}</span><select aria-label={label} value={p[key]} onChange={(e) => {
    const n = Number(e.target.value);
    parameter({ [key]: n, ...(p.family === "spread" && key === "period" && n === p.second ? { second: MA_PERIODS.find((other) => other !== n) } : {}) });
  }}>{periods.map((n) => <option key={n} value={n}>{n}{line ? "일선" : "거래일"}{n === 250 ? " (약 1년)" : ""}</option>)}</select></label>;
  const invalid = !Number.isFinite(value.value) || value.operator === "between" && (!Number.isFinite(value.upper) || value.value > value.upper!);
  return <>
    <div className="search-rule-calculation">
      <label className="field-block search-rule-family"><span>항목</span><select aria-label={score ? "점수 항목" : "수치·위치 항목"} value={score ? value.field : p.family} onChange={(e) => changeField(score ? e.target.value as NumericField : METRIC_FAMILIES.find((f) => f.value === e.target.value as MetricFamily)!.defaultField)}>
        {score ? SCORE_FIELD_OPTIONS.map((f) => <option key={f.value} value={f.value}>{f.label}</option>) : ["가격·위치", "추세·변화", "거래량·변동폭"].map((group) => <optgroup key={group} label={group}>{METRIC_FAMILIES.filter((f) => f.group === group).map((f) => <option key={f.value} value={f.value}>{f.label}</option>)}</optgroup>)}
      </select></label>
      {!score && <>
        {["gap", "spread", "maChange"].includes(p.family) && periodSelect(p.family === "spread" ? "첫 번째 선" : "이평선", MA_PERIODS, "period", true)}
        {p.family === "spread" && periodSelect("두 번째 선", MA_PERIODS.filter((n) => n !== p.period), "second", true)}
        {p.family === "maChange" && periodSelect("거래일 전 대비", [1, 5, 20, 60], "lag")}
        {p.family === "extreme" && <label className="field-block"><span>비교 기준</span><select aria-label="고점·저점 기준" value={p.extreme} onChange={(e) => parameter({ extreme: e.target.value as "pullback" | "rebound" })}><option value="pullback">최고 종가 대비 하락률</option><option value="rebound">최저 종가 대비 상승률</option></select></label>}
        {["extreme", "regression", "range"].includes(p.family) && periodSelect("계산 기간", p.family === "extreme" ? EXTREME_PERIODS : [5, 20, 60], "period")}
        {["boxDistance", "boxWidth"].includes(p.family) && periodSelect("박스 계산 기간", [20, 40, 60], "period")}
        {p.family === "volume" && <label className="field-block"><span>평균 기간 비교</span><select aria-label="평균 거래량 기간" value={`${p.period}/${p.second}`} onChange={(e) => { const [period, second] = e.target.value.split("/").map(Number); parameter({ period, second }); }}><option value="5/20">5일 / 20일</option><option value="5/60">5일 / 60일</option><option value="20/60">20일 / 60일</option></select></label>}
        {p.family === "atr" && <span className="search-fixed-period">14거래일 계산</span>}
      </>}
      <label className="field-block"><span>{value.operator === "between" ? `하한 (${config.unit})` : `기준값 (${config.unit})`}</span><input type="number" aria-label="기준값" step={config.inputStep} value={value.value} onChange={(e) => onChange({ ...value, value: Number(e.target.value) })} /></label>
      {value.operator === "between" && <label className="field-block"><span>상한 ({config.unit})</span><input type="number" aria-label="상한" step={config.inputStep} value={value.upper ?? ""} onChange={(e) => onChange({ ...value, upper: e.target.value === "" ? undefined : Number(e.target.value) })} /></label>}
      <label className="field-block"><span>조건</span><select aria-label="수치 비교 조건" value={value.operator} onChange={(e) => onChange({ ...value, operator: e.target.value as RuleOperator, upper: e.target.value === "between" ? value.upper ?? value.value : undefined })}>{Object.entries(OPERATOR_LABELS).map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select></label>
      <PublicInfoHint label={config.label} detail={`${config.detail}${score ? " 최신 자료 기준으로만 검색합니다." : ` ${HISTORICAL_PRICE_HELP}`}`}><button type="button" data-public-info-trigger="true" className="search-rule-info" aria-label="계산 방법 도움말">?</button></PublicInfoHint>
    </div>
    {score ? <p className="search-fixed-period">최신 자료 기준</p> : <SearchTiming value={value} onChange={(next) => onChange({ ...value, ...next })} />}
    <div className="search-rule-submit">{invalid && <span role="status">하한은 상한보다 작거나 같아야 합니다.</span>}<button type="button" disabled={invalid} className="scanner-rule-apply" onClick={onAdd}>조건 추가</button></div>
  </>;
}
