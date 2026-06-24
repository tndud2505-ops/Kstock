import { readFileSync, existsSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { join } from "node:path";

const root = fileURLToPath(new URL("..", import.meta.url));
const requireGoogleArtifacts = process.argv.includes("--require-google-artifacts");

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

requireFile("src/pages/public/DisclaimerPage.tsx");
requireFile("src/pages/DisclaimerPage.tsx");
requireFile("public/sitemap.xml");

requireText("src/app/App.tsx", 'path="/disclaimer"');
requireText("src/app/AppLayout.tsx", 'to: "/disclaimer"');
requireText("src/pages/public/DisclaimerPage.tsx", "투자 권유가 아닙니다");
requireText("src/pages/public/DisclaimerPage.tsx", "매수·매도·수익을 보장하지 않습니다");
requireText("src/pages/public/DisclaimerPage.tsx", "주문 기능을 제공하지 않습니다");
requireText("src/pages/public/PrivacyPage.tsx", "광고 제공");
requireText("src/pages/public/ContactPage.tsx", "매수·매도 의견");
requireText("public/sitemap.xml", "<loc>https://kstockclock.com/disclaimer</loc>");
forbidText("public/sitemap.xml", "kiwom-public-web-17i.pages.dev");

forbidText("src/pages/public/NewsPage.tsx", "준비 중");
forbidText("src/pages/public/NewsPage.tsx", "EmptyState");

if (requireGoogleArtifacts) {
  requireText("index.html", "pagead2.googlesyndication.com/pagead/js/adsbygoogle.js");
  requireText("index.html", "client=ca-pub-");
  requireText("index.html", "crossorigin=\"anonymous\"");
  requireFile("public/ads.txt");
  const adsTxt = read("public/ads.txt");
  if (adsTxt !== null && !/^google\.com, pub-\d{12,24}, DIRECT, f08c47fec0942fa0\s*$/m.test(adsTxt.trim())) {
    failures.push("public/ads.txt must include a valid Google AdSense publisher line");
  }
}

if (failures.length > 0) {
  console.error("AdSense readiness check failed:");
  for (const failure of failures) console.error(`- ${failure}`);
  process.exit(1);
}

console.log("AdSense readiness check passed");
