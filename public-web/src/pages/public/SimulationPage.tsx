import {
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { EmptyState } from "@shared/components/EmptyState";
import { PublicInfoHint } from "@shared/components/PublicInfoHint";
import type { PublicQualityDetailWeights, PublicUserScorePreset, PublicUserScoreWeights } from "@shared/types/publicSignals";
import type { PublicParameterDefaults } from "@shared/types/publicParameters";
import type {
  PublicSimulationEquityPoint,
  PublicSimulationOption,
  PublicSimulationTradeRow,
} from "@shared/types/publicSimulation";
import { formatInteger, formatNumber } from "@shared/utils/formatters";
import {
  DEFAULT_ANOMALY_SIMULATION_SETTINGS,
  anomalySimulationRiskWeights,
  anomalySimulationScoreParameters,
  anomalySettingsFromScoreParameters,
  anomalySettingsProfileFingerprint,
  readAnomalySimulationSettings,
  type PublicAnomalySimulationSettings,
  writeAnomalySimulationSettings,
} from "@shared/utils/anomalySimulationSettings";
import { PUBLIC_PARAMETER_SETTINGS_EVENT } from "@shared/utils/publicParameterSettings";
import {
  DEFAULT_RS_SCORE_SETTINGS,
  normalizeRsScoreSettings,
  readSharedRsScoreSettings,
  RS_SCORE_STORAGE_KEY,
  type PublicRsScoreSettings,
} from "@shared/utils/rsScoreSettings";
import { readSharedUserScoreState } from "@shared/utils/userScore";
import { PageMeta } from "../../app/PageMeta";
import { PUBLIC_API_IS_STATIC_ONLY } from "../../api/client";
import { fetchShorttermSimulationSummary } from "../../api/simulationApi";
import { loadStaticParameterDefaults } from "../../api/staticFallback";
import { fetchStaticShorttermSimulationBase } from "../../api/staticSimulationBase";
import { summarizeStaticShorttermSimulation } from "../../simulation/shorttermSimulationWorkerClient";

const DEFAULT_WINDOW = "1y";
const DEFAULT_INDUSTRY = "all";
const DEFAULT_TOP_N = 5;
const DEFAULT_MIN_TOTAL_SCORE = 55;
const DEFAULT_MAIN_WEIGHTS: PublicUserScoreWeights = { rs: 50, chart: 35, quality: 15 };
const DEFAULT_QUALITY_WEIGHTS: PublicQualityDetailWeights = { atr: 25, gap20: 25, gap60: 25, vol_ratio: 25 };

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
    signal_clear: "조건 해제",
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

function normalizeDateInputValue(value: string) {
  return value.split("-").join("");
}

function findLastDateIndexOnOrBefore(dateOptions: string[], targetDate: string) {
  for (let index = dateOptions.length - 1; index >= 0; index -= 1) {
    if (dateOptions[index] <= targetDate) return index;
  }
  return 0;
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

function SymbolSelector({
  options,
  selectedCodes,
  disabled,
  onChange,
}: {
  options: PublicSimulationOption[];
  selectedCodes: string[];
  disabled: boolean;
  onChange: (codes: string[]) => void;
}) {
  const [search, setSearch] = useState("");
  const selectedSet = useMemo(() => new Set(selectedCodes), [selectedCodes]);
  const nameByCode = useMemo(
    () => new Map(options.map((option) => [option.key, option.label])),
    [options],
  );
  const filteredOptions = useMemo(() => {
    const needle = search.trim().toLocaleLowerCase("ko");
    const matches = needle
      ? options.filter((option) =>
          option.key.includes(needle) || option.label.toLocaleLowerCase("ko").includes(needle),
        )
      : options;
    return matches.slice(0, 80);
  }, [options, search]);
  const summary = selectedCodes.length === 0
    ? "전체 종목"
    : selectedCodes.length === 1
      ? `${nameByCode.get(selectedCodes[0]) || selectedCodes[0]} ${selectedCodes[0]}`
      : `${nameByCode.get(selectedCodes[0]) || selectedCodes[0]} 외 ${formatInteger(selectedCodes.length - 1)}종목`;

  function toggleCode(code: string) {
    const next = new Set(selectedCodes);
    if (next.has(code)) next.delete(code);
    else next.add(code);
    onChange([...next].sort());
  }

  return (
    <div className="simulation-v2-symbol-filter">
      <span>종목</span>
      <details
        onToggle={(event) => {
          if (disabled && event.currentTarget.open) event.currentTarget.open = false;
        }}
      >
        <summary aria-disabled={disabled || undefined}>{summary}</summary>
        <div className="simulation-v2-symbol-menu">
          <label className="simulation-v2-symbol-search">
            <span className="sr-only">종목명 또는 코드 검색</span>
            <input
              type="search"
              value={search}
              placeholder="종목명 또는 코드 검색"
              onChange={(event) => setSearch(event.target.value)}
            />
          </label>
          <div className="simulation-v2-symbol-menu-head">
            <span>{selectedCodes.length ? `${formatInteger(selectedCodes.length)}종목 선택` : "전체 종목 적용"}</span>
            <button type="button" onClick={() => onChange([])}>전체 종목</button>
          </div>
          <div className="simulation-v2-symbol-options" role="group" aria-label="시뮬레이션 종목 선택">
            {filteredOptions.map((option) => (
              <label key={option.key}>
                <input
                  type="checkbox"
                  checked={selectedSet.has(option.key)}
                  onChange={() => toggleCode(option.key)}
                />
                <span>{option.label}</span>
                <small>{option.key}</small>
              </label>
            ))}
          </div>
          {filteredOptions.length === 0 ? <p>검색 결과가 없습니다.</p> : null}
          {!search.trim() && options.length > filteredOptions.length ? (
            <p>종목명이나 코드를 입력하면 전체 종목에서 찾습니다.</p>
          ) : null}
        </div>
      </details>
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
  const replayBaseQuery = useQuery({
    queryKey: ["public", "simulation", "replay-base"],
    queryFn: fetchStaticShorttermSimulationBase,
    staleTime: Infinity,
    retry: false,
  });
  const parameterDefaults = parameterDefaultsQuery.data ?? null;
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
  const policyAppliedRef = useRef(false);
  const [window] = useState(DEFAULT_WINDOW);
  const [industry, setIndustry] = useState(DEFAULT_INDUSTRY);
  const [draftIndustry, setDraftIndustry] = useState(DEFAULT_INDUSTRY);
  const [selectedSymbolCodes, setSelectedSymbolCodes] = useState<string[]>([]);
  const [draftSymbolCodes, setDraftSymbolCodes] = useState<string[]>([]);
  const [minTotalScore, setMinTotalScore] = useState(DEFAULT_MIN_TOTAL_SCORE);
  const [startDate, setStartDate] = useState<string | undefined>(undefined);
  const [endDate, setEndDate] = useState<string | undefined>(undefined);
  const [draftStartDate, setDraftStartDate] = useState<string | undefined>(undefined);
  const [draftEndDate, setDraftEndDate] = useState<string | undefined>(undefined);
  const [mainWeights, setMainWeights] = useState<PublicUserScoreWeights>(DEFAULT_MAIN_WEIGHTS);
  const [qualityWeights, setQualityWeights] = useState<PublicQualityDetailWeights>(DEFAULT_QUALITY_WEIGHTS);
  const [anomalySettings, setAnomalySettings] = useState<PublicAnomalySimulationSettings>(
    () => readAnomalySimulationSettings(),
  );
  const [committedMainWeights, setCommittedMainWeights] = useState<PublicUserScoreWeights>(DEFAULT_MAIN_WEIGHTS);
  const [committedQualityWeights, setCommittedQualityWeights] = useState<PublicQualityDetailWeights>(DEFAULT_QUALITY_WEIGHTS);
  const [committedRsSettings, setCommittedRsSettings] = useState<PublicRsScoreSettings>(
    () => readSharedRsScoreSettings(),
  );
  const [committedAnomalySettings, setCommittedAnomalySettings] = useState<PublicAnomalySimulationSettings>(
    () => readAnomalySimulationSettings(),
  );
  const [scoreRevision, setScoreRevision] = useState(0);

  useEffect(() => {
    const syncSharedParameterSettings = () => {
      const sharedUserScore = readSharedUserScoreState();
      const sharedRsSettings = readSharedRsScoreSettings();
      const sharedAnomalySettings = readAnomalySimulationSettings();
      setMainWeights(sharedUserScore.mainWeights);
      setCommittedMainWeights(sharedUserScore.mainWeights);
      setQualityWeights(sharedUserScore.qualityWeights);
      setCommittedQualityWeights(sharedUserScore.qualityWeights);
      setCommittedRsSettings(sharedRsSettings);
      setAnomalySettings(sharedAnomalySettings);
      setCommittedAnomalySettings(sharedAnomalySettings);
      setScoreRevision((previous) => previous + 1);
    };
    globalThis.window.addEventListener(PUBLIC_PARAMETER_SETTINGS_EVENT, syncSharedParameterSettings);
    globalThis.window.addEventListener("storage", syncSharedParameterSettings);
    return () => {
      globalThis.window.removeEventListener(PUBLIC_PARAMETER_SETTINGS_EVENT, syncSharedParameterSettings);
      globalThis.window.removeEventListener("storage", syncSharedParameterSettings);
    };
  }, []);

  useEffect(() => {
    if (
      policyAppliedRef.current
      || parameterDefaultsQuery.isPending
    ) return;

    const sharedUserScore = readSharedUserScoreState();
    const sharedRsSettings = readSharedRsScoreSettings();
    const hasStoredRsSettings = globalThis.window.localStorage.getItem(RS_SCORE_STORAGE_KEY) !== null;
    const appliedWeights: PublicUserScoreWeights = sharedUserScore.customActive
      ? sharedUserScore.mainWeights
      : parameterDefaults
      ? {
          rs: parameterDefaults.shortterm.score.outer.rs,
          chart: parameterDefaults.shortterm.score.outer.pattern,
          quality: parameterDefaults.shortterm.score.outer.quality,
        }
      : DEFAULT_MAIN_WEIGHTS;
    const appliedQualityWeights: PublicQualityDetailWeights = sharedUserScore.customActive
      ? sharedUserScore.qualityWeights
      : parameterDefaults
      ? {
          atr: parameterDefaults.shortterm.score.quality.component_weights.atr,
          gap20: parameterDefaults.shortterm.score.quality.component_weights.gap20,
          gap60: parameterDefaults.shortterm.score.quality.component_weights.gap60,
          vol_ratio: parameterDefaults.shortterm.score.quality.component_weights.volume,
        }
      : DEFAULT_QUALITY_WEIGHTS;
    const appliedRsSettings = hasStoredRsSettings
      ? sharedRsSettings
      : normalizeRsScoreSettings({
          panelOpen: false,
          gapWeight: parameterDefaults?.shortterm.score.rs?.gap_weight
            ?? DEFAULT_RS_SCORE_SETTINGS.gapWeight,
          similarityWeight: parameterDefaults?.shortterm.score.rs?.similarity_weight
            ?? DEFAULT_RS_SCORE_SETTINGS.similarityWeight,
        });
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
    setCommittedRsSettings(appliedRsSettings);
    setAnomalySettings(appliedAnomalySettings);
    setCommittedAnomalySettings(appliedAnomalySettings);
    setMinTotalScore(appliedMinimumScore);
    setScoreRevision((previous) => previous + 1);
  }, [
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
  const activeScorePreset: PublicUserScorePreset = isDefaultScoreConfig(
    committedMainWeights,
    committedQualityWeights,
  ) ? "default" : "custom";
  const replayBase = replayBaseQuery.data ?? null;
  const simulationAnomalySettings = PUBLIC_API_IS_STATIC_ONLY && replayBase === null
    ? defaultAnomalySettings
    : committedAnomalySettings;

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
      symbol_codes: selectedSymbolCodes.length ? selectedSymbolCodes : undefined,
      top_n: DEFAULT_TOP_N,
      min_total_score: minTotalScore,
      start_date: startDate,
      end_date: endDate,
      score_preset: activeScorePreset,
      score_weights: activeScorePreset === "custom" ? committedMainWeights : undefined,
      quality_weights: activeScorePreset === "custom" ? committedQualityWeights : undefined,
      rs_score_parameters: {
        gap_weight: committedRsSettings.gapWeight,
        similarity_weight: committedRsSettings.similarityWeight,
        score_max: 100,
      },
      anomaly_risk_weights: anomalySimulationRiskWeights(simulationAnomalySettings),
      anomaly_score_parameters: anomalySimulationScoreParameters(simulationAnomalySettings),
    }),
    [activeScorePreset, committedMainWeights, committedQualityWeights, committedRsSettings, endDate, industry, minTotalScore, selectedSymbolCodes, simulationAnomalySettings, startDate, window],
  );

  const staticReplayQuery = useQuery({
    queryKey: [
      "public", "simulation", "static-replay", replayBase?.base_id || "missing",
      window, industry, DEFAULT_TOP_N, minTotalScore, selectedSymbolCodes.join(","), startDate || "auto", endDate || "auto",
      scoreRevision, activeScorePreset, JSON.stringify(committedMainWeights),
      JSON.stringify(committedQualityWeights), JSON.stringify(committedRsSettings),
      JSON.stringify(committedAnomalySettings),
    ],
    queryFn: () => summarizeStaticShorttermSimulation(replayBase!, simulationQuery),
    enabled:
      replayBase !== null
      && scoreRevision > 0
      && !parameterDefaultsQuery.isPending,
    placeholderData: (previousData) => previousData,
  });

  const summaryQuery = useQuery({
    queryKey: [
      "public",
      "simulation",
      "shortterm",
      window,
      industry,
      DEFAULT_TOP_N,
      minTotalScore,
      selectedSymbolCodes.join(","),
      startDate || "auto",
      endDate || "auto",
      scoreRevision,
      activeScorePreset,
      JSON.stringify(committedMainWeights),
      JSON.stringify(committedQualityWeights),
      JSON.stringify(committedRsSettings),
      JSON.stringify(committedAnomalySettings),
    ],
    queryFn: () => fetchShorttermSimulationSummary(simulationQuery),
    enabled:
      !replayBaseQuery.isPending
      && (replayBase === null || staticReplayQuery.isError)
      && selectedSymbolCodes.length === 0
      && scoreRevision > 0
      && !parameterDefaultsQuery.isPending,
    placeholderData: (previousData) => previousData,
  });

  const data = staticReplayQuery.data ?? summaryQuery.data;
  const replayUnavailable = replayBase === null || staticReplayQuery.isError;
  const isStaticFallback = PUBLIC_API_IS_STATIC_ONLY && replayUnavailable && data !== undefined;
  const controlsDisabled = (
    (PUBLIC_API_IS_STATIC_ONLY && replayUnavailable)
    || (replayBase !== null && !staticReplayQuery.data)
  );
  const industryOptions = data?.filters.industry_options ?? [{ key: "all", label: "전체 산업군" }];
  const symbolOptions = data?.filters.symbol_options ?? [];
  const dateOptions = data?.filters.date_options ?? [];
  const resolvedStartDate = data?.filters.start_date ?? startDate ?? "";
  const resolvedEndDate = data?.filters.end_date ?? endDate ?? "";
  const activeModelSummary = data?.models.recommendation_lifecycle ?? null;
  const anomalyInfoDetail = isStaticFallback
    ? "공매도·대차는 이 배포본의 결과에 재계산되지 않습니다. 종목 화면에서 원자료와 적용 감점을 확인할 수 있습니다."
    : data?.methodology.anomaly_history_mode === "derived_unverified_scored"
      ? "당일·최근 5거래일·최근 20거래일 공매도 흐름과 대차잔고 변화를 참고한 연구용 방어적 감점입니다. 실매매·주문에는 적용하지 않습니다."
      : "공매도·대차 과거 이력 없음 · 감점 미적용. 종목 정보에서 원자료 상태를 확인할 수 있습니다.";

  useEffect(() => {
    if (!isStaticFallback) return;
    const fallbackMainWeights: PublicUserScoreWeights = parameterDefaults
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
    setDraftIndustry(DEFAULT_INDUSTRY);
    setSelectedSymbolCodes([]);
    setDraftSymbolCodes([]);
    setMinTotalScore(fallbackMinimumScore);
    setStartDate(undefined);
    setEndDate(undefined);
    setDraftStartDate(undefined);
    setDraftEndDate(undefined);
    setMainWeights(fallbackMainWeights);
    setQualityWeights(fallbackQualityWeights);
    setCommittedMainWeights(fallbackMainWeights);
    setCommittedQualityWeights(fallbackQualityWeights);
  }, [isStaticFallback, parameterDefaults]);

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
      `시뮬레이션 대상 ${formatInteger(data.coverage.simulated_symbols)}종목`,
      `완료 거래 ${formatInteger(activeModelSummary.trade_count)}건`,
    ];
    return parts.join(" · ");
  }, [activeModelSummary, data]);

  const lastDateIndex = Math.max(dateOptions.length - 1, 0);
  const draftResolvedStartDate = draftStartDate ?? resolvedStartDate;
  const draftResolvedEndDate = draftEndDate ?? resolvedEndDate;
  const draftStartIndex = Math.max(dateOptions.findIndex((value) => value === draftResolvedStartDate), 0);
  const draftEndOptionIndex = dateOptions.findIndex((value) => value === draftResolvedEndDate);
  const draftEndIndex = draftEndOptionIndex >= 0 ? draftEndOptionIndex : lastDateIndex;
  const selectedSymbolSignature = selectedSymbolCodes.join(",");
  const draftSymbolSignature = draftSymbolCodes.join(",");
  const filtersDirty = (
    draftIndustry !== industry
    || draftSymbolSignature !== selectedSymbolSignature
    || draftResolvedStartDate !== (startDate ?? resolvedStartDate)
    || draftResolvedEndDate !== (endDate ?? resolvedEndDate)
  );
  const filtersBusy = staticReplayQuery.isFetching || summaryQuery.isFetching;

  useEffect(() => {
    if (!dateOptions.length) return;
    setDraftStartDate((current) => current && dateOptions.includes(current) ? current : resolvedStartDate);
    setDraftEndDate((current) => current && dateOptions.includes(current) ? current : resolvedEndDate);
  }, [dateOptions, resolvedEndDate, resolvedStartDate]);

  function commitStartDateInputValue(rawValue: string) {
    if (!dateOptions.length || !rawValue) return;
    const normalizedDate = normalizeDateInputValue(rawValue);
    if (normalizedDate.length !== 8) return;
    const nextStartIndex = Math.min(
      findLastDateIndexOnOrBefore(dateOptions, normalizedDate),
      Math.max(draftEndIndex - 1, 0),
    );
    setDraftStartDate(dateOptions[nextStartIndex]);
  }

  function commitEndDateInputValue(rawValue: string) {
    if (!dateOptions.length || !rawValue) return;
    const normalizedDate = normalizeDateInputValue(rawValue);
    if (normalizedDate.length !== 8) return;
    const nextEndIndex = Math.max(
      findLastDateIndexOnOrBefore(dateOptions, normalizedDate),
      Math.min(draftStartIndex + 1, lastDateIndex),
    );
    setDraftEndDate(dateOptions[nextEndIndex]);
  }

  function applySimulationFilters() {
    if (!filtersDirty || controlsDisabled || filtersBusy) return;
    setIndustry(draftIndustry);
    setSelectedSymbolCodes(draftSymbolCodes);
    setStartDate(draftResolvedStartDate);
    setEndDate(draftResolvedEndDate);
  }

  return (
    <div className="page-grid">
      <PageMeta
        title="종목검색 시뮬레이션 | K Stock"
        description="종가 선별 조건을 다음 거래일 시가에 적용한 과거 재생 결과를 비교합니다."
      />
      <div className="simulation-page simulation-v2-page">
        <header className="simulation-v2-header">
          <h1>시뮬레이션</h1>
          {snapshotSummary ? (
            <p className="simulation-v2-title-meta workspace-context-stamp">
              {`${snapshotSummary} · ${selectedSymbolCodes.length ? `선택 ${formatInteger(selectedSymbolCodes.length)}종목` : industry === "all" ? "전체 산업군" : "선택 산업군"}`}
            </p>
          ) : null}
          <p className="simulation-v2-title-meta simulation-v2-boundary">
            <strong>과거 재생 · 현재 종목군 기준 · 비용 미반영</strong>
            <span className="simulation-v2-boundary-detail">종가 선별 조건을 다음 거래일 시가에 적용한 기록입니다.</span>
            <PublicInfoHint
              label="공매도·대차 감점"
              detail={anomalyInfoDetail}
            >
              <span>연구용 · 실매매 미적용</span>
            </PublicInfoHint>
          </p>
        </header>

        <section className="simulation-v2-workspace">
          <section className="simulation-v2-controls">
            <div className="simulation-v2-control-layout">
              <div className="simulation-v2-inline-fields">
                <SymbolSelector
                  options={symbolOptions}
                  selectedCodes={draftSymbolCodes}
                  disabled={controlsDisabled || symbolOptions.length === 0}
                  onChange={setDraftSymbolCodes}
                />

                <fieldset className="simulation-v2-date-range">
                  <legend>기간</legend>
                  <div>
                    <input
                      type="date"
                      aria-label="기간 시작일"
                      value={formatDateInputValue(draftResolvedStartDate)}
                      min={formatDateInputValue(dateOptions[0])}
                      max={formatDateInputValue(dateOptions[Math.max(draftEndIndex - 1, 0)])}
                      disabled={controlsDisabled}
                      onChange={(event) => commitStartDateInputValue(event.target.value)}
                      onBlur={(event) => commitStartDateInputValue(event.target.value)}
                    />
                    <span aria-hidden="true">~</span>
                    <input
                      type="date"
                      aria-label="기간 종료일"
                      value={formatDateInputValue(draftResolvedEndDate)}
                      min={formatDateInputValue(dateOptions[Math.min(draftStartIndex + 1, lastDateIndex)])}
                      max={formatDateInputValue(dateOptions[lastDateIndex])}
                      disabled={controlsDisabled}
                      onChange={(event) => commitEndDateInputValue(event.target.value)}
                      onBlur={(event) => commitEndDateInputValue(event.target.value)}
                    />
                  </div>
                </fieldset>

                <label>
                  <span>산업군</span>
                  <select value={draftIndustry} disabled={controlsDisabled} onChange={(event) => setDraftIndustry(event.target.value)}>
                    {industryOptions.map((option) => (
                      <option key={option.key} value={option.key}>
                        {option.label}
                      </option>
                    ))}
                  </select>
                </label>

                <button
                  className="simulation-v2-run-button"
                  type="button"
                  disabled={controlsDisabled || filtersBusy || !filtersDirty}
                  aria-busy={filtersBusy || undefined}
                  onClick={applySimulationFilters}
                >
                  실행
                </button>
              </div>
            </div>
          </section>

          {isStaticFallback ? (
            <p className="simulation-v2-static-notice" role="status">
              현재 배포본은 저장된 결과만 표시합니다. 새 검증 번들이 배포되면 종목·산업군·기간·점수 설정을 다시 계산할 수 있습니다.
            </p>
          ) : null}
          {staticReplayQuery.isFetching || summaryQuery.isFetching ? <div className="simulation-v2-fetching" aria-hidden="true" /> : null}

          {(replayBaseQuery.isLoading || staticReplayQuery.isLoading || summaryQuery.isLoading) && !data ? (
            <section className="simulation-v2-loading">
              <div />
              <div />
              <div />
            </section>
          ) : null}

          {(replayBaseQuery.isError || staticReplayQuery.isError || summaryQuery.isError) && !data ? (
            <EmptyState
              title="시뮬레이션 데이터를 불러오지 못했습니다."
              description="공개 API 또는 정적 데이터 상태를 확인한 뒤 다시 시도해 주세요."
            />
          ) : null}

          {data && activeModelSummary ? (
            <section className="simulation-v2-main">
              <div className="simulation-v2-board">
                <section className="simulation-v2-performance-summary" aria-label="시뮬레이션 성과">
                  <dl className="simulation-v2-performance-grid">
                    <div>
                      <dt>
                        <PublicInfoHint
                          label="성과 산정 기준"
                          detail="누적 수익과 최대 낙폭은 동시 보유 포트폴리오 기준이며, 승률과 평균 거래 손익은 종료 거래 단순 평균입니다."
                        >
                          <span className="simulation-v2-performance-basis">누적 수익</span>
                        </PublicInfoHint>
                      </dt>
                      <dd className={metricTone(activeModelSummary.cumulative_return_pct)}>
                        {signedPercent(activeModelSummary.cumulative_return_pct)}
                      </dd>
                    </div>
                    <div>
                      <dt>최대 낙폭</dt>
                      <dd className={metricTone(activeModelSummary.max_drawdown_pct)}>
                        {signedPercent(activeModelSummary.max_drawdown_pct)}
                      </dd>
                    </div>
                    <div>
                      <dt>승률</dt>
                      <dd>{formatPercent(activeModelSummary.win_rate_pct)}</dd>
                    </div>
                    <div>
                      <dt>평균 거래 손익</dt>
                      <dd className={metricTone(activeModelSummary.average_trade_return_pct)}>
                        {signedPercent(activeModelSummary.average_trade_return_pct)}
                      </dd>
                    </div>
                  </dl>
                </section>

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
                  ? "종가 선별 조건 다음 거래일 시가 진입·청산 · 공매도·대차 검증되지 않은 재구성값 · 수수료·슬리피지 미반영"
                  : "종가 선별 조건 다음 거래일 시가 진입·청산 · 공매도·대차 과거 이력 없음 · 감점 미적용 · 수수료·슬리피지 미반영"}
              </p>
            </section>
          </>
        ) : null}
      </div>
    </div>
  );
}
