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

function pathFor(periods: PublicStockIndustryPerformancePeriod[], field: keyof PublicStockIndustryPerformancePeriod, xAt: (index: number) => number, yAt: (value: number) => number) {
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

function CompactPerformanceRows({ periods }: { periods: PublicStockIndustryPerformancePeriod[] }) {
  return (
    <div className="stock-detail-industry-compact-list" role="table" aria-label="기간별 산업군 수익률 비교">
      <div className="stock-detail-industry-compact-row is-head" role="row">
        <span role="columnheader">기간</span>
        <span role="columnheader">종목</span>
        <span role="columnheader">산업군</span>
        <span role="columnheader">대비</span>
      </div>
      {periods.map((period) => (
        <div className="stock-detail-industry-compact-row" role="row" key={period.key}>
          <strong role="rowheader">{period.label}</strong>
          <span className={tone(period.stock_return_pct)} role="cell">{signedPercent(period.stock_return_pct)}</span>
          <span className={tone(period.industry_return_pct)} role="cell">{signedPercent(period.industry_return_pct)}</span>
          <span className={tone(period.excess_return_pct)} role="cell">{signedPercent(period.excess_return_pct)}</span>
        </div>
      ))}
    </div>
  );
}

function PerformanceRows({ periods, compact = false }: { periods: PublicStockIndustryPerformancePeriod[]; compact?: boolean }) {
  if (compact) return <CompactPerformanceRows periods={periods} />;
  const rows = [
    { key: "stock_return_pct" as const, label: "종목 절대 수익률", description: "가격 기준" },
    { key: "industry_return_pct" as const, label: "산업군 평균 수익률", description: "동일 산업군 평균" },
    { key: "excess_return_pct" as const, label: "산업군 대비 수익률", description: "종목 − 산업군" },
  ];
  return (
    <div className="stock-detail-industry-table-shell">
      <table className="stock-detail-industry-table">
        <thead>
          <tr>
            <th scope="col">기준</th>
            {periods.map((period) => <th scope="col" key={period.key}>{period.label}</th>)}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.key}>
              <th scope="row">
                <span>{row.label}</span>
                <small>{row.description}</small>
              </th>
              {periods.map((period) => {
                const value = period[row.key];
                return <td key={`${row.key}-${period.key}`} className={tone(value)}>{signedPercent(value)}</td>;
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function StockIndustryPerformance({
  performance,
  compact = false,
}: {
  performance: PublicStockIndustryPerformance | null | undefined;
  compact?: boolean;
}) {
  if (!performance) return null;
  const periods = performance.periods;
  const values = periods.flatMap((period) => [period.stock_return_pct, period.industry_return_pct].map(numberValue).filter((value): value is number => value !== null));
  if (!values.length) return null;
  const maxAbs = Math.max(5, ...values.map((value) => Math.abs(value)));
  const xAt = (index: number) => periods.length <= 1 ? 50 : 22 + index * (476 / (periods.length - 1));
  const yAt = (value: number) => 68 - (value / maxAbs) * 42;
  const href = `/longterm/${encodeURIComponent(performance.group_key)}`;

  return (
    <section className={`stock-detail-industry-performance${compact ? " is-compact" : ""}`} aria-label="산업군 수익률 비교">
      <header className="stock-detail-industry-head">
        <div>
          <span>INDUSTRY PERFORMANCE</span>
          <h2>{formatPublicIndustryLabel(performance.industry_label || performance.group_key)}</h2>
          <p>{performance.candidate_count ? `${formatNumber(performance.candidate_count, 0)}개 종목 평균과 비교` : "동일 산업군 평균과 비교"}</p>
        </div>
        <a href={href}>산업군 전체 보기</a>
      </header>
      <div className="stock-detail-industry-visual">
        <div className="stock-detail-industry-legend" aria-label="수익률 그래프 범례">
          <span><i className="is-stock" />종목</span>
          <span><i className="is-industry" />산업군 평균</span>
        </div>
        <svg viewBox="0 0 520 112" role="img" aria-label={`${formatPublicIndustryLabel(performance.industry_label || performance.group_key)} 산업군과 종목의 기간별 가격 수익률`}>
          <line className="stock-detail-industry-zero" x1="18" y1="68" x2="502" y2="68" />
          <path className="stock-detail-industry-stock-line" d={pathFor(periods, "stock_return_pct", xAt, yAt)} />
          <path className="stock-detail-industry-industry-line" d={pathFor(periods, "industry_return_pct", xAt, yAt)} />
          {periods.map((period, index) => {
            const x = xAt(index);
            const stock = numberValue(period.stock_return_pct);
            const industry = numberValue(period.industry_return_pct);
            return (
              <g key={period.key}>
                {stock !== null ? <circle className="stock-detail-industry-stock-dot" cx={x} cy={yAt(stock)} r="3.5" /> : null}
                {industry !== null ? <circle className="stock-detail-industry-industry-dot" cx={x} cy={yAt(industry)} r="4" /> : null}
                <text className="stock-detail-industry-axis-label" x={x} y="100" textAnchor="middle">{period.label}</text>
              </g>
            );
          })}
        </svg>
      </div>
      <PerformanceRows periods={periods} compact={compact} />
      <p className="stock-detail-industry-note">절대 수익률은 가격 기준 누적 수익률이며 배당은 포함하지 않습니다. 산업군 대비 수익률은 같은 기간 종목 수익률에서 산업군 평균을 뺀 값입니다.</p>
    </section>
  );
}
