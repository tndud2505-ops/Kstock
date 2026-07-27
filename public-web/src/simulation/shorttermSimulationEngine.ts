import type {
  PublicQualityDetailWeights,
  PublicUserScorePreset,
  PublicUserScoreWeights,
} from "@shared/types/publicSignals";
import type {
  PublicShorttermSimulationBase,
  PublicShorttermSimulationSummary,
  PublicSimulationEquityPoint,
  PublicSimulationModelSummary,
  PublicSimulationQuery,
  PublicSimulationReplayRow,
  PublicSimulationTradeRow,
  PublicSimulationSymbolMeta,
} from "@shared/types/publicSimulation";

const WINDOW_BARS: Record<string, number> = { "3m": 63, "6m": 126, "1y": 252 };
const WINDOW_LABELS: Record<string, string> = { "3m": "3개월", "6m": "6개월", "1y": "1년" };
const SCORE_PRESET_WEIGHTS: Record<string, PublicUserScoreWeights> = {
  default: { rs: 50, chart: 35, quality: 15 },
  rs_focus: { rs: 65, chart: 25, quality: 10 },
  chart_focus: { rs: 35, chart: 50, quality: 15 },
  stability: { rs: 40, chart: 30, quality: 30 },
};
const DEFAULT_QUALITY_WEIGHTS: PublicQualityDetailWeights = { atr: 25, gap20: 25, gap60: 25, vol_ratio: 25 };
const ACTIONABLE_SETUPS = new Set(["pullback", "breakout", "rebound"]);
const DEFAULT_TOP_N = 5;
const TOP_N_MIN = 1;
const TOP_N_MAX = 30;

type ScoreConfig = {
  preset: PublicUserScorePreset;
  mainWeights: PublicUserScoreWeights;
  qualityWeights: PublicQualityDetailWeights;
};

type Candidate = {
  code: string;
  name: string;
  groupKey: string;
  date: string;
  entryScore: number;
  tradeSetup: string;
  close: number;
  high: number;
  low: number;
  stopLoss: number | null;
  target1: number | null;
};

type OpenTrade = Omit<Candidate, "date" | "high" | "low"> & {
  setup: string;
  entryDate: string;
  entryIndex: number;
  entryPrice: number;
};

type CompletedTrade = PublicSimulationTradeRow & {
  entryIndex: number;
  exitIndex: number;
};

