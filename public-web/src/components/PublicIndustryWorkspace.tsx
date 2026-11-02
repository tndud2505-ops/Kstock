import { Fragment, useEffect, useLayoutEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";
import type { PublicLongTermBoard, PublicLongTermCandidate, PublicLongTermTaxonomy } from "@shared/types/publicLongterm";
import { normalizePublicLongTermBoard, normalizePublicLongTermTaxonomy } from "@shared/adapters/publicReadModels";
import { LONG_TERM_INDUSTRY_STATE_ORDER, LONG_TERM_INDUSTRY_STATE_PROFILES, type LongTermIndustryStateLabel } from "@shared/utils/longTermIndustryStates";
import { formatInteger, formatNumber } from "@shared/utils/formatters";
import { buildIndustryRows, normalizeIndustryGroupKey, type IndustryHelperRow } from "@shared/components/LongTermIndustryExplorer";
import { buildJudgmentMeta, buildSelectedIndustryTrend, buildStabilityProfile, candidateMatchesSearch, compareCandidatesBySort, isUnclassifiedIndustrySelection, normalizeCandidateSearch, volumeKeyword, type StockSortDirection, type StockSortKey } from "@shared/components/LongTermStockWorkspace";
import { PublicInfoHint } from "@shared/components/PublicInfoHint";
import { EmptyState } from "@shared/components/EmptyState";
import "./PublicIndustryWorkspace.css";

const HORIZONS = [
  { label: "1년", stock: "return_12m_pct", industry: "industryReturn12m", baseline: "baselineReturn12m", relative: "industry_excess_return_12m_pct" },
  { label: "6개월", stock: "return_6m_pct", industry: "industryReturn6m", baseline: "baselineReturn6m", relative: "industry_excess_return_6m_pct" },
  { label: "3개월", stock: "return_3m_pct", industry: "industryReturn3m", baseline: "baselineReturn3m", relative: "industry_excess_return_3m_pct" },
  { label: "1개월", stock: "return_1m_pct", industry: "industryReturn1m", baseline: "baselineReturn1m", relative: "industry_excess_return_1m_pct" },
  { label: "5일", stock: "return_5d_pct", industry: "industryReturn5d", baseline: "baselineReturn5d", relative: "industry_excess_return_5d_pct" },
] as const;

type ComparisonSeries = { key: "stock" | "industry" | "baseline"; label: string; values: Array<number | null> };
type StockControls = { search: string; subIndustry: string; sort: StockSortKey; direction: StockSortDirection };

function finite(value: number | null | undefined) {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function signed(value: number | null | undefined, unit = "") {
  const number = finite(value);
  if (number === null) return "미관측";
  // Keep a small observed difference visibly distinct from an exact zero.
  const text = number !== 0 && Math.abs(number) < .05 ? "<0.1" : formatNumber(Math.abs(number), 1);
  return `${number > 0 ? "+" : number < 0 ? "−" : ""}${text}${unit}`;
}

/** All three series are absolute percentage returns; excess returns belong only in the table. */
export function buildPublicIndustryComparisonSeries(row: IndustryHelperRow, stock?: PublicLongTermCandidate | null): ComparisonSeries[] {
  const series: ComparisonSeries[] = [
    { key: "industry", label: row.industry, values: HORIZONS.map(period => finite(row[period.industry])) },
    { key: "baseline", label: "전체 후보 평균", values: HORIZONS.map(period => finite(row[period.baseline])) },
  ];
  if (stock) series.unshift({ key: "stock", label: stock.name || stock.code, values: HORIZONS.map(period => finite(stock[period.stock])) });
  return series;
}

/** Restart the path after missing observations rather than inventing a zero or connecting the gap. */
export function publicIndustryComparisonPath(values: Array<number | null>, x: (index: number) => number, y: (value: number) => number) {
  let connected = false;
  return values.flatMap((value, index) => {
    if (value === null || !Number.isFinite(value)) { connected = false; return []; }
    const point = `${connected ? "L" : "M"}${x(index).toFixed(2)},${y(value).toFixed(2)}`;
    connected = true;
    return [point];
  }).join(" ");
}

function ReturnComparison({ row, stock, onClear }: { row: IndustryHelperRow; stock: PublicLongTermCandidate | null; onClear: () => void }) {
  const [activePeriod, setActivePeriod] = useState(3);
  const [plotWidth, setPlotWidth] = useState(900);
  const plotRef = useRef<SVGSVGElement>(null);
  useLayoutEffect(() => {
    const element = plotRef.current;
    if (!element) return;
    const resize = () => setPlotWidth(Math.max(280, element.getBoundingClientRect().width));
    resize();
    const observer = new ResizeObserver(resize);
    observer.observe(element);
    return () => observer.disconnect();
  }, []);
  const series = buildPublicIndustryComparisonSeries(row, stock);
  const observed = series.flatMap(line => line.values.filter((value): value is number => value !== null));
  const lower = Math.min(0, ...observed), upper = Math.max(0, ...observed);
  const roughStep = (upper - lower || 2) / 4;
  const magnitude = 10 ** Math.floor(Math.log10(roughStep));
  const step = ([1, 2, 2.5, 5, 10].find(multiplier => multiplier * magnitude >= roughStep) || 10) * magnitude;
  const min = Math.floor(lower / step) * step - (lower === upper ? step : 0);
  const max = Math.ceil(upper / step) * step + (lower === upper ? step : 0);
  const ticks = Array.from({ length: Math.round((max - min) / step) + 1 }, (_, index) => min + index * step);
  const compact = plotWidth < 500;
  const width = plotWidth, height = compact ? 190 : 224, left = compact ? 44 : 64, right = compact ? 10 : 22, top = 16, bottom = height - 40;
  const pointInset = compact ? 8 : 32;
  const x = (index: number) => left + pointInset + index * (width - left - right - pointInset * 2) / 4;
  const y = (value: number) => bottom - (value - min) / (max - min) * (bottom - top);
  const describe = (index: number) => `${HORIZONS[index].label}: ${series.map(line => `${line.label} ${signed(line.values[index], "%")}`).join(", ")}`;
  function onPeriodKeyDown(event: KeyboardEvent<SVGGElement>, index: number) {
    const next = event.key === "ArrowRight" ? Math.min(4, index + 1) : event.key === "ArrowLeft" ? Math.max(0, index - 1) : event.key === "Home" ? 0 : event.key === "End" ? 4 : index;
    if (["ArrowRight", "ArrowLeft", "Home", "End", "Enter", " "].includes(event.key)) {
      event.preventDefault();
      setActivePeriod(next);
      if (next !== index) (event.currentTarget.parentNode?.querySelector(`[data-period-index='${next}']`) as SVGGElement | null)?.focus();
    }
  }
  return <section className="public-industry-chart" aria-label="기간별 수익률 비교">
    <div className="public-industry-chart-head">
      <div className="public-industry-chart-title">
        <h3>기간별 수익률</h3>
        <PublicInfoHint label="수익률 비교" detail="그래프는 각 기간의 실제 수익률(%)을 비교합니다. 산업군은 소속 종목 평균, 전체 후보 평균은 공개된 전체 후보 중 해당 기간 수익률이 있는 종목의 단순 평균입니다. 지수 수익률이 아닙니다. 표의 산업 대비 값은 종목 수익률에서 산업군 평균을 뺀 차이(%p)입니다. 각 점은 같은 기준일에서 거슬러 본 1년·6개월·3개월·1개월·5거래일의 수익률이며 시간순 주가 추이가 아닙니다. 없는 값은 연결하지 않습니다.">ⓘ</PublicInfoHint>
        {stock ? <button className="public-industry-selected-stock" type="button" onClick={onClear} aria-label={`${stock.name || stock.code} 비교 해제`}>{stock.name || stock.code}<span aria-hidden="true">×</span></button> : null}
      </div>
      <div className="public-industry-chart-legend" aria-label={`${HORIZONS[activePeriod].label} 수익률 읽기`} aria-live="polite">
        <span className="public-industry-period-reading">{HORIZONS[activePeriod].label}</span>
        {series.map(line => <span className={`public-industry-series is-${line.key}`} key={line.key}><i aria-hidden="true" /><span>{line.label}</span><strong>{signed(line.values[activePeriod], "%")}</strong></span>)}
      </div>
    </div>
    <svg ref={plotRef} className="public-industry-return-plot" viewBox={`0 0 ${width} ${height}`} role="group" aria-label="기간별 실제 수익률 그래프">
      <title>{`${row.industry} 기간별 실제 수익률(%). 각 가로축은 서로 다른 관측 기간입니다.`}</title>
      {ticks.map(tick => <g key={tick} className={Math.abs(tick) < step / 100 ? "is-zero" : ""}><line className="public-industry-grid-line" x1={left} x2={width - right} y1={y(tick)} y2={y(tick)} /><text className="public-industry-axis" x={left - 10} y={y(tick) + 4} textAnchor="end">{formatNumber(tick, Math.abs(tick) < 1 && tick !== 0 ? 1 : 0)}%</text></g>)}
      <line className="public-industry-active-period" x1={x(activePeriod)} x2={x(activePeriod)} y1={top} y2={bottom} />
      {series.map(line => <g className={`public-industry-plot-series is-${line.key}`} key={line.key} aria-label={`${line.label} 수익률 계열`}>
        <path d={publicIndustryComparisonPath(line.values, x, y)} fill="none" />
        {line.values.map((value, index) => value === null ? null : <circle key={index} cx={x(index)} cy={y(value)} r={index === activePeriod ? 4.7 : 3.5}><title>{`${line.label} ${HORIZONS[index].label} ${signed(value, "%")}`}</title></circle>)}
      </g>)}
      {HORIZONS.map((period, index) => <g key={period.label} data-period-index={index} className="public-industry-period-target" role="button" tabIndex={0} aria-label={describe(index)} aria-pressed={index === activePeriod}
        onPointerMove={() => setActivePeriod(index)} onPointerDown={() => setActivePeriod(index)} onClick={() => setActivePeriod(index)} onFocus={() => setActivePeriod(index)} onKeyDown={event => onPeriodKeyDown(event, index)}>
        <rect x={index === 0 ? left : (x(index - 1) + x(index)) / 2} y={top} width={index === 0 || index === 4 ? (x(1) - x(0)) / 2 + pointInset : x(1) - x(0)} height={height - top} fill="transparent" />
        <text className="public-industry-axis public-industry-period-label" x={x(index)} y={height - 12} textAnchor="middle">{period.label}</text>
      </g>)}
    </svg>
  </section>;
}

const STATE_SCHEMATICS: Record<LongTermIndustryStateLabel, string> = {
  "상승 추세": "3,27 12,18 20,21 29,10 38,12 46,3",
  "전환 초입": "3,4 14,17 25,26 35,25 46,16",
  "회복 진행": "3,27 14,16 24,24 35,13 46,3",
  "혼조 구간": "3,24 15,5 25,24 35,11 46,25",
  "과열 후 둔화": "3,25 14,14 20,5 32,5 38,17 46,23",
  "약세 지속": "3,4 14,15 23,10 35,25 46,29",
};

function StateSchematic({ label }: { label: string }) {
  const points = STATE_SCHEMATICS[label as LongTermIndustryStateLabel];
  return points ? <svg viewBox="0 0 50 32" className={`public-industry-state-schematic ${LONG_TERM_INDUSTRY_STATE_PROFILES[label as LongTermIndustryStateLabel].className}`} aria-hidden="true"><polyline points={points} fill="none" stroke="currentColor" strokeWidth="2.7" strokeLinejoin="round" strokeLinecap="round" /></svg> : null;
}

function readControls(): StockControls {
  const search = typeof window === "undefined" ? new URLSearchParams() : new URLSearchParams(window.location.search);
  const sort = search.get("stock_sort");
  return { search: search.get("stock_q") || "", subIndustry: search.get("sub_industry") || "", sort: sort === "relative" || sort === "stability" ? sort : "judgment", direction: search.get("stock_dir") === "asc" ? "asc" : "desc" };
}

const LIST_SCROLL_KEY = "kstock-public-industry-list-scroll";
const STATE_FILTER_KEY = "kstock-public-industry-state-filter";
function readSession(key: string) {
  try { return window.sessionStorage.getItem(key) || ""; } catch { return ""; }
}
function saveSession(key: string, value: string) {
  try { window.sessionStorage.setItem(key, value); } catch { /* Browser storage is optional for navigation. */ }
}

export function PublicIndustryWorkspace({ board, taxonomy, selectedIndustry, onSelectIndustry, candidateHrefBuilder, isLoading = false }: {
  board: PublicLongTermBoard;
  taxonomy: PublicLongTermTaxonomy;
  selectedIndustry: string | null;
  onSelectIndustry: (industry: string | null) => void;
  candidateHrefBuilder: (candidate: PublicLongTermCandidate) => string;
  isLoading?: boolean;
}) {
  const [controls, setControls] = useState(readControls);
  const [stateFilter, setStateFilter] = useState(() => readSession(STATE_FILTER_KEY));
  const [comparisonSelection, setComparisonSelection] = useState<{ industry: string; code: string } | null>(null);
  const [expandedCodes, setExpandedCodes] = useState<Set<string>>(() => new Set());
  const listRef = useRef<HTMLDivElement>(null);
  const tableRef = useRef<HTMLDivElement>(null);
  const previousIndustry = useRef(selectedIndustry);
  const normalizedBoard = useMemo(() => {
    const normalized = normalizePublicLongTermBoard(board);
    normalized.candidates?.forEach(candidate => { candidate.industry_turnaround_score = null; });
    return normalized;
  }, [board]);
  const normalizedTaxonomy = useMemo(() => normalizePublicLongTermTaxonomy(taxonomy), [taxonomy]);
  const rows = useMemo(() => buildIndustryRows(normalizedBoard, normalizedTaxonomy, true).map(industry => isUnclassifiedIndustrySelection(industry.groupKey) ? {
    ...industry,
    industryReturn5d: null, industryReturn1m: null, industryReturn3m: null, industryReturn6m: null, industryReturn12m: null,
    excessReturn5d: null, excessReturn1m: null, excessReturn3m: null, excessReturn6m: null, excessReturn12m: null,
    persistenceScore: null, leaderCount: null, leaderRatio: null,
    persistenceLabel: "데이터 부족", trendLabel: "데이터 보류", trendTone: "mixed" as const,
  } : industry), [normalizedBoard, normalizedTaxonomy]);
  const selectedKey = selectedIndustry ? normalizeIndustryGroupKey(selectedIndustry) : null;
  const row = rows.find(industry => industry.groupKey === selectedKey) || null;
  const isUnclassified = isUnclassifiedIndustrySelection(selectedKey);
  const taxonomyRow = normalizedTaxonomy.industries?.find(industry => normalizeIndustryGroupKey(industry.group_key || industry.industry) === selectedKey);
  const trend = buildSelectedIndustryTrend(taxonomyRow);
  const query = normalizeCandidateSearch(controls.search);
  const industryCandidates = row?.samples || [];
  const subIndustries = [...new Set(industryCandidates.map(candidate => candidate.sub_industry).filter((value): value is string => Boolean(value)))].sort((a, b) => a.localeCompare(b, "ko"));
  const candidates = useMemo(() => industryCandidates
    .filter(candidate => (!controls.subIndustry || controls.subIndustry === candidate.sub_industry) && candidateMatchesSearch(candidate, query))
    .sort((left, right) => compareCandidatesBySort(left, right, trend.label, controls.sort) * (controls.direction === "asc" ? -1 : 1)),
  [industryCandidates, controls.subIndustry, controls.sort, controls.direction, query, trend.label]);
  const selectedStock = comparisonSelection?.industry === selectedKey ? candidates.find(candidate => candidate.code === comparisonSelection.code) || null : null;
  const stateLabels: string[] = [...LONG_TERM_INDUSTRY_STATE_ORDER, ...new Set(rows.map(industry => industry.trendLabel).filter(label => !LONG_TERM_INDUSTRY_STATE_ORDER.includes(label as LongTermIndustryStateLabel)))];
  const displayedStates = stateLabels.filter(label => !stateFilter || stateFilter === label);

  useLayoutEffect(() => {
    if (listRef.current && listRef.current.getClientRects().length) listRef.current.scrollTop = Number(readSession(LIST_SCROLL_KEY)) || 0;
  }, [Boolean(selectedKey), rows.length]);

  useEffect(() => {
    if (previousIndustry.current === selectedIndustry) return;
    previousIndustry.current = selectedIndustry;
    setControls(readControls());
    setComparisonSelection(null);
    setExpandedCodes(new Set());
    if (tableRef.current) tableRef.current.scrollTop = 0;
  }, [selectedIndustry]);

  useEffect(() => {
    if (comparisonSelection && !selectedStock) setComparisonSelection(null);
  }, [comparisonSelection, selectedStock]);

  useEffect(() => {
    const restore = () => setControls(readControls());
    window.addEventListener("popstate", restore);
    return () => window.removeEventListener("popstate", restore);
  }, []);

  function updateControls(patch: Partial<StockControls>) {
    const next = { ...controls, ...patch };
    setControls(next);
    if (tableRef.current) tableRef.current.scrollTop = 0;
    const url = new URL(window.location.href);
    for (const [key, value] of [["stock_q", next.search.trim()], ["sub_industry", next.subIndustry], ["stock_sort", next.sort === "judgment" ? "" : next.sort], ["stock_dir", next.direction === "desc" ? "" : next.direction]]) {
      if (value) url.searchParams.set(key, value); else url.searchParams.delete(key);
    }
    url.searchParams.delete("stock_page");
    window.history.replaceState(window.history.state, "", `${url.pathname}${url.search}${url.hash}`);
  }

  function chooseIndustry(key: string | null) {
    if (listRef.current && listRef.current.getClientRects().length) saveSession(LIST_SCROLL_KEY, String(listRef.current.scrollTop));
    if (key !== selectedKey) { setComparisonSelection(null); setExpandedCodes(new Set()); }
    onSelectIndustry(key);
  }

  function toggleDisclosure(code: string) {
    setExpandedCodes(current => { const next = new Set(current); if (next.has(code)) next.delete(code); else next.add(code); return next; });
  }

  if (isLoading && !rows.length) return <EmptyState title="불러오는 중" description="산업 흐름과 연결 종목을 준비하고 있습니다." />;
  if (!rows.length) return <EmptyState title="산업군 데이터가 아직 없습니다" />;

  return <div className={`public-industry-workspace${selectedKey ? " has-industry-selection" : ""}`}>
    <aside className="public-industry-sidebar" aria-label="산업군 선택">
      <header className="public-industry-sidebar-head">
        <div><h1>산업군 <span>{formatInteger(rows.length)}</span></h1>
          <PublicInfoHint label="산업군 상태" detail={<><p>공식 세부 업종을 사업 성격별로 묶은 산업군입니다. 상태는 산업군 수익률과 전체 후보 평균의 차이, 지속성·선두 종목 분포를 함께 본 현재 분류입니다. 그림은 상태를 설명하는 도식이며 실제 가격이나 미래 예측이 아닙니다.</p><dl>{LONG_TERM_INDUSTRY_STATE_ORDER.map(label => <Fragment key={label}><dt>{label}</dt><dd>{LONG_TERM_INDUSTRY_STATE_PROFILES[label].summary}</dd></Fragment>)}</dl></>}>ⓘ</PublicInfoHint>
        </div>
        <select aria-label="산업군 상태 필터" value={stateFilter} onChange={event => { setStateFilter(event.target.value); saveSession(STATE_FILTER_KEY, event.target.value); if (listRef.current) listRef.current.scrollTop = 0; saveSession(LIST_SCROLL_KEY, "0"); }}>
          <option value="">전체 상태</option>
          {stateLabels.map(label => <option value={label} key={label}>{label} · {rows.filter(industry => industry.trendLabel === label).length}</option>)}
        </select>
      </header>
      <div className="public-industry-sidebar-list" ref={listRef} onScroll={event => { if (event.currentTarget.getClientRects().length) saveSession(LIST_SCROLL_KEY, String(event.currentTarget.scrollTop)); }}>
        {displayedStates.map(label => {
          const industries = rows.filter(industry => industry.trendLabel === label);
          return <section className="public-industry-state-group" key={label} aria-label={`${label} 산업군`}>
            <h2><StateSchematic label={label} /><span>{label}</span><small>{industries.length}</small></h2>
            <ul>{industries.map(industry => <li key={industry.groupKey}><button type="button" aria-current={selectedKey === industry.groupKey ? "true" : undefined} onClick={() => chooseIndustry(industry.groupKey)}><span>{industry.industry}</span><small>{industry.candidateCount}</small></button></li>)}</ul>
          </section>;
        })}
      </div>
    </aside>
    {row ? <section className="public-industry-detail" aria-label={`${row.industry} 종목 비교`}>
      <header className="public-industry-controls">
        <div className="public-industry-selection-title">
          <button className="public-industry-mobile-back" type="button" aria-label="산업 목록으로 돌아가기" onClick={() => chooseIndustry(null)}>←</button>
          <h2>{row.industry}</h2><span className="public-industry-stock-count" aria-live="polite">{candidates.length === industryCandidates.length ? `${formatInteger(industryCandidates.length)}종목` : `${formatInteger(candidates.length)} / ${formatInteger(industryCandidates.length)}종목`}</span>
          <span className={`public-industry-current-state is-${row.trendTone}`}>{row.trendLabel}</span>
          <PublicInfoHint label="선택 산업군" detail={`공식 세부 업종을 묶은 산업군입니다. ${row.trendLabel === "데이터 보류" ? "미분류 종목은 산업군 평균과 상태 비교를 보류합니다." : `${row.trendLabel} 상태는 전체 후보 평균 대비 현재 상대 흐름을 뜻합니다.`} 세부 업종이나 종목 검색은 아래 목록만 좁히며 산업군 평균과 전체 후보 평균은 유지합니다.`}>ⓘ</PublicInfoHint>
        </div>
        <div className="public-industry-stock-filters" role="search" aria-label="산업군 종목 필터">
          <label className="public-industry-search"><span className="public-industry-sr-only">종목 검색</span><input type="search" placeholder="종목·코드 검색" value={controls.search} onChange={event => updateControls({ search: event.target.value })} /></label>
          <select aria-label="세부 업종" value={controls.subIndustry} onChange={event => updateControls({ subIndustry: event.target.value })}><option value="">전체 세부 업종</option>{subIndustries.map(industry => <option value={industry} key={industry}>{industry}</option>)}</select>
          <select aria-label="종목 정렬" value={`${controls.sort}:${controls.direction}`} onChange={event => { const [sort, direction] = event.target.value.split(":"); updateControls({ sort: sort as StockSortKey, direction: direction as StockSortDirection }); }}>
            <option value="judgment:desc">판단순 ↓</option><option value="judgment:asc">판단순 ↑</option><option value="relative:desc">상대 흐름순 ↓</option><option value="relative:asc">상대 흐름순 ↑</option><option value="stability:desc">안정성순 ↓</option><option value="stability:asc">안정성순 ↑</option>
          </select>
        </div>
      </header>
      {isUnclassified ? <p className="public-industry-unavailable" role="status">산업군 분류가 확정되지 않아 산업군 평균과 흐름 비교를 보류합니다.</p> : <ReturnComparison row={row} stock={selectedStock} onClear={() => setComparisonSelection(null)} />}
      <div className="public-industry-stock-table-scroll" ref={tableRef} tabIndex={0} role="region" aria-label="산업군 종목 비교표">
        <table className="public-industry-stock-table">
          <thead><tr><th rowSpan={2} scope="col">종목</th><th colSpan={5} scope="colgroup">산업 대비 수익률 (%p) <PublicInfoHint label="산업 대비 수익률" detail="종목의 실제 수익률에서 같은 산업군 평균 수익률을 뺀 차이입니다. +4.0%p면 산업군 평균보다 4.0%p 높았다는 뜻입니다. 그래프는 차이를 빼지 않은 실제 수익률(%)입니다. 5일은 5거래일이며 미관측 값은 0이 아닙니다. 미분류 종목의 산업 대비 값은 보류합니다.">ⓘ</PublicInfoHint></th><th rowSpan={2} scope="col">안정성 <PublicInfoHint label="안정성" detail="기존 안정성 점수와 14일 ATR, 거래량·거래대금을 요약합니다. 거래량 유입·보통·얕음은 최근 거래량 비율을 우선 확인하며, 비율이 없을 때 20일 평균 거래량으로 거래량 풍부·보통·얕음을 구분합니다. 안정성은 수익 보장이 아닙니다. 자세한 근거는 행의 펼치기에서 볼 수 있습니다.">ⓘ</PublicInfoHint></th><th rowSpan={2} scope="col">판단 <PublicInfoHint label="종목 판단" detail={isUnclassified ? "산업군 분류가 확정되지 않은 종목은 산업 대비 판단을 보류합니다. 화살표를 펼치면 세부 업종과 안정성 근거를 볼 수 있습니다." : "현재 산업군 상태와 종목의 절대·상대 회복 흐름을 함께 본 기존 연구 판단입니다. 매수·매도 지시가 아닙니다. 종목명이나 행을 누르면 그래프에서 비교하고, 화살표를 펼치면 판단 근거와 세부 업종을 볼 수 있습니다."}>ⓘ</PublicInfoHint></th><th rowSpan={2} scope="col"><span className="public-industry-sr-only">판단 근거</span></th><th rowSpan={2} scope="col"><span className="public-industry-sr-only">상세 차트</span></th></tr><tr>{HORIZONS.map(period => <th scope="col" key={period.label}>{period.label}</th>)}</tr></thead>
          <tbody>{candidates.map(candidate => {
            const judgment = isUnclassified ? { label: "판정 보류", tone: "mixed" as const, description: "산업군 분류가 확정되지 않아 산업 대비 판단을 보류합니다." } : buildJudgmentMeta(candidate, trend.label), stability = buildStabilityProfile(candidate);
            const expanded = expandedCodes.has(candidate.code), selected = selectedStock?.code === candidate.code;
            const name = candidate.name || candidate.code, disclosureId = `public-industry-evidence-${candidate.code}`;
            const selectStock = () => setComparisonSelection({ industry: row.groupKey, code: candidate.code });
            return <Fragment key={candidate.code}>
              <tr className={`public-industry-stock-row${selected ? " is-selected" : ""}${isUnclassified ? " is-unclassified" : ""}`} onClick={event => { if (!isUnclassified && !(event.target as HTMLElement).closest("a, button, input, select, [role='button']")) selectStock(); }}>
                <th scope="row">{isUnclassified ? <span className="public-industry-stock-name"><strong>{name}</strong><small>{candidate.code}</small></span> : <button type="button" className="public-industry-stock-name" aria-label={`${name} 수익률 비교`} aria-pressed={selected} onClick={selectStock}><strong>{name}</strong><small>{candidate.code}</small></button>}</th>
                {HORIZONS.map(period => { const value = isUnclassified ? null : finite(candidate[period.relative]); return <td className={`public-industry-return-value is-${value === null ? "empty" : value > 0 ? "positive" : value < 0 ? "negative" : "flat"}`} key={period.label}>{signed(value)}</td>; })}
                <td className="public-industry-stability"><strong>{stability.label || "미관측"}</strong><small>{volumeKeyword(candidate) || "거래량 미관측"}</small></td>
                <td className={`public-industry-judgment is-${judgment.tone}`}>{judgment.label}</td>
                <td className="public-industry-row-control"><button type="button" aria-label={`${name} 판단 근거`} aria-expanded={expanded} aria-controls={disclosureId} onClick={() => toggleDisclosure(candidate.code)}><span className={expanded ? "is-expanded" : ""} aria-hidden="true">›</span></button></td>
                <td className="public-industry-row-control"><a href={candidateHrefBuilder(candidate)} aria-label={`${name} 상세 차트`}><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden="true"><path d="M14 4h6v6M20 4l-9 9M10 5H5v14h14v-5" /></svg></a></td>
              </tr>
              {expanded ? <tr className="public-industry-stock-evidence" id={disclosureId}><td colSpan={10}><div><span><strong>판단 근거</strong>{judgment.description}</span><span><strong>세부 업종</strong>{candidate.sub_industry || "미분류"}</span><span><strong>안정성 근거</strong>{[...stability.keywords, stability.detail].filter(Boolean).join(" · ") || "미관측"}</span></div></td></tr> : null}
            </Fragment>;
          })}</tbody>
        </table>
        {!candidates.length ? <p className="public-industry-empty" role="status">{industryCandidates.length ? "검색 결과가 없습니다." : "이 산업군의 종목이 없습니다."}{controls.search || controls.subIndustry ? <button type="button" onClick={() => updateControls({ search: "", subIndustry: "" })}>필터 지우기</button> : null}</p> : null}
      </div>
    </section> : <div className="public-industry-unselected"><p>{selectedKey ? "선택한 산업군을 찾을 수 없습니다." : "산업군을 선택해 종목 흐름을 비교하세요."}</p>{selectedKey ? <button type="button" onClick={() => chooseIndustry(null)}>산업 목록으로 돌아가기</button> : null}</div>}
  </div>;
}
