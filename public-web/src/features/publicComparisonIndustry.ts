import groups from "../../../config/industry_groups.json";
import { verifiedPublicIndustryAlias, publicIndustryKey, publicIndustryLabel, matchesPublicIndustry, type IndustryRow } from "./publicIndustry";
import type { PublicLongTermIndustry } from "@shared/types/publicLongterm";

// KSTOCK parents shared with long-term trading; official labels stay available.
export function publicComparisonIndustry(identity: string) {
  const official = identity.startsWith("industry:") ? identity.slice(9).trim() : "";
  if (!official) return { key: "other", label: "기타/미분류", official: "" };
  const parent = groups.find(group => group.industries.includes(official));
  // A new official label stays visible until its parent has been reviewed.
  return { key: parent?.key || official, label: parent?.label || official, official };
}

// Namespaced parent choices preserve the meaning of older leaf/legacy URLs.
export function scannerIndustryLabel(value: string) {
  if (!value.startsWith("sector:")) return publicIndustryLabel(value);
  const key = value.slice(7);
  return groups.find(group => group.key === key)?.label || (key === "other" ? "기타/미분류" : key);
}
export function matchesScannerIndustry(row: IndustryRow, selected: string) {
  return selected.startsWith("sector:")
    ? publicComparisonIndustry(publicIndustryKey(row)).key === selected.slice(7)
    : matchesPublicIndustry(row, selected);
}
export function matchesScannerIndustries(row: IndustryRow, selected: readonly string[]) {
  return selected.length === 0 || selected.some(key => matchesScannerIndustry(row, key));
}
export function scannerIndustryOptions(rows: IndustryRow[]) {
  const parents = new Map<string, { value: string; label: string; count: number; children: { value: string; label: string; count: number }[] }>();
  for (const row of rows) {
    const identity = publicIndustryKey(row), parent = publicComparisonIndustry(identity);
    const value = `sector:${parent.key}`;
    let group = parents.get(value);
    if (!group) { group = { value, label: parent.label, count: 0, children: [] }; parents.set(value, group); }
    group.count++;
    if (parent.official) {
      const child = group.children.find(item => item.value === identity);
      if (child) child.count++;
      else group.children.push({ value: identity, label: parent.official, count: 1 });
    }
  }
  return [...parents.values()].map(group => ({ ...group, children: group.children.sort((a, b) => a.label.localeCompare(b.label, "ko")) }))
    .sort((a, b) => b.count - a.count || a.label.localeCompare(b.label, "ko"));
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
