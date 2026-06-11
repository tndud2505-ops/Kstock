import { useDeferredValue, useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { fetchLongTermBoard } from "../api/longtermApi";
import { LongTermPublicOverview } from "@shared/components/LongTermPublicOverview";
import { Panel } from "@shared/components/Panel";
import { StatusBadge } from "@shared/components/StatusBadge";
import { normalizePublicLongTermBoard } from "@shared/adapters/publicReadModels";
import { formatDateTime, formatInteger } from "@shared/utils/formatters";

function countByBucket(bucket: string, buckets: Array<string | null | undefined>) {
  return buckets.filter((item) => item === bucket).length;
}

export function LongTermPage() {
  const [query, setQuery] = useState("");
  const deferredQuery = useDeferredValue(query.trim().toLowerCase());
  const boardQuery = useQuery({ queryKey: ["public", "longterm", "summary"], queryFn: fetchLongTermBoard });
  const normalizedBoard = normalizePublicLongTermBoard(boardQuery.data);

  const filteredBoard = useMemo(() => {
    if (!deferredQuery) return normalizedBoard;
    return {
      ...normalizedBoard,
      candidates: (normalizedBoard.candidates || []).filter((candidate) => {
        const haystack = [
          candidate.code,
          candidate.name,
          candidate.industry || "",
          candidate.sub_industry || "",
          ...(candidate.linked_themes || []),
          candidate.review_bucket || "",
        ]
          .join(" ")
          .toLowerCase();
        return haystack.includes(deferredQuery);
      }),
      themes: (normalizedBoard.themes || []).filter((theme) => {
        const haystack = [theme.theme_id, theme.theme_name || "", theme.status || ""].join(" ").toLowerCase();
        return haystack.includes(deferredQuery);
      }),
    };
  }, [deferredQuery, normalizedBoard]);

  const buckets = (normalizedBoard.candidates || []).map((candidate) => candidate.review_bucket);

  return (
    <div className="page-grid">
      <section className="page-intro">
        <div>
          <p className="eyebrow">Long-term research</p>
          <h2>Review-first industry board</h2>
          <p className="page-copy">Research-only candidates, theme clusters, and freshness signals separated from execution.</p>
        </div>
        <div className="hero-stats" aria-label="Long-term summary">
          <div>
            <span>Candidates</span>
            <strong>{formatInteger(normalizedBoard.candidates?.length ?? 0)}</strong>
          </div>
          <div>
            <span>Themes</span>
            <strong>{formatInteger(normalizedBoard.themes?.length ?? 0)}</strong>
          </div>
          <div>
            <span>Core review</span>
            <strong>{formatInteger(countByBucket("core_review", buckets))}</strong>
          </div>
          <div>
            <span>Risk review</span>
            <strong>{formatInteger(countByBucket("risk_review", buckets))}</strong>
          </div>
        </div>
      </section>

      <Panel
        title="Long-term analyzer"
        subtitle={normalizedBoard.snapshot_scanned_at ? `Snapshot ${formatDateTime(normalizedBoard.snapshot_scanned_at)}` : "Waiting for long-term snapshot"}
        actions={<StatusBadge tone={normalizedBoard.research_only ? "info" : "warning"}>{normalizedBoard.research_only ? "Research-only boundary" : "Review boundary"}</StatusBadge>}
      >
        <div className="toolbar-grid toolbar-grid-compact">
          <label className="field-block field-block-wide">
            <span>Search</span>
            <input
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              placeholder="Code, name, theme, review bucket"
              aria-label="Search long-term board"
            />
          </label>
        </div>

        <div className="subrail">
          <span>{`Strategy ${normalizedBoard.strategy_scope || "longterm_research_only"}`}</span>
          <span>{`Freshness ${normalizedBoard.freshness_status || "snapshot_only"}`}</span>
          <span>{`Updated ${formatDateTime(normalizedBoard.updated_at)}`}</span>
          <span>{normalizedBoard.autotrade_eligible ? "Operator-linked only" : "Execution disconnected"}</span>
        </div>

        <LongTermPublicOverview
          board={filteredBoard}
          contextLabel="Public research snapshot"
          candidateHrefBuilder={(candidate) => `/stocks/${candidate.code}`}
          candidateLimit={12}
          themeLimit={10}
          emptyTitle="No long-term public snapshot yet"
          emptyDescription="This public page only exposes the read-only long-term subset."
        />
      </Panel>
    </div>
  );
}
