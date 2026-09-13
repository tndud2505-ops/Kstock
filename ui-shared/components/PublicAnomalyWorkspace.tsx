import { useEffect, useMemo, useState, type CSSProperties, type ReactNode } from "react";
import type {
  PublicAnomalyRiskRow,
  PublicAnomalySummary,
} from "../types/publicAnomaly";
import { PublicControlShell } from "./PublicControlShell";
import { PublicInfoHint } from "./PublicInfoHint";
import { ResizableTableHeader, useResizableTableColumns, type ResizableColumnSpec } from "./ResizableTableHeader";
import { formatInteger, formatNumber } from "../utils/formatters";
import {
  DEFAULT_ANOMALY_SIMULATION_SETTINGS,
  computePublicAnomalyPenaltyMetrics,
  normalizeAnomalyCompositeWeights,
  normalizeAnomalyPeriodWeights,
  normalizeAnomalyShortEvidenceWeights,
  normalizeAnomalySimulationSettings,
  readAnomalySimulationSettings,
  type PublicAnomalySimulationSettings,
} from "../utils/anomalySimulationSettings";
import { PUBLIC_PARAMETER_SETTINGS_EVENT } from "../utils/publicParameterSettings";

const LABEL_NOT_OBSERVED = "미관측";
const ANOMALY_PAGE_SIZE = 25;
const ANOMALY_QUERY_KEYS = {
  search: "anomaly_q",
  sort: "anomaly_sort",
  direction: "anomaly_dir",
  page: "anomaly_page",
} as const;

type SortKey =
  | "name"
  | "riskScore"
  | "shortRatio"
  | "shortRatio5d"
  | "shortRatio20d"
  | "shortValue"
  | "shortValueRatio"
  | "shortValueMultiple"
  | "loanChange";
type SortDirection = "asc" | "desc";
type RankedRiskRow = {
  row: PublicAnomalyRiskRow;
  riskScore: number | null;
  penalty: number | null;
};
type AnomalyUniverseRow = {
  code: string;
  name: string;
  anomaly_risk_score?: number | null;
  anomaly_risk_coverage_ratio?: number | null;
  anomaly_risk_confidence?: string | null;
  short_trade_ratio?: number | null;
  short_trade_ratio_5d?: number | null;
  short_trade_ratio_20d?: number | null;
  short_trade_qty?: number | null;
  short_trade_qty_5d?: number | null;
  short_trade_qty_20d?: number | null;
  short_trade_value_krw?: number | null;
  short_trade_value_ratio?: number | null;
  short_trade_value_40d_avg_krw?: number | null;
  short_trade_value_40d_multiple?: number | null;
  short_avg_price_krw?: number | null;
  net_short_balance_ratio?: number | null;
  net_short_balance_change_5d_pct?: number | null;
  net_short_component_status?: string | null;
  short_component_status?: string | null;
  loan_component_status?: string | null;
  loan_change_5d_pct?: number | null;
  loan_balance?: number | null;
  short_overheat_component_status?: "observed" | "missing" | "not_collected" | null;
  short_overheat_designated?: boolean | null;
  short_overheat_restriction_start_date?: string | null;
  short_overheat_restriction_end_date?: string | null;
  anomaly_risk_scoring_version?: string | null;
};

function hasNumber(value: unknown): value is number {
  return typeof value === "number" && Number.isFinite(value);
}

function normalizeSearch(value: string) {
  return value.trim().toLowerCase().replace(/\s+/g, "");
}

function readAnomalySearchParam(key: string) {
  if (typeof window === "undefined") return "";
  return new URLSearchParams(window.location.search).get(key) || "";
}

function readAnomalySort(): SortKey {
  const value = readAnomalySearchParam(ANOMALY_QUERY_KEYS.sort);
  if (value === "penalty") return "riskScore";
  return value === "name"
    || value === "riskScore"
    || value === "shortRatio"
    || value === "shortRatio5d"
    || value === "shortRatio20d"
    || value === "shortValue"
    || value === "shortValueRatio"
    || value === "shortValueMultiple"
    || value === "loanChange"
    ? value
    : "riskScore";
}

function readAnomalySortDirection(): SortDirection {
  return readAnomalySearchParam(ANOMALY_QUERY_KEYS.direction) === "asc" ? "asc" : "desc";
}

function readAnomalyPageIndex() {
  const value = Number.parseInt(readAnomalySearchParam(ANOMALY_QUERY_KEYS.page), 10);
  return Number.isFinite(value) && value > 0 ? value - 1 : 0;
}

function formatOptional(value: number | null | undefined, formatter: (value: number) => string) {
  return hasNumber(value) ? formatter(value) : LABEL_NOT_OBSERVED;
}

function clamp(value: number, minimum = 0, maximum = 100) {
  return Math.max(minimum, Math.min(maximum, value));
}

function riskMetrics(row: PublicAnomalyRiskRow, settings: PublicAnomalySimulationSettings) {
  const computed = computePublicAnomalyPenaltyMetrics(row, settings);
  return { riskScore: computed.riskScore, penalty: computed.penalty };
}

