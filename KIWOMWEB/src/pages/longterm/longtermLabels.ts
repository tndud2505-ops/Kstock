import { prettifyKeyLabel } from "./longtermFormatters";

export type LongTermTabKey = "cycle" | "rsctx" | "taxonomy" | "issues" | "network" | "evidence" | "candidates" | "validation";

export const LONGTERM_TABS: Array<{ key: LongTermTabKey; label: string }> = [
  { key: "cycle", label: "사이클 점검" },
  { key: "rsctx", label: "RS / CTX" },
  { key: "taxonomy", label: "산업 분류" },
  { key: "issues", label: "테마 / 근거" },
  { key: "candidates", label: "후보 보드" },
  { key: "validation", label: "검증 현황" },
];

export const LONGTERM_CANDIDATE_PAGE_SIZE = 100;

export const LONGTERM_EXPANSION_WEEKLY_STEPS = [
  {
    day: "Mon",
    title: "다음 200종목 묶음 확정",
    detail: "주간 검토 범위를 먼저 고정해 준비 작업에 집중하고, 중간에 범위를 자주 바꾸지 않습니다.",
  },
  {
    day: "Tue",
    title: "12개월 일봉 준비",
    detail: "일봉 이력을 채우고 누락 데이터를 분리해, 준비되지 않은 종목은 점수 입력 대상에서 제외합니다.",
  },
  {
    day: "Wed",
    title: "이슈와 근거 수집",
    detail: "정책, 계약, 공시, 업종 뉴스, 관찰 이슈를 주간 검토 대기열로 정리합니다.",
  },
  {
    day: "Thu",
    title: "분류와 테마 연결",
    detail: "승격 전 단계에서 테마, 산업, 세부 산업, 밸류체인, 종목 연결을 먼저 맞춥니다.",
  },
  {
    day: "Fri",
    title: "준비된 종목만 올리기",
    detail: "산업 분류와 12개월 일봉 준비가 끝난 종목만 점수 입력 검토로 넘깁니다.",
  },
] as const;

export const cyclePhaseLabel: Record<string, string> = {
  early_turn: "전환 초입",
  confirmed_recovery: "회복 진행",
  extended_momentum: "상승 추세",
  rollover: "과열 후 둔화",
  laggard: "약세 지속",
  neutral: "혼조 구간",
  data_insufficient: "데이터 부족",
};

const sourceTierLabel: Record<string, string> = {
  official: "공식",
  semi_official: "준공식",
  government: "정부",
  exchange: "거래소",
  disclosure: "공시",
  major_news: "주요 뉴스",
  other: "기타",
};

export const themeStatusLabel: Record<string, string> = {
  score_input_ready: "점수 입력 준비",
  official_but_not_ready: "공식 근거 있음, 매핑 필요",
  watch_only: "관찰 전용",
};

const reviewBucketLabel: Record<string, string> = {
  core_review: "핵심 검토",
  watch_review: "관찰 검토",
  risk_review: "리스크 검토",
  data_check: "데이터 확인",
  low_priority: "후순위",
};

const dataQualityLabel: Record<string, string> = {
  daily_cache: "일봉 캐시",
  snapshot_only: "스냅샷만",
};

const riskFlagLabel: Record<string, string> = {
  daily_cache_missing: "일봉 캐시 부족",
  insufficient_12m_history: "12개월 이력 부족",
  industry_classification_missing: "산업 분류 누락",
  high_volatility_60d: "60일 변동성 높음",
  weak_12m_trend: "12개월 추세 약함",
  high_drawdown_6m: "6개월 낙폭 큼",
  trend_rollover_3m: "3개월 추세 둔화",
  overheated_3m: "3개월 과열",
  overheated_12m: "12개월 과열",
  extended_momentum_chase_risk: "과열 추격 위험",
};

