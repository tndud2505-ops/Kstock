/** Data-factory entrypoint. No network, broker, score or order dependencies. */
import { readFileSync, writeFileSync, mkdirSync, renameSync } from "node:fs";
import { resolve, dirname, sep } from "node:path";
import { createHash } from "node:crypto";
import { gzipSync } from "node:zlib";
import { analyzeClassicPatterns, CLASSIC_PATTERN_VERSION } from "../public-web/src/features/chartPatterns/classicPatterns.ts";

import { computeChartComparison } from "../public-web/src/features/chartPatterns/comparisonScoring.ts";
import { withoutComparisonGeometry } from "../public-web/src/features/chartPatterns/comparisonPresentation.ts";
import { indicatorSearchColumns } from "../ui-shared/components/rsiSearchHistory.ts";

const hash = (value) => createHash("sha256").update(value).digest("hex");
const parse = (path) => JSON.parse(readFileSync(path, "utf8").replace(/^\uFEFF/, ""));
const write = (path, value) => {
  mkdirSync(dirname(path), { recursive: true });
  const bytes = Buffer.from(JSON.stringify(value));
  const temporary = `${path}.${process.pid}.tmp`;
  writeFileSync(temporary, bytes);
  renameSync(temporary, path);
  return { bytes: bytes.length, sha256: hash(bytes) };
};
const input = JSON.parse(readFileSync(0, "utf8"));
const root = resolve(input.data_root);
const previousRoot = input.previous_root ? resolve(input.previous_root) : root;
const scanBytes = readFileSync(resolve(root, "scan-snapshot.json"));
const scan = JSON.parse(scanBytes.toString("utf8").replace(/^\uFEFF/, ""));
if (!Array.isArray(scan.rows) || !scan.rows.length) throw new Error("Empty scanner input");
const codes = scan.rows.map((row) => row.code);
if (new Set(codes).size !== codes.length || codes.some((code) => !/^\d{6}$/.test(code))) throw new Error("Invalid scanner membership");
const accepted = new Set(input.accepted_codes);
let previous = null;
try { previous = parse(resolve(previousRoot, "chart-analysis.json")); } catch { /* optional reusable result */ }
const lookbacks = [60, 120, 240];
const index = {
  schema_version: 1, algorithm_version: CLASSIC_PATTERN_VERSION, logic_sha256: input.logic_sha256,
  scanner_as_of: scan.snapshot?.scanned_at ?? null, scanner_sha256: hash(scanBytes),
  market_calendar: input.market_calendar ?? null,
  comparison_as_of: input.comparison_as_of ?? null, default_window: 120, windows: lookbacks, score_effect: "public_comparison_only", rows: {},
  receipt: { computed: 0, reused: 0, unavailable: 0, warnings: [] },
};
const observation = ({ id, eventId, kind, stage, direction, asOf, startDate, knownAt, eventDate, barsAgo, breakoutDate, volumeRatio }) =>
  ({ id, eventId, kind, stage, direction, asOf, startDate, knownAt, eventDate, barsAgo, breakoutDate, volumeRatio });
const candleIdentity = (bars) => hash(JSON.stringify(bars.map((bar) =>
  [bar.date, bar.open ?? null, bar.high ?? null, bar.low ?? null, bar.close ?? null, bar.volume ?? null])));

