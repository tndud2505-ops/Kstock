import type { CompanyFinancialsSnapshot } from "../api/companyFinancials";
import { formatCompanyMarketCap, formatCompanyMeasurement } from "./CompanyFacts";

export const formatCompanyFinancialAmount = formatCompanyMarketCap;

/** Shared units and denominator guards for the industry and stock surfaces. */
export function getCompanyFinancialValues(code: string, snapshot?: CompanyFinancialsSnapshot | null) {
  const item = snapshot?.stocks[code];
  const row = item?.code === code && item.status === "observed" ? item : null;
  const ratio = (numerator: number | null | undefined, denominator: number | null | undefined) =>
    typeof numerator === "number" && Number.isFinite(numerator) && typeof denominator === "number"
      && Number.isFinite(denominator) && denominator > 0 ? formatCompanyMeasurement(numerator / denominator * 100, "%") : "미관측";
  return {
    period: row?.period_label && row.fs_div ? `${row.period_label} · ${row.fs_div === "CFS" ? "연결" : "별도"}` : "미관측",
    revenue: formatCompanyFinancialAmount(row?.revenue_krw),
    operatingIncome: formatCompanyFinancialAmount(row?.operating_income_krw),
    netIncome: formatCompanyFinancialAmount(row?.net_income_krw),
    debtRatio: ratio(row?.total_liabilities_krw, row?.total_equity_krw),
    operatingMargin: ratio(row?.operating_income_krw, row?.revenue_krw),
  };
}
