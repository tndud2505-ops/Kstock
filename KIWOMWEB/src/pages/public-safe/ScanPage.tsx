import { useDeferredValue, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";
import type { CSSProperties, MouseEvent as ReactMouseEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { refreshAutoTradeScan } from "../../api/autotradeApi";
import { fetchSnapshotMeta } from "../../api/kiwoomApi";
import {
  addWatchlistItem,
  fetchAllSignals,
  fetchFilterMeta,
  fetchRsLeadLagManifest,
  fetchWatchlist,
  fetchWatchlistSignals,
  removeWatchlistItem,
} from "../../api/scanApi";
import { EmptyState } from "../../components/common/EmptyState";
import { Panel } from "../../components/common/Panel";
import { StatusBadge } from "../../components/common/StatusBadge";
import { WorkspaceMetaPanel } from "@shared/components/WorkspaceMetaPanel";
import { ScannerResultsTable } from "@shared/components/ScannerResultsTable";
import { WorkspaceSection } from "@shared/components/WorkspaceSection";
import { WorkspaceSectionHeader } from "@shared/components/WorkspaceSectionHeader";
import { WorkspaceTabBar } from "@shared/components/WorkspaceTabBar";
import { labelForEventSignalLevel, toneForEventSignalLevel } from "@shared/utils/eventSignals";
import {
  SCANNER_FILTER_HELP_MENU_LABEL,
  SCANNER_FILTER_HELP_TOPICS,
  type ScannerFilterHelpTopicId,
} from "@shared/utils/scannerFilterHelp";
import {
  buildRsDisplayScoreMap,
} from "@shared/utils/rsScoreSettings";
import type { PublicRsScoreSettings } from "@shared/utils/rsScoreSettings";
import {
  PUBLIC_PARAMETER_SETTINGS_EVENT,
  readPublicParameterSettings,
} from "@shared/utils/publicParameterSettings";
import { useSelectedStockStore } from "../../stores/selectedStockStore";
import type { FilterMeta, SignalRow, WatchlistSignalItem } from "../../types/scan";
import type { PublicSignalRow } from "@shared/types/publicSignals";
import { computeUserQualityScore, DEFAULT_QUALITY_WEIGHTS } from "@shared/utils/userScore";
import {
  addRsLeadLagRoleBonus,
  buildRsLeadLagDisplayScoreMap,
  buildRsLeadLagRoleBonusMap,
  validateRsLeadLagCompatibility,
} from "@shared/lib/rsLeadLag";
import {
  DEFAULT_RS_LEAD_LAG_SETTINGS,
  RS_LEAD_LAG_SETTINGS_EVENT,
  readRsLeadLagSettings,
  rsLeadLagSettingsFromWireDefaults,
  type RsLeadLagSettings,
} from "@shared/utils/rsLeadLagSettings";

const PAGE_SIZE = 20;

type TabKey = "all" | "bullish" | "neutral" | "bearish" | "breakdown" | "watchlist";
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

type ScannerHelpContextMenuState = {
  topicId: ScannerFilterHelpTopicId;
  x: number;
  y: number;
};

const signalTone: Record<string, "positive" | "warning" | "danger" | "muted" | "info"> = {
  BULLISH_CANDIDATE: "positive",
  BEARISH_WATCH: "warning",
  BREAKDOWN: "danger",
  NEUTRAL: "muted",
};

const signalLabel: Record<string, string> = {
  BULLISH_CANDIDATE: "상승 신호 우세",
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
  rebound: "반등",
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
  now: "검토 가능",
  wait: "대기",
  chase_forbidden: "추격 금지",
};

const eventTone: Record<string, "positive" | "warning" | "muted" | "info"> = {
  positive: "positive",
  negative: "warning",
  neutral: "muted",
};

const eventLabel: Record<string, string> = {
  positive: "호재",
  negative: "리스크",
  neutral: "중립",
};

const numericFieldOptions: Array<{ value: NumericField; label: string }> = [
  { value: "pattern_score", label: "패턴 점수" },
  { value: "rs_score", label: "선후행주 점수" },
  { value: "similarity", label: "유사도" },
  { value: "gap20", label: "20일선 이격" },
  { value: "gap60", label: "60일선 이격" },
  { value: "pullback20", label: "눌림폭" },
  { value: "rebound20", label: "반등폭" },
  { value: "vol_ratio", label: "거래량 비율" },
  { value: "atr", label: "ATR" },
  { value: "total_score", label: "종합 점수" },
];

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

function weightedCompositeScore(
  row: SignalRow | WatchlistSignalItem,
  leadLagScore: number | null | undefined,
  weights?: { rs: number; pattern: number; quality: number },
  qualityScore = row.quality_score ?? 0,
) {
  const rsWeight = Math.max(0, weights?.rs ?? 50);
  const patternWeight = Math.max(0, weights?.pattern ?? 35);
  const qualityWeight = Math.max(0, weights?.quality ?? 15);
  const candidates: Array<[number | null | undefined, number]> = [
    [leadLagScore, rsWeight],
    [row.pattern_score, patternWeight],
    [qualityScore, qualityWeight],
  ];
  const observed = candidates.filter(([value, weight]) => (
    typeof value === "number" && Number.isFinite(value) && Number.isFinite(weight) && weight > 0
  )) as Array<[number, number]>;
  const observedWeight = observed.reduce((sum, [, weight]) => sum + weight, 0);
  if (observedWeight <= 0) return row.total_score ?? 0;
  const baseScore = observed.reduce((sum, [value, weight]) => sum + value * weight, 0) / observedWeight;
  return Math.round(Math.max(0, baseScore - Math.max(0, row.anomaly_risk_penalty ?? 0)) * 10) / 10;
}

function rowValue(
  row: SignalRow | WatchlistSignalItem,
  field: NumericField,
  displayScores?: { leadLagScoreByCode?: Map<string, number>; legacyRsScoreByCode?: Map<string, number>; totalScoreByCode?: Map<string, number> },
) {
  if (field === "rs_score") {
    const value = displayScores?.leadLagScoreByCode?.get(row.code) ?? displayScores?.legacyRsScoreByCode?.get(row.code);
    return typeof value === "number" ? value : null;
  }
  if (field === "total_score") {
    const value = displayScores?.totalScoreByCode?.get(row.code) ?? row.total_score;
    return typeof value === "number" ? value : null;
  }
  const value = (row as Record<string, unknown>)[field];
  return typeof value === "number" ? value : null;
}

function evaluateNumericRule(
  row: SignalRow | WatchlistSignalItem,
  rule: NumericRule | null,
  displayScores?: { leadLagScoreByCode?: Map<string, number>; legacyRsScoreByCode?: Map<string, number>; totalScoreByCode?: Map<string, number> },
) {
  if (!rule) return true;
  const left = rowValue(row, rule.field, displayScores);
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

function sortRows(
  rows: Array<SignalRow | WatchlistSignalItem>,
  sortBy: string,
  displayScores?: { leadLagScoreByCode?: Map<string, number>; legacyRsScoreByCode?: Map<string, number>; totalScoreByCode?: Map<string, number> },
) {
  return [...rows].sort((a, b) => {
    if (sortBy === "rs_score" || sortBy === "total_score") {
      const left = rowValue(a, sortBy, displayScores);
      const right = rowValue(b, sortBy, displayScores);
      if (typeof left === "number" && typeof right === "number") return right - left;
      return a.code.localeCompare(b.code);
    }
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

function patternDisplayName(value?: string | null) {
  if (!value) return "--";
  return patternLabel[value] || value;
}

function formatEventTime(value?: string | null) {
  if (!value) return "시간 정보 없음";
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return value;
  return parsed.toLocaleString("ko-KR");
}

function getRowPattern(row: Pick<SignalRow, "pattern" | "pattern_name">) {
  return row.pattern_name || row.pattern || "NONE";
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
  const [metricDraft, setMetricDraft] = useState<NumericRule>({ field: "pattern_score", operator: ">=", value: 45 });
  const [metricRule, setMetricRule] = useState<NumericRule | null>(null);
  const [helpMenu, setHelpMenu] = useState<ScannerHelpContextMenuState | null>(null);
  const [activeHelpTopic, setActiveHelpTopic] = useState<ScannerFilterHelpTopicId | null>(null);
  const [currentPage, setCurrentPage] = useState(1);
  const [rsSettings, setRsSettings] = useState<PublicRsScoreSettings>(
    () => readPublicParameterSettings().rs,
  );
  const [rsLeadLagSettings, setRsLeadLagSettings] = useState<RsLeadLagSettings>(
    () => readRsLeadLagSettings(DEFAULT_RS_LEAD_LAG_SETTINGS),
  );
  const userId = "default";

  const snapshotQuery = useQuery({ queryKey: ["scan", "snapshot"], queryFn: fetchSnapshotMeta });
  const filterQuery = useQuery({ queryKey: ["scan", "filters"], queryFn: fetchFilterMeta });
  const signalsQuery = useQuery({ queryKey: ["scan", "all-signals"], queryFn: fetchAllSignals });
  const rsLeadLagQuery = useQuery({
    queryKey: ["scan", "rs", "lead-lag", "manifest"],
    queryFn: fetchRsLeadLagManifest,
    retry: false,
  });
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
  const hasSnapshot = Boolean(snapshotMeta?.scanned_at);
  const [bootstrapScanAttempted, setBootstrapScanAttempted] = useState(false);
  const rsDisplayScoreByCode = useMemo(
    () => buildRsDisplayScoreMap(allRows as PublicSignalRow[], rsSettings),
    [allRows, rsSettings],
  );
  const rsLeadLagActive = validateRsLeadLagCompatibility(rsLeadLagQuery.data, [], {
    asOfDate: String(snapshotMeta?.scanned_at || "").slice(0, 10) || undefined,
    universeFingerprint: snapshotMeta?.universe_fingerprint || undefined,
  }).compatible;
  const roleBonusByCode = useMemo(
    () => rsLeadLagActive && rsLeadLagQuery.data
      ? buildRsLeadLagRoleBonusMap(rsLeadLagQuery.data.score_inputs, rsLeadLagSettings)
      : new Map(),
    [rsLeadLagActive, rsLeadLagQuery.data, rsLeadLagSettings],
  );
  const leadLagScoreByCode = useMemo(
    () => rsLeadLagActive && rsLeadLagQuery.data
      ? buildRsLeadLagDisplayScoreMap(rsLeadLagQuery.data.score_inputs, rsLeadLagSettings)
      : new Map<string, number>(),
    [rsLeadLagActive, rsLeadLagQuery.data, rsLeadLagSettings],
  );
  const displayTotalScoreByCode = useMemo(
    () =>
      new Map(
        allRows.map((row) => [
          row.code,
          addRsLeadLagRoleBonus(
            weightedCompositeScore(
              row,
              rsLeadLagActive
                ? leadLagScoreByCode.get(row.code)
                : rsDisplayScoreByCode.get(row.code) ?? row.rs_score,
              snapshotMeta?.weights,
              rsLeadLagActive
                ? computeUserQualityScore(row as PublicSignalRow, DEFAULT_QUALITY_WEIGHTS, { excludeVolumeConfirmation: true })
                : row.quality_score ?? 0,
            ),
            roleBonusByCode.get(row.code)?.bonus,
          ),
        ]),
      ),
    [allRows, leadLagScoreByCode, roleBonusByCode, rsDisplayScoreByCode, rsLeadLagActive, snapshotMeta?.weights],
  );

  useEffect(() => {
    if (!rsLeadLagQuery.data) return;
    setRsLeadLagSettings(readRsLeadLagSettings(
      rsLeadLagSettingsFromWireDefaults(rsLeadLagQuery.data.default_weights),
    ));
  }, [rsLeadLagQuery.data?.formula_fingerprint]);

  useEffect(() => {
    const syncRsSettings = () => {
      setRsSettings(readPublicParameterSettings().rs);
      const leadLagDefaults = rsLeadLagQuery.data
        ? rsLeadLagSettingsFromWireDefaults(rsLeadLagQuery.data.default_weights)
        : DEFAULT_RS_LEAD_LAG_SETTINGS;
      setRsLeadLagSettings(readRsLeadLagSettings(leadLagDefaults));
    };
    window.addEventListener(PUBLIC_PARAMETER_SETTINGS_EVENT, syncRsSettings);
    window.addEventListener(RS_LEAD_LAG_SETTINGS_EVENT, syncRsSettings);
    window.addEventListener("storage", syncRsSettings);
    return () => {
      window.removeEventListener(PUBLIC_PARAMETER_SETTINGS_EVENT, syncRsSettings);
      window.removeEventListener(RS_LEAD_LAG_SETTINGS_EVENT, syncRsSettings);
      window.removeEventListener("storage", syncRsSettings);
    };
  }, [rsLeadLagQuery.data?.formula_fingerprint]);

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

  const bootstrapScanMutation = useMutation({
    mutationFn: refreshAutoTradeScan,
    onSuccess: async () => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["scan", "snapshot"] }),
        queryClient.invalidateQueries({ queryKey: ["scan", "all-signals"] }),
      ]);
    },
  });

  const shouldBootstrapSnapshot =
    !screenLoading &&
    !metaUnavailable &&
    !resultsUnavailable &&
    !hasSnapshot &&
    allRows.length === 0;

  useEffect(() => {
    if (!shouldBootstrapSnapshot || bootstrapScanAttempted || bootstrapScanMutation.isPending) return;
    setBootstrapScanAttempted(true);
    bootstrapScanMutation.mutate({});
  }, [bootstrapScanAttempted, bootstrapScanMutation, shouldBootstrapSnapshot]);

  useEffect(() => {
    if (!helpMenu && !activeHelpTopic) return;
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      setHelpMenu(null);
      setActiveHelpTopic(null);
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [activeHelpTopic, helpMenu]);

  const tabs = useMemo(
    () => [
      { key: "all" as const, label: "전체 결과", count: allRows.length },
      { key: "bullish" as const, label: "상승", count: allRows.filter((row) => row.signal_state === "BULLISH_CANDIDATE").length },
      { key: "neutral" as const, label: "관망", count: allRows.filter((row) => row.signal_state === "NEUTRAL").length },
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
          : tab === "neutral"
            ? allRows.filter((row) => row.signal_state === "NEUTRAL")
            : tab === "bearish"
              ? allRows.filter((row) => row.signal_state === "BEARISH_WATCH")
              : tab === "breakdown"
                ? allRows.filter((row) => row.signal_state === "BREAKDOWN")
                : allRows;

    const keyword = deferredSearch.trim().toLowerCase();
    return scoped.filter((row) => {
      if (keyword && !`${row.code} ${row.name ?? ""}`.toLowerCase().includes(keyword)) return false;
      if (pattern && getRowPattern(row) !== pattern) return false;
      if (maState && row.ma_status !== maState) return false;
      if (tradeSetup && row.trade_plan?.trade_setup !== tradeSetup) return false;
      if (executionStatus && row.trade_plan?.execution_status !== executionStatus) return false;
      if (!evaluateNumericRule(row, metricRule, {
        leadLagScoreByCode: rsLeadLagActive ? leadLagScoreByCode : undefined,
        legacyRsScoreByCode: rsLeadLagActive ? undefined : rsDisplayScoreByCode,
        totalScoreByCode: displayTotalScoreByCode,
      })) return false;
      return true;
    });
  }, [allRows, deferredSearch, displayTotalScoreByCode, executionStatus, leadLagScoreByCode, maState, metricRule, pattern, rsDisplayScoreByCode, rsLeadLagActive, tab, tradeSetup, watchlistRows]);

  const visibleRows = useMemo(
    () => (metaUnavailable || screenLoading ? [] : sortRows(baseRows, sortBy, {
      leadLagScoreByCode: rsLeadLagActive ? leadLagScoreByCode : undefined,
      legacyRsScoreByCode: rsLeadLagActive ? undefined : rsDisplayScoreByCode,
      totalScoreByCode: displayTotalScoreByCode,
    })),
    [baseRows, displayTotalScoreByCode, leadLagScoreByCode, metaUnavailable, rsDisplayScoreByCode, rsLeadLagActive, screenLoading, sortBy],
  );
  const totalPages = Math.max(1, Math.ceil(visibleRows.length / PAGE_SIZE));
  const safePage = Math.min(currentPage, totalPages);
  const pagedRows = visibleRows.slice((safePage - 1) * PAGE_SIZE, safePage * PAGE_SIZE);
  const bootstrapScanInProgress = shouldBootstrapSnapshot && bootstrapScanMutation.isPending;
  const bootstrapScanFailed = shouldBootstrapSnapshot && bootstrapScanAttempted && bootstrapScanMutation.isError;

  const activeChips = useMemo(() => {
    const chips: Array<{ key: string; label: string; clear: () => void }> = [];
    if (pattern) chips.push({ key: "pattern", label: `패턴: ${patternDisplayName(pattern)}`, clear: () => setPattern("") });
    if (maState) chips.push({ key: "maState", label: `MA 상태: ${maStateLabel[maState] || maState}`, clear: () => setMaState("") });
    if (tradeSetup) chips.push({ key: "tradeSetup", label: `매매 전략: ${setupLabel[tradeSetup] || tradeSetup}`, clear: () => setTradeSetup("") });
    if (executionStatus) chips.push({ key: "executionStatus", label: `진입 검토: ${executionLabel[executionStatus] || executionStatus}`, clear: () => setExecutionStatus("") });
    if (metricRule) chips.push({ key: "metric", label: metricChipLabel(metricRule), clear: () => setMetricRule(null) });
    return chips;
  }, [executionStatus, maState, metricRule, pattern, tradeSetup]);

  const openDetail = (row: Pick<SignalRow, "code" | "name">, source: "scan" | "watchlist" = tab === "watchlist" ? "watchlist" : "scan") => {
    setSelectedStock({ code: row.code, name: row.name, source });
    navigate(`/stocks/${row.code}`);
  };

  const bullishCount = allRows.filter((row) => row.signal_state === "BULLISH_CANDIDATE").length;
  const neutralCount = allRows.filter((row) => row.signal_state === "NEUTRAL").length;
  const bearishCount = allRows.filter((row) => row.signal_state === "BEARISH_WATCH").length;
  const breakdownCount = allRows.filter((row) => row.signal_state === "BREAKDOWN").length;
  const signalMixLabel =
    bullishCount >= Math.max(bearishCount, breakdownCount) ? "매수 아이디어 우세" : breakdownCount > bearishCount ? "방어 우선 흐름" : "리스크 점검 우세";
  const activeHelpEntry = activeHelpTopic ? SCANNER_FILTER_HELP_TOPICS[activeHelpTopic] : null;
  const helpMenuStyle = helpMenu
    ? ({
        left: `${Math.max(12, Math.min(helpMenu.x, (typeof window !== "undefined" ? window.innerWidth : helpMenu.x) - 196))}px`,
        top: `${Math.max(12, Math.min(helpMenu.y, (typeof window !== "undefined" ? window.innerHeight : helpMenu.y) - 68))}px`,
      } as CSSProperties)
    : undefined;

  const openHelpContextMenu = (event: ReactMouseEvent<HTMLElement>, topicId: ScannerFilterHelpTopicId) => {
    event.preventDefault();
    setHelpMenu({ topicId, x: event.clientX, y: event.clientY });
  };

  const openHelpTopic = (topicId: ScannerFilterHelpTopicId) => {
    setActiveHelpTopic(topicId);
    setHelpMenu(null);
  };

  return (
    <div className="page-grid">
      <Panel title="스캔 결과" className="page-main page-main-wide scan-workspace">
        {screenLoading ? (
          <div className="scan-loading-workspace" role="status" aria-live="polite">
            <strong>스캔 결과를 여는 중입니다.</strong>
            <p>종목 목록과 필터를 정렬하고 있습니다.</p>
            <div className="scan-loading-steps" aria-hidden="true">
              <span>필터</span>
              <span>스냅샷</span>
              <span>결과</span>
            </div>
          </div>
        ) : metaUnavailable ? (
          <EmptyState
            title="필터 메타를 불러오지 못했습니다"
            description="필터 정보를 받지 못했습니다. 서버 상태를 확인한 뒤 새로고침하세요."
          />
        ) : bootstrapScanInProgress ? (
          <EmptyState
            title="첫 스냅샷을 준비하는 중입니다"
            description="저장된 추천 스냅샷이 없어 1회 자동 스캔을 실행하고 있습니다."
          />
        ) : (
          <>
            <p className="scan-headline-summary">
              스냅샷 {snapshotMeta?.scanned_at ? new Date(snapshotMeta.scanned_at).toLocaleString("ko-KR") : "없음"} · {formatInteger(visibleRows.length)}개 표시 · 관심 {formatInteger(watchlistRows.length)}
            </p>
            <div className="inline-actions scan-route-shortcuts">
              <Link to="/simulation" className="soft-button">
                시뮬레이션
              </Link>
            </div>
            {snapshotStale ? (
              <WorkspaceMetaPanel className="scan-toolbar-meta-panel" role="status" ariaLive="polite">
                <StatusBadge tone="warning">오래된 스냅샷</StatusBadge>
                <span>마지막 저장 결과를 표시 중입니다. 재스캔은 매매창에서 실행하세요.</span>
              </WorkspaceMetaPanel>
            ) : null}
            <div className="scan-inline-workbench">
              <WorkspaceSection as="div" variant="strong">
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
                    <WorkspaceMetaPanel className="scan-toolbar-meta-panel">
                      <p className="result-summary">
                        <strong style={{ color: "var(--text)" }}>{formatInteger(visibleRows.length)}</strong>개 표시
                      </p>
                      <span className="filter-count">적용 조건 {activeChips.length}개</span>
                    </WorkspaceMetaPanel>
                  </div>
                  <p className="scan-toolbar-caption">페이지 {safePage}/{totalPages} · 상승 {formatInteger(bullishCount)} · 관망 {formatInteger(neutralCount)} · 하락 {formatInteger(bearishCount)} · 이탈 {formatInteger(breakdownCount)}</p>
                  <WorkspaceTabBar items={tabs} activeKey={tab} onSelect={setTab} />
                </div>
                <WorkspaceSectionHeader
                  copy={<span className="toolbar-label">상태별 보기</span>}
                  actions={
                    <button
                      type="button"
                      className="soft-button"
                      onClick={() => {
                        setPattern("");
                        setMaState("");
                        setTradeSetup("");
                        setExecutionStatus("");
                        setMetricRule(null);
                      }}
                    >
                      조건 초기화
                    </button>
                  }
                />

                <div className="scan-filter-stack">
                  <div className="scan-filter-section scanner-help-target" onContextMenu={(event) => openHelpContextMenu(event, "pattern")}>
                    <div className="scan-filter-section-head">
                      <strong>차트 유형</strong>
                    </div>
                    <div className="filter-grid scan-filter-grid scan-filter-grid-single">
                      <label>
                        차트 유형
                        <select value={pattern} onChange={(event) => setPattern(event.target.value)}>
                          <option value="">전체</option>
                          {meta.pattern_names.filter((item) => item !== "NONE").map((item) => (
                            <option key={item} value={item}>{patternDisplayName(item)}</option>
                          ))}
                        </select>
                      </label>
                    </div>
                  </div>

                  <div className="scan-filter-section scanner-help-target" onContextMenu={(event) => openHelpContextMenu(event, "condition")}>
                    <div className="scan-filter-section-head">
                      <strong>보조 조건</strong>
                    </div>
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
                          <option value="rebound">반등</option>
                          <option value="breakdown_follow">이탈 추세</option>
                        </select>
                      </label>
                      <label>
                        진입 검토 상태
                        <select value={executionStatus} onChange={(event) => setExecutionStatus(event.target.value)}>
                          <option value="">전체</option>
                          <option value="now">검토 가능</option>
                          <option value="wait">대기</option>
                          <option value="chase_forbidden">추격 금지</option>
                        </select>
                      </label>
                    </div>
                  </div>

                  <details className="scan-advanced-panel scanner-help-target" onContextMenu={(event) => openHelpContextMenu(event, "metric")}>
                    <summary>수치 조건</summary>
                    <div className="scan-inline-rule-row">
                      <span className="toolbar-token-label">수치 조건 추가</span>
                      <div className="rule-grid metric-rule-grid">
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
                      </div>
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

                {helpMenu ? (
                  <div className="scanner-help-context-shell">
                    <button type="button" className="scanner-help-context-backdrop" aria-label="도움말 메뉴 닫기" onClick={() => setHelpMenu(null)} />
                    <div className="scanner-help-context-menu" style={helpMenuStyle}>
                      <button type="button" title={SCANNER_FILTER_HELP_MENU_LABEL} onClick={() => openHelpTopic(helpMenu.topicId)}>
                        사용방법 보기
                      </button>
                    </div>
                  </div>
                ) : null}

                {activeHelpEntry ? (
                  <div className="scanner-help-dialog-shell" role="dialog" aria-modal="true" aria-labelledby="scan-help-dialog-title">
                    <button type="button" className="scanner-help-dialog-backdrop" aria-label="도움말 닫기" onClick={() => setActiveHelpTopic(null)} />
                    <div className="scanner-help-dialog">
                      <div className="scanner-help-dialog-head">
                        <div>
                          <span>Scanner 도움말</span>
                          <h3 id="scan-help-dialog-title">{activeHelpEntry.title}</h3>
                        </div>
                        <button type="button" className="soft-button soft-button-inline" onClick={() => setActiveHelpTopic(null)}>
                          닫기
                        </button>
                      </div>
                      <div className="scanner-help-dialog-body">
                        <p>{activeHelpEntry.summary}</p>
                        <div>
                          <strong>이렇게 쓰면 됩니다</strong>
                          <ul>
                            {activeHelpEntry.quickTips.map((tip) => <li key={tip}>{tip}</li>)}
                          </ul>
                        </div>
                        <div>
                          <strong>같이 확인할 점</strong>
                          <ul>
                            {activeHelpEntry.watchouts.map((tip) => <li key={tip}>{tip}</li>)}
                          </ul>
                        </div>
                      </div>
                    </div>
                  </div>
                ) : null}
              </WorkspaceSection>
            </div>

            {tab === "watchlist" ? (
              watchlistSignalsQuery.isPending ? (
                <div className="watchlist-inline-panel" role="status" aria-live="polite">
                  <div className="watchlist-inline-head">
                    <strong>관심종목 이벤트 점검</strong>
                    <p>공시와 뉴스 근거를 불러오는 중입니다.</p>
                  </div>
                </div>
              ) : watchlistSignalsQuery.isError ? (
                <div className="watchlist-inline-panel">
                  <div className="watchlist-inline-head">
                    <strong>관심종목 이벤트 점검</strong>
                    <p>이벤트 요약을 불러오지 못했습니다. 잠시 후 다시 확인해 주세요.</p>
                  </div>
                </div>
              ) : watchlistRows.length ? (
                <div className="watchlist-inline-panel">
                  <div className="watchlist-inline-head">
                    <div>
                      <strong>관심종목 이벤트 점검</strong>
                      <p>이미 수집된 관심종목 이벤트 요약으로 지금 먼저 확인할 종목을 보여줍니다.</p>
                    </div>
                    <StatusBadge tone="info">{`${formatInteger(watchlistRows.length)}종목`}</StatusBadge>
                  </div>
                  <div className="watchlist-inline-grid">
                    {watchlistRows.slice(0, 4).map((item) => (
                      <article key={`${item.code}-${item.added_at}`} className="watchlist-inline-card">
                        <div className="watchlist-inline-head">
                          <div className="cell-stack">
                            <strong>{item.name || item.code}</strong>
                            <p>{item.last_event_summary || "최근 분류된 이벤트가 없습니다."}</p>
                          </div>
                          <StatusBadge tone={eventTone[item.event_direction || "neutral"] || "muted"}>
                            {eventLabel[item.event_direction || "neutral"] || "중립"}
                          </StatusBadge>
                          <StatusBadge tone={toneForEventSignalLevel(item.event_signal_level)}>
                            {labelForEventSignalLevel(item.event_signal_level)}
                          </StatusBadge>
                        </div>
                        <div className="watchlist-inline-meta">
                          <strong>{`업데이트 ${formatEventTime(item.event_updated_at)}`}</strong>
                        </div>
                        {item.top_catalysts?.length ? (
                          <div className="chip-stack is-inline">
                            {item.top_catalysts.slice(0, 3).map((tag) => (
                              <span key={`${item.code}-catalyst-${tag}`} className="stock-detail-event-chip is-positive">
                                {tag}
                              </span>
                            ))}
                          </div>
                        ) : null}
                        {item.top_risks?.length ? (
                          <div className="chip-stack is-inline">
                            {item.top_risks.slice(0, 3).map((tag) => (
                              <span key={`${item.code}-risk-${tag}`} className="stock-detail-event-chip is-warning">
                                {tag}
                              </span>
                            ))}
                          </div>
                        ) : null}
                        <button type="button" className="soft-button soft-button-inline" onClick={() => openDetail(item, "watchlist")}>
                          상세 보기
                        </button>
                      </article>
                    ))}
                  </div>
                </div>
              ) : (
                <div className="watchlist-inline-panel">
                  <div className="watchlist-inline-head">
                    <strong>관심종목 이벤트 점검</strong>
                    <p>관심종목이 없거나 아직 묶을 이벤트가 없습니다.</p>
                  </div>
                </div>
              )
            ) : null}

            {resultsUnavailable ? (
              <EmptyState title="스캔 결과를 불러오지 못했습니다" description="서버에서 스캔 결과를 받지 못했습니다. 새로고침 후 다시 확인하세요." />
            ) : bootstrapScanFailed ? (
              <EmptyState
                title="첫 스냅샷을 만들지 못했습니다"
                description="초기 1회 자동 스캔이 실패했습니다. 매매창에서 스캔 갱신 후 다시 확인하세요."
              />
            ) : pagedRows.length ? (
              <>
                <ScannerResultsTable
                  rows={pagedRows}
                  labels={{ code: "코드", name: "종목명", state: "신호", total: "점수", pattern: "패턴" }}
                  mobilePrimaryLabel={rsLeadLagActive ? "선후행 기반 추천" : "추천"}
                  renderMobilePrimaryMetric={(row) => formatNumber(displayTotalScoreByCode.get(row.code), 1)}
                  mobileSecondaryLabel="선후행주 / 안정성"
                  renderMobileSecondaryMetric={(row) => `${formatNumber(leadLagScoreByCode.get(row.code), 1)} / ${formatNumber(rsLeadLagActive ? computeUserQualityScore(row as PublicSignalRow, DEFAULT_QUALITY_WEIGHTS, { excludeVolumeConfirmation: true }) : row.quality_score, 1)}`}
                  tableClassName="insight-table scan-result-table"
                  renderNameCell={(row) => (
                    <div className="cell-stack">
                      <button type="button" className="link-button" onClick={() => openDetail(row)}>
                        {row.name || row.code}
                      </button>
                    </div>
                  )}
                  renderStateCell={(row, normalized) => (
                    <div className="cell-stack">
                      <StatusBadge tone={signalTone[normalized.signal_state] || "muted"}>
                        {signalLabel[normalized.signal_state] || normalized.signal_state}
                      </StatusBadge>
                    </div>
                  )}
                  renderTotalCell={(row) => (
                    <div className="cell-stack">
                      <strong className="table-emphasis">{rsLeadLagActive ? "선후행 기반 추천" : "추천"} {formatNumber(displayTotalScoreByCode.get(row.code), 1)}</strong>
                      <span className="cell-subtle">선후행주 {formatNumber(leadLagScoreByCode.get(row.code), 1)} / 패턴 {formatNumber(row.pattern_score, 1)}</span>
                      {(roleBonusByCode.get(row.code)?.bonus ?? 0) > 0 ? (
                        <span className="cell-subtle">선행·후행 역할 +{formatNumber(roleBonusByCode.get(row.code)?.bonus, 1)}점</span>
                      ) : null}
                      {typeof row.anomaly_risk_penalty === "number" && Number.isFinite(row.anomaly_risk_penalty) ? (
                        <span className="cell-subtle">
                          공매도·대차 감점 -{formatNumber(row.anomaly_risk_penalty, 1)}점
                        </span>
                      ) : null}
                    </div>
                  )}
                  renderPatternCell={(row) => patternDisplayName(getRowPattern(row))}
                  trailingColumns={[
                    {
                      header: "전략",
                      dataLabel: "전략",
                      renderCell: (row) => (
                        <div className="cell-stack">
                          <strong>{setupLabel[row.trade_plan?.trade_setup || "none"] || row.trade_plan?.trade_setup || "--"}</strong>
                          <span className="cell-subtle">{executionLabel[row.trade_plan?.execution_status || "wait"] || row.trade_plan?.execution_status || "--"}</span>
                        </div>
                      ),
                    },
                    {
                      header: "상세",
                      dataLabel: "상세",
                      headerStyle: { width: 86, textAlign: "center" },
                      cellStyle: { textAlign: "center" },
                      renderCell: (row) => (
                        <button type="button" className="soft-button soft-button-inline" onClick={() => openDetail(row)}>
                          상세
                        </button>
                      ),
                    },
                    {
                      header: "관심",
                      dataLabel: "관심",
                      headerStyle: { width: 64, textAlign: "center" },
                      cellStyle: { textAlign: "center" },
                      renderCell: (row) => (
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
                      ),
                    },
                  ]}
                />

                <div className="pagination-row">
                  <button type="button" className="soft-button" disabled={safePage <= 1} onClick={() => setCurrentPage(1)}>처음</button>
                  <button type="button" className="soft-button" disabled={safePage <= 1} onClick={() => setCurrentPage((page) => Math.max(1, page - 1))}>이전</button>
                  <div className="page-number-group">
                    {Array.from({ length: totalPages }, (_, index) => index + 1).slice(Math.max(0, safePage - 3), Math.min(totalPages, safePage + 2)).map((page) => (
                      <button key={page} type="button" className={`page-number${page === safePage ? " active" : ""}`} onClick={() => setCurrentPage(page)}>{page}</button>
                    ))}
                  </div>
                  <button type="button" className="soft-button" disabled={safePage >= totalPages} onClick={() => setCurrentPage((page) => Math.min(totalPages, page + 1))}>다음</button>
                  <button type="button" className="soft-button" disabled={safePage >= totalPages} onClick={() => setCurrentPage(totalPages)}>마지막</button>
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
