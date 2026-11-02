import { useEffect, useLayoutEffect, useMemo, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import type { PublicLongTermBoard, PublicLongTermCandidate, PublicLongTermTaxonomy } from "@shared/types/publicLongterm";
import { normalizePublicLongTermBoard, normalizePublicLongTermTaxonomy } from "@shared/adapters/publicReadModels";
import { LONG_TERM_INDUSTRY_STATE_ORDER, LONG_TERM_INDUSTRY_STATE_PROFILES, type LongTermIndustryStateLabel } from "@shared/utils/longTermIndustryStates";
import { formatNumber } from "@shared/utils/formatters";
import { buildIndustryRows, normalizeIndustryGroupKey, type IndustryHelperRow } from "@shared/components/LongTermIndustryExplorer";
import { buildJudgmentMeta, buildSelectedIndustryTrend, candidateMatchesSearch, compareCandidatesBySort, isUnclassifiedIndustrySelection, normalizeCandidateSearch, volumeKeyword, type StockSortDirection, type StockSortKey } from "@shared/components/LongTermStockWorkspace";
import { PublicInfoHint } from "@shared/components/PublicInfoHint";
import { EmptyState } from "@shared/components/EmptyState";
import { PublicControlShell } from "@shared/components/PublicControlShell";
import "./PublicIndustryWorkspace.css";

const HORIZONS = [
  { label: "1년", stock: "return_12m_pct", industry: "industryReturn12m", baseline: "baselineReturn12m", relative: "industry_excess_return_12m_pct" },
  { label: "6개월", stock: "return_6m_pct", industry: "industryReturn6m", baseline: "baselineReturn6m", relative: "industry_excess_return_6m_pct" },
  { label: "3개월", stock: "return_3m_pct", industry: "industryReturn3m", baseline: "baselineReturn3m", relative: "industry_excess_return_3m_pct" },
  { label: "1개월", stock: "return_1m_pct", industry: "industryReturn1m", baseline: "baselineReturn1m", relative: "industry_excess_return_1m_pct" },
  { label: "5일", stock: "return_5d_pct", industry: "industryReturn5d", baseline: "baselineReturn5d", relative: "industry_excess_return_5d_pct" },
] as const;

type ComparisonSeries = { key: "stock" | "industry" | "baseline"; label: string; values: Array<number | null> };
type StockControls = { search: string; sort: StockSortKey; direction: StockSortDirection };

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

function SelectionHead({ stock, parts, tone, detailHref, onClear }: { stock: PublicLongTermCandidate | null; parts: string[]; tone: string; detailHref: string | null; onClear: () => void }) {
  if (!stock) return <div className="public-industry-chart-head"><h3 className="public-industry-chart-plain-title">기간별 수익률</h3></div>;
  const name = stock.name || stock.code;
  return <div className="public-industry-chart-head">
    <div className="public-industry-selected-line">
      {detailHref ? <a className="public-industry-stock-link" href={detailHref} title="자세히 보기" aria-label={`${name} 자세히 보기`}><strong>{name}</strong><span aria-hidden="true">→</span></a> : <strong className="public-industry-stock-link">{name}</strong>}
      <button type="button" className="public-industry-clear" onClick={onClear} aria-label={`${name} 비교 해제`} title="비교 해제">×</button>
    </div>
    {parts.length ? <p className="public-industry-reason">{parts.map((part, index) => <span key={index} className={index === 0 ? `is-judgment is-${tone}` : undefined}>{part}</span>)}</p> : null}
  </div>;
}


function ReturnComparison({ row, stock, head }: { row: IndustryHelperRow; stock: PublicLongTermCandidate | null; head: ReactNode }) {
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
  const width = plotWidth, height = compact ? 170 : 180, left = compact ? 44 : 64, right = compact ? 10 : 22, top = 16, bottom = height - 40;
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
    {head}
    <div className="public-industry-chart-legend" aria-label={`${HORIZONS[activePeriod].label} 수익률 읽기`} aria-live="polite">
      <span className="public-industry-period-reading">{HORIZONS[activePeriod].label}</span>
      {series.map(line => <span className={`public-industry-series is-${line.key}`} key={line.key}><i aria-hidden="true" /><span>{line.label}</span><strong>{signed(line.values[activePeriod], "%")}</strong></span>)}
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
  return { search: search.get("stock_q") || "", sort: search.get("stock_sort") === "relative" ? "relative" : "judgment", direction: search.get("stock_dir") === "asc" ? "asc" : "desc" };
}

const LIST_SCROLL_KEY = "kstock-public-industry-list-scroll";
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
  // code null = the user cleared the comparison; absent = default to the first visible stock.
  const [openGroup, setOpenGroup] = useState("");
  const [comparisonSelection, setComparisonSelection] = useState<{ industry: string; code: string | null } | null>(null);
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
  const candidates = useMemo(() => industryCandidates
    .filter(candidate => candidateMatchesSearch(candidate, query))
    .sort((left, right) => compareCandidatesBySort(left, right, trend.label, controls.sort) * (controls.direction === "asc" ? -1 : 1)),
  [industryCandidates, controls.sort, controls.direction, query, trend.label]);
  const explicit = comparisonSelection?.industry === selectedKey ? comparisonSelection : null;
  const selectedStock = explicit?.code === null ? null
    : (explicit ? candidates.find(candidate => candidate.code === explicit.code) : null) || candidates[0] || null;
  const judgmentFor = (candidate: PublicLongTermCandidate) => isUnclassified
    ? { label: "판정 보류", tone: "mixed" as const, description: "산업 분류가 확정되지 않아 산업 대비 판단을 보류합니다." }
    : buildJudgmentMeta(candidate, trend.label);
  const selectedJudgment = selectedStock ? judgmentFor(selectedStock) : null;
  const selectedReasonParts = selectedStock && selectedJudgment && row
    ? [selectedJudgment.label, row.industry, selectedJudgment.description, volumeKeyword(selectedStock)].filter((part): part is string => Boolean(part))
    : [];
  const selectedTone = selectedJudgment?.tone || "mixed";
  const visibleRows = query
    ? rows.filter(industry => normalizeCandidateSearch(industry.industry).includes(query) || industry.samples.some(candidate => candidateMatchesSearch(candidate, query)))
    : rows;
  const stateLabels: string[] = [...LONG_TERM_INDUSTRY_STATE_ORDER, ...new Set(rows.map(industry => industry.trendLabel).filter(label => !LONG_TERM_INDUSTRY_STATE_ORDER.includes(label as LongTermIndustryStateLabel)))];

  useEffect(() => {
    setOpenGroup(row?.trendLabel || rows[0]?.trendLabel || "");
  }, [row?.trendLabel, rows.length]);

  useLayoutEffect(() => {
    if (listRef.current && listRef.current.getClientRects().length) listRef.current.scrollTop = Number(readSession(LIST_SCROLL_KEY)) || 0;
  }, [Boolean(selectedKey), rows.length]);

  useEffect(() => {
    if (previousIndustry.current === selectedIndustry) return;
    previousIndustry.current = selectedIndustry;
    setControls(readControls());
    setComparisonSelection(null);
    if (tableRef.current) tableRef.current.scrollTop = 0;
  }, [selectedIndustry]);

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
    for (const [key, value] of [["stock_q", next.search.trim()], ["stock_sort", next.sort === "judgment" ? "" : next.sort], ["stock_dir", next.direction === "desc" ? "" : next.direction]]) {
      if (value) url.searchParams.set(key, value); else url.searchParams.delete(key);
    }
    url.searchParams.delete("stock_page");
    url.searchParams.delete("sub_industry");
    window.history.replaceState(window.history.state, "", `${url.pathname}${url.search}${url.hash}`);
  }

  function toggleSort(sort: StockSortKey) {
    updateControls(sort === controls.sort ? { direction: controls.direction === "desc" ? "asc" : "desc" } : { sort, direction: "desc" });
  }

  function chooseIndustry(key: string | null) {
    if (listRef.current && listRef.current.getClientRects().length) saveSession(LIST_SCROLL_KEY, String(listRef.current.scrollTop));
    if (key !== selectedKey) setComparisonSelection(null);
    onSelectIndustry(key);
  }

  const sortMark = (sort: StockSortKey) => controls.sort === sort ? <span aria-hidden="true">{controls.direction === "desc" ? " ↓" : " ↑"}</span> : null;
  const ariaSort = (sort: StockSortKey) => controls.sort === sort ? (controls.direction === "desc" ? "descending" : "ascending") : undefined;

  if (isLoading && !rows.length) return <EmptyState title="불러오는 중" description="산업 흐름과 연결 종목을 준비하고 있습니다." />;
  if (!rows.length) return <EmptyState title="산업 데이터가 아직 없습니다" />;

  const head = <SelectionHead stock={selectedStock} parts={selectedReasonParts} tone={selectedTone} detailHref={selectedStock ? candidateHrefBuilder(selectedStock) : null} onClear={() => row && setComparisonSelection({ industry: row.groupKey, code: null })} />;
  const search = <section className="scanner-command" aria-label="종목 검색">
    <div className="scanner-command-main">
      <div className="field-block scanner-search-field">
        <div className="scanner-search-heading"><label htmlFor="industry-search-input">종목명·코드·산업</label></div>
        <div className="scanner-search-input-row public-industry-search-row">
          <input id="industry-search-input" type="search" value={controls.search} onChange={event => updateControls({ search: event.target.value })} placeholder="예: 롯데렌탈, 089860, 운송" aria-label="종목 검색" autoComplete="off" />
        </div>
      </div>
    </div>
  </section>;

  return <div className={`public-industry-page${selectedKey ? " has-industry-selection" : ""}`}>
    <PublicControlShell className="scanner-public-control-shell public-industry-control" search={search}
      meta={row ? <span className="public-industry-meta"><span>{row.industry}</span><span className={`public-industry-current-state is-${row.trendTone}`}>{row.trendLabel}</span></span> : null} />
    <div className="public-industry-workspace">
      <aside className="public-industry-sidebar" aria-label="산업 선택">
        <div className="public-industry-sidebar-list" ref={listRef} onScroll={event => { if (event.currentTarget.getClientRects().length) saveSession(LIST_SCROLL_KEY, String(event.currentTarget.scrollTop)); }}>
          {stateLabels.map(label => {
            const industries = visibleRows.filter(industry => industry.trendLabel === label);
            if (!industries.length) return null;
            const open = query ? true : openGroup === label;
            const panelId = `public-industry-group-${stateLabels.indexOf(label)}`;
            return <section className={`public-industry-state-group${open ? " is-open" : ""}`} key={label} aria-label={label}>
              <h2><button type="button" aria-expanded={open} aria-controls={panelId} onClick={() => setOpenGroup(open && !query ? "" : label)}><StateSchematic label={label} /><span>{label}</span><svg className="public-industry-chevron" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5" aria-hidden="true"><path d="m4 6 4 4 4-4" /></svg></button></h2>
              {open ? <ul id={panelId}>{industries.map(industry => <li key={industry.groupKey}><button type="button" aria-current={selectedKey === industry.groupKey ? "true" : undefined} onClick={() => chooseIndustry(industry.groupKey)}>{industry.industry}</button></li>)}</ul> : null}
            </section>;
          })}
          {query && !visibleRows.length ? <p className="public-industry-empty" role="status">일치하는 산업이 없습니다.</p> : null}
        </div>
      </aside>
      {row ? <section className="public-industry-detail" aria-label={`${row.industry} 종목 비교`}>
        <header className="public-industry-mobile-title">
          <button className="public-industry-mobile-back" type="button" aria-label="산업 목록으로 돌아가기" onClick={() => chooseIndustry(null)}>←</button>
          <h2>{row.industry}</h2>
          <span className={`public-industry-current-state is-${row.trendTone}`}>{row.trendLabel}</span>
        </header>
        {isUnclassified ? <section className="public-industry-chart" aria-label="기간별 수익률 비교">{head}<p className="public-industry-unavailable" role="status">산업 분류가 확정되지 않아 산업 평균과의 비교를 보류합니다.</p></section> : <ReturnComparison row={row} stock={selectedStock} head={head} />}
        <div className="public-industry-stock-table-scroll" ref={tableRef} tabIndex={0} role="region" aria-label="종목 비교표">
          <table className="public-industry-stock-table">
            <thead><tr><th rowSpan={2} scope="col">종목</th><th colSpan={5} scope="colgroup" aria-sort={ariaSort("relative")}><button type="button" className="public-industry-sort" onClick={() => toggleSort("relative")}>산업 대비 수익률 (%p){sortMark("relative")}</button> <PublicInfoHint label="산업 대비 수익률" detail="표는 종목 수익률에서 같은 산업 평균 수익률을 뺀 차이(%p)입니다. +4.0%p면 산업 평균보다 4.0%p 높았다는 뜻입니다. 위 그래프는 차이를 빼지 않은 실제 수익률(%)이며, 전체 후보 평균은 공개 종목의 단순 평균으로 지수 수익률이 아닙니다. 5일은 5거래일이고 값이 없으면 비워 둡니다.">ⓘ</PublicInfoHint></th><th rowSpan={2} scope="col" aria-sort={ariaSort("judgment")}><button type="button" className="public-industry-sort" onClick={() => toggleSort("judgment")}>판단{sortMark("judgment")}</button></th></tr><tr>{HORIZONS.map(period => <th scope="col" key={period.label}>{period.label}</th>)}</tr></thead>
            <tbody>{candidates.map(candidate => {
              const judgment = judgmentFor(candidate);
              const selected = selectedStock?.code === candidate.code;
              const name = candidate.name || candidate.code;
              const selectStock = () => setComparisonSelection({ industry: row.groupKey, code: candidate.code });
              return <tr key={candidate.code} className={`public-industry-stock-row${selected ? " is-selected" : ""}`} onClick={event => { if (!(event.target as HTMLElement).closest("a, button, input, select")) selectStock(); }}>
                <th scope="row"><button type="button" className="public-industry-stock-name" aria-label={`${name} 수익률 비교`} aria-pressed={selected} onClick={selectStock}>{name}</button></th>
                {HORIZONS.map(period => { const value = isUnclassified ? null : finite(candidate[period.relative]); return <td className={`public-industry-return-value is-${value === null ? "empty" : value > 0 ? "positive" : value < 0 ? "negative" : "flat"}`} key={period.label}>{value === null ? "–" : signed(value)}</td>; })}
                <td className={`public-industry-judgment is-${judgment.tone}`}>{judgment.label}</td>
              </tr>;
            })}</tbody>
          </table>
          {!candidates.length ? <p className="public-industry-empty" role="status">{industryCandidates.length ? "이 산업에 일치하는 종목이 없습니다." : "종목이 없습니다."}{controls.search ? <button type="button" onClick={() => updateControls({ search: "" })}>검색 지우기</button> : null}</p> : null}
        </div>
      </section> : <div className="public-industry-unselected"><p>{selectedKey ? "선택한 산업을 찾을 수 없습니다." : "왼쪽에서 산업을 고르세요."}</p>{selectedKey ? <button type="button" onClick={() => chooseIndustry(null)}>산업 목록으로 돌아가기</button> : null}</div>}
    </div>
  </div>;
}