export const portfolioWarningLabel: Record<string, string> = {
  empty_board: "후보 없음",
  scan_snapshot_stale: "스캔 스냅샷 지연",
  research_stale: "리서치 지연",
  top_theme_concentration: "상위 테마 쏠림",
  top_value_chain_concentration: "상위 밸류체인 쏠림",
  no_score_input_evidence: "점수 입력 근거 부족",
};

export const paperGateWarningLabel: Record<string, string> = {
  excluded_candidates_present: "제외 대상 포함",
  six_month_outcomes_not_ready: "6개월 결과 준비 안 됨",
};

const sampleWarningLabel: Record<string, string> = {
  small_sample: "표본 부족",
};

const classificationSourceLabel: Record<string, string> = {
  manual_alias: "수동 별칭",
  manual_override: "수동 지정",
  keyword_override: "키워드 지정",
  heuristic: "자동 추정",
  legacy_cache: "기존 캐시",
  derived_candidate: "후보 기반 파생",
  unclassified: "미분류",
};

const listingTypeLabel: Record<string, string> = {
  common_equity: "보통주",
  exchange_traded_product: "ETF / ETN / ETP",
  preferred_stock: "우선주",
  spac: "SPAC",
  reit: "REIT",
};

const expansionRequirementLabel: Record<string, string> = {
  exclude_exchange_traded_products: "ETF / ETN / 레버리지 상품 제외",
  exclude_spac_preferred_or_reit_unless_explicitly_enabled: "명시 허용 전에는 SPAC / 우선주 / REIT 제외",
  prepare_12m_daily_cache: "12개월 일봉 준비",
  map_industry_taxonomy: "산업 분류 연결",
  keep_order_and_autotrade_disconnected: "주문 / 자동매매와 분리 유지",
};

const dailyCacheReasonLabel: Record<string, string> = {
  ready: "준비 완료",
  daily_cache_missing: "일봉 캐시 부족",
  insufficient_12m_history: "12개월 이력 부족",
  daily_cache_unreadable: "일봉 캐시 읽기 실패",
  daily_cache_not_dataframe: "일봉 형식 이상",
  daily_cache_close_missing: "종가 필드 없음",
  daily_cache_empty: "일봉 데이터 비어 있음",
  daily_cache_dir_not_configured: "일봉 경로 없음",
  code_missing: "종목코드 없음",
};

const auditSourceFileLabel: Record<string, string> = {
  current_universe: "현재 유니버스",
  all_stocks: "전체 종목",
  taxonomy: "산업 분류",
  daily_cache: "일봉 캐시",
  issue_queue: "이슈 대기열",
};

const taxonomyNextActionLabel: Record<string, string> = {
  prepare_daily_cache: "일봉 준비",
  review_taxonomy_then_prepare_daily_cache: "분류 확인 후 일봉 준비",
  taxonomy_mapped_pending_daily_cache: "분류 완료, 일봉 대기",
  taxonomy_review_required_before_daily_cache: "일봉 전 분류 확인 필요",
  promote_ready_name_into_score_input_review: "점수 입력 검토로 올리기",
  ready_for_score_input_review: "점수 입력 검토 가능",
};

