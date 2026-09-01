import { apiRequest } from "./client";
import { createPublicStocksApi } from "@shared/api/publicStocksApi";
import type { StockChartPayload, StockDetail } from "../types/chart";

const publicStocksApi = createPublicStocksApi(apiRequest);

export const fetchStockDetail = publicStocksApi.fetchStockDetail as (code: string) => Promise<StockDetail>;
export const fetchStockChart = publicStocksApi.fetchStockChart as (code: string, period?: number) => Promise<StockChartPayload>;
export const fetchStockDisclosures = publicStocksApi.fetchStockDisclosures;
