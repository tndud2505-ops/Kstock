import type { PublicSignalRow } from "@shared/types/publicSignals";
import { formatPublicIndustryLabel } from "@shared/utils/publicLabels";

export type IndustryRow = Pick<PublicSignalRow, "group_key" | "rs_group_key">;
// Public display uses the stored industry identity; legacy trading groups are untouched.
export function publicIndustryKey(row: IndustryRow): string {
  const official = row.rs_group_key?.trim();
  return official?.startsWith("industry:") && official.slice(9).trim()
    ? official : String(row.group_key || "").trim();
}
export function publicIndustryLabel(key: string | null | undefined): string {
  return key?.startsWith("industry:") ? key.slice(9).trim() : formatPublicIndustryLabel(key);
}
const industryAliases = [
  { key: "insurance", label: "보험", matches: /보험/ },
  { key: "auto", label: "자동차", matches: /자동차.*(제조업|부품)/ },
  { key: "shipbuilding", label: "조선", matches: /선박.*건조업/ },
];
export function verifiedPublicIndustryAlias(key: string): string | undefined {
  return key.startsWith("industry:")
    ? industryAliases.find(alias => alias.matches.test(publicIndustryLabel(key)))?.key : undefined;
}
export function publicIndustrySearchText(row: IndustryRow): string {
  const key = publicIndustryKey(row), label = publicIndustryLabel(key);
  return [key, label, ...industryAliases.filter(alias => alias.matches.test(label)).flatMap(alias => [alias.key, alias.label])].join(" ");
}
export function matchesPublicIndustry(row: IndustryRow, selected: string): boolean {
  if (!selected) return true;
  const key = publicIndustryKey(row);
  if (key === selected) return true;
  // "Other" is a missing-classification bucket, not a legacy broad industry.
  // An official identity must agree with both its menu count and its filter.
  if (selected === "other") return false;
  // Keep old bookmarked broad filters where the official industry verifies the category.
  const alias = industryAliases.find(item => item.key === selected);
  if (key.startsWith("industry:") && alias) return alias.matches.test(publicIndustryLabel(key));
  // Unmapped old bookmarks retain their saved category membership. New choices use
  // exact industry identities; do not invent mappings for ambiguous industries.
  return String(row.group_key || "") === selected;
}
