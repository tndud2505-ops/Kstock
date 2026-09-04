import { useEffect, useRef, useState, type CSSProperties, type KeyboardEvent as ReactKeyboardEvent, type PointerEvent as ReactPointerEvent, type ReactNode } from "react";
import { normalizePublicStockDetail } from "@shared/adapters/publicReadModels";
import { StockIndustryPerformance } from "@shared/components/StockIndustryPerformance";
import { StockPriceChart } from "@shared/components/StockPriceChart";
import type { PublicAnomalySummary } from "@shared/types/publicAnomaly";
import type { PublicStockChart, PublicStockCandle, PublicStockDisclosurePayload, PublicStockDetail, PublicStockIndustryPerformance } from "@shared/types/publicStocks";
import { formatInteger, formatNumber } from "@shared/utils/formatters";
import {
  computePublicAnomalyPenaltyMetrics,
  readAnomalySimulationSettings,
  type PublicAnomalySimulationSettings,
} from "@shared/utils/anomalySimulationSettings";
import { PUBLIC_PARAMETER_SETTINGS_EVENT } from "@shared/utils/publicParameterSettings";
import { DART_DISCLOSURE_SEARCH_URL, disclosureDateKey, formatDisclosureDate, officialDisclosureUrl } from "@shared/utils/publicDisclosures";
import { formatPublicChartCondition, formatPublicIndustryLabel } from "@shared/utils/publicLabels";

const MIN_RENDERABLE_CANDLES = 20;
const DEFAULT_INFO_RAIL_WIDTH = 384;
const MIN_INFO_RAIL_WIDTH = 288;
const MAX_INFO_RAIL_WIDTH = 576;
const INFO_RAIL_WIDTH_STEP = 16;

type InfoRailResizeSession = {
  pointerId: number;
  startX: number;
  startWidth: number;
};