function finiteOrNull(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function clampScore(value: unknown, minValue = 0, maxValue = 100) {
  const numeric = finiteOrNull(value);
  return Math.max(minValue, Math.min(maxValue, numeric ?? minValue));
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
  const rounded =
    Math.abs(fraction - 0.5) <= epsilon ? floor + (floor % 2 === 0 ? 0 : 1) : Math.floor(absolute + 0.5);
  return (sign * rounded) / factor;
}

function normalizeWeights<T extends Record<string, number>>(weights: T): T {
  const entries = Object.entries(weights) as Array<[keyof T, number]>;
  const total = entries.reduce((sum, [, value]) => sum + Math.max(0, value), 0);
  if (total <= 0) {
    const even = 100 / Math.max(entries.length, 1);
    return Object.fromEntries(entries.map(([key]) => [key, even])) as T;
  }
  return Object.fromEntries(entries.map(([key, value]) => [key, (Math.max(0, value) / total) * 100])) as T;
}

function normalizedFractions<T extends Record<string, number>>(weights: T): T {
  const normalized = normalizeWeights(weights);
  return Object.fromEntries(Object.entries(normalized).map(([key, value]) => [key, value / 100])) as T;
}

function normalizeWindow(value: string | undefined) {
  const normalized = String(value || "1y").trim().toLowerCase();
  return normalized in WINDOW_BARS ? normalized : "1y";
}

function normalizeTopN(value: number | undefined) {
  const parsed = Number.isFinite(value) ? Math.trunc(value as number) : DEFAULT_TOP_N;
  return Math.max(TOP_N_MIN, Math.min(TOP_N_MAX, parsed || DEFAULT_TOP_N));
}

function normalizeDate(value: string | undefined) {
  const normalized = String(value || "").trim();
  return /^\d{8}$/.test(normalized) ? normalized : "";
}

function normalizePreset(value: PublicUserScorePreset | undefined): PublicUserScorePreset {
  const normalized = String(value || "default").trim().toLowerCase();
  return normalized in SCORE_PRESET_WEIGHTS || normalized === "custom" ? (normalized as PublicUserScorePreset) : "default";
}

function resolveScoreConfig(query: PublicSimulationQuery): ScoreConfig {
  const preset = normalizePreset(query.score_preset);
  const defaults = SCORE_PRESET_WEIGHTS[preset] || SCORE_PRESET_WEIGHTS.default;
  const mainWeights = normalizeWeights({
    rs: clampScore(query.score_weights?.rs ?? defaults.rs),
    chart: clampScore(query.score_weights?.chart ?? defaults.chart),
    quality: clampScore(query.score_weights?.quality ?? defaults.quality),
  });
  const qualityWeights = normalizeWeights({
    atr: clampScore(query.quality_weights?.atr ?? DEFAULT_QUALITY_WEIGHTS.atr),
    gap20: clampScore(query.quality_weights?.gap20 ?? DEFAULT_QUALITY_WEIGHTS.gap20),
    gap60: clampScore(query.quality_weights?.gap60 ?? DEFAULT_QUALITY_WEIGHTS.gap60),
    vol_ratio: clampScore(query.quality_weights?.vol_ratio ?? DEFAULT_QUALITY_WEIGHTS.vol_ratio),
  });
  return { preset, mainWeights, qualityWeights };
}

function qualityComponent(row: PublicSimulationReplayRow, key: keyof PublicQualityDetailWeights) {
  if (key === "atr") {
    const atr = finiteOrNull(row.atr);
    return atr === null || atr <= 0 || atr >= 3 ? 0 : clampScore((1 - atr / 3) * 100);
  }
  if (key === "gap20") {
    const gap20 = finiteOrNull(row.gap20);
    if (gap20 === null) return 0;
    const distance = Math.abs(gap20 - 1.5);
    return distance >= 8 ? 0 : clampScore((1 - distance / 8) * 100);
  }
  if (key === "gap60") {
    const gap60 = finiteOrNull(row.gap60);
    if (gap60 === null || gap60 < -3 || gap60 > 10) return 0;
    return clampScore((1 - Math.abs(gap60 - 2) / 10) * 100);
  }
  const volumeRatio = finiteOrNull(row.vol_ratio);
  if (volumeRatio === null || volumeRatio < 0.5 || volumeRatio > 3) return 0;
  return clampScore((1 - Math.abs(volumeRatio - 1.2) / 1.2) * 100);
}

function customQualityScore(row: PublicSimulationReplayRow, weights: PublicQualityDetailWeights) {
  const fractions = normalizedFractions(weights);
  return roundHalfEven(
    qualityComponent(row, "atr") * fractions.atr +
      qualityComponent(row, "gap20") * fractions.gap20 +
      qualityComponent(row, "gap60") * fractions.gap60 +
      qualityComponent(row, "vol_ratio") * fractions.vol_ratio,
  );
}

function entryScore(row: PublicSimulationReplayRow, meta: PublicSimulationSymbolMeta, config: ScoreConfig) {
  const fractions = normalizedFractions(config.mainWeights);
  const rsScore = finiteOrNull(row.rs_score) ?? meta.rs_score;
  const qualityScore =
    finiteOrNull(row.quality_score) !== null && config.preset === "default"
      ? (row.quality_score as number)
      : customQualityScore(row, config.qualityWeights);
  return roundHalfEven(rsScore * fractions.rs + row.pattern_score * fractions.chart + qualityScore * fractions.quality);
}

function allDates(replays: PublicShorttermSimulationBase["replays"]) {
  return [...new Set(replays.flatMap((replay) => replay.rows.map((row) => row.date)))].sort();
}

function resolveRange(dates: string[], window: string, startDate?: string, endDate?: string): [string, string] {
  if (!dates.length) return ["", ""];
  const defaultStart = dates[Math.max(0, dates.length - WINDOW_BARS[window])];
  const defaultEnd = dates[dates.length - 1];
  let start = normalizeDate(startDate) || defaultStart;
  let end = normalizeDate(endDate) || defaultEnd;
  if (start > end) [start, end] = [end, start];
  const startIndex = dates.findIndex((date) => date >= start);
  const endIndex = [...dates].map((_, index) => index).reverse().find((index) => dates[index] <= end);
  return [dates[startIndex >= 0 ? startIndex : 0], dates[endIndex ?? dates.length - 1]];
}

function rowHigh(row: PublicSimulationReplayRow) {
  return finiteOrNull(row.high) ?? row.close;
}

function rowLow(row: PublicSimulationReplayRow) {
  return finiteOrNull(row.low) ?? row.close;
}

function buildCandidates(
  replays: PublicShorttermSimulationBase["replays"],
  metaByCode: Map<string, PublicSimulationSymbolMeta>,
  industry: string,
  topN: number,
  config: ScoreConfig,
) {
  const candidatesByDate = new Map<string, Map<string, Candidate>>();
  for (const replay of replays) {
    const meta = metaByCode.get(replay.code);
    if (!meta || (industry !== "all" && meta.group_key !== industry)) continue;
    for (const row of replay.rows) {
      if (row.trade_side !== "long" || !ACTIONABLE_SETUPS.has(row.trade_setup) || row.total_score < 55) continue;
      const byCode = candidatesByDate.get(row.date) || new Map<string, Candidate>();
      byCode.set(replay.code, {
        code: replay.code,
        name: meta.name,
        groupKey: meta.group_key,
        date: row.date,
        entryScore: entryScore(row, meta, config),
        tradeSetup: row.trade_setup || "none",
        close: row.close,
        high: rowHigh(row),
        low: rowLow(row),
        stopLoss: finiteOrNull(row.stop_loss),
        target1: finiteOrNull(row.target_1),
      });
      candidatesByDate.set(row.date, byCode);
    }
  }
  const selected = new Map<string, Map<string, Candidate>>();
  for (const [date, candidates] of candidatesByDate) {
    const ranked = [...candidates.values()]
      .sort((left, right) => right.entryScore - left.entryScore || left.code.localeCompare(right.code))
      .slice(0, topN);
    selected.set(date, new Map(ranked.map((candidate) => [candidate.code, candidate])));
  }
  return selected;
}

function closeTrade(model: string, openTrade: OpenTrade, exitDate: string, exitIndex: number, exitPrice: number, exitReason: string): CompletedTrade {
  const holdDays = Math.max(1, exitIndex - openTrade.entryIndex);
  return {
    model,
    code: openTrade.code,
    name: openTrade.name,
    group_key: openTrade.groupKey,
    setup: openTrade.setup,
    entry_date: openTrade.entryDate,
    exit_date: exitDate,
    entry_price: roundHalfEven(openTrade.entryPrice),
    exit_price: roundHalfEven(exitPrice),
    return_pct: roundHalfEven(openTrade.entryPrice ? (exitPrice / openTrade.entryPrice - 1) * 100 : 0),
    hold_days: holdDays,
    exit_reason: exitReason,
    entry_score: roundHalfEven(openTrade.entryScore),
    entryIndex: openTrade.entryIndex,
    exitIndex,
  };
}

function asOpenTrade(candidate: Candidate, index: number): OpenTrade {
  return {
    code: candidate.code,
    name: candidate.name,
    groupKey: candidate.groupKey,
    setup: candidate.tradeSetup,
    entryDate: candidate.date,
    entryIndex: index,
    entryPrice: candidate.close,
    entryScore: candidate.entryScore,
    tradeSetup: candidate.tradeSetup,
    close: candidate.close,
    stopLoss: candidate.stopLoss,
    target1: candidate.target1,
  };
}

function lifecycleTrades(dates: string[], rowsByCode: Map<string, Map<string, PublicSimulationReplayRow>>, selected: Map<string, Map<string, Candidate>>) {
  const trades: CompletedTrade[] = [];
  const active = new Map<string, OpenTrade>();
  dates.forEach((date, index) => {
    const selectedToday = selected.get(date) || new Map<string, Candidate>();
    for (const code of [...active.keys()].sort()) {
      if (selectedToday.has(code)) continue;
      const row = rowsByCode.get(code)?.get(date);
      const openTrade = active.get(code);
      if (!row || !openTrade) continue;
      active.delete(code);
      trades.push(closeTrade("recommendation_lifecycle", openTrade, date, index, row.close, "signal_clear"));
    }
    for (const candidate of selectedToday.values()) {
      if (!active.has(candidate.code)) active.set(candidate.code, asOpenTrade(candidate, index));
    }
  });
  const lastDate = dates[dates.length - 1];
  if (lastDate) {
    for (const code of [...active.keys()].sort()) {
      const row = rowsByCode.get(code)?.get(lastDate);
      const openTrade = active.get(code);
      if (!row || !openTrade) continue;
      active.delete(code);
      trades.push(closeTrade("recommendation_lifecycle", openTrade, lastDate, dates.length - 1, row.close, "window_end"));
    }
  }
  return trades;
}

function planGuardTrades(dates: string[], rowsByCode: Map<string, Map<string, PublicSimulationReplayRow>>, selected: Map<string, Map<string, Candidate>>) {
  const trades: CompletedTrade[] = [];
  const active = new Map<string, OpenTrade>();
  const awaitingReset = new Set<string>();
  dates.forEach((date, index) => {
    const selectedToday = selected.get(date) || new Map<string, Candidate>();
    for (const code of [...active.keys()].sort()) {
      const row = rowsByCode.get(code)?.get(date);
      const openTrade = active.get(code);
      if (!row || !openTrade) continue;
      if (openTrade.stopLoss !== null && rowLow(row) <= openTrade.stopLoss) {
        active.delete(code);
        trades.push(closeTrade("recommendation_plan_guard", openTrade, date, index, openTrade.stopLoss, "stop_loss"));
        awaitingReset.add(code);
        continue;
      }
      if (openTrade.target1 !== null && rowHigh(row) >= openTrade.target1) {
        active.delete(code);
        trades.push(closeTrade("recommendation_plan_guard", openTrade, date, index, openTrade.target1, "target_1"));
        awaitingReset.add(code);
      }
    }
    for (const code of awaitingReset) if (!selectedToday.has(code)) awaitingReset.delete(code);
    for (const code of [...active.keys()].sort()) {
      if (selectedToday.has(code)) continue;
      const row = rowsByCode.get(code)?.get(date);
      const openTrade = active.get(code);
      if (!row || !openTrade) continue;
      active.delete(code);
      trades.push(closeTrade("recommendation_plan_guard", openTrade, date, index, row.close, "signal_clear"));
    }
    for (const candidate of selectedToday.values()) {
      if (!active.has(candidate.code) && !awaitingReset.has(candidate.code)) active.set(candidate.code, asOpenTrade(candidate, index));
    }
  });
  const lastDate = dates[dates.length - 1];
  if (lastDate) {
    for (const code of [...active.keys()].sort()) {
      const row = rowsByCode.get(code)?.get(lastDate);
      const openTrade = active.get(code);
      if (!row || !openTrade) continue;
      active.delete(code);
      trades.push(closeTrade("recommendation_plan_guard", openTrade, lastDate, dates.length - 1, row.close, "window_end"));
    }
  }
  return trades;
}

function equityCurve(trades: CompletedTrade[], dates: string[], rowsByCode: Map<string, Map<string, PublicSimulationReplayRow>>) {
  if (!trades.length || !dates.length) return { curve: [] as PublicSimulationEquityPoint[], maxDrawdown: 0 };
  const curve: PublicSimulationEquityPoint[] = [];
  let equity = 1;
  let peak = 1;
  let maxDrawdown = 0;
  dates.forEach((date, index) => {
    if (index === 0) {
      curve.push({ date, daily_return_pct: 0, cumulative_return_pct: 0, open_position_count: 0 });
      return;
    }
    const previousDate = dates[index - 1];
    const returns: number[] = [];
    for (const trade of trades) {
      if (!(trade.entryIndex < index && index <= trade.exitIndex)) continue;
      const current = rowsByCode.get(trade.code)?.get(date);
      const previous = rowsByCode.get(trade.code)?.get(previousDate);
      if (!current || !previous || previous.close === 0) continue;
      returns.push(current.close / previous.close - 1);
    }
    const dailyReturn = returns.length ? returns.reduce((sum, value) => sum + value, 0) / returns.length : 0;
    equity *= 1 + dailyReturn;
    peak = Math.max(peak, equity);
    const drawdown = peak ? (equity / peak - 1) * 100 : 0;
    maxDrawdown = Math.min(maxDrawdown, drawdown);
    curve.push({
      date,
      daily_return_pct: roundHalfEven(dailyReturn * 100),
      cumulative_return_pct: roundHalfEven((equity - 1) * 100),
      open_position_count: returns.length,
    });
  });
  return { curve, maxDrawdown: roundHalfEven(maxDrawdown) };
}

function summarizeModel(trades: CompletedTrade[], dates: string[], rowsByCode: Map<string, Map<string, PublicSimulationReplayRow>>): PublicSimulationModelSummary {
  const plainTrades = trades.map(({ entryIndex: _entryIndex, exitIndex: _exitIndex, ...trade }) => trade);
  if (!trades.length) {
    return { cumulative_return_pct: 0, max_drawdown_pct: 0, win_rate_pct: 0, average_trade_return_pct: 0, median_hold_days: 0, trade_count: 0, equity_curve: [], trade_rows: plainTrades };
  }
  const returns = trades.map((trade) => trade.return_pct);
  const holds = trades.map((trade) => trade.hold_days).sort((left, right) => left - right);
  const midpoint = Math.floor(holds.length / 2);
  const median = holds.length % 2 ? holds[midpoint] : (holds[midpoint - 1] + holds[midpoint]) / 2;
  const { curve, maxDrawdown } = equityCurve(trades, dates, rowsByCode);
  const cumulative = curve.length ? curve[curve.length - 1]?.cumulative_return_pct ?? 0 : roundHalfEven(returns.reduce((sum, value) => sum + value, 0));
  return {
    cumulative_return_pct: roundHalfEven(cumulative),
    max_drawdown_pct: maxDrawdown,
    win_rate_pct: roundHalfEven((returns.filter((value) => value > 0).length / trades.length) * 100, 2),
    average_trade_return_pct: roundHalfEven(returns.reduce((sum, value) => sum + value, 0) / returns.length),
    median_hold_days: Math.trunc(median),
    trade_count: trades.length,
    equity_curve: curve,
    trade_rows: plainTrades,
  };
}

export function summarizeShorttermSimulationBase(base: PublicShorttermSimulationBase, query: PublicSimulationQuery = {}): PublicShorttermSimulationSummary {
  const window = normalizeWindow(query.window);
  const industry = String(query.industry || "all").trim() || "all";
  const topN = normalizeTopN(query.top_n);
  const scoreConfig = resolveScoreConfig(query);
  const metaByCode = new Map(base.symbol_meta.map((item) => [item.code, item]));
  const replays = base.replays
    .map((replay) => ({ ...replay, rows: replay.rows.slice(-WINDOW_BARS[window]) }))
    .filter((replay) => replay.rows.length > 0);
  const datesBeforeRange = allDates(replays);
  const [startDate, endDate] = resolveRange(datesBeforeRange, window, query.start_date, query.end_date);
  const scopedReplays = replays
    .map((replay) => ({ ...replay, rows: replay.rows.filter((row) => row.date >= startDate && row.date <= endDate) }))
    .filter((replay) => replay.rows.length > 0);
  const dates = allDates(scopedReplays);
  const rowsByCode = new Map(scopedReplays.map((replay) => [replay.code, new Map(replay.rows.map((row) => [row.date, row]))]));
  const selected = buildCandidates(scopedReplays, metaByCode, industry, topN, scoreConfig);
  const lifecycle = lifecycleTrades(dates, rowsByCode, selected);
  const planGuard = planGuardTrades(dates, rowsByCode, selected);
  const lifecycleSummary = summarizeModel(lifecycle, dates, rowsByCode);
  const planGuardSummary = summarizeModel(planGuard, dates, rowsByCode);
  const industryOptions = [{ key: "all", label: "전체 산업군" }];
  const seenGroups = new Set<string>();
  for (const item of [...metaByCode.values()].sort((left, right) => left.group_key.localeCompare(right.group_key) || left.code.localeCompare(right.code))) {
    if (item.group_key && !seenGroups.has(item.group_key)) {
      seenGroups.add(item.group_key);
      industryOptions.push({ key: item.group_key, label: item.group_key });
    }
  }
  return {
    filters: {
      window,
      industry,
      top_n: topN,
      start_date: startDate,
      end_date: endDate,
      available_start_date: datesBeforeRange[0] || "",
      available_end_date: datesBeforeRange[datesBeforeRange.length - 1] || "",
      date_options: datesBeforeRange,
      score_preset: scoreConfig.preset,
      score_weights: Object.fromEntries(Object.entries(scoreConfig.mainWeights).map(([key, value]) => [key, roundHalfEven(value)])) as PublicUserScoreWeights,
      quality_weights: Object.fromEntries(Object.entries(scoreConfig.qualityWeights).map(([key, value]) => [key, roundHalfEven(value)])) as PublicQualityDetailWeights,
      window_options: Object.entries(WINDOW_LABELS).map(([key, label]) => ({ key, label })),
      industry_options: industryOptions,
      top_n_min: TOP_N_MIN,
      top_n_max: TOP_N_MAX,
    },
    coverage: {
      source_symbols: base.meta.included_bullish_count,
      simulated_symbols: scopedReplays.length,
      excluded_symbols: base.meta.excluded_row_count,
      recommendation_episodes: lifecycle.length,
      completed_trades: lifecycle.length,
    },
    models: { recommendation_lifecycle: lifecycleSummary, recommendation_plan_guard: planGuardSummary },
    trade_rows: lifecycleSummary.trade_rows,
    methodology: {
      entry_rule: "추천 조건을 다시 계산했을 때 bullish 추천이 새로 생긴 날 종가에 진입합니다.",
      exit_rule: "메인 모델은 추천이 풀린 날 종가에 청산합니다. 비교 모델은 stop_loss, target_1, 추천 해제 중 먼저 오는 조건으로 청산합니다.",
      reentry_rule: "new_trade_after_signal_returns",
      portfolio_rule: "top_n_per_day_equal_weight",
      price_basis: "same_day_close",
      fees_slippage_included: false,
      window_label: WINDOW_LABELS[window],
      research_note: "과거 실제 공개 추천 기록이 아니라, 과거 일봉에 현재 추천 로직을 다시 계산한 재생 결과입니다.",
    },
    meta: {
      snapshot_scanned_at: base.meta.snapshot_scanned_at,
      static_replay: true,
      static_replay_schema_version: base.schema_version,
      simulation_filter_version: base.meta.simulation_filter_version,
      raw_row_count: base.meta.raw_row_count,
      raw_bullish_count: base.meta.raw_bullish_count,
      included_row_count: base.meta.included_row_count,
      included_bullish_count: base.meta.included_bullish_count,
      excluded_row_count: base.meta.excluded_row_count,
      excluded_bullish_count: base.meta.excluded_bullish_count,
    },
  };
}
