import type { StockChartOverlay } from "@shared/components/StockPriceChart";
import type { PublicStockChart, PublicStockCandle } from "@shared/types/publicStocks";
import type { SearchChartEvidence, SearchEvidenceContext } from "./searchChartEvidence";
import { COMPARISON_FIELD_LABELS, metricParameters, type NumericField } from "./searchConditionDefinitions";
import { EXPLAIN_ALT, EXPLAIN_PRIMARY, candleDateKey, displayPatternDate } from "./patternPresentation";
import { evaluateEventHistory, parseEventRule, eventRuleHelp, eventRuleLabel, eventValueLabel, eventCurrentLabel, type SearchEventRule } from "./searchEvents";

const finite = (n: unknown): n is number => typeof n === "number" && Number.isFinite(n);
const positive = (n: unknown): n is number => finite(n) && n > 0;
const colors: Record<string, string> = { current_price: "#2563eb", ma5: "#b45309", ma20: "#047857", ma60: "#7c3aed", ma120: "#be185d" };
const maKey = (key: string) => /^ma(5|20|60|120)$/.test(key) ? key as "ma5" | "ma20" | "ma60" | "ma120" : undefined;
const readPrice = (bar: PublicStockCandle | undefined, field: string) => field === "current_price" ? bar?.close : bar?.[field as keyof PublicStockCandle];

/** Only price-dimensional ranges are projected; ATR, volume and scores never use a price band. */
export function priceRangeBand(chart: PublicStockChart | null | undefined, field: NumericField, lower: number, upper: number, endDate: string): NonNullable<StockChartOverlay["bands"]> {
  if (!chart || !finite(lower) || !finite(upper) || lower > upper) return [];
  const parameters = metricParameters(field);
  if (field !== "current_price" && !["gap", "spread"].includes(parameters.family)) return [];
  const baseField = `ma${parameters.family === "spread" ? parameters.second : parameters.period}`;
  const bars = (chart.candles || []).filter((bar) => candleDateKey(bar.date) <= endDate).slice(-60);
  const segments: Array<{ date: string; lower: number; upper: number }[]> = [[]];
  for (const bar of bars) {
    const base = field === "current_price" ? 1 : readPrice(bar, baseField);
    if (!positive(base)) { if (segments[segments.length - 1].length) segments.push([]); continue; }
    const a = field === "current_price" ? lower : base * (1 + lower / 100);
    const b = field === "current_price" ? upper : base * (1 + upper / 100);
    if (a > 0 && b > 0) segments[segments.length - 1].push({ date: bar.date, lower: a, upper: b });
  }
  return segments.filter((segment) => segment.length > 1).map((points) => ({ points, color: EXPLAIN_PRIMARY, label: "검색 범위 (양끝 포함)" }));
}

