import {
  COMPARISON_FIELD_LABELS, NUMERIC_FIELD_CONFIG, numericRuleValueLabel,
  type ComparisonField, type NumericField, type RuleOperator,
} from "./searchConditionDefinitions";
import { satisfies, type SearchHistory } from "./searchRuleHistory";

export const EVENT_WINDOWS = [3, 5, 10, 20] as const;
export type EventWindow = typeof EVENT_WINDOWS[number];
type EventBase = { version: 3; window: EventWindow };
type LinePair = { left: ComparisonField; right: Exclude<ComparisonField, "current_price">; direction: "up" | "down" };
export type NumericEventRule = EventBase & {
  kind: "numeric"; field: NumericField; operator: RuleOperator; value: number;
  upper?: number; transition: "enter" | "exit";
};
export type SearchEventRule = NumericEventRule
  | (EventBase & LinePair & { kind: "cross" })
  | (EventBase & LinePair & { kind: "recross" })
  | (EventBase & { kind: "rebound"; drop: number; rebound: number })
  | (EventBase & { kind: "breakout"; period: 20 | 40 | 60 });

export type EventPoint = { date: string; value: number; right?: number; label: string };
export type EventMatch = {
  date: string; value: number; right?: number;
  previous: { date: string; value: number; right?: number };
  stages: EventPoint[];
  boundary?: number;
};
export type EventEvaluation = {
  matches: EventMatch[]; included: boolean; insufficient: boolean;
  current: boolean | null; currentValue: number | null; currentRight: number | null;
};

const finite = (value: unknown): value is number => typeof value === "number" && Number.isFinite(value);
const number = (value: string | undefined) => value !== undefined && value.trim() !== "" ? Number(value) : NaN;
const lineFields = new Set(Object.keys(COMPARISON_FIELD_LABELS));
const operators = new Set<RuleOperator>([">=", ">", "<=", "<", "between"]);

/** Explicit v3 event tokens never reinterpret legacy rule/compare timing. */
export function eventRuleToken(rule: SearchEventRule): string {
  const head = ["3", rule.kind, rule.window];
  if (rule.kind === "numeric") return [...head, rule.field, rule.operator, rule.value, rule.upper ?? "", rule.transition].join(":");
  if (rule.kind === "cross" || rule.kind === "recross") return [...head, rule.left, rule.right, rule.direction].join(":");
  if (rule.kind === "rebound") return [...head, rule.drop, rule.rebound].join(":");
  return [...head, rule.period].join(":");
}

export function parseEventRule(raw: string | null | undefined, draft = false): SearchEventRule | null {
  if (!raw || raw.length > 400) return null;
  const [version, kind, windowText, a, b, c, d, e, ...extra] = raw.split(":");
  const window = number(windowText) as EventWindow;
  if (version !== "3" || !EVENT_WINDOWS.includes(window) || extra.length) return null;
  const base: EventBase = { version: 3, window };
  if (kind === "numeric") {
    const field = a as NumericField, operator = b as RuleOperator;
    const config = NUMERIC_FIELD_CONFIG[field], value = number(c), upper = number(d);
    if (!Object.prototype.hasOwnProperty.call(NUMERIC_FIELD_CONFIG, field) || !config || config.unit === "점" || !operators.has(operator) || !["enter", "exit"].includes(e)) return null;
    if (e === "exit" && operator !== "between") return null;
    if (!draft && (!finite(value) || (operator === "between" && (!finite(upper) || upper < value)))) return null;
    return { ...base, kind, field, operator, value, ...(operator === "between" ? { upper: finite(upper) ? upper : undefined } : {}), transition: e as "enter" | "exit" };
  }
  if (kind === "cross" || kind === "recross") {
    if (!lineFields.has(a) || !lineFields.has(b) || b === "current_price" || a === b || !["up", "down"].includes(c) || d !== undefined) return null;
    return { ...base, kind, left: a as ComparisonField, right: b as LinePair["right"], direction: c as LinePair["direction"] };
  }
  if (kind === "rebound") {
    const drop = number(a), rebound = number(b);
    if (c !== undefined || (!draft && (!finite(drop) || drop <= 0 || drop >= 100 || !finite(rebound) || rebound <= 0))) return null;
    return { ...base, kind, drop, rebound };
  }
  if (kind === "breakout" && [20, 40, 60].includes(number(a)) && b === undefined) return { ...base, kind, period: number(a) as 20 | 40 | 60 };
  return null;
}

