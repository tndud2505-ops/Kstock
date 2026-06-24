import { useEffect, useState } from "react";
import { normalizePublicLongTermBoard, normalizePublicLongTermTaxonomy } from "../adapters/publicReadModels";
import type { PublicLongTermBoard, PublicLongTermCandidate, PublicLongTermTaxonomy } from "../types/publicLongterm";
import { formatInteger, formatNumber } from "../utils/formatters";
import { formatPublicIndustryLabel } from "../utils/publicLabels";
import { EmptyState } from "./EmptyState";
import { buildTrendState, LongTermIndustryExplorer } from "./LongTermIndustryExplorer";
import { Panel } from "./Panel";
import { StatusBadge } from "./StatusBadge";

const DEFAULT_WEIGHTS = {
  stockRecovery: 45,
  industryTurnaround: 35,
  liquidityRisk: 20,
};

const INDUSTRY_STOCK_PAGE_SIZE = 6;
const MAX_INDUSTRY_STOCK_PAGES = 4;
const COMPARISON_HORIZONS = [
  { label: "12M", stockKey: "return_12m_pct", excessKey: "industry_excess_return_12m_pct", context: true },
  { label: "6M", stockKey: "return_6m_pct", excessKey: "industry_excess_return_6m_pct", context: true },
  { label: "3M", stockKey: "return_3m_pct", excessKey: "industry_excess_return_3m_pct", context: false },
  { label: "1M", stockKey: "return_1m_pct", excessKey: "industry_excess_return_1m_pct", context: false },
  { label: "5D", stockKey: "return_5d_pct", excessKey: "industry_excess_return_5d_pct", context: false },
] as const;

type ComparisonStockKey = (typeof COMPARISON_HORIZONS)[number]["stockKey"];
type ComparisonExcessKey = (typeof COMPARISON_HORIZONS)[number]["excessKey"];
type MarketReturns = Record<ComparisonStockKey, number | null>;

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

function formatSignedPercent(value: number | null | undefined) {
  const numeric = numberValue(value);
  if (numeric === null) return "--";
  return `${numeric > 0 ? "+" : ""}${formatNumber(numeric, 1)}%`;
}

function formatSignedPercentPoint(value: number | null | undefined) {
  const numeric = numberValue(value);
  if (numeric === null) return "--";
  return `${numeric > 0 ? "+" : ""}${formatNumber(numeric, 1)}%p`;
}

function buildMarketReturns(candidates: PublicLongTermCandidate[]): MarketReturns {
  return COMPARISON_HORIZONS.reduce((acc, horizon) => {
    acc[horizon.stockKey] = averageCandidateReturn(candidates, horizon.stockKey);
    return acc;
  }, {} as MarketReturns);
}

function averageCandidateReturn(candidates: PublicLongTermCandidate[], key: ComparisonStockKey) {
  const values = candidates.map((candidate) => numberValue(candidate[key])).filter((value): value is number => value !== null);
  if (!values.length) return null;
  return Number((values.reduce((sum, value) => sum + value, 0) / values.length).toFixed(1));
}

function countPositive(values: Array<number | null | undefined>) {
  return values.map(numberValue).filter((value): value is number => value !== null && value > 0).length;
}

function countNegative(values: Array<number | null | undefined>) {
  return values.map(numberValue).filter((value): value is number => value !== null && value < 0).length;
}

function buildIndustryPersistenceScore(row: NonNullable<PublicLongTermTaxonomy["industries"]>[number] | null | undefined) {
  const explicit = numberValue(row?.persistence_3m_score);
  if (explicit !== null) return explicit;
  const r3 = numberValue(row?.excess_return_3m_pct);
  const r6 = numberValue(row?.excess_return_6m_pct);
  const r12 = numberValue(row?.excess_return_12m_pct);
  let score = 0;
  if (r3 !== null && r3 > 0) score += 1;
  if (r6 !== null && r6 > 0) score += 1;
  if (r3 !== null && r12 !== null && r3 > r12) score += 1;
  return score;
}

