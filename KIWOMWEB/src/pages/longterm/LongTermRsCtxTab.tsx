import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { StatusBadge } from "../../components/common/StatusBadge";
import {
  deleteLongTermSharedGroup,
  replaceLongTermSharedGroupMemberships,
  updateLongTermSharedIssueMapping,
  upsertLongTermSharedGroup,
} from "../../api/longtermApi";
import type { LongTermBoard, LongTermSharedGroupNode, LongTermSharedGroupWorkspace } from "../../types/longterm";
import { formatInteger, formatNumber } from "./longtermFormatters";
import { EmptyLine, FreshnessHint, ScoreBar } from "./LongTermSharedUi";

type DrawerState =
  | { mode: "closed" }
  | { mode: "group"; groupId?: string | null; parentGroupId?: string | null }
  | { mode: "items"; groupId: string }
  | { mode: "issue"; issueId: string };

function mappingTone(value?: number | null): "positive" | "warning" | "danger" | "muted" | "info" {
  if (value == null) return "muted";
  if (value >= 85) return "positive";
  if (value >= 65) return "warning";
  return "danger";
}

function ctxTone(value?: number | null): "good" | "warn" | "risk" | "default" {
  if (value == null) return "default";
  if (value >= 70) return "good";
  if (value >= 50) return "warn";
  return "risk";
}

function issueStateTone(value?: string): "positive" | "warning" | "danger" | "muted" | "info" {
  if (value === "approved") return "positive";
  if (value === "rejected") return "danger";
  if (value === "llm_draft") return "info";
  if (value === "pending_review" || value === "suggested") return "warning";
  return "muted";
}

function issueSourceLabel(value?: string) {
  return value === "official" ? "공식" : "뉴스";
}

function stripCodeSuffix(value?: string | null) {
  const text = String(value || "").trim();
  if (!text) return "--";
  return text.replace(/\s\d{6}$/, "").trim() || text;
}

function mergeWorkspace(queryClient: ReturnType<typeof useQueryClient>, workspace: LongTermSharedGroupWorkspace) {
  queryClient.setQueryData(["longterm", "summary"], (current: LongTermBoard | undefined) =>
    current ? { ...current, shared_group_workspace: workspace } : current,
  );
  queryClient.setQueryData(["longterm", "groups"], workspace);
}

function buildGroupLabelMap(workspace?: LongTermSharedGroupWorkspace | null) {
  const labelMap = new Map<string, string>();
  (workspace?.parents || []).forEach((parent) => {
    labelMap.set(parent.group_id, parent.name);
    (parent.children || []).forEach((child) => {
      labelMap.set(child.group_id, `${parent.name} / ${child.name}`);
    });
  });
  return labelMap;
}

function findGroupById(workspace: LongTermSharedGroupWorkspace | null | undefined, groupId?: string | null) {
  if (!workspace || !groupId) return null;
  for (const parent of workspace.parents) {
    if (parent.group_id === groupId) return parent;
    const child = (parent.children || []).find((item) => item.group_id === groupId);
    if (child) return child;
  }
  return null;
}

function buildStockNameMap(board: LongTermBoard, workspace?: LongTermSharedGroupWorkspace | null) {
  const map = new Map<string, string>();
  board.candidates.forEach((candidate) => {
    map.set(candidate.code, candidate.name);
  });
  (workspace?.parents || []).forEach((parent) => {
    parent.stocks_preview.forEach((stock) => {
      map.set(stock.code, stock.name);
    });
    (parent.children || []).forEach((child) => {
      child.stocks_preview.forEach((stock) => {
        map.set(stock.code, stock.name);
      });
    });
  });
  return map;
}

function compactIssueState(value?: string) {
  if (value === "approved") return "승인";
  if (value === "rejected") return "제외";
  if (value === "pending_review") return "검토 대기";
  if (value === "llm_draft") return "LLM 초안";
  return "자동 추천";
}

