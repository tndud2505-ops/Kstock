import { useDeferredValue, useMemo, useState, type CSSProperties, type PointerEvent as ReactPointerEvent } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { fetchScannerSnapshot } from "../api/signalsApi";
import { Panel } from "@shared/components/Panel";
import { ScannerPublicOverview } from "@shared/components/ScannerPublicOverview";
import { StatusBadge } from "@shared/components/StatusBadge";
import type { PublicSignalRow } from "@shared/types/publicSignals";
import { formatDateTime, formatInteger, formatNumber } from "@shared/utils/formatters";
import { formatPublicIndustryLabel, formatPublicSignalReason } from "@shared/utils/publicLabels";

const DISPLAY_LIMIT = 160;
const SEARCH_SUGGESTION_LIMIT = 6;
const INDUSTRY_COLLAPSED_LIMIT = 6;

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
  | "total_score"
  | "quality_score"
  | "bullish_score"
  | "bearish_score"
  | "breakdown_score";

type RuleOperator = ">=" | ">" | "<=" | "<";
type AddFilterKind = "metric" | "compare";

type NumericRule = {
  field: NumericField;
  operator: RuleOperator;
  value: number;
};

type CompareRule = {
  left: NumericField;
  operator: RuleOperator;
  right: NumericField;
};

const NUMERIC_FIELD_OPTIONS: Array<{ value: NumericField; label: string }> = [
  { value: "total_score", label: "종합 점수" },
  { value: "rs_score", label: "RS 점수" },
  { value: "quality_score", label: "품질 점수" },
  { value: "pattern_score", label: "패턴 점수" },
  { value: "similarity", label: "유사도" },
  { value: "bullish_score", label: "상승 점수" },
  { value: "bearish_score", label: "약세 점수" },
  { value: "breakdown_score", label: "이탈 점수" },
  { value: "gap20", label: "20일선 거리" },
  { value: "gap60", label: "60일선 거리" },
  { value: "pullback20", label: "눌림폭" },
  { value: "rebound20", label: "반등폭" },
  { value: "vol_ratio", label: "거래량 비율" },
  { value: "atr", label: "ATR" },
];

const COMPARABLE_FIELD_MAP: Record<NumericField, NumericField[]> = {
  total_score: ["total_score", "rs_score", "quality_score", "pattern_score", "similarity"],
  rs_score: ["total_score", "rs_score", "quality_score", "pattern_score", "similarity"],
  quality_score: ["total_score", "rs_score", "quality_score", "pattern_score", "similarity"],
  pattern_score: ["total_score", "rs_score", "quality_score", "pattern_score", "similarity"],
  similarity: ["total_score", "rs_score", "quality_score", "pattern_score", "similarity"],
  bullish_score: ["bullish_score", "bearish_score", "breakdown_score"],
  bearish_score: ["bullish_score", "bearish_score", "breakdown_score"],
  breakdown_score: ["bullish_score", "bearish_score", "breakdown_score"],
  gap20: ["gap20", "gap60"],
  gap60: ["gap20", "gap60"],
  pullback20: ["pullback20", "rebound20"],
  rebound20: ["pullback20", "rebound20"],
  vol_ratio: ["vol_ratio", "atr"],
  atr: ["vol_ratio", "atr"],
};

const SORT_ACCESSORS: Record<string, (row: PublicSignalRow) => number> = {
  total_score: (row) => row.total_score ?? Number.NEGATIVE_INFINITY,
  bullish_score: (row) => row.bullish_score ?? Number.NEGATIVE_INFINITY,
  bearish_score: (row) => row.bearish_score ?? Number.NEGATIVE_INFINITY,
  breakdown_score: (row) => row.breakdown_score ?? Number.NEGATIVE_INFINITY,
  rs_score: (row) => row.rs_score ?? Number.NEGATIVE_INFINITY,
  quality_score: (row) => row.quality_score ?? Number.NEGATIVE_INFINITY,
  pattern_score: (row) => row.pattern_score ?? Number.NEGATIVE_INFINITY,
  similarity: (row) => row.similarity ?? Number.NEGATIVE_INFINITY,
  gap20: (row) => row.gap20 ?? Number.NEGATIVE_INFINITY,
  gap60: (row) => row.gap60 ?? Number.NEGATIVE_INFINITY,
  atr: (row) => row.atr ?? Number.NEGATIVE_INFINITY,
  vol_ratio: (row) => row.vol_ratio ?? Number.NEGATIVE_INFINITY,
  pullback20: (row) => row.pullback20 ?? Number.NEGATIVE_INFINITY,
  rebound20: (row) => row.rebound20 ?? Number.NEGATIVE_INFINITY,
  scanned_at: (row) => (row.scanned_at ? new Date(row.scanned_at).getTime() : Number.NEGATIVE_INFINITY),
};

