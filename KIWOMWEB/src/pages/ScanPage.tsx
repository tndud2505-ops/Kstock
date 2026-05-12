import { useDeferredValue, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { fetchSnapshotMeta } from "../api/kiwoomApi";
import {
  addWatchlistItem,
  fetchAllSignals,
  fetchFilterMeta,
  fetchWatchlist,
  fetchWatchlistSignals,
  removeWatchlistItem,
} from "../api/scanApi";
import { EmptyState } from "../components/common/EmptyState";
import { Panel } from "../components/common/Panel";
import { StatusBadge } from "../components/common/StatusBadge";
import { useSelectedStockStore } from "../stores/selectedStockStore";
import type { FilterMeta, SignalRow, WatchlistSignalItem } from "../types/scan";

const PAGE_SIZE = 20;

type TabKey = "all" | "bullish" | "bearish" | "breakdown" | "watchlist";
type AddFilterKind = "pattern" | "metric" | "compare";
type NumericField =
  | "pattern_score"
  | "rs_score"
  | "similarity"
  | "gap20"
  | "gap60"
  | "pullback20"
  | "rebound20"
  | "vol_ratio"
  | "atr"
  | "total_score";

type NumericRule = {
  field: NumericField;
  operator: ">=" | ">" | "<=" | "<";
  value: number;
};

type CompareRule = {
  left: NumericField;
  operator: ">=" | ">" | "<=" | "<";
  rightMode: "field" | "value";
  right: NumericField;
  value: number | null;
};

const signalTone: Record<string, "positive" | "warning" | "danger" | "muted" | "info"> = {
  BULLISH_CANDIDATE: "positive",
  BEARISH_WATCH: "warning",
  BREAKDOWN: "danger",
  NEUTRAL: "muted",
};

const signalLabel: Record<string, string> = {
  BULLISH_CANDIDATE: "상승 가능성 높음",
  BEARISH_WATCH: "하락 주의",
  BREAKDOWN: "지지 이탈",
  NEUTRAL: "관망",
};

const maStateLabel: Record<string, string> = {
  BULLISH: "정배열",
  MIXED: "혼합",
  INSUFFICIENT: "데이터 부족",
  ERROR: "계산 오류",
};

const setupLabel: Record<string, string> = {
  breakout: "돌파",
  pullback: "눌림",
  rebound: "초기 반전",
  breakdown_follow: "이탈 추세",
  none: "관망",
};

const patternLabel: Record<string, string> = {
  EARLY_TURN: "초기 반전",
  TIGHT_BASE: "타이트 베이스",
  BREAKOUT_READY: "돌파 직전",
  UP_CHANNEL: "상승 채널",
  WEAK_MIXED: "혼합 약세",
  EXTENDED: "과열",
  NONE: "패턴 미확인",
};

const executionLabel: Record<string, string> = {
  now: "지금 가능",
  wait: "대기",
  chase_forbidden: "추격 금지",
};

const numericFieldOptions: Array<{ value: NumericField; label: string }> = [
  { value: "pattern_score", label: "패턴 점수" },
  { value: "rs_score", label: "RS 점수" },
  { value: "similarity", label: "유사도" },
  { value: "gap20", label: "20일선 이격" },
  { value: "gap60", label: "60일선 이격" },
  { value: "pullback20", label: "눌림폭" },
  { value: "rebound20", label: "반등폭" },
  { value: "vol_ratio", label: "거래량 비율" },
  { value: "atr", label: "ATR" },
  { value: "total_score", label: "종합 점수" },
];

const comparableFieldMap: Record<NumericField, NumericField[]> = {
  pattern_score: ["pattern_score", "rs_score", "similarity", "total_score"],
  rs_score: ["pattern_score", "rs_score", "similarity", "total_score"],
  similarity: ["pattern_score", "rs_score", "similarity", "total_score"],
  total_score: ["pattern_score", "rs_score", "similarity", "total_score"],
  gap20: ["gap20", "gap60"],
  gap60: ["gap20", "gap60"],
  pullback20: ["pullback20", "rebound20"],
  rebound20: ["pullback20", "rebound20"],
  vol_ratio: ["vol_ratio", "atr"],
  atr: ["vol_ratio", "atr"],
};

const emptyMeta: FilterMeta = {
  group_keys: [],
  pattern_names: [],
  signal_states: [],
  sort_options: [],
  ma_state_options: [],
  recent_ma_event_options: [],
  recent_drop_event_options: [],
  rule_field_options: [],
  rule_operator_options: [],
  within_day_options: [],
  weight_presets: {},
  filter_presets: {},
};

const addFilterKindOptions: Array<{ value: AddFilterKind; label: string }> = [
  { value: "pattern", label: "패턴 선택" },
  { value: "metric", label: "점수/수치 조건" },
  { value: "compare", label: "비교 필터 추가" },
];

function formatNumber(value: number | null | undefined, digits = 1) {
  if (value === null || value === undefined || Number.isNaN(value)) return "--";
  return new Intl.NumberFormat("ko-KR", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  }).format(value);
}

