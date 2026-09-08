import { useEffect, useMemo, useState } from "react";
import type { PublicSignalRow } from "../types/publicSignals";
import { DAILY_LEAD_LAG_SCORE_VERSION } from "../utils/dailyLeadLagScore";

type SortKey = "name" | "industry" | "leader" | "lag" | "status" | "score";
type SortDirection = "asc" | "desc";

const statusLabels: Record<string, string> = {
  leader: "선행주",
  waiting: "후행 대기",
  reaction_start: "후행 반응 시작",
  caught_up: "후행 반응 완료",
  relationship_departed: "관계 이탈",
  relationship_unconfirmed: "관계 미확인",
  insufficient_sample: "표본 부족",
};

const mobileSortLabels: Record<SortKey, string> = {
  name: "종목",
  industry: "업종",
  leader: "선행주",
  lag: "시차",
  status: "현재 단계",
  score: "관계점수",
};

function scoreFor(row: PublicSignalRow) {
  return row.lead_lag_score ?? row.rs_score ?? null;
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

function leaderLabel(row: PublicSignalRow) {
  if (isLeader(row)) return row.name;
  return row.leader_name || "미확인";
}

function lagLabel(row: PublicSignalRow) {
  if (isLeader(row)) return "기준주";
  return row.lead_lag_days ? `${row.lead_lag_days}거래일` : "—";
}

function statusLabel(row: PublicSignalRow) {
  return statusLabels[row.lead_lag_status ?? ""] ?? "관계 미확인";
}

function initialSortKey(): SortKey {
  if (typeof window === "undefined") return "score";
  const value = new URLSearchParams(window.location.search).get("sort") as SortKey | null;
  return value && value in mobileSortLabels ? value : "score";
}

function initialDirection(): SortDirection {
  if (typeof window === "undefined") return "desc";
  return new URLSearchParams(window.location.search).get("dir") === "asc" ? "asc" : "desc";
}

function valueFor(row: PublicSignalRow, key: SortKey): string | number | null {
  if (key === "name") return row.name;
  if (key === "industry") return industryLabel(row);
  if (key === "leader") return leaderLabel(row);
  if (key === "lag") return isLeader(row) ? -1 : row.lead_lag_days ?? null;
  if (key === "status") return statusLabel(row);
  return scoreFor(row);
}

function compareRows(left: PublicSignalRow, right: PublicSignalRow, key: SortKey, direction: SortDirection) {
  const a = valueFor(left, key);
  const b = valueFor(right, key);
  if (a === null && b === null) return left.code.localeCompare(right.code);
  if (a === null) return 1;
  if (b === null) return -1;
  const compared = typeof a === "number" && typeof b === "number" ? a - b : String(a).localeCompare(String(b), "ko");
  return (direction === "asc" ? compared : -compared) || left.code.localeCompare(right.code);
}

function SortHeader({ sortKey, activeKey, direction, children, onSort }: {
  sortKey: SortKey;
  activeKey: SortKey;
  direction: SortDirection;
  children: string;
  onSort: (key: SortKey) => void;
}) {
  const active = sortKey === activeKey;
  return <button type="button" className={`table-sort-button${active ? " is-active" : ""}`} aria-label={`${children} 정렬`} onClick={() => onSort(sortKey)}>
    <span>{children}</span><span aria-hidden="true">{active ? (direction === "asc" ? "▲" : "▼") : "↕"}</span>
  </button>;
}

export function DailyLeadLagWorkspace({ rows, initialSearch = "", isLoading, error }: {
  rows: PublicSignalRow[]; initialSearch?: string; isLoading?: boolean; error?: boolean;
}) {
  const [search, setSearch] = useState(initialSearch);
  const [sortKey, setSortKey] = useState<SortKey>(initialSortKey);
  const [sortDirection, setSortDirection] = useState<SortDirection>(initialDirection);
  const compatibleRows = useMemo(() => rows.filter((row) => row.rs_scoring_version === DAILY_LEAD_LAG_SCORE_VERSION), [rows]);
  const selected = useMemo(() => compatibleRows.filter((row) => (
    `${row.code} ${row.name} ${row.group_key} ${row.rs_group_key} ${row.leader_code} ${row.leader_name}`.toLowerCase().includes(search.trim().toLowerCase())
  )).sort((left, right) => compareRows(left, right, sortKey, sortDirection)), [compatibleRows, search, sortDirection, sortKey]);

  useEffect(() => {
    if (typeof window === "undefined") return;
    const params = new URLSearchParams(window.location.search);
    if (search.trim()) params.set("q", search.trim()); else params.delete("q");
    params.set("sort", sortKey);
    params.set("dir", sortDirection);
    const query = params.toString();
    window.history.replaceState(window.history.state, "", `${window.location.pathname}${query ? `?${query}` : ""}${window.location.hash}`);
  }, [search, sortDirection, sortKey]);

  useEffect(() => {
    const restore = () => {
      setSearch(new URLSearchParams(window.location.search).get("q") ?? "");
      setSortKey(initialSortKey());
      setSortDirection(initialDirection());
    };
    window.addEventListener("popstate", restore);
    return () => window.removeEventListener("popstate", restore);
  }, []);

  const handleSort = (key: SortKey) => {
    if (key === sortKey) {
      setSortDirection((current) => current === "asc" ? "desc" : "asc");
      return;
    }
    setSortKey(key);
    setSortDirection(key === "score" || key === "lag" ? "desc" : "asc");
  };

  return <section className="rs-workspace daily-lead-lag-workspace">
    <div className="rs-toolbar">
      <label>검색 <input type="search" aria-label="선행·후행 검색" value={search} onChange={(event) => setSearch(event.target.value)} placeholder="종목·업종·선행주" /></label>
      <label className="daily-lead-lag-mobile-sort">정렬
        <select aria-label="선행·후행 정렬 기준" value={sortKey} onChange={(event) => handleSort(event.target.value as SortKey)}>
          {Object.entries(mobileSortLabels).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
        </select>
        <button type="button" onClick={() => setSortDirection((current) => current === "asc" ? "desc" : "asc")}>{sortDirection === "asc" ? "오름차순" : "내림차순"}</button>
      </label>
    </div>
    {isLoading ? <p role="status">자료를 불러오는 중입니다.</p> : error || !compatibleRows.length ? <p role="status">선행·후행 관계 자료를 준비 중입니다.</p> : !selected.length ? <p role="status">검색 조건에 맞는 종목이 없습니다.</p> : <>
      <div className="daily-lead-lag-table daily-lead-lag-desktop" data-screen="lead-lag-desktop">
        <table className="rs-table"><thead><tr>
          <th><SortHeader sortKey="name" activeKey={sortKey} direction={sortDirection} onSort={handleSort}>종목</SortHeader></th>
          <th><SortHeader sortKey="industry" activeKey={sortKey} direction={sortDirection} onSort={handleSort}>업종</SortHeader></th>
          <th><SortHeader sortKey="leader" activeKey={sortKey} direction={sortDirection} onSort={handleSort}>선행주</SortHeader></th>
          <th><SortHeader sortKey="lag" activeKey={sortKey} direction={sortDirection} onSort={handleSort}>시차</SortHeader></th>
          <th><SortHeader sortKey="status" activeKey={sortKey} direction={sortDirection} onSort={handleSort}>현재 단계</SortHeader></th>
          <th><SortHeader sortKey="score" activeKey={sortKey} direction={sortDirection} onSort={handleSort}>관계점수</SortHeader></th>
        </tr></thead><tbody>{selected.map((row) => <tr key={row.code}>
          <td><div className="rs-table-stock"><a href={`/stocks/${row.code}`}>{row.name}</a><span>{row.code}</span></div></td>
          <td>{industryLabel(row)}</td>
          <td>{row.leader_code ? <a href={`/stocks/${row.leader_code}`}>{leaderLabel(row)}</a> : leaderLabel(row)}</td>
          <td className="is-numeric">{lagLabel(row)}</td>
          <td>{statusLabel(row)}</td>
          <td className="is-numeric daily-lead-lag-score"><strong>{scoreFor(row)?.toFixed(1) ?? "—"}</strong></td>
        </tr>)}</tbody></table>
      </div>
      <div className="daily-lead-lag-mobile" data-screen="lead-lag-mobile">
        {selected.map((row) => <article key={row.code} className="daily-lead-lag-mobile-row">
          <header><div className="rs-table-stock"><a href={`/stocks/${row.code}`}>{row.name}</a><span>{row.code} · {industryLabel(row)}</span></div><div className="daily-lead-lag-score"><strong>{scoreFor(row)?.toFixed(1) ?? "—"}</strong></div></header>
          <dl className="daily-lead-lag-mobile-grid">
            <div><dt>선행주</dt><dd>{row.leader_code ? <a href={`/stocks/${row.leader_code}`}>{leaderLabel(row)}</a> : leaderLabel(row)}</dd></div>
            <div><dt>시차</dt><dd>{lagLabel(row)}</dd></div>
            <div><dt>현재 단계</dt><dd>{statusLabel(row)}</dd></div>
          </dl>
        </article>)}
      </div>
    </>}
  </section>;
}
