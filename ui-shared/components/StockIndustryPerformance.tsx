import type { CSSProperties } from "react";
import type { PublicStockIndustryPerformance, PublicStockIndustryPerformancePeriod } from "../types/publicStocks";
import { formatNumber } from "../utils/formatters";
import { formatPublicIndustryLabel } from "../utils/publicLabels";
import { PUBLIC_METRIC_HELP } from "../utils/publicMetricHelp";
import { ResizableGridHeader, useResizableTableColumns, type ResizableColumnSpec } from "./ResizableTableHeader";

const INDUSTRY_TABLE_COLUMNS: ResizableColumnSpec[] = [
  { key: "period", initialWidth: 64, minWidth: 64, maxWidth: 120 },
  { key: "stock", initialWidth: 64, minWidth: 58, maxWidth: 200 },
  { key: "industry", initialWidth: 80, minWidth: 68, maxWidth: 200 },
  { key: "market", initialWidth: 64, minWidth: 58, maxWidth: 200 },
  { key: "excess", initialWidth: 64, minWidth: 58, maxWidth: 200 },
];

const INDUSTRY_TABLE_HELP: Record<string, string> = {
  period: "수익률을 비교한 기간입니다. 예: 3M은 약 3개월 전 종가와 기준일 종가를 비교합니다.",
  stock: "종목 수익률 = (기준일 종가 - 기간 시작 종가) ÷ 기간 시작 종가 × 100. 예: 10,000원에서 11,000원이면 +10%입니다.",
  industry: PUBLIC_METRIC_HELP.industryBaseline,
  excess: "산업군 대비 = 종목 수익률 - 산업군 평균. 예: 종목 +10%, 산업군 +4%면 대비는 +6%p(퍼센트포인트)입니다.",
  market: "장기 연구 대상 전체 후보의 해당 기간 평균입니다. KOSPI·KOSDAQ 지수 수익률은 아닙니다.",
};