const industryKeyLabel: Record<string, string> = {
  telecom: "통신",
  semicon_material: "반도체 소재",
  semiconductor_materials: "반도체 소재",
  semiconductor: "반도체",
  utility: "유틸리티",
  display: "디스플레이",
  battery: "배터리",
  semicon_equipment: "반도체 장비",
  semiconductor_equipment: "반도체 장비",
  construction: "건설",
  game: "게임",
  steel: "철강",
  insurance: "보험",
  energy: "에너지",
  retail: "유통",
  defense: "방산",
  machinery: "기계",
  software: "소프트웨어",
  chemical: "화학",
  logistics: "물류",
  auto: "자동차",
  automobile: "자동차",
  shipbuilding: "조선",
  holding: "지주",
  securities: "증권",
  food: "식품",
  internet: "인터넷",
  pharma: "제약",
  bio: "바이오",
  healthcare: "헬스케어",
  consumer: "소비재",
  platform: "플랫폼",
  medical_device: "의료기기",
  "medical device": "의료기기",
  bank: "은행",
  banks: "은행",
  entertainment: "엔터테인먼트",
  "media content": "미디어 콘텐츠",
  media_content: "미디어 콘텐츠",
  "media device": "미디어 장비",
  media_device: "미디어 장비",
  electronic_parts: "전자부품",
  "electronic parts": "전자부품",
  broadcast_equipment: "방송 장비",
  "broadcast equipment": "방송 장비",
  computer_hardware: "컴퓨터 하드웨어",
  "computer hardware": "컴퓨터 하드웨어",
  technology_hardware: "기술 하드웨어",
  "technology hardware": "기술 하드웨어",
  precision_instrument: "정밀기기",
  "precision instrument": "정밀기기",
  interior_construction: "인테리어 시공",
  "interior construction": "인테리어 시공",
  environmental_services: "환경 서비스",
  "environmental services": "환경 서비스",
  education_services: "교육 서비스",
  "education services": "교육 서비스",
  professional_services: "전문 서비스",
  "professional services": "전문 서비스",
  business_services: "기업 서비스",
  "business services": "기업 서비스",
  agriculture: "농업",
  space: "우주 / 항공우주",
  aerospace: "우주 / 항공우주",
  ai_infrastructure: "AI 인프라",
  value_up_policy: "밸류업 정책",
};

export function displayIndustryLabel(value?: string | null) {
  if (!value) return "--";
  const text = String(value).trim();
  if (!text) return "--";
  return industryKeyLabel[text.toLowerCase()] || text;
}

export function displayThemeTypeLabel(value?: string | null) {
  if (!value) return "--";
  return prettifyKeyLabel(String(value));
}

export function displaySourceTierLabel(value?: string | null) {
  if (!value) return "--";
  return sourceTierLabel[value] || prettifyKeyLabel(String(value));
}

export function displayThemeStatusLabel(value?: string | null) {
  if (!value) return "--";
  return themeStatusLabel[value] || prettifyKeyLabel(String(value));
}

export function displayClassificationSourceLabel(value?: string | null) {
  if (!value) return "--";
  return classificationSourceLabel[value] || prettifyKeyLabel(String(value));
}

export function labelReasonCode(code?: string | null) {
  if (!code) return "--";
  return reviewBucketLabel[code] || riskFlagLabel[code] || dataQualityLabel[code] || prettifyKeyLabel(String(code));
}

export function joinReasonCodes(codes?: string[] | null, emptyLabel = "--") {
  if (!codes?.length) return emptyLabel;
  return codes.map((code) => labelReasonCode(code)).join(", ");
}

export function formatSampleWarning(horizon?: { sample_warning?: string | null }) {
  if (!horizon?.sample_warning) return null;
  return sampleWarningLabel[horizon.sample_warning] || horizon.sample_warning;
}

export function displayListingTypeLabel(value?: string | null) {
  if (!value) return "--";
  return listingTypeLabel[value] || "상장 유형 확인 필요";
}

export function displayExpansionRequirementLabel(value?: string | null) {
  if (!value) return "--";
  return expansionRequirementLabel[value] || "확장 준비 항목 확인 필요";
}

export function displayDailyCacheReasonLabel(value?: string | null) {
  if (!value) return "--";
  return dailyCacheReasonLabel[value] || "일봉 준비 사유 확인 필요";
}

export function displayAuditSourceFileLabel(value?: string | null) {
  if (!value) return "--";
  return auditSourceFileLabel[value] || "원본 파일 확인 필요";
}

export function displayBackfillActionLabel(value?: string | null) {
  if (!value) return "--";
  return taxonomyNextActionLabel[value] || "다음 준비 단계 확인 필요";
}

export function displayUniverseGroupLabel(value?: string | null) {
  if (!value) return "미분류 그룹";
  return industryKeyLabel[String(value).trim().toLowerCase()] || prettifyKeyLabel(String(value).trim());
}
