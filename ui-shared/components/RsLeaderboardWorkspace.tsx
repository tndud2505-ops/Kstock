import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import type { PublicSignalRow, PublicSnapshotMeta } from "../types/publicSignals";
import { buildRsGroupMembers } from "../lib/rsLeaderboard";
import type { RsFollowerEntry } from "../lib/rsLeaderboard";
import { formatDateTime, formatInteger, formatNumber } from "../utils/formatters";
import { formatPublicIndustryLabel } from "../utils/publicLabels";
import {
  DEFAULT_RS_SCORE_SETTINGS,
  normalizeRsScoreSettings,
} from "../utils/rsScoreSettings";
import type { PublicRsScoreSettings } from "../utils/rsScoreSettings";
import {
  DEFAULT_PUBLIC_PARAMETER_SETTINGS,
  PUBLIC_PARAMETER_SETTINGS_EVENT,
  readPublicParameterSettings,
} from "../utils/publicParameterSettings";
import { EmptyState } from "./EmptyState";
import { Panel } from "./Panel";
import { PublicControlShell } from "./PublicControlShell";
import { PublicInfoHint } from "./PublicInfoHint";
import { ResizableTable } from "./ResizableTable";

type RsDisplayRow = RsFollowerEntry & {
  groupLabel: string;
};

type RsGroupSummary = {
  groupKey: string;
  groupLabel: string;
  memberCount: number;
  leaderRow: RsDisplayRow;
  topFollowerRow: RsDisplayRow | null;
  members: RsDisplayRow[];
};

type RsGroupSortKey = "industry" | "leader" | "follower" | "rs" | "gap" | "similarity" | "memberCount";
type RsMemberSortKey = "name" | "rs" | "gap" | "similarity";
type RsSortDirection = "asc" | "desc";

function groupSortDirectionLabels(sortKey: RsGroupSortKey, direction: RsSortDirection) {
  const textSort = sortKey === "industry" || sortKey === "leader" || sortKey === "follower";
  if (textSort) {
    return direction === "desc"
      ? { current: "역순", action: "가나다순으로 변경" }
      : { current: "가나다순", action: "역순으로 변경" };
  }
  return direction === "desc"
    ? { current: "높은 순", action: "오름차순으로 변경" }
    : { current: "낮은 순", action: "내림차순으로 변경" };
}

function compareOptionalNumber(
  left: number | null | undefined,
  right: number | null | undefined,
  direction: RsSortDirection,
) {
  const leftValid = left !== null && left !== undefined && !Number.isNaN(left);
  const rightValid = right !== null && right !== undefined && !Number.isNaN(right);
  if (!leftValid && !rightValid) return 0;
  if (!leftValid) return 1;
  if (!rightValid) return -1;
  return direction === "asc" ? left - right : right - left;
}

function compareText(left: string, right: string, direction: RsSortDirection) {
  const compared = left.localeCompare(right, "ko");
  return direction === "asc" ? compared : -compared;
}

function sortRsGroups(rows: RsGroupSummary[], sortKey: RsGroupSortKey, direction: RsSortDirection) {
  return [...rows].sort((left, right) => {
    if (sortKey === "industry") return compareText(left.groupLabel, right.groupLabel, direction);
    if (sortKey === "leader") return compareText(left.leaderRow.name, right.leaderRow.name, direction);
    if (sortKey === "follower") {
      return compareText(left.topFollowerRow?.name || "", right.topFollowerRow?.name || "", direction);
    }
    if (sortKey === "similarity") {
      return compareOptionalNumber(left.topFollowerRow?.similarityToLeader, right.topFollowerRow?.similarityToLeader, direction)
        || compareText(left.groupLabel, right.groupLabel, "asc");
    }
    if (sortKey === "gap") {
      return compareOptionalNumber(left.topFollowerRow?.leaderGap, right.topFollowerRow?.leaderGap, direction)
        || compareText(left.groupLabel, right.groupLabel, "asc");
    }
    if (sortKey === "memberCount") {
      return compareOptionalNumber(left.memberCount, right.memberCount, direction)
        || compareText(left.groupLabel, right.groupLabel, "asc");
    }
    return compareOptionalNumber(left.topFollowerRow?.rsScore, right.topFollowerRow?.rsScore, direction)
      || compareText(left.groupLabel, right.groupLabel, "asc");
  });
}