for (const code of codes) {
  const facts = input.facts[code];
  if (!facts) throw new Error(`Missing shared facts: ${code}`);
  try {
    if (!accepted.has(code)) throw new Error("공개 차트 미제공 · 격리 또는 자료 부족");
    const chartBytes = readFileSync(resolve(root, "stocks", `${code}-chart.json`));
    const chart = JSON.parse(chartBytes.toString("utf8").replace(/^\uFEFF/, ""));
    if (chart.code !== code || !Array.isArray(chart.candles)) throw new Error("공개 차트 형식 오류");
    const chartHash = hash(chartBytes);
    const inputId = hash(`${input.logic_sha256}:${chartHash}:${index.scanner_as_of}:${index.comparison_as_of}`);
    let detail = null;
    const prior = previous?.rows?.[code];
    // An unchanged chart and calculation identity may reuse geometry, never stale facts.
    if (prior?.input_id === inputId && /^data\/chart-analysis\/\d{6}-[a-f0-9]{64}\.json$/.test(prior?.detail?.path ?? "")) {
      const path = resolve(previousRoot, prior.detail.path.slice(5));
      if (!path.startsWith(`${previousRoot}${sep}`)) throw new Error("Invalid reusable analysis path");
      try {
        const bytes = readFileSync(path);
        if (hash(bytes) === prior.detail.sha256) {
          const candidate = JSON.parse(bytes.toString("utf8"));
          if (candidate.code === code && candidate.input_id === inputId && candidate.schema_version === 1) detail = candidate;
        }
      } catch { /* repair just this stock */ }
    }
    if (detail) index.receipt.reused += 1;
    else {
      const windows = {};
      const events = new Map();
      for (const lookback of lookbacks) {
        const analysis = analyzeClassicPatterns(chart.candles, lookback);
        for (const match of analysis.matches) {
          // Same actual pivots across windows/stages = one event, not a bonus per name/window.
          const eventId = hash(JSON.stringify([code, match.kind, match.points.map((p) => [p.date, p.price])]));
          match.eventId = eventId;
          if (!events.has(eventId)) events.set(eventId, { eventId, kind: match.kind, observedIn: [] });
          events.get(eventId).observedIn.push({ window: lookback, matchId: match.id, stage: match.stage, knownAt: match.knownAt });
        }
        windows[lookback] = { ...analysis,
          source_bars: Math.min(chart.candles.length, lookback),
          ohlcv_sha256: candleIdentity(chart.candles.slice(-lookback)),
        };
      }
      detail = { schema_version: 1, algorithm_version: CLASSIC_PATTERN_VERSION,
        logic_sha256: input.logic_sha256, code, input_id: inputId, chart_sha256: chartHash,
        windows, comparison: input.comparisons?.[code]
          ? { ...input.comparisons[code], score_effect: "public_comparison_only" }
          : { ...computeChartComparison(undefined), status: "invalid", reason: "완료 거래일 공통 계산 자료 없음" }, events: [...events.values()], score_effect: "public_comparison_only" };
      index.receipt.computed += 1;
    }
    detail = { ...detail, facts, search_history: input.histories?.[code], scanner_as_of: index.scanner_as_of };
    if (detail.search_history?.dates?.length) {
      Object.assign(detail.search_history.columns, indicatorSearchColumns(chart, detail.search_history.dates, input.comparison_as_of));
    }
    // Immutable, content-addressed details prevent mixing two publication generations.
    const detailHash = hash(JSON.stringify(detail));
    const publicPath = `data/chart-analysis/${code}-${detailHash}.json`;
    const descriptor = { path: publicPath, ...write(resolve(root, publicPath.slice(5)), detail) };
    index.rows[code] = { code, facts, comparison: withoutComparisonGeometry(detail.comparison), search_history: detail.search_history, input_id: inputId, chart_sha256: chartHash, detail: descriptor,
      windows: Object.fromEntries(lookbacks.map((period) => {
        const { status, reason, bars, asOf, matches } = detail.windows[period];
        return [period, { status, reason, bars, asOf, matches: matches.filter((m) => m.barsAgo < 20).map(observation) }];
      })),
    };
  } catch (error) {
    index.receipt.unavailable += 1;
    const reason = error instanceof Error && /^[가-힣]/.test(error.message) ? error.message : "분석 자료 생성 실패";
    index.receipt.warnings.push({ code, reason });
    index.rows[code] = { code, facts, detail: null,
      windows: Object.fromEntries(lookbacks.map((period) => [period,
        { status: "invalid", reason, bars: 0, asOf: null, matches: [] }])),
    };
  }
}
if (!Object.values(index.rows).some((row) => row.detail)) throw new Error("No usable chart-analysis artifacts; keep the last successful release");
// Computed/reused are run receipts, not input identity. An unchanged data build
// must not invalidate every browser cache merely because it reused its geometry.
const { receipt, ...publishedIndex } = index;
// Keep the shared history below static-host file limits without reducing precision.
const histories = Object.fromEntries(Object.entries(publishedIndex.rows).flatMap(([code, row]) => row.search_history ? [[code, row.search_history]] : []));
const historyBody = { search_history_payload: gzipSync(Buffer.from(JSON.stringify(histories))).toString("base64") };
const historyPath = `data/chart-analysis/search-history-${hash(JSON.stringify(historyBody))}.json`;
const historyDescriptor = { path: historyPath, ...write(resolve(root, historyPath.slice(5)), historyBody) };
publishedIndex.search_history_artifact = historyDescriptor;
for (const row of Object.values(publishedIndex.rows)) delete row.search_history;
const descriptor = { path: "data/chart-analysis.json", ...write(resolve(root, "chart-analysis.json"), publishedIndex) };
process.stdout.write(JSON.stringify({ descriptor, search_history: historyDescriptor, receipt: index.receipt,
  details: Object.values(index.rows).flatMap((row) => row.detail ? [row.detail] : []),
}) + "\n");