const SIGNAL_LABELS: Record<string, string> = {
  BULLISH_CANDIDATE: "상승 흐름",
  BEARISH_WATCH: "약세 주의",
  BREAKDOWN: "이탈",
  NEUTRAL: "중립",
};

const SIGNAL_EXPLANATIONS: Record<string, string> = {
  BULLISH_CANDIDATE: "점수와 상대강도가 같이 살아있는 구간",
  BEARISH_WATCH: "흐름이 약해져 확인이 필요한 구간",
  BREAKDOWN: "기준선 이탈이 잡힌 구간",
  NEUTRAL: "방향성이 아직 뚜렷하지 않은 구간",
};

const PATTERN_LABELS: Record<string, string> = {
  BREAKOUT_READY: "돌파 대기",
  EARLY_TURN: "초기 전환",
  TIGHT_BASE: "눌림/베이스",
  UP_CHANNEL: "상승 채널",
  WEAK_MIXED: "약세 혼합",
  EXTENDED: "과열",
  NONE: "패턴 없음",
};

const SEARCH_ALIASES: Record<string, string[]> = {
  "삼전": ["삼성전자", "005930"],
  "삼성": ["삼성전자", "005930"],
  "하닉": ["SK하이닉스", "000660"],
  "하이닉스": ["SK하이닉스", "000660"],
  "네이버": ["NAVER", "035420"],
  "카카오": ["Kakao", "035720"],
  "현차": ["현대차", "005380"],
  "기아차": ["기아", "000270"],
  "셀트": ["셀트리온", "068270", "091990"],
  "엘전": ["LG전자", "066570"],
  "엘지엔솔": ["LG에너지솔루션", "373220"],
  "lg엔솔": ["LG에너지솔루션", "373220"],
  "현대일렉": ["HD현대일렉트릭", "267260", "전력기기"],
  "현일렉": ["HD현대일렉트릭", "267260", "전력기기"],
  "전력": ["전력/유틸리티", "HD현대일렉트릭", "LS ELECTRIC", "효성중공업", "제룡전기", "일진전기", "산일전기", "가온전선", "대한전선"],
  "전력기기": ["전력/유틸리티", "HD현대일렉트릭", "LS ELECTRIC", "효성중공업", "제룡전기", "일진전기", "산일전기", "가온전선", "대한전선"],
  "전선": ["대한전선", "가온전선", "일진전기", "산일전기", "전력/유틸리티"],
  "변압기": ["HD현대일렉트릭", "효성중공업", "제룡전기", "일진전기", "전력기기"],
  "전력망": ["전력/유틸리티", "AI 전력 인프라", "HD현대일렉트릭", "LS ELECTRIC", "효성중공업", "대한전선"],
  "금융": ["은행", "보험", "증권", "KB금융", "신한지주", "하나금융지주", "우리금융지주", "금융지주"],
  "헬스케어": ["바이오", "제약", "의료기기", "삼성바이오로직스", "셀트리온"],
  "의료": ["바이오", "제약", "의료기기"],
  "플랫폼": ["인터넷", "NAVER", "카카오", "플랫폼"],
  "엔터": ["엔터테인먼트", "콘텐츠", "게임"],
  "콘텐츠": ["엔터테인먼트", "게임", "방송"],
  "조선기자재": ["조선", "STX엔진", "한국카본", "오리엔탈정공"],
  "로봇": ["기계", "자동화", "유진로봇", "로봇"],
  "ai": ["AI", "반도체", "소프트웨어", "데이터센터", "AI 반도체"],
  "데이터센터": ["AI", "전력망", "반도체", "소프트웨어", "전력/유틸리티"],
};

const TOPIC_QUICK_SEARCHES = [
  { label: "반도체", query: "반도체" },
  { label: "반도체 장비", query: "반도체 장비" },
  { label: "전력기기", query: "전력기기" },
  { label: "전선/변압기", query: "변압기" },
  { label: "2차전지", query: "2차전지" },
  { label: "헬스케어", query: "헬스케어" },
  { label: "금융", query: "금융" },
  { label: "플랫폼", query: "플랫폼" },
  { label: "조선기자재", query: "조선기자재" },
  { label: "방산", query: "방산" },
  { label: "AI/데이터센터", query: "데이터센터" },
  { label: "로봇", query: "로봇" },
];

const PUBLIC_INDUSTRY_OVERRIDES_BY_CODE: Record<string, string> = {
  "000500": "전선",
  "001440": "전선",
  "033100": "전력기기",
  "062040": "전력기기",
  "103590": "전력기기",
  "189860": "전력기기",
  "267260": "전력기기",
  "298040": "전력기기",
};

