import { normalizePublicSignalRows } from "../adapters/publicReadModels";
import type { PublicSignalRow, PublicSnapshotMeta } from "../types/publicSignals";
import { formatInteger } from "../utils/formatters";

function countByState(rows: PublicSignalRow[], state: string) {
  return rows.filter((row) => row.signal_state === state).length;
}

export function SignalSnapshotStrip({
  rows,
  snapshotMeta,
}: {
  rows: Array<Partial<PublicSignalRow> & Pick<PublicSignalRow, "code" | "name" | "signal_state">>;
  snapshotMeta?: PublicSnapshotMeta | null;
}) {
  const normalizedRows = normalizePublicSignalRows(rows);
  const scanIsStale = Boolean(snapshotMeta?.snapshot_is_stale);
  const warningCount = countByState(normalizedRows, "BEARISH_WATCH") + countByState(normalizedRows, "BREAKDOWN");

  return (
    <p className="scanner-result-meta">
      <span>
        <strong>검색 결과</strong>{" "}
        {`${formatInteger(normalizedRows.length)}종목 · 상승 ${formatInteger(countByState(normalizedRows, "BULLISH_CANDIDATE"))} · 중립 ${formatInteger(countByState(normalizedRows, "NEUTRAL"))} · 주의 ${formatInteger(warningCount)}`}
      </span>
      {scanIsStale ? <span className="scanner-result-meta-status">지연 데이터</span> : null}
    </p>
  );
}
