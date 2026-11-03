import { useMemo, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { StockPriceChart } from "@shared/components/StockPriceChart";
import { aggregateChart, INTERVAL_LABELS, type ChartInterval, type PeriodCandle } from "@shared/components/chartTimeframe";
import type { PublicStockChart } from "@shared/types/publicStocks";
import { PublicInfoHint } from "@shared/components/PublicInfoHint";
import { fetchStockChart } from "../../api/stocksApi";
import { fetchChartHistory, fetchHistoryManifest } from "../../api/chartHistory";
import { fetchScannerSnapshot, PUBLIC_SCAN_SNAPSHOT_QUERY_KEY } from "../../api/signalsApi";
import { displayPatternDate } from "./patternPresentation";
import { chartUntil } from "./asOfView";

/** A second chart reuses verified public history, without a second score/search rail. */
export function SplitChartPane({ primaryCode, primaryName, primaryChart, primaryHistoryStatus, onPrimaryRetry, calendar, mobile, asOf, onClose }: {
  primaryCode: string; primaryName: string; primaryChart: PublicStockChart | null | undefined;
  primaryHistoryStatus?: "loading" | "ready" | "failed"; onPrimaryRetry?: () => void;
  calendar: Parameters<typeof aggregateChart>[2]; mobile: boolean; asOf?: string | null; onClose: () => void;
}) {
  const [code, setCode] = useState(primaryCode);
  const [interval, setInterval] = useState<ChartInterval>("week");
  const [query, setQuery] = useState("");
  const [period, setPeriod] = useState(120);
  const picker = useRef<HTMLDetailsElement>(null);
  const sameStock = code === primaryCode;
  const scanner = useQuery({ queryKey: PUBLIC_SCAN_SNAPSHOT_QUERY_KEY, queryFn: fetchScannerSnapshot, staleTime: 60_000, retry: false });
  const recent = useQuery({ queryKey: ["public", "stock-chart", code, 240], queryFn: () => fetchStockChart(code, 240), enabled: !sameStock, retry: false });
  const manifest = useQuery({ queryKey: ["public", "history-manifest"], queryFn: fetchHistoryManifest, staleTime: 60_000, retry: false });
  const descriptor = manifest.data?.chart_history?.stocks?.[code];
  const history = useQuery({ queryKey: ["public", "chart-history", code, descriptor?.sha256, recent.data?.candles],
    queryFn: ({ signal }) => fetchChartHistory(code, descriptor!, recent.data!, signal),
    enabled: !sameStock && Boolean(descriptor && recent.data?.candles?.length), staleTime: Infinity, gcTime: 300_000, retry: false });
  // The comparison follows the main chart's past-date view.
  const source = chartUntil(sameStock ? primaryChart : history.data || recent.data, asOf);
  const name = sameStock ? primaryName : scanner.data?.rows.find(row => row.code === code)?.name || source?.name || code;
  const chart = useMemo(() => interval === "day" ? source : aggregateChart(source || {}, interval, calendar), [source, interval, calendar]);
  const status = sameStock ? primaryHistoryStatus : history.isError ? "failed" : descriptor ? history.data ? "ready" : "loading" : undefined;
  const last = chart?.candles?.slice(-1)[0] as PeriodCandle | undefined;
  const rows = (scanner.data?.rows || []).filter(row => !query.trim() || `${row.code} ${row.name}`.toLowerCase().includes(query.trim().toLowerCase())).slice(0, 15);
  function selectStock(next: string) { setCode(next); setQuery(""); if (picker.current) picker.current.open = false; }
  return <section className="stock-full-chart-canvas chart-comparison-pane" aria-label="비교 차트">
    <header className="chart-comparison-header">
      <details className="chart-comparison-picker" ref={picker}>
        <summary aria-label="비교 종목 선택">{name}</summary>
        <div className="chart-comparison-options">
          <input type="search" aria-label="비교 종목 검색" placeholder="종목명 또는 코드" value={query} onChange={event => setQuery(event.target.value)} />
          <button type="button" onClick={() => selectStock(primaryCode)}>현재 종목 ({primaryCode})</button>
          {rows.map(row => <button key={row.code} type="button" onClick={() => selectStock(row.code)}>{row.name} <small>{row.code}</small></button>)}
          {scanner.isError ? <button type="button" onClick={() => void scanner.refetch()}>종목 목록 다시 불러오기</button> : scanner.isPending ? <span>종목 불러오는 중…</span> : !rows.length ? <span>일치하는 종목이 없습니다.</span> : null}
        </div>
      </details>
      <div className="chart-interval-controls"><select aria-label="비교 봉 간격" value={interval} onChange={event => setInterval(event.target.value as ChartInterval)}>
        {Object.entries(INTERVAL_LABELS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
      </select></div>
      <PublicInfoHint label="비교 차트" detail="같은 종목의 다른 봉이나 다른 종목을 나란히 봅니다. 여기서 종목과 봉을 고르세요. 가격 축·확대·지표는 각 차트에서 따로 조절하며, 가격을 같은 비율로 맞춘 수익률 비교는 아닙니다. 모바일은 위아래로 표시합니다. 검색결과와 차트분석은 원래 종목에 연결되고, 닫으면 비교 설정은 초기화됩니다.">ⓘ</PublicInfoHint>
      <button type="button" aria-label="비교 닫기" title="비교 닫기" onClick={onClose}>×</button>
    </header>
    {source?.candles?.length ? <StockPriceChart key={`comparison:${code}:${interval}`} chart={chart}
      candleLabel={INTERVAL_LABELS[interval]} stockCode={`comparison:${code}:${interval}`} annotationsEnabled
      persistPreferences={false} workspaceMode mobileMode={mobile} activePeriod={period} onPeriodChange={setPeriod}
      availableWindows={[60, 120, 240]} historyStatus={status} onHistoryRetry={sameStock ? onPrimaryRetry : () => { void manifest.refetch(); void history.refetch(); }}
      plotLegend={<><div className="chart-stock-heading"><strong>{name}</strong><span>{code} · {INTERVAL_LABELS[interval]}</span></div>
        {last ? <span className="chart-period-status">{interval === "day" ? `${displayPatternDate(last.date)} 종가` : `${displayPatternDate(last.periodStart)}~${displayPatternDate(last.periodEnd)} · ${last.complete ? "마감" : "마감 전 · 수록 자료 기준"}`}</span> : null}</>} />
      : <div className="stock-full-chart-loading" role="status">{!sameStock && recent.isPending ? "비교 차트 불러오는 중…" : <><span>{recent.isError || history.isError ? "비교 차트를 불러오지 못했습니다." : "표시할 가격 자료가 없습니다."}</span><button type="button" onClick={sameStock ? onPrimaryRetry : () => { void recent.refetch(); void manifest.refetch(); }}>다시 불러오기</button></>}</div>}
  </section>;
}
