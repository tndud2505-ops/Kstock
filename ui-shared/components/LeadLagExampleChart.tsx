import { useId, useMemo, useState } from "react";
import type { PublicSignalRow } from "../types/publicSignals";
import { buildLeadLagStateExample, selectLeadLagFollowEvents, type LeadLagExampleState } from "./leadLagExample";

export const leadLagExampleLabels: Record<LeadLagExampleState, string> = {
  leader: "선행주", waiting: "후행 대기", reaction_start: "후행 반응 시작",
  caught_up: "후행 반응 완료", relationship_unconfirmed: "관계 미확인",
  relationship_departed: "관계 이탈", insufficient_sample: "표본 부족",
};

export function exampleStateFor(row: PublicSignalRow, perspective: "leader" | "follower" = "follower"): LeadLagExampleState {
  if (perspective === "leader" || row.lead_lag_status === "leader" || row.leader_code === row.code) return "leader";
  const state = row.lead_lag_status;
  return state && state in leadLagExampleLabels ? state as LeadLagExampleState : "relationship_unconfirmed";
}

export function correlationForRow(row: PublicSignalRow): number | null {
  const value = row.lead_lag_correlation;
  if (!row.leader_code || row.leader_code === row.code || row.lead_lag_status === "leader") return null;
  return typeof value === "number" && Number.isFinite(value) && value >= -1 && value <= 1 ? value : null;
}

export function hasLeadLagExample(row: PublicSignalRow): boolean {
  return correlationForRow(row) !== null && Number.isInteger(row.lead_lag_days)
    && row.lead_lag_days! >= 1 && row.lead_lag_days! <= 5;
}

