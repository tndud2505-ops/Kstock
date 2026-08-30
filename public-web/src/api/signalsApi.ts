import { createPublicSignalsApi } from "@shared/api/publicSignalsApi";
import { apiRequest } from "./client";

const publicSignalsApi = createPublicSignalsApi(apiRequest);

export const PUBLIC_SCAN_SNAPSHOT_QUERY_KEY = ["public", "scan", "snapshot"] as const;

export const fetchScannerSnapshot = publicSignalsApi.fetchScannerSnapshot;
export const fetchFilterMeta = publicSignalsApi.fetchFilterMeta;
export const fetchSignals = publicSignalsApi.fetchScanResults;
export const fetchRsLeadLagManifest = publicSignalsApi.fetchRsLeadLagManifest;
export const fetchRsLeadLagIndustry = publicSignalsApi.fetchRsLeadLagIndustry;
