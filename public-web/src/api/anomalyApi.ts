import { createPublicAnomalyApi } from "@shared/api/publicAnomalyApi";
import { apiRequest } from "./client";

const publicAnomalyApi = createPublicAnomalyApi(apiRequest);

export const fetchAnomalySummary = publicAnomalyApi.fetchSummary;
