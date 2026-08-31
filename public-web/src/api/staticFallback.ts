import type { PublicLongTermBoard, PublicLongTermEvidence, PublicLongTermTaxonomy, PublicLongTermThemeMap } from "@shared/types/publicLongterm";
import type { PublicAnomalySummary } from "@shared/types/publicAnomaly";
import type { PublicParameterDefaults } from "@shared/types/publicParameters";
import type { PublicCandidateWeightPolicy, PublicShorttermSimulationSummary } from "@shared/types/publicSimulation";
import type { PublicScannerSnapshot, PublicSignalRow } from "@shared/types/publicSignals";
import type { PublicStockChart, PublicStockDetail } from "@shared/types/publicStocks";
import type { RsLeadLagIndustryDetail, RsLeadLagManifest } from "@shared/types/rsLeadLag";

type StaticPayload =
  | PublicAnomalySummary
  | PublicScannerSnapshot
  | PublicSignalRow[]
  | PublicShorttermSimulationSummary
  | PublicCandidateWeightPolicy
  | PublicParameterDefaults
  | PublicLongTermBoard
  | PublicLongTermTaxonomy
  | PublicLongTermThemeMap
  | PublicLongTermEvidence
  | PublicStockDetail
  | PublicStockChart
  | RsLeadLagManifest
  | RsLeadLagIndustryDetail;

type StaticReleaseManifest = {
  stock_exports?: Array<{ code?: string | null }>;
};

const STATIC_ENDPOINTS: Record<string, string> = {
  "/api/anomaly/summary": "/data/anomaly-summary.json",
  "/api/scan/snapshot": "/data/scan-snapshot.json",
  "/api/rs/analysis": "/data/rs-analysis.json",
  "/api/simulation/shortterm/summary": "/data/shortterm-simulation-summary.json",
  "/api/longterm/summary": "/data/longterm-summary.json",
  "/api/longterm/taxonomy": "/data/longterm-taxonomy.json",
  "/api/longterm/theme-map": "/data/longterm-theme-map.json",
  "/api/longterm/evidence": "/data/longterm-evidence.json",
};

function normalizePath(path: string) {
  const rawPath = path.startsWith("http") ? new URL(path).pathname + new URL(path).search : path;
  const [pathname] = rawPath.split("?");
  return pathname.replace(/\/+$/, "") || "/";
}

function canUseStaticSimulationSummary(path: string) {
  const rawPath = path.startsWith("http") ? new URL(path).pathname + new URL(path).search : path;
  const [pathname, search = ""] = rawPath.split("?");
  if (pathname.replace(/\/+$/, "") !== "/api/simulation/shortterm/summary") return true;
  const params = new URLSearchParams(search);
  const fixedPairs: Array<[string, string]> = [
    ["window", "1m"],
    ["industry", "all"],
    ["top_n", "5"],
    ["min_total_score", "55"],
  ];
  for (const [key, value] of fixedPairs) {
    const current = params.get(key);
    if (current !== null && current !== value) return false;
  }
  const allowedKeys = new Set([
    ...fixedPairs.map(([key]) => key),
    "score_preset",
    "rs_weight",
    "chart_weight",
    "quality_weight",
    "quality_atr_weight",
    "quality_gap20_weight",
    "quality_gap60_weight",
    "quality_vol_ratio_weight",
    "anomaly_max_penalty",
    "anomaly_short_today_weight",
    "anomaly_short_5d_weight",
    "anomaly_short_flow_weight",
    "anomaly_short_value_ratio_weight",
    "anomaly_short_value_spike_weight",
    "anomaly_risk_range_scale",
  ]);
  for (const key of params.keys()) {
    if (!allowedKeys.has(key)) return false;
  }
  return [null, "default", "custom"].includes(params.get("score_preset"));
}

type StaticAnomalyProfile = {
  maxPenalty: number;
  shortTodayWeight: number;
  shortFiveDayWeight: number;
  shortTwentyDayWeight: number;
  shortFlowWeight: number;
  shortValueRatioWeight: number;
  shortValueSpikeWeight: number;
  riskRangeScale: number;
};

const DEFAULT_STATIC_ANOMALY_PROFILE: StaticAnomalyProfile = {
  maxPenalty: 10,
  shortTodayWeight: 50,
  shortFiveDayWeight: 30,
  shortTwentyDayWeight: 20,
  shortFlowWeight: 85,
  shortValueRatioWeight: 15,
  shortValueSpikeWeight: 15,
  riskRangeScale: 1,
};

