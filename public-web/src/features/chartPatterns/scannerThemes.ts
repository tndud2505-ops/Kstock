const SCANNER_THEMES = [
  { label: "반도체", query: "반도체" },
  { label: "반도체 장비", query: "반도체 장비" },
  { label: "전력기기", query: "전력기기" },
  { label: "전선/변압기", query: "변압기" },
  { label: "2차전지", query: "이차전지" },
  { label: "헬스케어", query: "헬스케어" },
  { label: "금융", query: "금융" },
  { label: "플랫폼", query: "플랫폼" },
  { label: "조선기자재", query: "조선기자재" },
  { label: "방산", query: "방산" },
  { label: "AI/데이터센터", query: "데이터센터" },
  { label: "로봇", query: "로봇" },
];

function normalizeThemeName(value: string) {
  return value.toLowerCase().replace(/[\s._/·-]+/g, "");
}

export function findScannerTheme(value: string) {
  const term = normalizeThemeName(value);
  return SCANNER_THEMES.find(({ label, query }) => normalizeThemeName(label) === term || normalizeThemeName(query) === term);
}

export function filterScannerThemes(value: string) {
  const term = normalizeThemeName(value);
  return SCANNER_THEMES.filter(({ label, query }) => normalizeThemeName(label).includes(term) || normalizeThemeName(query).includes(term));
}