function ItemNameList({
  codes,
  stockNameMap,
  onRemove,
  busy,
}: {
  codes: string[];
  stockNameMap: Map<string, string>;
  onRemove: (code: string) => void;
  busy: boolean;
}) {
  if (!codes.length) {
    return <p className="rsctx-empty-copy">아직 종목이 없습니다. `종목 추가`로 이름만 골라 넣으세요.</p>;
  }
  return (
    <ul className="rsctx-stock-list">
      {codes.map((code) => (
        <li key={code} className="rsctx-stock-row">
          <span>{stockNameMap.get(code) || "이름 없는 종목"}</span>
          <button type="button" className="soft-button" onClick={() => onRemove(code)} disabled={busy}>
            삭제
          </button>
        </li>
      ))}
    </ul>
  );
}

function IssuePreviewButtons({
  previews,
  onOpen,
}: {
  previews: LongTermSharedGroupNode["issue_summary"]["linked_issue_previews"];
  onOpen: (issueId: string) => void;
}) {
  if (!previews.length) return null;
  return (
    <div className="rsctx-issue-button-row">
      {previews.slice(0, 2).map((item) => (
        <button key={item.issue_id} type="button" className="rsctx-issue-button" onClick={() => onOpen(item.issue_id)}>
          {`${issueSourceLabel(item.source_type)} ${item.age_days != null ? `${formatNumber(item.age_days, 0)}일` : "--"}`}
        </button>
      ))}
    </div>
  );
}

