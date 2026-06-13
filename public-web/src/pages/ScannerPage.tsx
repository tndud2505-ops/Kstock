import { useDeferredValue, useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link, useSearchParams } from "react-router-dom";
import { fetchScannerSnapshot } from "../api/signalsApi";
import { UpgradePrompt } from "../components/UpgradePrompt";
import { LockedFeaturePanel } from "../components/LockedFeaturePanel";
import { PreviewLimitBanner } from "../components/PreviewLimitBanner";
import { FREE_PREVIEW_LIMITS } from "../config/monetization";
import { formatPublicCategoryLabel, normalizePublicSignalRows } from "@shared/adapters/publicReadModels";
import { Panel } from "@shared/components/Panel";
import { ScannerPublicOverview } from "@shared/components/ScannerPublicOverview";
import { StatusBadge } from "@shared/components/StatusBadge";
import type { PublicSignalRow } from "@shared/types/publicSignals";
import { formatDateTime, formatInteger, formatNumber } from "@shared/utils/formatters";

const SORT_ACCESSORS: Record<string, (row: PublicSignalRow) => number> = {
  total_score: (row) => row.total_score ?? Number.NEGATIVE_INFINITY,
  bullish_score: (row) => row.bullish_score ?? Number.NEGATIVE_INFINITY,
  bearish_score: (row) => row.bearish_score ?? Number.NEGATIVE_INFINITY,
  breakdown_score: (row) => row.breakdown_score ?? Number.NEGATIVE_INFINITY,
  rs_score: (row) => row.rs_score ?? Number.NEGATIVE_INFINITY,
  pattern_score: (row) => row.pattern_score ?? Number.NEGATIVE_INFINITY,
  gap20: (row) => row.gap20 ?? Number.NEGATIVE_INFINITY,
};

const SIGNAL_LABELS: Record<string, string> = {
  BULLISH_CANDIDATE: "상승 흐름",
  BEARISH_WATCH: "약세 주의",
  BREAKDOWN: "이탈",
  NEUTRAL: "중립",
};

type QuickFilterKey = "all" | "high_score" | "strong_rs" | "quality" | "near_20d";
type ReviewLensKey = "all" | "momentum" | "quality_setup" | "near_trend" | "risk_pressure";

const QUICK_FILTERS: Array<{ value: QuickFilterKey; label: string; matches: (row: PublicSignalRow) => boolean }> = [
  { value: "all", label: "전체", matches: () => true },
  { value: "high_score", label: "점수 기준", matches: (row) => (row.total_score ?? Number.NEGATIVE_INFINITY) >= 55 },
  { value: "strong_rs", label: "상대강도", matches: (row) => (row.rs_score ?? Number.NEGATIVE_INFINITY) >= 60 },
  { value: "quality", label: "품질", matches: (row) => (row.quality_score ?? Number.NEGATIVE_INFINITY) >= 50 },
  { value: "near_20d", label: "20일선 근처", matches: (row) => Math.abs(row.gap20 ?? Number.POSITIVE_INFINITY) <= 5 },
];

const REVIEW_LENSES: Array<{ value: ReviewLensKey; label: string; hint: string; matches: (row: PublicSignalRow) => boolean }> = [
  { value: "all", label: "전체 보기", hint: "기본", matches: () => true },
  {
    value: "momentum",
    label: "흐름",
    hint: "점수+강도",
    matches: (row) => (row.total_score ?? Number.NEGATIVE_INFINITY) >= 55 && (row.rs_score ?? Number.NEGATIVE_INFINITY) >= 55,
  },
  {
    value: "quality_setup",
    label: "패턴 품질",
    hint: "품질+패턴",
    matches: (row) => (row.quality_score ?? Number.NEGATIVE_INFINITY) >= 50 && (row.pattern_score ?? Number.NEGATIVE_INFINITY) >= 40,
  },
  {
    value: "near_trend",
    label: "추세 근처",
    hint: "과열 제외",
    matches: (row) => Math.abs(row.gap20 ?? Number.POSITIVE_INFINITY) <= 5 && (row.total_score ?? Number.NEGATIVE_INFINITY) >= 40,
  },
  {
    value: "risk_pressure",
    label: "약세 신호",
    hint: "주의 구간",
    matches: (row) => row.signal_state === "BEARISH_WATCH" || row.signal_state === "BREAKDOWN",
  },
];

