import { useMemo, useState } from "react";
import type { PublicSignalRow } from "../types/publicSignals";
import { DAILY_LEAD_LAG_SCORE_VERSION } from "../utils/dailyLeadLagScore";

const statusLabels: Record<string, string> = {
  leader: "선행주", waiting: "후행 대기", reaction_start: "후행 반응 시작",
  caught_up: "반응 완료", relationship_departed: "관계 이탈",
  relationship_unconfirmed: "관계 미확인", insufficient_sample: "표본 부족",
};

export function DailyLeadLagWorkspace({ rows, initialSearch = "", isLoading, error }: {
  rows: PublicSignalRow[]; initialSearch?: string; isLoading?: boolean; error?: boolean;
}) {
  const [search, setSearch] = useState(initialSearch);
  const compatibleRows = useMemo(() => rows.filter((row) => (
    row.rs_scoring_version === DAILY_LEAD_LAG_SCORE_VERSION
  )), [rows]);
  const selected = useMemo(() => compatibleRows.filter((row) => (
    `${row.code} ${row.name} ${row.group_key}`.toLowerCase().includes(search.trim().toLowerCase())
  )).sort((a, b) => (b.rs_score ?? 0) - (a.rs_score ?? 0) || a.code.localeCompare(b.code)), [compatibleRows, search]);
  return <section className="rs-workspace" style={{ minWidth: 0, maxWidth: "100%" }}>
    <div className="rs-toolbar">
      <label>검색 <input type="search" aria-label="선행·후행 검색" value={search} onChange={(event) => setSearch(event.target.value)} placeholder="업종 또는 종목명" /></label>
      {!isLoading && !error && compatibleRows.length > 0 ? <span>{selected.length.toLocaleString()}종목 · 일봉 기준</span> : null}
    </div>
    <p>업종조정 수익률의 1~5거래일 시차와 이벤트 이후 반응을 비교합니다. 추천 점수에 한 번 반영하며 실시간 신호·상승확률은 아닙니다.</p>
    {isLoading ? <p role="status">선행·후행 분석을 불러오는 중입니다.</p> : error || !compatibleRows.length ?
      <p role="status">선행·후행 일봉 분석 자료를 준비 중입니다. 구형 RS 결과는 대신 표시하지 않습니다.</p> :
      !selected.length ? <p role="status">검색 조건에 맞는 종목이 없습니다.</p> :
      <div className="daily-lead-lag-table" style={{ overflowX: "auto" }}><table className="rs-table" style={{ minWidth: 660 }}><thead><tr>
        <th>종목</th><th>업종</th><th>상태</th><th>선행·후행 점수</th><th>관찰 시차</th><th>선행 기준주</th>
      </tr></thead><tbody>{selected.map((row) => <tr key={row.code}>
        <td><div className="rs-table-stock"><a href={`/stocks/${row.code}`}>{row.name}</a><span>{row.code}</span></div></td>
        <td>{row.group_key}</td><td>{statusLabels[row.lead_lag_status ?? ""] ?? "관계 미확인"}</td>
        <td>{row.rs_score?.toFixed(1) ?? "—"}</td>
        <td>{row.lead_lag_days ? `${row.lead_lag_days}거래일` : "—"}</td>
        <td>{row.leader_name ?? "—"}</td>
      </tr>)}</tbody></table></div>}
  </section>;
}