function finiteNumber(value: unknown) {
  if (value === null || value === undefined || value === "") return null;
  const parsed = typeof value === "number" ? value : Number(value);
  return Number.isFinite(parsed) ? parsed : null;
}

function requestedStaticAnomalyProfile(params: URLSearchParams): StaticAnomalyProfile | null {
  const valueOrDefault = (key: string, fallback: number) => {
    const raw = params.get(key);
    return raw === null ? fallback : finiteNumber(raw);
  };
  const maxPenalty = valueOrDefault("anomaly_max_penalty", DEFAULT_STATIC_ANOMALY_PROFILE.maxPenalty);
  const shortTodayWeight = valueOrDefault("anomaly_short_today_weight", DEFAULT_STATIC_ANOMALY_PROFILE.shortTodayWeight);
  const shortFiveDayWeight = valueOrDefault("anomaly_short_5d_weight", DEFAULT_STATIC_ANOMALY_PROFILE.shortFiveDayWeight);
  const shortFlowWeight = valueOrDefault("anomaly_short_flow_weight", DEFAULT_STATIC_ANOMALY_PROFILE.shortFlowWeight);
  const shortValueRatioWeight = valueOrDefault("anomaly_short_value_ratio_weight", DEFAULT_STATIC_ANOMALY_PROFILE.shortValueRatioWeight);
  const shortValueSpikeWeight = valueOrDefault("anomaly_short_value_spike_weight", DEFAULT_STATIC_ANOMALY_PROFILE.shortValueSpikeWeight);
  const riskRangeScale = valueOrDefault("anomaly_risk_range_scale", DEFAULT_STATIC_ANOMALY_PROFILE.riskRangeScale);
  if (
    maxPenalty === null
    || shortTodayWeight === null
    || shortFiveDayWeight === null
    || shortFlowWeight === null
    || shortValueRatioWeight === null
    || shortValueSpikeWeight === null
    || riskRangeScale === null
    || maxPenalty < 0
    || maxPenalty > 10
    || shortTodayWeight < 0
    || shortTodayWeight > 100
    || shortFiveDayWeight < 0
    || shortFiveDayWeight > 100
    || shortFlowWeight < 0
    || shortFlowWeight > 100
    || shortValueRatioWeight < 0
    || shortValueRatioWeight > 100
    || shortValueSpikeWeight < 0
    || shortValueSpikeWeight > 100
    || shortValueRatioWeight + shortValueSpikeWeight > 100
    || shortTodayWeight + shortFiveDayWeight > 100
    || ![0.8, 1, 1.2].includes(riskRangeScale)
  ) return null;
  const shortTwentyDayWeight = 100 - shortTodayWeight - shortFiveDayWeight;
  if (shortTwentyDayWeight < 0) return null;
  return {
    maxPenalty,
    shortTodayWeight,
    shortFiveDayWeight,
    shortTwentyDayWeight,
    shortFlowWeight,
    shortValueRatioWeight,
    shortValueSpikeWeight,
    riskRangeScale,
  };
}

