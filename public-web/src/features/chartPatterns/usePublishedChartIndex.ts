import { useQuery } from "@tanstack/react-query";
import { fetchAnalysisRelease, fetchPublishedIndex, type PublishedAnalysisRelease } from "./publishedAnalysis";

export const publishedIndexKey = (release: PublishedAnalysisRelease | undefined) =>
  ["public", "chart-analysis", release?.descriptor.sha256 ?? "unavailable", release?.scannerSha256 ?? "unavailable"] as const;

/** Scanner and detail share one content-identified index, never a candle scan. */
export function usePublishedChartIndex(enabled: boolean) {
  // Revalidate the publication pointer without clearing unchanged results.
  const release = useQuery({
    queryKey: ["public", "chart-analysis-release"],
    queryFn: ({ signal }) => fetchAnalysisRelease(signal),
    enabled, retry: false, staleTime: 10_000, gcTime: 30 * 60_000,
  });
  const index = useQuery({
    queryKey: publishedIndexKey(release.data),
    queryFn: ({ signal }) => fetchPublishedIndex(release.data!, signal),
    enabled: enabled && Boolean(release.data), retry: false,
    staleTime: Infinity, gcTime: 30 * 60_000,
  });
  return {
    data: index.data, error: index.error || (!index.data ? release.error : null),
    loading: enabled && !index.data && !index.error && !release.error,
    retry: async () => {
      const fresh = await release.refetch();
      if (fresh.data?.descriptor.sha256 === release.data?.descriptor.sha256) await index.refetch();
    },
  };
}
