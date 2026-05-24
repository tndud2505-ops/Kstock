import { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useParams } from "react-router-dom";
import { fetchStockChart, fetchStockDetail, fetchStockEvents } from "../api/stockApi";
import { addWatchlistItem, fetchWatchlist, removeWatchlistItem } from "../api/scanApi";
import { EmptyState } from "../components/common/EmptyState";
import { MetricCard } from "../components/common/MetricCard";
import { Panel } from "../components/common/Panel";
import { StatusBadge } from "../components/common/StatusBadge";
import { useSelectedStockStore } from "../stores/selectedStockStore";

const signalTone: Record<string, "positive" | "warning" | "danger" | "muted" | "info"> = {
  BULLISH_CANDIDATE: "positive",
  BEARISH_WATCH: "warning",
  BREAKDOWN: "danger",
  NEUTRAL: "muted",
};

const signalLabel: Record<string, string> = {
  BULLISH_CANDIDATE: "상승 후보",
  BEARISH_WATCH: "하락 주의",
  BREAKDOWN: "지지 이탈",
  NEUTRAL: "관망",
};

const setupLabel: Record<string, string> = {
  breakout: "돌파",
  pullback: "눌림",
  rebound: "초기 반전",
  breakdown_follow: "이탈 추세",
  none: "관망",
};

const maStateLabel: Record<string, string> = {
  BULLISH: "정배열",
  MIXED: "혼합",
  INSUFFICIENT: "데이터 부족",
  ERROR: "계산 오류",
};

const executionLabel: Record<string, string> = {
  now: "검토 가능",
  wait: "대기",
  chase_forbidden: "추격 금지",
};

function formatNumber(value: number | null | undefined, digits = 1) {
  if (value === null || value === undefined || Number.isNaN(value)) return "--";
  return new Intl.NumberFormat("ko-KR", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  }).format(value);
}

function formatInteger(value: number | null | undefined) {
  return formatNumber(value, 0);
}

function formatDateTime(value: string | null | undefined) {
  if (!value) return "--";
  return new Date(value).toLocaleString("ko-KR");
}

function formatChartDate(value: string | null | undefined) {
  if (!value) return "--";
  const digits = value.replace(/\D/g, "");
  if (digits.length === 8) {
    return `${digits.slice(4, 6)}.${digits.slice(6, 8)}`;
  }
  return value;
}

function formatCompactVolume(value: number | null | undefined) {
  if (value === null || value === undefined || Number.isNaN(value)) return "--";
  return new Intl.NumberFormat("ko-KR", { notation: "compact", maximumFractionDigits: 1 }).format(value);
}

const defaultChartToggles = {
  volume: true,
  ma5: false,
  ma20: true,
  ma60: true,
  ma120: false,
  box: true,
  tradePlan: true,
} as const;

