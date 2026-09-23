const INDUSTRY_LABELS: Record<string, string> = {
  Ungrouped: "기타/미분류",
  NONE: "기타/미분류",
  other: "기타/미분류",
  retail: "유통",
  pharma: "제약",
  auto: "자동차",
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
  platform: "플랫폼",
  securities: "증권",
  semicon_equipment: "반도체 장비",
  semicon_material: "반도체 소재",
  semiconductor: "반도체",
  shipbuilding: "조선",
  software: "소프트웨어",
  steel: "철강",
  telecom: "통신",
  utility: "전력/유틸리티",
  bank: "은행",
  financials: "금융",
  materials: "소재",
  communication_services: "커뮤니케이션",
  digital_platform: "디지털 플랫폼",
  ai_infrastructure: "AI 인프라",
  energy_transition: "에너지 전환",
  healthcare: "헬스케어",
  technology_hardware: "기술 하드웨어",
  industrial_capex: "산업 설비투자",
  mobility: "모빌리티",
  transport: "운송",
  knowledge_services: "지식 서비스",
  content: "콘텐츠",
  infrastructure: "인프라",
  defensive_infrastructure: "방어형 인프라",
  holding_company: "지주사",
};


const EXTRA_INDUSTRY_LABELS: Record<string, string> = {
  semiconductor_equipment: "반도체 장비",
  semiconductor_materials: "반도체 소재",
  electronic_parts: "전자부품",
  media_device: "미디어 장비",
  broadcast_equipment: "방송 장비",
  computer_hardware: "컴퓨터 하드웨어",
  precision_instrument: "정밀기기",
  business_services: "기업 서비스",
  professional_services: "전문 서비스",
  environmental_services: "환경 서비스",
  education_services: "교육 서비스",
};


const TOP_INDUSTRY_BY_GROUP_KEY: Record<string, string> = {
  semiconductor: "technology_hardware",
  semicon_material: "technology_hardware",
  semicon_equipment: "technology_hardware",
  display: "technology_hardware",
  software: "digital_platform",
  platform: "digital_platform",
  internet: "digital_platform",
  pharma: "healthcare",
  bio: "healthcare",
  medical_device: "healthcare",
  steel: "materials",
  chemical: "materials",
  auto: "mobility",
};

const THEME_LABELS: Record<string, string> = {
  "5g": "5G",
  ai: "AI",
  ai_compute: "AI 반도체",
  ai_power_grid: "AI 전력 인프라",
  assembly: "부품 조립",
  automation: "자동화",
  broadcast: "방송/통신",
  capex: "설비투자",
  cdmo: "CDMO",
  channel: "유통 채널",
  china_demand: "중국 수요",
  cloud: "클라우드",
  commerce: "커머스",
  components: "부품",
  consulting: "컨설팅",
  consumer_hardware: "소비자 하드웨어",
  control: "제어",
  cycle: "업황 사이클",
  defense: "방산",
  defense_export: "방산 수출",
  device: "디바이스",
  device_supply_chain: "디바이스 공급망",
  display: "디스플레이",
  drug: "의약품",
  enterprise_software: "기업 소프트웨어",
  equipment: "장비",
  ev: "전기차",
  exports: "수출",
  fintech: "핀테크",
  foundry: "파운드리",
  gas: "가스",
  geopolitics: "지정학",
  governance: "지배구조",
  license_out: "기술이전",
  margin: "마진",
  materials: "소재",
  measurement: "계측",
  memory: "메모리",
  network: "네트워크",
  oil: "유가",
  orderbook: "수주잔고",
  outsourcing: "아웃소싱",
  panel_cycle: "패널 사이클",
  parts: "부품",
  pipeline: "파이프라인",
  policy: "정책",
  power: "전력",
  power_price: "전력 가격",
  satellite_network: "위성 네트워크",
  sensor: "센서",
  spread: "스프레드",
  storage: "저장장치",
  streaming: "스트리밍",
  subsidiary: "자회사",
  supply_chain: "공급망",
  testing: "시험/인증",
  traffic: "트래픽",
  value_up: "밸류업",
  value_up_policy: "기업 밸류업",
  vehicle: "차량",
};

const SIGNAL_REASON_LABELS: Record<string, string> = {
  BULLISH_CANDIDATE: "비교값 높음",
  BEARISH_WATCH: "비교값 낮음",
  BREAKDOWN: "범위 밖",
  NEUTRAL: "중립",
  BREAKOUT_READY: "20거래일 최고 종가 근처",
  EARLY_TURN: "단기 흐름 회복 후보",
  TIGHT_BASE: "눌림목 후보",
  UP_CHANNEL: "20·60거래일 종가 상승 추세",
  WEAK_MIXED: "방향성 혼조",
  EXTENDED: "현재가가 이평선보다 크게 높음",
  NONE: "차트 상태 미분류",
  VOLUME_EXPANSION: "5일·20일 평균 거래량 비율 ≥ 1.5배",
  VOLATILITY_EXPANSION: "14일 변동폭(ATR) 3.5% 이상",
  BOX_TOP_NEAR: "40일 박스 상단 근처",
  watch_until_official_evidence_ready: "공식 근거 확인 중",
};

