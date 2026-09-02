import type { ReactNode } from "react";
import { normalizePublicStockDetail } from "../adapters/publicReadModels";
import type { PublicStockChart, PublicStockDisclosurePayload, PublicStockEventItem } from "../types/publicStocks";
import type { StockRsLeadLagRoleSummary } from "../utils/stockRsLeadLagRole";
import { labelForEventSignalLevel, toneForEventSignalLevel } from "../utils/eventSignals";
import { formatInteger, formatNumber } from "../utils/formatters";
import { formatPublicChartCondition, formatPublicIndustryLabel, formatPublicSignalReason } from "../utils/publicLabels";
import { EmptyState } from "./EmptyState";
import { Panel } from "./Panel";
import { PublicInfoHint } from "./PublicInfoHint";
import { StatusBadge } from "./StatusBadge";
import { StockDetailMetricsGrid, type StockDetailMetricItem } from "./StockDetailMetricsGrid";
import { StockDetailReasonList } from "./StockDetailReasonList";
import { StockIndustryPerformance } from "./StockIndustryPerformance";
import { StockPriceChart } from "./StockPriceChart";
import { StockRsLeadLagEvidence } from "./StockRsLeadLagEvidence";

const MIN_RENDERABLE_CANDLES = 20;
const TRUSTED_FOREIGN_AVG_SOURCES = new Set(["scan_snapshot"]);
const GENERIC_EVENT_TEXT = new Set([
  "event",
  "이벤트",
  "일반 이벤트",
  "일반적인 이벤트",
  "관련 이벤트 확인. 추가 확인 필요.",
  "없음",
  "-",
]);

