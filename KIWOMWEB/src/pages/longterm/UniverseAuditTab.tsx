import { StatusBadge } from "../../components/common/StatusBadge";
import type { LongTermUniverseAudit } from "../../types/longterm";
import { formatInteger } from "./longtermFormatters";
import { EmptyLine, ScoreBar } from "./LongTermSharedUi";

function formatAuditTime(value?: string | null) {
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

function readinessTone(value?: number | null): "positive" | "warning" | "danger" | "muted" | "info" {
  if (typeof value !== "number") return "muted";
  if (value >= 95) return "positive";
  if (value >= 80) return "info";
  if (value >= 60) return "warning";
  return "danger";
}

export function UniverseAuditTab({
  audit,
  error,
  joinReasonCodes,
  loading,
}: {
  audit?: LongTermUniverseAudit;
  error?: unknown;
  focusedLaneKey?: string | null;
  joinReasonCodes: (codes?: string[] | null, emptyLabel?: string) => string;
  loading: boolean;
}) {
  if (loading) {
    return <EmptyLine title="Loading manual universe audit" detail="Checking manual-universe integrity and daily-cache readiness." />;
  }
  if (error) {
    return <EmptyLine title="Failed to load manual universe audit" detail={(error as Error).message} />;
  }
  if (!audit) {
    return <EmptyLine title="No manual universe audit available" detail="Prepare the manual-universe cache before opening diagnostics." />;
  }

  const readiness = audit.current_universe.daily_cache_readiness;
  const missingGroups = Object.entries(audit.current_universe.missing_group_keys || {});
  const invalidGroups = Object.entries(audit.current_universe.invalid_group_keys || {});
  const duplicateCodes = audit.current_universe.duplicate_codes || [];
  const missingRequired = audit.current_universe.missing_required_fields || [];
  const groupCounts = Object.entries(audit.current_universe.group_counts || {});
  const dailyReasons = Object.entries(readiness?.reason_counts || {}).filter(([key]) => key !== "ready");
  const sampleUnready = (readiness?.sample_unready || []).slice(0, 8);

  return (
    <section className="longterm-review-shell">
      <header className="longterm-review-header">
        <div>
          <h2>Manual universe integrity audit</h2>
          <p>Long-term diagnostics now use the same live manual universe contract as scan, RS, CTX, recommendation, and trading.</p>
        </div>
        <div className="longterm-mini-list">
          <div className="longterm-mini-row">
            <strong>Policy</strong>
            <span>{audit.universe_policy}</span>
          </div>
          <div className="longterm-mini-row">
            <strong>Manual count</strong>
            <span>{formatInteger(audit.manual_universe_count || audit.current_universe.count)}</span>
          </div>
          <div className="longterm-mini-row">
            <strong>Last sync</strong>
            <span>{formatAuditTime(audit.last_manual_universe_sync_at || audit.generated_at)}</span>
          </div>
        </div>
      </header>

      <div className="longterm-review-grid">
        <section className="longterm-review-section">
          <h3>Integrity summary</h3>
          <div className="longterm-count-list">
            <div className="longterm-count-row is-wide-label">
              <span>Rows with group_key</span>
              <strong>{formatInteger(audit.current_universe.group_key_count)}</strong>
            </div>
            <div className="longterm-count-row is-wide-label">
              <span>Duplicate codes</span>
              <strong>{formatInteger(audit.integrity?.duplicate_code_count || 0)}</strong>
            </div>
            <div className="longterm-count-row is-wide-label">
              <span>Invalid group_key</span>
              <strong>{formatInteger(audit.integrity?.invalid_group_key_count || 0)}</strong>
            </div>
            <div className="longterm-count-row is-wide-label">
              <span>Missing required fields</span>
              <strong>{formatInteger(audit.integrity?.missing_required_field_count || 0)}</strong>
            </div>
            <div className="longterm-count-row is-wide-label">
              <span>Alias coverage</span>
              <StatusBadge tone={readinessTone(audit.current_universe.taxonomy_alias_coverage_pct)}>{`${Math.round(audit.current_universe.taxonomy_alias_coverage_pct)}%`}</StatusBadge>
            </div>
          </div>
        </section>

        <section className="longterm-review-section">
          <h3>Daily cache readiness</h3>
          {readiness ? (
            <>
              <div className="longterm-count-list">
                <div className="longterm-count-row is-wide-label">
                  <span>Ready names</span>
                  <ScoreBar value={readiness.ready_pct} tone={readiness.ready_pct >= 80 ? "good" : "warn"} />
                  <strong>{`${formatInteger(readiness.ready_count)} / ${formatInteger(readiness.total_count)}`}</strong>
                </div>
                <div className="longterm-count-row is-wide-label">
                  <span>Ready percent</span>
                  <StatusBadge tone={readinessTone(readiness.ready_pct)}>{`${Math.round(readiness.ready_pct)}%`}</StatusBadge>
                </div>
                <div className="longterm-count-row is-wide-label">
                  <span>Minimum bars</span>
                  <strong>{formatInteger(readiness.min_12m_bars)}</strong>
                </div>
              </div>
              {dailyReasons.length ? (
                <div className="longterm-mini-list">
                  {dailyReasons.map(([reason, count]) => (
                    <div key={reason} className="longterm-mini-row">
                      <strong>{reason}</strong>
                      <span>{formatInteger(count)}</span>
                    </div>
                  ))}
                </div>
              ) : (
                <div className="longterm-mini-row">
                  <span>Daily-cache readiness is complete for the manual universe.</span>
                </div>
              )}
            </>
          ) : (
            <div className="longterm-mini-row">
              <span>No daily-cache readiness summary is available.</span>
            </div>
          )}
        </section>

        <section className="longterm-review-section">
          <h3>Group distribution</h3>
          {groupCounts.length ? (
            <div className="longterm-count-list">
              {groupCounts.map(([groupKey, count]) => (
                <div key={groupKey} className="longterm-count-row is-wide-label">
                  <span>{groupKey}</span>
                  <strong>{formatInteger(count)}</strong>
                </div>
              ))}
            </div>
          ) : (
            <div className="longterm-mini-row">
              <span>No group counts are available.</span>
            </div>
          )}
        </section>

        <section className="longterm-review-section">
          <h3>Missing or invalid groups</h3>
          {missingGroups.length || invalidGroups.length ? (
            <div className="longterm-mini-list">
              {missingGroups.map(([groupKey, count]) => (
                <div key={`missing-${groupKey}`} className="longterm-mini-row">
                  <strong>{groupKey}</strong>
                  <span>{`missing or unsupported in ${formatInteger(count)} names`}</span>
                </div>
              ))}
              {invalidGroups.map(([groupKey, count]) => (
                <div key={`invalid-${groupKey}`} className="longterm-mini-row">
                  <strong>{groupKey}</strong>
                  <span>{`invalid group_key count ${formatInteger(count)}`}</span>
                </div>
              ))}
            </div>
          ) : (
            <div className="longterm-mini-row">
              <span>All manual-universe rows use allowed group keys.</span>
            </div>
          )}
        </section>

        <section className="longterm-review-section">
          <h3>Duplicate codes</h3>
          {duplicateCodes.length ? (
            <div className="longterm-mini-row">
              <span>{joinReasonCodes(duplicateCodes, "--")}</span>
            </div>
          ) : (
            <div className="longterm-mini-row">
              <span>No duplicate codes were found.</span>
            </div>
          )}
        </section>

        <section className="longterm-review-section">
          <h3>Missing required fields</h3>
          {missingRequired.length ? (
            <div className="longterm-mini-list">
              {missingRequired.map((item) => (
                <div key={`${item.code}-${item.name}`} className="longterm-mini-row">
                  <strong>{item.name || item.code || "unknown"}</strong>
                  <span>{item.code || "--"}</span>
                  <span>{joinReasonCodes(item.missing_fields, "--")}</span>
                </div>
              ))}
            </div>
          ) : (
            <div className="longterm-mini-row">
              <span>All required manual-universe fields are present.</span>
            </div>
          )}
        </section>

        <section className="longterm-review-section">
          <h3>Daily-cache unready sample</h3>
          {sampleUnready.length ? (
            <div className="longterm-mini-list">
              {sampleUnready.map((item) => (
                <div key={`${item.code}-${item.reason}`} className="longterm-mini-row">
                  <strong>{item.name || item.code}</strong>
                  <span>{`${item.code} - ${item.reason}`}</span>
                  <span>{`bars ${formatInteger(item.bar_count)}`}</span>
                </div>
              ))}
            </div>
          ) : (
            <div className="longterm-mini-row">
              <span>No unready daily-cache samples remain.</span>
            </div>
          )}
        </section>
      </div>
    </section>
  );
}
