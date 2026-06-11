import { createPublicLongTermApi } from "@shared/api/publicLongtermApi";
import { apiRequest } from "./client";

const publicLongTermApi = createPublicLongTermApi(apiRequest);

export const fetchLongTermBoard = publicLongTermApi.fetchLongTermBoard;
