import { mkdir, readFile, writeFile } from "node:fs/promises";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const SITE_ORIGIN = "https://kstockclock.com";
const DEFAULT_MINIMUM_STOCK_COVERAGE_RATIO = 0.9;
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

function resolveMinimumCoverageRatio(manifest = null) {
  const flagIndex = process.argv.indexOf("--minimum-coverage-ratio");
  const raw = flagIndex === -1
    ? manifest?.deployment_contract?.minimum_stock_coverage_ratio
    : process.argv[flagIndex + 1];
  const value = raw === undefined ? DEFAULT_MINIMUM_STOCK_COVERAGE_RATIO : Number(raw);
  if (!Number.isFinite(value) || value <= 0 || value > 1) {
    throw new Error("minimum stock coverage ratio must be within (0, 1]");
  }
  return value;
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

function requiredText(value) {
  return typeof value === "string" && value.trim() !== "";
}

function requiredNumber(value) {
  return typeof value === "number" && Number.isFinite(value);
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
  const taxonomyPath = join(distDir, "data", "longterm-taxonomy.json");
  const [baseShell, manifest, scanSnapshot, taxonomy] = await Promise.all([
    readFile(indexPath, "utf8"),
    readJson(manifestPath),
    readJson(scanPath),
    readJson(taxonomyPath),
  ]);
  const expectedStockCount = resolveExpectedStockCount(manifest);
  const minimumCoverageRatio = resolveMinimumCoverageRatio(manifest);
  const qualityReportPath = String(process.env.KSTOCK_QUALITY_REPORT || "").trim();
  let acceptedCodeSet = null;
  if (qualityReportPath) {
    const qualityReport = await readJson(resolve(qualityReportPath));
    const acceptedCodes = qualityReport?.partial_release?.accepted_codes;
    if (qualityReport?.ok !== true || !Array.isArray(acceptedCodes) || acceptedCodes.length === 0) {
      throw new Error("quality report has no accepted stock universe for route shell generation");
    }
    acceptedCodeSet = new Set(acceptedCodes.map((code) => String(code || "").trim()));
  }

  if (!Array.isArray(scanSnapshot.rows)) {
    throw new Error("scan-snapshot.json must contain a rows array");
  }
  if (!Array.isArray(taxonomy.industries)) {
    throw new Error("longterm-taxonomy.json must contain an industries array");
  }
  if (!Array.isArray(manifest.stock_exports)) {
    throw new Error("manifest.json must contain a stock_exports array");
  }
  if (Number(scanSnapshot.snapshot?.total_scanned) !== scanSnapshot.rows.length) {
    throw new Error("scan-snapshot.json total_scanned must equal rows");
  }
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

  const releaseWarnings = [];
  if (Number(manifest.deployment_contract?.expected_stock_count) !== expectedStockCount) {
    releaseWarnings.push(`deployment expected stock count differs: ${manifest.deployment_contract?.expected_stock_count} != ${expectedStockCount}`);
  }
  const expectedStockCountMode = String(
    manifest.deployment_contract?.expected_stock_count_mode || "exact",
  ).toLowerCase();
  const minimumStockCount = Number(manifest.deployment_contract?.min_scan_rows);
  if (!["exact", "maximum", "coverage"].includes(expectedStockCountMode)) {
    releaseWarnings.push(`unknown expected_stock_count_mode=${expectedStockCountMode}; coverage mode applied`);
  }
  if (expectedStockCountMode === "exact" && scanSnapshot.rows.length !== expectedStockCount) {
    releaseWarnings.push(`legacy exact stock count differs: actual=${scanSnapshot.rows.length} expected=${expectedStockCount}`);
  }
  if (["maximum", "coverage"].includes(expectedStockCountMode)) {
    if (!Number.isInteger(minimumStockCount) || minimumStockCount <= 0 || minimumStockCount > expectedStockCount) {
      throw new Error("manifest deployment_contract.min_scan_rows must be a valid production minimum");
    }
    if (scanSnapshot.rows.length < minimumStockCount || scanSnapshot.rows.length > expectedStockCount) {
      throw new Error(
        `scan stock count outside allowed range; actual=${scanSnapshot.rows.length} minimum=${minimumStockCount} maximum=${expectedStockCount}`,
      );
    }
  }
  const stockDetailLimit = Number(manifest.stock_detail_limit);
  const contractStockDetailLimit = Number(manifest.deployment_contract?.stock_detail_limit);
  const maxStockCount = Number(manifest.deployment_contract?.max_stock_count);
  if (
    !Number.isInteger(stockDetailLimit)
    || stockDetailLimit < 1
    || contractStockDetailLimit < 1
    || !Number.isInteger(maxStockCount)
    || maxStockCount < stockDetailLimit
  ) {
    throw new Error("manifest stock_detail_limit/max_stock_count must be positive and parse-compatible");
  }
  const countFields = [["scan_rows", scanSnapshot.rows.length]];
  for (const [field, expected] of countFields) {
    if (Number(manifest[field]) !== expected) {
      releaseWarnings.push(`manifest ${field} differs; actual=${manifest[field]} expected=${expected}`);
    }
  }

  const scanRowByCode = new Map(scanSnapshot.rows.map((row) => [row.code.trim(), row]));
  const stockCodes = [];
  const rejectedStocks = [];
  manifest.stock_exports.forEach((stock) => {
    const code = String(stock?.code || "").trim();
    if (acceptedCodeSet && !acceptedCodeSet.has(code)) {
      rejectedStocks.push({ code, reason: "quality_report_quarantine" });
    } else if (/^[0-9]{6}$/.test(code) && scanRowByCode.has(code) && !stockCodes.includes(code)) {
      stockCodes.push(code);
    } else {
      rejectedStocks.push({
        code,
        reason: "invalid_or_duplicate_stock_export",
      });
    }
  });
  stockCodes.sort();
  for (const code of scanCodes) {
    if (!stockCodes.includes(code) && !rejectedStocks.some((row) => row.code === code)) {
      rejectedStocks.push({ code, reason: "stock_export_missing" });
    }
  }
  const stockCoverageRatio = stockCodes.length / scanCodes.length;
  if (stockCodes.length === 0) {
    throw new Error("route shell generation blocked: zero accepted stocks");
  }
  if (stockCoverageRatio + Number.EPSILON < minimumCoverageRatio) {
    throw new Error(
      `route shell stock coverage is below minimum; accepted=${stockCodes.length} source=${scanCodes.length} coverage=${stockCoverageRatio.toFixed(6)} minimum=${minimumCoverageRatio.toFixed(6)}`,
    );
  }
  if (rejectedStocks.length > 0) releaseWarnings.push(`${rejectedStocks.length} stock route(s) quarantined`);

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
  await writeFile(
    join(distDir, "data", "route-shell-release-report.json"),
    `${JSON.stringify({
      policy: "partial-stock-release-v1",
      status: rejectedStocks.length ? "partial" : "complete",
      source_count: scanCodes.length,
      accepted_count: stockCodes.length,
      rejected_count: rejectedStocks.length,
      coverage_ratio: Number(stockCoverageRatio.toFixed(8)),
      minimum_coverage_ratio: minimumCoverageRatio,
      accepted_codes: stockCodes,
      rejected: rejectedStocks,
      warnings: releaseWarnings,
    }, null, 2)}\n`,
    "utf8",
  );

  console.log(
    `Generated ${routeShells.length} route shells and ${new Set(sitemapRoutes).size} sitemap URLs (${industryKeys.length} industries, ${stockCodes.length} stocks).`,
  );
  for (const warning of releaseWarnings) console.warn(`WARN: ${warning}`);
}

await main();
