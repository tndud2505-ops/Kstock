import { useEffect, useMemo, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useParams } from "react-router-dom";
import { fetchStockChart, fetchStockDetail } from "../../api/stockApi";
import { addWatchlistItem, fetchWatchlist, removeWatchlistItem } from "../../api/scanApi";
import { normalizePublicStockDetail } from "@shared/adapters/publicReadModels";
import { StockDetailMetricsGrid } from "@shared/components/StockDetailMetricsGrid";
import { StockDetailReasonList } from "@shared/components/StockDetailReasonList";
import { EmptyState } from "../../components/common/EmptyState";
import { Panel } from "../../components/common/Panel";
import { StatusBadge } from "../../components/common/StatusBadge";
import { useSelectedStockStore } from "../../stores/selectedStockStore";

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

function entryZoneLabelForSetup(value: string | null | undefined) {
  switch (value) {
    case "pullback":
      return "눌림 진입대";
    case "rebound":
      return "반등 확인대";
    default:
      return "진입";
  }
}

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

function foreignAvgLevelLabel(value?: string | null) {
  switch (value) {
    case "5d":
      return "5일";
    case "20d":
      return "20일";
    case "40d":
      return "40일";
    case "60d":
      return "60일";
    case "120d":
      return "120일";
    default:
      return value || "--";
  }
}

const defaultChartToggles = {
  volume: true,
  ma5: true,
  ma20: true,
  ma60: true,
  ma120: true,
  foreignAvg: true,
  boxUpper: true,
  boxLower: true,
  tradePlan: true,
} as const;

type ChartToggleKey = keyof typeof defaultChartToggles;

