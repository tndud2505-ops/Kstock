import { useDeferredValue, useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link, useSearchParams } from "react-router-dom";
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
import type { PublicLongTermCandidate } from "@shared/types/publicLongterm";
import { formatDateTime, formatInteger, formatNumber } from "@shared/utils/formatters";

const BUCKET_LABELS: Record<string, string> = {
  core_review: "Core",
  watch_review: "Watch",
  risk_review: "Risk",
  data_check: "Data check",
};

function formatBucketLabel(value: string | null | undefined) {
  if (!value) return "Research queue";
  return BUCKET_LABELS[value] || value;
}

function normalizeThemeKey(value: string | null | undefined) {
  return (value || "").trim().toLowerCase();
}

function readLongTermParam(value: string | null) {
  return value?.trim() || "all";
}

function buildLongTermViewHref(values: {
  query: string;
  reviewBucket: string;
  selectedTheme: string;
  industryFocus: string;
}) {
  const params = new URLSearchParams();
  const trimmedQuery = values.query.trim();
  if (trimmedQuery) params.set("q", trimmedQuery);
  if (values.reviewBucket !== "all") params.set("bucket", values.reviewBucket);
  if (values.selectedTheme !== "all") params.set("theme", values.selectedTheme);
  if (values.industryFocus !== "all") params.set("industry", values.industryFocus);
  const queryString = params.toString();
  return queryString ? `/longterm?${queryString}` : "/longterm";
}

function countByBucket(bucket: string, buckets: Array<string | null | undefined>) {
  return buckets.filter((item) => item === bucket).length;
}

function average(values: Array<number | null | undefined>) {
  const numbers = values.filter((value): value is number => typeof value === "number" && Number.isFinite(value));
  if (!numbers.length) return null;
  return numbers.reduce((sum, value) => sum + value, 0) / numbers.length;
}

function sortLongTermCandidates(candidates: PublicLongTermCandidate[]) {
  return [...candidates].sort((left, right) => {
    const scoreDelta = (right.longterm_score ?? Number.NEGATIVE_INFINITY) - (left.longterm_score ?? Number.NEGATIVE_INFINITY);
    if (scoreDelta !== 0) return scoreDelta;
    return left.code.localeCompare(right.code);
  });
}