function mergeRiskRows(
  summary: PublicAnomalySummary | null | undefined,
  universeRows: AnomalyUniverseRow[],
) {
  const riskRows = summary?.risk_pressure || [];
  const shortRows = summary?.short_pressure || [];
  const loanRows = summary?.loan_pressure || [];
  const riskByCode = new Map(riskRows.map((row) => [row.code, row]));
  const shortByCode = new Map(shortRows.map((row) => [row.code, row]));
  const loanByCode = new Map(loanRows.map((row) => [row.code, row]));
  const identities = new Map<string, { code: string; name: string; signal?: AnomalyUniverseRow }>();

  universeRows.forEach((row) => identities.set(row.code, { code: row.code, name: row.name, signal: row }));
  riskRows.forEach((row) => {
    if (!identities.has(row.code)) identities.set(row.code, { code: row.code, name: row.name });
  });
  shortRows.forEach((row) => {
    if (!identities.has(row.code)) identities.set(row.code, { code: row.code, name: row.name });
  });
  loanRows.forEach((row) => {
    if (!identities.has(row.code)) identities.set(row.code, { code: row.code, name: row.name });
  });

  return Array.from(identities.values()).map(({ code, name, signal }) => {
    const risk = riskByCode.get(code);
    const short = shortByCode.get(code);
    const loan = loanByCode.get(code);
    const shortTradeRatio = risk?.short_trade_ratio ?? short?.short_trade_ratio ?? signal?.short_trade_ratio ?? null;
    const loanChange5d = risk?.loan_change_5d_pct ?? loan?.loan_change_5d_pct ?? signal?.loan_change_5d_pct ?? null;
    const explicitShortStatus = risk?.short_component_status ?? signal?.short_component_status;
    const shortStatus = explicitShortStatus ?? (hasNumber(shortTradeRatio) ? "observed" : "missing");
    const shortObserved = shortStatus === "observed";
    const explicitLoanStatus = risk?.loan_component_status ?? signal?.loan_component_status;
    const loanStatus = explicitLoanStatus ?? (hasNumber(loanChange5d) ? "observed" : "missing");
    const loanObserved = loanStatus === "observed";
    return {
      code,
      name: risk?.name || short?.name || loan?.name || name,
      anomaly_risk_score: risk?.anomaly_risk_score ?? signal?.anomaly_risk_score ?? null,
      anomaly_risk_coverage_ratio: risk?.anomaly_risk_coverage_ratio ?? signal?.anomaly_risk_coverage_ratio ?? null,
      anomaly_risk_confidence: risk?.anomaly_risk_confidence ?? signal?.anomaly_risk_confidence ?? null,
      short_component_status: shortStatus,
      short_trade_ratio: shortTradeRatio,
      short_trade_ratio_5d: risk?.short_trade_ratio_5d ?? short?.short_trade_ratio_5d ?? signal?.short_trade_ratio_5d ?? null,
      short_trade_ratio_20d: risk?.short_trade_ratio_20d ?? short?.short_trade_ratio_20d ?? signal?.short_trade_ratio_20d ?? null,
      short_trade_qty: risk?.short_trade_qty ?? short?.short_trade_qty ?? signal?.short_trade_qty ?? null,
      short_trade_qty_5d: risk?.short_trade_qty_5d ?? short?.short_trade_qty_5d ?? signal?.short_trade_qty_5d ?? null,
      short_trade_qty_20d: risk?.short_trade_qty_20d ?? short?.short_trade_qty_20d ?? signal?.short_trade_qty_20d ?? null,
      short_trade_value_krw: risk?.short_trade_value_krw ?? short?.short_trade_value_krw ?? signal?.short_trade_value_krw ?? null,
      short_trade_value_ratio: risk?.short_trade_value_ratio ?? short?.short_trade_value_ratio ?? signal?.short_trade_value_ratio ?? null,
      short_trade_value_40d_avg_krw: risk?.short_trade_value_40d_avg_krw ?? short?.short_trade_value_40d_avg_krw ?? signal?.short_trade_value_40d_avg_krw ?? null,
      short_trade_value_40d_multiple: risk?.short_trade_value_40d_multiple ?? short?.short_trade_value_40d_multiple ?? signal?.short_trade_value_40d_multiple ?? null,
      short_avg_price_krw: risk?.short_avg_price_krw ?? short?.short_avg_price_krw ?? signal?.short_avg_price_krw ?? null,
      net_short_balance_ratio: risk?.net_short_balance_ratio ?? signal?.net_short_balance_ratio ?? null,
      net_short_balance_change_5d_pct: risk?.net_short_balance_change_5d_pct ?? signal?.net_short_balance_change_5d_pct ?? null,
      net_short_component_status: risk?.net_short_component_status ?? signal?.net_short_component_status ?? "not_collected",
      loan_component_status: loanStatus,
      loan_balance: risk?.loan_balance ?? loan?.loan_balance ?? signal?.loan_balance ?? null,
      loan_change_5d_pct: loanChange5d,
      short_overheat_component_status: risk?.short_overheat_component_status ?? signal?.short_overheat_component_status ?? "not_collected",
      short_overheat_designated: risk?.short_overheat_designated ?? signal?.short_overheat_designated ?? null,
      short_overheat_restriction_start_date: risk?.short_overheat_restriction_start_date ?? signal?.short_overheat_restriction_start_date ?? null,
      short_overheat_restriction_end_date: risk?.short_overheat_restriction_end_date ?? signal?.short_overheat_restriction_end_date ?? null,
      risk_policy_version: risk?.risk_policy_version ?? signal?.anomaly_risk_scoring_version ?? "short-loan-composite-risk-v1",
      status: shortObserved
        ? (loanObserved ? "공매도·대차 집계" : "공매도 집계")
        : "공매도 미집계",
    } satisfies PublicAnomalyRiskRow;
  });
}

function dataStatus(row: PublicAnomalyRiskRow) {
  if (row.short_component_status !== "observed") return "공매도 미집계";
  if (row.loan_component_status === "observed") return "공매도·대차 5일";
  if (hasNumber(row.loan_balance)) return "공매도·대차 잔고";
  return "공매도";
}

function compareNullable(
  left: number | null | undefined,
  right: number | null | undefined,
  direction: SortDirection,
) {
  const leftValid = hasNumber(left);
  const rightValid = hasNumber(right);
  if (!leftValid && !rightValid) return 0;
  if (!leftValid) return 1;
  if (!rightValid) return -1;
  return direction === "asc" ? left - right : right - left;
}

function formatSignedPercent(value: number) {
  return `${value > 0 ? "+" : ""}${formatNumber(value, 1)}%`;
}

function penaltyLabel(penalty: number | null, maxPenalty: number) {
  if (penalty === null) return "미적용";
  if (maxPenalty <= 0) return "감점 미적용";
  return penalty > 0 ? `-${formatNumber(penalty, 1)}점` : "0.0점";
}

function riskScoreLabel(riskScore: number | null) {
  return riskScore === null ? "미산출" : formatNumber(riskScore, 1);
}

function percentLabel(value: number | null | undefined, digits = 1) {
  return formatOptional(value, (item) => `${formatNumber(item, digits)}%`);
}

function shortQuantityLabel(value: number | null | undefined) {
  return hasNumber(value) ? `공매도 ${formatInteger(value)}주` : null;
}

function loanBalanceLabel(value: number | null | undefined) {
  return hasNumber(value) ? `잔고 ${formatInteger(value)}주` : null;
}

function loanChangeLabel(row: PublicAnomalyRiskRow) {
  if (row.loan_component_status === "not_collected") return "미수집";
  return formatOptional(row.loan_change_5d_pct, formatSignedPercent);
}

