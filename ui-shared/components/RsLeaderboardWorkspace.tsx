import { useEffect, useMemo, useRef, useState } from "react";
import type { PublicSignalRow, PublicSnapshotMeta } from "../types/publicSignals";
import { buildRsGroupMembers } from "../lib/rsLeaderboard";
import type { RsFollowerEntry } from "../lib/rsLeaderboard";
import { formatDateTime, formatInteger, formatNumber } from "../utils/formatters";
import { formatPublicIndustryLabel } from "../utils/publicLabels";
import {
  DEFAULT_RS_SCORE_SETTINGS,
  clampRsWeight,
  normalizeRsScoreSettings,
  readSharedRsScoreSettings,
  writeSharedRsScoreSettings,
} from "../utils/rsScoreSettings";
import type { PublicRsScoreSettings } from "../utils/rsScoreSettings";
import { EmptyState } from "./EmptyState";
import { Panel } from "./Panel";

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

function settingSummary(settings: PublicRsScoreSettings) {
  return `갭 ${Math.round(settings.gapWeight)} / 유사도 ${Math.round(settings.similarityWeight)}`;
}

export function RsLeaderboardWorkspace({
  rows,
  snapshotMeta,
  isLoading,
  initialSearch = "",
  defaultRsSettings,
  detailHrefBuilder,
}: {
  rows: PublicSignalRow[];
  snapshotMeta?: PublicSnapshotMeta | null;
  isLoading?: boolean;
  initialSearch?: string;
  defaultRsSettings?: PublicRsScoreSettings | null;
  detailHrefBuilder: (row: Pick<PublicSignalRow, "code">) => string;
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

  useEffect(() => {
    setSearch(initialSearch);
  }, [initialSearch]);

  useEffect(() => {
    writeSharedRsScoreSettings(rsSettings);
  }, [rsSettings]);

  const groupSummaries = useMemo<RsGroupSummary[]>(() => {
    const membersByGroup = buildRsGroupMembers(rows, rsSettings);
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
  }, [rows, rsSettings]);

  const normalizedSearch = normalizeSearch(search);
  const filteredGroups = sortRsGroups(groupSummaries.filter((item) => {
    if (!normalizedSearch) return true;
    return (
      normalizeSearch(item.groupLabel).includes(normalizedSearch) ||
      normalizeSearch(item.groupKey).includes(normalizedSearch) ||
      item.members.some((member) => normalizeSearch(member.name).includes(normalizedSearch) || normalizeSearch(member.code).includes(normalizedSearch))
    );
  }), groupSortKey, groupSortDirection);
  const selectedGroup = filteredGroups.find((item) => item.groupKey === selectedGroupKey) ?? filteredGroups[0] ?? null;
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
    if (!selectedGroupKey || !filteredGroups.some((item) => item.groupKey === selectedGroupKey)) {
      setSelectedGroupKey(filteredGroups[0].groupKey);
    }
  }, [filteredGroups, selectedGroupKey]);

  const resetRsSettings = () => {
    setRsSettings((prev) => ({ ...resolvedDefaultRsSettings, panelOpen: prev.panelOpen }));
  };

  const updateRsSetting = (key: "gapWeight" | "similarityWeight", value: number) => {
    setRsSettings((prev) => ({
      ...prev,
      [key]: clampRsWeight(value),
    }));
  };

  function selectGroup(groupKey: string) {
    setSelectedGroupKey(groupKey);
    if (typeof window === "undefined" || !window.matchMedia("(max-width: 720px)").matches) return;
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

  if (isLoading) {
    return (
      <Panel title="" hideHeader className="rs-page-panel">
        <div className="rs-loading-shell" role="status" aria-live="polite">
          <strong>RS 점수를 계산하는 중입니다.</strong>
          <p>유사도와 갭만 사용해 종목별 점수를 다시 계산합니다.</p>
        </div>
      </Panel>
    );
  }

  if (!rows.length) {
    return (
      <Panel title="" hideHeader className="rs-page-panel">
        <EmptyState title="표시할 RS 데이터가 없습니다" description="현재 스냅샷에서 RS 점수를 계산할 수 없습니다." />
      </Panel>
    );
  }

  return (
    <Panel title="" hideHeader className="rs-page-panel">
      <section className="rs-board-shell">
        <div className="rs-toolbar">
          <label className="rs-search-field">
            <span>검색</span>
            <input type="search" value={search} onChange={(event) => setSearch(event.target.value)} placeholder="업종 또는 종목명 검색" />
          </label>
          <div className="rs-toolbar-meta">
            <span>{settingSummary(rsSettings)}</span>
            <span>{`업종 ${formatInteger(filteredGroups.length)}개`}</span>
            {scannedAtLabel ? <span>{`스캔 ${scannedAtLabel}`}</span> : null}
          </div>
        </div>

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
              <span>RS 산식 설정</span>
              <strong>{settingSummary(rsSettings)}</strong>
            </div>
          </summary>
          <div className="scanner-user-score-body">
            <div className="scanner-user-score-copy">
              <p>RS 점수는 갭과 유사도만 반영합니다.</p>
              <span>이 설정은 종목검색 화면과 공유됩니다.</span>
            </div>
            <div className="scanner-slider-group">
              {([
                ["gapWeight", "갭", rsSettings.gapWeight, 0, 100, 1],
                ["similarityWeight", "유사도", rsSettings.similarityWeight, 0, 100, 1],
              ] as Array<["gapWeight" | "similarityWeight", string, number, number, number, number]>).map(
                ([key, label, value, min, max, step]) => (
                  <label key={key} className="scanner-slider-row">
                    <div>
                      <strong>{label}</strong>
                      <span>{`${Math.round(value)}%`}</span>
                    </div>
                    <input
                      type="range"
                      min={min}
                      max={max}
                      step={step}
                      value={value}
                      onChange={(event) => updateRsSetting(key, Number(event.target.value || 0))}
                    />
                  </label>
                ),
              )}
            </div>
            <div className="scanner-user-score-actions">
              <button type="button" className="scanner-user-score-reset" onClick={resetRsSettings}>
                초기화
              </button>
              <span>{`배포 기본값: 갭 ${Math.round(resolvedDefaultRsSettings.gapWeight)}%, 유사도 ${Math.round(resolvedDefaultRsSettings.similarityWeight)}%`}</span>
            </div>
          </div>
        </details>

        {!filteredGroups.length ? (
          <div className="rs-empty-block">검색 조건에 맞는 업종이나 종목이 없습니다.</div>
        ) : (
          <>
            <div className="rs-section-label">
              <strong>상단 요약</strong>
              <span>업종별 상위 RS 종목</span>
            </div>
            <div className="rs-table-shell rs-table-shell-top">
              <table className="rs-table">
                <thead>
                  <tr>
                    <th><RsTableSortButton label="업종" active={groupSortKey === "industry"} direction={groupSortDirection} onClick={() => handleGroupSort("industry")} /></th>
                    <th><RsTableSortButton label="종목" active={groupSortKey === "stock"} direction={groupSortDirection} onClick={() => handleGroupSort("stock")} /></th>
                    <th><RsTableSortButton label="RS 점수" active={groupSortKey === "rs"} direction={groupSortDirection} onClick={() => handleGroupSort("rs")} /></th>
                    <th><RsTableSortButton label="갭" active={groupSortKey === "gap"} direction={groupSortDirection} onClick={() => handleGroupSort("gap")} /></th>
                    <th><RsTableSortButton label="유사도" active={groupSortKey === "similarity"} direction={groupSortDirection} onClick={() => handleGroupSort("similarity")} /></th>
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
                      <td className="rs-table-strength"><strong>{formatNumber(item.topRow.rsScore, 1)}</strong></td>
                      <td className="rs-table-gap">{formatGap(item.topRow.leaderGap)}</td>
                      <td className="rs-table-score">{formatSimilarity(item.topRow.similarityToLeader)}</td>
                      <td className="rs-table-score">{formatInteger(item.memberCount)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="rs-mobile-list rs-mobile-group-list" aria-label="업종별 RS 요약">
              {filteredGroups.map((item) => (
                <button
                  key={`mobile-${item.groupKey}`}
                  type="button"
                  className="rs-mobile-group-row"
                  aria-pressed={selectedGroup?.groupKey === item.groupKey}
                  onClick={() => selectGroup(item.groupKey)}
                >
                  <span className="rs-mobile-primary">
                    <strong>{item.groupLabel}</strong>
                    <small>{`${item.topRow.name} · ${item.topRow.code}`}</small>
                  </span>
                  <span className="rs-mobile-metric"><small>RS</small><strong>{formatNumber(item.topRow.rsScore, 1)}</strong></span>
                  <span className="rs-mobile-metric"><small>유사도</small><strong>{formatSimilarity(item.topRow.similarityToLeader) || "-"}</strong></span>
                  <span className="rs-mobile-metric"><small>종목</small><strong>{formatInteger(item.memberCount)}</strong></span>
                </button>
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
                        <th><RsTableSortButton label="RS 점수" active={memberSortKey === "rs"} direction={memberSortDirection} onClick={() => handleMemberSort("rs")} /></th>
                        <th><RsTableSortButton label="갭" active={memberSortKey === "gap"} direction={memberSortDirection} onClick={() => handleMemberSort("gap")} /></th>
                        <th><RsTableSortButton label="유사도" active={memberSortKey === "similarity"} direction={memberSortDirection} onClick={() => handleMemberSort("similarity")} /></th>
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
                          <td className="rs-member-score"><strong>{formatNumber(item.rsScore, 1)}</strong></td>
                          <td className="rs-member-score">{formatGap(item.leaderGap)}</td>
                          <td className="rs-member-score">{formatSimilarity(item.similarityToLeader)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <div className="rs-mobile-list rs-mobile-member-list" aria-label={`${selectedGroup.groupLabel} RS 종목`}>
                  {selectedMembers.map((item, index) => (
                    <a
                      key={`mobile-${selectedGroup.groupKey}-${item.code}`}
                      className="rs-mobile-member-row"
                      href={detailHrefBuilder({ code: item.code })}
                      aria-label={`${item.name} 종목 상세 보기`}
                    >
                      <span className="rs-member-rank">{String(index + 1).padStart(2, "0")}</span>
                      <span className="rs-mobile-primary"><strong>{item.name}</strong><small>{item.code}</small></span>
                      <span className="rs-mobile-metric"><small>RS</small><strong>{formatNumber(item.rsScore, 1)}</strong></span>
                      <span className="rs-mobile-context"><small>{`갭 ${formatGap(item.leaderGap) || "-"} · 유사도 ${formatSimilarity(item.similarityToLeader) || "-"}`}</small></span>
                    </a>
                  ))}
                </div>
              </section>
            ) : null}
          </>
        )}
      </section>
    </Panel>
  );
}
