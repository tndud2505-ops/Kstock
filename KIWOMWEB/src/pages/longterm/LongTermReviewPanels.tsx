import { StatusBadge } from "../../components/common/StatusBadge";
import type {
  LongTermBenchmarkReadiness,
  LongTermBoard,
  LongTermOutcomeSegmentGroup,
  LongTermPaperValidationGate,
  LongTermPortfolioReview,
  LongTermReviewDelta,
  LongTermReviewDeltaCandidate,
  LongTermReviewOutcomeHorizon,
  LongTermScenarioReview,
} from "../../types/longterm";
import { formatSampleWarning, joinReasonCodes, portfolioWarningLabel } from "./longtermLabels";
import { formatInteger, formatNumber, formatPct, formatUnsignedPct } from "./longtermFormatters";
import { EmptyLine } from "./LongTermSharedUi";

export function DeltaCandidateList({ title, candidates }: { title: string; candidates: LongTermReviewDeltaCandidate[] }) {
  if (!candidates.length) return null;
  return (
    <section className="longterm-review-section">
      <h3>{title}</h3>
      <div className="longterm-mini-list">
        {candidates.slice(0, 10).map((candidate) => (
          <div key={candidate.code} className="longterm-mini-row">
            <strong>{candidate.name}</strong>
            <span>{`${candidate.code} - ${formatNumber(candidate.longterm_score, 1)}`}</span>
          </div>
        ))}
      </div>
    </section>
  );
}

export function ReviewDeltaPanel({ delta }: { delta?: LongTermReviewDelta }) {
  if (!delta) return null;
  return (
    <div className="longterm-review-grid is-wide">
      <DeltaCandidateList title="새로 들어온 후보" candidates={delta.new_candidates || []} />
      <DeltaCandidateList title="빠진 후보" candidates={delta.removed_candidates || []} />
    </div>
  );
}

export function HorizonOutcomeCell({ horizon }: { horizon?: LongTermReviewOutcomeHorizon }) {
  return (
    <div className="longterm-mini-row">
      <strong>{horizon?.paper_verdict || horizon?.status || "--"}</strong>
      <span>{formatPct(horizon?.excess_return_pct)}</span>
      <span>{formatUnsignedPct(horizon?.hit_rate_pct)}</span>
      {formatSampleWarning(horizon) ? <span>{formatSampleWarning(horizon)}</span> : null}
    </div>
  );
}

export function ReviewBenchmarkStatus({ readiness }: { readiness?: LongTermBenchmarkReadiness }) {
  if (!readiness) return null;
  return (
    <StatusBadge tone={readiness.default_benchmark?.available ? "positive" : "warning"}>
      {readiness.default_benchmark?.available ? "기준지표 준비됨" : "기준지표 없음"}
    </StatusBadge>
  );
}

export function CaptureReadinessStatus({ board }: { board?: LongTermBoard }) {
  const captureReadiness = board?.capture_readiness;
  if (!captureReadiness) return null;
  return <StatusBadge tone="info">{captureReadiness.label || captureReadiness.recommended_action || "수집 준비 상태"}</StatusBadge>;
}

export function PaperValidationGatePanel({ gate }: { gate?: LongTermPaperValidationGate }) {
  if (!gate) return <EmptyLine title="검증 게이트 준비 중" detail="월간 기준선과 성과 데이터를 불러오고 있습니다." />;
  return (
    <section className="longterm-review-section">
      <div className="longterm-policy-line">
        <StatusBadge tone={gate.live_trading_approved ? "danger" : "muted"}>
          {gate.live_trading_approved ? "실행 승인됨" : "주문 연결 없음"}
        </StatusBadge>
        <span>{`기준선 ${formatInteger(gate.metrics.baseline_count)}`}</span>
        <span>{`성과 확인 가능 ${formatInteger(gate.metrics.outcome_ready_baseline_count)}`}</span>
        <span>{`경고 ${joinReasonCodes(gate.warnings)}`}</span>
      </div>
    </section>
  );
}

function displayOutcomeSegmentLabel(_dimension?: string | null, value?: string | null) {
  return value || "--";
}

