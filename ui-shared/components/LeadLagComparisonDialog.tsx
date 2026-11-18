import { useEffect, useId, useRef, useState } from "react";
import { createPortal } from "react-dom";
import type { PublicSignalRow } from "../types/publicSignals";
import type { LeadLagActualSeries } from "./leadLagActual";
import { correlationForRow, exampleStateFor, leadLagExampleLabels, LeadLagExampleChart } from "./LeadLagExampleChart";
import { LeadLagUnconfirmedExample } from "./LeadLagUnconfirmedExample";

export type LeadLagComparisonLoader = (row: PublicSignalRow, signal: AbortSignal) => Promise<LeadLagActualSeries>;

function ActualChart({ data }: { data: LeadLagActualSeries }) {
  const left = 64, right = 764, top = 28, bottom = 198;
  const values = [...data.leader, ...data.follower].filter((v): v is number => v !== null && Number.isFinite(v));
  const low = Math.min(0, ...values), high = Math.max(0, ...values);
  const pad = Math.max((high - low) * .12, .5);
  const min = low - pad, max = high + pad;
  const x = (i: number) => left + i / Math.max(1, data.dates.length - 1) * (right - left);
  const y = (v: number) => bottom - (v - min) / (max - min) * (bottom - top);
  const path = (series: (number | null)[]) => {
    let connected = false;
    return series.map((v, i) => {
      if (v === null || !Number.isFinite(v)) { connected = false; return ""; }
      const command = connected ? "L" : "M";
      connected = true;
      return `${command}${x(i)},${y(v)}`;
    }).join(" ");
  };
  const label = (date: string) => { const key = date.replace(/-/g, ""); return `${key.slice(4, 6)}/${key.slice(6, 8)}`; };
  const ticks = [...new Set([0, Math.round((data.dates.length - 1) / 4), Math.round((data.dates.length - 1) / 2), Math.round((data.dates.length - 1) * .75), data.dates.length - 1])];
  return <svg className="lead-lag-example-plot lead-lag-actual-plot" viewBox="0 0 780 250" role="img" aria-label={`실제 일별 등락률, ${data.dates[0]}부터 ${data.dates.at(-1)}까지`}>
    <path d={`M${left},${top} V${bottom} H${right}`} className="lead-lag-example-axis" />
    <line x1={left} x2={right} y1={y(0)} y2={y(0)} className="lead-lag-example-zero" />
    {[high, 0, low].filter((v, i, all) => all.indexOf(v) === i).map(v => <text key={v} x={left - 10} y={y(v) + 4} textAnchor="end">{v === 0 ? "0" : v.toFixed(1)}</text>)}
    <path d={path(data.leader)} className="lead-lag-example-line is-leader" />
    <path d={path(data.follower)} className="lead-lag-example-line is-follower" />
    {ticks.map(i => <text key={i} x={x(i)} y="221" textAnchor={i === 0 ? "start" : i === data.dates.length - 1 ? "end" : "middle"}>{label(data.dates[i])}</text>)}
    <text x={(left + right) / 2} y="246" textAnchor="middle">날짜</text>
  </svg>;
}

