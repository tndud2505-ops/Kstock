import { createPublicStocksApi } from "@shared/api/publicStocksApi";
import { apiRequest } from "./client";

const publicStocksApi = createPublicStocksApi(apiRequest);

export const fetchStockDetail = publicStocksApi.fetchStockDetail;
export const fetchStockChart = publicStocksApi.fetchStockChart;
