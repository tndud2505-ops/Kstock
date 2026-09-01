import { startTransition, useEffect, useMemo, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { EmptyState } from "@shared/components/EmptyState";
import { InformationRail } from "@shared/components/InformationRail";
import { PageGuidePanel } from "@shared/components/PageGuidePanel";
import { ResizableTable } from "@shared/components/ResizableTable";
import type { PublicQualityDetailWeights, PublicUserScorePreset, PublicUserScoreWeights } from "@shared/types/publicSignals";
import type {
  PublicSimulationEquityPoint,
  PublicSimulationModelSummary,
  PublicSimulationTradeRow,
} from "@shared/types/publicSimulation";
import { formatInteger, formatNumber } from "@shared/utils/formatters";
import { Link } from "react-router-dom";
import { fetchShorttermSimulationSummary } from "../../api/simulationApi";
import { Panel } from "../../components/common/Panel";

const DEFAULT_WINDOW = "1m";
const DEFAULT_INDUSTRY = "all";
const DEFAULT_TOP_N = 5;
const DEFAULT_MIN_TOTAL_SCORE = 55;
const DEFAULT_MAIN_WEIGHTS: PublicUserScoreWeights = { rs: 50, chart: 35, quality: 15 };
const DEFAULT_QUALITY_WEIGHTS: PublicQualityDetailWeights = { atr: 25, gap20: 25, gap60: 25, vol_ratio: 25 };
const DIRECT_SCORE_PRESET: PublicUserScorePreset = "custom";

type SimulationModelKey = "recommendation_lifecycle" | "recommendation_plan_guard";

const MODEL_LABELS: Record<SimulationModelKey, string> = {
  recommendation_lifecycle: "추천 유지형",
  recommendation_plan_guard: "추천+목표가/손절",
};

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
  if (value === null || value === undefined || Number.isNaN(value)) return "--";
  const prefix = value > 0 ? "+" : "";
  return `${prefix}${formatNumber(value, 2)}%`;
}

function metricTone(value: number | null | undefined) {
  if (value === null || value === undefined || Number.isNaN(value) || value === 0) return "";
  return value > 0 ? "is-positive" : "is-negative";
}

function formatDateLabel(value: string | null | undefined, withDots = true) {
  if (!value || value.length !== 8) return "--";
  if (!withDots) return `${value.slice(4, 6)}/${value.slice(6, 8)}`;
  return `${value.slice(0, 4)}.${value.slice(4, 6)}.${value.slice(6, 8)}`;
}

function formatDateInputValue(value: string | null | undefined) {
  if (!value || value.length !== 8) return "";
  return `${value.slice(0, 4)}-${value.slice(4, 6)}-${value.slice(6, 8)}`;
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
        <span>선택한 조건에서 종료된 거래가 아직 없습니다.</span>
      </div>
    );
  }

  const width = 760;
  const height = 220;
  const padding = 18;
  const { line, zeroY } = buildEquityPath(points, width, height, padding);
  const endPoint = points[points.length - 1];

  return (
    <div className="simulation-v2-chart">
      <svg viewBox={`0 0 ${width} ${height}`} role="img" aria-label="누적 수익 곡선">
        <line className="simulation-v2-chart-zero" x1="0" y1={zeroY} x2={width} y2={zeroY} />
        <polyline className="simulation-v2-chart-line" points={line} />
      </svg>
      <div className="simulation-v2-chart-axis" aria-hidden="true">
        <span>{formatDateLabel(startDate || points[0]?.date)}</span>
        <span>{formatDateLabel(endDate || endPoint.date)}</span>
      </div>
      <div className="simulation-v2-chart-meta">
        <span>{`마지막 거래일 ${formatDateLabel(endPoint.date)}`}</span>
        <strong className={metricTone(endPoint.cumulative_return_pct)}>{signedPercent(endPoint.cumulative_return_pct)}</strong>
      </div>
    </div>
  );
}

