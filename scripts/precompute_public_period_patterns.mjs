/** Enrich the existing public index after history export. Daily score bytes stay untouched. */
import { readFileSync, writeFileSync, renameSync } from "node:fs";
import { resolve } from "node:path";
import { createHash } from "node:crypto";
import { aggregateChart } from "../ui-shared/components/chartTimeframe.ts";
import { analyzeClosedPeriodPatterns } from "../public-web/src/features/chartPatterns/periodPatternAnalysis.ts";

const hash = bytes => createHash("sha256").update(bytes).digest("hex");
const read = path => JSON.parse(readFileSync(path, "utf8").replace(/^\uFEFF/, ""));
const input = JSON.parse(readFileSync(0, "utf8"));
const root = resolve(input.data_root), index = read(resolve(root, "chart-analysis.json"));
if (hash(readFileSync(resolve(root, "scan-snapshot.json"))) !== index.scanner_sha256) throw new Error("Scanner identity mismatch");
const originalRows = input.verify ? structuredClone(index.rows) : null;
const fields = ["id", "kind", "stage", "direction", "asOf", "startDate", "knownAt", "eventDate", "barsAgo", "breakoutDate", "volumeRatio"];
const receipt = { computed: 0, unavailable: 0, warnings: [] };
// Verification compares only rows whose published inputs exist; quarantined stocks stay warnings.
const unavailableCodes = new Set();
for (const [code, row] of Object.entries(index.rows)) {
  try {
    if (!/^\d{6}$/.test(code) || !row.detail) throw new Error("차트 자료 없음");
    const recentBytes = readFileSync(resolve(root, "stocks", `${code}-chart.json`));
    if (hash(recentBytes) !== row.chart_sha256) throw new Error("최근 차트 무결성 불일치");
    const recent = JSON.parse(recentBytes.toString("utf8").replace(/^\uFEFF/, ""));
    const descriptor = input.chart_history?.stocks?.[code];
    let chart = recent, sourceHash = row.chart_sha256;
    if (descriptor) {
      if (descriptor.path !== `data/chart-history/${code}-${descriptor.sha256}.json` || !/^[a-f0-9]{64}$/.test(descriptor.sha256)) throw new Error("과거 자료 경로 오류");
      const bytes = readFileSync(resolve(root, descriptor.path.slice(5)));
      if (bytes.length !== descriptor.bytes || hash(bytes) !== descriptor.sha256) throw new Error("과거 자료 무결성 불일치");
      chart = JSON.parse(bytes.toString("utf8")); sourceHash = descriptor.sha256;
      if (chart.code !== code || chart.candles?.length !== descriptor.bars || chart.candles.at(-1)?.date !== descriptor.end) throw new Error("과거 자료 종목·기간 불일치");
      const byDate = new Map(chart.candles.map(bar => [bar.date.replaceAll("-", ""), bar]));
      if (recent.candles.some(bar => ["open", "high", "low", "close", "volume"].some(field => byDate.get(bar.date.replaceAll("-", ""))?.[field] !== bar[field]))) throw new Error("최근·과거 가격 불일치");
    }
    row.period_patterns = Object.fromEntries(["week", "month"].map(interval => {
      const { analysis } = analyzeClosedPeriodPatterns(aggregateChart(chart, interval, index.market_calendar).candles);
      return [interval, { ...analysis, matches: analysis.matches.map(match => Object.fromEntries(fields.map(field => [field, match[field]]))) }];
    }));
    row.period_source_sha256 = sourceHash;
    receipt.computed++;
  } catch (error) {
    row.period_patterns = Object.fromEntries(["week", "month"].map(interval => [interval, { status: "invalid", reason: "주·월봉 자료 확인 필요", bars: 0, asOf: null, matches: [] }]));
    delete row.period_source_sha256;
    unavailableCodes.add(code);
    receipt.unavailable++; receipt.warnings.push({ code, reason: String(error.message) });
  }
}
if (originalRows) {
  for (const [code, row] of Object.entries(index.rows)) {
    if (unavailableCodes.has(code)) continue;
    if (JSON.stringify(row.period_patterns) !== JSON.stringify(originalRows[code].period_patterns) || row.period_source_sha256 !== originalRows[code].period_source_sha256) throw new Error(`Period search/detail mismatch: ${code}`);
  }
  process.stdout.write(JSON.stringify({ verified: true, ...receipt }) + "\n");
  process.exit(0);
}
if (!receipt.computed) throw new Error("No usable period-pattern inputs; keep previous release");
index.period_pattern_version = "closed-period-geometry-v1";
const bytes = Buffer.from(JSON.stringify(index)), target = resolve(root, "chart-analysis.json"), temp = `${target}.${process.pid}.tmp`;
writeFileSync(temp, bytes); renameSync(temp, target);
process.stdout.write(JSON.stringify({ descriptor: { path: "data/chart-analysis.json", bytes: bytes.length, sha256: hash(bytes) }, receipt }) + "\n");