function artifactStaticAnomalyProfile(payload: PublicShorttermSimulationSummary): StaticAnomalyProfile | null {
  const maxPenalty = finiteNumber(payload.filters?.anomaly_risk_weights?.max_penalty)
    ?? DEFAULT_STATIC_ANOMALY_PROFILE.maxPenalty;
  const scoreParameters = payload.filters?.anomaly_score_parameters;
  const scoringVersion = String(payload.meta?.anomaly_scoring_version || "").trim();
  const usesValueEvidence = scoringVersion === "short-value-loan-composite-risk-v3";
  if (!scoreParameters) {
    return usesValueEvidence
      ? null
      : {
          ...DEFAULT_STATIC_ANOMALY_PROFILE,
          maxPenalty,
          shortValueRatioWeight: 0,
          shortValueSpikeWeight: 0,
        };
  }
  const shortTodayWeight = finiteNumber(scoreParameters.short_window_weights?.short_today);
  const shortFiveDayWeight = finiteNumber(scoreParameters.short_window_weights?.short_5d);
  const shortTwentyDayWeight = finiteNumber(scoreParameters.short_window_weights?.short_20d);
  const shortFlowWeight = finiteNumber(scoreParameters.composite_weights?.short_flow);
  const loanBalanceWeight = finiteNumber(scoreParameters.composite_weights?.loan_balance);
  const shortValueRatioWeight = usesValueEvidence
    ? finiteNumber(scoreParameters.short_evidence_weights?.trade_value_ratio)
    : 0;
  const shortValueSpikeWeight = usesValueEvidence
    ? finiteNumber(scoreParameters.short_evidence_weights?.trade_value_spike)
    : 0;
  const shortVolumeFlowWeight = usesValueEvidence
    ? finiteNumber(scoreParameters.short_evidence_weights?.volume_ratio_flow)
    : 100;
  const shortStart = finiteNumber(scoreParameters.short_ratio_risk_start_pct);
  const shortFull = finiteNumber(scoreParameters.short_ratio_risk_full_pct);
  const loanStart = finiteNumber(scoreParameters.loan_change_risk_start_pct);
  const loanFull = finiteNumber(scoreParameters.loan_change_risk_full_pct);
  const valueRatioStart = finiteNumber(scoreParameters.short_value_ratio_risk_start_pct);
  const valueRatioFull = finiteNumber(scoreParameters.short_value_ratio_risk_full_pct);
  const valueMultipleStart = finiteNumber(scoreParameters.short_value_multiple_risk_start);
  const valueMultipleFull = finiteNumber(scoreParameters.short_value_multiple_risk_full);
  if (
    shortTodayWeight === null
    || shortFiveDayWeight === null
    || shortTwentyDayWeight === null
    || shortFlowWeight === null
    || loanBalanceWeight === null
    || shortVolumeFlowWeight === null
    || shortValueRatioWeight === null
    || shortValueSpikeWeight === null
    || shortVolumeFlowWeight < 0
    || shortValueRatioWeight < 0
    || shortValueSpikeWeight < 0
    || shortStart === null
    || shortFull === null
    || loanStart === null
    || loanFull === null
    || Math.abs(shortStart - 10) > 0.001
    || Math.abs(loanStart - 10) > 0.001
    || Math.abs(shortTodayWeight + shortFiveDayWeight + shortTwentyDayWeight - 100) > 0.001
    || Math.abs(shortFlowWeight + loanBalanceWeight - 100) > 0.001
    || Math.abs(shortVolumeFlowWeight + shortValueRatioWeight + shortValueSpikeWeight - 100) > 0.001
  ) return null;
  const shortScale = (shortFull - shortStart) / 30;
  const loanScale = (loanFull - loanStart) / 40;
  if (Math.abs(shortScale - loanScale) > 0.001) return null;
  if (usesValueEvidence) {
    if (
      valueRatioStart === null
      || valueRatioFull === null
      || valueMultipleStart === null
      || valueMultipleFull === null
      || Math.abs(valueRatioStart - 10) > 0.001
      || Math.abs(valueMultipleStart - 2) > 0.001
      || Math.abs((valueRatioFull - valueRatioStart) / 30 - shortScale) > 0.001
      || Math.abs((valueMultipleFull - valueMultipleStart) / 4 - shortScale) > 0.001
    ) return null;
  }
  return {
    maxPenalty,
    shortTodayWeight,
    shortFiveDayWeight,
    shortTwentyDayWeight,
    shortFlowWeight,
    shortValueRatioWeight,
    shortValueSpikeWeight,
    riskRangeScale: shortScale,
  };
}

function staticAnomalyProfilesMatch(left: StaticAnomalyProfile, right: StaticAnomalyProfile) {
  return (Object.keys(left) as Array<keyof StaticAnomalyProfile>).every(
    (key) => Math.abs(left[key] - right[key]) <= 0.001,
  );
}

