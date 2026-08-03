import { startTransition, useEffect, useMemo, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { EmptyState } from "@shared/components/EmptyState";
import { InformationRail } from "@shared/components/InformationRail";
import type { PublicQualityDetailWeights, PublicUserScorePreset, PublicUserScoreWeights } from "@shared/types/publicSignals";
import type { PublicParameterDefaults } from "@shared/types/publicParameters";
import type {
  PublicCandidateWeightPolicy,
  PublicSimulationEquityPoint,
  PublicSimulationTradeRow,
} from "@shared/types/publicSimulation";
import { formatInteger, formatNumber } from "@shared/utils/formatters";
import {
  DEFAULT_ANOMALY_SIMULATION_SETTINGS,
  anomalySimulationRiskWeights,
  anomalySimulationScoreParameters,
  anomalySettingsFromScoreParameters,
  anomalySettingsProfileFingerprint,
  normalizeAnomalySimulationSettings,
  readAnomalySimulationSettings,
  type PublicAnomalySimulationSettings,
  writeAnomalySimulationSettings,
} from "@shared/utils/anomalySimulationSettings";
import { PageMeta } from "../../app/PageMeta";
import { fetchShorttermSimulationSummary } from "../../api/simulationApi";
import { loadStaticCandidateWeightPolicy, loadStaticParameterDefaults } from "../../api/staticFallback";

const DEFAULT_WINDOW = "1m";
const DEFAULT_INDUSTRY = "all";
const DEFAULT_TOP_N = 5;
const DEFAULT_MIN_TOTAL_SCORE = 55;
const DEFAULT_MAIN_WEIGHTS: PublicUserScoreWeights = { rs: 50, chart: 35, quality: 15 };
const DEFAULT_QUALITY_WEIGHTS: PublicQualityDetailWeights = { atr: 25, gap20: 25, gap60: 25, vol_ratio: 25 };

function parameterEvidenceLabel(status?: string | null) {
  return status === "validated_runtime_profile_automatically_applied"
    ? "주간 검증값"
    : "검증 기본값";
}
const RANGE_PRESET_CONFIG = [
  { key: "1m", label: "1M", span: 20 },
  { key: "3m", label: "3M", span: 60 },
  { key: "6m", label: "6M", span: 120 },
  { key: "all", label: "전체", span: null },
] as const;

function clampWeight(value: number) {
  return Math.min(100, Math.max(0, value));
}

function normalizeWeightMap<T extends Record<string, number>>(weights: T): T {
  const entries = Object.entries(weights) as Array<[keyof T, number]>;
  const total = entries.reduce((sum, [, value]) => sum + Math.max(0, value), 0);
  if (total <= 0) {
    const even = 100 / Math.max(entries.length, 1);
    return Object.fromEntries(entries.map(([key]) => [key, even])) as T;
  }
  return Object.fromEntries(entries.map(([key, value]) => [key, (Math.max(0, value) / total) * 100])) as T;
}

function weightSignature<T extends Record<string, number>>(weights: T) {
  return JSON.stringify(
    Object.fromEntries(Object.entries(weights).map(([key, value]) => [key, Number(value.toFixed(4))])),
  );
}

function isDefaultScoreConfig(
  mainWeights: PublicUserScoreWeights,
  qualityWeights: PublicQualityDetailWeights,
) {
  return (
    weightSignature(mainWeights) === weightSignature(DEFAULT_MAIN_WEIGHTS) &&
    weightSignature(qualityWeights) === weightSignature(DEFAULT_QUALITY_WEIGHTS)
  );
}

function setupLabel(value: string) {
  const labels: Record<string, string> = {
    breakout: "돌파",
    pullback: "눌림",
    rebound: "반등",
    none: "기타",
  };
  return labels[value] || value;
}

function exitReasonLabel(value: string) {
  const labels: Record<string, string> = {
    signal_clear: "추천 해제",
    target_1: "목표가",
    stop_loss: "손절가",
    window_end: "구간 종료",
  };
  return labels[value] || value;
}

function signedPercent(value: number | null | undefined) {
  if (value === null || value === undefined || Number.isNaN(value)) return null;
  const prefix = value > 0 ? "+" : "";
  return `${prefix}${formatNumber(value, 2)}%`;
}

function metricTone(value: number | null | undefined) {
  if (value === null || value === undefined || Number.isNaN(value) || value === 0) return "";
  return value > 0 ? "is-positive" : "is-negative";
}

function formatDateLabel(value: string | null | undefined, withDots = true) {
  if (!value || value.length !== 8) return null;
  if (!withDots) return `${value.slice(4, 6)}/${value.slice(6, 8)}`;
  return `${value.slice(0, 4)}.${value.slice(4, 6)}.${value.slice(6, 8)}`;
}

function formatTradeDateAndPrice(date: string | null | undefined, price: number | null | undefined) {
  const parts = [
    formatDateLabel(date),
    typeof price === "number" && Number.isFinite(price) ? formatNumber(price, 2) : null,
  ].filter((item): item is string => Boolean(item));
  return parts.length ? parts.join(" · ") : null;
}

function formatPercent(value: number | null | undefined, digits = 1) {
  return typeof value === "number" && Number.isFinite(value) ? `${formatNumber(value, digits)}%` : null;
}

function formatDateInputValue(value: string | null | undefined) {
  if (!value || value.length !== 8) return "";
  return `${value.slice(0, 4)}-${value.slice(4, 6)}-${value.slice(6, 8)}`;
}

function formatDateRange(start: string | null | undefined, end: string | null | undefined) {
  const startLabel = formatDateLabel(start);
  const endLabel = formatDateLabel(end);
  return startLabel && endLabel ? `${startLabel} - ${endLabel}` : null;
}

function normalizeDateInputValue(value: string) {
  return value.split("-").join("");
}

function findFirstDateIndexOnOrAfter(dateOptions: string[], targetDate: string) {
  const nextIndex = dateOptions.findIndex((value) => value >= targetDate);
  return nextIndex >= 0 ? nextIndex : Math.max(dateOptions.length - 1, 0);
}

function findLastDateIndexOnOrBefore(dateOptions: string[], targetDate: string) {
  for (let index = dateOptions.length - 1; index >= 0; index -= 1) {
    if (dateOptions[index] <= targetDate) return index;
  }
  return 0;
}

function formatSnapshotStamp(value: string | null | undefined) {
  if (!value) return null;
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return null;
  const month = String(date.getMonth() + 1).padStart(2, "0");
  const day = String(date.getDate()).padStart(2, "0");
  const hours = String(date.getHours()).padStart(2, "0");
  const minutes = String(date.getMinutes()).padStart(2, "0");
  return `${month}/${day}, ${hours}:${minutes} 기준`;
}

function buildEquityPath(points: PublicSimulationEquityPoint[], width: number, height: number, padding: number) {
  if (points.length === 0) return { line: "", zeroY: height / 2 };
  const values = points.map((point) => point.cumulative_return_pct);
  const minValue = Math.min(...values, 0);
  const maxValue = Math.max(...values, 0);
  const span = Math.max(maxValue - minValue, 1);
  const innerWidth = width - padding * 2;
  const innerHeight = height - padding * 2;
  const toX = (index: number) =>
    padding + (points.length === 1 ? innerWidth / 2 : (index / (points.length - 1)) * innerWidth);
  const toY = (value: number) => padding + ((maxValue - value) / span) * innerHeight;
  const line = points.map((point, index) => `${toX(index)},${toY(point.cumulative_return_pct)}`).join(" ");
  return { line, zeroY: toY(0) };
}

function EquityCurve({
  points,
  startDate,
  endDate,
}: {
  points: PublicSimulationEquityPoint[];
  startDate?: string;
  endDate?: string;
}) {
  if (!points.length) {
    return (
      <div className="simulation-v2-empty">
        <strong>시뮬레이션 결과 없음</strong>
        <span>선택한 조건에서 완료된 거래가 아직 없습니다.</span>
      </div>
    );
  }

  const width = 760;
  const height = 220;
  const padding = 18;
  const { line, zeroY } = buildEquityPath(points, width, height, padding);
  const endPoint = points[points.length - 1];
  const startLabel = formatDateLabel(startDate || points[0]?.date);
  const endLabel = formatDateLabel(endDate || endPoint.date);
  const lastTradingDay = formatDateLabel(endPoint.date);
  const endingReturn = signedPercent(endPoint.cumulative_return_pct);

  return (
    <div className="simulation-v2-chart">
      <svg viewBox={`0 0 ${width} ${height}`} role="img" aria-label="누적 수익 곡선">
        <line className="simulation-v2-chart-zero" x1="0" y1={zeroY} x2={width} y2={zeroY} />
        <polyline className="simulation-v2-chart-line" points={line} />
      </svg>
      <div className="simulation-v2-chart-axis" aria-hidden="true">
        {startLabel ? <span>{startLabel}</span> : null}
        {endLabel ? <span>{endLabel}</span> : null}
      </div>
      <div className="simulation-v2-chart-meta">
        {lastTradingDay ? <span>{`마지막 거래일 ${lastTradingDay}`}</span> : null}
        {endingReturn ? <strong className={metricTone(endPoint.cumulative_return_pct)}>{endingReturn}</strong> : null}
      </div>
    </div>
  );
}

type TradeSortKey = "recent" | "return_desc" | "return_asc" | "hold_asc" | "hold_desc";

function tradeRecencyKey(row: PublicSimulationTradeRow) {
  return `${row.exit_date || ""}-${row.entry_date || ""}-${row.code}`;
}

function sortTradeRows(rows: PublicSimulationTradeRow[], sortKey: TradeSortKey) {
  return [...rows].sort((left, right) => {
    if (sortKey === "return_desc") {
      return Number(right.return_pct ?? Number.NEGATIVE_INFINITY) - Number(left.return_pct ?? Number.NEGATIVE_INFINITY)
        || tradeRecencyKey(right).localeCompare(tradeRecencyKey(left));
    }
    if (sortKey === "return_asc") {
      return Number(left.return_pct ?? Number.POSITIVE_INFINITY) - Number(right.return_pct ?? Number.POSITIVE_INFINITY)
        || tradeRecencyKey(right).localeCompare(tradeRecencyKey(left));
    }
    if (sortKey === "hold_asc") {
      return Number(left.hold_days ?? Number.POSITIVE_INFINITY) - Number(right.hold_days ?? Number.POSITIVE_INFINITY)
        || tradeRecencyKey(right).localeCompare(tradeRecencyKey(left));
    }
    if (sortKey === "hold_desc") {
      return Number(right.hold_days ?? Number.NEGATIVE_INFINITY) - Number(left.hold_days ?? Number.NEGATIVE_INFINITY)
        || tradeRecencyKey(right).localeCompare(tradeRecencyKey(left));
    }
    return tradeRecencyKey(right).localeCompare(tradeRecencyKey(left));
  });
}

function TradeTable({ rows }: { rows: PublicSimulationTradeRow[] }) {
  const [sortKey, setSortKey] = useState<TradeSortKey>("recent");
  const sortedRows = useMemo(() => sortTradeRows(rows, sortKey), [rows, sortKey]);

  if (!rows.length) {
    return (
      <div className="simulation-v2-empty compact">
        <strong>거래 없음</strong>
        <span>선택한 조건에서 성립한 거래가 없습니다.</span>
      </div>
    );
  }

  return (
    <>
      <div className="simulation-v2-trade-toolbar">
        <span>{`완료 거래 ${formatInteger(sortedRows.length)}건`}</span>
        <label>
          <span>정렬</span>
          <select value={sortKey} onChange={(event) => setSortKey(event.target.value as TradeSortKey)}>
            <option value="recent">최근 청산순</option>
            <option value="return_desc">수익률 높은순</option>
            <option value="return_asc">수익률 낮은순</option>
            <option value="hold_asc">보유일 짧은순</option>
            <option value="hold_desc">보유일 긴순</option>
          </select>
        </label>
      </div>
      <div className="simulation-v2-table-wrap">
      <table className="simulation-v2-table">
        <thead>
          <tr>
            <th className="col-symbol">종목</th>
            <th className="col-setup">유형</th>
            <th className="col-signal">신호일</th>
            <th className="col-entry">진입</th>
            <th className="col-exit">청산</th>
            <th className="col-return">수익률</th>
            <th className="col-hold">보유일</th>
            <th className="col-reason">청산 기준</th>
          </tr>
        </thead>
        <tbody>
          {sortedRows.map((row) => {
            const holdDays = typeof row.hold_days === "number" && Number.isFinite(row.hold_days) ? `${formatInteger(row.hold_days)}일` : null;
            const signalDate = formatDateLabel(row.signal_date);
            const entry = formatTradeDateAndPrice(row.entry_date, row.entry_price);
            const exit = formatTradeDateAndPrice(row.exit_date, row.exit_price);
            return (
              <tr key={`${row.model}:${row.code}:${row.entry_date}:${row.exit_date}`}>
                <td className="col-symbol">
                  <strong>
                    <Link className="simulation-v2-stock-link" to={`/stocks/${row.code}`}>
                      {row.name}
                    </Link>
                  </strong>
                  <span>{row.code}</span>
                  <details className="simulation-v2-mobile-trade-detail">
                    <summary>거래 근거 보기</summary>
                    <dl>
                      <div><dt>유형</dt><dd>{setupLabel(row.setup)}</dd></div>
                      <div><dt>신호일</dt><dd>{signalDate || "-"}</dd></div>
                      <div><dt>진입</dt><dd>{entry || "-"}</dd></div>
                      <div><dt>청산</dt><dd>{exit || "-"}</dd></div>
                      <div><dt>보유일</dt><dd>{holdDays || "-"}</dd></div>
                    </dl>
                    <Link className="simulation-v2-mobile-detail-link" to={`/stocks/${row.code}`}>
                      종목 상세 보기
                    </Link>
                  </details>
                </td>
                <td className="col-setup">{setupLabel(row.setup)}</td>
                <td className="col-signal">{signalDate}</td>
                <td className="col-entry">{entry}</td>
                <td className="col-exit">{exit}</td>
                <td className={`col-return ${metricTone(row.return_pct)}`.trim()}>{signedPercent(row.return_pct)}</td>
                <td className="col-hold">{holdDays}</td>
                <td className="col-reason">{exitReasonLabel(row.exit_reason)}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
    </>
  );
}

export function SimulationPage() {
  const parameterDefaultsQuery = useQuery<PublicParameterDefaults | null>({
    queryKey: ["public", "parameter-defaults"],
    queryFn: loadStaticParameterDefaults,
    staleTime: Infinity,
    retry: false,
  });
  const candidatePolicyQuery = useQuery<PublicCandidateWeightPolicy | null>({
    queryKey: ["public", "simulation", "candidate-weight-policy"],
    queryFn: loadStaticCandidateWeightPolicy,
    staleTime: Infinity,
    retry: false,
  });
  const parameterDefaults = parameterDefaultsQuery.data ?? null;
  const candidatePolicy = candidatePolicyQuery.data ?? null;
  const anomalyProfileFingerprint = anomalySettingsProfileFingerprint(
    parameterDefaults?.selection.effective_profile_id ?? parameterDefaults?.profile_id,
    parameterDefaults?.config_fingerprint,
  );
  const deployedAnomalySettings = anomalySettingsFromScoreParameters(
    parameterDefaults?.anomaly.score_parameters,
    parameterDefaults?.anomaly.max_penalty
      ?? parameterDefaults?.shortterm.score.anomaly_max_penalty
      ?? DEFAULT_ANOMALY_SIMULATION_SETTINGS.maxPenalty,
  );
  const parameterProfileLabel = parameterEvidenceLabel(parameterDefaults?.selection.status);
  const policyAppliedRef = useRef(false);
  const [window] = useState(DEFAULT_WINDOW);
  const [industry, setIndustry] = useState(DEFAULT_INDUSTRY);
  const [draftTopN, setDraftTopN] = useState(String(DEFAULT_TOP_N));
  const [topN, setTopN] = useState(DEFAULT_TOP_N);
  const [draftMinTotalScore, setDraftMinTotalScore] = useState(String(DEFAULT_MIN_TOTAL_SCORE));
  const [minTotalScore, setMinTotalScore] = useState(DEFAULT_MIN_TOTAL_SCORE);
  const [startDate, setStartDate] = useState<string | undefined>(undefined);
  const [endDate, setEndDate] = useState<string | undefined>(undefined);
  const [draftStartIndex, setDraftStartIndex] = useState(0);
  const [draftEndIndex, setDraftEndIndex] = useState(0);
  const [isDateRangeDirty, setIsDateRangeDirty] = useState(false);
  const startRangeRef = useRef<HTMLInputElement | null>(null);
  const endRangeRef = useRef<HTMLInputElement | null>(null);
  const [isRangePanelOpen, setIsRangePanelOpen] = useState(false);
  const [isScorePanelOpen, setIsScorePanelOpen] = useState(false);
  const [mainWeights, setMainWeights] = useState<PublicUserScoreWeights>(DEFAULT_MAIN_WEIGHTS);
  const [qualityWeights, setQualityWeights] = useState<PublicQualityDetailWeights>(DEFAULT_QUALITY_WEIGHTS);
  const [anomalySettings, setAnomalySettings] = useState<PublicAnomalySimulationSettings>(
    () => readAnomalySimulationSettings(),
  );
  const [committedMainWeights, setCommittedMainWeights] = useState<PublicUserScoreWeights>(DEFAULT_MAIN_WEIGHTS);
  const [committedQualityWeights, setCommittedQualityWeights] = useState<PublicQualityDetailWeights>(DEFAULT_QUALITY_WEIGHTS);
  const [committedAnomalySettings, setCommittedAnomalySettings] = useState<PublicAnomalySimulationSettings>(
    () => readAnomalySimulationSettings(),
  );
  const [scoreRevision, setScoreRevision] = useState(0);

  useEffect(() => {
    if (policyAppliedRef.current || parameterDefaultsQuery.isPending) return;
    if (!parameterDefaults && candidatePolicyQuery.isPending) return;

    const appliedWeights: PublicUserScoreWeights = candidatePolicy
        ? {
            rs: candidatePolicy.selected_weights.rs,
            chart: candidatePolicy.selected_weights.pattern,
            quality: candidatePolicy.selected_weights.quality,
          }
      : parameterDefaults
        ? {
            rs: parameterDefaults.shortterm.score.outer.rs,
            chart: parameterDefaults.shortterm.score.outer.pattern,
            quality: parameterDefaults.shortterm.score.outer.quality,
          }
        : DEFAULT_MAIN_WEIGHTS;
    const appliedQualityWeights: PublicQualityDetailWeights = parameterDefaults
      ? {
          atr: parameterDefaults.shortterm.score.quality.component_weights.atr,
          gap20: parameterDefaults.shortterm.score.quality.component_weights.gap20,
          gap60: parameterDefaults.shortterm.score.quality.component_weights.gap60,
          vol_ratio: parameterDefaults.shortterm.score.quality.component_weights.volume,
        }
      : DEFAULT_QUALITY_WEIGHTS;
    const appliedAnomalySettings = readAnomalySimulationSettings(
      deployedAnomalySettings,
      anomalyProfileFingerprint,
    );
    const appliedMinimumScore = parameterDefaults?.shortterm.trade.minimum_total_score
      ?? DEFAULT_MIN_TOTAL_SCORE;

    policyAppliedRef.current = true;
    setMainWeights(appliedWeights);
    setCommittedMainWeights(appliedWeights);
    setQualityWeights(appliedQualityWeights);
    setCommittedQualityWeights(appliedQualityWeights);
    setAnomalySettings(appliedAnomalySettings);
    setCommittedAnomalySettings(appliedAnomalySettings);
    setDraftMinTotalScore(String(appliedMinimumScore));
    setMinTotalScore(appliedMinimumScore);
    setScoreRevision((previous) => previous + 1);
  }, [
    candidatePolicy,
    candidatePolicyQuery.isPending,
    parameterDefaults,
    parameterDefaultsQuery.isPending,
  ]);

  const normalizedMainWeights = useMemo(
    () => normalizeWeightMap(mainWeights),
    [mainWeights.rs, mainWeights.chart, mainWeights.quality],
  );
  const normalizedQualityWeights = useMemo(
    () => normalizeWeightMap(qualityWeights),
    [qualityWeights.atr, qualityWeights.gap20, qualityWeights.gap60, qualityWeights.vol_ratio],
  );
  const defaultAnomalySettings = useMemo(
    () => deployedAnomalySettings,
    [
      parameterDefaults?.anomaly.max_penalty,
      parameterDefaults?.anomaly.score_parameters,
      parameterDefaults?.shortterm.score.anomaly_max_penalty,
    ],
  );
  const shortTwentyDayWeight = 100 - anomalySettings.shortTodayWeight - anomalySettings.shortFiveDayWeight;
  const draftScoreSignature = useMemo(
    () => [
      weightSignature(normalizedMainWeights),
      weightSignature(normalizedQualityWeights),
      JSON.stringify(anomalySettings),
    ].join("|"),
    [anomalySettings, normalizedMainWeights, normalizedQualityWeights],
  );
  const committedScoreSignature = useMemo(
    () => [
      weightSignature(committedMainWeights),
      weightSignature(committedQualityWeights),
      JSON.stringify(committedAnomalySettings),
    ].join("|"),
    [committedAnomalySettings, committedMainWeights, committedQualityWeights],
  );
  const activeScorePreset: PublicUserScorePreset = candidatePolicy
    ? "custom"
    : isDefaultScoreConfig(committedMainWeights, committedQualityWeights)
      ? "default"
      : "custom";

  useEffect(() => {
    if (draftScoreSignature === committedScoreSignature) return undefined;

    const commitWeights = () => {
      setCommittedMainWeights(normalizedMainWeights);
      setCommittedQualityWeights(normalizedQualityWeights);
      setCommittedAnomalySettings(anomalySettings);
      writeAnomalySimulationSettings(anomalySettings, anomalyProfileFingerprint);
      setScoreRevision((previous) => previous + 1);
    };

    const timeoutId = globalThis.setTimeout(commitWeights, 220);
    return () => globalThis.clearTimeout(timeoutId);
  }, [anomalySettings, committedScoreSignature, draftScoreSignature, normalizedMainWeights, normalizedQualityWeights]);

  const simulationQuery = useMemo(
    () => ({
      window,
      industry,
      top_n: topN,
      min_total_score: minTotalScore,
      start_date: startDate,
      end_date: endDate,
      score_preset: activeScorePreset,
      score_weights: activeScorePreset === "custom" ? committedMainWeights : undefined,
      quality_weights: activeScorePreset === "custom" ? committedQualityWeights : undefined,
      anomaly_risk_weights: anomalySimulationRiskWeights(committedAnomalySettings),
      anomaly_score_parameters: anomalySimulationScoreParameters(committedAnomalySettings),
    }),
    [activeScorePreset, committedAnomalySettings, committedMainWeights, committedQualityWeights, endDate, industry, minTotalScore, startDate, topN, window],
  );

  const summaryQuery = useQuery({
    queryKey: [
      "public",
      "simulation",
      "shortterm",
      window,
      industry,
      topN,
      minTotalScore,
      startDate || "auto",
      endDate || "auto",
      scoreRevision,
      activeScorePreset,
      JSON.stringify(committedMainWeights),
      JSON.stringify(committedQualityWeights),
      JSON.stringify(committedAnomalySettings),
    ],
    queryFn: () => fetchShorttermSimulationSummary(simulationQuery),
    placeholderData: (previousData) => previousData,
  });

  const data = summaryQuery.data;
  const isStaticFallback = data?.meta?.static_fallback === true;
  const controlsDisabled = isStaticFallback;
  const safeTopNMin = data?.filters.top_n_min ?? 1;
  const safeTopNMax = data?.filters.top_n_max ?? 30;
  const safeMinTotalScoreMin = data?.filters.min_total_score_min ?? 50;
  const safeMinTotalScoreMax = data?.filters.min_total_score_max ?? 70;
  const industryOptions = data?.filters.industry_options ?? [{ key: "all", label: "전체 산업군" }];
  const dateOptions = data?.filters.date_options ?? [];
  const resolvedStartDate = data?.filters.start_date ?? startDate ?? "";
  const resolvedEndDate = data?.filters.end_date ?? endDate ?? "";
  const activeModelSummary = data?.models.recommendation_lifecycle ?? null;
  const scoreSummaryText = `RS ${Math.round(normalizedMainWeights.rs)} / 차트 ${Math.round(normalizedMainWeights.chart)} / 품질 ${Math.round(normalizedMainWeights.quality)}`;
  const isScoreRecomputing =
    draftScoreSignature !== committedScoreSignature ||
    summaryQuery.isFetching;
  const activeRangeLabel = formatDateRange(resolvedStartDate, resolvedEndDate);
  const draftRangeStart = dateOptions[draftStartIndex] ?? resolvedStartDate ?? "";
  const draftRangeEnd = dateOptions[draftEndIndex] ?? resolvedEndDate ?? "";
  const draftRangeLabel = formatDateRange(draftRangeStart, draftRangeEnd) || activeRangeLabel;

  useEffect(() => {
    if (!isStaticFallback) return;
    const fallbackMainWeights: PublicUserScoreWeights = candidatePolicy
        ? {
            rs: candidatePolicy.selected_weights.rs,
            chart: candidatePolicy.selected_weights.pattern,
            quality: candidatePolicy.selected_weights.quality,
          }
      : parameterDefaults
        ? {
            rs: parameterDefaults.shortterm.score.outer.rs,
            chart: parameterDefaults.shortterm.score.outer.pattern,
            quality: parameterDefaults.shortterm.score.outer.quality,
          }
        : DEFAULT_MAIN_WEIGHTS;
    const fallbackQualityWeights: PublicQualityDetailWeights = parameterDefaults
      ? {
          atr: parameterDefaults.shortterm.score.quality.component_weights.atr,
          gap20: parameterDefaults.shortterm.score.quality.component_weights.gap20,
          gap60: parameterDefaults.shortterm.score.quality.component_weights.gap60,
          vol_ratio: parameterDefaults.shortterm.score.quality.component_weights.volume,
        }
      : DEFAULT_QUALITY_WEIGHTS;
    const fallbackMinimumScore = parameterDefaults?.shortterm.trade.minimum_total_score
      ?? DEFAULT_MIN_TOTAL_SCORE;
    setIndustry(DEFAULT_INDUSTRY);
    setTopN(DEFAULT_TOP_N);
    setDraftTopN(String(DEFAULT_TOP_N));
    setMinTotalScore(fallbackMinimumScore);
    setDraftMinTotalScore(String(fallbackMinimumScore));
    setStartDate(undefined);
    setEndDate(undefined);
    setIsDateRangeDirty(false);
    setIsRangePanelOpen(false);
    setMainWeights(fallbackMainWeights);
    setQualityWeights(fallbackQualityWeights);
    setCommittedMainWeights(fallbackMainWeights);
    setCommittedQualityWeights(fallbackQualityWeights);
  }, [candidatePolicy, isStaticFallback, parameterDefaults]);

  const selectedRows = useMemo(
    () =>
      [...(activeModelSummary?.trade_rows ?? data?.trade_rows ?? [])].sort((a, b) =>
        `${b.exit_date}-${b.entry_date}-${b.code}`.localeCompare(`${a.exit_date}-${a.entry_date}-${a.code}`),
      ),
    [activeModelSummary?.trade_rows, data?.trade_rows],
  );

  const snapshotSummary = useMemo(() => {
    if (!data || !activeModelSummary) return "";
    const parts = [
      formatSnapshotStamp(data.meta?.snapshot_scanned_at) || "최근 데이터 기준",
      `시뮬레이션 대상 ${formatInteger(data.coverage.simulated_symbols)}종목`,
      `완료 거래 ${formatInteger(activeModelSummary.trade_count)}건`,
    ];
    return parts.join(" · ");
  }, [activeModelSummary, data]);

  const resolvedStartIndex = useMemo(() => {
    const index = dateOptions.findIndex((value) => value === resolvedStartDate);
    return index >= 0 ? index : 0;
  }, [dateOptions, resolvedStartDate]);

  const resolvedEndIndex = useMemo(() => {
    const index = dateOptions.findIndex((value) => value === resolvedEndDate);
    return index >= 0 ? index : Math.max(dateOptions.length - 1, 0);
  }, [dateOptions, resolvedEndDate]);

  const activeRangeDays = useMemo(() => {
    if (!dateOptions.length) return 0;
    return Math.abs(resolvedEndIndex - resolvedStartIndex) + 1;
  }, [dateOptions.length, resolvedEndIndex, resolvedStartIndex]);
  const draftRangeDays = useMemo(() => {
    if (!dateOptions.length) return 0;
    return Math.abs(draftEndIndex - draftStartIndex) + 1;
  }, [dateOptions.length, draftEndIndex, draftStartIndex]);
  const rangePresets = useMemo(() => {
    if (!dateOptions.length) return [];
    return RANGE_PRESET_CONFIG.map((preset) => {
      if (preset.span === null) {
        return {
          ...preset,
          startIndex: 0,
          endIndex: draftEndIndex,
        };
      }
      const appliedSpan = Math.min(preset.span, draftEndIndex + 1);
      return {
        ...preset,
        startIndex: Math.max(0, draftEndIndex - (appliedSpan - 1)),
        endIndex: draftEndIndex,
      };
    });
  }, [dateOptions.length, draftEndIndex]);

  useEffect(() => {
    setDraftStartIndex(resolvedStartIndex);
    setDraftEndIndex(resolvedEndIndex);
    setIsDateRangeDirty(false);
  }, [resolvedStartIndex, resolvedEndIndex]);

  useEffect(() => {
    if (!dateOptions.length || !isDateRangeDirty) return undefined;
    const left = Math.min(draftStartIndex, draftEndIndex);
    const right = Math.max(draftStartIndex, draftEndIndex);
    const nextStartDate = dateOptions[left];
    const nextEndDate = dateOptions[right];
    if (nextStartDate === resolvedStartDate && nextEndDate === resolvedEndDate) {
      setIsDateRangeDirty(false);
      return undefined;
    }

    const timeoutId = globalThis.setTimeout(() => {
      startTransition(() => {
        setStartDate(nextStartDate);
        setEndDate(nextEndDate);
      });
      setIsDateRangeDirty(false);
    }, 180);

    return () => globalThis.clearTimeout(timeoutId);
  }, [dateOptions, draftEndIndex, draftStartIndex, isDateRangeDirty, resolvedEndDate, resolvedStartDate]);

  function commitTopN(rawValue: string) {
    const parsedTopN = Number.parseInt(rawValue, 10);
    const safeTopN = Number.isFinite(parsedTopN)
      ? Math.max(safeTopNMin, Math.min(safeTopNMax, parsedTopN))
      : DEFAULT_TOP_N;
    setTopN(safeTopN);
    setDraftTopN(String(safeTopN));
  }

  function commitMinTotalScore(rawValue: string) {
    const parsedScore = Number.parseFloat(rawValue);
    const safeScore = Number.isFinite(parsedScore)
      ? Math.max(safeMinTotalScoreMin, Math.min(safeMinTotalScoreMax, parsedScore))
      : DEFAULT_MIN_TOTAL_SCORE;
    setMinTotalScore(safeScore);
    setDraftMinTotalScore(String(safeScore));
  }

  function syncDraftDateRange(nextStartIndex: number, nextEndIndex: number) {
    if (!dateOptions.length) return;
    const safeStartIndex = Math.max(0, Math.min(dateOptions.length - 1, nextStartIndex));
    const safeEndIndex = Math.max(0, Math.min(dateOptions.length - 1, nextEndIndex));
    const left = Math.min(safeStartIndex, safeEndIndex);
    const right = Math.max(safeStartIndex, safeEndIndex);
    setDraftStartIndex(left);
    setDraftEndIndex(right);
    setIsDateRangeDirty(true);
  }

  function commitDateRangeImmediately(nextStartIndex: number, nextEndIndex: number) {
    if (!dateOptions.length) return;
    const safeStartIndex = Math.max(0, Math.min(dateOptions.length - 1, nextStartIndex));
    const safeEndIndex = Math.max(0, Math.min(dateOptions.length - 1, nextEndIndex));
    const left = Math.min(safeStartIndex, safeEndIndex);
    const right = Math.max(safeStartIndex, safeEndIndex);
    const nextStartDate = dateOptions[left];
    const nextEndDate = dateOptions[right];
    setDraftStartIndex(left);
    setDraftEndIndex(right);
    setIsDateRangeDirty(false);
    if (nextStartDate === resolvedStartDate && nextEndDate === resolvedEndDate) return;
    startTransition(() => {
      setStartDate(nextStartDate);
      setEndDate(nextEndDate);
    });
  }

  function commitDateInputValue(kind: "start" | "end", rawValue: string) {
    if (!dateOptions.length || !rawValue) return;
    const normalizedDate = normalizeDateInputValue(rawValue);
    if (normalizedDate.length !== 8) return;

    if (kind === "start") {
      const nextStartIndex = findFirstDateIndexOnOrAfter(dateOptions, normalizedDate);
      commitDateRangeImmediately(nextStartIndex, draftEndIndex);
      return;
    }

    const nextEndIndex = findLastDateIndexOnOrBefore(dateOptions, normalizedDate);
    commitDateRangeImmediately(draftStartIndex, nextEndIndex);
  }

  function commitRangeFromRefs() {
    const startValue = Number.parseInt(startRangeRef.current?.value || "", 10);
    const endValue = Number.parseInt(endRangeRef.current?.value || "", 10);
    if (!Number.isFinite(startValue) || !Number.isFinite(endValue)) return;
    commitDateRangeImmediately(startValue, endValue);
  }

  function applyRangePreset(startIndex: number, endIndex: number) {
    commitDateRangeImmediately(startIndex, endIndex);
  }

  function updateMainWeight(key: keyof PublicUserScoreWeights, value: number) {
    setMainWeights((prev) => ({ ...prev, [key]: clampWeight(value) }));
  }

  function updateQualityWeight(key: keyof PublicQualityDetailWeights, value: number) {
    setQualityWeights((prev) => ({ ...prev, [key]: clampWeight(value) }));
  }

  function updateAnomalySettings(nextValue: Partial<PublicAnomalySimulationSettings>) {
    setAnomalySettings((previous) => normalizeAnomalySimulationSettings({ ...previous, ...nextValue }));
  }

  function resetWeights() {
    const appliedWeights: PublicUserScoreWeights = candidatePolicy
        ? {
            rs: candidatePolicy.selected_weights.rs,
            chart: candidatePolicy.selected_weights.pattern,
            quality: candidatePolicy.selected_weights.quality,
          }
      : parameterDefaults
      ? {
          rs: parameterDefaults.shortterm.score.outer.rs,
          chart: parameterDefaults.shortterm.score.outer.pattern,
          quality: parameterDefaults.shortterm.score.outer.quality,
        }
      : DEFAULT_MAIN_WEIGHTS;
    const appliedQualityWeights: PublicQualityDetailWeights = parameterDefaults
      ? {
          atr: parameterDefaults.shortterm.score.quality.component_weights.atr,
          gap20: parameterDefaults.shortterm.score.quality.component_weights.gap20,
          gap60: parameterDefaults.shortterm.score.quality.component_weights.gap60,
          vol_ratio: parameterDefaults.shortterm.score.quality.component_weights.volume,
        }
      : DEFAULT_QUALITY_WEIGHTS;
    setMainWeights(appliedWeights);
    setQualityWeights(appliedQualityWeights);
    setAnomalySettings({
      ...defaultAnomalySettings,
      panelOpen: anomalySettings.panelOpen,
    });
  }

  return (
    <div className="page-grid">
      <PageMeta
        title="종목검색 시뮬레이션 | K Stock"
        description="종가 추천 신호를 다음 거래일 시가에 반영했을 때의 최근 1개월 숏텀 성과를 비교합니다."
      />
      <div className="simulation-page simulation-v2-page">
        <header className="simulation-v2-header">
          <h1>종목검색 시뮬레이션</h1>
          {snapshotSummary ? (
            <p className="simulation-v2-title-meta workspace-context-stamp">
              {`${snapshotSummary} · ${industry === "all" ? "전체 산업군" : "선택 산업군"} · 상위 ${formatInteger(topN)}개 · ${formatNumber(minTotalScore, 0)}점 이상`}
            </p>
          ) : null}
          {candidatePolicy ? (
            <p className="simulation-v2-title-meta">
              {`${parameterProfileLabel}과 별도 · 3개월 연구 재생값 · 실매매 미적용 · RS ${Math.round(candidatePolicy.selected_weights.rs)} / 차트 ${Math.round(candidatePolicy.selected_weights.pattern)} / 품질 ${Math.round(candidatePolicy.selected_weights.quality)}`}
            </p>
          ) : parameterDefaults ? (
            <p className="simulation-v2-title-meta">
              {`${parameterProfileLabel} · RS ${Math.round(parameterDefaults.shortterm.score.outer.rs)} / 차트 ${Math.round(parameterDefaults.shortterm.score.outer.pattern)} / 품질 ${Math.round(parameterDefaults.shortterm.score.outer.quality)}`}
            </p>
          ) : null}
        </header>

        <section className="simulation-v2-workspace">
          <section className="simulation-v2-controls">
            <div className="simulation-v2-control-layout">
              <div className="simulation-v2-inline-fields">
                <label>
                  <span>산업군</span>
                  <select value={industry} disabled={controlsDisabled} onChange={(event) => setIndustry(event.target.value)}>
                    {industryOptions.map((option) => (
                      <option key={option.key} value={option.key}>
                        {option.label}
                      </option>
                    ))}
                  </select>
                </label>

                <label>
                  <span>TOP N</span>
                  <input
                    type="number"
                    min={safeTopNMin}
                    max={safeTopNMax}
                    disabled={controlsDisabled}
                    value={draftTopN}
                    onChange={(event) => setDraftTopN(event.target.value)}
                    onBlur={(event) => commitTopN(event.target.value)}
                    onKeyDown={(event) => {
                      if (event.key === "Enter") {
                        commitTopN((event.target as HTMLInputElement).value);
                      }
                    }}
                  />
                </label>

                <label>
                  <span>최소 점수</span>
                  <input
                    type="number"
                    min={safeMinTotalScoreMin}
                    max={safeMinTotalScoreMax}
                    step={1}
                    disabled={controlsDisabled}
                    value={draftMinTotalScore}
                    onChange={(event) => setDraftMinTotalScore(event.target.value)}
                    onBlur={(event) => commitMinTotalScore(event.target.value)}
                    onKeyDown={(event) => {
                      if (event.key === "Enter") {
                        commitMinTotalScore((event.target as HTMLInputElement).value);
                      }
                    }}
                  />
                </label>
              </div>

              <details
                className="scanner-user-score-panel simulation-v2-score-panel"
                open={isScorePanelOpen}
                aria-disabled={controlsDisabled}
                onToggle={(event) => setIsScorePanelOpen(event.currentTarget.open)}
              >
                <summary>
                  <div className="scanner-user-score-summary">
                    <span>점수 가중치</span>
                    <div className="simulation-v2-score-summary-meta">
                      {isScoreRecomputing ? <em>재계산 중</em> : null}
                      <strong>{scoreSummaryText}</strong>
                    </div>
                  </div>
                </summary>

                <div className="scanner-user-score-body simulation-v2-score-body">
                  <div className="simulation-v2-score-sliders">
                    <div className="simulation-v2-slider-group">
                      {([
                        ["rs", "RS", mainWeights.rs],
                        ["chart", "차트", mainWeights.chart],
                        ["quality", "품질", mainWeights.quality],
                      ] as Array<[keyof PublicUserScoreWeights, string, number]>).map(([key, label, value]) => (
                        <label key={key} className="scanner-slider-row">
                          <div>
                            <strong>{label}</strong>
                            <span>{`${Math.round(value)}%`}</span>
                          </div>
                          <input
                            type="range"
                            min="0"
                            max="100"
                            step="1"
                            disabled={controlsDisabled}
                            value={Math.round(value)}
                            onChange={(event) => updateMainWeight(key, Number(event.target.value || 0))}
                          />
                        </label>
                      ))}
                    </div>

                    <details className="scanner-quality-detail">
                      <summary>품질 세부 기준</summary>
                      <div className="simulation-v2-slider-group is-compact">
                        {([
                          ["atr", "변동성(ATR)", qualityWeights.atr],
                          ["gap20", "20일선 간격", qualityWeights.gap20],
                          ["gap60", "60일선 간격", qualityWeights.gap60],
                          ["vol_ratio", "거래량 비율", qualityWeights.vol_ratio],
                        ] as Array<[keyof PublicQualityDetailWeights, string, number]>).map(([key, label, value]) => (
                          <label key={key} className="scanner-slider-row">
                            <div>
                              <strong>{label}</strong>
                              <span>{`${Math.round(value)}%`}</span>
                            </div>
                            <input
                              type="range"
                              min="0"
                              max="100"
                              step="1"
                              disabled={controlsDisabled}
                              value={Math.round(value)}
                              onChange={(event) => updateQualityWeight(key, Number(event.target.value || 0))}
                            />
                          </label>
                        ))}
                      </div>
                    </details>

                    <section className="anomaly-simulation-settings" aria-labelledby="anomaly-simulation-settings-title">
                      <div className="anomaly-simulation-settings-heading">
                        <strong id="anomaly-simulation-settings-title">공매도·대차 산식 설정</strong>
                        <span>공매도 화면·종목검색과 공유</span>
                      </div>
                      <div className="anomaly-simulation-settings-grid">
                        <div className="anomaly-simulation-setting-group">
                          <span>공매도 기간 중요도</span>
                          {([
                            ["shortTodayWeight", "당일", anomalySettings.shortTodayWeight, 30, 70],
                            ["shortFiveDayWeight", "최근 5일", anomalySettings.shortFiveDayWeight, 20, Math.min(50, 90 - anomalySettings.shortTodayWeight)],
                          ] as Array<["shortTodayWeight" | "shortFiveDayWeight", string, number, number, number]>).map(
                            ([key, label, value, min, max]) => (
                              <label key={key} className="scanner-slider-row">
                                <div><strong>{label}</strong><span>{`${value}%`}</span></div>
                                <input
                                  type="range"
                                  min={min}
                                  max={max}
                                  step="10"
                                  disabled={controlsDisabled}
                                  value={value}
                                  aria-label={`${label} 공매도 비중`}
                                  onChange={(event) => updateAnomalySettings({ [key]: Number(event.target.value || 0) })}
                                />
                              </label>
                            ),
                          )}
                          <div className="anomaly-derived-row">
                            <strong>최근 20일</strong>
                            <span>{`${shortTwentyDayWeight}% · 자동`}</span>
                          </div>
                        </div>

                        <div className="anomaly-simulation-setting-group">
                          <span>통합 위험 산식</span>
                          <label className="anomaly-simulation-select-row">
                            <strong>공매도 / 대차</strong>
                            <select
                              disabled={controlsDisabled}
                              value={anomalySettings.shortFlowWeight}
                              aria-label="공매도 흐름 비중"
                              onChange={(event) => updateAnomalySettings({ shortFlowWeight: Number(event.target.value) })}
                            >
                              {[75, 80, 85, 90].map((value) => <option key={value} value={value}>{`${value} / ${100 - value}`}</option>)}
                            </select>
                          </label>
                          <label className="anomaly-simulation-select-row">
                            <strong>위험 구간</strong>
                            <select
                              disabled={controlsDisabled}
                              value={anomalySettings.riskRangeScale}
                              aria-label="공매도·대차 위험 구간 민감도"
                              onChange={(event) => updateAnomalySettings({ riskRangeScale: Number(event.target.value) as 0.8 | 1 | 1.2 })}
                            >
                              <option value={0.8}>민감 0.8배</option>
                              <option value={1}>기본 1.0배</option>
                              <option value={1.2}>완화 1.2배</option>
                            </select>
                          </label>
                        </div>

                        <div className="anomaly-simulation-setting-group">
                          <span>추천 영향</span>
                          <label className="scanner-slider-row">
                            <div>
                              <strong>최대 감점</strong>
                              <span>{`${formatNumber(anomalySettings.maxPenalty, 1)}점`}</span>
                            </div>
                            <input
                              type="range"
                              min="0"
                              max="10"
                              step="1"
                              disabled={controlsDisabled}
                              value={anomalySettings.maxPenalty}
                              onChange={(event) => updateAnomalySettings({ maxPenalty: Number(event.target.value || 0) })}
                            />
                          </label>
                        </div>
                      </div>
                      <p className="simulation-v2-score-note">
                        연구용 위험점수와 제한 감점만 바뀝니다. 순보유잔고·대차 단독 신호와 실매매·주문 설정에는 적용하지 않습니다.
                      </p>
                      {isStaticFallback ? (
                        <p className="simulation-v2-score-note is-warning">
                          현재 공개 스냅샷은 고정 결과만 제공합니다. 저장된 공매도·대차 후보값은 실제 API 시뮬레이션에서만 적용되며, 이 결과에는 적용되지 않습니다.
                        </p>
                      ) : null}
                      {data?.methodology.anomaly_history_mode !== "derived_unverified_scored" ? (
                        <p className="simulation-v2-score-note is-warning">
                          선택 기간의 과거 공매도·대차 이력이 아직 검증 가능한 형태로 등록되지 않아, 현재 결과에는 이 감점이 적용되지 않습니다.
                        </p>
                      ) : null}
                    </section>
                  </div>

                  <div className="scanner-user-score-actions">
                    <button type="button" className="scanner-user-score-reset" disabled={controlsDisabled} onClick={resetWeights}>
                      배포 기본값으로 초기화
                    </button>
                  </div>
                </div>
              </details>
            </div>
          </section>

          {isStaticFallback ? (
            <p className="simulation-v2-static-notice" role="status">
              현재 배포 스냅샷을 표시 중이라 산업군·기간·TOP N·점수 설정은 변경할 수 없습니다. 거래 정렬과 근거·종목 상세 확인은 사용할 수 있습니다.
            </p>
          ) : null}
          {summaryQuery.isFetching ? <div className="simulation-v2-fetching" aria-hidden="true" /> : null}

          {summaryQuery.isLoading && !data ? (
            <section className="simulation-v2-loading">
              <div />
              <div />
              <div />
            </section>
          ) : null}

          {summaryQuery.isError && !data ? (
            <EmptyState
              title="시뮬레이션 데이터를 불러오지 못했습니다."
              description="공개 API 또는 정적 데이터 상태를 확인한 뒤 다시 시도해 주세요."
            />
          ) : null}

          {data && activeModelSummary ? (
            <section className="simulation-v2-main">
              <div className="simulation-v2-board">
                <div className="simulation-v2-board-head">
                  <div className="simulation-v2-board-context">
                    <strong className="simulation-v2-model-label">추천 유지형</strong>
                  </div>

                  <div className="simulation-v2-chart-tools">
                    {activeRangeLabel ? <strong>{activeRangeLabel}</strong> : null}
                    {activeRangeDays ? <span>{`${formatInteger(activeRangeDays)} 거래일`}</span> : null}
                    <button
                      type="button"
                      className="simulation-v2-range-toggle"
                      aria-expanded={isRangePanelOpen}
                      aria-controls="simulation-range-panel"
                      aria-label={isRangePanelOpen ? "기간 닫기" : "기간 편집"}
                      disabled={controlsDisabled}
                      onClick={() => setIsRangePanelOpen((prev) => !prev)}
                    >
                      {isRangePanelOpen ? "기간 닫기" : "기간 편집"}
                    </button>
                  </div>
                </div>

                <InformationRail
                  className="simulation-v2-kpi-rail"
                  ariaLabel="시뮬레이션 성과"
                  items={[
                    {
                      key: "return",
                      label: "누적 수익",
                      value: signedPercent(activeModelSummary.cumulative_return_pct),
                      tone: activeModelSummary.cumulative_return_pct > 0 ? "positive" : activeModelSummary.cumulative_return_pct < 0 ? "negative" : undefined,
                    },
                    {
                      key: "drawdown",
                      label: "최대 낙폭",
                      value: signedPercent(activeModelSummary.max_drawdown_pct),
                      tone: activeModelSummary.max_drawdown_pct > 0 ? "positive" : activeModelSummary.max_drawdown_pct < 0 ? "negative" : undefined,
                    },
                    { key: "win-rate", label: "승률", value: formatPercent(activeModelSummary.win_rate_pct) },
                    {
                      key: "average-return",
                      label: "평균 거래 수익",
                      value: signedPercent(activeModelSummary.average_trade_return_pct),
                      tone: activeModelSummary.average_trade_return_pct > 0 ? "positive" : activeModelSummary.average_trade_return_pct < 0 ? "negative" : undefined,
                    },
                  ]}
                />
                <p className="simulation-v2-kpi-note">
                  누적 수익·최대 낙폭은 동시 보유 포트폴리오 기준 · 승률·평균 거래 수익은 종료 거래 단순 평균
                </p>
                {isRangePanelOpen ? (
                  <aside id="simulation-range-panel" className="simulation-v2-range-studio">
                    <div className="simulation-v2-range-summary">
                      {draftRangeLabel ? <strong>{draftRangeLabel}</strong> : null}
                      {draftRangeDays ? <span>{`${formatInteger(draftRangeDays)} 거래일`}</span> : null}
                    </div>
                    <div className="simulation-v2-range-controls">
                      <div className="simulation-v2-range-presets" role="list" aria-label="기간 빠른 선택">
                        {rangePresets.map((preset) => {
                          const isActive = draftStartIndex === preset.startIndex && draftEndIndex === preset.endIndex;
                          return (
                            <button
                              key={preset.key}
                              type="button"
                              disabled={controlsDisabled}
                              className={isActive ? "is-active" : ""}
                              onClick={() => applyRangePreset(preset.startIndex, preset.endIndex)}
                            >
                              {preset.label}
                            </button>
                          );
                        })}
                      </div>
                      <div className="simulation-v2-control-dates">
                        <input
                          type="date"
                          value={formatDateInputValue(dateOptions[draftStartIndex])}
                          min={formatDateInputValue(dateOptions[0])}
                          max={formatDateInputValue(dateOptions[draftEndIndex])}
                          aria-label="시작일"
                          disabled={controlsDisabled}
                          onChange={(event) => commitDateInputValue("start", event.target.value)}
                        />
                        <span aria-hidden="true">-</span>
                        <input
                          type="date"
                          value={formatDateInputValue(dateOptions[draftEndIndex])}
                          min={formatDateInputValue(dateOptions[draftStartIndex])}
                          max={formatDateInputValue(dateOptions[Math.max(dateOptions.length - 1, 0)])}
                          aria-label="종료일"
                          disabled={controlsDisabled}
                          onChange={(event) => commitDateInputValue("end", event.target.value)}
                        />
                      </div>
                    </div>

                    <div
                      className="simulation-v2-range-shell"
                      role="group"
                      aria-label="백테스트 구간 선택"
                      onMouseUp={commitRangeFromRefs}
                      onTouchEnd={commitRangeFromRefs}
                    >
                      <div className="simulation-v2-range-track" aria-hidden="true">
                        <span
                          className="simulation-v2-range-fill"
                          style={{
                            left: `${dateOptions.length > 1 ? (Math.min(draftStartIndex, draftEndIndex) / (dateOptions.length - 1)) * 100 : 0}%`,
                            right: `${dateOptions.length > 1 ? 100 - (Math.max(draftStartIndex, draftEndIndex) / (dateOptions.length - 1)) * 100 : 0}%`,
                          }}
                        />
                      </div>
                      <input
                        ref={startRangeRef}
                        className="simulation-v2-range-input is-start"
                        type="range"
                        min={0}
                        max={Math.max(dateOptions.length - 1, 0)}
                        step={1}
                        value={draftStartIndex}
                        aria-label="시작일 선택"
                        disabled={controlsDisabled}
                        onChange={(event) => syncDraftDateRange(Number.parseInt(event.target.value, 10), draftEndIndex)}
                        onMouseUp={(event) => commitDateRangeImmediately(Number.parseInt(event.currentTarget.value, 10), draftEndIndex)}
                        onTouchEnd={(event) => commitDateRangeImmediately(Number.parseInt(event.currentTarget.value, 10), draftEndIndex)}
                        onBlur={(event) => commitDateRangeImmediately(Number.parseInt(event.currentTarget.value, 10), draftEndIndex)}
                      />
                      <input
                        ref={endRangeRef}
                        className="simulation-v2-range-input is-end"
                        type="range"
                        min={0}
                        max={Math.max(dateOptions.length - 1, 0)}
                        step={1}
                        value={draftEndIndex}
                        aria-label="종료일 선택"
                        disabled={controlsDisabled}
                        onChange={(event) => syncDraftDateRange(draftStartIndex, Number.parseInt(event.target.value, 10))}
                        onMouseUp={(event) => commitDateRangeImmediately(draftStartIndex, Number.parseInt(event.currentTarget.value, 10))}
                        onTouchEnd={(event) => commitDateRangeImmediately(draftStartIndex, Number.parseInt(event.currentTarget.value, 10))}
                        onBlur={(event) => commitDateRangeImmediately(draftStartIndex, Number.parseInt(event.currentTarget.value, 10))}
                      />
                      <div className="simulation-v2-range-labels" aria-hidden="true">
                        <span>{formatDateLabel(dateOptions[0])}</span>
                        <span>{formatDateLabel(dateOptions[Math.max(dateOptions.length - 1, 0)])}</span>
                      </div>
                    </div>
                  </aside>
                ) : null}

                <div className="simulation-v2-chart-shell">
                  <div className="simulation-v2-chart-frame">
                    <EquityCurve
                      points={activeModelSummary.equity_curve as PublicSimulationEquityPoint[]}
                      startDate={resolvedStartDate}
                      endDate={resolvedEndDate}
                    />
                  </div>
                </div>
              </div>
            </section>
          ) : null}
        </section>

        {data && activeModelSummary ? (
          <>
            <section className="simulation-v2-table-section">
              <div className="simulation-v2-section-head">
                <div>
                  <h2>거래 내역</h2>
                </div>
              </div>
              <TradeTable rows={selectedRows as PublicSimulationTradeRow[]} />
            </section>

            <section className="simulation-v2-method">
              <p>
                {data?.methodology.anomaly_history_mode === "derived_unverified_scored"
                  ? "종가 신호 다음 거래일 시가 진입·청산 · 공매도·대차 재구성 이력 반영 · 수수료·슬리피지 미반영"
                  : "종가 신호 다음 거래일 시가 진입·청산 · 수수료·슬리피지 및 공매도·대차 과거치 미반영"}
              </p>
            </section>
          </>
        ) : null}
      </div>
    </div>
  );
}