const SORT_LABELS: Record<string, string> = {
  total_score: "종합 점수",
  bullish_score: "상승 점수",
  bearish_score: "약세 점수",
  breakdown_score: "이탈 점수",
  rs_score: "RS 점수",
  quality_score: "품질 점수",
  pattern_score: "패턴 점수",
  similarity: "유사도",
  gap20: "20일선 거리",
  gap60: "60일선 거리",
  atr: "ATR",
  vol_ratio: "거래량 비율",
  pullback20: "눌림폭",
  rebound20: "반등폭",
  scanned_at: "업데이트순",
};

const OPERATOR_LABELS: Record<RuleOperator, string> = {
  ">=": ">=",
  ">": ">",
  "<=": "<=",
  "<": "<",
};

function normalizeSearchToken(value: string | null | undefined) {
  return String(value || "")
    .trim()
    .toLowerCase()
    .replace(/[\s._-]+/g, "");
}

function buildSearchQueries(value: string) {
  const query = value.trim().toLowerCase();
  const compact = normalizeSearchToken(query);
  const aliases = SEARCH_ALIASES[compact] ?? SEARCH_ALIASES[query] ?? [];
  const allQueries = [query, compact, ...aliases.map((alias) => alias.toLowerCase()), ...aliases.map(normalizeSearchToken)];
  return uniqueValues(allQueries);
}

function formatPatternLabel(value: string | null | undefined) {
  if (!value) return "패턴 없음";
  return PATTERN_LABELS[value] || value;
}

function formatCategoryLabel(value: string | null | undefined) {
  return formatPublicIndustryLabel(value);
}

function formatRowCategoryLabel(row: PublicSignalRow) {
  return PUBLIC_INDUSTRY_OVERRIDES_BY_CODE[row.code] || formatCategoryLabel(row.group_key);
}

function formatSortLabel(value: string, fallback?: string | null) {
  return SORT_LABELS[value] || fallback || value;
}

function numericFieldLabel(value: NumericField) {
  return NUMERIC_FIELD_OPTIONS.find((item) => item.value === value)?.label || value;
}

