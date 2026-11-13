import { mkdir, readFile, writeFile } from "node:fs/promises";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const SITE_ORIGIN = "https://kstockclock.com";
const DEFAULT_MINIMUM_STOCK_COVERAGE_RATIO = 0;
const FIXED_ROUTES = [
  "/anomaly",
  "/rs",
  "/longterm",
  "/about",
  "/contact",
  "/support",
  "/changelog",
  "/privacy",
  "/terms",
  "/disclaimer",
];
const FIXED_ROUTE_METADATA = {
  "/": {
    title: "한국 주식 종목 검색·비교 | K Stock",
    description: "한국 주식 종목을 검색하고 공개 데이터 기준 점수와 산업군 흐름을 비교합니다.",
  },
  "/anomaly": { title: "공매도·대차 데이터 | K Stock", description: "한국 주식의 공개 공매도·대차 관측값을 종목별로 비교합니다." },
  "/rs": { title: "선행·후행 종목 비교 | K Stock", description: "공식 업종 내 일봉 기준 1~5거래일 선행·후행 관계와 점수를 비교합니다." },
  "/longterm": { title: "국내 주식 업종 분석 | K Stock", description: "국내 주식 업종별 흐름과 전환 상태를 비교하고 같은 업종의 종목을 확인합니다." },
  "/about": { title: "K Stock 소개", description: "K Stock의 한국 주식 공개 데이터 검색·비교 서비스와 제공 범위를 소개합니다." },
  "/contact": { title: "K Stock 문의", description: "기능 추가 요청은 언제든 환영합니다. 의견이나 불편한 점을 이메일로 보내주세요." },
  "/support": { title: "후원 | K Stock", description: "K Stock 운영을 후원해 주세요." },
  "/changelog": { title: "패치 내역 | K Stock", description: "K Stock에 추가되거나 개선된 기능을 날짜별로 확인하세요." },
  "/privacy": { title: "개인정보처리방침 | K Stock", description: "K Stock에서 처리하는 개인정보를 안내합니다." },
  "/terms": { title: "이용약관 | K Stock", description: "K Stock의 이용 범위와 서비스 제한 사항을 안내합니다." },
  "/disclaimer": { title: "투자 유의사항 | K Stock", description: "K Stock 공개 데이터와 점수의 한계, 주문 기능 부재를 안내합니다." },
};
const INDUSTRY_LABELS = {
  auto: "자동차", bank: "은행", battery: "2차전지", bio: "바이오", chemical: "화학",
  construction: "건설", consumer: "소비재", defense: "방산", display: "디스플레이",
  energy: "에너지", entertainment: "엔터테인먼트", food: "음식료", game: "게임",
  holding: "지주사", insurance: "보험", internet: "인터넷", logistics: "물류", machinery: "기계",
  medical_device: "의료기기", other: "기타/미분류", pharma: "제약", platform: "플랫폼",
  retail: "유통", securities: "증권", semicon_equipment: "반도체 장비",
  semicon_material: "반도체 소재", semiconductor: "반도체", shipbuilding: "조선",
  software: "소프트웨어", steel: "철강", telecom: "통신", utility: "전력/유틸리티",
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
const comparisonGroups = await readJson(join(projectDir, "..", "config", "industry_groups.json"));
const industryAliases = comparisonGroups.flatMap(group => group.legacyAliases || []);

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
  if (!Number.isFinite(value) || value < 0 || value > 1) {
    throw new Error("minimum stock coverage ratio must be within [0, 1]");
  }
  return value;
}

async function readJson(path) {
  const content = await readFile(path, "utf8");
  return JSON.parse(content.replace(/^\uFEFF/, ""));
}

function normalizeIndustryKey(value) {
  if (typeof value !== "string") return null;
  const normalized = value.trim().replace(/[\s\/-]+/g, "_").toLowerCase();
  // Official Korean industry names are route identities too. Keep filesystem
  // separators, URL delimiters and traversal out of generated shell paths.
  return normalized && /^[\p{L}\p{N}_,();·&]+$/u.test(normalized) ? normalized : null;
}

function publicIndustryRouteKey(row) {
  const identity = row?.rs_group_key?.trim();
  if (!identity?.startsWith("industry:") || !identity.slice(9).trim()) return "other";
  const label = identity.slice(9).trim();
  const alias = industryAliases.find(item => item.industries.includes(label));
  if (alias) return alias.key;
  return normalizeIndustryKey(label);
}

function formatIndustryLabel(value) {
  const normalized = normalizeIndustryKey(value);
  if (!normalized) return "기타/미분류";
  return comparisonGroups.find(group => group.key === normalized)?.label
    || industryAliases.find(alias => alias.key === normalized)?.label
    || INDUSTRY_LABELS[normalized] || value.trim().replace(/[_-]+/g, " ");
}

