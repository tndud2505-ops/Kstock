import { useEffect, useState } from "react";
import { normalizePublicLongTermBoard, normalizePublicLongTermTaxonomy } from "../adapters/publicReadModels";
import type { PublicLongTermBoard, PublicLongTermCandidate, PublicLongTermTaxonomy } from "../types/publicLongterm";
import { formatInteger, formatNumber } from "../utils/formatters";
import { LONG_TERM_STOCK_AXIS_GUIDE } from "../utils/longTermStockAxes";
import { formatPublicIndustryLabel } from "../utils/publicLabels";
import { EmptyState } from "./EmptyState";
import { LongTermIndustryExplorer } from "./LongTermIndustryExplorer";
import { Panel } from "./Panel";
import { ScoreBar } from "./ScoreBar";
import { StatusBadge } from "./StatusBadge";

const DEFAULT_WEIGHTS = {
  stockRecovery: 45,
  industryTurnaround: 35,
  liquidityRisk: 20,
};

const SHORTLIST_LIMIT = 6;
const LIST_PAGE_COUNT = 4;
const WORKSPACE_MODES = [
  { id: "industry", label: "산업군", summary: "흐름 구간" },
  { id: "stocks", label: "개별종목", summary: "선택 산업" },
] as const;
const STOCK_AXIS_GUIDE = LONG_TERM_STOCK_AXIS_GUIDE;

type WorkspaceModeId = (typeof WORKSPACE_MODES)[number]["id"];

const CLASSIFICATION_REVIEW_FLAGS = new Set([
  "low_classification_confidence",
  "industry_classification_missing",
  "sub_industry_missing",
  "manual_review_required",
  "classification_confidence_block",
  "manual_review_block",
]);

const DATA_BLOCK_FLAGS = new Set([
  "daily_cache_missing",
  "insufficient_12m_history",
  "data_readiness_block",
]);

