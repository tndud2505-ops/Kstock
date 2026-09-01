import { WorkspaceMetaPanel } from "@shared/components/WorkspaceMetaPanel";
import { WorkspaceSection } from "@shared/components/WorkspaceSection";
import { WorkspaceSectionHeader } from "@shared/components/WorkspaceSectionHeader";
import { ResizableTable } from "@shared/components/ResizableTable";
import { EmptyState } from "../../components/common/EmptyState";
import { StatusBadge } from "../../components/common/StatusBadge";
import type {
  LongTermBoard,
  LongTermEngineState,
  LongTermReviewDelta,
  LongTermScenario,
  LongTermScenarioAllocation,
  LongTermSector,
} from "../../types/longterm";

type BadgeTone = "danger" | "warning" | "positive" | "muted" | "info";

type LongTermEnginePanelProps = {
  board: LongTermBoard | null;
  engineState: LongTermEngineState | null;
  isLoading: boolean;
  actionBusy?: boolean;
  errorText?: string | null;
  onStartEngine: () => void;
  onStopEngine: () => void;
  onRunCloseCycle: () => void;
  onRunNextSessionOrders: () => void;
  onOpenIndustry: (industry: string) => void;
  onOpenStock: (code: string, name?: string | null) => void;
};

const PRIMARY_SCENARIO_ID = "quality_core_monthly";

function formatNumber(value?: number | null, digits = 0) {
  if (value === null || value === undefined || Number.isNaN(value)) return "--";
  return new Intl.NumberFormat("ko-KR", { maximumFractionDigits: digits }).format(value);
}

function formatPercent(value?: number | null, digits = 1) {
  if (value === null || value === undefined || Number.isNaN(value)) return "--";
  return `${formatNumber(value, digits)}%`;
}

function formatDateTime(value?: string | null) {
  if (!value) return "--";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return new Intl.DateTimeFormat("ko-KR", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  }).format(date);
}

function rebalanceLabel(value?: string | null) {
  const normalized = String(value || "").trim().toLowerCase();
  if (!normalized) return "주기 확인";
  if (normalized.includes("daily_close_review_next_session_execution")) return "매일 종가 점검";
  if (normalized.includes("daily_close_watch_only")) return "매일 종가 관찰";
  if (normalized.includes("monthly")) return "월간 종가";
  if (normalized.includes("quarterly")) return "분기 종가";
  return normalized.replace(/_/g, " ");
}

function reviewBucketLabel(value?: string | null) {
  const normalized = String(value || "").trim().toLowerCase();
  if (normalized === "core_review") return "코어";
  if (normalized === "watch_review") return "편입 후보";
  if (normalized === "risk_review") return "점검";
  if (normalized === "low_priority") return "제외 검토";
  if (normalized === "data_check") return "데이터 확인";
  return value || "검토";
}

function reviewBucketTone(value?: string | null): BadgeTone {
  const normalized = String(value || "").trim().toLowerCase();
  if (normalized === "core_review") return "positive";
  if (normalized === "watch_review") return "info";
  if (normalized === "risk_review") return "warning";
  if (normalized === "low_priority" || normalized === "data_check") return "danger";
  return "muted";
}

function freshnessTone(board?: LongTermBoard | null): BadgeTone {
  if (!board) return "muted";
  if (board.paper_only || board.order_enabled === false) return board.freshness_status === "fresh" ? "warning" : "danger";
  if (board.freshness_status === "fresh") return "positive";
  if (board.freshness_status === "research_stale" || board.freshness_status === "snapshot_stale") return "warning";
  return "danger";
}

function freshnessLabel(board?: LongTermBoard | null) {
  if (!board) return "불러오는 중";
  if (board.paper_only || board.order_enabled === false) return "연구 전용";
  if (board.freshness_status === "fresh") return "준비";
  if (board.freshness_status === "research_stale") return "리서치 지연";
  if (board.freshness_status === "snapshot_stale") return "종가 갱신 필요";
  if (board.freshness_status === "both_stale") return "재평가 필요";
  return board.freshness_status || "상태 확인";
}

function pickPrimaryScenario(board?: LongTermBoard | null): LongTermScenario | null {
  const scenarios = board?.scenario_review?.scenarios ?? [];
  if (!scenarios.length) return null;
  return scenarios.find((item) => item.scenario_id === PRIMARY_SCENARIO_ID) || scenarios[0];
}