export function markStaticSimulationSummary(
  payload: PublicShorttermSimulationSummary | null,
  path: string,
): PublicShorttermSimulationSummary | null {
  if (!payload || !canUseStaticSimulationSummary(path)) return null;
  const rawPath = path.startsWith("http") ? new URL(path).pathname + new URL(path).search : path;
  const params = new URLSearchParams(rawPath.split("?")[1] || "");
  const requestedWindow = params.get("window") || "1m";
  if (payload.filters?.window !== requestedWindow) return null;
  const requestedMinTotalScore = Number(params.get("min_total_score") || "55");
  if ((payload.filters?.min_total_score ?? 55) !== requestedMinTotalScore) return null;
  const requestedPreset = params.get("score_preset") || "default";
  if (payload.filters?.score_preset !== requestedPreset) return null;
  if (requestedPreset === "custom") {
    const expectedWeights = payload.filters.score_weights;
    const expectedQualityWeights = payload.filters.quality_weights;
    const requestedWeights = {
      rs: Number(params.get("rs_weight")),
      chart: Number(params.get("chart_weight")),
      quality: Number(params.get("quality_weight")),
    };
    const requestedQualityWeights = {
      atr: Number(params.get("quality_atr_weight")),
      gap20: Number(params.get("quality_gap20_weight")),
      gap60: Number(params.get("quality_gap60_weight")),
      vol_ratio: Number(params.get("quality_vol_ratio_weight")),
    };
    if (JSON.stringify(requestedWeights) !== JSON.stringify(expectedWeights)) return null;
    if (JSON.stringify(requestedQualityWeights) !== JSON.stringify(expectedQualityWeights)) return null;
  }
  const requestedAnomalyProfile = requestedStaticAnomalyProfile(params);
  const artifactAnomalyProfile = artifactStaticAnomalyProfile(payload);
  const scoringVersion = String(payload.meta?.anomaly_scoring_version || "").trim();
  const effectiveRequestedAnomalyProfile = requestedAnomalyProfile
    && scoringVersion !== "short-value-loan-composite-risk-v3"
    ? {
        ...requestedAnomalyProfile,
        shortValueRatioWeight: 0,
        shortValueSpikeWeight: 0,
      }
    : requestedAnomalyProfile;
  if (
    !effectiveRequestedAnomalyProfile
    || !artifactAnomalyProfile
    || !staticAnomalyProfilesMatch(effectiveRequestedAnomalyProfile, artifactAnomalyProfile)
  ) return null;
  return {
    ...payload,
    meta: {
      ...(payload.meta || {}),
      static_fallback: true,
      static_fallback_limited: false,
    },
  };
}

const LONGTERM_GROUP_ALIASES: Record<string, string> = {
  "ai infrastructure": "ai_infrastructure",
  "ai 인프라": "ai_infrastructure",
  ai_infrastructure: "ai_infrastructure",
  "방산": "defense",
};

function normalizePublicGroupKey(value: string | null | undefined) {
  const text = String(value || "").trim();
  if (!text) return "";
  const normalized = text.replace(/[-/]+/g, " ").trim().toLowerCase();
  const key = normalized.replace(/\s+/g, "_");
  return /^unclassified_\d{6}$/.test(key) ? "other" : key;
}

function buildLongtermGroupBridge(board: PublicLongTermBoard | null | undefined) {
  const bridge = new Map<string, string>();
  for (const candidate of board?.candidates || []) {
    const code = String(candidate.code || "").trim();
    if (!code || bridge.has(code)) continue;
    const bridgedGroup = normalizePublicGroupKey(candidate.group_key);
    const resolved = (bridgedGroup && !["other", "ungrouped", "none"].includes(bridgedGroup) && bridgedGroup) || "";
    if (resolved) bridge.set(code, resolved);
  }
  return bridge;
}

function bridgeSignalRow(row: PublicSignalRow, bridge: Map<string, string>): PublicSignalRow {
  const current = normalizePublicGroupKey(row.group_key);
  if (current && !["other", "ungrouped", "none"].includes(current)) {
    return current === row.group_key ? row : { ...row, group_key: current };
  }
  const bridged = bridge.get(String(row.code || "").trim());
  if (!bridged) return current === "other" && row.group_key !== "other" ? { ...row, group_key: "other" } : row;
  return { ...row, group_key: bridged };
}

function bridgeScannerSnapshotWithLongtermGroups(snapshot: PublicScannerSnapshot, board: PublicLongTermBoard | null | undefined): PublicScannerSnapshot {
  const bridge = buildLongtermGroupBridge(board);
  const rows = (snapshot.rows || []).map((row) => bridgeSignalRow(row, bridge));
  const groupKeys: string[] = [];
  for (const row of rows) {
    const value = String(row.group_key || "").trim();
    if (value && !groupKeys.includes(value)) groupKeys.push(value);
  }
  const existingIndustryOptions = snapshot.filters?.industry_options || [];
  const industryOptions = [...existingIndustryOptions];
  for (const groupKey of groupKeys) {
    if (!industryOptions.includes(groupKey)) industryOptions.push(groupKey);
  }
  return {
    ...snapshot,
    rows,
    filters: {
      ...(snapshot.filters || {}),
      group_keys: groupKeys,
      industry_options: industryOptions,
    },
  };
}

async function fetchStaticJson<T>(path: string): Promise<T | null> {
  try {
    const response = await fetch(path, { headers: { Accept: "application/json" } });
    if (!response.ok) return null;
    const text = (await response.text()).replace(/^\uFEFF/, "");
    return JSON.parse(text) as T;
  } catch {
    return null;
  }
}

export function loadStaticCandidateWeightPolicy() {
  return fetchStaticJson<PublicCandidateWeightPolicy>("/data/candidate-weight-policy.json");
}

