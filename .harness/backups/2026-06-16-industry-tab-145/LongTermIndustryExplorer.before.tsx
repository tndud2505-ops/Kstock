import { useDeferredValue, useMemo, useState } from "react";
import { normalizePublicLongTermBoard, normalizePublicLongTermTaxonomy } from "../adapters/publicReadModels";
import type { PublicLongTermBoard, PublicLongTermCandidate, PublicLongTermTaxonomy } from "../types/publicLongterm";
import type { PublicSignalRow } from "../types/publicSignals";
import { formatDateTime, formatInteger, formatNumber } from "../utils/formatters";
import { formatPublicIndustryLabel, formatPublicStatusLabel, formatPublicThemeLabel } from "../utils/publicLabels";
import { Panel } from "./Panel";
import { StatusBadge } from "./StatusBadge";

type IndustrySample = {
  candidate: PublicLongTermCandidate;
  detailGroup: string;
  return3m: number | null;
};

type IndustryFlowRow = {
  industry: string;
  count: number;
  avgReturn3m: number | null;
  avgReturn6m: number | null;
  avgReturn12m: number | null;
  positive3mPct: number | null;
  riskReviewPct: number | null;
  quality: string;
  flow: string;
  detailGroups: string[];
  samples: IndustrySample[];
};

type IndustryFocus = {
  title: string;
  body: string;
  tone: "positive" | "mixed" | "warning";
};