export const DEFAULT_EVENT_RULE: NumericEventRule = {
  version: 3, kind: "numeric", field: "gap20", operator: "between", value: -2, upper: 2, transition: "enter", window: 5,
};

export const EVENT_HELP = "발생 기간은 최신 확정 일봉을 포함한 최근 N거래일입니다. 계산 기간과는 다릅니다. 단순 이벤트는 직전 거래일과 비교한 실제 상태 변화만 세며, 계속 충족한 날은 새 발생이 아닙니다. 서로 다른 이벤트 조건은 다른 날짜에 발생해도 AND로 결합됩니다. 현재도 충족해야 한다면 일반 조건을 별도로 추가하세요. 직전 값이 없으면 발생을 추정하지 않습니다.";

export function eventRuleLabel(rule: SearchEventRule): string {
  let text: string;
  if (rule.kind === "numeric") {
    const value = numericRuleValueLabel(rule.field, rule.value);
    const movement = rule.operator === "between"
      ? `${value} ~ ${numericRuleValueLabel(rule.field, rule.upper!)} 범위 ${rule.transition === "enter" ? "진입" : "이탈"}`
      : `${value} ${({ ">=": "이상으로 상승", ">": "초과로 상승", "<=": "이하로 하락", "<": "미만으로 하락" } as const)[rule.operator]}`;
    text = `${NUMERIC_FIELD_CONFIG[rule.field].label} · ${movement}`;
  } else if (rule.kind === "rebound") text = `종가 ${rule.drop}% 하락 후 ${rule.rebound}% 반등`;
  else if (rule.kind === "breakout") text = `${rule.period}일 박스 상단 돌파 후 재이탈`;
  else text = `${COMPARISON_FIELD_LABELS[rule.left]} / ${COMPARISON_FIELD_LABELS[rule.right]} · ${rule.direction === "up" ? "상향" : "하향"} 교차${rule.kind === "recross" ? " 후 반대 교차" : ""}`;
  return `${text} · 최근 ${rule.window}거래일`;
}