function tradeValueLabel(value: number | null | undefined) {
  if (!hasNumber(value)) return null;
  if (Math.abs(value) >= 100_000_000) return `공매도 ${formatNumber(value / 100_000_000, 1)}억원`;
  if (Math.abs(value) >= 10_000) return `공매도 ${formatNumber(value / 10_000, 0)}만원`;
  return `공매도 ${formatInteger(value)}원`;
}

function tradeValueMultipleLabel(value: number | null | undefined) {
  return hasNumber(value) && value >= 0 && value < 999_999
    ? `${formatNumber(value, 2)}배`
    : LABEL_NOT_OBSERVED;
}

type AnomalyObservationItem = {
  label: string;
  value: string;
};

function observationItems(row: PublicAnomalyRiskRow): AnomalyObservationItem[] {
  return [
    hasNumber(row.short_trade_ratio) ? {
      label: "당일 거래량 비중",
      value: `${formatNumber(row.short_trade_ratio, 2)}%`,
    } : null,
    hasNumber(row.short_trade_ratio_5d) ? {
      label: "5일 평균 거래량 비중",
      value: `${formatNumber(row.short_trade_ratio_5d, 2)}%`,
    } : null,
    hasNumber(row.short_trade_ratio_20d) ? {
      label: "20일 평균 거래량 비중",
      value: `${formatNumber(row.short_trade_ratio_20d, 2)}%`,
    } : null,
    hasNumber(row.short_trade_qty) ? {
      label: "당일 공매도 수량",
      value: `${formatInteger(row.short_trade_qty)}주`,
    } : null,
    hasNumber(row.short_trade_value_ratio) ? {
      label: "공매도 거래대금 비중",
      value: `${formatNumber(row.short_trade_value_ratio, 2)}%`,
    } : null,
    hasNumber(row.short_trade_value_krw) ? {
      label: "당일 공매도 거래대금",
      value: tradeValueLabel(row.short_trade_value_krw) || LABEL_NOT_OBSERVED,
    } : null,
    hasNumber(row.short_trade_value_40d_multiple) ? {
      label: "거래대금 40일 대비",
      value: tradeValueMultipleLabel(row.short_trade_value_40d_multiple),
    } : null,
    hasNumber(row.loan_balance) ? {
      label: "대차잔고",
      value: `${formatInteger(row.loan_balance)}주`,
    } : null,
    hasNumber(row.loan_change_5d_pct) ? {
      label: "대차잔고 5일 변화",
      value: formatSignedPercent(row.loan_change_5d_pct),
    } : null,
  ].filter((item): item is AnomalyObservationItem => Boolean(item));
}

function ObservationList({ row, labels }: { row: PublicAnomalyRiskRow; labels?: string[] }) {
  const items = observationItems(row).filter((item) => !labels || labels.includes(item.label));
  if (!items.length) return <span className="anomaly-observation-empty">관측값 없음</span>;
  return (
    <dl className="anomaly-observation-list">
      {items.map((item) => (
        <div key={item.label}>
          <dt>{item.label}</dt>
          <dd>{item.value}</dd>
        </div>
      ))}
    </dl>
  );
}

function Feedback({
  title,
  description,
  tone,
}: {
  title: string;
  description: string;
  tone: "loading" | "error" | "empty";
}) {
  return (
    <div
      className={`anomaly-feedback is-${tone}`}
      role={tone === "error" ? "alert" : "status"}
      aria-live={tone === "error" ? "assertive" : "polite"}
    >
      <strong>{title}</strong>
      <p>{description}</p>
    </div>
  );
}

function StockIdentity({
  code,
  name,
  renderLink,
  showCode = true,
}: {
  code: string;
  name: string;
  renderLink: (props: { to: string; className: string; children: ReactNode }) => ReactNode;
  showCode?: boolean;
}) {
  return (
    <>
      {renderLink({
        to: `/stocks/${code}`,
        className: "anomaly-hub-stock-link",
        children: (
          <>
            <strong>{name}</strong>
            {showCode ? <span>{code}</span> : null}
          </>
        ),
      })}
    </>
  );
}

function SortButton({
  sortKey,
  activeKey,
  direction,
  label,
  detail,
  onSort,
}: {
  sortKey: SortKey;
  activeKey: SortKey;
  direction: SortDirection;
  label: string;
  detail?: ReactNode;
  onSort: (key: SortKey) => void;
}) {
  const active = activeKey === sortKey;
  return (
    <button
      type="button"
      className={`anomaly-sort-button${active ? " is-active" : ""}`}
      aria-label={`${label} 정렬`}
      aria-pressed={active}
      onClick={() => onSort(sortKey)}
    >
      <span>
        {detail ? (
          <PublicInfoHint label={label} detail={detail} focusable={false} touchEnabled={false}>
            <span>{label}</span>
          </PublicInfoHint>
        ) : label}
      </span>
      {active ? <span aria-hidden="true">{direction === "desc" ? "↓" : "↑"}</span> : null}
    </button>
  );
}

function visiblePageItems(pageIndex: number, pageCount: number) {
  if (pageCount <= 7) return Array.from({ length: pageCount }, (_, index) => index);
  if (pageIndex <= 3) return [0, 1, 2, 3, 4, "ellipsis", pageCount - 1] as const;
  if (pageIndex >= pageCount - 4) return [0, "ellipsis", pageCount - 5, pageCount - 4, pageCount - 3, pageCount - 2, pageCount - 1] as const;
  return [0, "ellipsis", pageIndex - 1, pageIndex, pageIndex + 1, "ellipsis", pageCount - 1] as const;
}

function AnomalyPagination({
  pageIndex,
  pageCount,
  totalItems,
  onSelect,
}: {
  pageIndex: number;
  pageCount: number;
  totalItems: number;
  onSelect: (pageIndex: number) => void;
}) {
  if (pageCount <= 1) return null;
  const firstItem = pageIndex * ANOMALY_PAGE_SIZE + 1;
  const lastItem = Math.min(firstItem + ANOMALY_PAGE_SIZE - 1, totalItems);
  const pageItems = visiblePageItems(pageIndex, pageCount);
  return (
    <div className="anomaly-pagination" role="navigation" aria-label="공매도 종목 페이지">
      <span>{`${firstItem}-${lastItem} / ${totalItems}종목`}</span>
      <div className="anomaly-pagination-controls">
        <button type="button" className="anomaly-page-nav" disabled={pageIndex <= 0} onClick={() => onSelect(Math.max(pageIndex - 1, 0))}>
          이전
        </button>
        <div className="anomaly-page-number-group" aria-label="페이지 번호">
          {pageItems.map((item, index) => item === "ellipsis" ? (
            <span key={`ellipsis-${index}`} className="anomaly-page-ellipsis" aria-hidden="true">…</span>
          ) : (
            <button
              key={item}
              type="button"
              className={`anomaly-page-number${pageIndex === item ? " is-active" : ""}`}
              aria-current={pageIndex === item ? "page" : undefined}
              aria-label={`${item + 1}페이지`}
              onClick={() => onSelect(item)}
            >
              {item + 1}
            </button>
          ))}
        </div>
        <button type="button" className="anomaly-page-nav" disabled={pageIndex >= pageCount - 1} onClick={() => onSelect(Math.min(pageIndex + 1, pageCount - 1))}>
          다음
        </button>
      </div>
    </div>
  );
}

