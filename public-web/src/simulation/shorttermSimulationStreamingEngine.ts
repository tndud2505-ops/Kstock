import type {
  PublicQualityDetailWeights,
  PublicUserScorePreset,
  PublicUserScoreWeights,
} from "@shared/types/publicSignals";
import type {
  PublicAnomalyRiskWeights,
  PublicAnomalyScoreParameters,
  PublicRsScoreParameters,
  PublicShorttermSimulationBase,
  PublicShorttermSimulationSummary,
  PublicSimulationEquityPoint,
  PublicSimulationModelSummary,
  PublicSimulationQuery,
  PublicSimulationReplayRow,
  PublicSimulationSymbolMeta,
  PublicSimulationTradeRow,
} from "@shared/types/publicSimulation";

export const SHORTTERM_STREAMING_ENGINE_AUTHORITY = "runtime_disconnected" as const;

const WINDOW_BARS: Record<string, number> = { "1m": 21, "3m": 63, "6m": 126, "1y": 252 };
const WINDOW_LABELS: Record<string, string> = { "1m": "1개월", "3m": "3개월", "6m": "6개월", "1y": "1년" };
const SCORE_PRESET_WEIGHTS: Record<string, PublicUserScoreWeights> = {
  default: { rs: 50, chart: 35, quality: 15 },
  rs_focus: { rs: 65, chart: 25, quality: 10 },
  chart_focus: { rs: 35, chart: 50, quality: 15 },
  stability: { rs: 40, chart: 30, quality: 30 },
};
const DEFAULT_QUALITY_WEIGHTS: PublicQualityDetailWeights = { atr: 25, gap20: 25, gap60: 25, vol_ratio: 25 };
const DEFAULT_RS_SCORE_PARAMETERS: PublicRsScoreParameters = {
  gap_weight: 70,
  similarity_weight: 30,
  score_max: 100,
};
const DEFAULT_ANOMALY_RISK_WEIGHTS: PublicAnomalyRiskWeights = { max_penalty: 10 };
const DEFAULT_ANOMALY_SCORE_PARAMETERS: PublicAnomalyScoreParameters = {
  short_window_weights: { short_today: 50, short_5d: 30, short_20d: 20 },
  composite_weights: { short_flow: 85, loan_balance: 15 },
  short_evidence_weights: {
    volume_ratio_flow: 70,
    trade_value_ratio: 15,
    trade_value_spike: 15,
  },
  short_ratio_risk_start_pct: 10,
  short_ratio_risk_full_pct: 40,
  short_value_ratio_risk_start_pct: 10,
  short_value_ratio_risk_full_pct: 40,
  short_value_multiple_risk_start: 2,
  short_value_multiple_risk_full: 6,
  loan_change_risk_start_pct: 10,
  loan_change_risk_full_pct: 50,
  loan_requires_short_confirmation: true,
  net_short_balance_enabled: false,
};
const ANOMALY_VALUE_SCORING_VERSION = "short-value-loan-composite-risk-v3";
const ACTIONABLE_SETUPS = new Set(["pullback", "breakout", "rebound"]);
const DEFAULT_TOP_N = 5;
const TOP_N_MIN = 1;
const TOP_N_MAX = 30;
const MIN_SCORE_MIN = 50;
const MIN_SCORE_MAX = 70;
const CODE = /^[0-9]{6}$/;
const SESSION = /^\d{8}$/;

export type CanonicalSimulationAnomalyObservation = {
  date: string;
  short_trade_ratio: number | null;
  short_trade_ratio_5d: number | null;
  short_trade_ratio_20d: number | null;
  short_trade_value_ratio: number | null;
  short_trade_value_40d_multiple: number | null;
  loan_change_5d_pct: number | null;
  availability_status: string;
};

export type CanonicalSimulationStreamRow = {
  code: string;
  row: PublicSimulationReplayRow;
  anomaly: CanonicalSimulationAnomalyObservation | null;
};

export type CanonicalSimulationBlockDescriptor = {
  index: number;
  sessions: string[];
};

export type CanonicalSimulationRowBlock = CanonicalSimulationBlockDescriptor & {
  rows: CanonicalSimulationStreamRow[];
};

export type CanonicalSimulationStreamMetadata = {
  schema_version: number;
  max_window: string;
  base_id: string;
  symbol_meta: PublicSimulationSymbolMeta[];
  sessions: string[];
  blocks: CanonicalSimulationBlockDescriptor[];
  meta: PublicShorttermSimulationBase["meta"];
};

export type ShorttermSimulationBlockProvider = {
  metadata: CanonicalSimulationStreamMetadata;
  readBlock: (index: number) => Promise<CanonicalSimulationRowBlock>;
};

export type StreamingSimulationHooks = {
  isCancelled?: () => boolean;
  yieldControl?: () => void | Promise<void>;
};

export class StreamingSimulationCancelledError extends Error {
  constructor() {
    super("Streaming simulation request was superseded");
    this.name = "StreamingSimulationCancelledError";
  }
}

type ScoreConfig = {
  preset: PublicUserScorePreset;
  mainWeights: PublicUserScoreWeights;
  qualityWeights: PublicQualityDetailWeights;
  rsScoreParameters: PublicRsScoreParameters;
};

type Candidate = {
  code: string;
  name: string;
  groupKey: string;
  date: string;
  entryScore: number;
  tradeSetup: string;
  stopLoss: number | null;
  target1: number | null;
};

