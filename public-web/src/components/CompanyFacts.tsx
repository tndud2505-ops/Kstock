import type { ReactNode } from "react";
import type { CompanyFundamentalsSnapshot } from "../api/companyFundamentals";
import "./CompanyFacts.css";

export function formatCompanyMeasurement(value: number | null | undefined, unit = "", digits = 2): string {
  if (typeof value !== "number" || !Number.isFinite(value)) return "미관측";
  const minimum = 10 ** -digits;
  const text = value !== 0 && Math.abs(value) < minimum
    ? `${value < 0 ? "−" : ""}<${minimum}`
    : value.toLocaleString("ko-KR", { maximumFractionDigits: digits });
  return `${text}${unit}`;
}

export function formatCompanyMarketCap(value: number | null | undefined): string {
  if (typeof value !== "number" || !Number.isFinite(value)) return "미관측";
  return Math.abs(value) >= 1e12 ? formatCompanyMeasurement(value / 1e12, "조 원") : formatCompanyMeasurement(value / 1e8, "억 원");
}

/** Kiwoom leaves PER blank for loss-making companies; a negative ROE identifies that case. */
export function formatCompanyPer(per: number | null | undefined, roe: number | null | undefined, missing = "미관측"): string {
  if (typeof per === "number" && Number.isFinite(per)) return formatCompanyMeasurement(per, "배");
  return typeof roe === "number" && Number.isFinite(roe) && roe < 0 ? "적자" : missing;
}

export function formatCompanyObservationTime(value: string | null | undefined): string {
  if (!value || !Number.isFinite(Date.parse(value))) return "미관측";
  if (/^\d{4}-\d{2}-\d{2}$/.test(value)) return value;
  return `${new Date(value).toLocaleString("ko-KR", { timeZone: "Asia/Seoul", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hourCycle: "h23" })} KST`;
}

/** One identity-checked source for company facts on industry and stock pages. */
export function getCompanyFacts(code: string, fundamentals?: CompanyFundamentalsSnapshot | null) {
  const item = fundamentals?.stocks[code];
  const available = Boolean(item && item.code === code && item.status !== "unavailable");
  return {
    available,
    collectedAt: item?.code === code ? item.collected_at : null,
    stale: available && item?.status === "stale",
    facts: [
      { label: "시가총액", value: formatCompanyMarketCap(available ? item?.market_cap_krw : null) },
      { label: "PER", value: available ? formatCompanyPer(item?.per, item?.roe) : "미관측" },
      { label: "PBR", value: formatCompanyMeasurement(available ? item?.pbr : null, "배") },
      { label: "ROE", value: formatCompanyMeasurement(available ? item?.roe : null, "%") },
    ],
  };
}

export type CompanyFactsProps = {
  code: string;
  fundamentals?: CompanyFundamentalsSnapshot | null;
  loading?: boolean;
  /** Disable when the parent combines company, price and flow dates in one line. */
  showMeta?: boolean;
  /** Additional metric cells in the same grid. */
  children?: ReactNode;
  className?: string;
};

export function CompanyFacts({ code, fundamentals, loading = false, showMeta = true, children, className = "" }: CompanyFactsProps) {
  const company = getCompanyFacts(code, fundamentals);
  return <>
    {loading ? <p className="company-facts-status" role="status">기업 정보를 불러오는 중입니다.</p>
      : !company.available ? <p className="company-facts-status" role="status">이 기업의 공개 기업 정보를 이용할 수 없습니다.</p> : null}
    <dl className={`company-facts-grid ${className}`.trim()}>
      {company.facts.map(fact => <div className="company-fact" key={fact.label}><dt>{fact.label}</dt><dd className={fact.value === "미관측" ? "is-unavailable" : undefined}>{fact.value}</dd></div>)}
      {children}
    </dl>
    {showMeta ? <p className="company-facts-meta">키움증권 · 기업 {formatCompanyObservationTime(company.collectedAt)}{company.stale ? " · 자료 지연" : ""}</p> : null}
  </>;
}
