import { useEffect, useMemo, useRef, useState, type CSSProperties, type KeyboardEvent, type PointerEvent } from "react";
import { useQueries, useQuery } from "@tanstack/react-query";
import { PageMeta } from "../../app/PageMeta";
import { fetchScannerSnapshot, PUBLIC_SCAN_SNAPSHOT_QUERY_KEY } from "../../api/signalsApi";
import { fetchStockChart } from "../../api/stocksApi";
import { scannerIndustryLabel } from "../../features/publicComparisonIndustry";
import { publicIndustryKey } from "../../features/publicIndustry";
import { useBrowserResearch } from "../../features/savedResearch/useBrowserResearch";
import { StockDetailPage } from "./StockDetailPage";
import "../../styles/watchlist.css";

const PAGE_SIZE = 12;
const MIN_LIST_WIDTH = 260;
const MIN_DETAIL_WIDTH = 360;
const DIVIDER_WIDTH = 7;
const normalized = (value: string) => value.normalize("NFKC").trim().toLocaleLowerCase();
const number = (value: unknown): number | null => typeof value === "number" && Number.isFinite(value) ? value : null;
const priceLabel = (value: number | null) => value === null ? "—" : value.toLocaleString("ko-KR");

export function WatchlistPage() {
  const { watchlist, error, addWatchlist, removeWatchlist } = useBrowserResearch();
  const snapshot = useQuery({ queryKey: PUBLIC_SCAN_SNAPSHOT_QUERY_KEY, queryFn: fetchScannerSnapshot });
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(1);
  const [selected, setSelected] = useState("");
  const [listOpen, setListOpen] = useState(false);
  const [listWidth, setListWidth] = useState(360);
  const [workspaceWidth, setWorkspaceWidth] = useState(0);
  const [resizing, setResizing] = useState(false);
  const [undo, setUndo] = useState<{ code: string; name: string } | null>(null);
  const workspaceRef = useRef<HTMLDivElement>(null);
  const listToggleRef = useRef<HTMLButtonElement>(null);
  const detailRef = useRef<HTMLElement>(null);
  const resizeRef = useRef<{ pointerId: number; startX: number; startWidth: number } | null>(null);
  const maxListWidth = Math.max(MIN_LIST_WIDTH, Math.floor(workspaceWidth - MIN_DETAIL_WIDTH - DIVIDER_WIDTH));
  const clampWidth = (width: number) => Math.min(maxListWidth, Math.max(MIN_LIST_WIDTH, Math.round(width)));
  const displayedListWidth = clampWidth(listWidth);
  const rowsByCode = useMemo(() => new Map(snapshot.data?.rows.map(row => [row.code, row]) ?? []), [snapshot.data]);
  const visibleCodes = watchlist.filter(code => !query.trim() || normalized(`${code} ${rowsByCode.get(code)?.name || ""}`).includes(normalized(query)));
  const pageCount = Math.max(1, Math.ceil(visibleCodes.length / PAGE_SIZE));
  const currentPage = Math.min(page, pageCount);
  const pageCodes = visibleCodes.slice((currentPage - 1) * PAGE_SIZE, currentPage * PAGE_SIZE);
  const activeCode = watchlist.includes(selected) ? selected : watchlist[0] || "";
  const quoteQueries = useQueries({ queries: (listOpen ? pageCodes : []).map(code => ({
    queryKey: ["public", "stock-chart", code, 240], queryFn: () => fetchStockChart(code, 240),
    staleTime: 5 * 60_000, retry: false,
  })) });
  useEffect(() => {
    const element = workspaceRef.current;
    if (!element) return;
    const observer = new ResizeObserver(([entry]) => setWorkspaceWidth(entry.contentRect.width));
    observer.observe(element);
    return () => observer.disconnect();
  }, []);
  const choose = (code: string) => {
    setSelected(code);
    if (window.matchMedia("(max-width: 860px)").matches) {
      setListOpen(false);
      window.requestAnimationFrame(() => detailRef.current?.scrollIntoView({ block: "start" }));
    }
  };
  const startResize = (event: PointerEvent<HTMLDivElement>) => {
    if (event.button !== 0 || window.matchMedia("(max-width: 860px)").matches) return;
    event.preventDefault();
    resizeRef.current = { pointerId: event.pointerId, startX: event.clientX, startWidth: displayedListWidth };
    setResizing(true);
    event.currentTarget.setPointerCapture(event.pointerId);
  };
  const moveResize = (event: PointerEvent<HTMLDivElement>) => {
    const session = resizeRef.current;
    if (session?.pointerId === event.pointerId) setListWidth(clampWidth(session.startWidth + event.clientX - session.startX));
  };
  const finishResize = (event: PointerEvent<HTMLDivElement>) => {
    if (resizeRef.current?.pointerId !== event.pointerId) return;
    resizeRef.current = null;
    setResizing(false);
    if (event.currentTarget.hasPointerCapture(event.pointerId)) event.currentTarget.releasePointerCapture(event.pointerId);
  };
  const resizeWithKeyboard = (event: KeyboardEvent<HTMLDivElement>) => {
    const step = event.shiftKey ? 40 : 16;
    const width = event.key === "ArrowLeft" ? displayedListWidth - step : event.key === "ArrowRight" ? displayedListWidth + step
      : event.key === "Home" ? MIN_LIST_WIDTH : event.key === "End" ? maxListWidth : null;
    if (width === null) return;
    event.preventDefault();
    setListWidth(clampWidth(width));
  };

  return <main className="watchlist-window">
    <PageMeta title="관심종목 | K Stock" description="저장한 관심종목의 차트와 종목 정보를 확인하세요." canonicalPath="/watchlist" robots="noindex,nofollow" />
    <h1 className="watchlist-sr-only">관심종목</h1>
    {error && <p className="watchlist-status" role="alert">{error}</p>}
    {snapshot.isError && <div className="watchlist-status" role="status">종목 정보를 불러오지 못했습니다. <button type="button" onClick={() => { void snapshot.refetch(); }}>다시 불러오기</button></div>}
    {undo && <div className="watchlist-status" role="status"><span>{undo.name} 관심종목을 해제했습니다.</span>
      <button type="button" onClick={() => { if (addWatchlist(undo.code)) { setUndo(null); setSelected(undo.code); } }}>실행 취소</button>
    </div>}
    <div ref={workspaceRef} className={`watchlist-workspace${listOpen ? " is-list-open" : ""}${resizing ? " is-resizing" : ""}`}
      style={{ "--watchlist-list-width": `${displayedListWidth}px` } as CSSProperties}>
      <aside className="watchlist-list" aria-label="저장한 관심종목">
        <div className="watchlist-list-controls">
          <button ref={listToggleRef} type="button" className="watchlist-list-toggle" aria-controls="watchlist-list-body" aria-expanded={listOpen}
            aria-label={`관심종목 목록 ${listOpen ? "접기" : "펼치기"}`} title={`목록 ${listOpen ? "접기" : "펼치기"}`}
            onClick={() => setListOpen(value => !value)}><span aria-hidden="true">{listOpen ? "‹" : "›"}</span><span>목록</span><small>{watchlist.length.toLocaleString("ko-KR")}</small></button>
          {listOpen && <label className="watchlist-search"><span className="watchlist-sr-only">관심종목 목록에서 찾기</span>
            <input type="search" placeholder="목록 검색" value={query} onChange={event => { setQuery(event.target.value); setPage(1); }} />
          </label>}
        </div>
        <div id="watchlist-list-body" className="watchlist-list-body" hidden={!listOpen}>
        {watchlist.length ? <>
          <div className="watchlist-table-scroll"><table><thead><tr><th aria-label="관심종목" /><th>종목</th><th>종가</th><th>등락</th><th>산업군</th></tr></thead><tbody>
            {pageCodes.map((code, index) => {
              const row = rowsByCode.get(code), chart = quoteQueries[index]?.data;
              const candles = (chart?.candles ?? []).filter(candle => number(candle.close) !== null);
              const latest = candles[candles.length - 1], prior = candles[candles.length - 2];
              const close = number(latest?.close) ?? number(row?.current_price);
              const before = number(prior?.close);
              const move = close !== null && before !== null && before > 0 ? (close - before) / before * 100 : null;
              const industry = row ? scannerIndustryLabel(publicIndustryKey(row)) : "—";
              const name = row?.name || code;
              return <tr key={code} className={activeCode === code ? "is-selected" : undefined}>
                <td><button type="button" className="watchlist-star" aria-label={`${name} 관심종목 해제`} onClick={() => { if (removeWatchlist(code)) setUndo({ code, name }); }}>★</button></td>
                <td><button type="button" className="watchlist-stock" aria-pressed={activeCode === code} onClick={() => choose(code)}><strong>{name}</strong><small>{code}</small></button></td>
                <td>{priceLabel(close)}</td><td className={move === null ? undefined : move >= 0 ? "is-positive" : "is-negative"} title={latest?.date || undefined}>{move === null ? "—" : `${move > 0 ? "+" : ""}${move.toLocaleString("ko-KR", { maximumFractionDigits: 2 })}%`}</td>
                <td title={industry}>{industry}</td>
              </tr>;
            })}
          </tbody></table></div>
          {!visibleCodes.length && <p className="watchlist-empty" role="status">일치하는 관심종목이 없습니다.</p>}
          {pageCount > 1 && <nav className="watchlist-pagination" aria-label="관심종목 페이지"><button type="button" disabled={currentPage === 1} onClick={() => setPage(currentPage - 1)}>이전</button><span>{currentPage} / {pageCount}</span><button type="button" disabled={currentPage === pageCount} onClick={() => setPage(currentPage + 1)}>다음</button></nav>}
        </> : <p className="watchlist-empty">저장한 종목이 없습니다.</p>}
        </div>
      </aside>
      {listOpen && <div className={`watchlist-divider${resizing ? " is-resizing" : ""}`} role="separator" aria-label="관심종목 목록 너비 조절"
        aria-orientation="vertical" aria-valuemin={MIN_LIST_WIDTH} aria-valuemax={Math.round(maxListWidth)} aria-valuenow={displayedListWidth}
        aria-valuetext={`${displayedListWidth}px`} tabIndex={0} title="드래그·방향키"
        onPointerDown={startResize} onPointerMove={moveResize} onPointerUp={finishResize} onPointerCancel={finishResize}
        onLostPointerCapture={finishResize} onKeyDown={resizeWithKeyboard}><span aria-hidden="true" /></div>}
      <section ref={detailRef} className="watchlist-detail" id="watchlist-stock-detail" aria-label="선택한 관심종목 상세">
        {activeCode ? <StockDetailPage key={activeCode} code={activeCode} embedded onExit={() => { setListOpen(true); listToggleRef.current?.focus(); }} />
          : <p className="watchlist-empty">종목검색의 별표로 관심종목을 추가하세요. <a href="/" target="_blank" rel="noopener noreferrer">종목검색 열기</a></p>}
      </section>
    </div>
  </main>;
}
