import { LEAD_LAG_SCORE_HELP } from "../utils/publicChartScoreHelp";
import { leadLagExplanation, LEAD_LAG_FORMULA } from "../utils/publicScoreExplanation";
import { ScoreExplanationRows, PublicScoreExplanation } from "./PublicScoreExplanation";
import { MobileResearchRow } from "./MobileResearchRow";
import { useCallback, useEffect, useMemo, useState, type CSSProperties, type ReactNode } from "react";
import type { PublicSignalRow } from "../types/publicSignals";
import { DAILY_LEAD_LAG_SCORE_VERSION } from "../utils/dailyLeadLagScore";
import { PublicInfoHint } from "./PublicInfoHint";
import { PublicControlShell } from "./PublicControlShell";
import { PublicPagination, PUBLIC_LIST_PAGE_SIZE } from "./PublicPagination";
import { ResizableTableHeader, useResizableTableColumns, type ResizableColumnSpec } from "./ResizableTableHeader";
import { correlationForRow } from "./LeadLagExampleChart";
import { LeadLagComparisonDialog, type LeadLagComparisonLoader } from "./LeadLagComparisonDialog";

type SortKey = "name" | "industry" | "leader" | "lag" | "correlation" | "status" | "score";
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

const statusOrder: Record<string, number> = Object.fromEntries(
  Object.keys(statusLabels).map((status, index) => [status, index]),
);

const mobileSortLabels: Record<SortKey, string> = {
  name: "종목",
  industry: "업종",
  leader: "선행주",
  lag: "시차",
  correlation: "R",
  status: "현재 단계",
  score: "관계점수",
};

const DAILY_LEAD_LAG_COLUMNS: ResizableColumnSpec[] = [
  { key: "code", initialWidth: 68, minWidth: 68, maxWidth: 180 },
  { key: "stock", initialWidth: 152, minWidth: 128, maxWidth: 320 },
  { key: "industry", initialWidth: 136, minWidth: 112, maxWidth: 420 },
  { key: "leader", initialWidth: 136, minWidth: 126, maxWidth: 320 },
  { key: "lag", initialWidth: 80, minWidth: 80, maxWidth: 240 },
  { key: "correlation", initialWidth: 64, minWidth: 64, maxWidth: 160 },
  { key: "status", initialWidth: 124, minWidth: 112, maxWidth: 280 },
  { key: "score", initialWidth: 100, minWidth: 100, maxWidth: 280 },
  { key: "comparison", initialWidth: 76, minWidth: 76, maxWidth: 76 },
];

function metricHelp(meaning: string, formula: ReactNode, example: string, limit: string) {
  return (
    <>
      <p><strong>뜻</strong> {meaning}</p>
      <p><strong>계산식</strong> {formula}</p>
      <p><strong>예시</strong> {example}</p>
      <p><strong>해석 제한</strong> {limit}</p>
    </>
  );
}