export function loadStaticParameterDefaults() {
  return fetchStaticJson<PublicParameterDefaults>("/data/parameter-defaults.json");
}

const ANOMALY_SOURCE_API_IDS_BY_VERSION: Record<string, string[]> = {
  "kiwoom-rest-anomaly-v1": ["ka90012", "ka20068", "ka10014"],
  "kiwoom-rest-anomaly-v2": ["ka90012", "ka20068", "ka10014"],
  "kiwoom-rest-anomaly-v3": ["ka90012", "ka20068", "ka10014", "ka10015"],
};
const ANOMALY_RISK_POLICY_BY_VERSION: Record<string, string> = {
  "kiwoom-rest-anomaly-v2": "short-loan-composite-risk-v2",
  "kiwoom-rest-anomaly-v3": "short-value-loan-composite-risk-v3",
};
const LEGACY_V1_RISK_POLICY_VERSIONS = new Set([
  "",
  "short-flow-risk-score-v3",
  "short-loan-composite-risk-v1",
]);
const SHORT_VALUE_EVIDENCE_FIELDS = [
  "short_trade_value_krw",
  "short_trade_value_ratio",
  "short_trade_value_40d_avg_krw",
  "short_trade_value_40d_multiple",
  "short_avg_price_krw",
] as const;

const SHORT_VALUE_OBSERVATION_FIELDS = [
  "short_trade_value_krw",
  "short_trade_value_ratio",
  "short_trade_value_40d_avg_krw",
  "short_trade_value_40d_multiple",
  "short_avg_price_krw",
] as const;

function hasValidShortValueObservations(value: unknown) {
  if (!value || typeof value !== "object") return false;
  const row = value as Record<string, unknown>;
  if (!SHORT_VALUE_OBSERVATION_FIELDS.every((field) => Object.prototype.hasOwnProperty.call(row, field))) {
    return false;
  }
  const nonNegativeFields = [
    "short_trade_value_krw",
    "short_trade_value_40d_avg_krw",
    "short_trade_value_40d_multiple",
    "short_avg_price_krw",
  ] as const;
  for (const field of nonNegativeFields) {
    const raw = row[field];
    if (raw !== null && (typeof raw !== "number" || !Number.isFinite(raw) || raw < 0)) return false;
  }
  const ratio = row.short_trade_value_ratio;
  return ratio === null
    || (typeof ratio === "number" && Number.isFinite(ratio) && ratio >= 0 && ratio <= 100);
}