export function OutcomeSegmentPanel({ title, segment_outcomes }: { title: string; segment_outcomes?: Record<string, LongTermOutcomeSegmentGroup> }) {
  if (!segment_outcomes) return null;
  const orderedGroups = ["by_score_state", "by_evidence_tier", "by_industry", "by_sub_industry", "by_value_chain", "by_theme"]
    .map((key) => segment_outcomes[key])
    .filter((group): group is LongTermOutcomeSegmentGroup => Boolean(group?.rows?.length));
  if (!orderedGroups.length) return null;

  return (
    <section className="longterm-review-section">
      <div className="longterm-policy-line">
        <StatusBadge tone="info">{title}</StatusBadge>
      </div>
      {orderedGroups.map((group) => (
        <div key={group.dimension} className="table-shell longterm-table-shell">
          <div className="longterm-policy-line">
            <strong>{displayOutcomeSegmentLabel(group.dimension, group.label)}</strong>
            {group.overlap_allowed ? <StatusBadge tone="warning">중복 허용</StatusBadge> : null}
          </div>
          <table className="longterm-table">
            <tbody>
              {group.rows.slice(0, 6).map((row) => (
                <tr key={`${group.dimension}-${row.key}`}>
                  <td>{displayOutcomeSegmentLabel(group.dimension, row.label || row.key)}</td>
                  <td>{formatInteger(row.sample_count)}</td>
                  <td>
                    <HorizonOutcomeCell horizon={row.horizons["1m"]} />
                  </td>
                  <td>
                    <HorizonOutcomeCell horizon={row.horizons["3m"]} />
                  </td>
                  <td>
                    <HorizonOutcomeCell horizon={row.horizons["6m"]} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ))}
    </section>
  );
}

export function PortfolioReviewTab({ review, benchmarkReadiness }: { review: LongTermPortfolioReview; benchmarkReadiness?: LongTermBenchmarkReadiness }) {
  return (
    <section className="longterm-review-section">
      <div className="longterm-policy-line">
        <StatusBadge tone={review.theme_concentration_warning ? "warning" : "muted"}>포트폴리오 점검</StatusBadge>
        <ReviewBenchmarkStatus readiness={benchmarkReadiness} />
        <span>{`경고 ${formatInteger(review.warnings.length)}`}</span>
      </div>
      <div className="longterm-count-list">
        <div className="longterm-count-row is-wide-label">
          <span>{`상위 테마 ${review.top_theme.theme || "--"}`}</span>
          <strong>{`${formatInteger(review.top_theme.count)} / ${formatNumber(review.top_theme.pct, 1)}%`}</strong>
        </div>
        <div className="longterm-count-row is-wide-label">
          <span>{`상위 밸류체인 ${review.top_value_chain.value_chain || "--"}`}</span>
          <strong>{`${formatInteger(review.top_value_chain.count)} / ${formatNumber(review.top_value_chain.pct, 1)}%`}</strong>
        </div>
      </div>
      {review.warnings.length ? (
        <div className="longterm-mini-list">
          {review.warnings.map((warning) => (
            <div key={warning} className="longterm-mini-row">
              <strong>경고</strong>
              <span>{portfolioWarningLabel[warning] || warning}</span>
            </div>
          ))}
        </div>
      ) : (
        <div className="longterm-mini-row">
          <span>포트폴리오 쏠림 경고가 없습니다.</span>
        </div>
      )}
    </section>
  );
}

export function ScenarioTab({ review }: { review: LongTermScenarioReview }) {
  return (
    <section className="longterm-review-section">
      <div className="longterm-policy-line">
        <StatusBadge tone="info">시나리오 점검</StatusBadge>
        <span>{`시나리오 ${formatInteger(review.scenarios.length)}`}</span>
      </div>
      {review.scenarios.slice(0, 2).map((scenario) => (
        <div key={scenario.scenario_id} className="longterm-mini-row">
          <strong>{scenario.label}</strong>
          <span>{`적격 ${formatInteger(scenario.eligible_count)} / 선택 ${formatInteger(scenario.selected_count)}`}</span>
        </div>
      ))}
    </section>
  );
}
