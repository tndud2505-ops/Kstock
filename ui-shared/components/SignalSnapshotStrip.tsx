import { normalizePublicSignalRows } from "../adapters/publicReadModels";
import type { PublicSignalRow } from "../types/publicSignals";
import { formatDateTime, formatInteger, formatNumber } from "../utils/formatters";
import { formatPublicChartCondition } from "../utils/publicLabels";
import { StatusBadge } from "./StatusBadge";

function countByState(rows: PublicSignalRow[], state: string) {
  return rows.filter((row) => row.signal_state === state).length;
}

function toneForState(state: string): "positive" | "warning" | "danger" | "muted" | "info" {
  if (state === "BULLISH_CANDIDATE" || state === "BREAKDOWN" || state === "BEARISH_WATCH") return "info";
  return "muted";
}

function labelForState(state: string) {
  const labels: Record<string, string> = {
    BULLISH_CANDIDATE: "비교값 높음",
    NEUTRAL: "중립",
    BEARISH_WATCH: "비교값 낮음",
    BREAKDOWN: "범위 밖",
  };
  return labels[state] || state.replace(/_/g, " ");
}

function labelForPattern(pattern: string | null | undefined) {
  return pattern ? formatPublicChartCondition(pattern) || pattern.replace(/_/g, " ") : "차트 상태 미분류";
}

export function SignalSnapshotStrip({
  rows,
  contextLabel,
  topHrefBuilder,
}: {
  rows: Array<Partial<PublicSignalRow> & Pick<PublicSignalRow, "code" | "name" | "signal_state">>;
  contextLabel: string;
  topHrefBuilder?: (row: PublicSignalRow) => string;
}) {
  const normalizedRows = normalizePublicSignalRows(rows);
  const topRow =
    [...normalizedRows].sort((left, right) => {
      const leftScore = left.total_score ?? Number.NEGATIVE_INFINITY;
      const rightScore = right.total_score ?? Number.NEGATIVE_INFINITY;
      return rightScore - leftScore;
    })[0] || null;
  const scannedAt = normalizedRows.find((row) => row.scanned_at)?.scanned_at ?? null;

  return (
    <section className="shared-summary-strip">
      <div className="shared-summary-line">
        <StatusBadge tone="info">{contextLabel}</StatusBadge>
        <span>{`기준 ${formatDateTime(scannedAt)}`}</span>
        <span>{`종목 ${formatInteger(normalizedRows.length)}`}</span>
        <span>{`비교값 높음 ${formatInteger(countByState(normalizedRows, "BULLISH_CANDIDATE"))}`}</span>
        <span>{`중립 ${formatInteger(countByState(normalizedRows, "NEUTRAL"))}`}</span>
        <span>{`비교값 낮음 ${formatInteger(countByState(normalizedRows, "BEARISH_WATCH"))}`}</span>
        <span>{`범위 밖 ${formatInteger(countByState(normalizedRows, "BREAKDOWN"))}`}</span>
      </div>
      <div className="shared-summary-line">
        {topRow ? (
          <>
            <StatusBadge tone={toneForState(topRow.signal_state)}>{labelForState(topRow.signal_state)}</StatusBadge>
            {topHrefBuilder ? (
              <a href={topHrefBuilder(topRow)}>{`${topRow.code} ${topRow.name}`}</a>
            ) : (
              <strong>{`${topRow.code} ${topRow.name}`}</strong>
            )}
            <span>{`대표 필터값 ${formatNumber(topRow.total_score, 1)}`}</span>
            <span>{`대표 상태 ${labelForPattern(topRow.primary_chart_state || topRow.pattern_name)}`}</span>
          </>
        ) : (
          <>
            <StatusBadge tone="muted">비어 있음</StatusBadge>
            <span>아직 표시할 검색 자료가 없습니다.</span>
          </>
        )}
      </div>
    </section>
  );
}
