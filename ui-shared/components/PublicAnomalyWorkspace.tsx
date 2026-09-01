import { useEffect, useMemo, useState, type ReactNode } from "react";
import type {
  PublicAnomalyRiskRow,
  PublicAnomalySummary,
} from "../types/publicAnomaly";
import { PublicControlShell } from "./PublicControlShell";
import { PublicInfoHint } from "./PublicInfoHint";
import { ResizableTable } from "./ResizableTable";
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
  | "penalty"
  | "shortRatio"
  | "shortRatio5d"
  | "shortRatio20d"
  | "shortValueRatio"
  | "shortValueMultiple"
  | "loanChange";
type SortDirection = "asc" | "desc";
type RankedRiskRow = {
  row: PublicAnomalyRiskRow;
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
  return value === "name"
    || value === "penalty"
    || value === "shortRatio"
    || value === "shortRatio5d"
    || value === "shortRatio20d"
    || value === "shortValueRatio"
    || value === "shortValueMultiple"
    || value === "loanChange"
    ? value
    : "penalty";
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
  return { penalty: computed.penalty };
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

function penaltyLabel(penalty: number | null) {
  if (penalty === null) return "미적용";
  return penalty > 0 ? `-${formatNumber(penalty, 1)}점` : "0.0점";
}

function percentLabel(value: number | null | undefined, digits = 1) {
  return formatOptional(value, (item) => `${formatNumber(item, digits)}%`);
}

function shortQuantityLabel(value: number | null | undefined) {
  return hasNumber(value) ? `${formatInteger(value)}주` : null;
}

function loanBalanceLabel(value: number | null | undefined) {
  return hasNumber(value) ? `잔고 ${formatInteger(value)}주` : null;
}

function tradeValueLabel(value: number | null | undefined) {
  if (!hasNumber(value)) return null;
  if (Math.abs(value) >= 100_000_000) return `${formatNumber(value / 100_000_000, 1)}억원`;
  if (Math.abs(value) >= 10_000) return `${formatNumber(value / 10_000, 0)}만원`;
  return `${formatInteger(value)}원`;
}

function tradeValueMultipleLabel(value: number | null | undefined) {
  return hasNumber(value) && value >= 0 && value < 999_999
    ? `${formatNumber(value, 2)}배`
    : LABEL_NOT_OBSERVED;
}

function sensitivityLabel(value: PublicAnomalySimulationSettings["riskRangeScale"]) {
  if (value === 0.8) return "빠르게";
  if (value === 1.2) return "완만하게";
  return "기본";
}

function aggregateAvailabilityLabel(
  observedCount: number,
  totalCount: number,
  statuses: Array<string | null | undefined>,
) {
  if (totalCount > 0 && observedCount === totalCount) return "제공";
  if (observedCount > 0) return `${formatInteger(observedCount)}/${formatInteger(totalCount)} 제공`;
  if (totalCount > 0 && statuses.every((status) => status === "not_collected")) return "미수집";
  return LABEL_NOT_OBSERVED;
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
      value: [
        `${formatNumber(row.short_trade_ratio_5d, 2)}%`,
        shortQuantityLabel(row.short_trade_qty_5d) || "누적 수량 미집계",
      ].join(" / "),
    } : null,
    hasNumber(row.short_trade_ratio_20d) ? {
      label: "20일 평균 거래량 비중",
      value: [
        `${formatNumber(row.short_trade_ratio_20d, 2)}%`,
        shortQuantityLabel(row.short_trade_qty_20d) || "누적 수량 미집계",
      ].join(" / "),
    } : null,
    hasNumber(row.short_trade_qty) ? {
      label: "당일 공매도 수량",
      value: `${formatInteger(row.short_trade_qty)}주`,
    } : null,
    hasNumber(row.short_trade_value_ratio) ? {
      label: "공매도 거래대금 비중",
      value: `${formatNumber(row.short_trade_value_ratio, 2)}%`,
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
  if (!items.length) return <span className="anomaly-observation-empty">원자료 미관측</span>;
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
}: {
  code: string;
  name: string;
  renderLink: (props: { to: string; className: string; children: ReactNode }) => ReactNode;
}) {
  return (
    <>
      {renderLink({
        to: `/stocks/${code}`,
        className: "anomaly-hub-stock-link",
        children: (
          <>
            <strong>{name}</strong>
            <span>{code}</span>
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
        penalty: [left.penalty, right.penalty],
        shortRatio: [left.row.short_trade_ratio, right.row.short_trade_ratio],
        shortRatio5d: [left.row.short_trade_ratio_5d, right.row.short_trade_ratio_5d],
        shortRatio20d: [left.row.short_trade_ratio_20d, right.row.short_trade_ratio_20d],
        shortValueRatio: [left.row.short_trade_value_ratio, right.row.short_trade_value_ratio],
        shortValueMultiple: [left.row.short_trade_value_40d_multiple, right.row.short_trade_value_40d_multiple],
        loanChange: [left.row.loan_change_5d_pct, right.row.loan_change_5d_pct],
      };
      const compared = compareNullable(...values[sortKey], sortDirection);
      return compared || left.row.name.localeCompare(right.row.name, "ko");
    });
  }, [displaySettings, mergedRows, normalizedMaxPenalty, normalizedSearch, sortDirection, sortKey]);

  const pageCount = Math.max(1, Math.ceil(rankedRows.length / ANOMALY_PAGE_SIZE));
  const visibleRows = rankedRows.slice(pageIndex * ANOMALY_PAGE_SIZE, (pageIndex + 1) * ANOMALY_PAGE_SIZE);
  const penaltyAvailableCount = mergedRows.filter((row) => riskMetrics(row, displaySettings).penalty !== null).length;
  const observedShortCount = mergedRows.filter((row) => row.short_component_status === "observed").length;
  const observedLoanCount = mergedRows.filter((row) => row.loan_component_status === "observed").length;
  const observedValueCount = mergedRows.filter((row) => (
    hasNumber(row.short_trade_value_ratio) || hasNumber(row.short_trade_value_40d_multiple)
  )).length;
  const totalAvailabilityCount = mergedRows.length;
  const shortAvailabilityLabel = aggregateAvailabilityLabel(
    observedShortCount,
    totalAvailabilityCount,
    mergedRows.map((row) => row.short_component_status),
  );
  const loanAvailabilityLabel = aggregateAvailabilityLabel(
    observedLoanCount,
    totalAvailabilityCount,
    mergedRows.map((row) => row.loan_component_status),
  );
  const valueAvailabilityLabel = aggregateAvailabilityLabel(
    observedValueCount,
    totalAvailabilityCount,
    mergedRows.map((row) => (
      row.risk_policy_version === "short-value-loan-composite-risk-v3"
        ? "missing"
        : "not_collected"
    )),
  );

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
    if (penaltyAvailableCount === 0 && observedShortCount > 0) {
      setSortKey("shortRatio");
      setSortDirection("desc");
    }
    setHasResolvedInitialSort(true);
  }, [hasResolvedInitialSort, isLoading, observedShortCount, penaltyAvailableCount]);

  useEffect(() => {
    if (typeof window === "undefined") return;
    const url = new URL(window.location.href);
    if (search.trim()) url.searchParams.set(ANOMALY_QUERY_KEYS.search, search.trim());
    else url.searchParams.delete(ANOMALY_QUERY_KEYS.search);
    if (sortKey !== "penalty") url.searchParams.set(ANOMALY_QUERY_KEYS.sort, sortKey);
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
          <option value="penalty">KSTOCK 연구용 위험 감점</option>
          <option value="shortRatio">당일 공매도 거래량 비중</option>
          <option value="shortRatio5d">5일 평균 공매도 거래량 비중</option>
          <option value="shortRatio20d">20일 평균 공매도 거래량 비중</option>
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
      <PublicInfoHint
        label="지표 설명"
        detail="거래량·거래대금은 실제 체결 흐름, 대차잔고는 빌린 주식 잔고입니다. 거래대금 40일 대비는 키움 KRX 관측값의 내부 계산으로 공식 KRX 증가배율과 동일하지 않을 수 있습니다."
      >
        <span className="anomaly-mobile-metric-help">지표 설명</span>
      </PublicInfoHint>
    </div>
  );

  const evidenceWeights = displayEvidenceWeights as typeof displayEvidenceWeights & {
    trade_value_ratio?: number;
  };
  const toolbarMeta = (
    <div className="anomaly-toolbar-meta" aria-live="polite">
      <PublicInfoHint
        label="KSTOCK 연구용 위험 감점"
        detail={(
          <>
            <p>{`거래량 기간 비중: 당일 ${Math.round(displayPeriodWeights.short_today)}% · 5일 ${Math.round(displayPeriodWeights.short_5d)}% · 20일 ${Math.round(displayPeriodWeights.short_20d)}%`}</p>
            <p>{`공매도 근거 비중: 거래량 ${Math.round(evidenceWeights.volume_ratio_flow)}% · 거래대금 비중 ${Math.round(evidenceWeights.trade_value_ratio ?? 0)}% · 40일 대비 ${Math.round(evidenceWeights.trade_value_spike)}%`}</p>
            <p>{`최종 감점 비중: 공매도 근거 ${Math.round(displayCompositeWeights.short_flow)}% · 대차잔고 ${Math.round(displayCompositeWeights.loan_balance)}%`}</p>
          </>
        )}
      >
        <span>{`KSTOCK 연구용 위험 감점 · 최대 ${formatNumber(normalizedMaxPenalty, 1)}점 · 민감도 ${sensitivityLabel(displaySettings.riskRangeScale)}`}</span>
      </PublicInfoHint>
      <span>
        {penaltyAvailableCount === 0
          ? `${formatInteger(rankedRows.length)} / ${formatInteger(mergedRows.length)}종목 · 원자료 미관측 · 감점 미적용`
          : `${formatInteger(rankedRows.length)} / ${formatInteger(mergedRows.length)}종목 · ${formatInteger(penaltyAvailableCount)}종목 감점 적용`}
      </span>
      <span className="anomaly-data-availability">{`자료 상태: 거래량 ${shortAvailabilityLabel} · 대차 ${loanAvailabilityLabel} · 거래대금 ${valueAvailabilityLabel} · 순보유잔고·과열 지정 미수집`}</span>
    </div>
  );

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
          className="anomaly-public-control-shell"
          search={(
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
          )}
          meta={toolbarMeta}
          mobileSort={publicMobileSortControls}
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
                ["penalty", "연구용 위험 감점"],
                ["shortRatio", "당일 거래량 비중"],
                ["shortRatio5d", "5일 평균 거래량 비중"],
                ["shortRatio20d", "20일 평균 거래량 비중"],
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
            {toolbarMeta}
          </div>
        </>
      )}

      {!rankedRows.length ? (
        <div className="anomaly-table-empty">검색 결과가 없습니다.</div>
      ) : (
        <>
          <div className="anomaly-hub-table-shell" tabIndex={0} role="region" aria-label="공매도·대차 전 종목">
            <ResizableTable className="anomaly-hub-table">
              <thead>
                <tr className="anomaly-table-group-head">
                  <th scope="col" rowSpan={2} className="is-rank">순위</th>
                  <th scope="col" rowSpan={2}><SortButton sortKey="name" activeKey={sortKey} direction={sortDirection} label="종목" onSort={handleSort} /></th>
                  <th scope="col" rowSpan={2} className="is-numeric">
                    <SortButton
                      sortKey="penalty"
                      activeKey={sortKey}
                      direction={sortDirection}
                      label="KSTOCK 연구용 위험 감점"
                      detail="공매도 거래량·거래대금 흐름과 대차잔고 변화를 KSTOCK 기준으로 환산한 방어적 감점입니다. 매도 신호나 하락 확률이 아니며 실매매에는 적용하지 않습니다."
                      onSort={handleSort}
                    />
                  </th>
                  <th scope="colgroup" colSpan={3} className="is-numeric anomaly-table-group-label">
                    <PublicInfoHint label="공매도 거래량 비중" detail="전체 거래량 중 공매도로 체결된 수량의 비율입니다. 남아 있는 공매도 잔고가 아닙니다.">
                      <span>공매도 거래량 비중</span>
                    </PublicInfoHint>
                  </th>
                  <th scope="colgroup" colSpan={2} className="is-numeric anomaly-table-group-label">
                    <PublicInfoHint label="공매도 거래대금" detail="공매도 거래대금 비중과 당일 거래대금을 직전 40거래일 평균과 비교한 배율입니다. 거래량 비중과는 다른 지표입니다.">
                      <span>공매도 거래대금</span>
                    </PublicInfoHint>
                  </th>
                  <th scope="col" rowSpan={2} className="is-numeric">
                    <SortButton
                      sortKey="loanChange"
                      activeKey={sortKey}
                      direction={sortDirection}
                      label="대차잔고 5일 변화"
                      detail="대차잔고가 최근 5거래일 동안 변한 비율입니다. 실제 공매도 잔고나 예정 매도물량과 같지 않습니다."
                      onSort={handleSort}
                    />
                  </th>
                </tr>
                <tr className="anomaly-table-subhead">
                  <th scope="col" className="is-numeric"><SortButton sortKey="shortRatio" activeKey={sortKey} direction={sortDirection} label="당일" detail="당일 공매도 거래량 비중입니다." onSort={handleSort} /></th>
                  <th scope="col" className="is-numeric"><SortButton sortKey="shortRatio5d" activeKey={sortKey} direction={sortDirection} label="5일 평균" detail="최근 5거래일의 일별 공매도 거래량 비중 평균입니다. 5개 관측이 모두 있을 때만 계산합니다." onSort={handleSort} /></th>
                  <th scope="col" className="is-numeric"><SortButton sortKey="shortRatio20d" activeKey={sortKey} direction={sortDirection} label="20일 평균" detail="최근 20거래일의 일별 공매도 거래량 비중 평균입니다. 20개 관측이 모두 있을 때만 계산합니다." onSort={handleSort} /></th>
                  <th scope="col" className="is-numeric"><SortButton sortKey="shortValueRatio" activeKey={sortKey} direction={sortDirection} label="비중" detail="당일 전체 거래대금 중 공매도 거래대금이 차지한 비율입니다." onSort={handleSort} /></th>
                  <th scope="col" className="is-numeric"><SortButton sortKey="shortValueMultiple" activeKey={sortKey} direction={sortDirection} label="40일 대비" detail="당일 공매도 거래대금을 키움 KRX 관측 40일 평균으로 나눈 내부 계산값입니다. 공식 KRX 공매도 거래대금 증가배율(공매도 가능일·KRX+NXT 합산)과 동일함을 보장하지 않습니다." onSort={handleSort} /></th>
                </tr>
              </thead>
              <tbody>
                {visibleRows.map(({ row, penalty }, index) => (
                  <tr key={row.code}>
                    <td className="is-rank">{pageIndex * ANOMALY_PAGE_SIZE + index + 1}</td>
                    <td><StockIdentity code={row.code} name={row.name} renderLink={renderStockLink} /></td>
                    <td className={`is-numeric is-emphasis${penalty === null ? " is-unavailable" : ""}`}>{penaltyLabel(penalty)}</td>
                    <td className="is-numeric anomaly-raw-cell">
                      <strong>{percentLabel(row.short_trade_ratio, 2)}</strong>
                      {shortQuantityLabel(row.short_trade_qty) ? <span>{shortQuantityLabel(row.short_trade_qty)}</span> : null}
                    </td>
                    <td className="is-numeric anomaly-raw-cell">
                      <strong>{percentLabel(row.short_trade_ratio_5d, 2)}</strong>
                      <span>{shortQuantityLabel(row.short_trade_qty_5d) || "수량 미집계"}</span>
                    </td>
                    <td className="is-numeric anomaly-raw-cell">
                      <strong>{percentLabel(row.short_trade_ratio_20d, 2)}</strong>
                      <span>{shortQuantityLabel(row.short_trade_qty_20d) || "수량 미집계"}</span>
                    </td>
                    <td className="is-numeric anomaly-raw-cell">
                      <strong>{percentLabel(row.short_trade_value_ratio, 2)}</strong>
                      {tradeValueLabel(row.short_trade_value_krw) ? <span>{tradeValueLabel(row.short_trade_value_krw)}</span> : null}
                    </td>
                    <td className="is-numeric anomaly-raw-cell">
                      <strong>{tradeValueMultipleLabel(row.short_trade_value_40d_multiple)}</strong>
                      {tradeValueLabel(row.short_trade_value_40d_avg_krw) ? <span>{`평균 ${tradeValueLabel(row.short_trade_value_40d_avg_krw)}`}</span> : null}
                    </td>
                    <td className="is-numeric anomaly-raw-cell">
                      <strong>{formatOptional(row.loan_change_5d_pct, formatSignedPercent)}</strong>
                      {loanBalanceLabel(row.loan_balance) ? <span>{loanBalanceLabel(row.loan_balance)}</span> : null}
                    </td>
                  </tr>
                ))}
              </tbody>
            </ResizableTable>
          </div>
          <div className="anomaly-mobile-list" role="list" aria-label="공매도·대차 모바일 종목 목록">
            {visibleRows.map(({ row, penalty }, index) => (
              publicControls ? (
                <article className="anomaly-mobile-row" role="listitem" key={row.code}>
                  <header className="anomaly-mobile-row-head">
                    <span className="anomaly-mobile-rank">{pageIndex * ANOMALY_PAGE_SIZE + index + 1}</span>
                    <span className="anomaly-mobile-stock-identity">
                      <StockIdentity code={row.code} name={row.name} renderLink={renderStockLink} />
                    </span>
                    <span className={`anomaly-mobile-penalty${penalty === null ? " is-unavailable" : ""}`}>
                      {penaltyLabel(penalty)}
                    </span>
                  </header>
                  <dl className="anomaly-mobile-observation-grid" aria-label="주요 공매도·대차 관측값">
                    <div><dt>당일 거래량</dt><dd>{percentLabel(row.short_trade_ratio, 2)}</dd><small>{shortQuantityLabel(row.short_trade_qty) || "수량 미집계"}</small></div>
                    <div><dt>5일 평균</dt><dd>{percentLabel(row.short_trade_ratio_5d, 2)}</dd><small>{shortQuantityLabel(row.short_trade_qty_5d) || "수량 미집계"}</small></div>
                    <div><dt>20일 평균</dt><dd>{percentLabel(row.short_trade_ratio_20d, 2)}</dd><small>{shortQuantityLabel(row.short_trade_qty_20d) || "수량 미집계"}</small></div>
                    <div><dt>거래대금 비중</dt><dd>{percentLabel(row.short_trade_value_ratio, 2)}</dd><small>{tradeValueLabel(row.short_trade_value_krw) || "금액 미집계"}</small></div>
                    <div><dt>40일 대비</dt><dd>{tradeValueMultipleLabel(row.short_trade_value_40d_multiple)}</dd><small>{tradeValueLabel(row.short_trade_value_40d_avg_krw) ? `평균 ${tradeValueLabel(row.short_trade_value_40d_avg_krw)}` : "평균 미집계"}</small></div>
                    <div><dt>대차잔고 5일</dt><dd>{formatOptional(row.loan_change_5d_pct, formatSignedPercent)}</dd><small>{loanBalanceLabel(row.loan_balance) || "잔고 미집계"}</small></div>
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
                      <dt>KSTOCK 연구용 위험 감점</dt>
                      <dd className={penalty === null ? "is-unavailable" : undefined}>{penaltyLabel(penalty)}</dd>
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