function normalizeLastmod(value) {
  if (typeof value !== "string" || !/^\d{4}-\d{2}-\d{2}/.test(value)) return null;
  return value.slice(0, 10);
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
  if (metadata.title) cleanHtml = cleanHtml.replace(OG_TITLE_TAG_PATTERN, "\n");
  if (metadata.description) cleanHtml = cleanHtml.replace(OG_DESCRIPTION_TAG_PATTERN, "\n");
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
    '    <meta name="naver-site-verification" content="b4496d9de55768c73b581fcbbf3365c4975407aa" />',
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

function sitemapXml(entries) {
  const uniqueEntries = new Map(entries.map((entry) => [entry.route, entry]));
  const urls = [...uniqueEntries.values()]
    .map(({ route, lastmod }) => [
      "  <url>",
      `    <loc>${escapeHtml(new URL(route, SITE_ORIGIN).href)}</loc>`,
      ...(lastmod ? [`    <lastmod>${lastmod}</lastmod>`] : []),
      "  </url>",
    ].join("\n"))
    .join("\n");
  return `<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n${urls}\n</urlset>\n`;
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
    const scoreFields = ["candidate-four-factor-v1", "candidate-four-factor-v2"].includes(manifest.score_model_version)
      ? ["total_score", "lead_lag_score", "chart_type_score", "trend_structure_score", "quality_score"]
      : ["total_score", "rs_score", "pattern_score", "quality_score"];
    // The source quality gate owns provenance validation. Preserve its explicit
    // v2 unavailable scores; an absent field or a legacy null is still malformed.
    const nullableFactors = manifest.score_model_version === "candidate-four-factor-v2"
      && row.score_model_version === "candidate-four-factor-v2"
      && row.chart_factor_evidence !== null && typeof row.chart_factor_evidence === "object"
      && !Array.isArray(row.chart_factor_evidence);
    for (const field of scoreFields) {
      if (nullableFactors && row[field] === null
        && ["total_score", "chart_type_score", "trend_structure_score"].includes(field)) continue;
      if (!requiredNumber(row?.[field])) throw new Error(`scan-snapshot.json row ${row.code} is missing numeric field: ${field}`);
    }
    if (!Array.isArray(row.signal_reasons) || row.signal_reasons.filter(requiredText).length === 0) {
      throw new Error(`scan-snapshot.json row ${row.code} must include at least one signal reason`);
    }
  }

  // Only identities reachable from the current public reader belong in the sitemap.
  const industryLabels = new Map();
  const officialLabels = new Set(scanSnapshot.rows.map(row => row.rs_group_key?.startsWith("industry:") ? row.rs_group_key.slice(9).trim() : ""));
  for (const row of scanSnapshot.rows) {
    const key = publicIndustryRouteKey(row);
    if (key) industryLabels.set(key, INDUSTRY_LABELS[key] || row.rs_group_key?.slice(9).trim() || formatIndustryLabel(key));
  }
  for (const group of comparisonGroups) {
    if (group.industries.some(label => officialLabels.has(label))) industryLabels.set(group.key, group.label);
  }
  const industryKeys = [...industryLabels.keys()].filter(Boolean).sort();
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

  const scannerLastmod = normalizeLastmod(scanSnapshot.snapshot?.scanned_at || manifest.data_as_of?.scanner);
  const longtermLastmod = normalizeLastmod(manifest.data_as_of?.longterm) || scannerLastmod;
  await writeFile(indexPath, addRouteMeta(baseShell, "/", "index,follow", FIXED_ROUTE_METADATA["/"]), "utf8");
  const routeShells = [
    { route: "/watchlist", robots: "noindex,nofollow", metadata: { title: "관심종목 | K Stock", description: "저장한 관심종목의 차트와 종목 정보를 확인하세요." } },
    ...FIXED_ROUTES.map((route) => ({ route, robots: "index,follow", metadata: FIXED_ROUTE_METADATA[route] })),
    ...industryKeys.map((industry) => {
      const label = industryLabels.get(industry) || formatIndustryLabel(industry);
      return {
        route: `/longterm/${industry}`,
        robots: "index,follow",
        metadata: {
          title: `${label} 업종 주식 분석 | K Stock`,
          description: `${label} 업종의 흐름과 종목별 공개 데이터를 비교합니다.`,
        },
      };
    }),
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

  const sitemapEntries = [
    { route: "/", lastmod: scannerLastmod },
    ...FIXED_ROUTES.map((route) => ({ route, lastmod: route.startsWith("/longterm") ? longtermLastmod : scannerLastmod })),
    ...industryKeys.map((industry) => ({ route: `/longterm/${industry}`, lastmod: longtermLastmod })),
    ...stockCodes.map((code) => ({ route: `/stocks/${code}`, lastmod: normalizeLastmod(scanRowByCode.get(code)?.scanned_at) || scannerLastmod })),
  ];
  await writeFile(join(distDir, "sitemap.xml"), sitemapXml(sitemapEntries), "utf8");
  await writeFile(
    join(distDir, "route-shell-release-report.json"),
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
    `Generated ${routeShells.length} route shells and ${new Set(sitemapEntries.map((entry) => entry.route)).size} sitemap URLs (${industryKeys.length} industries, ${stockCodes.length} stocks).`,
  );
  for (const warning of releaseWarnings) console.warn(`WARN: ${warning}`);
}

await main();