const DAILY_LEAD_LAG_HELP: Record<string, ReactNode> = {
  correlation: "선택된 시차에서 선행주와 후행주의 업종조정 수익률을 비교한 상관계수입니다.",
  stock: metricHelp(
    "종목명과 거래소 종목코드입니다.",
    "별도 계산 없이 공개 스냅샷의 종목 정보를 표시합니다.",
    "종목명을 누르면 같은 종목의 상세 차트로 이동합니다.",
    "표 순서만으로 매수 우선순위를 뜻하지 않습니다.",
  ),
  industry: metricHelp(
    "같은 업종 안에서 시장 공통 움직임을 덜어낸 뒤 종목끼리 비교합니다.",
    "업종조정 수익률 = 종목 일별 수익률 - 같은 업종의 일별 중간 수익률",
    "종목이 +3%, 업종 중간값이 +1%면 업종조정 수익률은 +2%입니다.",
    "업종 분류 안의 상대 비교이며 시장 전체 위험을 제거한 값은 아닙니다.",
  ),
  leader: metricHelp(
    "해당 종목보다 먼저 움직인 관계가 과거 자료에서 확인된 기준 종목입니다.",
    "선행점수 = 현재 강도 × 50% + 과거 선행관계 × 50%",
    "현재 강도 70점, 과거 선행관계 60점이면 선행점수는 65점입니다.",
    "통계적 선후 관계이며 인과관계나 향후 상승을 보장하지 않습니다.",
  ),
  lag: metricHelp(
    "선행주 움직임 뒤 후행주가 가장 비슷하게 움직였던 거래일 간격입니다.",
    "시차 = 1~5거래일 중 선행주와 후행주의 업종조정 수익률 양의 상관이 가장 큰 시차이며, 동률이면 더 짧은 시차를 선택합니다.",
    "1일 0.21, 2일 0.38, 3일 0.31이면 시차는 2거래일입니다.",
    "일봉 과거 관계이며 원인·결과나 정확한 반응 날짜를 확정하지 않습니다.",
  ),
  status: (
    <>
      <p><strong>뜻</strong> 지금 선행·후행 관계가 어느 단계인지 보여줍니다.</p>
      <p><strong>단계 기준</strong> 과거 관계가 유효할 때 격차 지표가 양수이고 후행주의 최신 업종조정 수익률이 직전 3거래일 평균보다 높으면 반응 시작, 그렇지 않으면 후행 대기입니다. 주가가 하락한 날에도 반응 시작으로 표시될 수 있습니다. 격차 지표가 0 이하이면 반응 완료입니다.</p>
      <p><strong>관계 미확인</strong> 과거 관계가 기준에 미달했습니다. <strong>관계 이탈</strong> 과거 기준을 통과한 관계의 최근 연결이 약해졌습니다.</p>
      <p><strong>예시</strong> 선행주가 먼저 오른 뒤 후행주의 최근 반응도 양수로 바뀌면 ‘후행 반응 시작’으로 표시합니다.</p>
      <p><strong>오름차순</strong> 선행주 → 후행 대기 → 후행 반응 시작 → 후행 반응 완료 → 관계 이탈 → 관계 미확인 → 표본 부족 순서입니다. 내림차순은 역순입니다.</p>
      <p><strong>해석 제한</strong> 후행 대기와 후행 반응 시작만 확인된 후행점수로 인정하며, 단계명은 매수 지시가 아닙니다.</p>
    </>
  ),
  score: LEAD_LAG_SCORE_HELP,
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
  if (key === "correlation") return correlationForRow(row);
  if (key === "status") return statusOrder[row.lead_lag_status ?? ""] ?? statusOrder.relationship_unconfirmed;
  return scoreFor(row);
}