export function LeadLagExampleChart({ row, perspective = "follower" }: { row: PublicSignalRow; perspective?: "leader" | "follower" }) {
  const arrowId = useId().replace(/:/g, "");
  const actualCorrelation = correlationForRow(row);
  const [previewR, setPreviewR] = useState<number | null>(null);
  const correlation = actualCorrelation === null ? null : previewR ?? actualCorrelation;
  const state = exampleStateFor(row, perspective);
  const example = useMemo(() => correlation !== null
    ? buildLeadLagStateExample(row.lead_lag_days!, correlation, state) : null, [row.lead_lag_days, correlation, state]);
  const label = leadLagExampleLabels[state];
  const left = 72, right = 744, top = 64, bottom = 204;
  if (!example || state === "insufficient_sample") {
    const sparse = state === "insufficient_sample";
    const missing = sparse ? "비교 자료 부족" : !row.leader_code || row.leader_code === row.code ? "비교할 관계 자료 없음" : correlation === null ? "R 확인 불가" : "시차 확인 불가";
    return <figure className="lead-lag-example"><svg className="lead-lag-example-plot" viewBox="0 0 780 260" role="img" aria-label={`${label} 예시 · ${missing}`}>
      <path d={`M${left},${top} V${bottom} H${right}`} className="lead-lag-example-axis" />
      {sparse && <><path d={`M${left + 12},128 l28,-20 l28,12 M${right - 70},156 l30,-18`} className="lead-lag-example-line is-leader" /><path d={`M${left + 85},164 l28,-12 M${right - 120},179 l30,-9 l28,7`} className="lead-lag-example-line is-follower" /></>}
      <text x={(left + right) / 2} y="135" textAnchor="middle" className="lead-lag-empty-label">{missing}</text>
      <text x={left} y="235">과거</text><text x={right} y="235" textAnchor="end">현재</text>
    </svg></figure>;
  }
  const leaderName = row.leader_name || row.leader_code;
  const last = example.leaderPath.length - 1;
  const values = [...example.leaderPath, ...example.followerPath].filter((value): value is number => value !== null);
  const min = Math.min(0, ...values), max = Math.max(0, ...values);
  const pad = Math.max((max - min) * .16, .8);
  const x = (position: number) => left + position / last * (right - left);
  const y = (value: number) => bottom - (value - min + pad) / (max - min + pad * 2) * (bottom - top);
  const path = (series: (number | null)[], start = 0, end = series.length - 1) => {
    let connected = false;
    return series.map((value, index) => {
      if (index < start || index > end || value === null) { connected = false; return ""; }
      const command = connected ? "L" : "M"; connected = true;
      return `${command}${x(index)},${y(value)}`;
    }).join(" ");
  };
  const uncertain = state === "relationship_unconfirmed";
  const departed = state === "relationship_departed";
  const showRecent = state !== "leader" && !uncertain;
  const followEvents = uncertain ? [] : selectLeadLagFollowEvents(example, state === "leader" ? 2 : 1);
  const followerEnd = example.followerPath[last]!;
  const leaderEnd = example.leaderPath[last];
  return <figure className={`lead-lag-example is-${state}`}>
      <svg className="lead-lag-example-plot" viewBox="0 0 780 260" role="img" aria-label={`${label} · 선행 ${leaderName}, 후행 ${row.name}, 과거 시차 ${example.lag}거래일, R ${correlation!.toFixed(2)} 예시`}>
        <defs><marker id={arrowId} viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0 L10 5 L0 10" fill="#7b8797" /></marker></defs>
        {showRecent && <rect x={x(example.recentStart)} y={top} width={right - x(example.recentStart)} height={bottom - top} className={`lead-lag-recent-area${departed ? " is-departed" : ""}`} />}
        {departed && <>
          <line x1={x(example.recentStart)} x2={x(example.recentStart)} y1={top} y2={bottom} className="lead-lag-example-current" />
          <text x={right} y={top - 15} textAnchor="end" className="lead-lag-example-gap-label">최근 연결 약화</text>
        </>}
        <line x1={left} x2={right} y1={y(0)} y2={y(0)} className="lead-lag-example-zero" />
        <path d={`M${left},${top} V${bottom} H${right}`} className="lead-lag-example-axis" />
        <text x={left} y={top - 15}>상대 흐름</text>
        <path d={path(example.leaderPath)} className="lead-lag-example-line is-leader" />
        <path d={path(example.followerPath)} className="lead-lag-example-line is-follower" />
        {state === "reaction_start" && <path d={path(example.followerPath, example.recentStart)} className="lead-lag-example-line is-follower is-emphasized" />}
        {followEvents.length === 0 && <g>
          <text x={(left + right) / 2} y="21" textAnchor="middle" className="lead-lag-example-gap-label">{uncertain ? "비교 시차" : "시차"} {example.lag}거래일</text>
          <path d={`M${(left + right - (x(example.lag) - left)) / 2},39 v-6 h${x(example.lag) - left} v6`} className="lead-lag-example-gap-bracket" />
        </g>}
        {followEvents.map((event, index) => {
          const point = event.end;
          const startY = y(example.leaderPath[point]);
          const endY = y(example.followerPath[point + example.lag]!);
          const arch = Math.max(33, Math.min(startY, endY) - 27);
          const labelX = Math.max(left + 90, Math.min(right - 90, x(point + example.lag / 2)));
          return <g key={point}>
            <path d={path(example.leaderPath, event.start - 1, event.end)} className="lead-lag-example-line is-leader is-matched" />
            <path d={path(example.followerPath, event.start - 1 + example.lag, event.end + example.lag)} className="lead-lag-example-line is-follower is-matched" />
            <path d={`M${x(point)},${startY - 5} C${x(point)},${arch} ${x(point + example.lag)},${arch} ${x(point + example.lag)},${endY - 8}`} className="lead-lag-example-follow" markerEnd={`url(#${arrowId})`} />
            <text x={labelX} y={index === 0 ? 21 : 42} textAnchor="middle" className="lead-lag-example-gap-label">{event.direction === "up" ? "상승" : "하락"} · {example.lag}거래일 간격</text>
            <circle cx={x(point)} cy={startY} r="3.5" className="lead-lag-example-point is-leader" />
            <circle cx={x(point + example.lag)} cy={endY} r="3.5" className="lead-lag-example-point is-follower" />
          </g>;
        })}
        <line x1={right} x2={right} y1={top} y2={bottom} className="lead-lag-example-current" />
        <circle cx={right} cy={y(leaderEnd)} r="4" className="lead-lag-example-point is-leader" />
        <circle cx={right} cy={y(followerEnd)} r="4" className={`lead-lag-example-point is-follower${uncertain ? " is-uncertain" : ""}`} />
        {(state === "waiting" || state === "caught_up") && <path d={`M${right + 7},${y(leaderEnd)} h5 V${y(followerEnd)} h-5`} className="lead-lag-example-gap-bracket" />}
        <text x={left} y="235">과거</text>{showRecent && <text x={x(example.recentStart)} y="235" textAnchor="middle">최근</text>}<text x={right} y="235" textAnchor="end">현재</text>
      </svg>
      <details className="lead-lag-r-control" onToggle={event => setPreviewR(event.currentTarget.open ? Math.round((actualCorrelation ?? 0) * 20) / 20 : null)}>
        <summary>R별 예시</summary>
        <label><span>예시 R <output>{(previewR ?? actualCorrelation)!.toFixed(2)}</output></span><input type="range" aria-label="예시 R 조절" min={actualCorrelation! < 0 ? "-1" : "0"} max="1" step="0.05" value={previewR ?? Math.round(actualCorrelation! * 20) / 20} onChange={event => setPreviewR(Number(event.target.value))} /></label>
      </details>
    </figure>;
}
