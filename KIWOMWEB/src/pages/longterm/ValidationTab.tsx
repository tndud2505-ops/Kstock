import type { ReactNode } from "react";
import type { LongTermBoard, LongTermPaperValidationGate, LongTermReviewDelta, LongTermReviewEntry } from "../../types/longterm";

type ValidationTabProps = {
  board?: LongTermBoard;
  CaptureReadinessStatus: (props: { board?: LongTermBoard }) => JSX.Element | null;
  capturing: boolean;
  EmptyLine: (props: { title: string; detail: string }) => JSX.Element;
  HorizonOutcomeCell: (props: { horizon?: any }) => JSX.Element;
  loading: boolean;
  onCapture: () => void;
  OutcomeSegmentPanel: (props: { title: string; segment_outcomes?: Record<string, any> }) => JSX.Element | null;
  PaperValidationGatePanel: (props: { gate?: LongTermPaperValidationGate }) => JSX.Element;
  portfolioWarningLabel: Record<string, string>;
  ReviewBenchmarkStatus: (props: { readiness?: any }) => JSX.Element | null;
  ReviewDeltaPanel: (props: { delta?: LongTermReviewDelta }) => JSX.Element | null;
  reviews: LongTermReviewEntry[];
  StatusBadge: (props: { tone: "positive" | "warning" | "danger" | "muted" | "info"; children: ReactNode }) => JSX.Element;
  validationGate?: LongTermPaperValidationGate;
  delta?: LongTermReviewDelta;
  formatDateTime: (value?: string | null) => string;
  formatInteger: (value: number | null | undefined) => string;
};

export function ValidationTab({
  board,
  CaptureReadinessStatus,
  capturing,
  delta,
  EmptyLine,
  formatDateTime,
  formatInteger,
  HorizonOutcomeCell,
  loading,
  onCapture,
  OutcomeSegmentPanel,
  PaperValidationGatePanel,
  portfolioWarningLabel,
  ReviewBenchmarkStatus,
  ReviewDeltaPanel,
  reviews,
  StatusBadge,
  validationGate,
}: ValidationTabProps) {
  const needsBaselineCapture = validationGate?.promotion_status === "collect_monthly_baselines";
  const baselineCount = validationGate?.metrics?.baseline_count || 0;
  const baselineMinimum = validationGate?.policy?.min_monthly_baselines || 0;
  const captureProgressLabel = needsBaselineCapture
    ? baselineCount <= 0
      ? "첫 월간 기준선 수집이 아직 필요합니다."
      : baselineMinimum && baselineCount < baselineMinimum
        ? `월간 기준선 ${formatInteger(baselineCount)} / ${formatInteger(baselineMinimum)}`
        : "월간 기준선 보강 진행 중"
    : null;
  const captureActionHint = needsBaselineCapture ? validationGate?.next_actions?.[0] : null;
  const latestOutcomeCohorts = reviews[0]?.outcome?.cohorts;

  return (
    <section className="longterm-tab-panel">
      <div className="longterm-policy-line">
        <StatusBadge tone="info">성과 추적</StatusBadge>
        <StatusBadge tone="muted">모의 검증 전용</StatusBadge>
        <span>월간 기준선을 쌓고 1개월 / 3개월 / 6개월 성과를 기준지표와 비교합니다.</span>
        {captureProgressLabel ? <StatusBadge tone="warning">{captureProgressLabel}</StatusBadge> : null}
        <button className="soft-button" type="button" onClick={onCapture} disabled={capturing}>
          {capturing ? "수집 중..." : "월간 검토 수집"}
        </button>
        <CaptureReadinessStatus board={board} />
        {captureActionHint ? <span>{captureActionHint}</span> : null}
      </div>

      <PaperValidationGatePanel gate={validationGate} />
      <OutcomeSegmentPanel title="현재 게이트 기준 선행 성과" segment_outcomes={validationGate?.segment_outcomes} />
      <OutcomeSegmentPanel title="최근 검토 코호트" segment_outcomes={latestOutcomeCohorts} />
      <ReviewDeltaPanel delta={delta} />

      {loading ? <EmptyLine title="검토 이력 불러오는 중" detail="월간 스냅샷과 기준지표 준비 상태를 확인하고 있습니다." /> : null}
      {!loading && !reviews.length ? <EmptyLine title="검토 이력이 아직 없습니다" detail="첫 월간 검토를 수집하면 1개월 / 3개월 / 6개월 추적을 시작할 수 있습니다." /> : null}

      {reviews.length ? (
        <div className="table-shell longterm-table-shell">
          <table className="longterm-table longterm-review-history-table">
            <thead>
              <tr>
                <th>검토 월</th>
                <th>후보 수</th>
                <th>경고</th>
                <th>1m</th>
                <th>3m</th>
                <th>6m</th>
                <th>상태</th>
              </tr>
            </thead>
            <tbody>
              {reviews.map((review) => {
                const outcome = review.outcome;
                const h1 = outcome?.horizons?.["1m"];
                const h3 = outcome?.horizons?.["3m"];
                const h6 = outcome?.horizons?.["6m"];

                return (
                  <tr key={review.review_id}>
                    <td>
                      <strong>{review.review_month}</strong>
                      <span>{formatDateTime(review.created_at)}</span>
                    </td>
                    <td>
                      <strong>{formatInteger(review.candidate_count)}</strong>
                      {review.outcome_excluded_count ? <span>{`제외 ${formatInteger(review.outcome_excluded_count)}`}</span> : null}
                    </td>
                    <td>
                      {review.warnings.length
                        ? review.warnings
                            .map((warning) => portfolioWarningLabel[warning] || (warning === "no_score_input_evidence" ? "점수 입력 근거 부족" : warning))
                            .join(", ")
                        : "없음"}
                    </td>
                    <td>
                      <HorizonOutcomeCell horizon={h1} />
                    </td>
                    <td>
                      <HorizonOutcomeCell horizon={h3} />
                    </td>
                    <td>
                      <HorizonOutcomeCell horizon={h6} />
                    </td>
                    <td>
                      <StatusBadge tone={review.order_enabled || review.autotrade_eligible ? "danger" : "muted"}>
                        {review.order_enabled || review.autotrade_eligible ? "실행 연결 확인 필요" : "주문 분리"}
                      </StatusBadge>
                      <ReviewBenchmarkStatus readiness={review.benchmark_readiness} />
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      ) : null}
    </section>
  );
}
