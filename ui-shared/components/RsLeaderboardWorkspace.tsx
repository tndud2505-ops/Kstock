import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import type { PublicSignalRow, PublicSnapshotMeta } from "../types/publicSignals";
import { buildRsGroupMembers } from "../lib/rsLeaderboard";
import type { RsFollowerEntry } from "../lib/rsLeaderboard";
import { formatDateTime, formatInteger, formatNumber } from "../utils/formatters";
import { formatPublicIndustryLabel } from "../utils/publicLabels";
import {
  DEFAULT_RS_SCORE_SETTINGS,
  normalizeRsScoreSettings,
  readSharedRsScoreSettings,
  writeSharedRsScoreSettings,
} from "../utils/rsScoreSettings";
import type { PublicRsScoreSettings } from "../utils/rsScoreSettings";
import { PUBLIC_PARAMETER_SETTINGS_EVENT } from "../utils/publicParameterSettings";
import { EmptyState } from "./EmptyState";
import { Panel } from "./Panel";
import { PublicControlShell } from "./PublicControlShell";
import { PublicInfoHint } from "./PublicInfoHint";

type RsDisplayRow = RsFollowerEntry & {
  groupLabel: string;
};

type RsGroupSummary = {
  groupKey: string;
  groupLabel: string;
  memberCount: number;
  topRow: RsDisplayRow;
  members: RsDisplayRow[];
};

type RsGroupSortKey = "industry" | "stock" | "rs" | "gap" | "similarity" | "memberCount";
type RsMemberSortKey = "name" | "rs" | "gap" | "similarity";
type RsSortDirection = "asc" | "desc";

