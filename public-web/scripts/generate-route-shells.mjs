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
const FIXED_ROUTE_METADATA = {
  "/": {
    title: "한국 주식 종목 검색·비교 | K Stock",
    description: "한국 주식 종목을 검색하고 공개 데이터 기준 점수와 산업군 흐름을 비교합니다.",
  },
  "/anomaly": {
    title: "공매도·대차 데이터 | K Stock",
    description: "한국 주식의 공개 공매도·대차 관측값을 종목별로 비교합니다.",
  },
  "/simulation": {
    title: "종목검색 시뮬레이션 | K Stock",
    description: "종목 선별 조건을 과거 구간에 적용한 공개 시뮬레이션 결과를 비교합니다.",
  },
  "/rs": {
    title: "업종 리더·후발 분석 | K Stock",
    description: "업종별 리더와 후발 종목의 20일 수익률 격차와 일간 움직임 일치도를 비교합니다.",
  },
  "/longterm": {
    title: "국내 주식 업종 분석 | K Stock",
    description: "국내 주식 업종별 흐름과 전환 상태를 비교하고 같은 업종의 종목을 확인합니다.",
  },
  "/methodology": {
    title: "한국 주식 종목 분석 기준 | K Stock",
    description: "K Stock의 종목 검색·비교, 산업군 분석, 시뮬레이션 기준과 해석 제한을 안내합니다.",
  },
  "/about": {
    title: "K Stock 소개",
    description: "K Stock의 한국 주식 공개 데이터 검색·비교 서비스와 제공 범위를 소개합니다.",
  },
  "/contact": {
    title: "K Stock 문의",
    description: "K Stock의 접수 대상과 문의 방법을 안내합니다.",
  },
  "/privacy": {
    title: "개인정보처리방침 | K Stock",
    description: "K Stock의 개인정보 처리와 쿠키·광고 쿠키 기준을 안내합니다.",
  },
  "/terms": {
    title: "이용약관 | K Stock",
    description: "K Stock의 이용 범위와 서비스 제한 사항을 안내합니다.",
  },
  "/disclaimer": {
    title: "투자 유의사항 | K Stock",
    description: "K Stock 공개 데이터와 점수의 한계, 주문 기능 부재를 안내합니다.",
  },
};
const INDUSTRY_LABELS = {
  auto: "자동차",
  bank: "은행",
  battery: "2차전지",
  bio: "바이오",
  chemical: "화학",
  construction: "건설",
  consumer: "소비재",
  defense: "방산",
  display: "디스플레이",
  energy: "에너지",
  entertainment: "엔터테인먼트",
  food: "음식료",
  game: "게임",
  holding: "지주사",
  insurance: "보험",
  internet: "인터넷",
  logistics: "물류",
  machinery: "기계",
  medical_device: "의료기기",
  other: "기타/미분류",
  pharma: "제약",
  platform: "플랫폼",
  retail: "유통",
  securities: "증권",
  semicon_equipment: "반도체 장비",
  semicon_material: "반도체 소재",
  semiconductor: "반도체",
  shipbuilding: "조선",
  software: "소프트웨어",
  steel: "철강",
  telecom: "통신",
  utility: "전력/유틸리티",
};
const ROUTE_META_PATTERN = /\s*<!-- route-meta:start -->[\s\S]*?<!-- route-meta:end -->\s*/g;
const CANONICAL_TAG_PATTERN = /\s*<link\s+[^>]*rel=["']canonical["'][^>]*\/?>\s*/gi;
const ROBOTS_TAG_PATTERN = /\s*<meta\s+[^>]*name=["']robots["'][^>]*\/?>\s*/gi;
const TITLE_TAG_PATTERN = /\s*<title\b[^>]*>[\s\S]*?<\/title>\s*/gi;
const DESCRIPTION_TAG_PATTERN = /\s*<meta\s+[^>]*name=["']description["'][^>]*\/?>\s*/gi;
const OG_TITLE_TAG_PATTERN = /\s*<meta\s+[^>]*property=["']og:title["'][^>]*\/?>\s*/gi;
const OG_DESCRIPTION_TAG_PATTERN = /\s*<meta\s+[^>]*property=["']og:description["'][^>]*\/?>\s*/gi;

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

function formatIndustryLabel(value) {
  const normalized = normalizeIndustryKey(value);
  if (!normalized) return "기타/미분류";
  return INDUSTRY_LABELS[normalized] || normalized.replaceAll("_", " ");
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
  const cleanHtml = html
    .replace(ROUTE_META_PATTERN, "\n")
    .replace(CANONICAL_TAG_PATTERN, "\n")
    .replace(ROBOTS_TAG_PATTERN, "\n")
    .replace(metadata.title ? TITLE_TAG_PATTERN : /$^/, "\n")
    .replace(metadata.description ? DESCRIPTION_TAG_PATTERN : /$^/, "\n")
    .replace(metadata.title ? OG_TITLE_TAG_PATTERN : /$^/, "\n")
    .replace(metadata.description ? OG_DESCRIPTION_TAG_PATTERN : /$^/, "\n");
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
    ...(metadata.title ? [`    <meta property="og:title" content="${escapeHtml(metadata.title)}" />`] : []),
    ...(metadata.description
      ? [`    <meta property="og:description" content="${escapeHtml(metadata.description)}" />`]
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

function sitemapDate(value) {
  const match = String(value || "").match(/^(\d{4}-\d{2}-\d{2})/);
  if (!match) throw new Error("sitemap lastmod must start with an ISO date");
  return match[1];
}

function sitemapXml(routes) {
  const uniqueRoutes = new Map();
  for (const entry of routes) {
    const route = typeof entry === "string" ? entry : entry.route;
    if (!uniqueRoutes.has(route)) uniqueRoutes.set(route, typeof entry === "string" ? {} : entry);
  }
  const entries = [...uniqueRoutes.entries()]
    .map(([route, entry]) => {
      const lastmod = entry.lastmod ? `\n    <lastmod>${escapeHtml(entry.lastmod)}</lastmod>` : "";
      return `  <url>\n    <loc>${SITE_ORIGIN}${route || "/"}</loc>${lastmod}\n  </url>`;
    })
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
  const industryLabelByKey = new Map(
    industryKeys.map((key) => [key, formatIndustryLabel(key)]),
  );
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
  const scannerLastmod = sitemapDate(scanSnapshot.snapshot.scanned_at);
  const longtermLastmod = sitemapDate(longtermSummary.snapshot_scanned_at);
  const stockCodes = (
    await Promise.all(
      manifest.stock_exports.map((stock) => validateStockExport(distDir, stock, scanRowByCode.get(stock.code), scannerTimestamp)),
    )
  ).sort();
  if (new Set(stockCodes).size !== stockCodes.length || stockCodes.join(",") !== scanCodes.join(",")) {
    throw new Error("manifest, stock files, and scanner stock codes must match exactly");
  }

  await writeFile(indexPath, addRouteMeta(baseShell, "/", "index,follow", FIXED_ROUTE_METADATA["/"]), "utf8");
  const routeShells = [
    ...FIXED_ROUTES.map((route) => ({
      route,
      robots: "index,follow",
      metadata: FIXED_ROUTE_METADATA[route],
    })),
    ...industryKeys.map((industry) => {
      const label = industryLabelByKey.get(industry);
      return {
        route: `/longterm/${industry}`,
        robots: "index,follow",
        metadata: {
          title: `${label} 업종 주식 분석 | K Stock`,
          description: `${label} 업종의 국내 주식 흐름과 종목별 상대 수익률을 공개 데이터 기준으로 비교합니다.`,
        },
      };
    }),
    ...stockCodes.map((code) => {
      const name = String(scanRowByCode.get(code)?.name || code).trim();
      return {
        route: `/stocks/${code}`,
        robots: "index,follow",
        metadata: {
          title: `${name} (${code}) | K Stock`,
          description: `${name}(${code})의 공개 차트 요약과 점수 비교 데이터를 확인합니다.`,
        },
      };
    }),
  ];
  for (const { route, robots, metadata } of routeShells) {
    await writeRouteShell(distDir, baseShell, route, robots, metadata);
  }

  const sitemapRoutes = [
    { route: "/", lastmod: scannerLastmod },
    ...FIXED_ROUTES.map((route) => ({
      route,
      lastmod: route === "/longterm" ? longtermLastmod : route === "/rs" ? scannerLastmod : null,
    })),
    ...industryKeys.map((industry) => ({ route: `/longterm/${industry}`, lastmod: longtermLastmod })),
    ...stockCodes.map((code) => ({ route: `/stocks/${code}`, lastmod: scannerLastmod })),
  ];
  await writeFile(join(distDir, "sitemap.xml"), sitemapXml(sitemapRoutes), "utf8");

  console.log(
    `Generated ${routeShells.length} route shells (${industryKeys.length} industries, ${stockCodes.length} stocks).`,
  );
}

await main();
