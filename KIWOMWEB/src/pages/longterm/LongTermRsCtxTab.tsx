import { Fragment, useMemo, useState } from "react";
import { StatusBadge } from "../../components/common/StatusBadge";
import type { LongTermBoard, LongTermCandidate } from "../../types/longterm";
import { displayIndustryLabel } from "./longtermLabels";
import { formatInteger, formatNumber, formatPct } from "./longtermFormatters";
import { ScoreBar } from "./LongTermSharedUi";

type RsCtxLeaderTabKey = "group" | "industry" | "sub_industry" | "stock";

type LeaderRow = {
  key: string;
  label: string;
  parentLabel?: string;
  count: number;
  rsScore: number | null;
  ctxScore: number | null;
  mappingConfidence: number | null;
  topLeader?: string;
  cycleHint?: string;
  members: LongTermCandidate[];
};

const RSCTX_TABS: Array<{ key: RsCtxLeaderTabKey; label: string }> = [
  { key: "group", label: "그룹 리더" },
  { key: "industry", label: "대분류 리더" },
  { key: "sub_industry", label: "소분류 리더" },
  { key: "stock", label: "종목" },
];

function average(values: Array<number | null | undefined>) {
  const safe = values.filter((value): value is number => typeof value === "number" && Number.isFinite(value));
  if (!safe.length) return null;
  return safe.reduce((sum, value) => sum + value, 0) / safe.length;
}

function confidencePercent(value?: number | null) {
  if (typeof value !== "number" || !Number.isFinite(value)) return null;
  return value <= 1 ? value * 100 : value;
}

function candidateContextProxy(candidate: LongTermCandidate) {
  const industryScore = candidate.industry_turnaround_score ?? candidate.sector_rotation_score ?? null;
  const stockScore = candidate.stock_recovery_score ?? candidate.stock_trend_score ?? null;
  if (industryScore == null && stockScore == null) return null;
  if (industryScore == null) return stockScore;
  if (stockScore == null) return industryScore;
  return industryScore * 0.55 + stockScore * 0.45;
}

function mappingTone(value?: number | null): "positive" | "warning" | "danger" | "muted" | "info" {
  if (value == null) return "muted";
  if (value >= 85) return "positive";
  if (value >= 65) return "warning";
  return "danger";
}

function toLeaderLabel(candidate?: LongTermCandidate) {
  if (!candidate) return "--";
  return `${candidate.name} ${candidate.code}`;
}

function buildAggregateRows(
  candidates: LongTermCandidate[],
  keyBuilder: (candidate: LongTermCandidate) => string,
  labelBuilder: (candidate: LongTermCandidate) => string,
  parentBuilder?: (candidate: LongTermCandidate) => string,
) {
  const groups = new Map<string, LongTermCandidate[]>();
  candidates.forEach((candidate) => {
    const key = keyBuilder(candidate);
    if (!key) return;
    const bucket = groups.get(key) || [];
    bucket.push(candidate);
    groups.set(key, bucket);
  });

  return [...groups.entries()]
    .map(([key, members]) => {
      const sortedMembers = [...members].sort(
        (left, right) => (right.longterm_score || 0) - (left.longterm_score || 0) || (right.rs_score || 0) - (left.rs_score || 0),
      );
      return {
        key,
        label: labelBuilder(sortedMembers[0]),
        parentLabel: parentBuilder ? parentBuilder(sortedMembers[0]) : undefined,
        count: sortedMembers.length,
        rsScore: average(sortedMembers.map((candidate) => candidate.rs_score)),
        ctxScore: average(sortedMembers.map((candidate) => candidateContextProxy(candidate))),
        mappingConfidence: average(sortedMembers.map((candidate) => confidencePercent(candidate.classification_confidence))),
        topLeader: toLeaderLabel(sortedMembers[0]),
        cycleHint: sortedMembers[0]?.cycle_phase || undefined,
        members: sortedMembers,
      } satisfies LeaderRow;
    })
    .sort((left, right) => (right.ctxScore || 0) - (left.ctxScore || 0) || (right.rsScore || 0) - (left.rsScore || 0));
}

