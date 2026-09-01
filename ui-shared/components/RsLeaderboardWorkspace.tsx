import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import type { PublicSignalRow, PublicSnapshotMeta } from "../types/publicSignals";
import { buildRsMomentumGroups } from "../lib/rsLeaderboard";
import type { RsMomentumEntry, RsMomentumGroup } from "../lib/rsLeaderboard";
import { formatDateTime, formatInteger, formatNumber } from "../utils/formatters";
import { formatPublicIndustryLabel } from "../utils/publicLabels";
import type { PublicRsScoreSettings } from "../utils/rsScoreSettings";
import { EmptyState } from "./EmptyState";
import { Panel } from "./Panel";
import { PublicControlShell } from "./PublicControlShell";
import { PublicInfoHint } from "./PublicInfoHint";

type RsGroupSortKey =
  | "industry"
  | "leader"
  | "momentum"
  | "return20"
  | "return60"
  | "breadth"
  | "leadership"
  | "volume"
  | "confidence"
  | "memberCount";
type RsMemberSortKey = "name" | "leadership" | "return20" | "return60" | "volume";
type RsSortDirection = "asc" | "desc";
type MomentumMetricKey = keyof Pick<
  RsMomentumEntry,
  | "industryMomentumScore"
  | "industryReturn20d"
  | "industryReturn60d"
  | "industryBreadth20d"
  | "stockLeadershipScore"
  | "relativeVolumeRatio"
  | "leaderConfidence"
>;

