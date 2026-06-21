import { useState } from "react";
import { normalizePublicLongTermBoard, normalizePublicLongTermTaxonomy } from "../adapters/publicReadModels";
import type { PublicLongTermBoard, PublicLongTermCandidate, PublicLongTermTaxonomy } from "../types/publicLongterm";
import type { PublicSignalRow } from "../types/publicSignals";
import { formatInteger, formatNumber } from "../utils/formatters";
import { LONG_TERM_INDUSTRY_STATE_ORDER, LONG_TERM_INDUSTRY_STATE_PROFILES, type LongTermIndustryStateLabel } from "../utils/longTermIndustryStates";
import { formatPublicIndustryLabel } from "../utils/publicLabels";
import { Panel } from "./Panel";
import { StatusBadge } from "./StatusBadge";

type IndustryHelperRow = {
  industry: string;
  candidateCount: number;
  industryTurnaroundScore: number | null;
  excessReturn3m: number | null;
  excessReturn6m: number | null;
  excessReturn12m: number | null;
  persistenceScore: number | null;
  persistenceLabel: string;
  leaderRatio: number | null;
  leaderCount: number | null;
  trendLabel: string;
  trendTone: "positive" | "watch" | "mixed" | "weak";
  samples: PublicLongTermCandidate[];
};

const EMPTY_PERSISTENCE = "데이터 부족";
const INDUSTRY_TREND_FILTER_ORDER = LONG_TERM_INDUSTRY_STATE_ORDER;
const industryStateProfiles = LONG_TERM_INDUSTRY_STATE_PROFILES;
type IndustryTrendLabel = LongTermIndustryStateLabel;

