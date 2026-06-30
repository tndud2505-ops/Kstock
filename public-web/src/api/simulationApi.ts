import { createPublicSimulationApi } from "@shared/api/publicSimulationApi";
import { apiRequest } from "./client";

const publicSimulationApi = createPublicSimulationApi(apiRequest);

export const fetchShorttermSimulationSummary = publicSimulationApi.fetchShorttermSimulationSummary;