export function eventRuleHelp(rule: SearchEventRule): string {
  if (rule.kind === "numeric") return `${NUMERIC_FIELD_CONFIG[rule.field].detail} ${rule.operator === "between" ? "범위의 하한과 상한을 모두 포함합니다. 진입은 전일 범위 밖 → 당일 범위 안, 이탈은 전일 안 → 당일 밖입니다. 범위 아래에서 위로 건너뛰어 두 날 모두 범위 밖이면 진입이 아닙니다." : "이상·이하는 경계값을 포함하고, 초과·미만은 포함하지 않습니다. 선택한 기준이 전일 거짓 → 당일 참일 때 발생합니다."} ${EVENT_HELP}`;
  if (rule.kind === "rebound") return `최근 ${rule.window}거래일 안에서 먼저 관측된 최고 종가 → 그 이후 최저 종가 → 이후 반등 확인일 순서입니다. 하락률=(고점-이후 저점)/고점×100, 반등률=(확인일 종가-저점)/저점×100입니다. 지정 하락률 이상 하락한 뒤, 저점 기준 반등률이 지정값 미만에서 이상으로 바뀐 날을 셉니다. 새 고점·자료 누락은 기준 구간을 다시 시작합니다. 세 단계가 모두 발생 기간 안에 있어야 하며 더 긴 과거 하락은 검색하지 않습니다. ${EVENT_HELP}`;
  if (rule.kind === "breakout") return `${rule.period}일 박스 상단은 기존 공개 계산값입니다. 돌파일 직전 거래일의 박스 상단을 고정 기준선으로 사용합니다. 전일 종가 ≤ 고정선, 돌파일 종가 > 고정선인 실제 돌파 뒤, 후속 종가가 같은 고정선 미만으로 내려간 날을 재이탈로 셉니다. 이후 박스 상단 변화로 과거 돌파를 재판정하지 않습니다. 돌파와 재이탈이 모두 발생 기간 안에 있어야 합니다. ${EVENT_HELP}`;
  return `상향 교차: 전일 왼쪽 값 ≤ 오른쪽 값, 당일 왼쪽 값 > 오른쪽 값. 하향 교차는 반대입니다. ${rule.kind === "recross" ? "선택 방향 교차 후 더 늦은 거래일에 반대 방향 교차가 있어야 합니다. 두 교차 모두 발생 기간 안에 있어야 하며 순서를 뒤집어 인정하지 않습니다." : "일봉 종가로 확인한 날짜를 표시하며 장중 교차 시각을 추정하지 않습니다."} ${EVENT_HELP}`;
}

