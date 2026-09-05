import type { PublicShorttermSimulationSummary, PublicSimulationQuery } from "../types/publicSimulation";
import type { ApiRequestFn } from "./request";

export function createPublicSimulationApi(apiRequest: ApiRequestFn) {
  return {
    fetchShorttermSimulationSummary(query: PublicSimulationQuery = {}) {
      const params = new URLSearchParams();
      if (query.window) params.set("window", query.window);
      if (query.industry) params.set("industry", query.industry);
      if (typeof query.top_n === "number" && Number.isFinite(query.top_n)) {
        params.set("top_n", String(Math.trunc(query.top_n)));
      }
      if (typeof query.min_total_score === "number" && Number.isFinite(query.min_total_score)) {
        params.set("min_total_score", String(query.min_total_score));
      }
      if (query.start_date) params.set("start_date", query.start_date);
      if (query.end_date) params.set("end_date", query.end_date);
      if (query.score_preset) params.set("score_preset", query.score_preset);
      if (typeof query.score_weights?.rs === "number" && Number.isFinite(query.score_weights.rs)) {
        params.set("rs_weight", String(Math.round(query.score_weights.rs)));
      }
      if (typeof query.score_weights?.chart === "number" && Number.isFinite(query.score_weights.chart)) {
        params.set("chart_weight", String(Math.round(query.score_weights.chart)));
      }
      if (typeof query.score_weights?.quality === "number" && Number.isFinite(query.score_weights.quality)) {
        params.set("quality_weight", String(Math.round(query.score_weights.quality)));
      }
      if (typeof query.quality_weights?.atr === "number" && Number.isFinite(query.quality_weights.atr)) {
        params.set("quality_atr_weight", String(Math.round(query.quality_weights.atr)));
      }
      if (typeof query.quality_weights?.gap20 === "number" && Number.isFinite(query.quality_weights.gap20)) {
        params.set("quality_gap20_weight", String(Math.round(query.quality_weights.gap20)));
      }
      if (typeof query.quality_weights?.gap60 === "number" && Number.isFinite(query.quality_weights.gap60)) {
        params.set("quality_gap60_weight", String(Math.round(query.quality_weights.gap60)));
      }
      if (typeof query.quality_weights?.vol_ratio === "number" && Number.isFinite(query.quality_weights.vol_ratio)) {
        params.set("quality_vol_ratio_weight", String(Math.round(query.quality_weights.vol_ratio)));
      }
      const rsScoreParameters = query.rs_score_parameters;
      if (typeof rsScoreParameters?.gap_weight === "number" && Number.isFinite(rsScoreParameters.gap_weight)) {
        params.set("rs_gap_weight", String(rsScoreParameters.gap_weight));
      }
      if (typeof rsScoreParameters?.similarity_weight === "number" && Number.isFinite(rsScoreParameters.similarity_weight)) {
        params.set("rs_similarity_weight", String(rsScoreParameters.similarity_weight));
      }
      if (typeof rsScoreParameters?.score_max === "number" && Number.isFinite(rsScoreParameters.score_max)) {
        params.set("rs_score_max", String(rsScoreParameters.score_max));
      }
      const anomalyMaxPenalty = query.anomaly_risk_weights?.max_penalty;
      if (typeof anomalyMaxPenalty === "number" && Number.isFinite(anomalyMaxPenalty)) {
        params.set("anomaly_max_penalty", String(anomalyMaxPenalty));
      }
      const anomalyScoreParameters = query.anomaly_score_parameters;
      if (anomalyScoreParameters) {
        params.set("anomaly_short_today_weight", String(anomalyScoreParameters.short_window_weights.short_today));
        params.set("anomaly_short_5d_weight", String(anomalyScoreParameters.short_window_weights.short_5d));
        params.set("anomaly_short_flow_weight", String(anomalyScoreParameters.composite_weights.short_flow));
        const valueRatioWeight = anomalyScoreParameters.short_evidence_weights?.trade_value_ratio;
        if (typeof valueRatioWeight === "number" && Number.isFinite(valueRatioWeight)) {
          params.set("anomaly_short_value_ratio_weight", String(valueRatioWeight));
        }
        const valueSpikeWeight = anomalyScoreParameters.short_evidence_weights?.trade_value_spike;
        if (typeof valueSpikeWeight === "number" && Number.isFinite(valueSpikeWeight)) {
          params.set("anomaly_short_value_spike_weight", String(valueSpikeWeight));
        }
        const riskRangeScale = (
          anomalyScoreParameters.short_ratio_risk_full_pct
          - anomalyScoreParameters.short_ratio_risk_start_pct
        ) / 30;
        if (Number.isFinite(riskRangeScale)) {
          params.set("anomaly_risk_range_scale", String(riskRangeScale));
        }
      }
      const suffix = params.toString();
      const path = suffix ? `/api/simulation/shortterm/summary?${suffix}` : "/api/simulation/shortterm/summary";
      return apiRequest<PublicShorttermSimulationSummary>(path);
    },
  };
}