function numberValue(value: unknown) {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function displayNumber(value: unknown, digits = 1, suffix = "") {
  const numeric = numberValue(value);
  return numeric === null ? "미관측" : `${formatNumber(numeric, digits)}${suffix}`;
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

function displaySignedPercent(value: unknown) {
  const numeric = numberValue(value);
  if (numeric === null) return "미관측";
  return `${numeric > 0 ? "+" : ""}${formatNumber(numeric, 2)}%`;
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
  return (chart?.candles || []).filter((candle) => numberValue(candle.close) !== null);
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

export function PublicStockFullChartView({
  code,
  detailData,
  detailError,
  chart,
  disclosures,
  industryPerformance,
  anomalySummary,
  defaultAnomalySettings,
  profileFingerprint,
  activePeriod,
  onPeriodChange,
  onExit,
}: {
  code: string;
  detailData: PublicStockDetail | null | undefined;
  detailError: boolean;
  chart: PublicStockChart | null | undefined;
  disclosures?: PublicStockDisclosurePayload | null;
  industryPerformance?: PublicStockIndustryPerformance | null;
  anomalySummary?: PublicAnomalySummary | null;
  defaultAnomalySettings: PublicAnomalySimulationSettings;
  profileFingerprint?: string;
  activePeriod: number;
  onPeriodChange: (period: number) => void;
  onExit: () => void;
}) {
  const detail = normalizePublicStockDetail(detailData);
  const candles = completeCandles(chart);
  const latest = candles[candles.length - 1];
  const latestClose = numberValue(latest?.close);
  const movePct = closeMovePct(candles);
  const foreignAverage = pickForeignAverage(chart);
  const score = numberValue(detail?.total_score);
  const atr = detail?.atr_definition === "wilder_true_range_14_v1" ? numberValue(detail.atr) : null;
  const chartReady = candles.length >= MIN_RENDERABLE_CANDLES;
  const pattern = detail?.primary_chart_state || detail?.pattern_name;
  const disclosureRows = [...(disclosures?.disclosures || [])]
    .filter((item) => Boolean(String(item?.title || "").trim()))
    .sort((left, right) => disclosureDateKey(right.received_at).localeCompare(disclosureDateKey(left.received_at)))
    .slice(0, 8);
  const [infoOpen, setInfoOpen] = useState(true);
  const [infoRailWidth, setInfoRailWidth] = useState(DEFAULT_INFO_RAIL_WIDTH);
  const [isInfoRailResizing, setIsInfoRailResizing] = useState(false);
  const [anomalySettings, setAnomalySettings] = useState(
    () => readAnomalySimulationSettings(defaultAnomalySettings, profileFingerprint),
  );
  const infoRailResizeRef = useRef<InfoRailResizeSession | null>(null);

  const clampInfoRailWidth = (value: number) => Math.min(MAX_INFO_RAIL_WIDTH, Math.max(MIN_INFO_RAIL_WIDTH, Math.round(value)));
  const handleInfoRailPointerDown = (event: ReactPointerEvent<HTMLDivElement>) => {
    if (window.innerWidth <= 900) return;
    event.preventDefault();
    infoRailResizeRef.current = { pointerId: event.pointerId, startX: event.clientX, startWidth: infoRailWidth };
    setIsInfoRailResizing(true);
    event.currentTarget.setPointerCapture(event.pointerId);
  };
  const handleInfoRailPointerMove = (event: ReactPointerEvent<HTMLDivElement>) => {
    const session = infoRailResizeRef.current;
    if (!session || session.pointerId !== event.pointerId) return;
    setInfoRailWidth(clampInfoRailWidth(session.startWidth + session.startX - event.clientX));
  };
  const finishInfoRailResize = (event: ReactPointerEvent<HTMLDivElement>) => {
    if (infoRailResizeRef.current?.pointerId !== event.pointerId) return;
    infoRailResizeRef.current = null;
    setIsInfoRailResizing(false);
    if (event.currentTarget.hasPointerCapture(event.pointerId)) event.currentTarget.releasePointerCapture(event.pointerId);
  };
  const handleInfoRailResizeKeyDown = (event: ReactKeyboardEvent<HTMLDivElement>) => {
    let nextWidth: number | null = null;
    if (event.key === "ArrowLeft") nextWidth = infoRailWidth + INFO_RAIL_WIDTH_STEP;
    if (event.key === "ArrowRight") nextWidth = infoRailWidth - INFO_RAIL_WIDTH_STEP;
    if (event.key === "Home") nextWidth = MIN_INFO_RAIL_WIDTH;
    if (event.key === "End") nextWidth = MAX_INFO_RAIL_WIDTH;
    if (nextWidth === null) return;
    event.preventDefault();
    setInfoRailWidth(clampInfoRailWidth(nextWidth));
  };
  const riskRow = (anomalySummary?.risk_pressure || []).find((row) => row.code === code);
  const shortRow = (anomalySummary?.short_pressure || []).find((row) => row.code === code);
  const loanRow = (anomalySummary?.loan_pressure || []).find((row) => row.code === code);
  const storedAnomalyRiskScore = riskRow?.anomaly_risk_score ?? detail?.anomaly_risk_score;
  const shortTradeRatio = shortRow?.short_trade_ratio ?? riskRow?.short_trade_ratio ?? detail?.short_trade_ratio;
  const shortTradeRatio5d = shortRow?.short_trade_ratio_5d ?? riskRow?.short_trade_ratio_5d ?? detail?.short_trade_ratio_5d;
  const shortTradeRatio20d = shortRow?.short_trade_ratio_20d ?? riskRow?.short_trade_ratio_20d ?? detail?.short_trade_ratio_20d;
  const shortTradeValue = shortRow?.short_trade_value_krw ?? riskRow?.short_trade_value_krw ?? detail?.short_trade_value_krw;
  const shortTradeValueRatio = shortRow?.short_trade_value_ratio ?? riskRow?.short_trade_value_ratio ?? detail?.short_trade_value_ratio;
  const shortTradeValue40dMultiple = shortRow?.short_trade_value_40d_multiple ?? riskRow?.short_trade_value_40d_multiple ?? detail?.short_trade_value_40d_multiple;
  const shortAveragePrice = shortRow?.short_avg_price_krw ?? riskRow?.short_avg_price_krw ?? detail?.short_avg_price_krw;
  const loanChange = loanRow?.loan_change_5d_pct ?? riskRow?.loan_change_5d_pct ?? detail?.loan_change_5d_pct;
  const loanBalance = loanRow?.loan_balance ?? riskRow?.loan_balance ?? detail?.loan_balance;
  const anomalyAsOfDate = anomalySummary?.snapshot?.as_of_date || detail?.anomaly_as_of_date;
  const configuredAnomalyMetrics = computePublicAnomalyPenaltyMetrics({
    short_trade_ratio: shortTradeRatio,
    short_trade_ratio_5d: shortTradeRatio5d,
    short_trade_ratio_20d: shortTradeRatio20d,
    short_trade_value_ratio: shortTradeValueRatio,
    short_trade_value_40d_multiple: shortTradeValue40dMultiple,
    loan_change_5d_pct: loanChange,
    risk_policy_version: riskRow?.risk_policy_version ?? shortRow?.risk_policy_version,
    anomaly_risk_scoring_version: detail?.anomaly_risk_scoring_version,
  }, anomalySettings);
  const anomalyRiskScore = configuredAnomalyMetrics.riskScore ?? storedAnomalyRiskScore;
  const anomalyPenalty = configuredAnomalyMetrics.riskScore === null
    ? numberValue(detail?.anomaly_risk_penalty)
    : configuredAnomalyMetrics.penalty;

  useEffect(() => {
    const syncAnomalySettings = () => {
      setAnomalySettings(readAnomalySimulationSettings(defaultAnomalySettings, profileFingerprint));
    };
    syncAnomalySettings();
    window.addEventListener(PUBLIC_PARAMETER_SETTINGS_EVENT, syncAnomalySettings);
    window.addEventListener("storage", syncAnomalySettings);
    return () => {
      window.removeEventListener(PUBLIC_PARAMETER_SETTINGS_EVENT, syncAnomalySettings);
      window.removeEventListener("storage", syncAnomalySettings);
    };
  }, [defaultAnomalySettings, profileFingerprint]);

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
      aria-label={`${detail?.name || code} 풀차트 분석`}
      aria-busy={!detail && !detailError}
      data-detail-error={detailError ? "true" : undefined}
    >
      <header className="stock-full-chart-header">
        <div className="stock-full-chart-identity">
          <button type="button" className="stock-full-chart-exit" onClick={onExit} aria-label="일반 종목 상세로 돌아가기">
            <span aria-hidden="true">←</span>
            상세
          </button>
          <span className="stock-full-chart-mark" aria-hidden="true">K</span>
          <div className="stock-full-chart-meta">
            <strong>{detail?.name || chart?.name || code}</strong>
            <span>{detail?.code || chart?.code || code}</span>
          </div>
          <div className="stock-full-chart-quote" aria-label="최근 장 마감 가격">
            <strong>{latestClose === null ? "종가 미관측" : `${formatNumber(latestClose, 0)}원`}</strong>
            {movePct !== null ? (
              <span className={movePct >= 0 ? "is-positive" : "is-negative"}>
                {movePct > 0 ? "+" : ""}{formatNumber(movePct, 2)}%
              </span>
            ) : null}
          </div>
        </div>
        <div className="stock-full-chart-session">
          <strong>일봉 · 장 마감 기준</strong>
          <span>{displayDate(latest?.date)}</span>
        </div>
      </header>

      <div
        className={`stock-full-chart-layout${infoOpen ? "" : " is-info-collapsed"}${isInfoRailResizing ? " is-info-rail-resizing" : ""}`}
        style={{ "--stock-full-chart-rail-width": `${infoRailWidth}px` } as CSSProperties}
      >
        <section className="stock-full-chart-canvas" aria-label="가격 차트">
          {chartReady ? (
            <StockPriceChart
              chart={chart}
              disclosureDates={disclosureRows.map((item) => item.received_at)}
              stockCode={code}
              annotationsEnabled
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

        {infoOpen ? (
          <div
            className={`stock-full-chart-resize-handle${isInfoRailResizing ? " is-resizing" : ""}`}
            role="separator"
            aria-label="정보창 너비 조절"
            aria-orientation="vertical"
            aria-valuemin={MIN_INFO_RAIL_WIDTH}
            aria-valuemax={MAX_INFO_RAIL_WIDTH}
            aria-valuenow={infoRailWidth}
            aria-valuetext={`${infoRailWidth}px`}
            tabIndex={0}
            title="드래그·방향키"
            onPointerDown={handleInfoRailPointerDown}
            onPointerMove={handleInfoRailPointerMove}
            onPointerUp={finishInfoRailResize}
            onPointerCancel={finishInfoRailResize}
            onKeyDown={handleInfoRailResizeKeyDown}
          >
            <span aria-hidden="true" />
          </div>
        ) : null}

        <aside className={`stock-full-chart-rail${infoOpen ? "" : " is-collapsed"}`} aria-label="KSTOCK 점수와 객관 지표">
          <div className="stock-full-chart-rail-header">
            <div className="stock-full-chart-rail-title">
              <span>INFO</span>
              <strong>종목 정보</strong>
            </div>
            <button
              type="button"
              className="stock-full-chart-rail-toggle"
              aria-expanded={infoOpen}
              aria-controls="stock-full-chart-rail-body"
              title={infoOpen ? "정보 패널 접기" : "정보 패널 펼치기"}
              onClick={() => setInfoOpen((open) => !open)}
            >
              <span aria-hidden="true">{infoOpen ? "→" : "←"}</span>
              <span className="stock-full-chart-rail-toggle-label">{infoOpen ? "접기" : "펼치기"}</span>
            </button>
          </div>

          {infoOpen ? <div id="stock-full-chart-rail-body" className="stock-full-chart-rail-body">
          <section className="stock-full-chart-score stock-full-chart-section stock-full-chart-section-score">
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
                { label: "리더 추종", value: displayNumber(detail?.rs_score, 1) },
                { label: "차트 유형", value: displayNumber(detail?.pattern_score, 1) },
                { label: "안정성", value: displayNumber(detail?.quality_score, 1) },
                { label: "공매도·대차 감점", value: anomalyPenalty === null ? "미관측" : anomalyPenalty > 0 ? `-${formatNumber(anomalyPenalty, 1)}점` : "0.0점" },
              ]}
            />
          </section>

          <section className="stock-full-chart-section stock-full-chart-section-chart">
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
                { label: "20일선 거리", value: displayNumber(detail?.gap20, 2) },
                { label: "60일선 거리", value: displayNumber(detail?.gap60, 2) },
                { label: "ATR14", value: atr === null ? "정의 미확인" : `${formatNumber(atr, 2)}%`, muted: atr === null },
                { label: "거래량 비율", value: numberValue(detail?.vol_ratio) === null ? "미관측" : `${formatNumber(detail?.vol_ratio, 2)}배` },
              ]}
            />
          </section>

          <section className="stock-full-chart-section stock-full-chart-section-market">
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

          <StockIndustryPerformance performance={industryPerformance} />

          <section className="stock-full-chart-section stock-full-chart-section-risk">
            <div className="stock-full-chart-section-head">
              <div>
                <span>RISK</span>
                <h2>공매도·대차 관측</h2>
              </div>
              <span>{displayDate(anomalyAsOfDate)}</span>
            </div>
            <RailRows
              rows={[
                { label: "KSTOCK 위험점수", value: displayNumber(anomalyRiskScore, 1), muted: numberValue(anomalyRiskScore) === null },
                { label: "추천 감점", value: anomalyPenalty === null ? "미관측" : anomalyPenalty > 0 ? `-${formatNumber(anomalyPenalty, 1)}점` : "0.0점", muted: anomalyPenalty === null },
                { label: <span title="당일 전체 거래량 중 공매도로 체결된 거래량 비율입니다.">당일 거래량 비중</span>, value: displayNumber(shortTradeRatio, 2, "%"), muted: numberValue(shortTradeRatio) === null },
                { label: "5일 평균 거래량 비중", value: displayNumber(shortTradeRatio5d, 2, "%"), muted: numberValue(shortTradeRatio5d) === null },
                { label: "20일 평균 거래량 비중", value: displayNumber(shortTradeRatio20d, 2, "%"), muted: numberValue(shortTradeRatio20d) === null },
                { label: "당일 공매도 거래대금", value: displayWon(shortTradeValue), muted: numberValue(shortTradeValue) === null },
                { label: <span title="당일 전체 거래대금 중 공매도 거래대금의 비율입니다.">당일 거래대금 비중</span>, value: displayNumber(shortTradeValueRatio, 2, "%"), muted: numberValue(shortTradeValueRatio) === null },
                { label: <span title="당일 공매도 거래대금을 직전 40개 관측 거래일 평균과 비교한 KSTOCK 내부 값입니다.">직전 40관측일 대비</span>, value: displayMultiple(shortTradeValue40dMultiple), muted: numberValue(shortTradeValue40dMultiple) === null },
                { label: <span title="그날 공매도 체결금액을 체결수량으로 나눈 값이며 남아 있는 공매도 포지션의 평단이 아닙니다.">당일 공매도 평균 체결가</span>, value: displayPrice(shortAveragePrice), muted: numberValue(shortAveragePrice) === null },
                { label: "대차잔고 5일 변화", value: displaySignedPercent(loanChange), muted: numberValue(loanChange) === null },
                { label: "현재 대차잔고", value: numberValue(loanBalance) === null ? "미관측" : formatInteger(numberValue(loanBalance) as number), muted: numberValue(loanBalance) === null },
              ]}
            />
            <p className="stock-full-chart-footnote">위험점수와 추천 감점은 현재 브라우저 설정을 반영합니다. 주문 기능은 제공하지 않습니다. 미관측 값은 0으로 바꾸지 않고, ‘직전 40관측일 대비’는 KSTOCK 내부 계산값입니다.</p>
          </section>

          <section className="stock-full-chart-disclosures stock-full-chart-section stock-full-chart-section-disclosures" aria-label="최근 공시">
            <div className="stock-full-chart-section-head">
              <div>
                <span>DISCLOSURES</span>
                <h2>최근 공시</h2>
              </div>
              <div className="stock-full-chart-disclosure-meta">
                <span>{disclosureRows.length ? `${disclosureRows.length}건` : "미관측"}</span>
                <a href={DART_DISCLOSURE_SEARCH_URL} target="_blank" rel="noreferrer">DART 검색</a>
              </div>
            </div>
            {disclosureRows.length ? (
              <ul className="stock-full-chart-disclosure-list">
                {disclosureRows.map((item, index) => {
                  const sourceUrl = officialDisclosureUrl(item.source_url);
                  return (
                    <li key={item.receipt_no || `${item.received_at}-${item.title}-${index}`}>
                      <span>{formatDisclosureDate(item.received_at)}</span>
                      <div className="stock-full-chart-disclosure-copy">
                        <span className="stock-full-chart-disclosure-category">{item.category || "공시"}</span>
                        {sourceUrl ? (
                          <a href={sourceUrl} target="_blank" rel="noreferrer" title={item.title || "공시 원문"} aria-label={`${item.title || "공시 원문"} DART 원문 열기`}>
                            {item.title || "공시 원문"}
                          </a>
                        ) : (
                          <strong title={item.title || "공시"}>{item.title || "공시"}</strong>
                        )}
                      </div>
                    </li>
                  );
                })}
              </ul>
            ) : (
              <p className="stock-full-chart-footnote">공시 자료를 불러오지 못했거나 최근 공시가 없습니다.</p>
            )}
            <p className="stock-full-chart-footnote">공시는 사실 정보이며 추천·주문 신호가 아닙니다.</p>
          </section>
        </div> : null}
        </aside>
      </div>
    </div>
  );
}
