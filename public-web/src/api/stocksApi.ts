import { createPublicStocksApi } from "@shared/api/publicStocksApi";
import type { PublicStockDisclosurePayload } from "@shared/types/publicStocks";
import { apiRequest, PUBLIC_API_IS_STATIC_ONLY } from "./client";
import { hasReadablePublicCandidateScoreModel } from "@shared/utils/dailyLeadLagScore";

const publicStocksApi = createPublicStocksApi(apiRequest);

export const fetchStockDetail = async (code: string) => {
  const detail = await publicStocksApi.fetchStockDetail(code);
  if (!hasReadablePublicCandidateScoreModel(detail)) {
    return { ...detail, rs_score: null, lead_lag_score: null, chart_type_score: null,
      trend_structure_score: null, quality_score: null, total_score: null };
  }
  return detail;
};
export const fetchStockChart = publicStocksApi.fetchStockChart;

function normalizedCode(value: string) {
  return String(value || "").trim().toUpperCase().replace(/^A/, "");
}

function validDisclosurePayload(value: unknown, code: string): value is PublicStockDisclosurePayload {
  if (!value || typeof value !== "object") return false;
  const payload = value as Partial<PublicStockDisclosurePayload>;
  return normalizedCode(payload.code || "") === normalizedCode(code) && Array.isArray(payload.disclosures);
}

async function fetchStaticDisclosures(code: string) {
  try {
    const response = await fetch(`/data/disclosures/${encodeURIComponent(normalizedCode(code))}.json`, {
      headers: { Accept: "application/json" },
    });
    if (!response.ok) return null;
    const text = (await response.text()).replace(/^\uFEFF/, "");
    const payload = JSON.parse(text) as unknown;
    return validDisclosurePayload(payload, code) ? payload : null;
  } catch {
    return null;
  }
}

export async function fetchStockDisclosures(code: string): Promise<PublicStockDisclosurePayload | null> {
  const staticPayload = await fetchStaticDisclosures(code);
  if (staticPayload) return staticPayload;
  // A sealed static site has no disclosure API. Missing optional data is
  // unavailable, not an observed empty result and not a reason to call a proxy.
  if (PUBLIC_API_IS_STATIC_ONLY) return null;
  try {
    const payload = await apiRequest<PublicStockDisclosurePayload>(`/api/stocks/${encodeURIComponent(normalizedCode(code))}/disclosures`);
    return validDisclosurePayload(payload, code) ? payload : null;
  } catch {
    return null;
  }
}
