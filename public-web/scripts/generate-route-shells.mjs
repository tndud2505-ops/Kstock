import { mkdir, readFile, writeFile } from "node:fs/promises";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const SITE_ORIGIN = "https://kstockclock.com";
const SCANNER_MAX_AGE_MS = 72 * 60 * 60 * 1000;
const LONGTERM_MAX_AGE_MS = 7 * 24 * 60 * 60 * 1000;
const FIXED_ROUTES = [
  "/anomaly",
  "/simulation",
  "/rs",
  "/longterm",
  "/methodology",
  "/about",
  "/contact",
  "/privacy",
  "/terms",
  "/disclaimer",
];
const ROUTE_META_PATTERN = /\s*<!-- route-meta:start -->[\s\S]*?<!-- route-meta:end -->\s*/g;
const CANONICAL_TAG_PATTERN = /\s*<link\s+[^>]*rel=["']canonical["'][^>]*\/?>\s*/gi;
const ROBOTS_TAG_PATTERN = /\s*<meta\s+[^>]*name=["']robots["'][^>]*\/?>\s*/gi;
const TITLE_TAG_PATTERN = /\s*<title\b[^>]*>[\s\S]*?<\/title>\s*/gi;
const DESCRIPTION_TAG_PATTERN = /\s*<meta\s+[^>]*name=["']description["'][^>]*\/?>\s*/gi;

const scriptDir = dirname(fileURLToPath(import.meta.url));
const projectDir = resolve(scriptDir, "..");

function resolveDistDir() {
  const flagIndex = process.argv.indexOf("--dist-dir");
  if (flagIndex === -1) return resolve(projectDir, "dist");

  const value = process.argv[flagIndex + 1];
  if (!value || value.startsWith("--")) {
    throw new Error("--dist-dir requires a directory path");
  }
  return resolve(process.cwd(), value);
}

function resolveExpectedStockCount(manifest = null) {
  const flagIndex = process.argv.indexOf("--test-stock-count");
  if (flagIndex !== -1) {
    if (process.env.NODE_ENV !== "test") {
      throw new Error("--test-stock-count is only available when NODE_ENV=test");
    }
    const value = Number(process.argv[flagIndex + 1]);
    if (!Number.isInteger(value) || value <= 0) {
      throw new Error("--test-stock-count requires a positive integer");
    }
    return value;
  }

  // The generated manifest is the authority for the current active universe.
  const manifestCount = Number(manifest?.deployment_contract?.expected_stock_count);
  if (Number.isInteger(manifestCount) && manifestCount > 0) {
    return manifestCount;
  }
  throw new Error("manifest deployment_contract.expected_stock_count must be a positive integer");
}

async function readJson(path) {
  const content = await readFile(path, "utf8");
  return JSON.parse(content.replace(/^\uFEFF/, ""));
}

function normalizeIndustryKey(value) {
  if (typeof value !== "string") return null;
  const normalized = value.trim().replace(/[\s-]+/g, "_").toLowerCase();
  return normalized && /^[a-z0-9_]+$/.test(normalized) ? normalized : null;
}

function requiredValue(value) {
  return value !== null && value !== undefined && (typeof value !== "string" || value.trim() !== "");
}

function requiredText(value) {
  return typeof value === "string" && value.trim() !== "";
}

function requiredNumber(value) {
  return typeof value === "number" && Number.isFinite(value);
}

function assertFreshTimestamp(value, label, maxAgeMs) {
  const timestamp = Date.parse(String(value || ""));
  if (!Number.isFinite(timestamp)) throw new Error(`${label} must be an ISO-8601 timestamp`);
  const ageMs = Date.now() - timestamp;
  if (ageMs < -5 * 60 * 1000) throw new Error(`${label} is unexpectedly in the future`);
  if (ageMs >= maxAgeMs) throw new Error(`${label} is stale`);
}

function validCandle(candle) {
  if (!candle || typeof candle !== "object" || !Number.isFinite(candleDateMs(candle.date))) return false;
  const values = [candle.open, candle.high, candle.low, candle.close, candle.volume].map(Number);
  if (!values.every(Number.isFinite)) return false;
  const [open, high, low, close, volume] = values;
  return (
    open > 0 &&
    high > 0 &&
    low > 0 &&
    close > 0 &&
    volume >= 0 &&
    high >= Math.max(open, close) &&
    high >= low &&
    low <= Math.min(open, close)
  );
}

function candleDateMs(value) {
  const text = String(value || "").trim();
  const compact = text.match(/^(\d{4})(\d{2})(\d{2})$/);
  const normalized = compact ? `${compact[1]}-${compact[2]}-${compact[3]}` : text;
  const timestamp = Date.parse(normalized);
  return Number.isFinite(timestamp) ? timestamp : NaN;
}

async function validateStockExport(distDir, stock, expectedRow, scannerTimestamp) {
  const code = typeof stock?.code === "string" ? stock.code.trim() : "";
  if (!/^[0-9]{6}$/.test(code)) {
    throw new Error(`manifest contains an invalid stock code: ${code || "(empty)"}`);
  }

  const expectedDetail = `data/stocks/${code}.json`;
  const expectedChart = `data/stocks/${code}-chart.json`;
  if (stock.detail !== expectedDetail || stock.chart !== expectedChart) {
    throw new Error(`manifest stock paths do not match the route contract: ${code}`);
  }

  const [detail, chart] = await Promise.all([
    readJson(join(distDir, ...expectedDetail.split("/"))),
    readJson(join(distDir, ...expectedChart.split("/"))),
  ]);
  for (const field of ["code", "name", "group_key", "signal_state", "pattern_name", "primary_chart_state", "scanned_at"]) {
    if (!requiredText(detail?.[field])) throw new Error(`stock detail ${code} is missing required text field: ${field}`);
  }
  for (const field of ["total_score", "rs_score", "quality_score", "pattern_score"]) {
    if (!requiredNumber(detail?.[field])) throw new Error(`stock detail ${code} is missing required numeric field: ${field}`);
  }
  if (!Array.isArray(detail?.signal_reasons) || detail.signal_reasons.filter(requiredText).length === 0) {
    throw new Error(`stock detail ${code} must include at least one signal reason`);
  }
  if (String(detail.code) !== code) {
    throw new Error(`stock detail code mismatch: ${code}`);
  }
  for (const field of ["code", "name", "group_key", "signal_state", "pattern_name", "primary_chart_state", "scanned_at"]) {
    if (String(detail[field]) !== String(expectedRow[field])) {
      throw new Error(`stock detail ${code} does not match scanner field: ${field}`);
    }
  }
  for (const field of ["total_score", "rs_score", "quality_score", "pattern_score"]) {
    if (Math.abs(detail[field] - expectedRow[field]) > 0.000001) {
      throw new Error(`stock detail ${code} does not match scanner numeric field: ${field}`);
    }
  }
  if (String(chart?.code || "") !== code || !requiredValue(chart?.name) || !requiredValue(chart?.period)) {
    throw new Error(`stock chart metadata is incomplete: ${code}`);
  }
  const candles = Array.isArray(chart.candles) ? chart.candles : [];
  const validCandles = candles.filter(validCandle);
  if (validCandles.length < 20 || validCandles.length !== candles.length) {
    throw new Error(`stock chart ${code} must contain only valid candles and at least 20; valid=${validCandles.length}`);
  }
  const candleDates = validCandles.map((candle) => candleDateMs(candle.date));
  if (new Set(candleDates).size !== candleDates.length || candleDates.some((date, index) => index > 0 && date <= candleDates[index - 1])) {
    throw new Error(`stock chart ${code} candle dates must be unique and strictly ascending`);
  }
  const chartAgeMs = scannerTimestamp - candleDates.at(-1);
  if (chartAgeMs > LONGTERM_MAX_AGE_MS || chartAgeMs < -24 * 60 * 60 * 1000) {
    throw new Error(`stock chart ${code} latest candle is inconsistent with scanner data`);
  }
  return code;
}

function escapeHtml(value) {
  return String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function addRouteMeta(html, route, robots, metadata = {}) {
  let cleanHtml = html
    .replace(ROUTE_META_PATTERN, "\n")
    .replace(CANONICAL_TAG_PATTERN, "\n")
    .replace(ROBOTS_TAG_PATTERN, "\n");
  if (metadata.title) cleanHtml = cleanHtml.replace(TITLE_TAG_PATTERN, "\n");
  if (metadata.description) cleanHtml = cleanHtml.replace(DESCRIPTION_TAG_PATTERN, "\n");
  const headEnd = cleanHtml.indexOf("</head>");
  if (headEnd === -1) {
    throw new Error("dist/index.html must contain a closing head tag");
  }

  const canonical = new URL(route, SITE_ORIGIN).href;
  const routeMeta = [
    ...(metadata.title ? [`    <title>${escapeHtml(metadata.title)}</title>`] : []),
    ...(metadata.description
      ? [`    <meta name="description" content="${escapeHtml(metadata.description)}" />`]
      : []),
    "    <!-- route-meta:start -->",
    `    <link rel="canonical" href="${canonical}" />`,
    `    <meta name="robots" content="${robots}" />`,
    "    <!-- route-meta:end -->",
  ].join("\n");

  return `${cleanHtml.slice(0, headEnd)}${routeMeta}\n  ${cleanHtml.slice(headEnd)}`;
}

function outputPathForRoute(distDir, route) {
  const segments = route.split("/").filter(Boolean);
  const fileName = `${segments.pop()}.html`;
  return join(distDir, ...segments, fileName);
}

async function writeRouteShell(distDir, baseShell, route, robots, metadata = {}) {
  const outputPath = outputPathForRoute(distDir, route);
  await mkdir(dirname(outputPath), { recursive: true });
  await writeFile(outputPath, addRouteMeta(baseShell, route, robots, metadata), "utf8");
}

function sitemapXml(routes) {
  const entries = [...new Set(routes)]
    .map((route) => `  <url>\n    <loc>${new URL(route, SITE_ORIGIN).href}</loc>\n  </url>`)
    .join("\n");
  return `<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n${entries}\n</urlset>\n`;
}

async function main() {
  const distDir = resolveDistDir();
  const indexPath = join(distDir, "index.html");
  const manifestPath = join(distDir, "data", "manifest.json");
  const scanPath = join(distDir, "data", "scan-snapshot.json");
  const longtermPath = join(distDir, "data", "longterm-summary.json");
  const taxonomyPath = join(distDir, "data", "longterm-taxonomy.json");
  const [baseShell, manifest, scanSnapshot, longtermSummary, taxonomy] = await Promise.all([
    readFile(indexPath, "utf8"),
    readJson(manifestPath),
    readJson(scanPath),
    readJson(longtermPath),
    readJson(taxonomyPath),
  ]);
  const expectedStockCount = resolveExpectedStockCount(manifest);

  if (!Array.isArray(scanSnapshot.rows)) {
    throw new Error("scan-snapshot.json must contain a rows array");
  }
  if (!Array.isArray(taxonomy.industries)) {
    throw new Error("longterm-taxonomy.json must contain an industries array");
  }
  if (!Array.isArray(manifest.stock_exports)) {
    throw new Error("manifest.json must contain a stock_exports array");
  }
  if (scanSnapshot.snapshot?.snapshot_is_stale === true) {
    throw new Error("scan-snapshot.json is marked stale by the public API");
  }
  if (Number(scanSnapshot.snapshot?.total_scanned) !== scanSnapshot.rows.length) {
    throw new Error("scan-snapshot.json total_scanned must equal rows");
  }
  assertFreshTimestamp(scanSnapshot.snapshot?.scanned_at, "scanner data_as_of", SCANNER_MAX_AGE_MS);
  if (String(longtermSummary.freshness_status || "").toLowerCase() !== "fresh") {
    throw new Error("longterm-summary.json must have freshness_status=fresh");
  }
  assertFreshTimestamp(longtermSummary.snapshot_scanned_at, "longterm data_as_of", LONGTERM_MAX_AGE_MS);
  for (const row of scanSnapshot.rows) {
    for (const field of ["code", "name", "group_key", "signal_state", "pattern_name", "primary_chart_state", "scanned_at"]) {
      if (!requiredText(row?.[field])) throw new Error(`scan-snapshot.json row is missing required text field: ${field}`);
    }
    for (const field of ["total_score", "rs_score", "quality_score", "pattern_score"]) {
      if (!requiredNumber(row?.[field])) throw new Error(`scan-snapshot.json row ${row.code} is missing numeric field: ${field}`);
    }
    if (!Array.isArray(row.signal_reasons) || row.signal_reasons.filter(requiredText).length === 0) {
      throw new Error(`scan-snapshot.json row ${row.code} must include at least one signal reason`);
    }
  }

  const industryKeys = [
    ...new Set(
      taxonomy.industries
        .map((row) => normalizeIndustryKey(row?.group_key || row?.industry))
        .filter(Boolean),
    ),
  ].sort();
  const scanCodes = [
    ...new Set(
      scanSnapshot.rows
        .map((row) => (typeof row?.code === "string" ? row.code.trim() : ""))
        .filter((code) => /^[0-9]{6}$/.test(code)),
    ),
  ].sort();
  if (scanCodes.length !== scanSnapshot.rows.length) {
    throw new Error("scan-snapshot.json stock codes must be valid and unique");
  }

  if (Number(manifest.deployment_contract?.expected_stock_count) !== expectedStockCount) {
    throw new Error(`manifest deployment_contract.expected_stock_count must be ${expectedStockCount}`);
  }
  const expectedStockCountMode = String(
    manifest.deployment_contract?.expected_stock_count_mode || "exact",
  ).toLowerCase();
  const minimumStockCount = Number(manifest.deployment_contract?.min_scan_rows);
  if (!["exact", "maximum"].includes(expectedStockCountMode)) {
    throw new Error("manifest deployment_contract.expected_stock_count_mode must be exact or maximum");
  }
  if (expectedStockCountMode === "exact" && scanSnapshot.rows.length !== expectedStockCount) {
    throw new Error(
      `scan stock count mismatch; actual=${scanSnapshot.rows.length} expected=${expectedStockCount}`,
    );
  }
  if (expectedStockCountMode === "maximum") {
    if (!Number.isInteger(minimumStockCount) || minimumStockCount <= 0 || minimumStockCount > expectedStockCount) {
      throw new Error("manifest deployment_contract.min_scan_rows must be a valid production minimum");
    }
    if (scanSnapshot.rows.length < minimumStockCount || scanSnapshot.rows.length > expectedStockCount) {
      throw new Error(
        `scan stock count outside allowed range; actual=${scanSnapshot.rows.length} minimum=${minimumStockCount} maximum=${expectedStockCount}`,
      );
    }
  }
  if (manifest.deployment_contract?.allow_partial_stock_details !== false) {
    throw new Error("manifest must disable partial stock details");
  }
  const stockDetailLimit = Number(manifest.stock_detail_limit);
  const contractStockDetailLimit = Number(manifest.deployment_contract?.stock_detail_limit);
  const maxStockCount = Number(manifest.deployment_contract?.max_stock_count);
  if (
    !Number.isInteger(stockDetailLimit)
    || stockDetailLimit !== scanSnapshot.rows.length
    || contractStockDetailLimit !== stockDetailLimit
    || !Number.isInteger(maxStockCount)
    || maxStockCount < stockDetailLimit
  ) {
    throw new Error("manifest stock_detail_limit must exactly cover the active common universe");
  }
  if (Number(manifest.warning_count) !== 0 || Number(manifest.deployment_contract?.warning_count) !== 0) {
    throw new Error("manifest warning_count must be zero");
  }
  const countFields = [
    ["scan_rows", scanSnapshot.rows.length],
    ["total_stock_count", scanSnapshot.rows.length],
    ["successful_detail_count", scanSnapshot.rows.length],
    ["chart_count", scanSnapshot.rows.length],
  ];
  for (const [field, expected] of countFields) {
    if (Number(manifest[field]) !== expected) {
      throw new Error(`manifest ${field} mismatch; actual=${manifest[field]} expected=${expected}`);
    }
  }
  if (manifest.stock_exports.length !== scanSnapshot.rows.length) {
    throw new Error(
      `manifest stock_exports mismatch; actual=${manifest.stock_exports.length} expected=${scanSnapshot.rows.length}`,
    );
  }

  const scanRowByCode = new Map(scanSnapshot.rows.map((row) => [row.code.trim(), row]));
  const scannerTimestamp = Date.parse(scanSnapshot.snapshot.scanned_at);
  const stockCodes = (
    await Promise.all(
      manifest.stock_exports.map((stock) => validateStockExport(distDir, stock, scanRowByCode.get(stock.code), scannerTimestamp)),
    )
  ).sort();
  if (new Set(stockCodes).size !== stockCodes.length || stockCodes.join(",") !== scanCodes.join(",")) {
    throw new Error("manifest, stock files, and scanner stock codes must match exactly");
  }

  await writeFile(indexPath, addRouteMeta(baseShell, "/", "index,follow"), "utf8");
  const routeShells = [
    ...FIXED_ROUTES.map((route) => ({ route, robots: "index,follow" })),
    ...industryKeys.map((industry) => ({ route: `/longterm/${industry}`, robots: "index,follow" })),
    ...stockCodes.map((code) => {
      const name = String(scanRowByCode.get(code)?.name || code).trim();
      return {
        route: `/stocks/${code}`,
        robots: "index,follow",
        metadata: {
          title: `${name} (${code}) 종목정보 | K Stock`,
          description: `${name}(${code})의 차트, 비교점수, RS, 품질, 패턴 정보를 공개 데이터 기준으로 확인합니다.`,
        },
      };
    }),
  ];
  for (const { route, robots, metadata } of routeShells) {
    await writeRouteShell(distDir, baseShell, route, robots, metadata);
  }

  const sitemapRoutes = [
    "/",
    ...FIXED_ROUTES,
    ...industryKeys.map((industry) => `/longterm/${industry}`),
    ...stockCodes.map((code) => `/stocks/${code}`),
  ];
  await writeFile(join(distDir, "sitemap.xml"), sitemapXml(sitemapRoutes), "utf8");

  console.log(
    `Generated ${routeShells.length} route shells and ${new Set(sitemapRoutes).size} sitemap URLs (${industryKeys.length} industries, ${stockCodes.length} stocks).`,
  );
}

await main();