function compareRows(left: PublicSignalRow, right: PublicSignalRow, key: SortKey, direction: SortDirection) {
  const a = valueFor(left, key);
  const b = valueFor(right, key);
  if (a === null && b === null) return left.code.localeCompare(right.code);
  if (a === null) return 1;
  if (b === null) return -1;
  const compared = typeof a === "number" && typeof b === "number" ? a - b : String(a).localeCompare(String(b), "ko");
  // Within one stage/industry/leader, show the strongest relationship first.
  const tie = key === "score" ? 0 : (scoreFor(right) ?? Number.NEGATIVE_INFINITY) - (scoreFor(left) ?? Number.NEGATIVE_INFINITY);
  return (direction === "asc" ? compared : -compared) || tie || left.code.localeCompare(right.code);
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

export function DailyLeadLagWorkspace({ rows, initialSearch = "", isLoading, error, onRetry, loadComparison }: {
  rows: PublicSignalRow[]; initialSearch?: string; isLoading?: boolean; error?: boolean; onRetry?: () => void; loadComparison?: LeadLagComparisonLoader;
}) {
  const [search, setSearch] = useState(initialSearch);
  const [sortKey, setSortKey] = useState<SortKey>(initialSortKey);
  const [sortDirection, setSortDirection] = useState<SortDirection>(initialDirection);
  const [pageIndex, setPageIndex] = useState(0);
  const [comparisonRow, setComparisonRow] = useState<PublicSignalRow | null>(null);
  const compatibleRows = useMemo(() => rows.filter((row) => row.rs_scoring_version === DAILY_LEAD_LAG_SCORE_VERSION), [rows]);
  const leadersWithFollowers = useMemo(() => new Set(compatibleRows
    .filter(row => row.leader_code && row.code !== row.leader_code && !isLeader(row))
    .map(row => row.leader_code)), [compatibleRows]);
  const selected = useMemo(() => compatibleRows.filter((row) => (
    `${row.code} ${row.name} ${row.group_key} ${row.rs_group_key} ${row.leader_code} ${row.leader_name}`.toLowerCase().includes(search.trim().toLowerCase())
  )).sort((left, right) => compareRows(left, right, sortKey, sortDirection)), [compatibleRows, search, sortDirection, sortKey]);
  const resizable = useResizableTableColumns(DAILY_LEAD_LAG_COLUMNS);
  const pageCount = Math.ceil(selected.length / PUBLIC_LIST_PAGE_SIZE);
  const safePage = Math.max(0, Math.min(pageIndex, pageCount - 1));
  const visibleRows = selected.slice(safePage * PUBLIC_LIST_PAGE_SIZE, (safePage + 1) * PUBLIC_LIST_PAGE_SIZE);
  const followers = useMemo(() => comparisonRow && isLeader(comparisonRow)
    ? compatibleRows.filter(row => row.code !== comparisonRow.code && row.leader_code === comparisonRow.code && !isLeader(row))
      .sort((left, right) => compareRows(left, right, "score", "desc")) : [], [compatibleRows, comparisonRow]);
  const closeComparison = useCallback(() => setComparisonRow(null), []);
  const comparisonButton = (row: PublicSignalRow, useLeaderName = false) => <button
    type="button"
    className={useLeaderName ? "lead-lag-compare-button lead-lag-leader-button" : "lead-lag-compare-button"}
    aria-label={`${row.name} ${useLeaderName ? "후행주 선택" : "비교"}`}
    aria-haspopup="dialog"
    onClick={() => setComparisonRow(row)}
  >{useLeaderName ? leaderLabel(row) : "비교"}</button>;
  const leaderContent = (row: PublicSignalRow) => isLeader(row) && leadersWithFollowers.has(row.code)
    ? comparisonButton(row, true)
    : row.leader_code ? <a href={`/stocks/${row.leader_code}`} title={leaderLabel(row)}>{leaderLabel(row)}</a> : leaderLabel(row);

  useEffect(() => { setPageIndex(0); }, [search, sortKey, sortDirection]);
  useEffect(() => {
    setPageIndex((current) => Math.max(0, Math.min(current, pageCount - 1)));
  }, [pageCount]);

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
    setSortDirection(key === "score" || key === "lag" || key === "correlation" ? "desc" : "asc");
  };
  const renderHeader = (columnKey: string, sort: SortKey, label: string) => {
    const spec = DAILY_LEAD_LAG_COLUMNS.find((column) => column.key === columnKey);
    return <ResizableTableHeader
      columnKey={columnKey}
      label={label}
      help={DAILY_LEAD_LAG_HELP[columnKey]}
      className={columnKey === "lag" || columnKey === "score" || columnKey === "correlation" ? "is-numeric" : undefined}
      width={resizable.widthFor(columnKey)}
      minWidth={spec?.minWidth}
      maxWidth={spec?.maxWidth}
      onResizeStart={(event) => resizable.startResize(columnKey, event)}
      onResizeKeyDown={(event) => resizable.handleResizeKeyDown(columnKey, event)}
      onResetWidth={() => resizable.resetWidth(columnKey)}
    >
      <SortHeader sortKey={sort} activeKey={sortKey} direction={sortDirection} onSort={handleSort}>{label}</SortHeader>
    </ResizableTableHeader>;
  };

  return <section className="rs-workspace daily-lead-lag-workspace">
    <PublicControlShell
      className="ranking-control-shell"
      search={<label className="ranking-search-field"><span>검색</span><input type="search" aria-label="선행·후행 검색" value={search} onChange={(event) => setSearch(event.target.value)} placeholder="종목명·코드·업종·선행주 검색" /></label>}
      meta={<span>선행·후행{!isLoading && !error ? ` 검색 결과 ${selected.length.toLocaleString("ko-KR")}종목` : ""}</span>}
      mobileSort={<div className="mobile-list-toolbar"><div className="daily-lead-lag-mobile-sort">
        <select aria-label="선행·후행 정렬 기준" value={sortKey} onChange={(event) => handleSort(event.target.value as SortKey)}>
          {Object.entries(mobileSortLabels).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
        </select>
        <button type="button" onClick={() => setSortDirection((current) => current === "asc" ? "desc" : "asc")}>{sortDirection === "asc" ? "오름차순" : "내림차순"}</button>
      </div><PublicInfoHint label="관계점수" detail={DAILY_LEAD_LAG_HELP.score}>ⓘ</PublicInfoHint></div>}
    />
    {isLoading ? <p role="status">자료를 불러오는 중입니다.</p> : error ? <div role="status"><p>선행·후행 자료를 불러오지 못했습니다.</p>{onRetry && <button type="button" onClick={onRetry}>다시 불러오기</button>}</div> : !compatibleRows.length ? <p role="status">선행·후행 관계 자료를 준비 중입니다.</p> : !selected.length ? <p role="status">검색 조건에 맞는 종목이 없습니다.</p> : <>
      <div className="daily-lead-lag-table daily-lead-lag-desktop" data-screen="lead-lag-desktop">
        <table className="rs-table is-resizable-data-table" style={{ ...resizable.tableStyle, "--ranking-code-width": `${resizable.widthFor("code")}px` } as CSSProperties}>
          <colgroup>{DAILY_LEAD_LAG_COLUMNS.map((column) => <col key={column.key} style={{ width: resizable.widthFor(column.key) }} />)}</colgroup>
          <thead><tr>
            <ResizableTableHeader columnKey="code" label="코드" help="거래소 종목코드입니다." width={resizable.widthFor("code")} onResizeStart={(event) => resizable.startResize("code", event)} onResizeKeyDown={(event) => resizable.handleResizeKeyDown("code", event)} onResetWidth={() => resizable.resetWidth("code")} />
            {renderHeader("stock", "name", "종목")}
            {renderHeader("industry", "industry", "업종")}
            {renderHeader("leader", "leader", "선행주")}
            {renderHeader("lag", "lag", "시차")}
            {renderHeader("correlation", "correlation", "R")}
            {renderHeader("status", "status", "현재 단계")}
            {renderHeader("score", "score", "관계점수")}
            <th scope="col" className="lead-lag-comparison-cell" aria-label="종목 비교" />
          </tr></thead><tbody>{visibleRows.map((row) => <tr key={row.code}>
            <td className="ranking-code"><a href={`/stocks/${row.code}`}>{row.code}</a></td>
            <td><div className="rs-table-stock"><a href={`/stocks/${row.code}`} title={row.name}>{row.name}</a></div></td>
            <td><span className="ranking-industry-label" title={industryLabel(row)}>{industryLabel(row)}</span></td>
            <td>{leaderContent(row)}</td>
            <td className="is-numeric">{lagLabel(row)}</td>
            <td className="is-numeric">{correlationForRow(row)?.toFixed(2) ?? "—"}</td>
            <td>{statusLabel(row)}</td>
            <td className="is-numeric daily-lead-lag-score"><PublicInfoHint label="선행·후행 점수 근거" detail={<div className="scanner-score-detail"><ScoreExplanationRows rows={leadLagExplanation(row)} /></div>}><strong>{scoreFor(row)?.toFixed(1) ?? "—"}</strong></PublicInfoHint></td>
            <td className="lead-lag-comparison-cell">{comparisonButton(row)}</td>
          </tr>)}</tbody>
        </table>
      </div>
      <div className="daily-lead-lag-mobile" data-screen="lead-lag-mobile">
        {visibleRows.map((row) => <MobileResearchRow key={row.code} name={row.name || row.code}
          chartLink={<a href={`/stocks/${row.code}`} />}
          value={<>{scoreFor(row)?.toFixed(1) ?? "미관측"}{sortKey !== "score" ? <small className="mobile-research-value-label">관계점수</small> : null}</>} valueLabel="관계점수"
          secondary={<>{leaderLabel(row)} {isLeader(row) ? "기준주" : `선행 · ${lagLabel(row)} · R ${correlationForRow(row)?.toFixed(2) ?? "—"}`}</>}
          status={statusLabel(row)} leadingAction={comparisonButton(row)} action={<a href={`/stocks/${row.code}`}>상세 차트 <span aria-hidden="true">→</span></a>}>
          <dl className="mobile-research-metrics">
            <div><dt>종목코드</dt><dd>{row.code}</dd></div>
            <div><dt>업종</dt><dd>{industryLabel(row)}</dd></div>
            <div><dt><PublicInfoHint label="선행주" detail={DAILY_LEAD_LAG_HELP.leader}>선행주 ⓘ</PublicInfoHint></dt><dd>{leaderContent(row)}</dd></div>
            <div><dt><PublicInfoHint label="시차" detail={DAILY_LEAD_LAG_HELP.lag}>시차 ⓘ</PublicInfoHint></dt><dd>{lagLabel(row)}</dd></div>
            <div><dt><PublicInfoHint label="R" detail={DAILY_LEAD_LAG_HELP.correlation}>R ⓘ</PublicInfoHint></dt><dd>{correlationForRow(row)?.toFixed(2) ?? "—"}</dd></div>
            <div><dt><PublicInfoHint label="현재 단계" detail={DAILY_LEAD_LAG_HELP.status}>현재 단계 ⓘ</PublicInfoHint></dt><dd>{statusLabel(row)}</dd></div>
          </dl>
          <PublicScoreExplanation title="선행·후행 점수 근거" rows={leadLagExplanation(row)} detail={LEAD_LAG_FORMULA} />
        </MobileResearchRow>)}
      </div>
      <PublicPagination pageIndex={safePage} pageCount={pageCount} onSelect={setPageIndex} label="선행·후행 페이지 이동" />
    </>}
    {comparisonRow && <LeadLagComparisonDialog key={comparisonRow.code} row={comparisonRow} followers={followers} loadComparison={loadComparison} onClose={closeComparison} />}
  </section>;
}