export function LeadLagComparisonDialog({ row, followers = [], loadComparison, onClose }: {
  row: PublicSignalRow; followers?: PublicSignalRow[]; loadComparison?: LeadLagComparisonLoader; onClose: () => void;
}) {
  const [activeRow, setActiveRow] = useState(followers[0] ?? row);
  const [actual, setActual] = useState<LeadLagActualSeries | null>(null);
  const [loading, setLoading] = useState(false);
  const [failed, setFailed] = useState(false);
  const [retry, setRetry] = useState(0);
  const dialog = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  const correlation = correlationForRow(activeRow);
  const leaderView = row.lead_lag_status === "leader" || row.leader_code === row.code;
  const hasPair = Boolean(activeRow.leader_code && activeRow.leader_code !== activeRow.code && activeRow.lead_lag_status !== "leader");
  const examplePerspective = leaderView && !hasPair ? "leader" : "follower";
  const exampleState = exampleStateFor(activeRow, examplePerspective);
  const leaderName = leaderView ? row.name : activeRow.leader_name || activeRow.leader_code;
  const showCriteria = hasPair && activeRow.lead_lag_status === "relationship_unconfirmed";
  const pairLegend = hasPair && <div className="lead-lag-example-legend"><span className="is-leader">선행 {leaderName}</span><span className="is-follower">후행 {activeRow.name}</span></div>;
  const unpairedStatus = row.lead_lag_status === "leader" || row.leader_code === row.code
    ? "선행주" : row.lead_lag_status === "insufficient_sample" ? "표본 부족" : "관계 미확인";
  useEffect(() => {
    const element = dialog.current!;
    const focus = document.activeElement;
    const overflow = document.body.style.overflow;
    element.showModal();
    document.body.style.overflow = "hidden";
    return () => {
      element.close();
      document.body.style.overflow = overflow;
      if (focus instanceof HTMLElement && focus.isConnected) focus.focus();
    };
  }, []);
  useEffect(() => {
    const controller = new AbortController();
    setActual(null); setFailed(false);
    if (!hasPair || !loadComparison) { setLoading(false); return () => controller.abort(); }
    setLoading(true);
    loadComparison(activeRow, controller.signal).then(data => {
      if (!controller.signal.aborted) setActual(data);
    }).catch(() => {
      if (!controller.signal.aborted) setFailed(true);
    }).finally(() => {
      if (!controller.signal.aborted) setLoading(false);
    });
    return () => controller.abort();
  }, [activeRow, hasPair, loadComparison, retry]);
  return createPortal(<dialog ref={dialog} className={`lead-lag-dialog${leaderView ? " is-leader-view" : ""}`} aria-labelledby={titleId} onCancel={event => { event.preventDefault(); onClose(); }} onClick={event => {
    if (event.target !== event.currentTarget) return;
    const rect = event.currentTarget.getBoundingClientRect();
    if (event.clientX < rect.left || event.clientX > rect.right || event.clientY < rect.top || event.clientY > rect.bottom) onClose();
  }}>
    <header className="lead-lag-dialog-header">
      <h2 id={titleId}>{hasPair && !leaderView ? <><span className="lead-lag-pair-names" title={`${leaderName} → ${activeRow.name}`}>{leaderName} → {activeRow.name}</span><span className="lead-lag-pair-metrics"> · {activeRow.lead_lag_days ? `${activeRow.lead_lag_days}거래일` : "시차 —"} · <span title="선택된 시차의 업종조정 수익률 상관계수">R {correlation?.toFixed(2) ?? "—"}</span></span></> : <><span className="lead-lag-pair-names" title={row.name}>{row.name}</span><span className="lead-lag-pair-metrics"> · {unpairedStatus}</span></>}</h2>
      <button type="button" className="lead-lag-dialog-close" aria-label="비교 닫기" onClick={onClose} autoFocus>×</button>
    </header>
    <div className="lead-lag-dialog-body">
      {followers.length > 0 && <div className="lead-lag-follower-picker" role="group" aria-label="후행주 비교">
        <span>후행주</span>
        <div className="lead-lag-follower-options">{followers.map(item => <button key={item.code} type="button" className={`lead-lag-follower-option${activeRow.code === item.code ? " is-active" : ""}`} aria-pressed={activeRow.code === item.code} onClick={() => setActiveRow(item)}>{item.name}</button>)}</div>
        <span className="lead-lag-follower-metrics" aria-live="polite">{activeRow.lead_lag_days ? `${activeRow.lead_lag_days}거래일` : "시차 —"} · R {correlation?.toFixed(2) ?? "—"}</span>
      </div>}
        <section className="lead-lag-chart-section" aria-labelledby={`${titleId}-example`}>
          <div className="lead-lag-chart-heading">
            <h3 id={`${titleId}-example`}>{showCriteria ? leadLagExampleLabels[exampleState] : <>예시 <small>· {leadLagExampleLabels[exampleState]}</small></>}</h3>
            {!showCriteria && pairLegend}
          </div>
          {showCriteria ? <LeadLagUnconfirmedExample key={activeRow.code} row={activeRow} legend={pairLegend} />
            : <LeadLagExampleChart key={activeRow.code} row={activeRow} perspective={examplePerspective} />}
        </section>
        {hasPair && <>
        <section className="lead-lag-chart-section" aria-labelledby={`${titleId}-actual`}><h3 id={`${titleId}-actual`}>실제 <small>· 일별 등락률 (%)</small></h3>
          {loading ? <p className="lead-lag-chart-state" role="status">실제 움직임을 불러오는 중…</p> : actual ? <ActualChart data={actual} /> : <div className="lead-lag-chart-state" role="status"><span>{failed ? "실제 움직임을 불러오지 못했습니다." : "실제 가격 자료가 없습니다."}</span>{failed && <button type="button" onClick={() => setRetry(value => value + 1)}>다시 불러오기</button>}</div>}
        </section>
      </>}
    </div>
  </dialog>, document.body);
}