export function isPublishableAnomalySummary(value: unknown): value is PublicAnomalySummary {
  if (!value || typeof value !== "object") return false;
  const payload = value as Partial<PublicAnomalySummary> & Record<string, unknown>;
  const snapshot = payload.snapshot;
  if (!snapshot || snapshot.source !== "kiwoom_rest" || snapshot.freshness_status !== "fresh") return false;
  const expectedApiIds = ANOMALY_SOURCE_API_IDS_BY_VERSION[snapshot.calculation_version];
  const expectedRiskPolicy = ANOMALY_RISK_POLICY_BY_VERSION[snapshot.calculation_version];
  if (
    !expectedApiIds ||
    !Array.isArray(snapshot.source_api_ids) ||
    snapshot.source_api_ids.length !== expectedApiIds.length ||
    !expectedApiIds.every((apiId, index) => snapshot.source_api_ids[index] === apiId)
  ) {
    return false;
  }
  const collectedAt = Date.parse(snapshot.collected_at);
  const asOfDate = Date.parse(`${snapshot.as_of_date}T00:00:00+09:00`);
  const now = Date.now();
  const hour = 60 * 60 * 1000;
  const day = 24 * hour;
  if (!Number.isFinite(collectedAt) || collectedAt > now + hour || now - collectedAt > 96 * hour) return false;
  if (!Number.isFinite(asOfDate) || asOfDate > now + day || now - asOfDate > 10 * day) return false;
  if (
    !Number.isInteger(snapshot.universe_count) ||
    snapshot.universe_count <= 0 ||
    !Number.isInteger(snapshot.collected_count) ||
    !Number.isInteger(snapshot.excluded_count) ||
    snapshot.collected_count + snapshot.excluded_count !== snapshot.universe_count
  ) {
    return false;
  }
  if (
    !Array.isArray(payload.loan_pressure) ||
    payload.loan_pressure.length === 0 ||
    !Array.isArray(payload.short_pressure) ||
    payload.short_pressure.length === 0
  ) {
    return false;
  }
  if (snapshot.calculation_version === "kiwoom-rest-anomaly-v1") {
    if (Array.isArray(payload.risk_pressure)) return false;
    if (payload.short_pressure.some((row) => {
      const policy = String(row.risk_policy_version || "");
      return !LEGACY_V1_RISK_POLICY_VERSIONS.has(policy)
        || row.net_short_component_status === "observed"
        || SHORT_VALUE_EVIDENCE_FIELDS.some((field) => Object.prototype.hasOwnProperty.call(row, field));
    })) return false;
  }
  if (["kiwoom-rest-anomaly-v2", "kiwoom-rest-anomaly-v3"].includes(snapshot.calculation_version)) {
    if (!Array.isArray(payload.risk_pressure) || payload.risk_pressure.length !== snapshot.universe_count) {
      return false;
    }
    const riskCodes = new Set<string>();
    for (const row of payload.risk_pressure) {
      if (!row || !/^\d{6}$/.test(row.code) || riskCodes.has(row.code)) return false;
      riskCodes.add(row.code);
      const scoreValid = row.anomaly_risk_score === null
        || (typeof row.anomaly_risk_score === "number"
          && Number.isFinite(row.anomaly_risk_score)
          && row.anomaly_risk_score >= 0
          && row.anomaly_risk_score <= 100);
      if (!scoreValid || (row.anomaly_risk_score === null) !== (row.short_component_status === "missing")) {
        return false;
      }
      if (!["observed", "missing"].includes(row.short_component_status || "")) return false;
      if (!["observed", "not_collected"].includes(row.loan_component_status || "")) return false;
      if (row.net_short_component_status !== "not_collected") return false;
      if (row.net_short_balance_ratio !== null || row.net_short_balance_change_5d_pct !== null) return false;
      if (!expectedRiskPolicy || row.risk_policy_version !== expectedRiskPolicy) return false;
      if (snapshot.calculation_version === "kiwoom-rest-anomaly-v3") {
        if (!hasValidShortValueObservations(row)) return false;
      }
    }
  }
  if (
    expectedRiskPolicy
    && payload.short_pressure.some((row) => row.risk_policy_version !== expectedRiskPolicy)
  ) return false;
  if (
    snapshot.calculation_version === "kiwoom-rest-anomaly-v3"
    && !payload.short_pressure.every((row) => hasValidShortValueObservations(row))
  ) return false;
  const serialized = JSON.stringify(payload);
  return !serialized.includes('"news"') && !serialized.includes('"short_balance_ratio"');
}

function filterSignals(path: string, snapshot: PublicScannerSnapshot): PublicSignalRow[] | null {
  const rows = snapshot.rows || [];
  if (path === "/api/scan/results") return rows;
  if (path === "/api/signals/bullish") return rows.filter((row) => row.signal_state === "BULLISH_CANDIDATE");
  if (path === "/api/signals/bearish") return rows.filter((row) => row.signal_state === "BEARISH_WATCH");
  if (path === "/api/signals/breakdown") return rows.filter((row) => row.signal_state === "BREAKDOWN");
  return null;
}

