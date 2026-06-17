import { useEffect, useState } from "react";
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

  const boardQuery = useQuery({
    queryKey: ["longterm", "summary"],
    queryFn: fetchLongTermBoard,
    refetchInterval: refreshMutation.isPending || refreshThemesMutation.isPending ? false : LONGTERM_SUMMARY_CACHE_REFETCH_MS,
    staleTime: 60_000,
    refetchOnWindowFocus: true,
    refetchOnReconnect: true,
  });

  const taxonomyQuery = useQuery({
    queryKey: ["longterm", "taxonomy"],
    queryFn: fetchLongTermTaxonomy,
    enabled: activeTab === "taxonomy" && !!boardQuery.data,
    refetchInterval: LONGTERM_AUXILIARY_REFETCH_MS,
    staleTime: 60_000,
    refetchOnWindowFocus: true,
    refetchOnReconnect: true,
  });

  const themesQuery = useQuery({
    queryKey: ["longterm", "themes"],
    queryFn: fetchLongTermThemes,
    enabled: activeTab === "issues" && !!boardQuery.data,
    refetchInterval: LONGTERM_AUXILIARY_REFETCH_MS,
    staleTime: 60_000,
    refetchOnWindowFocus: true,
    refetchOnReconnect: true,
  });

  const themeMapQuery = useQuery({
    queryKey: ["longterm", "theme-map"],
    queryFn: fetchLongTermThemeMap,
    enabled: activeTab === "issues" && !!boardQuery.data,
    refetchInterval: LONGTERM_AUXILIARY_REFETCH_MS,
    staleTime: 60_000,
    refetchOnWindowFocus: true,
    refetchOnReconnect: true,
  });

  const evidenceBoardQuery = useQuery({
    queryKey: ["longterm", "evidence"],
    queryFn: fetchLongTermEvidenceBoard,
    enabled: activeTab === "issues" && !!boardQuery.data,
    refetchInterval: LONGTERM_AUXILIARY_REFETCH_MS,
    staleTime: 60_000,
    refetchOnWindowFocus: true,
    refetchOnReconnect: true,
  });

  const issueQueueQuery = useQuery({
    queryKey: ["longterm", "issue-queue"],
    queryFn: fetchLongTermIssueQueue,
    enabled: activeTab === "issues" && !!boardQuery.data,
    refetchInterval: LONGTERM_AUXILIARY_REFETCH_MS,
    staleTime: 60_000,
    refetchOnWindowFocus: true,
    refetchOnReconnect: true,
  });

  const reviewsQuery = useQuery({
    queryKey: ["longterm", "reviews"],
    queryFn: fetchLongTermReviews,
    refetchInterval: LONGTERM_AUXILIARY_REFETCH_MS,
    staleTime: 60_000,
    refetchOnWindowFocus: true,
    refetchOnReconnect: true,
  });

  const universeAuditQuery = useQuery({
    queryKey: ["longterm", "universe-audit"],
    queryFn: fetchLongTermUniverseAudit,
    refetchInterval: LONGTERM_AUXILIARY_REFETCH_MS,
    staleTime: 60_000,
    refetchOnWindowFocus: true,
    refetchOnReconnect: true,
  });

  const resumeRefreshBlocked = refreshMutation.isPending || refreshThemesMutation.isPending;
  const boardDataUpdatedAt = boardQuery.dataUpdatedAt;
  const boardFetching = boardQuery.isFetching;
  const refetchBoard = boardQuery.refetch;
  const [resumeRefreshAt, setResumeRefreshAt] = useState<number | null>(null);

  useEffect(() => {
    if (typeof window === "undefined" || !resumeRefreshAt) return undefined;
    const timeoutId = window.setTimeout(() => setResumeRefreshAt(null), 90_000);
    return () => window.clearTimeout(timeoutId);
  }, [resumeRefreshAt]);

  useEffect(() => {
    if (typeof window === "undefined" || typeof document === "undefined") return undefined;

    const requestResumeSummaryRefresh = (source: "focus" | "online" | "visibility" | "mount") => {
      if (resumeRefreshBlocked || boardFetching || document.visibilityState === "hidden") return;
      const needsRefresh = !boardDataUpdatedAt || Date.now() - boardDataUpdatedAt >= LONGTERM_SUMMARY_CACHE_REFETCH_MS;
      if (!needsRefresh) return;
      if (source !== "mount") setResumeRefreshAt(Date.now());
      void refetchBoard();
    };

    const handleFocus = () => {
      requestResumeSummaryRefresh("focus");
    };
    const handleOnline = () => {
      requestResumeSummaryRefresh("online");
    };
    const handleVisibility = () => {
      if (document.visibilityState !== "visible") return;
      requestResumeSummaryRefresh("visibility");
    };

    window.addEventListener("focus", handleFocus);
    window.addEventListener("online", handleOnline);
    document.addEventListener("visibilitychange", handleVisibility);
    requestResumeSummaryRefresh("mount");
    return () => {
      window.removeEventListener("focus", handleFocus);
      window.removeEventListener("online", handleOnline);
      document.removeEventListener("visibilitychange", handleVisibility);
    };
  }, [boardDataUpdatedAt, boardFetching, refetchBoard, resumeRefreshBlocked]);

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
    resumeRefreshAt,
  };
}