function buildSelectedIndustryTrend(row: NonNullable<PublicLongTermTaxonomy["industries"]>[number] | null | undefined) {
  if (!row) return { label: "혼조 구간", tone: "mixed" as const };
  return buildTrendState({
    return5d: row.excess_return_5d_pct,
    return1m: row.excess_return_1m_pct,
    return3m: row.excess_return_3m_pct,
    return6m: row.excess_return_6m_pct,
    return12m: row.excess_return_12m_pct,
    persistenceScore: buildIndustryPersistenceScore(row),
    industryTurnaroundScore: row.industry_turnaround_score,
    leaderRatio: row.leader_ratio,
    leaderCount: row.leader_count,
  });
}

function trendPosition(candidate: PublicLongTermCandidate) {
  if (candidate.above_ma120 === true) return "120일선 위";
  if (candidate.above_ma120 === false) return "120일선 아래";
  return "장기선 확인";
}

function riskEvidence(candidate: PublicLongTermCandidate) {
  const volatility = numberValue(candidate.volatility_60d_pct);
  const drawdown = numberValue(candidate.max_drawdown_6m_pct);
  if (volatility === null && drawdown === null) return "데이터 부족";
  return `변동성 ${formatNumber(volatility, 1)} / 낙폭 ${formatSignedPercent(drawdown)}`;
}

function buildComparisonItems(candidate: PublicLongTermCandidate, marketReturns: MarketReturns) {
  const items = COMPARISON_HORIZONS.map((horizon) => {
    const stock = numberValue(candidate[horizon.stockKey]);
    const excess = numberValue(candidate[horizon.excessKey as ComparisonExcessKey]);
    const industry = stock === null || excess === null ? null : Number((stock - excess).toFixed(1));
    const market = marketReturns[horizon.stockKey] ?? null;
    return {
      ...horizon,
      stock,
      industry,
      market,
      excess,
    };
  });
  const domain = Math.max(
    8,
    ...items.flatMap((item) => [item.market, item.industry, item.stock]).map((value) => Math.abs(numberValue(value) ?? 0)),
  );
  return items.map((item) => ({
    ...item,
    marketWidth: Math.min(100, (Math.abs(numberValue(item.market) ?? 0) / domain) * 100),
    industryWidth: Math.min(100, (Math.abs(numberValue(item.industry) ?? 0) / domain) * 100),
    stockWidth: Math.min(100, (Math.abs(numberValue(item.stock) ?? 0) / domain) * 100),
  }));
}

function comparisonBarClass(value: number | null | undefined) {
  const numeric = numberValue(value);
  if (numeric === null) return "is-empty";
  if (numeric > 0) return "is-positive";
  if (numeric < 0) return "is-negative";
  return "is-flat";
}

function stockJudgment(candidate: PublicLongTermCandidate, trendLabel: string) {
  const recentPositive = countPositive([candidate.return_5d_pct, candidate.return_1m_pct]);
  const recentNegative = countNegative([candidate.return_5d_pct, candidate.return_1m_pct]);
  const industryRecentPositive = countPositive([
    candidate.industry_excess_return_5d_pct,
    candidate.industry_excess_return_1m_pct,
    candidate.industry_excess_return_3m_pct,
  ]);
  const industryRecentNegative = countNegative([candidate.industry_excess_return_5d_pct, candidate.industry_excess_return_1m_pct]);
  const drawdown = numberValue(candidate.max_drawdown_6m_pct);
  const volatility = numberValue(candidate.volatility_60d_pct);
  const stableRisk = (drawdown === null || drawdown > -45) && (volatility === null || volatility < 120);
  const aboveLongTrend = candidate.above_ma120 === true;
  const recentAbsoluteWeak = countNegative([candidate.return_3m_pct, candidate.return_1m_pct, candidate.return_5d_pct]) >= 2;

  if (trendLabel === "상승 추세") {
    if (recentNegative > 0 || industryRecentNegative > 0) return { label: "최근 약화", tone: "watch" as const };
    if (!stableRisk) return { label: "과열 주의", tone: "watch" as const };
    if (industryRecentPositive >= 2 && aboveLongTrend) return { label: "선도 유지", tone: "positive" as const };
    return { label: "유지 확인", tone: "mixed" as const };
  }

  if (trendLabel === "회복 진행") {
    if (recentPositive >= 2 && (aboveLongTrend || industryRecentPositive >= 2)) return { label: "회복 동참", tone: "positive" as const };
    if (recentPositive >= 1 || industryRecentPositive >= 1) return { label: "회복 확인", tone: "watch" as const };
    return { label: "아직 약함", tone: "weak" as const };
  }

  if (trendLabel === "전환 초입") {
    if (recentAbsoluteWeak && industryRecentPositive >= 2) return { label: "상대 방어", tone: "watch" as const };
    if (recentPositive >= 2 && industryRecentPositive >= 2) return { label: "초기 선행", tone: "positive" as const };
    if (recentPositive >= 1 || industryRecentPositive >= 1) return { label: "확인 필요", tone: "watch" as const };
    return { label: "회복 미약", tone: "weak" as const };
  }

  if (trendLabel === "과열 후 둔화") {
    if (recentNegative > 0 || industryRecentNegative > 0) return { label: "최근 약화", tone: "weak" as const };
    if (stableRisk && (industryRecentPositive >= 1 || aboveLongTrend)) return { label: "둔화 방어", tone: "positive" as const };
    return { label: "추격 주의", tone: "watch" as const };
  }

  if (trendLabel === "약세 지속") {
    if (recentPositive >= 1 && industryRecentPositive >= 1 && stableRisk) return { label: "회복 감시", tone: "watch" as const };
    if (recentNegative > 0 || industryRecentNegative > 0) return { label: "약세 지속", tone: "weak" as const };
    return { label: "제외 우선", tone: "weak" as const };
  }

  if (industryRecentPositive >= 2 && recentPositive >= 1) return { label: "상대 강함", tone: "positive" as const };
  if (recentNegative > 0 || industryRecentNegative > 0) return { label: "제외 우선", tone: "weak" as const };
  return { label: "혼조", tone: "mixed" as const };
}

