import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  captureLongTermReview,
  fetchLongTermBoard,
  fetchLongTermEvidenceBoard,
  fetchLongTermIssueQueue,
  fetchLongTermReviews,
  fetchLongTermTaxonomy,
  fetchLongTermThemeMap,
  fetchLongTermThemes,
  fetchLongTermUniverseAudit,
  refreshLongTermBoard,
  refreshLongTermThemes,
} from "../../api/longtermApi";

export type LongTermActiveTab = "cycle" | "rsctx" | "taxonomy" | "issues" | "network" | "evidence" | "candidates" | "validation";

export const LONGTERM_SUMMARY_CACHE_REFETCH_MS = 120_000;
export const LONGTERM_AUXILIARY_REFETCH_MS = 300_000;

export function useLongTermQueries(activeTab: LongTermActiveTab) {
  const queryClient = useQueryClient();
  const showThemeRefresh = activeTab === "issues";

  const boardQuery = useQuery({
    queryKey: ["longterm", "summary"],
    queryFn: fetchLongTermBoard,
    refetchInterval: LONGTERM_SUMMARY_CACHE_REFETCH_MS,
    staleTime: 60_000,
  });

  const refreshMutation = useMutation({
    mutationFn: refreshLongTermBoard,
    onSuccess: (data) => {
      queryClient.setQueryData(["longterm", "summary"], data);
      queryClient.invalidateQueries({ queryKey: ["longterm", "taxonomy"] });
      queryClient.invalidateQueries({ queryKey: ["longterm", "themes"] });
      queryClient.invalidateQueries({ queryKey: ["longterm", "theme-map"] });
      queryClient.invalidateQueries({ queryKey: ["longterm", "evidence"] });
      queryClient.invalidateQueries({ queryKey: ["longterm", "issue-queue"] });
    },
  });

  const taxonomyQuery = useQuery({
    queryKey: ["longterm", "taxonomy"],
    queryFn: fetchLongTermTaxonomy,
    enabled: activeTab === "taxonomy" && !!boardQuery.data,
    refetchInterval: LONGTERM_AUXILIARY_REFETCH_MS,
    staleTime: 60_000,
  });

  const themesQuery = useQuery({
    queryKey: ["longterm", "themes"],
    queryFn: fetchLongTermThemes,
    enabled: activeTab === "issues" && !!boardQuery.data,
    refetchInterval: LONGTERM_AUXILIARY_REFETCH_MS,
    staleTime: 60_000,
  });

  const themeMapQuery = useQuery({
    queryKey: ["longterm", "theme-map"],
    queryFn: fetchLongTermThemeMap,
    enabled: activeTab === "issues" && !!boardQuery.data,
    refetchInterval: LONGTERM_AUXILIARY_REFETCH_MS,
    staleTime: 60_000,
  });

  const evidenceBoardQuery = useQuery({
    queryKey: ["longterm", "evidence"],
    queryFn: fetchLongTermEvidenceBoard,
    enabled: activeTab === "issues" && !!boardQuery.data,
    refetchInterval: LONGTERM_AUXILIARY_REFETCH_MS,
    staleTime: 60_000,
  });

  const issueQueueQuery = useQuery({
    queryKey: ["longterm", "issue-queue"],
    queryFn: fetchLongTermIssueQueue,
    enabled: activeTab === "issues" && !!boardQuery.data,
    refetchInterval: LONGTERM_AUXILIARY_REFETCH_MS,
    staleTime: 60_000,
  });

  const refreshThemesMutation = useMutation({
    mutationFn: refreshLongTermThemes,
    onSuccess: (data) => {
      queryClient.setQueryData(["longterm", "theme-map"], data);
      queryClient.invalidateQueries({ queryKey: ["longterm", "summary"] });
      queryClient.invalidateQueries({ queryKey: ["longterm", "themes"] });
      queryClient.invalidateQueries({ queryKey: ["longterm", "evidence"] });
      queryClient.invalidateQueries({ queryKey: ["longterm", "issue-queue"] });
    },
  });

  const reviewsQuery = useQuery({
    queryKey: ["longterm", "reviews"],
    queryFn: fetchLongTermReviews,
    refetchInterval: LONGTERM_AUXILIARY_REFETCH_MS,
    staleTime: 60_000,
  });

  const universeAuditQuery = useQuery({
    queryKey: ["longterm", "universe-audit"],
    queryFn: fetchLongTermUniverseAudit,
    refetchInterval: LONGTERM_AUXILIARY_REFETCH_MS,
    staleTime: 60_000,
  });

  const captureMutation = useMutation({
    mutationFn: () => captureLongTermReview("manual monthly review", 30),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["longterm", "reviews"] });
      queryClient.invalidateQueries({ queryKey: ["longterm", "summary"] });
    },
  });

  const board = boardQuery.data;
  const taxonomy = taxonomyQuery.data || board?.taxonomy;
  const themes = themesQuery.data?.themes || board?.themes || [];
  const themeMap = themeMapQuery.data || board?.theme_map;
  const evidenceBoard = evidenceBoardQuery.data || board?.evidence_board;
  const issueQueue = issueQueueQuery.data;
  const reviews = reviewsQuery.data?.reviews || [];
  const universeAudit = universeAuditQuery.data;

  return {
    showThemeRefresh,
    boardQuery,
    refreshMutation,
    taxonomyQuery,
    themesQuery,
    themeMapQuery,
    evidenceBoardQuery,
    issueQueueQuery,
    refreshThemesMutation,
    reviewsQuery,
    universeAuditQuery,
    captureMutation,
    board,
    taxonomy,
    themes,
    themeMap,
    evidenceBoard,
    issueQueue,
    reviews,
    universeAudit,
  };
}
