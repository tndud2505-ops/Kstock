import type { ReactNode } from "react";
import type { PublicLongTermCandidate } from "@shared/types/publicLongterm";
import { publicShortTradeValueRatio } from "@shared/adapters/publicReadModels";
import type { CompanyFundamentalsSnapshot } from "../api/companyFundamentals";
import type { CompanyFinancialsSnapshot } from "../api/companyFinancials";
import { getCompanyFinancialValues } from "./companyFinancialValues";
import { formatCompanyMarketCap, formatCompanyMeasurement, formatCompanyObservationTime, getCompanyFacts } from "./CompanyFacts";
import { PUBLIC_METRIC_HELP, PUBLIC_COMPANY_HELP_ENTRIES, PUBLIC_FINANCIAL_HELP_ENTRIES, PUBLIC_SHORT_LOAN_HELP_ENTRIES } from "@shared/utils/publicMetricHelp";
import { PUBLIC_SCORE_HELP_ENTRIES } from "@shared/utils/publicChartScoreHelp";
import { DetailHelp, MetricHelpEntries } from "../features/chartPatterns/DetailHelp";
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
  const company = getCompanyFacts(stock.code, fundamentals);
  const financial = getCompanyFinancialValues(stock.code, financials);
  const financialItem = financials?.stocks[stock.code];
  const observedFinancial = financialItem?.code === stock.code && financialItem.status === "observed" ? financialItem : null;
  return <>
    <div className="industry-company-help"><span>지표·산출 기준</span><DetailHelp title="종목 정보">
      <p>기업 정보 수집: {formatCompanyObservationTime(company.collectedAt)}<br />공매도·대차 기준: {stock.anomaly_as_of_date || "미관측"}</p>
      <MetricHelpEntries entries={[...PUBLIC_COMPANY_HELP_ENTRIES, ["14일 ATR", PUBLIC_METRIC_HELP.atr], ["거래량 배율", PUBLIC_METRIC_HELP.volumeRatio], ["20일 평균 거래량", PUBLIC_METRIC_HELP.averageVolume20], ["20일 평균 거래대금", PUBLIC_METRIC_HELP.averageTradeValue20], ["60일 변동성", PUBLIC_METRIC_HELP.volatility60], ["6개월 최대 낙폭", PUBLIC_METRIC_HELP.drawdown6m], ...PUBLIC_FINANCIAL_HELP_ENTRIES]} />
      <p>현재 재무 기준: {financial.period} · 결산일 {observedFinancial?.period_end || "미관측"} · {observedFinancial ? observedFinancial.cumulative_income ? "누적 손익" : "당기금액 · 누적 여부 미확인" : "미관측"}<br />재무 자료 갱신: {formatCompanyObservationTime(financials?.updated_at)}</p>
      <MetricHelpEntries entries={PUBLIC_SHORT_LOAN_HELP_ENTRIES} />
      <MetricHelpEntries entries={[["산업 대비 기준선", PUBLIC_METRIC_HELP.industryBaseline]]} />
      <p>아래 사용자 점수는 종목 상세에서 사용하는 비교 점수이며, 산업 페이지의 장기 연구 점수와는 별개입니다.</p>
      <MetricHelpEntries entries={PUBLIC_SCORE_HELP_ENTRIES} />
      <MetricHelpEntries entries={[["공시 분류", PUBLIC_METRIC_HELP.disclosureCategory]]} />
    </DetailHelp></div>
    {fundamentalsLoading ? <p className="company-facts-status" role="status">기업 정보를 불러오는 중입니다.</p>
      : !company.available ? <p className="company-facts-status" role="status">이 기업의 공개 기업 정보를 이용할 수 없습니다.</p> : null}
    <dl className="company-facts-grid public-industry-facts">
      {company.facts.map(fact => <Fact key={fact.label} label={fact.label} value={fact.value} />)}
      <Fact label="14일 ATR" value={formatCompanyMeasurement(stock.atr_definition === "wilder_true_range_14_v1" ? stock.atr : null, "%")} />
      <Fact label="거래량 배율" value={formatCompanyMeasurement(stock.vol_ratio, "배")} />
      <Fact label="공매도 거래량 비중" value={shortValue(stock.short_trade_ratio)} />
      <Fact label="대차잔고 5일 변화" value={formatCompanyMeasurement(loan ? stock.loan_change_5d_pct : null, "%")} />
    </dl>
    {company.stale ? <p className="company-facts-status" role="status">기업 정보 갱신이 지연되었습니다.</p> : null}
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
        <Fact label="공매도 거래대금 비중" value={shortValue(publicShortTradeValueRatio(stock))} />
        <Fact label="공매도 거래대금" value={stock.short_component_status === "missing" ? "자료 없음" : formatCompanyMarketCap(short ? stock.short_trade_value_krw : null)} />
        <Fact label="거래대금 · 직전 40일 평균 대비" value={formatCompanyMeasurement(short ? stock.short_trade_value_40d_multiple : null, "배")} />
        <Fact label="공매도 평균 체결가" value={formatCompanyMeasurement(short ? stock.short_avg_price_krw : null, "원", 0)} />
        <Fact label="대차잔고" value={formatCompanyMeasurement(loan ? stock.loan_balance : null, "주", 0)} />
        <Fact label="KSTOCK 위험점수" value={formatCompanyMeasurement(stock.anomaly_risk_score, "점", 1)} />
      </dl>
    </details>
  </>;
}