function stockGuideText(trendLabel: string) {
  if (trendLabel === "상승 추세") return "선도 유지 · 최근 약화 제외 · 과열/변동성 확인";
  if (trendLabel === "회복 진행") return "회복 동참 · 1M/5D follow-through · 120일선 회복 확인";
  if (trendLabel === "전환 초입") return "초기 선행 · 산업 대비 5D/1M/3M 회복 · 120일선 접근";
  if (trendLabel === "과열 후 둔화") return "둔화 방어 · 최근 약화 제외 · 낙폭/변동성 확대 확인";
  if (trendLabel === "약세 지속") return "기본 제외 · 5D/1M 회복 감시 · 산업 대비 덜 빠진 종목만 관찰";
  return "산업 대비 명확히 강한 종목만 관찰";
}

function renderEvidenceCell(primary: string, secondary?: string, tertiary?: string) {
  return (
    <div className="longterm-evidence-cell">
      <strong>{primary}</strong>
      {secondary ? <small>{secondary}</small> : null}
      {tertiary ? <small>{tertiary}</small> : null}
    </div>
  );
}

function renderComparisonCell(candidate: PublicLongTermCandidate, marketReturns: MarketReturns) {
  const items = buildComparisonItems(candidate, marketReturns);
  return (
    <div className="longterm-comparison-cell" aria-label={`${candidate.name || candidate.code} 시장 산업 종목 수익률 비교`}>
      <div className="longterm-comparison-legend" aria-label="비교 기준">
        <span><i className="is-market" />시장 평균</span>
        <span><i className="is-industry" />산업 평균</span>
        <span><i className="is-stock" />종목 실제</span>
      </div>
      <div className="longterm-comparison-periods">
        {items.map((item) => (
          <div key={item.label} className={`longterm-comparison-period${item.context ? " is-context" : ""}`}>
            <strong>{item.label}</strong>
            <span className="longterm-comparison-bar-row">
              <em>시장</em>
              <i className="longterm-comparison-track">
                <b
                  className={`longterm-comparison-fill is-market ${comparisonBarClass(item.market)}`}
                  style={{ ["--comparison-width" as string]: `${item.marketWidth}%` }}
                />
              </i>
              <small>{formatSignedPercent(item.market)}</small>
            </span>
            <span className="longterm-comparison-bar-row">
              <em>산업</em>
              <i className="longterm-comparison-track">
                <b
                  className={`longterm-comparison-fill is-industry ${comparisonBarClass(item.industry)}`}
                  style={{ ["--comparison-width" as string]: `${item.industryWidth}%` }}
                />
              </i>
              <small>{formatSignedPercent(item.industry)}</small>
            </span>
            <span className="longterm-comparison-bar-row">
              <em>종목</em>
              <i className="longterm-comparison-track">
                <b
                  className={`longterm-comparison-fill is-stock ${comparisonBarClass(item.stock)}`}
                  style={{ ["--comparison-width" as string]: `${item.stockWidth}%` }}
                />
              </i>
              <small>{formatSignedPercent(item.stock)}</small>
            </span>
            <span className={`longterm-comparison-delta ${comparisonBarClass(item.excess)}`}>
              {`산업 대비 ${formatSignedPercentPoint(item.excess)}`}
            </span>
          </div>
        ))}
      </div>
    </div>
  );
}

