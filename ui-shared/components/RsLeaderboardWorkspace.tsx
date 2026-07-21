import { useEffect, useMemo, useState } from "react";
import type { PublicSignalRow, PublicSnapshotMeta } from "../types/publicSignals";
import { buildRsGroupMembers } from "../lib/rsLeaderboard";
import type { RsFollowerEntry } from "../lib/rsLeaderboard";
import { formatInteger, formatNumber } from "../utils/formatters";
import { formatPublicIndustryLabel } from "../utils/publicLabels";
import {
  DEFAULT_RS_SCORE_SETTINGS,
  clampRsWeight,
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

function formatScannedAt(value: string | null | undefined) {
  if (!value) return null;
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return value;
  return parsed.toLocaleString("ko-KR");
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
  detailHrefBuilder,
}: {
  rows: PublicSignalRow[];
  snapshotMeta?: PublicSnapshotMeta | null;
  isLoading?: boolean;
  initialSearch?: string;
  detailHrefBuilder: (row: Pick<PublicSignalRow, "code">) => string;
}) {
  const [search, setSearch] = useState(initialSearch);
  const [selectedGroupKey, setSelectedGroupKey] = useState<string | null>(null);
  const [rsSettings, setRsSettings] = useState<PublicRsScoreSettings>(() => readSharedRsScoreSettings());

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
  const filteredGroups = groupSummaries.filter((item) => {
    if (!normalizedSearch) return true;
    return (
      normalizeSearch(item.groupLabel).includes(normalizedSearch) ||
      normalizeSearch(item.groupKey).includes(normalizedSearch) ||
      item.members.some((member) => normalizeSearch(member.name).includes(normalizedSearch) || normalizeSearch(member.code).includes(normalizedSearch))
    );
  });
  const selectedGroup = filteredGroups.find((item) => item.groupKey === selectedGroupKey) ?? filteredGroups[0] ?? null;
  const scannedAt = rows[0]?.scanned_at || snapshotMeta?.scanned_at || null;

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
    setRsSettings((prev) => ({ ...DEFAULT_RS_SCORE_SETTINGS, panelOpen: prev.panelOpen }));
  };

  const updateRsSetting = (key: "gapWeight" | "similarityWeight", value: number) => {
    setRsSettings((prev) => ({
      ...prev,
      [key]: clampRsWeight(value),
    }));
  };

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
            {formatScannedAt(scannedAt) ? <span>{formatScannedAt(scannedAt)}</span> : null}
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
              <span>기본값은 갭 70%, 유사도 30%입니다.</span>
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
                    <th>업종</th>
                    <th>종목</th>
                    <th>RS 점수</th>
                    <th>갭</th>
                    <th>유사도</th>
                    <th>종목 수</th>
                  </tr>
                </thead>
                <tbody>
                  {filteredGroups.map((item) => (
                    <tr
                      key={item.groupKey}
                      className={`rs-table-row${selectedGroup?.groupKey === item.groupKey ? " is-expanded" : ""}`}
                      onClick={() => setSelectedGroupKey(item.groupKey)}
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
                        <strong>{formatNumber(item.topRow.rsScore, 1)}</strong>
                      </td>
                      <td className="rs-table-gap">{formatGap(item.topRow.leaderGap)}</td>
                      <td className="rs-table-score">{formatSimilarity(item.topRow.similarityToLeader)}</td>
                      <td className="rs-table-score">{formatInteger(item.memberCount)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {selectedGroup ? (
              <>
                <div className="rs-section-label">
                  <strong>하단 상세</strong>
                  <span>{selectedGroup.groupLabel}</span>
                </div>
                <div className="rs-table-shell rs-table-shell-bottom">
                  <table className="rs-table rs-member-table">
                    <thead>
                      <tr>
                        <th>순위</th>
                        <th>종목</th>
                        <th>RS 점수</th>
                        <th>갭</th>
                        <th>유사도</th>
                      </tr>
                    </thead>
                    <tbody>
                      {selectedGroup.members.map((item, index) => (
                        <tr key={`${selectedGroup.groupKey}-${item.code}`}>
                          <td className="rs-member-rank">{String(index + 1).padStart(2, "0")}</td>
                          <td>
                            <div className="rs-table-stock">
                              <a className="rs-member-name" href={detailHrefBuilder({ code: item.code })}>
                                {item.name}
                              </a>
                              <span>{item.code}</span>
                            </div>
                          </td>
                          <td className="rs-member-score">
                            <strong>{formatNumber(item.rsScore, 1)}</strong>
                          </td>
                          <td className="rs-member-score">{formatGap(item.leaderGap)}</td>
                          <td className="rs-member-score">{formatSimilarity(item.similarityToLeader)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </>
            ) : null}
          </>
        )}
      </section>
    </Panel>
  );
}
