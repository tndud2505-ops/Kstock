import { normalizePublicSignalRows } from "../adapters/publicReadModels";
import type { PublicSignalRow, PublicSnapshotMeta } from "../types/publicSignals";
import { formatDateTime, formatInteger } from "../utils/formatters";

function countByState(rows: PublicSignalRow[], state: string) {
  return rows.filter((row) => row.signal_state === state).length;
}

export function SignalSnapshotStrip({
  rows,
  snapshotMeta,
  contextLabel,
}: {
  rows: Array<Partial<PublicSignalRow> & Pick<PublicSignalRow, "code" | "name" | "signal_state">>;
  snapshotMeta?: PublicSnapshotMeta | null;
  contextLabel: string;
}) {
  const normalizedRows = normalizePublicSignalRows(rows);
  const scannedAt = snapshotMeta?.scanned_at ?? normalizedRows.find((row) => row.scanned_at)?.scanned_at ?? null;
  const isLoading = contextLabel === "불러오는 중";
  const scanIsStale = Boolean(snapshotMeta?.snapshot_is_stale);
  const warningCount = countByState(normalizedRows, "BEARISH_WATCH") + countByState(normalizedRows, "BREAKDOWN");
  const scannedAtLabel = scannedAt ? formatDateTime(scannedAt) : isLoading ? "확인 중" : "기록 없음";

  return (
    <p className="scanner-result-meta">
      <span>
        <strong>검색 결과</strong>{" "}
        {`${formatInteger(normalizedRows.length)}종목 · 상승 ${formatInteger(countByState(normalizedRows, "BULLISH_CANDIDATE"))} · 중립 ${formatInteger(countByState(normalizedRows, "NEUTRAL"))} · 주의 ${formatInteger(warningCount)}`}
      </span>
      <span className="scanner-result-meta-scan">
        <strong>스캔</strong> {scannedAtLabel}
        {scanIsStale ? <span> · 지연 데이터</span> : null}
      </span>
    </p>
  );
}
