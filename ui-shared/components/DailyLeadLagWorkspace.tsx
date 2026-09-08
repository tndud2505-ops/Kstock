import { Fragment, useMemo, useState } from "react";
import type { PublicSignalRow } from "../types/publicSignals";
import { DAILY_LEAD_LAG_SCORE_VERSION } from "../utils/dailyLeadLagScore";

const statusMeta: Record<string, { label: string; detail: string }> = {
  leader: { label: "업종 선행주", detail: "같은 업종에서 다른 종목보다 먼저 움직이는 기준주로 분류됐습니다." },
  waiting: { label: "후행 대기", detail: "선행주와의 격차는 열렸지만 후행주의 단기 반응은 아직 확인되지 않았습니다." },
  reaction_start: { label: "후행 반응 시작", detail: "선행주와의 격차가 남아 있고 후행주의 단기 반응이 시작된 상태입니다." },
  caught_up: { label: "후행 반응 완료", detail: "후행 반응이 진행돼 선행주와의 현재 격차가 줄어든 상태입니다." },
  relationship_departed: { label: "관계 이탈", detail: "과거 관계는 있었지만 최근 60일·120일 관계가 함께 유지되지 않습니다." },
  relationship_unconfirmed: { label: "관계 미확인", detail: "시차 상관과 이벤트 반응 기준을 충족한 선행주가 확인되지 않았습니다." },
  insufficient_sample: { label: "표본 부족", detail: "관계를 판정할 일봉이나 이벤트 표본이 부족합니다." },
};

function statusFor(row: PublicSignalRow) {
  return statusMeta[row.lead_lag_status ?? ""] ?? statusMeta.relationship_unconfirmed;
}

function isLeader(row: PublicSignalRow) {
  return row.lead_lag_status === "leader" || row.leader_code === row.code;
}

function industryLabel(row: PublicSignalRow) {
  const raw = String(row.rs_group_key || row.group_key || "").trim();
  if (!raw) return "업종 미확인";
  if (raw.startsWith("industry:")) return raw.slice("industry:".length);
  if (raw.startsWith("unclassified_")) return "업종 미분류";
  return raw;
}

function formatDate(value: string | null | undefined) {
  const matched = String(value || "").match(/^(\d{4})-(\d{2})-(\d{2})/);
  return matched ? `${matched[1]}.${matched[2]}.${matched[3]}` : "일봉 기준";
}

function relationSentence(row: PublicSignalRow) {
  if (isLeader(row)) return `${row.name}은 같은 업종에서 선행 역할 점수가 가장 높은 기준주입니다.`;
  if (!row.leader_name || !row.lead_lag_days) return `${row.name}과 연결된 선행 기준주가 아직 확인되지 않았습니다.`;
  return `${row.leader_name}의 움직임 뒤 ${row.lead_lag_days}거래일 시차에서 ${row.name}의 반응 관계가 가장 강했습니다.`;
}

function RelationFlow({ row }: { row: PublicSignalRow }) {
  if (isLeader(row)) return <span className="daily-lead-lag-leader-role">업종 선행주</span>;
  if (!row.leader_name || !row.leader_code || !row.lead_lag_days) {
    return <span className="daily-lead-lag-unconfirmed">선행 관계 미확인</span>;
  }
  return <span className="daily-lead-lag-flow">
    <a href={`/stocks/${row.leader_code}`}>{row.leader_name}</a>
    <small>선행</small><i aria-hidden="true">→</i><strong>{`${row.lead_lag_days}거래일`}</strong><i aria-hidden="true">→</i>
    <span>{row.name}</span><small>후행</small>
  </span>;
}

function RelationshipDetail({ row, id }: { row: PublicSignalRow; id: string }) {
  const status = statusFor(row);
  return <div id={id} className="daily-lead-lag-detail">
    <p><strong>{relationSentence(row)}</strong> {status.detail}</p>
    <dl>
      <div><dt>현재 단계</dt><dd>{status.label}</dd></div>
      <div><dt>관찰 시차</dt><dd>{row.lead_lag_days ? `${row.lead_lag_days}거래일` : "기준주"}</dd></div>
      <div><dt>관계점수</dt><dd>{row.rs_score?.toFixed(1) ?? "—"}<small> / 100</small></dd></div>
      <div><dt>자료 기준</dt><dd>{formatDate(row.scanned_at)}</dd></div>
    </dl>
    <div className="daily-lead-lag-detail-links">
      {!isLeader(row) && row.leader_code ? <a href={`/stocks/${row.leader_code}`}>선행주 상세</a> : null}
      <a href={`/stocks/${row.code}`}>{isLeader(row) ? "종목 상세" : "후행주 상세"}</a>
    </div>
    <small className="daily-lead-lag-criteria">판정 기준 · 최근 120일 · 선행 이벤트 8회 이상 · 양(+) 반응 55% 이상</small>
    <small className="daily-lead-lag-boundary">과거 일봉의 시차 관계입니다. 실시간 신호나 상승 확률이 아닙니다.</small>
  </div>;
}

