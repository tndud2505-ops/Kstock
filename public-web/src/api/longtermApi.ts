import { createPublicLongTermApi } from "@shared/api/publicLongtermApi";
import { apiRequest } from "./client";

const publicLongTermApi = createPublicLongTermApi(apiRequest);

export const fetchLongTermBoard = publicLongTermApi.fetchLongTermBoard;
export const fetchLongTermTaxonomy = publicLongTermApi.fetchLongTermTaxonomy;
export const fetchLongTermThemeMap = publicLongTermApi.fetchLongTermThemeMap;
export const fetchLongTermEvidence = publicLongTermApi.fetchLongTermEvidence;
