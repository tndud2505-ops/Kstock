export type CompanyFinancials = {
  code: string;
  name: string;
  status: "observed" | "unavailable";
  bsns_year: number | null;
  reprt_code: string | null;
  period_label: string | null;
  fs_div: "CFS" | "OFS" | null;
  period_end: string | null;
  cumulative_income: boolean;
  revenue_krw: number | null;
  operating_income_krw: number | null;
  net_income_krw: number | null;
  total_assets_krw: number | null;
  total_liabilities_krw: number | null;
  total_equity_krw: number | null;
  rcept_no: string | null;
};

export type CompanyFinancialsSnapshot = {
  schema_version: 1;
  source: "opendart_fnlttMultiAcnt";
  updated_at: string;
  stocks: Record<string, CompanyFinancials>;
};

const reports: Record<string, string> = { "11013": "1분기", "11012": "반기", "11014": "3분기", "11011": "사업보고서" };
const metrics = ["revenue_krw", "operating_income_krw", "net_income_krw", "total_assets_krw", "total_liabilities_krw", "total_equity_krw"] as const;
const record = (value: unknown): value is Record<string, unknown> => typeof value === "object" && value !== null && !Array.isArray(value);
const amount = (value: unknown): number | null => typeof value === "number" && Number.isSafeInteger(value) ? value : null;

/** Optional report observations keep their period, regardless of collection day. */
export function parseCompanyFinancialsSnapshot(value: unknown): CompanyFinancialsSnapshot | null {
  if (!record(value) || value.schema_version !== 1 || value.source !== "opendart_fnlttMultiAcnt"
    || typeof value.updated_at !== "string" || !Number.isFinite(Date.parse(value.updated_at)) || !record(value.stocks)) return null;
  const stocks: Record<string, CompanyFinancials> = {};
  for (const [code, item] of Object.entries(value.stocks)) {
    if (!/^\d{6}$/.test(code) || !record(item) || item.code !== code || typeof item.name !== "string"
      || !["observed", "unavailable"].includes(String(item.status))) continue;
    const observed = item.status === "observed";
    if (observed && (!item.name.trim() || typeof item.bsns_year !== "number" || !Number.isInteger(item.bsns_year)
      || typeof item.reprt_code !== "string" || !reports[item.reprt_code]
      || item.period_label !== `${item.bsns_year}년 ${reports[item.reprt_code]}` || !["CFS", "OFS"].includes(String(item.fs_div))
      || typeof item.cumulative_income !== "boolean" || typeof item.rcept_no !== "string" || !/^\d{14}$/.test(item.rcept_no)
      || !metrics.some(field => amount(item[field]) !== null))) continue;
    const measurement = (field: typeof metrics[number]) => observed ? amount(item[field]) : null;
    stocks[code] = {
      code, name: item.name.trim(), status: observed ? "observed" : "unavailable",
      bsns_year: observed ? item.bsns_year as number : null, reprt_code: observed ? item.reprt_code as string : null,
      period_label: observed ? item.period_label as string : null, fs_div: observed ? item.fs_div as "CFS" | "OFS" : null,
      period_end: observed && typeof item.period_end === "string" && /^\d{4}-\d{2}-\d{2}$/.test(item.period_end) ? item.period_end : null,
      cumulative_income: observed && item.cumulative_income === true, rcept_no: observed ? item.rcept_no as string : null,
      revenue_krw: measurement("revenue_krw"), operating_income_krw: measurement("operating_income_krw"),
      net_income_krw: measurement("net_income_krw"), total_assets_krw: measurement("total_assets_krw"),
      total_liabilities_krw: measurement("total_liabilities_krw"), total_equity_krw: measurement("total_equity_krw"),
    };
  }
  return { schema_version: 1, source: "opendart_fnlttMultiAcnt", updated_at: value.updated_at, stocks };
}

export async function fetchCompanyFinancials({ signal }: { signal?: AbortSignal } = {}): Promise<CompanyFinancialsSnapshot | null> {
  try {
    const response = await fetch("/data/company-financials.json", { signal, headers: { Accept: "application/json" } });
    return response.ok ? parseCompanyFinancialsSnapshot(await response.json()) : null;
  } catch {
    return null;
  }
}