function sortSectors(sectors: LongTermSector[]) {
  return [...sectors].sort((left, right) => {
    const scoreDelta =
      (right.industry_turnaround_score ?? right.sector_rotation_score ?? Number.NEGATIVE_INFINITY) -
      (left.industry_turnaround_score ?? left.sector_rotation_score ?? Number.NEGATIVE_INFINITY);
    if (scoreDelta !== 0) return scoreDelta;
    return (right.member_count ?? 0) - (left.member_count ?? 0);
  });
}

function sectorTone(sector: LongTermSector): BadgeTone {
  const score = sector.industry_turnaround_score ?? sector.sector_rotation_score ?? 0;
  if (score >= 70) return "positive";
  if (score >= 55) return "info";
  if (score >= 40) return "warning";
  return "danger";
}

function sectorMomentumLabel(sector: LongTermSector) {
  const month = sector.return_1m_pct ?? sector.return_3m_pct ?? null;
  if (month === null || Number.isNaN(month)) return "중립";
  if (month >= 8) return "강세";
  if (month >= 1) return "회복";
  if (month <= -8) return "약세";
  return "중립";
}

function allocationAction(allocation: LongTermScenarioAllocation) {
  if (allocation.data_quality !== "daily_cache") return { label: "데이터 확인", tone: "danger" as const };
  if (allocation.risk_flags.length) return { label: "점검", tone: "warning" as const };
  if (allocation.trade_decision === "buy_or_hold") return { label: "신규/보유", tone: "positive" as const };
  if (allocation.trade_decision === "small_new_buy") return { label: "소규모 편입", tone: "info" as const };
  if (allocation.trade_decision === "buy_or_add") return { label: "편입/추가", tone: "positive" as const };
  if (allocation.trade_decision === "trim_hold") return { label: "비중 축소", tone: "warning" as const };
  if (allocation.trade_decision === "exit") return { label: "청산", tone: "danger" as const };
  if (allocation.review_bucket === "core_review") return { label: "유지", tone: "positive" as const };
  if (allocation.review_bucket === "watch_review") return { label: "편입 후보", tone: "info" as const };
  return { label: "제외 검토", tone: "danger" as const };
}

function buildDeltaRows(delta?: LongTermReviewDelta | null) {
  if (!delta) return [];
  const rows = [
    ...delta.new_candidates.slice(0, 4).map((item) => ({
      key: `new-${item.code}`,
      code: item.code,
      name: item.name,
      bucket: item.review_bucket,
      detail: "신규 편입 후보",
      change: "편입",
      score: item.longterm_score,
      tone: "positive" as BadgeTone,
      sector: item.sector,
    })),
    ...delta.removed_candidates.slice(0, 3).map((item) => ({
      key: `removed-${item.code}`,
      code: item.code,
      name: item.name,
      bucket: item.review_bucket,
      detail: "제외 예정",
      change: "제외",
      score: item.longterm_score,
      tone: "danger" as BadgeTone,
      sector: item.sector,
    })),
    ...delta.bucket_changes.slice(0, 3).map((item) => ({
      key: `bucket-${item.code}`,
      code: item.code,
      name: item.name,
      bucket: item.current_bucket,
      detail: `${reviewBucketLabel(item.previous_bucket)} -> ${reviewBucketLabel(item.current_bucket)}`,
      change: "구간 변경",
      score: null,
      tone: reviewBucketTone(item.current_bucket),
      sector: "",
    })),
  ];
  return rows.slice(0, 8);
}

function topLineWarnings(board?: LongTermBoard | null, scenario?: LongTermScenario | null) {
  return [
    ...(scenario?.warnings ?? []),
    ...(scenario?.operator_action?.reasons ?? []),
    ...(board?.scenario_review?.global_warnings ?? []),
    ...(board?.portfolio_review?.warnings ?? []),
  ].filter(Boolean);
}

