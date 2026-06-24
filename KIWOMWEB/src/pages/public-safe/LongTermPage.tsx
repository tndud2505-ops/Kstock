import { useEffect, useMemo } from "react";
import { StatusBadge } from "../../components/common/StatusBadge";
import { LongTermPublicOverview } from "@shared/components/LongTermPublicOverview";
import { useQuery } from "@tanstack/react-query";
import { fetchWorkspaceHealth } from "../../api/runtimeApi";
import { useSearchParams } from "react-router-dom";
import { CandidateTab as LongTermCandidateTab } from "../longterm/CandidateTab";
import { EvidenceTab as LongTermEvidenceTab } from "../longterm/EvidenceTab";
import { LongTermPageShell } from "../longterm/LongTermPageShell";
import { LongTermRsCtxTab } from "../longterm/LongTermRsCtxTab";
import { SectorTab, TaxonomyTab, ThemeMapTab, ThemesTab } from "../longterm/LongTermResearchTabs";
import {
  CaptureReadinessStatus,
  HorizonOutcomeCell,
  OutcomeSegmentPanel,
  PaperValidationGatePanel,
  PortfolioReviewTab,
  ReviewBenchmarkStatus,
  ReviewDeltaPanel,
  ScenarioTab,
} from "../longterm/LongTermReviewPanels";
import {
  EmptyLine,
  FreshnessHint,
  LongTermHeader,
  reviewBucketTone,
  ScoreBar,
  ScoreStack,
  scoreStateTone,
  sourceTone,
} from "../longterm/LongTermSharedUi";
import { UniverseAuditTab as LongTermUniverseAuditTab } from "../longterm/UniverseAuditTab";
import { ValidationTab as LongTermValidationTab } from "../longterm/ValidationTab";
import {
  cyclePhaseLabel,
  displayClassificationSourceLabel,
  displayIndustryLabel,
  displaySourceTierLabel,
  displayThemeStatusLabel,
  displayThemeTypeLabel,
  joinReasonCodes,
  labelReasonCode,
  LONGTERM_CANDIDATE_PAGE_SIZE,
  portfolioWarningLabel,
  themeStatusLabel,
} from "../longterm/longtermLabels";
import {
  formatDateTime,
  formatInteger,
  formatNumber,
  formatPct,
  prettifyKeyLabel,
} from "../longterm/longtermFormatters";
import {
  LONGTERM_SUMMARY_CACHE_REFETCH_MS,
  useLongTermQueries,
  type LongTermActiveTab,
} from "../longterm/useLongTermQueries";
import type { LongTermBoard } from "../../types/longterm";

function buildUniverseAuditLaneDomId(laneKey?: string | null) {
  const normalized = String(laneKey || "").trim();
  return normalized ? `longterm-universe-audit-lane-${normalized.replace(/[^a-zA-Z0-9_-]+/g, "-")}` : "longterm-universe-audit-lane";
}

function countRsCtxEligibleCandidates(board?: LongTermBoard | null) {
  return board?.candidates.filter((candidate) => candidate.rank_eligible !== false && candidate.review_bucket !== "data_check").length || 0;
}

