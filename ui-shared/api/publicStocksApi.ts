import type { PublicStockChart, PublicStockDetail, PublicStockDisclosurePayload } from "../types/publicStocks";
import type { ApiRequestFn } from "./request";

export function createPublicStocksApi(apiRequest: ApiRequestFn) {
  return {
    fetchStockDetail(code: string) {
      return apiRequest<PublicStockDetail>(`/api/stocks/${encodeURIComponent(code)}`);
    },
    fetchStockChart(code: string, period = 180) {
      return apiRequest<PublicStockChart>(`/api/stocks/${encodeURIComponent(code)}/chart?period=${period}`);
    },
    fetchStockDisclosures(code: string) {
      return apiRequest<PublicStockDisclosurePayload>(`/api/stocks/${encodeURIComponent(code)}/disclosures`);
    },
  };
}
