import { useDeferredValue, useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { fetchLongTermBoard, fetchLongTermEvidence, fetchLongTermTaxonomy, fetchLongTermThemeMap } from "../api/longtermApi";
import { LockedFeaturePanel } from "../components/LockedFeaturePanel";
import { PreviewLimitBanner } from "../components/PreviewLimitBanner";
import { UpgradePrompt } from "../components/UpgradePrompt";
import { FREE_PREVIEW_LIMITS } from "../config/monetization";
import { LongTermPublicOverview } from "@shared/components/LongTermPublicOverview";
import { Panel } from "@shared/components/Panel";
import { StatusBadge } from "@shared/components/StatusBadge";
import {
  normalizePublicLongTermBoard,
  normalizePublicLongTermEvidence,
  normalizePublicLongTermTaxonomy,
  normalizePublicLongTermThemeMap,
} from "@shared/adapters/publicReadModels";
import { formatDateTime, formatInteger } from "@shared/utils/formatters";

function countByBucket(bucket: string, buckets: Array<string | null | undefined>) {
  return buckets.filter((item) => item === bucket).length;
}

export function LongTermPage() {
  const [query, setQuery] = useState("");
  const deferredQuery = useDeferredValue(query.trim().toLowerCase());
  const boardQuery = useQuery({ queryKey: ["public", "longterm", "summary"], queryFn: fetchLongTermBoard });
  const taxonomyQuery = useQuery({ queryKey: ["public", "longterm", "taxonomy"], queryFn: fetchLongTermTaxonomy });
  const themeMapQuery = useQuery({ queryKey: ["public", "longterm", "theme-map"], queryFn: fetchLongTermThemeMap });
  const evidenceQuery = useQuery({ queryKey: ["public", "longterm", "evidence"], queryFn: fetchLongTermEvidence });
  const normalizedBoard = normalizePublicLongTermBoard(boardQuery.data);
  const normalizedTaxonomy = normalizePublicLongTermTaxonomy(taxonomyQuery.data);
  const normalizedThemeMap = normalizePublicLongTermThemeMap(themeMapQuery.data);
  const normalizedEvidence = normalizePublicLongTermEvidence(evidenceQuery.data);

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

  const filteredIndustries = useMemo(() => {
    const industries = normalizedTaxonomy.industries || [];
    if (!deferredQuery) return industries;
    return industries.filter((industry) => {
      const haystack = [industry.industry, ...(industry.sub_industries || [])].join(" ").toLowerCase();
      return haystack.includes(deferredQuery);
    });
  }, [deferredQuery, normalizedTaxonomy.industries]);

  const filteredThemes = useMemo(() => {
    const themes = normalizedThemeMap.themes || [];
    if (!deferredQuery) return themes;
    return themes.filter((theme) => {
      const haystack = [
        theme.theme_id,
        theme.theme_name || "",
        theme.status || "",
        theme.reason || "",
        ...(theme.sample_candidates || []).flatMap((candidate) => [candidate.code, candidate.name]),
      ]
        .join(" ")
        .toLowerCase();
      return haystack.includes(deferredQuery);
    });
  }, [deferredQuery, normalizedThemeMap.themes]);

  const buckets = (normalizedBoard.candidates || []).map((candidate) => candidate.review_bucket);
  const visibleIndustries = filteredIndustries.slice(0, FREE_PREVIEW_LIMITS.industryRows);
  const visibleThemes = filteredThemes.slice(0, FREE_PREVIEW_LIMITS.themeRows);

  return (
    <div className="page-grid">
      <section className="page-intro">
        <div>
          <p className="eyebrow">Long-term Analyzer</p>
          <h2>Research-first board for slower conviction work</h2>
          <p className="page-copy">Use the free preview to inspect candidate buckets, industries, and themes. Pro is where the broader taxonomy and deeper review context open up.</p>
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
          candidateLimit={FREE_PREVIEW_LIMITS.longTermCandidates}
          themeLimit={FREE_PREVIEW_LIMITS.longTermThemes}
          emptyTitle="No long-term public snapshot yet"
          emptyDescription="This public page only exposes the read-only long-term subset."
        />
        <LockedFeaturePanel
          title="Pro opens the deeper research stack"
          description="The free layer shows enough to review direction. Pro is for longer sessions and wider board coverage."
          features={[
            "More candidate rows per review bucket",
            "Broader taxonomy and theme cross-links",
            "Deeper research evidence context",
          ]}
        />
      </Panel>

      <div className="page-split-grid">
        <Panel
          title="Industry taxonomy"
          subtitle={normalizedTaxonomy.updated_at ? `Updated ${formatDateTime(normalizedTaxonomy.updated_at)}` : "Industry clustering from the public long-term board"}
          actions={<StatusBadge tone="info">{`${formatInteger(filteredIndustries.length)} industries`}</StatusBadge>}
        >
          <div className="subrail">
            <span>{`Visible ${formatInteger(visibleIndustries.length)} of ${formatInteger(filteredIndustries.length)}`}</span>
            <span>{`Snapshot ${formatDateTime(normalizedTaxonomy.snapshot_scanned_at)}`}</span>
          </div>
          <div className="table-shell">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Industry</th>
                  <th>Candidates</th>
                  <th>Sub industries</th>
                </tr>
              </thead>
              <tbody>
                {visibleIndustries.length ? (
                  visibleIndustries.map((industry) => (
                    <tr key={industry.industry}>
                      <td>{industry.industry}</td>
                      <td>{formatInteger(industry.candidate_count)}</td>
                      <td>{industry.sub_industries.length ? industry.sub_industries.join(", ") : "Unclassified"}</td>
                    </tr>
                  ))
                ) : (
                  <tr>
                    <td colSpan={3} className="table-empty-cell">
                      No industry rows in the current public snapshot.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
          <PreviewLimitBanner
            visibleCount={visibleIndustries.length}
            totalCount={filteredIndustries.length}
            label="Industry preview limit"
          />
        </Panel>

        <Panel
          title="Research evidence"
          subtitle={normalizedEvidence.updated_at ? `Updated ${formatDateTime(normalizedEvidence.updated_at)}` : "Review bucket counts and scoring readiness"}
          actions={<StatusBadge tone="info">{`${formatInteger(normalizedEvidence.counts?.candidates ?? 0)} tracked`}</StatusBadge>}
        >
          <div className="metrics-grid">
            {(normalizedEvidence.groups || []).map((group) => (
                <div className="shared-preview-card" key={group.key}>
                  <div>
                  <strong>{group.label}</strong>
                  <p>{group.key.split("_").join(" ")}</p>
                  </div>
                <div className="shared-preview-score">
                  <strong>{formatInteger(group.count)}</strong>
                </div>
              </div>
            ))}
          </div>
        </Panel>
      </div>

      <Panel
        title="Theme map"
        subtitle={normalizedThemeMap.updated_at ? `Updated ${formatDateTime(normalizedThemeMap.updated_at)}` : "Themes linked to candidate samples"}
        actions={<StatusBadge tone="info">{`${formatInteger(filteredThemes.length)} themes`}</StatusBadge>}
      >
        <div className="subrail">
          <span>{`Visible ${formatInteger(visibleThemes.length)} of ${formatInteger(filteredThemes.length)}`}</span>
          <span>{`Search ${deferredQuery ? "filtered" : "all themes"}`}</span>
          <span>{`Snapshot ${formatDateTime(normalizedThemeMap.snapshot_scanned_at)}`}</span>
        </div>
        <div className="table-shell">
          <table className="data-table">
            <thead>
              <tr>
                <th>Theme</th>
                <th>Status</th>
                <th>Linked</th>
                <th>Sample candidates</th>
              </tr>
            </thead>
            <tbody>
              {visibleThemes.length ? (
                visibleThemes.map((theme) => (
                  <tr key={theme.theme_id}>
                    <td>
                      <div className="table-primary-cell">
                        <strong>{theme.theme_name || theme.theme_id}</strong>
                        <span>{theme.theme_id}</span>
                      </div>
                    </td>
                    <td>{theme.status || "pending"}</td>
                    <td>{formatInteger(theme.linked_candidate_count ?? theme.candidate_count ?? 0)}</td>
                    <td>
                      <div className="inline-link-list">
                        {(theme.sample_candidates || []).length ? (
                          theme.sample_candidates?.slice(0, 4).map((candidate) => (
                            <Link key={`${theme.theme_id}-${candidate.code}`} to={`/stocks/${candidate.code}`}>
                              {candidate.name || candidate.code}
                            </Link>
                          ))
                        ) : (
                          <span>No linked public sample</span>
                        )}
                      </div>
                    </td>
                  </tr>
                ))
              ) : (
                <tr>
                  <td colSpan={4} className="table-empty-cell">
                    No theme rows in the current public snapshot.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
        <PreviewLimitBanner visibleCount={visibleThemes.length} totalCount={filteredThemes.length} label="Theme preview limit" />
      </Panel>

      <UpgradePrompt
        title="Unlock the full long-term analyzer"
        description="Use Pro when the preview stops being enough and you want broader theme coverage, richer taxonomy, and longer review sessions."
        bullets={["Full candidate depth", "Expanded industry/theme coverage", "Deeper evidence review"]}
      />
    </div>
  );
}