export function LongTermPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const diagnosticsSection = searchParams.get("diag_section");
  const diagnosticsLane = searchParams.get("audit_lane");
  const showDiagnostics = searchParams.get("diag") === "1" || Boolean(diagnosticsSection);
  const activeTabParam = searchParams.get("tab");
  const legacyWatchBoardTabRequested = activeTabParam === "network" || activeTabParam === "evidence";
  const activeTab: LongTermActiveTab =
    activeTabParam === "rsctx" ||
    activeTabParam === "taxonomy" ||
    activeTabParam === "issues" ||
    legacyWatchBoardTabRequested ||
    activeTabParam === "candidates" ||
    activeTabParam === "validation"
      ? legacyWatchBoardTabRequested
        ? "issues"
        : activeTabParam
      : "cycle";
  const handleTabChange = (nextTab: LongTermActiveTab) => {
    if (nextTab === activeTab) return;
    const nextSearchParams = new URLSearchParams(searchParams);
    if (nextTab === "cycle") {
      nextSearchParams.delete("tab");
    } else {
      nextSearchParams.set("tab", nextTab);
    }
    setSearchParams(nextSearchParams, { replace: true });
  };
  const handleDiagnosticsToggle = () => {
    const nextSearchParams = new URLSearchParams(searchParams);
    if (showDiagnostics) {
      nextSearchParams.delete("diag");
      nextSearchParams.delete("diag_section");
      nextSearchParams.delete("audit_lane");
    } else {
      nextSearchParams.set("diag", "1");
    }
    setSearchParams(nextSearchParams, { replace: true });
  };
  const {
    showThemeRefresh,
    boardQuery,
    refreshMutation,
    taxonomyQuery,
    themesQuery,
    themeMapQuery,
    evidenceBoardQuery,
    issueQueueQuery,
    refreshThemesMutation,
    reviewsQuery,
    universeAuditQuery,
    captureMutation,
    board,
    taxonomy,
    themes,
    themeMap,
    evidenceBoard,
    issueQueue,
    reviews,
    universeAudit,
    resumeRefreshAt,
  } = useLongTermQueries(activeTab);
  const workspaceHealthQuery = useQuery({
    queryKey: ["workspace", "health"],
    queryFn: fetchWorkspaceHealth,
    refetchInterval: 60_000,
    staleTime: 30_000,
    refetchOnWindowFocus: false,
  });
  const runtimeErrorMessage = workspaceHealthQuery.error ? (workspaceHealthQuery.error as Error).message : null;

  useEffect(() => {
    if (!legacyWatchBoardTabRequested) return;
    const nextSearchParams = new URLSearchParams(searchParams);
    nextSearchParams.set("tab", "issues");
    setSearchParams(nextSearchParams, { replace: true });
  }, [legacyWatchBoardTabRequested, searchParams, setSearchParams]);

  useEffect(() => {
    if (!diagnosticsLane) return;
    if (showDiagnostics && diagnosticsSection === "universe-audit") return;
    const nextSearchParams = new URLSearchParams(searchParams);
    nextSearchParams.set("diag", "1");
    nextSearchParams.set("diag_section", "universe-audit");
    setSearchParams(nextSearchParams, { replace: true });
  }, [diagnosticsLane, diagnosticsSection, searchParams, setSearchParams, showDiagnostics]);

  useEffect(() => {
    if (!diagnosticsSection) return;
    if (searchParams.get("diag") === "1") return;
    const nextSearchParams = new URLSearchParams(searchParams);
    nextSearchParams.set("diag", "1");
    setSearchParams(nextSearchParams, { replace: true });
  }, [diagnosticsSection, searchParams, setSearchParams]);

  useEffect(() => {
    if (!showDiagnostics) return;
    if (diagnosticsSection || diagnosticsLane) return;
    const nextSearchParams = new URLSearchParams(searchParams);
    nextSearchParams.set("diag_section", "universe-audit");
    setSearchParams(nextSearchParams, { replace: true });
  }, [diagnosticsLane, diagnosticsSection, searchParams, setSearchParams, showDiagnostics]);

  const tabCounts = useMemo(
    () => ({
      cycle: board?.sectors.length || 0,
      rsctx: countRsCtxEligibleCandidates(board),
      taxonomy: taxonomy?.industries.length || board?.candidates.length || 0,
      issues:
        Math.max(themes.length, themeMap?.themes.length || 0) +
          (evidenceBoard?.counts
            ? (evidenceBoard.counts.score_input_ready || 0) +
              (evidenceBoard.counts.official_but_not_ready || 0) +
              (evidenceBoard.counts.watch_only || 0)
            : board?.evidence.length || 0) || 0,
      network: themeMap?.themes.length || 0,
      evidence: evidenceBoard?.counts
        ? (evidenceBoard.counts.score_input_ready || 0) + (evidenceBoard.counts.official_but_not_ready || 0) + (evidenceBoard.counts.watch_only || 0)
        : board?.evidence.length || 0,
      candidates: board?.candidates.length || 0,
      validation: reviews.length,
    }),
    [board, evidenceBoard?.counts, reviews.length, taxonomy?.industries.length, themeMap?.themes.length, themes.length],
  );

  const sharedTaxonomy = useMemo(
    () => {
      const sectorIndustries = (board?.sectors || []).map((sector) => ({
        industry: displayIndustryLabel(sector.sector),
        candidate_count: sector.member_count ?? 0,
        sub_industries: [],
        industry_turnaround_score: sector.industry_turnaround_score ?? sector.sector_rotation_score ?? null,
        avg_return_5d_pct: sector.return_5d_pct ?? null,
        avg_return_1m_pct: sector.return_1m_pct ?? null,
        avg_return_3m_pct: sector.return_3m_pct ?? null,
        avg_return_6m_pct: sector.return_6m_pct ?? null,
        avg_return_12m_pct: sector.return_12m_pct ?? null,
        baseline_return_5d_pct: 0,
        baseline_return_1m_pct: 0,
        baseline_return_3m_pct: 0,
        baseline_return_6m_pct: 0,
        baseline_return_12m_pct: 0,
        excess_return_5d_pct: sector.return_5d_pct ?? null,
        excess_return_1m_pct: sector.return_1m_pct ?? null,
        excess_return_3m_pct: sector.return_3m_pct ?? null,
        excess_return_6m_pct: sector.return_6m_pct ?? null,
        excess_return_12m_pct: sector.return_12m_pct ?? null,
        persistence_3m_score: null,
        persistence_3m_label: null,
        leader_count:
          typeof sector.breadth_positive_pct === "number"
            ? Math.round(((sector.member_count ?? 0) * sector.breadth_positive_pct) / 100)
            : sector.top_codes?.length ?? null,
        leader_ratio: sector.breadth_positive_pct ?? null,
      }));
      const sectorByIndustry = new Map(sectorIndustries.map((industry) => [industry.industry, industry] as const));
      const taxonomyIndustries = (taxonomy?.industries || []).map((industry) => {
        const label = displayIndustryLabel(industry.industry);
        const sectorMetrics = sectorByIndustry.get(label);
        const rawIndustry = industry as typeof industry & {
          industry_turnaround_score?: number | null;
          avg_return_5d_pct?: number | null;
          avg_return_1m_pct?: number | null;
          avg_return_3m_pct?: number | null;
          avg_return_6m_pct?: number | null;
          avg_return_12m_pct?: number | null;
          baseline_return_5d_pct?: number | null;
          baseline_return_1m_pct?: number | null;
          baseline_return_3m_pct?: number | null;
          baseline_return_6m_pct?: number | null;
          baseline_return_12m_pct?: number | null;
          excess_return_5d_pct?: number | null;
          excess_return_1m_pct?: number | null;
          excess_return_3m_pct?: number | null;
          excess_return_6m_pct?: number | null;
          excess_return_12m_pct?: number | null;
          persistence_3m_score?: number | null;
          persistence_3m_label?: string | null;
          leader_count?: number | null;
          leader_ratio?: number | null;
        };
        return {
          industry: label,
          candidate_count: industry.candidate_count ?? sectorMetrics?.candidate_count ?? 0,
          sub_industries: (industry.sub_industries || [])
            .map((item) => {
              if (typeof item === "string") return item;
              return item.sub_industry || item.sub_industry_key || "";
            })
            .filter(Boolean),
          industry_turnaround_score: rawIndustry.industry_turnaround_score ?? sectorMetrics?.industry_turnaround_score ?? null,
          avg_return_5d_pct: rawIndustry.avg_return_5d_pct ?? sectorMetrics?.avg_return_5d_pct ?? null,
          avg_return_1m_pct: rawIndustry.avg_return_1m_pct ?? sectorMetrics?.avg_return_1m_pct ?? null,
          avg_return_3m_pct: rawIndustry.avg_return_3m_pct ?? sectorMetrics?.avg_return_3m_pct ?? null,
          avg_return_6m_pct: rawIndustry.avg_return_6m_pct ?? sectorMetrics?.avg_return_6m_pct ?? null,
          avg_return_12m_pct: rawIndustry.avg_return_12m_pct ?? sectorMetrics?.avg_return_12m_pct ?? null,
          baseline_return_5d_pct: rawIndustry.baseline_return_5d_pct ?? sectorMetrics?.baseline_return_5d_pct ?? null,
          baseline_return_1m_pct: rawIndustry.baseline_return_1m_pct ?? sectorMetrics?.baseline_return_1m_pct ?? null,
          baseline_return_3m_pct: rawIndustry.baseline_return_3m_pct ?? sectorMetrics?.baseline_return_3m_pct ?? null,
          baseline_return_6m_pct: rawIndustry.baseline_return_6m_pct ?? sectorMetrics?.baseline_return_6m_pct ?? null,
          baseline_return_12m_pct: rawIndustry.baseline_return_12m_pct ?? sectorMetrics?.baseline_return_12m_pct ?? null,
          excess_return_5d_pct: rawIndustry.excess_return_5d_pct ?? sectorMetrics?.excess_return_5d_pct ?? null,
          excess_return_1m_pct: rawIndustry.excess_return_1m_pct ?? sectorMetrics?.excess_return_1m_pct ?? null,
          excess_return_3m_pct: rawIndustry.excess_return_3m_pct ?? sectorMetrics?.excess_return_3m_pct ?? null,
          excess_return_6m_pct: rawIndustry.excess_return_6m_pct ?? sectorMetrics?.excess_return_6m_pct ?? null,
          excess_return_12m_pct: rawIndustry.excess_return_12m_pct ?? sectorMetrics?.excess_return_12m_pct ?? null,
          persistence_3m_score: rawIndustry.persistence_3m_score ?? sectorMetrics?.persistence_3m_score ?? null,
          persistence_3m_label: rawIndustry.persistence_3m_label ?? sectorMetrics?.persistence_3m_label ?? null,
          leader_count: rawIndustry.leader_count ?? sectorMetrics?.leader_count ?? null,
          leader_ratio: rawIndustry.leader_ratio ?? sectorMetrics?.leader_ratio ?? null,
        };
      });
      const taxonomyIndustrySet = new Set(taxonomyIndustries.map((industry) => industry.industry));
      const mergedIndustries = [
        ...taxonomyIndustries,
        ...sectorIndustries.filter((industry) => !taxonomyIndustrySet.has(industry.industry)),
      ];
      return {
        industries: mergedIndustries,
        updated_at: board?.research_updated_at ?? board?.generated_at ?? null,
        snapshot_scanned_at: board?.snapshot_scanned_at ?? null,
        freshness_status: board?.freshness_status ?? null,
      };
    },
    [board?.freshness_status, board?.generated_at, board?.research_updated_at, board?.sectors, board?.snapshot_scanned_at, taxonomy],
  );

  const diagnosticsWarnings = useMemo(() => {
    const warningSet = new Set<string>();
    board?.portfolio_review.warnings.forEach((warning) => warningSet.add(warning));
    board?.scenario_review.global_warnings.forEach((warning) => warningSet.add(warning));
    board?.latest_review_delta?.warnings?.forEach((warning) => warningSet.add(warning));
    if ((universeAudit?.current_universe.sub_industry_null_count || 0) > 0) warningSet.add("sub_industry_missing");
    if ((universeAudit?.expansion_review.daily_cache_backfill_plan?.pending_count || 0) > 0) warningSet.add("data_readiness_block");
    return [...warningSet];
  }, [board, universeAudit]);

  const diagnosticsPreview = diagnosticsWarnings.length ? joinReasonCodes(diagnosticsWarnings.slice(0, 2)) : "No extra warnings";

  useEffect(() => {
    if (!showDiagnostics || diagnosticsSection !== "universe-audit") return;
    const target =
      (diagnosticsLane ? document.getElementById(buildUniverseAuditLaneDomId(diagnosticsLane)) : null) ||
      document.getElementById("longterm-universe-audit");
    if (!target) return;
    const scrollToTarget = () => {
      const top = target.getBoundingClientRect().top + window.scrollY - 16;
      window.scrollTo({ top, behavior: "auto" });
    };
    const frameId = window.requestAnimationFrame(scrollToTarget);
    const timeoutId = window.setTimeout(scrollToTarget, 180);
    return () => {
      window.cancelAnimationFrame(frameId);
      window.clearTimeout(timeoutId);
    };
  }, [board, diagnosticsLane, diagnosticsSection, showDiagnostics, universeAudit]);

  return (
    <LongTermPageShell
      activeTab={activeTab}
      board={board}
      diagnosticsPreview={diagnosticsPreview}
      diagnosticsWarningsCount={diagnosticsWarnings.length}
      errors={
        <>
          {boardQuery.isLoading ? <EmptyLine title="Loading long-term board" detail="Fetching summary and cache state." /> : null}
          {boardQuery.error ? <EmptyLine title="Failed to load long-term board" detail={(boardQuery.error as Error).message} /> : null}
          {refreshMutation.error ? <EmptyLine title="Board recompute failed" detail={(refreshMutation.error as Error).message} /> : null}
          {refreshThemesMutation.error ? <EmptyLine title="Theme refresh failed" detail={(refreshThemesMutation.error as Error).message} /> : null}
          {issueQueueQuery.error ? <EmptyLine title="Issue queue load failed" detail={(issueQueueQuery.error as Error).message} /> : null}
          {captureMutation.error ? <EmptyLine title="Review capture failed" detail={(captureMutation.error as Error).message} /> : null}
        </>
      }
      header={
        <>
          <LongTermHeader
            board={board}
            querying={boardQuery.isFetching}
            refreshing={refreshMutation.isPending}
            themeRefreshing={refreshThemesMutation.isPending}
            showThemeRefresh={showThemeRefresh}
            lastFetchedAt={boardQuery.dataUpdatedAt}
            resumeRefreshAt={resumeRefreshAt}
            runtimeHealth={workspaceHealthQuery.data}
            runtimeLoading={workspaceHealthQuery.isLoading}
            runtimeErrorMessage={runtimeErrorMessage}
            summaryAutoRefreshMs={LONGTERM_SUMMARY_CACHE_REFETCH_MS}
            onCacheRefetch={() => boardQuery.refetch()}
            onBoardRefresh={() => refreshMutation.mutate()}
            onRefreshThemes={() => refreshThemesMutation.mutate()}
          />
        </>
      }
      summary={
        board ? (
          <LongTermPublicOverview
            board={board}
            taxonomy={sharedTaxonomy}
            contextLabel="공통 읽기 요약"
            candidateHrefBuilder={(candidate) => `/stocks/${candidate.code}`}
            emptyTitle="공통 롱텀 요약이 아직 없습니다"
            emptyDescription="운영자 전용 탭은 아래에 두고, 상단은 공개 웹과 같은 읽기 전용 요약만 표시합니다."
            showIndustryExplorer
            showCandidatePreview={false}
            showThemePreview={false}
          />
        ) : null
      }
      tabCounts={tabCounts}
      onTabChange={handleTabChange}
      onToggleDiagnostics={handleDiagnosticsToggle}
      showDiagnostics={showDiagnostics}
      mainContent={
        <>
          {activeTab === "cycle" && board ? <SectorTab sectors={board.sectors} /> : null}
          {activeTab === "rsctx" && board ? (
            <LongTermRsCtxTab
              board={board}
              freshnessStatus={board.freshness_status}
              requiresRefreshBeforeInterpretation={board.requires_refresh_before_interpretation}
            />
          ) : null}
          {activeTab === "taxonomy" && board ? (
            <TaxonomyTab
              candidates={board.candidates}
              taxonomy={taxonomy}
              themes={themes}
            />
          ) : null}
          {activeTab === "issues" && board ? (
            <>
              <section className="longterm-tab-panel">
                <div className="longterm-policy-line">
                  <StatusBadge tone="info">한 화면 검토</StatusBadge>
                  <span>테마, 연결 관계, 공식 근거를 한 흐름에서 같이 확인합니다.</span>
                  <span>{`테마 ${formatInteger(themes.length)} / 연결 테마 ${formatInteger(themeMap?.themes.length || 0)} / 근거 ${formatInteger(tabCounts.evidence)}`}</span>
                </div>
                <div className="longterm-policy-line">
                  <StatusBadge tone="warning">핵심 근거부터 점검</StatusBadge>
                  <span>공시, 반복되는 발행사 이벤트, 발행사 식별이 분명한 공식 업데이트를 우선 봅니다.</span>
                  <span>발행사가 섞인 기사형 근거는 연결 근거가 쌓일 때까지 보수적으로 검토합니다.</span>
                </div>
                <div className="longterm-policy-line">
                  <StatusBadge tone="muted">검토 전용 보드</StatusBadge>
                  <span>여기서 보는 RS / CTX 변화는 추천 순위나 실매매 실행 흐름에는 반영되지 않습니다.</span>
                  <span>승격 전에 테마와 연결 근거를 점검하는 용도로만 읽으세요.</span>
                </div>
              </section>
              <ThemesTab
                themes={themes}
                freshnessStatus={themesQuery.data?.freshness_status}
                requiresRefreshBeforeInterpretation={themesQuery.data?.requires_refresh_before_interpretation}
              />
              <ThemeMapTab themeMap={themeMap} />
              <LongTermEvidenceTab
                evidence={board.evidence}
                evidenceBoard={evidenceBoard}
                issueQueue={issueQueue}
                sourceRegistry={board.source_registry}
                displayIndustryLabel={displayIndustryLabel}
                displaySourceTierLabel={displaySourceTierLabel}
                EmptyLine={EmptyLine}
                formatDateTime={formatDateTime}
                formatInteger={formatInteger}
                formatNumber={formatNumber}
                FreshnessHint={FreshnessHint}
                joinReasonCodes={joinReasonCodes}
                labelReasonCode={labelReasonCode}
                sourceTone={sourceTone}
                StatusBadge={StatusBadge}
                themeStatusLabel={themeStatusLabel}
              />
            </>
          ) : null}
          {activeTab === "candidates" && board ? (
            <LongTermCandidateTab
              candidates={board.candidates}
              freshnessStatus={board.freshness_status}
              requiresRefreshBeforeInterpretation={board.requires_refresh_before_interpretation}
              ordering={board.candidate_ordering}
              themes={themes}
              cyclePhaseLabel={cyclePhaseLabel}
              displayClassificationSourceLabel={displayClassificationSourceLabel}
              displayIndustryLabel={displayIndustryLabel}
              displayThemeStatusLabel={displayThemeStatusLabel}
              displayThemeTypeLabel={displayThemeTypeLabel}
              formatInteger={formatInteger}
              formatNumber={formatNumber}
              formatPct={formatPct}
              labelReasonCode={labelReasonCode}
              pageSizeDefault={LONGTERM_CANDIDATE_PAGE_SIZE}
              prettifyKeyLabel={prettifyKeyLabel}
              reviewBucketTone={reviewBucketTone}
              scoreStateTone={scoreStateTone}
              ScoreBar={ScoreBar}
              ScoreStack={ScoreStack}
              StatusBadge={StatusBadge}
            />
          ) : null}
          {activeTab === "validation" ? (
            <LongTermValidationTab
              board={board}
              CaptureReadinessStatus={CaptureReadinessStatus}
              capturing={captureMutation.isPending}
              delta={board?.latest_review_delta}
              EmptyLine={EmptyLine}
              formatDateTime={formatDateTime}
              formatInteger={formatInteger}
              HorizonOutcomeCell={HorizonOutcomeCell}
              loading={reviewsQuery.isLoading}
              onCapture={() => captureMutation.mutate()}
              OutcomeSegmentPanel={OutcomeSegmentPanel}
              PaperValidationGatePanel={PaperValidationGatePanel}
              portfolioWarningLabel={portfolioWarningLabel}
              ReviewBenchmarkStatus={ReviewBenchmarkStatus}
              ReviewDeltaPanel={ReviewDeltaPanel}
              reviews={reviews}
              StatusBadge={StatusBadge}
              validationGate={reviewsQuery.data?.validation_gate}
            />
          ) : null}
        </>
      }
      diagnosticsContent={
        board ? (
          <>
            <PortfolioReviewTab review={board.portfolio_review} benchmarkReadiness={board.benchmark_readiness} />
            <ScenarioTab review={board.scenario_review} />
            <div id="longterm-universe-audit">
              <LongTermUniverseAuditTab
                audit={universeAudit}
                error={universeAuditQuery.error}
                focusedLaneKey={diagnosticsLane}
                joinReasonCodes={joinReasonCodes}
                loading={universeAuditQuery.isLoading}
              />
            </div>
          </>
        ) : null
      }
    />
  );
}
