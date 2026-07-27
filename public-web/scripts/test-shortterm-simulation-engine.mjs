import assert from "node:assert/strict";
import { mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { pathToFileURL } from "node:url";
import typescript from "../node_modules/typescript/lib/typescript.js";

const enginePath = new URL("../src/simulation/shorttermSimulationEngine.ts", import.meta.url);
const temporaryDirectory = await mkdtemp(path.join(os.tmpdir(), "kstock-simulation-engine-"));

try {
  const source = await readFile(enginePath, "utf8");
  const output = typescript.transpileModule(source, {
    compilerOptions: {
      target: typescript.ScriptTarget.ES2020,
      module: typescript.ModuleKind.ESNext,
      strict: true,
    },
  }).outputText;
  const compiledPath = path.join(temporaryDirectory, "shorttermSimulationEngine.mjs");
  await writeFile(compiledPath, output, "utf8");
  const { summarizeShorttermSimulationBase } = await import(pathToFileURL(compiledPath).href);

  const base = {
    schema_version: 2,
    max_window: "1y",
    meta: {
      snapshot_scanned_at: "2025-07-03T18:00:00+09:00",
      simulation_filter_version: 3,
      raw_row_count: 2,
      raw_bullish_count: 2,
      included_row_count: 2,
      included_bullish_count: 2,
      excluded_row_count: 0,
      excluded_bullish_count: 0,
    },
    symbol_meta: [
      { code: "000001", name: "Alpha", group_key: "alpha", rs_score: 80 },
      { code: "000002", name: "Beta", group_key: "beta", rs_score: 75 },
    ],
    replays: [
      {
        code: "000001",
        name: "Alpha",
        rows: [
          { date: "20250701", open: 100, high: 102, low: 99, close: 100, trade_setup: "pullback", trade_side: "long", total_score: 80, pattern_score: 70, rs_score: 80, quality_score: 60, gap20: 1.5, gap60: 2, atr: 1, vol_ratio: 1.2, stop_loss: 90, target_1: 110 },
          { date: "20250702", open: 105, high: 111, low: 104, close: 110, trade_setup: "pullback", trade_side: "long", total_score: 80, pattern_score: 70, rs_score: 80, quality_score: 60, gap20: 1.5, gap60: 2, atr: 1, vol_ratio: 1.2, stop_loss: 90, target_1: 110 },
          { date: "20250703", open: 118, high: 121, low: 117, close: 120, trade_setup: "none", trade_side: "avoid", total_score: 40, pattern_score: 30, rs_score: 80, quality_score: 60, gap20: 1.5, gap60: 2, atr: 1, vol_ratio: 1.2, stop_loss: null, target_1: null },
        ],
      },
      {
        code: "000002",
        name: "Beta",
        rows: [
          { date: "20250701", open: 50, high: 51, low: 49, close: 50, trade_setup: "none", trade_side: "avoid", total_score: 40, pattern_score: 20, rs_score: 75, quality_score: 50, gap20: 1.5, gap60: 2, atr: 1, vol_ratio: 1.2, stop_loss: null, target_1: null },
          { date: "20250702", open: 50, high: 51, low: 49, close: 50, trade_setup: "none", trade_side: "avoid", total_score: 40, pattern_score: 20, rs_score: 75, quality_score: 50, gap20: 1.5, gap60: 2, atr: 1, vol_ratio: 1.2, stop_loss: null, target_1: null },
          { date: "20250703", open: 50, high: 51, low: 49, close: 50, trade_setup: "breakout", trade_side: "long", total_score: 75, pattern_score: 68, rs_score: 75, quality_score: 50, gap20: 1.5, gap60: 2, atr: 1, vol_ratio: 1.2, stop_loss: 45, target_1: 55 },
        ],
      },
    ],
  };

  const summary = summarizeShorttermSimulationBase(base, { window: "1y", industry: "all", top_n: 1, score_preset: "default" });
  assert.equal(summary.models.recommendation_lifecycle.trade_count, 2);
  assert.equal(summary.models.recommendation_lifecycle.cumulative_return_pct, 20);
  assert.equal(summary.models.recommendation_plan_guard.trade_count, 2);
  assert.equal(summary.models.recommendation_plan_guard.cumulative_return_pct, 10);
  assert.equal(summary.models.recommendation_plan_guard.trade_rows[0].exit_reason, "target_1");
  assert.equal(summary.models.recommendation_lifecycle.trade_rows[0].exit_reason, "signal_clear");
  assert.deepEqual(summary.filters.date_options, ["20250701", "20250702", "20250703"]);

  const filtered = summarizeShorttermSimulationBase(base, {
    window: "1y",
    industry: "beta",
    top_n: 1,
    start_date: "20250701",
    end_date: "20250703",
    score_preset: "custom",
    score_weights: { rs: 40, chart: 40, quality: 20 },
    quality_weights: { atr: 25, gap20: 25, gap60: 25, vol_ratio: 25 },
  });
  assert.equal(filtered.coverage.simulated_symbols, 2);
  assert.equal(filtered.models.recommendation_lifecycle.trade_count, 1);
  assert.equal(filtered.models.recommendation_lifecycle.trade_rows[0].code, "000002");

  console.log("shortterm simulation engine contract passed");
} finally {
  await rm(temporaryDirectory, { recursive: true, force: true });
}
