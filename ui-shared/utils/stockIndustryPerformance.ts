import type { PublicLongTermBoard, PublicLongTermTaxonomy } from "../types/publicLongterm";
import type { PublicStockIndustryPerformance, PublicStockIndustryPerformancePeriod } from "../types/publicStocks";

type PeriodDefinition = {
  key: PublicStockIndustryPerformancePeriod["key"];
  label: string;
  stockKey: "return_5d_pct" | "return_1m_pct" | "return_3m_pct" | "return_6m_pct" | "return_12m_pct";
  industryKey: "avg_return_5d_pct" | "avg_return_1m_pct" | "avg_return_3m_pct" | "avg_return_6m_pct" | "avg_return_12m_pct";
  marketKey: "baseline_return_5d_pct" | "baseline_return_1m_pct" | "baseline_return_3m_pct" | "baseline_return_6m_pct" | "baseline_return_12m_pct";
  excessKey: "industry_excess_return_5d_pct" | "industry_excess_return_1m_pct" | "industry_excess_return_3m_pct" | "industry_excess_return_6m_pct" | "industry_excess_return_12m_pct";
};

const PERIODS: PeriodDefinition[] = [
  { key: "5d", label: "5D", stockKey: "return_5d_pct", industryKey: "avg_return_5d_pct", marketKey: "baseline_return_5d_pct", excessKey: "industry_excess_return_5d_pct" },
  { key: "1m", label: "1M", stockKey: "return_1m_pct", industryKey: "avg_return_1m_pct", marketKey: "baseline_return_1m_pct", excessKey: "industry_excess_return_1m_pct" },
  { key: "3m", label: "3M", stockKey: "return_3m_pct", industryKey: "avg_return_3m_pct", marketKey: "baseline_return_3m_pct", excessKey: "industry_excess_return_3m_pct" },
  { key: "6m", label: "6M", stockKey: "return_6m_pct", industryKey: "avg_return_6m_pct", marketKey: "baseline_return_6m_pct", excessKey: "industry_excess_return_6m_pct" },
  { key: "12m", label: "12M", stockKey: "return_12m_pct", industryKey: "avg_return_12m_pct", marketKey: "baseline_return_12m_pct", excessKey: "industry_excess_return_12m_pct" },
];

function numberValue(value: unknown) {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function normalize(value: unknown) {
  return String(value || "").trim().toLowerCase().replace(/[\s-]+/g, "_");
}

function normalizedCode(value: unknown) {
  return String(value || "").trim().toUpperCase().replace(/^A/, "");
}

export function buildPublicStockIndustryPerformance({
  code,
  board,
  taxonomy,
}: {
  code: string;
  board: PublicLongTermBoard | null | undefined;
  taxonomy: PublicLongTermTaxonomy | null | undefined;
}): PublicStockIndustryPerformance | null {
  const candidate = (board?.candidates || []).find((item) => normalizedCode(item.code) === normalizedCode(code));
  const groupKey = String(candidate?.group_key || candidate?.industry || "").trim();
  if (!candidate || !groupKey) return null;

  const industry = (taxonomy?.industries || []).find((item) => (
    normalize(item.group_key || item.industry) === normalize(groupKey)
  ));
  if (!industry) return null;

  const periods = PERIODS.map((period) => {
    const stockReturn = numberValue(candidate[period.stockKey]);
    const industryReturn = numberValue(industry[period.industryKey]);
    const marketReturn = numberValue(industry[period.marketKey]);
    const explicitExcess = numberValue(candidate[period.excessKey]);
    return {
      key: period.key,
      label: period.label,
      stock_return_pct: stockReturn,
      industry_return_pct: industryReturn,
      market_return_pct: marketReturn,
      excess_return_pct: explicitExcess ?? (
        stockReturn === null || industryReturn === null ? null : Number((stockReturn - industryReturn).toFixed(2))
      ),
    } satisfies PublicStockIndustryPerformancePeriod;
  });

  return {
    code: normalizedCode(candidate.code),
    stock_name: candidate.name,
    group_key: String(industry.group_key || groupKey),
    industry_label: String(industry.industry || industry.group_key || groupKey),
    sub_industry_label: candidate.sub_industry || null,
    candidate_count: numberValue(industry.candidate_count),
    as_of: taxonomy?.updated_at || board?.updated_at || board?.snapshot_scanned_at || null,
    periods,
  };
}