export function StockDetailPage() {
  const chartFetchPeriod = 240;
  const defaultChartWindow = 120;
  const localChartMaxWindow = 120;
  const { code = "" } = useParams();
  const queryClient = useQueryClient();
  const { setSelectedStock } = useSelectedStockStore();
  const userId = "default";
  const [chartWindow, setChartWindow] = useState(defaultChartWindow);
  const [chartStartIndex, setChartStartIndex] = useState(0);
  const [chartToggles, setChartToggles] = useState(defaultChartToggles);
  const chartContainerRef = useRef<HTMLDivElement | null>(null);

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
  const watchlistQuery = useQuery({
    queryKey: ["scan", "watchlist", userId],
    queryFn: () => fetchWatchlist(userId),
  });

  const detail = detailQuery.data;
  const chart = chartQuery.data;
  const candleCount = chart?.candles?.length ?? 0;
  const resolvedChartWindow = Math.max(20, Math.min(chartWindow, candleCount || defaultChartWindow, localChartMaxWindow));
  const maxChartStartIndex = Math.max(0, candleCount - resolvedChartWindow);
  const watchlistCodes = useMemo(
    () => new Set((watchlistQuery.data?.items ?? []).map((item) => item.code)),
    [watchlistQuery.data],
  );
  const inWatchlist = code ? watchlistCodes.has(code) : false;

  const chartView = useMemo(() => {
    const candles = chart?.candles ?? [];
    if (!candles.length) return null;

    const visibleCount = resolvedChartWindow;
    const safeStartIndex = Math.min(chartStartIndex, Math.max(0, candles.length - visibleCount));
    const visibleCandles = candles.slice(safeStartIndex, safeStartIndex + visibleCount);
    const width = Math.max(900, 72 + visibleCount * 12);
    const height = 336;
    const padding = { top: 18, right: 92, bottom: 30, left: 22 };
    const volumeHeight = chartToggles.volume ? 38 : 0;
    const volumeGap = chartToggles.volume ? 8 : 0;
    const priceHeight = height - padding.top - padding.bottom - volumeHeight - volumeGap;
    const plotWidth = width - padding.left - padding.right;
    const candleStep = plotWidth / Math.max(visibleCandles.length, 1);
    const candleBodyWidth = Math.max(5, Math.min(11, candleStep * 0.52));

    const highs = visibleCandles.map((item) => item.high);
    const lows = visibleCandles.map((item) => item.low);
    const foreignAvgLevels =
      chart?.foreign_avg_source === "scan_snapshot"
        ? Object.values(chart?.foreign_avg ?? {}).filter(
            (value): value is number => typeof value === "number" && Number.isFinite(value),
          )
        : [];
    const decisionLevels = [
      detail?.trade_plan?.entry_min,
      detail?.trade_plan?.entry_max,
      detail?.trade_plan?.stop_loss,
      chart?.box_upper,
      chart?.box_lower,
      ...foreignAvgLevels,
    ].filter((value): value is number => typeof value === "number" && Number.isFinite(value));
    const baseDomainMax = Math.max(...highs, ...decisionLevels);
    const baseDomainMin = Math.min(...lows, ...decisionLevels);
    const baseRange = Math.max(baseDomainMax - baseDomainMin, 1);
    const nearbyTargetLevels = [
      detail?.trade_plan?.target_1,
      detail?.trade_plan?.target_2,
    ].filter(
      (value): value is number =>
        typeof value === "number" &&
        Number.isFinite(value) &&
        value >= baseDomainMin - baseRange * 0.1 &&
        value <= baseDomainMax + baseRange * 0.18,
    );
    const domainMax = Math.max(baseDomainMax, ...nearbyTargetLevels);
    const domainMin = Math.min(baseDomainMin, ...nearbyTargetLevels);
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
      startIndex: safeStartIndex,
      endIndex: safeStartIndex + visibleCount,
      priceY,
    };
  }, [
    chart,
    chartStartIndex,
    chartToggles.volume,
    detail?.trade_plan?.entry_min,
    detail?.trade_plan?.entry_max,
    detail?.trade_plan?.stop_loss,
    detail?.trade_plan?.target_1,
    detail?.trade_plan?.target_2,
    resolvedChartWindow,
  ]);
  const chartLinePaths = useMemo(
    () => ({
      ma5: chartView?.linePath("ma5Y") ?? "",
      ma20: chartView?.linePath("ma20Y") ?? "",
      ma60: chartView?.linePath("ma60Y") ?? "",
      ma120: chartView?.linePath("ma120Y") ?? "",
    }),
    [chartView],
  );

  useEffect(() => {
    if (detail?.code) {
      setSelectedStock({ code: detail.code, name: detail.name, source: "deep-link" });
    }
  }, [detail?.code, detail?.name, setSelectedStock]);

  useEffect(() => {
    const nextWindow = Math.min(defaultChartWindow, candleCount || defaultChartWindow);
    setChartWindow(nextWindow);
    setChartStartIndex(Math.max(0, candleCount - Math.max(20, nextWindow)));
  }, [chart?.candles?.length]);

  useEffect(() => {
    setChartStartIndex((prev) => Math.min(prev, maxChartStartIndex));
  }, [maxChartStartIndex]);

  useEffect(() => {
    const element = chartContainerRef.current;
    if (!element) return;

    const handleNativeWheel = (event: WheelEvent) => {
      if (!candleCount) return;
      event.preventDefault();
      event.stopPropagation();
      if (Math.abs(event.deltaX) > Math.abs(event.deltaY)) {
        const bars = Math.trunc(event.deltaX / 18);
        if (!bars) return;
        setChartStartIndex((prev) => Math.max(0, Math.min(maxChartStartIndex, prev + bars)));
        return;
      }
      const nextWindow = event.deltaY < 0 ? Math.round(resolvedChartWindow * 0.86) : Math.round(resolvedChartWindow * 1.16);
      const boundedWindow = Math.max(20, Math.min(nextWindow, candleCount || defaultChartWindow, localChartMaxWindow));
      const currentMaxStartIndex = Math.max(0, candleCount - resolvedChartWindow);
      const nextMaxStartIndex = Math.max(0, candleCount - boundedWindow);
      setChartWindow(boundedWindow);
      setChartStartIndex((prev) => (prev >= currentMaxStartIndex ? nextMaxStartIndex : Math.min(prev, nextMaxStartIndex)));
    };

    element.addEventListener("wheel", handleNativeWheel, { passive: false });
    return () => element.removeEventListener("wheel", handleNativeWheel);
  }, [candleCount, maxChartStartIndex, resolvedChartWindow]);

  const updateChartWindow = (nextWindow: number) => {
    const boundedWindow = Math.max(20, Math.min(nextWindow, candleCount || defaultChartWindow, localChartMaxWindow));
    const currentMaxStartIndex = Math.max(0, candleCount - resolvedChartWindow);
    const nextMaxStartIndex = Math.max(0, candleCount - boundedWindow);
    setChartWindow(boundedWindow);
    setChartStartIndex((prev) => (prev >= currentMaxStartIndex ? nextMaxStartIndex : Math.min(prev, nextMaxStartIndex)));
  };

  const shiftChartWindow = (delta: number) => {
    setChartStartIndex((prev) => Math.max(0, Math.min(maxChartStartIndex, prev + delta)));
  };

  const moveChartToLatest = () => {
    setChartStartIndex(maxChartStartIndex);
  };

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
  const maxChartWindow = Math.min(candleCount || defaultChartWindow, localChartMaxWindow);
  const wholeWindowSelected = resolvedChartWindow >= maxChartWindow;
  const currentPriceY = chartView && lastCandle ? chartView.priceY(lastCandle.close) : null;
  const foreignAvgPriority = ["20d", "40d", "5d", "60d", "120d"];
  const foreignAvgCandidates = foreignAvgPriority
    .map((key) => {
      const value = chart?.foreign_avg?.[key];
      return typeof value === "number" && Number.isFinite(value) ? { key, value } : null;
    })
    .filter((item): item is { key: string; value: number } => item !== null);
  const primaryForeignAvg = foreignAvgCandidates[0] ?? null;
  const foreignAvgIsSnapshot = chart?.foreign_avg_source === "scan_snapshot";
  const foreignAvgLabel = primaryForeignAvg ? `외국인 평균가 ${foreignAvgLevelLabel(primaryForeignAvg.key)}` : "외국인 평균가";
  const tradePlanLines = chartView
    ? {
        entryMinY: detail.trade_plan?.entry_min != null ? chartView.priceY(detail.trade_plan.entry_min) : null,
        entryMaxY: detail.trade_plan?.entry_max != null ? chartView.priceY(detail.trade_plan.entry_max) : null,
        stopLossY: detail.trade_plan?.stop_loss != null ? chartView.priceY(detail.trade_plan.stop_loss) : null,
        target1Y: detail.trade_plan?.target_1 != null ? chartView.priceY(detail.trade_plan.target_1) : null,
        target2Y: detail.trade_plan?.target_2 != null ? chartView.priceY(detail.trade_plan.target_2) : null,
      }
    : null;

  const isChartYVisible = (y?: number | null): y is number =>
    chartView != null && y != null && y >= 12 && y <= chartView.volumeTop - 14;
  const chartEntryMinY = tradePlanLines?.entryMinY ?? null;
  const chartEntryMaxY = tradePlanLines?.entryMaxY ?? null;
  const chartStopLossY = tradePlanLines?.stopLossY ?? null;
  const chartTarget1Y = tradePlanLines?.target1Y ?? null;
  const chartTarget2Y = tradePlanLines?.target2Y ?? null;
  const chartForeignAvgY = chartView && primaryForeignAvg ? chartView.priceY(primaryForeignAvg.value) : null;
  const showForeignAvgLine = Boolean(
    chartToggles.foreignAvg && primaryForeignAvg && isChartYVisible(chartForeignAvgY),
  );
  const entryZoneLabel = entryZoneLabelForSetup(detail.trade_plan?.trade_setup);
  const tradePlanControlLabel = entryZoneLabel === "진입" ? "매매 계획선" : entryZoneLabel;
  const tradePlanLineDescription = entryZoneLabel === "진입" ? "진입·손절·목표선" : `${entryZoneLabel}·손절·목표선`;

  const chartOverlayLabels =
    chartView && tradePlanLines
        ? [
          showForeignAvgLine && chartForeignAvgY != null
            ? {
                key: "foreignAvg",
                className: "foreign-avg",
                y: chartForeignAvgY,
                text: foreignAvgLabel,
              }
            : null,
          currentPriceY != null
            ? {
                key: "current",
                className: "current",
                y: currentPriceY,
                text: `현재가 ${formatInteger(lastCandle?.close)}`,
              }
            : null,
          chartToggles.tradePlan && tradePlanLines.entryMaxY != null
            ? { key: "entry", className: "entry", y: tradePlanLines.entryMaxY, text: entryZoneLabel }
            : null,
          chartToggles.tradePlan && tradePlanLines.stopLossY != null
            ? { key: "stop", className: "stop", y: tradePlanLines.stopLossY, text: "손절" }
            : null,
          chartToggles.tradePlan && tradePlanLines.target1Y != null
            ? { key: "target1", className: "target", y: tradePlanLines.target1Y, text: "1차 목표" }
            : null,
          chartToggles.tradePlan && tradePlanLines.target2Y != null
            ? { key: "target2", className: "target", y: tradePlanLines.target2Y, text: "2차 목표" }
            : null,
        ]
          .filter((item): item is { key: string; className: string; y: number; text: string } => Boolean(item) && isChartYVisible(item?.y))
          .sort((left, right) => left.y - right.y)
          .reduce<Array<{ key: string; className: string; y: number; text: string }>>((items, item) => {
            const previous = items[items.length - 1];
            const minY = previous ? previous.y + 16 : 22;
            const maxY = chartView.volumeTop - 18;
            items.push({ ...item, y: Math.min(maxY, Math.max(minY, item.y - 4)) });
            return items;
          }, [])
      : [];

  const tradePlanSummary = detail.trade_plan
    ? [
        `${entryZoneLabel} ${formatInteger(detail.trade_plan.entry_min)} ~ ${formatInteger(detail.trade_plan.entry_max)}`,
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
  const publicStockDetail = normalizePublicStockDetail(detail);

  const activeIndicatorCount = Object.values(chartToggles).filter(Boolean).length;
  const chartLegendItems = [
    {
      key: "candles",
      available: true,
      swatchClassName: "legend-swatch is-candle",
      title: "캔들",
      description: "상승봉과 하락봉",
    },
    {
      key: "current",
      available: currentPriceY != null,
      swatchClassName: "legend-swatch is-current",
      title: "현재가",
      description: "마지막 종가 기준선",
    },
    {
      key: "foreignAvg",
      available: primaryForeignAvg != null,
      swatchClassName: "legend-swatch foreign-avg",
      title: foreignAvgLabel,
      description: foreignAvgIsSnapshot ? "스캔 snapshot 외국인 평균 단가" : "현재는 close 평균 placeholder",
    },
    {
      key: "volume",
      available: true,
      swatchClassName: "legend-swatch is-volume",
      title: "거래량",
      description: "아래 구간 봉 거래량",
    },
    {
      key: "ma20",
      available: Boolean(chartLinePaths.ma20),
      swatchClassName: "legend-swatch ma20",
      title: "20일선",
      description: "중심 추세 확인",
    },
    {
      key: "ma60",
      available: Boolean(chartLinePaths.ma60),
      swatchClassName: "legend-swatch ma60",
      title: "60일선",
      description: "중기 흐름 확인",
    },
    {
      key: "ma5",
      available: Boolean(chartLinePaths.ma5),
      swatchClassName: "legend-swatch ma5",
      title: "5일선",
      description: "단기 반응 확인",
    },
    {
      key: "ma120",
      available: Boolean(chartLinePaths.ma120),
      swatchClassName: "legend-swatch ma120",
      title: "120일선",
      description: "장기 추세 확인",
    },
    {
      key: "boxUpper",
      swatchClassName: "legend-swatch is-box-upper",
      title: "박스 상단",
      description: formatInteger(chart?.box_upper),
      available: chartView?.boxUpperY != null,
    },
    {
      key: "boxLower",
      swatchClassName: "legend-swatch is-box-lower",
      title: "박스 하단",
      description: formatInteger(chart?.box_lower),
      available: chartView?.boxLowerY != null,
    },
    {
      key: "tradePlan",
      available: Boolean(detail.trade_plan),
      swatchClassName: "legend-swatch is-plan-entry",
      title: tradePlanControlLabel,
      description: tradePlanLineDescription,
    },
  ].filter((item) => item.available);

  const toggleIndicator = (key: ChartToggleKey) => {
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
            <Link to="/scanner" className="soft-button">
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
        <div style={{ display: "grid", gap: "1rem" }}>
          <StockDetailMetricsGrid
            items={[
              {
                key: "signal",
                label: "신호",
                value: (
                  <StatusBadge tone={signalTone[publicStockDetail?.signal_state || ""] || "muted"}>
                    {signalLabel[publicStockDetail?.signal_state || ""] || publicStockDetail?.signal_state || "--"}
                  </StatusBadge>
                ),
                hint: publicStockDetail?.pattern_name || "패턴 없음",
                accent: true,
              },
              {
                key: "total-score",
                label: "총점",
                value: formatNumber(publicStockDetail?.total_score, 1),
                hint: `RS ${formatNumber(publicStockDetail?.rs_score, 1)} / 품질 ${formatNumber(publicStockDetail?.quality_score, 1)}`,
              },
              {
                key: "trend",
                label: "추세",
                value: maStateLabel[publicStockDetail?.ma_status || ""] || publicStockDetail?.ma_status || "--",
                hint: `20일선 ${formatNumber(publicStockDetail?.gap20, 2)} / 60일선 ${formatNumber(publicStockDetail?.gap60, 2)}`,
              },
              {
                key: "volume",
                label: "거래량",
                value: latestVolumeRatio,
                hint: `ATR ${formatNumber(publicStockDetail?.atr, 2)} / 박스폭 ${boxWidthSummary}`,
              },
            ]}
          />
          <StockDetailReasonList
            title="근거 요약"
            reasons={publicStockDetail?.signal_reasons}
            limit={5}
            emptyTitle="표시할 근거가 없습니다"
            emptyDescription="이 상단 블록은 public-safe 읽기 전용 근거만 공유합니다."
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
                        className={`soft-button soft-button-inline${resolvedChartWindow === 20 ? " is-selected" : ""}`}
                        onClick={() => updateChartWindow(20)}
                      >
                        20봉
                      </button>
                      <button
                        type="button"
                        className={`soft-button soft-button-inline${resolvedChartWindow === Math.min(60, maxChartWindow) ? " is-selected" : ""}`}
                        onClick={() => updateChartWindow(Math.min(60, maxChartWindow))}
                      >
                        60봉
                      </button>
                      <button
                        type="button"
                        className={`soft-button soft-button-inline${resolvedChartWindow === Math.min(120, maxChartWindow) ? " is-selected" : ""}`}
                        onClick={() => updateChartWindow(Math.min(120, maxChartWindow))}
                      >
                        120봉
                      </button>
                    </div>
                    <div className="chart-panel-actions chart-panel-actions-secondary">
                      <button
                        type="button"
                        className="soft-button soft-button-inline"
                        onClick={() => updateChartWindow(resolvedChartWindow - 10)}
                        disabled={resolvedChartWindow <= 20}
                      >
                        범위 줄이기
                      </button>
                      <button
                        type="button"
                        className="soft-button soft-button-inline"
                        onClick={() => updateChartWindow(resolvedChartWindow + 10)}
                        disabled={wholeWindowSelected}
                      >
                        범위 늘리기
                      </button>
                    </div>
                  </div>
                </div>

                {maxChartStartIndex > 0 ? (
                  <div className="chart-control-group">
                    <span className="chart-control-label">구간 이동</span>
                    <div className="chart-nav-row">
                      <button type="button" className="soft-button soft-button-inline" onClick={() => shiftChartWindow(-20)} disabled={chartStartIndex <= 0}>
                        이전
                      </button>
                      <input
                        type="range"
                        className="chart-range-input"
                        min={0}
                        max={maxChartStartIndex}
                        step={1}
                        value={chartStartIndex}
                        onChange={(event) => setChartStartIndex(Number(event.target.value))}
                        aria-label="구간 이동"
                      />
                      <button
                        type="button"
                        className="soft-button soft-button-inline"
                        onClick={() => shiftChartWindow(20)}
                        disabled={chartStartIndex >= maxChartStartIndex}
                      >
                        다음
                      </button>
                      <button
                        type="button"
                        className="soft-button soft-button-inline"
                        onClick={moveChartToLatest}
                        disabled={chartStartIndex >= maxChartStartIndex}
                      >
                        최신 위치
                      </button>
                    </div>
                    <p className="chart-scroll-meta">
                      {`${formatChartDate(chartFirstTick?.date)} ~ ${formatChartDate(chartLastTick?.date)} · ${chartView.visibleCount}봉`}
                    </p>
                  </div>
                ) : null}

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
                      className={`soft-button soft-button-inline${chartToggles.ma5 ? " is-selected" : ""}`}
                      onClick={() => toggleIndicator("ma5")}
                    >
                      {toggleLabel(chartToggles.ma5, "5일선")}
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
                      className={`soft-button soft-button-inline${chartToggles.ma120 ? " is-selected" : ""}`}
                      onClick={() => toggleIndicator("ma120")}
                    >
                      {toggleLabel(chartToggles.ma120, "120일선")}
                    </button>
                    <button
                      type="button"
                      className={`soft-button soft-button-inline${chartToggles.foreignAvg ? " is-selected" : ""}`}
                      onClick={() => toggleIndicator("foreignAvg")}
                      disabled={!primaryForeignAvg}
                    >
                      {toggleLabel(chartToggles.foreignAvg, foreignAvgLabel)}
                    </button>
                    <button
                      type="button"
                      className={`soft-button soft-button-inline${chartToggles.boxUpper ? " is-selected" : ""}`}
                      onClick={() => toggleIndicator("boxUpper")}
                    >
                      {toggleLabel(chartToggles.boxUpper, "박스 상단")}
                    </button>
                    <button
                      type="button"
                      className={`soft-button soft-button-inline${chartToggles.boxLower ? " is-selected" : ""}`}
                      onClick={() => toggleIndicator("boxLower")}
                    >
                      {toggleLabel(chartToggles.boxLower, "박스 하단")}
                    </button>
                    <button
                      type="button"
                      className={`soft-button soft-button-inline${chartToggles.tradePlan ? " is-selected" : ""}`}
                      onClick={() => toggleIndicator("tradePlan")}
                    >
                      {toggleLabel(chartToggles.tradePlan, tradePlanControlLabel)}
                    </button>
                  </div>
                  <div className="chart-toggle-row chart-toggle-row-secondary">
                    <button type="button" className="soft-button soft-button-inline" onClick={restoreDefaultIndicators}>
                      기본값 복원
                    </button>
                  </div>
                </div>
              </div>
            </div>

            <div className="chart-inline-meta" aria-label="차트 빠른 요약">
              <span className="chart-inline-pill">현재가 {formatInteger(lastCandle?.close)}</span>
              <span className="chart-inline-pill">가시 범위 {chartView.visibleCount}봉</span>
              <span className="chart-inline-pill">활성 지표 {activeIndicatorCount}개</span>
              <span className="chart-inline-pill">R:R {rewardRiskSummary}</span>
            </div>

            <div className="chart-legend" aria-label="차트 범례">
              {chartLegendItems.map((item) => (
                <button
                  key={item.key}
                  type="button"
                  className={`legend-chip legend-chip-button${item.key in chartToggles && chartToggles[item.key as ChartToggleKey] ? " is-active" : ""}`}
                  onClick={() => {
                    if (item.key in chartToggles) {
                      toggleIndicator(item.key as ChartToggleKey);
                    }
                  }}
                  aria-pressed={item.key in chartToggles ? chartToggles[item.key as ChartToggleKey] : undefined}
                >
                  <span className={item.swatchClassName} aria-hidden="true" />
                  <div>
                    <strong>{item.title}</strong>
                    <p>{item.description}</p>
                  </div>
                </button>
              ))}
            </div>

            {chart?.foreign_avg_source === "close_placeholder" ? (
              <p className="chart-source-note">외국인 평균가는 아직 실제 snapshot 값이 없어 close 평균 placeholder로만 보조 표시됩니다.</p>
            ) : null}

            <div ref={chartContainerRef} className="chart-stage rich-chart is-price-focused">
              <svg
                viewBox={`0 0 ${chartView.width} ${chartView.height}`}
                role="img"
                aria-label={`${detail.name || detail.code} price chart`}
                style={{ width: `${chartView.width}px`, minWidth: "100%" }}
              >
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
                {chartToggles.boxUpper && chartView.boxUpperY != null ? <line className="chart-box-upper" x1="0" y1={chartView.boxUpperY} x2={chartView.width} y2={chartView.boxUpperY} /> : null}
                {chartToggles.boxLower && chartView.boxLowerY != null ? <line className="chart-box-lower" x1="0" y1={chartView.boxLowerY} x2={chartView.width} y2={chartView.boxLowerY} /> : null}
                {showForeignAvgLine && chartForeignAvgY != null ? <line className="chart-foreign-avg" x1="0" y1={chartForeignAvgY} x2={chartView.width} y2={chartForeignAvgY} /> : null}
                {currentPriceY != null ? <line className="chart-current-line" x1="0" y1={currentPriceY} x2={chartView.width} y2={currentPriceY} /> : null}
                {chartToggles.tradePlan && isChartYVisible(chartEntryMinY) && isChartYVisible(chartEntryMaxY) ? (
                  <rect
                    className="chart-plan-band"
                    x="0"
                    y={Math.min(chartEntryMinY, chartEntryMaxY)}
                    width={chartView.width}
                    height={Math.abs(chartEntryMaxY - chartEntryMinY)}
                  />
                ) : null}
                {chartToggles.tradePlan && isChartYVisible(chartEntryMinY) ? <line className="chart-plan-entry" x1="0" y1={chartEntryMinY} x2={chartView.width} y2={chartEntryMinY} /> : null}
                {chartToggles.tradePlan && isChartYVisible(chartEntryMaxY) ? <line className="chart-plan-entry" x1="0" y1={chartEntryMaxY} x2={chartView.width} y2={chartEntryMaxY} /> : null}
                {chartToggles.tradePlan && isChartYVisible(chartStopLossY) ? <line className="chart-plan-stop" x1="0" y1={chartStopLossY} x2={chartView.width} y2={chartStopLossY} /> : null}
                {chartToggles.tradePlan && isChartYVisible(chartTarget1Y) ? <line className="chart-plan-target" x1="0" y1={chartTarget1Y} x2={chartView.width} y2={chartTarget1Y} /> : null}
                {chartToggles.tradePlan && isChartYVisible(chartTarget2Y) ? <line className="chart-plan-target" x1="0" y1={chartTarget2Y} x2={chartView.width} y2={chartTarget2Y} /> : null}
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
                {chartToggles.ma5 && chartLinePaths.ma5 ? <path className="ma-line ma5" d={chartLinePaths.ma5} /> : null}
                {chartToggles.ma20 && chartLinePaths.ma20 ? <path className="ma-line ma20" d={chartLinePaths.ma20} /> : null}
                {chartToggles.ma60 && chartLinePaths.ma60 ? <path className="ma-line ma60" d={chartLinePaths.ma60} /> : null}
                {chartToggles.ma120 && chartLinePaths.ma120 ? <path className="ma-line ma120" d={chartLinePaths.ma120} /> : null}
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
                {chartOverlayLabels.map((item) => (
                  <text key={item.key} className={`chart-overlay-label ${item.className}`} x={chartView.width - 10} y={item.y} textAnchor="end">
                    {item.text}
                  </text>
                ))}
              </svg>
            </div>

            <div className="detail-note detail-chart-stats">
              <strong>매매 계획</strong>
              <div className="chart-plan-grid">
                <div className="chart-plan-row">
                  <span>{tradePlanLineDescription.replace("선", "")}</span>
                  <strong>{tradePlanSummary}</strong>
                </div>
                <div className="chart-plan-row">
                  <span>박스·R:R·거래량</span>
                  <strong>박스 {formatInteger(chart.box_lower)} ~ {formatInteger(chart.box_upper)} / {rewardRiskSummary} / {latestVolumeRatio}</strong>
                </div>
                <div className="chart-plan-row">
                  <span>120선·외국인 평균가</span>
                  <strong>
                    {`120일선 ${formatInteger(lastCandle?.ma120)} / ${primaryForeignAvg ? `${foreignAvgLabel} ${formatInteger(primaryForeignAvg.value)}${foreignAvgIsSnapshot ? "" : " (placeholder)"}` : "외국인 평균가 미연결"}`}
                  </strong>
                </div>
                <div className="chart-plan-row">
                  <span>마지막 봉</span>
                  <strong>{lastCandle ? `${formatChartDate(lastCandle.date)} / 종가 ${formatInteger(lastCandle.close)} / 거래량 ${formatInteger(lastCandle.volume)}` : "--"}</strong>
                </div>
              </div>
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

    </div>
  );
}