function numericValue(row: PublicSignalRow, field: NumericField) {
  const value = row[field];
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function evaluateNumericRule(row: PublicSignalRow, rule: NumericRule | null) {
  if (!rule) return true;
  const left = numericValue(row, rule.field);
  if (left === null) return false;
  if (rule.operator === ">=") return left >= rule.value;
  if (rule.operator === ">") return left > rule.value;
  if (rule.operator === "<=") return left <= rule.value;
  return left < rule.value;
}

function evaluateCompareRule(row: PublicSignalRow, rule: CompareRule | null) {
  if (!rule) return true;
  const left = numericValue(row, rule.left);
  const right = numericValue(row, rule.right);
  if (left === null || right === null) return false;
  if (rule.operator === ">=") return left >= right;
  if (rule.operator === ">") return left > right;
  if (rule.operator === "<=") return left <= right;
  return left < right;
}

function metricChipLabel(rule: NumericRule) {
  return `${numericFieldLabel(rule.field)} ${rule.operator} ${formatNumber(rule.value, 2)}`;
}

function compareChipLabel(rule: CompareRule) {
  return `${numericFieldLabel(rule.left)} ${rule.operator} ${numericFieldLabel(rule.right)}`;
}

function toneForSignalState(state: string): "positive" | "warning" | "danger" | "muted" {
  if (state === "BULLISH_CANDIDATE") return "positive";
  if (state === "BEARISH_WATCH") return "warning";
  if (state === "BREAKDOWN") return "danger";
  return "muted";
}

function buildRowSearchText(row: PublicSignalRow) {
  return [
    row.code,
    row.name,
    formatRowCategoryLabel(row),
    row.pattern_name,
    formatPatternLabel(row.pattern_name),
    row.ma_status,
    SIGNAL_LABELS[row.signal_state],
    ...(row.signal_reasons || []).map(formatPublicSignalReason),
  ]
    .filter(Boolean)
    .join(" ");
}

function rowMatchesSearch(row: PublicSignalRow, queryText: string, compactQuery: string, queryVariants = buildSearchQueries(queryText)) {
  if (!queryText) return true;
  const searchText = buildRowSearchText(row).toLowerCase();
  const compactSearchText = normalizeSearchToken(searchText);
  return queryVariants.some((query) => Boolean(query) && (searchText.includes(query) || compactSearchText.includes(normalizeSearchToken(query)))) || compactSearchText.includes(compactQuery);
}

function rankSearchMatch(row: PublicSignalRow, queryText: string, compactQuery: string, queryVariants = buildSearchQueries(queryText)) {
  const code = normalizeSearchToken(row.code);
  const name = normalizeSearchToken(row.name);
  const normalizedQueries = queryVariants.map(normalizeSearchToken).filter(Boolean);
  const rawGroup = normalizeSearchToken(row.group_key);
  const group = normalizeSearchToken(formatRowCategoryLabel(row));
  const pattern = normalizeSearchToken(`${row.pattern_name || ""} ${formatPatternLabel(row.pattern_name)}`);
  if (normalizedQueries.some((query) => code === query || name === query)) return 0;
  if (normalizedQueries.some((query) => rawGroup === query || group === query)) return 1;
  if (normalizedQueries.some((query) => group.includes(query) || (query.length >= 3 && rawGroup.includes(query)))) return 2;
  if (normalizedQueries.some((query) => code.startsWith(query) || name.startsWith(query))) return 3;
  if (normalizedQueries.some((query) => pattern.startsWith(query))) return 4;
  if (buildRowSearchText(row).toLowerCase().includes(queryText)) return 3;
  return 4;
}

function buildSortOptions(apiOptions: Array<{ value: string; label: string }> | undefined) {
  const defaults = [
    "total_score",
    "rs_score",
    "pattern_score",
    "quality_score",
    "atr",
    "vol_ratio",
    "gap20",
    "gap60",
    "scanned_at",
  ].map((value) => ({ value, label: formatSortLabel(value) }));
  const merged = [...(apiOptions || []), ...defaults];
  return merged.filter((option, index) => merged.findIndex((item) => item.value === option.value) === index);
}

function uniqueValues(values: Array<string | null | undefined>) {
  return Array.from(new Set(values.map((value) => String(value || "").trim()).filter(Boolean)));
}

export function ScannerPage() {
  const [query, setQuery] = useState("");
  const [signalState, setSignalState] = useState("all");
  const [groupKey, setGroupKey] = useState("");
  const [patternName, setPatternName] = useState("");
  const [sortBy, setSortBy] = useState("total_score");
  const [showAllIndustries, setShowAllIndustries] = useState(false);
  const [nameColumnWidth, setNameColumnWidth] = useState(14);
  const [addFilterKind, setAddFilterKind] = useState<AddFilterKind>("metric");
  const [metricDraft, setMetricDraft] = useState<NumericRule>({ field: "rs_score", operator: ">=", value: 60 });
  const [metricRule, setMetricRule] = useState<NumericRule | null>(null);
  const [compareDraft, setCompareDraft] = useState<CompareRule>({ left: "rs_score", operator: ">=", right: "pattern_score" });
  const [compareRule, setCompareRule] = useState<CompareRule | null>(null);
  const deferredQuery = useDeferredValue(query.trim().toLowerCase());
  const compactQuery = useMemo(() => normalizeSearchToken(deferredQuery), [deferredQuery]);
  const queryVariants = useMemo(() => buildSearchQueries(deferredQuery), [deferredQuery]);

  const snapshotQuery = useQuery({
    queryKey: ["public", "scanner", "snapshot"],
    queryFn: fetchScannerSnapshot,
  });

  const rows = snapshotQuery.data?.rows ?? [];
  const snapshotMeta = snapshotQuery.data?.snapshot;
  const filters = snapshotQuery.data?.filters;
  const scannedAt = snapshotMeta?.scanned_at ?? rows.find((row) => row.scanned_at)?.scanned_at ?? null;
  const hasDataConnectionIssue = snapshotQuery.isError && rows.length === 0;

  const filteredRows = useMemo(() => {
    const sortAccessor = SORT_ACCESSORS[sortBy] ?? SORT_ACCESSORS.total_score;
    return [...rows]
      .filter((row) => {
        if (signalState !== "all" && row.signal_state !== signalState) return false;
        if (groupKey && (row.group_key || "") !== groupKey) return false;
        if (patternName && (row.pattern_name || "") !== patternName) return false;
        if (!rowMatchesSearch(row, deferredQuery, compactQuery, queryVariants)) return false;
        if (!evaluateNumericRule(row, metricRule)) return false;
        if (!evaluateCompareRule(row, compareRule)) return false;
        return true;
      })
      .sort((left, right) => {
        if (deferredQuery) {
          const rankDelta = rankSearchMatch(left, deferredQuery, compactQuery, queryVariants) - rankSearchMatch(right, deferredQuery, compactQuery, queryVariants);
          if (rankDelta !== 0) return rankDelta;
        }
        const delta = sortAccessor(right) - sortAccessor(left);
        if (Number.isFinite(delta) && delta !== 0) return delta;
        return left.code.localeCompare(right.code);
      });
  }, [compactQuery, compareRule, deferredQuery, groupKey, metricRule, patternName, queryVariants, rows, signalState, sortBy]);

  const searchSuggestions = useMemo(() => {
    if (!deferredQuery) return [];
    return rows
      .filter((row) => rowMatchesSearch(row, deferredQuery, compactQuery, queryVariants))
      .sort((left, right) => {
        const rankDelta = rankSearchMatch(left, deferredQuery, compactQuery, queryVariants) - rankSearchMatch(right, deferredQuery, compactQuery, queryVariants);
        if (rankDelta !== 0) return rankDelta;
        return (right.total_score ?? -Infinity) - (left.total_score ?? -Infinity);
      })
      .slice(0, SEARCH_SUGGESTION_LIMIT);
  }, [compactQuery, deferredQuery, queryVariants, rows]);

  const signalStates = filters?.signal_states ?? ["BULLISH_CANDIDATE", "BEARISH_WATCH", "BREAKDOWN", "NEUTRAL"];
  const sortOptions = buildSortOptions(filters?.sort_options);
  const groupCounts = useMemo(() => {
    const counts = new Map<string, number>();
    rows.forEach((row) => {
      const key = String(row.group_key || "").trim();
      if (!key) return;
      counts.set(key, (counts.get(key) || 0) + 1);
    });
    return Array.from(counts.entries())
      .map(([value, count]) => ({ value, count }))
      .sort((left, right) => {
        if (right.count !== left.count) return right.count - left.count;
        return formatCategoryLabel(left.value).localeCompare(formatCategoryLabel(right.value), "ko");
      });
  }, [rows]);
  const populatedGroups = groupCounts.map((group) => group.value);
  const industryOptions = uniqueValues([...(filters?.industry_options ?? []), ...(filters?.group_keys ?? []), ...populatedGroups]);
  const visibleIndustryButtons = showAllIndustries ? groupCounts : groupCounts.slice(0, INDUSTRY_COLLAPSED_LIMIT);
  const matchedIndustry = deferredQuery
    ? industryOptions.find((industry) => normalizeSearchToken(industry) === compactQuery || normalizeSearchToken(industry).includes(compactQuery))
    : null;
  const isKnownEmptyIndustry = Boolean(deferredQuery && matchedIndustry && filteredRows.length === 0);
  const visibleRows = filteredRows.slice(0, DISPLAY_LIMIT);
  const hiddenRowCount = Math.max(filteredRows.length - visibleRows.length, 0);
  const hasActiveSearchContext = Boolean(deferredQuery || signalState !== "all" || groupKey || patternName || metricRule || compareRule);
  const activeChips = [
    signalState !== "all" ? { key: "signal", label: `상태: ${SIGNAL_LABELS[signalState] || signalState}`, clear: () => setSignalState("all") } : null,
    groupKey ? { key: "group", label: `분류: ${formatCategoryLabel(groupKey)}`, clear: () => setGroupKey("") } : null,
    patternName ? { key: "pattern", label: `패턴: ${formatPatternLabel(patternName)}`, clear: () => setPatternName("") } : null,
    deferredQuery ? { key: "query", label: `검색: ${query}`, clear: () => setQuery("") } : null,
    metricRule ? { key: "metric", label: metricChipLabel(metricRule), clear: () => setMetricRule(null) } : null,
    compareRule ? { key: "compare", label: compareChipLabel(compareRule), clear: () => setCompareRule(null) } : null,
  ].filter((chip): chip is { key: string; label: string; clear: () => void } => Boolean(chip));
  const staleLabel = hasDataConnectionIssue ? "데이터 확인 필요" : snapshotMeta?.snapshot_is_stale ? "스냅샷 데이터" : "데이터 준비됨";
  const staleDeltaMinutes = snapshotMeta?.snapshot_stale_delta_minutes ?? 0;
  const strongestRow = searchSuggestions[0] ?? filteredRows[0] ?? (hasActiveSearchContext ? null : rows[0] ?? null);
  const availableFilterKinds = [
    !metricRule ? { value: "metric" as const, label: "점수/수치 조건" } : null,
    !compareRule ? { value: "compare" as const, label: "비교 조건" } : null,
  ].filter((item): item is { value: AddFilterKind; label: string } => Boolean(item));
  const effectiveFilterKind = availableFilterKinds.some((item) => item.value === addFilterKind)
    ? addFilterKind
    : (availableFilterKinds[0]?.value ?? null);
  const compareRightOptions = NUMERIC_FIELD_OPTIONS.filter((item) => COMPARABLE_FIELD_MAP[compareDraft.left].includes(item.value));
  const scannerTableStyle = { "--scanner-name-col": `${nameColumnWidth}rem` } as CSSProperties;

  const clearAllFilters = () => {
    setQuery("");
    setSignalState("all");
    setGroupKey("");
    setPatternName("");
    setSortBy("total_score");
    setMetricRule(null);
    setCompareRule(null);
  };

  const handleNameColumnResizeStart = (event: ReactPointerEvent<HTMLButtonElement>) => {
    event.preventDefault();
    const startX = event.clientX;
    const startWidth = nameColumnWidth;
    event.currentTarget.setPointerCapture?.(event.pointerId);

    const handlePointerMove = (moveEvent: PointerEvent) => {
      const nextWidth = Math.min(28, Math.max(10, startWidth + (moveEvent.clientX - startX) / 16));
      setNameColumnWidth(Math.round(nextWidth * 10) / 10);
    };

    const stopResize = () => {
      window.removeEventListener("pointermove", handlePointerMove);
      window.removeEventListener("pointerup", stopResize);
      window.removeEventListener("pointercancel", stopResize);
    };

    window.addEventListener("pointermove", handlePointerMove);
    window.addEventListener("pointerup", stopResize);
    window.addEventListener("pointercancel", stopResize);
  };

  return (
    <div className="page-grid">
      <Panel
        title="종목 검색"
        subtitle={scannedAt ? `업데이트 ${formatDateTime(scannedAt)}` : hasDataConnectionIssue ? "데이터 연결을 확인해 주세요" : "데이터를 불러오는 중"}
        actions={<StatusBadge tone={hasDataConnectionIssue || snapshotMeta?.snapshot_is_stale ? "warning" : "info"}>{staleLabel}</StatusBadge>}
      >
        <section className={`scanner-command${deferredQuery ? " is-searching" : ""}`} aria-label="종목 빠른 검색">
          <div className="scanner-command-main">
            <label className="field-block scanner-search-field">
              <span>종목명 또는 코드</span>
              <div className="scanner-search-input-row">
                <input
                  value={query}
                  onChange={(event) => setQuery(event.target.value)}
                  placeholder="예: 삼성전자, 005930, 조선"
                  aria-label="종목명 또는 코드 검색"
                  autoComplete="off"
                />
                <button type="button" onClick={clearAllFilters}>
                  초기화
                </button>
              </div>
            </label>
            <div className="scanner-command-meta">
              <span>{`${formatInteger(filteredRows.length)}개 결과`}</span>
              <span>{strongestRow ? `가장 가까운 결과: ${strongestRow.name || strongestRow.code}` : "표시할 종목 없음"}</span>
            </div>
          </div>

          {deferredQuery ? (
            <div className="scanner-suggestion-list" aria-label="검색 제안">
              {searchSuggestions.length ? (
              searchSuggestions.map((row) => (
                <Link key={row.code} to={`/stocks/${row.code}`}>
                  <strong>{row.name || row.code}</strong>
                  <span>{row.code}</span>
                  <span>{formatRowCategoryLabel(row)}</span>
                  <span>
                    <small>RS</small>
                    {formatNumber(row.rs_score, 1)}
                  </span>
                </Link>
              ))
            ) : (
              <div className="scanner-search-empty">
                <strong>
                  {isKnownEmptyIndustry
                    ? `${matchedIndustry} 산업군은 현재 종목검색 결과가 없습니다`
                    : deferredQuery
                      ? "검색 결과 없음"
                      : "종목명·코드·산업군으로 바로 찾기"}
                </strong>
                <span>{isKnownEmptyIndustry ? "산업군 화면에서 1년 흐름과 후보 상태를 확인하세요." : "점수, 패턴, 변동성을 한 표에서 비교합니다."}</span>
                {isKnownEmptyIndustry ? <Link to="/longterm">산업군 보기</Link> : null}
              </div>
            )}
            </div>
          ) : null}
        </section>

        <section className="scanner-topic-map" aria-label="산업과 테마 빠른 검색">
          <div className="scanner-topic-heading">
            <strong>빠른 탐색</strong>
          </div>
          <div className="scanner-topic-group">
            <span>테마</span>
            <div className="scanner-topic-buttons">
              {TOPIC_QUICK_SEARCHES.map((topic) => (
                <button
                  key={topic.query}
                  type="button"
                  className={normalizeSearchToken(query) === normalizeSearchToken(topic.query) ? "is-active" : ""}
                  onClick={() => {
                    setQuery(topic.query);
                    setGroupKey("");
                    setPatternName("");
                  }}
                >
                  <strong>{topic.label}</strong>
                </button>
              ))}
            </div>
          </div>
          {industryOptions.length ? (
            <div className="scanner-topic-group">
              <span>산업군</span>
              <div className="scanner-topic-buttons">
                {visibleIndustryButtons.map(({ value: industry, count }) => {
                  return (
                    <button
                      key={industry}
                      type="button"
                      className={groupKey === industry || deferredQuery === industry.toLowerCase() ? "is-active" : ""}
                      onClick={() => {
                        setQuery(industry);
                        setGroupKey(industry);
                      }}
                    >
                      <strong>{formatCategoryLabel(industry)}</strong>
                      <span>{`${formatInteger(count)}개`}</span>
                    </button>
                  );
                })}
                {groupCounts.length > INDUSTRY_COLLAPSED_LIMIT ? (
                  <button type="button" className="scanner-industry-more" onClick={() => setShowAllIndustries((value) => !value)}>
                    <strong>{showAllIndustries ? "간단히 보기" : `전체 ${formatInteger(groupCounts.length)}개 보기`}</strong>
                    <span>{showAllIndustries ? "상위만" : `+${formatInteger(groupCounts.length - INDUSTRY_COLLAPSED_LIMIT)}개`}</span>
                  </button>
                ) : null}
              </div>
            </div>
          ) : null}
        </section>

        <details className="scanner-advanced-panel">
          <summary>필터</summary>
          <div className="toolbar-grid scanner-filter-grid">
            <label className="field-block">
              <span>상태</span>
              <select value={signalState} onChange={(event) => setSignalState(event.target.value)}>
                <option value="all">전체 상태</option>
                {signalStates.map((state) => (
                  <option key={state} value={state}>
                    {SIGNAL_LABELS[state] || state}
                  </option>
                ))}
              </select>
            </label>
            <label className="field-block">
              <span>분류</span>
              <select value={groupKey} onChange={(event) => setGroupKey(event.target.value)}>
                <option value="">전체 분류</option>
                {populatedGroups.map((group) => (
                  <option key={group} value={group}>
                    {formatCategoryLabel(group)}
                  </option>
                ))}
              </select>
            </label>
            <label className="field-block">
              <span>패턴</span>
              <select value={patternName} onChange={(event) => setPatternName(event.target.value)}>
                <option value="">전체 패턴</option>
                {(filters?.pattern_names ?? []).map((pattern) => (
                  <option key={pattern} value={pattern}>
                    {formatPatternLabel(pattern)}
                  </option>
                ))}
              </select>
            </label>
            <label className="field-block">
              <span>정렬</span>
              <select value={sortBy} onChange={(event) => setSortBy(event.target.value)}>
                {sortOptions.map((option) => (
                  <option key={option.value} value={option.value}>
                    {formatSortLabel(option.value, option.label)}
                  </option>
                ))}
              </select>
            </label>
          </div>
          <div className="scanner-rule-builder">
            {effectiveFilterKind ? (
              <>
                <label className="field-block">
                  <span>필터 종류</span>
                  <select value={effectiveFilterKind} onChange={(event) => setAddFilterKind(event.target.value as AddFilterKind)}>
                    {availableFilterKinds.map((item) => (
                      <option key={item.value} value={item.value}>
                        {item.label}
                      </option>
                    ))}
                  </select>
                </label>

                {effectiveFilterKind === "metric" ? (
                  <>
                    <label className="field-block">
                      <span>항목</span>
                      <select value={metricDraft.field} onChange={(event) => setMetricDraft((prev) => ({ ...prev, field: event.target.value as NumericField }))}>
                        {NUMERIC_FIELD_OPTIONS.map((item) => (
                          <option key={item.value} value={item.value}>
                            {item.label}
                          </option>
                        ))}
                      </select>
                    </label>
                    <label className="field-block">
                      <span>조건</span>
                      <select value={metricDraft.operator} onChange={(event) => setMetricDraft((prev) => ({ ...prev, operator: event.target.value as RuleOperator }))}>
                        {Object.entries(OPERATOR_LABELS).map(([value, label]) => (
                          <option key={value} value={value}>
                            {label}
                          </option>
                        ))}
                      </select>
                    </label>
                    <label className="field-block">
                      <span>값</span>
                      <input type="number" step="0.1" value={metricDraft.value} onChange={(event) => setMetricDraft((prev) => ({ ...prev, value: Number(event.target.value || 0) }))} />
                    </label>
                    <button type="button" className="scanner-rule-apply" onClick={() => setMetricRule(metricDraft)}>
                      적용
                    </button>
                  </>
                ) : null}

                {effectiveFilterKind === "compare" ? (
                  <>
                    <label className="field-block">
                      <span>왼쪽</span>
                      <select
                        value={compareDraft.left}
                        onChange={(event) => {
                          const left = event.target.value as NumericField;
                          setCompareDraft((prev) => ({ ...prev, left, right: COMPARABLE_FIELD_MAP[left][0] }));
                        }}
                      >
                        {NUMERIC_FIELD_OPTIONS.map((item) => (
                          <option key={item.value} value={item.value}>
                            {item.label}
                          </option>
                        ))}
                      </select>
                    </label>
                    <label className="field-block">
                      <span>조건</span>
                      <select value={compareDraft.operator} onChange={(event) => setCompareDraft((prev) => ({ ...prev, operator: event.target.value as RuleOperator }))}>
                        {Object.entries(OPERATOR_LABELS).map(([value, label]) => (
                          <option key={value} value={value}>
                            {label}
                          </option>
                        ))}
                      </select>
                    </label>
                    <label className="field-block">
                      <span>비교 항목</span>
                      <select value={compareDraft.right} onChange={(event) => setCompareDraft((prev) => ({ ...prev, right: event.target.value as NumericField }))}>
                        {compareRightOptions.map((item) => (
                          <option key={item.value} value={item.value}>
                            {item.label}
                          </option>
                        ))}
                      </select>
                    </label>
                    <button type="button" className="scanner-rule-apply" onClick={() => setCompareRule(compareDraft)}>
                      적용
                    </button>
                  </>
                ) : null}
              </>
            ) : (
              <span className="scanner-rule-empty">추가 가능한 상세 필터가 모두 적용되었습니다.</span>
            )}
          </div>
        </details>

        <div className="scanner-chip-row" aria-label="적용된 검색 조건">
          {activeChips.length ? (
            activeChips.map((chip) => (
              <button key={chip.key} type="button" onClick={chip.clear}>
                {chip.label}
                <span aria-hidden="true">×</span>
              </button>
            ))
          ) : (
            <span>적용된 상세 조건 없음</span>
          )}
        </div>

        <div className="subrail">
          <span>{`표시 ${formatInteger(visibleRows.length)} / ${formatInteger(filteredRows.length)}`}</span>
          <span>{`필터 ${formatInteger(activeChips.length)}개`}</span>
          <span>{`최대 표시 ${formatInteger(DISPLAY_LIMIT)}개`}</span>
          <span>{`업데이트 ${formatDateTime(snapshotMeta?.snapshot_updated_at ?? scannedAt)}`}</span>
          {staleDeltaMinutes > 0 ? <span>{`지연 ${formatInteger(staleDeltaMinutes)}분`}</span> : null}
        </div>

        <ScannerPublicOverview
          rows={visibleRows}
          contextLabel={snapshotQuery.isLoading ? "불러오는 중" : "종목 흐름"}
          showSnapshotStrip={false}
          tableClassName="data-table scanner-data-table"
          tableStyle={scannerTableStyle}
          onNameColumnResizeStart={handleNameColumnResizeStart}
          topHrefBuilder={(row) => `/stocks/${row.code}`}
          renderCodeCell={(row) => <Link to={`/stocks/${row.code}`}>{row.code}</Link>}
          renderNameCell={(row) => (
            <div className="cell-stack">
              <Link to={`/stocks/${row.code}`}>{row.name || row.code}</Link>
              <span className="cell-subtle">{formatRowCategoryLabel(row)}</span>
            </div>
          )}
          renderStateCell={(row) => (
            <div className="cell-stack">
              <StatusBadge tone={toneForSignalState(row.signal_state)}>{SIGNAL_LABELS[row.signal_state] || row.signal_state}</StatusBadge>
              <span className="cell-subtle">{SIGNAL_EXPLANATIONS[row.signal_state] || "현재 흐름을 확인합니다"}</span>
            </div>
          )}
          renderTotalCell={(row) => (
            <div className="cell-stack">
              <strong className="table-emphasis">{formatNumber(row.total_score, 1)}</strong>
              <span className="cell-subtle">{`RS ${formatNumber(row.rs_score, 1)} · 품질 ${formatNumber(row.quality_score, 1)}`}</span>
            </div>
          )}
          renderPatternCell={(row) => (
            <div className="cell-stack">
              <strong>{formatPatternLabel(row.pattern_name)}</strong>
              <span className="cell-subtle">{`패턴 ${formatNumber(row.pattern_score, 1)} · 20일선 ${formatNumber(row.gap20, 2)}`}</span>
            </div>
          )}
          trailingColumns={[
            {
              header: "변동성",
              dataLabel: "변동성",
              renderCell: (row) => (
                <div className="cell-stack">
                  <strong>{`ATR ${formatNumber(row.atr, 2)}`}</strong>
                  <span className="cell-subtle">{`거래량 ${formatNumber(row.vol_ratio, 2)} · 60일선 ${formatNumber(row.gap60, 2)}`}</span>
                </div>
              ),
            },
            {
              header: "흐름",
              dataLabel: "흐름",
              renderCell: (row) => (
                <div className="cell-stack">
                  <strong>{`상승 ${formatNumber(row.bullish_score, 1)}`}</strong>
                  <span className="cell-subtle">{`약세 ${formatNumber(row.bearish_score, 1)} · 이탈 ${formatNumber(row.breakdown_score, 1)}`}</span>
                </div>
              ),
            },
            {
              header: "다음",
              dataLabel: "다음",
              renderCell: (row) => (
                <Link className="table-action-link" to={`/stocks/${row.code}`}>
                  상세
                </Link>
              ),
            },
          ]}
          emptyTitle={snapshotQuery.isLoading ? "종목 흐름을 불러오는 중" : "조건에 맞는 종목이 없습니다"}
          emptyDescription={
            hasDataConnectionIssue
              ? "데이터가 연결되면 종목 검색 결과가 표시됩니다."
              : isKnownEmptyIndustry
                ? "현재 스캔 표에는 없지만 산업군 리서치에서 흐름을 볼 수 있습니다."
                : "검색어나 필터를 바꿔 다시 확인해보세요."
          }
        />
        {hiddenRowCount ? <p className="scanner-limit-note">{`${formatInteger(hiddenRowCount)}개 결과는 검색어나 분류 필터를 더 좁히면 확인하기 쉽습니다.`}</p> : null}
      </Panel>
    </div>
  );
}
