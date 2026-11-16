import { useMemo, useState } from "react";
import type { PublicSignalRow } from "../types/publicSignals";
import { buildLeadLagExample } from "./leadLagExample";

export function correlationForRow(row: PublicSignalRow): number | null {
  const value = row.lead_lag_correlation;
  if (!row.leader_code || row.leader_code === row.code || row.lead_lag_status === "leader") return null;
  return typeof value === "number" && Number.isFinite(value) && value >= -1 && value <= 1 ? value : null;
}

export function hasLeadLagExample(row: PublicSignalRow): boolean {
  return correlationForRow(row) !== null && Number.isInteger(row.lead_lag_days)
    && row.lead_lag_days! >= 1 && row.lead_lag_days! <= 5;
}

export function LeadLagExampleChart({ row }: { row: PublicSignalRow }) {
  const [open, setOpen] = useState(false);
  const correlation = correlationForRow(row);
  const example = useMemo(() => open && correlation !== null
    ? buildLeadLagExample(row.lead_lag_days!, correlation) : null, [open, row.lead_lag_days, correlation]);
  if (!hasLeadLagExample(row)) return null;
  const leaderName = row.leader_name || row.leader_code;
  const left = 82, right = 764, top = 66, bottom = 196;
  const last = example ? example.leader.length - 1 + example.lag : 1;
  const amplitude = example ? Math.max(...example.leader.map(Math.abs), ...example.follower.map(Math.abs), 1) * 1.15 : 1;
  const x = (position: number) => left + position / last * (right - left);
  const y = (value: number) => (top + bottom) / 2 - value / amplitude * (bottom - top) / 2;
  const points = (values: number[], shift: number) => values.map((value, index) => `${x(index + shift)},${y(value)}`).join(" ");
  const anchor = example ? example.leader.slice(2, 12).reduce((best, value, index, all) =>
    Math.abs(value) > Math.abs(all[best]) ? index : best, 0) + 2 : 0;
  return <details className="lead-lag-example" onToggle={event => setOpen(event.currentTarget.open)}>
    <summary>예시 이미지 보기</summary>
    {example && <figure>
      <div className="lead-lag-example-legend"><span className="is-leader">선행 {leaderName}</span><span className="is-follower">후행 {row.name}</span></div>
      <svg className="lead-lag-example-plot" viewBox="0 0 780 250" role="img" aria-label={`선행 ${leaderName}, 후행 ${row.name}, ${example.lag}거래일 간격과 R ${correlation!.toFixed(2)}의 예시`}>
        <line x1={left} x2={right} y1={y(0)} y2={y(0)} className="lead-lag-example-zero" />
        <path d={`M${left},${top} V${bottom} H${right}`} className="lead-lag-example-axis" />
        <text x={left} y={top - 14}>하루 움직임</text>
        <text x={left - 12} y={top + 7} textAnchor="end">+</text>
        <text x={left - 12} y={y(0) + 5} textAnchor="end">0</text>
        <text x={left - 12} y={bottom} textAnchor="end">−</text>
        {Array.from({ length: last + 1 }, (_, index) => <line key={index} x1={x(index)} x2={x(index)} y1={bottom} y2={bottom + 5} className="lead-lag-example-axis" />)}
        <polyline points={points(example.leader, 0)} className="lead-lag-example-line is-leader" />
        <polyline points={points(example.follower, example.lag)} className="lead-lag-example-line is-follower" />
        <line x1={x(anchor)} x2={x(anchor)} y1="39" y2={y(example.leader[anchor])} className="lead-lag-example-guide" />
        <line x1={x(anchor + example.lag)} x2={x(anchor + example.lag)} y1="39" y2={y(example.follower[anchor])} className="lead-lag-example-guide" />
        <path d={`M${x(anchor) + 5},35 L${x(anchor)},39 L${x(anchor) + 5},43 M${x(anchor)},39 H${x(anchor + example.lag)} M${x(anchor + example.lag) - 5},35 L${x(anchor + example.lag)},39 L${x(anchor + example.lag) - 5},43`} className="lead-lag-example-gap" />
        <text x={x(anchor + example.lag / 2)} y="27" textAnchor="middle" className="lead-lag-example-gap-label">{example.lag}거래일</text>
        <circle cx={x(anchor)} cy={y(example.leader[anchor])} r="3" className="lead-lag-example-point is-leader" />
        <circle cx={x(anchor + example.lag)} cy={y(example.follower[anchor])} r="3" className="lead-lag-example-point is-follower" />
        {[0, Math.floor(last / 2), last].map(index => <text key={index} x={x(index)} y="221" textAnchor={index === 0 ? "start" : index === last ? "end" : "middle"}>{index + 1}일차</text>)}
        <text x={(left + right) / 2} y="246" textAnchor="middle">날짜</text>
      </svg>
    </figure>}
  </details>;
}
