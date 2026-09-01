import { createPublicStocksApi } from "@shared/api/publicStocksApi";
import type { PublicStockDisclosurePayload } from "@shared/types/publicStocks";
import { apiRequest } from "./client";

const publicStocksApi = createPublicStocksApi(apiRequest);

export const fetchStockDetail = publicStocksApi.fetchStockDetail;
export const fetchStockChart = publicStocksApi.fetchStockChart;

async function fetchStaticDisclosures(code: string) {
  try {
    const response = await fetch(`/data/disclosures/${encodeURIComponent(code)}.json`, {
      headers: { Accept: "application/json" },
    });
    if (!response.ok) return null;
    const text = (await response.text()).replace(/^\uFEFF/, "");
    return JSON.parse(text) as PublicStockDisclosurePayload;
  } catch {
    return null;
  }
}

export async function fetchStockDisclosures(code: string) {
  const staticPayload = await fetchStaticDisclosures(code);
  if (staticPayload) return staticPayload;
  return apiRequest<PublicStockDisclosurePayload>(`/api/stocks/${encodeURIComponent(code)}/disclosures`);
}