export function LongTermEnginePanel({
  board,
  engineState,
  isLoading,
  actionBusy = false,
  errorText,
  onStartEngine,
  onStopEngine,
  onRunCloseCycle,
  onRunNextSessionOrders,
  onOpenIndustry,
  onOpenStock,
}: LongTermEnginePanelProps) {
  const primaryScenario = pickPrimaryScenario(board);
  const topSectors = sortSectors(board?.sectors ?? []).slice(0, 8);
  const allocationRows = primaryScenario?.allocations?.slice(0, 10) ?? [];
  const deltaRows = buildDeltaRows(board?.latest_review_delta);
  const warnings = topLineWarnings(board, primaryScenario);
  const focusSummary = primaryScenario
    ? `${primaryScenario.label} · ${reviewBucketLabel(primaryScenario.allocations?.[0]?.review_bucket || "watch_review")} 우선`
    : "산업군 우선 + 종목 회복 품질형";
  const operatorActionLabel = primaryScenario?.operator_action?.label || freshnessLabel(board);
  const operatorActionTone = primaryScenario?.operator_action?.tone === "danger"
    ? "danger"
    : primaryScenario?.operator_action?.tone === "warning"
    ? "warning"
    : primaryScenario?.operator_action?.tone === "positive"
    ? "positive"
    : primaryScenario?.operator_action?.tone === "info"
    ? "info"
    : freshnessTone(board);

  return (
    <WorkspaceSection className="autotrade-open-section autotrade-section-shell autotrade-engine-lane autotrade-longterm-lane" ariaLabel="장기 엔진">
      <WorkspaceSectionHeader
        className="autotrade-section-head"
        copyClassName="autotrade-section-copy"
        actionsClassName="autotrade-section-actions"
        copy={
          <div className="autotrade-engine-title-row">
            <h3>장기 엔진</h3>
            <div className="autotrade-engine-badges">
              <StatusBadge tone="info">종가 재평가형</StatusBadge>
              <StatusBadge tone={engineState ? (engineState.is_active ? "positive" : "warning") : board?.paper_only ? "warning" : board ? "positive" : "muted"}>
                {engineState ? (engineState.is_active ? "자동 실행" : "대기/중지") : board ? (board.paper_only ? "연구 전용" : "자동 실행") : "상태 확인"}
              </StatusBadge>
            </div>
          </div>
        }
        actions={
          <div className="autotrade-inline-actions">
            <button type="button" className="soft-button" onClick={onStartEngine} disabled={actionBusy || engineState?.start_available === false}>
              장기 시작
            </button>
            <button type="button" className="soft-button" onClick={onStopEngine} disabled={actionBusy || engineState?.stop_available === false}>
              장기 중지
            </button>
            <button type="button" className="soft-button" onClick={onRunCloseCycle} disabled={actionBusy || !engineState?.is_active}>
              종가 재평가 실행
            </button>
            <button type="button" className="soft-button" onClick={onRunNextSessionOrders} disabled={actionBusy || !engineState?.is_active}>
              다음 세션 주문 실행
            </button>
          </div>
        }
      />

      {engineState ? (
        <WorkspaceMetaPanel tone={engineState.readiness.ready ? "info" : "warning"} className="autotrade-section-meta-panel">
          <p className="autotrade-section-meta-line">
            <small>엔진 상태</small>
            <strong>{engineState.engine_state}</strong>
            <span>{engineState.is_active ? "자동 실행 대기" : "비활성"}</span>
          </p>
          <p className="autotrade-section-meta-support">
            {engineState.readiness.blockers.length
              ? engineState.readiness.blockers.join(" · ")
              : "산업군 우선으로 종가 리밸런스 계획을 만들고 다음 세션에서만 주문합니다."}
          </p>
        </WorkspaceMetaPanel>
      ) : null}

      <div className="autotrade-engine-summary-strip autotrade-engine-summary-strip-longterm">
        <div className="autotrade-engine-summary-metric">
          <span>운용 기준</span>
          <strong>{freshnessLabel(board)}</strong>
          <small>{board?.snapshot_scanned_at ? `종가 ${formatDateTime(board.snapshot_scanned_at)}` : "종가 기준 대기"}</small>
        </div>
        <div className="autotrade-engine-summary-metric">
          <span>리밸런싱 대상</span>
          <strong>{formatNumber(primaryScenario?.selected_count ?? board?.portfolio_review?.candidate_count ?? board?.candidates?.length ?? 0)}</strong>
          <small>{primaryScenario ? primaryScenario.label : "시나리오 미선택"}</small>
        </div>
        <div className="autotrade-engine-summary-metric">
          <span>산업군 수</span>
          <strong>{formatNumber(board?.sectors?.length ?? 0)}</strong>
          <small>{board?.portfolio_review?.top_sector?.sector ? `상위 ${board.portfolio_review.top_sector.sector}` : "산업군 기준 준비"}</small>
        </div>
        <div className="autotrade-engine-summary-metric">
          <span>재평가 주기</span>
          <strong>{rebalanceLabel(primaryScenario?.rebalance_interval || board?.refresh_policy?.rebalance_interval)}</strong>
          <small>{board?.generated_at ? `생성 ${formatDateTime(board.generated_at)}` : "일간 종가 재평가"}</small>
        </div>
      </div>

      <WorkspaceMetaPanel tone={operatorActionTone} className="autotrade-section-meta-panel autotrade-longterm-meta-panel">
        <p className="autotrade-section-meta-line">
          <small>운용 철학</small>
          <strong>{focusSummary}</strong>
          <span>{operatorActionLabel}</span>
        </p>
        <p className="autotrade-section-meta-support">
          {warnings[0] ? String(warnings[0]) : "산업군을 먼저 추린 뒤 종목 회복 품질로 종가 재평가합니다."}
        </p>
      </WorkspaceMetaPanel>

      <section className="autotrade-longterm-sector-section" aria-label="산업군 우선 흐름">
        <WorkspaceSectionHeader
          className="autotrade-subsection-head"
          copyClassName="autotrade-subsection-copy autotrade-subsection-copy-inline"
          copy={
            <>
              <strong>산업군 우선 흐름</strong>
              <span>{topSectors.length ? `상위 ${topSectors.length}` : "대상 없음"}</span>
            </>
          }
        />
        {topSectors.length ? (
          <div className="autotrade-longterm-sector-grid">
            {topSectors.map((sector) => (
              <button
                key={sector.sector}
                type="button"
                className={`autotrade-longterm-sector-chip is-${sectorTone(sector)}`}
                onClick={() => onOpenIndustry(sector.sector)}
              >
                <strong>{sector.sector}</strong>
                <span>{sectorMomentumLabel(sector)}</span>
                <small>{`점수 ${formatNumber(sector.industry_turnaround_score ?? sector.sector_rotation_score, 0)} · ${formatNumber(sector.member_count, 0)}종목`}</small>
              </button>
            ))}
          </div>
        ) : (
          <div className="autotrade-longterm-empty-line">
            <strong>산업군 데이터 없음</strong>
            <span>장기 보드가 준비되면 상위 산업군 흐름을 여기서 바로 확인합니다.</span>
          </div>
        )}
      </section>

      <section className="autotrade-longterm-table-section" aria-label="장기 리밸런싱 대상">
        <WorkspaceSectionHeader
          className="autotrade-subsection-head"
          copyClassName="autotrade-subsection-copy"
          copy={
            <>
              <div className="autotrade-subsection-copy-inline">
                <strong>장기 리밸런싱 대상</strong>
                <span>{allocationRows.length ? `${allocationRows.length}종목` : "대상 없음"}</span>
              </div>
              <p className="autotrade-subsection-support">산업군 우선 + 종목 회복 품질형 기준 상위 편입/유지 후보입니다.</p>
            </>
          }
        />

        {isLoading ? (
          <div className="autotrade-longterm-empty-shell">
            <EmptyState title="장기 보드 불러오는 중" description="종가 재평가 보드를 가져오면 산업군과 리밸런싱 후보가 표시됩니다." />
          </div>
        ) : errorText ? (
          <WorkspaceMetaPanel tone="danger" className="autotrade-section-meta-panel">
            <p className="autotrade-section-meta-support">{errorText}</p>
          </WorkspaceMetaPanel>
        ) : allocationRows.length ? (
          <div className="table-shell autotrade-table-shell autotrade-read-table-shell autotrade-longterm-table-shell">
            <ResizableTable className="data-table autotrade-longterm-table" aria-label="장기 리밸런싱 대상">
              <thead>
                <tr>
                  <th>산업군</th>
                  <th>종목</th>
                  <th>장투 점수</th>
                  <th>목표 비중</th>
                  <th>검토 구간</th>
                  <th>액션</th>
                </tr>
              </thead>
              <tbody>
                {allocationRows.map((row) => {
                  const action = allocationAction(row);
                  return (
                    <tr key={row.code}>
                      <td data-label="산업군">
                        <button type="button" className="link-button" onClick={() => onOpenIndustry(row.sector)}>
                          {row.sector}
                        </button>
                      </td>
                      <td data-label="종목">
                        <div className="cell-stack">
                          <button type="button" className="link-button" onClick={() => onOpenStock(row.code, row.name)}>
                            {row.name || row.code}
                          </button>
                          <span className="cell-subtle">{row.code}</span>
                        </div>
                      </td>
                      <td data-label="장투 점수">
                        <div className="cell-stack">
                          <strong>{formatNumber(row.longterm_score, 0)}</strong>
                          <span className="cell-subtle">{row.stock_state_label || reviewBucketLabel(row.review_bucket)}</span>
                        </div>
                      </td>
                      <td data-label="목표 비중">{formatPercent(row.paper_weight_pct, 1)}</td>
                      <td data-label="검토 구간">
                        <StatusBadge tone={reviewBucketTone(row.review_bucket)}>
                          {row.industry_state_label || reviewBucketLabel(row.review_bucket)}
                        </StatusBadge>
                      </td>
                      <td data-label="액션">
                        <StatusBadge tone={action.tone}>{action.label}</StatusBadge>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </ResizableTable>
          </div>
        ) : (
          <div className="autotrade-longterm-empty-shell">
            <EmptyState title="리밸런싱 대상 없음" description="장기 시나리오가 후보를 선택하면 이 표에 목표 비중과 검토 구간이 표시됩니다." />
          </div>
        )}
      </section>

      <section className="autotrade-longterm-table-section" aria-label="장기 검토 변화">
        <WorkspaceSectionHeader
          className="autotrade-subsection-head"
          copyClassName="autotrade-subsection-copy"
          copy={
            <>
              <div className="autotrade-subsection-copy-inline">
                <strong>종가 재평가 변화</strong>
                <span>{board?.latest_review_delta ? `회전율 ${formatPercent(board.latest_review_delta.turnover_pct, 1)}` : "기준 없음"}</span>
              </div>
              <p className="autotrade-subsection-support">신규 편입, 제외 예정, 검토 구간 변화를 한 번에 봅니다.</p>
            </>
          }
        />

        {deltaRows.length ? (
          <div className="table-shell autotrade-table-shell autotrade-read-table-shell autotrade-longterm-table-shell">
            <ResizableTable className="data-table autotrade-longterm-table autotrade-longterm-table-compact" aria-label="장기 검토 변화">
              <thead>
                <tr>
                  <th>변화</th>
                  <th>종목</th>
                  <th>세부</th>
                  <th>점수</th>
                  <th>구간</th>
                </tr>
              </thead>
              <tbody>
                {deltaRows.map((row) => (
                  <tr key={row.key}>
                    <td data-label="변화">
                      <StatusBadge tone={row.tone}>{row.change}</StatusBadge>
                    </td>
                    <td data-label="종목">
                      <div className="cell-stack">
                        <button type="button" className="link-button" onClick={() => onOpenStock(row.code, row.name)}>
                          {row.name || row.code}
                        </button>
                        <span className="cell-subtle">{row.code}</span>
                      </div>
                    </td>
                    <td data-label="세부">
                      <div className="cell-stack">
                        <strong>{row.detail}</strong>
                        {row.sector ? <span className="cell-subtle">{row.sector}</span> : null}
                      </div>
                    </td>
                    <td data-label="점수">{row.score == null ? "--" : formatNumber(row.score, 0)}</td>
                    <td data-label="구간">
                      <StatusBadge tone={reviewBucketTone(row.bucket)}>{reviewBucketLabel(row.bucket)}</StatusBadge>
                    </td>
                  </tr>
                ))}
              </tbody>
            </ResizableTable>
          </div>
        ) : (
          <div className="autotrade-longterm-empty-shell">
            <EmptyState title="최근 종가 변화 없음" description="월간 또는 분기 검토 결과가 쌓이면 편입/제외 변화가 여기에 누적됩니다." />
          </div>
        )}
      </section>
    </WorkspaceSection>
  );
}