/** Uses the verified, already-published daily columns; no indicators or scores are recomputed. */
export function evaluateEventHistory(history: SearchHistory | null | undefined, rule: SearchEventRule): EventEvaluation {
  const result: EventEvaluation = { matches: [], included: false, insufficient: false, current: null, currentValue: null, currentRight: null };
  if (!parseEventRule(eventRuleToken(rule)) || !history?.dates.length) return { ...result, insufficient: true };
  const end = history.dates.length - 1, start = Math.max(0, end - rule.window + 1);
  result.insufficient = history.dates.length < rule.window + 1;
  const read = (field: string, i: number): number | null => {
    const value = history.columns[field]?.[i];
    return finite(value) ? value : null;
  };
  const field = rule.kind === "numeric" ? rule.field : rule.kind === "cross" || rule.kind === "recross" ? rule.left : "current_price";
  const rightField = rule.kind === "cross" || rule.kind === "recross" ? rule.right : null;
  result.currentValue = read(field, end);
  result.currentRight = rightField ? read(rightField, end) : null;
  const point = (i: number, label: string, right?: number): EventPoint => ({ date: history.dates[i], value: read(field, i)!, ...(right !== undefined ? { right } : {}), label });
  const record = (i: number, stages: EventPoint[], boundary?: number, right?: number) => {
    result.matches.push({ date: history.dates[i], value: read(field, i)!, ...(right !== undefined ? { right } : {}),
      previous: { date: history.dates[i - 1], value: read(field, i - 1)!, ...(rightField ? { right: read(rightField, i - 1)! } : {}) }, stages, ...(boundary !== undefined ? { boundary } : {}) });
  };
  if (rule.kind === "numeric") {
    if (result.currentValue !== null) result.current = satisfies(result.currentValue, rule);
    for (let i = start; i <= end; i++) {
      const previous = read(field, i - 1), current = read(field, i);
      if (previous === null || current === null) { result.insufficient = true; continue; }
      const before = satisfies(previous, rule), after = satisfies(current, rule);
      if (rule.transition === "enter" ? !before && after : before && !after) record(i, [point(i - 1, "직전 거래일"), point(i, rule.transition === "enter" ? "진입" : "이탈")]);
    }
  } else if (rule.kind === "cross" || rule.kind === "recross") {
    if (result.currentValue !== null && result.currentRight !== null) result.current = rule.direction === "up" ? result.currentValue > result.currentRight : result.currentValue < result.currentRight;
    let first: EventPoint | null = null;
    for (let i = start; i <= end; i++) {
      const a = read(rule.left, i - 1), b = read(rule.right, i - 1), c = read(rule.left, i), d = read(rule.right, i);
      if (a === null || b === null || c === null || d === null) { result.insufficient = true; first = null; continue; }
      const up = a <= b && c > d, down = a >= b && c < d;
      const initial = rule.direction === "up" ? up : down, reverse = rule.direction === "up" ? down : up;
      if (initial) {
        first = point(i, rule.direction === "up" ? "상향 교차" : "하향 교차", d);
        if (rule.kind === "cross") record(i, [point(i - 1, "직전 거래일", b), first], undefined, d);
      } else if (rule.kind === "recross" && reverse && first) {
        record(i, [first, point(i, "반대 교차", d)], undefined, d);
        first = null;
      }
    }
  } else if (rule.kind === "rebound") {
    let peak: number | null = null, low: number | null = null;
    for (let i = start; i <= end; i++) {
      const price = read(field, i);
      if (price === null || price <= 0) { result.insufficient = true; peak = low = null; continue; }
      if (peak === null) { peak = i; continue; }
      const high = read(field, peak)!;
      if (price < high && (low === null || price < read(field, low)!)) low = i;
      if (low !== null && i > low) {
        const bottom = read(field, low)!, prior = read(field, i - 1), threshold = bottom * (1 + rule.rebound / 100);
        if ((high - bottom) / high * 100 >= rule.drop && prior !== null && prior < threshold && price >= threshold) {
          record(i, [point(peak, "선행 고점"), point(low, "이후 저점"), point(i, "반등 확인")], threshold);
        }
      }
      if (price >= high) { peak = i; low = null; }
    }
    const latest = result.matches[result.matches.length - 1];
    if (latest?.boundary !== undefined && result.currentValue !== null) result.current = result.currentValue >= latest.boundary;
  } else {
    let breakout: EventPoint | null = null, boundary: number | null = null;
    for (let i = start; i <= end; i++) {
      const price = read(field, i), prior = read(field, i - 1);
      if (price === null || prior === null) { result.insufficient = true; breakout = null; boundary = null; continue; }
      if (breakout && boundary !== null) {
        if (prior >= boundary && price < boundary) {
          record(i, [breakout, point(i, "고정선 재이탈", boundary)], boundary, boundary);
          breakout = null; boundary = null;
        }
      } else {
        const level = read(`box${rule.period}_upper`, i - 1);
        if (level === null || level <= 0) { result.insufficient = true; continue; }
        if (prior <= level && price > level) { boundary = level; breakout = point(i, "상단 돌파", level); }
      }
    }
    const latest = result.matches[result.matches.length - 1];
    if (latest?.boundary !== undefined && result.currentValue !== null) result.current = result.currentValue < latest.boundary;
  }
  result.matches.reverse();
  result.included = result.matches.length > 0;
  return result;
}

export function eventValueLabel(rule: SearchEventRule, value: number | null): string {
  if (value === null) return "미관측";
  return numericRuleValueLabel(rule.kind === "numeric" ? rule.field : "current_price", value);
}

export function eventCurrentLabel(rule: SearchEventRule, evaluation: EventEvaluation): string {
  const { current, currentValue, currentRight } = evaluation;
  if (currentValue === null) return "현재 미관측";
  if (rule.kind === "cross" || rule.kind === "recross") return currentRight === null ? "현재 관계 미관측" : `현재 ${currentValue > currentRight ? "위" : currentValue < currentRight ? "아래" : "같음"}`;
  if (rule.kind === "numeric" && rule.operator === "between") return `현재 범위 ${current === null ? "미관측" : current ? "안" : "밖"}`;
  if (rule.kind === "breakout") return current === null ? "고정선 관계 미관측" : `현재 고정선 ${current ? "아래" : "이상"}`;
  return current === null ? "현재 기준 미관측" : `현재 기준 ${current ? "충족" : "불충족"}`;
}
