import type { ReactNode } from "react";
import type { PublicLongTermCandidate } from "@shared/types/publicLongterm";
import { PublicInfoHint } from "@shared/components/PublicInfoHint";
import { PUBLIC_METRIC_HELP } from "@shared/utils/publicMetricHelp";
import type { CompanyFundamentalsSnapshot } from "../api/companyFundamentals";

export type IndustryCompanyDetailTab = "company" | "trading" | "flows";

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

export function formatCompanyObservationTime(value: string | null | undefined): string {
  if (!value || !Number.isFinite(Date.parse(value))) return "미관측";
  // A date-only observation does not imply a collection time.
  if (/^\d{4}-\d{2}-\d{2}$/.test(value)) return value;
  return `${new Date(value).toLocaleString("ko-KR", { timeZone: "Asia/Seoul", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hourCycle: "h23" })} KST`;
}

function Fact({ label, value, help }: { label: string; value: ReactNode; help?: string }) {
  return <div className="public-industry-fact"><dt>{label}{help ? <> <PublicInfoHint label={label} detail={help}>ⓘ</PublicInfoHint></> : null}</dt><dd>{value}</dd></div>;
}

export function IndustryCompanyDetails({ stock, tab, fundamentals, fundamentalsLoading = false, observedAt }: {
  stock: PublicLongTermCandidate;
  tab: IndustryCompanyDetailTab;
  fundamentals?: CompanyFundamentalsSnapshot | null;
  fundamentalsLoading?: boolean;
  observedAt?: string | null;
}) {
  if (tab === "company") {
    const item = fundamentals?.stocks[stock.code];
    const available = item && item.code === stock.code && item.status !== "unavailable";
    return <>
      {fundamentalsLoading ? <p className="public-industry-data-status" role="status">기업 정보를 불러오는 중입니다.</p>
        : !available ? <p className="public-industry-data-status" role="status">이 기업의 공개 기업 정보를 이용할 수 없습니다.</p> : null}
      <dl className="public-industry-facts is-company">
        <Fact label="시가총액" value={formatCompanyMarketCap(available ? item.market_cap_krw : null)} />
        <Fact label="PER" value={formatCompanyMeasurement(available ? item.per : null, "배")} help="주가수익비율입니다. 공개 자료에 재무 기준기간과 연결·별도 기준이 없어 특정 회계기간이나 TTM 값으로 해석하지 않습니다. 음수는 원자료 그대로 표시합니다." />
        <Fact label="PBR" value={formatCompanyMeasurement(available ? item.pbr : null, "배")} help="주가순자산비율입니다. 재무 기준기간과 연결·별도 기준은 제공되지 않습니다." />
        <Fact label="ROE" value={formatCompanyMeasurement(available ? item.roe : null, "%")} help="자기자본이익률입니다. 재무 기준기간과 연결·별도 기준은 제공되지 않으며, 음수는 원자료 그대로 표시합니다." />
      </dl>
      {fundamentals ? <p className="public-industry-data-meta"><span>출처 키움증권</span><span>수집 {formatCompanyObservationTime(item?.collected_at)}</span>{item?.status === "stale" ? <span className="public-industry-stale">자료 지연</span> : null}</p> : null}
    </>;
  }
  if (tab === "trading") return <>
    <dl className="public-industry-facts">
      <Fact label="14일 ATR" value={formatCompanyMeasurement(stock.atr_definition === "wilder_true_range_14_v1" ? stock.atr : null, "%")} help="갭을 포함한 일별 진폭의 14일 와일더 평균을 종가로 나눈 비율입니다. 방향이나 상승확률을 뜻하지 않습니다." />
      <Fact label="거래량 배율" value={formatCompanyMeasurement(stock.vol_ratio, "배")} help="공개 가격 자료의 평균 대비 거래량 배율입니다. 1배는 평균과 같은 거래량을 뜻합니다." />
      <Fact label="20일 평균 거래량" value={formatCompanyMeasurement(stock.avg_volume_20, "주", 0)} />
      <Fact label="20일 평균 거래대금" value={formatCompanyMarketCap(stock.avg_trading_value_20)} />
      <Fact label="60일 변동성" value={formatCompanyMeasurement(stock.volatility_60d_pct, "%")} />
      <Fact label="6개월 최대 낙폭" value={formatCompanyMeasurement(stock.max_drawdown_6m_pct, "%")} />
    </dl>
    <p className="public-industry-data-meta">가격 자료 기준 {formatCompanyObservationTime(observedAt)}</p>
  </>;

  // Component statuses describe whether a feed was actually observed. Never
  // promote an unavailable component's residual numbers into observations.
  const short = stock.short_component_status === "observed";
  const loan = stock.loan_component_status === "observed";
  return <>
    <dl className="public-industry-facts">
      <Fact label="공매도 거래량 비중" value={formatCompanyMeasurement(short ? stock.short_trade_ratio : null, "%")} help={PUBLIC_METRIC_HELP.shortTradeRatio} />
      <Fact label="공매도 비중 · 5일 평균" value={formatCompanyMeasurement(short ? stock.short_trade_ratio_5d : null, "%")} help={PUBLIC_METRIC_HELP.shortTradeRatio5d} />
      <Fact label="공매도 비중 · 20일 평균" value={formatCompanyMeasurement(short ? stock.short_trade_ratio_20d : null, "%")} help={PUBLIC_METRIC_HELP.shortTradeRatio20d} />
      <Fact label="공매도 거래대금 비중" value={formatCompanyMeasurement(short ? stock.short_trade_value_ratio : null, "%")} help={PUBLIC_METRIC_HELP.shortTradeValueRatio} />
      <Fact label="대차잔고" value={formatCompanyMeasurement(loan ? stock.loan_balance : null, "주", 0)} help={PUBLIC_METRIC_HELP.loanBalance} />
      <Fact label="대차잔고 · 5일 변화" value={formatCompanyMeasurement(loan ? stock.loan_change_5d_pct : null, "%")} help={PUBLIC_METRIC_HELP.loanChange5d} />
    </dl>
    <p className="public-industry-data-meta">수급 자료 기준 {formatCompanyObservationTime(stock.anomaly_as_of_date)}</p>
  </>;
}
