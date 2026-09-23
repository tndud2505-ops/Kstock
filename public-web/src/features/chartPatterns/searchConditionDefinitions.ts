import { formatNumber } from "@shared/utils/formatters";

export type NumericField =
  | "chart_type_score"
  | "trend_structure_score"
  | "current_price"
  | "gap5"
  | "rs_score"
  | "similarity"
  | "gap20"
  | "gap60"
  | "ma120"
  | "slope20"
  | "slope60"
  | "ma20_slope"
  | "ma60_slope"
  | "box_width_pct"
  | "breakout_proximity_pct"
  | "recent_large_drop_pct_20d"
  | "recent_large_drop_pct_60d"
  | "ma20_ma60_gap_pct"
  | "pullback20"
  | "rebound20"
  | "vol_ratio"
  | "atr"
  | "total_score"
  | "quality_score"
  | "bullish_score"
  | "bearish_score"
  | "breakdown_score";

export type RuleOperator = ">=" | ">" | "<=" | "<";

export type NumericFieldOption = {
  value: NumericField;
  label: string;
  unit: "점" | "%" | "%/일" | "배" | "원";
  defaultOperator: RuleOperator;
  defaultValue: number;
  inputStep: number;
  inputScale?: number;
  detail: string;
};

export type ComparisonField = "current_price" | "ma5" | "ma20" | "ma60" | "ma120";

export type ComparisonOperator = ">" | "<" | "cross_up" | "cross_down" | "cross_up_above" | "cross_down_below";

export const SCORE_FIELD_OPTIONS: NumericFieldOption[] = [
  {
    value: "total_score",
    label: "종합 비교점수",
    unit: "점",
    defaultOperator: ">=",
    defaultValue: 50,
    inputStep: 1,
    detail: "선행·후행·차트 유형·추세·가격 위치·거래 품질을 합산하고 공매도·대차 감점을 뺀 0~100점입니다. 50점 이상은 넓게, 60점 이상은 엄격하게 찾는 시작값입니다.",
  },
  {
    value: "rs_score",
    label: "선행·후행 점수",
    unit: "점",
    defaultOperator: ">=",
    defaultValue: 60,
    inputStep: 1,
    detail: "업종조정 수익률의 1~5거래일 시차와 이후 반응을 비교한 0~100점입니다. 유효한 선행·후행 역할 점수 중 높은 하나를 반영하며 상승확률은 아닙니다.",
  },
  {
    value: "quality_score",
    label: "거래 품질 점수",
    unit: "점",
    defaultOperator: ">=",
    defaultValue: 50,
    inputStep: 1,
    detail: "14일 ATR과 5일/20일 평균 거래량 비율로 계산한 0~100점입니다. 거래량 비율은 1.2배에 가까울수록 높게 평가하며 이동평균 값은 포함하지 않습니다.",
  },
  {
    value: "chart_type_score",
    label: "차트 유형 점수",
    unit: "점",
    defaultOperator: ">=",
    defaultValue: 60,
    inputStep: 1,
    detail: "TIGHT_BASE, BREAKOUT_READY, UP_CHANNEL, EARLY_TURN 등 분류된 유형 자체에 부여한 0~100점입니다.",
  },
  {
    value: "trend_structure_score",
    label: "추세·가격 위치 점수",
    unit: "점",
    defaultOperator: ">=",
    defaultValue: 50,
    inputStep: 1,
    detail: "20·60일선 전일 대비 변화율과 이격, 눌림·반등 위치만 계산한 0~100점입니다. ATR과 거래량은 포함하지 않습니다.",
  },
  {
    value: "bullish_score",
    label: "상승 흐름 점수",
    unit: "점",
    defaultOperator: ">=",
    defaultValue: 45,
    inputStep: 1,
    detail: "차트 유형 점수에 이동평균선 상승 상태를 더한 사이트 내부 0~100점입니다. 45점 이상부터 상승 후보로 분류하지만 상승확률은 아닙니다.",
  },
  {
    value: "bearish_score",
    label: "하락 부담 점수",
    unit: "점",
    defaultOperator: ">=",
    defaultValue: 40,
    inputStep: 1,
    detail: "하락 기울기, 이동평균선 아래 위치, 큰 낙폭과 변동성을 합친 0~100점입니다. 40점 이상은 하락 주의 후보이며, 제외하려면 40점 미만으로 설정합니다.",
  },
  {
    value: "breakdown_score",
    label: "하단 이탈 점수",
    unit: "점",
    defaultOperator: ">=",
    defaultValue: 35,
    inputStep: 1,
    detail: "40일 가격 범위 하단과 20·60일선 하향 이탈 등을 합친 0~100점입니다. 35점 이상은 하단 이탈 후보이며, 제외하려면 35점 미만으로 설정합니다.",
  },
];