function renderJudgmentCell(candidate: PublicLongTermCandidate, trendLabel: string) {
  const judgment = stockJudgment(candidate, trendLabel);
  return (
    <div className="longterm-decision-cell">
      <span className={`longterm-decision-badge is-${judgment.tone}`}>{judgment.label}</span>
      <small>{trendLabel} 기준</small>
    </div>
  );
}

function renderActionCell(candidate: PublicLongTermCandidate, candidateHrefBuilder?: (candidate: PublicLongTermCandidate) => string) {
  const href = candidateHrefBuilder?.(candidate);
  return href ? (
    <a className="longterm-row-action" href={href}>
      상세
    </a>
  ) : (
    "--"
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
  trendLabel: string,
  marketReturns: MarketReturns,
  candidateHrefBuilder?: (candidate: PublicLongTermCandidate) => string,
) {
  const href = candidateHrefBuilder?.(candidate);
  const judgment = stockJudgment(candidate, trendLabel);

  return (
    <article className="longterm-mobile-candidate-row" key={candidate.code}>
      <div className="longterm-mobile-candidate-main">
        {renderStockName(candidate, candidateHrefBuilder)}
        <span className={`longterm-decision-badge is-${judgment.tone}`}>{judgment.label}</span>
      </div>
      {renderComparisonCell(candidate, marketReturns)}
      <div className="longterm-mobile-risk-line">
        <span>{trendPosition(candidate)}</span>
        <small>{riskEvidence(candidate)}</small>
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
  trendLabel: string,
  marketReturns: MarketReturns,
  candidateHrefBuilder?: (candidate: PublicLongTermCandidate) => string,
) {
  return (
    <div className="table-shell longterm-ranking-shell">
      <table className="data-table longterm-ranking-table">
        <thead>
          <tr>
            <th>종목</th>
            <th>시장·산업·종목 비교</th>
            <th>위험</th>
            <th>판단</th>
            <th>보기</th>
          </tr>
        </thead>
        <tbody>
          {candidates.map((candidate) => (
            <tr key={candidate.code}>
              <td data-label="종목">{renderStockName(candidate, candidateHrefBuilder)}</td>
              <td data-label="시장·산업·종목 비교">{renderComparisonCell(candidate, marketReturns)}</td>
              <td data-label="위험">{renderEvidenceCell(trendPosition(candidate), riskEvidence(candidate))}</td>
              <td data-label="판단">{renderJudgmentCell(candidate, trendLabel)}</td>
              <td data-label="보기">{renderActionCell(candidate, candidateHrefBuilder)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <div className="longterm-mobile-candidate-list">
        {candidates.map((candidate) => renderMobileCandidateRow(candidate, trendLabel, marketReturns, candidateHrefBuilder))}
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
  const selectedIndustryRow = selectedIndustry
    ? (normalizedTaxonomy.industries || []).find((row) => normalizeIndustrySelectionKey(row.group_key || row.industry) === selectedIndustry)
    : null;
  const selectedIndustryTrend = buildSelectedIndustryTrend(selectedIndustryRow);
  const selectedIndustryPages = chunkItems(filteredCandidates, INDUSTRY_STOCK_PAGE_SIZE);
  const visibleSelectedIndustryCandidates = selectedIndustryPages[selectedIndustryPageIndex] || [];
  const marketReturns = buildMarketReturns(mainCandidates);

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
            <div className="longterm-filtered-list longterm-industry-stocks" id="longterm-industry-stocks">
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
                    <p className="longterm-stock-judge-guide">
                      <strong>{selectedIndustryTrend.label}</strong>
                      <span>{stockGuideText(selectedIndustryTrend.label)}</span>
                    </p>
                    {renderCandidateTable(visibleSelectedIndustryCandidates, selectedIndustryTrend.label, marketReturns, candidateHrefBuilder)}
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
