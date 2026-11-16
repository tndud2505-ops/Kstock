import { useEffect, useMemo, useState } from "react";
import type { PublicSignalRow } from "../types/publicSignals";
import type { PublicStockChart } from "../types/publicStocks";
import { buildLeadLagPriceComparison, leadLagDirectionAgreement, leadLagEvidenceFor, type LeadLagPricePoint } from "../utils/leadLagEvidence";
import { PublicInfoHint } from "./PublicInfoHint";

export type LeadLagChartLoader = (code: string, period?: number) => Promise<PublicStockChart>;
const finite = (value: unknown): value is number => typeof value === "number" && Number.isFinite(value);
const number = (value: unknown, digits = 2) => finite(value) ? value.toLocaleString("ko-KR", { minimumFractionDigits: digits, maximumFractionDigits: digits }) : "미제공";

function LagIllustration({ row, lag }: { row: PublicSignalRow; lag: number }) {
  const first = 110, later = first + lag * 48;
  return <div className="lead-lag-illustration">
    <div className="lead-lag-chart-legend"><span className="is-leader">{row.leader_name || "먼저 움직인 종목"}</span><span className="is-follower">{row.name}</span></div>
    <svg viewBox="0 0 620 160" role="img" aria-label={`${lag}거래일 간격으로 상승하는 설명용 예시. 실제 주가나 예측이 아닙니다.`}>
      <line x1="28" x2="596" y1="118" y2="118" className="lead-lag-chart-grid" />
      <path d={`M${first},47 V30 H${later} V47`} className="lead-lag-illustration-gap" />
      <text x={(first + later) / 2} y="20" textAnchor="middle" className="lead-lag-illustration-label">{lag}거래일 간격</text>
      <line x1={first} x2={first} y1="47" y2="130" className="lead-lag-chart-baseline" />
      <line x1={later} x2={later} y1="47" y2="130" className="lead-lag-chart-baseline" />
      <path d={`M28,116 H${first} l22,-8 21,-27 18,5 24,-28 26,4 H596`} className="lead-lag-price-line is-leader" />
      <path d={`M28,122 H${later} l20,-6 23,-23 18,5 25,-29 25,3 H596`} className="lead-lag-price-line is-follower" />
      <circle cx={first} cy="116" r="4" fill="#546477" />
      <circle cx={later} cy="122" r="4" fill="#ed3157" />
      <text x={first} y="150" textAnchor="end">먼저 상승</text>
      <text x={later} y="150" textAnchor="start">{lag}거래일 뒤 상승</text>
    </svg>
    <p className="lead-lag-illustration-caption">간격 설명용 그림 · 실제 주가 아님</p>
  </div>;
}

function PriceComparison({ points, row }: { points: LeadLagPricePoint[]; row: PublicSignalRow }) {
  const [selected, setSelected] = useState<number | null>(null);
  const index = Math.min(selected ?? points.length - 1, points.length - 1);
  const focus = points[index];
  const left = 44, right = 710, top = 16, bottom = 188;
  const values = points.flatMap(point => [point.stock, point.leader]);
  const min = Math.floor(Math.min(...values, 100) / 10) * 10 - 5;
  const max = Math.ceil(Math.max(...values, 100) / 10) * 10 + 5;
  const x = (i: number) => left + i / Math.max(1, points.length - 1) * (right - left);
  const y = (value: number) => bottom - (value - min) / (max - min || 1) * (bottom - top);
  const line = (field: "stock" | "leader") => points.map((point, i) => `${x(i)},${y(point[field])}`).join(" ");
  const self = row.code === row.leader_code || row.lead_lag_status === "leader";
  return <>
    <div className="lead-lag-chart-legend"><span className="is-leader">{self ? row.name : row.leader_name}</span>{!self && <span className="is-follower">{row.name}</span>}</div>
    <svg viewBox="0 0 740 224" role="img" aria-label={`${row.leader_name || row.name}와 ${row.name}의 실제 과거 종가 비교`}>
      {Array.from({ length: 5 }, (_, i) => min + (max - min) * i / 4).map(value => <g key={value}><line x1={left} x2={right} y1={y(value)} y2={y(value)} className="lead-lag-chart-grid" /><text x={left - 8} y={y(value) + 4} textAnchor="end">{number(value, 0)}</text></g>)}
      <line x1={left} x2={right} y1={y(100)} y2={y(100)} className="lead-lag-chart-baseline" />
      <polyline points={line("leader")} className="lead-lag-price-line is-leader" />
      {!self && <polyline points={line("stock")} className="lead-lag-price-line is-follower" />}
      <line x1={x(index)} x2={x(index)} y1={top} y2={bottom} className="lead-lag-chart-cursor" />
      {[0, Math.floor((points.length - 1) / 2), points.length - 1].filter((value, i, all) => all.indexOf(value) === i).map(i => <text key={i} x={x(i)} y="214" textAnchor={i === 0 ? "start" : i === points.length - 1 ? "end" : "middle"}>{points[i].date.slice(5).replace("-", "/")}</text>)}
    </svg>
    <label className="lead-lag-date-control"><span>날짜 선택</span><input type="range" min="0" max={points.length - 1} value={index} aria-label={`${row.name} 과거 날짜 선택`} onChange={event => setSelected(Number(event.target.value))} /></label>
    <p className="lead-lag-price-readout" aria-live="polite">{focus.date} · {self ? row.name : row.leader_name} {number(focus.leaderClose, 0)}원 ({number(focus.leader, 1)}){!self && <> · {row.name} {number(focus.stockClose, 0)}원 ({number(focus.stock, 1)})</>}</p>
  </>;
}