export function LongTermPage() {
  const [searchParams] = useSearchParams();
  const [query, setQuery] = useState(() => searchParams.get("q") || searchParams.get("symbol") || "");
  const [reviewBucket, setReviewBucket] = useState(() => readLongTermParam(searchParams.get("bucket")));
  const [selectedTheme, setSelectedTheme] = useState(() => readLongTermParam(searchParams.get("theme")));
  const [industryFocus, setIndustryFocus] = useState(() => readLongTermParam(searchParams.get("industry")));
  const trimmedQuery = query.trim();
  const deferredQuery = useDeferredValue(trimmedQuery.toLowerCase());
  const boardQuery = useQuery({ queryKey: ["public", "longterm", "summary"], queryFn: fetchLongTermBoard });
  const taxonomyQuery = useQuery({ queryKey: ["public", "longterm", "taxonomy"], queryFn: fetchLongTermTaxonomy });
  const themeMapQuery = useQuery({ queryKey: ["public", "longterm", "theme-map"], queryFn: fetchLongTermThemeMap });
  const evidenceQuery = useQuery({ queryKey: ["public", "longterm", "evidence"], queryFn: fetchLongTermEvidence });
  const normalizedBoard = normalizePublicLongTermBoard(boardQuery.data);
  const normalizedTaxonomy = normalizePublicLongTermTaxonomy(taxonomyQuery.data);
  const normalizedThemeMap = normalizePublicLongTermThemeMap(themeMapQuery.data);
  const normalizedEvidence = normalizePublicLongTermEvidence(evidenceQuery.data);
  const selectedThemeKey = normalizeThemeKey(selectedTheme);

  const themeCandidateCounts = useMemo(() => {
    const counts = new Map<string, number>();
    (normalizedBoard.candidates || []).forEach((candidate) => {
      const linkedThemes = new Set((candidate.linked_themes || []).map(normalizeThemeKey).filter(Boolean));
      linkedThemes.forEach((themeKey) => counts.set(themeKey, (counts.get(themeKey) || 0) + 1));
    });
    return counts;
  }, [normalizedBoard.candidates]);

  const themeLabelById = useMemo(() => {
    const labels = new Map<string, string>();
    [...(normalizedBoard.themes || []), ...(normalizedThemeMap.themes || [])].forEach((theme) => {
      const key = normalizeThemeKey(theme.theme_id);
      if (key) labels.set(key, theme.theme_name || theme.theme_id);
    });
    return labels;
  }, [normalizedBoard.themes, normalizedThemeMap.themes]);

  const selectedThemeLabel = selectedTheme === "all" ? "All themes" : themeLabelById.get(selectedThemeKey) || selectedTheme;
  const selectedThemeLabelKey = normalizeThemeKey(selectedThemeLabel);

  const filteredBoard = useMemo(() => {
    const candidates = (normalizedBoard.candidates || []).filter((candidate) => {
      const matchesBucket = reviewBucket === "all" || candidate.review_bucket === reviewBucket;
      if (!matchesBucket) return false;
      const matchesIndustry = industryFocus === "all" || (candidate.industry || "Unclassified") === industryFocus;
      if (!matchesIndustry) return false;
      const matchesTheme =
        selectedTheme === "all" ||
        (candidate.linked_themes || []).some((theme) => {
          const themeKey = normalizeThemeKey(theme);
          return themeKey === selectedThemeKey || themeKey === selectedThemeLabelKey;
        });
      if (!matchesTheme) return false;
      if (!deferredQuery) return true;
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
    });

    return {
      ...normalizedBoard,
      candidates,
      themes: (normalizedBoard.themes || []).filter((theme) => {
        const matchesTheme =
          selectedTheme === "all" ||
          normalizeThemeKey(theme.theme_id) === selectedThemeKey ||
          normalizeThemeKey(theme.theme_name) === selectedThemeKey;
        if (!matchesTheme) return false;
        if (!deferredQuery) return true;
        const haystack = [theme.theme_id, theme.theme_name || "", theme.status || ""].join(" ").toLowerCase();
        return haystack.includes(deferredQuery);
      }),
    };
  }, [deferredQuery, industryFocus, normalizedBoard, reviewBucket, selectedTheme, selectedThemeKey, selectedThemeLabelKey]);

  const industryPulseRows = useMemo(
    () =>
      (normalizedBoard.candidates || []).filter((candidate) => {
        const matchesBucket = reviewBucket === "all" || candidate.review_bucket === reviewBucket;
        if (!matchesBucket) return false;
        const matchesTheme =
          selectedTheme === "all" ||
          (candidate.linked_themes || []).some((theme) => {
            const themeKey = normalizeThemeKey(theme);
            return themeKey === selectedThemeKey || themeKey === selectedThemeLabelKey;
          });
        if (!matchesTheme) return false;
        if (!deferredQuery) return true;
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
    [deferredQuery, normalizedBoard.candidates, reviewBucket, selectedTheme, selectedThemeKey, selectedThemeLabelKey],
  );

  const industryPulses = useMemo(() => {
    const groups = new Map<string, PublicLongTermCandidate[]>();
    industryPulseRows.forEach((candidate) => {
      const key = candidate.industry || "Unclassified";
      const groupRows = groups.get(key) || [];
      groupRows.push(candidate);
      groups.set(key, groupRows);
    });
    return Array.from(groups.entries())
      .map(([industry, candidates]) => {
        const sorted = sortLongTermCandidates(candidates);
        return {
          industry,
          count: candidates.length,
          coreCount: countByBucket("core_review", candidates.map((candidate) => candidate.review_bucket)),
          riskCount: countByBucket("risk_review", candidates.map((candidate) => candidate.review_bucket)),
          avgScore: average(candidates.map((candidate) => candidate.longterm_score)),
          leader: sorted[0] ?? null,
        };
      })
      .sort((left, right) => {
        const scoreDelta = (right.avgScore ?? Number.NEGATIVE_INFINITY) - (left.avgScore ?? Number.NEGATIVE_INFINITY);
        if (scoreDelta !== 0) return scoreDelta;
        return right.count - left.count;
      })
      .slice(0, 6);
  }, [industryPulseRows]);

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
    return themes.filter((theme) => {
      const matchesTheme =
        selectedTheme === "all" ||
        normalizeThemeKey(theme.theme_id) === selectedThemeKey ||
        normalizeThemeKey(theme.theme_name) === selectedThemeKey;
      if (!matchesTheme) return false;
      if (!deferredQuery) return true;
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
  }, [deferredQuery, normalizedThemeMap.themes, selectedTheme, selectedThemeKey]);

  const buckets = (normalizedBoard.candidates || []).map((candidate) => candidate.review_bucket);
  const bucketTabs = [
    { value: "all", label: "All", count: normalizedBoard.candidates?.length ?? 0 },
    ...Array.from(new Set(buckets.filter(Boolean) as string[])).map((bucket) => ({
      value: bucket,
      label: BUCKET_LABELS[bucket] || bucket,
      count: countByBucket(bucket, buckets),
    })),
  ];
  const mappedThemeFocusTabs = (normalizedThemeMap.themes || []).map((theme) => {
    const key = normalizeThemeKey(theme.theme_id);
    return {
      value: theme.theme_id,
      label: theme.theme_name || theme.theme_id,
      count: themeCandidateCounts.get(key) ?? theme.linked_candidate_count ?? theme.candidate_count ?? 0,
    };
  });
  const nonEmptyThemeFocusTabs = mappedThemeFocusTabs.filter((tab) => tab.count > 0);
  const themeFocusTabs = [
    { value: "all", label: "All themes", count: normalizedBoard.candidates?.length ?? 0 },
    ...(nonEmptyThemeFocusTabs.length ? nonEmptyThemeFocusTabs : mappedThemeFocusTabs).slice(0, FREE_PREVIEW_LIMITS.longTermThemes),
  ];
  const leadingCandidate = filteredBoard.candidates?.[0] ?? normalizedBoard.candidates?.[0] ?? null;
  const leadingCandidateThemes = (leadingCandidate?.linked_themes || []).filter(Boolean).slice(0, 4);
  const visibleCandidateCount = Math.min(filteredBoard.candidates?.length ?? 0, FREE_PREVIEW_LIMITS.longTermCandidates);
  const hiddenCandidateCount = Math.max((filteredBoard.candidates?.length ?? 0) - visibleCandidateCount, 0);
  const activeFilterChips = [
    reviewBucket !== "all" ? { key: "bucket", label: `Bucket: ${BUCKET_LABELS[reviewBucket] || reviewBucket}`, clear: () => setReviewBucket("all") } : null,
    selectedTheme !== "all" ? { key: "theme", label: `Theme: ${selectedThemeLabel}`, clear: () => setSelectedTheme("all") } : null,
    industryFocus !== "all" ? { key: "industry", label: `Industry: ${industryFocus}`, clear: () => setIndustryFocus("all") } : null,
    trimmedQuery ? { key: "query", label: `Search: ${trimmedQuery}`, clear: () => setQuery("") } : null,
  ].filter(Boolean) as Array<{ key: string; label: string; clear: () => void }>;
  const currentLongTermViewHref = buildLongTermViewHref({ query, reviewBucket, selectedTheme, industryFocus });
  const clearAllFilters = () => {
    setReviewBucket("all");
    setSelectedTheme("all");
    setIndustryFocus("all");
    setQuery("");
  };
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
        <section className="operator-compare-strip" aria-label="Research queue">
          <div>
            <p className="eyebrow">Research queue</p>
            <strong>{leadingCandidate ? `${leadingCandidate.name || leadingCandidate.code} leads the current view` : "No active candidate"}</strong>
            <span>{leadingCandidate ? `${leadingCandidate.code} - score ${formatNumber(leadingCandidate.longterm_score, 1)}` : "Change filters to build a research queue."}</span>
          </div>
          <div>
            <p className="eyebrow">Preview depth</p>
            <strong>{`${formatInteger(visibleCandidateCount)} / ${formatInteger(filteredBoard.candidates?.length ?? 0)}`}</strong>
            <span>{hiddenCandidateCount ? `${formatInteger(hiddenCandidateCount)} candidates remain behind preview depth` : "All matching preview candidates are visible."}</span>
          </div>
          <div>
            <p className="eyebrow">Boundary</p>
            <strong>Research-only</strong>
            <span>No account, order, or automation controls.</span>
          </div>
        </section>

        <div className="segmented-row" aria-label="Review bucket tabs">
          {bucketTabs.map((tab) => (
            <button
              key={tab.value}
              type="button"
              className={reviewBucket === tab.value ? "is-active" : ""}
              onClick={() => setReviewBucket(tab.value)}
            >
              <span>{tab.label}</span>
              <strong>{formatInteger(tab.count)}</strong>
            </button>
          ))}
        </div>

        <div className="segmented-row segmented-row-secondary" aria-label="Theme focus">
          {themeFocusTabs.map((tab) => (
            <button
              key={tab.value}
              type="button"
              className={selectedTheme === tab.value ? "is-active" : ""}
              onClick={() => setSelectedTheme(tab.value)}
            >
              <span>{tab.label}</span>
              <strong>{formatInteger(tab.count)}</strong>
            </button>
          ))}
        </div>

        <section className="group-pulse" aria-label="Industry pulse">
          <div className="group-pulse-header">
            <div>
              <p className="eyebrow">Industry pulse</p>
              <strong>{industryPulses.length ? "Current-view industry leaders" : "No industry pulse in this view"}</strong>
            </div>
            <span>{industryFocus === "all" ? "Click an industry to focus candidates" : `Focused ${industryFocus}`}</span>
          </div>
          {industryPulses.length ? (
            <div className="group-pulse-list">
              {industryPulses.map((pulse) => (
                <button
                  key={pulse.industry}
                  type="button"
                  className={industryFocus === pulse.industry ? "is-active" : ""}
                  onClick={() => setIndustryFocus(industryFocus === pulse.industry ? "all" : pulse.industry)}
                >
                  <strong>{pulse.industry}</strong>
                  <span>{`${formatInteger(pulse.count)} candidates - core ${formatInteger(pulse.coreCount)} - risk ${formatInteger(pulse.riskCount)}`}</span>
                  <span>{`Avg score ${formatNumber(pulse.avgScore, 1)}`}</span>
                  <span>{pulse.leader ? `Leader ${pulse.leader.name || pulse.leader.code}` : "No leader"}</span>
                </button>
              ))}
            </div>
          ) : (
            <div className="group-pulse-empty">No industry rows match the current public filters.</div>
          )}
        </section>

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

        {activeFilterChips.length ? (
          <div className="filter-chip-row" aria-label="Active long-term filters">
            {activeFilterChips.map((chip) => (
              <button key={chip.key} type="button" onClick={chip.clear}>
                {chip.label}
              </button>
            ))}
            <button type="button" className="clear-chip" onClick={clearAllFilters}>
              Clear all
            </button>
          </div>
        ) : null}

        <div className="share-view-strip" aria-label="Share long-term view">
          <div>
            <span>Share research view</span>
            <strong>{activeFilterChips.length ? `${formatInteger(activeFilterChips.length)} active filters` : "Base long-term board"}</strong>
          </div>
          <input readOnly value={currentLongTermViewHref} aria-label="Current long-term view link" />
          <Link to={currentLongTermViewHref}>Open link</Link>
        </div>

        <div className="subrail">
          <span>{`Strategy ${normalizedBoard.strategy_scope || "longterm_research_only"}`}</span>
          <span>{`Theme ${selectedThemeLabel}`}</span>
          <span>{`Freshness ${normalizedBoard.freshness_status || "snapshot_only"}`}</span>
          <span>{`Updated ${formatDateTime(normalizedBoard.updated_at)}`}</span>
          <span>{normalizedBoard.autotrade_eligible ? "Operator-linked only" : "Execution disconnected"}</span>
        </div>

        {leadingCandidate ? (
          <section className="longterm-candidate-focus" aria-label="Candidate focus">
            <div className="longterm-candidate-header">
              <div>
                <p className="eyebrow">Candidate focus</p>
                <strong>{`${leadingCandidate.name || leadingCandidate.code} is the current research anchor`}</strong>
              </div>
              <div className="longterm-candidate-actions">
                <Link to={`/stocks/${leadingCandidate.code}`}>Open stock detail</Link>
                <Link to={`/scanner?q=${encodeURIComponent(leadingCandidate.code)}`}>Open scanner match</Link>
              </div>
            </div>
            <div className="longterm-candidate-summary">
              <div>
                <span>Board rank</span>
                <strong>{formatInteger(leadingCandidate.rank)}</strong>
              </div>
              <div>
                <span>Review bucket</span>
                <strong>{formatBucketLabel(leadingCandidate.review_bucket)}</strong>
              </div>
              <div>
                <span>Long-term score</span>
                <strong>{formatNumber(leadingCandidate.longterm_score, 1)}</strong>
              </div>
              <div>
                <span>Industry</span>
                <strong>{leadingCandidate.industry || "--"}</strong>
              </div>
            </div>
            <div className="longterm-theme-actions">
              <span>{leadingCandidateThemes.length ? "Explore related themes" : "No public theme tags for this candidate"}</span>
              <div>
                {leadingCandidateThemes.map((theme) => (
                  <button
                    key={`${leadingCandidate.code}-${theme}`}
                    type="button"
                    onClick={() => {
                      setSelectedTheme(theme);
                      setIndustryFocus("all");
                      setQuery("");
                    }}
                  >
                    {themeLabelById.get(normalizeThemeKey(theme)) || theme}
                  </button>
                ))}
              </div>
            </div>
          </section>
        ) : null}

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
                      <td>
                        <div className="table-primary-cell">
                          <strong>{industry.industry}</strong>
                          <button
                            type="button"
                            className="inline-text-button"
                            onClick={() => {
                              setIndustryFocus(industry.industry);
                              setSelectedTheme("all");
                              setQuery("");
                            }}
                          >
                            Focus industry
                          </button>
                        </div>
                      </td>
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
                        <button type="button" className="inline-text-button" onClick={() => setSelectedTheme(theme.theme_id)}>
                          {selectedTheme === theme.theme_id ? "Focused" : "Focus theme"}
                        </button>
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