const CHART_CONDITION_LABELS: Record<string, string> = {
  BREAKOUT_READY: "20거래일 최고 종가 근처",
  EARLY_TURN: "단기 흐름 회복 후보",
  TIGHT_BASE: "눌림목 후보",
  UP_CHANNEL: "20·60거래일 종가 상승 추세",
  WEAK_MIXED: "방향성 혼조",
  EXTENDED: "현재가가 이평선보다 크게 높음",
  VOLUME_EXPANSION: "5일·20일 평균 거래량 비율 ≥ 1.5배",
  VOLATILITY_EXPANSION: "14일 변동폭(ATR) 3.5% 이상",
  BOX_TOP_NEAR: "40일 박스 상단 근처",
  NONE: "차트 상태 미분류",
};

const PUBLIC_STATUS_LABELS: Record<string, string> = {
  both_stale: "최근 저장본",
  fresh: "최신 자료",
  stale: "최근 저장본",
  snapshot_only: "저장본",
  longterm_research_only: "장기 리서치",
  score_input_ready: "필터값 준비",
  official_but_not_ready: "근거 확인 중",
  watch_only: "확인 중",
  pending: "확인 중",
  core_review: "중점 검토",
  watch_review: "확인 중",
  risk_review: "확인 필요",
  data_check: "자료 확인",
  candidates: "분석 대상",
};

export function formatPublicIndustryLabel(value: string | null | undefined) {
  if (!value) return "기타/미분류";
  const normalized = value.replace(/[\s-]+/g, "_");
  const normalizedLower = normalized.toLowerCase();
  return EXTRA_INDUSTRY_LABELS[value] || EXTRA_INDUSTRY_LABELS[normalized] || EXTRA_INDUSTRY_LABELS[normalizedLower] || INDUSTRY_LABELS[value] || INDUSTRY_LABELS[normalized] || INDUSTRY_LABELS[normalizedLower] || value.replace(/[_-]+/g, " ");
}

export function formatPublicTopIndustryLabel(value: string | null | undefined) {
  if (!value) return "세부 분류 확인";
  const normalized = value.trim().replace(/[\s-]+/g, "_").toLowerCase();
  if (!normalized || normalized === "other" || normalized === "ungrouped" || normalized === "none") return "세부 분류 확인";
  return formatPublicIndustryLabel(TOP_INDUSTRY_BY_GROUP_KEY[normalized] || normalized);
}

export function formatPublicThemeLabel(value: string | null | undefined) {
  if (!value) return "테마";
  const normalized = value.trim();
  const normalizedLower = normalized.toLowerCase();
  return THEME_LABELS[normalized] || THEME_LABELS[normalizedLower] || normalized.replace(/[_-]+/g, " ");
}

export function formatPublicStatusLabel(value: string | null | undefined) {
  if (!value) return "확인 중";
  return PUBLIC_STATUS_LABELS[value] || value.replace(/[_-]+/g, " ");
}

export function sanitizePublicResearchText(value: string | null | undefined) {
  const text = String(value || "").trim();
  if (!text) return "";
  const lower = text.toLowerCase();
  if (lower.includes("ai draft") || lower.includes("operator") || lower.includes("promotion")) {
    return "공개 전 근거 확인 중";
  }
  if (lower.includes("watch_until_official_evidence_ready")) {
    return "공식 근거 확인 중";
  }
  return text
    .replace(/후보와/g, "비교군과")
    .replace(/후보/g, "비교군")
    .replace(/\bcommunication_services\b/g, "커뮤니케이션")
    .replace(/\bwatch_only\b/g, "확인 중")
    .replace(/\bscore_input_ready\b/g, "흐름 양호")
    .replace(/\bdata_check\b/g, "자료 확인");
}

export function formatPublicSignalReason(value: string | null | undefined) {
  const text = String(value || "").trim();
  if (!text) return "";
  return SIGNAL_REASON_LABELS[text] || sanitizePublicResearchText(text).replace(/\bgap20\b/g, "현재가와 20일선 거리").replace(/\bATR\b/g, "ATR");
}

export function formatPublicChartCondition(value: string | null | undefined) {
  const text = String(value || "").trim();
  if (!text) return "";
  return CHART_CONDITION_LABELS[text] || formatPublicSignalReason(text) || text.replace(/[_-]+/g, " ");
}