function numberValue(value: unknown) {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function signedPercent(value: number | null | undefined, suffix = "%") {
  const numeric = numberValue(value);
  if (numeric === null) return "미관측";
  const text = numeric !== 0 && Math.abs(numeric) < 0.1 ? `${numeric < 0 ? "−" : ""}<0.1` : formatNumber(numeric, 1);
  return `${numeric > 0 ? "+" : ""}${text}${suffix}`;
}

function tone(value: number | null | undefined) {
  const numeric = numberValue(value);
  if (numeric === null || numeric === 0) return "is-flat";
  return numeric > 0 ? "is-positive" : "is-negative";
}

function normalizeIndustryKey(value: string | null | undefined) {
  return String(value || "").trim().replace(/[\s-]+/g, "_").toLowerCase();
}

function isUnclassifiedIndustry(performance: PublicStockIndustryPerformance) {
  const candidates = [
    performance.group_key,
    performance.industry_label,
    formatPublicIndustryLabel(performance.industry_label || performance.group_key),
  ].map(normalizeIndustryKey);
  return candidates.some((value) =>
    !value ||
    value === "other" ||
    value === "none" ||
    value === "ungrouped" ||
    value === "기타_미분류" ||
    /^unclassified_\d{6}$/.test(value),
  );
}

function pathFor(
  periods: PublicStockIndustryPerformancePeriod[],
  field: "stock_return_pct" | "industry_return_pct" | "market_return_pct",
  xAt: (index: number) => number,
  yAt: (value: number) => number,
) {
  const segments: string[] = [];
  let segment: string[] = [];
  periods.forEach((period, index) => {
    const value = numberValue(period[field]);
    if (value === null) {
      if (segment.length) segments.push(segment.join(" "));
      segment = [];
      return;
    }
    segment.push(`${segment.length ? "L" : "M"}${xAt(index)} ${yAt(value)}`);
  });
  if (segment.length) segments.push(segment.join(" "));
  return segments.join(" ");
}

/** Display the same observations against one common reference; missing values stay missing. */
export function industryComparisonValues(
  period: Pick<PublicStockIndustryPerformancePeriod, "stock_return_pct" | "industry_return_pct" | "market_return_pct" | "excess_return_pct">,
  mode: "absolute" | "relative",
  reference: "industry" | "baseline" = "industry",
  industryExcess?: number | null,
): Array<number | null> {
  const values = [period.stock_return_pct, period.industry_return_pct, period.market_return_pct].map(numberValue);
  if (mode === "absolute") return values;
  const referenceIndex = reference === "industry" ? 1 : 2;
  const base = values[referenceIndex];
  return values.map((value, index) => {
    if (value === null || base === null) return null;
    if (index === referenceIndex) return 0;
    if (reference === "industry" && index === 0 && period.excess_return_pct !== undefined) return numberValue(period.excess_return_pct);
    if (reference === "baseline" && index === 1) return numberValue(industryExcess) ?? value - base;
    return value - base;
  });
}

/** Both modes retain the same three series, as on the industry page. */
export function industryReturnLabels(_mode: "absolute" | "relative") {
  return ["종목", "산업 평균", "전체 후보 평균"];
}

/**
 * Absolute: stock, industry and candidate-average returns (%).
 * Relative: every series minus the same industry reference (%p), including the zero industry line.
 */
export function industryReturnValues(period: PublicStockIndustryPerformancePeriod, mode: "absolute" | "relative") {
  return industryComparisonValues(period, mode);
}

/** The chart and adjacent table share the same period values and units. */
export function StockIndustryReturnChart({ periods, mode }: { periods: PublicStockIndustryPerformancePeriod[]; mode: "absolute" | "relative" }) {
  const rows = periods.map(period => {
    const [stock, industry, market] = industryReturnValues(period, mode);
    return { ...period, stock_return_pct: stock, industry_return_pct: industry, market_return_pct: market ?? null };
  });
  const values = rows.flatMap(row => [row.stock_return_pct, row.industry_return_pct, row.market_return_pct]).filter((n): n is number => n !== null);
  if (!values.length) return <p className="stock-info-meta">그래프 자료가 없습니다.</p>;
  const lower = Math.min(0, ...values), upper = Math.max(0, ...values);
  const roughStep = (upper - lower || 2) / 4;
  const magnitude = 10 ** Math.floor(Math.log10(roughStep));
  const step = ([1, 2, 2.5, 5, 10].find(multiplier => multiplier * magnitude >= roughStep) || 10) * magnitude;
  const low = Math.floor(lower / step) * step - (lower === upper ? step : 0);
  const high = Math.ceil(upper / step) * step + (lower === upper ? step : 0);
  const ticks = Array.from({ length: Math.round((high - low) / step) + 1 }, (_, index) => low + index * step);
  const span = high - low;
  const xAt = (index: number) => rows.length <= 1 ? 188 : 64 + index * (242 / (rows.length - 1));
  const yAt = (value: number) => 108 - (value - low) / span * 86;
  const unit = mode === "relative" ? "%p" : "%";
  const fields = ["stock_return_pct", "industry_return_pct", "market_return_pct"] as const;
  const tones = ["stock", "industry", "market"] as const;
  const series = industryReturnLabels(mode).map((label, index) => ({ field: fields[index], label, tone: tones[index] }));
  return <figure className="stock-info-return-chart">
    <figcaption>{series.map(item => <span key={item.field}><i className={`is-${item.tone}`} />{item.label}</span>)}</figcaption>
    <svg viewBox="0 0 320 136" role="img" aria-label={`기간별 ${mode === "relative" ? "산업 대비, 산업 평균 기준 0" : "등락률"} 그래프 (${unit})`}>
      {ticks.map(value => <g key={value}>
        <line className={Math.abs(value) < step / 100 ? "return-zero" : "return-grid"} x1="64" x2="310" y1={yAt(value)} y2={yAt(value)} />
        <text x="58" y={yAt(value) + 3} textAnchor="end">{Number(value.toFixed(Math.max(0, -Math.floor(Math.log10(step)) + 1)))}{unit}</text>
      </g>)}
      {series.map(item => <g key={item.field} className={`is-${item.tone}`}>
        <path d={pathFor(rows, item.field, xAt, yAt)} />
        {rows.map((period, index) => period[item.field] === null ? null : <circle key={period.key} cx={xAt(index)} cy={yAt(period[item.field]!)} r="2.5"><title>{period.label} · {item.label} {signedPercent(period[item.field], unit)}</title></circle>)}
      </g>)}
      {rows.map((period, index) => <text key={period.key} x={xAt(index)} y="129" textAnchor="middle">{period.label}</text>)}
    </svg>
  </figure>;
}

export function StockIndustryPerformance({
  performance,
}: {
  performance: PublicStockIndustryPerformance | null | undefined;
}) {
  const resizable = useResizableTableColumns(INDUSTRY_TABLE_COLUMNS);
  if (!performance) return null;

  const periods = performance.periods;
  const values = periods.flatMap((period) => [period.stock_return_pct, period.industry_return_pct, period.market_return_pct]
    .map(numberValue)
    .filter((value): value is number => value !== null));
  const maxAbs = Math.max(5, ...values.map((value) => Math.abs(value)));
  const xAt = (index: number) => periods.length <= 1 ? 140 : 20 + index * (240 / (periods.length - 1));
  // Reserve a separate axis strip below every possible return, including the
  // most negative series. The old -maxAbs point shared the label baseline.
  const yAt = (value: number) => 43 - (value / maxAbs) * 27;
  const industryLabel = formatPublicIndustryLabel(performance.industry_label || performance.group_key);
  const href = `/longterm/${encodeURIComponent(performance.group_key.trim().replace(/[\s\/-]+/g, "_").toLowerCase())}`;
  const unclassifiedIndustry = isUnclassifiedIndustry(performance);
  const tableStyle = {
    "--stock-industry-period-width": `${resizable.widthFor("period")}px`,
    "--stock-industry-stock-width": `${resizable.widthFor("stock")}px`,
    "--stock-industry-industry-width": `${resizable.widthFor("industry")}px`,
    "--stock-industry-market-width": `${resizable.widthFor("market")}px`,
    "--stock-industry-excess-width": `${resizable.widthFor("excess")}px`,
    "--stock-industry-grid-width": `${INDUSTRY_TABLE_COLUMNS.reduce((sum, column) => sum + resizable.widthFor(column.key), 0)}px`,
  } as CSSProperties;
  const renderHeader = (key: string, label: string) => {
    return <ResizableGridHeader
      columnKey={key}
      label={label}
      help={INDUSTRY_TABLE_HELP[key]}
      showHelpIndicator={key !== "period"}
      onResizeStart={(event) => resizable.startResize(key, event)}
      onResizeKeyDown={(event) => resizable.handleResizeKeyDown(key, event)}
      onResetWidth={() => resizable.resetWidth(key)}
    />;
  };

  return (
    <section className="stock-full-chart-section stock-full-chart-section-industry" aria-label="산업군 수익률 비교">
      <div className="stock-full-chart-section-head">
        <div>
          <span>INDUSTRY PERFORMANCE</span>
          <h2>{industryLabel}</h2>
          <small>{performance.candidate_count ?? "—"}종목{performance.sub_industry_label ? ` · 세부 업종 ${performance.sub_industry_label}` : ""}</small>
        </div>
        {unclassifiedIndustry ? null : <a className="stock-full-chart-industry-link" href={href}>산업군 전체 보기</a>}
      </div>

      {unclassifiedIndustry ? (
        <p className="stock-full-chart-industry-unclassified-note">
          산업군 분류가 확정되지 않은 종목은 산업군 수익률 비교 차트를 생략합니다.
        </p>
      ) : (
        <>
      <div className="stock-full-chart-industry-visual">
        <div className="stock-full-chart-industry-legend" aria-label="수익률 그래프 범례">
          <span><i className="is-stock" />종목 절대 수익률</span>
          <span><i className="is-industry" />산업군 평균</span>
          <span><i className="is-market" />전체 후보 평균</span>
        </div>
        <svg viewBox="0 0 280 104" role="img" aria-label={`${industryLabel} 산업군, 전체 후보 평균과 종목의 기간별 가격 수익률`}>
          <line className="stock-full-chart-industry-zero" x1="14" y1={yAt(0)} x2="266" y2={yAt(0)} />
          <path className="stock-full-chart-industry-market-line" d={pathFor(periods, "market_return_pct", xAt, yAt)} />
          <path className="stock-full-chart-industry-stock-line" d={pathFor(periods, "stock_return_pct", xAt, yAt)} />
          <path className="stock-full-chart-industry-industry-line" d={pathFor(periods, "industry_return_pct", xAt, yAt)} />
          {periods.map((period, index) => {
            const x = xAt(index);
            const stock = numberValue(period.stock_return_pct);
            const industry = numberValue(period.industry_return_pct);
            const market = numberValue(period.market_return_pct);
            return (
              <g key={period.key}>
                {market !== null ? <circle className="stock-full-chart-industry-market-dot" cx={x} cy={yAt(market)} r="2.6" /> : null}
                {stock !== null ? <circle className="stock-full-chart-industry-stock-dot" cx={x} cy={yAt(stock)} r="2.8" /> : null}
                {industry !== null ? <circle className="stock-full-chart-industry-industry-dot" cx={x} cy={yAt(industry)} r="3" /> : null}
                <text className="stock-full-chart-industry-axis-label" x={x} y="94" textAnchor="middle">{period.label}</text>
              </g>
            );
          })}
        </svg>
      </div>

      <div className="stock-full-chart-industry-table is-resizable-grid" role="table" aria-label="기간별 산업군 수익률 비교" style={tableStyle}>
        <div className="stock-full-chart-industry-row is-head" role="row">
          {renderHeader("period", "기간")}
          {renderHeader("stock", "종목")}
          {renderHeader("industry", "산업군")}
          {renderHeader("market", "전체 후보")}
          {renderHeader("excess", "대비")}
        </div>
        {periods.map((period) => (
          <div className="stock-full-chart-industry-row" role="row" key={period.key}>
            <strong role="rowheader">{period.label}</strong>
            <span className={tone(period.stock_return_pct)} role="cell">{signedPercent(period.stock_return_pct)}</span>
            <span className={tone(period.industry_return_pct)} role="cell">{signedPercent(period.industry_return_pct)}</span>
            <span className={tone(period.market_return_pct)} role="cell">{signedPercent(period.market_return_pct)}</span>
            <span className={`${tone(period.excess_return_pct)} industry-excess-value`} role="cell" title={signedPercent(period.excess_return_pct, "%p")}>
              <span>{signedPercent(period.excess_return_pct, "")}</span>{numberValue(period.excess_return_pct) !== null ? <span>%p</span> : null}
            </span>
          </div>
        ))}
      </div>
        </>
      )}
    </section>
  );
}
