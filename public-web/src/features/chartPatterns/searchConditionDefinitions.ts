import { CHART_SCORE_HELP, TREND_SCORE_HELP, TOTAL_SCORE_HELP, LEAD_LAG_SCORE_HELP, QUALITY_SCORE_HELP } from "@shared/utils/publicChartScoreHelp";
import { formatNumber } from "@shared/utils/formatters";
import { RSI_HELP, indicatorValueLabel } from "@shared/components/chartIndicators";

export type NumericField =
  | "rsi14" | "macd" | "macd_histogram" | "bbw20"
  | `gap${number}` | `pullback${number}` | `rebound${number}` | `slope${number}`
  | `ma${number}_change_${number}` | `ma${number}_ma${number}_gap_pct`
  | `box${number}_distance` | `box${number}_width` | `range${number}` | `volume${number}_${number}`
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

export type RuleOperator = ">=" | ">" | "<=" | "<" | "between";

export type NumericFieldOption = {
  value: NumericField;
  label: string;
  unit: "점" | "%" | "%/일" | "배" | "원" | "";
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
    detail: TOTAL_SCORE_HELP,
  },
  {
    value: "rs_score",
    label: "선행·후행 점수",
    unit: "점",
    defaultOperator: ">=",
    defaultValue: 60,
    inputStep: 1,
    detail: LEAD_LAG_SCORE_HELP,
  },
  {
    value: "quality_score",
    label: "거래 품질 점수",
    unit: "점",
    defaultOperator: ">=",
    defaultValue: 50,
    inputStep: 1,
    detail: QUALITY_SCORE_HELP,
  },
  {
    value: "chart_type_score",
    label: "차트 점수",
    unit: "점",
    defaultOperator: ">=",
    defaultValue: 60,
    inputStep: 1,
    detail: CHART_SCORE_HELP,
  },
  {
    value: "trend_structure_score",
    label: "추세·가격 위치 점수",
    unit: "점",
    defaultOperator: ">=",
    defaultValue: 50,
    inputStep: 1,
    detail: TREND_SCORE_HELP,
  },
  {
    value: "bullish_score",
    label: "상승 흐름 점수",
    unit: "점",
    defaultOperator: ">=",
    defaultValue: 45,
    inputStep: 1,
    detail: "기존 보조 지표로, 모양·진행 상태에 따른 차트 점수와 별개입니다. 기존 유형별 고정 점수에 이동평균선 상승 상태를 더한 사이트 내부 0~100점입니다. 45점 이상부터 상승 후보로 분류하지만 상승확률은 아닙니다.",
  },
  {
    value: "bearish_score",
    label: "하락 부담 점수",
    unit: "점",
    defaultOperator: ">=",
    defaultValue: 40,
    inputStep: 1,
    detail: "기존 보조 지표로, 모양·진행 상태에 따른 차트 점수와 별개입니다. 하락 기울기, 이동평균선 아래 위치, 큰 낙폭과 변동성을 합친 0~100점입니다. 40점 이상은 하락 주의 후보이며, 제외하려면 40점 미만으로 설정합니다.",
  },
  {
    value: "breakdown_score",
    label: "하단 이탈 점수",
    unit: "점",
    defaultOperator: ">=",
    defaultValue: 35,
    inputStep: 1,
    detail: "기존 보조 지표로, 모양·진행 상태에 따른 차트 점수와 별개입니다. 40일 가격 범위 하단과 20·60일선 하향 이탈 등을 합친 0~100점입니다. 35점 이상은 하단 이탈 후보이며, 제외하려면 35점 미만으로 설정합니다.",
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
    detail: "최근 공개 자료의 현재가입니다. 일봉 차트에서는 최신 거래일의 종가에 해당하며 실시간 호가가 아닙니다.",
  },
  {
    value: "gap5",
    label: "현재가와 5일선 거리",
    unit: "%",
    defaultOperator: "<=",
    defaultValue: 2,
    inputStep: 0.1,
    detail: "(현재가−5일 이동평균선)÷5일 이동평균선×100입니다. +는 현재가가 선보다 높음, −는 낮음이며 기간 상승률이 아닙니다. 2% 이하는 선 아래 가격도 포함합니다.",
  },
  {
    value: "gap20",
    label: "현재가와 20일선 거리",
    unit: "%",
    defaultOperator: "<=",
    defaultValue: 3,
    inputStep: 0.1,
    detail: "(현재가−20일 이동평균선)÷20일 이동평균선×100입니다. +3%는 현재가가 선보다 3% 높음, −2%는 2% 낮음이며 20일간 상승률이 아닙니다. 선 근처는 −2% 이상과 +3% 이하처럼 아래·위 범위를 함께 지정합니다.",
  },
  {
    value: "gap60",
    label: "현재가와 60일선 거리",
    unit: "%",
    defaultOperator: ">=",
    defaultValue: 0,
    inputStep: 0.1,
    detail: "(현재가−60일 이동평균선)÷60일 이동평균선×100입니다. +는 현재가가 선보다 높음, −는 낮음이며 60일간 상승률이 아닙니다. 0% 이상은 선과 같거나 위에 있는 상태입니다.",
  },
  {
    value: "pullback20",
    label: "현재가의 20거래일 최고 종가 대비 하락률",
    unit: "%",
    defaultOperator: ">=",
    defaultValue: 3,
    inputStep: 0.1,
    detail: "(최근 20거래일 최고 종가−현재가)÷최고 종가×100입니다. 5%는 현재가가 그 최고 종가보다 5% 낮다는 뜻입니다. 최신 일봉을 포함하며 장중 고가는 제외합니다.",
  },
  {
    value: "rebound20",
    label: "현재가의 20거래일 최저 종가 대비 상승률",
    unit: "%",
    defaultOperator: ">=",
    defaultValue: 5,
    inputStep: 0.1,
    detail: "(현재가−최근 20거래일 최저 종가)÷최저 종가×100입니다. 5%는 현재가가 그 최저 종가보다 5% 높다는 뜻입니다. 최신 일봉을 포함하며 장중 저가는 제외합니다.",
  },
  {
    value: "breakout_proximity_pct",
    label: "현재가와 40일 박스 상단 거리",
    unit: "%",
    defaultOperator: "<=",
    defaultValue: 3,
    inputStep: 0.1,
    detail: "(40일 박스 상단−현재가)÷상단×100입니다. +3%는 현재가가 상단보다 3% 아래, −1%는 1% 위입니다. 현재가와 이평선 거리와는 부호 방향이 다릅니다.",
  },
  {
    value: "ma20_ma60_gap_pct",
    label: "20일선과 60일선 간격",
    unit: "%",
    defaultOperator: "<=",
    defaultValue: 2,
    inputStep: 0.1,
    detail: "(20일선−60일선)÷60일선×100입니다. +는 20일선이 위, −는 아래입니다. 절댓값이 아니므로 2% 이하에는 −10%도 포함됩니다. 간격이 작은 후보는 −2% 이상과 +2% 이하처럼 범위를 지정합니다.",
  },
];

