import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";

const root = new URL("..", import.meta.url).pathname.replace(/^\/([A-Za-z]:\/)/, "$1");

const requiredFiles = [
  "src/pages/AboutPage.tsx",
  "src/pages/ContactPage.tsx",
  "src/pages/PrivacyPage.tsx",
  "src/pages/TermsPage.tsx",
];

const requiredRoutes = ["/about", "/contact", "/privacy", "/terms"];
const requiredMethodologyRoutes = ["/methodology", "/methodology/terms"];
const requiredFooterText = ["소개", "문의", "개인정보처리방침", "이용약관"];
const requiredPrivacyText = ["개인정보처리방침", "접속 기록", "쿠키", "민감한 금융 정보", "수집하지 않습니다"];
const requiredMethodologyText = ["필터 안내", "필터 설정", "추천 조합", "검색 기준", "산업군 안내"];
const requiredMarketPatternText = ["저항대 근접", "추세전환 시도", "눌림목", "상승 추세 채널", "박스권/횡보", "이격도 확대"];
const requiredGuideDefinitionText = [
  "차트 유형",
  "보조 조건",
  "20일선 거리",
  "60일선 거리",
  "눌림폭",
  "반등폭",
  "거래량 비율",
  "ATR",
  "수치 조건",
  "대표 흐름 하나를 먼저 고릅니다.",
  "거래량 증가",
  "변동성 확대",
  "박스권 상단 근접",
  "ATR에는 보편적인 좋은 값이 없습니다",
  "추천 조합",
  "산업군 흐름",
  "산업군 대표 종목",
];
const mojibakeTokens = ["�", "揶", "癰", "嚥", "獄", "筌", "袁", "紐", "吏", "李", "理", "泥"];

function read(relativePath) {
  return readFileSync(join(root, relativePath), "utf8");
}

function assert(condition, message) {
  if (!condition) throw new Error(message);
}

const missingFiles = requiredFiles.filter((file) => !existsSync(join(root, file)));
assert(missingFiles.length === 0, `Missing trust pages: ${missingFiles.join(", ")}`);

const app = read("src/app/App.tsx");
for (const route of requiredRoutes) {
  assert(app.includes(`path="${route}"`), `Missing route: ${route}`);
}

for (const route of requiredMethodologyRoutes) {
  assert(app.includes(`path="${route}"`), `Missing methodology route: ${route}`);
}

const layout = read("src/app/AppLayout.tsx");
for (const text of requiredFooterText) {
  assert(layout.includes(text), `Missing footer/nav text: ${text}`);
}

const privacy = read("src/pages/PrivacyPage.tsx");
for (const text of requiredPrivacyText) {
  assert(privacy.includes(text), `Missing privacy disclosure text: ${text}`);
}

const methodology = read("src/pages/MethodologyPage.tsx");
for (const text of requiredMethodologyText) {
  assert(methodology.includes(text), `Missing methodology UX text: ${text}`);
}

for (const text of requiredGuideDefinitionText) {
  assert(methodology.includes(text), `Missing methodology definition text: ${text}`);
}

const scanner = read("src/pages/ScannerPage.tsx");
for (const text of requiredMarketPatternText) {
  assert(scanner.includes(text), `Missing scanner market pattern label: ${text}`);
  assert(methodology.includes(text), `Missing methodology market pattern text: ${text}`);
}

const sourceFiles = [
  "src/app/AppLayout.tsx",
  "src/pages/AboutPage.tsx",
  "src/pages/ContactPage.tsx",
  "src/pages/PrivacyPage.tsx",
  "src/pages/TermsPage.tsx",
  "src/pages/MethodologyPage.tsx",
  "src/pages/NewsPage.tsx",
  "src/pages/ScannerPage.tsx",
];

const corrupted = [];
for (const file of sourceFiles) {
  const content = read(file);
  if (mojibakeTokens.some((token) => content.includes(token))) corrupted.push(file);
}

assert(corrupted.length === 0, `Possible mojibake in source files: ${corrupted.join(", ")}`);

console.log("AdSense readiness checks passed.");
