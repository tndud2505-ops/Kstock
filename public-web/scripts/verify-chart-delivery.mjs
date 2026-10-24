/** Release gate for precomputed, static-only chart analysis; never computes. */
import { readFile, access } from "node:fs/promises";
import { resolve, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import { createHash } from "node:crypto";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const dist = resolve(root, "dist");
const read = async (path) => JSON.parse((await readFile(path, "utf8")).replace(/^\uFEFF/, ""));
const hash = (bytes) => createHash("sha256").update(bytes).digest("hex");
const manifest = await read(resolve(dist, "data/manifest.json"));
const descriptor = manifest.artifact_hashes?.["data/chart-analysis.json"];
if (!descriptor || descriptor.path !== "data/chart-analysis.json")
  throw new Error("Precompute chart analysis before release; browser scanning is not a fallback");
const bytes = await readFile(resolve(dist, descriptor.path));
if (hash(bytes) !== descriptor.sha256 || bytes.length !== descriptor.bytes)
  throw new Error("Published chart index hash/size mismatch");
const index = JSON.parse(bytes.toString("utf8"));
const scannerBytes = await readFile(resolve(dist, "data/scan-snapshot.json"));
if (index.scanner_sha256 !== hash(scannerBytes) || !["none", "public_comparison_only"].includes(index.score_effect))
  throw new Error("Chart analysis and scanner inputs disagree");
if (index.score_effect === "public_comparison_only" && Object.values(index.rows).some(row =>
  row.comparison && (row.comparison.score_effect !== "public_comparison_only" || row.comparison.window !== 120)))
  throw new Error("Chart comparison exceeds public-only authority or fixed window");
const routes = await read(resolve(dist, "_routes.json"));
if (!routes.exclude?.includes("/data/*") || !routes.exclude?.includes("/assets/*"))
  throw new Error("Chart/static files must not invoke Pages Functions");
for (const worker of ["_worker.js", "_worker.js/index.js"]) {
  let exists = false;
  try { await access(resolve(dist, worker)); exists = true; } catch { /* no worker */ }
  if (exists) throw new Error("Unexpected Worker in the static chart release");
}
console.log(JSON.stringify({chart_analysis: "precomputed_static", rows: Object.keys(index.rows).length,
  daily_browser_detection: false, interval_patterns: "display_only_on_demand", data_functions_excluded: true}));
