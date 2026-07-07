import type { ReactNode } from "react";
import { normalizePublicStockDetail } from "../adapters/publicReadModels";
import type { PublicStockChart, PublicStockEventItem } from "../types/publicStocks";
import { labelForEventSignalLevel, toneForEventSignalLevel } from "../utils/eventSignals";
import { formatInteger, formatNumber } from "../utils/formatters";
import { formatPublicChartCondition, formatPublicIndustryLabel, formatPublicSignalReason } from "../utils/publicLabels";
import { EmptyState } from "./EmptyState";
import { Panel } from "./Panel";
import { StatusBadge } from "./StatusBadge";
import { StockDetailMetricsGrid } from "./StockDetailMetricsGrid";
import { StockDetailReasonList } from "./StockDetailReasonList";
import { StockPriceChart } from "./StockPriceChart";

const MIN_RENDERABLE_CANDLES = 20;

function labelForSignalState(state: string | null | undefined) {
  const labels: Record<string, string> = {
    BULLISH_CANDIDATE: "상승 신호 우세",
    NEUTRAL: "관망",
    BEARISH_WATCH: "하락 주의",
    BREAKDOWN: "지지 이탈",
    READ_ONLY: "읽기 전용",
  };
  return state ? labels[state] || state.replace(/_/g, " ") : "읽기 전용";
}

function labelForPattern(pattern: string | null | undefined) {
  return pattern ? formatPublicChartCondition(pattern) || pattern.replace(/_/g, " ") : "--";
}