export function LongTermRsCtxTab({ board }: { board: LongTermBoard }) {
  const [activeLeaderTab, setActiveLeaderTab] = useState<RsCtxLeaderTabKey>("group");
  const [expandedKey, setExpandedKey] = useState<string | null>(null);

  const eligibleCandidates = useMemo(
    () => board.candidates.filter((candidate) => candidate.rank_eligible !== false && candidate.review_bucket !== "data_check"),
    [board.candidates],
  );

  const groupRows = useMemo<LeaderRow[]>(() => {
    return board.sectors.map((sector) => {
      const members = eligibleCandidates
        .filter((candidate) => candidate.sector === sector.sector)
        .sort((left, right) => (right.longterm_score || 0) - (left.longterm_score || 0));
      return {
        key: sector.sector,
        label: displayIndustryLabel(sector.sector),
        count: members.length || sector.member_count,
        rsScore: sector.rs_score,
        ctxScore: sector.sector_rotation_score,
        mappingConfidence: average(members.map((candidate) => confidencePercent(candidate.classification_confidence))),
        topLeader: toLeaderLabel(members[0]),
        cycleHint: sector.cycle_phase,
        members,
      };
    });
  }, [board.sectors, eligibleCandidates]);

  const industryRows = useMemo(
    () =>
      buildAggregateRows(
        eligibleCandidates,
        (candidate) => candidate.industry || candidate.sector,
        (candidate) => displayIndustryLabel(candidate.industry || candidate.sector),
        (candidate) => displayIndustryLabel(candidate.sector),
      ),
    [eligibleCandidates],
  );

  const subIndustryRows = useMemo(
    () =>
      buildAggregateRows(
        eligibleCandidates.filter((candidate) => candidate.sub_industry),
        (candidate) => `${candidate.industry || candidate.sector}::${candidate.sub_industry}`,
        (candidate) => candidate.sub_industry || "(unmapped)",
        (candidate) => displayIndustryLabel(candidate.industry || candidate.sector),
      ),
    [eligibleCandidates],
  );

  const activeRows = activeLeaderTab === "group" ? groupRows : activeLeaderTab === "industry" ? industryRows : subIndustryRows;

  return (
    <section className="longterm-tab-panel">
      <div className="longterm-policy-line">
        <StatusBadge tone="info">RS / CTX 점검</StatusBadge>
        <StatusBadge tone="warning">리서치 전용 지표</StatusBadge>
        <span>여기 CTX는 장기 사이클 입력으로 만든 참고치이며, 실시간 단기 CTX 제동과는 다릅니다.</span>
        <span>{`종목 ${formatInteger(eligibleCandidates.length)}`}</span>
      </div>

      <nav className="tab-row compact rsctx-subtabs" aria-label="장기 RS CTX 탭">
        {RSCTX_TABS.map((tab) => (
          <button
            key={tab.key}
            type="button"
            className={`tab-button${activeLeaderTab === tab.key ? " active" : ""}`}
            onClick={() => {
              setActiveLeaderTab(tab.key);
              setExpandedKey(null);
            }}
          >
            {tab.label}
            <span>
              {tab.key === "group"
                ? formatInteger(groupRows.length)
                : tab.key === "industry"
                  ? formatInteger(industryRows.length)
                  : tab.key === "sub_industry"
                    ? formatInteger(subIndustryRows.length)
                    : formatInteger(eligibleCandidates.length)}
            </span>
          </button>
        ))}
      </nav>

      {activeLeaderTab === "stock" ? (
        <div className="table-shell longterm-table-shell">
          <table className="longterm-table">
            <thead>
              <tr>
                <th>순위</th>
                <th>종목</th>
                <th>대분류 / 세부 분류</th>
                <th>RS</th>
                <th>CTX 참고치</th>
                <th>장기 점수</th>
                <th>매핑</th>
              </tr>
            </thead>
            <tbody>
              {eligibleCandidates.slice(0, 120).map((candidate) => {
                const mappingValue = confidencePercent(candidate.classification_confidence);
                return (
                  <tr key={candidate.code}>
                    <td>{formatInteger(candidate.rank)}</td>
                    <td>
                      <strong>{candidate.name}</strong>
                      <span>{candidate.code}</span>
                    </td>
                    <td>
                      <div className="rsctx-cell-stack">
                        <span>{displayIndustryLabel(candidate.sector)}</span>
                        <span>{displayIndustryLabel(candidate.industry || candidate.sub_industry || candidate.value_chain)}</span>
                      </div>
                    </td>
                    <td>
                      <ScoreBar value={candidate.rs_score} tone={(candidate.rs_score || 0) >= 65 ? "good" : "default"} />
                      <span>{formatNumber(candidate.rs_score, 1)}</span>
                    </td>
                    <td>
                      <ScoreBar value={candidateContextProxy(candidate)} tone={(candidateContextProxy(candidate) || 0) >= 70 ? "good" : "default"} />
                      <span>{formatNumber(candidateContextProxy(candidate), 1)}</span>
                    </td>
                    <td>{formatNumber(candidate.longterm_score, 1)}</td>
                    <td>
                      <StatusBadge tone={mappingTone(mappingValue)}>{formatNumber(mappingValue, 0)}</StatusBadge>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      ) : (
        <div className="table-shell longterm-table-shell">
          <table className="longterm-table">
            <thead>
              <tr>
                <th>{activeLeaderTab === "group" ? "그룹" : activeLeaderTab === "industry" ? "대분류" : "세부 분류"}</th>
                <th>종목 수</th>
                <th>RS</th>
                <th>CTX 참고치</th>
                <th>매핑</th>
                <th>상위 리더</th>
              </tr>
            </thead>
            <tbody>
              {activeRows.map((row) => {
                const isExpanded = expandedKey === row.key;
                return (
                  <Fragment key={row.key}>
                    <tr key={row.key}>
                      <td>
                        <button
                          type="button"
                          className="rsctx-inline-button"
                          onClick={() => setExpandedKey((current) => (current === row.key ? null : row.key))}
                        >
                          <strong>{row.label}</strong>
                          <span>{row.parentLabel || row.cycleHint || "상세 보기"}</span>
                        </button>
                      </td>
                      <td>{formatInteger(row.count)}</td>
                      <td>
                        <ScoreBar value={row.rsScore} tone={(row.rsScore || 0) >= 65 ? "good" : "default"} />
                        <span>{formatNumber(row.rsScore, 1)}</span>
                      </td>
                      <td>
                        <ScoreBar value={row.ctxScore} tone={(row.ctxScore || 0) >= 70 ? "good" : "default"} />
                        <span>{formatNumber(row.ctxScore, 1)}</span>
                      </td>
                      <td>
                        <StatusBadge tone={mappingTone(row.mappingConfidence)}>{formatNumber(row.mappingConfidence, 0)}</StatusBadge>
                      </td>
                      <td>{row.topLeader || "--"}</td>
                    </tr>
                    {isExpanded ? (
                      <tr className="rsctx-detail-row">
                        <td colSpan={6}>
                          <div className="rsctx-detail-shell">
                            <div className="rsctx-detail-meta">
                              <StatusBadge tone="muted">상세 리더 보기</StatusBadge>
                              <span>{`종목 ${formatInteger(row.members.length)}`}</span>
                              <span>{`평균 3개월 수익 ${formatPct(average(row.members.map((candidate) => candidate.return_3m_pct)))}`}</span>
                              <span>{`평균 12개월 수익 ${formatPct(average(row.members.map((candidate) => candidate.return_12m_pct)))}`}</span>
                            </div>
                            <table className="longterm-table rsctx-detail-table">
                              <thead>
                                <tr>
                                  <th>종목</th>
                                  <th>산업 / 세부 분류</th>
                                  <th>RS</th>
                                  <th>CTX 참고치</th>
                                  <th>장기 점수</th>
                                  <th>테마</th>
                                </tr>
                              </thead>
                              <tbody>
                                {row.members.slice(0, 12).map((candidate) => (
                                  <tr key={`${row.key}-${candidate.code}`}>
                                    <td>
                                      <strong>{candidate.name}</strong>
                                      <span>{candidate.code}</span>
                                    </td>
                                    <td>
                                      <div className="rsctx-cell-stack">
                                        <span>{displayIndustryLabel(candidate.industry || candidate.sector)}</span>
                                        <span>{candidate.sub_industry || candidate.value_chain || "--"}</span>
                                      </div>
                                    </td>
                                    <td>{formatNumber(candidate.rs_score, 1)}</td>
                                    <td>{formatNumber(candidateContextProxy(candidate), 1)}</td>
                                    <td>{formatNumber(candidate.longterm_score, 1)}</td>
                                    <td>{candidate.linked_themes.slice(0, 3).join(", ") || "--"}</td>
                                  </tr>
                                ))}
                              </tbody>
                            </table>
                          </div>
                        </td>
                      </tr>
                    ) : null}
                  </Fragment>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
