import { useEffect, type ReactNode } from "react";
import { normalizePublicStockDetail } from "@shared/adapters/publicReadModels";
import { StockPriceChart } from "@shared/components/StockPriceChart";
import { PublicInfoHint } from "@shared/components/PublicInfoHint";
import type { PublicAnomalySummary } from "@shared/types/publicAnomaly";
import type {
  PublicStockChart,
  PublicStockCandle,
  PublicStockDetail,
  PublicStockDisclosureItem,
} from "@shared/types/publicStocks";
import { formatInteger, formatNumber } from "@shared/utils/formatters";
import { formatPublicChartCondition, formatPublicIndustryLabel } from "@shared/utils/publicLabels";
import { rsLeadLagStatusLabel } from "@shared/lib/rsLeadLag";
import { RS_LEAD_LAG_STATUS_HELP, RS_LEAD_LAG_TERMS } from "@shared/utils/rsLeadLagTerms";
import type { StockRsLeadLagRoleSummary } from "../utils/stockRsLeadLagRole";

const MIN_RENDERABLE_CANDLES = 20;

function numberValue(value: unknown) {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function displayNumber(value: unknown, digits = 1, suffix = "") {
  const numeric = numberValue(value);
  return numeric === null ? "미관측" : `${formatNumber(numeric, digits)}${suffix}`;
}

function displaySignedPercent(value: unknown, digits = 2) {
  const numeric = numberValue(value);
  if (numeric === null) return "미관측";
  const sign = numeric > 0 ? "+" : "";
  return `${sign}${formatNumber(numeric, digits)}%`;
}

function displayQuantity(value: unknown) {
  const numeric = numberValue(value);
  return numeric === null ? "미관측" : `${formatInteger(numeric)}주`;
}

function displayPrice(value: unknown) {
  const numeric = numberValue(value);
  return numeric === null ? "미관측" : `${formatNumber(numeric, 0)}원`;
}

function displayWon(value: unknown) {
  const numeric = numberValue(value);
  return numeric === null ? "미관측" : `${formatInteger(numeric)}원`;
}

function displayMultiple(value: unknown) {
  const numeric = numberValue(value);
  return numeric === null ? "미관측" : `${formatNumber(numeric, 2)}배`;
}

function displayDate(value: string | null | undefined) {
  if (!value) return "기준일 미관측";
  if (/^\d{8}$/.test(value)) return `${value.slice(0, 4)}.${value.slice(4, 6)}.${value.slice(6, 8)}`;
  return value;
}

function labelForSignalState(value: string | null | undefined) {
  const labels: Record<string, string> = {
    BULLISH_CANDIDATE: "상승 신호 우세",
    NEUTRAL: "관망",
    BEARISH_WATCH: "하락 주의",
    BREAKDOWN: "지지 이탈",
    READ_ONLY: "읽기 전용",
  };
  return value ? labels[value] || value.replace(/_/g, " ") : "상태 미분류";
}

function scoreTone(value: number | null) {
  if (value === null) return "is-muted";
  if (value >= 70) return "is-positive";
  if (value < 50) return "is-warning";
  return "is-neutral";
}

function completeCandles(chart: PublicStockChart | null | undefined) {
  return (chart?.candles || [])
    .filter((candle) => numberValue(candle.close) !== null)
    .sort((left, right) => String(left.date || "").localeCompare(String(right.date || "")));
}

function closeMovePct(candles: PublicStockCandle[]) {
  const latest = candles[candles.length - 1];
  const previous = candles[candles.length - 2];
  const close = numberValue(latest?.close);
  const previousClose = numberValue(previous?.close);
  if (close === null || previousClose === null || previousClose === 0) return null;
  return ((close - previousClose) / previousClose) * 100;
}

function pickForeignAverage(chart: PublicStockChart | null | undefined) {
  if (chart?.foreign_avg_source !== "scan_snapshot" || chart?.foreign_avg_method !== "gross_foreign_buy_vwap_v1") return null;
  if (!chart.foreign_avg || typeof chart.foreign_avg !== "object" || Array.isArray(chart.foreign_avg)) return null;
  for (const key of ["20d", "40d", "5d", "60d", "120d"]) {
    const value = numberValue(chart.foreign_avg[key]);
    if (value !== null && value > 0) return { key, value };
  }
  return null;
}

function foreignAverageLabel(key: string) {
  const days = key.replace("d", "일");
  return `외국인 ${days} 매수 VWAP`;
}

function RailRows({
  rows,
}: {
  rows: Array<{ label: ReactNode; value: ReactNode; muted?: boolean }>;
}) {
  return (
    <dl className="stock-full-chart-rows">
      {rows.map((row, index) => (
        <div key={`${String(row.label)}-${index}`}>
          <dt>{row.label}</dt>
          <dd className={row.muted ? "is-muted" : undefined}>{row.value}</dd>
        </div>
      ))}
    </dl>
  );
}

function officialDisclosureUrl(value: unknown) {
  if (typeof value !== "string") return null;
  try {
    const url = new URL(value);
    return url.protocol === "https:" && url.hostname === "dart.fss.or.kr" ? url.toString() : null;
  } catch {
    return null;
  }
}

function disclosureDate(value: string | null | undefined) {
  if (!value) return "기준일 미관측";
  if (/^\d{8}$/.test(value)) return `${value.slice(0, 4)}.${value.slice(4, 6)}.${value.slice(6, 8)}`;
  return value;
}

export function StockDetailChartWorkspace({
  code,
  detailData,
  detailError,
  chart,
  disclosures = [],
  anomalySummary,
  rsRoleSummary,
  activePeriod,
  onPeriodChange,
  onExit,
  actions,
}: {
  code: string;
  detailData: PublicStockDetail | null | undefined;
  detailError: boolean;
  chart: PublicStockChart | null | undefined;
  disclosures?: PublicStockDisclosureItem[];
  anomalySummary: PublicAnomalySummary | null | undefined;
  rsRoleSummary: StockRsLeadLagRoleSummary | null | undefined;
  activePeriod: number;
  onPeriodChange: (period: number) => void;
  onExit: () => void;
  actions?: ReactNode;
}) {
  const detail = normalizePublicStockDetail(detailData);
  const candles = completeCandles(chart);
  const latest = candles[candles.length - 1];
  const latestClose = numberValue(latest?.close);
  const movePct = closeMovePct(candles);
  const foreignAverage = pickForeignAverage(chart);
  const score = numberValue(detail?.total_score);
  const anomalyPenalty = numberValue(detail?.anomaly_risk_penalty);
  const atr = detail?.atr_definition === "wilder_true_range_14_v1" ? numberValue(detail.atr) : null;
  const chartReady = candles.length >= MIN_RENDERABLE_CANDLES;
  const pattern = detail?.primary_chart_state || detail?.pattern_name;
  const disclosureRows = [...disclosures]
    .filter((item) => item && item.title)
    .sort((left, right) => (
      String(right.received_at || "").localeCompare(String(left.received_at || ""))
      || String(right.receipt_no || "").localeCompare(String(left.receipt_no || ""))
    ))
    .slice(0, 8);
  const industryKey = (detail as (PublicStockDetail & { rs_industry_key?: string | null }) | null)?.rs_industry_key
    || rsRoleSummary?.industryKey
    || null;
  const industryLabel = (detail as (PublicStockDetail & { industry_label?: string | null }) | null)?.industry_label
    || rsRoleSummary?.industryLabel
    || (detail?.group_key ? formatPublicIndustryLabel(detail.group_key) : null);
  const industryReturn20d = numberValue(rsRoleSummary?.industryReturn20d ?? detail?.industry_return_20d_pct);
  const industryReturn60d = numberValue(rsRoleSummary?.industryReturn60d ?? detail?.industry_return_60d_pct);
  const breadthPositive20d = numberValue(rsRoleSummary?.breadthPositive20d ?? detail?.breadth_positive_20d_pct);
  const industryMomentumScore = numberValue(rsRoleSummary?.industryMomentumScore ?? detail?.industry_momentum_score);
  const adjustedReturn20d = numberValue(
    rsRoleSummary?.leader?.adjustedReturn20d
      ?? rsRoleSummary?.follower?.adjustedReturn20d
      ?? detail?.industry_adjusted_return_20d_pct,
  );
  const adjustedReturn60d = numberValue(
    rsRoleSummary?.leader?.adjustedReturn60d
      ?? rsRoleSummary?.follower?.adjustedReturn60d
      ?? detail?.industry_adjusted_return_60d_pct,
  );
  const leadLagScore = numberValue(detail?.lead_lag_score ?? (rsRoleSummary ? Math.max(rsRoleSummary.leaderScore ?? 0, rsRoleSummary.followerScore ?? 0) : null));
  const riskRow = (anomalySummary?.risk_pressure || []).find((row) => row.code === code);
  const shortRow = (anomalySummary?.short_pressure || []).find((row) => row.code === code);
  const loanRow = (anomalySummary?.loan_pressure || []).find((row) => row.code === code);
  const shortTradeRatio = shortRow?.short_trade_ratio ?? riskRow?.short_trade_ratio ?? detail?.short_trade_ratio;
  const shortTradeRatio5d = shortRow?.short_trade_ratio_5d ?? riskRow?.short_trade_ratio_5d ?? detail?.short_trade_ratio_5d;
  const shortTradeRatio20d = shortRow?.short_trade_ratio_20d ?? riskRow?.short_trade_ratio_20d ?? detail?.short_trade_ratio_20d;
  const shortTradeQuantity = shortRow?.short_trade_qty ?? riskRow?.short_trade_qty ?? detail?.short_trade_qty;
  const shortTradeQuantity5d = shortRow?.short_trade_qty_5d ?? riskRow?.short_trade_qty_5d ?? detail?.short_trade_qty_5d;
  const shortTradeQuantity20d = shortRow?.short_trade_qty_20d ?? riskRow?.short_trade_qty_20d ?? detail?.short_trade_qty_20d;
  const shortTradeValue = shortRow?.short_trade_value_krw ?? riskRow?.short_trade_value_krw ?? detail?.short_trade_value_krw;
  const shortTradeValueRatio = shortRow?.short_trade_value_ratio ?? riskRow?.short_trade_value_ratio ?? detail?.short_trade_value_ratio;
  const shortTradeValue40dAverage = shortRow?.short_trade_value_40d_avg_krw ?? riskRow?.short_trade_value_40d_avg_krw ?? detail?.short_trade_value_40d_avg_krw;
  const shortTradeValue40dMultiple = shortRow?.short_trade_value_40d_multiple ?? riskRow?.short_trade_value_40d_multiple ?? detail?.short_trade_value_40d_multiple;
  const shortAveragePrice = shortRow?.short_avg_price_krw ?? riskRow?.short_avg_price_krw ?? detail?.short_avg_price_krw;
  const loanChange = loanRow?.loan_change_5d_pct ?? riskRow?.loan_change_5d_pct ?? detail?.loan_change_5d_pct;
  const loanBalance = loanRow?.loan_balance ?? riskRow?.loan_balance ?? detail?.loan_balance;
  const anomalyAsOfDate = anomalySummary?.snapshot?.as_of_date || detail?.anomaly_as_of_date;
  const rsRoleRows: Array<{ label: ReactNode; value: ReactNode; muted?: boolean }> = [];
  if (numberValue(rsRoleSummary?.leaderScore) !== null) {
    rsRoleRows.push({
      label: <PublicInfoHint label={RS_LEAD_LAG_TERMS.leaderScore.label} detail={RS_LEAD_LAG_TERMS.leaderScore.detail}><span>{RS_LEAD_LAG_TERMS.leaderScore.label}</span></PublicInfoHint>,
      value: displayNumber(rsRoleSummary?.leaderScore, 1),
    });
  }
  if (rsRoleSummary?.leader) {
    rsRoleRows.push(
      {
        label: <PublicInfoHint label={RS_LEAD_LAG_TERMS.adjustedReturn20.label} detail={RS_LEAD_LAG_TERMS.adjustedReturn20.detail}><span>{RS_LEAD_LAG_TERMS.adjustedReturn20.label}</span></PublicInfoHint>,
        value: displaySignedPercent(rsRoleSummary.leader.adjustedReturn20d),
        muted: numberValue(rsRoleSummary.leader.adjustedReturn20d) === null,
      },
      {
        label: <PublicInfoHint label={RS_LEAD_LAG_TERMS.adjustedReturn60.label} detail={RS_LEAD_LAG_TERMS.adjustedReturn60.detail}><span>{RS_LEAD_LAG_TERMS.adjustedReturn60.label}</span></PublicInfoHint>,
        value: displaySignedPercent(rsRoleSummary.leader.adjustedReturn60d),
        muted: numberValue(rsRoleSummary.leader.adjustedReturn60d) === null,
      },
      {
        label: <PublicInfoHint label="5일/20일 상대거래량" detail={RS_LEAD_LAG_TERMS.relativeVolume.detail}><span>5일/20일 상대거래량</span></PublicInfoHint>,
        value: numberValue(rsRoleSummary.leader.volumeRatio5d20d) === null ? "미관측" : `${formatNumber(rsRoleSummary.leader.volumeRatio5d20d, 2)}배`,
        muted: numberValue(rsRoleSummary.leader.volumeRatio5d20d) === null,
      },
      {
        label: <PublicInfoHint label={RS_LEAD_LAG_TERMS.relationshipCoverage.label} detail={RS_LEAD_LAG_TERMS.relationshipCoverage.detail}><span>{RS_LEAD_LAG_TERMS.relationshipCoverage.label}</span></PublicInfoHint>,
        value: `${formatInteger(rsRoleSummary.leader.confirmedFollowerCount)}종목${numberValue(rsRoleSummary.leader.coveragePct) === null ? "" : ` · ${formatNumber(rsRoleSummary.leader.coveragePct, 1)}%`}`,
      },
    );
  }
  if (numberValue(rsRoleSummary?.followerScore) !== null) {
    rsRoleRows.push({
      label: <PublicInfoHint label={RS_LEAD_LAG_TERMS.followerScore.label} detail={RS_LEAD_LAG_TERMS.followerScore.detail}><span>{RS_LEAD_LAG_TERMS.followerScore.label}</span></PublicInfoHint>,
      value: displayNumber(rsRoleSummary?.followerScore, 1),
    });
  }
  if (rsRoleSummary?.connectedLeaderName) {
    rsRoleRows.push({
      label: <PublicInfoHint label={RS_LEAD_LAG_TERMS.leader.label} detail={RS_LEAD_LAG_TERMS.leader.detail}><span>연결 선행 종목</span></PublicInfoHint>,
      value: rsRoleSummary.connectedLeaderName,
    });
  }
  if (numberValue(rsRoleSummary?.optimalLag) !== null) {
    rsRoleRows.push({
      label: <PublicInfoHint label={RS_LEAD_LAG_TERMS.optimalLag.label} detail={RS_LEAD_LAG_TERMS.optimalLag.detail}><span>{RS_LEAD_LAG_TERMS.optimalLag.label}</span></PublicInfoHint>,
      value: `${formatNumber(rsRoleSummary?.optimalLag, 0)}거래일`,
    });
  }
  if (rsRoleSummary?.follower) {
    const followerPositiveCarRatio = numberValue(rsRoleSummary.follower.positiveCarRatio);
    const followerSpreadZscore = numberValue(rsRoleSummary.follower.spreadZscore);
    rsRoleRows.push(
      {
        label: <PublicInfoHint label={RS_LEAD_LAG_TERMS.lagCorrelation.label} detail={RS_LEAD_LAG_TERMS.lagCorrelation.detail}><span>{RS_LEAD_LAG_TERMS.lagCorrelation.label}</span></PublicInfoHint>,
        value: displayNumber(rsRoleSummary.follower.lagCorrelation, 3),
        muted: numberValue(rsRoleSummary.follower.lagCorrelation) === null,
      },
      {
        label: <PublicInfoHint label={RS_LEAD_LAG_TERMS.meanCar3d.label} detail={RS_LEAD_LAG_TERMS.meanCar3d.detail}><span>{RS_LEAD_LAG_TERMS.meanCar3d.label}</span></PublicInfoHint>,
        value: displaySignedPercent(rsRoleSummary.follower.meanCar3d),
        muted: numberValue(rsRoleSummary.follower.meanCar3d) === null,
      },
      {
        label: <PublicInfoHint label={RS_LEAD_LAG_TERMS.positiveCarRatio.label} detail={RS_LEAD_LAG_TERMS.positiveCarRatio.detail}><span>{RS_LEAD_LAG_TERMS.positiveCarRatio.label}</span></PublicInfoHint>,
        value: followerPositiveCarRatio === null ? "미관측" : `${formatNumber(followerPositiveCarRatio * 100, 1)}%`,
        muted: followerPositiveCarRatio === null,
      },
      {
        label: <PublicInfoHint label={RS_LEAD_LAG_TERMS.eventCount.label} detail={RS_LEAD_LAG_TERMS.eventCount.detail}><span>{RS_LEAD_LAG_TERMS.eventCount.label}</span></PublicInfoHint>,
        value: `${formatInteger(rsRoleSummary.follower.validEventCount)}회 · ${formatInteger(rsRoleSummary.follower.sampleCount)}일`,
      },
      {
        label: <PublicInfoHint label="후행 종목 상대거래량" detail={RS_LEAD_LAG_TERMS.relativeVolume.detail}><span>후행 종목 상대거래량</span></PublicInfoHint>,
        value: numberValue(rsRoleSummary.follower.volumeRatio5d20d) === null ? "미관측" : `${formatNumber(rsRoleSummary.follower.volumeRatio5d20d, 2)}배`,
        muted: numberValue(rsRoleSummary.follower.volumeRatio5d20d) === null,
      },
      {
        label: <PublicInfoHint label={RS_LEAD_LAG_TERMS.spreadZscore.label} detail={RS_LEAD_LAG_TERMS.spreadZscore.detail}><span>{RS_LEAD_LAG_TERMS.spreadZscore.label}</span></PublicInfoHint>,
        value: followerSpreadZscore === null
          ? "미관측"
          : `${followerSpreadZscore > 0 ? "+" : ""}${formatNumber(followerSpreadZscore, 2)}σ`,
        muted: followerSpreadZscore === null,
      },
    );
  }
  if (rsRoleSummary?.status) {
    const statusLabel = rsLeadLagStatusLabel(rsRoleSummary.status);
    rsRoleRows.push({
      label: <PublicInfoHint label={RS_LEAD_LAG_TERMS.relationshipStatus.label} detail={RS_LEAD_LAG_TERMS.relationshipStatus.detail}><span>{RS_LEAD_LAG_TERMS.relationshipStatus.label}</span></PublicInfoHint>,
      value: <PublicInfoHint label={statusLabel} detail={RS_LEAD_LAG_STATUS_HELP[rsRoleSummary.status]}><span>{statusLabel}</span></PublicInfoHint>,
      muted: ["insufficient_sample", "relationship_unconfirmed", "relationship_departed"].includes(rsRoleSummary.status),
    });
  }
  if ((rsRoleSummary?.roleBonus ?? 0) > 0) {
    rsRoleRows.push({
      label: <PublicInfoHint label={RS_LEAD_LAG_TERMS.roleBonus.label} detail={RS_LEAD_LAG_TERMS.roleBonus.detail}><span>{RS_LEAD_LAG_TERMS.roleBonus.label}</span></PublicInfoHint>,
      value: `+${displayNumber(rsRoleSummary?.roleBonus, 1, "점")} · ${rsRoleSummary?.bonusRole === "leader" ? "선행" : "후행"}`,
    });
  }

  useEffect(() => {
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.body.style.overflow = previousOverflow;
    };
  }, []);

  return (
    <div
      className="stock-full-chart-view"
      role="region"
      aria-label={`${detail?.name || code} 종목 상세`}
      aria-busy={!detail && !detailError}
      data-detail-error={detailError ? "true" : undefined}
    >
      <header className="stock-full-chart-header">
        <div className="stock-full-chart-identity">
          <button type="button" className="stock-full-chart-exit" onClick={onExit} aria-label="종목 검색으로 돌아가기">
            <span aria-hidden="true">←</span>
            목록
          </button>
          <span className="stock-full-chart-mark" aria-hidden="true">K</span>
          <div className="stock-full-chart-title-copy">
            <div className="stock-full-chart-title-row">
              <strong>{detail?.name || chart?.name || code}</strong>
              <span>{detail?.code || chart?.code || code}</span>
              <div className="stock-full-chart-quote" aria-label="최근 장 마감 가격">
                <strong>{latestClose === null ? "종가 미관측" : `${formatNumber(latestClose, 0)}원`}</strong>
                {movePct !== null ? (
                  <span className={movePct >= 0 ? "is-positive" : "is-negative"}>
                    {movePct > 0 ? "+" : ""}{formatNumber(movePct, 2)}%
                  </span>
                ) : null}
              </div>
            </div>
          </div>
        </div>
        <div className="stock-full-chart-session">
          <strong>일봉 · 장 마감 기준</strong>
          <span>{displayDate(latest?.date)}</span>
        </div>
        {actions ? <div className="stock-full-chart-actions">{actions}</div> : null}
      </header>

      <div className="stock-full-chart-layout">
        <section className="stock-full-chart-canvas" aria-label="가격 차트">
          {chartReady ? (
            <StockPriceChart
              chart={chart}
              stockCode={code}
              disclosureDates={disclosureRows.map((item) => item.received_at)}
              activePeriod={activePeriod}
              onPeriodChange={onPeriodChange}
              availableWindows={[60, 120, 240]}
              workspaceMode
            />
          ) : (
            <div className="stock-full-chart-loading">
              <strong>일봉 차트 자료를 준비하고 있습니다</strong>
              <span>차트에는 장 마감 후 확정된 일봉만 표시합니다.</span>
            </div>
          )}
        </section>

        <aside className="stock-full-chart-rail" aria-label="종목 상세 정보">
          <section aria-label="산업군 흐름">
            <div className="stock-full-chart-section-head">
              <div>
                <span>INDUSTRY</span>
                <h2>산업군 흐름</h2>
              </div>
              <span>{industryKey || "분류 미관측"}</span>
            </div>
            <RailRows
              rows={[
                { label: "산업군", value: industryLabel || "미분류" },
                { label: "20일 업종 수익률", value: displaySignedPercent(industryReturn20d), muted: industryReturn20d === null },
                { label: "60일 업종 수익률", value: displaySignedPercent(industryReturn60d), muted: industryReturn60d === null },
                { label: "종목-업종 상대흐름(20일)", value: displaySignedPercent(adjustedReturn20d), muted: adjustedReturn20d === null },
                { label: "종목-업종 상대흐름(60일)", value: displaySignedPercent(adjustedReturn60d), muted: adjustedReturn60d === null },
                { label: "상승 종목 비율", value: breadthPositive20d === null ? "미관측" : `${formatNumber(breadthPositive20d, 1)}%`, muted: breadthPositive20d === null },
                { label: "업종 모멘텀", value: displayNumber(industryMomentumScore, 1), muted: industryMomentumScore === null },
              ]}
            />
            <p className="stock-full-chart-footnote">업종 전체의 흐름을 요약한 읽기 전용 지표입니다. 종목의 매수·매도 신호가 아닙니다.</p>
          </section>

          <section className="stock-full-chart-score">
            <div className="stock-full-chart-section-head">
              <div>
                <span>KSTOCK</span>
                <h2>현재 비교 점수</h2>
              </div>
              <span className={`stock-full-chart-score-value ${scoreTone(score)}`}>
                {score === null ? "—" : formatNumber(score, 1)}
              </span>
            </div>
            <p>종목 비교용 점수이며 매수·매도 추천이 아닙니다.</p>
            <RailRows
              rows={[
                { label: "선후행주 점수", value: displayNumber(leadLagScore, 1), muted: leadLagScore === null },
                { label: "차트 유형", value: displayNumber(detail?.pattern_score, 1) },
                { label: "안정성", value: displayNumber(detail?.quality_score, 1) },
                { label: "공매도·대차 감점", value: anomalyPenalty === null ? "미관측" : anomalyPenalty > 0 ? `-${formatNumber(anomalyPenalty, 1)}점` : "0.0점" },
              ]}
            />
          </section>

          {rsRoleRows.length ? (
            <section aria-label="선후행주 역할">
              <div className="stock-full-chart-section-head">
                <div>
                  <span>RS ROLE</span>
                  <h2>선후행주</h2>
                </div>
              </div>
              <RailRows rows={rsRoleRows} />
            </section>
          ) : (
            <section aria-label="선후행주 역할">
              <div className="stock-full-chart-section-head">
                <div>
                  <span>LEAD / LAG</span>
                  <h2>선후행주</h2>
                </div>
                <span>미적용</span>
              </div>
              <p className="stock-full-chart-footnote">기준일·종목군이 맞지 않거나 관계 표본이 부족해 선후행 점수를 표시하지 않습니다.</p>
            </section>
          )}

          <section>
            <div className="stock-full-chart-section-head">
              <div>
                <span>CHART</span>
                <h2>차트 상태</h2>
              </div>
              <span className="stock-full-chart-state">{labelForSignalState(detail?.signal_state)}</span>
            </div>
            <RailRows
              rows={[
                { label: "유형", value: pattern ? formatPublicChartCondition(pattern) || pattern.replace(/_/g, " ") : "미분류" },
                { label: "20일선 대비", value: displaySignedPercent(detail?.gap20) },
                { label: "60일선 대비", value: displaySignedPercent(detail?.gap60) },
                { label: "ATR14", value: atr === null ? "정의 미확인" : `${formatNumber(atr, 2)}%`, muted: atr === null },
                { label: "거래량 비율", value: numberValue(detail?.vol_ratio) === null ? "미관측" : `${formatNumber(detail?.vol_ratio, 2)}배` },
              ]}
            />
          </section>

          <section>
            <div className="stock-full-chart-section-head">
              <div>
                <span>MARKET DATA</span>
                <h2>객관 지표</h2>
              </div>
              <span>{formatInteger(candles.length)}개 일봉</span>
            </div>
            <RailRows
              rows={[
                { label: "시가", value: displayPrice(latest?.open) },
                { label: "고가 / 저가", value: `${displayPrice(latest?.high)} / ${displayPrice(latest?.low)}` },
                { label: "거래량", value: numberValue(latest?.volume) === null ? "미관측" : formatInteger(latest?.volume) },
                { label: "박스 상단", value: displayPrice(chart?.box_upper) },
                { label: "박스 하단", value: displayPrice(chart?.box_lower) },
                { label: foreignAverage ? foreignAverageLabel(foreignAverage.key) : "외국인 매수 VWAP", value: foreignAverage ? displayPrice(foreignAverage.value) : "미관측", muted: !foreignAverage },
              ]}
            />
            {foreignAverage ? <p className="stock-full-chart-footnote">기간 매수대금 기준이며 현재 외국인 보유 평단이 아닙니다.</p> : null}
          </section>

          <section>
            <div className="stock-full-chart-section-head">
              <div>
                <span>RISK</span>
                <h2>공매도·대차 관측</h2>
              </div>
              <span>{anomalyAsOfDate || "기준일 없음"}</span>
            </div>
            <RailRows
              rows={[
                { label: <span title="당일 전체 거래량 중 공매도로 체결된 거래량 비율입니다.">당일 거래량 비중</span>, value: displayNumber(shortTradeRatio, 2, "%"), muted: numberValue(shortTradeRatio) === null },
                { label: "5일 평균 거래량 비중", value: displayNumber(shortTradeRatio5d, 2, "%"), muted: numberValue(shortTradeRatio5d) === null },
                { label: "20일 평균 거래량 비중", value: displayNumber(shortTradeRatio20d, 2, "%"), muted: numberValue(shortTradeRatio20d) === null },
                { label: "당일 공매도 수량", value: displayQuantity(shortTradeQuantity), muted: numberValue(shortTradeQuantity) === null },
                { label: "최근 5일 공매도 수량", value: displayQuantity(shortTradeQuantity5d), muted: numberValue(shortTradeQuantity5d) === null },
                { label: "최근 20일 공매도 수량", value: displayQuantity(shortTradeQuantity20d), muted: numberValue(shortTradeQuantity20d) === null },
                { label: "당일 공매도 거래대금", value: displayWon(shortTradeValue), muted: numberValue(shortTradeValue) === null },
                { label: <span title="당일 전체 거래대금 중 공매도 거래대금의 비율입니다.">당일 거래대금 비중</span>, value: displayNumber(shortTradeValueRatio, 2, "%"), muted: numberValue(shortTradeValueRatio) === null },
                { label: "직전 40일 평균 거래대금", value: displayWon(shortTradeValue40dAverage), muted: numberValue(shortTradeValue40dAverage) === null },
                { label: <span title="당일 공매도 거래대금을 직전 40개 관측 거래일 평균과 비교한 KSTOCK 값입니다.">직전 40일 평균 대비</span>, value: displayMultiple(shortTradeValue40dMultiple), muted: numberValue(shortTradeValue40dMultiple) === null },
                { label: <span title="그날 공매도 체결금액을 체결수량으로 나눈 값이며 남아 있는 공매도 포지션의 평단이 아닙니다.">당일 공매도 평균 체결가</span>, value: displayPrice(shortAveragePrice), muted: numberValue(shortAveragePrice) === null },
                { label: "대차잔고 5일 변화", value: displaySignedPercent(loanChange), muted: numberValue(loanChange) === null },
                { label: "현재 대차잔고", value: displayQuantity(loanBalance), muted: numberValue(loanBalance) === null },
                { label: <span title="공식 보고 순보유잔고 자료는 아직 연결하지 않았습니다.">공매도 순보유잔고 비중</span>, value: "미수집", muted: true },
                { label: <span title="KRX 공매도 과열종목 지정 자료는 아직 연결하지 않았습니다.">공매도 과열종목 지정</span>, value: "미수집", muted: true },
                { label: "산업군", value: industryLabel || "미분류" },
              ]}
            />
            <p className="stock-full-chart-footnote">거래량·거래대금은 당일 체결 흐름이며 남아 있는 공매도 잔고가 아닙니다. 대차잔고는 공매도 대기 물량과 다릅니다.</p>
          </section>

          <section className="stock-full-chart-disclosures" aria-label="최근 공시">
            <div className="stock-full-chart-section-head">
              <div>
                <span>DISCLOSURES</span>
                <h2>최근 공시</h2>
              </div>
              <span>{disclosureRows.length ? `${disclosureRows.length}건` : "미관측"}</span>
            </div>
            {disclosureRows.length ? (
              <ul className="stock-full-chart-disclosure-list">
                {disclosureRows.map((item, index) => {
                  const sourceUrl = officialDisclosureUrl(item.source_url);
                  return (
                    <li key={item.receipt_no || `${item.received_at}-${item.title}-${index}`}>
                      <span>{disclosureDate(item.received_at)}</span>
                      {sourceUrl ? (
                        <a href={sourceUrl} target="_blank" rel="noreferrer">{item.title || "공시 원문"}</a>
                      ) : (
                        <strong>{item.title || "공시"}</strong>
                      )}
                    </li>
                  );
                })}
              </ul>
            ) : (
              <p className="stock-full-chart-footnote">공시 자료를 불러오지 못했거나 최근 공시가 없습니다.</p>
            )}
            <p className="stock-full-chart-footnote">공시는 사실 정보이며 추천·주문 신호가 아닙니다.</p>
          </section>
        </aside>
      </div>
    </div>
  );
}