function numberValue(value: number | null | undefined) {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function roundValue(value: number | null | undefined, digits = 1) {
  const numeric = numberValue(value);
  if (numeric === null) return null;
  return Number(numeric.toFixed(digits));
}

function average(values: Array<number | null | undefined>) {
  const numbers = values.map(numberValue).filter((value): value is number => value !== null);
  if (!numbers.length) return null;
  return numbers.reduce((sum, value) => sum + value, 0) / numbers.length;
}

function buildPersistenceProfile(return3m: number | null | undefined, return6m: number | null | undefined, return12m: number | null | undefined) {
  const r3 = numberValue(return3m);
  const r6 = numberValue(return6m);
  const r12 = numberValue(return12m);
  if (r3 === null && r6 === null && r12 === null) {
    return { score: null, label: EMPTY_PERSISTENCE };
  }

  let score = 0;
  if (r3 !== null && r3 > 0) score += 1;
  if (r6 !== null && r6 > 0) score += 1;
  if (r3 !== null && r12 !== null && r3 > r12) score += 1;

  if (score >= 3) return { score: 3, label: "강함" };
  if (score === 2) return { score: 2, label: "유지" };
  if (score === 1) return { score: 1, label: "확인" };
  return { score: 0, label: "약함" };
}

function formatPercent(value: number | null | undefined) {
  const numeric = numberValue(value);
  return numeric === null ? "--" : `${formatNumber(numeric, 1)}%`;
}

function clampPercent(value: number | null | undefined) {
  const numeric = numberValue(value);
  if (numeric === null) return null;
  return Math.max(0, Math.min(100, numeric));
}

function buildVisualConfirmations(profile: (typeof industryStateProfiles)[IndustryTrendLabel], row?: IndustryHelperRow | null) {
  const persistenceScore = numberValue(row?.persistenceScore) ?? profile.exampleConfirmations.persistenceScore;
  const turnaroundScore = numberValue(row?.industryTurnaroundScore) ?? profile.exampleConfirmations.turnaroundScore;
  const leaderRatio = numberValue(row?.leaderRatio) ?? profile.exampleConfirmations.leaderRatio;
  const leaderCount = numberValue(row?.leaderCount) ?? profile.exampleConfirmations.leaderCount;

  return [
    {
      label: "최근 지속성",
      value: `${formatNumber(persistenceScore, 0)}/3`,
      fill: clampPercent((persistenceScore / 3) * 100) ?? 0,
    },
    {
      label: "산업 전환",
      value: formatNumber(turnaroundScore, 1),
      fill: clampPercent(turnaroundScore) ?? 0,
    },
    {
      label: "선두 비율",
      value: formatPercent(leaderRatio),
      fill: clampPercent(leaderRatio) ?? 0,
    },
    {
      label: "선두 종목 수",
      value: formatInteger(leaderCount),
      fill: clampPercent((leaderCount / 50) * 100) ?? 0,
    },
  ];
}

function compareRows(left: IndustryHelperRow, right: IndustryHelperRow) {
  const turnaroundDelta = (right.industryTurnaroundScore ?? Number.NEGATIVE_INFINITY) - (left.industryTurnaroundScore ?? Number.NEGATIVE_INFINITY);
  if (turnaroundDelta !== 0) return turnaroundDelta;
  const persistenceDelta = (right.persistenceScore ?? Number.NEGATIVE_INFINITY) - (left.persistenceScore ?? Number.NEGATIVE_INFINITY);
  if (persistenceDelta !== 0) return persistenceDelta;
  const leaderDelta = (right.leaderRatio ?? Number.NEGATIVE_INFINITY) - (left.leaderRatio ?? Number.NEGATIVE_INFINITY);
  if (leaderDelta !== 0) return leaderDelta;
  return right.candidateCount - left.candidateCount;
}

function buildTrendState({
  return3m,
  return6m,
  return12m,
  persistenceScore,
  industryTurnaroundScore,
  leaderRatio,
  leaderCount,
}: {
  return3m: number | null | undefined;
  return6m: number | null | undefined;
  return12m: number | null | undefined;
  persistenceScore: number | null | undefined;
  industryTurnaroundScore?: number | null | undefined;
  leaderRatio?: number | null | undefined;
  leaderCount?: number | null | undefined;
}) {
  const r3 = numberValue(return3m);
  const r6 = numberValue(return6m);
  const r12 = numberValue(return12m);
  const persistence = numberValue(persistenceScore);
  const turnaround = numberValue(industryTurnaroundScore);
  const leaders = numberValue(leaderCount);
  const breadth = numberValue(leaderRatio);
  const hasLeaderConfirmation = (leaders ?? 0) >= 3 || (breadth ?? 0) >= 20;
  const hasTurnaroundConfirmation = (turnaround ?? 0) >= 40;
  const hasRecoveryConfirmation = (persistence ?? 0) >= 1 || hasLeaderConfirmation;

  if (r3 === null && r6 === null && r12 === null) {
    return { label: "판정 보류", tone: "mixed" as const };
  }
  if ((r3 ?? -1) > 0 && (r6 ?? -1) > 0 && (r12 ?? -1) > 0 && (persistence ?? 0) >= 2 && hasLeaderConfirmation) {
    return { label: "상승 추세", tone: "positive" as const };
  }
  if ((r3 ?? -1) > 0 && (((r6 ?? 0) <= 0) || ((r12 ?? 0) <= 0)) && (hasTurnaroundConfirmation || hasLeaderConfirmation)) {
    return { label: "전환 초입", tone: "watch" as const };
  }
  if ((r3 ?? 0) < 0 && (r6 ?? -1) > 0 && (r12 ?? -1) > 0) {
    return { label: "과열 후 둔화", tone: "mixed" as const };
  }
  if ((r3 ?? 1) < 0 && (r6 ?? 1) < 0 && (r12 ?? 1) < 0) {
    return { label: "약세 지속", tone: "weak" as const };
  }
  if ((r3 ?? -1) > 0 && (r6 ?? -1) > 0 && hasRecoveryConfirmation) {
    return { label: "회복 진행", tone: "positive" as const };
  }
  return { label: "혼조 구간", tone: "mixed" as const };
}

function trendProfile(value: string): (typeof industryStateProfiles)[IndustryTrendLabel] {
  return industryStateProfiles[value as IndustryTrendLabel] || industryStateProfiles["혼조 구간"];
}

function IndustryStatePattern({ kind }: { kind: (typeof industryStateProfiles)[IndustryTrendLabel]["visualKind"] }) {
  if (kind === "turnaround") {
    return (
      <g className="industry-state-pattern industry-state-pattern-turnaround" aria-hidden="true">
        <path d="M34 70 H248" />
        <path d="M112 90 C128 78 142 68 162 58" />
      </g>
    );
  }
  if (kind === "recovery") {
    return (
      <g className="industry-state-pattern industry-state-pattern-recovery" aria-hidden="true">
        <circle cx="74" cy="84" r="3" />
        <circle cx="116" cy="72" r="4" />
        <circle cx="162" cy="60" r="5" />
        <circle cx="210" cy="48" r="6" />
      </g>
    );
  }
  if (kind === "mixed") {
    return (
      <g className="industry-state-pattern industry-state-pattern-mixed" aria-hidden="true">
        <path d="M48 48 L236 92" />
        <path d="M48 92 L236 48" />
      </g>
    );
  }
  if (kind === "cooling") {
    return (
      <g className="industry-state-pattern industry-state-pattern-cooling" aria-hidden="true">
        <path d="M96 34 C132 20 190 26 228 58" />
        <circle cx="142" cy="27" r="5" />
      </g>
    );
  }
  if (kind === "weak") {
    return (
      <g className="industry-state-pattern industry-state-pattern-weak" aria-hidden="true">
        <rect x="38" y="70" width="206" height="28" rx="8" />
        <path d="M58 52 L226 94" />
      </g>
    );
  }
  return (
    <g className="industry-state-pattern industry-state-pattern-uptrend" aria-hidden="true">
      <path d="M54 84 L226 36" />
      <path d="M214 34 L228 36 L220 48" />
    </g>
  );
}
function IndustryStateVisual({ label, row }: { label: string; row?: IndustryHelperRow | null }) {
  const profile = trendProfile(label);
  const confirmationMetrics = buildVisualConfirmations(profile, row);
  const horizonValues = [
    row?.excessReturn3m ?? profile.exampleReturns[0],
    row?.excessReturn6m ?? profile.exampleReturns[1],
    row?.excessReturn12m ?? profile.exampleReturns[2],
  ];
  const horizonPoints = horizonValues.map((value, index) => ({
    label: ["3M", "6M", "12M"][index],
    value,
    x: 54 + index * 86,
    y: Math.max(24, Math.min(96, 70 - value * 3)),
  }));
  const linePath = horizonPoints.map((point, index) => `${index === 0 ? "M" : "L"}${point.x} ${point.y}`).join(" ");

  return (
    <div className={`industry-state-visual ${profile.className}`} aria-label={`${profile.title} 흐름 그림`}>
      <svg viewBox="0 0 280 132" role="img" aria-label={`${profile.title} 3M 6M 12M 흐름 그림`}>
        <line className="industry-state-axis" x1="28" y1="70" x2="252" y2="70" />
        <path className="industry-state-guide-line" d="M54 100 L54 24 M140 100 L140 24 M226 100 L226 24" />
        <IndustryStatePattern kind={profile.visualKind} />
        <path className="industry-state-main-line" d={linePath} />
        {horizonPoints.map((point) => (
          <g key={point.label}>
            <circle cx={point.x} cy={point.y} r="7" />
            <text x={point.x} y="116" textAnchor="middle">{point.label}</text>
            <text x={point.x} y={point.y - 12} textAnchor="middle">{formatPercent(point.value)}</text>
          </g>
        ))}
      </svg>
      <div className="industry-state-caption">
        <strong>{profile.title}</strong>
        <span>{profile.summary}</span>
      </div>
      <div className="industry-logic-meter-grid" aria-label={`${profile.title} 확인 지표`}>
        {confirmationMetrics.map((metric) => (
          <div key={metric.label} className="industry-logic-meter">
            <span>{metric.label}</span>
            <b>{metric.value}</b>
            <i style={{ ["--logic-fill" as string]: `${metric.fill}%` }} />
          </div>
        ))}
      </div>
    </div>
  );
}

function buildIndustryRows(board: PublicLongTermBoard, taxonomy: PublicLongTermTaxonomy) {
  const taxonomyByIndustry = new Map(
    (taxonomy.industries || []).map((item) => [formatPublicIndustryLabel(item.industry), item] as const),
  );
  const rowsByIndustry = new Map<string, IndustryHelperRow>();

  (board.candidates || []).forEach((candidate) => {
    const industry = formatPublicIndustryLabel(candidate.industry);
    const current =
      rowsByIndustry.get(industry) || {
        industry,
        candidateCount: 0,
        industryTurnaroundScore: null,
        excessReturn3m: null,
        excessReturn6m: null,
        excessReturn12m: null,
        persistenceScore: null,
        persistenceLabel: EMPTY_PERSISTENCE,
        leaderRatio: null,
        leaderCount: null,
        trendLabel: "데이터 보류",
        trendTone: "mixed",
        samples: [],
      };
    current.candidateCount += 1;
    current.samples.push(candidate);
    rowsByIndustry.set(industry, current);
  });

  for (const [industry, row] of rowsByIndustry) {
    const taxonomyRow = taxonomyByIndustry.get(industry);
    const persistence = buildPersistenceProfile(
      average(row.samples.map((candidate) => candidate.return_3m_pct)),
      average(row.samples.map((candidate) => candidate.return_6m_pct)),
      average(row.samples.map((candidate) => candidate.return_12m_pct)),
    );
    const computedLeaderCount = row.samples.filter((candidate) => (candidate.stock_recovery_score ?? 0) >= 60).length;
    row.industryTurnaroundScore = roundValue(average(row.samples.map((candidate) => candidate.industry_turnaround_score)));
    row.excessReturn3m = roundValue(numberValue(taxonomyRow?.excess_return_3m_pct) ?? average(row.samples.map((candidate) => candidate.industry_excess_return_3m_pct)));
    row.excessReturn6m = roundValue(numberValue(taxonomyRow?.excess_return_6m_pct) ?? average(row.samples.map((candidate) => candidate.industry_excess_return_6m_pct)));
    row.excessReturn12m = roundValue(numberValue(taxonomyRow?.excess_return_12m_pct) ?? average(row.samples.map((candidate) => candidate.industry_excess_return_12m_pct)));
    row.persistenceScore = numberValue(taxonomyRow?.persistence_3m_score) ?? persistence.score;
    row.persistenceLabel = taxonomyRow?.persistence_3m_label || persistence.label;
    row.leaderCount = numberValue(taxonomyRow?.leader_count) ?? computedLeaderCount;
    row.leaderRatio = numberValue(taxonomyRow?.leader_ratio) ?? roundValue(row.candidateCount ? (computedLeaderCount / row.candidateCount) * 100 : null);
    const trend = buildTrendState({
      return3m: row.excessReturn3m,
      return6m: row.excessReturn6m,
      return12m: row.excessReturn12m,
      persistenceScore: row.persistenceScore,
      industryTurnaroundScore: row.industryTurnaroundScore,
      leaderRatio: row.leaderRatio,
      leaderCount: row.leaderCount,
    });
    row.trendLabel = trend.label;
    row.trendTone = trend.tone;
  }

  for (const taxonomyRow of taxonomy.industries || []) {
    const industry = formatPublicIndustryLabel(taxonomyRow.industry);
    if (rowsByIndustry.has(industry)) continue;
    const persistence = buildPersistenceProfile(
      taxonomyRow.excess_return_3m_pct,
      taxonomyRow.excess_return_6m_pct,
      taxonomyRow.excess_return_12m_pct,
    );
    const persistenceScore = numberValue(taxonomyRow.persistence_3m_score) ?? persistence.score;
    const trend = buildTrendState({
      return3m: taxonomyRow.excess_return_3m_pct,
      return6m: taxonomyRow.excess_return_6m_pct,
      return12m: taxonomyRow.excess_return_12m_pct,
      persistenceScore,
      industryTurnaroundScore: taxonomyRow.industry_turnaround_score,
      leaderRatio: taxonomyRow.leader_ratio,
      leaderCount: taxonomyRow.leader_count,
    });
    rowsByIndustry.set(industry, {
      industry,
      candidateCount: Number(taxonomyRow.candidate_count ?? 0),
      industryTurnaroundScore: numberValue(taxonomyRow.industry_turnaround_score),
      excessReturn3m: numberValue(taxonomyRow.excess_return_3m_pct),
      excessReturn6m: numberValue(taxonomyRow.excess_return_6m_pct),
      excessReturn12m: numberValue(taxonomyRow.excess_return_12m_pct),
      persistenceScore,
      persistenceLabel: taxonomyRow.persistence_3m_label || persistence.label,
      leaderRatio: numberValue(taxonomyRow.leader_ratio),
      leaderCount: numberValue(taxonomyRow.leader_count),
      trendLabel: trend.label,
      trendTone: trend.tone,
      samples: [],
    });
  }

  return [...rowsByIndustry.values()].sort(compareRows);
}

export function LongTermIndustryExplorer({
  board,
  taxonomy,
  scannerRows: _scannerRows = [],
  candidateHrefBuilder: _candidateHrefBuilder,
  selectedIndustry,
  onSelectIndustry,
}: {
  board: Partial<PublicLongTermBoard> | null | undefined;
  taxonomy?: Partial<PublicLongTermTaxonomy> | null | undefined;
  scannerRows?: PublicSignalRow[];
  candidateHrefBuilder?: (candidate: PublicLongTermCandidate) => string;
  selectedIndustry?: string | null;
  onSelectIndustry?: (industry: string | null) => void;
}) {
  const [trendFilter, setTrendFilter] = useState<IndustryTrendLabel | null>(null);
  const normalizedBoard = normalizePublicLongTermBoard(board);
  const normalizedTaxonomy = normalizePublicLongTermTaxonomy(taxonomy);
  const allRows = buildIndustryRows(normalizedBoard, normalizedTaxonomy);
  const availableTrendFilters = INDUSTRY_TREND_FILTER_ORDER;
  const trendCounts = new Map(availableTrendFilters.map((label) => [label, 0]));
  allRows.forEach((row) => {
    if (!availableTrendFilters.includes(row.trendLabel as IndustryTrendLabel)) return;
    trendCounts.set(row.trendLabel as IndustryTrendLabel, (trendCounts.get(row.trendLabel as IndustryTrendLabel) || 0) + 1);
  });
  const firstPopulatedTrendFilter = availableTrendFilters.find((label) => (trendCounts.get(label) || 0) > 0) || "상승 추세";
  const requestedTrendFilter = trendFilter && availableTrendFilters.includes(trendFilter) ? trendFilter : firstPopulatedTrendFilter;
  const activeTrendFilter =
    trendFilter && availableTrendFilters.includes(trendFilter)
      ? requestedTrendFilter
      : firstPopulatedTrendFilter;
  const rows = allRows.filter((row) => row.trendLabel === activeTrendFilter);
  const activeIndustry = selectedIndustry && rows.some((row) => row.industry === selectedIndustry) ? selectedIndustry : rows[0]?.industry || null;
  const selectedRow = rows.find((row) => row.industry === activeIndustry) || null;
  const activeProfile = trendProfile(activeTrendFilter);

  return (
    <section className="shared-industry-explorer">
      <Panel
        title="산업군 추세"
        subtitle="3M·6M·12M 초과수익에 최근 지속성, 산업 전환, 선두 비율·종목 수를 같이 확인합니다."
        actions={<StatusBadge tone="info">{`${formatInteger(rows.length)}개 산업`}</StatusBadge>}
      >
        <div className="industry-trend-tabs" role="tablist" aria-label="산업군 흐름 필터">
          {availableTrendFilters.map((label) => (
            <button
              key={label}
              type="button"
              role="tab"
              aria-selected={activeTrendFilter === label}
              className={activeTrendFilter === label ? "is-active" : ""}
              onClick={() => setTrendFilter(label)}
            >
              {label}
            </button>
          ))}
        </div>
        <div className="industry-helper-grid">
          <div className="industry-helper-list">
            {rows.length ? (
              rows.map((row) => {
                const isActive = row.industry === activeIndustry;
                const isSelected = selectedIndustry === row.industry;
                const rowStateClass = isSelected ? " is-active" : isActive ? " is-preview" : "";
                return (
                  <button
                    key={row.industry}
                    type="button"
                    className={`industry-helper-row${rowStateClass}`}
                    onClick={() => onSelectIndustry?.(isSelected ? null : row.industry)}
                  >
                    <span className="industry-helper-row-main">
                      <span className="industry-helper-copy">
                        <strong>{row.industry}</strong>
                        <small>{`${formatInteger(row.candidateCount)}개 종목`}</small>
                      </span>
                      <span className="industry-turnaround-summary">
                        <b>{formatNumber(row.industryTurnaroundScore, 1)}</b>
                        <small>산업 전환</small>
                      </span>
                      <span className={`industry-helper-trend is-${row.trendTone}`}>
                        <strong>{row.trendLabel}</strong>
                        <small>흐름 구간</small>
                      </span>
                    </span>
                      <span className="industry-helper-row-meta">
                        <span className="industry-mini-horizons">
                        <small>{`3M ${formatPercent(row.excessReturn3m)}`}</small>
                        <small>{`6M ${formatPercent(row.excessReturn6m)}`}</small>
                        <small>{`12M ${formatPercent(row.excessReturn12m)}`}</small>
                      </span>
                      <span className="industry-helper-proof">
                        <small>{`최근 지속성 ${row.persistenceLabel}`}</small>
                        <small>{`선두 비율 ${formatPercent(row.leaderRatio)}`}</small>
                        <small>{`선두 종목 ${formatInteger(row.leaderCount)}`}</small>
                      </span>
                    </span>
                    <span className="industry-helper-action">{isSelected ? "선택됨" : "이 산업 보기"}</span>
                  </button>
                );
              })
            ) : (
              <div className="industry-empty">{`${activeTrendFilter} 산업 데이터가 아직 없습니다.`}</div>
            )}
          </div>

          <div className="industry-helper-detail">
            <div className="industry-detail-title">
              <div className="industry-detail-title-copy">
                <strong>{selectedIndustry ? "선택 업종" : "미리 보는 업종"}</strong>
                <small>{selectedRow?.industry || activeProfile.summary}</small>
              </div>
              <div className="industry-detail-actions">
                {selectedIndustry ? (
                  <a className="industry-helper-jump" href="#longterm-selected-stocks">
                    아래 종목 보기
                  </a>
                ) : null}
                {selectedIndustry ? (
                  <button type="button" className="industry-helper-clear" onClick={() => onSelectIndustry?.(null)}>
                    전체 보기
                  </button>
                ) : null}
              </div>
            </div>
            {selectedRow ? (
              <>
                <IndustryStateVisual label={activeTrendFilter} row={selectedRow} />
                <div className={`industry-trend-badge is-${selectedRow.trendTone}`}>{selectedRow.trendLabel}</div>
                <div className="industry-state-reading">
                  <div>
                    <b>판단</b>
                    <p>{activeProfile.stateDecision}</p>
                  </div>
                  <div>
                    <b>확인</b>
                    <p>{activeProfile.stateFocus}</p>
                  </div>
                  <div>
                    <b>제외</b>
                    <p>{activeProfile.stateAvoid}</p>
                  </div>
                </div>
                <dl className="industry-detail-list">
                  <div>
                    <dt>산업 전환</dt>
                    <dd>{formatNumber(selectedRow.industryTurnaroundScore, 1)}</dd>
                  </div>
                  <div>
                    <dt>최근 지속성</dt>
                    <dd>{selectedRow.persistenceLabel}</dd>
                  </div>
                  <div>
                    <dt>선두 비율</dt>
                    <dd>{formatPercent(selectedRow.leaderRatio)}</dd>
                  </div>
                  <div>
                    <dt>선두 종목 수</dt>
                    <dd>{formatInteger(selectedRow.leaderCount)}</dd>
                  </div>
                </dl>
                <div className="industry-horizon-strip">
                  <div className="industry-horizon-chip">
                    <span>3M</span>
                    <strong>{formatPercent(selectedRow.excessReturn3m)}</strong>
                    <small>최근 초과수익</small>
                  </div>
                  <div className="industry-horizon-chip">
                    <span>6M</span>
                    <strong>{formatPercent(selectedRow.excessReturn6m)}</strong>
                    <small>중기 초과수익</small>
                  </div>
                  <div className="industry-horizon-chip">
                    <span>12M</span>
                    <strong>{formatPercent(selectedRow.excessReturn12m)}</strong>
                    <small>장기 초과수익</small>
                  </div>
                </div>
              </>
            ) : (
              <>
                <IndustryStateVisual label={activeTrendFilter} />
                <div className="industry-state-reading">
                  <div>
                    <b>판단</b>
                    <p>{activeProfile.stateDecision}</p>
                  </div>
                  <div>
                    <b>확인</b>
                    <p>{activeProfile.stateFocus}</p>
                  </div>
                  <div>
                    <b>제외</b>
                    <p>{activeProfile.stateAvoid}</p>
                  </div>
                </div>
                <div className="industry-empty">선택 가능한 산업이 없습니다.</div>
              </>
            )}
          </div>
        </div>
      </Panel>
    </section>
  );
}
