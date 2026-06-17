import { useDeferredValue, useMemo, useRef, useState } from "react";
import type { CSSProperties } from "react";
import { normalizePublicLongTermBoard, normalizePublicLongTermTaxonomy } from "../adapters/publicReadModels";
import type { PublicLongTermBoard, PublicLongTermCandidate, PublicLongTermTaxonomy } from "../types/publicLongterm";
import type { PublicSignalRow } from "../types/publicSignals";
import { formatInteger, formatNumber } from "../utils/formatters";
import { formatPublicIndustryLabel, formatPublicStatusLabel, formatPublicThemeLabel } from "../utils/publicLabels";
import { Panel } from "./Panel";
import { StatusBadge } from "./StatusBadge";

type IndustrySample = {
  candidate: PublicLongTermCandidate;
  detailGroup: string;
  return3m: number | null;
  industry_excess_return_3m_pct: number | null;
  industry_excess_return_6m_pct: number | null;
  industry_excess_return_12m_pct: number | null;
  industry_persistence_3m_score: number | null;
  industry_persistence_3m_label: string;
  industry_relative_rank: number | null;
  industry_relative_percentile: number | null;
};

type IndustryFlowRow = {
  industry: string;
  count: number;
  avgReturn3m: number | null;
  avgReturn6m: number | null;
  avgReturn12m: number | null;
  excess_return_3m_pct: number | null;
  excess_return_6m_pct: number | null;
  excess_return_12m_pct: number | null;
  persistence_3m_score: number | null;
  persistence_3m_label: string;
  positive3mPct: number | null;
  leaderCount: number;
  leaderRatio: number | null;
  quality: string;
  flow: string;
  detailGroups: string[];
  samples: IndustrySample[];
};