function numberValue(value: unknown) {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function isInternalScoreReason(reason: string) {
  const compactReason = reason.replace(/\s+/g, "");
  return /^(?:B|Be|Bd)\d+(?:\.\d+)?$/i.test(compactReason)
    || compactReason.toLowerCase().startsWith("short/loanrisk");
}

function isRepeatedCalculationReason(reason: string) {
  const compactReason = reason.replace(/\s+/g, "");
  return ["20일선거리", "60일선거리", "ATR", "거래량"].some((marker) => compactReason.includes(marker));
}

function labelForSignalState(state: string | null | undefined) {
  const labels: Record<string, string> = {
    BULLISH_CANDIDATE: "상승 신호 우세",
    NEUTRAL: "관망",
    BEARISH_WATCH: "하락 주의",
    BREAKDOWN: "지지 이탈",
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

function toneForEventDirection(direction: string | null | undefined): "positive" | "warning" | "muted" | "info" {
  if (direction === "positive") return "positive";
  if (direction === "negative") return "warning";
  return "muted";
}

function labelForEventDirection(direction: string | null | undefined) {
  if (direction === "positive") return "호재";
  if (direction === "negative") return "리스크";
  return "중립";
}

function labelForEventSource(source: string | null | undefined) {
  if (source === "disclosure") return "공시";
  if (source === "news") return "뉴스";
  return null;
}

function formatEventTimestamp(value: string | null | undefined) {
  if (!value) return null;
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return value;
  return parsed.toLocaleString("ko-KR");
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
    return url.protocol === "https:" && url.hostname.toLowerCase() === "dart.fss.or.kr" ? url.toString() : null;
  } catch {
    return null;
  }
}

function looksBrokenText(value: string | null | undefined) {
  const text = String(value || "").trim();
  if (!text) return false;
  return text.includes("�") || (text.length >= 4 && text.split("?").length - 1 >= Math.max(2, Math.floor(text.length / 4)));
}

function meaningfulEventText(value: string | null | undefined) {
  const text = String(value || "").trim();
  if (!text || text === "-".repeat(2) || looksBrokenText(text) || GENERIC_EVENT_TEXT.has(text.toLowerCase())) return null;
  return text;
}

function eventHeadline(item: PublicStockEventItem) {
  return meaningfulEventText(item.title) || meaningfulEventText(item.summary);
}

function formatDetailMetricParts(parts: Array<{ label: string; value: number | null | undefined; digits?: number }>) {
  const visibleParts = parts.flatMap(({ label, value, digits = 1 }) =>
    numberValue(value) === null ? [] : [`${label} ${formatNumber(value, digits)}`],
  );
  return visibleParts.length ? visibleParts.join(" · ") : null;
}

function percentDetailLabel(value: number | null | undefined, digits = 2) {
  return numberValue(value) === null ? "미관측" : `${formatNumber(value, digits)}%`;
}

function quantityDetailLabel(value: number | null | undefined) {
  return numberValue(value) === null ? "수량 미집계" : `${formatInteger(value)}주`;
}

function tradeValueDetailLabel(value: number | null | undefined) {
  if (numberValue(value) === null) return "금액 미집계";
  if (Math.abs(value as number) >= 100_000_000) return `${formatNumber((value as number) / 100_000_000, 1)}억원`;
  if (Math.abs(value as number) >= 10_000) return `${formatNumber((value as number) / 10_000, 0)}만원`;
  return `${formatInteger(value)}원`;
}

function multipleDetailLabel(value: number | null | undefined) {
  if (numberValue(value) === null || (value as number) >= 999_999) return "미관측";
  return `${formatNumber(value, 2)}배`;
}

function componentStateLabel(status: string | null | undefined, observed: boolean) {
  if (status === "not_collected" || !status) return "미수집";
  if (status === "missing") return "미관측";
  return observed ? null : "미관측";
}

function EventGroupSection({
  title,
  items,
}: {
  title: string;
  items: PublicStockEventItem[];
}) {
  const visibleItems = items.flatMap((item) => {
    const headline = eventHeadline(item);
    return headline ? [{ item, headline }] : [];
  });
  if (!visibleItems.length) return null;

  return (
    <section className="stock-detail-event-group">
      <div className="stock-detail-event-group-head">
        <strong>{title}</strong>
        <span>{`${formatInteger(visibleItems.length)}건`}</span>
      </div>
      <div className="stock-detail-event-list">
        {visibleItems.slice(0, 4).map(({ item, headline }, index) => {
          const summary = meaningfulEventText(item.summary);
          const source = labelForEventSource(item.source);
          const publishedAt = formatEventTimestamp(item.published_at);
          return (
            <article key={`${title}-${headline}-${index}`} className="stock-detail-event-card">
              <div className="stock-detail-event-card-head">
                {item.direction ? <StatusBadge tone={toneForEventDirection(item.direction)}>{labelForEventDirection(item.direction)}</StatusBadge> : null}
                {item.signal_level ? <StatusBadge tone={toneForEventSignalLevel(item.signal_level)}>{labelForEventSignalLevel(item.signal_level)}</StatusBadge> : null}
                {source ? <span>{source}</span> : null}
                {publishedAt ? <span>{publishedAt}</span> : null}
              </div>
              <strong>{headline}</strong>
              {summary && summary !== headline ? <p>{summary}</p> : null}
            </article>
          );
        })}
      </div>
    </section>
  );
}

export function PublicStockDetailWorkspace({
  code,
  detailData,
  detailError,
  chart,
  disclosures,
  activePeriod,
  onPeriodChange,
  availableWindows = [60, 120, 240],
  showEventEvidence = false,
  publicControls = false,
  rsLeadLagSummary,
  industryPerformance,
  actions,
}: {
  code: string;
  detailData: Parameters<typeof normalizePublicStockDetail>[0];
  detailError: boolean;
  chart: PublicStockChart | null | undefined;
  disclosures?: PublicStockDisclosurePayload | null;
  activePeriod: number;
  onPeriodChange: (period: number) => void;
  availableWindows?: number[];
  showEventEvidence?: boolean;
  publicControls?: boolean;
  rsLeadLagSummary?: StockRsLeadLagRoleSummary | null;
  industryPerformance?: Parameters<typeof StockIndustryPerformance>[0]["performance"];
  actions?: ReactNode;
}) {
  const detail = normalizePublicStockDetail(detailData);
  const candles = chart?.candles || [];
  const completeCandles = candles.filter((candle) => typeof candle?.close === "number" && Number.isFinite(candle.close));
  const chartDataReady = completeCandles.length >= MIN_RENDERABLE_CANDLES;
  const disclosureRows = [...(disclosures?.disclosures || [])]
    .filter((item) => Boolean(String(item?.title || "").trim()))
    .sort((left, right) => disclosureDateKey(right.received_at).localeCompare(disclosureDateKey(left.received_at)))
    .slice(0, 8);
  const latestClose = chartDataReady ? completeCandles[completeCandles.length - 1]?.close ?? null : null;
  const publicReasons = (detail?.signal_reasons || [])
    .map(formatPublicSignalReason)
    .filter(Boolean)
    .filter((reason) => !isInternalScoreReason(reason))
    .filter((reason) => !isRepeatedCalculationReason(reason));
  const foreignAvgSource = chart?.foreign_avg_source || null;
  const foreignAvg = (
    foreignAvgSource
    && TRUSTED_FOREIGN_AVG_SOURCES.has(foreignAvgSource)
    && chart?.foreign_avg_method === "gross_foreign_buy_vwap_v1"
  ) ? pickForeignAvg(chart?.foreign_avg) : null;
  const hasTrustedForeignAvg = foreignAvg !== null;
  const eventPayload = detail?.event_payload || null;
  const eventGroups = [
    { key: "direct", label: "직접 이벤트", items: eventPayload?.direct_events || [] },
    { key: "sector", label: "섹터 이벤트", items: eventPayload?.sector_events || [] },
    { key: "macro", label: "거시 이벤트", items: eventPayload?.macro_events || [] },
  ].map((group) => ({ ...group, items: group.items.filter((item) => eventHeadline(item)) }));
  const eventSummary = meaningfulEventText(detail?.last_event_summary);
  const topCatalysts = (detail?.top_catalysts || []).map(meaningfulEventText).filter((item): item is string => Boolean(item));
  const topRisks = (detail?.top_risks || []).map(meaningfulEventText).filter((item): item is string => Boolean(item));
  const visibleEventCount = eventGroups.reduce((total, group) => total + group.items.length, 0);
  const hasEventPanel = showEventEvidence && Boolean(
    eventSummary ||
      topCatalysts.length ||
      topRisks.length ||
      eventGroups.some((group) => group.items.length),
  );
  const leadLagScoreCandidates = [
    numberValue(rsLeadLagSummary?.leaderScore),
    numberValue(rsLeadLagSummary?.followerScore),
  ].filter((value): value is number => value !== null);
  const leadLagScore = leadLagScoreCandidates.length ? Math.max(...leadLagScoreCandidates) : null;
  const metricItems: StockDetailMetricItem[] = [];
  if (!publicControls && numberValue(detail?.total_score) !== null) metricItems.push({ key: "total-score", label: "종합 점수", value: formatNumber(detail?.total_score, 1), accent: true });
  if (!publicControls && leadLagScore !== null) metricItems.push({ key: "lead-lag-score", label: "선후행주 점수", value: formatNumber(leadLagScore, 1) });
  if (!publicControls && (numberValue(detail?.anomaly_risk_penalty) ?? 0) > 0) {
    metricItems.push({
      key: "anomaly-risk",
      label: "KSTOCK 연구용 위험 감점",
      value: `-${formatNumber(detail?.anomaly_risk_penalty, 1)}`,
    });
  }
  if (detail?.group_key) metricItems.push({ key: "industry", label: "분류", value: formatPublicIndustryLabel(detail.group_key) });
  if (detail?.pattern_name) metricItems.push({ key: "pattern", label: "차트 유형", value: labelForPattern(detail.pattern_name) });
  if (numberValue(latestClose) !== null) metricItems.push({ key: "close", label: "최신 종가", value: formatNumber(latestClose, 0) });

  const subrailItems: string[] = [];
  if (detail) {
    const signalState = labelForSignalState(detail.signal_state);
    if (signalState) subrailItems.push(`구간 ${signalState}`);
    if (numberValue(detail.gap20) !== null) subrailItems.push(`20일선 거리 ${formatNumber(detail.gap20, 2)}`);
    if (numberValue(detail.gap60) !== null) subrailItems.push(`60일선 거리 ${formatNumber(detail.gap60, 2)}`);
    if (hasTrustedForeignAvg) subrailItems.push(`외국인 기간 매수평균가 ${formatNumber(foreignAvg, 0)}`);
    if (numberValue(detail.atr) !== null) subrailItems.push(`14일 ATR ${formatNumber(detail.atr, 2)}%`);
    if (detail.anomaly_as_of_date && (numberValue(detail.anomaly_risk_penalty) ?? 0) > 0) {
      subrailItems.push(`공매도·대차 기준 ${detail.anomaly_as_of_date}`);
    }
    if (chartDataReady) subrailItems.push(`가격 자료 ${formatInteger(completeCandles.length)}개`);
  }

  const anomalyEvidenceRows = detail
    ? [
        {
          key: "short-today",
          label: "당일 공매도 거래량 비중",
          value: percentDetailLabel(detail.short_trade_ratio),
          note: quantityDetailLabel(detail.short_trade_qty),
        },
        {
          key: "short-5d",
          label: "5일 평균 공매도 거래량 비중",
          value: percentDetailLabel(detail.short_trade_ratio_5d),
          note: `5개 관측 모두 있을 때 · ${quantityDetailLabel(detail.short_trade_qty_5d)}`,
        },
        {
          key: "short-20d",
          label: "20일 평균 공매도 거래량 비중",
          value: percentDetailLabel(detail.short_trade_ratio_20d),
          note: `20개 관측 모두 있을 때 · ${quantityDetailLabel(detail.short_trade_qty_20d)}`,
        },
        {
          key: "short-value-ratio",
          label: "공매도 거래대금 비중",
          value: percentDetailLabel(detail.short_trade_value_ratio),
          note: tradeValueDetailLabel(detail.short_trade_value_krw),
        },
        {
          key: "short-value-multiple",
          label: "거래대금 40일 대비",
          value: multipleDetailLabel(detail.short_trade_value_40d_multiple),
          note: numberValue(detail.short_trade_value_40d_avg_krw) === null
            ? "40일 평균 미집계"
            : `40일 평균 ${tradeValueDetailLabel(detail.short_trade_value_40d_avg_krw)}`,
        },
        {
          key: "short-average-price",
          label: "당일 공매도 평균 체결가",
          value: numberValue(detail.short_avg_price_krw) === null ? "미관측" : `${formatInteger(detail.short_avg_price_krw)}원`,
          note: "남은 포지션 평단 아님",
        },
        {
          key: "loan-5d",
          label: "대차잔고 5일 변화",
          value: percentDetailLabel(detail.loan_change_5d_pct),
          note: numberValue(detail.loan_balance) === null ? "현재 잔고 미집계" : `현재 ${formatInteger(detail.loan_balance)}주`,
        },
        {
          key: "net-short",
          label: "공매도 순보유잔고 비중",
          value: componentStateLabel(detail.net_short_component_status, numberValue(detail.net_short_balance_ratio) !== null)
            || percentDetailLabel(detail.net_short_balance_ratio, 4),
          note: detail.net_short_as_of_date ? `기준일 ${detail.net_short_as_of_date}` : "공식 잔고 자료 미연결",
        },
        {
          key: "short-overheat",
          label: "공매도 과열종목 지정",
          value: componentStateLabel(detail.short_overheat_component_status, typeof detail.short_overheat_designated === "boolean")
            || (detail.short_overheat_designated ? "지정" : "해당 없음"),
          note: detail.short_overheat_designated && detail.short_overheat_restriction_end_date
            ? `거래 제한 ${detail.short_overheat_restriction_start_date || "지정일"}~${detail.short_overheat_restriction_end_date}`
            : "KRX 지정 자료 미연결",
        },
      ]
    : [];
  const hasAnomalyEvidence = anomalyEvidenceRows.some((row) => !["미관측", "미수집"].includes(row.value))
    || detail?.net_short_component_status === "not_collected"
    || detail?.short_overheat_component_status === "not_collected";

  const calculationRows = detail
    ? [
        numberValue(detail.total_score) !== null || leadLagScore !== null || numberValue(detail.quality_score) !== null
          ? {
              key: "score",
              label: "종합",
              value: numberValue(detail.total_score) !== null ? formatNumber(detail.total_score, 1) : "—",
              detail: formatDetailMetricParts([
                  { label: "선후행주 점수", value: leadLagScore },
                { label: "안정성", value: detail.quality_score },
              ]),
            }
          : null,
        detail.pattern_name || detail.primary_chart_state || numberValue(detail.pattern_score) !== null || numberValue(detail.gap20) !== null
          ? {
              key: "pattern",
              label: "차트",
              value: labelForPattern(detail.primary_chart_state || detail.pattern_name) || "미분류",
              detail: [
                formatDetailMetricParts([
                  { label: "유형점수", value: detail.pattern_score },
                  { label: "20일선", value: detail.gap20, digits: 2 },
                ]),
                detail.chart_conditions?.map(formatPublicChartCondition).filter(Boolean).join(" · ") || null,
              ].filter(Boolean).join(" · ") || "추가 조건 미관측",
            }
          : null,
        hasTrustedForeignAvg
          ? {
              key: "foreign-buy-average",
              label: "외국인 매수평균",
              value: formatNumber(foreignAvg, 0),
              detail: "기간 총매수대금 ÷ 기간 총매수수량 · 현재 보유분의 실제 평단가 아님",
            }
          : null,
        numberValue(detail.quality_score) !== null || numberValue(detail.atr) !== null || numberValue(detail.vol_ratio) !== null || numberValue(detail.gap60) !== null
          ? {
              key: "stability",
              label: "안정성",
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
        numberValue(detail.anomaly_risk_penalty) !== null || hasAnomalyEvidence
          ? {
              key: "anomaly",
              label: "KSTOCK 연구용 위험 감점",
              value: numberValue(detail.anomaly_risk_penalty) !== null
                ? ((numberValue(detail.anomaly_risk_penalty) ?? 0) > 0 ? `-${formatNumber(detail.anomaly_risk_penalty, 1)}점` : "0.0점")
                : "미적용",
              detail: numberValue(detail.anomaly_risk_penalty) !== null
                ? `적용 감점 ${(numberValue(detail.anomaly_risk_penalty) ?? 0) > 0 ? `-${formatNumber(detail.anomaly_risk_penalty, 1)}점` : "0.0점"}${detail.anomaly_as_of_date ? ` · 기준일 ${detail.anomaly_as_of_date}` : ""}`
                : "공개 원자료가 없거나 계산 대상이 아니어서 감점을 적용하지 않았습니다.",
            }
          : null,
      ].filter((row): row is { key: string; label: string; value: string; detail: string | null } => Boolean(row))
    : [];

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
    <div className={`page-grid${publicControls ? " stock-detail-public-page" : ""}`}>
      <Panel
        title={detail?.name || code}
        subtitle={detail?.code || code}
        className="stock-detail-panel"
        actions={actions}
      >
        <div className="toolbar stock-detail-toolbar">
          <StatusBadge tone="info">{labelForSignalState(detail?.signal_state)}</StatusBadge>
        </div>
        {!detail ? (
          <EmptyState title="종목 정보를 불러오는 중" description="검색 결과와 가격 요약을 준비하고 있습니다." />
        ) : (
          <>
            <StockDetailMetricsGrid items={metricItems} />
            {publicControls ? <StockIndustryPerformance performance={industryPerformance} /> : null}
            <StockRsLeadLagEvidence summary={rsLeadLagSummary} />
            {publicControls && (calculationRows.length || publicReasons.length) ? (
              <details className="stock-detail-calculation-panel stock-detail-public-evidence">
                <summary className="stock-detail-calculation-head">
                  <strong>선정·계산 근거</strong>
                  <span>{numberValue(detail.total_score) !== null ? `${formatNumber(detail.total_score, 1)}점` : `${publicReasons.length}개`}</span>
                </summary>
                <div className="stock-detail-calculation-list">
                  {calculationRows.map((row) => (
                    <div className="stock-detail-calculation-row" key={row.key}>
                      {publicControls && row.key === "score" ? (
                        <PublicInfoHint label="종합 점수" detail="선후행주 점수와 차트·안정성 등 공개된 구성요소를 합산한 비교점수입니다."><strong>{row.label}</strong></PublicInfoHint>
                      ) : publicControls && row.key === "stability" ? (
                        <PublicInfoHint label="안정성" detail="14일 ATR, 거래량 등 공개 가격·거래 지표로 본 변동성 부담입니다."><strong>{row.label}</strong></PublicInfoHint>
                      ) : publicControls && row.key === "anomaly" ? (
                        <PublicInfoHint label="KSTOCK 연구용 위험 감점" detail="공매도 거래량·거래대금 흐름과 대차잔고 변화를 KSTOCK 기준으로 환산한 방어적 감점입니다. 매도 신호나 하락 확률이 아닙니다."><strong>{row.label}</strong></PublicInfoHint>
                      ) : (
                        <strong>{row.label}</strong>
                      )}
                      <div>
                        <strong className="stock-detail-calculation-value">{row.value}</strong>
                        {row.detail ? <p>{row.detail}</p> : null}
                        {row.key === "anomaly" ? (
                          <dl className="stock-detail-anomaly-evidence">
                            {anomalyEvidenceRows.map((evidence) => (
                              <div key={evidence.key}>
                                <dt>
                                  {evidence.key === "short-average-price" ? (
                                    <PublicInfoHint
                                      label="당일 공매도 평균 체결가"
                                      detail="당일 공매도 체결금액÷체결수량으로 계산된 평균가이며 남은 공매도 포지션의 평단이 아닙니다."
                                    >
                                      <span>{evidence.label}</span>
                                    </PublicInfoHint>
                                  ) : evidence.key === "short-value-multiple" ? (
                                    <PublicInfoHint
                                      label="거래대금 40일 대비"
                                      detail="당일 공매도 거래대금을 키움 KRX 관측 40일 평균으로 나눈 내부 계산값입니다. 공식 KRX 공매도 거래대금 증가배율(공매도 가능일·KRX+NXT 합산)과 동일함을 보장하지 않습니다."
                                    >
                                      <span>{evidence.label}</span>
                                    </PublicInfoHint>
                                  ) : evidence.label}
                                </dt>
                                <dd>{evidence.value}</dd>
                                <small>{evidence.note}</small>
                              </div>
                            ))}
                          </dl>
                        ) : null}
                      </div>
                    </div>
                  ))}
                  {publicReasons.length ? <StockDetailReasonList title="추가 선정 근거" reasons={publicReasons} limit={5} /> : null}
                </div>
              </details>
            ) : !publicControls && calculationRows.length ? (
              <section className="stock-detail-calculation-panel" aria-label="계산 근거">
                <div className="stock-detail-calculation-head">
                  <strong>계산 근거</strong>
                  <span>검색 표의 보조 수치를 상세에서 확인합니다.</span>
                </div>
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
              </section>
            ) : null}
            {chartDataReady ? (
              <StockPriceChart
                key={`stock-chart-${code}`}
                chart={chart}
                disclosureDates={disclosureRows.map((item) => item.received_at)}
                stockCode={code}
                annotationsEnabled={publicControls}
                activePeriod={activePeriod}
                onPeriodChange={onPeriodChange}
                availableWindows={availableWindows}
              />
            ) : null}
            {publicControls && disclosureRows.length ? (
              <section className="stock-detail-disclosures" aria-labelledby="stock-detail-disclosures-title">
                <div className="stock-detail-disclosures-head">
                  <div>
                    <h2 id="stock-detail-disclosures-title">최근 공시</h2>
                    <span>{`${disclosureRows.length}건 표시`}</span>
                  </div>
                  <a href="https://dart.fss.or.kr/dsab007/main.do" target="_blank" rel="noreferrer">DART 공시검색</a>
                </div>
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
                              <span>OpenDART</span>
                              {sourceUrl ? <a href={sourceUrl} target="_blank" rel="noreferrer">원문</a> : null}
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
                <p className="stock-detail-disclosures-boundary">공시는 사실 정보이며 추천·주문 신호가 아닙니다.</p>
              </section>
            ) : null}
            <div className="stock-detail-desktop-extra">
              {!publicControls ? (
                <div className="stock-detail-subrail">
                  {subrailItems.map((item) => <span key={item}>{item}</span>)}
                </div>
              ) : null}
              {hasEventPanel ? (
                <section className="stock-detail-event-panel">
                  <div className="stock-detail-event-head">
                    <div className="cell-stack">
                      <strong>뉴스 / 공시 근거</strong>
                      {eventSummary ? <p>{eventSummary}</p> : null}
                    </div>
                    <div className="stock-detail-event-badges">
                      {detail.event_direction ? <StatusBadge tone={toneForEventDirection(detail.event_direction)}>{labelForEventDirection(detail.event_direction)}</StatusBadge> : null}
                      {detail.event_signal_level ? <StatusBadge tone={toneForEventSignalLevel(detail.event_signal_level)}>{labelForEventSignalLevel(detail.event_signal_level)}</StatusBadge> : null}
                      {detail.event_updated_at ? <span className="stock-detail-event-time">{formatEventTimestamp(detail.event_updated_at)}</span> : null}
                      {visibleEventCount ? <span className="stock-detail-event-time">{`분류 ${formatInteger(visibleEventCount)}건`}</span> : null}
                    </div>
                  </div>
                  {topCatalysts.length || topRisks.length ? (
                    <div className="stock-detail-event-chip-groups">
                      {topCatalysts.length ? (
                        <div className="stock-detail-event-chip-group">
                          <strong>상승 촉매</strong>
                          <div className="stock-detail-event-chip-list">
                            {topCatalysts.map((item) => (
                              <span key={`catalyst-${item}`} className="stock-detail-event-chip is-positive">
                                {item}
                              </span>
                            ))}
                          </div>
                        </div>
                      ) : null}
                      {topRisks.length ? (
                        <div className="stock-detail-event-chip-group">
                          <strong>리스크</strong>
                          <div className="stock-detail-event-chip-list">
                            {topRisks.map((item) => (
                              <span key={`risk-${item}`} className="stock-detail-event-chip is-warning">
                                {item}
                              </span>
                            ))}
                          </div>
                        </div>
                      ) : null}
                    </div>
                  ) : null}
                  <div className="stock-detail-event-grid">
                    {eventGroups.map((group) => (
                      <EventGroupSection key={group.key} title={group.label} items={group.items} />
                    ))}
                  </div>
                </section>
              ) : null}
              {!publicControls && publicReasons.length ? <StockDetailReasonList title="필터 근거" reasons={publicReasons} limit={5} /> : null}
            </div>
          </>
        )}
      </Panel>
    </div>
  );
}
