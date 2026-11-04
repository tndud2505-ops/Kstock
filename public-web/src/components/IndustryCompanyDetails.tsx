import type { ReactNode } from "react";
import type { PublicLongTermCandidate } from "@shared/types/publicLongterm";
import { PUBLIC_METRIC_HELP } from "@shared/utils/publicMetricHelp";
import type { CompanyFundamentalsSnapshot } from "../api/companyFundamentals";
import { CompanyFacts, formatCompanyMarketCap, formatCompanyMeasurement, formatCompanyObservationTime, getCompanyFacts } from "./CompanyFacts";
export { formatCompanyMarketCap, formatCompanyMeasurement, formatCompanyObservationTime } from "./CompanyFacts";

function Fact({ label, value }: { label: string; value: ReactNode }) {
  return <div className="company-fact"><dt>{label}</dt><dd>{value}</dd></div>;
}

function ObservationTime({ value }: { value?: string | null }) {
  const full = formatCompanyObservationTime(value);
  const compact = /^\d{4}-\d{2}-\d{2}$/.test(full) ? full.slice(5).replace("-", ".")
    : full.replace(/^\d{4}\.\s*(\d{2})\.\s*(\d{2})\.\s*/, "$1.$2 ").replace(/ KST$/, "");
  return <time dateTime={full === "미관측" ? undefined : value || undefined} title={full}>{compact}</time>;
}

export function IndustryCompanyDetails({ stock, fundamentals, fundamentalsLoading = false, observedAt }: {
  stock: PublicLongTermCandidate;
  fundamentals?: CompanyFundamentalsSnapshot | null;
  fundamentalsLoading?: boolean;
  observedAt?: string | null;
}) {
  const company = getCompanyFacts(stock.code, fundamentals);
  // Feed status controls whether residual values represent real observations.
  const short = stock.short_component_status === "observed";
  const loan = stock.loan_component_status === "observed";
  return <>
    <CompanyFacts code={stock.code} fundamentals={fundamentals} loading={fundamentalsLoading} showMeta={false} className="public-industry-facts">
      <Fact label="14일 ATR" value={formatCompanyMeasurement(stock.atr_definition === "wilder_true_range_14_v1" ? stock.atr : null, "%")} />
      <Fact label="거래량 배율" value={formatCompanyMeasurement(stock.vol_ratio, "배")} />
      <Fact label="공매도 거래량 비중" value={formatCompanyMeasurement(short ? stock.short_trade_ratio : null, "%")} />
      <Fact label="대차잔고 5일 변화" value={formatCompanyMeasurement(loan ? stock.loan_change_5d_pct : null, "%")} />
    </CompanyFacts>
    <details className="public-industry-more">
      <summary>더보기</summary>
      <dl className="public-industry-more-facts">
        <Fact label="20일 평균 거래량" value={formatCompanyMeasurement(stock.avg_volume_20, "주", 0)} />
        <Fact label="20일 평균 거래대금" value={formatCompanyMarketCap(stock.avg_trading_value_20)} />
        <Fact label="60일 변동성" value={formatCompanyMeasurement(stock.volatility_60d_pct, "%")} />
        <Fact label="6개월 최대 낙폭" value={formatCompanyMeasurement(stock.max_drawdown_6m_pct, "%")} />
        <Fact label="공매도 비중 · 5일 평균" value={formatCompanyMeasurement(short ? stock.short_trade_ratio_5d : null, "%")} />
        <Fact label="공매도 비중 · 20일 평균" value={formatCompanyMeasurement(short ? stock.short_trade_ratio_20d : null, "%")} />
        <Fact label="공매도 거래대금 비중" value={formatCompanyMeasurement(short ? stock.short_trade_value_ratio : null, "%")} />
        <Fact label="대차잔고" value={formatCompanyMeasurement(loan ? stock.loan_balance : null, "주", 0)} />
      </dl>
      <div className="public-industry-definitions">
        <p>PER은 주가수익비율, PBR은 주가순자산비율, ROE는 자기자본이익률입니다. 재무 기준기간과 연결·별도 기준은 제공되지 않으며, 음수는 원자료 그대로 표시합니다.</p>
        <p>14일 ATR은 갭을 포함한 일별 진폭의 와일더 평균을 종가로 나눈 비율이며 방향이나 상승확률을 뜻하지 않습니다. 거래량 배율은 공개 가격 자료의 평균 대비 배율로 1배가 평균과 같습니다.</p>
        <p>{PUBLIC_METRIC_HELP.shortTradeRatio} {PUBLIC_METRIC_HELP.loanChange5d}</p>
      </div>
    </details>
    <p className="public-industry-data-meta"><span>키움증권 · 기업 <ObservationTime value={company.collectedAt} />{company.stale ? " · 자료 지연" : ""}</span><span>가격 <ObservationTime value={observedAt} /></span><span>수급 <ObservationTime value={stock.anomaly_as_of_date} /></span></p>
  </>;
}
