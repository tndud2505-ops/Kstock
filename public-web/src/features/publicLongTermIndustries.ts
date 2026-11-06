import type { PublicLongTermBoard, PublicLongTermCandidate, PublicLongTermIndustry, PublicLongTermTaxonomy } from "@shared/types/publicLongterm";
import type { PublicSignalRow } from "@shared/types/publicSignals";
import { publicIndustryKey, verifiedPublicIndustryAlias } from "./publicIndustry";
import { publicComparisonIndustry } from "./publicComparisonIndustry";

const periods = ["5d", "1m", "3m", "6m", "12m"] as const;
function finite(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}
function average(values: unknown[]) {
  const numbers = values.map(finite).filter((value): value is number => value !== null);
  return numbers.length ? numbers.reduce((sum, value) => sum + value, 0) / numbers.length : null;
}
function round(value: number | null, places = 2) {
  return value === null ? null : Number(value.toFixed(places));
}
function difference(left: unknown, right: unknown) {
  const a = finite(left), b = finite(right);
  return a === null || b === null ? null : round(a - b);
}
function codeKey(code: string) { return code.trim().toUpperCase().replace(/^A(?=\d{6}$)/, ""); }
function persistence(r3: unknown, r6: unknown, r12: unknown) {
  const a = finite(r3), b = finite(r6), c = finite(r12);
  if (a === null && b === null && c === null) return { score: null, label: "데이터 부족" };
  const score = Number(a !== null && a > 0) + Number(b !== null && b > 0) + Number(a !== null && c !== null && a > c);
  return { score, label: score === 3 ? "3/3 유지" : score === 2 ? "2/3 유지" : score === 1 ? "1/3 확인" : "끊김" };
}

// A public comparison view of already-published returns. Neither the input JSON
// nor the collection-time research scores / private trading groups are changed.
export function projectPublicLongTermIndustries(
  board: PublicLongTermBoard | null | undefined,
  taxonomy: PublicLongTermTaxonomy | null | undefined,
  scannerRows: Pick<PublicSignalRow, "code" | "group_key" | "rs_group_key" | "atr" | "atr_definition" | "vol_ratio"
    | "short_component_status" | "loan_component_status" | "loan_balance" | "loan_change_5d_pct">[] | undefined,
): { board: PublicLongTermBoard; taxonomy: PublicLongTermTaxonomy } {
  const identities = new Map((scannerRows || []).map(row => [codeKey(row.code), publicIndustryKey(row)]));
  const scannerByCode = new Map((scannerRows || []).map(row => [codeKey(row.code), row]));
  // Visible scanner rows reflect the accepted stock-detail manifest. Keep
  // accepted unclassified stocks while omitting quarantined detail links.
  const candidates = (board?.candidates || []).filter(candidate => identities.has(codeKey(candidate.code))).map(candidate => {
    const identity = identities.get(codeKey(candidate.code)) || "";
    const parent = publicComparisonIndustry(identity);
    const group = parent.key;
    const incompatibleLegacyGroup = ["auto", "insurance", "shipbuilding"].includes(candidate.group_key || "") && candidate.group_key !== verifiedPublicIndustryAlias(identity);
    const scanner = scannerByCode.get(codeKey(candidate.code));
    // The published scanner owns these current observations. An explicit null
    // stays missing; only older rows with no such fields retain board facts.
    // Never combine an ATR value from one source with another source's definition.
    const atrSource = scanner && ("atr" in scanner || "atr_definition" in scanner) ? scanner : candidate;
    const trustedAtr = atrSource.atr_definition === "wilder_true_range_14_v1";
    // Short and loan feeds are collected separately; keep the scanner's loan
    // observation even when the same stock has no short-sale history.
    const flowSource = scanner && "loan_component_status" in scanner ? scanner : candidate;
    return { ...candidate, group_key: group, industry: parent.label,
      atr: trustedAtr ? finite(atrSource.atr) : null,
      atr_definition: trustedAtr ? atrSource.atr_definition : null,
      vol_ratio: finite(scanner && "vol_ratio" in scanner ? scanner.vol_ratio : candidate.vol_ratio),
      short_component_status: scanner && "short_component_status" in scanner ? scanner.short_component_status ?? null : candidate.short_component_status,
      loan_component_status: flowSource.loan_component_status ?? null,
      loan_balance: finite(flowSource.loan_balance),
      loan_change_5d_pct: finite(flowSource.loan_change_5d_pct),
      linked_themes: incompatibleLegacyGroup ? [] : candidate.linked_themes,
      recommendation_group: group, sub_industry: parent.official, industry_turnaround_score: null };
  });
  const groups = new Map<string, PublicLongTermCandidate[]>();
  for (const candidate of candidates) {
    const key = candidate.group_key!;
    groups.set(key, [...(groups.get(key) || []), candidate]);
  }
  const baselines = Object.fromEntries(periods.map(period => [period, average(candidates.map(row => row[`return_${period}_pct`]))]));
  const industries: PublicLongTermIndustry[] = [];
  for (const [group, members] of groups) {
    const classified = group !== "other";
    const means = Object.fromEntries(periods.map(period => [period, classified ? average(members.map(row => row[`return_${period}_pct`])) : null]));
    const ordered = [...members].sort((a, b) => (finite(b.longterm_score) ?? -Infinity) - (finite(a.longterm_score) ?? -Infinity)
      || (finite(b.return_3m_pct) ?? -Infinity) - (finite(a.return_3m_pct) ?? -Infinity) || b.code.localeCompare(a.code));
    let leaders = 0;
    ordered.forEach((candidate, index) => {
      for (const period of periods) candidate[`industry_excess_return_${period}_pct`] = difference(candidate[`return_${period}_pct`], means[period]);
      candidate.industry_relative_rank = classified ? index + 1 : null;
      candidate.industry_relative_percentile = classified ? round((index + 1) / members.length * 100, 1) : null;
      const ownPersistence = persistence(candidate.return_3m_pct, candidate.return_6m_pct, candidate.return_12m_pct);
      candidate.industry_persistence_3m_score = ownPersistence.score;
      candidate.industry_persistence_3m_label = ownPersistence.label;
      if ((ownPersistence.score ?? 0) >= 2 && (candidate.industry_excess_return_3m_pct ?? 0) > 0) leaders += 1;
    });
    const profile = persistence(means["3m"], means["6m"], means["12m"]);
    const subIndustries = [...new Set(members.map(row => row.sub_industry!).filter(Boolean))].sort((a, b) => a.localeCompare(b, "ko"));
    const industry: PublicLongTermIndustry = { group_key: group, industry: members[0].industry!, candidate_count: members.length,
      sub_industries: subIndustries, raw_industries: subIndustries, raw_sub_industries: subIndustries,
      industry_turnaround_score: null, persistence_3m_score: profile.score, persistence_3m_label: profile.label,
      leader_count: classified ? leaders : null, leader_ratio: classified ? round(leaders / members.length * 100, 1) : null };
    for (const period of periods) {
      industry[`avg_return_${period}_pct`] = round(means[period]);
      industry[`baseline_return_${period}_pct`] = round(baselines[period]);
      industry[`excess_return_${period}_pct`] = difference(means[period], baselines[period]);
    }
    industries.push(industry);
  }
  industries.sort((a, b) => b.candidate_count - a.candidate_count || a.industry.localeCompare(b.industry));
  return { board: { ...board, candidates }, taxonomy: { ...taxonomy, candidates, industries } };
}
