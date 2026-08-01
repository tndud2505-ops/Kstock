import { useEffect, useMemo, useState, type ReactNode } from "react";
import type {
  PublicAnomalyRiskRow,
  PublicAnomalySummary,
} from "../types/publicAnomaly";
import { formatDateTime, formatInteger, formatNumber } from "../utils/formatters";
import {
  DEFAULT_ANOMALY_SIMULATION_SETTINGS,
  normalizeAnomalySimulationSettings,
  readAnomalySimulationSettings,
  type PublicAnomalySimulationSettings,
  writeAnomalySimulationSettings,
} from "../utils/anomalySimulationSettings";

const LABEL_NOT_COLLECTED = "미집계";
const ANOMALY_PAGE_SIZE = 25;
const ANOMALY_QUERY_KEYS = {
  search: "anomaly_q",
  sort: "anomaly_sort",
  direction: "anomaly_dir",
  page: "anomaly_page",
} as const;

type SortKey =
  | "name"
  | "score"
  | "penalty"
  | "coverage"
  | "shortRatio"
  | "shortRatio5d"
  | "shortRatio20d"
  | "loanChange";
type SortDirection = "asc" | "desc";
type RankedRiskRow = {
  row: PublicAnomalyRiskRow;
  score: number | null;
  coverage: number | null;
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
    || value === "score"
    || value === "penalty"
    || value === "coverage"
    || value === "shortRatio"
    || value === "shortRatio5d"
    || value === "shortRatio20d"
    || value === "loanChange"
    ? value
    : "score";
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

function riskMetrics(row: PublicAnomalyRiskRow, _settings: PublicAnomalySimulationSettings) {
  const score = hasNumber(row.anomaly_risk_score)
    ? Math.round(clamp(row.anomaly_risk_score) * 100) / 100
    : null;
  const coverage = hasNumber(row.anomaly_risk_coverage_ratio)
    ? clamp(row.anomaly_risk_coverage_ratio * 100)
    : null;
  return {
    score,
    coverage,
  };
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

function riskScoreLabel(score: number | null) {
  return formatOptional(score, (value) => `${formatNumber(value, 1)}/100`);
}

function penaltyLabel(score: number | null, maxPenalty: number) {
  return score === null ? "미적용" : `-${formatNumber(score / 100 * maxPenalty, 1)}점`;
}

function coverageLabel(coverage: number | null) {
  return coverage === null ? "범위 미집계" : `${formatNumber(coverage, 0)}% 관측`;
}

function confidenceLabel(confidence: string | null | undefined) {
  if (confidence === "high") return "관측 충분";
  if (confidence === "partial") return "일부 관측";
  if (confidence === "low") return "관측 제한";
  return "점수 미집계";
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

function observationItems(row: PublicAnomalyRiskRow) {
  return [
    hasNumber(row.short_trade_ratio) ? ["당일 공매도", `${formatNumber(row.short_trade_ratio, 2)}%`] : null,
    hasNumber(row.short_trade_ratio_5d) ? ["5일 공매도", `${formatNumber(row.short_trade_ratio_5d, 2)}%`] : null,
    hasNumber(row.short_trade_ratio_20d) ? ["20일 공매도", `${formatNumber(row.short_trade_ratio_20d, 2)}%`] : null,
    hasNumber(row.short_trade_qty) ? ["공매도 수량", `${formatInteger(row.short_trade_qty)}주`] : null,
    hasNumber(row.loan_balance) ? ["대차잔고", `${formatInteger(row.loan_balance)}주`] : null,
    hasNumber(row.loan_change_5d_pct) ? ["대차 5일", formatSignedPercent(row.loan_change_5d_pct)] : null,
  ].filter((item): item is string[] => Boolean(item));
}

function ObservationList({ row }: { row: PublicAnomalyRiskRow }) {
  const items = observationItems(row);
  if (!items.length) return <span className="anomaly-observation-empty">관측값 없음</span>;
  return (
    <dl className="anomaly-observation-list">
      {items.map(([label, value]) => (
        <div key={label}>
          <dt>{label}</dt>
          <dd>{value}</dd>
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
  isLoading = false,
  isError = false,
  errorDescription,
  renderStockLink,
}: {
  summary?: PublicAnomalySummary | null;
  universeRows?: AnomalyUniverseRow[];
  maxPenalty?: number;
  isLoading?: boolean;
  isError?: boolean;
  errorDescription: string;
  renderStockLink: (props: { to: string; className: string; children: ReactNode }) => ReactNode;
}) {
  const [search, setSearch] = useState(() => readAnomalySearchParam(ANOMALY_QUERY_KEYS.search));
  const [sortKey, setSortKey] = useState<SortKey>(readAnomalySort);
  const [sortDirection, setSortDirection] = useState<SortDirection>(readAnomalySortDirection);
  const [pageIndex, setPageIndex] = useState(readAnomalyPageIndex);
  const [displaySettings, setDisplaySettings] = useState<PublicAnomalySimulationSettings>(() => readAnomalySimulationSettings({
    ...DEFAULT_ANOMALY_SIMULATION_SETTINGS,
    maxPenalty: clamp(maxPenalty, 0, 10),
  }));
  const [hasResolvedInitialSort, setHasResolvedInitialSort] = useState(() => Boolean(readAnomalySearchParam(ANOMALY_QUERY_KEYS.sort)));
  const configuredMaxPenalty = clamp(maxPenalty, 0, 10);
  const normalizedMaxPenalty = displaySettings.maxPenalty;
  const snapshot = summary?.snapshot;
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
        score: [left.score, right.score],
        penalty: [
          left.score === null ? null : left.score / 100 * normalizedMaxPenalty,
          right.score === null ? null : right.score / 100 * normalizedMaxPenalty,
        ],
        coverage: [left.coverage, right.coverage],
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
  const scoreAvailableCount = mergedRows.filter((row) => riskMetrics(row, displaySettings).score !== null).length;
  const observedShortCount = mergedRows.filter((row) => row.short_component_status === "observed").length;
  const observedLoanCount = mergedRows.filter((row) => row.loan_component_status === "observed").length;
  const riskPayloadCount = summary?.risk_pressure?.length || 0;

  useEffect(() => {
    if (isLoading && !mergedRows.length) return;
    setPageIndex((current) => Math.min(current, Math.max(pageCount - 1, 0)));
  }, [isLoading, mergedRows.length, pageCount]);

  useEffect(() => {
    if (isLoading || hasResolvedInitialSort) return;
    if (scoreAvailableCount === 0 && observedShortCount > 0) {
      setSortKey("shortRatio");
      setSortDirection("desc");
    }
    setHasResolvedInitialSort(true);
  }, [hasResolvedInitialSort, isLoading, observedShortCount, scoreAvailableCount]);

  useEffect(() => {
    if (typeof window === "undefined") return;
    const url = new URL(window.location.href);
    if (search.trim()) url.searchParams.set(ANOMALY_QUERY_KEYS.search, search.trim());
    else url.searchParams.delete(ANOMALY_QUERY_KEYS.search);
    if (sortKey !== "score") url.searchParams.set(ANOMALY_QUERY_KEYS.sort, sortKey);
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

  const updateDisplaySettings = (nextValue: Partial<PublicAnomalySimulationSettings>) => {
    setDisplaySettings((previous) => {
      const nextSettings = normalizeAnomalySimulationSettings({ ...previous, ...nextValue });
      writeAnomalySimulationSettings(nextSettings);
      return nextSettings;
    });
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
            ["score", "통합 위험"],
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
          <span>{`${formatInteger(rankedRows.length)} / ${formatInteger(mergedRows.length)}종목`}</span>
          <span>{scoreAvailableCount
            ? `${formatInteger(scoreAvailableCount)}종목 점수 집계`
            : `원자료 우선 보기 · 공매도 ${formatInteger(observedShortCount)} / 대차 ${formatInteger(observedLoanCount)}`}</span>
          <span className="workspace-context-stamp">{snapshot?.collected_at ? `${formatDateTime(snapshot.collected_at)} 수집` : "수집시각 미집계"}</span>
        </div>
      </div>

      <section className="anomaly-policy-rail" aria-labelledby="anomaly-policy-heading">
        <div className="anomaly-policy-heading">
          <strong id="anomaly-policy-heading">공매도·대차 반영 설정</strong>
          <span>통합 위험점수 · 추천 점수 감점</span>
        </div>
        <div className="anomaly-policy-settings">
          <label className="anomaly-penalty-control">
            <span>
              <strong>추천 영향</strong>
              <small>{`최대 ${formatNumber(normalizedMaxPenalty, 1)}점 감점`}</small>
            </span>
            <input
              type="range"
              min="0"
              max="10"
              step="1"
              value={normalizedMaxPenalty}
              aria-label="공매도·대차 최대 감점"
              aria-valuetext={`${formatNumber(normalizedMaxPenalty, 1)}점`}
              onChange={(event) => updateDisplaySettings({ maxPenalty: Number(event.target.value || 0) })}
            />
            <small>{`기본 ${formatNumber(configuredMaxPenalty, 1)}점`}</small>
          </label>

        </div>
        <p className="anomaly-policy-note">
          통합 위험점수의 내부 계산 기준은 배포된 정책을 사용합니다. 화면에서는 추천점수의 최대 감점만 조절합니다.
        </p>
        <p className="anomaly-policy-safety-note">공매도 흐름이 관측될 때만 대차 변화를 보조 반영합니다. 대차 단독·순보유잔고는 최종점수에서 제외하며, 실매매·주문 설정을 바꾸지 않습니다. <a href="/simulation">시뮬레이션에서 검증하기</a></p>
      </section>

      {scoreAvailableCount === 0 ? (
        <p className="anomaly-collection-status is-unavailable" role="status">
          {riskPayloadCount
            ? "통합 위험점수 행에 유효 점수가 없습니다. 0점이 아니며, 아래에는 실제로 관측된 공매도·대차 수치만 표시합니다."
            : "현재 공개 스냅샷에는 전 종목 통합점수(risk_pressure)가 없어, 공매도·대차 원자료만 표시합니다. 0점이 아니며 공매도 비중 높은 순으로 먼저 정렬합니다."}
        </p>
      ) : null}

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
                  <th scope="col" className="is-numeric"><SortButton sortKey="score" activeKey={sortKey} direction={sortDirection} label="통합 위험" onSort={handleSort} /></th>
                  <th scope="col" className="is-numeric"><SortButton sortKey="penalty" activeKey={sortKey} direction={sortDirection} label="적용 감점" onSort={handleSort} /></th>
                  <th scope="col" className="is-numeric"><SortButton sortKey="shortRatio" activeKey={sortKey} direction={sortDirection} label="당일 공매도" onSort={handleSort} /></th>
                  <th scope="col" className="is-numeric"><SortButton sortKey="shortRatio5d" activeKey={sortKey} direction={sortDirection} label="5일 공매도" onSort={handleSort} /></th>
                  <th scope="col" className="is-numeric"><SortButton sortKey="shortRatio20d" activeKey={sortKey} direction={sortDirection} label="20일 공매도" onSort={handleSort} /></th>
                  <th scope="col" className="is-numeric"><SortButton sortKey="loanChange" activeKey={sortKey} direction={sortDirection} label="대차 5일" onSort={handleSort} /></th>
                  <th scope="col"><SortButton sortKey="coverage" activeKey={sortKey} direction={sortDirection} label="관측 범위" onSort={handleSort} /></th>
                </tr>
              </thead>
              <tbody>
                {visibleRows.map(({ row, score, coverage }, index) => (
                  <tr key={row.code}>
                    <td className="is-rank">{pageIndex * ANOMALY_PAGE_SIZE + index + 1}</td>
                    <td><StockIdentity code={row.code} name={row.name} renderLink={renderStockLink} /></td>
                    <td className={`is-numeric is-emphasis${score === null ? " is-unavailable" : ""}`}>{riskScoreLabel(score)}</td>
                    <td className={`is-numeric${score === null ? " is-unavailable" : ""}`}>{penaltyLabel(score, normalizedMaxPenalty)}</td>
                    <td className="is-numeric anomaly-raw-cell">
                      <strong>{percentLabel(row.short_trade_ratio, 2)}</strong>
                      {shortQuantityLabel(row.short_trade_qty) ? <span>{shortQuantityLabel(row.short_trade_qty)}</span> : null}
                    </td>
                    <td className="is-numeric anomaly-raw-cell"><strong>{percentLabel(row.short_trade_ratio_5d, 2)}</strong></td>
                    <td className="is-numeric anomaly-raw-cell"><strong>{percentLabel(row.short_trade_ratio_20d, 2)}</strong></td>
                    <td className="is-numeric anomaly-raw-cell">
                      <strong>{formatOptional(row.loan_change_5d_pct, formatSignedPercent)}</strong>
                      {loanBalanceLabel(row.loan_balance) ? <span>{loanBalanceLabel(row.loan_balance)}</span> : null}
                    </td>
                    <td className="anomaly-coverage-cell">
                      <strong>{coverageLabel(coverage)}</strong>
                      <span>{`${confidenceLabel(row.anomaly_risk_confidence)} · ${dataStatus(row)}`}</span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="anomaly-mobile-list" role="list" aria-label="공매도·대차 모바일 종목 목록">
            {visibleRows.map(({ row, score, coverage }, index) => (
              <article className="anomaly-mobile-row" role="listitem" key={row.code}>
                <header className="anomaly-mobile-row-head">
                  <span className="anomaly-mobile-rank">{pageIndex * ANOMALY_PAGE_SIZE + index + 1}</span>
                  <StockIdentity code={row.code} name={row.name} renderLink={renderStockLink} />
                  <span className="anomaly-mobile-data-status">{dataStatus(row)}</span>
                </header>
                <dl className="anomaly-mobile-risk-summary">
                  <div>
                    <dt>통합 위험</dt>
                    <dd className={score === null ? "is-unavailable" : undefined}>{riskScoreLabel(score)}</dd>
                  </div>
                  <div>
                    <dt>적용 감점</dt>
                    <dd className={score === null ? "is-unavailable" : undefined}>{penaltyLabel(score, normalizedMaxPenalty)}</dd>
                  </div>
                  <div>
                    <dt>관측 범위</dt>
                    <dd>{coverageLabel(coverage)}</dd>
                  </div>
                </dl>
                <ObservationList row={row} />
              </article>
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