function formatInteger(value: number | null | undefined) {
  if (value === null || value === undefined || Number.isNaN(value)) return "--";
  return new Intl.NumberFormat("ko-KR", { maximumFractionDigits: 0 }).format(value);
}

function rowValue(row: SignalRow | WatchlistSignalItem, field: NumericField) {
  const value = (row as Record<string, unknown>)[field];
  return typeof value === "number" ? value : null;
}

function evaluateNumericRule(row: SignalRow | WatchlistSignalItem, rule: NumericRule | null) {
  if (!rule) return true;
  const left = rowValue(row, rule.field);
  if (left === null) return false;
  switch (rule.operator) {
    case ">=":
      return left >= rule.value;
    case ">":
      return left > rule.value;
    case "<=":
      return left <= rule.value;
    case "<":
      return left < rule.value;
    default:
      return true;
  }
}

function evaluateCompareRule(row: SignalRow | WatchlistSignalItem, rule: CompareRule | null) {
  if (!rule) return true;
  const left = rowValue(row, rule.left);
  const right = rule.rightMode === "field" ? rowValue(row, rule.right) : rule.value;
  if (left === null || right === null) return false;
  switch (rule.operator) {
    case ">=":
      return left >= right;
    case ">":
      return left > right;
    case "<=":
      return left <= right;
    case "<":
      return left < right;
    default:
      return true;
  }
}

function sortRows(rows: Array<SignalRow | WatchlistSignalItem>, sortBy: string) {
  return [...rows].sort((a, b) => {
    const left = (a as Record<string, unknown>)[sortBy];
    const right = (b as Record<string, unknown>)[sortBy];
    if (typeof left === "number" && typeof right === "number") {
      return right - left;
    }
    return String(a.name || a.code).localeCompare(String(b.name || b.code), "ko");
  });
}

function metricChipLabel(rule: NumericRule) {
  const field = numericFieldOptions.find((item) => item.value === rule.field)?.label || rule.field;
  return `${field} ${rule.operator} ${formatNumber(rule.value, 2)}`;
}

function compareChipLabel(rule: CompareRule) {
  const left = numericFieldOptions.find((item) => item.value === rule.left)?.label || rule.left;
  const right =
    rule.rightMode === "field"
      ? numericFieldOptions.find((item) => item.value === rule.right)?.label || rule.right
      : formatNumber(rule.value, 2);
  return `${left} ${rule.operator} ${right}`;
}

function patternDisplayName(value?: string | null) {
  if (!value) return "--";
  return patternLabel[value] || value;
}

