import type { PublicStockIndustryPerformance, PublicStockIndustryPerformancePeriod } from "../types/publicStocks";
import { formatNumber } from "../utils/formatters";
import { formatPublicIndustryLabel } from "../utils/publicLabels";

function numberValue(value: unknown) {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function signedPercent(value: number | null | undefined) {
  const numeric = numberValue(value);
  if (numeric === null) return "미관측";
  return `${numeric > 0 ? "+" : ""}${formatNumber(numeric, 2)}%`;
}

function tone(value: number | null | undefined) {
  const numeric = numberValue(value);
  if (numeric === null || numeric === 0) return "is-flat";
  return numeric > 0 ? "is-positive" : "is-negative";
}

function displayDate(value: string | null | undefined) {
  if (!value) return "기준일 미관측";
  if (/^\d{8}$/.test(value)) return `${value.slice(0, 4)}.${value.slice(4, 6)}.${value.slice(6, 8)}`;
  return value;
}

function pathFor(
  periods: PublicStockIndustryPerformancePeriod[],
  field: "stock_return_pct" | "industry_return_pct",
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

export function StockIndustryPerformance({
  performance,
}: {
  performance: PublicStockIndustryPerformance | null | undefined;
}) {
  if (!performance) return null;

  const periods = performance.periods;
  const values = periods.flatMap((period) => [period.stock_return_pct, period.industry_return_pct]
    .map(numberValue)
    .filter((value): value is number => value !== null));
  const maxAbs = Math.max(5, ...values.map((value) => Math.abs(value)));
  const xAt = (index: number) => periods.length <= 1 ? 50 : 20 + index * (240 / (periods.length - 1));
  const yAt = (value: number) => 48 - (value / maxAbs) * 31;
  const industryLabel = formatPublicIndustryLabel(performance.industry_label || performance.group_key);
  const href = `/longterm/${encodeURIComponent(performance.group_key)}`;

  return (
    <section className="stock-full-chart-section stock-full-chart-section-industry" aria-label="산업군 수익률 비교">
      <div className="stock-full-chart-section-head">
        <div>
          <span>INDUSTRY PERFORMANCE</span>
          <h2>{industryLabel}</h2>
        </div>
        <a className="stock-full-chart-industry-link" href={href}>산업군 전체 보기</a>
      </div>

      <div className="stock-full-chart-industry-meta">
        <span>{numberValue(performance.candidate_count) === null ? "산업군 종목 수 미관측" : `${formatNumber(performance.candidate_count, 0)}개 종목 평균`}</span>
        <span>{displayDate(performance.as_of)}</span>
      </div>

      <div className="stock-full-chart-industry-visual">
        <div className="stock-full-chart-industry-legend" aria-label="수익률 그래프 범례">
          <span><i className="is-stock" />종목 절대 수익률</span>
          <span><i className="is-industry" />산업군 평균</span>
        </div>
        <svg viewBox="0 0 280 84" role="img" aria-label={`${industryLabel} 산업군과 종목의 기간별 가격 수익률`}>
          <line className="stock-full-chart-industry-zero" x1="14" y1="48" x2="266" y2="48" />
          <path className="stock-full-chart-industry-stock-line" d={pathFor(periods, "stock_return_pct", xAt, yAt)} />
          <path className="stock-full-chart-industry-industry-line" d={pathFor(periods, "industry_return_pct", xAt, yAt)} />
          {periods.map((period, index) => {
            const x = xAt(index);
            const stock = numberValue(period.stock_return_pct);
            const industry = numberValue(period.industry_return_pct);
            return (
              <g key={period.key}>
                {stock !== null ? <circle className="stock-full-chart-industry-stock-dot" cx={x} cy={yAt(stock)} r="2.8" /> : null}
                {industry !== null ? <circle className="stock-full-chart-industry-industry-dot" cx={x} cy={yAt(industry)} r="3" /> : null}
                <text className="stock-full-chart-industry-axis-label" x={x} y="76" textAnchor="middle">{period.label}</text>
              </g>
            );
          })}
        </svg>
      </div>

      <div className="stock-full-chart-industry-table" role="table" aria-label="기간별 산업군 수익률 비교">
        <div className="stock-full-chart-industry-row is-head" role="row">
          <span role="columnheader">기간</span>
          <span role="columnheader">종목</span>
          <span role="columnheader">산업군</span>
          <span role="columnheader">대비</span>
        </div>
        {periods.map((period) => (
          <div className="stock-full-chart-industry-row" role="row" key={period.key}>
            <strong role="rowheader">{period.label}</strong>
            <span className={tone(period.stock_return_pct)} role="cell">{signedPercent(period.stock_return_pct)}</span>
            <span className={tone(period.industry_return_pct)} role="cell">{signedPercent(period.industry_return_pct)}</span>
            <span className={tone(period.excess_return_pct)} role="cell">{signedPercent(period.excess_return_pct)}</span>
          </div>
        ))}
      </div>

      <p className="stock-full-chart-footnote">종목 절대 수익률은 배당 제외 가격 기준입니다. 산업군 대비 수익률은 같은 기간 종목 절대 수익률 − 산업군 평균 수익률입니다.</p>
    </section>
  );
}
