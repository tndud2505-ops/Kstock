import groups from "../../../config/industry_groups.json";
import { verifiedPublicIndustryAlias } from "./publicIndustry";
import type { PublicLongTermIndustry } from "@shared/types/publicLongterm";

// KSTOCK parents shared with long-term trading; official labels stay available.
export function publicComparisonIndustry(identity: string) {
  const official = identity.startsWith("industry:") ? identity.slice(9).trim() : "";
  if (!official) return { key: "other", label: "기타/미분류", official: "" };
  const parent = groups.find(group => group.industries.includes(official));
  // A new official label stays visible until its parent has been reviewed.
  return { key: parent?.key || official, label: parent?.label || official, official };
}

export function normalizeComparisonIndustryKey(value: string) {
  return value.trim().replace(/[\s\/-]+/g, "_").toLowerCase();
}

export function resolveComparisonIndustryRoute(requested: string, industries: PublicLongTermIndustry[]) {
  const normalized = normalizeComparisonIndustryKey(requested);
  const direct = industries.find(group => normalizeComparisonIndustryKey(group.group_key || group.industry) === normalized);
  if (direct) return { key: direct.group_key || direct.industry, subIndustry: "" };
  for (const group of industries) {
    const official = (group.sub_industries || []).find(label =>
      normalizeComparisonIndustryKey(label) === normalized || normalizeComparisonIndustryKey(`industry:${label}`) === normalized);
    if (official) return { key: group.group_key || group.industry, subIndustry: official };
  }
  // Old verified broad bookmarks resolve only through actual official members.
  const legacy = industries.find(group => (group.sub_industries || []).some(label => verifiedPublicIndustryAlias(`industry:${label}`) === requested));
  return legacy ? { key: legacy.group_key || legacy.industry, subIndustry: "" } : null;
}