function searchSignals(originalPath: string, snapshot: PublicScannerSnapshot): PublicSignalRow[] | null {
  if (!normalizePath(originalPath).startsWith("/api/signals/search")) return null;
  const params = new URLSearchParams(originalPath.split("?")[1] || "");
  const keyword = (params.get("keyword") || "").trim().toLowerCase();
  if (!keyword) return snapshot.rows || [];
  return (snapshot.rows || []).filter((row) =>
    [row.code, row.name, row.group_key, row.pattern_name, row.reason, ...(row.signal_reasons || [])]
      .join(" ")
      .toLowerCase()
      .includes(keyword),
  );
}
function numberOrNull(value: number | null | undefined) {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function foreignAvgLevelsFromSignalRow(row: PublicSignalRow | null | undefined) {
  if (row?.foreign_avg_method !== "gross_foreign_buy_vwap_v1") return null;
  const levels = {
    "5d": numberOrNull(row?.foreign_avg_5),
    "20d": numberOrNull(row?.foreign_avg_20),
    "40d": numberOrNull(row?.foreign_avg_40),
  };
  return Object.values(levels).some((value) => value !== null) ? levels : null;
}

async function loadStaticScannerSnapshot() {
  const [rawSnapshot, longtermBoard, manifest] = await Promise.all([
    fetchStaticJson<PublicScannerSnapshot>("/data/scan-snapshot.json"),
    fetchStaticJson<PublicLongTermBoard>("/data/longterm-summary.json"),
    fetchStaticJson<StaticReleaseManifest>("/data/manifest.json"),
  ]);
  if (!rawSnapshot) return null;
  const publishableCodes = new Set(
    (manifest?.stock_exports || [])
      .map((item) => String(item?.code || "").trim())
      .filter((code) => /^[0-9]{6}$/.test(code)),
  );
  const visibleRows = publishableCodes.size > 0
    ? (rawSnapshot.rows || []).filter((row) => publishableCodes.has(row.code))
    : (rawSnapshot.rows || []);
  const versionedSnapshot: PublicScannerSnapshot = {
    ...rawSnapshot,
    rows: visibleRows.map((row) => ({
      ...row,
      atr: row.atr_definition === "wilder_true_range_14_v1" ? row.atr : null,
      atr_definition: row.atr_definition === "wilder_true_range_14_v1" ? row.atr_definition : null,
      foreign_avg_5: row.foreign_avg_method === "gross_foreign_buy_vwap_v1" ? row.foreign_avg_5 : null,
      foreign_avg_20: row.foreign_avg_method === "gross_foreign_buy_vwap_v1" ? row.foreign_avg_20 : null,
      foreign_avg_40: row.foreign_avg_method === "gross_foreign_buy_vwap_v1" ? row.foreign_avg_40 : null,
      foreign_avg_method: row.foreign_avg_method === "gross_foreign_buy_vwap_v1" ? row.foreign_avg_method : null,
    })),
  };
  return bridgeScannerSnapshotWithLongtermGroups(versionedSnapshot, longtermBoard);
}

async function enrichStockChartWithScannerSnapshot(code: string, chart: PublicStockChart) {
  if (
    chart.foreign_avg_source === "scan_snapshot"
    && chart.foreign_avg_method === "gross_foreign_buy_vwap_v1"
  ) return chart;
  if (chart.foreign_avg_source === "unavailable") return chart;
  const snapshot = await loadStaticScannerSnapshot();
  const row = (snapshot?.rows || []).find((item) => item.code === code);
  const levels = foreignAvgLevelsFromSignalRow(row);
  if (!levels) {
    return {
      ...chart,
      foreign_avg: { "5d": null, "20d": null, "40d": null },
      foreign_avg_source: "unavailable",
      foreign_avg_method: null,
    };
  }
  const hasLevels = Object.values(levels).some((value) => value !== null);
  return {
    ...chart,
    foreign_avg: levels,
    foreign_avg_source: hasLevels ? "scan_snapshot" : "unavailable",
    foreign_avg_method: hasLevels ? "gross_foreign_buy_vwap_v1" : null,
  };
}


async function loadSignalsDerivedFallback(path: string): Promise<StaticPayload | null> {
  const normalized = normalizePath(path);
  if (!normalized.startsWith("/api/signals") && normalized !== "/api/scan/results") return null;
  const snapshot = await loadStaticScannerSnapshot();
  if (!snapshot) return null;
  return searchSignals(path, snapshot) ?? filterSignals(normalized, snapshot);
}

async function loadStockFallback(path: string): Promise<StaticPayload | null> {
  const normalized = normalizePath(path);
  const chartMatch = normalized.match(/^\/api\/stocks\/([^/]+)\/chart$/);
  if (chartMatch) {
    const code = decodeURIComponent(chartMatch[1]);
    const chart = await fetchStaticJson<PublicStockChart>(`/data/stocks/${code}-chart.json`);
    if (chart) return enrichStockChartWithScannerSnapshot(code, { ...chart, static_fallback: true });
    const params = new URLSearchParams(path.split("?")[1] || "");
    return {
      code,
      period: Number(params.get("period") || 120),
      candles: [],
      static_fallback: true,
    };
  }
  const detailMatch = normalized.match(/^\/api\/stocks\/([^/]+)$/);
  if (detailMatch) {
    const code = decodeURIComponent(detailMatch[1]);
    const detail = await fetchStaticJson<PublicStockDetail>(`/data/stocks/${code}.json`);
    if (detail) return detail;
    const chart = await fetchStaticJson<PublicStockChart>(`/data/stocks/${code}-chart.json`);
    if (!chart) return null;
    const snapshot = await loadStaticScannerSnapshot();
    const row = (snapshot?.rows || []).find((item) => item.code === code);
    if (!row) return null;
    return {
      code: row.code,
      name: row.name,
      group_key: row.group_key,
      signal_state: row.signal_state,
      ma_status: row.ma_status,
      pattern_name: row.pattern_name,
      total_score: row.total_score,
      rs_score: row.rs_score,
      quality_score: row.quality_score,
      short_sale_risk_score: row.short_sale_risk_score,
      loan_risk_score: row.loan_risk_score,
      anomaly_risk_score: row.anomaly_risk_score,
      anomaly_risk_coverage_ratio: row.anomaly_risk_coverage_ratio,
      anomaly_risk_confidence: row.anomaly_risk_confidence,
      anomaly_risk_penalty: row.anomaly_risk_penalty,
      anomaly_risk_flags: row.anomaly_risk_flags || [],
      short_trade_ratio: row.short_trade_ratio,
      short_trade_ratio_5d: row.short_trade_ratio_5d,
      short_trade_ratio_20d: row.short_trade_ratio_20d,
      short_trade_qty: row.short_trade_qty,
      short_trade_qty_5d: row.short_trade_qty_5d,
      short_trade_qty_20d: row.short_trade_qty_20d,
      short_trade_value_krw: row.short_trade_value_krw,
      short_trade_value_ratio: row.short_trade_value_ratio,
      short_trade_value_40d_avg_krw: row.short_trade_value_40d_avg_krw,
      short_trade_value_40d_multiple: row.short_trade_value_40d_multiple,
      short_avg_price_krw: row.short_avg_price_krw,
      net_short_balance_ratio: row.net_short_balance_ratio,
      net_short_balance_change_5d_pct: row.net_short_balance_change_5d_pct,
      net_short_as_of_date: row.net_short_as_of_date,
      loan_balance: row.loan_balance,
      loan_change_5d_pct: row.loan_change_5d_pct,
      short_component_status: row.short_component_status,
      net_short_component_status: row.net_short_component_status,
      short_overheat_component_status: "not_collected",
      short_overheat_designated: null,
      short_overheat_restriction_start_date: null,
      short_overheat_restriction_end_date: null,
      loan_component_status: row.loan_component_status,
      anomaly_as_of_date: row.anomaly_as_of_date,
      anomaly_risk_scoring_version: row.anomaly_risk_scoring_version,
      gap20: row.gap20,
      gap60: row.gap60,
      atr: row.atr,
      atr_definition: row.atr_definition,
      vol_ratio: row.vol_ratio,
      reason: row.reason,
      signal_reasons: row.signal_reasons || [],
    };
  }
  return null;
}

export async function loadStaticFallback<T>(path: string): Promise<T | null> {
  const normalized = normalizePath(path);
  if (normalized === "/api/anomaly/summary") {
    const payload = await fetchStaticJson<PublicAnomalySummary>("/data/anomaly-summary.json");
    return (isPublishableAnomalySummary(payload) ? payload : null) as T | null;
  }
  if (normalized === "/api/scan/snapshot") {
    return (await loadStaticScannerSnapshot()) as T | null;
  }
  if (normalized === "/api/simulation/shortterm/summary") {
    const payload = await fetchStaticJson<PublicShorttermSimulationSummary>(STATIC_ENDPOINTS[normalized]);
    return markStaticSimulationSummary(payload, path) as T | null;
  }
  if (normalized === "/api/longterm/summary") {
    const board = await fetchStaticJson<PublicLongTermBoard>("/data/longterm-summary.json");
    if (!board) return null;
    return ({
      ...board,
      candidates: (board.candidates || []).map((candidate) => ({
        ...candidate,
        atr: candidate.atr_definition === "wilder_true_range_14_v1" ? candidate.atr : null,
        atr_definition: candidate.atr_definition === "wilder_true_range_14_v1" ? candidate.atr_definition : null,
      })),
    } as T);
  }
  const directPath = STATIC_ENDPOINTS[normalized];
  if (directPath) return fetchStaticJson<T>(directPath);
  if (normalized === "/api/longterm/themes") {
    const board = await fetchStaticJson<PublicLongTermBoard>("/data/longterm-summary.json");
    return ((board?.themes || []) as T) ?? null;
  }
  if (normalized.startsWith("/api/rs/analysis/")) {
    const industryKey = normalized.slice("/api/rs/analysis/".length);
    if (!/^[a-z0-9_]+$/.test(industryKey)) return null;
    return fetchStaticJson<T>(`/data/rs-analysis/${industryKey}.json`);
  }
  const derivedSignals = await loadSignalsDerivedFallback(path);
  if (derivedSignals) return derivedSignals as T;
  const stockPayload = await loadStockFallback(path);
  if (stockPayload) return stockPayload as T;
  return null;
}
