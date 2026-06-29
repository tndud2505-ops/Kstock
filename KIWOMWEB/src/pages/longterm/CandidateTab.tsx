import type { ReactNode } from "react";
import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import type { LongTermBoard, LongTermCandidate, LongTermTheme } from "../../types/longterm";
import { FreshnessHint } from "./LongTermSharedUi";

type Tone = "positive" | "warning" | "danger" | "muted" | "info";
type ScoreTone = "default" | "good" | "warn" | "risk";

function escapeCsvField(value: string | number | null | undefined) {
  if (value === null || value === undefined) return "";
  const text = String(value);
  return `"${text.replace(/"/g, '""')}"`;
}

function buildCandidateLaneKey(candidate: Pick<LongTermCandidate, "group_key" | "industry" | "sector">) {
  const groupKey = String(candidate.group_key || candidate.sector || "").trim();
  if (groupKey) return `industry::${groupKey}`;
  const industry = String(candidate.industry || "").trim();
  if (industry) return `industry::${industry}`;
  const sector = String(candidate.sector || "").trim();
  return sector ? `sector::${sector}` : "";
}

function buildCandidateMappingHref(candidate: Pick<LongTermCandidate, "group_key" | "industry" | "sector">) {
  const laneKey = buildCandidateLaneKey(candidate);
  if (!laneKey) return "/longterm?diag=1&diag_section=universe-audit";
  const params = new URLSearchParams();
  params.set("diag", "1");
  params.set("diag_section", "universe-audit");
  params.set("audit_lane", laneKey);
  return `/longterm?${params.toString()}`;
}

function buildCandidateUniverseAuditHref(candidate: Pick<LongTermCandidate, "group_key" | "industry" | "sector">) {
  const laneKey = buildCandidateLaneKey(candidate);
  if (!laneKey) return "/longterm?diag=1&diag_section=universe-audit";
  const params = new URLSearchParams();
  params.set("diag", "1");
  params.set("diag_section", "universe-audit");
  params.set("audit_lane", laneKey);
  return `/longterm?${params.toString()}`;
}

type CandidateTabProps = {
  candidates: LongTermCandidate[];
  cyclePhaseLabel: Record<string, string>;
  displayClassificationSourceLabel: (value?: string | null) => string;
  displayIndustryLabel: (value?: string | null) => string;
  displayThemeStatusLabel: (value?: string | null) => string;
  displayThemeTypeLabel: (value?: string | null) => string;
  formatInteger: (value: number | null | undefined) => string;
  formatNumber: (value: number | null | undefined, digits?: number) => string;
  formatPct: (value: number | null | undefined) => string;
  freshnessStatus?: string;
  labelReasonCode: (code?: string | null) => string;
  ordering?: LongTermBoard["candidate_ordering"];
  pageSizeDefault: number;
  prettifyKeyLabel: (value: string) => string;
  requiresRefreshBeforeInterpretation?: boolean;
  reviewBucketTone: (bucket: string) => Tone;
  scoreStateTone: (state?: string) => Tone;
  ScoreBar: (props: { value: number | null | undefined; tone?: ScoreTone }) => JSX.Element;
  ScoreStack: (props: { candidate: LongTermCandidate }) => JSX.Element;
  StatusBadge: (props: { tone: Tone; children: ReactNode }) => JSX.Element;
  themes: LongTermTheme[];
};