function numberValue(value: number | null | undefined) {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function average(values: Array<number | null | undefined>) {
  const cleaned = values.map(numberValue).filter((value): value is number => value !== null);
  if (!cleaned.length) return null;
  return cleaned.reduce((sum, value) => sum + value, 0) / cleaned.length;
}

function roundValue(value: number | null | undefined, digits = 2) {
  const numeric = numberValue(value);
  if (numeric === null) return null;
  return Number(numeric.toFixed(digits));
}

function formatPercent(value: number | null | undefined) {
  const numeric = numberValue(value);
  return numeric === null ? "-" : `${formatNumber(numeric, 1)}%`;
}

function formatSignedPercent(value: number | null | undefined) {
  const numeric = numberValue(value);
  if (numeric === null) return "-";
  const sign = numeric > 0 ? "+" : "";
  return `${sign}${formatNumber(numeric, 1)}%`;
}

function formatPersistenceLabel(score: number | null | undefined) {
  const numeric = numberValue(score);
  if (numeric === null) return "-";
  if (numeric >= 3) return "좋음";
  if (numeric === 2) return "보통";
  if (numeric === 1) return "확인";
  return "약함";
}

function formatDetailGroup(value: string | null | undefined) {
  const text = String(value || "").trim();
  if (!text || text.toLowerCase() === "other") return "세부 분류 확인";
  return formatPublicThemeLabel(text);
}

function buildPersistenceProfile(return3m: number | null | undefined, return6m: number | null | undefined, return12m: number | null | undefined) {
  const r3 = numberValue(return3m);
  const r6 = numberValue(return6m);
  const r12 = numberValue(return12m);
  if (r3 === null && r6 === null && r12 === null) return { score: null, label: "데이터 부족" };

  let score = 0;
  if (r3 !== null && r3 > 0) score += 1;
  if (r6 !== null && r6 > 0) score += 1;
  if (r3 !== null && r12 !== null && r3 > r12) score += 1;

  if (score >= 3) return { score: 3, label: "좋음" };
  if (score === 2) return { score: 2, label: "보통" };
  if (score === 1) return { score: 1, label: "확인" };
  return { score: 0, label: "약함" };
}

function qualityLabel(row: { count: number; dailyReadyCount: number; dataCount: number; otherGroupCount: number }) {
  if (row.count <= 0) return "데이터 부족";
  const readyRatio = row.dailyReadyCount / row.count;
  const checkRatio = (row.dataCount + row.otherGroupCount) / row.count;
  if (checkRatio >= 0.35) return "확인 필요";
  if (readyRatio >= 0.7) return "양호";
  if (readyRatio >= 0.4) return "보통";
  return "낮음";
}

function buildFlowLabel(row: {
  excess_return_3m_pct: number | null;
  excess_return_6m_pct: number | null;
  excess_return_12m_pct: number | null;
}) {
  const e3 = row.excess_return_3m_pct ?? 0;
  const e6 = row.excess_return_6m_pct ?? 0;
  const e12 = row.excess_return_12m_pct ?? 0;

  if (e3 > 0 && e6 > 0 && e12 > 0) return "강함";
  if (e3 > 0 && (e6 <= 0 || e12 <= 0)) return "반등";
  if (e3 <= 0 && (e6 > 0 || e12 > 0)) return "둔화";
  return "약함";
}

function candidateSearchText(candidate: PublicLongTermCandidate, detailGroup?: string | null) {
  return [
    candidate.code,
    candidate.name,
    formatPublicIndustryLabel(candidate.industry),
    formatPublicThemeLabel(candidate.sub_industry),
    formatDetailGroup(detailGroup || candidate.recommendation_group),
    candidate.review_bucket || "",
    formatPublicStatusLabel(candidate.review_bucket),
  ]
    .join(" ")
    .toLowerCase();
}

function rankLabel(rank: number | null | undefined) {
  const numeric = numberValue(rank);
  return numeric === null ? "-" : `${formatInteger(numeric)}위`;
}

function percentileLabel(percentile: number | null | undefined) {
  const numeric = numberValue(percentile);
  return numeric === null ? "-" : `상위 ${formatNumber(numeric, 1)}%`;
}

function compareSamples(left: IndustrySample, right: IndustrySample) {
  const rankDelta = (left.industry_relative_rank ?? Number.POSITIVE_INFINITY) - (right.industry_relative_rank ?? Number.POSITIVE_INFINITY);
  if (rankDelta !== 0) return rankDelta;
  const persistenceDelta = (right.industry_persistence_3m_score ?? Number.NEGATIVE_INFINITY) - (left.industry_persistence_3m_score ?? Number.NEGATIVE_INFINITY);
  if (persistenceDelta !== 0) return persistenceDelta;
  return (right.industry_excess_return_3m_pct ?? Number.NEGATIVE_INFINITY) - (left.industry_excess_return_3m_pct ?? Number.NEGATIVE_INFINITY);
}

function compareRows(left: IndustryFlowRow, right: IndustryFlowRow) {
  const leftCombined =
    (left.excess_return_3m_pct ?? Number.NEGATIVE_INFINITY) * 1 +
    (left.excess_return_6m_pct ?? 0) * 0.7 +
    (left.excess_return_12m_pct ?? 0) * 0.45;
  const rightCombined =
    (right.excess_return_3m_pct ?? Number.NEGATIVE_INFINITY) * 1 +
    (right.excess_return_6m_pct ?? 0) * 0.7 +
    (right.excess_return_12m_pct ?? 0) * 0.45;
  if (rightCombined !== leftCombined) return rightCombined - leftCombined;
  const persistenceDelta = (right.persistence_3m_score ?? Number.NEGATIVE_INFINITY) - (left.persistence_3m_score ?? Number.NEGATIVE_INFINITY);
  if (persistenceDelta !== 0) return persistenceDelta;
  const leaderDelta = (right.leaderRatio ?? Number.NEGATIVE_INFINITY) - (left.leaderRatio ?? Number.NEGATIVE_INFINITY);
  if (leaderDelta !== 0) return leaderDelta;
  return right.count - left.count;
}

function buildIndustryRows(
  board: PublicLongTermBoard,
  taxonomy: PublicLongTermTaxonomy,
  detailGroupByCode: Map<string, string>,
  query: string,
) {
  const normalizedCandidates = board.candidates || [];
  const taxonomyByIndustry = new Map(
    (taxonomy.industries || []).map((industry) => [formatPublicIndustryLabel(industry.industry), industry] as const),
  );
  const universeAvgReturn3m = average(normalizedCandidates.map((candidate) => candidate.return_3m_pct));
  const universeAvgReturn6m = average(normalizedCandidates.map((candidate) => candidate.return_6m_pct));
  const universeAvgReturn12m = average(normalizedCandidates.map((candidate) => candidate.return_12m_pct));

  const industryMap = new Map<
    string,
    {
      industry: string;
      count: number;
      returns3m: Array<number | null | undefined>;
      returns6m: Array<number | null | undefined>;
      returns12m: Array<number | null | undefined>;
      positive3mCount: number;
      return3mCount: number;
      dataCount: number;
      dailyReadyCount: number;
      otherGroupCount: number;
      detailGroups: string[];
      samples: IndustrySample[];
    }
  >();

  normalizedCandidates.forEach((candidate) => {
    const industry = formatPublicIndustryLabel(candidate.industry);
    const detailGroup = candidate.recommendation_group || detailGroupByCode.get(candidate.code) || "";
    const detailGroupLabel = formatDetailGroup(detailGroup);
    const return3m = numberValue(candidate.return_3m_pct);
    const return6m = numberValue(candidate.return_6m_pct);
    const return12m = numberValue(candidate.return_12m_pct);
    const current =
      industryMap.get(industry) ||
      {
        industry,
        count: 0,
        returns3m: [],
        returns6m: [],
        returns12m: [],
        positive3mCount: 0,
        return3mCount: 0,
        dataCount: 0,
        dailyReadyCount: 0,
        otherGroupCount: 0,
        detailGroups: [],
        samples: [],
      };

    current.count += 1;
    current.returns3m.push(return3m);
    current.returns6m.push(return6m);
    current.returns12m.push(return12m);
    if (return3m !== null) {
      current.return3mCount += 1;
      if (return3m > 0) current.positive3mCount += 1;
    }
    if (candidate.review_bucket === "data_check") current.dataCount += 1;
    if (candidate.data_quality === "daily_cache") current.dailyReadyCount += 1;
    if (!detailGroup || detailGroup.toLowerCase() === "other") current.otherGroupCount += 1;
    if (detailGroupLabel !== "세부 분류 확인" && !current.detailGroups.includes(detailGroupLabel)) current.detailGroups.push(detailGroupLabel);
    current.samples.push({
      candidate,
      detailGroup: detailGroupLabel,
      return3m,
      industry_excess_return_3m_pct: numberValue(candidate.industry_excess_return_3m_pct),
      industry_excess_return_6m_pct: numberValue(candidate.industry_excess_return_6m_pct),
      industry_excess_return_12m_pct: numberValue(candidate.industry_excess_return_12m_pct),
      industry_persistence_3m_score: numberValue(candidate.industry_persistence_3m_score),
      industry_persistence_3m_label: candidate.industry_persistence_3m_label || "데이터 부족",
      industry_relative_rank: numberValue(candidate.industry_relative_rank),
      industry_relative_percentile: numberValue(candidate.industry_relative_percentile),
    });
    industryMap.set(industry, current);
  });

  (taxonomy.industries || []).forEach((industry) => {
    const publicIndustry = formatPublicIndustryLabel(industry.industry);
    if (industryMap.has(publicIndustry)) return;
    industryMap.set(publicIndustry, {
      industry: publicIndustry,
      count: industry.candidate_count,
      returns3m: [],
      returns6m: [],
      returns12m: [],
      positive3mCount: 0,
      return3mCount: 0,
      dataCount: 0,
      dailyReadyCount: 0,
      otherGroupCount: 0,
      detailGroups: (industry.sub_industries || []).map(formatPublicThemeLabel),
      samples: [],
    });
  });

  return Array.from(industryMap.values())
    .map((row): IndustryFlowRow => {
      const avgReturn3m = average(row.returns3m);
      const avgReturn6m = average(row.returns6m);
      const avgReturn12m = average(row.returns12m);
      const taxonomyRow = taxonomyByIndustry.get(row.industry);
      const fallbackPersistence = buildPersistenceProfile(avgReturn3m, avgReturn6m, avgReturn12m);
      const persistence_3m_score = numberValue(taxonomyRow?.persistence_3m_score) ?? fallbackPersistence.score;
      const persistence_3m_label = taxonomyRow?.persistence_3m_label || fallbackPersistence.label;
      const excess_return_3m_pct =
        numberValue(taxonomyRow?.excess_return_3m_pct) ?? roundValue(avgReturn3m === null || universeAvgReturn3m === null ? null : avgReturn3m - universeAvgReturn3m);
      const excess_return_6m_pct =
        numberValue(taxonomyRow?.excess_return_6m_pct) ?? roundValue(avgReturn6m === null || universeAvgReturn6m === null ? null : avgReturn6m - universeAvgReturn6m);
      const excess_return_12m_pct =
        numberValue(taxonomyRow?.excess_return_12m_pct) ?? roundValue(avgReturn12m === null || universeAvgReturn12m === null ? null : avgReturn12m - universeAvgReturn12m);
      const positive3mPct = row.return3mCount ? (row.positive3mCount / row.return3mCount) * 100 : null;
      const samples = row.samples
        .map((sample) => {
          const fallbackExcess3 = roundValue(sample.return3m === null || avgReturn3m === null ? null : sample.return3m - avgReturn3m);
          const fallbackExcess6 = roundValue(
            numberValue(sample.candidate.return_6m_pct) === null || avgReturn6m === null ? null : (sample.candidate.return_6m_pct ?? 0) - avgReturn6m,
          );
          const fallbackExcess12 = roundValue(
            numberValue(sample.candidate.return_12m_pct) === null || avgReturn12m === null ? null : (sample.candidate.return_12m_pct ?? 0) - avgReturn12m,
          );
          const fallbackPersistenceSample = buildPersistenceProfile(
            sample.candidate.return_3m_pct,
            sample.candidate.return_6m_pct,
            sample.candidate.return_12m_pct,
          );
          return {
            ...sample,
            industry_excess_return_3m_pct: sample.industry_excess_return_3m_pct ?? fallbackExcess3,
            industry_excess_return_6m_pct: sample.industry_excess_return_6m_pct ?? fallbackExcess6,
            industry_excess_return_12m_pct: sample.industry_excess_return_12m_pct ?? fallbackExcess12,
            industry_persistence_3m_score: sample.industry_persistence_3m_score ?? fallbackPersistenceSample.score,
            industry_persistence_3m_label: sample.industry_persistence_3m_label || fallbackPersistenceSample.label,
          };
        })
        .sort(compareSamples)
        .map((sample, index) => ({
          ...sample,
          industry_relative_rank: sample.industry_relative_rank ?? index + 1,
          industry_relative_percentile:
            sample.industry_relative_percentile ?? roundValue(((index + 1) / Math.max(row.samples.length, 1)) * 100, 1),
        }))
        .slice(0, 8);

      const computedLeaderCount = samples.filter(
        (sample) => (sample.industry_persistence_3m_score ?? 0) >= 2 && (sample.industry_excess_return_3m_pct ?? Number.NEGATIVE_INFINITY) > 0,
      ).length;
      const leaderCount = Math.max(
        numberValue(taxonomyRow?.leader_count) ?? 0,
        computedLeaderCount,
      );
      const leaderRatio =
        numberValue(taxonomyRow?.leader_ratio) ?? roundValue(row.count ? (leaderCount / row.count) * 100 : null, 1);

      return {
        industry: row.industry,
        count: row.count,
        avgReturn3m,
        avgReturn6m,
        avgReturn12m,
        excess_return_3m_pct,
        excess_return_6m_pct,
        excess_return_12m_pct,
        persistence_3m_score,
        persistence_3m_label,
        positive3mPct,
        leaderCount,
        leaderRatio,
        quality: qualityLabel(row),
        flow: buildFlowLabel({
          excess_return_3m_pct,
          excess_return_6m_pct,
          excess_return_12m_pct,
        }),
        detailGroups: Array.from(new Set(row.detailGroups)).slice(0, 5),
        samples,
      };
    })
    .filter((row) => {
      if (!query) return true;
      const haystack = [
        row.industry,
        row.flow,
        row.persistence_3m_label,
        ...row.detailGroups,
        ...row.samples.flatMap((sample) => [sample.candidate.code, sample.candidate.name, sample.detailGroup]),
      ]
        .join(" ")
        .toLowerCase();
      return haystack.includes(query);
    })
    .sort(compareRows);
}

export function LongTermIndustryExplorer({
  board,
  taxonomy,
  scannerRows = [],
  candidateHrefBuilder,
}: {
  board: Partial<PublicLongTermBoard> | null | undefined;
  taxonomy?: Partial<PublicLongTermTaxonomy> | null | undefined;
  scannerRows?: PublicSignalRow[];
  candidateHrefBuilder?: (candidate: PublicLongTermCandidate) => string;
}) {
  const [query, setQuery] = useState("");
  const [selectedIndustry, setSelectedIndustry] = useState<string | null>(null);
  const [leftPanelPct, setLeftPanelPct] = useState(64);
  const [isResizingPanels, setIsResizingPanels] = useState(false);
  const flowGridRef = useRef<HTMLElement | null>(null);
  const deferredQuery = useDeferredValue(query.trim().toLowerCase());
  const normalizedBoard = normalizePublicLongTermBoard(board);
  const normalizedTaxonomy = normalizePublicLongTermTaxonomy(taxonomy);
  const detailGroupByCode = useMemo(() => {
    const groups = new Map<string, string>();
    scannerRows.forEach((row) => {
      if (row.code && row.group_key) groups.set(row.code, row.group_key);
    });
    return groups;
  }, [scannerRows]);
  const rows = useMemo(
    () => buildIndustryRows(normalizedBoard, normalizedTaxonomy, detailGroupByCode, deferredQuery),
    [deferredQuery, detailGroupByCode, normalizedBoard, normalizedTaxonomy],
  );
  const selectedRow = rows.find((row) => row.industry === selectedIndustry) || rows[0] || null;
  const resizePanels = (clientX: number) => {
    const container = flowGridRef.current;
    if (!container) return;
    const rect = container.getBoundingClientRect();
    if (!rect.width) return;
    const nextPct = ((clientX - rect.left) / rect.width) * 100;
    setLeftPanelPct(Math.min(76, Math.max(50, nextPct)));
  };
  const flowGridStyle = {
    "--industry-left-pane": `${leftPanelPct}fr`,
    "--industry-right-pane": `${100 - leftPanelPct}fr`,
  } as CSSProperties;

  return (
    <section className="shared-industry-explorer">
      <Panel
        title="산업군"
        actions={<StatusBadge tone="info">{`자료 기준 ${formatPublicStatusLabel(normalizedBoard.freshness_status || "snapshot_only")}`}</StatusBadge>}
      >
        <div className="industry-toolbar">
          <label className="industry-search-inline">
            <input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="산업군 또는 종목 검색" aria-label="산업군 흐름 검색" />
          </label>
        </div>
      </Panel>

      <section
        ref={flowGridRef}
        className={`industry-flow-grid${isResizingPanels ? " is-resizing" : ""}`}
        style={flowGridStyle}
      >
        <Panel
          title="산업군 추세"
          actions={<StatusBadge tone="info">{`${formatInteger(rows.length)}개`}</StatusBadge>}
        >
            <div className="industry-chart">
            <div className="industry-chart-scroll">
              <div className="industry-chart-head">
                <span>산업군</span>
                <span>3M</span>
                <span>6M</span>
                <span>12M</span>
                <span>최근</span>
                <span>선두</span>
              </div>
              {rows.length ? (
                rows.map((row) => {
                  const active = row.industry === selectedRow?.industry;
                  return (
                    <button key={row.industry} type="button" className={`industry-chart-row${active ? " is-active" : ""}`} onClick={() => setSelectedIndustry(row.industry)}>
                      <span className="industry-chart-name">
                        <strong>{row.industry}</strong>
                      </span>
                      <span className="industry-chart-value">{formatSignedPercent(row.excess_return_3m_pct)}</span>
                      <span className="industry-chart-value">{formatSignedPercent(row.excess_return_6m_pct)}</span>
                      <span className="industry-chart-value">{formatSignedPercent(row.excess_return_12m_pct)}</span>
                      <span className="industry-chart-value">{formatPersistenceLabel(row.persistence_3m_score)}</span>
                      <span className="industry-chart-value">{formatPercent(row.leaderRatio)}</span>
                    </button>
                  );
                })
              ) : (
                <div className="industry-empty">산업군 데이터가 아직 없습니다. 저장본이 연결되면 전체 대비 강도와 상대순위를 바로 비교할 수 있습니다.</div>
              )}
            </div>
          </div>
        </Panel>

        <button
          type="button"
          className="industry-resize-handle"
          aria-label="산업군 표와 선택 업종 너비 조절"
          aria-orientation="vertical"
          onPointerDown={(event) => {
            event.currentTarget.setPointerCapture(event.pointerId);
            setIsResizingPanels(true);
            resizePanels(event.clientX);
          }}
          onPointerMove={(event) => {
            if (!isResizingPanels) return;
            resizePanels(event.clientX);
          }}
          onPointerUp={(event) => {
            if (event.currentTarget.hasPointerCapture(event.pointerId)) {
              event.currentTarget.releasePointerCapture(event.pointerId);
            }
            setIsResizingPanels(false);
          }}
          onPointerCancel={() => setIsResizingPanels(false)}
        />

        <Panel title="선택 업종">
          {selectedRow ? (
            <div className="industry-detail-panel">
              <div className="industry-detail-title">
                  <div className="industry-detail-title-copy">
                    <strong>{selectedRow.industry}</strong>
                  </div>
                  <span>{`${formatInteger(selectedRow.count)}개 종목`}</span>
                </div>
              <dl className="industry-detail-list">
                <div>
                  <dt>3M</dt>
                  <dd>{formatSignedPercent(selectedRow.excess_return_3m_pct)}</dd>
                </div>
                <div>
                  <dt>6M</dt>
                  <dd>{formatSignedPercent(selectedRow.excess_return_6m_pct)}</dd>
                </div>
                <div>
                  <dt>12M</dt>
                  <dd>{formatSignedPercent(selectedRow.excess_return_12m_pct)}</dd>
                </div>
                <div>
                  <dt>최근</dt>
                  <dd>{formatPersistenceLabel(selectedRow.persistence_3m_score)}</dd>
                </div>
                <div>
                  <dt>선두</dt>
                  <dd>{formatPercent(selectedRow.leaderRatio)}</dd>
                </div>
              </dl>
            </div>
          ) : (
            <div className="industry-empty">표시할 산업군이 없습니다.</div>
          )}
        </Panel>
      </section>

      <Panel
        title="상대강도 종목"
        actions={<StatusBadge tone="info">{selectedRow ? `${formatInteger(selectedRow.samples.length)}개 종목` : "선택 대기"}</StatusBadge>}
      >
        <div className="table-shell industry-stock-shell">
          {selectedRow ? (
            <div className="industry-stock-list industry-stock-list-detailed">
              <div className="industry-stock-list-head">
                <span>종목</span>
                <span>업종 대비</span>
                <span>최근</span>
                <span>현재 순위</span>
              </div>
              {selectedRow.samples.length ? (
                selectedRow.samples.map((sample) => {
                  const href = candidateHrefBuilder?.(sample.candidate);
                  const content = (
                    <>
                      <span className="industry-stock-primary">
                        <strong>{sample.candidate.name || sample.candidate.code}</strong>
                        <small>{`${sample.candidate.code} · ${sample.detailGroup} · ${formatPublicStatusLabel(sample.candidate.review_bucket || "watch_only")}`}</small>
                      </span>
                      <span className="industry-stock-excess">
                        <b>{`3M ${formatSignedPercent(sample.industry_excess_return_3m_pct)}`}</b>
                        <small>{`6M ${formatSignedPercent(sample.industry_excess_return_6m_pct)} · 12M ${formatSignedPercent(sample.industry_excess_return_12m_pct)}`}</small>
                      </span>
                      <span className="industry-stock-persistence">
                        <strong>{formatPersistenceLabel(sample.industry_persistence_3m_score)}</strong>
                      </span>
                      <span className="industry-stock-rank">
                        <b>{rankLabel(sample.industry_relative_rank)}</b>
                        <small>{percentileLabel(sample.industry_relative_percentile)}</small>
                      </span>
                    </>
                  );
                  return href ? (
                    <a key={`${selectedRow.industry}-${sample.candidate.code}`} href={href}>
                      {content}
                    </a>
                  ) : (
                    <div key={`${selectedRow.industry}-${sample.candidate.code}`} className="industry-stock-static-row">
                      {content}
                    </div>
                  );
                })
              ) : (
                <div className="industry-stock-list-empty">표시할 종목이 없습니다.</div>
              )}
            </div>
          ) : (
            <div className="industry-empty">선택된 산업군이 없습니다.</div>
          )}
        </div>
      </Panel>
    </section>
  );
}
