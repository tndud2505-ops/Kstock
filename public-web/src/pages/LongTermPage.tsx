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
  formatPublicCategoryLabel,
  normalizePublicLongTermBoard,
  normalizePublicLongTermEvidence,
  normalizePublicLongTermTaxonomy,
  normalizePublicLongTermThemeMap,
} from "@shared/adapters/publicReadModels";
import type { PublicLongTermCandidate } from "@shared/types/publicLongterm";
import { formatDateTime, formatInteger, formatNumber } from "@shared/utils/formatters";

const BUCKET_LABELS: Record<string, string> = {
  core_review: "주요 흐름",
  watch_review: "관찰",
  risk_review: "주의",
  data_check: "데이터 확인",
  low_priority: "낮은 우선순위",
};

function formatBucketLabel(value: string | null | undefined) {
  if (!value) return "분류 없음";
  return BUCKET_LABELS[value] || value;
}

function formatFreshnessLabel(value: string | null | undefined) {
  const labels: Record<string, string> = {
    fresh: "최신",
    cached_snapshot: "저장 데이터",
    snapshot_only: "저장 데이터",
    stale: "업데이트 확인 중",
  };
  return labels[value || ""] || value || "저장 데이터";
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

  const selectedThemeLabel = selectedTheme === "all" ? "전체 테마" : themeLabelById.get(selectedThemeKey) || selectedTheme;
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
    { value: "all", label: "전체", count: normalizedBoard.candidates?.length ?? 0 },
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
    { value: "all", label: "전체 테마", count: normalizedBoard.candidates?.length ?? 0 },
    ...(nonEmptyThemeFocusTabs.length ? nonEmptyThemeFocusTabs : mappedThemeFocusTabs).slice(0, FREE_PREVIEW_LIMITS.longTermThemes),
  ];
  const leadingCandidate = filteredBoard.candidates?.[0] ?? normalizedBoard.candidates?.[0] ?? null;
  const leadingCandidateThemes = (leadingCandidate?.linked_themes || []).filter(Boolean).slice(0, 4);
  const visibleCandidateCount = Math.min(filteredBoard.candidates?.length ?? 0, FREE_PREVIEW_LIMITS.longTermCandidates);
  const hiddenCandidateCount = Math.max((filteredBoard.candidates?.length ?? 0) - visibleCandidateCount, 0);
  const activeFilterChips = [
    reviewBucket !== "all" ? { key: "bucket", label: `구간: ${BUCKET_LABELS[reviewBucket] || reviewBucket}`, clear: () => setReviewBucket("all") } : null,
    selectedTheme !== "all" ? { key: "theme", label: `테마: ${selectedThemeLabel}`, clear: () => setSelectedTheme("all") } : null,
    industryFocus !== "all" ? { key: "industry", label: `산업군: ${formatPublicCategoryLabel(industryFocus)}`, clear: () => setIndustryFocus("all") } : null,
    trimmedQuery ? { key: "query", label: `검색: ${trimmedQuery}`, clear: () => setQuery("") } : null,
  ].filter(Boolean) as Array<{ key: string; label: string; clear: () => void }>;
  const currentLongTermViewHref = buildLongTermViewHref({ query, reviewBucket, selectedTheme, industryFocus });
  const clearAllFilters = () => {
    setReviewBucket("all");
    setSelectedTheme("all");
    setIndustryFocus("all");
    setQuery("");
  };
  const focusTheme = (themeId: string) => {
    setSelectedTheme(themeId);
    setIndustryFocus("all");
    setQuery("");
  };
  const visibleIndustries = filteredIndustries.slice(0, FREE_PREVIEW_LIMITS.industryRows);
  const visibleThemes = filteredThemes.slice(0, FREE_PREVIEW_LIMITS.themeRows);

  return (
    <div className="page-grid">
      <section className="page-intro">
        <div>
          <p className="eyebrow">산업군 1년 흐름</p>
          <h2>산업군별 종목 분포와 1년 흐름을 함께 봅니다.</h2>
          <p className="page-copy">테마, 산업군, 종목을 한 화면에서 좁혀 보며 장기 흐름을 확인합니다.</p>
        </div>
        <div className="hero-stats" aria-label="Long-term summary">
          <div>
            <span>종목</span>
            <strong>{formatInteger(normalizedBoard.candidates?.length ?? 0)}</strong>
          </div>
          <div>
            <span>테마</span>
            <strong>{formatInteger(normalizedBoard.themes?.length ?? 0)}</strong>
          </div>
          <div>
            <span>주요 흐름</span>
            <strong>{formatInteger(countByBucket("core_review", buckets))}</strong>
          </div>
          <div>
            <span>주의</span>
            <strong>{formatInteger(countByBucket("risk_review", buckets))}</strong>
          </div>
        </div>
      </section>

      <Panel
        title="산업군 흐름"
        subtitle={normalizedBoard.snapshot_scanned_at ? `업데이트 ${formatDateTime(normalizedBoard.snapshot_scanned_at)}` : "데이터를 불러오는 중"}
        actions={<StatusBadge tone="info">{formatFreshnessLabel(normalizedBoard.freshness_status)}</StatusBadge>}
      >
        <section className="operator-compare-strip" aria-label="산업군 요약">
          <div>
            <p className="eyebrow">현재 종목</p>
            <strong>{leadingCandidate ? `${leadingCandidate.name || leadingCandidate.code}부터 표시` : "표시할 종목 없음"}</strong>
            <span>{leadingCandidate ? `${leadingCandidate.code} · 흐름 점수 ${formatNumber(leadingCandidate.longterm_score, 1)}` : "검색어나 필터를 바꿔보세요."}</span>
          </div>
          <div>
            <p className="eyebrow">표시 범위</p>
            <strong>{`${formatInteger(visibleCandidateCount)} / ${formatInteger(filteredBoard.candidates?.length ?? 0)}`}</strong>
            <span>{hiddenCandidateCount ? `${formatInteger(hiddenCandidateCount)}개는 더보기에서 확인` : "조건에 맞는 종목이 모두 표시됩니다."}</span>
          </div>
          <div>
            <p className="eyebrow">산업군</p>
            <strong>{industryPulses[0] ? formatPublicCategoryLabel(industryPulses[0].industry) : "전체 산업군"}</strong>
            <span>{industryPulses[0] ? `${formatInteger(industryPulses[0].count)}개 종목` : "산업군별 흐름을 함께 봅니다."}</span>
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

        <section className="group-pulse" aria-label="산업군 흐름">
          <div className="group-pulse-header">
            <div>
              <p className="eyebrow">산업군 흐름</p>
              <strong>{industryPulses.length ? "현재 조건의 산업군" : "산업군 결과 없음"}</strong>
            </div>
            <span>{industryFocus === "all" ? "산업군을 누르면 결과가 좁혀집니다" : `${formatPublicCategoryLabel(industryFocus)} 보기`}</span>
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
                  <strong>{formatPublicCategoryLabel(pulse.industry)}</strong>
                  <span>{`${formatInteger(pulse.count)}개 · 주요 ${formatInteger(pulse.coreCount)} · 주의 ${formatInteger(pulse.riskCount)}`}</span>
                  <span>{`평균 ${formatNumber(pulse.avgScore, 1)}`}</span>
                  <span>{pulse.leader ? `${pulse.leader.name || pulse.leader.code} 포함` : "대표 종목 없음"}</span>
                </button>
              ))}
            </div>
          ) : (
            <div className="group-pulse-empty">현재 조건에 맞는 산업군이 없습니다.</div>
          )}
        </section>

        <div className="toolbar-grid toolbar-grid-compact">
          <label className="field-block field-block-wide">
            <span>검색</span>
            <input
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              placeholder="종목명, 코드, 테마, 산업군"
              aria-label="산업군 흐름 검색"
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
              모두 지우기
            </button>
          </div>
        ) : null}

        <div className="share-view-strip" aria-label="산업군 조건 링크">
          <div>
            <span>현재 조건</span>
            <strong>{activeFilterChips.length ? `${formatInteger(activeFilterChips.length)}개 필터 적용` : "기본 산업군 보기"}</strong>
          </div>
          <input readOnly value={currentLongTermViewHref} aria-label="현재 산업군 조건 링크" />
          <Link to={currentLongTermViewHref}>열기</Link>
        </div>

        <div className="subrail">
          <span>{`테마 ${selectedThemeLabel}`}</span>
          <span>{`상태 ${formatFreshnessLabel(normalizedBoard.freshness_status)}`}</span>
          <span>{`업데이트 ${formatDateTime(normalizedBoard.updated_at)}`}</span>
          <span>{`표시 ${formatInteger(visibleCandidateCount)} / ${formatInteger(filteredBoard.candidates?.length ?? 0)}`}</span>
        </div>

        {leadingCandidate ? (
          <section className="longterm-candidate-focus" aria-label="종목 요약">
            <div className="longterm-candidate-header">
              <div>
                <p className="eyebrow">종목 요약</p>
                <strong>{`${leadingCandidate.name || leadingCandidate.code}의 산업군 흐름`}</strong>
              </div>
              <div className="longterm-candidate-actions">
                <Link to={`/stocks/${leadingCandidate.code}`}>종목 상세</Link>
                <Link to={`/scanner?q=${encodeURIComponent(leadingCandidate.code)}`}>종목검색에서 보기</Link>
              </div>
            </div>
            <div className="longterm-candidate-summary">
              <div>
                <span>순위</span>
                <strong>{formatInteger(leadingCandidate.rank)}</strong>
              </div>
              <div>
                <span>구간</span>
                <strong>{formatBucketLabel(leadingCandidate.review_bucket)}</strong>
              </div>
              <div>
                <span>흐름 점수</span>
                <strong>{formatNumber(leadingCandidate.longterm_score, 1)}</strong>
              </div>
              <div>
                <span>산업군</span>
                <strong>{formatPublicCategoryLabel(leadingCandidate.industry)}</strong>
              </div>
            </div>
            <div className="longterm-theme-actions">
              <span>{leadingCandidateThemes.length ? "연결된 테마" : "연결된 테마가 없습니다"}</span>
              <div>
                {leadingCandidateThemes.map((theme) => (
                  <button
                    key={`${leadingCandidate.code}-${theme}`}
                    type="button"
                    onClick={() => focusTheme(theme)}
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
          contextLabel="산업군 흐름"
          candidateHrefBuilder={(candidate) => `/stocks/${candidate.code}`}
          candidateLimit={FREE_PREVIEW_LIMITS.longTermCandidates}
          themeLimit={FREE_PREVIEW_LIMITS.longTermThemes}
          emptyTitle="산업군 흐름 데이터가 없습니다"
          emptyDescription="검색어나 필터를 바꿔 다시 확인해보세요."
        />
        <LockedFeaturePanel
          title="더 넓은 산업군 보기는 Pro에서 열립니다"
          description="기본 화면은 핵심 흐름 확인에 맞추고, 더 많은 종목과 테마 연결은 Pro에서 제공합니다."
          features={[
            "구간별 종목 더보기",
            "산업군과 테마 연결 확장",
            "근거 데이터 더보기",
          ]}
        />
      </Panel>

      <div className="page-split-grid">
        <Panel
          title="산업군 분류"
          subtitle={normalizedTaxonomy.updated_at ? `업데이트 ${formatDateTime(normalizedTaxonomy.updated_at)}` : "산업군별 종목 분류"}
          actions={<StatusBadge tone="info">{`${formatInteger(filteredIndustries.length)}개 산업군`}</StatusBadge>}
        >
          <div className="subrail">
            <span>{`표시 ${formatInteger(visibleIndustries.length)} / ${formatInteger(filteredIndustries.length)}`}</span>
            <span>{`업데이트 ${formatDateTime(normalizedTaxonomy.snapshot_scanned_at)}`}</span>
          </div>
          <div className="table-shell">
            <table className="data-table">
              <thead>
                <tr>
                  <th>산업군</th>
                  <th>종목</th>
                  <th>세부 분류</th>
                </tr>
              </thead>
              <tbody>
                {visibleIndustries.length ? (
                  visibleIndustries.map((industry) => (
                    <tr key={industry.industry}>
                      <td>
                        <div className="table-primary-cell">
                          <strong>{formatPublicCategoryLabel(industry.industry)}</strong>
                          <button
                            type="button"
                            className="inline-text-button"
                            onClick={() => {
                              setIndustryFocus(industry.industry);
                              setSelectedTheme("all");
                              setQuery("");
                            }}
                          >
                            산업군 보기
                          </button>
                        </div>
                      </td>
                      <td>{formatInteger(industry.candidate_count)}</td>
                      <td>{industry.sub_industries.length ? industry.sub_industries.join(", ") : "미분류"}</td>
                    </tr>
                  ))
                ) : (
                  <tr>
                    <td colSpan={3} className="table-empty-cell">
                      현재 조건에 맞는 산업군이 없습니다.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
          <PreviewLimitBanner
            visibleCount={visibleIndustries.length}
            totalCount={filteredIndustries.length}
            label="산업군 미리보기"
          />
        </Panel>

        <Panel
          title="구간별 요약"
          subtitle={normalizedEvidence.updated_at ? `업데이트 ${formatDateTime(normalizedEvidence.updated_at)}` : "산업군 흐름 구간"}
          actions={<StatusBadge tone="info">{`${formatInteger(normalizedEvidence.counts?.candidates ?? 0)}개 종목`}</StatusBadge>}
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
        title="테마 지도"
        subtitle={normalizedThemeMap.updated_at ? `업데이트 ${formatDateTime(normalizedThemeMap.updated_at)}` : "종목과 연결된 테마"}
        actions={<StatusBadge tone="info">{`${formatInteger(filteredThemes.length)}개 테마`}</StatusBadge>}
      >
        <div className="subrail">
          <span>{`표시 ${formatInteger(visibleThemes.length)} / ${formatInteger(filteredThemes.length)}`}</span>
          <span>{deferredQuery ? "검색 적용" : "전체 테마"}</span>
          <span>{`업데이트 ${formatDateTime(normalizedThemeMap.snapshot_scanned_at)}`}</span>
        </div>
        <div className="table-shell">
          <table className="data-table">
            <thead>
              <tr>
                <th>테마</th>
                <th>상태</th>
                <th>연결</th>
                <th>관련 종목</th>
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
                        <button type="button" className="inline-text-button" onClick={() => focusTheme(theme.theme_id)}>
                          {selectedTheme === theme.theme_id ? "선택됨" : "테마 보기"}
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
                      <span>연결 종목 없음</span>
                        )}
                      </div>
                    </td>
                  </tr>
                ))
              ) : (
                <tr>
                  <td colSpan={4} className="table-empty-cell">
                    현재 조건에 맞는 테마가 없습니다.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
        <PreviewLimitBanner visibleCount={visibleThemes.length} totalCount={filteredThemes.length} label="테마 미리보기" />
      </Panel>

      <UpgradePrompt
        title="산업군 전체 보기"
        description="더 많은 산업군, 테마, 종목 연결이 필요할 때 Pro 화면에서 이어서 확인합니다."
        bullets={["전체 종목 깊이", "산업군·테마 확장", "근거 데이터 더보기"]}
      />
    </div>
  );
}