type OpenTrade = {
  code: string;
  name: string;
  groupKey: string;
  setup: string;
  signalDate: string;
  entryDate: string;
  entryIndex: number;
  entryPrice: number;
  entryScore: number;
  stopLoss: number | null;
  target1: number | null;
};

type CompletedTrade = PublicSimulationTradeRow & { entryIndex: number; exitIndex: number };
type ModelName = "recommendation_lifecycle" | "recommendation_plan_guard";

type ModelState = {
  model: ModelName;
  trades: CompletedTrade[];
  active: Map<string, OpenTrade>;
  awaitingReset: Set<string>;
  pendingEntries: Map<string, Candidate>;
  pendingExits: Set<string>;
};

type EquityState = {
  active: Set<CompletedTrade>;
  starts: Map<number, CompletedTrade[]>;
  ends: Map<number, CompletedTrade[]>;
  equity: number;
  peak: number;
  maxDrawdown: number;
  curve: PublicSimulationEquityPoint[];
};

function finiteOrNull(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function clamp(value: number, low = 0, high = 100) {
  return Math.max(low, Math.min(high, value));
}

function clampScore(value: unknown, low = 0, high = 100) {
  return clamp(finiteOrNull(value) ?? low, low, high);
}

function roundHalfEven(value: number, digits = 4) {
  if (!Number.isFinite(value)) return 0;
  const factor = 10 ** digits;
  const scaled = value * factor;
  const sign = scaled < 0 ? -1 : 1;
  const absolute = Math.abs(scaled);
  const floor = Math.floor(absolute);
  const fraction = absolute - floor;
  const epsilon = Number.EPSILON * Math.max(1, absolute) * 8;
  const rounded = Math.abs(fraction - 0.5) <= epsilon
    ? floor + (floor % 2 === 0 ? 0 : 1)
    : Math.floor(absolute + 0.5);
  return (sign * rounded) / factor;
}

function normalizeWeights<T extends Record<string, number>>(weights: T): T {
  const entries = Object.entries(weights) as Array<[keyof T, number]>;
  const total = entries.reduce((sum, [, value]) => sum + Math.max(0, value), 0);
  if (total <= 0) {
    const even = 100 / Math.max(entries.length, 1);
    return Object.fromEntries(entries.map(([key]) => [key, even])) as T;
  }
  return Object.fromEntries(
    entries.map(([key, value]) => [key, (Math.max(0, value) / total) * 100]),
  ) as T;
}

function normalizedFractions<T extends Record<string, number>>(weights: T): T {
  return Object.fromEntries(
    Object.entries(normalizeWeights(weights)).map(([key, value]) => [key, value / 100]),
  ) as T;
}

function normalizeWindow(value: string | undefined) {
  const normalized = String(value || "1m").trim().toLowerCase();
  return normalized in WINDOW_BARS ? normalized : "1m";
}

function normalizeTopN(value: number | undefined) {
  const parsed = Number.isFinite(value) ? Math.trunc(value as number) : DEFAULT_TOP_N;
  return clamp(parsed || DEFAULT_TOP_N, TOP_N_MIN, TOP_N_MAX);
}

function normalizeMinScore(value: number | undefined) {
  return roundHalfEven(clampScore(value ?? 55, MIN_SCORE_MIN, MIN_SCORE_MAX), 2);
}

function normalizeDate(value: string | undefined) {
  const normalized = String(value || "").split("-").join("").trim();
  return SESSION.test(normalized) ? normalized : "";
}

function normalizeSymbolCodes(values: string[] | undefined) {
  if (!Array.isArray(values)) return [];
  return [...new Set(
    values
      .map((value) => String(value || "").trim())
      .filter((value) => /^\d{6}$/.test(value)),
  )].sort();
}

function normalizePreset(value: PublicUserScorePreset | undefined): PublicUserScorePreset {
  const normalized = String(value || "default").trim().toLowerCase();
  return normalized in SCORE_PRESET_WEIGHTS || normalized === "custom"
    ? normalized as PublicUserScorePreset
    : "default";
}

function resolveScoreConfig(query: PublicSimulationQuery): ScoreConfig {
  const preset = normalizePreset(query.score_preset);
  const defaults = SCORE_PRESET_WEIGHTS[preset] || SCORE_PRESET_WEIGHTS.default;
  return {
    preset,
    mainWeights: normalizeWeights({
      rs: clampScore(query.score_weights?.rs ?? defaults.rs),
      chart: clampScore(query.score_weights?.chart ?? defaults.chart),
      quality: clampScore(query.score_weights?.quality ?? defaults.quality),
    }),
    qualityWeights: normalizeWeights({
      atr: clampScore(query.quality_weights?.atr ?? DEFAULT_QUALITY_WEIGHTS.atr),
      gap20: clampScore(query.quality_weights?.gap20 ?? DEFAULT_QUALITY_WEIGHTS.gap20),
      gap60: clampScore(query.quality_weights?.gap60 ?? DEFAULT_QUALITY_WEIGHTS.gap60),
      vol_ratio: clampScore(query.quality_weights?.vol_ratio ?? DEFAULT_QUALITY_WEIGHTS.vol_ratio),
    }),
    rsScoreParameters: {
      ...normalizeWeights({
        gap_weight: clampScore(
          query.rs_score_parameters?.gap_weight ?? DEFAULT_RS_SCORE_PARAMETERS.gap_weight,
        ),
        similarity_weight: clampScore(
          query.rs_score_parameters?.similarity_weight ?? DEFAULT_RS_SCORE_PARAMETERS.similarity_weight,
        ),
      }),
      score_max: clampScore(
        query.rs_score_parameters?.score_max ?? DEFAULT_RS_SCORE_PARAMETERS.score_max,
      ),
    },
  };
}

function qualityComponent(row: PublicSimulationReplayRow, key: keyof PublicQualityDetailWeights) {
  const value = finiteOrNull(row[key === "vol_ratio" ? "vol_ratio" : key]);
  if (value === null) return null;
  if (key === "atr") return 0 < value && value < 3 ? clamp((1 - value / 3) * 100) : 0;
  if (key === "gap20") {
    const distance = Math.abs(value - 1.5);
    return distance < 8 ? clamp((1 - distance / 8) * 100) : 0;
  }
  if (key === "gap60") {
    if (value < -3 || value > 10) return 0;
    return clamp((1 - Math.abs(value - 2) / 10) * 100);
  }
  if (value < 0.5 || value > 3) return 0;
  return clamp((1 - Math.abs(value - 1.2) / 1.2) * 100);
}

function customQualityScore(row: PublicSimulationReplayRow, weights: PublicQualityDetailWeights) {
  let weighted = 0;
  let observedWeight = 0;
  for (const key of Object.keys(weights) as Array<keyof PublicQualityDetailWeights>) {
    const component = qualityComponent(row, key);
    if (component === null) continue;
    const weight = Math.max(0, weights[key]);
    observedWeight += weight;
    weighted += component * weight;
  }
  return observedWeight > 0 ? roundHalfEven(clamp(weighted / observedWeight), 2) : 0;
}

function rsFollowScore(row: PublicSimulationReplayRow, parameters: PublicRsScoreParameters) {
  const gap = finiteOrNull(row.rs_gap);
  const similarity = finiteOrNull(row.similarity);
  if (gap === null || similarity === null) return finiteOrNull(row.rs_score) ?? 0;
  const totalWeight = Math.max(0, parameters.gap_weight) + Math.max(0, parameters.similarity_weight);
  const scoreMax = clampScore(parameters.score_max);
  if (totalWeight <= 0 || scoreMax <= 0) return 0;
  const similarityUnit = Math.abs(similarity) > 1 ? similarity / 100 : similarity;
  const raw = (
    clamp(gap) * Math.max(0, parameters.gap_weight)
    + clamp(similarityUnit * 100) * Math.max(0, parameters.similarity_weight)
  ) / totalWeight;
  return roundHalfEven(clamp(raw, 0, scoreMax), 1);
}

function entryScore(row: PublicSimulationReplayRow, config: ScoreConfig) {
  const fractions = normalizedFractions(config.mainWeights);
  const quality = finiteOrNull(row.quality_score);
  const resolvedQuality = quality !== null && config.preset === "default"
    ? quality
    : customQualityScore(row, config.qualityWeights);
  return roundHalfEven(
    rsFollowScore(row, config.rsScoreParameters) * fractions.rs
    + (finiteOrNull(row.pattern_score) ?? 0) * fractions.chart
    + resolvedQuality * fractions.quality,
  );
}

function normalizedAnomalyProfile(query: PublicSimulationQuery) {
  const raw = query.anomaly_score_parameters ?? DEFAULT_ANOMALY_SCORE_PARAMETERS;
  return {
    windows: normalizeWeights({
      short_today: Math.max(0, raw.short_window_weights?.short_today ?? 50),
      short_5d: Math.max(0, raw.short_window_weights?.short_5d ?? 30),
      short_20d: Math.max(0, raw.short_window_weights?.short_20d ?? 20),
    }),
    composite: normalizeWeights({
      short_flow: Math.max(0, raw.composite_weights?.short_flow ?? 85),
      loan_balance: Math.max(0, raw.composite_weights?.loan_balance ?? 15),
    }),
    evidence: normalizeWeights({
      volume_ratio_flow: Math.max(0, raw.short_evidence_weights?.volume_ratio_flow ?? 70),
      trade_value_ratio: Math.max(0, raw.short_evidence_weights?.trade_value_ratio ?? 15),
      trade_value_spike: Math.max(0, raw.short_evidence_weights?.trade_value_spike ?? 15),
    }),
    shortStart: finiteOrNull(raw.short_ratio_risk_start_pct) ?? 10,
    shortFull: finiteOrNull(raw.short_ratio_risk_full_pct) ?? 40,
    valueRatioStart: finiteOrNull(raw.short_value_ratio_risk_start_pct) ?? 10,
    valueRatioFull: finiteOrNull(raw.short_value_ratio_risk_full_pct) ?? 40,
    valueMultipleStart: finiteOrNull(raw.short_value_multiple_risk_start) ?? 2,
    valueMultipleFull: finiteOrNull(raw.short_value_multiple_risk_full) ?? 6,
    loanStart: finiteOrNull(raw.loan_change_risk_start_pct) ?? 10,
    loanFull: finiteOrNull(raw.loan_change_risk_full_pct) ?? 50,
    maxPenalty: clampScore(
      query.anomaly_risk_weights?.max_penalty ?? DEFAULT_ANOMALY_RISK_WEIGHTS.max_penalty,
      0,
      10,
    ),
  };
}

function linearRisk(value: unknown, start: number, full: number) {
  const numeric = finiteOrNull(value);
  if (numeric === null || full <= start) return null;
  return roundHalfEven(clamp(((numeric - start) / (full - start)) * 100), 2);
}

function anomalyPenalty(
  observation: CanonicalSimulationAnomalyObservation | null,
  query: PublicSimulationQuery,
  anomalyScoringVersion: string,
) {
  if (!observation) return 0;
  const profile = normalizedAnomalyProfile(query);
  const scores = {
    short_today: linearRisk(observation.short_trade_ratio, profile.shortStart, profile.shortFull),
    short_5d: linearRisk(observation.short_trade_ratio_5d, profile.shortStart, profile.shortFull),
    short_20d: linearRisk(observation.short_trade_ratio_20d, profile.shortStart, profile.shortFull),
  };
  if (scores.short_today === null) return 0;
  const shortFlow = roundHalfEven(clamp(
    Object.entries(scores).reduce(
      (sum, [key, score]) => sum + (score ?? 0) * profile.windows[key as keyof typeof scores],
      0,
    ) / 100,
  ), 2);
  const effectiveEvidence = anomalyScoringVersion === ANOMALY_VALUE_SCORING_VERSION
    ? profile.evidence
    : { volume_ratio_flow: 100, trade_value_ratio: 0, trade_value_spike: 0 };
  const valueRatio = linearRisk(
    observation.short_trade_value_ratio,
    profile.valueRatioStart,
    profile.valueRatioFull,
  );
  const valueSpike = linearRisk(
    observation.short_trade_value_40d_multiple,
    profile.valueMultipleStart,
    profile.valueMultipleFull,
  );
  const shortActivity = roundHalfEven(clamp(
    (
      shortFlow * effectiveEvidence.volume_ratio_flow
      + (valueRatio ?? 0) * effectiveEvidence.trade_value_ratio
      + (valueSpike ?? 0) * effectiveEvidence.trade_value_spike
    ) / 100,
  ), 2);
  const rawLoan = linearRisk(observation.loan_change_5d_pct, profile.loanStart, profile.loanFull);
  const confirmedLoan = rawLoan === null ? null : roundHalfEven(rawLoan * (shortActivity / 100), 2);
  const integrated = roundHalfEven(clamp(
    (shortActivity * profile.composite.short_flow + (confirmedLoan ?? 0) * profile.composite.loan_balance) / 100,
  ), 2);
  return roundHalfEven(clamp(integrated / 100 * profile.maxPenalty, 0, profile.maxPenalty), 2);
}

function resolveRange(
  dates: string[],
  window: string,
  startDate?: string,
  endDate?: string,
): [string, string] {
  if (!dates.length) return ["", ""];
  const defaultStart = dates[Math.max(0, dates.length - WINDOW_BARS[window])];
  const defaultEnd = dates[dates.length - 1];
  let start = normalizeDate(startDate) || defaultStart;
  let end = normalizeDate(endDate) || defaultEnd;
  if (start > end) [start, end] = [end, start];
  let startIndex = dates.findIndex((date) => date >= start);
  if (startIndex < 0) startIndex = 0;
  let endIndex = dates.length - 1;
  for (let index = dates.length - 1; index >= 0; index -= 1) {
    if (dates[index] <= end) {
      endIndex = index;
      break;
    }
  }
  if (startIndex > endIndex) [startIndex, endIndex] = [endIndex, startIndex];
  return [dates[startIndex], dates[endIndex]];
}

function createModelState(model: ModelName): ModelState {
  return {
    model,
    trades: [],
    active: new Map(),
    awaitingReset: new Set(),
    pendingEntries: new Map(),
    pendingExits: new Set(),
  };
}

function closeTrade(
  model: ModelName,
  openTrade: OpenTrade,
  exitDate: string,
  exitIndex: number,
  exitPrice: number,
  reason: string,
): CompletedTrade {
  return {
    model,
    code: openTrade.code,
    name: openTrade.name,
    group_key: openTrade.groupKey,
    setup: openTrade.setup,
    signal_date: openTrade.signalDate,
    entry_date: openTrade.entryDate,
    exit_date: exitDate,
    entry_price: roundHalfEven(openTrade.entryPrice),
    exit_price: roundHalfEven(exitPrice),
    return_pct: roundHalfEven(openTrade.entryPrice ? (exitPrice / openTrade.entryPrice - 1) * 100 : 0),
    hold_days: Math.max(1, exitIndex - openTrade.entryIndex),
    exit_reason: reason,
    entry_score: roundHalfEven(openTrade.entryScore),
    entryIndex: openTrade.entryIndex,
    exitIndex,
  };
}

function toOpenTrade(candidate: Candidate, date: string, index: number, price: number): OpenTrade {
  return {
    code: candidate.code,
    name: candidate.name,
    groupKey: candidate.groupKey,
    setup: candidate.tradeSetup,
    signalDate: candidate.date,
    entryDate: date,
    entryIndex: index,
    entryPrice: price,
    entryScore: candidate.entryScore,
    stopLoss: candidate.stopLoss,
    target1: candidate.target1,
  };
}

function selectCandidates(
  rowsToday: CanonicalSimulationStreamRow[],
  metaByCode: Map<string, PublicSimulationSymbolMeta>,
  industry: string,
  topN: number,
  minScore: number,
  config: ScoreConfig,
  query: PublicSimulationQuery,
  anomalyScoringVersion: string,
) {
  const candidates = new Map<string, Candidate>();
  for (const item of rowsToday) {
    const row = item.row;
    const meta = metaByCode.get(item.code);
    if (
      !meta
      || (industry !== "all" && meta.group_key !== industry)
      || row.trade_side !== "long"
      || !ACTIONABLE_SETUPS.has(row.trade_setup)
    ) continue;
    const score = roundHalfEven(entryScore(row, config) - anomalyPenalty(
      item.anomaly,
      query,
      anomalyScoringVersion,
    ));
    if (score < minScore) continue;
    candidates.set(item.code, {
      code: item.code,
      name: meta.name,
      groupKey: meta.group_key,
      date: row.date,
      entryScore: score,
      tradeSetup: row.trade_setup || "none",
      stopLoss: finiteOrNull(row.stop_loss),
      target1: finiteOrNull(row.target_1),
    });
  }
  const ranked = [...candidates.values()]
    .sort((left, right) => right.entryScore - left.entryScore || left.code.localeCompare(right.code))
    .slice(0, topN);
  return new Map(ranked.map((candidate) => [candidate.code, candidate]));
}

function advanceModel(
  state: ModelState,
  date: string,
  dateIndex: number,
  rowsToday: Map<string, PublicSimulationReplayRow>,
  selectedToday: Map<string, Candidate>,
) {
  for (const code of [...state.pendingExits].sort()) {
    const existing = state.active.get(code);
    const row = rowsToday.get(code);
    if (!existing) {
      state.pendingExits.delete(code);
      continue;
    }
    if (!row) continue;
    state.active.delete(code);
    state.pendingExits.delete(code);
    state.trades.push(closeTrade(
      state.model,
      existing,
      date,
      dateIndex,
      row.open > 0 ? row.open : row.close,
      "signal_clear",
    ));
  }

  const entriesToday = state.pendingEntries;
  state.pendingEntries = new Map();
  for (const [code, candidate] of entriesToday) {
    if (state.active.has(code) || state.awaitingReset.has(code)) continue;
    const row = rowsToday.get(code);
    if (!row || row.open <= 0) {
      state.pendingEntries.set(code, candidate);
      continue;
    }
    state.active.set(code, toOpenTrade(candidate, date, dateIndex, row.open));
  }

  const selectedCodes = new Set(selectedToday.keys());
  if (state.model === "recommendation_plan_guard") {
    for (const code of [...state.active.keys()].sort()) {
      const existing = state.active.get(code)!;
      const row = rowsToday.get(code);
      if (!row) continue;
      if (existing.stopLoss !== null && row.low <= existing.stopLoss) {
        const price = row.open < existing.stopLoss ? row.open : existing.stopLoss;
        state.active.delete(code);
        state.trades.push(closeTrade(state.model, existing, date, dateIndex, price, "stop_loss"));
        state.awaitingReset.add(code);
        continue;
      }
      if (existing.target1 !== null && row.high >= existing.target1) {
        const price = row.open > existing.target1 ? row.open : existing.target1;
        state.active.delete(code);
        state.trades.push(closeTrade(state.model, existing, date, dateIndex, price, "target_1"));
        state.awaitingReset.add(code);
      }
    }
    for (const code of [...state.awaitingReset]) {
      if (!selectedCodes.has(code)) state.awaitingReset.delete(code);
    }
  }

  for (const code of [...state.active.keys()].sort()) {
    if (!selectedCodes.has(code)) state.pendingExits.add(code);
  }
  for (const [code, candidate] of selectedToday) {
    if (!state.active.has(code) && !state.awaitingReset.has(code)) {
      state.pendingEntries.set(code, candidate);
    }
  }
}

function finalizeModel(
  state: ModelState,
  lastDate: string,
  lastIndex: number,
  rowsToday: Map<string, PublicSimulationReplayRow>,
) {
  for (const code of [...state.active.keys()].sort()) {
    const row = rowsToday.get(code);
    const existing = state.active.get(code);
    if (!row || !existing) continue;
    state.trades.push(closeTrade(state.model, existing, lastDate, lastIndex, row.close, "window_end"));
  }
}

function createEquityState(trades: CompletedTrade[]): EquityState {
  const starts = new Map<number, CompletedTrade[]>();
  const ends = new Map<number, CompletedTrade[]>();
  for (const trade of trades) {
    starts.set(trade.entryIndex, [...(starts.get(trade.entryIndex) || []), trade]);
    ends.set(trade.exitIndex, [...(ends.get(trade.exitIndex) || []), trade]);
  }
  return {
    active: new Set(),
    starts,
    ends,
    equity: 1,
    peak: 1,
    maxDrawdown: 0,
    curve: [],
  };
}

function advanceEquity(
  state: EquityState,
  date: string,
  dateIndex: number,
  rowsToday: Map<string, PublicSimulationReplayRow>,
  previousCloses: Map<string, number>,
) {
  for (const trade of state.starts.get(dateIndex) || []) state.active.add(trade);
  const returns: number[] = [];
  for (const trade of state.active) {
    const row = rowsToday.get(trade.code);
    if (!row) continue;
    const start = dateIndex === trade.entryIndex
      ? trade.entry_price
      : previousCloses.get(trade.code);
    if (!start || start <= 0) continue;
    const end = dateIndex === trade.exitIndex ? trade.exit_price : row.close;
    returns.push(end / start - 1);
  }
  const daily = returns.length
    ? returns.reduce((sum, item) => sum + item, 0) / returns.length
    : 0;
  state.equity *= 1 + daily;
  state.peak = Math.max(state.peak, state.equity);
  state.maxDrawdown = Math.min(
    state.maxDrawdown,
    state.peak ? (state.equity / state.peak - 1) * 100 : 0,
  );
  state.curve.push({
    date,
    daily_return_pct: roundHalfEven(daily * 100),
    cumulative_return_pct: roundHalfEven((state.equity - 1) * 100),
    open_position_count: returns.length,
  });
  for (const trade of state.ends.get(dateIndex) || []) state.active.delete(trade);
}

function summarizeModel(state: ModelState, equity: EquityState): PublicSimulationModelSummary {
  const plain = state.trades.map(({ entryIndex: _entryIndex, exitIndex: _exitIndex, ...trade }) => trade);
  if (!state.trades.length) {
    return {
      cumulative_return_pct: 0,
      max_drawdown_pct: 0,
      win_rate_pct: 0,
      average_trade_return_pct: 0,
      median_hold_days: 0,
      trade_count: 0,
      equity_curve: [],
      trade_rows: plain,
    };
  }
  const returns = state.trades.map((trade) => trade.return_pct);
  const holds = state.trades.map((trade) => trade.hold_days).sort((a, b) => a - b);
  const middle = Math.floor(holds.length / 2);
  const median = holds.length % 2 ? holds[middle] : (holds[middle - 1] + holds[middle]) / 2;
  return {
    cumulative_return_pct: equity.curve.length
      ? equity.curve[equity.curve.length - 1].cumulative_return_pct
      : roundHalfEven(returns.reduce((sum, value) => sum + value, 0)),
    max_drawdown_pct: roundHalfEven(equity.maxDrawdown),
    win_rate_pct: roundHalfEven(
      returns.filter((value) => value > 0).length / returns.length * 100,
      2,
    ),
    average_trade_return_pct: roundHalfEven(
      returns.reduce((sum, value) => sum + value, 0) / returns.length,
    ),
    median_hold_days: Math.trunc(median),
    trade_count: state.trades.length,
    equity_curve: equity.curve,
    trade_rows: plain,
  };
}

async function checkpoint(hooks: StreamingSimulationHooks) {
  if (hooks.isCancelled?.()) throw new StreamingSimulationCancelledError();
  await hooks.yieldControl?.();
  if (hooks.isCancelled?.()) throw new StreamingSimulationCancelledError();
}

function validatedMetadata(metadata: CanonicalSimulationStreamMetadata) {
  if (
    !new Set([5, 6]).has(metadata.schema_version)
    || metadata.max_window !== "1y"
    || !/^[0-9a-f]{64}$/.test(metadata.base_id)
    || !Array.isArray(metadata.symbol_meta)
    || !Array.isArray(metadata.sessions)
    || !Array.isArray(metadata.blocks)
    || !metadata.meta
  ) throw new Error("Streaming simulation metadata contract is invalid");
  const codes = metadata.symbol_meta.map((row) => row.code);
  if (
    !codes.length
    || new Set(codes).size !== codes.length
    || codes.some((code) => !CODE.test(code))
    || metadata.sessions.length < 1
    || metadata.sessions.length > WINDOW_BARS["1y"]
    || metadata.sessions.some((session) => !SESSION.test(session))
    || metadata.sessions.join("\n") !== [...new Set(metadata.sessions)].sort().join("\n")
  ) throw new Error("Streaming simulation metadata membership or calendar is invalid");
  const combinedSessions: string[] = [];
  metadata.blocks.forEach((block, index) => {
    if (
      block.index !== index
      || !Array.isArray(block.sessions)
      || !block.sessions.length
      || block.sessions.some((session) => !SESSION.test(session))
      || block.sessions.join("\n") !== [...new Set(block.sessions)].sort().join("\n")
    ) throw new Error("Streaming simulation block inventory is invalid");
    combinedSessions.push(...block.sessions);
  });
  if (combinedSessions.join("\n") !== metadata.sessions.join("\n")) {
    throw new Error("Streaming simulation block inventory does not cover its calendar");
  }
  return metadata;
}

function validateBlock(
  block: CanonicalSimulationRowBlock,
  descriptor: CanonicalSimulationBlockDescriptor,
  codes: Set<string>,
) {
  if (
    block.index !== descriptor.index
    || block.sessions.join("\n") !== descriptor.sessions.join("\n")
    || !Array.isArray(block.rows)
  ) throw new Error("Streaming simulation block identity mismatch");
  const sessions = new Set(descriptor.sessions);
  let previousKey = "";
  for (const item of block.rows) {
    const key = `${item.row?.date || ""}:${item.code || ""}`;
    if (
      !codes.has(item.code)
      || !item.row
      || !sessions.has(item.row.date)
      || key <= previousKey
      || item.anomaly?.date && item.anomaly.date !== item.row.date
    ) throw new Error("Streaming simulation block rows are invalid");
    previousKey = key;
  }
  return block;
}

function descriptorsForSessions(
  metadata: CanonicalSimulationStreamMetadata,
  sessions: Set<string>,
) {
  return metadata.blocks.filter((descriptor) => descriptor.sessions.some((session) => sessions.has(session)));
}

function rowsForSession(block: CanonicalSimulationRowBlock, session: string) {
  return block.rows.filter((item) => item.row.date === session);
}

export async function summarizeShorttermSimulationStream(
  provider: ShorttermSimulationBlockProvider,
  query: PublicSimulationQuery = {},
  hooks: StreamingSimulationHooks = {},
): Promise<PublicShorttermSimulationSummary> {
  const metadata = validatedMetadata(provider.metadata);
  const window = normalizeWindow(query.window);
  const industry = String(query.industry || "all").trim() || "all";
  const topN = normalizeTopN(query.top_n);
  const minScore = normalizeMinScore(query.min_total_score);
  const symbolCodes = normalizeSymbolCodes(query.symbol_codes);
  const symbolCodeSet = new Set(symbolCodes);
  const scoreConfig = resolveScoreConfig(query);
  const windowSessions = metadata.sessions.slice(-WINDOW_BARS[window]);
  const [startDate, endDate] = resolveRange(
    windowSessions,
    window,
    query.start_date,
    query.end_date,
  );
  const scopedSessions = windowSessions.filter(
    (session) => session >= startDate && session <= endDate,
  );
  const windowSet = new Set(windowSessions);
  const scopedSet = new Set(scopedSessions);
  const dateIndexes = new Map(scopedSessions.map((session, index) => [session, index]));
  const codes = new Set(metadata.symbol_meta.map((row) => row.code));
  const metaByCode = new Map(metadata.symbol_meta.map((row) => [row.code, row]));
  const lifecycle = createModelState("recommendation_lifecycle");
  const planGuard = createModelState("recommendation_plan_guard");
  const simulatedCodes = new Set<string>();
  let replayRows = 0;
  let rsComponentRows = 0;
  const declaredAnomalyHistoryRows = finiteOrNull(metadata.meta.anomaly_history_row_count);
  const anomalyHistoryRows =
    declaredAnomalyHistoryRows !== null && declaredAnomalyHistoryRows >= 0
      ? Math.trunc(declaredAnomalyHistoryRows)
      : 0;
  let finalRows = new Map<string, PublicSimulationReplayRow>();

  for (const descriptor of descriptorsForSessions(metadata, windowSet)) {
    const block = validateBlock(await provider.readBlock(descriptor.index), descriptor, codes);
    for (const session of descriptor.sessions) {
      if (!windowSet.has(session)) continue;
      await checkpoint(hooks);
      const items = rowsForSession(block, session).filter(
        (item) => (
          (symbolCodeSet.size === 0 || symbolCodeSet.has(item.code))
          && (industry === "all" || metaByCode.get(item.code)?.group_key === industry)
        ),
      );
      for (const item of items) {
        simulatedCodes.add(item.code);
      }
      if (!scopedSet.has(session)) continue;
      const dateIndex = dateIndexes.get(session);
      if (dateIndex === undefined) continue;
      const rowsToday = new Map(items.map((item) => [item.code, item.row]));
      replayRows += items.length;
      rsComponentRows += items.filter(
        (item) => finiteOrNull(item.row.rs_gap) !== null && finiteOrNull(item.row.similarity) !== null,
      ).length;
      const selected = selectCandidates(
        items,
        metaByCode,
        industry,
        topN,
        minScore,
        scoreConfig,
        query,
        String(metadata.meta.anomaly_scoring_version || "").trim(),
      );
      advanceModel(lifecycle, session, dateIndex, rowsToday, selected);
      advanceModel(planGuard, session, dateIndex, rowsToday, selected);
      if (dateIndex === scopedSessions.length - 1) finalRows = rowsToday;
    }
  }

  const lastDate = scopedSessions[scopedSessions.length - 1] || "";
  if (lastDate) {
    const lastIndex = scopedSessions.length - 1;
    finalizeModel(lifecycle, lastDate, lastIndex, finalRows);
    finalizeModel(planGuard, lastDate, lastIndex, finalRows);
  }

  const lifecycleEquity = createEquityState(lifecycle.trades);
  const planGuardEquity = createEquityState(planGuard.trades);
  if (lifecycle.trades.length || planGuard.trades.length) {
    const relevantCodes = new Set(
      [...lifecycle.trades, ...planGuard.trades].map((trade) => trade.code),
    );
    const previousCloses = new Map<string, number>();
    for (const descriptor of descriptorsForSessions(metadata, scopedSet)) {
      const block = validateBlock(await provider.readBlock(descriptor.index), descriptor, codes);
      for (const session of descriptor.sessions) {
        if (!scopedSet.has(session)) continue;
        await checkpoint(hooks);
        const dateIndex = dateIndexes.get(session);
        if (dateIndex === undefined) continue;
        const rowsToday = new Map(
          rowsForSession(block, session)
            .filter((item) => relevantCodes.has(item.code))
            .map((item) => [item.code, item.row]),
        );
        advanceEquity(lifecycleEquity, session, dateIndex, rowsToday, previousCloses);
        advanceEquity(planGuardEquity, session, dateIndex, rowsToday, previousCloses);
        for (const [code, row] of rowsToday) previousCloses.set(code, row.close);
      }
    }
  }

  const lifecycleSummary = summarizeModel(lifecycle, lifecycleEquity);
  const planGuardSummary = summarizeModel(planGuard, planGuardEquity);
  const anomalyProfile = normalizedAnomalyProfile(query);
  const anomalyScoreParameters: PublicAnomalyScoreParameters = {
    short_window_weights: anomalyProfile.windows,
    composite_weights: anomalyProfile.composite,
    short_evidence_weights: anomalyProfile.evidence,
    short_ratio_risk_start_pct: anomalyProfile.shortStart,
    short_ratio_risk_full_pct: anomalyProfile.shortFull,
    short_value_ratio_risk_start_pct: anomalyProfile.valueRatioStart,
    short_value_ratio_risk_full_pct: anomalyProfile.valueRatioFull,
    short_value_multiple_risk_start: anomalyProfile.valueMultipleStart,
    short_value_multiple_risk_full: anomalyProfile.valueMultipleFull,
    loan_change_risk_start_pct: anomalyProfile.loanStart,
    loan_change_risk_full_pct: anomalyProfile.loanFull,
    loan_requires_short_confirmation: true,
    net_short_balance_enabled: false,
  };
  const industryOptions = [{ key: "all", label: "전체 산업군" }];
  const seenIndustries = new Set<string>();
  for (const item of [...metaByCode.values()].sort(
    (left, right) => left.group_key.localeCompare(right.group_key) || left.code.localeCompare(right.code),
  )) {
    if (item.group_key && !seenIndustries.has(item.group_key)) {
      seenIndustries.add(item.group_key);
      industryOptions.push({ key: item.group_key, label: item.group_key });
    }
  }
  const symbolOptions = [...metaByCode.values()]
    .sort((left, right) => left.name.localeCompare(right.name, "ko") || left.code.localeCompare(right.code))
    .map((item) => ({ key: item.code, label: item.name, group_key: item.group_key }));

  return {
    filters: {
      window,
      industry,
      symbol_codes: symbolCodes,
      top_n: topN,
      min_total_score: minScore,
      start_date: startDate,
      end_date: endDate,
      available_start_date: windowSessions[0] || "",
      available_end_date: windowSessions.length ? windowSessions[windowSessions.length - 1] : "",
      date_options: windowSessions,
      score_preset: scoreConfig.preset,
      score_weights: Object.fromEntries(
        Object.entries(scoreConfig.mainWeights).map(([key, value]) => [key, roundHalfEven(value)]),
      ) as PublicUserScoreWeights,
      quality_weights: Object.fromEntries(
        Object.entries(scoreConfig.qualityWeights).map(([key, value]) => [key, roundHalfEven(value)]),
      ) as PublicQualityDetailWeights,
      rs_score_parameters: Object.fromEntries(
        Object.entries(scoreConfig.rsScoreParameters).map(([key, value]) => [key, roundHalfEven(value)]),
      ) as PublicRsScoreParameters,
      anomaly_risk_weights: { max_penalty: anomalyProfile.maxPenalty },
      anomaly_score_parameters: anomalyScoreParameters,
      window_options: Object.entries(WINDOW_LABELS).map(([key, label]) => ({ key, label })),
      industry_options: industryOptions,
      symbol_options: symbolOptions,
      top_n_min: TOP_N_MIN,
      top_n_max: TOP_N_MAX,
      min_total_score_min: MIN_SCORE_MIN,
      min_total_score_max: MIN_SCORE_MAX,
    },
    coverage: {
      source_symbols: metadata.symbol_meta.length,
      simulated_symbols: simulatedCodes.size,
      recommendation_episodes: lifecycle.trades.length,
      completed_trades: lifecycle.trades.length,
      excluded_symbols: Math.max(0, metadata.symbol_meta.length - simulatedCodes.size),
      replay_rows: replayRows,
      rs_component_rows: rsComponentRows,
      rs_component_coverage_ratio: replayRows
        ? roundHalfEven(rsComponentRows / replayRows, 6)
        : 0,
      anomaly_history_rows: anomalyHistoryRows,
    },
    models: {
      recommendation_lifecycle: lifecycleSummary,
      recommendation_plan_guard: planGuardSummary,
    },
    trade_rows: lifecycleSummary.trade_rows,
    methodology: {
      entry_rule: "각 거래일 종가로 추천을 계산하고 다음 거래일 시가에 진입합니다.",
      exit_rule: "추천 해제는 다음 거래일 시가에 반영합니다. 비교 모델은 보유 중 stop_loss와 target_1도 확인합니다.",
      reentry_rule: "new_trade_after_signal_returns",
      portfolio_rule: "top_n_per_day_equal_weight",
      price_basis: "next_session_open",
      fees_slippage_included: false,
      window_label: WINDOW_LABELS[window],
      research_note: "현재 공통 종목군을 과거 일봉에 적용한 재생 결과라 편입·상장 생존편향이 남습니다.",
      selection_mode: "date_local_full_universe",
      membership_mode: "current_core_replayed",
      anomaly_history_mode: metadata.meta.anomaly_history_mode || "unavailable_not_scored",
      anomaly_research_note: metadata.meta.anomaly_history_mode === "derived_unverified_scored"
        ? "공매도·대차 과거 조회값을 날짜별로 재계산한 참고 결과이며 공개시각 검증 전에는 자동 승격에 쓰지 않습니다."
        : "날짜별 공매도·대차 이력이 없어 위험 감점을 적용하지 않았습니다.",
    },
    meta: {
      ...metadata.meta,
      base_id: metadata.base_id,
      static_replay: true,
      static_replay_schema_version: metadata.schema_version,
    },
  };
}
