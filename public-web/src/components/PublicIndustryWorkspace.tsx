import { useEffect, useId, useLayoutEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";
import type { PublicLongTermBoard, PublicLongTermCandidate, PublicLongTermIndustry, PublicLongTermTaxonomy } from "@shared/types/publicLongterm";
import { normalizePublicLongTermBoard, normalizePublicLongTermTaxonomy } from "@shared/adapters/publicReadModels";
import { LONG_TERM_INDUSTRY_STATE_ORDER, LONG_TERM_INDUSTRY_STATE_PROFILES, type LongTermIndustryStateLabel } from "@shared/utils/longTermIndustryStates";
import { formatNumber } from "@shared/utils/formatters";
import { industryComparisonValues } from "@shared/components/StockIndustryPerformance";
import { buildIndustryRows, normalizeIndustryGroupKey, type IndustryHelperRow } from "@shared/components/LongTermIndustryExplorer";
import { candidateMatchesSearch, isUnclassifiedIndustrySelection, normalizeCandidateSearch } from "@shared/components/LongTermStockWorkspace";
import { PublicInfoHint } from "@shared/components/PublicInfoHint";
import { EmptyState } from "@shared/components/EmptyState";
import { PublicControlShell } from "@shared/components/PublicControlShell";
import type { CompanyFinancialsSnapshot } from "../api/companyFinancials";
import { IndustryCompanyDetails } from "./IndustryCompanyDetails";
import type { CompanyFundamentalsSnapshot } from "../api/companyFundamentals";
import "./PublicIndustryWorkspace.css";

const HORIZONS = [
  { label: "1년", stock: "return_12m_pct", industry: "industryReturn12m", baseline: "baselineReturn12m", excess: "excessReturn12m", relative: "industry_excess_return_12m_pct" },
  { label: "6개월", stock: "return_6m_pct", industry: "industryReturn6m", baseline: "baselineReturn6m", excess: "excessReturn6m", relative: "industry_excess_return_6m_pct" },
  { label: "3개월", stock: "return_3m_pct", industry: "industryReturn3m", baseline: "baselineReturn3m", excess: "excessReturn3m", relative: "industry_excess_return_3m_pct" },
  { label: "1개월", stock: "return_1m_pct", industry: "industryReturn1m", baseline: "baselineReturn1m", excess: "excessReturn1m", relative: "industry_excess_return_1m_pct" },
  { label: "5일", stock: "return_5d_pct", industry: "industryReturn5d", baseline: "baselineReturn5d", excess: "excessReturn5d", relative: "industry_excess_return_5d_pct" },
] as const;

type ComparisonSeries = { key: "stock" | "industry" | "baseline"; label: string; values: Array<number | null> };
type ReturnMode = "absolute" | "relative";
/** The series drawn at 0 in relative mode. */
type RelativeReference = "industry" | "baseline";
type SeriesChoices = Record<ComparisonSeries["key"], boolean>;
type GraphPreferences = { choices: SeriesChoices | null; mode: ReturnMode | null };
type StockReturnKey = typeof HORIZONS[number]["stock" | "relative"];
type StockSortKey = "name" | StockReturnKey;
type StockControls = { search: string; sort: StockSortKey; direction: "asc" | "desc" };
type UpperTab = "returns" | "company";
const UPPER_TABS: Array<{ key: UpperTab; label: string }> = [
  { key: "returns", label: "수익률" }, { key: "company", label: "종목 정보" },
];
const DEFAULT_SORT: StockSortKey = "return_1m_pct";

function sortReturnMode(sort: StockSortKey, fallback: ReturnMode = "absolute"): ReturnMode {
  return sort === "name" ? fallback : sort.startsWith("industry_excess_") ? "relative" : "absolute";
}

function candidateReturn(candidate: PublicLongTermCandidate, key: StockReturnKey, unclassified: boolean) {
  return unclassified && sortReturnMode(key) === "relative" ? null : finite(candidate[key]);
}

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

/**
 * Same published observations in percent, or their difference from one reference in percentage points.
 * The industry reference compares a stock with its industry; the candidate-average reference shows the
 * industry-minus-candidate excess that the industry state labels are computed from.
 */
export function buildPublicIndustryComparisonSeries(row: IndustryHelperRow, stock?: PublicLongTermCandidate | null, mode: ReturnMode = "absolute",
  reference: RelativeReference = "industry", observations?: PublicLongTermIndustry): ComparisonSeries[] {
  const values = HORIZONS.map(period => industryComparisonValues({
    stock_return_pct: stock ? finite(stock[period.stock]) : null,
    // Summary rows are already rounded; subtract the original observations, as in stock detail.
    industry_return_pct: observations ? finite(observations[`avg_${period.stock}` as const]) : finite(row[period.industry]),
    market_return_pct: observations ? finite(observations[`baseline_${period.stock}` as const]) : finite(row[period.baseline]),
    excess_return_pct: stock ? finite(stock[period.relative]) : undefined,
  }, mode, reference, observations ? undefined : finite(row[period.excess])));
  const series: ComparisonSeries[] = [
    { key: "industry", label: "산업 평균", values: values.map(period => period[1]) },
    { key: "baseline", label: "전체 후보 평균", values: values.map(period => period[2]) },
  ];
  if (stock) series.unshift({ key: "stock", label: stock.name || stock.code, values: values.map(period => period[0]) });
  return series;
}

/** The selected stock is compared with its industry; otherwise the industry is compared with all candidates. */
export function publicIndustryRelativeReference(hasStock: boolean, choices: SeriesChoices): RelativeReference {
  return hasStock && choices.stock ? "industry" : "baseline";
}

export function defaultPublicIndustrySeries(hasCompany: boolean): SeriesChoices {
  return { stock: hasCompany, industry: true, baseline: !hasCompany };
}

export function readPublicIndustryControls(search: string, fallbackMode: ReturnMode = "absolute"): StockControls {
  const params = new URLSearchParams(search);
  const requested = params.get("stock_sort");
  // Former judgment/weighted-relative URLs remain readable using a transparent
  // observed column, without exposing the former subjective ranking.
  const period = HORIZONS.find(period => period.relative === requested || period.stock === requested);
  const sort: StockSortKey = requested === "name" ? "name" : period ? (requested === period.stock ? period.stock : period.relative)
    : requested === "judgment" || requested === "relative" || fallbackMode === "relative" ? "industry_excess_return_1m_pct" : DEFAULT_SORT;
  return { search: params.get("stock_q") || "", sort, direction: params.get("stock_dir") === "asc" ? "asc" : params.get("stock_dir") === "desc" ? "desc" : sort === "name" ? "asc" : "desc" };
}

export function comparePublicIndustryCandidates(left: PublicLongTermCandidate, right: PublicLongTermCandidate, sort: StockSortKey, direction: StockControls["direction"], unclassified = false): number {
  const identity = () => (left.name || left.code).localeCompare(right.name || right.code, "ko-KR") || left.code.localeCompare(right.code);
  if (sort === "name") return identity() * (direction === "asc" ? 1 : -1);
  const a = candidateReturn(left, sort, unclassified), b = candidateReturn(right, sort, unclassified);
  if (a === null || b === null) return a === b ? identity() : a === null ? 1 : -1;
  return (a - b) * (direction === "asc" ? 1 : -1) || identity();
}

export function publicIndustryTabIndex(index: number, key: string): number {
  return key === "ArrowRight" ? (index + 1) % UPPER_TABS.length : key === "ArrowLeft" ? (index + UPPER_TABS.length - 1) % UPPER_TABS.length
    : key === "Home" ? 0 : key === "End" ? UPPER_TABS.length - 1 : index;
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

function SelectionHead({ stock, detailHref, onClear, unavailableCode }: { stock: PublicLongTermCandidate | null; detailHref: string | null; onClear: () => void; unavailableCode?: string }) {
  if (!stock) return <span className="public-industry-selection-empty" role={unavailableCode !== undefined ? "status" : undefined}>{unavailableCode !== undefined
    ? `요청한 종목${/^\d{6}$/.test(unavailableCode) ? ` (${unavailableCode})` : ""}을 이 산업에서 찾을 수 없습니다.` : "산업·전체 후보 비교"}</span>;
  const name = stock.name || stock.code;
  return <div className="public-industry-selected-line">
      {detailHref ? <a className="public-industry-stock-link" href={detailHref} title="자세히 보기" aria-label={`${name} 자세히 보기`}><strong>{name}</strong><span aria-hidden="true">→</span></a> : <strong className="public-industry-stock-link">{name}</strong>}
      <button type="button" className="public-industry-clear" onClick={onClear} aria-label={`${name} 선택 해제`} title="선택 해제">×</button>
  </div>;
}


function ReturnComparison({ row, stock, mode, choices, onMode, onChoices, observations }: { row: IndustryHelperRow; stock: PublicLongTermCandidate | null;
  mode: ReturnMode; choices: SeriesChoices; onMode: (mode: ReturnMode) => void; onChoices: (choices: SeriesChoices) => void; observations?: PublicLongTermIndustry }) {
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
  const reference = publicIndustryRelativeReference(Boolean(stock), choices);
  const referenceLabel = reference === "industry" ? "산업 평균" : "전체 후보 평균";
  const relativeLabel = reference === "industry" ? "산업 대비" : "전체 후보 대비";
  const allSeries = buildPublicIndustryComparisonSeries(row, stock, mode, reference, observations);
  const series = allSeries.filter(line => choices[line.key]);
  const unit = mode === "relative" ? "%p" : "%";
  const observed = series.flatMap(line => line.values.filter((value): value is number => value !== null));
  const lower = Math.min(0, ...observed), upper = Math.max(0, ...observed);
  const roughStep = (upper - lower || 2) / 4;
  const magnitude = 10 ** Math.floor(Math.log10(roughStep));
  const step = ([1, 2, 2.5, 5, 10].find(multiplier => multiplier * magnitude >= roughStep) || 10) * magnitude;
  const min = Math.floor(lower / step) * step - (lower === upper ? step : 0);
  const max = Math.ceil(upper / step) * step + (lower === upper ? step : 0);
  const ticks = Array.from({ length: Math.round((max - min) / step) + 1 }, (_, index) => min + index * step);
  const compact = plotWidth < 500;
  const width = plotWidth, height = compact ? 170 : 180, left = compact ? (mode === "relative" ? 58 : 50) : 76, right = compact ? 10 : 22, top = 16, bottom = height - 40;
  const pointInset = compact ? 8 : 32;
  const x = (index: number) => left + pointInset + index * (width - left - right - pointInset * 2) / 4;
  const y = (value: number) => bottom - (value - min) / (max - min) * (bottom - top);
  const describe = (index: number) => `${HORIZONS[index].label}: ${series.map(line => `${line.label} ${signed(line.values[index], unit)}`).join(", ")}`;
  function onPeriodKeyDown(event: KeyboardEvent<SVGGElement>, index: number) {
    const next = event.key === "ArrowRight" ? Math.min(4, index + 1) : event.key === "ArrowLeft" ? Math.max(0, index - 1) : event.key === "Home" ? 0 : event.key === "End" ? 4 : index;
    if (["ArrowRight", "ArrowLeft", "Home", "End", "Enter", " "].includes(event.key)) {
      event.preventDefault();
      setActivePeriod(next);
      if (next !== index) (event.currentTarget.parentNode?.querySelector(`[data-period-index='${next}']`) as SVGGElement | null)?.focus();
    }
  }
  return <section className="public-industry-chart" aria-label="기간별 수익률 비교">
    <div className="public-industry-return-controls">
      <div className="public-industry-return-mode" role="group" aria-label="수익률 표시 방식">
        <button type="button" aria-pressed={mode === "absolute"} onClick={() => onMode("absolute")}>등락률 (%)</button>
        <button type="button" aria-pressed={mode === "relative"} onClick={() => onMode("relative")}>{relativeLabel} (%p)</button>
      </div>
      <PublicInfoHint label="수익률 그래프" detail="등락률은 각 기간의 실제 수익률(%)입니다. 대비 보기는 기준선을 0으로 둔 차이(%p)입니다. 선택 기업을 켜면 산업 평균이 기준이고, 끄면 전체 후보 평균이 기준이라 산업 평균 선이 산업 상태 판단에 쓰는 초과수익과 같습니다. 전체 후보 평균은 공개 후보의 단순 평균으로 시장지수가 아닙니다. 각 가로축은 겹치는 관측 기간이며 시간순 주가 경로가 아닙니다. 5일은 5거래일이고 미관측 값은 선을 연결하지 않습니다.">ⓘ</PublicInfoHint>
      <span className="public-industry-period-reading">{HORIZONS[activePeriod].label}</span>
    </div>
    <div className="public-industry-series-controls public-industry-chart-legend" role="group" aria-label="비교 계열 선택">
      {allSeries.map(line => <label className={`public-industry-series is-${line.key}`} key={line.key}>
        <input type="checkbox" aria-label={line.key === "stock" ? "선택 기업" : line.label} checked={choices[line.key]} onChange={event => onChoices({ ...choices, [line.key]: event.target.checked })} />
        <i aria-hidden="true" /><span className="public-industry-series-label">{line.key === "stock" ? "선택 기업" : line.label}</span>
        <span className="public-industry-series-label-short" aria-hidden="true">{line.key === "stock" ? "종목" : line.key === "industry" ? "산업" : "전체 후보"}</span>
        {choices[line.key] ? <strong aria-label={`${line.label} ${HORIZONS[activePeriod].label} ${signed(line.values[activePeriod], unit)}`}>{signed(line.values[activePeriod], unit)}</strong> : null}
      </label>)}
    </div>
    <svg ref={plotRef} className="public-industry-return-plot" viewBox={`0 0 ${width} ${height}`} role="group" aria-label={`기간별 ${mode === "relative" ? `${relativeLabel} 수익률` : "실제 수익률"} 그래프`}>
      <title>{`${row.industry} 기간별 ${mode === "relative" ? `${relativeLabel} 수익률, 0은 ${referenceLabel}` : "실제 수익률"}(${unit}). 각 가로축은 서로 다른 관측 기간입니다.`}</title>
      {ticks.map(tick => <g key={tick} className={Math.abs(tick) < step / 100 ? "is-zero" : ""}><line className="public-industry-grid-line" x1={left} x2={width - right} y1={y(tick)} y2={y(tick)} /><text className="public-industry-axis" x={left - 10} y={y(tick) + 4} textAnchor="end">{formatNumber(tick, Math.abs(tick) < 1 && tick !== 0 ? 1 : 0)}{unit}</text></g>)}
      <line className="public-industry-active-period" x1={x(activePeriod)} x2={x(activePeriod)} y1={top} y2={bottom} />
      {series.map(line => <g className={`public-industry-plot-series is-${line.key}`} key={line.key} aria-label={`${line.label} 수익률 계열`}>
        <path d={publicIndustryComparisonPath(line.values, x, y)} fill="none" />
        {line.values.map((value, index) => value === null ? null : <circle key={index} cx={x(index)} cy={y(value)} r={index === activePeriod ? 4.7 : 3.5}><title>{`${line.label} ${HORIZONS[index].label} ${signed(value, unit)}`}</title></circle>)}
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

function readControls(fallbackMode: ReturnMode = "absolute"): StockControls {
  return readPublicIndustryControls(typeof window === "undefined" ? "" : window.location.search, fallbackMode);
}

const GRAPH_PREFERENCES_KEY = "kstock-public-industry-graph-preferences";
function readGraphPreferences(): GraphPreferences {
  try {
    const saved = JSON.parse(window.localStorage.getItem(GRAPH_PREFERENCES_KEY) || "null");
    const choices = saved?.choices;
    return {
      choices: choices && [choices.stock, choices.industry, choices.baseline].every(value => typeof value === "boolean")
        ? { stock: choices.stock, industry: choices.industry, baseline: choices.baseline } : null,
      mode: saved?.mode === "absolute" || saved?.mode === "relative" ? saved.mode : null,
    };
  } catch { return { choices: null, mode: null }; }
}

const LIST_SCROLL_KEY = "kstock-public-industry-list-scroll";
const SELECTION_KEY = "kstock-public-industry-selection";
function readSession(key: string) {
  try { return window.sessionStorage.getItem(key) || ""; } catch { return ""; }
}
function saveSession(key: string, value: string) {
  try { window.sessionStorage.setItem(key, value); } catch { /* Browser storage is optional for navigation. */ }
}
// Restore the company chosen before opening its detail page and returning.
function readSelection(): { industry: string; code: string | null } | null {
  try {
    const parsed = JSON.parse(readSession(SELECTION_KEY) || "null");
    return parsed && typeof parsed.industry === "string" && (parsed.code === null || typeof parsed.code === "string") ? { industry: parsed.industry, code: parsed.code } : null;
  } catch { return null; }
}

function readRequestedStock(): string | null {
  return typeof window === "undefined" ? null : new URLSearchParams(window.location.search).get("stock");
}

export function PublicIndustryWorkspace({ board, taxonomy, selectedIndustry, onSelectIndustry, candidateHrefBuilder, isLoading = false, fundamentals, fundamentalsLoading = false, financials, financialsLoading = false }: {
  board: PublicLongTermBoard;
  taxonomy: PublicLongTermTaxonomy;
  selectedIndustry: string | null;
  onSelectIndustry: (industry: string | null) => void;
  candidateHrefBuilder: (candidate: PublicLongTermCandidate) => string;
  isLoading?: boolean;
  fundamentals?: CompanyFundamentalsSnapshot | null;
  fundamentalsLoading?: boolean;
  financials?: CompanyFinancialsSnapshot | null;
  financialsLoading?: boolean;
}) {
  const requestedCode = readRequestedStock();
  const selectionRequest = useRef({ industry: selectedIndustry ? normalizeIndustryGroupKey(selectedIndustry) : null, code: requestedCode, active: requestedCode !== null });
  const [graphPreferences, setGraphPreferences] = useState(readGraphPreferences);
  const [controls, setControls] = useState(() => readControls(graphPreferences.mode || "absolute"));
  const [openGroup, setOpenGroup] = useState("");
  const [comparisonSelection, setComparisonSelection] = useState<{ industry: string; code: string | null } | null>(() => requestedCode !== null && selectedIndustry
    ? { industry: normalizeIndustryGroupKey(selectedIndustry), code: requestedCode } : readSelection());
  const [upperTab, setUpperTab] = useState<UpperTab>("returns");
  const [upperCollapsed, setUpperCollapsed] = useState(false);
  const [returnMode, setReturnMode] = useState<ReturnMode>(() => sortReturnMode(controls.sort, graphPreferences.mode || "absolute"));
  const upperId = useId();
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
  const graphObservations = isUnclassified ? undefined : normalizedTaxonomy.industries?.find(industry => normalizeIndustryGroupKey(industry.group_key || industry.industry) === selectedKey);
  const query = normalizeCandidateSearch(controls.search);
  const industryCandidates = row?.samples || [];
  const candidates = useMemo(() => industryCandidates
    .filter(candidate => candidateMatchesSearch(candidate, query))
    .sort((left, right) => comparePublicIndustryCandidates(left, right, controls.sort, controls.direction, isUnclassified)),
  [industryCandidates, controls.sort, controls.direction, query, isUnclassified]);
  const requestChanged = selectionRequest.current.industry !== selectedKey || selectionRequest.current.code !== requestedCode;
  const requestedSelectionActive = requestedCode !== null && (requestChanged || selectionRequest.current.active);
  const explicit = requestedSelectionActive && selectedKey ? { industry: selectedKey, code: requestedCode }
    : comparisonSelection?.industry === selectedKey ? comparisonSelection : null;
  const selectedStock = requestedSelectionActive ? industryCandidates.find(candidate => candidate.code === requestedCode) || null
    : explicit?.code === null ? null : candidates.find(candidate => candidate.code === explicit?.code) || candidates[0] || null;
  const seriesChoices = graphPreferences.choices || defaultPublicIndustrySeries(Boolean(selectedStock));
  const visibleRows = query
    ? rows.filter(industry => normalizeCandidateSearch(industry.industry).includes(query) || industry.samples.some(candidate => candidateMatchesSearch(candidate, query)))
    : rows;
  const stateLabels: string[] = [...LONG_TERM_INDUSTRY_STATE_ORDER, ...new Set(rows.map(industry => industry.trendLabel).filter(label => !LONG_TERM_INDUSTRY_STATE_ORDER.includes(label as LongTermIndustryStateLabel)))];

  useEffect(() => {
    if (!graphPreferences.choices && !graphPreferences.mode) return;
    try { window.localStorage.setItem(GRAPH_PREFERENCES_KEY, JSON.stringify(graphPreferences)); }
    catch { /* Keep the current choices usable when browser storage is unavailable. */ }
  }, [graphPreferences]);

  useEffect(() => {
    if (comparisonSelection) saveSession(SELECTION_KEY, JSON.stringify(comparisonSelection));
  }, [comparisonSelection]);

  useEffect(() => {
    setOpenGroup(row?.trendLabel || rows[0]?.trendLabel || "");
  }, [row?.trendLabel, rows.length]);

  useLayoutEffect(() => {
    if (listRef.current && listRef.current.getClientRects().length) listRef.current.scrollTop = Number(readSession(LIST_SCROLL_KEY)) || 0;
  }, [Boolean(selectedKey), rows.length]);

  useLayoutEffect(() => {
    const container = tableRef.current;
    if (!candidates.length || !container || container.scrollWidth <= container.clientWidth) return;
    const sorted = container.querySelector<HTMLElement>("thead th[aria-sort]");
    const sticky = container.querySelector<HTMLElement>("thead tr:first-child th:first-child");
    if (!sorted || !sticky || sorted === sticky) return;
    // Reveal the active values beside the sticky company column, without moving the page.
    const left = container.getBoundingClientRect().left + container.clientLeft;
    const visibleLeft = left + sticky.getBoundingClientRect().width;
    const visibleRight = left + container.clientWidth;
    const bounds = sorted.getBoundingClientRect();
    if (bounds.right > visibleRight) container.scrollLeft += Math.ceil(bounds.right - visibleRight);
    else if (bounds.left < visibleLeft) container.scrollLeft += Math.floor(bounds.left - visibleLeft);
  }, [selectedKey, controls.sort, returnMode, Boolean(candidates.length)]);

  useEffect(() => {
    if (requestChanged) selectionRequest.current = { industry: selectedKey, code: requestedCode, active: requestedCode !== null };
    if (previousIndustry.current !== selectedIndustry) {
      previousIndustry.current = selectedIndustry;
      const restored = readControls(graphPreferences.mode || "absolute");
      setControls(restored);
      setReturnMode(sortReturnMode(restored.sort, graphPreferences.mode || "absolute"));
      setComparisonSelection(requestedSelectionActive && selectedKey ? { industry: selectedKey, code: requestedCode } : null);
      if (tableRef.current) tableRef.current.scrollTop = 0;
      return;
    }
    if (requestChanged) {
      setComparisonSelection(requestedSelectionActive && selectedKey ? { industry: selectedKey, code: requestedCode } : null);
      return;
    }
    // Seal the initial row and a filtered-out replacement so later sorting or
    // switching the information tab cannot change the selected company.
    if (selectedKey && selectedStock && explicit?.code !== selectedStock.code) selectStock(selectedStock.code);
  }, [selectedIndustry, controls, explicit?.code, selectedKey, selectedStock?.code, graphPreferences.mode, requestChanged, requestedCode, requestedSelectionActive]);

  useEffect(() => {
    const restore = () => {
      const restored = readControls(graphPreferences.mode || "absolute");
      setControls(restored);
      setReturnMode(sortReturnMode(restored.sort, graphPreferences.mode || "absolute"));
      const code = readRequestedStock();
      selectionRequest.current = { industry: selectedKey, code, active: code !== null };
      setComparisonSelection(code !== null && selectedKey ? { industry: selectedKey, code } : readSelection());
    };
    window.addEventListener("popstate", restore);
    return () => window.removeEventListener("popstate", restore);
  }, [graphPreferences.mode, selectedKey]);

  function selectStock(code: string | null) {
    if (!selectedKey) return;
    const url = new URL(window.location.href);
    // Keep an explicit entry URL aligned with manual choices, including after returning from detail.
    if (url.searchParams.has("stock")) {
      if (code === null) url.searchParams.delete("stock"); else url.searchParams.set("stock", code);
      window.history.replaceState(window.history.state, "", `${url.pathname}${url.search}${url.hash}`);
    }
    const requested = url.searchParams.get("stock");
    selectionRequest.current = { industry: selectedKey, code: requested, active: requested !== null };
    setComparisonSelection({ industry: selectedKey, code });
  }

  function updateControls(patch: Partial<StockControls>) {
    const next = { ...controls, ...patch };
    setControls(next);
    if (tableRef.current) tableRef.current.scrollTop = 0;
    const url = new URL(window.location.href);
    for (const [key, value] of [["stock_q", next.search.trim()], ["stock_sort", next.sort === DEFAULT_SORT ? "" : next.sort], ["stock_dir", next.direction]]) {
      if (value) url.searchParams.set(key, value); else url.searchParams.delete(key);
    }
    url.searchParams.delete("stock_page");
    url.searchParams.delete("sub_industry");
    window.history.replaceState(window.history.state, "", `${url.pathname}${url.search}${url.hash}`);
  }

  function toggleSort(sort: StockSortKey) {
    updateControls(sort === controls.sort ? { direction: controls.direction === "desc" ? "asc" : "desc" } : { sort, direction: sort === "name" ? "asc" : "desc" });
  }

  function changeReturnMode(mode: ReturnMode) {
    setReturnMode(mode);
    setGraphPreferences(previous => ({ ...previous, mode }));
    const period = HORIZONS.find(period => period.stock === controls.sort || period.relative === controls.sort);
    if (period) updateControls({ sort: mode === "absolute" ? period.stock : period.relative });
  }

  function onTabKeyDown(event: KeyboardEvent<HTMLButtonElement>, index: number) {
    if (!["ArrowRight", "ArrowLeft", "Home", "End"].includes(event.key)) return;
    event.preventDefault();
    const next = publicIndustryTabIndex(index, event.key);
    setUpperTab(UPPER_TABS[next].key);
    (event.currentTarget.parentElement?.querySelectorAll<HTMLButtonElement>("[role='tab']")[next])?.focus();
  }

  function chooseIndustry(key: string | null) {
    if (listRef.current && listRef.current.getClientRects().length) saveSession(LIST_SCROLL_KEY, String(listRef.current.scrollTop));
    if (key !== selectedKey) {
      // Industry navigation carries existing query parameters; its first row starts a fresh selection.
      selectionRequest.current = { industry: key ? normalizeIndustryGroupKey(key) : null, code: requestedCode, active: false };
      setComparisonSelection(null);
    }
    onSelectIndustry(key);
  }

  const sortMark = (sort: StockSortKey) => controls.sort === sort ? <span aria-hidden="true">{controls.direction === "desc" ? " ↓" : " ↑"}</span> : null;
  const ariaSort = (sort: StockSortKey) => controls.sort === sort ? (controls.direction === "desc" ? "descending" : "ascending") : undefined;

  if (isLoading && !rows.length) return <EmptyState title="불러오는 중" description="산업 흐름과 연결 종목을 준비하고 있습니다." />;
  if (!rows.length) return <EmptyState title="산업 데이터가 아직 없습니다" />;

  const head = <SelectionHead stock={selectedStock} detailHref={selectedStock ? candidateHrefBuilder(selectedStock) : null} onClear={() => selectStock(null)}
    unavailableCode={requestedSelectionActive && !selectedStock && !isLoading ? requestedCode ?? undefined : undefined} />;
  const search = <section className="scanner-command" aria-label="종목 검색">
    <div className="scanner-command-main">
      <div className="field-block scanner-search-field">
        <div className="scanner-search-heading"><label htmlFor="industry-search-input">종목명·코드·산업</label></div>
        <div className="scanner-search-input-row public-industry-search-row">
          <input id="industry-search-input" type="search" value={controls.search} onChange={event => updateControls({ search: event.target.value })} placeholder="종목명·코드·산업" aria-label="종목 검색" autoComplete="off" />
        </div>
      </div>
    </div>
  </section>;

  return <div className={`public-industry-page${selectedKey ? " has-industry-selection" : ""}`}>
    <div className="public-industry-workspace">
      <div className="public-industry-left">
      <PublicControlShell className="scanner-public-control-shell public-industry-control" search={search}
        meta={row ? <span className="public-industry-meta"><span>{row.industry}</span><span className={`public-industry-current-state is-${row.trendTone}`}>{row.trendLabel}</span></span> : null} />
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
      </div>
      {row ? <section className="public-industry-detail" aria-label={`${row.industry} 종목 비교`}>
        <header className="public-industry-mobile-title">
          <button className="public-industry-mobile-back" type="button" aria-label="산업 목록으로 돌아가기" onClick={() => chooseIndustry(null)}>←</button>
          <h2>{row.industry}</h2>
          <span className={`public-industry-current-state is-${row.trendTone}`}>{row.trendLabel}</span>
        </header>
        <div className={`public-industry-upper${upperCollapsed ? " is-collapsed" : ""}${upperTab !== "returns" ? " is-company-info" : ""}`}>
          <div className="public-industry-upper-head">
            {head}
            <button type="button" className="public-industry-collapse" aria-expanded={!upperCollapsed} aria-controls={`${upperId}-content`} onClick={() => setUpperCollapsed(value => !value)}>{upperCollapsed ? "상단 펼치기" : "상단 접기"}<span aria-hidden="true">{upperCollapsed ? "⌄" : "⌃"}</span></button>
          </div>
          <div id={`${upperId}-content`} hidden={upperCollapsed}>
            <div className="public-industry-tabs" role="tablist" aria-label="선택 기업 정보">
              {UPPER_TABS.map((tab, index) => <button key={tab.key} id={`${upperId}-${tab.key}`} type="button" role="tab" aria-selected={upperTab === tab.key} aria-controls={`${upperId}-panel`} tabIndex={upperTab === tab.key ? 0 : -1} onClick={() => setUpperTab(tab.key)} onKeyDown={event => onTabKeyDown(event, index)}>{tab.label}</button>)}
            </div>
            <div className={`public-industry-tab-panel${upperTab !== "returns" ? " company-info-panel" : ""}`} id={`${upperId}-panel`} role="tabpanel" aria-labelledby={`${upperId}-${upperTab}`} tabIndex={0}>
              {upperTab === "returns" ? <ReturnComparison row={row} stock={selectedStock} mode={returnMode} choices={seriesChoices} observations={graphObservations} onMode={changeReturnMode} onChoices={choices => setGraphPreferences(previous => ({ ...previous, choices }))} />
                : selectedStock ? <IndustryCompanyDetails stock={selectedStock} fundamentals={fundamentals} fundamentalsLoading={fundamentalsLoading} financials={financials} financialsLoading={financialsLoading} />
                  : <p className="public-industry-unavailable" role="status">{candidates.length ? "선택된 종목이 없습니다." : "현재 조건에 맞는 종목이 없습니다."}</p>}
            </div>
          </div>
        </div>
        {upperCollapsed || upperTab !== "returns" ? <div className="public-industry-table-controls">
          <div className="public-industry-return-mode" role="group" aria-label="종목 비교표 수익률 표시 방식">
            <button type="button" aria-pressed={returnMode === "absolute"} onClick={() => changeReturnMode("absolute")}>등락률 (%)</button>
            <button type="button" aria-pressed={returnMode === "relative"} onClick={() => changeReturnMode("relative")}>산업 대비 (%p)</button>
          </div>
        </div> : null}
        <div className="public-industry-stock-table-scroll" ref={tableRef} tabIndex={0} role="region" aria-label="종목 비교표">
          <table className="public-industry-stock-table">
            <thead><tr><th rowSpan={2} scope="col" aria-sort={ariaSort("name")}><button type="button" className="public-industry-sort" onClick={() => toggleSort("name")}>종목{sortMark("name")}</button></th><th colSpan={5} scope="colgroup">{returnMode === "absolute" ? "등락률 (%)" : "산업 대비 수익률 (%p)"} <PublicInfoHint label="종목 비교표 수익률" detail={`${returnMode === "absolute" ? "등락률은 각 기간의 실제 수익률(%)입니다." : "산업 대비 수익률은 종목 수익률에서 같은 산업 평균을 뺀 차이(%p)입니다. +4.0%p면 산업 평균보다 4.0%p 높았다는 뜻입니다."} 기간 열을 누르면 표시된 수치로 정렬하며, 미관측은 항상 뒤에 둡니다.`}>ⓘ</PublicInfoHint></th></tr><tr>{HORIZONS.map(period => { const key = returnMode === "absolute" ? period.stock : period.relative; return <th scope="col" key={period.label} aria-sort={ariaSort(key)}><button type="button" className="public-industry-sort" onClick={() => toggleSort(key)}>{period.label}{sortMark(key)}</button></th>; })}</tr></thead>
            <tbody>{candidates.map(candidate => {
              const selected = selectedStock?.code === candidate.code;
              const name = candidate.name || candidate.code;
              const chooseStock = () => selectStock(candidate.code);
              return <tr key={candidate.code} className={`public-industry-stock-row${selected ? " is-selected" : ""}`} onClick={event => { if (!(event.target as HTMLElement).closest("a, button, input, select")) chooseStock(); }}>
                <th scope="row"><button type="button" className="public-industry-stock-name" title={name} aria-label={`${name} 기업 선택`} aria-pressed={selected} onClick={chooseStock}>{name}</button></th>
                {HORIZONS.map(period => { const value = candidateReturn(candidate, returnMode === "absolute" ? period.stock : period.relative, isUnclassified); return <td className={`public-industry-return-value is-${value === null ? "empty" : value > 0 ? "positive" : value < 0 ? "negative" : "flat"}`} key={period.label}>{value === null ? "–" : signed(value)}</td>; })}
              </tr>;
            })}</tbody>
          </table>
          {!candidates.length ? <p className="public-industry-empty" role="status">{industryCandidates.length ? "이 산업에 일치하는 종목이 없습니다." : "종목이 없습니다."}{controls.search ? <button type="button" onClick={() => updateControls({ search: "" })}>검색 지우기</button> : null}</p> : null}
        </div>
      </section> : <div className="public-industry-unselected"><p>{selectedKey ? "선택한 산업을 찾을 수 없습니다." : "왼쪽에서 산업을 고르세요."}</p>{selectedKey ? <button type="button" onClick={() => chooseIndustry(null)}>산업 목록으로 돌아가기</button> : null}</div>}
    </div>
  </div>;
}