export function ScanPage() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { setSelectedStock } = useSelectedStockStore();

  const [tab, setTab] = useState<TabKey>("all");
  const [search, setSearch] = useState("");
  const deferredSearch = useDeferredValue(search);
  const [sortBy, setSortBy] = useState("total_score");
  const [maState, setMaState] = useState("");
  const [tradeSetup, setTradeSetup] = useState("");
  const [executionStatus, setExecutionStatus] = useState("");
  const [pattern, setPattern] = useState("");
  const [addFilterKind, setAddFilterKind] = useState<AddFilterKind>("pattern");
  const [patternDraft, setPatternDraft] = useState("");
  const [metricDraft, setMetricDraft] = useState<NumericRule>({ field: "pattern_score", operator: ">=", value: 45 });
  const [metricRule, setMetricRule] = useState<NumericRule | null>(null);
  const [compareDraft, setCompareDraft] = useState<CompareRule>({
    left: "gap20",
    operator: ">=",
    rightMode: "field",
    right: "gap60",
    value: null,
  });
  const [compareRule, setCompareRule] = useState<CompareRule | null>(null);
  const [currentPage, setCurrentPage] = useState(1);
  const userId = "default";

  const snapshotQuery = useQuery({ queryKey: ["scan", "snapshot"], queryFn: fetchSnapshotMeta });
  const filterQuery = useQuery({ queryKey: ["scan", "filters"], queryFn: fetchFilterMeta });
  const signalsQuery = useQuery({ queryKey: ["scan", "all-signals"], queryFn: fetchAllSignals });
  const watchlistQuery = useQuery({ queryKey: ["scan", "watchlist", userId], queryFn: () => fetchWatchlist(userId) });
  const watchlistSignalsQuery = useQuery({ queryKey: ["scan", "watchlist-signals", userId], queryFn: () => fetchWatchlistSignals(userId) });

  const meta = filterQuery.data ?? emptyMeta;
  const allRows = signalsQuery.data ?? [];
  const watchlistRows = watchlistSignalsQuery.data?.items ?? [];
  const watchlistCodes = useMemo(() => new Set((watchlistQuery.data?.items ?? []).map((item) => item.code)), [watchlistQuery.data]);
  const snapshotMeta = snapshotQuery.data;
  const snapshotStale = Boolean(snapshotMeta?.snapshot_is_stale);
  const metaLoading = filterQuery.isPending || snapshotQuery.isPending;
  const resultsLoading = signalsQuery.isPending;
  const screenLoading = metaLoading || resultsLoading;
  const metaUnavailable = filterQuery.isError || snapshotQuery.isError;
  const resultsUnavailable = signalsQuery.isError;

  const watchlistMutation = useMutation({
    mutationFn: async (row: SignalRow | WatchlistSignalItem) => {
      if (watchlistCodes.has(row.code)) {
        await removeWatchlistItem(userId, row.code);
        return;
      }
      await addWatchlistItem(userId, row.code, row.name || row.code);
    },
    onSuccess: async () => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["scan", "watchlist", userId] }),
        queryClient.invalidateQueries({ queryKey: ["scan", "watchlist-signals", userId] }),
      ]);
    },
  });

  const tabs = useMemo(
    () => [
      { key: "all" as const, label: "전체 결과", count: allRows.length },
      { key: "bullish" as const, label: "상승", count: allRows.filter((row) => row.signal_state === "BULLISH_CANDIDATE").length },
      { key: "bearish" as const, label: "하락", count: allRows.filter((row) => row.signal_state === "BEARISH_WATCH").length },
      { key: "breakdown" as const, label: "이탈", count: allRows.filter((row) => row.signal_state === "BREAKDOWN").length },
      { key: "watchlist" as const, label: "관심종목", count: watchlistRows.length },
    ],
    [allRows, watchlistRows.length],
  );

  const baseRows = useMemo(() => {
    const scoped =
      tab === "watchlist"
        ? watchlistRows
        : tab === "bullish"
          ? allRows.filter((row) => row.signal_state === "BULLISH_CANDIDATE")
          : tab === "bearish"
            ? allRows.filter((row) => row.signal_state === "BEARISH_WATCH")
            : tab === "breakdown"
              ? allRows.filter((row) => row.signal_state === "BREAKDOWN")
              : allRows;

    const keyword = deferredSearch.trim().toLowerCase();
    return scoped.filter((row) => {
      if (keyword && !`${row.code} ${row.name ?? ""}`.toLowerCase().includes(keyword)) return false;
      if (pattern && (row.pattern_name || "NONE") !== pattern) return false;
      if (maState && row.ma_status !== maState) return false;
      if (tradeSetup && row.trade_plan?.trade_setup !== tradeSetup) return false;
      if (executionStatus && row.trade_plan?.execution_status !== executionStatus) return false;
      if (!evaluateNumericRule(row, metricRule)) return false;
      if (!evaluateCompareRule(row, compareRule)) return false;
      return true;
    });
  }, [allRows, compareRule, deferredSearch, executionStatus, maState, metricRule, pattern, tab, tradeSetup, watchlistRows]);

  const visibleRows = useMemo(
    () => (snapshotStale || metaUnavailable || screenLoading ? [] : sortRows(baseRows, sortBy)),
    [baseRows, metaUnavailable, screenLoading, snapshotStale, sortBy],
  );
  const totalPages = Math.max(1, Math.ceil(visibleRows.length / PAGE_SIZE));
  const safePage = Math.min(currentPage, totalPages);
  const pagedRows = visibleRows.slice((safePage - 1) * PAGE_SIZE, safePage * PAGE_SIZE);

  const activeChips = useMemo(() => {
    const chips: Array<{ key: string; label: string; clear: () => void }> = [];
    if (pattern) chips.push({ key: "pattern", label: `패턴: ${patternDisplayName(pattern)}`, clear: () => setPattern("") });
    if (maState) chips.push({ key: "maState", label: `MA 상태: ${maStateLabel[maState] || maState}`, clear: () => setMaState("") });
    if (tradeSetup) chips.push({ key: "tradeSetup", label: `매매 전략: ${setupLabel[tradeSetup] || tradeSetup}`, clear: () => setTradeSetup("") });
    if (executionStatus) chips.push({ key: "executionStatus", label: `실행 상태: ${executionLabel[executionStatus] || executionStatus}`, clear: () => setExecutionStatus("") });
    if (metricRule) chips.push({ key: "metric", label: metricChipLabel(metricRule), clear: () => setMetricRule(null) });
    if (compareRule) chips.push({ key: "compare", label: compareChipLabel(compareRule), clear: () => setCompareRule(null) });
    return chips;
  }, [compareRule, executionStatus, maState, metricRule, pattern, tradeSetup]);

  const availableAddFilterKinds = useMemo(
    () =>
      addFilterKindOptions.filter((item) => {
        if (item.value === "pattern") return !pattern;
        if (item.value === "metric") return !metricRule;
        if (item.value === "compare") return !compareRule;
        return true;
      }),
    [compareRule, metricRule, pattern],
  );

  const effectiveAddFilterKind = availableAddFilterKinds.some((item) => item.value === addFilterKind)
    ? addFilterKind
    : (availableAddFilterKinds[0]?.value ?? null);

  const compareRightOptions = useMemo(() => {
    const allowed = comparableFieldMap[compareDraft.left];
    return numericFieldOptions.filter((item) => allowed.includes(item.value));
  }, [compareDraft.left]);

  const openDetail = (row: SignalRow | WatchlistSignalItem) => {
    setSelectedStock({ code: row.code, name: row.name, source: tab === "watchlist" ? "watchlist" : "scan" });
    navigate(`/stocks/${row.code}`);
  };

  const bullishCount = allRows.filter((row) => row.signal_state === "BULLISH_CANDIDATE").length;
  const bearishCount = allRows.filter((row) => row.signal_state === "BEARISH_WATCH").length;
  const breakdownCount = allRows.filter((row) => row.signal_state === "BREAKDOWN").length;
  const signalMixLabel =
    bullishCount >= Math.max(bearishCount, breakdownCount) ? "매수 아이디어 우세" : breakdownCount > bearishCount ? "방어 우선 흐름" : "리스크 점검 우세";

  return (
    <div className="page-grid">
      <Panel title="종목 스캔 · 결과" eyebrow="Signal Workbench" className="page-main page-main-wide scan-workspace">
        {screenLoading ? (
          <div className="scan-loading-workspace" role="status" aria-live="polite">
            <strong>스캔 데이터와 필터 정보를 불러오는 중입니다.</strong>
            <p>첫 화면이 오류처럼 보이지 않도록, 현재는 결과와 조건 상태를 먼저 정리하고 있습니다.</p>
          </div>
        ) : metaUnavailable ? (
          <EmptyState
            title="필터 메타를 불러오지 못했습니다"
            description="/api/meta/filters 응답이 없어서 예전 하드코딩 필터 화면을 숨겼습니다. 서버 상태를 먼저 확인하세요."
          />
        ) : snapshotStale ? (
          <EmptyState
            title="스냅샷 재실행이 필요합니다"
            description="현재 스냅샷이 최신 유니버스보다 오래되어 결과 사용을 막았습니다. 스캔을 다시 실행한 뒤 확인하세요."
          />
        ) : (
          <>
            <p className="scan-headline-summary">
              스냅샷 {snapshotMeta?.scanned_at ? new Date(snapshotMeta.scanned_at).toLocaleString("ko-KR") : "없음"} · 표시 {formatInteger(visibleRows.length)} / 기준 {formatInteger(baseRows.length)} · 유니버스 {formatInteger(snapshotMeta?.universe_total ?? allRows.length)} · 관심 {formatInteger(watchlistRows.length)}
            </p>

            <div className="scan-inline-workbench">
              <div className="toolbar-block toolbar-block-strong">
                <div className="scan-toolbar scan-toolbar-compact">
                  <div className="control-strip scan-toolbar-main-row">
                    <div className="search-box search-box-wide">
                      <input value={search} onChange={(event) => setSearch(event.target.value)} placeholder="코드 또는 종목명 검색" />
                    </div>
                    <select className="toolbar-sort-select" value={sortBy} onChange={(event) => setSortBy(event.target.value)}>
                      {(meta.sort_options.length ? meta.sort_options : [{ value: "total_score", label: "종합 점수" }]).map((option) => (
                        <option key={option.value} value={option.value}>{option.label}</option>
                      ))}
                    </select>
                    <div className="toolbar-meta toolbar-meta-panel scan-toolbar-meta-panel">
                      <p className="result-summary">
                        <strong style={{ color: "var(--text)" }}>{formatInteger(visibleRows.length)}</strong>개 표시
                      </p>
                      <span className="filter-count">적용 조건 {activeChips.length}개</span>
                    </div>
                  </div>
                  <p className="scan-toolbar-caption">
                    페이지 {safePage}/{totalPages} · {signalMixLabel} · 상승 {formatInteger(bullishCount)} · 하락 {formatInteger(bearishCount)} · 이탈 {formatInteger(breakdownCount)}
                  </p>
                  <div className="tab-row">
                    {tabs.map((item) => (
                      <button key={item.key} type="button" className={`tab-button${tab === item.key ? " active" : ""}`} onClick={() => setTab(item.key)}>
                        {item.label} <span className="tab-button-meta">{item.count}</span>
                      </button>
                    ))}
                  </div>
                </div>
                <div className="toolbar-block-head toolbar-block-head-compact">
                  <div>
                    <span className="toolbar-label">조건 추가</span>
                    <p className="toolbar-caption">각 조건은 하나씩 선택하고 적용합니다. 적용 후에는 아래 칩만 활성 상태로 남습니다.</p>
                  </div>
                  <button
                    type="button"
                    className="soft-button"
                    onClick={() => {
                      setPattern("");
                      setPatternDraft("");
                      setMaState("");
                      setTradeSetup("");
                      setExecutionStatus("");
                      setMetricRule(null);
                      setCompareRule(null);
                    }}
                  >
                    조건 초기화
                  </button>
                </div>

                <div className="scan-filter-stack">
                  <div className="filter-grid scan-filter-grid">
                    <label>
                      MA 상태
                      <select value={maState} onChange={(event) => setMaState(event.target.value)}>
                        <option value="">전체</option>
                        {meta.ma_state_options.map((option) => (
                          <option key={option.value || "all"} value={option.value}>{option.label}</option>
                        ))}
                      </select>
                    </label>
                    <label>
                      매매 전략
                      <select value={tradeSetup} onChange={(event) => setTradeSetup(event.target.value)}>
                        <option value="">전체</option>
                        <option value="breakout">돌파</option>
                        <option value="pullback">눌림</option>
                        <option value="rebound">초기 반전</option>
                        <option value="breakdown_follow">이탈 추세</option>
                      </select>
                    </label>
                    <label>
                      실행 상태
                      <select value={executionStatus} onChange={(event) => setExecutionStatus(event.target.value)}>
                        <option value="">전체</option>
                        <option value="now">지금 가능</option>
                        <option value="wait">대기</option>
                        <option value="chase_forbidden">추격 금지</option>
                      </select>
                    </label>
                  </div>

                  <details className="scan-advanced-panel">
                    <summary>고급 필터 열기</summary>
                    <div className="scan-inline-rule-row">
                      <span className="toolbar-token-label">추가할 필터</span>
                      <div className="rule-grid metric-rule-grid">
                        {effectiveAddFilterKind ? (
                          <>
                            <select value={effectiveAddFilterKind} onChange={(event) => setAddFilterKind(event.target.value as AddFilterKind)}>
                              {availableAddFilterKinds.map((item) => (
                                <option key={item.value} value={item.value}>{item.label}</option>
                              ))}
                            </select>

                            {effectiveAddFilterKind === "pattern" ? (
                              <>
                                <select value={patternDraft} onChange={(event) => setPatternDraft(event.target.value)}>
                                  <option value="">패턴 선택</option>
                                  {meta.pattern_names.filter((item) => item !== "NONE").map((item) => (
                                    <option key={item} value={item}>{patternDisplayName(item)}</option>
                                  ))}
                                </select>
                                <button
                                  type="button"
                                  className="primary-button"
                                  onClick={() => {
                                    setPattern(patternDraft);
                                    setPatternDraft("");
                                  }}
                                  disabled={!patternDraft}
                                >
                                  적용
                                </button>
                              </>
                            ) : null}

                            {effectiveAddFilterKind === "metric" ? (
                              <>
                                <select value={metricDraft.field} onChange={(event) => setMetricDraft((prev) => ({ ...prev, field: event.target.value as NumericField }))}>
                                  {numericFieldOptions.map((item) => <option key={item.value} value={item.value}>{item.label}</option>)}
                                </select>
                                <select value={metricDraft.operator} onChange={(event) => setMetricDraft((prev) => ({ ...prev, operator: event.target.value as NumericRule["operator"] }))}>
                                  <option value=">=">이상</option>
                                  <option value=">">초과</option>
                                  <option value="<=">이하</option>
                                  <option value="<">미만</option>
                                </select>
                                <input type="number" step="0.1" value={metricDraft.value} onChange={(event) => setMetricDraft((prev) => ({ ...prev, value: Number(event.target.value || 0) }))} />
                                <button type="button" className="primary-button" onClick={() => setMetricRule(metricDraft)}>적용</button>
                              </>
                            ) : null}

                            {effectiveAddFilterKind === "compare" ? (
                              <>
                                <select
                                  value={compareDraft.left}
                                  onChange={(event) => {
                                    const nextLeft = event.target.value as NumericField;
                                    const nextRight = comparableFieldMap[nextLeft][0];
                                    setCompareDraft((prev) => ({ ...prev, left: nextLeft, rightMode: "field", right: nextRight, value: null }));
                                  }}
                                >
                                  {numericFieldOptions.map((item) => <option key={item.value} value={item.value}>{item.label}</option>)}
                                </select>
                                <select value={compareDraft.operator} onChange={(event) => setCompareDraft((prev) => ({ ...prev, operator: event.target.value as CompareRule["operator"] }))}>
                                  <option value=">=">이상</option>
                                  <option value=">">초과</option>
                                  <option value="<=">이하</option>
                                  <option value="<">미만</option>
                                </select>
                                <select value={compareDraft.right} onChange={(event) => setCompareDraft((prev) => ({ ...prev, rightMode: "field", right: event.target.value as NumericField }))}>
                                  {compareRightOptions.map((item) => <option key={item.value} value={item.value}>{item.label}</option>)}
                                </select>
                                <button
                                  type="button"
                                  className="primary-button"
                                  onClick={() => setCompareRule({ ...compareDraft, rightMode: "field", value: null })}
                                >
                                  적용
                                </button>
                              </>
                            ) : null}
                          </>
                        ) : (
                          <div className="empty-chip-hint">추가형 필터가 모두 적용되었습니다. 변경하려면 아래 칩을 눌러 먼저 해제하세요.</div>
                        )}
                      </div>
                      {effectiveAddFilterKind === "compare" ? (
                        <div className="empty-chip-hint">
                          {numericFieldOptions.find((item) => item.value === compareDraft.left)?.label}과 비교 가능한 항목만 오른쪽에 보여줍니다.
                        </div>
                      ) : null}
                    </div>
                  </details>

                  <div className="chip-stack is-inline workbench-chip-stack scan-active-chip-stack">
                    {activeChips.length ? (
                      activeChips.map((chip) => (
                        <button key={chip.key} type="button" className="active-chip active-chip-button" onClick={chip.clear}>
                          {chip.label}
                          <span aria-hidden="true">×</span>
                        </button>
                      ))
                    ) : (
                      <div className="empty-chip-hint">현재 적용 중인 조건이 없습니다.</div>
                    )}
                  </div>
                </div>
              </div>
            </div>

            {resultsUnavailable ? (
              <EmptyState title="스캔 결과를 불러오지 못했습니다" description="/api/scan/results 응답이 없어 결과 표시를 중단했습니다." />
            ) : pagedRows.length ? (
              <>
                <div className="result-list-intro">
                  <h3>목차형 결과</h3>
                  <p>먼저 종목 이름과 핵심 근거만 훑고, 필요한 항목만 상세로 들어가세요.</p>
                </div>
                <div className="result-card-list scan-directory-list">
                  {pagedRows.map((row, index) => (
                    <article key={`directory-${row.code}-${row.scanned_at || "snapshot"}`} className="result-card scan-directory-card">
                      <div className="result-card-head">
                        <div>
                          <span className="result-card-label">{index + 1 + (safePage - 1) * PAGE_SIZE}</span>
                          <button type="button" className="link-button scan-directory-name" onClick={() => openDetail(row)}>
                            {row.name || row.code}
                          </button>
                          <p className="cell-subtle">{row.code} · {row.group_key || row.group || "--"}</p>
                        </div>
                        <StatusBadge tone={signalTone[row.signal_state] || "muted"}>{signalLabel[row.signal_state] || row.signal_state}</StatusBadge>
                      </div>
                      <div className="result-card-row">
                        <span className="result-card-label">근거</span>
                        <span className="result-card-value">{patternDisplayName(row.pattern_name)} · 총점 {formatNumber(row.total_score, 1)} · RS {formatNumber(row.rs_score, 1)}</span>
                      </div>
                      <div className="result-card-row">
                        <span className="result-card-label">전략</span>
                        <span className="result-card-value">{setupLabel[row.trade_plan?.trade_setup || "none"] || row.trade_plan?.trade_setup || "--"} · {executionLabel[row.trade_plan?.execution_status || "wait"] || row.trade_plan?.execution_status || "--"}</span>
                      </div>
                      <div className="result-card-row scan-directory-actions">
                        <button type="button" className="soft-button soft-button-inline" onClick={() => openDetail(row)}>
                          상세 보기
                        </button>
                        <button
                          type="button"
                          className={`soft-button soft-button-inline${watchlistCodes.has(row.code) ? " active" : ""}`}
                          onClick={() => watchlistMutation.mutate(row)}
                          disabled={watchlistMutation.isPending}
                        >
                          {watchlistCodes.has(row.code) ? "관심 해제" : "관심 추가"}
                        </button>
                      </div>
                    </article>
                  ))}
                </div>

                <div className="table-shell result-table-shell">
                  <table className="insight-table">
                    <thead>
                      <tr>
                        <th>코드</th>
                        <th>종목명</th>
                        <th>신호</th>
                        <th>점수</th>
                        <th>전략</th>
                        <th style={{ width: 86, textAlign: "center" }}>상세</th>
                        <th style={{ width: 64, textAlign: "center" }}>관심</th>
                      </tr>
                    </thead>
                    <tbody>
                      {pagedRows.map((row) => (
                        <tr key={`${row.code}-${row.scanned_at || "snapshot"}`}>
                          <td>{row.code}</td>
                          <td>
                            <div className="cell-stack">
                              <button type="button" className="link-button" onClick={() => openDetail(row)}>
                                {row.name || row.code}
                              </button>
                              <span className="cell-subtle">{row.group_key || row.group || "--"}</span>
                            </div>
                          </td>
                          <td>
                            <div className="cell-stack">
                              <StatusBadge tone={signalTone[row.signal_state] || "muted"}>{signalLabel[row.signal_state] || row.signal_state}</StatusBadge>
                              <span className="cell-subtle">{patternDisplayName(row.pattern_name)}</span>
                            </div>
                          </td>
                          <td>
                            <div className="cell-stack">
                              <strong className="table-emphasis">총점 {formatNumber(row.total_score, 1)}</strong>
                              <span className="cell-subtle">RS {formatNumber(row.rs_score, 1)} / 패턴 {formatNumber(row.pattern_score, 1)}</span>
                            </div>
                          </td>
                          <td>
                            <div className="cell-stack">
                              <strong>{setupLabel[row.trade_plan?.trade_setup || "none"] || row.trade_plan?.trade_setup || "--"}</strong>
                              <span className="cell-subtle">{executionLabel[row.trade_plan?.execution_status || "wait"] || row.trade_plan?.execution_status || "--"}</span>
                            </div>
                          </td>
                          <td style={{ textAlign: "center" }}>
                            <button type="button" className="soft-button soft-button-inline" onClick={() => openDetail(row)}>
                              상세
                            </button>
                          </td>
                          <td style={{ textAlign: "center" }}>
                            <button
                              type="button"
                              className={`star-button${watchlistCodes.has(row.code) ? " is-active" : ""}`}
                              onClick={() => watchlistMutation.mutate(row)}
                              disabled={watchlistMutation.isPending}
                              aria-label={watchlistCodes.has(row.code) ? `${row.name || row.code} 관심종목 해제` : `${row.name || row.code} 관심종목 추가`}
                              title={watchlistCodes.has(row.code) ? "관심종목 해제" : "관심종목 추가"}
                            >
                              ★
                            </button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>

                <div className="pagination-row">
                  <button type="button" className="soft-button" disabled={safePage <= 1} onClick={() => setCurrentPage((page) => Math.max(1, page - 1))}>이전</button>
                  <div className="page-number-group">
                    {Array.from({ length: totalPages }, (_, index) => index + 1).slice(Math.max(0, safePage - 3), Math.min(totalPages, safePage + 2)).map((page) => (
                      <button key={page} type="button" className={`page-number${page === safePage ? " active" : ""}`} onClick={() => setCurrentPage(page)}>{page}</button>
                    ))}
                  </div>
                  <button type="button" className="soft-button" disabled={safePage >= totalPages} onClick={() => setCurrentPage((page) => Math.min(totalPages, page + 1))}>다음</button>
                </div>
              </>
            ) : (
              <EmptyState title="표시할 결과가 없습니다" description="조건을 조금 풀거나 다른 탭에서 다시 확인하세요." />
            )}
          </>
        )}
      </Panel>
    </div>
  );
}
