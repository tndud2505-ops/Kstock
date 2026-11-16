import type { PublicScannerSnapshot } from "@shared/types/publicSignals";
import { loadStaticFallback } from "../../api/staticFallback";
import { factsMatchRow, fetchAnalysisRelease, fetchPublishedIndex, type PublishedChartIndex } from "../../features/chartPatterns/publishedAnalysis";
import type { PreviewStock } from "./scoreModel";
import { publicIndustryKey, publicIndustryLabel } from "../../features/publicIndustry";

/** Static accepted-manifest rows only. Never calls the development API on 8100. */
export async function loadPreviewData(signal?: AbortSignal): Promise<{ stocks: PreviewStock[]; asOf: string; warnings: string[] }> {
  signal?.throwIfAborted();
  const warnings: string[] = [];
  // The existing static loader owns accepted membership and source-definition filtering.
  // It has no AbortSignal parameter; cancellation prevents use of its eventual result.
  const [snapshot, index] = await Promise.all([
    loadStaticFallback<PublicScannerSnapshot>("/api/scan/snapshot"),
    (async (): Promise<PublishedChartIndex | null> => {
      try { return await fetchPublishedIndex(await fetchAnalysisRelease(signal), signal); }
      catch (error) {
        signal?.throwIfAborted();
        warnings.push(`차트 비교 자료를 사용할 수 없습니다: ${error instanceof Error ? error.message : String(error)}`);
        return null;
      }
    })(),
  ]);
  signal?.throwIfAborted();
  if (!snapshot || !Array.isArray(snapshot.rows)) throw new Error("공개 종목 자료를 불러오지 못했습니다. 잠시 후 다시 불러오세요.");
  const asOf = snapshot.snapshot?.scanned_at ?? "";
  const epochMatches = Boolean(asOf && index?.scanner_as_of && index.scanner_as_of === asOf);
  if (!asOf) warnings.push("검색 스냅샷 기준 시각이 없습니다. 차트 비교 점수를 계산하지 않습니다.");
  if (index && !epochMatches) warnings.push("종목 자료와 차트 분석의 기준 시각이 다릅니다. 차트 비교 점수를 표시하지 않습니다.");
  let missing = 0, mismatched = 0, unusable = 0;
  const stocks = snapshot.rows.map((row): PreviewStock => {
    const published = epochMatches ? index?.rows[row.code] : undefined;
    let comparison: PreviewStock["comparison"] = null;
    if (epochMatches) {
      if (!published) missing += 1;
      else if (!factsMatchRow(published.facts, row)) mismatched += 1;
      else if (published.comparison?.status !== "ok" || published.comparison.score_effect !== "public_comparison_only") unusable += 1;
      else comparison = published.comparison;
    }
    return { code: row.code, name: row.name, industry: publicIndustryLabel(publicIndustryKey(row)) || "미분류", row, comparison };
  });
  if (missing) warnings.push(`${missing}종목은 차트 분석 자료가 없어 차트 비교 점수를 표시하지 않습니다.`);
  if (mismatched) warnings.push(`${mismatched}종목은 종목 자료와 차트 분석의 입력이 달라 차트 비교 점수를 표시하지 않습니다.`);
  if (unusable) warnings.push(`${unusable}종목은 차트 비교에 필요한 자료가 부족해 차트 비교 점수를 표시하지 않습니다.`);
  if (!stocks.length) warnings.push("현재 공개 자료에서 사용할 종목이 없습니다.");
  warnings.push("현재 공개된 실제 자료입니다. 과거 관계점수와 상관계수의 세부 값은 제공되지 않습니다.");
  return { stocks, asOf, warnings };
}