export function LongTermRsCtxTab({
  board,
  freshnessStatus,
  requiresRefreshBeforeInterpretation,
}: {
  board: LongTermBoard;
  freshnessStatus?: string;
  requiresRefreshBeforeInterpretation?: boolean;
}) {
  const queryClient = useQueryClient();
  const workspace = board.shared_group_workspace;
  const upstreamResearchCtxLabel = workspace ? workspace.labels.research_ctx : null;
  const researchCtxLabel = upstreamResearchCtxLabel || "리서치 CTX";
  const executionCtxLabel = "실행 CTX(섀도우)";
  const parents = workspace?.parents || [];
  const issueCatalog = workspace?.issue_catalog || [];
  const labelMap = useMemo(() => buildGroupLabelMap(workspace), [workspace]);
  const stockNameMap = useMemo(() => buildStockNameMap(board, workspace), [board, workspace]);
  const stockCatalog = useMemo(
    () =>
      board.candidates
        .map((candidate) => ({ code: candidate.code, name: candidate.name }))
        .sort((left, right) => left.name.localeCompare(right.name, "ko")),
    [board.candidates],
  );
  const [expandedParentId, setExpandedParentId] = useState<string | null>(parents[0]?.group_id || null);
  const [expandedChildId, setExpandedChildId] = useState<string | null>(parents[0]?.children?.[0]?.group_id || null);
  const [drawer, setDrawer] = useState<DrawerState>({ mode: "closed" });
  const [groupName, setGroupName] = useState("");
  const [groupDescription, setGroupDescription] = useState("");
  const [groupParentId, setGroupParentId] = useState<string>("");
  const [itemSearch, setItemSearch] = useState("");
  const [itemCodes, setItemCodes] = useState<string[]>([]);
  const [issueGroupIds, setIssueGroupIds] = useState<string[]>([]);
  const [issueApprovedState, setIssueApprovedState] = useState("suggested");
  const [issueReason, setIssueReason] = useState("");

  const selectedGroup = useMemo(
    () => (drawer.mode === "group" ? findGroupById(workspace, drawer.groupId) : null),
    [drawer, workspace],
  );
  const selectedItemGroup = useMemo(
    () => (drawer.mode === "items" ? findGroupById(workspace, drawer.groupId) : null),
    [drawer, workspace],
  );
  const selectedIssue = useMemo(
    () => (drawer.mode === "issue" ? issueCatalog.find((item) => item.issue_id === drawer.issueId) || null : null),
    [drawer, issueCatalog],
  );

  const filteredStocks = useMemo(() => {
    const search = itemSearch.trim().toLowerCase();
    const available = stockCatalog.filter((item) => !itemCodes.includes(item.code));
    if (!search) return available.slice(0, 16);
    return available.filter((item) => item.name.toLowerCase().includes(search)).slice(0, 16);
  }, [itemCodes, itemSearch, stockCatalog]);

  useEffect(() => {
    if (!parents.length) return;
    if (expandedParentId && parents.some((item) => item.group_id === expandedParentId)) return;
    setExpandedParentId(parents[0].group_id);
  }, [expandedParentId, parents]);

  useEffect(() => {
    if (!expandedParentId) {
      setExpandedChildId(null);
      return;
    }
    const currentParent = parents.find((item) => item.group_id === expandedParentId);
    const children = currentParent?.children || [];
    if (!children.length) {
      setExpandedChildId(null);
      return;
    }
    if (expandedChildId && children.some((item) => item.group_id === expandedChildId)) return;
    setExpandedChildId(children[0].group_id);
  }, [expandedChildId, expandedParentId, parents]);

  useEffect(() => {
    if (drawer.mode !== "group") return;
    const parentId = selectedGroup?.parent_group_id || drawer.parentGroupId || "";
    setGroupName(selectedGroup?.name || "");
    setGroupDescription(selectedGroup?.description || "");
    setGroupParentId(parentId);
  }, [drawer, selectedGroup]);

  useEffect(() => {
    if (drawer.mode !== "items") return;
    setItemCodes([...(selectedItemGroup?.member_codes || [])]);
    setItemSearch("");
  }, [drawer, selectedItemGroup]);

  useEffect(() => {
    if (drawer.mode !== "issue") return;
    setIssueGroupIds(selectedIssue?.resolved_group_ids || []);
    setIssueApprovedState(selectedIssue?.approved_state || "suggested");
    setIssueReason(selectedIssue?.matched_reason || "");
  }, [drawer, selectedIssue]);

  const groupSaveMutation = useMutation({
    mutationFn: async () =>
      upsertLongTermSharedGroup({
        group_id: selectedGroup?.editable ? selectedGroup.group_id : drawer.mode === "group" ? drawer.groupId : null,
        parent_group_id: groupParentId || null,
        name: groupName,
        description: groupDescription,
      }),
    onSuccess: (result) => {
      mergeWorkspace(queryClient, result.workspace);
      setDrawer({ mode: "closed" });
    },
  });

  const groupDeleteMutation = useMutation({
    mutationFn: async (groupId: string) => deleteLongTermSharedGroup({ group_id: groupId }),
    onSuccess: (nextWorkspace) => {
      mergeWorkspace(queryClient, nextWorkspace);
      setDrawer({ mode: "closed" });
    },
  });

  const membershipMutation = useMutation({
    mutationFn: async ({ groupId, codes }: { groupId: string; codes: string[] }) =>
      replaceLongTermSharedGroupMemberships({
        group_id: groupId,
        codes,
      }),
    onSuccess: (nextWorkspace) => {
      mergeWorkspace(queryClient, nextWorkspace);
    },
  });

  const issueSaveMutation = useMutation({
    mutationFn: async () => {
      if (!selectedIssue) return workspace!;
      return updateLongTermSharedIssueMapping({
        issue_id: selectedIssue.issue_id,
        linked_group_ids: issueGroupIds,
        approved_state: issueApprovedState,
        matched_reason: issueReason,
        confidence: selectedIssue.confidence ?? null,
        source_type: selectedIssue.source_type,
        age_days: selectedIssue.age_days ?? null,
      });
    },
    onSuccess: (nextWorkspace) => {
      mergeWorkspace(queryClient, nextWorkspace);
      setDrawer({ mode: "closed" });
    },
  });

  if (!workspace) {
    return <EmptyLine title="Shared group workspace unavailable" detail="Refresh the long-term board to rebuild the integrated RS / CTX group layer." />;
  }

  const saveItemSelection = async () => {
    if (drawer.mode !== "items") return;
    await membershipMutation.mutateAsync({ groupId: drawer.groupId, codes: itemCodes });
    setDrawer({ mode: "closed" });
  };

  const removeItemFromChild = (group: LongTermSharedGroupNode, code: string) => {
    membershipMutation.mutate({
      groupId: group.group_id,
      codes: group.member_codes.filter((item) => item !== code),
    });
  };

  const toggleIssueGroup = (groupId: string) => {
    setIssueGroupIds((current) =>
      current.includes(groupId) ? current.filter((item) => item !== groupId) : [...current, groupId],
    );
  };

  const issueStateOptions = [
    { value: "suggested", label: "자동 추천" },
    { value: "pending_review", label: "검토 대기" },
    { value: "approved", label: "승인" },
    ...(issueApprovedState === "llm_draft" ? [{ value: "llm_draft", label: "LLM 초안" }] : []),
    { value: "rejected", label: "제외" },
  ];

  return (
    <section className="longterm-tab-panel">
      <div className="longterm-policy-line">
        <FreshnessHint freshnessStatus={freshnessStatus} requiresRefreshBeforeInterpretation={requiresRefreshBeforeInterpretation} />
        <StatusBadge tone="info">공용 RS / CTX 그룹</StatusBadge>
        <StatusBadge tone="warning">리서치 중심 섀도우</StatusBadge>
        <span>장기 리서치와 이슈 매핑을 한 화면에서 정리합니다.</span>
      </div>
      <div className="longterm-policy-line">
        <span>{`상위 ${formatInteger(workspace.counts.parent_count)} / 하위 ${formatInteger(workspace.counts.child_count)} / 주요 이슈 ${formatInteger(workspace.counts.issue_count)}`}</span>
        <span>{`공식 ${formatInteger(workspace.counts.official_issue_count)} / 뉴스 ${formatInteger(workspace.counts.major_news_issue_count)} / 주간 정리 대기 ${formatInteger(workspace.workflow.weekly_review_due_count)}`}</span>
      </div>
      <div className="longterm-policy-line">
        <StatusBadge tone="muted">{researchCtxLabel}</StatusBadge>
        <span>장기 업종 회복과 종목 회복을 합친 참고치입니다.</span>
        <StatusBadge tone="muted">{executionCtxLabel}</StatusBadge>
        <span>실주문 입력이 아니라 그림자 해석값입니다.</span>
      </div>

      <section className="rsctx-tree-toolbar">
        <div>
          <h2>그룹 트리</h2>
          <p>대그룹 아래에 소그룹을 두고, 소그룹 아래에 종목명만 정리합니다.</p>
        </div>
        <button type="button" className="primary-button" onClick={() => setDrawer({ mode: "group" })}>
          대그룹 추가
        </button>
      </section>

      <div className="rsctx-tree-workspace">
        {parents.map((parent) => {
          const expanded = expandedParentId === parent.group_id;
          const latestIssueAge = parent.issue_summary.latest_age_days;
          return (
            <section key={parent.group_id} className="rsctx-parent-section">
              <div className="rsctx-parent-header">
                <button
                  type="button"
                  className="rsctx-parent-toggle"
                  onClick={() => setExpandedParentId((current) => (current === parent.group_id ? null : parent.group_id))}
                >
                  <span className="rsctx-parent-toggle-mark">{expanded ? "-" : "+"}</span>
                  <div className="rsctx-parent-copy">
                    <strong>{parent.name}</strong>
                    <span>{`${formatInteger(parent.children?.length || 0)}개 소그룹 / ${formatInteger(parent.member_count)}개 종목`}</span>
                  </div>
                </button>
                <div className="rsctx-parent-actions">
                  <button type="button" className="soft-button" onClick={() => setDrawer({ mode: "group", parentGroupId: parent.group_id })}>
                    소그룹 추가
                  </button>
                  {parent.editable ? (
                    <button
                      type="button"
                      className="soft-button"
                      onClick={() => groupDeleteMutation.mutate(parent.group_id)}
                      disabled={groupDeleteMutation.isPending}
                    >
                      삭제
                    </button>
                  ) : null}
                </div>
              </div>

              <div className="rsctx-parent-summary">
                <div className="rsctx-stat-row">
                  <span>{`종목 ${formatInteger(parent.member_count)}`}</span>
                  <span>{`RS ${formatNumber(parent.rs_score, 1)}`}</span>
                  <span>{`${researchCtxLabel} ${formatNumber(parent.research_ctx_score, 1)}`}</span>
                  <span>{`${executionCtxLabel} ${formatNumber(parent.execution_ctx_score, 1)}`}</span>
                  <StatusBadge tone={mappingTone(parent.mapping_confidence_pct)}>{`매핑 ${formatNumber(parent.mapping_confidence_pct, 0)}`}</StatusBadge>
                </div>
                <div className="rsctx-inline-summary">
                  <span>{`공식 ${formatInteger(parent.issue_summary.official_count)} / 뉴스 ${formatInteger(parent.issue_summary.major_news_count)}`}</span>
                  <span>{latestIssueAge != null ? `최근 ${formatNumber(latestIssueAge, 0)}일` : "최근 이슈 없음"}</span>
                  <span>{`리더 ${stripCodeSuffix(parent.top_leader)}`}</span>
                </div>
                <IssuePreviewButtons previews={parent.issue_summary.linked_issue_previews} onOpen={(issueId) => setDrawer({ mode: "issue", issueId })} />
              </div>

              {expanded ? (
                <div className="rsctx-child-list">
                  {(parent.children || []).length ? (
                    (parent.children || []).map((child) => {
                      const childExpanded = expandedChildId === child.group_id;
                      return (
                        <section key={child.group_id} className="rsctx-child-card">
                          <div className="rsctx-child-header">
                            <button
                              type="button"
                              className="rsctx-child-toggle"
                              onClick={() => setExpandedChildId((current) => (current === child.group_id ? null : child.group_id))}
                            >
                              <span className="rsctx-child-mark">{childExpanded ? "-" : "+"}</span>
                              <div className="rsctx-child-copy">
                                <strong>{child.name}</strong>
                                <span>{`${formatInteger(child.member_count)}개 종목`}</span>
                              </div>
                            </button>
                            <div className="rsctx-child-actions">
                              <button type="button" className="soft-button" onClick={() => setDrawer({ mode: "items", groupId: child.group_id })}>
                                종목 추가
                              </button>
                              {child.editable ? (
                                <button
                                  type="button"
                                  className="soft-button"
                                  onClick={() => groupDeleteMutation.mutate(child.group_id)}
                                  disabled={groupDeleteMutation.isPending}
                                >
                                  삭제
                                </button>
                              ) : null}
                            </div>
                          </div>

                          <div className="rsctx-inline-summary">
                            <span>{`RS ${formatNumber(child.rs_score, 1)}`}</span>
                            <span>{`${researchCtxLabel} ${formatNumber(child.research_ctx_score, 1)}`}</span>
                            <span>{`${executionCtxLabel} ${formatNumber(child.execution_ctx_score, 1)}`}</span>
                            <StatusBadge tone={mappingTone(child.mapping_confidence_pct)}>{`매핑 ${formatNumber(child.mapping_confidence_pct, 0)}`}</StatusBadge>
                            <span>{`공식 ${formatInteger(child.issue_summary.official_count)} / 뉴스 ${formatInteger(child.issue_summary.major_news_count)}`}</span>
                          </div>

                          {childExpanded ? (
                            <div className="rsctx-child-body">
                              <ItemNameList
                                codes={child.member_codes}
                                stockNameMap={stockNameMap}
                                busy={membershipMutation.isPending}
                                onRemove={(code) => removeItemFromChild(child, code)}
                              />
                              <IssuePreviewButtons previews={child.issue_summary.linked_issue_previews} onOpen={(issueId) => setDrawer({ mode: "issue", issueId })} />
                            </div>
                          ) : null}
                        </section>
                      );
                    })
                  ) : (
                    <p className="rsctx-empty-copy">아직 소그룹이 없습니다. 이 대그룹 아래에 소그룹을 먼저 추가하세요.</p>
                  )}
                </div>
              ) : null}
            </section>
          );
        })}
      </div>

      {drawer.mode !== "closed" ? (
        <div className="filter-modal-shell" role="dialog" aria-modal="true">
          <button type="button" className="filter-modal-backdrop" onClick={() => setDrawer({ mode: "closed" })} aria-label="닫기" />
          <aside className="filter-drawer longterm-group-drawer">
            {drawer.mode === "group" ? (
              <>
                <div className="filter-drawer-head">
                  <div>
                    <h2>{groupParentId ? "소그룹 추가" : "대그룹 추가"}</h2>
                    <p>{groupParentId ? "선택한 대그룹 아래에 소그룹 이름만 먼저 만듭니다." : "새 대그룹 이름을 추가합니다."}</p>
                  </div>
                  <button type="button" className="soft-button" onClick={() => setDrawer({ mode: "closed" })}>
                    닫기
                  </button>
                </div>
                <div className="filter-drawer-body">
                  {groupParentId ? <div className="longterm-form-note">{`상위 대그룹: ${findGroupById(workspace, groupParentId)?.name || "--"}`}</div> : null}
                  <label className="longterm-form-field">
                    <span>{groupParentId ? "소그룹 이름" : "대그룹 이름"}</span>
                    <input value={groupName} onChange={(event) => setGroupName(event.target.value)} />
                  </label>
                </div>
                <div className="filter-drawer-foot">
                  <button type="button" className="soft-button" onClick={() => setDrawer({ mode: "closed" })}>
                    취소
                  </button>
                  <button
                    type="button"
                    className="primary-button"
                    onClick={() => groupSaveMutation.mutate()}
                    disabled={!groupName.trim() || groupSaveMutation.isPending}
                  >
                    저장
                  </button>
                </div>
              </>
            ) : null}

            {drawer.mode === "items" && selectedItemGroup ? (
              <>
                <div className="filter-drawer-head">
                  <div>
                    <h2>종목 추가</h2>
                    <p>{`${stripCodeSuffix(findGroupById(workspace, selectedItemGroup.parent_group_id)?.name)} / ${selectedItemGroup.name}`}</p>
                  </div>
                  <button type="button" className="soft-button" onClick={() => setDrawer({ mode: "closed" })}>
                    닫기
                  </button>
                </div>
                <div className="filter-drawer-body">
                  <label className="longterm-form-field">
                    <span>종목명 검색</span>
                    <input value={itemSearch} onChange={(event) => setItemSearch(event.target.value)} placeholder="종목명을 입력하세요" />
                  </label>

                  <div className="rsctx-modal-block">
                    <strong>현재 종목</strong>
                    <ItemNameList
                      codes={itemCodes}
                      stockNameMap={stockNameMap}
                      busy={membershipMutation.isPending}
                      onRemove={(code) => setItemCodes((current) => current.filter((item) => item !== code))}
                    />
                  </div>

                  <div className="rsctx-modal-block">
                    <strong>추가 후보</strong>
                    {filteredStocks.length ? (
                      <div className="rsctx-pick-list">
                        {filteredStocks.map((stock) => (
                          <button
                            key={stock.code}
                            type="button"
                            className="rsctx-pick-row"
                            onClick={() => setItemCodes((current) => [...current, stock.code])}
                          >
                            {stock.name}
                          </button>
                        ))}
                      </div>
                    ) : (
                      <p className="rsctx-empty-copy">검색된 종목이 없습니다.</p>
                    )}
                  </div>
                </div>
                <div className="filter-drawer-foot">
                  <button type="button" className="soft-button" onClick={() => setDrawer({ mode: "closed" })}>
                    취소
                  </button>
                  <button type="button" className="primary-button" onClick={saveItemSelection} disabled={membershipMutation.isPending}>
                    저장
                  </button>
                </div>
              </>
            ) : null}

            {drawer.mode === "issue" && selectedIssue ? (
              <>
                <div className="filter-drawer-head">
                  <div>
                    <h2>이슈 매핑 편집</h2>
                    <p>{`${issueSourceLabel(selectedIssue.source_type)} · ${selectedIssue.age_days != null ? `경과 ${formatNumber(selectedIssue.age_days, 0)}일` : "경과일 없음"}`}</p>
                  </div>
                  <button type="button" className="soft-button" onClick={() => setDrawer({ mode: "closed" })}>
                    닫기
                  </button>
                </div>
                <div className="filter-drawer-body">
                  <div className="rsctx-issue-focus">
                    <StatusBadge tone={issueStateTone(selectedIssue.approved_state)}>{compactIssueState(selectedIssue.approved_state)}</StatusBadge>
                    <strong>{selectedIssue.title}</strong>
                    <span>{selectedIssue.claim}</span>
                  </div>

                  <div className="rsctx-modal-block">
                    <strong>추천 그룹</strong>
                    <div className="rsctx-recommend-pills">
                      {selectedIssue.suggested_group_ids.length ? (
                        selectedIssue.suggested_group_ids.slice(0, 3).map((groupId) => {
                          const active = issueGroupIds.includes(groupId);
                          return (
                            <button
                              key={groupId}
                              type="button"
                              className={`rsctx-recommend-pill${active ? " is-active" : ""}`}
                              onClick={() => toggleIssueGroup(groupId)}
                            >
                              {labelMap.get(groupId) || groupId}
                            </button>
                          );
                        })
                      ) : (
                        <span className="rsctx-empty-copy">자동 추천이 아직 없습니다.</span>
                      )}
                    </div>
                  </div>

                  <div className="rsctx-modal-block">
                    <strong>연결할 그룹</strong>
                    <div className="rsctx-issue-tree">
                      {workspace.parents.map((parent) => (
                        <div key={parent.group_id} className="rsctx-issue-tree-parent">
                          <label className="rsctx-issue-tree-row">
                            <input
                              type="checkbox"
                              checked={issueGroupIds.includes(parent.group_id)}
                              onChange={() => toggleIssueGroup(parent.group_id)}
                            />
                            <span>{parent.name}</span>
                          </label>
                          {(parent.children || []).length ? (
                            <div className="rsctx-issue-tree-children">
                              {(parent.children || []).map((child) => (
                                <label key={child.group_id} className="rsctx-issue-tree-row is-child">
                                  <input
                                    type="checkbox"
                                    checked={issueGroupIds.includes(child.group_id)}
                                    onChange={() => toggleIssueGroup(child.group_id)}
                                  />
                                  <span>{child.name}</span>
                                </label>
                              ))}
                            </div>
                          ) : null}
                        </div>
                      ))}
                    </div>
                  </div>

                  <div className="rsctx-modal-block">
                    <strong>승인 상태</strong>
                    <div className="rsctx-state-pills">
                      {issueStateOptions.map((option) => (
                        <button
                          key={option.value}
                          type="button"
                          className={`rsctx-state-pill${issueApprovedState === option.value ? " is-active" : ""}`}
                          onClick={() => setIssueApprovedState(option.value)}
                        >
                          {option.label}
                        </button>
                      ))}
                    </div>
                  </div>

                  <details className="rsctx-detail-disclosure">
                    <summary>상세 설정</summary>
                    <div className="rsctx-detail-disclosure-body">
                      <label className="longterm-form-field">
                        <span>매핑 사유</span>
                        <textarea rows={4} value={issueReason} onChange={(event) => setIssueReason(event.target.value)} />
                      </label>
                      <div className="longterm-form-note">
                        {selectedIssue.source_url ? (
                          <a href={selectedIssue.source_url} target="_blank" rel="noreferrer">
                            원문 열기
                          </a>
                        ) : null}
                        <Link to="/longterm?diag=1&diag_section=universe-audit">롱텀 매핑 확인</Link>
                        {workspace.workflow.llm_assist_available ? <span>LLM 보조 사용 가능</span> : null}
                      </div>
                    </div>
                  </details>
                </div>
                <div className="filter-drawer-foot">
                  <div className="longterm-inline-actions">
                    {workspace.workflow.llm_assist_available ? (
                      <button type="button" className="soft-button">
                        LLM 보조
                      </button>
                    ) : null}
                  </div>
                  <div className="longterm-inline-actions">
                    <button type="button" className="soft-button" onClick={() => setDrawer({ mode: "closed" })}>
                      취소
                    </button>
                    <button type="button" className="primary-button" onClick={() => issueSaveMutation.mutate()} disabled={issueSaveMutation.isPending}>
                      저장
                    </button>
                  </div>
                </div>
              </>
            ) : null}
          </aside>
        </div>
      ) : null}
    </section>
  );
}