function sortRsMembers(rows: RsDisplayRow[], sortKey: RsMemberSortKey, direction: RsSortDirection) {
  return [...rows].sort((left, right) => {
    if (sortKey === "name") return compareText(left.name, right.name, direction);
    if (sortKey === "similarity") {
      return compareOptionalNumber(left.similarityToLeader, right.similarityToLeader, direction)
        || compareText(left.name, right.name, "asc");
    }
    if (sortKey === "gap") {
      return compareOptionalNumber(left.leaderGap, right.leaderGap, direction)
        || compareText(left.name, right.name, "asc");
    }
    return compareOptionalNumber(left.rsScore, right.rsScore, direction)
      || compareText(left.name, right.name, "asc");
  });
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

function normalizeSearch(value: string) {
  return value.trim().toLowerCase().replace(/\s+/g, "");
}

function formatSimilarity(value: number | null | undefined) {
  if (value === null || value === undefined || Number.isNaN(value)) return null;
  if (Math.abs(value) <= 1) return `${formatNumber(value * 100, 0)}%`;
  return `${formatNumber(value, 0)}%`;
}

function formatGap(value: number | null | undefined) {
  if (value === null || value === undefined || Number.isNaN(value)) return null;
  if (value > 0) return `${formatNumber(value, 1)}%p 뒤처짐`;
  if (value < 0) return `${formatNumber(Math.abs(value), 1)}%p 앞섬`;
  return "0.0%p 차이 없음";
}

function clampPercent(value: number) {
  return Math.max(0, Math.min(100, value));
}

function similarityPercent(value: number | null | undefined) {
  if (value === null || value === undefined || Number.isNaN(value)) return null;
  return Math.abs(value) <= 1 ? value * 100 : value;
}

function RsMetricHint({ label, detail, children }: { label: string; detail: ReactNode; children: ReactNode }) {
  return <PublicInfoHint label={label} detail={detail}>{children}</PublicInfoHint>;
}

function readEffectiveRsSettings(defaults: PublicRsScoreSettings) {
  return readPublicParameterSettings({
    ...DEFAULT_PUBLIC_PARAMETER_SETTINGS,
    rs: defaults,
  }).rs;
}

function rsScoreDetail(row: RsDisplayRow, settings: PublicRsScoreSettings) {
  if (row.leaderGap === null || row.similarityToLeader === null) {
    return (
      <>
        <p><strong>{formatNumber(row.rsScore, 1)}점</strong>: 수집 당시 저장된 후발연동 점수입니다.</p>
        <p>현재 스냅샷에 20일 수익률 격차 원자료가 없어 화면에서 다시 계산하지 않았습니다. 시장 대비 상대강도·상승확률이 아닙니다.</p>
      </>
    );
  }
  const gap = Math.max(0, row.leaderGap || 0);
  const gapComponent = clampPercent(gap);
  const rawSimilarity = similarityPercent(row.similarityToLeader);
  const similarityComponent = rawSimilarity === null ? 0 : clampPercent(rawSimilarity);
  const totalWeight = settings.gapWeight + settings.similarityWeight;
  const gapWeightShare = totalWeight > 0 ? settings.gapWeight / totalWeight : 0;
  const similarityWeightShare = totalWeight > 0 ? settings.similarityWeight / totalWeight : 0;
  const gapContribution = gapComponent * gapWeightShare;
  const similarityContribution = similarityComponent * similarityWeightShare;
  const rawScore = gapContribution + similarityContribution;
  const displayedScore = Math.min(settings.scoreMax, rawScore);
  return (
    <>
      <p><strong>{formatNumber(row.rsScore, 1)}점</strong>{`: 리더 대비 20일 수익률 격차 ${formatNumber(gapComponent, 1)} × ${formatNumber(gapWeightShare * 100, 1)}% + 리더와의 상관 환산 ${formatNumber(similarityComponent, 1)} × ${formatNumber(similarityWeightShare * 100, 1)}% = ${formatNumber(displayedScore, 1)}점`}</p>
      {rawScore > settings.scoreMax ? <p>{`배포 기준 상한 ${formatNumber(settings.scoreMax, 1)}점을 적용했습니다.`}</p> : null}
      <p>리더보다 뒤처진 폭이 클수록 점수가 커질 수 있습니다. 시장 대비 상대강도·상승확률이 아닙니다.</p>
    </>
  );
}

function rsGapDetail(row: RsDisplayRow) {
  const value = formatGap(row.leaderGap) || "미관측";
  if (row.leaderGap === null) {
    return <p><strong>미관측</strong>: 현재 스냅샷에 리더 대비 20일 수익률 격차 원자료가 없어 다른 점수 차이로 대신 만들지 않습니다.</p>;
  }
  return (
    <>
      <p><strong>{value}</strong>: 업종 리더의 20일 수익률에서 이 종목의 20일 수익률을 뺀 격차입니다.</p>
      <p>양수는 리더보다 뒤처졌다는 뜻이며, 값이 크다고 강한 종목이라는 뜻은 아닙니다.</p>
    </>
  );
}

function rsSimilarityDetail(row: RsDisplayRow) {
  const value = formatSimilarity(row.similarityToLeader) || "미관측";
  return (
    <>
      <p><strong>{value}</strong>: 리더와 이 종목의 겹치는 일간수익률 최대 64개로 계산한 피어슨 상관계수입니다.</p>
      <p>차트 모양 유사도·상승확률이 아닙니다. 음수 상관은 후발연동 점수 계산에서 0점으로 처리됩니다.</p>
    </>
  );
}

function rsMemberCountDetail(count: number) {
  return <p><strong>{formatInteger(count)}개</strong>: 현재 공통 종목군에서 이 업종의 RS 계산에 포함된 종목 수입니다.</p>;
}

function rsLeaderDetail(row: RsDisplayRow) {
  if (row.rsValue === null) {
    return (
      <>
        <p><strong>{row.name}</strong>{row.explicitLeaderCode ? ": 공개 데이터에 명시된 리더종목입니다." : ": 구형 데이터의 리더 식별값으로 복원한 종목입니다."}</p>
        <p>현재 스냅샷에는 리더의 20일 수익률 원자료가 없어 수익률 순위를 화면에서 다시 만들지 않습니다.</p>
      </>
    );
  }
  return (
    <>
      <p><strong>{row.name}</strong>{`: 같은 업종에서 20일 수익률 ${formatNumber(row.rsValue, 1)}%로 가장 높은 리더종목입니다.`}</p>
      <p>20일 수익률이 같으면 종목코드 문자열이 큰 종목을 선택합니다.</p>
    </>
  );
}

function settingSummary(settings: PublicRsScoreSettings) {
  return `리더 대비 격차 ${Math.round(settings.gapWeight)}% · 리더와 상관 ${Math.round(settings.similarityWeight)}% · 상한 ${formatNumber(settings.scoreMax, 0)}점`;
}

export function RsLeaderboardWorkspace({
  rows,
  snapshotMeta,
  isLoading,
  initialSearch = "",
  defaultRsSettings,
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
  const [search, setSearch] = useState(initialSearch);
  const [selectedGroupKey, setSelectedGroupKey] = useState<string | null>(null);
  const detailSectionRef = useRef<HTMLElement | null>(null);
  const [groupSortKey, setGroupSortKey] = useState<RsGroupSortKey>("rs");
  const [groupSortDirection, setGroupSortDirection] = useState<RsSortDirection>("desc");
  const [memberSortKey, setMemberSortKey] = useState<RsMemberSortKey>("rs");
  const [memberSortDirection, setMemberSortDirection] = useState<RsSortDirection>("desc");
  const resolvedDefaultRsSettings = useMemo(
    () => normalizeRsScoreSettings(defaultRsSettings || DEFAULT_RS_SCORE_SETTINGS),
    [
      defaultRsSettings?.gapWeight,
      defaultRsSettings?.similarityWeight,
      defaultRsSettings?.scoreMax,
    ],
  );
  const [rsSettings, setRsSettings] = useState<PublicRsScoreSettings>(() => (
    readEffectiveRsSettings(normalizeRsScoreSettings(defaultRsSettings || DEFAULT_RS_SCORE_SETTINGS))
  ));
  const rsRawComponentCount = useMemo(
    () => rows.filter((row) => (
      typeof row.rs_gap === "number" && Number.isFinite(row.rs_gap)
      && typeof row.similarity === "number" && Number.isFinite(row.similarity)
    )).length,
    [rows],
  );
  const canAdjustRsFormula = rsRawComponentCount > 0;
  const effectiveRsSettings = canAdjustRsFormula ? rsSettings : resolvedDefaultRsSettings;

  useEffect(() => {
    const syncSharedParameterSettings = () => setRsSettings(readEffectiveRsSettings(resolvedDefaultRsSettings));
    syncSharedParameterSettings();
    window.addEventListener(PUBLIC_PARAMETER_SETTINGS_EVENT, syncSharedParameterSettings);
    window.addEventListener("storage", syncSharedParameterSettings);
    return () => {
      window.removeEventListener(PUBLIC_PARAMETER_SETTINGS_EVENT, syncSharedParameterSettings);
      window.removeEventListener("storage", syncSharedParameterSettings);
    };
  }, [resolvedDefaultRsSettings]);

  useEffect(() => {
    setSearch(initialSearch);
  }, [initialSearch]);

  const groupSummaries = useMemo<RsGroupSummary[]>(() => {
    const membersByGroup = buildRsGroupMembers(rows, effectiveRsSettings);
    const summaries: RsGroupSummary[] = [];
    for (const [groupKey, members] of membersByGroup.entries()) {
      const groupLabel = formatPublicIndustryLabel(groupKey);
      const displayMembers: RsDisplayRow[] = members.map((member) => ({
        ...member,
        groupLabel,
      }));
      const leaderRow = displayMembers.find((member) => member.code === member.leaderCode)
        ?? displayMembers.find((member) => member.leaderGap === 0)
        ?? displayMembers[0];
      if (!leaderRow) continue;
      const topFollowerRow = displayMembers
        .filter((member) => member.code !== leaderRow.code)
        .sort(
          (left, right) =>
            right.rsScore - left.rsScore ||
            Number(right.similarityToLeader ?? -1) - Number(left.similarityToLeader ?? -1) ||
            left.name.localeCompare(right.name, "ko"),
        )[0] ?? null;
      summaries.push({
        groupKey,
        groupLabel,
        memberCount: displayMembers.length,
        leaderRow,
        topFollowerRow,
        members: displayMembers,
      });
    }
    return summaries.sort(
      (left, right) => Number(right.topFollowerRow?.rsScore ?? -1) - Number(left.topFollowerRow?.rsScore ?? -1)
        || left.groupLabel.localeCompare(right.groupLabel, "ko"),
    );
  }, [effectiveRsSettings, rows]);

  const normalizedSearch = normalizeSearch(search);
  const filteredGroups = sortRsGroups(groupSummaries.filter((item) => {
    if (!normalizedSearch) return true;
    return (
      normalizeSearch(item.groupLabel).includes(normalizedSearch) ||
      normalizeSearch(item.groupKey).includes(normalizedSearch) ||
      item.members.some((member) => normalizeSearch(member.name).includes(normalizedSearch) || normalizeSearch(member.code).includes(normalizedSearch))
    );
  }), groupSortKey, groupSortDirection);
  const selectedGroup = filteredGroups.find((item) => item.groupKey === selectedGroupKey) ?? null;
  const scannedAt = rows[0]?.scanned_at || snapshotMeta?.scanned_at || null;
  const selectedMembers = useMemo(
    () => selectedGroup ? sortRsMembers(selectedGroup.members, memberSortKey, memberSortDirection) : [],
    [memberSortDirection, memberSortKey, selectedGroup],
  );
  const scannedAtLabel = scannedAt ? formatDateTime(scannedAt) : null;

  useEffect(() => {
    if (!filteredGroups.length) {
      setSelectedGroupKey(null);
      return;
    }
    const isMobileViewport = typeof window !== "undefined" && window.matchMedia("(max-width: 720px)").matches;
    if (!selectedGroupKey && !isMobileViewport) {
      setSelectedGroupKey(filteredGroups[0].groupKey);
      return;
    }
    if (selectedGroupKey && !filteredGroups.some((item) => item.groupKey === selectedGroupKey)) {
      setSelectedGroupKey(null);
    }
  }, [filteredGroups, selectedGroupKey]);

  function selectGroup(groupKey: string) {
    const isMobileViewport = typeof window !== "undefined" && window.matchMedia("(max-width: 720px)").matches;
    setSelectedGroupKey((current) => (publicControls && isMobileViewport && current === groupKey ? null : groupKey));
    if (publicControls) return;
    if (!isMobileViewport) return;
    window.requestAnimationFrame(() => {
      detailSectionRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
    });
  }

  function handleGroupSort(nextKey: RsGroupSortKey) {
    if (nextKey === groupSortKey) {
      setGroupSortDirection((current) => (current === "desc" ? "asc" : "desc"));
      return;
    }
    setGroupSortKey(nextKey);
    setGroupSortDirection(nextKey === "industry" || nextKey === "leader" || nextKey === "follower" ? "asc" : "desc");
  }

  function handleMemberSort(nextKey: RsMemberSortKey) {
    if (nextKey === memberSortKey) {
      setMemberSortDirection((current) => (current === "desc" ? "asc" : "desc"));
      return;
    }
    setMemberSortKey(nextKey);
    setMemberSortDirection(nextKey === "name" ? "asc" : "desc");
  }

  const groupSortLabels = groupSortDirectionLabels(groupSortKey, groupSortDirection);
  const mobileSortControls = (
    <div className="rs-mobile-sort-controls" aria-label="RS 업종 정렬">
      <label>
        <span>정렬 기준</span>
        <select
          value={groupSortKey}
          aria-label="RS 업종 정렬 기준"
          onChange={(event) => handleGroupSort(event.target.value as RsGroupSortKey)}
        >
          <option value="rs">후발연동 점수</option>
          <option value="gap">격차</option>
          <option value="similarity">상관</option>
          <option value="memberCount">종목 수</option>
          <option value="industry">업종명</option>
          <option value="leader">리더종목</option>
          <option value="follower">최고 추종 종목</option>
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

  const rsDataStatus = (
    <p className={`rs-data-status${canAdjustRsFormula ? " is-applied" : " is-unavailable"}`} role="status">
      {canAdjustRsFormula
        ? `산식 원자료 ${formatInteger(rsRawComponentCount)} / ${formatInteger(rows.length)}종목 · 재계산 적용`
        : rsRawComponentCount === 0
          ? "RS 원자료가 없어 저장된 후발연동 점수를 표시합니다. 상단 기준 설정은 현재 결과에 적용하지 않습니다."
          : `산식 원자료 ${formatInteger(rsRawComponentCount)} / ${formatInteger(rows.length)}종목 · 일부 누락은 저장된 후발연동 점수를 표시합니다.`}
    </p>
  );

  if (isLoading) {
    return (
      <Panel title="" hideHeader className="rs-page-panel">
        <div className="rs-loading-shell" role="status" aria-live="polite">
          <strong>후발연동 점수를 계산하는 중입니다.</strong>
          <p>리더 대비 20일 수익률 격차와 리더와의 일간수익률 상관을 사용합니다.</p>
        </div>
      </Panel>
    );
  }

  if (!rows.length) {
    return (
      <Panel title="" hideHeader className="rs-page-panel">
        <EmptyState title="표시할 RS 데이터가 없습니다" description="현재 스냅샷에서 후발연동 점수를 계산할 수 없습니다." />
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
                  label="후발연동 기준"
                  detail="리더 대비 20일 수익률 격차와 리더와의 일간수익률 상관을 함께 반영합니다. 시장 대비 상대강도나 상승확률은 아닙니다."
                >
                  <span>{settingSummary(effectiveRsSettings)}</span>
                </PublicInfoHint>
                <span>{`업종 ${formatInteger(filteredGroups.length)}개`}</span>
                {showSnapshotTimestamp && scannedAtLabel ? <span>{`스캔 ${scannedAtLabel}`}</span> : null}
              </div>
            )}
            notices={rsDataStatus}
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
                <span>{settingSummary(effectiveRsSettings)}</span>
                <span>{`업종 ${formatInteger(filteredGroups.length)}개`}</span>
                {showSnapshotTimestamp && scannedAtLabel ? <span>{`스캔 ${scannedAtLabel}`}</span> : null}
              </div>
            </div>
            {rsDataStatus}
          </>
        )}

        {!publicControls ? mobileSortControls : null}

        {!filteredGroups.length ? (
          <div className="rs-empty-block">검색 조건에 맞는 업종이나 종목이 없습니다.</div>
        ) : (
          <>
            <div className="rs-section-label">
              <strong>상단 요약</strong>
              <span>업종 리더와 최고 추종 종목</span>
            </div>
            <div className="rs-table-shell rs-table-shell-top">
              <ResizableTable className="rs-table">
                <thead>
                  <tr>
                    <th><RsTableSortButton label="업종" active={groupSortKey === "industry"} direction={groupSortDirection} onClick={() => handleGroupSort("industry")} /></th>
                    <th><RsTableSortButton label="리더종목" active={groupSortKey === "leader"} direction={groupSortDirection} onClick={() => handleGroupSort("leader")} /></th>
                    <th><RsTableSortButton label="최고 추종 종목" active={groupSortKey === "follower"} direction={groupSortDirection} onClick={() => handleGroupSort("follower")} /></th>
                    <th><RsTableSortButton label="후발연동 점수" active={groupSortKey === "rs"} direction={groupSortDirection} onClick={() => handleGroupSort("rs")} /></th>
                    <th><RsTableSortButton label="리더 대비 20일 수익률 격차" active={groupSortKey === "gap"} direction={groupSortDirection} onClick={() => handleGroupSort("gap")} /></th>
                    <th><RsTableSortButton label="리더와 일간수익률 상관" active={groupSortKey === "similarity"} direction={groupSortDirection} onClick={() => handleGroupSort("similarity")} /></th>
                    <th><RsTableSortButton label="종목 수" active={groupSortKey === "memberCount"} direction={groupSortDirection} onClick={() => handleGroupSort("memberCount")} /></th>
                  </tr>
                </thead>
                <tbody>
                  {filteredGroups.map((item) => (
                    <tr
                      key={item.groupKey}
                      className={`rs-table-row${selectedGroup?.groupKey === item.groupKey ? " is-expanded" : ""}`}
                      tabIndex={0}
                      aria-selected={selectedGroup?.groupKey === item.groupKey}
                      aria-label={`${item.groupLabel} 업종 상세 보기`}
                      onClick={() => selectGroup(item.groupKey)}
                      onKeyDown={(event) => {
                        if (event.key !== "Enter" && event.key !== " ") return;
                        event.preventDefault();
                        selectGroup(item.groupKey);
                      }}
                    >
                      <td>
                        <div className="rs-table-industry">
                          <strong>{item.groupLabel}</strong>
                        </div>
                      </td>
                      <td>
                        <div className="rs-table-stock">
                          <RsMetricHint label="리더종목" detail={rsLeaderDetail(item.leaderRow)}>
                            <strong>{item.leaderRow.name}</strong>
                          </RsMetricHint>
                          <span>{item.leaderRow.code}</span>
                        </div>
                      </td>
                      <td>
                        <div className="rs-table-stock">
                          <strong>{item.topFollowerRow?.name || "없음"}</strong>
                          <span>{item.topFollowerRow?.code || "-"}</span>
                        </div>
                      </td>
                      <td className="rs-table-strength">
                        {item.topFollowerRow ? (
                          <RsMetricHint label="후발연동 점수" detail={rsScoreDetail(item.topFollowerRow, effectiveRsSettings)}>
                            <strong>{formatNumber(item.topFollowerRow.rsScore, 1)}</strong>
                          </RsMetricHint>
                        ) : "-"}
                      </td>
                      <td className="rs-table-gap">
                        {item.topFollowerRow ? (
                          <RsMetricHint label="리더 대비 20일 수익률 격차" detail={rsGapDetail(item.topFollowerRow)}>
                            {formatGap(item.topFollowerRow.leaderGap) || "미관측"}
                          </RsMetricHint>
                        ) : "-"}
                      </td>
                      <td className="rs-table-score">
                        {item.topFollowerRow ? (
                          <RsMetricHint label="리더와 일간수익률 상관" detail={rsSimilarityDetail(item.topFollowerRow)}>
                            {formatSimilarity(item.topFollowerRow.similarityToLeader) || "미관측"}
                          </RsMetricHint>
                        ) : "-"}
                      </td>
                      <td className="rs-table-score">
                        <RsMetricHint label="종목 수" detail={rsMemberCountDetail(item.memberCount)}>
                          {formatInteger(item.memberCount)}
                        </RsMetricHint>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </ResizableTable>
            </div>
            <div className="rs-mobile-list rs-mobile-group-list" role="list" aria-label="업종별 RS 요약">
              {filteredGroups.map((item) => (
                <article
                  key={`mobile-${item.groupKey}`}
                  className={`rs-mobile-group-row${selectedGroup?.groupKey === item.groupKey ? " is-selected" : ""}`}
                  role="listitem"
                >
                  <button
                    type="button"
                    className="rs-mobile-group-select rs-mobile-primary"
                    aria-expanded={selectedGroup?.groupKey === item.groupKey}
                    aria-controls={selectedGroup?.groupKey === item.groupKey ? `rs-mobile-group-${encodeURIComponent(item.groupKey)}` : undefined}
                    onClick={() => selectGroup(item.groupKey)}
                  >
                    <strong>{item.groupLabel}</strong>
                    <small>{`리더 ${item.leaderRow.name} · 최고 추종 ${item.topFollowerRow?.name || "없음"}`}</small>
                  </button>
                  {publicControls ? (
                    <>
                      {selectedGroup?.groupKey === item.groupKey ? (
                        <div id={`rs-mobile-group-${encodeURIComponent(item.groupKey)}`} className="rs-mobile-inline-members" role="region" aria-label={`${item.groupLabel} 상위 종목`}>
                          <ol>
                            {selectedMembers.map((member) => (
                              <li key={member.code}>
                                <a className="rs-mobile-inline-member-line" href={detailHrefBuilder({ code: member.code })}>
                                  <strong>{member.name}</strong>
                                  <span>{member.code}</span>
                                  <small>{`${member.code === member.leaderCode ? "리더 · " : ""}격차 ${formatGap(member.leaderGap) || "미관측"} · 상관 ${formatSimilarity(member.similarityToLeader) || "미관측"}`}</small>
                                  <b aria-label={`후발연동 점수 ${formatNumber(member.rsScore, 1)}`}>{formatNumber(member.rsScore, 1)}</b>
                                </a>
                              </li>
                            ))}
                          </ol>
                          {scannerHrefBuilder ? <a className="rs-mobile-compare-link" href={scannerHrefBuilder(item.groupKey)}>{`종목검색에서 ${formatInteger(item.memberCount)}개 비교`}</a> : null}
                        </div>
                      ) : null}
                    </>
                  ) : (
                    <>
                      <span className="rs-mobile-metric"><small>리더종목</small><strong>{item.leaderRow.name}</strong></span>
                      <span className="rs-mobile-metric"><small>최고 추종</small><strong>{item.topFollowerRow?.name || "없음"}</strong></span>
                      <span className="rs-mobile-metric"><small>후발연동</small>{item.topFollowerRow ? <RsMetricHint label="후발연동 점수" detail={rsScoreDetail(item.topFollowerRow, effectiveRsSettings)}><strong>{formatNumber(item.topFollowerRow.rsScore, 1)}</strong></RsMetricHint> : <strong>-</strong>}</span>
                      <span className="rs-mobile-metric"><small>리더 대비 격차</small>{item.topFollowerRow ? <RsMetricHint label="리더 대비 20일 수익률 격차" detail={rsGapDetail(item.topFollowerRow)}><strong>{formatGap(item.topFollowerRow.leaderGap) || "미관측"}</strong></RsMetricHint> : <strong>-</strong>}</span>
                      <span className="rs-mobile-metric"><small>리더와 상관</small>{item.topFollowerRow ? <RsMetricHint label="리더와 일간수익률 상관" detail={rsSimilarityDetail(item.topFollowerRow)}><strong>{formatSimilarity(item.topFollowerRow.similarityToLeader) || "미관측"}</strong></RsMetricHint> : <strong>-</strong>}</span>
                      <span className="rs-mobile-metric"><small>종목</small><RsMetricHint label="종목 수" detail={rsMemberCountDetail(item.memberCount)}><strong>{formatInteger(item.memberCount)}</strong></RsMetricHint></span>
                    </>
                  )}
                </article>
              ))}
            </div>

            {selectedGroup ? (
              <section ref={detailSectionRef} className="rs-detail-section">
                <div className="rs-section-label">
                  <strong>업종 상세</strong>
                  <span>{selectedGroup.groupLabel}</span>
                </div>
                <div className="rs-table-shell rs-table-shell-bottom">
                  <ResizableTable className="rs-table rs-member-table">
                    <thead>
                      <tr>
                        <th>순위</th>
                        <th><RsTableSortButton label="종목" active={memberSortKey === "name"} direction={memberSortDirection} onClick={() => handleMemberSort("name")} /></th>
                        <th><RsTableSortButton label="후발연동 점수" active={memberSortKey === "rs"} direction={memberSortDirection} onClick={() => handleMemberSort("rs")} /></th>
                        <th><RsTableSortButton label="리더 대비 20일 수익률 격차" active={memberSortKey === "gap"} direction={memberSortDirection} onClick={() => handleMemberSort("gap")} /></th>
                        <th><RsTableSortButton label="리더와 일간수익률 상관" active={memberSortKey === "similarity"} direction={memberSortDirection} onClick={() => handleMemberSort("similarity")} /></th>
                      </tr>
                    </thead>
                    <tbody>
                      {selectedMembers.map((item, index) => (
                        <tr key={`${selectedGroup.groupKey}-${item.code}`}>
                          <td className="rs-member-rank">{String(index + 1).padStart(2, "0")}</td>
                          <td>
                            <div className="rs-table-stock">
                              <a className="rs-member-name" href={detailHrefBuilder({ code: item.code })}>{item.name}</a>
                              <span>{`${item.code}${item.code === item.leaderCode ? " · 리더" : ""}`}</span>
                            </div>
                          </td>
                          <td className="rs-member-score">
                            <RsMetricHint label="후발연동 점수" detail={rsScoreDetail(item, effectiveRsSettings)}><strong>{formatNumber(item.rsScore, 1)}</strong></RsMetricHint>
                          </td>
                          <td className="rs-member-score">
                            <RsMetricHint label="리더 대비 20일 수익률 격차" detail={rsGapDetail(item)}>{formatGap(item.leaderGap) || "미관측"}</RsMetricHint>
                          </td>
                          <td className="rs-member-score">
                            <RsMetricHint label="리더와 일간수익률 상관" detail={rsSimilarityDetail(item)}>{formatSimilarity(item.similarityToLeader) || "미관측"}</RsMetricHint>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </ResizableTable>
                </div>
                {!publicControls ? <div className="rs-mobile-list rs-mobile-member-list" role="list" aria-label={`${selectedGroup.groupLabel} RS 종목`}>
                  {selectedMembers.map((item, index) => (
                    <article
                      key={`mobile-${selectedGroup.groupKey}-${item.code}`}
                      className="rs-mobile-member-row"
                      role="listitem"
                    >
                      <span className="rs-member-rank">{String(index + 1).padStart(2, "0")}</span>
                      <a className="rs-mobile-primary rs-mobile-member-link" href={detailHrefBuilder({ code: item.code })} aria-label={`${item.name} 종목 상세 보기`}>
                        <strong>{item.name}</strong><small>{`${item.code}${item.code === item.leaderCode ? " · 리더" : ""}`}</small>
                      </a>
                      <span className="rs-mobile-metric">
                        <small>후발연동</small>
                        <RsMetricHint label="후발연동 점수" detail={rsScoreDetail(item, effectiveRsSettings)}><strong>{formatNumber(item.rsScore, 1)}</strong></RsMetricHint>
                      </span>
                      <span className="rs-mobile-context">
                        <RsMetricHint label="리더 대비 20일 수익률 격차" detail={rsGapDetail(item)}><small>{`리더 대비 격차 ${formatGap(item.leaderGap) || "미관측"}`}</small></RsMetricHint>
                        <RsMetricHint label="리더와 일간수익률 상관" detail={rsSimilarityDetail(item)}><small>{`리더와 상관 ${formatSimilarity(item.similarityToLeader) || "미관측"}`}</small></RsMetricHint>
                      </span>
                    </article>
                  ))}
                </div> : null}
              </section>
            ) : null}
          </>
        )}
      </section>
    </Panel>
  );
}
