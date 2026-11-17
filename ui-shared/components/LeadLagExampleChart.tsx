import { useId, useMemo } from "react";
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
  const arrowId = useId().replace(/:/g, "");
  const correlation = correlationForRow(row);
  const example = useMemo(() => correlation !== null
    ? buildLeadLagExample(row.lead_lag_days!, correlation) : null, [row.lead_lag_days, correlation]);
  if (!example) return <p className="lead-lag-chart-state">{correlation === null ? "R" : "시차"} 자료가 없어 예시를 표시할 수 없습니다.</p>;
  const leaderName = row.leader_name || row.leader_code;
  const left = 82, right = 764, top = 66, bottom = 196;
  const last = example ? example.leader.length - 1 + example.lag : 1;
  const amplitude = example ? Math.max(...example.leader.map(Math.abs), ...example.follower.map(Math.abs), 1) * 1.15 : 1;
  const x = (position: number) => left + position / last * (right - left);
  const y = (value: number) => (top + bottom) / 2 - value / amplitude * (bottom - top) / 2;
  const points = (values: number[], shift: number) => values.map((value, index) => `${x(index + shift)},${y(value)}`).join(" ");
  const anchors = [1, 10, 18];
  return <figure className="lead-lag-example">
      <svg className="lead-lag-example-plot" viewBox="0 0 780 250" role="img" aria-label={`선행 ${leaderName}, 후행 ${row.name}, ${example.lag}거래일 간격과 R ${correlation!.toFixed(2)}의 예시`}>
        <defs><marker id={arrowId} viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0 L10 5 L0 10" fill="#7b8797" /></marker></defs>
        <line x1={left} x2={right} y1={y(0)} y2={y(0)} className="lead-lag-example-zero" />
        <path d={`M${left},${top} V${bottom} H${right}`} className="lead-lag-example-axis" />
        <text x={left} y={top - 14}>하루 움직임</text>
        <text x={left - 12} y={top + 7} textAnchor="end">+</text>
        <text x={left - 12} y={y(0) + 5} textAnchor="end">0</text>
        <text x={left - 12} y={bottom} textAnchor="end">−</text>
        {Array.from({ length: last + 1 }, (_, index) => <line key={index} x1={x(index)} x2={x(index)} y1={bottom} y2={bottom + 5} className="lead-lag-example-axis" />)}
        <polyline points={points(example.leader, 0)} className="lead-lag-example-line is-leader" />
        <polyline points={points(example.follower, example.lag)} className="lead-lag-example-line is-follower" />
        {anchors.map((anchor, index) => {
          const startY = y(example.leader[anchor]);
          const endY = y(example.follower[anchor]);
          const arch = Math.min(startY, endY) - 38;
          return <g key={anchor}>
            <path d={`M${x(anchor)},${startY - 6} C${x(anchor)},${arch} ${x(anchor + example.lag)},${arch} ${x(anchor + example.lag)},${endY - 8}`} className="lead-lag-example-follow" markerEnd={`url(#${arrowId})`} />
            {index === 0 && <text x={x(anchor + example.lag / 2)} y={arch - 7} textAnchor="middle" className="lead-lag-example-gap-label">{example.lag}거래일 뒤</text>}
            <circle cx={x(anchor)} cy={startY} r="3.5" className="lead-lag-example-point is-leader" />
            <circle cx={x(anchor + example.lag)} cy={endY} r="3.5" className="lead-lag-example-point is-follower" />
          </g>;
        })}
        {[0, Math.floor(last / 2), last].map(index => <text key={index} x={x(index)} y="221" textAnchor={index === 0 ? "start" : index === last ? "end" : "middle"}>{index + 1}일차</text>)}
        <text x={(left + right) / 2} y="246" textAnchor="middle">날짜</text>
      </svg>
    </figure>;
}
