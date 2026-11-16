import type { PublicLeadLagEvidence, PublicSignalRow } from "../types/publicSignals";
import type { PublicStockChart } from "../types/publicStocks";

export function leadLagEvidenceFor(row: Pick<PublicSignalRow, "code" | "leader_code" | "lead_lag_days" | "lead_lag_status" | "lead_lag_evidence">) {
  const evidence = row.lead_lag_evidence;
  if (!evidence || row.leader_code === row.code || row.lead_lag_status === "leader"
    || evidence.follower_code !== row.code || evidence.leader_code !== row.leader_code
    || evidence.optimal_lag !== row.lead_lag_days) return null;
  return evidence;
}

/** Observed non-flat pairs only; never infer a match count from correlation. */
export function leadLagDirectionAgreement(evidence: PublicLeadLagEvidence | null | undefined) {
  const total = evidence?.direction_observation_count, matched = evidence?.direction_match_count;
  if (typeof total !== "number" || !Number.isSafeInteger(total) || total <= 0
    || typeof matched !== "number" || !Number.isSafeInteger(matched) || matched < 0 || matched > total
    || typeof evidence?.sample_count === "number" && total > evidence.sample_count) return null;
  return { total, matched, opposite: total - matched, percent: matched / total * 100 };
}

export function chartDate(value: string | null | undefined) {
  const text = String(value || "");
  const compact = /^\d{8}$/.test(text) ? `${text.slice(0, 4)}-${text.slice(4, 6)}-${text.slice(6, 8)}` : text.slice(0, 10);
  if (!/^\d{4}-\d{2}-\d{2}$/.test(compact)) return null;
  const stamp = Date.parse(`${compact}T00:00:00Z`);
  return Number.isFinite(stamp) && new Date(stamp).toISOString().slice(0, 10) === compact ? compact : null;
}

export type LeadLagPricePoint = { date: string; stockClose: number; leaderClose: number; stock: number; leader: number };

/** Common observed sessions only: no time shift, missing-price fill or future bars. */
export function buildLeadLagPriceComparison(stock: PublicStockChart, leader: PublicStockChart, cutoff?: string | null, limit = 60): LeadLagPricePoint[] {
  const end = chartDate(cutoff);
  const observed = (chart: PublicStockChart) => {
    const result = new Map<string, number>();
    for (const bar of chart.candles || []) {
      const day = chartDate(bar.date);
      if (!day || end && day > end || typeof bar.close !== "number" || !Number.isFinite(bar.close) || bar.close <= 0) continue;
      if (result.has(day) && result.get(day) !== bar.close) throw new Error("일봉의 같은 날짜에 서로 다른 종가가 있습니다.");
      result.set(day, bar.close);
    }
    return result;
  };
  const own = observed(stock), peer = observed(leader);
  const dates = [...own.keys()].filter(day => peer.has(day)).sort().slice(-Math.max(1, limit));
  if (!dates.length) return [];
  const ownBase = own.get(dates[0])!, peerBase = peer.get(dates[0])!;
  return dates.map(date => ({ date, stockClose: own.get(date)!, leaderClose: peer.get(date)!, stock: own.get(date)! / ownBase * 100, leader: peer.get(date)! / peerBase * 100 }));
}
