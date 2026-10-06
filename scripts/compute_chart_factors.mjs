/** One offline batch; no network, account, order or browser access. */
import { readFileSync } from "node:fs";
import { computeChartFactors } from "../public-web/src/features/chartPatterns/comparisonScoring.ts";
const input = JSON.parse(readFileSync(0, "utf8"));
const results = {};
for (const [id, item] of Object.entries(input)) {
  results[id] = computeChartFactors(item.candles, item.asOf);
}
process.stdout.write(JSON.stringify(results));