export const POSITION_FIELD_OPTIONS: NumericFieldOption[] = [
  {
    value: "current_price",
    label: "현재가",
    unit: "원",
    defaultOperator: ">=",
    defaultValue: 10000,
    inputStep: 100,
    detail: "최근 공개 스냅샷의 현재가입니다. 가격대 검색에 사용합니다.",
  },
  {
    value: "gap5",
    label: "5일선 거리",
    unit: "%",
    defaultOperator: "<=",
    defaultValue: 2,
    inputStep: 0.1,
    detail: "현재가가 5일 이동평균선에서 떨어진 거리입니다. 선 근처는 아래·위 범위를 함께 지정합니다.",
  },
  {
    value: "gap20",
    label: "20일선 거리",
    unit: "%",
    defaultOperator: "<=",
    defaultValue: 3,
    inputStep: 0.1,
    detail: "현재가가 20일 이동평균선에서 떨어진 거리입니다. +3%는 선보다 3% 위, -2%는 2% 아래이며, 근처 후보는 -2% 이상과 +3% 이하를 함께 추가합니다.",
  },
  {
    value: "gap60",
    label: "60일선 거리",
    unit: "%",
    defaultOperator: ">=",
    defaultValue: 0,
    inputStep: 0.1,
    detail: "현재가가 60일 이동평균선에서 떨어진 거리입니다. 0% 이상은 60일선 위, 0% 미만은 60일선 아래라는 뜻입니다.",
  },
  {
    value: "pullback20",
    label: "20거래일 최고 종가 대비 조정폭",
    unit: "%",
    defaultOperator: ">=",
    defaultValue: 3,
    inputStep: 0.1,
    detail: "최신 일봉을 포함한 20거래일의 최고 종가 대비 하락률입니다. 장중 고가는 제외합니다. 3~12% 범위는 3% 이상과 12% 이하를 함께 추가합니다.",
  },
  {
    value: "rebound20",
    label: "20거래일 최저 종가 대비 반등폭",
    unit: "%",
    defaultOperator: ">=",
    defaultValue: 5,
    inputStep: 0.1,
    detail: "최신 일봉을 포함한 20거래일의 최저 종가 대비 상승률입니다. 장중 저가는 제외합니다.",
  },
  {
    value: "breakout_proximity_pct",
    label: "40일 박스 상단까지 거리",
    unit: "%",
    defaultOperator: "<=",
    defaultValue: 3,
    inputStep: 0.1,
    detail: "현재가에서 40일 박스 상단까지 남은 거리입니다. 0% 부근은 상단 근처이며 음수는 이미 상단을 넘은 상태입니다.",
  },
  {
    value: "ma20_ma60_gap_pct",
    label: "20·60일선 간격",
    unit: "%",
    defaultOperator: "<=",
    defaultValue: 2,
    inputStep: 0.1,
    detail: "20일선이 60일선에서 떨어진 비율입니다. 0% 근처는 두 선이 모인 상태입니다.",
  },
];

export const ACTIVITY_FIELD_OPTIONS: NumericFieldOption[] = [
  {
    value: "vol_ratio",
    label: "최근 거래량 비율",
    unit: "배",
    defaultOperator: ">=",
    defaultValue: 1.2,
    inputStep: 0.1,
    detail: "최근 5일 평균 거래량을 20일 평균으로 나눈 값입니다. 1배는 비슷함, 1.2배는 20% 증가, 1.5배는 50% 증가입니다.",
  },
  {
    value: "atr",
    label: "14일 평균 변동폭",
    unit: "%",
    defaultOperator: "<=",
    defaultValue: 4,
    inputStep: 0.1,
    detail: "최근 14일의 하루 가격 변동폭을 현재가 대비 비율로 나타낸 ATR입니다. 낮을수록 비교적 조용하고, 5% 이상이면 흔들림이 큰 편입니다.",
  },
  {
    value: "slope20",
    label: "20거래일 종가 추세 기울기",
    unit: "%/일",
    defaultOperator: ">",
    defaultValue: 0,
    inputStep: 0.1,
    detail: "최근 20거래일 종가에 맞춘 회귀선의 하루 변화액을 해당 기간 평균 종가로 나눈 비율입니다. 0.2%/일은 평균 종가 대비 하루 0.2%의 기울기이며, 20일 총수익률이나 매일의 상승률이 아닙니다.",
  },
  {
    value: "slope60",
    label: "60거래일 종가 추세 기울기",
    unit: "%/일",
    defaultOperator: ">",
    defaultValue: 0,
    inputStep: 0.1,
    detail: "최근 60거래일 종가에 맞춘 회귀선의 하루 변화액을 해당 기간 평균 종가로 나눈 비율입니다. 0.2%/일은 평균 종가 대비 하루 0.2%의 기울기이며, 60일 총수익률이나 매일의 상승률이 아닙니다.",
  },
  {
    value: "ma20_slope",
    label: "20일선 전일 대비 변화율",
    unit: "%",
    defaultOperator: ">",
    defaultValue: 0,
    inputStep: 0.1,
    detail: "(최신 20일 이동평균÷직전 거래일 20일 이동평균−1)×100입니다. 종가의 기간 회귀 기울기와 다릅니다.",
  },
  {
    value: "ma60_slope",
    label: "60일선 전일 대비 변화율",
    unit: "%",
    defaultOperator: ">",
    defaultValue: 0,
    inputStep: 0.1,
    detail: "(최신 60일 이동평균÷직전 거래일 60일 이동평균−1)×100입니다. 종가의 기간 회귀 기울기와 다릅니다.",
  },
  {
    value: "box_width_pct",
    label: "40일 박스 폭",
    unit: "%",
    defaultOperator: "<=",
    defaultValue: 15,
    inputStep: 0.1,
    detail: "최근 40거래일 고가 82백분위와 저가 18백분위로 정한 박스의 폭입니다. (상단−하단)÷하단×100이며 박스 성립 조건을 충족한 경우만 계산합니다.",
  },
  {
    value: "recent_large_drop_pct_20d",
    label: "20거래일 종가 범위",
    unit: "%",
    defaultOperator: ">=",
    defaultValue: 12,
    inputStep: 0.1,
    detail: "최근 20거래일 (최고 종가−최저 종가)÷최고 종가×100입니다. 고점·저점의 발생 순서는 보지 않으며 최대 낙폭(MDD)이 아닙니다.",
  },
  {
    value: "recent_large_drop_pct_60d",
    label: "60거래일 종가 범위",
    unit: "%",
    defaultOperator: ">=",
    defaultValue: 18,
    inputStep: 0.1,
    detail: "최근 60거래일 (최고 종가−최저 종가)÷최고 종가×100입니다. 고점·저점의 발생 순서는 보지 않으며 최대 낙폭(MDD)이 아닙니다.",
  },
];