export function DailyLeadLagWorkspace({ rows, initialSearch = "", isLoading, error }: {
  rows: PublicSignalRow[]; initialSearch?: string; isLoading?: boolean; error?: boolean;
}) {
  const [search, setSearch] = useState(initialSearch);
  const [expandedCode, setExpandedCode] = useState<string | null>(null);
  const compatibleRows = useMemo(() => rows.filter((row) => (
    row.rs_scoring_version === DAILY_LEAD_LAG_SCORE_VERSION
  )), [rows]);
  const selected = useMemo(() => compatibleRows.filter((row) => (
    `${row.code} ${row.name} ${row.group_key} ${row.rs_group_key} ${row.leader_code} ${row.leader_name}`
      .toLowerCase()
      .includes(search.trim().toLowerCase())
  )).sort((a, b) => (b.rs_score ?? 0) - (a.rs_score ?? 0) || a.code.localeCompare(b.code)), [compatibleRows, search]);

  const toggleDetail = (code: string) => setExpandedCode((current) => current === code ? null : code);

  return <section className="rs-workspace daily-lead-lag-workspace">
    <div className="rs-toolbar">
      <label>검색 <input type="search" aria-label="선행·후행 검색" value={search} onChange={(event) => setSearch(event.target.value)} placeholder="종목·업종·선행주" /></label>
      {!isLoading && !error && compatibleRows.length > 0 ? <span>{selected.length.toLocaleString()}종목 · 일봉 기준</span> : null}
    </div>
    <p className="daily-lead-lag-intro">선행주 → 시차 → 후행주를 표시합니다. 관계 행을 열면 현재 단계와 판정 기준을 확인할 수 있습니다.</p>
    {isLoading ? <p role="status">선행·후행 분석을 불러오는 중입니다.</p> : error || !compatibleRows.length ?
      <p role="status">선행·후행 일봉 분석 자료를 준비 중입니다. 구형 RS 결과는 대신 표시하지 않습니다.</p> :
      !selected.length ? <p role="status">검색 조건에 맞는 종목이 없습니다.</p> :
      <>
        <div className="daily-lead-lag-table daily-lead-lag-desktop" data-screen="lead-lag-desktop">
          <table className="rs-table"><thead><tr>
            <th>종목</th><th>선행 관계</th><th>현재 단계</th><th>관계점수</th><th><span className="sr-only">관계 상세</span></th>
          </tr></thead><tbody>{selected.map((row) => {
            const expanded = expandedCode === row.code;
            const detailId = `lead-lag-detail-desktop-${row.code}`;
            const status = statusFor(row);
            return <Fragment key={row.code}>
              <tr className={expanded ? "is-expanded" : undefined}>
                <td><div className="rs-table-stock"><a href={`/stocks/${row.code}`}>{row.name}</a><span>{row.code} · {industryLabel(row)}</span></div></td>
                <td><RelationFlow row={row} /></td>
                <td><div className="daily-lead-lag-status"><strong>{status.label}</strong></div></td>
                <td className="daily-lead-lag-score"><strong>{row.rs_score?.toFixed(1) ?? "—"}</strong><span>/ 100</span></td>
                <td><button type="button" className="daily-lead-lag-toggle" aria-expanded={expanded} aria-controls={detailId} onClick={() => toggleDetail(row.code)}>{expanded ? "닫기" : "관계 보기"}</button></td>
              </tr>
              {expanded ? <tr className="daily-lead-lag-detail-row"><td colSpan={5}><RelationshipDetail row={row} id={detailId} /></td></tr> : null}
            </Fragment>;
          })}</tbody></table>
        </div>

        <div className="daily-lead-lag-mobile" data-screen="lead-lag-mobile">
          {selected.map((row) => {
            const expanded = expandedCode === row.code;
            const detailId = `lead-lag-detail-mobile-${row.code}`;
            const status = statusFor(row);
            return <article key={row.code} className={`daily-lead-lag-mobile-row${expanded ? " is-expanded" : ""}`}>
              <header>
                <div className="rs-table-stock"><a href={`/stocks/${row.code}`}>{row.name}</a><span>{row.code} · {industryLabel(row)}</span></div>
                <div className="daily-lead-lag-score"><strong>{row.rs_score?.toFixed(1) ?? "—"}</strong><span>/ 100</span></div>
              </header>
              <RelationFlow row={row} />
              <div className="daily-lead-lag-mobile-action">
                <strong>{status.label}</strong>
                <button type="button" className="daily-lead-lag-toggle" aria-expanded={expanded} aria-controls={detailId} onClick={() => toggleDetail(row.code)}>{expanded ? "닫기" : "관계 보기"}</button>
              </div>
              {expanded ? <RelationshipDetail row={row} id={detailId} /> : null}
            </article>;
          })}
        </div>
      </>}
  </section>;
}