export function StockDetailPage() {
  const chartFetchPeriod = 240;
  const defaultChartWindow = 120;
  const { code = "" } = useParams();
  const queryClient = useQueryClient();
  const { setSelectedStock } = useSelectedStockStore();
  const userId = "default";
  const [chartWindow, setChartWindow] = useState(defaultChartWindow);
  const [chartToggles, setChartToggles] = useState(defaultChartToggles);

  const detailQuery = useQuery({
    queryKey: ["stock", "detail", code],
    queryFn: () => fetchStockDetail(code),
    enabled: Boolean(code),
  });
  const chartQuery = useQuery({
    queryKey: ["stock", "chart", code],
    queryFn: () => fetchStockChart(code, chartFetchPeriod),
    enabled: Boolean(code),
  });
  const eventsQuery = useQuery({
    queryKey: ["stock", "events", code],
    queryFn: () => fetchStockEvents(code),
    enabled: Boolean(code),
  });
  const watchlistQuery = useQuery({
    queryKey: ["scan", "watchlist", userId],
    queryFn: () => fetchWatchlist(userId),
  });

  const detail = detailQuery.data;
  const chart = chartQuery.data;
  const events = eventsQuery.data;
  const watchlistCodes = useMemo(
    () => new Set((watchlistQuery.data?.items ?? []).map((item) => item.code)),
    [watchlistQuery.data],
  );
  const inWatchlist = code ? watchlistCodes.has(code) : false;

  const chartView = useMemo(() => {
    const candles = chart?.candles ?? [];
    if (!candles.length) return null;

    const visibleCount = Math.max(20, Math.min(chartWindow, candles.length));
    const visibleCandles = candles.slice(-visibleCount);
    const width = 1400;
    const height = 280;
    const padding = { top: 16, right: 18, bottom: 28, left: 18 };
    const volumeHeight = chartToggles.volume ? 44 : 0;
    const volumeGap = chartToggles.volume ? 8 : 0;
    const priceHeight = height - padding.top - padding.bottom - volumeHeight - volumeGap;
    const plotWidth = width - padding.left - padding.right;
    const candleStep = plotWidth / Math.max(visibleCandles.length, 1);
    const candleBodyWidth = Math.max(5, Math.min(11, candleStep * 0.52));

    const highs = visibleCandles.map((item) => item.high);
    const lows = visibleCandles.map((item) => item.low);
    const tradePlanLevels = [
      detail?.trade_plan?.entry_min,
      detail?.trade_plan?.entry_max,
      detail?.trade_plan?.stop_loss,
      detail?.trade_plan?.target_1,
      detail?.trade_plan?.target_2,
      chart?.box_upper,
      chart?.box_lower,
    ].filter((value): value is number => typeof value === "number" && Number.isFinite(value));
    const domainMax = Math.max(...highs, ...tradePlanLevels);
    const domainMin = Math.min(...lows, ...tradePlanLevels);
    const domainPadding = Math.max(domainMax - domainMin, 1) * 0.04;
    const maxPrice = domainMax + domainPadding;
    const minPrice = Math.max(0, domainMin - domainPadding);
    const priceRange = Math.max(maxPrice - minPrice, 1);
    const maxVolume = Math.max(...visibleCandles.map((item) => item.volume || 0), 1);
    const volumeTop = padding.top + priceHeight + volumeGap;
    const volumeBottom = volumeTop + volumeHeight;
    const midPrice = maxPrice - priceRange / 2;
    const midVolume = maxVolume / 2;

    const priceY = (value: number) => padding.top + ((maxPrice - value) / priceRange) * priceHeight;
    const volumeY = (value: number) => volumeBottom - ((value || 0) / maxVolume) * volumeHeight;

    const plotted = visibleCandles.map((item, index) => {
      const x = padding.left + candleStep * index + candleStep / 2;
      return {
        ...item,
        x,
        openY: priceY(item.open),
        highY: priceY(item.high),
        lowY: priceY(item.low),
        closeY: priceY(item.close),
        ma5Y: item.ma5 != null ? priceY(item.ma5) : null,
        ma20Y: item.ma20 != null ? priceY(item.ma20) : null,
        ma60Y: item.ma60 != null ? priceY(item.ma60) : null,
        ma120Y: item.ma120 != null ? priceY(item.ma120) : null,
        volumeY: volumeY(item.volume),
      };
    });

    const linePath = (key: "ma5Y" | "ma20Y" | "ma60Y" | "ma120Y") => {
      let started = false;
      return plotted
        .map((item) => {
          const y = item[key];
          if (y == null) return "";
          const command = started ? "L" : "M";
          started = true;
          return `${command} ${item.x.toFixed(2)} ${y.toFixed(2)}`;
        })
        .filter(Boolean)
        .join(" ");
    };

    return {
      width,
      height,
      candleBodyWidth,
      plotted,
      maxPrice,
      minPrice,
      midPrice,
      maxVolume,
      midVolume,
      boxUpperY: chart?.box_upper != null ? priceY(chart.box_upper) : null,
      boxLowerY: chart?.box_lower != null ? priceY(chart.box_lower) : null,
      volumeTop,
      volumeBottom,
      linePath,
      visibleCount,
      priceY,
    };
  }, [
    chart,
    chartWindow,
    chartToggles.volume,
    detail?.trade_plan?.entry_min,
    detail?.trade_plan?.entry_max,
    detail?.trade_plan?.stop_loss,
    detail?.trade_plan?.target_1,
    detail?.trade_plan?.target_2,
  ]);

  useEffect(() => {
    if (detail?.code) {
      setSelectedStock({ code: detail.code, name: detail.name, source: "deep-link" });
    }
  }, [detail?.code, detail?.name, setSelectedStock]);

  useEffect(() => {
    const candleCount = chart?.candles?.length ?? defaultChartWindow;
    setChartWindow(Math.min(defaultChartWindow, candleCount || defaultChartWindow));
  }, [chart?.candles?.length]);

  const watchlistMutation = useMutation({
    mutationFn: async () => {
      if (!detail?.code) return;
      if (inWatchlist) {
        await removeWatchlistItem(userId, detail.code);
      } else {
        await addWatchlistItem(userId, detail.code, detail.name || detail.code);
      }
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["scan", "watchlist", userId] });
    },
  });

  if (!code) {
    return (
      <EmptyState
        title="종목 코드가 없습니다"
        description="스캔 결과나 관심종목에서 종목을 다시 선택해 주세요."
      />
    );
  }

  if (detailQuery.isError) {
    return (
      <EmptyState
        title="종목 상세를 불러오지 못했습니다"
        description="종목 상세 정보를 받지 못했습니다. 서버 상태를 확인하세요."
      />
    );
  }

  if (!detail) {
    return (
      <EmptyState
        title="종목 상세를 불러오는 중입니다"
        description="상세 정보를 기다리고 있습니다."
      />
    );
  }

  const lastCandle = chart?.candles?.length ? chart.candles[chart.candles.length - 1] : undefined;
  const chartFirstTick = chartView?.plotted[0];
  const chartMidTick = chartView?.plotted[Math.floor(((chartView?.plotted.length ?? 1) - 1) / 2)];
  const chartLastTick = chartView ? chartView.plotted[chartView.plotted.length - 1] : undefined;
  const maxChartWindow = chart?.candles?.length ?? defaultChartWindow;
  const wholeWindowSelected = chartWindow >= maxChartWindow;
  const extraIndicatorsEnabled = Number(chartToggles.ma5) + Number(chartToggles.ma120);
  const currentPriceY = chartView && lastCandle ? chartView.priceY(lastCandle.close) : null;
  const tradePlanLines = chartView
    ? {
        entryMinY: detail.trade_plan?.entry_min != null ? chartView.priceY(detail.trade_plan.entry_min) : null,
        entryMaxY: detail.trade_plan?.entry_max != null ? chartView.priceY(detail.trade_plan.entry_max) : null,
        stopLossY: detail.trade_plan?.stop_loss != null ? chartView.priceY(detail.trade_plan.stop_loss) : null,
        target1Y: detail.trade_plan?.target_1 != null ? chartView.priceY(detail.trade_plan.target_1) : null,
        target2Y: detail.trade_plan?.target_2 != null ? chartView.priceY(detail.trade_plan.target_2) : null,
      }
    : null;

  const tradePlanSummary = detail.trade_plan
    ? [
        `진입 ${formatInteger(detail.trade_plan.entry_min)} ~ ${formatInteger(detail.trade_plan.entry_max)}`,
        `손절 ${formatInteger(detail.trade_plan.stop_loss)}`,
        `목표 ${formatInteger(detail.trade_plan.target_1)} / ${formatInteger(detail.trade_plan.target_2)}`,
      ].join(" / ")
    : "--";

  const rewardRiskSummary = detail.trade_plan
    ? `R:R ${formatNumber(detail.trade_plan.risk_reward_1, 2)} / ${formatNumber(detail.trade_plan.risk_reward_2, 2)}`
    : "--";

  const boxWidthSummary =
    detail.box_width_pct != null ? `${formatNumber(detail.box_width_pct, 2)}%` : "--";

  const latestVolumeRatio =
    detail.vol_ratio != null ? `${formatNumber(detail.vol_ratio, 2)}배` : "--";

  const toggleIndicator = (key: keyof typeof chartToggles) => {
    setChartToggles((prev) => ({ ...prev, [key]: !prev[key] }));
  };

  const restoreDefaultIndicators = () => {
    setChartToggles({ ...defaultChartToggles });
  };

  const toggleLabel = (active: boolean, label: string) => `${active ? "✓ " : ""}${label}`;

  return (
    <div className="detail-grid">
      <Panel
        title={`${detail.name || detail.code} 상세`}
        eyebrow={detail.code}
        className="page-main page-main-wide detail-summary-panel"
        actions={
          <div className="inline-actions">
            <Link to="/scan" className="soft-button">
              스캔으로
            </Link>
            <button
              type="button"
              className={`star-button${inWatchlist ? " is-active" : ""}`}
              onClick={() => watchlistMutation.mutate()}
              disabled={watchlistMutation.isPending}
            >
              ★
            </button>
          </div>
        }
      >
        <div className="summary-grid">
          <MetricCard
            label="신호"
            value={
              <StatusBadge tone={signalTone[detail.signal_state] || "muted"}>
                {signalLabel[detail.signal_state] || detail.signal_state}
              </StatusBadge>
            }
            hint={detail.pattern_name || "패턴 없음"}
            accent
          />
          <MetricCard
            label="총점"
            value={formatNumber(detail.total_score, 1)}
            hint={`RS ${formatNumber(detail.rs_score, 1)} / 품질 ${formatNumber(detail.quality_score, 1)}`}
          />
          <MetricCard
            label="추세"
            value={maStateLabel[detail.ma_status || ""] || detail.ma_status || "--"}
            hint={`20일선 ${formatNumber(detail.gap20, 2)} / 60일선 ${formatNumber(detail.gap60, 2)}`}
          />
          <MetricCard
            label="거래량"
            value={latestVolumeRatio}
            hint={`ATR ${formatNumber(detail.atr, 2)} / 박스폭 ${boxWidthSummary}`}
          />
        </div>
      </Panel>

      <Panel title="차트" eyebrow={`최근 ${chartView?.visibleCount ?? chartWindow}봉`} className="page-main page-main-wide detail-chart-panel detail-chart-workspace">
        {chartQuery.isError ? (
          <EmptyState
            title="차트 데이터를 불러오지 못했습니다"
            description="차트 응답을 받지 못했습니다. 서버 상태를 확인하세요."
          />
        ) : chart && chartView ? (
          <div className="stack-list chart-workspace-stack">
            <div className="chart-toolbar-shell">
              <div className="chart-control-strip">
                <div className="chart-control-group">
                  <span className="chart-control-label">보기 범위</span>
                  <div className="chart-control-row">
                    <div className="chart-panel-actions chart-panel-actions-left">
                      <button
                        type="button"
                        className={`soft-button soft-button-inline${chartWindow === 20 ? " is-selected" : ""}`}
                        onClick={() => setChartWindow(20)}
                      >
                        20봉
                      </button>
                      <button
                        type="button"
                        className={`soft-button soft-button-inline${chartWindow === Math.min(60, maxChartWindow) ? " is-selected" : ""}`}
                        onClick={() => setChartWindow(Math.min(60, maxChartWindow))}
                      >
                        60봉
                      </button>
                      <button
                        type="button"
                        className={`soft-button soft-button-inline${chartWindow === Math.min(120, maxChartWindow) ? " is-selected" : ""}`}
                        onClick={() => setChartWindow(Math.min(120, maxChartWindow))}
                      >
                        120봉
                      </button>
                      <button
                        type="button"
                        className={`soft-button soft-button-inline${wholeWindowSelected ? " is-selected" : ""}`}
                        onClick={() => setChartWindow(maxChartWindow)}
                      >
                        전체
                      </button>
                    </div>
                    <div className="chart-panel-actions chart-panel-actions-secondary">
                      <button
                        type="button"
                        className="soft-button soft-button-inline"
                        onClick={() => setChartWindow((prev) => Math.max(20, prev - 10))}
                        disabled={chartWindow <= 20}
                      >
                        범위 줄이기
                      </button>
                      <button
                        type="button"
                        className="soft-button soft-button-inline"
                        onClick={() => setChartWindow((prev) => Math.min(maxChartWindow, prev + 10))}
                        disabled={wholeWindowSelected}
                      >
                        범위 늘리기
                      </button>
                    </div>
                  </div>
                </div>

                <div className="chart-control-group">
                  <span className="chart-control-label">지표 표시</span>
                  <div className="chart-toggle-row" aria-label="차트 지표 토글">
                    <button
                      type="button"
                      className={`soft-button soft-button-inline${chartToggles.volume ? " is-selected" : ""}`}
                      onClick={() => toggleIndicator("volume")}
                    >
                      {toggleLabel(chartToggles.volume, "거래량")}
                    </button>
                    <button
                      type="button"
                      className={`soft-button soft-button-inline${chartToggles.ma20 ? " is-selected" : ""}`}
                      onClick={() => toggleIndicator("ma20")}
                    >
                      {toggleLabel(chartToggles.ma20, "20일선")}
                    </button>
                    <button
                      type="button"
                      className={`soft-button soft-button-inline${chartToggles.ma60 ? " is-selected" : ""}`}
                      onClick={() => toggleIndicator("ma60")}
                    >
                      {toggleLabel(chartToggles.ma60, "60일선")}
                    </button>
                    <button
                      type="button"
                      className={`soft-button soft-button-inline${chartToggles.box ? " is-selected" : ""}`}
                      onClick={() => toggleIndicator("box")}
                    >
                      {toggleLabel(chartToggles.box, "박스 구간")}
                    </button>
                    <button
                      type="button"
                      className={`soft-button soft-button-inline${chartToggles.tradePlan ? " is-selected" : ""}`}
                      onClick={() => toggleIndicator("tradePlan")}
                    >
                      {toggleLabel(chartToggles.tradePlan, "매매 계획선")}
                    </button>
                  </div>
                  <details className="chart-extra-toggle">
                    <summary>{`추가 지표${extraIndicatorsEnabled ? ` (${extraIndicatorsEnabled}개 표시)` : ""}`}</summary>
                    <div className="chart-toggle-row chart-toggle-row-secondary">
                      <button
                        type="button"
                        className={`soft-button soft-button-inline${chartToggles.ma5 ? " is-selected" : ""}`}
                        onClick={() => toggleIndicator("ma5")}
                      >
                        {toggleLabel(chartToggles.ma5, "5일선")}
                      </button>
                      <button
                        type="button"
                        className={`soft-button soft-button-inline${chartToggles.ma120 ? " is-selected" : ""}`}
                        onClick={() => toggleIndicator("ma120")}
                      >
                        {toggleLabel(chartToggles.ma120, "120일선")}
                      </button>
                    </div>
                  </details>
                  <div className="chart-toggle-row chart-toggle-row-secondary">
                    <button type="button" className="soft-button soft-button-inline" onClick={restoreDefaultIndicators}>
                      기본값 복원
                    </button>
                  </div>
                </div>
              </div>
            </div>

            <div className="detail-note detail-chart-stats">
              <strong>매매 계획</strong>
              <div className="chart-plan-grid">
                <div className="chart-plan-row">
                  <span>진입·손절·목표</span>
                  <strong>{tradePlanSummary}</strong>
                </div>
                <div className="chart-plan-row">
                  <span>박스·R:R·거래량</span>
                  <strong>박스 {formatInteger(chart.box_lower)} ~ {formatInteger(chart.box_upper)} / {rewardRiskSummary} / {latestVolumeRatio}</strong>
                </div>
                <div className="chart-plan-row">
                  <span>마지막 봉</span>
                  <strong>{lastCandle ? `${formatChartDate(lastCandle.date)} / 종가 ${formatInteger(lastCandle.close)} / 거래량 ${formatInteger(lastCandle.volume)}` : "--"}</strong>
                </div>
              </div>
            </div>

            <div className="chart-stage rich-chart is-price-focused">
              <svg viewBox={`0 0 ${chartView.width} ${chartView.height}`} role="img" aria-label={`${detail.name || detail.code} price chart`}>
                <line className="chart-guide" x1="0" y1="18" x2={chartView.width} y2="18" />
                <line
                  className="chart-guide"
                  x1="0"
                  y1={(18 + (chartView.volumeTop - 14)) / 2}
                  x2={chartView.width}
                  y2={(18 + (chartView.volumeTop - 14)) / 2}
                />
                <line className="chart-guide" x1="0" y1={chartView.volumeTop - 14} x2={chartView.width} y2={chartView.volumeTop - 14} />
                {chartToggles.volume ? <line className="volume-separator" x1="0" y1={chartView.volumeTop - 8} x2={chartView.width} y2={chartView.volumeTop - 8} /> : null}
                {chartToggles.box && chartView.boxUpperY != null ? <line className="chart-box-upper" x1="0" y1={chartView.boxUpperY} x2={chartView.width} y2={chartView.boxUpperY} /> : null}
                {chartToggles.box && chartView.boxLowerY != null ? <line className="chart-box-lower" x1="0" y1={chartView.boxLowerY} x2={chartView.width} y2={chartView.boxLowerY} /> : null}
                {currentPriceY != null ? <line className="chart-current-line" x1="0" y1={currentPriceY} x2={chartView.width} y2={currentPriceY} /> : null}
                {chartToggles.tradePlan && tradePlanLines?.entryMinY != null && tradePlanLines?.entryMaxY != null ? (
                  <rect
                    className="chart-plan-band"
                    x="0"
                    y={Math.min(tradePlanLines.entryMinY, tradePlanLines.entryMaxY)}
                    width={chartView.width}
                    height={Math.abs(tradePlanLines.entryMaxY - tradePlanLines.entryMinY)}
                  />
                ) : null}
                {chartToggles.tradePlan && tradePlanLines?.entryMinY != null ? <line className="chart-plan-entry" x1="0" y1={tradePlanLines.entryMinY} x2={chartView.width} y2={tradePlanLines.entryMinY} /> : null}
                {chartToggles.tradePlan && tradePlanLines?.entryMaxY != null ? <line className="chart-plan-entry" x1="0" y1={tradePlanLines.entryMaxY} x2={chartView.width} y2={tradePlanLines.entryMaxY} /> : null}
                {chartToggles.tradePlan && tradePlanLines?.stopLossY != null ? <line className="chart-plan-stop" x1="0" y1={tradePlanLines.stopLossY} x2={chartView.width} y2={tradePlanLines.stopLossY} /> : null}
                {chartToggles.tradePlan && tradePlanLines?.target1Y != null ? <line className="chart-plan-target" x1="0" y1={tradePlanLines.target1Y} x2={chartView.width} y2={tradePlanLines.target1Y} /> : null}
                {chartToggles.tradePlan && tradePlanLines?.target2Y != null ? <line className="chart-plan-target" x1="0" y1={tradePlanLines.target2Y} x2={chartView.width} y2={tradePlanLines.target2Y} /> : null}
                {chartView.plotted.map((candle) => {
                  const rising = candle.close >= candle.open;
                  const bodyTop = Math.min(candle.openY, candle.closeY);
                  const bodyHeight = Math.max(Math.abs(candle.closeY - candle.openY), 1.5);
                  return (
                    <g key={candle.date}>
                      <line
                        className={`candle-wick ${rising ? "candle-up" : "candle-down"}`}
                        x1={candle.x}
                        y1={candle.highY}
                        x2={candle.x}
                        y2={candle.lowY}
                      />
                      <rect
                        className={`candle-body ${rising ? "candle-up" : "candle-down"}`}
                        x={candle.x - chartView.candleBodyWidth / 2}
                        y={bodyTop}
                        width={chartView.candleBodyWidth}
                        height={bodyHeight}
                        rx="2"
                      />
                      {chartToggles.volume ? (
                        <rect
                          className={`volume-bar ${rising ? "volume-up" : "volume-down"}`}
                          x={candle.x - chartView.candleBodyWidth / 2}
                          y={candle.volumeY}
                          width={chartView.candleBodyWidth}
                          height={chartView.volumeBottom - candle.volumeY}
                          rx="1.5"
                        />
                      ) : null}
                    </g>
                  );
                })}
                {chartToggles.ma5 && chartView.linePath("ma5Y") ? <path className="ma-line ma5" d={chartView.linePath("ma5Y")} /> : null}
                {chartToggles.ma20 && chartView.linePath("ma20Y") ? <path className="ma-line ma20" d={chartView.linePath("ma20Y")} /> : null}
                {chartToggles.ma60 && chartView.linePath("ma60Y") ? <path className="ma-line ma60" d={chartView.linePath("ma60Y")} /> : null}
                {chartToggles.ma120 && chartView.linePath("ma120Y") ? <path className="ma-line ma120" d={chartView.linePath("ma120Y")} /> : null}
                <text className="chart-axis-label" x="8" y="18">
                  {formatInteger(chartView.maxPrice)}
                </text>
                <text className="chart-axis-label" x="8" y={(18 + (chartView.volumeTop - 14)) / 2}>
                  {formatInteger(chartView.midPrice)}
                </text>
                <text className="chart-axis-label" x="8" y={chartView.volumeTop - 14}>
                  {formatInteger(chartView.minPrice)}
                </text>
                {chartToggles.volume ? (
                  <text className="chart-axis-label" x="8" y={chartView.volumeTop + 16}>
                    거래량 {formatCompactVolume(chartView.maxVolume)}
                  </text>
                ) : null}
                {chartToggles.volume ? (
                  <text className="chart-axis-label" x="8" y={(chartView.volumeTop + chartView.volumeBottom) / 2 + 4}>
                    50% {formatCompactVolume(chartView.midVolume)}
                  </text>
                ) : null}
                {chartToggles.volume ? (
                  <text className="chart-axis-label" x="8" y={chartView.volumeBottom - 4}>
                    0
                  </text>
                ) : null}
                <text className="chart-axis-label" x={chartFirstTick?.x ?? 0} y={chartView.height - 10} textAnchor="start">
                  {formatChartDate(chartFirstTick?.date)}
                </text>
                <text
                  className="chart-axis-label"
                  x={chartMidTick?.x ?? chartView.width / 2}
                  y={chartView.height - 10}
                  textAnchor="middle"
                >
                  {formatChartDate(chartMidTick?.date)}
                </text>
                <text
                  className="chart-axis-label"
                  x={chartLastTick?.x ?? chartView.width - 8}
                  y={chartView.height - 10}
                  textAnchor="end"
                >
                  {formatChartDate(chartLastTick?.date)}
                </text>
                {currentPriceY != null ? (
                  <text className="chart-overlay-label current" x={chartView.width - 10} y={currentPriceY - 6} textAnchor="end">
                    현재가 {formatInteger(lastCandle?.close)}
                  </text>
                ) : null}
                {chartToggles.tradePlan && tradePlanLines?.entryMaxY != null ? (
                  <text className="chart-overlay-label entry" x={chartView.width - 10} y={tradePlanLines.entryMaxY - 6} textAnchor="end">
                    진입
                  </text>
                ) : null}
                {chartToggles.tradePlan && tradePlanLines?.stopLossY != null ? (
                  <text className="chart-overlay-label stop" x={chartView.width - 10} y={tradePlanLines.stopLossY - 6} textAnchor="end">
                    손절
                  </text>
                ) : null}
                {chartToggles.tradePlan && tradePlanLines?.target1Y != null ? (
                  <text className="chart-overlay-label target" x={chartView.width - 10} y={tradePlanLines.target1Y - 6} textAnchor="end">
                    1차 목표
                  </text>
                ) : null}
                {chartToggles.tradePlan && tradePlanLines?.target2Y != null ? (
                  <text className="chart-overlay-label target" x={chartView.width - 10} y={tradePlanLines.target2Y - 6} textAnchor="end">
                    2차 목표
                  </text>
                ) : null}
              </svg>
            </div>

            <details className="detail-disclosure">
              <summary>설명 · 경고 · 최근 5봉 보기</summary>
              <div className="chart-history-list">
                <div className="mini-line chart-history-row">
                  <strong>실행 판단</strong>
                  <span>{detail.trade_plan?.execution_reason || detail.action_hint || detail.reason || "--"}</span>
                </div>
                {detail.trade_plan?.warning_text ? (
                  <div className="mini-line chart-history-row chart-plan-warning-row">
                    <strong>주의</strong>
                    <span>{detail.trade_plan.warning_text}</span>
                  </div>
                ) : null}
              </div>
              <div className="chart-history-list" aria-label="최근 5봉 요약">
                {(chart.candles || [])
                  .slice(-5)
                  .reverse()
                  .map((candle) => (
                    <div key={candle.date} className="mini-line chart-history-row">
                      <strong>{formatChartDate(candle.date)}</strong>
                      <span>종가 {formatInteger(candle.close)} / 거래량 {formatInteger(candle.volume)}</span>
                    </div>
                  ))}
              </div>
            </details>
          </div>
        ) : chart ? (
          <EmptyState
            title="표시할 차트 봉이 없습니다"
            description="차트 데이터는 받았지만 화면에 표시할 캔들이 비어 있습니다."
          />
        ) : (
          <EmptyState
            title="차트 데이터를 불러오는 중입니다"
            description="차트 정보를 기다리고 있습니다."
          />
        )}
      </Panel>

      <Panel title="이벤트 · 리스크" eyebrow="뉴스와 촉매" className="page-main page-main-wide detail-events-panel">
        {eventsQuery.isError ? (
          <EmptyState
            title="이벤트 데이터를 불러오지 못했습니다"
            description="이벤트 응답을 받지 못했습니다. 서버 상태를 확인하세요."
          />
        ) : events ? (
          <div className="summary-grid">
            <MetricCard
              label="총 이벤트"
              value={events.total_events}
              hint={`업데이트 ${formatDateTime(events.last_updated_at)}`}
            />
            <MetricCard label="상위 리스크" value={events.top_risks[0] || "없음"} />
            <MetricCard label="상위 촉매" value={events.top_catalysts[0] || "없음"} />
            <MetricCard label="최근 요약" value={events.last_event_summary || "없음"} />
          </div>
        ) : (
          <EmptyState
            title="이벤트 데이터를 불러오는 중입니다"
            description="이벤트 정보를 기다리고 있습니다."
          />
        )}
      </Panel>
    </div>
  );
}