export const NUMERIC_FIELD_OPTIONS: NumericFieldOption[] = [
  ...POSITION_FIELD_OPTIONS,
  ...ACTIVITY_FIELD_OPTIONS,
  ...SCORE_FIELD_OPTIONS,
];

export const NUMERIC_FIELD_CONFIG = Object.fromEntries(
  NUMERIC_FIELD_OPTIONS.map((option) => [option.value, option]),
) as Record<NumericField, NumericFieldOption>;


export const COMPARISON_FIELD_LABELS: Record<ComparisonField, string> = {
  current_price: "현재가",
  ma5: "5일선",
  ma20: "20일선",
  ma60: "60일선",
  ma120: "120일선",
};

export const COMPARISON_OPERATOR_LABELS: Record<ComparisonOperator, string> = {
  ">": "위",
  "<": "아래",
  cross_up: "상향 돌파",
  cross_down: "하향 이탈",
  cross_up_above: "상향 돌파 후 현재 위",
  cross_down_below: "하향 이탈 후 현재 아래",
};

export const COMPARISON_OPERATOR_HELP: Record<ComparisonOperator, string> = {
  ">": "현재 시점에 왼쪽 값이 오른쪽 값보다 높은 종목을 찾습니다.",
  "<": "현재 시점에 왼쪽 값이 오른쪽 값보다 낮은 종목을 찾습니다.",
  cross_up: "왼쪽 값이 오른쪽 값을 아래에서 위로 지난 종목을 찾습니다.",
  cross_down: "왼쪽 값이 오른쪽 값을 위에서 아래로 지난 종목을 찾습니다.",
  cross_up_above: "지정 기간 안에 상향 돌파했고 최신 값도 기준선 위인 종목입니다. 기간 내내 위에 있었다는 뜻은 아닙니다.",
  cross_down_below: "지정 기간 안에 하향 이탈했고 최신 값도 기준선 아래인 종목입니다. 기간 내내 아래에 있었다는 뜻은 아닙니다.",
};

export const OPERATOR_LABELS: Record<RuleOperator, string> = {
  ">=": "이상",
  ">": "초과",
  "<=": "이하",
  "<": "미만",
};

export function numericFieldLabel(value: NumericField) {
  return NUMERIC_FIELD_OPTIONS.find((item) => item.value === value)?.label || value;
}

export function numericRuleDisplayValue(field: NumericField, value: number) {
  return value * (NUMERIC_FIELD_CONFIG[field].inputScale ?? 1);
}

export function numericRuleValueLabel(field: NumericField, value: number) {
  const config = NUMERIC_FIELD_CONFIG[field];
  const displayValue = numericRuleDisplayValue(field, value);
  const decimals = String(displayValue).split(".")[1]?.length ?? 0;
  const digits = Number.isInteger(displayValue) ? 0 : Math.min(4, Math.max(decimals, config.unit === "배" ? 2 : 1));
  return `${formatNumber(displayValue === 0 ? 0 : displayValue, digits)}${config.unit}`;
}

export function metricChipLabel(rule: { field: NumericField; operator: RuleOperator; value: number }) {
  return `${numericFieldLabel(rule.field)} ${numericRuleValueLabel(rule.field, rule.value)} ${OPERATOR_LABELS[rule.operator]}`;
}

export function comparisonChipLabel(rule: { left: ComparisonField; operator: ComparisonOperator; right: ComparisonField; withinDays: number | null }) {
  const base = `${COMPARISON_FIELD_LABELS[rule.left]} ${COMPARISON_OPERATOR_LABELS[rule.operator]} ${COMPARISON_FIELD_LABELS[rule.right]}`;
  return rule.withinDays ? `${base} · 최근 ${rule.withinDays}거래일` : base;
}
