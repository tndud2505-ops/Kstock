import type { ReactNode } from "react";

export type DetailValue = { label: string; value: ReactNode; wide?: boolean; text?: boolean; tone?: string };

/** Shared reading rhythm for all three stock-detail panels. */
export function DetailValues({ items }: { items: DetailValue[] }) {
  return <dl className="stock-info-pairs">{items.map((item, index) => <div key={`${item.label}:${index}`} className={item.wide ? "is-wide" : undefined}>
    <dt>{item.label}</dt><dd className={[item.text ? "is-text" : "", item.tone || ""].join(" ").trim() || undefined}>{item.value}</dd>
  </div>)}</dl>;
}

export function DetailDisclosure({ title, children }: { title: string; children: ReactNode }) {
  return <details className="stock-info-details detail-panel-disclosure"><summary aria-label={`${title} 자세히`} title={`${title} 자세히`} />
    <div className="stock-info-detail-content">{children}</div>
  </details>;
}

export type DetailComparison = { label: string; value: string; criterion: string };
export function DetailComparisons({ rows, title }: { rows: DetailComparison[]; title: string }) {
  if (!rows.length) return null;
  return <table className="detail-panel-comparisons" aria-label={`${title} 관측값과 기준`}>
    <thead><tr><th scope="col">항목</th><th scope="col">관측값</th><th scope="col">기준</th></tr></thead>
    <tbody>{rows.map((row, index) => <tr key={`${row.label}:${index}`}><th scope="row">{row.label}</th><td>{row.value}</td><td>{row.criterion}</td></tr>)}</tbody>
  </table>;
}