function finite(value: number | null | undefined) {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function normalizeSearch(value: string) {
  return value.trim().toLowerCase().replace(/\s+/g, "");
}

function formatReturn(value: number | null | undefined) {
  const result = finite(value);
  return result === null ? "미관측" : `${result > 0 ? "+" : ""}${formatNumber(result, 1)}%`;
}

function formatScore(value: number | null | undefined) {
  const result = finite(value);
  return result === null ? "미관측" : formatNumber(result, 1);
}

function formatRatio(value: number | null | undefined) {
  const result = finite(value);
  return result === null ? "미관측" : `${formatNumber(result, 2)}배`;
}

function formatPercent(value: number | null | undefined) {
  const result = finite(value);
  if (result === null) return "미관측";
  const normalized = Math.abs(result) <= 1 ? result * 100 : result;
  return `${formatNumber(normalized, 0)}%`;
}

function groupMetric(group: RsMomentumGroup, key: MomentumMetricKey) {
  for (const member of [group.leader, ...group.members]) {
    const value = finite(member[key]);
    if (value !== null) return value;
  }
  return null;
}

function groupDisplayMomentum(group: RsMomentumGroup) {
  const storedMomentum = groupMetric(group, "industryMomentumScore");
  if (storedMomentum !== null) return storedMomentum;
  const legacyScores = group.members.flatMap((member) => finite(member.rsScore) ?? []);
  return legacyScores.length ? Math.max(...legacyScores) : null;
}

function compareOptionalNumber(
  left: number | null | undefined,
  right: number | null | undefined,
  direction: RsSortDirection,
) {
  const leftValue = finite(left);
  const rightValue = finite(right);
  if (leftValue === null && rightValue === null) return 0;
  if (leftValue === null) return 1;
  if (rightValue === null) return -1;
  return direction === "asc" ? leftValue - rightValue : rightValue - leftValue;
}

function compareText(left: string, right: string, direction: RsSortDirection) {
  const compared = left.localeCompare(right, "ko");
  return direction === "asc" ? compared : -compared;
}

function sortGroups(rows: RsMomentumGroup[], sortKey: RsGroupSortKey, direction: RsSortDirection) {
  return [...rows].sort((left, right) => {
    if (sortKey === "industry") return compareText(left.groupLabel, right.groupLabel, direction);
    if (sortKey === "leader") return compareText(left.leader.name, right.leader.name, direction);
    if (sortKey === "memberCount") {
      return compareOptionalNumber(left.memberCount, right.memberCount, direction)
        || compareText(left.groupLabel, right.groupLabel, "asc");
    }
    const metricMap: Record<Exclude<RsGroupSortKey, "industry" | "leader" | "memberCount">, MomentumMetricKey> = {
      momentum: "industryMomentumScore",
      return20: "industryReturn20d",
      return60: "industryReturn60d",
      breadth: "industryBreadth20d",
      leadership: "stockLeadershipScore",
      volume: "relativeVolumeRatio",
      confidence: "leaderConfidence",
    };
    const leftValue = sortKey === "momentum" ? groupDisplayMomentum(left) : groupMetric(left, metricMap[sortKey]);
    const rightValue = sortKey === "momentum" ? groupDisplayMomentum(right) : groupMetric(right, metricMap[sortKey]);
    return compareOptionalNumber(leftValue, rightValue, direction)
      || compareText(left.groupLabel, right.groupLabel, "asc");
  });
}

function sortMembers(rows: RsMomentumEntry[], sortKey: RsMemberSortKey, direction: RsSortDirection) {
  return [...rows].sort((left, right) => {
    if (sortKey === "name") return compareText(left.name, right.name, direction);
    const metricMap: Record<Exclude<RsMemberSortKey, "name">, keyof RsMomentumEntry> = {
      leadership: "stockLeadershipScore",
      return20: "stockReturn20d",
      return60: "stockReturn60d",
      volume: "relativeVolumeRatio",
    };
    return compareOptionalNumber(
      left[metricMap[sortKey]] as number | null,
      right[metricMap[sortKey]] as number | null,
      direction,
    ) || compareText(left.name, right.name, "asc");
  });
}

function sortDirectionLabels(sortKey: RsGroupSortKey, direction: RsSortDirection) {
  const textSort = sortKey === "industry" || sortKey === "leader";
  if (textSort) {
    return direction === "desc"
      ? { current: "역순", action: "가나다순으로 변경" }
      : { current: "가나다순", action: "역순으로 변경" };
  }
  return direction === "desc"
    ? { current: "높은 순", action: "낮은 순으로 변경" }
    : { current: "낮은 순", action: "높은 순으로 변경" };
}

function RsTableSortButton({
  label,
  active,
  direction,
  onClick,
}: {
  label: string;
  active: boolean;
  direction: RsSortDirection;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      className={`rs-table-sort${active ? " is-active" : ""}`}
      aria-label={`${label} 정렬`}
      aria-pressed={active}
      onClick={onClick}
    >
      <span>{label}</span>
      {active ? <span aria-hidden="true">{direction === "desc" ? "↓" : "↑"}</span> : null}
    </button>
  );
}

function RsMetricHint({ label, detail, children }: { label: string; detail: ReactNode; children: ReactNode }) {
  return <PublicInfoHint label={label} detail={detail}>{children}</PublicInfoHint>;
}

function scoreDetail(label: string, value: number | null, basis: string) {
  return <p><strong>{formatScore(value)}</strong>{`: ${basis} ${label}입니다. 수익 확률이나 매수 신호가 아닙니다.`}</p>;
}

function returnDetail(label: string, value: number | null) {
  return <p><strong>{formatReturn(value)}</strong>{`: 분석 기준일 종가까지의 ${label} 수익률입니다.`}</p>;
}

function volumeDetail(row: RsMomentumEntry) {
  return (
    <p>
      <strong>{formatRatio(row.relativeVolumeRatio)}</strong>{`: 최근 5일 평균 거래량을 최근 20일 평균으로 나눈 값입니다. 거래량 확인점수 ${formatScore(row.volumeConfirmationScore)}.`}
    </p>
  );
}

export function RsLeaderboardWorkspace({
  rows,
  snapshotMeta,
  isLoading,
  initialSearch = "",
  defaultRsSettings: _defaultRsSettings,
  detailHrefBuilder,
  scannerHrefBuilder,
  showSnapshotTimestamp = true,
  publicControls = false,
}: {
  rows: PublicSignalRow[];
  snapshotMeta?: PublicSnapshotMeta | null;
  isLoading?: boolean;
  initialSearch?: string;
  defaultRsSettings?: PublicRsScoreSettings | null;
  detailHrefBuilder: (row: Pick<PublicSignalRow, "code">) => string;
  scannerHrefBuilder?: (groupKey: string) => string;
  showSnapshotTimestamp?: boolean;
  publicControls?: boolean;
}) {
  void _defaultRsSettings;
  const [search, setSearch] = useState(initialSearch);
  const [selectedGroupKey, setSelectedGroupKey] = useState<string | null>(null);
  const [groupSortKey, setGroupSortKey] = useState<RsGroupSortKey>("momentum");
  const [groupSortDirection, setGroupSortDirection] = useState<RsSortDirection>("desc");
  const [memberSortKey, setMemberSortKey] = useState<RsMemberSortKey>("leadership");
  const [memberSortDirection, setMemberSortDirection] = useState<RsSortDirection>("desc");
  const detailSectionRef = useRef<HTMLElement | null>(null);

  useEffect(() => setSearch(initialSearch), [initialSearch]);

  const groups = useMemo(
    () => buildRsMomentumGroups(rows).map((group) => ({
      ...group,
      groupLabel: group.groupLabel === group.groupKey
        ? formatPublicIndustryLabel(group.groupKey)
        : group.groupLabel,
    })),
    [rows],
  );
  const normalizedSearch = normalizeSearch(search);
  const filteredGroups = sortGroups(groups.filter((group) => {
    if (!normalizedSearch) return true;
    return normalizeSearch(group.groupLabel).includes(normalizedSearch)
      || normalizeSearch(group.groupKey).includes(normalizedSearch)
      || group.members.some((member) => (
        normalizeSearch(member.name).includes(normalizedSearch)
        || normalizeSearch(member.code).includes(normalizedSearch)
      ));
  }), groupSortKey, groupSortDirection);
  const selectedGroup = filteredGroups.find((group) => group.groupKey === selectedGroupKey) ?? null;
  const selectedMembers = useMemo(
    () => selectedGroup ? sortMembers(selectedGroup.members, memberSortKey, memberSortDirection) : [],
    [memberSortDirection, memberSortKey, selectedGroup],
  );
  const legacyRowCount = groups.reduce(
    (sum, group) => sum + group.members.filter((member) => member.isLegacy).length,
    0,
  );
  const momentumRowCount = Math.max(0, rows.length - legacyRowCount);
  const comparisonOnlyRowCount = groups.reduce(
    (sum, group) => sum + group.members.filter((member) => (
      !member.isLegacy
      && member.modelVersion !== "industry_momentum_leadership_v1"
    )).length,
    0,
  );
  const modelVersions = Array.from(new Set(groups.map((group) => group.modelVersion).filter(Boolean)));
  const scannedAt = rows[0]?.scanned_at || snapshotMeta?.scanned_at || null;
  const scannedAtLabel = scannedAt ? formatDateTime(scannedAt) : null;

  useEffect(() => {
    if (!filteredGroups.length) {
      setSelectedGroupKey(null);
      return;
    }
    const isMobile = typeof window !== "undefined" && window.matchMedia("(max-width: 720px)").matches;
    if (!selectedGroupKey && !isMobile) {
      setSelectedGroupKey(filteredGroups[0].groupKey);
      return;
    }
    if (selectedGroupKey && !filteredGroups.some((group) => group.groupKey === selectedGroupKey)) {
      setSelectedGroupKey(null);
    }
  }, [filteredGroups, selectedGroupKey]);

  function selectGroup(groupKey: string) {
    const isMobile = typeof window !== "undefined" && window.matchMedia("(max-width: 720px)").matches;
    setSelectedGroupKey((current) => (publicControls && isMobile && current === groupKey ? null : groupKey));
    if (publicControls || !isMobile) return;
    window.requestAnimationFrame(() => detailSectionRef.current?.scrollIntoView({ behavior: "smooth", block: "start" }));
  }

  function handleGroupSort(nextKey: RsGroupSortKey) {
    if (nextKey === groupSortKey) {
      setGroupSortDirection((current) => (current === "desc" ? "asc" : "desc"));
      return;
    }
    setGroupSortKey(nextKey);
    setGroupSortDirection(nextKey === "industry" || nextKey === "leader" ? "asc" : "desc");
  }

  function handleMemberSort(nextKey: RsMemberSortKey) {
    if (nextKey === memberSortKey) {
      setMemberSortDirection((current) => (current === "desc" ? "asc" : "desc"));
      return;
    }
    setMemberSortKey(nextKey);
    setMemberSortDirection(nextKey === "name" ? "asc" : "desc");
  }

  const groupSortLabels = sortDirectionLabels(groupSortKey, groupSortDirection);
  const mobileSortControls = (
    <div className="rs-mobile-sort-controls" aria-label="업종 모멘텀 정렬">
      <label>
        <span>정렬 기준</span>
        <select
          value={groupSortKey}
          aria-label="업종 모멘텀 정렬 기준"
          onChange={(event) => handleGroupSort(event.target.value as RsGroupSortKey)}
        >
          <option value="momentum">업종 모멘텀</option>
          <option value="leadership">주도력</option>
          <option value="return20">업종 20일 수익률</option>
          <option value="return60">업종 60일 수익률</option>
          <option value="breadth">상승종목비율</option>
          <option value="volume">상대거래량</option>
          <option value="confidence">신뢰도</option>
          <option value="industry">업종명</option>
          <option value="leader">주도주</option>
        </select>
      </label>
      <button
        type="button"
        aria-label={groupSortLabels.action}
        onClick={() => setGroupSortDirection((current) => (current === "desc" ? "asc" : "desc"))}
      >
        {groupSortLabels.current}
      </button>
    </div>
  );

  const dataStatus = (
    <p className={`rs-data-status${momentumRowCount > 0 ? " is-applied" : " is-unavailable"}`} role="status">
      {momentumRowCount === 0
        ? "기존 산식 · 저장된 RS 점수를 표시하며 화면에서 다시 계산하지 않습니다."
        : comparisonOnlyRowCount > 0
          ? `검증 전 비교 지표 ${formatInteger(comparisonOnlyRowCount)}종목 · 추천 순위는 기존 RS 유지`
        : legacyRowCount > 0
          ? `업종 모멘텀 ${formatInteger(momentumRowCount)}종목 · 기존 산식 ${formatInteger(legacyRowCount)}종목`
          : `${modelVersions.join(", ") || "industry_momentum_leadership_v1"} · 업종 60% + 종목 주도력 40%`}
    </p>
  );

  if (isLoading) {
    return (
      <Panel title="" hideHeader className="rs-page-panel">
        <div className="rs-loading-shell" role="status" aria-live="polite">
          <strong>업종 모멘텀 데이터를 불러오는 중입니다.</strong>
        </div>
      </Panel>
    );
  }

  if (!rows.length) {
    return (
      <Panel title="" hideHeader className="rs-page-panel">
        <EmptyState title="표시할 업종 모멘텀 데이터가 없습니다" description="현재 스냅샷에 분석 결과가 없습니다." />
      </Panel>
    );
  }

  return (
    <Panel title="" hideHeader className="rs-page-panel">
      <section className="rs-board-shell">
        {publicControls ? (
          <PublicControlShell
            className="rs-public-control-shell"
            search={(
              <label className="rs-search-field">
                <span>검색</span>
                <input type="search" value={search} onChange={(event) => setSearch(event.target.value)} placeholder="업종 또는 종목명 검색" />
              </label>
            )}
            meta={(
              <div className="rs-toolbar-meta">
                <PublicInfoHint
                  label="업종 모멘텀 기준"
                  detail="업종은 20·60일 수익률과 20일 상승종목비율, 주도주는 업종 내 20·60일 수익률과 상대거래량을 반영합니다. 추천·주문·수익 보장 지표가 아닙니다."
                >
                  <span>20·60일 수익률 · 상대거래량</span>
                </PublicInfoHint>
                <span>{`업종 ${formatInteger(filteredGroups.length)}개`}</span>
                {showSnapshotTimestamp && scannedAtLabel ? <span>{`스캔 ${scannedAtLabel}`}</span> : null}
              </div>
            )}
            notices={dataStatus}
            mobileSort={mobileSortControls}
          />
        ) : (
          <>
            <div className="rs-toolbar">
              <label className="rs-search-field">
                <span>검색</span>
                <input type="search" value={search} onChange={(event) => setSearch(event.target.value)} placeholder="업종 또는 종목명 검색" />
              </label>
              <div className="rs-toolbar-meta">
                <span>업종 60% · 종목 주도력 40%</span>
                <span>{`업종 ${formatInteger(filteredGroups.length)}개`}</span>
                {showSnapshotTimestamp && scannedAtLabel ? <span>{`스캔 ${scannedAtLabel}`}</span> : null}
              </div>
            </div>
            {dataStatus}
          </>
        )}

        {!publicControls ? mobileSortControls : null}

        {!filteredGroups.length ? (
          <div className="rs-empty-block">검색 조건에 맞는 업종이나 종목이 없습니다.</div>
        ) : (
          <>
            <div className="rs-section-label">
              <strong>업종 순위</strong>
              <span>업종 모멘텀과 주도주</span>
            </div>
            <div className="rs-table-shell rs-table-shell-top">
              <table className="rs-table rs-momentum-table">
                <thead>
                  <tr>
                    <th><RsTableSortButton label="업종" active={groupSortKey === "industry"} direction={groupSortDirection} onClick={() => handleGroupSort("industry")} /></th>
                    <th><RsTableSortButton label="모멘텀" active={groupSortKey === "momentum"} direction={groupSortDirection} onClick={() => handleGroupSort("momentum")} /></th>
                    <th><RsTableSortButton label="20일" active={groupSortKey === "return20"} direction={groupSortDirection} onClick={() => handleGroupSort("return20")} /></th>
                    <th><RsTableSortButton label="60일" active={groupSortKey === "return60"} direction={groupSortDirection} onClick={() => handleGroupSort("return60")} /></th>
                    <th><RsTableSortButton label="상승종목비율" active={groupSortKey === "breadth"} direction={groupSortDirection} onClick={() => handleGroupSort("breadth")} /></th>
                    <th><RsTableSortButton label="주도주" active={groupSortKey === "leader"} direction={groupSortDirection} onClick={() => handleGroupSort("leader")} /></th>
                    <th><RsTableSortButton label="주도력" active={groupSortKey === "leadership"} direction={groupSortDirection} onClick={() => handleGroupSort("leadership")} /></th>
                    <th><RsTableSortButton label="상대거래량" active={groupSortKey === "volume"} direction={groupSortDirection} onClick={() => handleGroupSort("volume")} /></th>
                    <th><RsTableSortButton label="신뢰도" active={groupSortKey === "confidence"} direction={groupSortDirection} onClick={() => handleGroupSort("confidence")} /></th>
                  </tr>
                </thead>
                <tbody>
                  {filteredGroups.map((group) => (
                    <tr
                      key={group.groupKey}
                      className={`rs-table-row${selectedGroup?.groupKey === group.groupKey ? " is-expanded" : ""}`}
                      tabIndex={0}
                      aria-selected={selectedGroup?.groupKey === group.groupKey}
                      aria-label={`${group.groupLabel} 업종 상세 보기`}
                      onClick={() => selectGroup(group.groupKey)}
                      onKeyDown={(event) => {
                        if (event.key !== "Enter" && event.key !== " ") return;
                        event.preventDefault();
                        selectGroup(group.groupKey);
                      }}
                    >
                      <td><div className="rs-table-industry"><strong>{group.groupLabel}</strong>{group.isLegacy ? <span>기존 산식</span> : null}</div></td>
                      <td className="rs-table-strength"><RsMetricHint label={group.isLegacy ? "기존 RS 점수" : "업종 모멘텀"} detail={group.isLegacy ? <p>구형 스냅샷에 저장된 업종 내 최고 RS 점수이며 화면에서 다시 계산하지 않습니다.</p> : scoreDetail("점수", groupMetric(group, "industryMomentumScore"), "20·60일 업종수익률과 상승종목비율을 합산한")}><strong>{formatScore(groupDisplayMomentum(group))}</strong></RsMetricHint></td>
                      <td className="rs-table-score"><RsMetricHint label="업종 20일 수익률" detail={returnDetail("업종 20일", groupMetric(group, "industryReturn20d"))}>{formatReturn(groupMetric(group, "industryReturn20d"))}</RsMetricHint></td>
                      <td className="rs-table-score"><RsMetricHint label="업종 60일 수익률" detail={returnDetail("업종 60일", groupMetric(group, "industryReturn60d"))}>{formatReturn(groupMetric(group, "industryReturn60d"))}</RsMetricHint></td>
                      <td className="rs-table-score"><RsMetricHint label="20일 상승종목비율" detail={<p>20일 수익률이 양수인 업종 구성 종목의 비율입니다.</p>}>{formatPercent(groupMetric(group, "industryBreadth20d"))}</RsMetricHint></td>
                      <td><div className="rs-table-stock"><strong>{group.leader.name}</strong><span>{group.leader.code}</span></div></td>
                      <td className="rs-table-strength"><RsMetricHint label="종목 주도력" detail={scoreDetail("점수", group.leader.stockLeadershipScore, "업종 내 20·60일 수익률과 상대거래량을 합산한")}><strong>{formatScore(group.leader.stockLeadershipScore ?? group.leader.rsScore)}</strong></RsMetricHint></td>
                      <td className="rs-table-score"><RsMetricHint label="상대거래량" detail={volumeDetail(group.leader)}>{formatRatio(group.leader.relativeVolumeRatio)}</RsMetricHint></td>
                      <td className="rs-table-score"><RsMetricHint label="리더 신뢰도" detail={<p>업종 표본과 주도력 차이를 반영한 리더 신뢰도입니다. 예측 확률이 아닙니다.</p>}>{formatPercent(groupMetric(group, "leaderConfidence"))}</RsMetricHint></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <div className="rs-mobile-list rs-mobile-group-list" role="list" aria-label="업종 모멘텀 요약">
              {filteredGroups.map((group) => (
                <article key={`mobile-${group.groupKey}`} className={`rs-mobile-group-row${selectedGroup?.groupKey === group.groupKey ? " is-selected" : ""}`} role="listitem">
                  <button
                    type="button"
                    className="rs-mobile-group-select rs-mobile-primary"
                    aria-expanded={selectedGroup?.groupKey === group.groupKey}
                    aria-controls={selectedGroup?.groupKey === group.groupKey ? `rs-mobile-group-${encodeURIComponent(group.groupKey)}` : undefined}
                    onClick={() => selectGroup(group.groupKey)}
                  >
                    <strong>{group.groupLabel}</strong>
                    <small>{group.isLegacy ? "기존 산식" : group.leader.name}</small>
                  </button>
                  {!publicControls ? (
                    <>
                      <span className="rs-mobile-metric"><small>{group.isLegacy ? "기존 RS" : "모멘텀"}</small><strong>{formatScore(groupDisplayMomentum(group))}</strong></span>
                      <span className="rs-mobile-metric"><small>20일</small><strong>{formatReturn(groupMetric(group, "industryReturn20d"))}</strong></span>
                      <span className="rs-mobile-metric"><small>상승비율</small><strong>{formatPercent(groupMetric(group, "industryBreadth20d"))}</strong></span>
                    </>
                  ) : null}
                  {publicControls && selectedGroup?.groupKey === group.groupKey ? (
                    <div id={`rs-mobile-group-${encodeURIComponent(group.groupKey)}`} className="rs-mobile-inline-members" role="region" aria-label={`${group.groupLabel} 주도 종목`}>
                      <ol>
                        {selectedMembers.map((member) => (
                          <li key={member.code}>
                            <a className="rs-mobile-inline-member-line" href={detailHrefBuilder({ code: member.code })}>
                              <strong>{member.name}</strong>
                              <span>{member.code}</span>
                              <small>{`20일 ${formatReturn(member.stockReturn20d)} · 거래량 ${formatRatio(member.relativeVolumeRatio)}`}</small>
                              <b aria-label={`주도력 ${formatScore(member.stockLeadershipScore ?? member.rsScore)}`}>{formatScore(member.stockLeadershipScore ?? member.rsScore)}</b>
                            </a>
                          </li>
                        ))}
                      </ol>
                      {scannerHrefBuilder ? <a className="rs-mobile-compare-link" href={scannerHrefBuilder(group.groupKey)}>{`종목검색에서 ${formatInteger(group.memberCount)}개 비교`}</a> : null}
                    </div>
                  ) : null}
                </article>
              ))}
            </div>

            {selectedGroup ? (
              <section ref={detailSectionRef} className="rs-detail-section">
                <div className="rs-section-label"><strong>업종 상세</strong><span>{selectedGroup.groupLabel}</span></div>
                <div className="rs-table-shell rs-table-shell-bottom">
                  <table className="rs-table rs-member-table">
                    <thead>
                      <tr>
                        <th>순위</th>
                        <th><RsTableSortButton label="종목" active={memberSortKey === "name"} direction={memberSortDirection} onClick={() => handleMemberSort("name")} /></th>
                        <th><RsTableSortButton label="종목 주도력" active={memberSortKey === "leadership"} direction={memberSortDirection} onClick={() => handleMemberSort("leadership")} /></th>
                        <th><RsTableSortButton label="20일 수익률" active={memberSortKey === "return20"} direction={memberSortDirection} onClick={() => handleMemberSort("return20")} /></th>
                        <th><RsTableSortButton label="60일 수익률" active={memberSortKey === "return60"} direction={memberSortDirection} onClick={() => handleMemberSort("return60")} /></th>
                        <th><RsTableSortButton label="상대거래량" active={memberSortKey === "volume"} direction={memberSortDirection} onClick={() => handleMemberSort("volume")} /></th>
                      </tr>
                    </thead>
                    <tbody>
                      {selectedMembers.map((member) => (
                        <tr key={`${selectedGroup.groupKey}-${member.code}`}>
                          <td className="rs-member-rank">{String(member.industryRank).padStart(2, "0")}</td>
                          <td><div className="rs-table-stock"><a className="rs-member-name" href={detailHrefBuilder({ code: member.code })}>{member.name}</a><span>{member.code}{member.isLeader ? " · 주도주" : ""}</span></div></td>
                          <td className="rs-member-score"><RsMetricHint label="종목 주도력" detail={scoreDetail("점수", member.stockLeadershipScore, "업종 내 20·60일 수익률과 상대거래량을 합산한")}><strong>{formatScore(member.stockLeadershipScore ?? member.rsScore)}</strong></RsMetricHint></td>
                          <td className="rs-member-score"><RsMetricHint label="종목 20일 수익률" detail={returnDetail("종목 20일", member.stockReturn20d)}>{formatReturn(member.stockReturn20d)}</RsMetricHint></td>
                          <td className="rs-member-score"><RsMetricHint label="종목 60일 수익률" detail={returnDetail("종목 60일", member.stockReturn60d)}>{formatReturn(member.stockReturn60d)}</RsMetricHint></td>
                          <td className="rs-member-score"><RsMetricHint label="상대거래량" detail={volumeDetail(member)}>{formatRatio(member.relativeVolumeRatio)}</RsMetricHint></td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </section>
            ) : null}
          </>
        )}
      </section>
    </Panel>
  );
}