function pickForeignAvg(value: unknown) {
  if (value && typeof value === "object" && !Array.isArray(value)) {
    const levels = value as Record<string, number | null | undefined>;
    return levels["20d"] ?? levels["40d"] ?? levels["5d"] ?? levels["60d"] ?? levels["120d"] ?? null;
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
  return "이벤트";
}

function formatEventTimestamp(value: string | null | undefined) {
  if (!value) return "시간 정보 없음";
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return value;
  return parsed.toLocaleString("ko-KR");
}

function looksBrokenText(value: string | null | undefined) {
  const text = String(value || "").trim();
  if (!text) return false;
  return text.includes("�") || (text.length >= 4 && text.split("?").length - 1 >= Math.max(2, Math.floor(text.length / 4)));
}

function eventHeadline(item: PublicStockEventItem) {
  if (item.title && !looksBrokenText(item.title)) return item.title;
  if (item.summary && !looksBrokenText(item.summary)) return item.summary;
  return item.event_type || "이벤트";
}

function EventGroupSection({
  title,
  items,
}: {
  title: string;
  items: PublicStockEventItem[];
}) {
  if (!items.length) return null;

  return (
    <section className="stock-detail-event-group">
      <div className="stock-detail-event-group-head">
        <strong>{title}</strong>
        <span>{`${formatInteger(items.length)}건`}</span>
      </div>
      <div className="stock-detail-event-list">
        {items.slice(0, 4).map((item, index) => (
          <article key={`${title}-${item.title || item.summary || item.event_type || index}`} className="stock-detail-event-card">
            <div className="stock-detail-event-card-head">
              <StatusBadge tone={toneForEventDirection(item.direction)}>{labelForEventDirection(item.direction)}</StatusBadge>
              <StatusBadge tone={toneForEventSignalLevel(item.signal_level)}>{labelForEventSignalLevel(item.signal_level)}</StatusBadge>
              <span>{labelForEventSource(item.source)}</span>
              <span>{formatEventTimestamp(item.published_at)}</span>
            </div>
            <strong>{eventHeadline(item)}</strong>
            <p>{item.summary || "분류된 이벤트 요약이 아직 없습니다."}</p>
          </article>
        ))}
      </div>
    </section>
  );
}

export function PublicStockDetailWorkspace({
  code,
  detailData,
  detailError,
  chart,
  activePeriod,
  onPeriodChange,
  availableWindows = [60, 120, 240],
  actions,
}: {
  code: string;
  detailData: Parameters<typeof normalizePublicStockDetail>[0];
  detailError: boolean;
  chart: PublicStockChart | null | undefined;
  activePeriod: number;
  onPeriodChange: (period: number) => void;
  availableWindows?: number[];
  actions?: ReactNode;
}) {
  const detail = normalizePublicStockDetail(detailData);
  const candles = chart?.candles || [];
  const completeCandles = candles.filter((candle) => typeof candle?.close === "number" && Number.isFinite(candle.close));
  const chartDataReady = completeCandles.length >= MIN_RENDERABLE_CANDLES;
  const latestClose = chartDataReady ? completeCandles[completeCandles.length - 1]?.close ?? null : null;
  const publicReasons = (detail?.signal_reasons || []).map(formatPublicSignalReason).filter(Boolean);
  const foreignAvgSource = chart?.foreign_avg_source || null;
  const foreignAvg = foreignAvgSource === "scan_snapshot" ? pickForeignAvg(chart?.foreign_avg) : null;
  const eventPayload = detail?.event_payload || null;
  const eventGroups = [
    { key: "direct", label: "직접 이벤트", items: eventPayload?.direct_events || [] },
    { key: "sector", label: "섹터 이벤트", items: eventPayload?.sector_events || [] },
    { key: "macro", label: "거시 이벤트", items: eventPayload?.macro_events || [] },
  ];
  const hasEventPanel = Boolean(
    detail?.last_event_summary ||
      detail?.top_catalysts?.length ||
      detail?.top_risks?.length ||
      eventGroups.some((group) => group.items.length),
  );

  if (!code) {
    return (
      <div className="page-grid">
        <EmptyState title="선택한 종목이 없습니다" description="종목 검색에서 먼저 종목을 선택해 주세요." />
      </div>
    );
  }

  if (detailError) {
    return (
      <div className="page-grid">
        <EmptyState title="종목 정보를 불러오지 못했습니다" description="공개 상세 자료가 준비된 종목인지 확인해 주세요." />
      </div>
    );
  }

  return (
    <div className="page-grid">
      <Panel title={detail?.name || code} subtitle={detail?.code || code} className="stock-detail-panel" actions={actions}>
        <div className="toolbar stock-detail-toolbar">
          <StatusBadge tone="info">{labelForSignalState(detail?.signal_state)}</StatusBadge>
        </div>
        {!detail ? (
          <EmptyState title="종목 정보를 불러오는 중" description="검색 결과와 가격 요약을 준비하고 있습니다." />
        ) : (
          <>
            <StockDetailMetricsGrid
              items={[
                { key: "total-score", label: "종합 점수", value: formatNumber(detail.total_score, 1), accent: true },
                { key: "rs-score", label: "상대 위치", value: formatNumber(detail.rs_score, 1) },
                { key: "industry", label: "분류", value: formatPublicIndustryLabel(detail.group_key) },
                { key: "pattern", label: "차트 유형", value: labelForPattern(detail.pattern_name) },
                {
                  key: "close",
                  label: chartDataReady ? "최신 종가" : "가격 자료",
                  value: chartDataReady ? formatNumber(latestClose, 0) : "데이터 없음",
                },
              ]}
            />
            <StockPriceChart chart={chart} activePeriod={activePeriod} onPeriodChange={onPeriodChange} availableWindows={availableWindows} />
            <div className="stock-detail-desktop-extra">
              <div className="stock-detail-subrail">
                <span>{`구간 ${labelForSignalState(detail.signal_state)}`}</span>
                <span>{`20일선 거리 ${formatNumber(detail.gap20, 2)}`}</span>
                <span>{`60일선 거리 ${formatNumber(detail.gap60, 2)}`}</span>
                <span>{`외국인 평균가 ${formatNumber(foreignAvg, 0)}`}</span>
                <span>{foreignAvgSource === "scan_snapshot" && foreignAvg != null ? "외국인 평균가 기준 반영" : "외국인 평균가 준비 안됨"}</span>
                <span>{`변동성 ${formatNumber(detail.atr, 2)}`}</span>
                {chartDataReady ? <span>{`가격 자료 ${formatInteger(completeCandles.length)}개`}</span> : <span>상세 차트 준비 안됨</span>}
              </div>
              {hasEventPanel ? (
                <section className="stock-detail-event-panel">
                  <div className="stock-detail-event-head">
                    <div className="cell-stack">
                      <strong>뉴스 / 공시 근거</strong>
                      <p>{detail.last_event_summary || "최근 이벤트 요약이 아직 없습니다."}</p>
                    </div>
                    <div className="stock-detail-event-badges">
                      <StatusBadge tone={toneForEventDirection(detail.event_direction)}>{labelForEventDirection(detail.event_direction)}</StatusBadge>
                      <StatusBadge tone={toneForEventSignalLevel(detail.event_signal_level)}>{labelForEventSignalLevel(detail.event_signal_level)}</StatusBadge>
                      {detail.event_updated_at ? <span className="stock-detail-event-time">{formatEventTimestamp(detail.event_updated_at)}</span> : null}
                      {typeof eventPayload?.total_events === "number" ? <span className="stock-detail-event-time">{`분류 ${formatInteger(eventPayload.total_events)}건`}</span> : null}
                    </div>
                  </div>
                  {detail.top_catalysts?.length || detail.top_risks?.length ? (
                    <div className="stock-detail-event-chip-groups">
                      {detail.top_catalysts?.length ? (
                        <div className="stock-detail-event-chip-group">
                          <strong>상승 촉매</strong>
                          <div className="stock-detail-event-chip-list">
                            {detail.top_catalysts.map((item) => (
                              <span key={`catalyst-${item}`} className="stock-detail-event-chip is-positive">
                                {item}
                              </span>
                            ))}
                          </div>
                        </div>
                      ) : null}
                      {detail.top_risks?.length ? (
                        <div className="stock-detail-event-chip-group">
                          <strong>리스크</strong>
                          <div className="stock-detail-event-chip-list">
                            {detail.top_risks.map((item) => (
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
              <StockDetailReasonList
                title="필터 근거"
                reasons={publicReasons}
                limit={5}
                emptyTitle="아직 표시할 근거가 없습니다"
                emptyDescription="종목 자료가 있으면 필터값에 반영된 근거를 보여줍니다."
              />
            </div>
          </>
        )}
      </Panel>
    </div>
  );
}