export const ACTIVITY_FIELD_OPTIONS: NumericFieldOption[] = [
  { value: "macd", label: "MACD(12·26·9) · 추세", unit: "원", defaultOperator: ">", defaultValue: 0, inputStep: 0.01,
    detail: "12일 EMA에서 26일 EMA를 뺀 값입니다. 0보다 크면 단기 평균이 장기 평균보다 높습니다. 단위는 원이며 수익률이 아니므로 종목 간 크기를 단순 비교하지 않습니다. 검색은 12·26·9로 고정되며 차트 설정을 바꿔도 검색 조건은 바뀌지 않습니다." },
  { value: "macd_histogram", label: "MACD 막대(12·26·9) · 신호선 차이", unit: "원", defaultOperator: ">", defaultValue: 0, inputStep: 0.01,
    detail: "MACD에서 신호선(MACD의 9일 EMA)을 뺀 값입니다. 0보다 크면 MACD가 신호선 위에 있습니다. 최신 값이 양수인 것과 오늘 상향 돌파한 것은 다릅니다. 돌파일은 발생 조건의 0 초과 진입으로 찾습니다. 검색은 12·26·9로 고정되며 매수·매도 신호를 보장하지 않습니다." },
  { value: "bbw20", label: "BBW(20·2) · 밴드 폭", unit: "%", defaultOperator: "<=", defaultValue: 10, inputStep: 0.1,
    detail: "(볼린저 상단−하단)÷20일 평균 종가×100입니다. 표준편차 배수는 2로 고정합니다. 값이 작으면 최근 가격 범위가 좁다는 뜻이며 상승·하락 방향을 나타내지 않습니다. 차트 설정을 바꿔도 검색 기준은 20·2입니다." },
  { value: "rsi14", label: "RSI(14) · 상승·하락 강도", unit: "", defaultOperator: "<",
    defaultValue: 30, inputStep: 0.1, detail: RSI_HELP },
  {
    value: "vol_ratio",
    label: "5일·20일 평균 거래량 비율",
    unit: "배",
    defaultOperator: ">=",
    defaultValue: 1.2,
    inputStep: 0.1,
    detail: "최근 5거래일 평균 거래량÷최근 20거래일 평균 거래량입니다. 1.2배는 5일 평균이 20일 평균보다 20% 많다는 뜻이며 전일 대비 증가율이 아닙니다. 20일 평균에는 최근 5일도 포함됩니다.",
  },
  {
    value: "atr",
    label: "14일 변동폭 비율(ATR)",
    unit: "%",
    defaultOperator: "<=",
    defaultValue: 4,
    inputStep: 0.1,
    detail: "일중 고가·저가와 전일 종가 간 차이를 반영한 14일 ATR을 최신 종가로 나눈 비율입니다. 하루 변동폭을 완화해 나타낸 값이며 14일간 상승률이나 하락률이 아닙니다.",
  },
  {
    value: "slope20",
    label: "20일 종가 회귀선 기울기",
    unit: "%/일",
    defaultOperator: ">",
    defaultValue: 0,
    inputStep: 0.1,
    detail: "최근 20거래일의 종가 전체에 가장 잘 맞는 직선으로 가격 흐름을 요약합니다. 첫날과 마지막 날만 연결한 선이 아닙니다. 기울기 = 회귀선의 하루 변화액 ÷ 20일 평균 종가 × 100. 평균 종가 10,000원에서 선이 하루 20원 높아지면 +0.2%/일입니다. 화면 각도나 실제 하루 수익률, 20일 총수익률과 다릅니다.",
  },
  {
    value: "slope60",
    label: "60일 종가 회귀선 기울기",
    unit: "%/일",
    defaultOperator: ">",
    defaultValue: 0,
    inputStep: 0.1,
    detail: "최근 60거래일의 종가 전체에 가장 잘 맞는 직선으로 가격 흐름을 요약합니다. 첫날과 마지막 날만 연결한 선이 아닙니다. 기울기 = 회귀선의 하루 변화액 ÷ 60일 평균 종가 × 100. 평균 종가 10,000원에서 선이 하루 20원 높아지면 +0.2%/일입니다. 화면 각도나 실제 하루 수익률, 60일 총수익률과 다릅니다.",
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
    label: "40일 박스 상·하단 폭",
    unit: "%",
    defaultOperator: "<=",
    defaultValue: 15,
    inputStep: 0.1,
    detail: "최근 40거래일 고가 82백분위와 저가 18백분위로 정한 박스의 폭입니다. (상단−하단)÷하단×100이며 박스 성립 조건을 충족한 경우만 계산합니다.",
  },
  {
    value: "recent_large_drop_pct_20d",
    label: "20거래일 최고·최저 종가 차이",
    unit: "%",
    defaultOperator: ">=",
    defaultValue: 12,
    inputStep: 0.1,
    detail: "최근 20거래일 (최고 종가−최저 종가)÷최고 종가×100입니다. 고점·저점의 발생 순서는 보지 않으며 최대 낙폭(MDD)이 아닙니다.",
  },
  {
    value: "recent_large_drop_pct_60d",
    label: "60거래일 최고·최저 종가 차이",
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

export const MA_PERIODS = [5, 20, 60, 120] as const;
export const EXTREME_PERIODS = [5, 20, 60, 250] as const;
export const RECENT_PERIODS = [3, 5, 10, 20] as const;
export const HISTORICAL_PRICE_HELP = "최근 기간은 최신 일봉을 포함합니다. 과거 검색의 현재가는 검사하는 해당 거래일의 종가입니다. 여러 조건은 서로 다른 날짜에 충족해도 포함됩니다.";
export type MetricFamily = "price" | "gap" | "extreme" | "boxDistance" | "spread" | "maChange" | "regression" | "volume" | "atr" | "boxWidth" | "range" | "rsi" | "macd" | "macd_histogram" | "bbw";
export const METRIC_FAMILIES: Array<{ value: MetricFamily; label: string; group: string; defaultField: NumericField }> = [
  { value: "macd", label: "MACD(12·26·9) · 추세", group: "추세·변화", defaultField: "macd" },
  { value: "macd_histogram", label: "MACD 막대(12·26·9) · 신호선 차이", group: "추세·변화", defaultField: "macd_histogram" },
  { value: "bbw", label: "BBW(20·2) · 밴드 폭", group: "거래량·변동폭", defaultField: "bbw20" },
  { value: "rsi", label: "RSI(14) · 상승·하락 강도", group: "추세·변화", defaultField: "rsi14" },
  { value: "price", label: "현재가", group: "가격·위치", defaultField: "current_price" },
  { value: "gap", label: "현재가와 이평선 거리", group: "가격·위치", defaultField: "gap20" },
  { value: "extreme", label: "고점·저점 대비 현재 위치", group: "가격·위치", defaultField: "pullback20" },
  { value: "boxDistance", label: "현재가와 박스 상단 거리", group: "가격·위치", defaultField: "breakout_proximity_pct" },
  { value: "spread", label: "이평선 간격", group: "가격·위치", defaultField: "ma20_ma60_gap_pct" },
  { value: "maChange", label: "이평선 변화율", group: "추세·변화", defaultField: "ma20_slope" },
  { value: "regression", label: "종가 회귀선 기울기", group: "추세·변화", defaultField: "slope20" },
  { value: "volume", label: "평균 거래량 비율", group: "거래량·변동폭", defaultField: "vol_ratio" },
  { value: "atr", label: "변동폭 비율(ATR)", group: "거래량·변동폭", defaultField: "atr" },
  { value: "boxWidth", label: "박스 상·하단 폭", group: "거래량·변동폭", defaultField: "box_width_pct" },
  { value: "range", label: "최고·최저 종가 차이", group: "거래량·변동폭", defaultField: "recent_large_drop_pct_20d" },
];
export function metricParameters(field: NumericField): { family: MetricFamily; period: number; second: number; lag: number; extreme: "pullback" | "rebound" } {
  const numbers = field.match(/\d+/g)?.map(Number) || [];
  const family: MetricFamily = field.startsWith("gap") ? "gap" : /^(pullback|rebound)/.test(field) ? "extreme"
    : field === "breakout_proximity_pct" || /^box\d+_distance/.test(field) ? "boxDistance"
    : field === "box_width_pct" || /^box\d+_width/.test(field) ? "boxWidth"
    : field.includes("_gap_pct") ? "spread" : /_(slope|change_)/.test(field) ? "maChange"
    : field.startsWith("slope") ? "regression" : field === "vol_ratio" || field.startsWith("volume") ? "volume"
    : field.startsWith("range") || field.startsWith("recent_large_drop") ? "range" : field === "atr" ? "atr" : field === "rsi14" ? "rsi" : field === "macd" || field === "macd_histogram" ? field : field === "bbw20" ? "bbw" : "price";
  return { family, period: numbers[0] ?? (family.startsWith("box") ? 40 : family === "volume" ? 5 : 20), second: numbers[1] ?? (family === "volume" ? 20 : 60), lag: numbers[1] ?? 1, extreme: field.startsWith("rebound") ? "rebound" : "pullback" };
}
export function metricField(p: ReturnType<typeof metricParameters>): NumericField {
  const { family, period: n, second: b, lag, extreme } = p;
  switch (family) {
    case "macd": return "macd";
    case "macd_histogram": return "macd_histogram";
    case "bbw": return "bbw20";
    case "rsi": return "rsi14";
    case "price": return "current_price";
    case "gap": return `gap${n}`;
    case "extreme": return `${extreme}${n}`;
    case "boxDistance": return n === 40 ? "breakout_proximity_pct" : `box${n}_distance`;
    case "boxWidth": return n === 40 ? "box_width_pct" : `box${n}_width`;
    case "spread": return `ma${n}_ma${b}_gap_pct`;
    case "maChange": return lag === 1 && (n === 20 || n === 60) ? `ma${n}_slope` as NumericField : `ma${n}_change_${lag}`;
    case "regression": return `slope${n}`;
    case "volume": return n === 5 && b === 20 ? "vol_ratio" : `volume${n}_${b}`;
    case "atr": return "atr";
    case "range": return n === 20 || n === 60 ? `recent_large_drop_pct_${n}d` : `range${n}`;
  }
}
const addField = (value: NumericField, base: NumericField, label: string, detail: string) => {
  if (!NUMERIC_FIELD_OPTIONS.some((item) => item.value === value)) NUMERIC_FIELD_OPTIONS.push({ ...NUMERIC_FIELD_OPTIONS.find((item) => item.value === base)!, value, label, detail });
};
for (const n of MA_PERIODS) {
  addField(`gap${n}`, "gap20", `현재가와 ${n}일선 거리`, `(해당일 종가−${n}일선)÷${n}일선×100입니다. +는 선 위, −는 선 아래입니다.`);
  for (const lag of [1, 5, 20, 60]) addField(metricField({ ...metricParameters("ma20_slope"), period: n, lag }), "ma20_slope", `${n}일선 ${lag}거래일 전 대비 변화율`, `(해당일 ${n}일선÷${lag}거래일 전 ${n}일선−1)×100입니다. 이평선 계산 기간과 비교 기간은 서로 다릅니다.`);
  for (const b of MA_PERIODS) if (n !== b) addField(`ma${n}_ma${b}_gap_pct`, "ma20_ma60_gap_pct", `${n}일선과 ${b}일선 간격`, `(${n}일선−${b}일선)÷${b}일선×100입니다. +는 첫 번째 선이 위, −는 아래입니다.`);
}
for (const n of EXTREME_PERIODS) {
  const periodHelp = n === 250 ? " 250거래일은 약 1년이며 정확한 52주가 아닙니다. 유효한 종가가 250개 모두 있어야 계산하며 부족하거나 누락되면 미관측입니다." : "";
  addField(`pullback${n}`, "pullback20", `현재가의 ${n}거래일 최고 종가 대비 하락률`, `(최근 ${n}거래일 최고 종가−해당일 종가)÷최고 종가×100입니다. 검사하는 거래일을 포함하며 장중 고가는 제외합니다. 0%는 기간 최고 종가와 같다는 뜻이며 새 고점 돌파를 구분하지 않습니다.${periodHelp}`);
  addField(`rebound${n}`, "rebound20", `현재가의 ${n}거래일 최저 종가 대비 상승률`, `(해당일 종가−최근 ${n}거래일 최저 종가)÷최저 종가×100입니다. 검사하는 거래일을 포함하며 장중 저가는 제외합니다. 0%는 기간 최저 종가와 같다는 뜻이며 새 저점 이탈을 구분하지 않습니다.${periodHelp}`);
}
for (const n of [5, 20, 60]) {
  addField(`slope${n}`, "slope20", `${n}일 종가 회귀선 기울기`, `${n}거래일 종가에 가장 잘 맞는 직선의 하루 변화액÷기간 평균 종가×100입니다. 단위는 %/일이며 화면 각도나 기간 수익률이 아닙니다.`);
  addField(metricField({ ...metricParameters("range5"), period: n }), "recent_large_drop_pct_20d", `${n}거래일 최고·최저 종가 차이`, `최근 ${n}거래일 (최고 종가−최저 종가)÷최고 종가×100입니다. 발생 순서와 무관하며 최대 낙폭(MDD)이 아닙니다.`);
}
for (const n of [20, 40, 60]) {
  addField(`box${n}_distance`, "breakout_proximity_pct", `현재가와 ${n}일 박스 상단 거리`, `(${n}일 박스 상단−해당일 종가)÷상단×100입니다. +는 상단 아래, −는 상단 위입니다.`);
  addField(`box${n}_width`, "box_width_pct", `${n}일 박스 상·하단 폭`, `${n}거래일 고가 82백분위와 저가 18백분위의 유효 박스입니다. (상단−하단)÷하단×100으로 계산합니다.`);
}
for (const [a, b] of [[5, 60], [20, 60]]) addField(`volume${a}_${b}`, "vol_ratio", `${a}일·${b}일 평균 거래량 비율`, `최근 ${a}거래일 평균 거래량÷최근 ${b}거래일 평균 거래량입니다. 긴 기간에 짧은 기간도 포함됩니다.`);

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
  ">": "검사하는 거래일에 비교 대상이 기준선을 초과(>)한 종목을 찾습니다. 같은 값은 제외합니다.",
  "<": "검사하는 거래일에 비교 대상이 기준선 미만(<)인 종목을 찾습니다. 같은 값은 제외합니다.",
  cross_up: "왼쪽 값이 오른쪽 값을 아래에서 위로 지난 종목을 찾습니다.",
  cross_down: "왼쪽 값이 오른쪽 값을 위에서 아래로 지난 종목을 찾습니다.",
  cross_up_above: "지정 기간 안에 상향 돌파했고 최신 값도 기준선 초과(>)인 종목입니다. 같은 값은 제외하며 기간 내내 위에 있었다는 뜻은 아닙니다.",
  cross_down_below: "지정 기간 안에 하향 이탈했고 최신 값도 기준선 미만(<)인 종목입니다. 같은 값은 제외하며 기간 내내 아래에 있었다는 뜻은 아닙니다.",
};

export const OPERATOR_LABELS: Record<RuleOperator, string> = {
  ">=": "이상",
  ">": "초과",
  "<=": "이하",
  "<": "미만",
  between: "사이",
};

export function numericFieldLabel(value: NumericField) {
  return NUMERIC_FIELD_OPTIONS.find((item) => item.value === value)?.label || value;
}

export function numericFieldShortLabel(field: NumericField) {
  return ({ rsi14: "RSI(14)", macd: "MACD", macd_histogram: "MACD 막대", bbw20: "BBW" } as Partial<Record<NumericField, string>>)[field] ?? numericFieldLabel(field).split(" · ")[0];
}

export function numericResultValueLabel(field: NumericField, value: number) {
  if (["macd", "macd_histogram"].includes(field)) return Math.abs(value) >= 1
    ? value.toLocaleString("ko-KR", { maximumFractionDigits: 0 }) : indicatorValueLabel(value);
  if (["rsi14", "bbw20"].includes(field)) return Math.abs(value) > 0 && Math.abs(value) < .1
    ? indicatorValueLabel(value) : value.toLocaleString("ko-KR", { maximumFractionDigits: 1 });
  return numericRuleValueLabel(field, value);
}

export function numericRuleDisplayValue(field: NumericField, value: number) {
  return value * (NUMERIC_FIELD_CONFIG[field].inputScale ?? 1);
}

export function numericRuleValueLabel(field: NumericField, value: number) {
  const config = NUMERIC_FIELD_CONFIG[field];
  if (["macd", "macd_histogram", "bbw20"].includes(field)) return `${indicatorValueLabel(value)}${config.unit}`;
  const displayValue = numericRuleDisplayValue(field, value);
  const decimals = String(displayValue).split(".")[1]?.length ?? 0;
  const digits = Number.isInteger(displayValue) ? 0 : Math.min(4, Math.max(decimals, config.unit === "배" ? 2 : 1));
  return `${formatNumber(displayValue === 0 ? 0 : displayValue, digits)}${config.unit}`;
}

export function metricChipLabel(rule: { field: NumericField; operator: RuleOperator; value: number; upper?: number; recentDays?: number; requireCurrent?: boolean; version?: 2 }) {
  if (rule.operator === "between" || rule.recentDays || rule.version === 2) {
    const criterion = rule.operator === "between" ? `${numericRuleValueLabel(rule.field, rule.value)}~${numericRuleValueLabel(rule.field, rule.upper ?? rule.value)}` : `${numericRuleValueLabel(rule.field, rule.value)} ${OPERATOR_LABELS[rule.operator]}`;
    return `${numericFieldShortLabel(rule.field)} ${criterion}${rule.recentDays ? ` · 최근 ${rule.recentDays}거래일${rule.requireCurrent ? " · 현재도 충족" : ""}` : ""}`;
  }
  if (["gap5", "gap20", "gap60"].includes(rule.field)) {
    const line = `${rule.field.slice(3)}일선`;
    if (rule.value > 0 && [">", ">="].includes(rule.operator)) return `현재가가 ${line}보다 ${numericRuleValueLabel(rule.field, rule.value)} ${OPERATOR_LABELS[rule.operator]} 높음`;
    if (rule.value < 0 && ["<", "<="].includes(rule.operator)) return `현재가가 ${line}보다 ${numericRuleValueLabel(rule.field, -rule.value)} ${rule.operator === "<" ? "초과" : "이상"} 낮음`;
  }
  const signed = ["gap5", "gap20", "gap60", "ma20_ma60_gap_pct", "breakout_proximity_pct"].includes(rule.field) && rule.value > 0 ? "+" : "";
  return `${numericFieldLabel(rule.field)} ${signed}${numericRuleValueLabel(rule.field, rule.value)} ${OPERATOR_LABELS[rule.operator]}`;
}

export function comparisonChipLabel(rule: { left: ComparisonField; operator: ComparisonOperator; right: ComparisonField; withinDays: number | null; recentDays?: number; requireCurrent?: boolean; version?: 2 }) {
  const left = `${COMPARISON_FIELD_LABELS[rule.left]}${rule.left === "current_price" ? "가" : "이"}`;
  const right = COMPARISON_FIELD_LABELS[rule.right];
  const base = rule.operator === ">" || rule.operator === "<"
    ? `${left} ${right}보다 ${rule.operator === ">" ? "높음" : "낮음"}`
    : `${left} ${right}${rule.right === "current_price" ? "를" : "을"} ${COMPARISON_OPERATOR_LABELS[rule.operator]}`;
  const days = rule.withinDays || rule.recentDays;
  const cross = rule.operator.startsWith("cross_");
  const when = days ? cross && rule.version !== 2 ? ` · 0~${days}거래일 전 발생` : ` · 최근 ${days}거래일${cross ? " 내 발생" : " 내 충족"}` : rule.version === 2 ? " · 최신 일봉 기준" : "";
  return `${cross || rule.recentDays ? "기존 조건 · " : ""}${base}${when}${rule.requireCurrent ? ` · 현재도 ${rule.operator.includes("down") || rule.operator === "<" ? "아래" : "위"}` : ""}`;
}
