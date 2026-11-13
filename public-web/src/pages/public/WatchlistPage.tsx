import { useEffect, useMemo, useRef, useState } from "react";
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
const normalized = (value: string) => value.normalize("NFKC").trim().toLocaleLowerCase();
const number = (value: unknown): number | null => typeof value === "number" && Number.isFinite(value) ? value : null;
const priceLabel = (value: number | null) => value === null ? "—" : value.toLocaleString("ko-KR");

export function WatchlistPage() {
  const { watchlist, error, addWatchlist, removeWatchlist } = useBrowserResearch();
  const snapshot = useQuery({ queryKey: PUBLIC_SCAN_SNAPSHOT_QUERY_KEY, queryFn: fetchScannerSnapshot });
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(1);
  const [selected, setSelected] = useState("");
  const [adding, setAdding] = useState(false);
  const [addQuery, setAddQuery] = useState("");
  const [undo, setUndo] = useState<{ code: string; name: string } | null>(null);
  const addRef = useRef<HTMLInputElement>(null);
  const detailRef = useRef<HTMLElement>(null);
  const rowsByCode = useMemo(() => new Map(snapshot.data?.rows.map(row => [row.code, row]) ?? []), [snapshot.data]);
  const visibleCodes = watchlist.filter(code => !query.trim() || normalized(`${code} ${rowsByCode.get(code)?.name || ""}`).includes(normalized(query)));
  const pageCount = Math.max(1, Math.ceil(visibleCodes.length / PAGE_SIZE));
  const currentPage = Math.min(page, pageCount);
  const pageCodes = visibleCodes.slice((currentPage - 1) * PAGE_SIZE, currentPage * PAGE_SIZE);
  const activeCode = watchlist.includes(selected) ? selected : watchlist[0] || "";
  const quoteQueries = useQueries({ queries: pageCodes.map(code => ({
    queryKey: ["public", "stock-chart", code, 240], queryFn: () => fetchStockChart(code, 240),
    staleTime: 5 * 60_000, retry: false,
  })) });
  const addChoices = useMemo(() => {
    if (!addQuery.trim()) return [];
    const term = normalized(addQuery);
    return (snapshot.data?.rows ?? []).filter(row => normalized(`${row.code} ${row.name}`).includes(term)).slice(0, 8);
  }, [snapshot.data, addQuery]);
  useEffect(() => { if (adding) addRef.current?.focus(); }, [adding]);
  const choose = (code: string) => {
    setSelected(code);
    if (window.matchMedia("(max-width: 860px)").matches) {
      window.requestAnimationFrame(() => detailRef.current?.scrollIntoView({ block: "start" }));
    }
  };
  const add = (code: string) => {
    if (addWatchlist(code)) { setSelected(code); setAddQuery(""); setAdding(false); setQuery(""); setPage(1); }
  };

  return <main className="watchlist-window">
    <PageMeta title="관심종목 | K Stock" description="저장한 관심종목의 차트와 종목 정보를 확인하세요." canonicalPath="/watchlist" robots="noindex,nofollow" />
    <header className="watchlist-window-header">
      <h1 id="watchlist-list-heading" tabIndex={-1}>관심종목 <span>{watchlist.length.toLocaleString("ko-KR")}</span></h1>
      <label className="watchlist-search"><span className="watchlist-sr-only">관심종목 목록에서 찾기</span>
        <input type="search" placeholder="목록에서 찾기" value={query} onChange={event => { setQuery(event.target.value); setPage(1); }} />
      </label>
      <button type="button" aria-expanded={adding} aria-controls="watchlist-add" onClick={() => setAdding(value => !value)}>+ 종목 추가</button>
    </header>
    {adding && <section id="watchlist-add" className="watchlist-add" aria-label="관심종목 추가">
      <label><span>추가할 종목</span><input ref={addRef} type="search" value={addQuery} placeholder="종목명 또는 6자리 코드" onChange={event => setAddQuery(event.target.value)} /></label>
      <button type="button" onClick={() => setAdding(false)}>닫기</button>
      {addChoices.length > 0 ? <ul>{addChoices.map(row => <li key={row.code}><button type="button" onClick={() => add(row.code)}>
        <strong>{row.name}</strong><span>{row.code}</span><span>{watchlist.includes(row.code) ? "선택" : "추가"}</span>
      </button></li>)}</ul> : addQuery.trim() && !snapshot.isPending ? <p role="status">일치하는 종목이 없습니다.</p> : null}
    </section>}
    {error && <p className="watchlist-status" role="alert">{error}</p>}
    {snapshot.isError && <div className="watchlist-status" role="status">종목 정보를 불러오지 못했습니다. <button type="button" onClick={() => { void snapshot.refetch(); }}>다시 불러오기</button></div>}
    {undo && <div className="watchlist-status" role="status"><span>{undo.name} 관심종목을 해제했습니다.</span>
      <button type="button" onClick={() => { if (addWatchlist(undo.code)) { setUndo(null); setSelected(undo.code); } }}>실행 취소</button>
    </div>}
    <div className="watchlist-workspace">
      <section className="watchlist-list" aria-label="저장한 관심종목">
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
        </> : <p className="watchlist-empty">관심종목이 없습니다.</p>}
      </section>
      <section ref={detailRef} className="watchlist-detail" id="watchlist-stock-detail" aria-label="선택한 관심종목 상세">
        {activeCode ? <StockDetailPage key={activeCode} code={activeCode} embedded onExit={() => document.getElementById("watchlist-list-heading")?.focus()} /> : <p className="watchlist-empty">종목을 추가하면 차트와 종목 정보를 볼 수 있습니다.</p>}
      </section>
    </div>
  </main>;
}