function numberValue(value: number | null | undefined) {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function normalizeWeights(weights: typeof DEFAULT_WEIGHTS) {
  const total = weights.stockRecovery + weights.industryTurnaround + weights.liquidityRisk;
  if (!total) {
    return {
      stockRecovery: 0,
      industryTurnaround: 0,
      liquidityRisk: 0,
    };
  }

  return {
    stockRecovery: (weights.stockRecovery / total) * 100,
    industryTurnaround: (weights.industryTurnaround / total) * 100,
    liquidityRisk: (weights.liquidityRisk / total) * 100,
  };
}

function chunkItems<T>(items: T[], size: number, limitPages = LIST_PAGE_COUNT) {
  const pages: T[][] = [];
  for (let index = 0; index < items.length && pages.length < limitPages; index += size) {
    pages.push(items.slice(index, index + size));
  }
  return pages;
}

function candidateFlags(candidate: PublicLongTermCandidate) {
  return new Set(
    [...(candidate.risk_flags || []), ...(candidate.score_entry_blockers || []), candidate.score_state || ""]
      .map((item) => String(item || "").trim())
      .filter(Boolean),
  );
}

function isClassificationReviewCandidate(candidate: PublicLongTermCandidate) {
  const flags = candidateFlags(candidate);
  return [...CLASSIFICATION_REVIEW_FLAGS].some((flag) => flags.has(flag));
}

function isDataBlockedCandidate(candidate: PublicLongTermCandidate) {
  const flags = candidateFlags(candidate);
  return candidate.score_state === "data_check" || [...DATA_BLOCK_FLAGS].some((flag) => flags.has(flag));
}

function candidateCompositeScore(candidate: PublicLongTermCandidate, weights: ReturnType<typeof normalizeWeights>) {
  const stockRecovery = numberValue(candidate.stock_recovery_score) ?? 0;
  const industryTurnaround = numberValue(candidate.industry_turnaround_score) ?? 0;
  const liquidityRisk = numberValue(candidate.liquidity_risk_score) ?? 0;
  return (stockRecovery * weights.stockRecovery + industryTurnaround * weights.industryTurnaround + liquidityRisk * weights.liquidityRisk) / 100;
}

function compareMainCandidates(left: PublicLongTermCandidate, right: PublicLongTermCandidate, weights: ReturnType<typeof normalizeWeights>) {
  const blockedDelta = Number(isDataBlockedCandidate(left)) - Number(isDataBlockedCandidate(right));
  if (blockedDelta !== 0) return blockedDelta;

  const scoreDelta = candidateCompositeScore(right, weights) - candidateCompositeScore(left, weights);
  if (scoreDelta !== 0) return scoreDelta;

  const recoveryDelta = (right.stock_recovery_score ?? Number.NEGATIVE_INFINITY) - (left.stock_recovery_score ?? Number.NEGATIVE_INFINITY);
  if (recoveryDelta !== 0) return recoveryDelta;

  const industryDelta = (right.industry_turnaround_score ?? Number.NEGATIVE_INFINITY) - (left.industry_turnaround_score ?? Number.NEGATIVE_INFINITY);
  if (industryDelta !== 0) return industryDelta;

  return String(left.code || "").localeCompare(String(right.code || ""));
}

function axisDetail(candidate: PublicLongTermCandidate, axis: "stock" | "industry" | "liquidity") {
  if (axis === "stock") {
    if (candidate.above_ma120 === true) return "120일선 위";
    if (candidate.above_ma120 === false) return "120일선 아래";
    return "장기선 확인 필요";
  }

  if (axis === "industry") {
    return formatPublicIndustryLabel(candidate.industry);
  }

  const volatility = numberValue(candidate.volatility_60d_pct);
  const drawdown = numberValue(candidate.max_drawdown_6m_pct);
  if (volatility === null && drawdown === null) return "유동성 데이터 부족";
  return `변동성 ${formatNumber(volatility, 1)} / 낙폭 ${formatNumber(drawdown, 1)}`;
}

function renderAxisCell(label: string, value: number | null | undefined, detail: string) {
  return (
    <div className="longterm-axis-cell">
      <div className="longterm-axis-top">
        <strong>{formatNumber(value, 1)}</strong>
        <span>{label}</span>
      </div>
      <ScoreBar value={value} />
      <small>{detail}</small>
    </div>
  );
}

function renderStockName(candidate: PublicLongTermCandidate, candidateHrefBuilder?: (candidate: PublicLongTermCandidate) => string) {
  const title = (
    <span className="longterm-stock-meta">
      <strong>{candidate.name || candidate.code}</strong>
      <small>{`${candidate.code} · ${formatPublicIndustryLabel(candidate.industry)}`}</small>
    </span>
  );

  const href = candidateHrefBuilder?.(candidate);
  return href ? <a href={href}>{title}</a> : title;
}

function renderMobileCandidateRow(
  candidate: PublicLongTermCandidate,
  weights: ReturnType<typeof normalizeWeights>,
  candidateHrefBuilder?: (candidate: PublicLongTermCandidate) => string,
) {
  const href = candidateHrefBuilder?.(candidate);
  const compositeScore = candidateCompositeScore(candidate, weights);

  return (
    <article className="longterm-mobile-candidate-row" key={candidate.code}>
      <div className="longterm-mobile-candidate-main">
        {renderStockName(candidate, candidateHrefBuilder)}
        <strong>{formatNumber(compositeScore, 1)}</strong>
      </div>
      <div className="longterm-mobile-candidate-metrics">
        <div>
          <span>종목 회복</span>
          <strong>{formatNumber(candidate.stock_recovery_score, 1)}</strong>
          <small>{axisDetail(candidate, "stock")}</small>
        </div>
        <div>
          <span>산업 전환</span>
          <strong>{formatNumber(candidate.industry_turnaround_score, 1)}</strong>
          <small>{axisDetail(candidate, "industry")}</small>
        </div>
        <div>
          <span>유동성·리스크</span>
          <strong>{formatNumber(candidate.liquidity_risk_score, 1)}</strong>
          <small>{axisDetail(candidate, "liquidity")}</small>
        </div>
      </div>
      {href ? (
        <a className="longterm-mobile-candidate-action" href={href}>
          상세
        </a>
      ) : null}
    </article>
  );
}

function renderCandidateTable(
  candidates: PublicLongTermCandidate[],
  weights: ReturnType<typeof normalizeWeights>,
  candidateHrefBuilder?: (candidate: PublicLongTermCandidate) => string,
) {
  return (
    <div className="table-shell longterm-ranking-shell">
      <table className="data-table longterm-ranking-table">
        <thead>
          <tr>
            <th>종목</th>
            <th>사용자 점수</th>
            <th>종목 회복</th>
            <th>산업 전환</th>
            <th>유동성·리스크</th>
          </tr>
        </thead>
        <tbody>
          {candidates.map((candidate) => (
            <tr key={candidate.code}>
              <td data-label="종목">{renderStockName(candidate, candidateHrefBuilder)}</td>
              <td data-label="사용자 점수">
                {renderAxisCell("합성", candidateCompositeScore(candidate, weights), "가중치 합성 점수")}
              </td>
              <td data-label="종목 회복">
                {renderAxisCell("회복", candidate.stock_recovery_score, axisDetail(candidate, "stock"))}
              </td>
              <td data-label="산업 전환">
                {renderAxisCell("전환", candidate.industry_turnaround_score, axisDetail(candidate, "industry"))}
              </td>
              <td data-label="유동성·리스크">
                {renderAxisCell("리스크", candidate.liquidity_risk_score, axisDetail(candidate, "liquidity"))}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <div className="longterm-mobile-candidate-list">
        {candidates.map((candidate) => renderMobileCandidateRow(candidate, weights, candidateHrefBuilder))}
      </div>
    </div>
  );
}

function renderListPageButtons({
  pages,
  activeIndex,
  onSelect,
  label,
}: {
  pages: unknown[][];
  activeIndex: number;
  onSelect: (index: number) => void;
  label: string;
}) {
  if (pages.length <= 1) return null;
  return (
    <div className="segmented-control segmented-control-tight longterm-list-pages" role="navigation" aria-label={label}>
      {pages.map((_, index) => (
        <button
          key={`${label}-${index + 1}`}
          type="button"
          aria-current={activeIndex === index ? "page" : undefined}
          className={activeIndex === index ? "is-active" : ""}
          onClick={() => onSelect(index)}
        >
          {index + 1}
        </button>
      ))}
    </div>
  );
}

export function LongTermStockWorkspace({
  board,
  taxonomy,
  candidateHrefBuilder,
  isLoading = false,
}: {
  board: Partial<PublicLongTermBoard> | null | undefined;
  taxonomy?: Partial<PublicLongTermTaxonomy> | null | undefined;
  candidateHrefBuilder?: (candidate: PublicLongTermCandidate) => string;
  isLoading?: boolean;
}) {
  const [weights, setWeights] = useState(DEFAULT_WEIGHTS);
  const [showWeightControls, setShowWeightControls] = useState(false);
  const [selectedWorkspaceMode, setSelectedWorkspaceMode] = useState<WorkspaceModeId>("industry");
  const [shortlistPageIndex, setShortlistPageIndex] = useState(0);
  const [selectedIndustryPageIndex, setSelectedIndustryPageIndex] = useState(0);
  const [selectedIndustry, setSelectedIndustry] = useState<string | null>(() => {
    if (typeof window === "undefined") return null;
    const value = new URLSearchParams(window.location.search).get("industry");
    return value ? value.trim() : null;
  });

  const normalizedBoard = normalizePublicLongTermBoard(board);
  const normalizedTaxonomy = normalizePublicLongTermTaxonomy(taxonomy);
  const hasCandidates = Boolean(normalizedBoard.candidates?.length);
  const appliedWeights = normalizeWeights(weights);
  const candidates = normalizedBoard.candidates || [];
  const mainCandidates = candidates
    .filter((candidate) => !isClassificationReviewCandidate(candidate))
    .sort((left, right) => compareMainCandidates(left, right, appliedWeights));
  const stockModeIndustry = selectedIndustry || (mainCandidates[0] ? formatPublicIndustryLabel(mainCandidates[0].industry) : null);
  const filteredCandidates = stockModeIndustry
    ? mainCandidates
        .filter(
          (candidate) =>
            formatPublicIndustryLabel(candidate.industry) === stockModeIndustry ||
            formatPublicIndustryLabel(candidate.sub_industry) === stockModeIndustry,
        )
        .sort((left, right) => compareMainCandidates(left, right, appliedWeights))
    : [];
  const shortlistPages = chunkItems(mainCandidates, SHORTLIST_LIMIT);
  const selectedIndustryPages = chunkItems(filteredCandidates, SHORTLIST_LIMIT);
  const shortlistCandidates = shortlistPages[shortlistPageIndex] || [];
  const visibleSelectedIndustryCandidates = selectedIndustryPages[selectedIndustryPageIndex] || [];
  const selectedIndustryPanel = (
    <div className="longterm-filtered-list longterm-industry-stocks" id="longterm-selected-stocks">
      <Panel
        title={`${stockModeIndustry || "선택 산업"} 종목`}
        subtitle={
          selectedWorkspaceMode === "industry"
            ? "산업군 표에서 고른 업종의 개별종목을 아래에서 이어서 확인합니다."
            : "산업군 흐름을 먼저 고른 뒤 같은 업종 안에서 개별종목을 비교합니다."
        }
        actions={<StatusBadge tone="info">{`${formatInteger(filteredCandidates.length)}개 종목`}</StatusBadge>}
      >
        <div className="longterm-stock-linkage-guide" aria-label="산업군과 개별종목 연결 기준">
          {STOCK_AXIS_GUIDE.map((item) => (
            <div key={item.id}>
              <strong>{item.label}</strong>
              <span>{item.summary}</span>
            </div>
          ))}
        </div>
        {filteredCandidates.length ? (
          <>
            <div className="longterm-list-header">
              {renderListPageButtons({
                pages: selectedIndustryPages,
                activeIndex: selectedIndustryPageIndex,
                onSelect: setSelectedIndustryPageIndex,
                label: "선택 산업 종목 묶음",
              })}
              {selectedIndustryPages.length ? <small>{`${selectedIndustryPageIndex + 1} / ${selectedIndustryPages.length} 묶음`}</small> : null}
            </div>
            {renderCandidateTable(visibleSelectedIndustryCandidates, appliedWeights, candidateHrefBuilder)}
          </>
        ) : (
          <EmptyState title="선택 산업 종목 없음" />
        )}
      </Panel>
    </div>
  );

  useEffect(() => {
    if (typeof window === "undefined") return;
    const url = new URL(window.location.href);
    if (selectedIndustry) {
      url.searchParams.set("industry", selectedIndustry);
    } else {
      url.searchParams.delete("industry");
    }
    window.history.replaceState({}, "", `${url.pathname}${url.search}${url.hash}`);
  }, [selectedIndustry]);

  useEffect(() => {
    setShortlistPageIndex((prev) => Math.min(prev, Math.max(shortlistPages.length - 1, 0)));
  }, [shortlistPages.length]);

  useEffect(() => {
    setSelectedIndustryPageIndex(0);
  }, [selectedIndustry]);

  useEffect(() => {
    setSelectedIndustryPageIndex((prev) => Math.min(prev, Math.max(selectedIndustryPages.length - 1, 0)));
  }, [selectedIndustryPages.length]);

  if (isLoading && !hasCandidates && !(normalizedTaxonomy.industries || []).length) {
    return <EmptyState title="불러오는 중" description="shortlist와 산업군 추세를 준비하고 있습니다." />;
  }

  if (!hasCandidates && !(normalizedTaxonomy.industries || []).length) {
    return (
      <EmptyState
        title="장기 후보 데이터가 아직 없습니다"
        description="데이터가 들어오면 종목 shortlist와 산업군 흐름을 같은 화면에서 함께 볼 수 있습니다."
      />
    );
  }

  return (
    <section className="longterm-stock-workspace">
      <div className="longterm-main-ranking">
        <Panel
          title="종목 shortlist"
          subtitle="상위 후보만 짧게 보고, 산업군은 아래 추세 구간에서 바로 이어서 확인합니다."
          actions={<StatusBadge tone="info">{`상위 ${formatInteger(Math.min(mainCandidates.length, SHORTLIST_LIMIT * LIST_PAGE_COUNT))} / ${formatInteger(mainCandidates.length)}개`}</StatusBadge>}
        >
          <div className="longterm-list-header">
            <div className="longterm-list-page-group">
              {renderListPageButtons({
                pages: shortlistPages,
                activeIndex: shortlistPageIndex,
                onSelect: setShortlistPageIndex,
                label: "shortlist 묶음",
              })}
              {shortlistPages.length ? <small>{`${shortlistPageIndex + 1} / ${shortlistPages.length} 묶음`}</small> : null}
            </div>
            <div className="longterm-list-tools">
              <small>{`가중치 ${Math.round(appliedWeights.stockRecovery)}/${Math.round(appliedWeights.industryTurnaround)}/${Math.round(appliedWeights.liquidityRisk)}`}</small>
              <button
                type="button"
                className="longterm-weight-toggle"
                aria-expanded={showWeightControls}
                onClick={() => setShowWeightControls((prev) => !prev)}
              >
                {showWeightControls ? "가중치 닫기" : "가중치 조정"}
              </button>
            </div>
          </div>
          {showWeightControls ? (
            <div className="longterm-weight-inline">
              <div className="longterm-weight-summary">
                <span>현재 화면에서만 적용됩니다. 새로고침하면 45/35/20으로 돌아갑니다.</span>
              </div>
              <div className="scanner-slider-group">
                <label className="scanner-slider-row">
                  <div>
                    <strong>종목 회복</strong>
                    <span>{`${Math.round(appliedWeights.stockRecovery)}%`}</span>
                  </div>
                  <input
                    type="range"
                    min="0"
                    max="100"
                    step="1"
                    value={weights.stockRecovery}
                    onChange={(event) => setWeights((prev) => ({ ...prev, stockRecovery: Number(event.target.value || 0) }))}
                  />
                </label>
                <label className="scanner-slider-row">
                  <div>
                    <strong>산업 전환</strong>
                    <span>{`${Math.round(appliedWeights.industryTurnaround)}%`}</span>
                  </div>
                  <input
                    type="range"
                    min="0"
                    max="100"
                    step="1"
                    value={weights.industryTurnaround}
                    onChange={(event) => setWeights((prev) => ({ ...prev, industryTurnaround: Number(event.target.value || 0) }))}
                  />
                </label>
                <label className="scanner-slider-row">
                  <div>
                    <strong>유동성·리스크</strong>
                    <span>{`${Math.round(appliedWeights.liquidityRisk)}%`}</span>
                  </div>
                  <input
                    type="range"
                    min="0"
                    max="100"
                    step="1"
                    value={weights.liquidityRisk}
                    onChange={(event) => setWeights((prev) => ({ ...prev, liquidityRisk: Number(event.target.value || 0) }))}
                  />
                </label>
              </div>
            </div>
          ) : null}
          {shortlistCandidates.length ? (
            renderCandidateTable(shortlistCandidates, appliedWeights, candidateHrefBuilder)
          ) : (
            <EmptyState title="보여줄 종목이 없습니다" description="분류가 불확실한 후보는 기본 shortlist에서 제외했습니다." />
          )}
        </Panel>
      </div>

      <div className="longterm-workspace-shell">
        <nav className="longterm-mode-rail" aria-label="장기 화면 모드">
          {WORKSPACE_MODES.map((mode) => (
            <button
              key={mode.id}
              type="button"
              className={selectedWorkspaceMode === mode.id ? "is-active" : ""}
              aria-pressed={selectedWorkspaceMode === mode.id}
              onClick={() => setSelectedWorkspaceMode(mode.id)}
            >
              <strong>{mode.label}</strong>
              <span>{mode.summary}</span>
            </button>
          ))}
        </nav>

        {selectedWorkspaceMode === "industry" ? (
          <div className="longterm-industry-helper">
            <LongTermIndustryExplorer
              board={normalizedBoard}
              taxonomy={normalizedTaxonomy}
              selectedIndustry={selectedIndustry}
              onSelectIndustry={setSelectedIndustry}
            />
            {selectedIndustry ? selectedIndustryPanel : null}
          </div>
        ) : (
          selectedIndustryPanel
        )}
      </div>

    </section>
  );
}

