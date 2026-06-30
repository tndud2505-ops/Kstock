import { startTransition, useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { PageMeta } from "../../app/PageMeta";
import { fetchShorttermSimulationSummary } from "../../api/simulationApi";
import { EmptyState } from "@shared/components/EmptyState";
import { Panel } from "@shared/components/Panel";
import type {
  PublicSimulationActualPeriodSummary,
  PublicSimulationReplayPeriodSummary,
  PublicSimulationTrendPoint,
} from "@shared/types/publicSimulation";
import { formatDateTime, formatInteger, formatNumber } from "@shared/utils/formatters";

const DEFAULT_PERIOD = "20d";
const DEFAULT_PRESET = "default";

function setupLabel(value: string) {
  const labels: Record<string, string> = {
    breakout: "돌파형",
    pullback: "눌림형",
    rebound: "반등형",
    none: "기타",
  };
  return labels[value] || value;
}

function signedPercent(value: number | null | undefined) {
  if (value === null || value === undefined || Number.isNaN(value)) return "--";
  const prefix = value > 0 ? "+" : "";
  return `${prefix}${formatNumber(value, 2)}%`;
}

function signedR(value: number | null | undefined) {
  if (value === null || value === undefined || Number.isNaN(value)) return "--";
  const prefix = value > 0 ? "+" : "";
  return `${prefix}${formatNumber(value, 2)}R`;
}

function metricTone(value: number | null | undefined) {
  if (value === null || value === undefined || Number.isNaN(value) || value === 0) return "";
  return value > 0 ? "is-positive" : "is-negative";
}

function buildTrendPath(points: PublicSimulationTrendPoint[], width: number, height: number, padding: number) {
  if (points.length === 0) return { line: "", zeroY: height / 2 };
  const values = points.map((point) => point.average_return_pct);
  const maxAbs = Math.max(...values.map((value) => Math.abs(value)), 1);
  const innerWidth = width - padding * 2;
  const innerHeight = height - padding * 2;
  const toX = (index: number) => padding + (points.length === 1 ? innerWidth / 2 : (index / (points.length - 1)) * innerWidth);
  const toY = (value: number) => padding + innerHeight / 2 - (value / maxAbs) * (innerHeight / 2);
  const line = points.map((point, index) => `${toX(index)},${toY(point.average_return_pct)}`).join(" ");
  return { line, zeroY: toY(0) };
}

function TrendChart({ trend }: { trend: PublicSimulationTrendPoint[] }) {
  if (!trend.length) {
    return (
      <div className="simulation-trend-empty">
        <strong>추세선 준비중</strong>
        <span>선택한 구간에 충분한 과거 추천 신호가 없어서 평균 흐름을 아직 만들지 못했습니다.</span>
      </div>
    );
  }

  const width = 420;
  const height = 190;
  const padding = 18;
  const { line, zeroY } = buildTrendPath(trend, width, height, padding);
  const endPoint = trend[trend.length - 1];

  return (
    <div className="simulation-trend-chart">
      <svg viewBox={`0 0 ${width} ${height}`} role="img" aria-label="평균 수익률 흐름">
        <line className="simulation-trend-zero" x1="0" y1={zeroY} x2={width} y2={zeroY} />
        <polyline className="simulation-trend-line" points={line} />
      </svg>
      <div className="simulation-trend-meta">
        <span>{`Day 1 ~ Day ${endPoint.day}`}</span>
        <strong className={metricTone(endPoint.average_return_pct)}>{signedPercent(endPoint.average_return_pct)}</strong>
      </div>
    </div>
  );
}

function StatCard({
  label,
  value,
  tone = "",
  hint,
}: {
  label: string;
  value: string;
  tone?: string;
  hint?: string;
}) {
  return (
    <div className={`simulation-stat-card${tone ? ` ${tone}` : ""}`}>
      <span>{label}</span>
      <strong>{value}</strong>
      {hint ? <small>{hint}</small> : null}
    </div>
  );
}

export function SimulationPage() {
  const summaryQuery = useQuery({
    queryKey: ["public", "simulation", "shortterm"],
    queryFn: fetchShorttermSimulationSummary,
  });
  const [draftPeriod, setDraftPeriod] = useState(DEFAULT_PERIOD);
  const [draftPreset, setDraftPreset] = useState(DEFAULT_PRESET);
  const [appliedPeriod, setAppliedPeriod] = useState(DEFAULT_PERIOD);
  const [appliedPreset, setAppliedPreset] = useState(DEFAULT_PRESET);

  const data = summaryQuery.data;
  const periods = data?.filters.periods || [];
  const presets = data?.filters.presets || [];
  const safePeriod = periods.some((item) => item.key === appliedPeriod) ? appliedPeriod : periods[0]?.key || DEFAULT_PERIOD;
  const safePreset = presets.some((item) => item.key === appliedPreset) ? appliedPreset : presets[0]?.key || DEFAULT_PRESET;
  const safeDraftPeriod = periods.some((item) => item.key === draftPeriod) ? draftPeriod : safePeriod;
  const safeDraftPreset = presets.some((item) => item.key === draftPreset) ? draftPreset : safePreset;
  const actualSummary = data?.actual_outcomes.by_preset[safePreset]?.by_period[safePeriod] as PublicSimulationActualPeriodSummary | undefined;
  const replaySummary = data?.rule_replay.by_preset[safePreset]?.by_period[safePeriod] as PublicSimulationReplayPeriodSummary | undefined;
  const activePresetLabel = data?.actual_outcomes.by_preset[safePreset]?.label || safePreset;
  const activeThreshold = data?.actual_outcomes.by_preset[safePreset]?.min_total_score ?? null;

  const subtitle = useMemo(() => {
    if (!data) return "과거 추천 신호 기준으로 실제 성과와 룰 기반 리플레이를 나눠서 봅니다.";
    const scannedAt = data.meta.snapshot_scanned_at ? `스냅샷 ${formatDateTime(data.meta.snapshot_scanned_at)}` : "스냅샷 시각 미표기";
    return `${scannedAt} · 강세 후보 ${formatInteger(data.meta.bullish_snapshot_count)}개 · 일봉 이력 ${formatInteger(data.meta.source_code_count)}종목`;
  }, [data]);

  return (
    <div className="page-grid">
      <PageMeta
        title="추천 검증 | K Stock"
        description="과거 추천 유사 신호 기준으로 실제 성과와 룰 기반 리플레이를 비교합니다."
      />
      <div className="simulation-page">
        <Panel title="추천 검증" subtitle={subtitle} className="simulation-panel">
          <div className="simulation-hero-copy">
            <p>같은 추천 기준을 과거 데이터에 대입했을 때 어떤 결과가 나왔는지 보는 탭입니다.</p>
            <div className="simulation-explainer-grid">
              <div>
                <strong>추천 후 실제 성과</strong>
                <span>과거에 추천 유사 신호가 떴을 때 이후 5일, 20일, 60일, 1년 수익률이 어땠는지 봅니다.</span>
              </div>
              <div>
                <strong>룰 기반 리플레이</strong>
                <span>진입 범위, 손절, 목표가까지 포함한 연구용 가정으로 다시 돌린 결과를 봅니다.</span>
              </div>
            </div>
          </div>

          <details className="simulation-filter-panel" open>
            <summary>조건 조정</summary>
            <div className="simulation-filter-grid">
              <div className="simulation-filter-group">
                <span>기간</span>
                <div className="simulation-chip-row">
                  {periods.map((period) => (
                    <button
                      key={period.key}
                      type="button"
                      className={safeDraftPeriod === period.key ? "is-active" : ""}
                      onClick={() => setDraftPeriod(period.key)}
                    >
                      {period.label}
                    </button>
                  ))}
                </div>
              </div>
              <div className="simulation-filter-group">
                <span>추천 강도</span>
                <div className="simulation-chip-row">
                  {presets.map((preset) => (
                    <button
                      key={preset.key}
                      type="button"
                      className={safeDraftPreset === preset.key ? "is-active" : ""}
                      onClick={() => setDraftPreset(preset.key)}
                    >
                      {preset.label}
                    </button>
                  ))}
                </div>
              </div>
              <button
                type="button"
                className="simulation-apply-button"
                onClick={() =>
                  startTransition(() => {
                    setAppliedPeriod(safeDraftPeriod);
                    setAppliedPreset(safeDraftPreset);
                  })
                }
              >
                결과 보기
              </button>
            </div>
          </details>
        </Panel>

        {summaryQuery.isLoading ? (
          <Panel title="계산중" subtitle="추천 검증 데이터를 불러오고 있습니다." className="simulation-section-panel">
            <div className="simulation-loading-grid">
              <div />
              <div />
              <div />
            </div>
          </Panel>
        ) : null}

        {summaryQuery.isError && !data ? (
          <EmptyState
            title="추천 검증 데이터를 불러오지 못했습니다"
            description="공개 API 또는 정적 스냅샷 연결 상태를 확인한 뒤 다시 시도해 주세요."
          />
        ) : null}

        {data && actualSummary && replaySummary ? (
          <>
            <section className="simulation-section">
              <div className="simulation-section-head">
                <div>
                  <span>Actual outcomes</span>
                  <h3>추천 후 실제 성과</h3>
                  <p>{`${activePresetLabel} 기준으로 추천 유사 신호가 나온 뒤 실제 가격이 얼마나 움직였는지 봅니다.`}</p>
                </div>
                <div className="simulation-section-tag">
                  <strong>{periods.find((item) => item.key === safePeriod)?.label || safePeriod}</strong>
                  <span>{`총점 ${formatNumber(activeThreshold, 0)}점 이상`}</span>
                </div>
              </div>

              <div className="simulation-stat-grid">
                <StatCard label="추천 수" value={`${formatInteger(actualSummary.recommendation_count)}건`} hint="과거 추천 유사 신호 수" />
                <StatCard
                  label="평균 수익률"
                  value={signedPercent(actualSummary.average_return_pct)}
                  tone={metricTone(actualSummary.average_return_pct)}
                />
                <StatCard label="상승 비율" value={`${formatNumber(actualSummary.positive_rate_pct, 1)}%`} />
                <StatCard
                  label="최대 하락"
                  value={signedPercent(actualSummary.max_drawdown_pct)}
                  tone={metricTone(actualSummary.max_drawdown_pct)}
                />
              </div>

              <div className="simulation-breakdown-grid">
                <div className="simulation-table-shell">
                  <div className="simulation-table-head">
                    <strong>추천 유형별 실제 성과</strong>
                    <span>돌파형, 눌림형, 반등형 비교</span>
                  </div>
                  <table className="simulation-table">
                    <thead>
                      <tr>
                        <th>유형</th>
                        <th>추천 수</th>
                        <th>평균 수익률</th>
                        <th>상승 비율</th>
                        <th>최대 하락</th>
                      </tr>
                    </thead>
                    <tbody>
                      {actualSummary.setup_rows.map((row) => (
                        <tr key={row.setup}>
                          <td>{setupLabel(row.setup)}</td>
                          <td>{formatInteger(row.recommendation_count)}</td>
                          <td className={metricTone(row.average_return_pct)}>{signedPercent(row.average_return_pct)}</td>
                          <td>{`${formatNumber(row.positive_rate_pct, 1)}%`}</td>
                          <td className={metricTone(row.max_drawdown_pct)}>{signedPercent(row.max_drawdown_pct)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>

                <div className="simulation-chart-shell">
                  <div className="simulation-table-head">
                    <strong>평균 흐름</strong>
                    <span>추천 직후부터 선택 기간 종료까지의 평균 수익률</span>
                  </div>
                  <TrendChart trend={actualSummary.trend} />
                </div>
              </div>
            </section>

            <section className="simulation-section">
              <div className="simulation-section-head">
                <div>
                  <span>Research replay</span>
                  <h3>룰 기반 리플레이</h3>
                  <p>실제 체결이 아니라 진입 범위와 손절 규칙을 넣어 다시 돌린 연구용 결과입니다.</p>
                </div>
                <div className="simulation-section-tag">
                  <strong>{periods.find((item) => item.key === safePeriod)?.label || safePeriod}</strong>
                  <span>{`총점 ${formatNumber(activeThreshold, 0)}점 이상`}</span>
                </div>
              </div>

              <div className="simulation-stat-grid">
                <StatCard label="총 신호" value={`${formatInteger(replaySummary.total_signals)}건`} hint="과거 룰 적용 대상" />
                <StatCard label="체결 수" value={`${formatInteger(replaySummary.total_trades)}건`} />
                <StatCard label="승률" value={`${formatNumber(replaySummary.win_rate_pct, 1)}%`} />
                <StatCard
                  label="평균 R"
                  value={signedR(replaySummary.average_r)}
                  tone={metricTone(replaySummary.average_r)}
                  hint={`최대 손실 ${signedR(replaySummary.max_loss_r)}`}
                />
              </div>

              <div className="simulation-table-shell">
                <div className="simulation-table-head">
                  <strong>룰 기반 리플레이 유형별 성과</strong>
                  <span>체결된 트레이드만 기준으로 비교</span>
                </div>
                <table className="simulation-table">
                  <thead>
                    <tr>
                      <th>유형</th>
                      <th>체결 수</th>
                      <th>승리 수</th>
                      <th>평균 R</th>
                      <th>최대 손실</th>
                    </tr>
                  </thead>
                  <tbody>
                    {replaySummary.setup_rows.map((row) => (
                      <tr key={row.setup}>
                        <td>{setupLabel(row.setup)}</td>
                        <td>{formatInteger(row.total_trades)}</td>
                        <td>{formatInteger(row.win_count)}</td>
                        <td className={metricTone(row.average_r)}>{signedR(row.average_r)}</td>
                        <td className={metricTone(row.max_loss_r)}>{signedR(row.max_loss_r)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>

            <div className="simulation-disclosure">
              <strong>안내</strong>
              <span>{data.disclosure.message}</span>
            </div>
          </>
        ) : null}
      </div>
    </div>
  );
}