function groupSortDirectionLabels(sortKey: RsGroupSortKey, direction: RsSortDirection) {
  const textSort = sortKey === "industry" || sortKey === "stock";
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
    if (sortKey === "stock") return compareText(left.topRow.name, right.topRow.name, direction);
    if (sortKey === "similarity") {
      return compareOptionalNumber(left.topRow.similarityToLeader, right.topRow.similarityToLeader, direction)
        || compareText(left.groupLabel, right.groupLabel, "asc");
    }
    if (sortKey === "gap") {
      return compareOptionalNumber(left.topRow.leaderGap, right.topRow.leaderGap, direction)
        || compareText(left.groupLabel, right.groupLabel, "asc");
    }
    if (sortKey === "memberCount") {
      return compareOptionalNumber(left.memberCount, right.memberCount, direction)
        || compareText(left.groupLabel, right.groupLabel, "asc");
    }
    return compareOptionalNumber(left.topRow.rsScore, right.topRow.rsScore, direction)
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
  return `${formatNumber(value, 1)}p`;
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

function rsScoreDetail(row: RsDisplayRow, settings: PublicRsScoreSettings) {
  if (row.leaderGap === null || row.similarityToLeader === null) {
    return (
      <>
        <p><strong>{formatNumber(row.rsScore, 1)}점</strong>: 수집 당시 저장된 리더 추종점수입니다.</p>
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
  return (
    <>
      <p><strong>{formatNumber(row.rsScore, 1)}점</strong>{`: 20일 수익률 격차 ${formatNumber(gapComponent, 1)} × ${formatNumber(gapWeightShare * 100, 1)}% + 상관 환산 ${formatNumber(similarityComponent, 1)} × ${formatNumber(similarityWeightShare * 100, 1)}% = ${formatNumber(gapContribution + similarityContribution, 1)}점`}</p>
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
      <p><strong>{value}</strong>: 리더와 이 종목의 겹치는 일간수익률로 계산한 피어슨 상관계수입니다.</p>
      <p>차트 모양 유사도·상승확률이 아닙니다. 음수 상관은 추종점수 계산에서 0점으로 처리됩니다.</p>
    </>
  );
}

function rsMemberCountDetail(count: number) {
  return <p><strong>{formatInteger(count)}개</strong>: 현재 공통 종목군에서 이 업종의 RS 계산에 포함된 종목 수입니다.</p>;
}

function settingSummary(settings: PublicRsScoreSettings) {
  return `20일 수익률 격차 ${Math.round(settings.gapWeight)} / 일간수익률 상관 ${Math.round(settings.similarityWeight)}`;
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
  const [rsSettings, setRsSettings] = useState<PublicRsScoreSettings>(() => readSharedRsScoreSettings());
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
    ],
  );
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
    const syncSharedParameterSettings = () => setRsSettings(readSharedRsScoreSettings());
    window.addEventListener(PUBLIC_PARAMETER_SETTINGS_EVENT, syncSharedParameterSettings);
    window.addEventListener("storage", syncSharedParameterSettings);
    return () => {
      window.removeEventListener(PUBLIC_PARAMETER_SETTINGS_EVENT, syncSharedParameterSettings);
      window.removeEventListener("storage", syncSharedParameterSettings);
    };
  }, []);

  useEffect(() => {
    setSearch(initialSearch);
  }, [initialSearch]);

  useEffect(() => {
    writeSharedRsScoreSettings(rsSettings);
  }, [rsSettings]);

  const groupSummaries = useMemo<RsGroupSummary[]>(() => {
    const membersByGroup = buildRsGroupMembers(rows, effectiveRsSettings);
    return Array.from(membersByGroup.entries())
      .map(([groupKey, members]) => {
        const groupLabel = formatPublicIndustryLabel(groupKey);
        const displayMembers = members
          .map((member) => ({
            ...member,
            groupLabel,
          }))
          .sort(
            (left, right) =>
              right.rsScore - left.rsScore ||
              Number(right.similarityToLeader ?? -1) - Number(left.similarityToLeader ?? -1) ||
              left.name.localeCompare(right.name, "ko"),
          );
        const topRow = displayMembers[0];
        if (!topRow) return null;
        return {
          groupKey,
          groupLabel,
          memberCount: displayMembers.length,
          topRow,
          members: displayMembers,
        };
      })
      .filter((item): item is RsGroupSummary => Boolean(item))
      .sort((left, right) => right.topRow.rsScore - left.topRow.rsScore || left.groupLabel.localeCompare(right.groupLabel, "ko"));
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
    setGroupSortDirection(nextKey === "industry" || nextKey === "stock" ? "asc" : "desc");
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
          <option value="rs">후발 추종</option>
          <option value="gap">격차</option>
          <option value="similarity">상관</option>
          <option value="memberCount">종목 수</option>
          <option value="industry">업종명</option>
          <option value="stock">대표 종목</option>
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

  const rsSettingsPanel = (
    <details
      className="scanner-user-score-panel rs-score-panel"
      open={rsSettings.panelOpen}
      onToggle={(event) => {
        const panelOpen = event.currentTarget.open;
        setRsSettings((prev) => ({ ...prev, panelOpen }));
      }}
    >
      <summary>
        <div className="scanner-user-score-summary">
          <span>설정</span>
        </div>
      </summary>
      <div className="scanner-user-score-body">
        <PublicInfoHint label="공통 RS 기준" detail="이 기준은 종목검색과 RS 화면에서 함께 사용합니다. 원자료가 없는 종목은 기존 저장 점수를 유지합니다.">
          <span className="scanner-user-score-copy">상단 ‘기준 설정’에서 RS 산식 비중을 변경합니다.</span>
        </PublicInfoHint>
        <div className="scanner-user-score-actions">
          <span>{`현재 · 격차 ${Math.round(effectiveRsSettings.gapWeight)}% / 상관 ${Math.round(effectiveRsSettings.similarityWeight)}%`}</span>
        </div>
      </div>
    </details>
  );

  const rsDataStatus = (
    <p className={`rs-data-status${canAdjustRsFormula ? " is-applied" : " is-unavailable"}`} role="status">
      {canAdjustRsFormula
        ? `산식 원자료 ${formatInteger(rsRawComponentCount)} / ${formatInteger(rows.length)}종목 · 재계산 적용`
        : rsRawComponentCount === 0
          ? "RS 원자료가 없어 저장된 추종점수를 표시합니다. 산식 설정은 현재 결과에 적용하지 않습니다."
          : `산식 원자료 ${formatInteger(rsRawComponentCount)} / ${formatInteger(rows.length)}종목 · 일부 누락으로 저장된 추종점수를 표시합니다.`}
    </p>
  );

  if (isLoading) {
    return (
      <Panel title="" hideHeader className="rs-page-panel">
        <div className="rs-loading-shell" role="status" aria-live="polite">
          <strong>리더 추종 비교점수를 계산하는 중입니다.</strong>
          <p>리더 대비 20일 수익률 격차와 일간수익률 상관을 사용합니다.</p>
        </div>
      </Panel>
    );
  }

  if (!rows.length) {
    return (
      <Panel title="" hideHeader className="rs-page-panel">
        <EmptyState title="표시할 리더 추종 데이터가 없습니다" description="현재 스냅샷에서 비교점수를 계산할 수 없습니다." />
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
                  label="리더 추종 기준"
                  detail="리더 대비 20일 수익률 격차와 일간수익률 상관을 함께 반영합니다. 시장 대비 상대강도나 상승확률은 아닙니다."
                >
                  <span>{settingSummary(effectiveRsSettings)}</span>
                </PublicInfoHint>
                <span>{`업종 ${formatInteger(filteredGroups.length)}개`}</span>
                {showSnapshotTimestamp && scannedAtLabel ? <span>{`스캔 ${scannedAtLabel}`}</span> : null}
              </div>
            )}
            notices={rsDataStatus}
            mobileSort={mobileSortControls}
            settings={rsSettingsPanel}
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
            {rsSettingsPanel}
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
              <span>업종별 최고 추종점수 종목</span>
            </div>
            <div className="rs-table-shell rs-table-shell-top">
              <table className="rs-table">
                <thead>
                  <tr>
                    <th><RsTableSortButton label="업종" active={groupSortKey === "industry"} direction={groupSortDirection} onClick={() => handleGroupSort("industry")} /></th>
                    <th><RsTableSortButton label="종목" active={groupSortKey === "stock"} direction={groupSortDirection} onClick={() => handleGroupSort("stock")} /></th>
                    <th><RsTableSortButton label="리더 추종점수" active={groupSortKey === "rs"} direction={groupSortDirection} onClick={() => handleGroupSort("rs")} /></th>
                    <th><RsTableSortButton label="20일 수익률 격차" active={groupSortKey === "gap"} direction={groupSortDirection} onClick={() => handleGroupSort("gap")} /></th>
                    <th><RsTableSortButton label="일간수익률 상관" active={groupSortKey === "similarity"} direction={groupSortDirection} onClick={() => handleGroupSort("similarity")} /></th>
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
                          <strong>{item.topRow.name}</strong>
                          <span>{item.topRow.code}</span>
                        </div>
                      </td>
                      <td className="rs-table-strength">
                        <RsMetricHint label="리더 추종점수" detail={rsScoreDetail(item.topRow, effectiveRsSettings)}>
                          <strong>{formatNumber(item.topRow.rsScore, 1)}</strong>
                        </RsMetricHint>
                      </td>
                      <td className="rs-table-gap">
                        <RsMetricHint label="20일 수익률 격차" detail={rsGapDetail(item.topRow)}>
                          {formatGap(item.topRow.leaderGap) || "미관측"}
                        </RsMetricHint>
                      </td>
                      <td className="rs-table-score">
                        <RsMetricHint label="일간수익률 상관" detail={rsSimilarityDetail(item.topRow)}>
                          {formatSimilarity(item.topRow.similarityToLeader) || "미관측"}
                        </RsMetricHint>
                      </td>
                      <td className="rs-table-score">
                        <RsMetricHint label="종목 수" detail={rsMemberCountDetail(item.memberCount)}>
                          {formatInteger(item.memberCount)}
                        </RsMetricHint>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {publicControls ? <p className="rs-mobile-interpretation">강한 종목 순위가 아님 · 리더를 뒤따르는 정도</p> : null}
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
                    <small>{`${item.topRow.name} · ${item.topRow.code}`}</small>
                  </button>
                  {publicControls ? (
                    <>
                      <span className="rs-mobile-metric rs-mobile-follow-score">
                        <small>후발 추종</small>
                        <strong>{formatNumber(item.topRow.rsScore, 1)}</strong>
                      </span>
                      <span className="rs-mobile-compact-context">
                        {`격차 ${formatGap(item.topRow.leaderGap) || "미관측"} · 상관 ${formatSimilarity(item.topRow.similarityToLeader) || "미관측"} · ${formatInteger(item.memberCount)}종목`}
                      </span>
                      {selectedGroup?.groupKey === item.groupKey ? (
                        <div id={`rs-mobile-group-${encodeURIComponent(item.groupKey)}`} className="rs-mobile-inline-members" role="region" aria-label={`${item.groupLabel} 상위 종목`}>
                          <ol>
                            {selectedMembers.slice(0, 5).map((member) => (
                              <li key={member.code}>
                                <a href={detailHrefBuilder({ code: member.code })}><strong>{member.name}</strong><span>{member.code}</span></a>
                                <span>{formatNumber(member.rsScore, 1)}</span>
                              </li>
                            ))}
                          </ol>
                          {scannerHrefBuilder ? <a className="rs-mobile-compare-link" href={scannerHrefBuilder(item.groupKey)}>{`종목검색에서 ${formatInteger(item.memberCount)}개 비교`}</a> : null}
                        </div>
                      ) : null}
                    </>
                  ) : (
                    <>
                      <span className="rs-mobile-metric"><small>추종점수</small><RsMetricHint label="리더 추종점수" detail={rsScoreDetail(item.topRow, effectiveRsSettings)}><strong>{formatNumber(item.topRow.rsScore, 1)}</strong></RsMetricHint></span>
                      <span className="rs-mobile-metric"><small>격차</small><RsMetricHint label="20일 수익률 격차" detail={rsGapDetail(item.topRow)}><strong>{formatGap(item.topRow.leaderGap) || "미관측"}</strong></RsMetricHint></span>
                      <span className="rs-mobile-metric"><small>상관</small><RsMetricHint label="일간수익률 상관" detail={rsSimilarityDetail(item.topRow)}><strong>{formatSimilarity(item.topRow.similarityToLeader) || "미관측"}</strong></RsMetricHint></span>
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
                  <table className="rs-table rs-member-table">
                    <thead>
                      <tr>
                        <th>순위</th>
                        <th><RsTableSortButton label="종목" active={memberSortKey === "name"} direction={memberSortDirection} onClick={() => handleMemberSort("name")} /></th>
                        <th><RsTableSortButton label="리더 추종점수" active={memberSortKey === "rs"} direction={memberSortDirection} onClick={() => handleMemberSort("rs")} /></th>
                        <th><RsTableSortButton label="20일 수익률 격차" active={memberSortKey === "gap"} direction={memberSortDirection} onClick={() => handleMemberSort("gap")} /></th>
                        <th><RsTableSortButton label="일간수익률 상관" active={memberSortKey === "similarity"} direction={memberSortDirection} onClick={() => handleMemberSort("similarity")} /></th>
                      </tr>
                    </thead>
                    <tbody>
                      {selectedMembers.map((item, index) => (
                        <tr key={`${selectedGroup.groupKey}-${item.code}`}>
                          <td className="rs-member-rank">{String(index + 1).padStart(2, "0")}</td>
                          <td>
                            <div className="rs-table-stock">
                              <a className="rs-member-name" href={detailHrefBuilder({ code: item.code })}>{item.name}</a>
                              <span>{item.code}</span>
                            </div>
                          </td>
                          <td className="rs-member-score">
                            <RsMetricHint label="리더 추종점수" detail={rsScoreDetail(item, effectiveRsSettings)}><strong>{formatNumber(item.rsScore, 1)}</strong></RsMetricHint>
                          </td>
                          <td className="rs-member-score">
                            <RsMetricHint label="20일 수익률 격차" detail={rsGapDetail(item)}>{formatGap(item.leaderGap) || "미관측"}</RsMetricHint>
                          </td>
                          <td className="rs-member-score">
                            <RsMetricHint label="일간수익률 상관" detail={rsSimilarityDetail(item)}>{formatSimilarity(item.similarityToLeader) || "미관측"}</RsMetricHint>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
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
                        <strong>{item.name}</strong><small>{item.code}</small>
                      </a>
                      <span className="rs-mobile-metric">
                        <small>추종점수</small>
                        <RsMetricHint label="리더 추종점수" detail={rsScoreDetail(item, effectiveRsSettings)}><strong>{formatNumber(item.rsScore, 1)}</strong></RsMetricHint>
                      </span>
                      <span className="rs-mobile-context">
                        <RsMetricHint label="20일 수익률 격차" detail={rsGapDetail(item)}><small>{`격차 ${formatGap(item.leaderGap) || "미관측"}`}</small></RsMetricHint>
                        <RsMetricHint label="일간수익률 상관" detail={rsSimilarityDetail(item)}><small>{`상관 ${formatSimilarity(item.similarityToLeader) || "미관측"}`}</small></RsMetricHint>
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