export function PublicAnomalyWorkspace({
  summary,
  universeRows = [],
  maxPenalty = 10,
  defaultSettings,
  profileFingerprint,
  isLoading = false,
  isError = false,
  errorDescription,
  renderStockLink,
  publicControls = false,
}: {
  summary?: PublicAnomalySummary | null;
  universeRows?: AnomalyUniverseRow[];
  maxPenalty?: number;
  defaultSettings?: PublicAnomalySimulationSettings;
  profileFingerprint?: string;
  isLoading?: boolean;
  isError?: boolean;
  errorDescription: string;
  renderStockLink: (props: { to: string; className: string; children: ReactNode }) => ReactNode;
  publicControls?: boolean;
}) {
  const [search, setSearch] = useState(() => readAnomalySearchParam(ANOMALY_QUERY_KEYS.search));
  const [sortKey, setSortKey] = useState<SortKey>(readAnomalySort);
  const [sortDirection, setSortDirection] = useState<SortDirection>(readAnomalySortDirection);
  const [pageIndex, setPageIndex] = useState(readAnomalyPageIndex);
  const configuredSettings = useMemo(
    () => normalizeAnomalySimulationSettings(defaultSettings ?? {
      ...DEFAULT_ANOMALY_SIMULATION_SETTINGS,
      maxPenalty: clamp(maxPenalty, 0, 10),
    }),
    [defaultSettings, maxPenalty],
  );
  const configuredSettingsSignature = JSON.stringify(configuredSettings);
  const [displaySettings, setDisplaySettings] = useState<PublicAnomalySimulationSettings>(
    () => readAnomalySimulationSettings(configuredSettings, profileFingerprint),
  );
  const [hasResolvedInitialSort, setHasResolvedInitialSort] = useState(() => Boolean(readAnomalySearchParam(ANOMALY_QUERY_KEYS.sort)));
  const normalizedMaxPenalty = displaySettings.maxPenalty;
  const displayPeriodWeights = normalizeAnomalyPeriodWeights(displaySettings);
  const displayCompositeWeights = normalizeAnomalyCompositeWeights(displaySettings);
  const displayEvidenceWeights = normalizeAnomalyShortEvidenceWeights(displaySettings);
  const mergedRows = useMemo(
    () => mergeRiskRows(summary, universeRows),
    [summary, universeRows],
  );
  const normalizedSearch = normalizeSearch(search);
  const rankedRows = useMemo<RankedRiskRow[]>(() => {
    const rows = mergedRows
        .map((row) => ({ row, ...riskMetrics(row, displaySettings) }))
      .filter(({ row }) => {
        if (!normalizedSearch) return true;
        return normalizeSearch(row.name).includes(normalizedSearch)
          || normalizeSearch(row.code).includes(normalizedSearch);
      });
    return rows.sort((left, right) => {
      if (sortKey === "name") {
        const compared = left.row.name.localeCompare(right.row.name, "ko");
        return sortDirection === "asc" ? compared : -compared;
      }
      const values: Record<Exclude<SortKey, "name">, [number | null | undefined, number | null | undefined]> = {
        riskScore: [left.riskScore, right.riskScore],
        shortRatio: [left.row.short_trade_ratio, right.row.short_trade_ratio],
        shortRatio5d: [left.row.short_trade_ratio_5d, right.row.short_trade_ratio_5d],
        shortRatio20d: [left.row.short_trade_ratio_20d, right.row.short_trade_ratio_20d],
        shortValue: [left.row.short_trade_value_krw, right.row.short_trade_value_krw],
        shortValueRatio: [left.row.short_trade_value_ratio, right.row.short_trade_value_ratio],
        shortValueMultiple: [left.row.short_trade_value_40d_multiple, right.row.short_trade_value_40d_multiple],
        loanChange: [left.row.loan_change_5d_pct, right.row.loan_change_5d_pct],
      };
      const compared = compareNullable(...values[sortKey], sortDirection);
      return compared || left.row.name.localeCompare(right.row.name, "ko");
    });
  }, [displaySettings, mergedRows, normalizedSearch, sortDirection, sortKey]);

  const pageCount = Math.max(1, Math.ceil(rankedRows.length / ANOMALY_PAGE_SIZE));
  const visibleRows = rankedRows.slice(pageIndex * ANOMALY_PAGE_SIZE, (pageIndex + 1) * ANOMALY_PAGE_SIZE);
  const riskScoreAvailableCount = mergedRows.filter((row) => riskMetrics(row, displaySettings).riskScore !== null).length;
  const observedShortCount = mergedRows.filter((row) => row.short_component_status === "observed").length;

  useEffect(() => {
    const syncSharedParameterSettings = () => {
      setDisplaySettings(readAnomalySimulationSettings(configuredSettings, profileFingerprint));
    };
    window.addEventListener(PUBLIC_PARAMETER_SETTINGS_EVENT, syncSharedParameterSettings);
    window.addEventListener("storage", syncSharedParameterSettings);
    return () => {
      window.removeEventListener(PUBLIC_PARAMETER_SETTINGS_EVENT, syncSharedParameterSettings);
      window.removeEventListener("storage", syncSharedParameterSettings);
    };
  }, [configuredSettings, profileFingerprint]);

  useEffect(() => {
    setDisplaySettings(readAnomalySimulationSettings(configuredSettings, profileFingerprint));
  }, [configuredSettingsSignature, profileFingerprint]);

  useEffect(() => {
    if (isLoading && !mergedRows.length) return;
    setPageIndex((current) => Math.min(current, Math.max(pageCount - 1, 0)));
  }, [isLoading, mergedRows.length, pageCount]);

  useEffect(() => {
    if (isLoading || hasResolvedInitialSort) return;
    if (riskScoreAvailableCount === 0 && observedShortCount > 0) {
      setSortKey("shortRatio");
      setSortDirection("desc");
    }
    setHasResolvedInitialSort(true);
  }, [hasResolvedInitialSort, isLoading, observedShortCount, riskScoreAvailableCount]);

  useEffect(() => {
    if (typeof window === "undefined") return;
    const url = new URL(window.location.href);
    if (search.trim()) url.searchParams.set(ANOMALY_QUERY_KEYS.search, search.trim());
    else url.searchParams.delete(ANOMALY_QUERY_KEYS.search);
    if (sortKey !== "riskScore") url.searchParams.set(ANOMALY_QUERY_KEYS.sort, sortKey);
    else url.searchParams.delete(ANOMALY_QUERY_KEYS.sort);
    if (sortDirection !== "desc") url.searchParams.set(ANOMALY_QUERY_KEYS.direction, sortDirection);
    else url.searchParams.delete(ANOMALY_QUERY_KEYS.direction);
    if (pageIndex > 0) url.searchParams.set(ANOMALY_QUERY_KEYS.page, String(pageIndex + 1));
    else url.searchParams.delete(ANOMALY_QUERY_KEYS.page);
    const nextLocation = `${url.pathname}${url.search}${url.hash}`;
    const currentLocation = `${window.location.pathname}${window.location.search}${window.location.hash}`;
    if (nextLocation !== currentLocation) window.history.replaceState(window.history.state, "", nextLocation);
  }, [pageIndex, search, sortDirection, sortKey]);

  useEffect(() => {
    if (typeof window === "undefined") return undefined;
    const restoreControls = () => {
      setSearch(readAnomalySearchParam(ANOMALY_QUERY_KEYS.search));
      setSortKey(readAnomalySort());
      setSortDirection(readAnomalySortDirection());
      setPageIndex(readAnomalyPageIndex());
    };
    window.addEventListener("popstate", restoreControls);
    return () => window.removeEventListener("popstate", restoreControls);
  }, []);

  const handleSort = (nextKey: SortKey) => {
    setPageIndex(0);
    if (nextKey === sortKey) {
      setSortDirection((current) => (current === "desc" ? "asc" : "desc"));
      return;
    }
    setSortKey(nextKey);
    setSortDirection(nextKey === "name" ? "asc" : "desc");
  };

  const publicMobileSortControls = (
    <div className="anomaly-mobile-sort-controls is-public" aria-label="공매도 목록 정렬">
      <label>
        <span>정렬</span>
        <select
          value={sortKey}
          aria-label="공매도 정렬 기준"
          onChange={(event) => handleSort(event.target.value as SortKey)}
        >
          <option value="riskScore">위험점수 / 추천 감점</option>
          <option value="shortRatio">당일 공매도 거래량 비중</option>
          <option value="shortRatio5d">5일 평균 공매도 거래량 비중</option>
          <option value="shortRatio20d">20일 평균 공매도 거래량 비중</option>
          <option value="shortValue">당일 공매도 거래대금</option>
          <option value="shortValueRatio">공매도 거래대금 비중</option>
          <option value="shortValueMultiple">거래대금 40일 대비</option>
          <option value="loanChange">대차잔고 5일 변화</option>
          <option value="name">종목명</option>
        </select>
      </label>
      <button
        type="button"
        className="anomaly-mobile-sort-direction"
        aria-label={sortDirection === "desc" ? "오름차순으로 변경" : "내림차순으로 변경"}
        onClick={() => {
          setSortDirection((current) => (current === "desc" ? "asc" : "desc"));
          setPageIndex(0);
        }}
      >
        {sortKey === "name" ? (sortDirection === "asc" ? "가나다순" : "역순") : (sortDirection === "desc" ? "높은 순" : "낮은 순")}
      </button>
    </div>
  );

  const evidenceWeights = displayEvidenceWeights as typeof displayEvidenceWeights & {
    trade_value_ratio?: number;
  };
  const anomalyColumns: ResizableColumnSpec[] = [
    { key: "rank", initialWidth: 80, minWidth: 68, maxWidth: 180 },
    { key: "stock", initialWidth: 144, minWidth: 128, maxWidth: 360 },
    { key: "risk", initialWidth: 132, minWidth: 120, maxWidth: 340 },
    { key: "shortRatio", initialWidth: 140, minWidth: 126, maxWidth: 280 },
    { key: "shortRatio5d", initialWidth: 120, minWidth: 112, maxWidth: 280 },
    { key: "shortRatio20d", initialWidth: 120, minWidth: 112, maxWidth: 280 },
    { key: "shortValue", initialWidth: 140, minWidth: 126, maxWidth: 340 },
    { key: "shortValueRatio", initialWidth: 132, minWidth: 120, maxWidth: 300 },
    { key: "shortValueMultiple", initialWidth: 140, minWidth: 126, maxWidth: 320 },
    { key: "loan", initialWidth: 152, minWidth: 140, maxWidth: 340 },
  ];
  const resizable = useResizableTableColumns(anomalyColumns);
  const riskScoreHelp = (
    <>
      <p><strong>뜻</strong> 공매도 체결 흐름·거래대금·대차잔고 변화를 합친 0~100점 KSTOCK 내부 비교값입니다.</p>
      <p><strong>계산식</strong> {`거래량 흐름 = 당일 비중점수 × ${Math.round(displayPeriodWeights.short_today)}% + 5일 평균점수 × ${Math.round(displayPeriodWeights.short_5d)}% + 20일 평균점수 × ${Math.round(displayPeriodWeights.short_20d)}%`}</p>
      <p>{`공매도 근거 = 거래량 흐름 × ${Math.round(evidenceWeights.volume_ratio_flow)}% + 거래대금 비중점수 × ${Math.round(evidenceWeights.trade_value_ratio ?? 0)}% + 40일 대비점수 × ${Math.round(evidenceWeights.trade_value_spike)}%`}</p>
      <p>{`위험점수 = 공매도 근거 × ${Math.round(displayCompositeWeights.short_flow)}% + 대차잔고 점수 × ${Math.round(displayCompositeWeights.loan_balance)}%`}</p>
      <p>{`추천 감점 = 위험점수 × 최대 감점 ${formatNumber(normalizedMaxPenalty, 1)}점 ÷ 100`}</p>
      <p><strong>예시</strong> 최종 위험점수가 37점이고 최대 감점이 10점이면 37 × 10 ÷ 100 = 3.7점 감점입니다.</p>
      <p><strong>해석 제한</strong> 하락 확률·매도 신호가 아니며 실매매에는 적용하지 않습니다.</p>
    </>
  );
  const shortRatioHelp = (
    <>
      <p><strong>뜻</strong> 오늘 전체 체결수량 중 공매도로 체결된 수량의 비율입니다.</p>
      <p><strong>계산식</strong> 당일 공매도 체결수량 ÷ 당일 전체 거래량 × 100</p>
      <p><strong>예시</strong> 당일 공매도 5,000주, 전체 거래량 1,000,000주라면 당일 비중은 0.5%입니다.</p>
      <p>비중 아래 보조값은 당일 체결 수량입니다.</p>
      <p><strong>해석 제한</strong> 남아 있는 공매도 잔고나 하락 확률이 아닙니다.</p>
    </>
  );
  const shortRatio5dHelp = (
    <>
      <p><strong>뜻</strong> 최근 5거래일의 하루별 공매도 거래량 비중을 평균한 값입니다.</p>
      <p><strong>계산식</strong> 최근 5거래일의 일별 공매도 비중 합계 ÷ 5</p>
      <p><strong>예시</strong> 5일 비중이 2%, 4%, 6%, 3%, 5%면 평균은 4%입니다.</p>
      <p><strong>해석 제한</strong> 5일 공매도 총수량 ÷ 5일 전체 거래량으로 계산한 통합비율은 아닙니다.</p>
    </>
  );
  const shortRatio20dHelp = (
    <>
      <p><strong>뜻</strong> 최근 20거래일의 하루별 공매도 거래량 비중을 평균한 값입니다.</p>
      <p><strong>계산식</strong> 최근 20거래일의 일별 공매도 비중 합계 ÷ 20</p>
      <p><strong>예시</strong> 20일의 일별 비중 합계가 120%면 평균은 6%입니다.</p>
      <p><strong>해석 제한</strong> 20일 공매도 총수량 ÷ 20일 전체 거래량으로 계산한 통합비율은 아닙니다.</p>
    </>
  );
  const shortValueAmountHelp = (
    <>
      <p><strong>뜻</strong> 오늘 공매도로 체결된 금액의 합계입니다.</p>
      <p><strong>계산식</strong> 각 공매도 체결의 수량 × 체결가격을 모두 합산</p>
      <p><strong>예시</strong> 10,000원에 20,000주가 공매도 체결되면 거래대금은 2억원입니다.</p>
      <p><strong>해석 제한</strong> 당일 체결금액이며 남아 있는 공매도 잔고 금액이 아닙니다.</p>
    </>
  );
  const shortValueRatioHelp = (
    <>
      <p><strong>뜻</strong> 오늘 전체 거래대금 중 공매도 거래대금이 차지한 비율입니다.</p>
      <p><strong>계산식</strong> 당일 공매도 거래대금 ÷ 당일 전체 거래대금 × 100</p>
      <p><strong>예시</strong> 공매도 거래대금 2억원, 전체 거래대금 100억원이면 2%입니다.</p>
      <p><strong>해석 제한</strong> 거래량 비중은 주식 수 기준, 거래대금 비중은 원화 금액 기준입니다.</p>
    </>
  );
  const shortValueMultipleHelp = (
    <>
      <p><strong>뜻</strong> 오늘 공매도 거래대금이 직전 40관측일 평균보다 몇 배인지 보여줍니다.</p>
      <p><strong>계산식</strong> 당일 공매도 거래대금 ÷ 직전 40관측일 평균 공매도 거래대금</p>
      <p><strong>예시</strong> 오늘 2억원, 직전 40일 평균 1억원이면 2.0배입니다.</p>
      <p>배수 아래 보조값은 계산에 사용한 비교 평균입니다.</p>
      <p><strong>해석 제한</strong> KSTOCK 내부 비교값이며 공식 KRX 과열 지정 증가배율과 같지 않을 수 있습니다.</p>
    </>
  );
  const loanChangeHelp = (
    <>
      <p><strong>뜻</strong> 현재 대차잔고가 5거래일 전보다 얼마나 늘거나 줄었는지 보여줍니다.</p>
      <p><strong>계산식</strong> (현재 대차잔고 - 5거래일 전 대차잔고) ÷ 5거래일 전 대차잔고 × 100</p>
      <p><strong>예시</strong> 5거래일 전 100만주에서 현재 120만주가 됐다면 (120만 - 100만) ÷ 100만 × 100 = +20%입니다.</p>
      <p><strong>해석 제한</strong> 대차잔고는 빌려진 주식 수이며 실제 공매도 잔고나 예정 매도물량과 같지 않습니다. 미수집은 0%가 아닙니다.</p>
    </>
  );
  const rankHelp = "현재 선택한 정렬 기준에서의 화면 순서입니다. 위험도나 투자 우선순위를 뜻하지 않습니다.";
  const stockHelp = "종목명과 거래소 종목코드입니다. 종목명을 누르면 같은 공개 스냅샷의 상세 화면으로 이동합니다.";
  const renderHeader = (key: string, label: string, detail: ReactNode, content: ReactNode, className?: string) => {
    const spec = anomalyColumns.find((column) => column.key === key);
    return (
      <ResizableTableHeader
        columnKey={key}
        label={label}
        help={detail}
        width={resizable.widthFor(key)}
        minWidth={spec?.minWidth}
        maxWidth={spec?.maxWidth}
        className={className}
        onResizeStart={(event) => resizable.startResize(key, event)}
        onResizeKeyDown={(event) => resizable.handleResizeKeyDown(key, event)}
        onResetWidth={() => resizable.resetWidth(key)}
      >
        {content}
      </ResizableTableHeader>
    );
  };
  if (isLoading && !mergedRows.length) {
    return (
      <section className="anomaly-hub">
        <Feedback title="공매도 데이터를 불러오는 중입니다." description="공통 종목 표를 준비하고 있습니다." tone="loading" />
      </section>
    );
  }

  if (isError && !mergedRows.length) {
    return (
      <section className="anomaly-hub">
        <Feedback title="공매도 데이터를 불러오지 못했습니다." description={errorDescription} tone="error" />
      </section>
    );
  }

  if (!mergedRows.length) {
    return (
      <section className="anomaly-hub">
        <Feedback title="표시할 공매도 항목이 없습니다." description="현재 공통 종목 스냅샷이 없습니다." tone="empty" />
      </section>
    );
  }

  return (
    <section className="anomaly-hub">
      {publicControls ? (
        <PublicControlShell
          className="anomaly-public-control-shell ranking-control-shell"
          search={(
            <label className="ranking-search-field">
              <span>검색</span>
              <input
                type="search"
                value={search}
                onChange={(event) => {
                  setSearch(event.target.value);
                  setPageIndex(0);
                }}
                placeholder="종목명 또는 코드 검색"
              />
            </label>
          )}
          mobileSort={publicMobileSortControls}
          meta={<span aria-live="polite">{rankedRows.length.toLocaleString("ko-KR")}종목</span>}
        />
      ) : (
        <>
          <div className="anomaly-toolbar">
            <label className="anomaly-search-field">
              <span>검색</span>
              <input
                type="search"
                value={search}
                onChange={(event) => {
                  setSearch(event.target.value);
                  setPageIndex(0);
                }}
                placeholder="종목명 또는 코드 검색"
              />
            </label>
            <div className="anomaly-mobile-sort-controls">
              <span className="anomaly-mobile-sort-label">정렬</span>
              {([
                ["riskScore", "위험점수 / 추천 감점"],
                ["shortRatio", "당일 거래량 비중"],
                ["shortRatio5d", "5일 평균 거래량 비중"],
                ["shortRatio20d", "20일 평균 거래량 비중"],
                ["shortValue", "당일 공매도 거래대금"],
                ["shortValueRatio", "거래대금 비중"],
                ["shortValueMultiple", "거래대금 40일 대비"],
                ["loanChange", "대차잔고 5일 변화"],
              ] as Array<[SortKey, string]>).map(([key, label]) => (
                <button
                  key={key}
                  type="button"
                  className={`anomaly-mobile-sort-button${sortKey === key ? " is-active" : ""}`}
                  aria-pressed={sortKey === key}
                  onClick={() => handleSort(key)}
                >
                  {label}
                </button>
              ))}
              <button
                type="button"
                className="anomaly-mobile-sort-direction"
                aria-label={sortDirection === "desc" ? "오름차순으로 변경" : "내림차순으로 변경"}
                onClick={() => {
                  setSortDirection((current) => (current === "desc" ? "asc" : "desc"));
                  setPageIndex(0);
                }}
              >
                {sortKey === "name" ? (sortDirection === "asc" ? "가나다순" : "역순") : (sortDirection === "desc" ? "높은 순" : "낮은 순")}
              </button>
            </div>
          </div>
        </>
      )}

      {!rankedRows.length ? (
        <div className="anomaly-table-empty">검색 결과가 없습니다.</div>
      ) : (
        <>
          <div className="anomaly-hub-table-shell" tabIndex={0} role="region" aria-label="공매도·대차 전 종목">
            <table
              className="anomaly-hub-table is-resizable-data-table"
              style={{
                ...resizable.tableStyle,
                "--anomaly-sticky-rank-width": `${resizable.widthFor("rank")}px`,
                "--anomaly-sticky-stock-width": `${resizable.widthFor("stock")}px`,
                "--anomaly-sticky-score-width": `${resizable.widthFor("risk")}px`,
              } as CSSProperties}
            >
              <colgroup>
                {anomalyColumns.map((column) => <col key={column.key} style={{ width: resizable.widthFor(column.key) }} />)}
              </colgroup>
              <thead>
                <tr className="anomaly-table-head">
                  {renderHeader("rank", publicControls ? "코드" : "순위", publicControls ? "거래소 종목코드입니다." : rankHelp, publicControls ? "코드" : "순위", `${publicControls ? "ranking-code" : "is-rank"} is-sticky-rank`)}
                  {renderHeader("stock", "종목", stockHelp, <SortButton sortKey="name" activeKey={sortKey} direction={sortDirection} label="종목" onSort={handleSort} />, "is-sticky-stock")}
                  {renderHeader("risk", "위험점수 / 추천 감점", riskScoreHelp, <SortButton sortKey="riskScore" activeKey={sortKey} direction={sortDirection} label="위험점수·감점" onSort={handleSort} />, "is-numeric is-sticky-score")}
                  {renderHeader("shortRatio", "당일 거래량 비중", shortRatioHelp, <SortButton sortKey="shortRatio" activeKey={sortKey} direction={sortDirection} label="당일 거래량 비중" onSort={handleSort} />, "is-numeric")}
                  {renderHeader("shortRatio5d", "5일 평균 비중", shortRatio5dHelp, <SortButton sortKey="shortRatio5d" activeKey={sortKey} direction={sortDirection} label="5일 평균 비중" onSort={handleSort} />, "is-numeric")}
                  {renderHeader("shortRatio20d", "20일 평균 비중", shortRatio20dHelp, <SortButton sortKey="shortRatio20d" activeKey={sortKey} direction={sortDirection} label="20일 평균 비중" onSort={handleSort} />, "is-numeric")}
                  {renderHeader("shortValue", "당일 거래대금", shortValueAmountHelp, <SortButton sortKey="shortValue" activeKey={sortKey} direction={sortDirection} label="당일 거래대금" onSort={handleSort} />, "is-numeric")}
                  {renderHeader("shortValueRatio", "거래대금 비중", shortValueRatioHelp, <SortButton sortKey="shortValueRatio" activeKey={sortKey} direction={sortDirection} label="거래대금 비중" onSort={handleSort} />, "is-numeric")}
                  {renderHeader("shortValueMultiple", "40일 평균 대비", shortValueMultipleHelp, <SortButton sortKey="shortValueMultiple" activeKey={sortKey} direction={sortDirection} label="40일 평균 대비" onSort={handleSort} />, "is-numeric")}
                  {renderHeader("loan", "대차잔고 5일 변화", loanChangeHelp, <SortButton sortKey="loanChange" activeKey={sortKey} direction={sortDirection} label="대차잔고 5일 변화" onSort={handleSort} />, "is-numeric")}
                </tr>
              </thead>
              <tbody>
                {visibleRows.map(({ row, riskScore, penalty }, index) => (
                  <tr key={row.code}>
                    <td className={`${publicControls ? "ranking-code" : "is-rank"} is-sticky-rank`}>{publicControls ? renderStockLink({ to: `/stocks/${row.code}`, className: "ranking-code-link", children: row.code }) : pageIndex * ANOMALY_PAGE_SIZE + index + 1}</td>
                    <td className="is-sticky-stock"><StockIdentity code={row.code} name={row.name} renderLink={renderStockLink} showCode={!publicControls} /></td>
                    <td className={`is-numeric is-emphasis is-sticky-score anomaly-score-cell${riskScore === null ? " is-unavailable" : ""}`}>
                      <strong>{riskScoreLabel(riskScore)}</strong>
                      <span>{penaltyLabel(penalty, normalizedMaxPenalty)}</span>
                    </td>
                    <td className="is-numeric anomaly-metric-cell"><strong>{percentLabel(row.short_trade_ratio, 2)}</strong><span>{shortQuantityLabel(row.short_trade_qty) || "수량 미집계"}</span></td>
                    <td className="is-numeric anomaly-metric-cell"><strong>{percentLabel(row.short_trade_ratio_5d, 2)}</strong></td>
                    <td className="is-numeric anomaly-metric-cell"><strong>{percentLabel(row.short_trade_ratio_20d, 2)}</strong></td>
                    <td className="is-numeric anomaly-metric-cell"><strong>{tradeValueLabel(row.short_trade_value_krw) || "미집계"}</strong></td>
                    <td className="is-numeric anomaly-metric-cell"><strong>{percentLabel(row.short_trade_value_ratio, 2)}</strong></td>
                    <td className="is-numeric anomaly-metric-cell"><strong>{tradeValueMultipleLabel(row.short_trade_value_40d_multiple)}</strong><span>{tradeValueLabel(row.short_trade_value_40d_avg_krw) ? `평균 ${tradeValueLabel(row.short_trade_value_40d_avg_krw)}` : "평균 미집계"}</span></td>
                    <td className="is-numeric anomaly-raw-cell">
                      <strong>{loanChangeLabel(row)}</strong>
                      {loanBalanceLabel(row.loan_balance) ? <span>{loanBalanceLabel(row.loan_balance)}</span> : null}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="anomaly-mobile-list" role="list" aria-label="공매도·대차 모바일 종목 목록">
            {visibleRows.map(({ row, riskScore, penalty }, index) => (
              publicControls ? (
                <article className="anomaly-mobile-row" role="listitem" key={row.code}>
                  <header className="anomaly-mobile-row-head">
                    <span className="anomaly-mobile-stock-identity">
                      <StockIdentity code={row.code} name={row.name} renderLink={renderStockLink} />
                    </span>
                    <PublicInfoHint label="위험점수 / 추천 감점" detail={riskScoreHelp}>
                      <span className={`anomaly-mobile-score${riskScore === null ? " is-unavailable" : ""}`}>
                        <span className="anomaly-mobile-score-label">위험점수</span>
                        <strong>{riskScoreLabel(riskScore)}</strong>
                        <small>{penaltyLabel(penalty, normalizedMaxPenalty)}</small>
                      </span>
                    </PublicInfoHint>
                  </header>
                  <dl className="anomaly-mobile-observation-grid" aria-label="주요 공매도·대차 관측값">
                    <div><dt><PublicInfoHint label="당일 공매도 거래량" detail={shortRatioHelp}>당일 거래량</PublicInfoHint></dt><dd>{percentLabel(row.short_trade_ratio, 2)}</dd><small>{shortQuantityLabel(row.short_trade_qty) || "수량 미집계"}</small></div>
                    <div><dt><PublicInfoHint label="5일 평균 공매도 거래량" detail={shortRatio5dHelp}>5일 평균</PublicInfoHint></dt><dd>{percentLabel(row.short_trade_ratio_5d, 2)}</dd></div>
                    <div><dt><PublicInfoHint label="20일 평균 공매도 거래량" detail={shortRatio20dHelp}>20일 평균</PublicInfoHint></dt><dd>{percentLabel(row.short_trade_ratio_20d, 2)}</dd></div>
                    <div><dt><PublicInfoHint label="공매도 거래대금 비중" detail={shortValueRatioHelp}>거래대금 비중</PublicInfoHint></dt><dd>{percentLabel(row.short_trade_value_ratio, 2)}</dd><small>{tradeValueLabel(row.short_trade_value_krw) || "금액 미집계"}</small></div>
                    <div><dt><PublicInfoHint label="당일 공매도 거래대금" detail={shortValueAmountHelp}>당일 거래대금</PublicInfoHint></dt><dd>{tradeValueLabel(row.short_trade_value_krw) || "미집계"}</dd></div>
                    <div><dt><PublicInfoHint label="공매도 거래대금 40일 대비" detail={shortValueMultipleHelp}>40일 대비</PublicInfoHint></dt><dd>{tradeValueMultipleLabel(row.short_trade_value_40d_multiple)}</dd><small>{tradeValueLabel(row.short_trade_value_40d_avg_krw) ? `평균 ${tradeValueLabel(row.short_trade_value_40d_avg_krw)}` : "평균 미집계"}</small></div>
                    <div><dt><PublicInfoHint label="대차잔고 5일 변화" detail={loanChangeHelp}>대차잔고 5일</PublicInfoHint></dt><dd>{loanChangeLabel(row)}</dd><small>{loanBalanceLabel(row.loan_balance) || "잔고 미집계"}</small></div>
                  </dl>
                </article>
              ) : (
                <article className="anomaly-mobile-row" role="listitem" key={row.code}>
                  <header className="anomaly-mobile-row-head">
                    <span className="anomaly-mobile-rank">{pageIndex * ANOMALY_PAGE_SIZE + index + 1}</span>
                    <StockIdentity code={row.code} name={row.name} renderLink={renderStockLink} />
                    <span className="anomaly-mobile-data-status">{dataStatus(row)}</span>
                  </header>
                  <dl className="anomaly-mobile-risk-summary">
                    <div>
                      <dt><PublicInfoHint label="위험점수 / 추천 감점" detail={riskScoreHelp}>위험점수 / 추천 감점</PublicInfoHint></dt>
                      <dd className={riskScore === null ? "is-unavailable" : undefined}>{`${riskScoreLabel(riskScore)} / ${penaltyLabel(penalty, normalizedMaxPenalty)}`}</dd>
                    </div>
                  </dl>
                  <ObservationList row={row} />
                </article>
              )
            ))}
          </div>
          <AnomalyPagination
            pageIndex={pageIndex}
            pageCount={pageCount}
            totalItems={rankedRows.length}
            onSelect={setPageIndex}
          />
        </>
      )}
    </section>
  );
}
