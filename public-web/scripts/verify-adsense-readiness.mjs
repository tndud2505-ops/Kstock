import { readFileSync, existsSync, readdirSync, statSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { join, resolve } from "node:path";

const root = fileURLToPath(new URL("..", import.meta.url));
const workspaceRoot = resolve(root, "..");
const requireGoogleArtifacts = process.argv.includes("--require-google-artifacts");
const adsenseScriptHost = "pagead2.googlesyndication.com/pagead/js/adsbygoogle.js";
const publicCopySourceFiles = [
  join(root, "src/pages/public/ScannerPage.tsx"),
  join(root, "src/pages/public/SimulationPage.tsx"),
  join(root, "src/pages/public/MethodologyPage.tsx"),
  join(root, "src/pages/public/AboutPage.tsx"),
  join(root, "src/pages/public/PrivacyPage.tsx"),
  join(workspaceRoot, "ui-shared/components/PublicStockDetailWorkspace.tsx"),
  join(workspaceRoot, "ui-shared/components/StockPriceChart.tsx"),
  join(workspaceRoot, "ui-shared/components/LongTermStockWorkspace.tsx"),
  join(workspaceRoot, "ui-shared/components/LongTermIndustryExplorer.tsx"),
  join(workspaceRoot, "ui-shared/components/RsLeaderboardWorkspace.tsx"),
  join(workspaceRoot, "ui-shared/components/SignalSnapshotStrip.tsx"),
];
const forbiddenSourceCopy = ["준비 안됨", "준비 중", "확인중", "최근 이벤트 요약이 아직 없습니다.", "분류된 이벤트 요약이 아직 없습니다."];
const forbiddenBuildCopy = [
  adsenseScriptHost,
  "외국인 평균가 준비 안됨",
  "상세 차트 준비 안됨",
  "준비중입니다.",
  "핵심 사유 준비 중",
  "확인중",
  "최근 이벤트 요약이 아직 없습니다.",
  "분류된 이벤트 요약이 아직 없습니다.",
];

function read(relativePath) {
  const path = join(root, relativePath);
  if (!existsSync(path)) return null;
  return readFileSync(path, "utf8");
}

const failures = [];

function requireFile(relativePath) {
  if (!existsSync(join(root, relativePath))) {
    failures.push(`missing required file: ${relativePath}`);
  }
}

function requireText(relativePath, text) {
  const content = read(relativePath);
  if (content === null) {
    failures.push(`missing required file: ${relativePath}`);
    return;
  }
  if (!content.includes(text)) {
    failures.push(`${relativePath} must include: ${text}`);
  }
}

function forbidText(relativePath, text) {
  const content = read(relativePath);
  if (content === null) return;
  if (content.includes(text)) {
    failures.push(`${relativePath} must not include: ${text}`);
  }
}

function collectFiles(directory) {
  if (!existsSync(directory)) return [];
  return readdirSync(directory).flatMap((name) => {
    const path = join(directory, name);
    return statSync(path).isDirectory() ? collectFiles(path) : [path];
  });
}

function forbidTextInFiles(paths, texts, scope) {
  for (const path of paths) {
    if (!existsSync(path)) {
      failures.push(`missing required ${scope} file: ${path}`);
      continue;
    }
    const content = readFileSync(path, "utf8");
    for (const text of texts) {
      if (content.includes(text)) failures.push(`${scope} must not include "${text}": ${path}`);
    }
    if (scope === "public source" && /(?:return\s+|:\s*|\|\|\s*|\?\s*)["']--["']/.test(content)) {
      failures.push(`${scope} must not include a standalone -- placeholder: ${path}`);
    }
    const buildCopy = content.replace(/(?:indexOf|startsWith|includes)\((["'])--\1\)/g, "");
    if (scope === "public build" && /(["'])--\1/.test(buildCopy)) {
      failures.push(`${scope} must not include a standalone -- placeholder: ${path}`);
    }
  }
}

function adsenseClientFromHtml(content, label) {
  const matches = [...content.matchAll(/<meta\s+name="google-adsense-account"\s+content="(ca-pub-\d{12,24})"\s*\/?\s*>/g)];
  if (matches.length !== 1) {
    failures.push(`${label} must include exactly one google-adsense-account meta tag`);
    return null;
  }
  return matches[0][1];
}

requireFile("src/pages/public/DisclaimerPage.tsx");
requireFile("public/sitemap.xml");
requireFile("public/robots.txt");

requireText("src/app/App.tsx", 'path="/disclaimer"');
requireText("src/app/AppLayout.tsx", 'to: "/disclaimer"');
requireText("src/pages/public/DisclaimerPage.tsx", "투자 권유가 아닙니다");
requireText("src/pages/public/DisclaimerPage.tsx", "매수·매도·수익을 보장하지 않습니다");
requireText("src/pages/public/DisclaimerPage.tsx", "주문 기능을 제공하지 않습니다");
requireText("src/pages/public/PrivacyPage.tsx", "Google 및 제3자 광고 사업자");
requireText("src/pages/public/PrivacyPage.tsx", "개인 맞춤 광고");
requireText("src/pages/public/PrivacyPage.tsx", "쿠키");
requireText("src/pages/public/PrivacyPage.tsx", "IP 주소");
requireText("src/pages/public/PrivacyPage.tsx", "브라우저·기기 식별자");
requireText("src/pages/public/PrivacyPage.tsx", "https://adssettings.google.com/");
requireText("src/pages/public/ContactPage.tsx", "매수·매도 의견");
requireText("public/sitemap.xml", "<loc>https://kstockclock.com/disclaimer</loc>");
requireText("public/robots.txt", "Sitemap: https://kstockclock.com/sitemap.xml");
requireText("index.html", '"@type":"WebSite"');
requireText("index.html", '"alternateName":"KSTOCK"');
forbidText("public/sitemap.xml", "kiwom-public-web-17i.pages.dev");

forbidText("src/pages/public/NewsPage.tsx", "준비 중");
forbidText("src/pages/public/NewsPage.tsx", "EmptyState");
forbidText("src/pages/public/StockDetailPage.tsx", "showEventEvidence");
forbidTextInFiles(publicCopySourceFiles, forbiddenSourceCopy, "public source");

const sharedStockWorkspace = readFileSync(join(workspaceRoot, "ui-shared/components/PublicStockDetailWorkspace.tsx"), "utf8");
if (!sharedStockWorkspace.includes("showEventEvidence = false")) {
  failures.push("public stock detail event evidence must remain disabled by default");
}

if (requireGoogleArtifacts) {
  const sourceIndex = read("index.html");
  const sourceClient = sourceIndex === null ? null : adsenseClientFromHtml(sourceIndex, "index.html");
  forbidText("index.html", adsenseScriptHost);
  requireFile("public/ads.txt");
  const adsTxt = read("public/ads.txt");
  if (adsTxt !== null && !/^google\.com, pub-\d{12,24}, DIRECT, f08c47fec0942fa0\s*$/m.test(adsTxt.trim())) {
    failures.push("public/ads.txt must include a valid Google AdSense publisher line");
  }
  if (sourceClient && adsTxt !== null && !adsTxt.includes(sourceClient.replace(/^ca-/, ""))) {
    failures.push("google-adsense-account meta must match public/ads.txt publisher id");
  }

  requireFile("dist/index.html");
  requireFile("dist/ads.txt");
  const builtIndex = read("dist/index.html");
  if (builtIndex !== null) {
    const builtClient = adsenseClientFromHtml(builtIndex, "dist/index.html");
    if (sourceClient && builtClient && sourceClient !== builtClient) failures.push("source and built google-adsense-account meta tags must match");
    if (builtIndex.includes(adsenseScriptHost)) failures.push("dist/index.html must not include the global AdSense script");
  }
  const builtAdsTxt = read("dist/ads.txt");
  if (adsTxt !== null && builtAdsTxt !== null && adsTxt.trim() !== builtAdsTxt.trim()) failures.push("dist/ads.txt must match public/ads.txt");

  const builtTextFiles = collectFiles(join(root, "dist")).filter((path) => /\.(?:html|js|css|txt)$/i.test(path));
  forbidTextInFiles(builtTextFiles, forbiddenBuildCopy, "public build");
}

if (failures.length > 0) {
  console.error("AdSense readiness check failed:");
  for (const failure of failures) console.error(`- ${failure}`);
  process.exit(1);
}

console.log("AdSense readiness check passed");
