export type CompanyFundamentals = {
  code: string;
  name: string;
  market_cap_krw: number | null;
  per: number | null;
  pbr: number | null;
  roe: number | null;
  collected_at: string | null;
  status: "observed" | "stale" | "unavailable";
};

export type CompanyFundamentalsSnapshot = {
  schema_version: 1;
  source: "kiwoom_rest_ka10001";
  updated_at: string;
  stocks: Record<string, CompanyFundamentals>;
};

function record(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function timestamp(value: unknown): string | null {
  return typeof value === "string" && value.trim() && Number.isFinite(Date.parse(value)) ? value : null;
}

function finite(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

/** Reject mismatched identities; independently missing measurements remain null. */
export function parseCompanyFundamentalsSnapshot(value: unknown): CompanyFundamentalsSnapshot | null {
  if (!record(value) || value.schema_version !== 1 || value.source !== "kiwoom_rest_ka10001"
    || !timestamp(value.updated_at) || !record(value.stocks)) return null;
  const stocks: Record<string, CompanyFundamentals> = {};
  for (const [code, item] of Object.entries(value.stocks)) {
    if (!/^\d{6}$/.test(code) || !record(item) || item.code !== code || typeof item.name !== "string" || !item.name.trim()
      || !["observed", "stale", "unavailable"].includes(String(item.status))) continue;
    const status = item.status as CompanyFundamentals["status"];
    const measurement = (field: string) => status === "unavailable" ? null : finite(item[field]);
    stocks[code] = {
      code, name: item.name.trim(), status, collected_at: timestamp(item.collected_at),
      market_cap_krw: measurement("market_cap_krw"), per: measurement("per"), pbr: measurement("pbr"), roe: measurement("roe"),
    };
  }
  return { schema_version: 1, source: "kiwoom_rest_ka10001", updated_at: value.updated_at as string, stocks };
}

/** Optional public file only: never fall back to a broker or runtime API. */
export async function fetchCompanyFundamentals({ signal }: { signal?: AbortSignal } = {}): Promise<CompanyFundamentalsSnapshot | null> {
  try {
    const response = await fetch("/data/company-fundamentals.json", { signal, headers: { Accept: "application/json" } });
    if (!response.ok) return null;
    return parseCompanyFundamentalsSnapshot(await response.json());
  } catch {
    return null;
  }
}