export function LeadLagRelationshipDetails({ row, loadChart }: { row: PublicSignalRow; loadChart?: LeadLagChartLoader }) {
  const evidence = leadLagEvidenceFor(row);
  const self = row.code === row.leader_code || row.lead_lag_status === "leader";
  const reference = self ? row.code : row.leader_code;
  const [detailsOpen, setDetailsOpen] = useState(false);
  const [charts, setCharts] = useState<{ own?: PublicStockChart; peer?: PublicStockChart; loading: boolean; error: boolean }>({ loading: false, error: false });
  useEffect(() => {
    if (!detailsOpen || !loadChart || !reference) return;
    let active = true;
    setCharts({ loading: true, error: false });
    Promise.all([loadChart(row.code, 180), loadChart(reference, 180)]).then(([own, peer]) => {
      if (active) setCharts({ own, peer, loading: false, error: false });
    }).catch(() => { if (active) setCharts({ loading: false, error: true }); });
    return () => { active = false; };
  }, [detailsOpen, loadChart, row.code, reference]);
  const comparison = useMemo(() => {
    if (!charts.own || !charts.peer) return { points: [] as LeadLagPricePoint[], error: "" };
    if (charts.own.code && charts.own.code !== row.code || charts.peer.code && charts.peer.code !== reference) return { points: [], error: "다른 종목의 차트 자료가 반환됐습니다." };
    try { return { points: buildLeadLagPriceComparison(charts.own, charts.peer, evidence?.as_of_date || row.scanned_at), error: "" }; }
    catch (error) { return { points: [], error: error instanceof Error ? error.message : "차트 자료를 확인할 수 없습니다." }; }
  }, [charts.own, charts.peer, row.code, reference, evidence?.as_of_date, row.scanned_at]);
  const positive = finite(evidence?.positive_event_count) ? evidence.positive_event_count : null;
  const events = finite(evidence?.valid_event_count) ? evidence.valid_event_count : null;
  const ratio = finite(evidence?.positive_car_ratio) ? `${number(evidence.positive_car_ratio * 100, 1)}%` : "미제공";
  const lags = Object.entries(evidence?.lag_correlations || {}).filter(([lag, value]) => /^[1-5]$/.test(lag) && finite(value)).sort(([a], [b]) => Number(a) - Number(b));
  const lag = row.lead_lag_days;
  const hasLag = !self && !!reference && finite(lag) && Number.isInteger(lag) && lag >= 1 && lag <= 5;
  const agreement = leadLagDirectionAgreement(evidence);
  return <div className="lead-lag-explanation" aria-label={`${row.name} 과거 간격과 방향 관찰 횟수`}>
    <div className="lead-lag-simple-view">
      {hasLag ? <LagIllustration row={row} lag={lag} /> : <p className="lead-lag-detail-note">{self ? "기준 종목입니다. 후행 종목을 펼치면 간격과 관찰 횟수를 볼 수 있습니다." : "표시할 과거 간격이 없습니다."}</p>}
      {!self && <div className="lead-lag-direction-summary">
        <PublicInfoHint label="과거 같은 방향" detail={`선행 종목의 하루 수익률과 ${hasLag ? `${lag}거래일 뒤` : "선택된 간격 뒤"} 비교 종목의 하루 수익률이 모두 양수 또는 모두 음수였던 관찰 횟수입니다. 업종 공통 움직임을 뺀 수익률로 비교하며, 어느 한쪽의 업종조정 수익률이 0인 쌍은 제외합니다. 상관계수를 횟수로 환산한 값이 아닙니다.`}>과거 같은 방향 ⓘ</PublicInfoHint>
        <strong>{agreement ? <>{number(agreement.total, 0)}<small>번 중 </small>{number(agreement.matched, 0)}<small>번</small></> : "횟수 미제공"}</strong>
        {agreement && <>
          <div className="lead-lag-direction-bar" aria-hidden="true"><span style={{ width: `${agreement.percent}%` }} /></div>
          <p className="lead-lag-direction-opposite">나머지 {number(agreement.opposite, 0)}번은 반대 방향</p>
          <p className="lead-lag-direction-basis">업종 영향·보합 제외 · 미래 확률 아님</p>
        </>}
        {evidence?.as_of_date && <p className="lead-lag-detail-meta">{evidence.as_of_date} 기준</p>}
      </div>}
    </div>
    <details className="lead-lag-full-details" onToggle={event => setDetailsOpen(event.currentTarget.open)}>
      <summary>실제 과거 차트·상세 근거</summary>
      {detailsOpen && <div className="lead-lag-relationship">
    <section className="lead-lag-relationship-chart">
      <h3>실제 과거 종가 · 시작일 100</h3>
      {comparison.points.length > 0 ? <>
        <p className="lead-lag-detail-meta">{comparison.points[0].date} — {comparison.points[comparison.points.length - 1].date} · 공통 {comparison.points.length}거래일</p>
        <PriceComparison row={row} points={comparison.points} />
      </> : <p className="lead-lag-detail-note" role="status">{comparison.error || (charts.loading ? "과거 일봉을 불러오는 중입니다." : charts.error ? "과거 일봉을 불러오지 못했습니다." : !reference ? "비교할 선행 종목이 확인되지 않았습니다." : "공통 날짜의 과거 일봉 자료가 없습니다.")}</p>}
      <p className="lead-lag-detail-note">가격 비교 차트입니다. 관계 근거는 업종 공통 움직임을 뺀 수익률로 계산합니다.</p>
      {lags.length > 0 && <div className="lead-lag-lag-bars"><h4>간격별 상관계수</h4><svg viewBox="0 0 420 142" role="img" aria-label="1~5거래일 간격별 상관계수"><line x1="20" x2="400" y1="65" y2="65" className="lead-lag-chart-baseline" />{lags.map(([lag, value], i) => { const observed = value as number, center = 48 + i * 76, end = 65 - observed * 49; return <g key={lag}><rect x={center - 17} y={Math.min(65, end)} width="34" height={Math.max(1, Math.abs(65 - end))} className={Number(lag) === evidence?.optimal_lag ? "is-selected" : ""} /><text x={center} y={observed >= 0 ? end - 7 : end + 15} textAnchor="middle">{number(observed)}</text><text x={center} y="126" textAnchor="middle">{lag}거래일</text></g>; })}</svg></div>}
    </section>
    <section className="lead-lag-relationship-evidence">
      <h3>관계 근거</h3>
      {!evidence ? <p className="lead-lag-detail-note">{self ? "기준 종목입니다. 두 종목의 관계 근거는 후행 종목 행에서 확인할 수 있습니다." : row.lead_lag_evidence ? "표시 종목과 관계 근거의 대상이 달라 근거를 표시하지 않습니다." : "이 스냅샷에는 관계 근거가 포함되지 않았습니다."}</p> : <>
        <dl>
          <div><dt><PublicInfoHint label="시차 상관계수" detail="선택된 과거 간격에서 수익률의 움직인 크기까지 비교한 관계 값입니다. −1에서 +1 사이이며 0에 가까울수록 선형 관계가 약합니다. 일치 횟수나 상승 확률로 환산할 수 없습니다.">시차 상관계수 ⓘ</PublicInfoHint></dt><dd>{number(evidence.lag_correlation)}</dd></div>
          <div><dt>역방향 최대 상관</dt><dd>{number(evidence.reverse_lag_correlation)}</dd></div>
          <div><dt>관찰 표본</dt><dd>{number(evidence.sample_count, 0)}{finite(evidence.sample_count) ? "거래일" : ""}</dd></div>
          <div><dt><PublicInfoHint label="양수 상대반응" detail={`모델의 선행 사건 뒤 ${evidence.event_car_sessions ?? "—"}거래일 누적 업종조정 수익률이 양수였던 사건 비율입니다. 단순 주가 상승 횟수나 미래 적중률이 아닙니다.`}>양수 상대반응 ⓘ</PublicInfoHint></dt><dd>{positive !== null && events !== null ? `${positive} / ${events}건 · ` : events !== null ? `${events}건 관찰 · ` : ""}{ratio}</dd></div>
          <div><dt>이후 {evidence.event_car_sessions ?? "—"}일 평균 상대수익</dt><dd>{number(evidence.mean_car_3d)}{finite(evidence.mean_car_3d) ? "%p" : ""}</dd></div>
          <div><dt>최근 {evidence.stability_lookback ?? "—"}일 상관</dt><dd>{number(evidence.correlation_60)}</dd></div>
          <div><dt>{evidence.correlation_lookback ?? "—"}일 상관</dt><dd>{number(evidence.correlation_120)}</dd></div>
        </dl>
        <p className="lead-lag-detail-note">과거 간격은 반응 예정일이 아닙니다. 양수 상대반응은 선행 사건 뒤 관찰된 상대수익 기준입니다.</p>
      </>}
      <a className="lead-lag-detail-link" href={`/stocks/${row.code}`}>종목 상세 차트 →</a>
    </section>
      </div>}
    </details>
  </div>;
}