function numberValue(value: number | null | undefined) {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function average(values: Array<number | null | undefined>) {
  const cleaned = values.map(numberValue).filter((value): value is number => value !== null);
  if (!cleaned.length) return null;
  return cleaned.reduce((sum, value) => sum + value, 0) / cleaned.length;
}

function formatPercent(value: number | null | undefined) {
  const numeric = numberValue(value);
  return numeric === null ? "-" : `${formatNumber(numeric, 1)}%`;
}

function formatDetailGroup(value: string | null | undefined) {
  const text = String(value || "").trim();
  if (!text || text.toLowerCase() === "other") return "세부 분류 확인";
  return formatPublicThemeLabel(text);
}

function formatRecoveryLabel(avgReturn3m: number | null, avgReturn6m: number | null, avgReturn12m: number | null) {
  if (avgReturn3m === null && avgReturn6m === null && avgReturn12m === null) return "가격 변화 자료 없음";
  if ((avgReturn12m ?? 0) >= 70 && (avgReturn3m ?? 0) >= 10) return "상승 흐름 유지";
  if ((avgReturn12m ?? 0) >= 20 && (avgReturn3m ?? 0) <= -8) return "장기 상승 후 조정";
  if ((avgReturn3m ?? 0) > 0 && (avgReturn6m ?? 0) > 0) return "최근 반등 + 중기 확인";
  if ((avgReturn3m ?? 0) > 0) return "최근 반등 확인";
  return "최근 약세";
}

function qualityLabel(row: { count: number; dailyReadyCount: number; dataCount: number; otherGroupCount: number }) {
  if (row.count <= 0) return "자료 없음";
  const readyRatio = row.dailyReadyCount / row.count;
  const checkRatio = (row.dataCount + row.otherGroupCount) / row.count;
  if (checkRatio >= 0.35) return "확인 필요";
  if (readyRatio >= 0.7) return "높음";
  if (readyRatio >= 0.4) return "보통";
  return "낮음";
}

function buildTrendPath(values: Array<number | null | undefined>) {
  const normalized = values.map((value) => numberValue(value));
  if (!normalized.some((value) => value !== null)) return null;

  const safeValues = normalized.map((value) => value ?? 0);
  const maxAbs = Math.max(12, ...safeValues.map((value) => Math.abs(value)));
  const width = 96;
  const height = 34;
  const baseline = 17;
  const amplitude = 11;
  const points = safeValues.map((value, index) => {
    const x = 10 + index * 38;
    const y = baseline - (value / maxAbs) * amplitude;
    return { x, y };
  });

  return {
    width,
    height,
    baseline,
    points,
    path: points.map((point, index) => `${index === 0 ? "M" : "L"} ${point.x} ${point.y}`).join(" "),
  };
}

function buildIndustryFocus(row: IndustryFlowRow | null): IndustryFocus | null {
  if (!row) return null;
  const r3 = row.avgReturn3m ?? 0;
  const r6 = row.avgReturn6m ?? 0;
  const r12 = row.avgReturn12m ?? 0;

  if (r3 > 0 && r6 > 0 && r12 > 0) {
    return {
      tone: "positive",
      title: "단기 반등과 장기 흐름이 같은 방향입니다.",
      body: "3개월, 6개월, 12개월 변화가 모두 양호합니다. 대표 종목의 흐름이 업종 전체로 퍼지는지 먼저 보세요.",
    };
  }
  if (r3 < 0 && r6 > 0 && r12 > 0) {
    return {
      tone: "mixed",
      title: "장기 추세는 남아 있고 최근 3개월만 약합니다.",
      body: "최근 조정인지 흐름 이탈인지 구분이 필요합니다. 대표 종목이 버티는지와 세부 분류를 같이 확인하세요.",
    };
  }
  if (r3 > 0 && r6 <= 0 && r12 <= 0) {
    return {
      tone: "mixed",
      title: "초기 반등 신호가 있습니다.",
      body: "3개월만 좋아진 상태라 아직 초반일 수 있습니다. 6개월 흐름 전환과 상위 종목 쏠림을 같이 보세요.",
    };
  }
  if (r3 <= 0 && r6 <= 0 && r12 <= 0) {
    return {
      tone: "warning",
      title: "아직 약한 구간입니다.",
      body: "반등 숫자보다 방어 해석이 먼저입니다. 일부 종목 급등만으로 업종 전환이라고 보기 어렵습니다.",
    };
  }
  return {
    tone: "mixed",
    title: "기간별 방향이 섞여 있습니다.",
    body: "3개월, 6개월, 12개월이 같은 방향인지 먼저 확인하세요. 기간이 길수록 좋아지는지가 중요합니다.",
  };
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

function compareSamples(left: IndustrySample, right: IndustrySample) {
  return (right.return3m ?? Number.NEGATIVE_INFINITY) - (left.return3m ?? Number.NEGATIVE_INFINITY);
}

function buildIndustryRows(
  board: PublicLongTermBoard,
  taxonomy: PublicLongTermTaxonomy,
  detailGroupByCode: Map<string, string>,
  query: string,
) {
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
      riskCount: number;
      dataCount: number;
      dailyReadyCount: number;
      otherGroupCount: number;
      detailGroups: string[];
      samples: IndustrySample[];
    }
  >();

  (board.candidates || []).forEach((candidate) => {
    if (query && !candidateSearchText(candidate, detailGroupByCode.get(candidate.code)).includes(query)) return;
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
        riskCount: 0,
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
    if (candidate.review_bucket === "risk_review") current.riskCount += 1;
    if (candidate.review_bucket === "data_check") current.dataCount += 1;
    if (candidate.data_quality === "daily_cache") current.dailyReadyCount += 1;
    if (!detailGroup || detailGroup.toLowerCase() === "other") current.otherGroupCount += 1;
    if (detailGroupLabel !== "세부 분류 확인" && !current.detailGroups.includes(detailGroupLabel)) current.detailGroups.push(detailGroupLabel);
    current.samples.push({ candidate, detailGroup: detailGroupLabel, return3m });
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
      riskCount: 0,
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
      const positive3mPct = row.return3mCount ? (row.positive3mCount / row.return3mCount) * 100 : null;
      const riskReviewPct = row.count ? (row.riskCount / row.count) * 100 : null;
      return {
        industry: row.industry,
        count: row.count,
        avgReturn3m,
        avgReturn6m,
        avgReturn12m,
        positive3mPct,
        riskReviewPct,
        quality: qualityLabel(row),
        flow: formatRecoveryLabel(avgReturn3m, avgReturn6m, avgReturn12m),
        detailGroups: Array.from(new Set(row.detailGroups)).slice(0, 5),
        samples: [...row.samples].sort(compareSamples).slice(0, 8),
      };
    })
    .filter((row) => {
      if (!query) return true;
      const haystack = [
        row.industry,
        row.flow,
        row.quality,
        ...row.detailGroups,
        ...row.samples.flatMap((sample) => [sample.candidate.code, sample.candidate.name, sample.detailGroup]),
      ]
        .join(" ")
        .toLowerCase();
      return haystack.includes(query);
    })
    .sort((left, right) => {
      const returnDelta = (right.avgReturn3m ?? Number.NEGATIVE_INFINITY) - (left.avgReturn3m ?? Number.NEGATIVE_INFINITY);
      if (returnDelta !== 0) return returnDelta;
      return right.count - left.count;
    });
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
  const selectedFocus = useMemo(() => buildIndustryFocus(selectedRow), [selectedRow]);

  return (
    <section className="shared-industry-explorer">
      <Panel
        title="산업군 장기 분석"
        subtitle={
          normalizedBoard.snapshot_scanned_at
            ? `업데이트 ${formatDateTime(normalizedBoard.snapshot_scanned_at)} · 3M 반등, 6M 추세, 12M 큰 방향을 같이 봅니다.`
            : "저장된 산업군 데이터를 읽는 중입니다."
        }
        actions={<StatusBadge tone="info">{`자료 기준 ${formatPublicStatusLabel(normalizedBoard.freshness_status || "snapshot_only")}`}</StatusBadge>}
      >
        <div className="industry-toolbar">
          <label className="industry-search-inline">
            <span>산업군 찾기</span>
            <input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="반도체, 소재, 005930" aria-label="산업군 흐름 검색" />
          </label>
          <div className="industry-reading-legend" aria-label="산업군 흐름 읽는 기준">
            <span><b>3M</b> 최근 반등</span>
            <span><b>6M</b> 중간 추세</span>
            <span><b>12M</b> 큰 방향</span>
          </div>
        </div>
        <div className="subrail">
          <span>{`표시 ${formatInteger(rows.length)}개 산업군`}</span>
          <span>{deferredQuery ? "검색 적용" : "전체 산업군"}</span>
          <span>{`업데이트 ${formatDateTime(normalizedBoard.updated_at ?? normalizedTaxonomy.updated_at)}`}</span>
        </div>
      </Panel>

      <section className="industry-flow-grid">
        <Panel title="3·6·12개월 산업군 추세" subtitle="왼쪽에서 산업군을 고르고, 오른쪽에서 흐름과 대표 종목을 확인합니다." actions={<StatusBadge tone="info">{`${formatInteger(rows.length)}개`}</StatusBadge>}>
          <div className="industry-chart">
            <div className="industry-chart-head">
              <span>산업군</span>
              <span>3M · 6M · 12M 추세</span>
            </div>
            <div className="industry-chart-scroll">
              {rows.length ? (
                rows.map((row) => {
                  const active = row.industry === selectedRow?.industry;
                  const trend = buildTrendPath([row.avgReturn3m, row.avgReturn6m, row.avgReturn12m]);
                  return (
                    <button key={row.industry} type="button" className={`industry-chart-row${active ? " is-active" : ""}`} onClick={() => setSelectedIndustry(row.industry)}>
                      <span className="industry-chart-name">
                        <strong>{row.industry}</strong>
                        <small>{row.flow}</small>
                      </span>
                      <span className="industry-chart-track industry-chart-track-multi" aria-hidden="true">
                        {trend ? (
                          <svg className="industry-mini-trend" viewBox={`0 0 ${trend.width} ${trend.height}`} role="presentation">
                            <line x1="0" y1={trend.baseline} x2={trend.width} y2={trend.baseline} />
                            <path d={trend.path} />
                            {trend.points.map((point, index) => (
                              <g key={`${row.industry}-${index}`}>
                                <circle cx={point.x} cy={point.y} r="3.25" />
                                <text x={point.x} y={trend.height - 2} textAnchor="middle">
                                  {index === 0 ? "3M" : index === 1 ? "6M" : "12M"}
                                </text>
                              </g>
                            ))}
                          </svg>
                        ) : (
                          <span className="industry-mini-trend-empty">-</span>
                        )}
                      </span>
                      <strong>{formatPercent(row.avgReturn3m)}</strong>
                    </button>
                  );
                })
              ) : (
                <div className="industry-empty">산업군 흐름 데이터가 아직 연결되지 않았습니다.</div>
              )}
            </div>
          </div>
        </Panel>

        <Panel title="선택 산업군" subtitle={selectedRow ? undefined : "산업군을 선택하세요."} actions={selectedRow ? <StatusBadge tone="info">{selectedRow.quality}</StatusBadge> : null}>
          {selectedRow ? (
            <div className="industry-detail-panel">
              <div className="industry-detail-title">
                <div className="industry-detail-title-copy">
                  <strong>{selectedRow.industry}</strong>
                  <small>{selectedRow.flow}</small>
                </div>
                <span>{`${formatInteger(selectedRow.count)}개 종목`}</span>
              </div>
              {selectedFocus ? (
                <div className={`industry-focus-panel is-${selectedFocus.tone}`}>
                  <span className="industry-focus-kicker">지금 봐야 할 포인트</span>
                  <strong>{selectedFocus.title}</strong>
                  <p className="industry-focus-copy">{selectedFocus.body}</p>
                </div>
              ) : null}
              <div className="industry-metric-grid">
                <div><span>3개월</span><strong>{formatPercent(selectedRow.avgReturn3m)}</strong></div>
                <div><span>6개월</span><strong>{formatPercent(selectedRow.avgReturn6m)}</strong></div>
                <div><span>12개월</span><strong>{formatPercent(selectedRow.avgReturn12m)}</strong></div>
                <div><span>3개월 플러스</span><strong>{formatPercent(selectedRow.positive3mPct)}</strong></div>
                <div><span>확인 필요 비율</span><strong>{formatPercent(selectedRow.riskReviewPct)}</strong></div>
                <div><span>데이터 신뢰도</span><strong>{selectedRow.quality}</strong></div>
              </div>
              <div className="industry-detail-groups">
                {(selectedRow.detailGroups.length ? selectedRow.detailGroups : ["세부 분류 확인"]).map((group) => (
                  <span key={group}>{group}</span>
                ))}
              </div>
            </div>
          ) : (
            <div className="industry-empty">표시할 산업군이 없습니다.</div>
          )}
        </Panel>
      </section>

      <Panel
        title="선택 산업군 대표 종목"
        subtitle={selectedRow ? `${selectedRow.industry} 안에서 최근 3개월 흐름이 좋은 종목입니다.` : "위 그래프에서 산업군을 고르면 대표 종목이 나옵니다."}
        actions={<StatusBadge tone="info">{selectedRow ? `${formatInteger(selectedRow.samples.length)}개 종목` : "선택 대기"}</StatusBadge>}
      >
        <div className="table-shell industry-stock-shell">
          {selectedRow ? (
            <div className="industry-stock-list industry-stock-list-detailed">
              <div className="industry-stock-list-head">
                <span>종목</span>
                <span>코드</span>
                <span>3개월</span>
                <span>세부 분류</span>
                <span>검토 상태</span>
              </div>
              {selectedRow.samples.length ? (
                selectedRow.samples.map((sample) => {
                  const href = candidateHrefBuilder?.(sample.candidate);
                  const content = (
                    <>
                      <strong>{sample.candidate.name || sample.candidate.code}</strong>
                      <span>{sample.candidate.code}</span>
                      <b>{formatPercent(sample.return3m)}</b>
                      <em>{sample.detailGroup}</em>
                      <small>{formatPublicStatusLabel(sample.candidate.review_bucket || "watch_only")}</small>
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
                <div className="industry-stock-list-empty">대표 종목이 아직 없습니다.</div>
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
