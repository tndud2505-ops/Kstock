import { publicIndustryKey, publicIndustryLabel, type IndustryRow } from "../publicIndustry";
import { matchesScannerIndustry, scannerIndustryLabel } from "../publicComparisonIndustry";
import { patternChipLabel, type PatternOptions } from "./patternPresentation";

/** Reconcile list-chip wording with the same condition's chart evidence. */
export function remainingSearchConditions(
  options: PatternOptions, params: URLSearchParams,
  evidence: Array<{ id: string; label: string; representedLabels?: string[] }>, savedLabels?: string[], currentIndustryRow?: IndustryRow,
) {
  const represented = new Set(evidence.flatMap(item => [item.label, ...(item.representedLabels || [])]));
  const ids = new Set(evidence.map(item => item.id));
  for (const kind of options.facts) {
    if (ids.has(`pattern:${kind}`)) represented.add(patternChipLabel(kind, options));
  }
  if (options.kind && ids.has(`pattern:${options.kind}`)) {
    represented.add(patternChipLabel(options.kind, options, true));
  }
  const remaining = [...new Set(savedLabels || [])].filter(label => !represented.has(label));
  // A direct link still contains these filters, even without a saved selection.
  const industry = params.get("industry");
  const industryCondition = (label: string) => industry && currentIndustryRow && !matchesScannerIndustry(currentIndustryRow, industry)
    ? `${label} · 현재 분류: ${publicIndustryLabel(publicIndustryKey(currentIndustryRow))} (조건 미충족)` : label;
  if (industry && !remaining.some(label => label.startsWith("산업군:"))) {
    remaining.push(`산업군: ${scannerIndustryLabel(industry)}`);
  }
  const query = params.get("q")?.trim();
  if (query && !remaining.some(label => /^(검색|테마):/.test(label))) remaining.push(`검색: ${query}`);
  return remaining.map(label => label.startsWith("산업군:") ? industryCondition(label) : label);
}