const SEARCH_SUGGESTION_LIMIT = 6;

function readQuickFilter(value: string | null): QuickFilterKey {
  return QUICK_FILTERS.some((item) => item.value === value) ? (value as QuickFilterKey) : "all";
}

function readReviewLens(value: string | null): ReviewLensKey {
  return REVIEW_LENSES.some((item) => item.value === value) ? (value as ReviewLensKey) : "all";
}

function readSignalState(value: string | null) {
  return value && SIGNAL_LABELS[value] ? value : "all";
}

function readSortBy(value: string | null) {
  return value && SORT_ACCESSORS[value] ? value : "total_score";
}

function formatSortLabel(value: string) {
  const labels: Record<string, string> = {
    total_score: "종합 점수",
    bullish_score: "상승 흐름",
    bearish_score: "약세 주의",
    breakdown_score: "이탈",
    rs_score: "상대강도",
    pattern_score: "패턴 점수",
    gap20: "20일선 거리",
  };
  return labels[value] || value;
}

function readGroupKey(value: string | null) {
  return value && value !== "Ungrouped" ? value : "";
}

function buildScannerViewHref(values: {
  query: string;
  signalState: string;
  quickFilter: QuickFilterKey;
  reviewLens: ReviewLensKey;
  groupKey: string;
  patternName: string;
  sortBy: string;
}) {
  const params = new URLSearchParams();
  const trimmedQuery = values.query.trim();
  if (trimmedQuery) params.set("q", trimmedQuery);
  if (values.signalState !== "all") params.set("signal", values.signalState);
  if (values.quickFilter !== "all") params.set("score", values.quickFilter);
  if (values.reviewLens !== "all") params.set("lens", values.reviewLens);
  if (values.groupKey) params.set("group", values.groupKey);
  if (values.patternName) params.set("pattern", values.patternName);
  if (values.sortBy !== "total_score") params.set("sort", values.sortBy);
  const queryString = params.toString();
  return queryString ? `/scanner?${queryString}` : "/scanner";
}

function countByState(rows: PublicSignalRow[], state: string) {
  return rows.filter((row) => row.signal_state === state).length;
}

function average(values: Array<number | null | undefined>) {
  const numbers = values.filter((value): value is number => typeof value === "number" && Number.isFinite(value));
  if (!numbers.length) return null;
  return numbers.reduce((sum, value) => sum + value, 0) / numbers.length;
}

function normalizeSearchToken(value: string | null | undefined) {
  return String(value || "")
    .trim()
    .toLowerCase()
    .replace(/[\s._-]+/g, "");
}

function buildRowSearchText(row: PublicSignalRow) {
  return [
    row.code,
    row.name,
    row.group_key,
    formatPublicCategoryLabel(row.group_key),
    row.pattern_name,
    SIGNAL_LABELS[row.signal_state] || row.signal_state,
    ...(row.signal_reasons || []),
  ]
    .filter(Boolean)
    .join(" ");
}

function rowMatchesSearch(row: PublicSignalRow, queryText: string, compactQuery: string) {
  if (!queryText) return true;
  const searchText = buildRowSearchText(row).toLowerCase();
  return searchText.includes(queryText) || normalizeSearchToken(searchText).includes(compactQuery);
}

function rankSearchMatch(row: PublicSignalRow, queryText: string, compactQuery: string) {
  const code = normalizeSearchToken(row.code);
  const name = normalizeSearchToken(row.name);
  const group = normalizeSearchToken(formatPublicCategoryLabel(row.group_key));
  const pattern = normalizeSearchToken(row.pattern_name);
  if (code === compactQuery || name === compactQuery) return 0;
  if (code.startsWith(compactQuery) || name.startsWith(compactQuery)) return 1;
  if (group.startsWith(compactQuery) || pattern.startsWith(compactQuery)) return 2;
  if (buildRowSearchText(row).toLowerCase().includes(queryText)) return 3;
  return 4;
}