function TradeTable({ rows }: { rows: PublicSimulationTradeRow[] }) {
  if (!rows.length) {
    return (
      <div className="simulation-v2-empty compact">
        <strong>거래 없음</strong>
        <span>선택한 조건에서 성립한 거래가 없습니다.</span>
      </div>
    );
  }

  return (
    <div className="simulation-v2-table-wrap">
      <ResizableTable className="simulation-v2-table">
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
          {rows.map((row) => (
            <tr key={`${row.model}:${row.code}:${row.entry_date}:${row.exit_date}`}>
              <td className="col-symbol">
                <strong>{row.name}</strong>
                <span>{row.code}</span>
              </td>
              <td className="col-setup">{setupLabel(row.setup)}</td>
              <td className="col-signal">{formatDateLabel(row.signal_date)}</td>
              <td className="col-entry">{`${formatDateLabel(row.entry_date)} · ${formatNumber(row.entry_price, 2)}`}</td>
              <td className="col-exit">{`${formatDateLabel(row.exit_date)} · ${formatNumber(row.exit_price, 2)}`}</td>
              <td className={`col-return ${metricTone(row.return_pct)}`.trim()}>{signedPercent(row.return_pct)}</td>
              <td className="col-hold">{`${formatInteger(row.hold_days)}일`}</td>
              <td className="col-reason">{exitReasonLabel(row.exit_reason)}</td>
            </tr>
          ))}
        </tbody>
      </ResizableTable>
    </div>
  );
}