export function buildEventEvidence(chart: PublicStockChart | null | undefined, params: URLSearchParams, context: SearchEvidenceContext,
  resolveNumeric: (field: NumericField, date: string, value: number) => SearchChartEvidence | null): SearchChartEvidence[] {
  const result: SearchChartEvidence[] = [], history = context.history;
  const candles = chart?.candles || [];
  const byDate = new Map(candles.map((bar) => [candleDateKey(bar.date), bar]));
  const savedDate = history?.dates[history.dates.length - 1] || "";
  const publishedDate = context.currentHistory?.dates[context.currentHistory.dates.length - 1] || "";
  const currentHistory = publishedDate >= savedDate ? context.currentHistory || history : history;
  const now = currentHistory?.dates[currentHistory.dates.length - 1];
  for (const raw of [...new Set(params.getAll("event"))]) {
    const rule = parseEventRule(raw), id = `event:${raw}`;
    if (!rule) { result.push({ id, group: "events", label: "이벤트 조건 확인 필요", explanation: "지원하지 않거나 불완전한 이벤트 링크입니다.", overlay: null }); continue; }
    const label = eventRuleLabel(rule), help = eventRuleHelp(rule), evaluation = evaluateEventHistory(history, rule);
    const selected = evaluation.matches.find((match) => match.date === context.selectedDates?.[id]) ?? evaluation.matches[0];
    if (!selected) {
      result.push({ id, group: "events", label, help, explanation: evaluation.insufficient ? "확인된 이벤트 없음 · 일부 날짜 자료 부족" : "선택한 기간에 확인된 이벤트가 없습니다.", overlay: null });
      continue;
    }
    const distance = (value: number, right: number) => `${value > right ? "+" : ""}${((value - right) / right * 100).toFixed(2)}%`;
    const values = (value: number, right?: number) => eventValueLabel(rule, value) + (finite(right) ? ` / ${eventValueLabel(rule, right)}`
      + (rule.kind === "cross" && positive(right) ? ` · ${distance(value, right)}` : "") : "");
    const latest = currentHistory === history ? evaluation : evaluateEventHistory(currentHistory, rule);
    const current = selected.boundary !== undefined && latest.currentValue !== null && (rule.kind === "rebound" || rule.kind === "breakout")
      ? { ...latest, current: rule.kind === "rebound" ? latest.currentValue >= selected.boundary : latest.currentValue < selected.boundary } : latest;
    const observations = [
      { label: `직전 ${displayPatternDate(selected.previous.date)}`, value: values(selected.previous.value, selected.previous.right) },
      { label: `발생 ${displayPatternDate(selected.date)}`, value: values(selected.value, selected.right) },
      { label: `현재 ${displayPatternDate(now)}`, value: `${eventValueLabel(rule, current.currentValue)}${current.currentRight !== null ? ` / ${eventValueLabel(rule, current.currentRight)}` : ""} · ${eventCurrentLabel(rule, current)}` },
    ];
    let overlay: StockChartOverlay | null = null, details: string | undefined;
    if (rule.kind === "numeric") {
      const geometry = resolveNumeric(rule.field, selected.date, selected.value);
      overlay = geometry?.overlay ? { ...geometry.overlay, id, label } : null;
      details = geometry?.details || geometry?.explanation;
      if (geometry?.observations) observations.push(...geometry.observations);
      const eventBar = byDate.get(selected.date), recordedClose = history?.columns.current_price?.[history.dates.indexOf(selected.date)];
      if (overlay && (overlay.paths.length || overlay.marks.length || overlay.measurements?.length) && eventBar && positive(eventBar.close) && positive(recordedClose) && Math.abs(eventBar.close - recordedClose) < .011) {
        const dateLabel = displayPatternDate(selected.date), transition = `${rule.transition === "exit" ? "이탈" : "진입"} 확인`;
        const samePoint = (mark: StockChartOverlay["marks"][number]) => candleDateKey(mark.date) === selected.date && mark.price === eventBar.close;
        const existing = overlay.marks.filter(samePoint);
        const roles = [...new Set(existing.map(mark => mark.label.replace(`${dateLabel} `, "")))];
        const eventMark = { date: eventBar.date, price: eventBar.close, label: [dateLabel, ...roles, transition].join(" · "), color: existing[0]?.color || EXPLAIN_PRIMARY };
        overlay.marks = [...overlay.marks.filter(mark => !samePoint(mark)), eventMark];
        if (rule.operator === "between") overlay.bands = priceRangeBand(chart, rule.field, rule.value, rule.upper!, selected.date);
      }
    } else {
      const field = rule.kind === "cross" || rule.kind === "recross" ? rule.left : "current_price";
      const right = rule.kind === "cross" || rule.kind === "recross" ? rule.right : undefined;
      const points = [...selected.stages, selected.previous];
      const aligned = points.every((p) => {
        const bar = byDate.get(p.date), actual = readPrice(bar, field), other = right ? readPrice(bar, right) : null;
        return positive(actual) && Math.abs(actual - p.value) < .011 && (!right || positive(other) && finite(p.right) && Math.abs(other - p.right) < .011);
      });
      if (aligned) {
        // Highlight the observed event sequence, rather than an unrelated 60-bar trail.
        const startDate = points.reduce((first, point) => point.date < first ? point.date : first, selected.date);
        const bars = candles.filter((bar) => candleDateKey(bar.date) >= startDate && candleDateKey(bar.date) <= selected.date);
        const path = (key: string): StockChartOverlay["paths"][number] => ({ label: COMPARISON_FIELD_LABELS[key as keyof typeof COMPARISON_FIELD_LABELS], endLabel: key === "current_price" ? "당시 종가" : COMPARISON_FIELD_LABELS[key as keyof typeof COMPARISON_FIELD_LABELS], color: colors[key], lineKey: maKey(key),
          points: bars.flatMap((bar) => { const p = readPrice(bar, key); return positive(p) ? [{ date: bar.date, price: p }] : []; }) });
        overlay = { id, label, paths: [path(field), ...(right ? [path(right)] : [])],
          marks: selected.stages.map((p, index) => ({ date: byDate.get(p.date)!.date, price: p.value, label: `${displayPatternDate(p.date)} ${p.label}`, color: index === 0 ? EXPLAIN_ALT : EXPLAIN_PRIMARY })), measurements: [] };
        if (right) {
          overlay.measurements = selected.stages.map((p) => ({ from: { date: byDate.get(p.date)!.date, price: p.right! }, to: { date: byDate.get(p.date)!.date, price: p.value },
            label: `${COMPARISON_FIELD_LABELS[right]} 대비 ${p.value > p.right! ? "+" : ""}${((p.value - p.right!) / p.right! * 100).toFixed(2)}%`, color: colors[right], lineKey: maKey(right), labelAtMark: true }));
          details = `${COMPARISON_FIELD_LABELS[field as keyof typeof COMPARISON_FIELD_LABELS]} / ${COMPARISON_FIELD_LABELS[right]}의 종가 기준 비교입니다. 마커는 확인일 값이며 장중 교차 좌표가 아닙니다.`;
          if (rule.kind === "cross") {
            const leftName = field === "current_price" ? "종가" : COMPARISON_FIELD_LABELS[rule.left];
            const rightName = COMPARISON_FIELD_LABELS[right];
            overlay.paths = overlay.paths.map(({ endLabel: _endLabel, ...path }) => path);
            overlay.marks = selected.stages.map((p) => ({ date: byDate.get(p.date)!.date, price: p.value,
              label: p.date === selected.date ? `${leftName} ${rule.direction === "up" ? "↑" : "↓"} ${rightName}` : "",
              detailLabel: `${displayPatternDate(p.date)} ${p.label}\n${leftName} ${eventValueLabel(rule, p.value)} / ${rightName} ${eventValueLabel(rule, p.right!)}\n${rightName} 대비 ${distance(p.value, p.right!)}`,
              color: colors[field] }));
            overlay.measurements = overlay.measurements.map(measurement => ({ ...measurement, hoverOnly: true }));
            details = `${leftName}${field === "current_price" ? "가" : "이"} ${rightName} ${rule.direction === "up" ? "위로 올라온" : "아래로 내려온"} 날입니다. 일봉 종가로 확인하며 장중 통과 시각을 뜻하지 않습니다.`;
          }
        } else if (rule.kind === "rebound") {
          const [peak, low, rebound] = selected.stages;
          const drop = (peak.value - low.value) / peak.value * 100, gain = (rebound.value - low.value) / low.value * 100;
          overlay.measurements = [
            { from: { date: byDate.get(peak.date)!.date, price: peak.value }, to: { date: byDate.get(low.date)!.date, price: low.value }, label: `선행 하락 ${drop.toFixed(2)}%`, color: "#047857" },
            { from: { date: byDate.get(low.date)!.date, price: low.value }, to: { date: byDate.get(rebound.date)!.date, price: rebound.value }, label: `후속 반등 ${gain.toFixed(2)}%`, color: EXPLAIN_PRIMARY },
          ];
          details = `선행 고점 대비 하락 ${drop.toFixed(2)}% · 이후 저점 대비 반등 ${gain.toFixed(2)}%`;
        } else if (rule.kind === "breakout") {
          overlay.paths.push({ label: "돌파 당시 고정 상단", endLabel: "돌파 당시 고정 상단", color: "#a16207", boundary: true,
            points: [{ date: byDate.get(selected.stages[0].date)!.date, price: selected.boundary! }, { date: byDate.get(selected.date)!.date, price: selected.boundary! }] });
          overlay.measurements = selected.stages.map((p) => {
            const distance = (p.value - selected.boundary!) / selected.boundary! * 100;
            return { from: { date: byDate.get(p.date)!.date, price: selected.boundary! }, to: { date: byDate.get(p.date)!.date, price: p.value },
              label: `고정 상단 대비 ${distance > 0 ? "+" : ""}${distance.toFixed(2)}%`, color: "#a16207", labelAtMark: true };
          });
          details = `돌파 직전 ${rule.period}일 박스 상단 ${eventValueLabel(rule, selected.boundary!)}을 고정한 기준입니다.`;
        }
      } else details = "검색 이력과 일치하는 해당 날짜의 일봉이 없어 가격 좌표를 그리지 않습니다. 관측된 수치는 아래에 유지합니다.";
      const contains = (point: { date: string; value: number; right?: number }) => selected.stages.some(stage =>
        stage.date === point.date && stage.value === point.value && (point.right === undefined || stage.right === point.right));
      const timeline = selected.stages.map(p => ({ date: p.date,
        label: `${p.date === selected.date ? "발생 · " : ""}${p.label}${p.date === selected.previous.date && !p.label.includes("직전") ? " · 직전" : ""} ${displayPatternDate(p.date)}`,
        value: values(p.value, p.right) }));
      if (!contains(selected.previous)) timeline.push({ ...observations[0], date: selected.previous.date });
      if (!contains(selected)) timeline.push({ ...observations[1], date: selected.date });
      // Current state remains separate even when its date/value equals the event.
      observations.splice(0, 2, ...timeline.sort((a, b) => a.date.localeCompare(b.date)).map(({ label, value }) => ({ label, value })));
    }
    result.push({ id, group: "events", label, help, observations, selectedDate: selected.date, matchedDates: evaluation.matches,
      explanation: `${displayPatternDate(selected.date)} 발생${evaluation.insufficient ? " · 일부 날짜 자료 부족" : ""}`, details, overlay });
  }
  return result;
}
