import { useEffect, useState } from "react";
import { normalizePublicLongTermBoard, normalizePublicLongTermTaxonomy } from "../adapters/publicReadModels";
import type { PublicLongTermBoard, PublicLongTermCandidate, PublicLongTermTaxonomy } from "../types/publicLongterm";
import { formatInteger, formatNumber } from "../utils/formatters";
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

const INDUSTRY_STOCK_PAGE_SIZE = 6;
const MAX_INDUSTRY_STOCK_PAGES = 4;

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

function normalizeIndustrySelectionKey(value: string | null | undefined) {
  const text = String(value || "").trim();
  if (!text) return "other";
  return text.replace(/[\s-]+/g, "_").toLowerCase();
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

function chunkItems<T>(items: T[], size: number, limitPages = MAX_INDUSTRY_STOCK_PAGES) {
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

function buildCandidateIndustryMeta(candidate: PublicLongTermCandidate) {
  const primary = formatPublicIndustryLabel(candidate.group_key || candidate.industry);
  const extras = Array.from(
    new Set(
      [candidate.industry, candidate.sub_industry, candidate.recommendation_group]
        .map((item) => String(item || "").trim())
        .filter(Boolean)
        .filter((item) => normalizeIndustrySelectionKey(item) !== normalizeIndustrySelectionKey(candidate.group_key || candidate.industry)),
    ),
  );
  return extras.length ? `${primary} · ${extras.slice(0, 2).join(" · ")}` : primary;
}

function axisDetail(candidate: PublicLongTermCandidate, axis: "stock" | "industry" | "liquidity") {
  if (axis === "stock") {
    if (candidate.above_ma120 === true) return "120일선 위";
    if (candidate.above_ma120 === false) return "120일선 아래";
    return "장기 추세 확인 필요";
  }

  if (axis === "industry") {
    return buildCandidateIndustryMeta(candidate);
  }

  const volatility = numberValue(candidate.volatility_60d_pct);
  const drawdown = numberValue(candidate.max_drawdown_6m_pct);
  if (volatility === null && drawdown === null) return "변동성 데이터 부족";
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
      <small>{`${candidate.code} · ${buildCandidateIndustryMeta(candidate)}`}</small>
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
  scannerSnapshotAt,
  candidateHrefBuilder,
  isLoading = false,
}: {
  board: Partial<PublicLongTermBoard> | null | undefined;
  taxonomy?: Partial<PublicLongTermTaxonomy> | null | undefined;
  scannerSnapshotAt?: string | null;
  candidateHrefBuilder?: (candidate: PublicLongTermCandidate) => string;
  isLoading?: boolean;
}) {
  const [selectedIndustryPageIndex, setSelectedIndustryPageIndex] = useState(0);
  const [selectedIndustry, setSelectedIndustry] = useState<string | null>(() => {
    if (typeof window === "undefined") return null;
    const value = new URLSearchParams(window.location.search).get("industry");
    return value ? value.trim() : null;
  });

  const normalizedBoard = normalizePublicLongTermBoard(board);
  const normalizedTaxonomy = normalizePublicLongTermTaxonomy(taxonomy);
  const hasCandidates = Boolean(normalizedBoard.candidates?.length);
  const appliedWeights = normalizeWeights(DEFAULT_WEIGHTS);
  const candidates = normalizedBoard.candidates || [];
  const mainCandidates = candidates
    .filter((candidate) => !isClassificationReviewCandidate(candidate))
    .sort((left, right) => compareMainCandidates(left, right, appliedWeights));
  const filteredCandidates = selectedIndustry
    ? mainCandidates
        .filter((candidate) => normalizeIndustrySelectionKey(candidate.group_key || candidate.industry) === selectedIndustry)
        .sort((left, right) => compareMainCandidates(left, right, appliedWeights))
    : [];
  const selectedIndustryPages = chunkItems(filteredCandidates, INDUSTRY_STOCK_PAGE_SIZE);
  const visibleSelectedIndustryCandidates = selectedIndustryPages[selectedIndustryPageIndex] || [];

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
    setSelectedIndustryPageIndex(0);
  }, [selectedIndustry]);

  useEffect(() => {
    setSelectedIndustryPageIndex((prev) => Math.min(prev, Math.max(selectedIndustryPages.length - 1, 0)));
  }, [selectedIndustryPages.length]);

  if (isLoading && !hasCandidates && !(normalizedTaxonomy.industries || []).length) {
    return <EmptyState title="불러오는 중" description="산업 흐름과 연결 종목을 준비하고 있습니다." />;
  }

  if (!hasCandidates && !(normalizedTaxonomy.industries || []).length) {
    return <EmptyState title="장기 후보 데이터가 아직 없습니다" description="데이터가 들어오면 산업군 선택과 연결 종목 비교를 이어서 볼 수 있습니다." />;
  }

  return (
    <section className="longterm-stock-workspace">
      <div className="longterm-workspace-shell">
        <div className="longterm-industry-helper">
          <LongTermIndustryExplorer
            board={normalizedBoard}
            taxonomy={normalizedTaxonomy}
            scannerSnapshotAt={scannerSnapshotAt}
            selectedIndustry={selectedIndustry}
            onSelectIndustry={setSelectedIndustry}
          />
          {selectedIndustry ? (
            <div className="longterm-filtered-list longterm-industry-stocks" id="longterm-selected-stocks">
              <Panel
                title={`${formatPublicIndustryLabel(selectedIndustry)} 종목`}
                actions={<StatusBadge tone="info">{`${formatInteger(filteredCandidates.length)}개 종목`}</StatusBadge>}
              >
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
          ) : null}
        </div>
      </div>
    </section>
  );
}
