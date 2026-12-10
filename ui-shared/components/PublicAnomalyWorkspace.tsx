import { useEffect, useMemo, useState, type ReactElement, type ReactNode } from "react";
import type {
  PublicAnomalyRiskRow,
  PublicAnomalySummary,
} from "../types/publicAnomaly";
import { PublicControlShell } from "./PublicControlShell";
import { PublicInfoHint } from "./PublicInfoHint";
import { formatInteger, formatNumber } from "../utils/formatters";
import {
  DEFAULT_ANOMALY_SIMULATION_SETTINGS,
  computePublicAnomalyPenaltyMetrics,
  normalizeAnomalyCompositeWeights,
  normalizeAnomalyPeriodWeights,
  normalizeAnomalySimulationSettings,
  readAnomalySimulationSettings,
  type PublicAnomalySimulationSettings,
} from "../utils/anomalySimulationSettings";
import { PUBLIC_PARAMETER_SETTINGS_EVENT } from "../utils/publicParameterSettings";

const LABEL_NOT_COLLECTED = "미관측";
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
  net_short_balance_ratio?: number | null;
  net_short_balance_change_5d_pct?: number | null;
  net_short_component_status?: string | null;
  short_component_status?: string | null;
  loan_component_status?: string | null;
  loan_change_5d_pct?: number | null;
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
  return hasNumber(value) ? formatter(value) : LABEL_NOT_COLLECTED;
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
    const shortObserved = risk?.short_component_status === "observed"
      || signal?.short_component_status === "observed"
      || hasNumber(shortTradeRatio);
    const loanObserved = risk?.loan_component_status === "observed"
      || signal?.loan_component_status === "observed"
      || hasNumber(loanChange5d);
    return {
      code,
      name: risk?.name || short?.name || loan?.name || name,
      anomaly_risk_score: risk?.anomaly_risk_score ?? signal?.anomaly_risk_score ?? null,
      anomaly_risk_coverage_ratio: risk?.anomaly_risk_coverage_ratio ?? signal?.anomaly_risk_coverage_ratio ?? null,
      anomaly_risk_confidence: risk?.anomaly_risk_confidence ?? signal?.anomaly_risk_confidence ?? null,
      short_component_status: shortObserved ? "observed" : "missing",
      short_trade_ratio: shortTradeRatio,
      short_trade_ratio_5d: risk?.short_trade_ratio_5d ?? short?.short_trade_ratio_5d ?? signal?.short_trade_ratio_5d ?? null,
      short_trade_ratio_20d: risk?.short_trade_ratio_20d ?? short?.short_trade_ratio_20d ?? signal?.short_trade_ratio_20d ?? null,
      short_trade_qty: risk?.short_trade_qty ?? short?.short_trade_qty ?? null,
      short_trade_qty_5d: risk?.short_trade_qty_5d ?? short?.short_trade_qty_5d ?? null,
      short_trade_qty_20d: risk?.short_trade_qty_20d ?? short?.short_trade_qty_20d ?? null,
      net_short_balance_ratio: risk?.net_short_balance_ratio ?? signal?.net_short_balance_ratio ?? null,
      net_short_balance_change_5d_pct: risk?.net_short_balance_change_5d_pct ?? signal?.net_short_balance_change_5d_pct ?? null,
      net_short_component_status: risk?.net_short_component_status ?? signal?.net_short_component_status ?? "not_collected",
      loan_component_status: loanObserved ? "observed" : "not_collected",
      loan_balance: risk?.loan_balance ?? loan?.loan_balance ?? null,
      loan_change_5d_pct: loanChange5d,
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
  return penalty === null ? "미적용" : `-${formatNumber(penalty, 1)}점`;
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

function shortTodayDetail(row: PublicAnomalyRiskRow) {
  const ratio = percentLabel(row.short_trade_ratio, 2);
  const quantity = shortQuantityLabel(row.short_trade_qty);
  return metricDetail([ratio, quantity].filter(Boolean).join(" / "), "당일 공매도 거래비중 / 공매도 수량");
}

function shortWindowDetail(
  ratio: number | null | undefined,
  quantity: number | null | undefined,
  sessions: 5 | 20,
) {
  const ratioLabel = percentLabel(ratio, 2);
  const quantityLabel = shortQuantityLabel(quantity) || "누적 수량 미집계";
  const value = `${ratioLabel} / ${quantityLabel}`;
  return metricDetail(
    value,
    `최근 ${sessions}거래일 평균 공매도 거래비중 / 일별 공매도 체결량 합계. 현재 순공매도 잔고가 아님`,
  );
}

function netShortBalancePendingDetail() {
  return metricDetail("추후 제공", "KRX 공식 공매도 순보유잔고 수집 경로 검증 후 제공");
}

function loanChangeDetail(row: PublicAnomalyRiskRow) {
  const change = formatOptional(row.loan_change_5d_pct, formatSignedPercent);
  const balance = loanBalanceLabel(row.loan_balance);
  return (
    <>
      {metricDetail(change, "대차잔고의 최근 5관측일 증가율")}
      {balance ? metricDetail(balance, "빌려간 주식 잔고. 실제 공매도 예정 물량이나 순공매도잔고가 아님") : null}
    </>
  );
}

type AnomalyObservationItem = {
  label: string;
  value: string;
  detail: ReactElement;
};

function metricDetail(value: string, explanation: string) {
  return <p><strong>{value}</strong>{`: ${explanation}`}</p>;
}

function AnomalyMetricHint({ label, detail, children }: { label: string; detail: ReactNode; children: ReactNode }) {
  return <PublicInfoHint label={label} detail={detail}>{children}</PublicInfoHint>;
}

function observationItems(row: PublicAnomalyRiskRow): AnomalyObservationItem[] {
  return [
    hasNumber(row.short_trade_ratio) ? {
      label: "당일 공매도",
      value: `${formatNumber(row.short_trade_ratio, 2)}%`,
      detail: metricDetail(`${formatNumber(row.short_trade_ratio, 2)}%`, "당일 공매도 거래비중"),
    } : null,
    hasNumber(row.short_trade_ratio_5d) ? {
      label: "5일 공매도",
      value: [
        `${formatNumber(row.short_trade_ratio_5d, 2)}%`,
        shortQuantityLabel(row.short_trade_qty_5d) || "누적 수량 미집계",
      ].join(" / "),
      detail: shortWindowDetail(row.short_trade_ratio_5d, row.short_trade_qty_5d, 5),
    } : null,
    hasNumber(row.short_trade_ratio_20d) ? {
      label: "20일 공매도",
      value: [
        `${formatNumber(row.short_trade_ratio_20d, 2)}%`,
        shortQuantityLabel(row.short_trade_qty_20d) || "누적 수량 미집계",
      ].join(" / "),
      detail: shortWindowDetail(row.short_trade_ratio_20d, row.short_trade_qty_20d, 20),
    } : null,
    hasNumber(row.short_trade_qty) ? {
      label: "공매도 수량",
      value: `${formatInteger(row.short_trade_qty)}주`,
      detail: metricDetail(`${formatInteger(row.short_trade_qty)}주`, "당일 실제 체결된 공매도 수량"),
    } : null,
    {
      label: "공매도 순보유잔고",
      value: "추후 제공",
      detail: netShortBalancePendingDetail(),
    },
    hasNumber(row.loan_balance) ? {
      label: "대차잔고",
      value: `${formatInteger(row.loan_balance)}주`,
      detail: metricDetail(`잔고 ${formatInteger(row.loan_balance)}주`, "빌려간 주식 잔고. 실제 공매도 예정 물량이나 순공매도잔고가 아님"),
    } : null,
    hasNumber(row.loan_change_5d_pct) ? {
      label: "대차 5일",
      value: formatSignedPercent(row.loan_change_5d_pct),
      detail: metricDetail(formatSignedPercent(row.loan_change_5d_pct), "대차잔고의 최근 5관측일 증가율"),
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
          <dd><AnomalyMetricHint label={item.label} detail={item.detail}>{item.value}</AnomalyMetricHint></dd>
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
  onSort,
}: {
  sortKey: SortKey;
  activeKey: SortKey;
  direction: SortDirection;
  label: string;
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
      <span>{label}</span>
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
          <option value="penalty">적용 감점</option>
          <option value="shortRatio">당일 공매도</option>
          <option value="shortRatio5d">5일 공매도</option>
          <option value="shortRatio20d">20일 공매도</option>
          <option value="loanChange">대차 5일</option>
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
      <p>연구용 방어 감점 · 매도 신호 아님</p>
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
          meta={(
            <div className="anomaly-toolbar-meta" aria-live="polite">
              <PublicInfoHint
                label="공매도·대차 감점 기준"
                detail="당일·5거래일·20거래일 공매도 흐름과 대차잔고 최근 5거래일 변화를 연구용 종합점수 감점에 반영합니다. 실매매에는 적용하지 않습니다."
              >
                <span>{`공매도 ${Math.round(displayPeriodWeights.short_today)}/${Math.round(displayPeriodWeights.short_5d)}/${Math.round(displayPeriodWeights.short_20d)} · 공매도 ${Math.round(displayCompositeWeights.short_flow)} · 대차 ${Math.round(displayCompositeWeights.loan_balance)} · 최대 ${formatNumber(normalizedMaxPenalty, 1)}점 · 범위 ${formatNumber(displaySettings.riskRangeScale, 1)}배`}</span>
              </PublicInfoHint>
              <span>{`${formatInteger(rankedRows.length)} / ${formatInteger(mergedRows.length)}종목`}</span>
              <span>{penaltyAvailableCount
                ? `${formatInteger(penaltyAvailableCount)}종목 감점 적용`
                : `원자료 미관측 · 감점 미적용 · 공매도 ${formatInteger(observedShortCount)} / 대차 ${formatInteger(observedLoanCount)}`}</span>
            </div>
          )}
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
                ["penalty", "적용 감점"],
                ["shortRatio", "당일 공매도"],
                ["shortRatio5d", "5일 공매도"],
                ["shortRatio20d", "20일 공매도"],
                ["loanChange", "대차 5일"],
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
            <div className="anomaly-toolbar-meta" aria-live="polite">
              <span>{`현재 · 공매도 ${Math.round(displayPeriodWeights.short_today)}/${Math.round(displayPeriodWeights.short_5d)}/${Math.round(displayPeriodWeights.short_20d)} · 대차 ${Math.round(displayCompositeWeights.loan_balance)} · 최대 ${formatNumber(normalizedMaxPenalty, 1)}점 · 범위 ${formatNumber(displaySettings.riskRangeScale, 1)}배`}</span>
              <span>{`${formatInteger(rankedRows.length)} / ${formatInteger(mergedRows.length)}종목`}</span>
              <span>{penaltyAvailableCount
                ? `${formatInteger(penaltyAvailableCount)}종목 감점 적용`
                : `원자료 미관측 · 감점 미적용 · 공매도 ${formatInteger(observedShortCount)} / 대차 ${formatInteger(observedLoanCount)}`}</span>
            </div>
          </div>
        </>
      )}

      {!rankedRows.length ? (
        <div className="anomaly-table-empty">검색 결과가 없습니다.</div>
      ) : (
        <>
          <div className="anomaly-hub-table-shell" tabIndex={0} role="region" aria-label="공매도·대차 전 종목">
            <table className="anomaly-hub-table">
              <thead>
                <tr>
                  <th scope="col" className="is-rank">순위</th>
                  <th scope="col"><SortButton sortKey="name" activeKey={sortKey} direction={sortDirection} label="종목" onSort={handleSort} /></th>
                  <th scope="col" className="is-numeric"><SortButton sortKey="penalty" activeKey={sortKey} direction={sortDirection} label="적용 감점" onSort={handleSort} /></th>
                  <th scope="col" className="is-numeric"><SortButton sortKey="shortRatio" activeKey={sortKey} direction={sortDirection} label="당일 공매도" onSort={handleSort} /></th>
                  <th scope="col" className="is-numeric"><SortButton sortKey="shortRatio5d" activeKey={sortKey} direction={sortDirection} label="5일 공매도" onSort={handleSort} /></th>
                  <th scope="col" className="is-numeric"><SortButton sortKey="shortRatio20d" activeKey={sortKey} direction={sortDirection} label="20일 공매도" onSort={handleSort} /></th>
                  <th scope="col" className="is-numeric">공매도 잔고</th>
                  <th scope="col" className="is-numeric"><SortButton sortKey="loanChange" activeKey={sortKey} direction={sortDirection} label="대차 5일" onSort={handleSort} /></th>
                </tr>
              </thead>
              <tbody>
                {visibleRows.map(({ row, penalty }, index) => (
                  <tr key={row.code}>
                    <td className="is-rank">{pageIndex * ANOMALY_PAGE_SIZE + index + 1}</td>
                    <td><StockIdentity code={row.code} name={row.name} renderLink={renderStockLink} /></td>
                    <td className={`is-numeric is-emphasis${penalty === null ? " is-unavailable" : ""}`}>
                      <AnomalyMetricHint
                        label="적용 감점"
                        detail={metricDetail(penaltyLabel(penalty), "공매도·대차 설정을 종합점수에 반영한 최종 감점")}
                      >
                        {penaltyLabel(penalty)}
                      </AnomalyMetricHint>
                    </td>
                    <td className="is-numeric anomaly-raw-cell">
                      <AnomalyMetricHint label="당일 공매도" detail={shortTodayDetail(row)}>
                        <strong>{percentLabel(row.short_trade_ratio, 2)}</strong>
                        {shortQuantityLabel(row.short_trade_qty) ? <span>{shortQuantityLabel(row.short_trade_qty)}</span> : null}
                      </AnomalyMetricHint>
                    </td>
                    <td className="is-numeric anomaly-raw-cell">
                      <AnomalyMetricHint
                        label="5일 공매도"
                        detail={shortWindowDetail(row.short_trade_ratio_5d, row.short_trade_qty_5d, 5)}
                      >
                        <strong>{percentLabel(row.short_trade_ratio_5d, 2)}</strong>
                        <span>{shortQuantityLabel(row.short_trade_qty_5d) || "수량 미집계"}</span>
                      </AnomalyMetricHint>
                    </td>
                    <td className="is-numeric anomaly-raw-cell">
                      <AnomalyMetricHint
                        label="20일 공매도"
                        detail={shortWindowDetail(row.short_trade_ratio_20d, row.short_trade_qty_20d, 20)}
                      >
                        <strong>{percentLabel(row.short_trade_ratio_20d, 2)}</strong>
                        <span>{shortQuantityLabel(row.short_trade_qty_20d) || "수량 미집계"}</span>
                      </AnomalyMetricHint>
                    </td>
                    <td className="is-numeric anomaly-raw-cell is-unavailable">
                      <AnomalyMetricHint label="공매도 순보유잔고" detail={netShortBalancePendingDetail()}>
                        <strong>추후 제공</strong>
                      </AnomalyMetricHint>
                    </td>
                    <td className="is-numeric anomaly-raw-cell">
                      <AnomalyMetricHint label="대차 5일" detail={loanChangeDetail(row)}>
                        <strong>{formatOptional(row.loan_change_5d_pct, formatSignedPercent)}</strong>
                        {loanBalanceLabel(row.loan_balance) ? <span>{loanBalanceLabel(row.loan_balance)}</span> : null}
                      </AnomalyMetricHint>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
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
                    <span className="anomaly-mobile-observation-strip" aria-label="주요 공매도·대차 관측값">
                      <span><small>당일</small> <strong>{formatOptional(row.short_trade_ratio, (value) => `${formatNumber(value, 2)}%`)}</strong>{shortQuantityLabel(row.short_trade_qty) ? <small className="anomaly-mobile-quantity">{shortQuantityLabel(row.short_trade_qty)}</small> : null}</span>
                      <i aria-hidden="true">·</i>
                      <span><small>5일</small> <strong>{formatOptional(row.short_trade_ratio_5d, (value) => `${formatNumber(value, 2)}%`)}</strong><small className="anomaly-mobile-quantity">{shortQuantityLabel(row.short_trade_qty_5d) || "수량 미집계"}</small></span>
                      <i aria-hidden="true">·</i>
                      <span><small>20일</small> <strong>{formatOptional(row.short_trade_ratio_20d, (value) => `${formatNumber(value, 2)}%`)}</strong><small className="anomaly-mobile-quantity">{shortQuantityLabel(row.short_trade_qty_20d) || "수량 미집계"}</small></span>
                      <i aria-hidden="true">·</i>
                      <span><small>잔고</small> <strong>추후 제공</strong></span>
                      <i aria-hidden="true">·</i>
                      <span><small>대차</small> <strong>{formatOptional(row.loan_change_5d_pct, formatSignedPercent)}</strong></span>
                    </span>
                  </header>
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
                      <dt>적용 감점</dt>
                      <dd className={penalty === null ? "is-unavailable" : undefined}>
                        <AnomalyMetricHint
                          label="적용 감점"
                          detail={metricDetail(penaltyLabel(penalty), "공매도·대차 설정을 종합점수에 반영한 최종 감점")}
                        >
                          {penaltyLabel(penalty)}
                        </AnomalyMetricHint>
                      </dd>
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