export function SimulationPage() {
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
  const [selectedModel, setSelectedModel] = useState<SimulationModelKey>("recommendation_lifecycle");
  const [isRangePanelOpen, setIsRangePanelOpen] = useState(false);
  const [isScorePanelOpen, setIsScorePanelOpen] = useState(false);
  const [mainWeights, setMainWeights] = useState<PublicUserScoreWeights>(DEFAULT_MAIN_WEIGHTS);
  const [qualityWeights, setQualityWeights] = useState<PublicQualityDetailWeights>(DEFAULT_QUALITY_WEIGHTS);
  const [committedMainWeights, setCommittedMainWeights] = useState<PublicUserScoreWeights>(DEFAULT_MAIN_WEIGHTS);
  const [committedQualityWeights, setCommittedQualityWeights] = useState<PublicQualityDetailWeights>(DEFAULT_QUALITY_WEIGHTS);
  const [scoreRevision, setScoreRevision] = useState(0);

  const normalizedMainWeights = useMemo(
    () => normalizeWeightMap(mainWeights),
    [mainWeights.rs, mainWeights.chart, mainWeights.quality],
  );
  const normalizedQualityWeights = useMemo(
    () => normalizeWeightMap(qualityWeights),
    [qualityWeights.atr, qualityWeights.gap20, qualityWeights.gap60, qualityWeights.vol_ratio],
  );
  const draftScoreSignature = useMemo(
    () => [weightSignature(normalizedMainWeights), weightSignature(normalizedQualityWeights)].join("|"),
    [normalizedMainWeights, normalizedQualityWeights],
  );
  const committedScoreSignature = useMemo(
    () => [weightSignature(committedMainWeights), weightSignature(committedQualityWeights)].join("|"),
    [committedMainWeights, committedQualityWeights],
  );

  useEffect(() => {
    if (draftScoreSignature === committedScoreSignature) return undefined;

    const commitWeights = () => {
      setCommittedMainWeights(normalizedMainWeights);
      setCommittedQualityWeights(normalizedQualityWeights);
      setScoreRevision((previous) => previous + 1);
    };

    const timeoutId = globalThis.setTimeout(commitWeights, 220);
    return () => globalThis.clearTimeout(timeoutId);
  }, [committedScoreSignature, draftScoreSignature, normalizedMainWeights, normalizedQualityWeights]);

  const summaryQuery = useQuery({
    queryKey: [
      "local",
      "simulation",
      "shortterm",
      window,
      industry,
      topN,
      minTotalScore,
      startDate || "auto",
      endDate || "auto",
      scoreRevision,
      DIRECT_SCORE_PRESET,
      JSON.stringify(committedMainWeights),
      JSON.stringify(committedQualityWeights),
    ],
    queryFn: () =>
      fetchShorttermSimulationSummary({
        window,
        industry,
        top_n: topN,
        min_total_score: minTotalScore,
        start_date: startDate,
        end_date: endDate,
        score_preset: DIRECT_SCORE_PRESET,
        score_weights: committedMainWeights,
        quality_weights: committedQualityWeights,
      }),
    placeholderData: (previousData) => previousData,
  });

  const data = summaryQuery.data;
  const safeTopNMin = data?.filters.top_n_min ?? 1;
  const safeTopNMax = data?.filters.top_n_max ?? 30;
  const safeMinTotalScoreMin = data?.filters.min_total_score_min ?? 50;
  const safeMinTotalScoreMax = data?.filters.min_total_score_max ?? 70;
  const industryOptions = data?.filters.industry_options ?? [{ key: "all", label: "전체 산업군" }];
  const dateOptions = data?.filters.date_options ?? [];
  const resolvedStartDate = data?.filters.start_date ?? startDate ?? "";
  const resolvedEndDate = data?.filters.end_date ?? endDate ?? "";
  const activeModelSummary = (data?.models[selectedModel] ?? null) as PublicSimulationModelSummary | null;
  const scoreSummaryText = `RS ${Math.round(normalizedMainWeights.rs)} / 차트 ${Math.round(normalizedMainWeights.chart)} / 품질 ${Math.round(normalizedMainWeights.quality)}`;
  const isScoreRecomputing = draftScoreSignature !== committedScoreSignature || summaryQuery.isFetching;
  const activeRangeLabel =
    resolvedStartDate && resolvedEndDate ? `${formatDateLabel(resolvedStartDate)} - ${formatDateLabel(resolvedEndDate)}` : "--";
  const draftRangeStart = dateOptions[draftStartIndex] ?? resolvedStartDate ?? "";
  const draftRangeEnd = dateOptions[draftEndIndex] ?? resolvedEndDate ?? "";
  const draftRangeLabel =
    draftRangeStart && draftRangeEnd ? `${formatDateLabel(draftRangeStart)} - ${formatDateLabel(draftRangeEnd)}` : activeRangeLabel;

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

  function resetWeights() {
    setMainWeights(DEFAULT_MAIN_WEIGHTS);
    setQualityWeights(DEFAULT_QUALITY_WEIGHTS);
  }

  return (
    <div className="page-grid">
      <PageGuidePanel
        guideId="simulation"
        renderLink={({ to, className, children }) => (
          <Link to={to} className={className}>
            {children}
          </Link>
        )}
      />
      <Panel
        title="시뮬레이션"
        className="page-main page-main-wide simulation-page simulation-v2-page simulation-route-workspace"
        actions={
          snapshotSummary ? (
            <p className="simulation-v2-title-meta workspace-context-stamp">
              {`${snapshotSummary} · ${industry === "all" ? "전체 산업군" : "선택 산업군"} · 상위 ${formatInteger(topN)}개 · ${formatNumber(minTotalScore, 0)}점 이상`}
            </p>
          ) : null
        }
      >
        <section className="simulation-v2-workspace">
          <section className="simulation-v2-controls">
            <div className="simulation-v2-control-layout">
              <div className="simulation-v2-inline-fields">
                <label>
                  <span>산업군</span>
                  <select value={industry} onChange={(event) => setIndustry(event.target.value)}>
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

              <details className="scanner-user-score-panel simulation-v2-score-panel" open={isScorePanelOpen} onToggle={(event) => setIsScorePanelOpen(event.currentTarget.open)}>
                <summary>
                  <div className="scanner-user-score-summary">
                    <span>점수 가중치</span>
                    <div className="simulation-v2-score-summary-meta">
                      {isScoreRecomputing ? <em>계산 중</em> : null}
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
                          <input type="range" min="0" max="100" step="1" value={Math.round(value)} onChange={(event) => updateMainWeight(key, Number(event.target.value || 0))} />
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
                            <input type="range" min="0" max="100" step="1" value={Math.round(value)} onChange={(event) => updateQualityWeight(key, Number(event.target.value || 0))} />
                          </label>
                        ))}
                      </div>
                    </details>
                  </div>

                  <div className="scanner-user-score-actions">
                    <button type="button" className="scanner-user-score-reset" onClick={resetWeights}>
                      초기화
                    </button>
                  </div>
                </div>
              </details>
            </div>
          </section>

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
              description="로컬 API 상태를 확인한 뒤 다시 시도해 주세요."
            />
          ) : null}

          {data && activeModelSummary ? (
            <section className="simulation-v2-main">
              <div className="simulation-v2-board">
                <div className="simulation-v2-board-head">
                  <div className="simulation-v2-board-context">
                    <div className="simulation-v2-chip-row">
                      <button
                        type="button"
                        className={selectedModel === "recommendation_lifecycle" ? "is-active" : ""}
                        onClick={() => setSelectedModel("recommendation_lifecycle")}
                      >
                        {MODEL_LABELS.recommendation_lifecycle}
                      </button>
                      <button
                        type="button"
                        className={selectedModel === "recommendation_plan_guard" ? "is-active" : ""}
                        onClick={() => setSelectedModel("recommendation_plan_guard")}
                      >
                        {MODEL_LABELS.recommendation_plan_guard}
                      </button>
                    </div>

                  </div>

                  <div className="simulation-v2-chart-tools">
                    <span>{activeRangeDays ? formatInteger(activeRangeDays) : "--"}</span>
                    <strong>{activeRangeLabel}</strong>
                    <button
                      type="button"
                      className="simulation-v2-range-toggle"
                      aria-expanded={isRangePanelOpen}
                      aria-controls="simulation-range-panel"
                      aria-label={isRangePanelOpen ? "기간 닫기" : "기간 편집"}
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
                    { key: "win-rate", label: "승률", value: `${formatNumber(activeModelSummary.win_rate_pct, 1)}%` },
                    {
                      key: "average-return",
                      label: "평균 거래 수익",
                      value: signedPercent(activeModelSummary.average_trade_return_pct),
                      tone: activeModelSummary.average_trade_return_pct > 0 ? "positive" : activeModelSummary.average_trade_return_pct < 0 ? "negative" : undefined,
                    },
                  ]}
                />
                <p className="simulation-v2-kpi-note">누적 수익·최대 낙폭은 동시 보유 포트폴리오 기준 · 승률·평균 거래 수익은 종료 거래 단순 평균</p>

                <div className={`simulation-v2-chart-shell${isRangePanelOpen ? " is-range-open" : ""}`}>
                  <div className="simulation-v2-chart-frame">
                    <EquityCurve
                      points={activeModelSummary.equity_curve as PublicSimulationEquityPoint[]}
                      startDate={resolvedStartDate}
                      endDate={resolvedEndDate}
                    />
                  </div>
                  {isRangePanelOpen ? (
                    <aside id="simulation-range-panel" className="simulation-v2-range-studio">
                      <div className="simulation-v2-range-summary">
                        <div>
                          <span>백테스트 구간</span>
                          <strong>{draftRangeLabel}</strong>
                        </div>
                        <div className="simulation-v2-range-pill">
                          <strong>{draftRangeDays ? formatInteger(draftRangeDays) : "--"}</strong>
                          <span>거래일</span>
                        </div>
                      </div>
                      <p className="simulation-v2-range-note">차트와 아래 거래 내역이 같은 기간으로 함께 바뀝니다.</p>
                      <div className="simulation-v2-range-presets" role="list" aria-label="기간 빠른 선택">
                        {rangePresets.map((preset) => {
                          const isActive = draftStartIndex === preset.startIndex && draftEndIndex === preset.endIndex;
                          return (
                            <button
                              key={preset.key}
                              type="button"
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
                          onChange={(event) => commitDateInputValue("start", event.target.value)}
                        />
                        <span aria-hidden="true">-</span>
                        <input
                          type="date"
                          value={formatDateInputValue(dateOptions[draftEndIndex])}
                          min={formatDateInputValue(dateOptions[draftStartIndex])}
                          max={formatDateInputValue(dateOptions[Math.max(dateOptions.length - 1, 0)])}
                          aria-label="종료일"
                          onChange={(event) => commitDateInputValue("end", event.target.value)}
                        />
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
              <p>종가 신호 다음 거래일 시가에 진입·청산합니다. 목표가·손절가와 구간 종료는 별도 기준이며, 수수료·슬리피지와 공매도·대차 과거치는 포함하지 않습니다.</p>
            </section>
          </>
        ) : null}
      </Panel>
    </div>
  );
}
