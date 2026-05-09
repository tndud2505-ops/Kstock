import { useEffect, useMemo } from "react";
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
  now: "지금 가능",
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

function formatDateTime(value: string | null | undefined) {
  if (!value) return "--";
  return new Date(value).toLocaleString("ko-KR");
}

export function StockDetailPage() {
  const { code = "" } = useParams();
  const queryClient = useQueryClient();
  const { setSelectedStock } = useSelectedStockStore();
  const userId = "default";

  const detailQuery = useQuery({ queryKey: ["stock", "detail", code], queryFn: () => fetchStockDetail(code), enabled: Boolean(code) });
  const chartQuery = useQuery({ queryKey: ["stock", "chart", code], queryFn: () => fetchStockChart(code, 60), enabled: Boolean(code) });
  const eventsQuery = useQuery({ queryKey: ["stock", "events", code], queryFn: () => fetchStockEvents(code), enabled: Boolean(code) });
  const watchlistQuery = useQuery({ queryKey: ["scan", "watchlist", userId], queryFn: () => fetchWatchlist(userId) });

  const detail = detailQuery.data;
  const chart = chartQuery.data;
  const events = eventsQuery.data;
  const watchlistCodes = useMemo(() => new Set((watchlistQuery.data?.items ?? []).map((item) => item.code)), [watchlistQuery.data]);
  const inWatchlist = code ? watchlistCodes.has(code) : false;
  const chartView = useMemo(() => {
    const candles = chart?.candles ?? [];
    if (!candles.length) return null;

    const visibleCandles = candles.slice(-40);
    const width = 860;
    const height = 360;
    const padding = { top: 18, right: 18, bottom: 38, left: 18 };
    const volumeHeight = 78;
    const priceHeight = height - padding.top - padding.bottom - volumeHeight - 16;
    const plotWidth = width - padding.left - padding.right;
    const candleStep = plotWidth / Math.max(visibleCandles.length, 1);
    const candleBodyWidth = Math.max(6, Math.min(14, candleStep * 0.56));

    const highs = visibleCandles.map((item) => item.high);
    const lows = visibleCandles.map((item) => item.low);
    const maxPrice = Math.max(...highs);
    const minPrice = Math.min(...lows);
    const priceRange = Math.max(maxPrice - minPrice, 1);
    const maxVolume = Math.max(...visibleCandles.map((item) => item.volume || 0), 1);
    const volumeTop = padding.top + priceHeight + 16;
    const volumeBottom = volumeTop + volumeHeight;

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
      boxUpperY: chart?.box_upper != null ? priceY(chart.box_upper) : null,
      boxLowerY: chart?.box_lower != null ? priceY(chart.box_lower) : null,
      volumeTop,
      volumeBottom,
      linePath,
    };
  }, [chart]);

  useEffect(() => {
    if (detail?.code) {
      setSelectedStock({ code: detail.code, name: detail.name, source: "deep-link" });
    }
  }, [detail?.code, detail?.name, setSelectedStock]);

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
    return <EmptyState title="종목 코드가 없습니다" description="스캔 결과나 관심종목에서 종목을 다시 선택하세요." />;
  }

  if (detailQuery.isError) {
    return <EmptyState title="종목 상세를 불러오지 못했습니다" description="/api/stocks/{code} 응답이 없어 상세 화면을 표시할 수 없습니다." />;
  }

  if (!detail) {
    return <EmptyState title="종목 상세를 불러오는 중입니다" description="백엔드 응답을 기다리고 있습니다." />;
  }

  const lastCandle = chart?.candles?.length ? chart.candles[chart.candles.length - 1] : undefined;
  const tradePlan = detail.trade_plan;
  const heroFacts = [
    { label: "실행 상태", value: executionLabel[tradePlan?.execution_status || "wait"] || tradePlan?.execution_status || "--" },
    { label: "전략", value: setupLabel[tradePlan?.trade_setup || "none"] || tradePlan?.trade_setup || "--" },
    { label: "손절", value: formatNumber(tradePlan?.stop_loss, 0) },
    { label: "패턴", value: detail.pattern_name || "패턴 없음" },
  ];

  return (
    <div className="detail-grid">
      <Panel
        title={`${detail.name || detail.code} 상세`}
        eyebrow={detail.code}
        className="page-main page-main-wide detail-workspace"
        actions={
          <div className="inline-actions">
            <Link to="/scan" className="soft-button">스캔으로</Link>
            <button type="button" className={`soft-button${inWatchlist ? " is-selected" : ""}`} onClick={() => watchlistMutation.mutate()} disabled={watchlistMutation.isPending}>
              {inWatchlist ? "관심 해제" : "관심 추가"}
            </button>
          </div>
        }
      >
        <div className="hero-summary-grid detail-hero-grid">
          <article className="summary-card summary-card-accent">
            <span className="summary-card-label">Signal Brief</span>
            <h3>{signalLabel[detail.signal_state] || detail.signal_state}</h3>
            <div className="summary-facts">
              {heroFacts.map((fact) => (
                <div key={fact.label}>
                  <span>{fact.label}</span>
                  <strong>{fact.value}</strong>
                </div>
              ))}
            </div>
            <p className="summary-card-note">{tradePlan?.execution_reason || detail.action_hint || detail.reason || "실행 판단 설명이 아직 없습니다."}</p>
          </article>

          <article className="summary-card">
            <span className="summary-card-label">Price Anatomy</span>
            <h3>{formatNumber(detail.total_score, 1)} pts</h3>
            <div className="summary-facts">
              <div>
                <span>RS</span>
                <strong>{formatNumber(detail.rs_score, 1)}</strong>
              </div>
              <div>
                <span>20D Gap</span>
                <strong>{formatNumber(detail.gap20, 2)}</strong>
              </div>
              <div>
                <span>60D Gap</span>
                <strong>{formatNumber(detail.gap60, 2)}</strong>
              </div>
              <div>
                <span>ATR / Vol</span>
                <strong>{formatNumber(detail.atr, 2)} / {formatNumber(detail.vol_ratio, 2)}</strong>
              </div>
            </div>
            <p className="summary-card-note">MA 상태 {maStateLabel[detail.ma_status || ""] || detail.ma_status || "--"} 기준으로 현재 포지션 구조를 요약합니다.</p>
          </article>
        </div>

        <div className="summary-grid">
          <MetricCard
            label="신호"
            value={<StatusBadge tone={signalTone[detail.signal_state] || "muted"}>{signalLabel[detail.signal_state] || detail.signal_state}</StatusBadge>}
            hint={detail.pattern_name || "패턴 없음"}
            accent
          />
          <MetricCard label="종합 점수" value={formatNumber(detail.total_score, 1)} hint={`RS ${formatNumber(detail.rs_score, 1)}`} />
          <MetricCard label="20일선 이격" value={formatNumber(detail.gap20, 2)} hint={`60일선 ${formatNumber(detail.gap60, 2)}`} />
          <MetricCard label="ATR / 거래량" value={`${formatNumber(detail.atr, 2)} / ${formatNumber(detail.vol_ratio, 2)}`} hint={maStateLabel[detail.ma_status || ""] || detail.ma_status || "--"} />
        </div>
      </Panel>

      <Panel title="매매 계획" eyebrow="Execution Map" className="page-main detail-rail-panel">
        <div className="stack-list">
          <div className="detail-note detail-note-strong">
            <strong>전략</strong>
            <p>{setupLabel[tradePlan?.trade_setup || "none"] || tradePlan?.trade_setup || "--"}</p>
          </div>
          <div className="detail-note">
            <strong>실행 상태</strong>
            <p>{executionLabel[tradePlan?.execution_status || "wait"] || tradePlan?.execution_status || "--"}</p>
          </div>
          <div className="detail-note">
            <strong>진입 / 손절</strong>
            <p>
              {formatNumber(tradePlan?.entry_min, 0)} ~ {formatNumber(tradePlan?.entry_max, 0)} / 손절 {formatNumber(tradePlan?.stop_loss, 0)}
            </p>
          </div>
          <div className="detail-note">
            <strong>설명</strong>
            <p>{tradePlan?.execution_reason || detail.action_hint || detail.reason || "--"}</p>
          </div>
          {tradePlan?.warning_text ? (
            <div className="detail-note warning-note">
              <strong>주의</strong>
              <p>{tradePlan.warning_text}</p>
            </div>
          ) : null}
        </div>
      </Panel>

      <Panel title="차트 요약" eyebrow="Market Structure" className="page-sidebar detail-chart-panel">
        {chartQuery.isError ? (
          <EmptyState title="차트 데이터를 불러오지 못했습니다" description="/api/stocks/{code}/chart 응답이 없습니다." />
        ) : chart && chartView ? (
          <div className="stack-list">
            <div className="chart-legend chart-legend-console">
              <div className="legend-chip">
                <span className="legend-swatch is-candle" />
                <div>
                  <strong>캔들</strong>
                  <p>최근 40봉</p>
                </div>
              </div>
              <div className="legend-chip">
                <span className="legend-swatch ma5" />
                <div>
                  <strong>MA5</strong>
                  <p>단기 추세</p>
                </div>
              </div>
              <div className="legend-chip">
                <span className="legend-swatch ma20" />
                <div>
                  <strong>MA20</strong>
                  <p>중심선</p>
                </div>
              </div>
              <div className="legend-chip">
                <span className="legend-swatch ma60" />
                <div>
                  <strong>MA60</strong>
                  <p>중기 추세</p>
                </div>
              </div>
            </div>
            <div className="chart-stage rich-chart is-price-focused chart-stage-console">
              <svg viewBox={`0 0 ${chartView.width} ${chartView.height}`} role="img" aria-label={`${detail.name || detail.code} price chart`}>
                <line className="volume-separator" x1="0" y1={chartView.volumeTop - 8} x2={chartView.width} y2={chartView.volumeTop - 8} />
                {chartView.boxUpperY != null ? <line className="chart-box-upper" x1="0" y1={chartView.boxUpperY} x2={chartView.width} y2={chartView.boxUpperY} /> : null}
                {chartView.boxLowerY != null ? <line className="chart-box-lower" x1="0" y1={chartView.boxLowerY} x2={chartView.width} y2={chartView.boxLowerY} /> : null}
                {chartView.plotted.map((candle) => {
                  const rising = candle.close >= candle.open;
                  const bodyTop = Math.min(candle.openY, candle.closeY);
                  const bodyHeight = Math.max(Math.abs(candle.closeY - candle.openY), 1.5);
                  return (
                    <g key={candle.date}>
                      <line className={`candle-wick ${rising ? "candle-up" : "candle-down"}`} x1={candle.x} y1={candle.highY} x2={candle.x} y2={candle.lowY} />
                      <rect className={`candle-body ${rising ? "candle-up" : "candle-down"}`} x={candle.x - chartView.candleBodyWidth / 2} y={bodyTop} width={chartView.candleBodyWidth} height={bodyHeight} rx="2" />
                      <rect className={`volume-bar ${rising ? "candle-up" : "candle-down"}`} x={candle.x - chartView.candleBodyWidth / 2} y={candle.volumeY} width={chartView.candleBodyWidth} height={chartView.volumeBottom - candle.volumeY} rx="1.5" />
                    </g>
                  );
                })}
                {chartView.linePath("ma5Y") ? <path className="ma-line ma5" d={chartView.linePath("ma5Y")} /> : null}
                {chartView.linePath("ma20Y") ? <path className="ma-line ma20" d={chartView.linePath("ma20Y")} /> : null}
                {chartView.linePath("ma60Y") ? <path className="ma-line ma60" d={chartView.linePath("ma60Y")} /> : null}
                {chartView.linePath("ma120Y") ? <path className="ma-line ma120" d={chartView.linePath("ma120Y")} /> : null}
                <text className="chart-axis-label" x="8" y="18">{formatNumber(chartView.maxPrice, 0)}</text>
                <text className="chart-axis-label" x="8" y={chartView.volumeTop - 14}>{formatNumber(chartView.minPrice, 0)}</text>
                <text className="chart-axis-label" x="8" y={chartView.volumeBottom + 16}>거래량</text>
                <text className="chart-axis-label" x={chartView.width - 88} y={chartView.height - 10}>
                  {chartView.plotted[chartView.plotted.length - 1]?.date ?? ""}
                </text>
              </svg>
            </div>
            <div className="detail-note">
              <strong>마지막 봉</strong>
              <p>{lastCandle ? `${lastCandle.date} / 종가 ${formatNumber(lastCandle.close, 0)} / 거래량 ${formatNumber(lastCandle.volume, 0)}` : "--"}</p>
            </div>
            <div className="detail-note">
              <strong>박스 범위</strong>
              <p>상단 {formatNumber(chart.box_upper, 0)} / 하단 {formatNumber(chart.box_lower, 0)}</p>
            </div>
            <div className="table-shell detail-table-shell">
              <table className="insight-table">
                <thead>
                  <tr>
                    <th>일자</th>
                    <th>종가</th>
                    <th>거래량</th>
                  </tr>
                </thead>
                <tbody>
                  {(chart.candles || []).slice(-5).reverse().map((candle) => (
                    <tr key={candle.date}>
                      <td>{candle.date}</td>
                      <td>{formatNumber(candle.close, 0)}</td>
                      <td>{formatNumber(candle.volume, 0)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        ) : chart ? (
          <EmptyState title="표시할 차트 봉이 없습니다" description="차트 응답은 왔지만 화면에 그릴 캔들 데이터가 비어 있습니다." />
        ) : (
          <EmptyState title="차트 데이터를 불러오는 중입니다" description="백엔드 차트 응답을 기다리고 있습니다." />
        )}
      </Panel>

      <Panel title="이벤트 / 리스크" eyebrow="Catalyst Ledger" className="page-main page-main-wide detail-events-panel">
        {eventsQuery.isError ? (
          <EmptyState title="이벤트 데이터를 불러오지 못했습니다" description="/api/stocks/{code}/events 응답이 없습니다." />
        ) : events ? (
          <div className="summary-grid">
            <MetricCard label="총 이벤트" value={events.total_events} hint={`업데이트 ${formatDateTime(events.last_updated_at)}`} />
            <MetricCard label="상위 리스크" value={events.top_risks[0] || "없음"} />
            <MetricCard label="상위 촉매" value={events.top_catalysts[0] || "없음"} />
            <MetricCard label="최근 요약" value={events.last_event_summary || "없음"} />
          </div>
        ) : (
          <EmptyState title="이벤트 데이터를 불러오는 중입니다" description="백엔드 이벤트 응답을 기다리고 있습니다." />
        )}
      </Panel>
    </div>
  );
}