export function CandidateTab({
  candidates,
  cyclePhaseLabel,
  displayClassificationSourceLabel,
  displayIndustryLabel,
  displayThemeStatusLabel,
  displayThemeTypeLabel,
  formatInteger,
  formatNumber,
  formatPct,
  freshnessStatus,
  labelReasonCode,
  ordering,
  pageSizeDefault,
  prettifyKeyLabel,
  requiresRefreshBeforeInterpretation,
  reviewBucketTone,
  scoreStateTone,
  ScoreBar,
  ScoreStack,
  StatusBadge,
  themes,
}: CandidateTabProps) {
  const [query, setQuery] = useState("");
  const [bucketFilter, setBucketFilter] = useState("all");
  const [riskFilter, setRiskFilter] = useState("all");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(pageSizeDefault);

  const themeNameById = useMemo(
    () =>
      Object.fromEntries(themes.map((theme) => [theme.theme_id, theme.theme_name || prettifyKeyLabel(theme.theme_id)])) as Record<string, string>,
    [prettifyKeyLabel, themes],
  );

  const normalizedCandidates = useMemo(
    () =>
      candidates.map((candidate) => ({
        ...candidate,
        risk_flags: candidate.risk_flags || [],
        linked_themes: candidate.linked_themes || [],
        theme_types: candidate.theme_types || [],
        theme_score_context: {
          score_input_ready: candidate.theme_score_context?.score_input_ready || 0,
          official_but_not_ready: candidate.theme_score_context?.official_but_not_ready || 0,
          watch_only: candidate.theme_score_context?.watch_only || 0,
        },
        score_state:
          candidate.score_state ||
          (candidate.score_blocked
            ? "data_check"
            : (candidate.theme_score_context?.score_input_ready || 0) > 0
              ? "score_input_ready"
              : (candidate.theme_score_context?.official_but_not_ready || 0) > 0
                ? "official_but_not_ready"
                : "watch_only"),
        score_entry_blockers: candidate.score_entry_blockers || [],
      })),
    [candidates],
  );

  const bucketOptions = useMemo(() => {
    const found = new Set(normalizedCandidates.map((candidate) => candidate.review_bucket || "low_priority"));
    return ["all", "core_review", "watch_review", "risk_review", "data_check", "low_priority"].filter(
      (bucket) => bucket === "all" || found.has(bucket),
    );
  }, [normalizedCandidates]);

  const filteredCandidates = useMemo(() => {
    const normalizedQuery = query.trim().toLowerCase();
    return normalizedCandidates.filter((candidate) => {
      const textMatch =
        !normalizedQuery ||
        candidate.name.toLowerCase().includes(normalizedQuery) ||
        candidate.code.toLowerCase().includes(normalizedQuery) ||
        candidate.sector.toLowerCase().includes(normalizedQuery) ||
        candidate.industry.toLowerCase().includes(normalizedQuery) ||
        candidate.sub_industry.toLowerCase().includes(normalizedQuery) ||
        candidate.value_chain.toLowerCase().includes(normalizedQuery);
      const bucketMatch = bucketFilter === "all" || candidate.review_bucket === bucketFilter;
      const riskMatch =
        riskFilter === "all" ||
        (riskFilter === "clean" && candidate.risk_flags.length === 0) ||
        (riskFilter === "risk" && candidate.risk_flags.length > 0) ||
        (riskFilter === "daily_missing" && candidate.risk_flags.includes("daily_cache_missing"));
      return textMatch && bucketMatch && riskMatch;
    });
  }, [bucketFilter, normalizedCandidates, query, riskFilter]);

  useEffect(() => {
    setPage(1);
  }, [query, bucketFilter, riskFilter]);

  const totalCandidatePages = Math.max(1, Math.ceil(filteredCandidates.length / pageSize));
  const safePage = Math.min(page, totalCandidatePages);
  const pageStart = (safePage - 1) * pageSize;
  const visibleCandidates = filteredCandidates.slice(pageStart, pageStart + pageSize);
  const filteredScoreReadyCount = filteredCandidates.filter((candidate) => candidate.score_state === "score_input_ready").length;
  const filteredNeedsMappingCount = filteredCandidates.filter((candidate) => candidate.score_state === "official_but_not_ready").length;
  const filteredDailyCacheBlockedCount = filteredCandidates.filter(
    (candidate) =>
      candidate.risk_flags.includes("daily_cache_missing") ||
      candidate.score_entry_blockers.includes("daily_cache_missing") ||
      candidate.score_block_reason === "daily_cache_missing",
  ).length;
  const exportRows = useMemo(
    () =>
      filteredCandidates.map((candidate) => ({
        rank: candidate.rank,
        code: candidate.code,
        name: candidate.name,
        sector: displayIndustryLabel(candidate.sector),
        industry: displayIndustryLabel(candidate.industry || candidate.sector),
        sub_industry: candidate.sub_industry || "",
        value_chain: candidate.value_chain || "",
        review_bucket: labelReasonCode(candidate.review_bucket),
        score_state: displayThemeStatusLabel(candidate.score_state),
        cycle_phase: cyclePhaseLabel[candidate.cycle_phase || ""] || candidate.cycle_phase || "--",
        longterm_score: candidate.longterm_score ?? "",
        official_evidence_count: candidate.official_evidence_count ?? 0,
        watch_evidence_count: candidate.watch_evidence_count ?? 0,
        issue_heat_score: candidate.issue_heat_score ?? 0,
        recent_issue_count_7d: candidate.recent_issue_count_7d ?? 0,
        official_issue_count_30d: candidate.official_issue_count_30d ?? 0,
        independent_source_count_7d: candidate.independent_source_count_7d ?? 0,
        linked_themes: (candidate.linked_themes || [])
          .map((themeId) => themeNameById[themeId] || prettifyKeyLabel(themeId))
          .join(" | "),
        theme_types: candidate.theme_types.map((type) => displayThemeTypeLabel(type)).join(", "),
        risk_flags: candidate.risk_flags.map((flag) => labelReasonCode(flag)).join(", "),
        score_entry_blockers: candidate.score_entry_blockers.map((reason) => labelReasonCode(reason)).join(", "),
        data_quality: candidate.data_quality === "daily_cache" ? "일봉 캐시" : "스냅샷만",
        return_3m_pct: candidate.return_3m_pct ?? "",
        return_6m_pct: candidate.return_6m_pct ?? "",
        return_12m_pct: candidate.return_12m_pct ?? "",
        classification_source: displayClassificationSourceLabel(candidate.classification?.source),
        classification_confidence_pct: candidate.classification_confidence === null || candidate.classification_confidence === undefined ? "" : (candidate.classification_confidence * 100).toFixed(0),
        research_note: candidate.research_note || candidate.watch_reason || "",
      })),
    [
      cyclePhaseLabel,
      displayClassificationSourceLabel,
      displayIndustryLabel,
      displayThemeStatusLabel,
      displayThemeTypeLabel,
      filteredCandidates,
      labelReasonCode,
      prettifyKeyLabel,
      themeNameById,
    ],
  );

  const exportFilteredCsv = () => {
    if (!exportRows.length) return;
    const csvHeader = [
      "rank",
      "code",
      "name",
      "sector",
      "industry",
      "sub_industry",
      "value_chain",
      "review_bucket",
      "score_state",
      "cycle_phase",
      "longterm_score",
      "official_evidence_count",
      "watch_evidence_count",
      "issue_heat_score",
      "recent_issue_count_7d",
      "official_issue_count_30d",
      "independent_source_count_7d",
      "linked_themes",
      "theme_types",
      "risk_flags",
      "score_entry_blockers",
      "data_quality",
      "return_3m_pct",
      "return_6m_pct",
      "return_12m_pct",
      "classification_source",
      "classification_confidence_pct",
      "research_note",
    ];
    const csvLines = [
      csvHeader.join(","),
      ...exportRows.map((row) => csvHeader.map((column) => escapeCsvField(row[column as keyof typeof row])).join(",")),
    ];
    const csvContent = csvLines.join("\n");
    const blob = new Blob([csvContent], { type: "text/csv;charset=utf-8;" });
    const url = window.URL.createObjectURL(blob);
    const link = document.createElement("a");
    const timestamp = new Date().toISOString().slice(0, 19).replace(/[:T]/g, "-");
    link.href = url;
    link.download = `longterm-candidates-${timestamp}.csv`;
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    window.URL.revokeObjectURL(url);
  };

  return (
    <section className="longterm-tab-panel">
      <div className="longterm-policy-line">
        <FreshnessHint
          freshnessStatus={freshnessStatus}
          requiresRefreshBeforeInterpretation={requiresRefreshBeforeInterpretation}
        />
        <StatusBadge tone="info">우선 조치</StatusBadge>
        <span>{`점수 준비 ${formatInteger(filteredScoreReadyCount)} · 매핑 ${formatInteger(filteredNeedsMappingCount)} · 일봉 ${formatInteger(filteredDailyCacheBlockedCount)}`}</span>
        <span>점수 반영 전엔 수동 유니버스 점검과 매핑부터 봅니다.</span>
        <Link to="/longterm?diag=1&diag_section=universe-audit">유니버스 점검</Link>
        <Link to="/longterm?diag=1&diag_section=universe-audit">매핑 확인</Link>
      </div>

      <div className="longterm-filterbar" role="search" aria-label="장기 후보 필터">
        <input
          type="search"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          placeholder="종목명, 코드, 산업, 밸류체인 검색"
          aria-label="후보 검색"
        />
        <select value={bucketFilter} onChange={(event) => setBucketFilter(event.target.value)} aria-label="검토 구분 필터">
          {bucketOptions.map((bucket) => (
            <option key={bucket} value={bucket}>
              {bucket === "all" ? "검토 구분 전체" : labelReasonCode(bucket)}
            </option>
          ))}
        </select>
        <select value={riskFilter} onChange={(event) => setRiskFilter(event.target.value)} aria-label="리스크 필터">
          <option value="all">리스크 전체</option>
          <option value="clean">리스크 없음</option>
          <option value="risk">리스크 있음</option>
          <option value="daily_missing">일봉 캐시 부족</option>
        </select>
        <select
          value={pageSize}
          onChange={(event) => {
            setPageSize(Number(event.target.value) || pageSizeDefault);
            setPage(1);
          }}
          aria-label="후보 페이지 크기"
        >
          {[50, 100, 250].map((size) => (
            <option key={size} value={size}>
              {`${size}개 보기`}
            </option>
          ))}
        </select>
        <button className="soft-button" type="button" onClick={exportFilteredCsv} disabled={!filteredCandidates.length}>
          CSV 내보내기
        </button>
        <span>{`페이지 ${formatInteger(safePage)} / ${formatInteger(totalCandidatePages)} · 현재 ${formatInteger(visibleCandidates.length)}개 / 필터 ${formatInteger(filteredCandidates.length)}개 / 전체 ${formatInteger(normalizedCandidates.length)}개`}</span>
      </div>

      <div className="longterm-policy-line">
        <StatusBadge tone="muted">정렬 기준</StatusBadge>
        <span>{ordering?.label || "검토 구분을 먼저 보고, 같은 구간 안에서 장기 점수를 비교합니다."}</span>
        <span>이 표는 주문이나 자동매매와 직접 연결되지 않습니다.</span>
      </div>

      <div className="table-shell longterm-table-shell">
        <table className="longterm-table longterm-candidate-table">
          <thead>
            <tr>
              <th>종목</th>
              <th>산업</th>
              <th>현재 상태</th>
              <th>다음 조치</th>
              <th>사용자 점수</th>
              <th>종목 회복 / 산업 전환</th>
              <th>3M / 6M / 12M</th>
              <th>유동성·리스크</th>
              <th>근거</th>
            </tr>
          </thead>
          <tbody>
            {visibleCandidates.map((candidate) => {
              const candidateThemeLabels = candidate.linked_themes.map((themeId) => themeNameById[themeId] || prettifyKeyLabel(themeId));
              const riskSummary = candidate.risk_flags.length ? `리스크 ${formatInteger(candidate.risk_flags.length)}건` : "리스크 없음";
              const riskTitle = candidate.risk_flags.length ? candidate.risk_flags.map((flag) => labelReasonCode(flag)).join(", ") : "활성 리스크 없음";
              const blockerSummary = candidate.score_entry_blockers?.length ? `입력 보류 ${formatInteger(candidate.score_entry_blockers.length)}건` : "입력 조건 통과";
              const blockerTitle = candidate.score_entry_blockers?.length ? candidate.score_entry_blockers.map((reason) => labelReasonCode(reason)).join(", ") : "입력 차단 사유 없음";
              const evidenceSummary = `테마 ${candidateThemeLabels.length ? formatInteger(candidateThemeLabels.length) : "0"} / 공식 ${formatInteger(candidate.official_evidence_count)} / 관찰 ${formatInteger(candidate.watch_evidence_count)}`;
              const evidenceTitle = candidateThemeLabels.length ? candidateThemeLabels.join(", ") : "연결된 테마 없음";
              const issueHeatSummary = `열기 ${formatNumber(candidate.issue_heat_score ?? 0, 1)} / 최근 7일 ${formatInteger(candidate.recent_issue_count_7d ?? 0)} / 출처 ${formatInteger(candidate.independent_source_count_7d ?? 0)}`;
              const issueHeatTitle = `최근 30일 공식 ${formatInteger(candidate.official_issue_count_30d ?? 0)} / 최근 7일 독립 출처 ${formatInteger(candidate.independent_source_count_7d ?? 0)}`;
              const classificationSummary = `분류 신뢰도 ${formatNumber((candidate.classification_confidence ?? 0) * 100, 0)}%`;
              const classificationTitle = `${displayClassificationSourceLabel(candidate.classification?.source)} - ${
                candidate.classification?.is_classified === false ? "분류 미완료" : "분류 반영"
              }${
                candidate.classification?.raw_sector && candidate.classification.raw_sector !== candidate.sector
                  ? ` - 원본 섹터 ${candidate.classification.raw_sector}`
                  : ""
              }${
                candidate.theme_types.length ? ` - ${candidate.theme_types.map((type) => displayThemeTypeLabel(type)).join(", ")}` : ""
              }`;
              const dailyCacheBlocked =
                candidate.risk_flags.includes("daily_cache_missing") ||
                candidate.score_entry_blockers.includes("daily_cache_missing") ||
                candidate.score_block_reason === "daily_cache_missing";
              const mappingBlocked =
                candidate.score_state === "official_but_not_ready" ||
                candidate.score_block_reason === "taxonomy_review_required" ||
                candidate.classification?.is_classified === false;
              const nextActionHref = mappingBlocked
                ? buildCandidateMappingHref(candidate)
                : dailyCacheBlocked
                  ? buildCandidateUniverseAuditHref(candidate)
                  : "";
              const nextActionLabel = mappingBlocked
                ? "매핑 먼저"
                : dailyCacheBlocked
                  ? "유니버스 점검"
                  : candidate.score_state === "score_input_ready"
                    ? "점수 반영 검토"
                    : "관찰 유지";
              const nextActionDetail = mappingBlocked
                ? dailyCacheBlocked
                  ? "분류/연결 근거와 12개월 일봉 준비가 둘 다 더 필요합니다."
                  : "분류나 연결 근거가 더 필요합니다."
                : dailyCacheBlocked
                  ? "12개월 일봉 준비 후 다시 올릴 수 있습니다."
                  : candidate.score_state === "score_input_ready"
                    ? "근거는 준비됐고 검토 순서만 남았습니다."
                    : "지금은 근거 축적과 추적 관찰이 우선입니다.";
              return (
                <tr key={candidate.code}>
                  <td>
                    <strong>{candidate.name}</strong>
                    <span>{`Rank #${candidate.rank}`}</span>
                    <span>{`${candidate.code} - ${candidate.data_quality === "daily_cache" ? "일봉 캐시" : "스냅샷만"}`}</span>
                  </td>
                  <td>
                    <strong>{displayIndustryLabel(candidate.industry || candidate.sector)}</strong>
                    <span>{candidate.sub_industry || "세부 산업 확인 필요"}</span>
                    <span>{candidate.value_chain || "밸류체인 확인 필요"}</span>
                  </td>
                  <td>
                    <StatusBadge tone={scoreStateTone(candidate.score_state)}>{displayThemeStatusLabel(candidate.score_state)}</StatusBadge>
                    <StatusBadge tone={reviewBucketTone(candidate.review_bucket)}>{labelReasonCode(candidate.review_bucket)}</StatusBadge>
                    <span>{`흐름 구간 ${cyclePhaseLabel[candidate.cycle_phase || ""] || candidate.cycle_phase || "--"}`}</span>
                    <span>{`점수 입력 준비 ${formatInteger(candidate.theme_score_context.score_input_ready)} / 매핑 확인 ${formatInteger(candidate.theme_score_context.official_but_not_ready)} / 관찰 ${formatInteger(candidate.theme_score_context.watch_only)}`}</span>
                    {candidate.review_bucket_reason ? <span title={candidate.review_bucket_reason}>판단 메모 있음</span> : null}
                  </td>
                  <td>
                    {nextActionHref ? <Link to={nextActionHref}>{nextActionLabel}</Link> : <strong>{nextActionLabel}</strong>}
                    <span>{nextActionDetail}</span>
                  </td>
                  <td>
                    <strong>{formatNumber(candidate.longterm_score, 1)}</strong>
                    <ScoreBar value={candidate.longterm_score} tone={candidate.score_blocked ? "risk" : candidate.longterm_score >= 70 ? "good" : "default"} />
                    <span>{candidate.score_blocked ? "점수 입력 보류" : "리서치 전용 / 주문 분리"}</span>
                  </td>
                  <td>
                    <ScoreStack candidate={candidate} />
                    <span>{`종목 회복 ${formatNumber(candidate.stock_recovery_score ?? candidate.stock_trend_score, 0)} / 산업 전환 ${formatNumber(candidate.industry_turnaround_score ?? candidate.sector_rotation_score, 0)}`}</span>
                    <span>{`분류 ${formatNumber(candidate.classification_quality_score, 0)} / 추세 ${formatNumber(candidate.trend_consistency_score, 0)}`}</span>
                  </td>
                  <td>
                    {formatPct(candidate.return_3m_pct)} / {formatPct(candidate.return_6m_pct)} / {formatPct(candidate.return_12m_pct)}
                    {candidate.horizon_availability?.["12m"] === false ? <span>12개월 이력 부족</span> : null}
                  </td>
                  <td>
                    <strong>{`유동성·리스크 ${formatNumber(candidate.liquidity_risk_score, 0)}`}</strong>
                    <ScoreBar value={candidate.liquidity_risk_score} tone={candidate.liquidity_risk_score >= 70 ? "good" : candidate.liquidity_risk_score <= 40 ? "risk" : "default"} />
                    <span>{`낙폭 ${formatPct(candidate.max_drawdown_6m_pct)} / 변동성 ${formatPct(candidate.volatility_60d_pct)}`}</span>
                    <span title={riskTitle}>{riskSummary}</span>
                    <span title={blockerTitle}>{blockerSummary}</span>
                  </td>
                  <td>
                    <span className="longterm-note-clamp">{candidate.research_note || candidate.watch_reason || "공식 리서치 메모가 아직 없습니다."}</span>
                    <span title={evidenceTitle}>{evidenceSummary}</span>
                    <span title={issueHeatTitle}>{issueHeatSummary}</span>
                    <span title={candidate.classification_review_reason || "분류 검토 통과"}>{classificationSummary}</span>
                    <span title={classificationTitle}>
                      {candidate.classification?.is_classified === false ? "분류 미완료" : "분류 반영"}
                    </span>
                  </td>
                </tr>
              );
            })}
            {!visibleCandidates.length ? (
              <tr>
                <td colSpan={9}>현재 필터에 맞는 후보가 없습니다.</td>
              </tr>
            ) : null}
          </tbody>
        </table>
      </div>

      <div className="longterm-pagination" aria-label="장기 후보 페이지 이동">
        <span>{`${formatInteger(pageStart + (visibleCandidates.length ? 1 : 0))}-${formatInteger(pageStart + visibleCandidates.length)} / ${formatInteger(filteredCandidates.length)}`}</span>
        <div className="longterm-pagination-actions">
          <button className="soft-button" type="button" onClick={() => setPage(1)} disabled={safePage <= 1}>
            처음
          </button>
          <button className="soft-button" type="button" onClick={() => setPage((prev) => Math.max(1, prev - 1))} disabled={safePage <= 1}>
            이전
          </button>
          <span>{`페이지 ${formatInteger(safePage)} / ${formatInteger(totalCandidatePages)}`}</span>
          <button className="soft-button" type="button" onClick={() => setPage((prev) => Math.min(totalCandidatePages, prev + 1))} disabled={safePage >= totalCandidatePages}>
            다음
          </button>
          <button className="soft-button" type="button" onClick={() => setPage(totalCandidatePages)} disabled={safePage >= totalCandidatePages}>
            마지막
          </button>
        </div>
      </div>
    </section>
  );
}
