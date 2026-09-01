import type { ReactNode } from "react";
import { normalizePublicStockDetail } from "../adapters/publicReadModels";
import type { PublicStockChart, PublicStockDisclosurePayload } from "../types/publicStocks";
import { formatDateOnly, formatNumber } from "../utils/formatters";
import { formatPublicChartCondition, formatPublicIndustryLabel, formatPublicSignalReason } from "../utils/publicLabels";
import { EmptyState } from "./EmptyState";
import { Panel } from "./Panel";
import { StatusBadge } from "./StatusBadge";
import { StockDetailMetricsGrid, type StockDetailMetricItem } from "./StockDetailMetricsGrid";
import { StockDetailReasonList } from "./StockDetailReasonList";
import { StockPriceChart } from "./StockPriceChart";

const MIN_RENDERABLE_CANDLES = 20;
const TRUSTED_FOREIGN_AVG_SOURCES = new Set(["scan_snapshot"]);
const DEFAULT_CHART_TYPE_ADJUSTMENTS: Record<string, number> = {
  EARLY_TURN: 8,
  TIGHT_BASE: 10,
  UP_CHANNEL: 6,
  BREAKOUT_READY: 8,
  WEAK_MIXED: -10,
  EXTENDED: -20,
  NONE: -15,
};

function numberValue(value: unknown) {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function labelForSignalState(state: string | null | undefined) {
  const labels: Record<string, string> = {
    BULLISH_CANDIDATE: "상승형 분류",
    NEUTRAL: "중립형 분류",
    BEARISH_WATCH: "주의형 분류",
    BREAKDOWN: "이탈형 분류",
    READ_ONLY: "읽기 전용",
  };
  return state ? labels[state] || state.replace(/_/g, " ") : null;
}

function labelForPattern(pattern: string | null | undefined) {
  return pattern ? formatPublicChartCondition(pattern) || pattern.replace(/_/g, " ") : null;
}

function pickForeignAvg(value: unknown) {
  if (value && typeof value === "object" && !Array.isArray(value)) {
    const levels = value as Record<string, number | null | undefined>;
    const average = numberValue(levels["20d"] ?? levels["40d"] ?? levels["5d"] ?? levels["60d"] ?? levels["120d"]);
    return average !== null && average > 0 ? average : null;
  }
  return null;
}

function formatMobileAsOfDate(value: string | null | undefined) {
  if (!value) return "";
  if (/^\d{8}$/.test(value)) return `${value.slice(0, 4)}.${value.slice(4, 6)}.${value.slice(6, 8)}`;
  return formatDateOnly(value) || value;
}

function disclosureDateKey(value: string | null | undefined) {
  const digits = String(value || "").replace(/\D/g, "");
  return digits.length >= 8 ? digits.slice(0, 8) : "";
}

function formatDisclosureDate(value: string | null | undefined) {
  const key = disclosureDateKey(value);
  return key ? `${key.slice(0, 4)}.${key.slice(4, 6)}.${key.slice(6, 8)}` : "—";
}

function officialDisclosureUrl(value: string | null | undefined) {
  try {
    const url = new URL(String(value || ""));
    if (url.protocol !== "https:") return null;
    const hostname = url.hostname.toLowerCase();
    if (!["dart.fss.or.kr", "opendart.fss.or.kr", "kind.krx.co.kr"].includes(hostname)) return null;
    return url.toString();
  } catch {
    return null;
  }
}

function formatDetailMetricParts(parts: Array<{ label: string; value: number | null | undefined; digits?: number }>) {
  const visibleParts = parts.flatMap(({ label, value, digits = 1 }) =>
    numberValue(value) === null ? [] : [`${label} ${formatNumber(value, digits)}`],
  );
  return visibleParts.length ? visibleParts.join(" · ") : null;
}

function percentChange(current: unknown, previous: unknown) {
  const currentValue = numberValue(current);
  const previousValue = numberValue(previous);
  if (currentValue === null || previousValue === null || previousValue === 0) return null;
  return ((currentValue - previousValue) / previousValue) * 100;
}

function formatSignedPercent(value: number | null, digits = 2) {
  if (value === null) return "—";
  const prefix = value > 0 ? "+" : "";
  return `${prefix}${formatNumber(value, digits)}%`;
}

function formatScoreInput(value: number) {
  return formatNumber(value, Number.isInteger(value * 10) ? 1 : 2);
}

function chartTypeScoreBasis(pattern: string | null | undefined) {
  const normalizedPattern = String(pattern || "").trim().toUpperCase();
  const adjustment = DEFAULT_CHART_TYPE_ADJUSTMENTS[normalizedPattern];
  const patternLabel = labelForPattern(normalizedPattern);
  const adjustmentText = Number.isFinite(adjustment)
    ? `${patternLabel || "차트 유형"} 기본 보정 ${adjustment >= 0 ? "+" : "−"}${formatNumber(Math.abs(adjustment), 0)}점`
    : "차트 유형별 보정";
  return `최대 배점: 이평선 방향 35 + 가격 위치 20 + 눌림·반등 20 + ATR 15 + 거래량 10 · ${adjustmentText}`;
}

function percentageTone(value: number | null) {
  if (value === null || value === 0) return "";
  return value > 0 ? " is-positive" : " is-negative";
}

function isInternalScoreReason(reason: string) {
  const compactReason = reason.replace(/\s+/g, "");
  return /^(?:B|Be|Bd)\d+(?:\.\d+)?$/i.test(compactReason)
    || compactReason.toLowerCase().startsWith("short/loanrisk");
}

function isRepeatedReason(reason: string, detail: ReturnType<typeof normalizePublicStockDetail>) {
  const compactReason = reason.replace(/\s+/g, "");
  const repeatedParts = [
    detail?.pattern_name ? labelForPattern(detail.pattern_name) : null,
    numberValue(detail?.rs_score) !== null ? "업종모멘텀·주도력" : null,
    numberValue(detail?.gap20) !== null ? "20일선거리" : null,
    numberValue(detail?.atr) !== null ? "ATR" : null,
  ].filter((value): value is string => Boolean(value)).map((value) => value.replace(/\s+/g, ""));
  return repeatedParts.some((value) => value && compactReason.includes(value));
}

export function PublicStockDetailWorkspace({
  code,
  detailData,
  detailError,
  chart,
  disclosures,
  disclosuresLoading = false,
  disclosuresError = false,
  activePeriod,
  onPeriodChange,
  availableWindows = [60, 120, 240],
  eventEvidence,
  mobileEvidenceLabel = "필터 근거",
  publicControls = false,
  actions,
}: {
  code: string;
  detailData: Parameters<typeof normalizePublicStockDetail>[0];
  detailError: boolean;
  chart: PublicStockChart | null | undefined;
  disclosures?: PublicStockDisclosurePayload | null;
  disclosuresLoading?: boolean;
  disclosuresError?: boolean;
  activePeriod: number;
  onPeriodChange: (period: number) => void;
  availableWindows?: number[];
  eventEvidence?: (variant: "desktop" | "mobile") => ReactNode;
  mobileEvidenceLabel?: string;
  publicControls?: boolean;
  actions?: ReactNode;
}) {
  const detail = normalizePublicStockDetail(detailData);
  const candles = chart?.candles || [];
  const completeCandles = candles.filter((candle) => typeof candle?.close === "number" && Number.isFinite(candle.close));
  const chartDataReady = completeCandles.length >= MIN_RENDERABLE_CANDLES;
  const latestCandle = chartDataReady ? completeCandles[completeCandles.length - 1] : null;
  const previousCandle = chartDataReady && completeCandles.length > 1 ? completeCandles[completeCandles.length - 2] : null;
  const latestClose = numberValue(latestCandle?.close);
  const latestChangePct = percentChange(latestCandle?.close, previousCandle?.close);
  const latestVolume = numberValue(latestCandle?.volume);
  const latestVolumeNeedsReview = latestVolume === 0;
  const mobileAsOfDate = latestCandle?.date || detail?.anomaly_as_of_date || null;
  const signalState = labelForSignalState(detail?.signal_state);
  const publicReasons = (detail?.signal_reasons || [])
    .map(formatPublicSignalReason)
    .filter(Boolean)
    .filter((reason) => !isInternalScoreReason(reason))
    .filter((reason) => !isRepeatedReason(reason, detail));
  const foreignAvgSource = chart?.foreign_avg_source || null;
  const foreignAvg = (
    foreignAvgSource
    && TRUSTED_FOREIGN_AVG_SOURCES.has(foreignAvgSource)
    && chart?.foreign_avg_method === "gross_foreign_buy_vwap_v1"
  ) ? pickForeignAvg(chart?.foreign_avg) : null;
  const hasTrustedForeignAvg = foreignAvg !== null;
  const hasEventPanel = Boolean(eventEvidence);
  const disclosureItems = [...(disclosures?.disclosures || [])]
    .filter((item) => Boolean(String(item?.title || "").trim()))
    .sort((left, right) => disclosureDateKey(right.received_at).localeCompare(disclosureDateKey(left.received_at)));
  const disclosureRows = disclosureItems.slice(0, 8);
  const showDisclosures = publicControls && (disclosures !== undefined || disclosuresLoading || disclosuresError);
  const metricItems: StockDetailMetricItem[] = [];
  if (!publicControls && numberValue(detail?.total_score) !== null) metricItems.push({ key: "total-score", label: "비교점수", value: formatNumber(detail?.total_score, 1), accent: true });
  if (detail?.pattern_name) metricItems.push({ key: "pattern", label: "차트 유형", value: labelForPattern(detail.pattern_name) });
  if (!publicControls && numberValue(detail?.pattern_score) !== null) metricItems.push({ key: "pattern-score", label: "패턴점수", value: formatNumber(detail?.pattern_score, 1) });
  if (!publicControls && numberValue(detail?.rs_score) !== null) metricItems.push({ key: "rs-score", label: "업종·주도력", value: formatNumber(detail?.rs_score, 1) });
  if (!publicControls && numberValue(detail?.quality_score) !== null) metricItems.push({ key: "quality-score", label: "가격·거래 안정성", value: formatNumber(detail?.quality_score, 1) });

  const anomalyPenalty = numberValue(detail?.anomaly_risk_penalty);
  const totalScore = numberValue(detail?.total_score);
  const rawScoreRows = [
    {
      key: "rs",
      label: "업종 모멘텀·주도력 점수",
      score: numberValue(detail?.rs_score),
      weight: numberValue(detail?.score_profile_weights?.rs),
      basis: detail?.rs_model_version === "industry_momentum_leadership_v1"
        ? "업종 모멘텀 60% + 업종 내 종목 주도력 40%"
        : "활성 RS 모델의 저장 점수",
    },
    {
      key: "pattern",
      label: "차트 유형 점수",
      score: numberValue(detail?.pattern_score),
      weight: numberValue(detail?.score_profile_weights?.pattern),
      basis: chartTypeScoreBasis(detail?.pattern_name || detail?.primary_chart_state),
    },
    {
      key: "quality",
      label: "가격·거래 품질",
      score: numberValue(detail?.quality_score),
      weight: numberValue(detail?.score_profile_weights?.quality),
      basis: "ATR 안정성·20일선 거리·60일선 거리·거래량 적정성을 각 25% 기준으로 가중평균",
    },
  ];
  const scoreWeightTotal = rawScoreRows.reduce((sum, row) => sum + (row.weight ?? 0), 0);
  const hasCompleteScoreInputs = rawScoreRows.every((row) => (
    row.score !== null && row.weight !== null && row.weight >= 0
  )) && Math.abs(scoreWeightTotal - 100) <= 0.1 && anomalyPenalty !== null && totalScore !== null;
  const calculatedScore = hasCompleteScoreInputs
    ? rawScoreRows.reduce((sum, row) => sum + ((row.score as number) * (row.weight as number)) / 100, 0) - (anomalyPenalty as number)
    : null;
  const hasScoreFormula = calculatedScore !== null && totalScore !== null && Math.abs(calculatedScore - totalScore) <= 0.05;
  const fallbackScoreRows = rawScoreRows.filter((row): row is typeof row & { score: number } => row.score !== null);

  const calculationRows = detail
    ? [
        numberValue(detail.rs_score) !== null
          ? {
              key: "rs-score",
              label: "업종·주도력",
              value: formatNumber(detail.rs_score, 1),
              detail: detail.rs_model_version === "industry_momentum_leadership_v1"
                ? "업종 모멘텀 60% · 종목 주도력 40%"
                : "기존 산식 저장 점수",
            }
          : null,
        detail.pattern_name || detail.primary_chart_state || numberValue(detail.pattern_score) !== null || numberValue(detail.gap20) !== null
          ? {
              key: "pattern",
              label: "차트 근거",
              value: numberValue(detail.pattern_score) !== null ? `${formatNumber(detail.pattern_score, 1)}점` : "확인",
              detail: [
                formatDetailMetricParts([
                  { label: "20일선", value: detail.gap20, digits: 2 },
                ]),
                detail.chart_conditions?.map(formatPublicChartCondition).filter(Boolean).join(" · ") || null,
              ].filter(Boolean).join(" · ") || "추가 조건 미관측",
            }
          : null,
        numberValue(detail.quality_score) !== null || numberValue(detail.atr) !== null || numberValue(detail.vol_ratio) !== null || numberValue(detail.gap60) !== null
          ? {
              key: "stability",
              label: "가격·거래 안정성",
              value: numberValue(detail.quality_score) !== null ? formatNumber(detail.quality_score, 1) : "—",
              detail: [
                formatDetailMetricParts([
                  { label: "14일 ATR(%)", value: detail.atr, digits: 2 },
                  { label: "거래량", value: detail.vol_ratio, digits: 2 },
                ]),
                numberValue(detail.gap60) !== null ? `60일선과 거리 ${formatNumber(detail.gap60, 2)} · 멀수록 과열/이탈` : null,
              ].filter(Boolean).join(" · ") || "추가 안정성 자료 미관측",
            }
          : null,
      ].filter((row): row is NonNullable<typeof row> => Boolean(row))
    : [];
  const calculationDetailByScoreKey = new Map([
    ["rs", calculationRows.find((row) => row.key === "rs-score")?.detail || ""],
    ["pattern", calculationRows.find((row) => row.key === "pattern")?.detail || ""],
    ["quality", calculationRows.find((row) => row.key === "stability")?.detail || ""],
  ]);
  const scoreCalculationRows = hasScoreFormula
    ? rawScoreRows.map((row) => ({
        key: row.key,
        label: row.label,
        basis: calculationDetailByScoreKey.get(row.key) || row.basis,
        score: row.score as number,
        weight: row.weight as number,
        contribution: ((row.score as number) * (row.weight as number)) / 100,
      }))
    : [];
  const scoreSummary = calculationRows.length ? "세부 산식과 근거" : "구성값 확인";
  const technicalItems = [
    numberValue(detail?.atr) !== null ? { key: "atr", label: "ATR", value: `${formatNumber(detail?.atr, 2)}%` } : null,
    numberValue(detail?.gap20) !== null ? { key: "gap20", label: "20일선", value: formatSignedPercent(numberValue(detail?.gap20)) } : null,
    numberValue(detail?.gap60) !== null ? { key: "gap60", label: "60일선", value: formatSignedPercent(numberValue(detail?.gap60)) } : null,
    numberValue(detail?.vol_ratio) !== null ? { key: "volume-ratio", label: "거래량", value: `${formatNumber(detail?.vol_ratio, 2)}배` } : null,
    hasTrustedForeignAvg ? { key: "foreign-average", label: "외국인 기간 평균", value: formatNumber(foreignAvg, 0) } : null,
    numberValue(chart?.box_upper) !== null ? { key: "box-upper", label: "박스 상단", value: formatNumber(chart?.box_upper, 0) } : null,
    numberValue(chart?.box_lower) !== null ? { key: "box-lower", label: "박스 하단", value: formatNumber(chart?.box_lower, 0) } : null,
  ].filter((item): item is NonNullable<typeof item> => Boolean(item));
  const riskRows = detail
    ? [
        numberValue(detail.short_trade_ratio) !== null
          ? {
              key: "short-sale",
              label: "공매도 비중",
              value: `${formatNumber(detail.short_trade_ratio, 2)}%`,
              detail: [
                numberValue(detail.short_trade_ratio_5d) !== null ? `5일 ${formatNumber(detail.short_trade_ratio_5d, 2)}%` : null,
                numberValue(detail.short_trade_ratio_20d) !== null ? `20일 ${formatNumber(detail.short_trade_ratio_20d, 2)}%` : null,
                detail.short_component_status === "observed" ? "공매도 관측" : null,
              ].filter(Boolean).join(" · ") || "기간 자료 미관측",
            }
          : null,
        numberValue(detail.loan_change_5d_pct) !== null
          ? {
              key: "loan",
              label: "대차잔고 5일",
              value: formatSignedPercent(numberValue(detail.loan_change_5d_pct)),
              detail: detail.loan_component_status === "observed" ? "대차잔고 관측" : "관측 상태 확인 필요",
            }
          : null,
        anomalyPenalty !== null
          ? {
              key: "risk-penalty",
              label: "화면 감점",
              value: anomalyPenalty > 0 ? `-${formatNumber(anomalyPenalty, 1)}점` : "감점 없음",
              detail: [
                detail.anomaly_as_of_date ? `기준일 ${formatMobileAsOfDate(detail.anomaly_as_of_date)}` : null,
                detail.anomaly_risk_confidence ? `신뢰도 ${detail.anomaly_risk_confidence}` : null,
              ].filter(Boolean).join(" · ") || "공개 위험 자료 기준",
            }
          : null,
      ].filter((row): row is NonNullable<typeof row> => Boolean(row))
    : [];
  const riskSummary = [
    anomalyPenalty !== null ? (anomalyPenalty > 0 ? `감점 -${formatNumber(anomalyPenalty, 1)}점` : "감점 없음") : null,
    numberValue(detail?.short_trade_ratio) !== null ? `공매도 ${formatNumber(detail?.short_trade_ratio, 2)}%` : null,
    numberValue(detail?.loan_change_5d_pct) !== null ? `대차 5일 ${formatSignedPercent(numberValue(detail?.loan_change_5d_pct))}` : null,
  ].filter((item): item is string => Boolean(item)).join(" · ");

  if (!code) {
    return (
      <div className="page-grid">
        {actions ? <div className="toolbar stock-detail-toolbar">{actions}</div> : null}
        <EmptyState title="선택한 종목이 없습니다" description="종목 검색에서 먼저 종목을 선택해 주세요." />
      </div>
    );
  }

  if (detailError) {
    return (
      <div className="page-grid">
        {actions ? <div className="toolbar stock-detail-toolbar">{actions}</div> : null}
        <EmptyState title="종목 정보를 불러오지 못했습니다" description="공개 상세 자료가 준비된 종목인지 확인해 주세요." />
      </div>
    );
  }

  return (
    <div className="page-grid">
      <Panel
        title={detail?.name || code}
        subtitle={(
          <span className="stock-detail-subtitle">
            <span>{detail?.code || code}</span>
            {detail?.group_key ? <span>· {formatPublicIndustryLabel(detail.group_key)}</span> : null}
            {signalState ? <StatusBadge tone="info">{signalState}</StatusBadge> : null}
          </span>
        )}
        className="stock-detail-panel"
        actions={(
          <div className="toolbar stock-detail-toolbar stock-detail-header-actions">
            {mobileAsOfDate ? <span className="stock-detail-asof">기준일 {formatMobileAsOfDate(mobileAsOfDate)}</span> : null}
            {actions}
          </div>
        )}
      >
        {!detail ? (
          <EmptyState title="종목 정보를 불러오는 중" description="검색 결과와 가격 요약을 준비하고 있습니다." />
        ) : (
          <>
            <div className="stock-detail-overview">
              <section className="stock-detail-quote" aria-label="최근 가격 요약">
                <div className="stock-detail-quote-line">
                  <strong>{latestClose !== null ? `${formatNumber(latestClose, 0)}원` : "—"}</strong>
                  <span className={`stock-detail-quote-move${percentageTone(latestChangePct)}`}>
                    전일 대비 {formatSignedPercent(latestChangePct)}
                  </span>
                </div>
                {!publicControls && latestVolumeNeedsReview ? <span className="stock-detail-data-check">거래량 확인 필요</span> : null}
              </section>
              <StockDetailMetricsGrid items={metricItems} />
            </div>
            <p className="stock-detail-mobile-boundary">후보 비교용 · 추천이나 주문 신호 아님</p>
            {chartDataReady ? (
              <StockPriceChart
                key={`stock-chart-${code}`}
                chart={chart}
                stockCode={code}
                annotationsEnabled={publicControls}
                disclosureDates={disclosureItems.map((item) => item.received_at)}
                activePeriod={activePeriod}
                onPeriodChange={onPeriodChange}
                availableWindows={availableWindows}
              />
            ) : null}
            {showDisclosures ? (
              <section className="stock-detail-disclosures" aria-labelledby="stock-detail-disclosures-title">
                <div className="stock-detail-disclosures-head">
                  <div>
                    <h2 id="stock-detail-disclosures-title">최근 공시</h2>
                    {!disclosuresLoading && !disclosuresError ? <span>{disclosureRows.length}건 표시</span> : null}
                  </div>
                  <a href="https://dart.fss.or.kr/dsab007/main.do" target="_blank" rel="noreferrer">DART 공시검색</a>
                </div>
                {disclosuresLoading ? <p className="stock-detail-disclosures-state">공시를 불러오는 중입니다.</p> : null}
                {disclosuresError ? <p className="stock-detail-disclosures-state">공시를 불러오지 못했습니다.</p> : null}
                {!disclosuresLoading && !disclosuresError && disclosureRows.length ? (
                  <div className="stock-detail-disclosures-table-shell">
                    <table className="stock-detail-disclosures-table" aria-labelledby="stock-detail-disclosures-title">
                      <thead>
                        <tr>
                          <th scope="col">접수일</th>
                          <th scope="col">구분</th>
                          <th scope="col">공시명</th>
                          <th scope="col">출처</th>
                        </tr>
                      </thead>
                      <tbody>
                        {disclosureRows.map((item, index) => {
                          const sourceUrl = officialDisclosureUrl(item.source_url);
                          return (
                            <tr key={item.receipt_no || `${item.received_at}-${item.title}-${index}`}>
                              <td>{formatDisclosureDate(item.received_at)}</td>
                              <td>{item.category || "공시"}</td>
                              <td>{item.title}</td>
                              <td>
                                <span>{item.source || "DART"}</span>
                                {sourceUrl ? <a href={sourceUrl} target="_blank" rel="noreferrer">원문</a> : null}
                              </td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                ) : null}
                {!disclosuresLoading && !disclosuresError && !disclosureRows.length ? (
                  <p className="stock-detail-disclosures-state">표시할 자료가 없습니다.</p>
                ) : null}
                <p className="stock-detail-disclosures-boundary">공시는 사실 정보이며 추천·주문 신호가 아닙니다.</p>
              </section>
            ) : null}
            {!publicControls && technicalItems.length ? (
              <div className="stock-detail-technical-rail" aria-label="현재 기술 위치">
                {technicalItems.map((item) => (
                  <div key={item.key}>
                    <span>{item.label}</span>
                    <strong>{item.value}</strong>
                  </div>
                ))}
              </div>
            ) : null}
            {publicControls && (totalScore !== null || fallbackScoreRows.length || publicReasons.length) ? (
              <details className="stock-detail-score-disclosure">
                <summary className="stock-detail-score-summary">
                  <strong>선정·계산 근거</strong>
                  <span>{totalScore !== null ? `${formatNumber(totalScore, 1)}점` : publicReasons.length ? "근거 보기" : "원점수 확인"}</span>
                </summary>
                <div className="stock-detail-score-table">
                  {hasScoreFormula ? (
                    <>
                      <div className="stock-detail-score-table-head" aria-hidden="true">
                        <span>항목</span>
                        <span>계산</span>
                        <span>반영점수</span>
                      </div>
                      {scoreCalculationRows.map((row) => (
                        <div className="stock-detail-score-table-row" key={row.key}>
                          <strong>{row.label}</strong>
                          <span>{`${formatScoreInput(row.score)} × ${formatNumber(row.weight, 1)}%`}</span>
                          <b>{formatNumber(row.contribution, 2)}</b>
                          <small className="stock-detail-score-basis">{row.basis}</small>
                        </div>
                      ))}
                      <div className="stock-detail-score-table-row is-penalty">
                        <strong>위험 감점</strong>
                        <span>{`${formatNumber(anomalyPenalty, 2)}점`}</span>
                        <b>{`−${formatNumber(anomalyPenalty, 2)}`}</b>
                      </div>
                      <div className="stock-detail-score-result">
                        <strong>최종 비교점수</strong>
                        <span>{`${scoreCalculationRows.map((row) => formatNumber(row.contribution, 2)).join(" + ")} − ${formatNumber(anomalyPenalty, 2)}`}</span>
                        <b>{`${formatNumber(totalScore, 2)}점`}</b>
                      </div>
                    </>
                  ) : (
                    <div className="stock-detail-score-fallback">
                      {fallbackScoreRows.map((row) => (
                        <div key={row.key}>
                          <span>
                            {row.label}
                            <small className="stock-detail-score-basis">{row.basis}</small>
                          </span>
                          <strong>{`${formatScoreInput(row.score)}점`}</strong>
                        </div>
                      ))}
                      <p>가중치 데이터가 없어 계산식은 표시하지 않습니다.</p>
                    </div>
                  )}
                  {publicReasons.length ? (
                    <StockDetailReasonList title="추가 선정 근거" reasons={publicReasons} limit={5} />
                  ) : null}
                </div>
              </details>
            ) : null}
            {!publicControls && calculationRows.length ? (
              <details className="stock-detail-calculation-panel">
                <summary className="stock-detail-calculation-head">
                  <strong>점수 구성</strong>
                  <span>{scoreSummary || "구성값 확인"}</span>
                </summary>
                <div className="stock-detail-calculation-list">
                  {calculationRows.map((row) => (
                    <div className="stock-detail-calculation-row" key={row.key}>
                      <strong>{row.label}</strong>
                      <div>
                        <strong className="stock-detail-calculation-value">{row.value}</strong>
                        {row.detail ? <p>{row.detail}</p> : null}
                      </div>
                    </div>
                  ))}
                </div>
              </details>
            ) : null}
            {!publicControls && riskRows.length ? (
              <details className="stock-detail-calculation-panel stock-detail-risk-panel">
                <summary className="stock-detail-calculation-head">
                  <strong>공매도·대차 위험</strong>
                  <span>{riskSummary || "위험 자료 확인"}</span>
                </summary>
                <div className="stock-detail-calculation-list">
                  {riskRows.map((row) => (
                    <div className="stock-detail-calculation-row" key={row.key}>
                      <strong>{row.label}</strong>
                      <div>
                        <strong className="stock-detail-calculation-value">{row.value}</strong>
                        {row.detail ? <p>{row.detail}</p> : null}
                      </div>
                    </div>
                  ))}
                </div>
              </details>
            ) : null}
            {!publicControls && publicReasons.length ? (
              <details className="stock-detail-calculation-panel stock-detail-filter-panel">
                <summary className="stock-detail-calculation-head">
                  <strong>필터 근거</strong>
                  <span>{publicReasons.length}개</span>
                </summary>
                <StockDetailReasonList reasons={publicReasons} limit={5} showHeader={false} />
              </details>
            ) : null}
            <div className="stock-detail-desktop-extra">
              {eventEvidence?.("desktop")}
            </div>
            {hasEventPanel ? (
              <details className="stock-detail-mobile-evidence">
                <summary>{mobileEvidenceLabel}</summary>
                <div className="stock-detail-mobile-evidence-body">
                  {eventEvidence?.("mobile")}
                </div>
              </details>
            ) : null}
          </>
        )}
      </Panel>
    </div>
  );
}
