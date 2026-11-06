import type { ReactNode } from "react";
import type { PublicLongTermCandidate } from "@shared/types/publicLongterm";
import type { CompanyFundamentalsSnapshot } from "../api/companyFundamentals";
import type { CompanyFinancialsSnapshot } from "../api/companyFinancials";
import { getCompanyFinancialValues } from "./companyFinancialValues";
import { CompanyFacts, formatCompanyMarketCap, formatCompanyMeasurement, getCompanyFacts } from "./CompanyFacts";
export { formatCompanyMarketCap, formatCompanyMeasurement, formatCompanyObservationTime } from "./CompanyFacts";

function Fact({ label, value }: { label: string; value: ReactNode }) {
  return <div className="company-fact"><dt>{label}</dt><dd className={value === "미관측" || value === "자료 없음" ? "is-unavailable" : undefined}>{value}</dd></div>;
}

export function IndustryCompanyDetails({ stock, fundamentals, fundamentalsLoading = false, financials, financialsLoading = false }: {
  stock: PublicLongTermCandidate;
  fundamentals?: CompanyFundamentalsSnapshot | null;
  fundamentalsLoading?: boolean;
  financials?: CompanyFinancialsSnapshot | null;
  financialsLoading?: boolean;
}) {
  // Feed status controls whether residual values represent real observations.
  const short = stock.short_component_status === "observed";
  const loan = stock.loan_component_status === "observed";
  // "missing" means the short-sale feed returned no recent history for this stock.
  const shortValue = (value: number | null | undefined) => stock.short_component_status === "missing" ? "자료 없음" : formatCompanyMeasurement(short ? value : null, "%");
  const stale = getCompanyFacts(stock.code, fundamentals).stale;
  const financial = getCompanyFinancialValues(stock.code, financials);
  return <>
    <CompanyFacts code={stock.code} fundamentals={fundamentals} loading={fundamentalsLoading} showMeta={false} className="public-industry-facts">
      <Fact label="14일 ATR" value={formatCompanyMeasurement(stock.atr_definition === "wilder_true_range_14_v1" ? stock.atr : null, "%")} />
      <Fact label="거래량 배율" value={formatCompanyMeasurement(stock.vol_ratio, "배")} />
      <Fact label="공매도 거래량 비중" value={shortValue(stock.short_trade_ratio)} />
      <Fact label="대차잔고 5일 변화" value={formatCompanyMeasurement(loan ? stock.loan_change_5d_pct : null, "%")} />
    </CompanyFacts>
    {stale ? <p className="company-facts-status" role="status">기업 정보 갱신이 지연되었습니다.</p> : null}
    <details className="public-industry-more">
      <summary>
        <span>더보기</span>
        <svg viewBox="0 0 12 12" fill="none" aria-hidden="true" focusable="false"><path d="m2.5 4.5 3.5 3.5 3.5-3.5" stroke="currentColor" strokeWidth="1.25" strokeLinecap="round" strokeLinejoin="round" /></svg>
      </summary>
      <dl className="public-industry-more-facts" aria-busy={financialsLoading}>
        <Fact label="재무 기준" value={financial.period} />
        <Fact label="매출액" value={financial.revenue} />
        <Fact label="영업이익" value={financial.operatingIncome} />
        <Fact label="순이익" value={financial.netIncome} />
        <Fact label="부채비율" value={financial.debtRatio} />
        <Fact label="영업이익률" value={financial.operatingMargin} />
        <Fact label="20일 평균 거래량" value={formatCompanyMeasurement(stock.avg_volume_20, "주", 0)} />
        <Fact label="20일 평균 거래대금" value={formatCompanyMarketCap(stock.avg_trading_value_20)} />
        <Fact label="60일 변동성" value={formatCompanyMeasurement(stock.volatility_60d_pct, "%")} />
        <Fact label="6개월 최대 낙폭" value={formatCompanyMeasurement(stock.max_drawdown_6m_pct, "%")} />
        <Fact label="공매도 비중 · 5일 평균" value={shortValue(stock.short_trade_ratio_5d)} />
        <Fact label="공매도 비중 · 20일 평균" value={shortValue(stock.short_trade_ratio_20d)} />
        <Fact label="공매도 거래대금 비중" value={shortValue(stock.short_trade_value_ratio)} />
        <Fact label="대차잔고" value={formatCompanyMeasurement(loan ? stock.loan_balance : null, "주", 0)} />
      </dl>
    </details>
  </>;
}