export function ScannerPage() {
  const [searchParams] = useSearchParams();
  const [query, setQuery] = useState(() => searchParams.get("q") || "");
  const [signalState, setSignalState] = useState(() => readSignalState(searchParams.get("signal")));
  const [quickFilter, setQuickFilter] = useState<QuickFilterKey>(() => readQuickFilter(searchParams.get("score")));
  const [reviewLens, setReviewLens] = useState<ReviewLensKey>(() => readReviewLens(searchParams.get("lens")));
  const [groupKey, setGroupKey] = useState(() => readGroupKey(searchParams.get("group")));
  const [patternName, setPatternName] = useState(() => searchParams.get("pattern") || "");
  const [sortBy, setSortBy] = useState(() => readSortBy(searchParams.get("sort")));
  const deferredQuery = useDeferredValue(query.trim().toLowerCase());
  const compactQuery = useMemo(() => normalizeSearchToken(deferredQuery), [deferredQuery]);

  const snapshotQuery = useQuery({
    queryKey: ["public", "scanner", "snapshot"],
    queryFn: fetchScannerSnapshot,
  });

  const rawRows = snapshotQuery.data?.rows ?? [];
  const rows = useMemo(() => normalizePublicSignalRows(rawRows), [rawRows]);
  const snapshotMeta = snapshotQuery.data?.snapshot;
  const filters = snapshotQuery.data?.filters;
  const scannedAt = snapshotMeta?.scanned_at ?? rows.find((row) => row.scanned_at)?.scanned_at ?? null;
  const quickFilterMatcher = QUICK_FILTERS.find((item) => item.value === quickFilter)?.matches ?? QUICK_FILTERS[0].matches;
  const reviewLensConfig = REVIEW_LENSES.find((item) => item.value === reviewLens) ?? REVIEW_LENSES[0];

  const filteredRows = useMemo(() => {
    const sortAccessor = SORT_ACCESSORS[sortBy] ?? SORT_ACCESSORS.total_score;
    return [...rows]
      .filter((row) => {
        if (signalState !== "all" && row.signal_state !== signalState) return false;
        if (!quickFilterMatcher(row)) return false;
        if (!reviewLensConfig.matches(row)) return false;
        if (groupKey && (row.group_key || "") !== groupKey) return false;
        if (patternName && (row.pattern_name || "") !== patternName) return false;
        return rowMatchesSearch(row, deferredQuery, compactQuery);
      })
      .sort((left, right) => {
        const delta = sortAccessor(right) - sortAccessor(left);
        if (Number.isFinite(delta) && delta !== 0) return delta;
        return left.code.localeCompare(right.code);
      });
  }, [compactQuery, deferredQuery, groupKey, patternName, quickFilterMatcher, reviewLensConfig, rows, signalState, sortBy]);

  const groupPulseRows = useMemo(
    () =>
      rows.filter((row) => {
        if (signalState !== "all" && row.signal_state !== signalState) return false;
        if (!quickFilterMatcher(row)) return false;
        if (!reviewLensConfig.matches(row)) return false;
        if (patternName && (row.pattern_name || "") !== patternName) return false;
        return rowMatchesSearch(row, deferredQuery, compactQuery);
      }),
    [compactQuery, deferredQuery, patternName, quickFilterMatcher, reviewLensConfig, rows, signalState],
  );

  const groupPulses = useMemo(() => {
    const groups = new Map<string, PublicSignalRow[]>();
    groupPulseRows.forEach((row) => {
      const key = row.group_key || "Ungrouped";
      const groupRows = groups.get(key) || [];
      groupRows.push(row);
      groups.set(key, groupRows);
    });
    return Array.from(groups.entries())
      .map(([key, groupRows]) => {
        const sorted = [...groupRows].sort((left, right) => (right.total_score ?? -Infinity) - (left.total_score ?? -Infinity));
        return {
          groupKey: key,
          count: groupRows.length,
          bullishCount: countByState(groupRows, "BULLISH_CANDIDATE"),
          avgScore: average(groupRows.map((row) => row.total_score)),
          avgRs: average(groupRows.map((row) => row.rs_score)),
          leader: sorted[0] ?? null,
        };
      })
      .sort((left, right) => {
        const scoreDelta = (right.avgScore ?? -Infinity) - (left.avgScore ?? -Infinity);
        if (scoreDelta !== 0) return scoreDelta;
        return right.count - left.count;
      })
      .slice(0, 6);
  }, [groupPulseRows]);

  const setupPulseRows = useMemo(
    () =>
      rows.filter((row) => {
        if (signalState !== "all" && row.signal_state !== signalState) return false;
        if (!quickFilterMatcher(row)) return false;
        if (!reviewLensConfig.matches(row)) return false;
        if (groupKey && (row.group_key || "") !== groupKey) return false;
        return rowMatchesSearch(row, deferredQuery, compactQuery);
      }),
    [compactQuery, deferredQuery, groupKey, quickFilterMatcher, reviewLensConfig, rows, signalState],
  );

  const setupPulses = useMemo(() => {
    const patterns = new Map<string, PublicSignalRow[]>();
    setupPulseRows.forEach((row) => {
      const key = row.pattern_name;
      if (!key) return;
      const patternRows = patterns.get(key) || [];
      patternRows.push(row);
      patterns.set(key, patternRows);
    });
    return Array.from(patterns.entries())
      .map(([key, patternRows]) => {
        const sorted = [...patternRows].sort((left, right) => (right.pattern_score ?? -Infinity) - (left.pattern_score ?? -Infinity));
        return {
          patternName: key,
          count: patternRows.length,
          bullishCount: countByState(patternRows, "BULLISH_CANDIDATE"),
          avgScore: average(patternRows.map((row) => row.total_score)),
          avgQuality: average(patternRows.map((row) => row.quality_score)),
          leader: sorted[0] ?? null,
        };
      })
      .sort((left, right) => {
        const scoreDelta = (right.avgScore ?? -Infinity) - (left.avgScore ?? -Infinity);
        if (scoreDelta !== 0) return scoreDelta;
        return right.count - left.count;
      })
      .slice(0, 6);
  }, [setupPulseRows]);

  const signalStates = filters?.signal_states ?? ["BULLISH_CANDIDATE", "BEARISH_WATCH", "BREAKDOWN", "NEUTRAL"];
  const sortOptions = filters?.sort_options ?? [{ value: "total_score", label: "종합 점수" }];
  const activeFilterCount = [signalState !== "all", quickFilter !== "all", reviewLens !== "all", Boolean(groupKey), Boolean(patternName), Boolean(deferredQuery)].filter(Boolean).length;
  const currentViewHref = buildScannerViewHref({ query, signalState, quickFilter, reviewLens, groupKey, patternName, sortBy });
  const staleLabel = snapshotMeta?.snapshot_is_stale ? "업데이트 확인 중" : "데이터 준비됨";
  const visibleRows = filteredRows.slice(0, FREE_PREVIEW_LIMITS.scannerRows);
  const hiddenRowCount = Math.max(filteredRows.length - visibleRows.length, 0);
  const strongestRow = filteredRows[0] ?? rows[0] ?? null;
  const exactSearchRow = useMemo(() => {
    if (!compactQuery) return null;
    return rows.find((row) => normalizeSearchToken(row.code) === compactQuery || normalizeSearchToken(row.name) === compactQuery) ?? null;
  }, [compactQuery, rows]);
  const searchSuggestions = useMemo(() => {
    if (!deferredQuery) return [];
    return [...filteredRows]
      .sort((left, right) => {
        const rankDelta = rankSearchMatch(left, deferredQuery, compactQuery) - rankSearchMatch(right, deferredQuery, compactQuery);
        if (rankDelta !== 0) return rankDelta;
        return (right.total_score ?? -Infinity) - (left.total_score ?? -Infinity);
      })
      .slice(0, SEARCH_SUGGESTION_LIMIT);
  }, [compactQuery, deferredQuery, filteredRows]);
  const quickSearchRows = useMemo(
    () =>
      rows
        .filter((row) => (row.total_score ?? Number.NEGATIVE_INFINITY) >= 55 || (row.rs_score ?? Number.NEGATIVE_INFINITY) >= 60)
        .slice(0, 4),
    [rows],
  );
  const signalTabs = [
    { value: "all", label: "전체", count: rows.length },
    ...signalStates.map((state) => ({ value: state, label: SIGNAL_LABELS[state] || state, count: countByState(rows, state) })),
  ];
  const quickFilterTabs = QUICK_FILTERS.map((item) => ({
    value: item.value,
    label: item.label,
    count: rows.filter(item.matches).length,
  }));
  const reviewLensTabs = REVIEW_LENSES.map((item) => ({
    value: item.value,
    label: item.label,
    hint: item.hint,
    count: rows.filter(item.matches).length,
  }));
  const activeFilterChips = [
    signalState !== "all" ? { key: "signal", label: `상태: ${SIGNAL_LABELS[signalState] || signalState}`, clear: () => setSignalState("all") } : null,
    quickFilter !== "all" ? { key: "quick", label: `기준: ${QUICK_FILTERS.find((item) => item.value === quickFilter)?.label || quickFilter}`, clear: () => setQuickFilter("all") } : null,
    reviewLens !== "all" ? { key: "lens", label: `보기: ${reviewLensConfig.label}`, clear: () => setReviewLens("all") } : null,
    groupKey ? { key: "group", label: `분류: ${formatPublicCategoryLabel(groupKey)}`, clear: () => setGroupKey("") } : null,
    patternName ? { key: "pattern", label: `패턴: ${patternName}`, clear: () => setPatternName("") } : null,
    deferredQuery ? { key: "query", label: `검색: ${query.trim()}`, clear: () => setQuery("") } : null,
  ].filter(Boolean) as Array<{ key: string; label: string; clear: () => void }>;
  const clearAllFilters = () => {
    setSignalState("all");
    setQuickFilter("all");
    setReviewLens("all");
    setGroupKey("");
    setPatternName("");
    setQuery("");
  };

  return (
    <div className="page-grid">
      <section className="page-intro">
        <div>
          <p className="eyebrow">종목검색</p>
          <h2>종목명, 코드, 분류로 시장 흐름을 빠르게 찾습니다.</h2>
          <p className="page-copy">뉴스에서 본 종목을 바로 찾고, 같은 분류의 흐름과 패턴을 함께 확인합니다.</p>
        </div>
        <div className="hero-stats" aria-label="Scanner summary">
          <div>
            <span>전체</span>
            <strong>{formatInteger(snapshotMeta?.universe_total ?? rows.length)}</strong>
          </div>
          <div>
            <span>결과</span>
            <strong>{formatInteger(rows.length)}</strong>
          </div>
          <div>
            <span>상승 흐름</span>
            <strong>{formatInteger(countByState(rows, "BULLISH_CANDIDATE"))}</strong>
          </div>
          <div>
            <span>이탈</span>
            <strong>{formatInteger(countByState(rows, "BREAKDOWN"))}</strong>
          </div>
        </div>
      </section>

      <Panel
        title="종목 검색"
        subtitle={scannedAt ? `업데이트 ${formatDateTime(scannedAt)}` : "데이터를 불러오는 중"}
        actions={<StatusBadge tone={snapshotMeta?.snapshot_is_stale ? "warning" : "info"}>{staleLabel}</StatusBadge>}
      >
        <section className="operator-compare-strip" aria-label="검색 요약">
          <div>
            <p className="eyebrow">검색 결과</p>
            <strong>{strongestRow ? `${strongestRow.name || strongestRow.code}부터 표시` : "표시할 종목 없음"}</strong>
            <span>{strongestRow ? `${strongestRow.code} · 점수 ${formatNumber(strongestRow.total_score, 1)}` : "검색어나 필터를 바꿔보세요."}</span>
          </div>
          <div>
            <p className="eyebrow">표시 범위</p>
            <strong>{`${formatInteger(visibleRows.length)} / ${formatInteger(filteredRows.length)}`}</strong>
            <span>{hiddenRowCount ? `${formatInteger(hiddenRowCount)}개는 더보기에서 확인` : "조건에 맞는 결과가 모두 표시됩니다."}</span>
          </div>
          <div>
            <p className="eyebrow">분류</p>
            <strong>{groupPulses[0] ? formatPublicCategoryLabel(groupPulses[0].groupKey) : "전체 분류"}</strong>
            <span>{groupPulses[0] ? `${formatInteger(groupPulses[0].count)}개 종목` : "분류별 흐름을 함께 봅니다."}</span>
          </div>
        </section>

        <section className="scanner-command" aria-label="종목 빠른 검색">
          <div className="scanner-command-main">
            <label className="field-block scanner-search-field">
              <span>종목명 또는 코드</span>
              <div className="scanner-search-input-row">
                <input
                  value={query}
                  onChange={(event) => setQuery(event.target.value)}
                  placeholder="예: 073110, 엘엠에스, 반도체 장비"
                  aria-label="종목명 또는 코드 검색"
                  autoComplete="off"
                />
                {searchSuggestions[0] ? (
                  <Link to={`/stocks/${(exactSearchRow ?? searchSuggestions[0]).code}`}>상세 열기</Link>
                ) : (
                  <button type="button" onClick={clearAllFilters}>
                    초기화
                  </button>
                )}
              </div>
            </label>
            <div className="scanner-command-meta">
              <span>{deferredQuery ? `${formatInteger(filteredRows.length)}개 결과` : "종목명, 코드, 분류, 패턴을 함께 찾습니다."}</span>
              <span>{exactSearchRow ? `${exactSearchRow.name || exactSearchRow.code} 정확 일치` : "공백 없이 입력해도 검색됩니다."}</span>
            </div>
          </div>

          {deferredQuery ? (
            <div className="scanner-suggestion-list" aria-label="검색 제안">
              {searchSuggestions.length ? (
                searchSuggestions.map((row) => (
                  <Link key={row.code} to={`/stocks/${row.code}`}>
                    <strong>{row.name || row.code}</strong>
                    <span>{row.code}</span>
                    <span>{formatPublicCategoryLabel(row.group_key)}</span>
                    <span>{formatNumber(row.total_score, 1)}</span>
                  </Link>
                ))
              ) : (
                <div className="scanner-search-empty">
                  <strong>검색 결과 없음</strong>
                  <span>종목명 일부, 코드, 분류명으로 다시 입력해보세요.</span>
                </div>
              )}
            </div>
          ) : (
            <div className="scanner-quick-searches" aria-label="빠른 검색">
              <span>빠른 검색</span>
              {quickSearchRows.map((row) => (
                <button key={row.code} type="button" onClick={() => setQuery(row.name || row.code)}>
                  {row.name || row.code}
                </button>
              ))}
              {groupPulses.slice(0, 3).map((pulse) => (
                <button
                  key={pulse.groupKey}
                  type="button"
                  onClick={() => {
                    setQuery("");
                    setGroupKey(pulse.groupKey === "Ungrouped" ? "" : pulse.groupKey);
                  }}
                >
                  {formatPublicCategoryLabel(pulse.groupKey)}
                </button>
              ))}
            </div>
          )}
        </section>

        <div className="segmented-row" aria-label="Signal state tabs">
          {signalTabs.map((tab) => (
            <button
              key={tab.value}
              type="button"
              className={signalState === tab.value ? "is-active" : ""}
              onClick={() => setSignalState(tab.value)}
            >
              <span>{tab.label}</span>
              <strong>{formatInteger(tab.count)}</strong>
            </button>
          ))}
        </div>

        <div className="segmented-row segmented-row-secondary" aria-label="Quick score filters">
          {quickFilterTabs.map((tab) => (
            <button
              key={tab.value}
              type="button"
              className={quickFilter === tab.value ? "is-active" : ""}
              onClick={() => setQuickFilter(tab.value)}
            >
              <span>{tab.label}</span>
              <strong>{formatInteger(tab.count)}</strong>
            </button>
          ))}
        </div>

        <div className="segmented-row segmented-row-tertiary" aria-label="Review lens">
          {reviewLensTabs.map((tab) => (
            <button
              key={tab.value}
              type="button"
              className={reviewLens === tab.value ? "is-active" : ""}
              onClick={() => setReviewLens(tab.value)}
            >
              <span>{tab.label}</span>
              <strong>{formatInteger(tab.count)}</strong>
              <em>{tab.hint}</em>
            </button>
          ))}
        </div>

        <section className="group-pulse" aria-label="Group pulse">
          <div className="group-pulse-header">
            <div>
              <p className="eyebrow">분류별 흐름</p>
              <strong>{groupPulses.length ? "현재 조건의 분류" : "분류 결과 없음"}</strong>
            </div>
            <span>{groupKey ? `${formatPublicCategoryLabel(groupKey)} 보기` : "분류를 누르면 결과가 좁혀집니다"}</span>
          </div>
          {groupPulses.length ? (
            <div className="group-pulse-list">
              {groupPulses.map((pulse) => (
                <button
                  key={pulse.groupKey}
                  type="button"
                  className={groupKey === pulse.groupKey ? "is-active" : ""}
                  onClick={() => setGroupKey(pulse.groupKey === "Ungrouped" ? "" : pulse.groupKey)}
                >
                  <strong>{formatPublicCategoryLabel(pulse.groupKey)}</strong>
                  <span>{`${formatInteger(pulse.count)}개 · 상승 흐름 ${formatInteger(pulse.bullishCount)}`}</span>
                  <span>{`평균 ${formatNumber(pulse.avgScore, 1)} · 상대강도 ${formatNumber(pulse.avgRs, 1)}`}</span>
                  <span>{pulse.leader ? `${pulse.leader.name || pulse.leader.code} 포함` : "대표 종목 없음"}</span>
                </button>
              ))}
            </div>
          ) : (
            <div className="group-pulse-empty">현재 조건에 맞는 분류가 없습니다.</div>
          )}
        </section>

        <section className="group-pulse" aria-label="패턴별 흐름">
          <div className="group-pulse-header">
            <div>
              <p className="eyebrow">패턴별 흐름</p>
              <strong>{setupPulses.length ? "현재 조건의 패턴" : "패턴 결과 없음"}</strong>
            </div>
            <span>{patternName ? `${patternName} 보기` : "패턴을 누르면 결과가 좁혀집니다"}</span>
          </div>
          {setupPulses.length ? (
            <div className="group-pulse-list">
              {setupPulses.map((pulse) => (
                <button
                  key={pulse.patternName}
                  type="button"
                  className={patternName === pulse.patternName ? "is-active" : ""}
                  onClick={() => setPatternName(patternName === pulse.patternName ? "" : pulse.patternName)}
                >
                  <strong>{pulse.patternName}</strong>
                  <span>{`${formatInteger(pulse.count)}개 · 상승 흐름 ${formatInteger(pulse.bullishCount)}`}</span>
                  <span>{`평균 ${formatNumber(pulse.avgScore, 1)} · 품질 ${formatNumber(pulse.avgQuality, 1)}`}</span>
                  <span>{pulse.leader ? `${pulse.leader.name || pulse.leader.code} 포함` : "대표 종목 없음"}</span>
                </button>
              ))}
            </div>
          ) : (
            <div className="group-pulse-empty">현재 조건에 맞는 패턴이 없습니다.</div>
          )}
        </section>

        <div className="toolbar-grid scanner-filter-grid">
          <label className="field-block">
            <span>상태</span>
            <select value={signalState} onChange={(event) => setSignalState(event.target.value)}>
              <option value="all">전체 상태</option>
              {signalStates.map((state) => (
                <option key={state} value={state}>
                  {SIGNAL_LABELS[state] || state}
                </option>
              ))}
            </select>
          </label>
          <label className="field-block">
            <span>분류</span>
            <select value={groupKey} onChange={(event) => setGroupKey(event.target.value)}>
              <option value="">전체 분류</option>
              {(filters?.group_keys ?? []).map((group) => (
                <option key={group} value={group}>
                  {formatPublicCategoryLabel(group)}
                </option>
              ))}
            </select>
          </label>
          <label className="field-block">
            <span>패턴</span>
            <select value={patternName} onChange={(event) => setPatternName(event.target.value)}>
              <option value="">전체 패턴</option>
              {(filters?.pattern_names ?? []).map((pattern) => (
                <option key={pattern} value={pattern}>
                  {pattern}
                </option>
              ))}
            </select>
          </label>
          <label className="field-block">
            <span>정렬</span>
            <select value={sortBy} onChange={(event) => setSortBy(event.target.value)}>
              {sortOptions.map((option) => (
                <option key={option.value} value={option.value}>
                  {formatSortLabel(option.value) || option.label}
                </option>
              ))}
            </select>
          </label>
        </div>

        {activeFilterChips.length ? (
          <div className="filter-chip-row" aria-label="Active filters">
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

        <div className="share-view-strip" aria-label="검색 조건 링크">
          <div>
            <span>현재 조건</span>
            <strong>{activeFilterCount ? `${formatInteger(activeFilterCount)}개 필터 적용` : "기본 검색"}</strong>
          </div>
          <input readOnly value={currentViewHref} aria-label="현재 검색 조건 링크" />
          <Link to={currentViewHref}>열기</Link>
        </div>

        <div className="subrail">
          <span>{`표시 ${formatInteger(visibleRows.length)} / ${formatInteger(filteredRows.length)}`}</span>
          <span>{`필터 ${formatInteger(activeFilterCount)}개`}</span>
          <span>{`미리보기 ${formatInteger(FREE_PREVIEW_LIMITS.scannerRows)}개`}</span>
          <span>{`업데이트 ${formatDateTime(snapshotMeta?.snapshot_updated_at ?? scannedAt)}`}</span>
          {snapshotMeta?.snapshot_stale_delta_minutes ? (
            <span>{`지연 ${formatInteger(snapshotMeta.snapshot_stale_delta_minutes)}분`}</span>
          ) : null}
        </div>

        <ScannerPublicOverview
          rows={visibleRows}
          contextLabel={snapshotQuery.isLoading ? "불러오는 중" : "종목 흐름"}
          topHrefBuilder={(row) => `/stocks/${row.code}`}
          renderCodeCell={(row) => <Link to={`/stocks/${row.code}`}>{row.code}</Link>}
          renderNameCell={(row) => (
            <div className="cell-stack">
              <Link to={`/stocks/${row.code}`}>{row.name || row.code}</Link>
              <span className="cell-subtle">{formatPublicCategoryLabel(row.group_key)}</span>
            </div>
          )}
          renderTotalCell={(row) => (
            <div className="cell-stack">
              <strong className="table-emphasis">{formatNumber(row.total_score, 1)}</strong>
              <span className="cell-subtle">{`상대강도 ${formatNumber(row.rs_score, 1)} · 품질 ${formatNumber(row.quality_score, 1)}`}</span>
            </div>
          )}
          renderPatternCell={(row) => (
            <div className="cell-stack">
              <strong>{row.pattern_name || "없음"}</strong>
              <span className="cell-subtle">{`패턴 ${formatNumber(row.pattern_score, 1)} · 20일선 ${formatNumber(row.gap20, 2)}`}</span>
            </div>
          )}
          emptyTitle={snapshotQuery.isLoading ? "종목 흐름을 불러오는 중" : "조건에 맞는 종목이 없습니다"}
          emptyDescription="검색어나 필터를 바꿔 다시 확인해보세요."
        />
        <PreviewLimitBanner visibleCount={visibleRows.length} totalCount={filteredRows.length} label="종목검색 미리보기" />
        <LockedFeaturePanel
          title="더 넓은 검색은 Pro에서 열립니다"
          description="기본 화면은 빠른 확인에 맞추고, 더 많은 행과 세부 필터는 Pro에서 제공합니다."
          features={[
            "세부 숫자 필터",
            "미리보기 이후 전체 결과",
            "조건 저장과 비교 보기",
          ]}
        />
        <UpgradePrompt
          compact={hiddenRowCount <= 0}
          title="종목검색 전체 보기"
          description="더 많은 결과와 세부 필터가 필요할 때 Pro 화면에서 이어서 확인합니다."
          bullets={["전체 결과 표시", "고급 필터", "검색 조건 저장"]}
        />
      </Panel>
    </div>
  );
}
