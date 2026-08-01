import { type KeyboardEvent, useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { PageMeta } from "../../app/PageMeta";
import { Panel } from "@shared/components/Panel";
import { StatusBadge } from "@shared/components/StatusBadge";
import { buildWeightedHorizonXPositions } from "@shared/utils/industryReturnSpacing";
import {
  LONG_TERM_INDUSTRY_STATE_ORDER,
  LONG_TERM_INDUSTRY_STATE_PROFILES,
  type LongTermIndustryStateLabel,
} from "@shared/utils/longTermIndustryStates";

type ChartVariant = "resistance" | "turn" | "pullback" | "channel" | "box" | "gap" | "volume" | "volatility" | "score" | "industry";

type FilterManualItem = {
  id: string;
  group: string;
  label: string;
  badge: string;
  headline: string;
  setting: string;
  chartExample: string;
  startValues: string[];
  combine: string[];
  avoid: string[];
  chartVariant: ChartVariant;
};

type FilterManualGroup = {
  id: string;
  title: string;
  subtitle: string;
  items: FilterManualItem[];
};

type MethodologyView = "scanner" | "simulation" | "rs" | "industry" | "loan" | "short-sale";


type ScreenGuideStepDetail = {
  idSuffix: string;
  label: string;
  headline: string;
  setting: string;
  chartExample: string;
  startValues: string[];
  combine: string[];
  avoid: string[];
};

type IndustryTabExample = {
  itemId: string;
  title: string;
  tabLabel: string;
  situation: string;
  check: string;
  next: string;
  states: Array<{
    label: string;
    meaning: string;
  }>;
  summary: Array<{
    label: string;
    value: string;
  }>;
  rows: Array<{
    label: string;
    meta: string;
    value: string;
    state: string;
    detail: string;
  }>;
};

type IndustryDecisionFlowStep = {
  id: string;
  label: LongTermIndustryStateLabel;
  question: string;
  decision: string;
  usage: string;
  caution: string;
  visualTitle: string;
  visualKind: (typeof LONG_TERM_INDUSTRY_STATE_PROFILES)[LongTermIndustryStateLabel]["visualKind"];
  metrics: Array<{
    label: string;
    value: string;
    baselineValue: number;
    industryValue: number;
    excessValue: number;
  }>;
  confirmations: Array<{
    label: string;
    value: string;
    fill: number;
  }>;
};

const chartTypeItems: FilterManualItem[] = [
  {
    id: "resistance",
    group: "차트 유형",
    label: "저항대 근접",
    badge: "차트 유형 1/5",
    headline: "가격이 전고점, 박스 상단, 이동평균 저항 근처까지 올라온 모양입니다.",
    setting: "차트 유형에서 저항대 근접을 1개만 선택합니다.",
    chartExample: "박스권 상단이 10,000원인데 현재가가 9,850원처럼 위쪽 저항 영역에 가까운 상태입니다.",
    startValues: [
      "차트 유형 점수 60 이상: 저항대 근접 후보를 넓게 봅니다.",
      "차트 유형 점수 70 이상: 저항대 근처라는 근거가 더 뚜렷한 후보만 봅니다.",
      "눌림폭 0-4%: 최근 고점이나 박스 상단에 가까운 후보를 확인합니다.",
    ],
    combine: ["거래량 증가", "이격도 확대", "박스권 상단 근접"],
    avoid: ["저항대 근접은 돌파 확정이 아닙니다.", "이격도 확대가 같이 붙으면 이미 많이 오른 후보일 수 있습니다."],
    chartVariant: "resistance",
  },
  {
    id: "turn",
    group: "차트 유형",
    label: "추세전환 시도",
    badge: "차트 유형 2/5",
    headline: "하락 또는 횡보 뒤에 가격이 단기 이동평균 회복을 시도하는 모양입니다.",
    setting: "차트 유형에서 추세전환 시도를 선택하고, 거래량과 20일선 거리를 같이 봅니다.",
    chartExample: "20일선 아래에 있던 가격이 반등하면서 20일선 근처로 올라오는 흐름입니다.",
    startValues: [
      "20일선 거리 -3%~+3%: 이동평균선 회복 구간을 봅니다.",
      "반등폭 5% 이상: 최근 저점에서 의미 있게 올라온 후보를 봅니다.",
      "거래량 비율 1.2 이상: 회복 시도에 관심 증가가 붙는지 확인합니다.",
    ],
    combine: ["거래량 증가", "변동성 확대"],
    avoid: ["추세전환 시도는 아직 확인 중인 흐름입니다.", "ATR이 너무 높으면 반등보다 급등락일 수 있습니다."],
    chartVariant: "turn",
  },
  {
    id: "pullback",
    group: "차트 유형",
    label: "눌림목",
    badge: "차트 유형 3/5",
    headline: "상승 흐름 중 가격이 잠시 쉬고 20일선 근처에서 지지를 확인하는 모양입니다.",
    setting: "차트 유형에서 눌림목을 선택하고, 눌림폭과 20일선 거리를 같이 봅니다.",
    chartExample: "상승 후 최근 고점에서 3-12% 정도 내려온 뒤 거래량이 줄며 버티는 구간입니다.",
    startValues: [
      "눌림폭 3-12%: 너무 얕지도 깊지도 않은 눌림 후보를 봅니다.",
      "20일선 거리 -2%~+4%: 20일선 근처에서 버티는지 확인합니다.",
      "ATR 3.0 이하: 흔들림이 과도하지 않은 눌림을 우선 봅니다.",
    ],
    combine: ["거래량 증가", "변동성 확대 제외", "20일선 거리 조건"],
    avoid: ["눌림목은 하락 초입과 헷갈릴 수 있습니다.", "60일선 거리까지 크게 음수면 중기 흐름 약화를 함께 확인합니다."],
    chartVariant: "pullback",
  },
  {
    id: "channel",
    group: "차트 유형",
    label: "상승 추세 채널",
    badge: "차트 유형 4/5",
    headline: "저점과 고점이 함께 높아지며 우상향 범위 안에서 움직이는 모양입니다.",
    setting: "차트 유형에서 상승 추세 채널을 선택하고, 20일선/60일선 거리를 같이 봅니다.",
    chartExample: "채널 하단에서는 반등하고, 채널 상단에서는 속도가 둔화되는 흐름입니다.",
    startValues: [
      "20일선 거리 0-8%: 단기 추세 위에 있으나 너무 멀지 않은 후보를 봅니다.",
      "60일선 거리 0% 이상: 중기 흐름이 위쪽인지 확인합니다.",
      "ATR 3.8 미만: 채널 흐름이 과격하게 흔들리는 후보를 줄입니다.",
    ],
    combine: ["이격도 확대", "박스권 상단 근접", "거래량 증가"],
    avoid: ["채널 상단에 가까우면 추격 위험이 커질 수 있습니다.", "채널은 선을 정확히 맞추는 것이 아니라 영역으로 봅니다."],
    chartVariant: "channel",
  },
  {
    id: "box",
    group: "차트 유형",
    label: "박스권/횡보",
    badge: "차트 유형 5/5",
    headline: "상단과 하단 범위 안에서 방향 없이 옆으로 움직이는 모양입니다.",
    setting: "차트 유형에서 박스권/횡보를 선택하고, 상단 근접 여부를 동시 조건으로 확인합니다.",
    chartExample: "9,000원-10,000원 사이를 반복하며 뚜렷한 추세가 아직 없는 상태입니다.",
    startValues: [
      "박스권 상단 근접: 횡보 범위 위쪽 후보를 따로 봅니다.",
      "거래량 비율 1.2 이상: 박스권 안에서 관심이 늘어나는지 확인합니다.",
      "차트 유형 점수 60 이상: 박스권이라는 분류가 뚜렷한 후보를 봅니다.",
    ],
    combine: ["박스권 상단 근접", "거래량 증가"],
    avoid: ["박스권은 방향성이 약한 구간입니다.", "상단 근접만 보고 돌파로 단정하지 않습니다."],
    chartVariant: "box",
  },
];

const conditionItems: FilterManualItem[] = [
  {
    id: "box-top",
    group: "보조 조건",
    label: "박스권 상단 근접",
    badge: "보조 조건",
    headline: "횡보 범위의 위쪽 가격대에 가까운 보조 조건입니다.",
    setting: "박스권/횡보 차트 유형과 같이 보거나, 저항대 근접 후보를 더 좁힐 때 씁니다.",
    chartExample: "박스 하단 9,000원, 상단 10,000원일 때 현재가가 9,800원 부근이면 상단 근접으로 봅니다.",
    startValues: [
      "눌림폭 0-3%: 최근 고점 또는 범위 상단에 가까운 후보를 봅니다.",
      "20일선 거리 -1% 이상: 단기 평균선 아래로 많이 밀리지 않은 후보를 봅니다.",
      "거래량 비율 1.2 이상: 상단 근처에서 관심이 붙는지 확인합니다.",
    ],
    combine: ["박스권/횡보", "저항대 근접", "거래량 증가"],
    avoid: ["박스권 상단 근접은 돌파가 아닙니다.", "상단에서 밀리는지, 거래량이 붙는지 함께 확인합니다."],
    chartVariant: "box",
  },
  {
    id: "gap",
    group: "보조 조건",
    label: "이격도 확대",
    badge: "보조 조건",
    headline: "가격이 20일선 또는 60일선에서 많이 벌어진 보조 조건입니다.",
    setting: "보조 조건에서 이격도 확대를 켜거나, 수치 조건에서 20일선 거리 또는 60일선 거리를 직접 넣습니다.",
    chartExample: "20일선 거리 +10%는 20일선보다 가격이 10% 위에 있다는 뜻입니다. 키움식 이격도 110%와 비슷한 해석입니다.",
    startValues: [
      "20일선 거리 +10% 이상: 단기 이격 확대 후보입니다.",
      "60일선 거리 +18% 이상: 중기 이격도 큰 후보입니다.",
      "과열 제외: 20일선 거리 <= 10을 직접 추가합니다.",
    ],
    combine: ["저항대 근접", "상승 추세 채널", "거래량 증가"],
    avoid: ["이격도 확대는 차트 모양이 아니라 거리 조건입니다.", "이격이 크다고 바로 하락한다는 뜻은 아닙니다."],
    chartVariant: "gap",
  },
  {
    id: "volatility",
    group: "보조 조건",
    label: "변동성 확대",
    badge: "보조 조건",
    headline: "ATR 기준으로 최근 가격 흔들림이 커진 보조 조건입니다.",
    setting: "보조 조건에서 변동성 확대를 켜거나, 수치 조건에서 ATR을 직접 넣습니다.",
    chartExample: "ATR은 평균 가격 변동폭입니다. 방향 지표가 아니라 위아래 흔들림이 큰지 보는 지표입니다.",
    startValues: [
      "ATR 2.0 이하: 비교적 조용한 후보.",
      "ATR 3.0 이하: 눌림목처럼 안정적인 후보를 찾을 때 시작점으로 씁니다.",
      "ATR 3.5 이상: 이 사이트에서 변동성 확대 조건으로 분류합니다.",
    ],
    combine: ["추세전환 시도", "거래량 증가", "상단 비교값"],
    avoid: ["ATR에는 보편적인 좋은 값이 없습니다.", "같은 종목의 과거 ATR, 같은 업종 종목, 가격대가 비슷한 종목끼리 비교합니다."],
    chartVariant: "volatility",
  },
  {
    id: "volume",
    group: "보조 조건",
    label: "거래량 증가",
    badge: "보조 조건",
    headline: "최근 거래량이 평소보다 늘어난 보조 조건입니다.",
    setting: "보조 조건에서 거래량 증가를 켜거나, 수치 조건에서 거래량 비율을 직접 넣습니다.",
    chartExample: "거래량 비율 1.5는 최근 거래량이 기준 평균보다 약 1.5배라는 뜻입니다.",
    startValues: [
      "거래량 비율 1.2 이상: 관심 증가 후보를 넓게 봅니다.",
      "거래량 비율 1.5 이상: 거래량 증가가 뚜렷한 후보를 봅니다.",
      "거래량 비율 2.0 이상: 뉴스성 급증 가능성을 따로 확인합니다.",
    ],
    combine: ["저항대 근접", "추세전환 시도", "박스권/횡보"],
    avoid: ["거래량 증가는 방향을 말하지 않습니다.", "급등 후 거래량 증가는 추격 위험과 같이 봅니다."],
    chartVariant: "volume",
  },
];

const numericItems: FilterManualItem[] = [
  {
    id: "numeric-total",
    group: "수치 조건",
    label: "종합 필터값",
    badge: "수치 조건",
    headline: "차트, RS, 품질을 함께 반영한 후보 압축 점수입니다.",
    setting: "수치 조건에서 종합 필터값을 고르고 >= 기준을 넣습니다.",
    chartExample: "종합 필터값이 높으면 여러 기준이 동시에 맞은 후보지만, 매수 점수는 아닙니다.",
    startValues: [">= 60: 넓은 후보 압축.", ">= 65: 상단 후보만 분리.", ">= 75: 강한 후보만 좁게 봅니다."],
    combine: ["차트 유형", "상대강도(RS)", "품질값"],
    avoid: ["종합 점수는 추천 확정값이 아닙니다.", "점수가 높아도 가격 위치와 거래량을 같이 봅니다."],
    chartVariant: "score",
  },
  {
    id: "numeric-rs",
    group: "수치 조건",
    label: "상대강도(RS)",
    badge: "수치 조건",
    headline: "같은 시장 안에서 상대적으로 강한 흐름인지 보는 값입니다.",
    setting: "수치 조건에서 상대강도(RS)를 고르고 >= 기준을 넣습니다.",
    chartExample: "상대강도(RS) 70은 비교 기준 안에서 강한 쪽으로 분류된 후보입니다.",
    startValues: [">= 55: 약한 후보를 줄입니다.", ">= 60: 상대강도 우선 후보.", ">= 70: 강한 흐름만 좁게 봅니다."],
    combine: ["산업군", "종합 필터값", "품질값"],
    avoid: ["RS는 시장 대비 강도이지 수익 보장이 아닙니다.", "단기 급등 후보는 이격도 확대를 같이 봅니다."],
    chartVariant: "score",
  },
  {
    id: "numeric-quality",
    group: "수치 조건",
    label: "품질값",
    badge: "수치 조건",
    headline: "과열, 변동성, 거래 활동을 같이 본 후보 품질 값입니다.",
    setting: "수치 조건에서 품질값을 고르고 >= 기준을 넣습니다.",
    chartExample: "품질값이 높으면 점수 구성이 비교적 안정적이지만, 안전한 종목이라는 뜻은 아닙니다.",
    startValues: [">= 50: 품질 낮은 후보를 줄입니다.", ">= 60: 균형 후보를 우선 봅니다.", ">= 70: 품질 상단 후보만 봅니다."],
    combine: ["ATR", "거래량 비율", "20일선 거리"],
    avoid: ["품질값은 리스크 제거가 아닙니다.", "거래량 급증이나 뉴스성 움직임은 별도로 확인합니다."],
    chartVariant: "score",
  },
  {
    id: "chart-score",
    group: "수치 조건",
    label: "차트 유형 점수",
    badge: "수치 조건",
    headline: "선택한 차트 유형이 얼마나 뚜렷한지 보는 점수입니다.",
    setting: "수치 조건에서 차트 유형 점수를 고르고 기준값을 넣습니다.",
    chartExample: "저항대 근접을 골랐는데 차트 유형 점수가 높으면 그 모양으로 분류한 근거가 더 뚜렷합니다.",
    startValues: [">= 60: 후보를 넓게 압축합니다.", ">= 70: 더 뚜렷한 후보만 봅니다.", "< 50: 차트 유형이 애매할 수 있어 상세 화면 확인이 필요합니다."],
    combine: ["차트 유형", "거래량 증가", "20일선 거리"],
    avoid: ["점수는 매수 점수가 아닙니다.", "차트 유형 점수만 단독으로 쓰지 말고 가격 위치와 거래량을 같이 봅니다."],
    chartVariant: "score",
  },
  {
    id: "numeric-similarity",
    group: "수치 조건",
    label: "유사도",
    badge: "수치 조건",
    headline: "현재 차트가 분류된 기준 패턴과 얼마나 비슷한지 보는 값입니다.",
    setting: "수치 조건에서 유사도를 고르고 >= 기준을 넣습니다.",
    chartExample: "유사도가 높으면 분류된 차트 유형과 더 가까운 모양으로 봅니다.",
    startValues: [">= 50: 패턴 유사 후보.", ">= 60: 분류 근거가 비교적 뚜렷한 후보.", ">= 70: 유사도가 높은 후보만 봅니다."],
    combine: ["차트 유형", "차트 유형 점수", "거래량 증가"],
    avoid: ["유사도는 미래 움직임 예측값이 아닙니다.", "비슷한 모양이어도 위치와 거래량이 다르면 해석이 달라집니다."],
    chartVariant: "score",
  },
  {
    id: "numeric-bullish",
    group: "수치 조건",
    label: "상단 비교값",
    badge: "비교 조건",
    headline: "상단 돌파나 위쪽 압력과 가까운 후보를 비교하는 값입니다.",
    setting: "수치 조건에서 상단 비교값을 고르고 >= 기준을 넣습니다.",
    chartExample: "상단 비교값이 높으면 저항대나 박스 상단 쪽 움직임을 따로 비교하기 좋습니다.",
    startValues: [">= 50: 상단 비교 후보.", ">= 60: 상단 근처 흐름이 비교적 뚜렷한 후보.", ">= 70: 강한 상단 비교 후보만 봅니다."],
    combine: ["저항대 근접", "박스권 상단 근접", "거래량 증가"],
    avoid: ["상단 비교값은 돌파 확정값이 아닙니다.", "상단에서 밀리는 흐름과 거래량을 같이 봅니다."],
    chartVariant: "resistance",
  },
  {
    id: "numeric-bearish",
    group: "수치 조건",
    label: "하단 비교값",
    badge: "비교 조건",
    headline: "하단 이탈이나 약한 위치에 가까운 후보를 비교하는 값입니다.",
    setting: "수치 조건에서 하단 비교값을 고르고 >= 기준을 넣습니다.",
    chartExample: "하단 비교값이 높으면 지지선 아래쪽 압력이나 약한 후보를 따로 분리할 때 씁니다.",
    startValues: [">= 50: 하단 비교 후보.", ">= 60: 약한 위치 확인 후보.", ">= 70: 하단 압력이 큰 후보만 봅니다."],
    combine: ["60일선 거리", "120일선", "ATR"],
    avoid: ["하단 비교값은 반등 신호가 아닙니다.", "낙폭이 큰 후보는 거래량과 지지 여부를 같이 봅니다."],
    chartVariant: "volatility",
  },
  {
    id: "numeric-breakdown",
    group: "수치 조건",
    label: "범위 밖 값",
    badge: "비교 조건",
    headline: "평소 범위 밖으로 벗어난 정도를 비교하는 값입니다.",
    setting: "수치 조건에서 범위 밖 값을 고르고 >= 기준을 넣습니다.",
    chartExample: "범위 밖 값이 높으면 박스권이나 최근 변동 범위에서 벗어난 후보를 따로 봅니다.",
    startValues: [">= 50: 범위 이탈 후보.", ">= 60: 범위 밖 움직임이 뚜렷한 후보.", ">= 70: 강한 이탈 후보만 봅니다."],
    combine: ["박스권/횡보", "변동성 확대", "거래량 증가"],
    avoid: ["범위 밖 값은 방향의 좋고 나쁨을 말하지 않습니다.", "상방 이탈과 하방 이탈을 상세 차트에서 나눠 봅니다."],
    chartVariant: "box",
  },
  {
    id: "numeric-gap20",
    group: "수치 조건",
    label: "20일선 거리",
    badge: "수치 조건",
    headline: "현재 가격이 20일선에서 몇 퍼센트 떨어져 있는지 보는 값입니다.",
    setting: "수치 조건에서 20일선 거리를 고르고 >=, <= 기준을 넣습니다.",
    chartExample: "20일선 거리 +5는 현재가가 20일선보다 5% 위, -3은 3% 아래라는 뜻입니다.",
    startValues: ["-3~+3: 이동평균선 근처 후보입니다.", "+10 이상: 단기 이격 확대 후보입니다.", "<= 10: 단기 과열 후보를 줄일 때 씁니다."],
    combine: ["눌림목", "이격도 확대", "상승 추세 채널"],
    avoid: ["20일선은 단기 기준입니다.", "이동평균선은 후행 지표라 단독 판단에 쓰지 않습니다."],
    chartVariant: "gap",
  },
  {
    id: "numeric-gap60",
    group: "수치 조건",
    label: "60일선 거리",
    badge: "수치 조건",
    headline: "현재 가격이 60일선에서 몇 퍼센트 떨어져 있는지 보는 값입니다.",
    setting: "수치 조건에서 60일선 거리를 고르고 >=, <= 기준을 넣습니다.",
    chartExample: "60일선 거리 +3은 현재가가 60일선보다 3% 위, -5는 5% 아래라는 뜻입니다.",
    startValues: [">= 0: 중기 이동평균선 위 후보입니다.", "-3~+5: 60일선 근처 후보입니다.", ">= 18: 중기 이격이 큰 후보입니다."],
    combine: ["상승 추세 채널", "20일선 거리", "120일선"],
    avoid: ["60일선은 중기 기준입니다.", "중기선 위 위치만으로 좋은 후보라고 확정하지 않습니다."],
    chartVariant: "gap",
  },
  {
    id: "ma120",
    group: "수치 조건",
    label: "120일선",
    badge: "수치 조건",
    headline: "현재 가격과 장기 기준선의 위치를 함께 보려는 필터입니다.",
    setting: "수치 조건에서 120일선을 고르고 기준 가격대를 직접 넣습니다.",
    chartExample: "120일선 9,200원은 최근 장기 평균 가격대가 그 부근에 있다는 뜻입니다.",
    startValues: [
      "120일선은 장기 추세 확인용 기준선으로 먼저 봅니다.",
      "현재가와 120일선을 함께 보면 장기 기준선 위/아래 위치를 빠르게 확인할 수 있습니다.",
      "20일선, 60일선 거리와 같이 보면 단기·중기·장기 위치를 한 번에 비교하기 쉽습니다.",
    ],
    combine: ["20일선 거리", "60일선 거리", "상승 추세 채널"],
    avoid: ["120일선만으로 매수/매도 판단을 확정하지 않습니다.", "장기 기준선은 반응이 느리므로 단기 급등락 해석과는 분리해서 봅니다."],
    chartVariant: "gap",
  },
  {
    id: "numeric-pullback",
    group: "수치 조건",
    label: "눌림폭",
    badge: "수치 조건",
    headline: "최근 고점에서 얼마나 내려왔는지 보는 값입니다.",
    setting: "수치 조건에서 눌림폭을 고르고 범위 또는 >=, <= 기준을 넣습니다.",
    chartExample: "최근 20일 고점 대비 8% 내려오면 눌림폭 8입니다.",
    startValues: ["3-12: 눌림목 후보를 찾을 때 시작하기 좋습니다.", "15 이상: 조정이 깊어 하락 전환 가능성을 같이 봅니다.", "0-4: 저항대나 박스 상단 근처 후보를 봅니다."],
    combine: ["눌림목", "20일선 거리", "ATR"],
    avoid: ["눌림폭이 크다고 저점이라는 뜻은 아닙니다.", "하락 초입과 눌림목을 상세 차트에서 구분합니다."],
    chartVariant: "pullback",
  },
  {
    id: "numeric-rebound",
    group: "수치 조건",
    label: "반등폭",
    badge: "수치 조건",
    headline: "최근 저점에서 얼마나 올라왔는지 보는 값입니다.",
    setting: "수치 조건에서 반등폭을 고르고 >= 기준을 넣습니다.",
    chartExample: "최근 저점 대비 6% 오르면 반등폭 6입니다.",
    startValues: [">= 3: 약한 회복 후보.", ">= 5: 저점 회복이 시작된 후보.", ">= 10: 이미 많이 오른 후보로 따로 확인합니다."],
    combine: ["추세전환 시도", "거래량 증가", "20일선 거리"],
    avoid: ["반등폭이 크면 추격 위험이 커질 수 있습니다.", "회복 여부는 20일선 거리와 거래량을 같이 봅니다."],
    chartVariant: "turn",
  },
  {
    id: "numeric-volume-ratio",
    group: "수치 조건",
    label: "거래량 비율",
    badge: "수치 조건",
    headline: "최근 거래량이 기준 평균 대비 얼마나 늘었는지 보는 값입니다.",
    setting: "수치 조건에서 거래량 비율을 고르고 >= 기준을 넣습니다.",
    chartExample: "거래량 비율 1.5는 최근 거래량이 기준 평균보다 약 1.5배라는 뜻입니다.",
    startValues: [">= 1.2: 관심 증가 후보.", ">= 1.5: 거래량 증가가 뚜렷한 후보.", ">= 2.0: 급증 후보로 상세 확인합니다."],
    combine: ["거래량 증가", "저항대 근접", "추세전환 시도"],
    avoid: ["거래량 증가는 방향을 보장하지 않습니다.", "뉴스성 급증은 가격 위치와 함께 봅니다."],
    chartVariant: "volume",
  },
  {
    id: "atr",
    group: "수치 조건",
    label: "ATR",
    badge: "수치 조건",
    headline: "최근 가격 변동폭을 퍼센트 기준으로 보는 변동성 지표입니다.",
    setting: "수치 조건에서 ATR을 고르고, 안정적인 후보는 <=, 큰 흔들림 후보는 >=로 설정합니다.",
    chartExample: "ATR 3.5는 하루 단위 평균 변동폭이 커진 후보로 보며, 방향은 따로 말하지 않습니다.",
    startValues: ["ATR <= 3.0: 눌림목이나 안정적 후보를 볼 때 씁니다.", "ATR >= 3.5: 변동성 확대 후보를 따로 봅니다.", "ATR >= 4.0: 큰 흔들림 후보라 상세 차트를 꼭 확인합니다."],
    combine: ["변동성 확대", "거래량 증가", "하단 비교값"],
    avoid: ["ATR은 좋은 값 하나가 없습니다.", "가격대와 업종이 다른 종목끼리 단순 비교하지 않습니다."],
    chartVariant: "volatility",
  },
];

const scoreColumnItems: FilterManualItem[] = [
  {
    id: "score-total",
    group: "결과 표 정렬",
    label: "종합",
    badge: "표 정렬 1/4",
    headline: "검색 결과 표의 종합 점수 열입니다.",
    setting: "결과 표에서 종합 헤더를 눌러 종합 점수 높은 순으로 정렬합니다.",
    chartExample: "종합은 차트, RS, 품질을 함께 본 압축 값입니다.",
    startValues: ["높은 순: 여러 기준이 동시에 맞은 후보.", "낮은 순: 기준 충족이 약한 후보.", "동률이면 차트와 RS를 같이 봅니다."],
    combine: ["차트", "RS", "품질"],
    avoid: ["종합은 추천 확정값이 아닙니다.", "정렬은 후보를 앞에 두는 기능입니다."],
    chartVariant: "score",
  },
  {
    id: "score-chart",
    group: "결과 표 정렬",
    label: "차트",
    badge: "표 정렬 2/4",
    headline: "검색 결과 표의 차트 유형 점수 열입니다.",
    setting: "결과 표에서 차트 헤더를 눌러 차트 유형 점수 높은 순으로 정렬합니다.",
    chartExample: "차트 점수가 높으면 선택된 차트 유형 근거가 더 뚜렷한 후보입니다.",
    startValues: [">= 60: 차트 유형 후보.", ">= 70: 차트 근거가 뚜렷한 후보.", "< 50: 분류가 애매할 수 있습니다."],
    combine: ["차트 유형", "유사도", "거래량 증가"],
    avoid: ["차트 점수는 매수 점수가 아닙니다.", "가격 위치와 변동성을 같이 봅니다."],
    chartVariant: "score",
  },
  {
    id: "score-rs",
    group: "결과 표 정렬",
    label: "RS",
    badge: "표 정렬 3/4",
    headline: "검색 결과 표의 상대강도(RS) 열입니다.",
    setting: "결과 표에서 RS 헤더를 눌러 상대강도(RS) 높은 순으로 정렬합니다.",
    chartExample: "RS가 높으면 같은 비교 기준 안에서 상대적으로 강한 흐름으로 분류된 후보입니다.",
    startValues: [">= 55: 약한 후보 제외.", ">= 60: 상대강도 우선 후보.", ">= 70: 강한 흐름 후보."],
    combine: ["산업군", "종합", "품질"],
    avoid: ["RS는 시장 대비 강도입니다.", "단기 과열은 20일선 거리와 함께 봅니다."],
    chartVariant: "score",
  },
  {
    id: "score-quality",
    group: "결과 표 정렬",
    label: "품질",
    badge: "표 정렬 4/4",
    headline: "검색 결과 표의 품질 점수 열입니다.",
    setting: "결과 표에서 품질 헤더를 눌러 품질값 높은 순으로 정렬합니다.",
    chartExample: "품질은 후보의 안정성, 과열, 거래 활동을 함께 본 보조 점수입니다.",
    startValues: [">= 50: 품질 낮은 후보 제외.", ">= 60: 균형 후보.", ">= 70: 품질 상단 후보."],
    combine: ["종합", "ATR", "거래량 비율"],
    avoid: ["품질값은 위험 제거가 아닙니다.", "높은 품질도 상세 차트 확인이 필요합니다."],
    chartVariant: "score",
  },
];

const comparisonOperatorItems: FilterManualItem[] = [
  {
    id: "operator-ge",
    group: "비교 조건",
    label: ">=",
    badge: "비교 조건 1/4",
    headline: "입력한 값 이상인 후보만 남기는 조건입니다.",
    setting: "조건에서 >=를 고르고 기준값을 넣습니다.",
    chartExample: "상대강도(RS) >= 60은 상대강도(RS)가 60 이상인 후보만 남깁니다.",
    startValues: [">= 60: 점수 필터 시작값.", ">= 1.2: 거래량 비율 시작값.", ">= 0: 이동평균선 위 후보."],
    combine: ["종합 필터값", "상대강도(RS)", "거래량 비율"],
    avoid: ["기준을 높일수록 후보가 줄어듭니다.", "높은 값이 항상 좋은 방향을 뜻하지는 않습니다."],
    chartVariant: "score",
  },
  {
    id: "operator-gt",
    group: "비교 조건",
    label: ">",
    badge: "비교 조건 2/4",
    headline: "입력한 값보다 큰 후보만 남기는 조건입니다.",
    setting: "조건에서 >를 고르고 기준값을 넣습니다.",
    chartExample: "ATR > 3.5는 ATR이 3.5를 초과한 변동성 후보만 남깁니다.",
    startValues: ["> 0: 기준선 위 후보.", "> 1.5: 거래량 증가가 큰 후보.", "> 3.5: 변동성 확대 후보."],
    combine: ["ATR", "거래량 비율", "20일선 거리"],
    avoid: ["경계값과 같은 후보는 제외됩니다.", "급등락 값은 상세 차트에서 방향을 나눠 봅니다."],
    chartVariant: "volatility",
  },
  {
    id: "operator-le",
    group: "비교 조건",
    label: "<=",
    badge: "비교 조건 3/4",
    headline: "입력한 값 이하인 후보만 남기는 조건입니다.",
    setting: "조건에서 <=를 고르고 기준값을 넣습니다.",
    chartExample: "ATR <= 3.0은 변동성이 과하지 않은 후보를 남깁니다.",
    startValues: ["<= 3.0: 안정적 눌림 후보.", "<= 10: 단기 과열 제외.", "<= 0: 기준선 아래 후보 확인."],
    combine: ["ATR", "20일선 거리", "60일선 거리"],
    avoid: ["낮은 값이 항상 안전하다는 뜻은 아닙니다.", "거래 부진 후보도 같이 섞일 수 있습니다."],
    chartVariant: "gap",
  },
  {
    id: "operator-lt",
    group: "비교 조건",
    label: "<",
    badge: "비교 조건 4/4",
    headline: "입력한 값보다 작은 후보만 남기는 조건입니다.",
    setting: "조건에서 <를 고르고 기준값을 넣습니다.",
    chartExample: "20일선 거리 < 0은 현재가가 20일선 아래인 후보를 남깁니다.",
    startValues: ["< 0: 기준선 아래 후보.", "< 50: 낮은 점수 후보 확인.", "< 3.0: 변동성 낮은 후보."],
    combine: ["20일선 거리", "60일선 거리", "품질값"],
    avoid: ["경계값과 같은 후보는 제외됩니다.", "낮은 점수 후보를 찾는 용도는 별도 검토용입니다."],
    chartVariant: "gap",
  },
];

const industryItems: FilterManualItem[] = [
  {
    id: "industry-flow",
    group: "산업군",
    label: "산업군 흐름",
    badge: "산업군",
    headline: "같은 업종 묶음 안에서 강한 흐름과 약한 흐름을 나눕니다.",
    setting: "빠른 탐색의 산업군 칩을 고르고, 결과 표에서 종합 또는 RS 헤더를 눌러 정렬합니다.",
    chartExample: "반도체, 금융, 전력기기처럼 같은 분야 종목을 한 묶음으로 비교합니다.",
    startValues: [
      "종합 필터값 >= 60: 산업군 안에서 상위 후보 압축.",
      "상대강도(RS) >= 60: 같은 비교 기준 안에서 강한 종목 우선.",
    ],
    combine: ["산업군", "종합 필터값", "상대강도(RS)"],
    avoid: ["산업군 강세는 개별 종목 확정 신호가 아닙니다.", "산업군 안에서도 대장주와 후발주는 따로 봅니다."],
    chartVariant: "industry",
  },
  {
    id: "industry-leader",
    group: "산업군",
    label: "대표 종목",
    badge: "산업군",
    headline: "산업군 안에서 점수와 거래 활동이 먼저 올라오는 종목입니다.",
    setting: "산업군 칩 선택 뒤 결과 표에서 종합, RS, 품질 헤더를 눌러 비교합니다.",
    chartExample: "같은 산업군 안에서 상대강도(RS), 품질값, 거래량 비율이 같이 높은 종목을 앞쪽에 둡니다.",
    startValues: [
      "종합 필터값 >= 65: 산업군 내 상단 후보.",
      "거래량 비율 >= 1.2: 관심 증가 후보.",
      "차트 유형 점수 >= 60: 차트 유형 근거 확인.",
    ],
    combine: ["거래량 증가", "차트 유형 점수", "상대강도(RS)"],
    avoid: ["대표 종목은 매수 대상 확정이 아닙니다.", "뉴스성 거래량 급증은 상세 차트에서 분리합니다."],
    chartVariant: "industry",
  },
  {
    id: "industry-pullback",
    group: "산업군",
    label: "산업군 눌림",
    badge: "산업군",
    headline: "강한 산업군 안에서 단기 조정 구간의 종목을 분리합니다.",
    setting: "산업군 선택 뒤 차트 유형 눌림목, 눌림폭, ATR 조건을 같이 둡니다.",
    chartExample: "산업군 흐름은 유지되지만 개별 종목이 20일선 근처까지 쉬어가는 구간입니다.",
    startValues: [
      "눌림폭 3-12: 단기 조정 후보.",
      "20일선 거리 -2~+4: 20일선 근처.",
      "ATR <= 3.0: 과한 흔들림 제외.",
    ],
    combine: ["눌림목", "20일선 거리", "ATR"],
    avoid: ["산업군 눌림은 업종 전체 약세와 구분해야 합니다.", "60일선 이탈 종목은 중기 흐름을 다시 봅니다."],
    chartVariant: "industry",
  },
  {
    id: "industry-rotation",
    group: "산업군",
    label: "순환매 후보",
    badge: "산업군",
    headline: "강했던 산업군에서 다음 산업군으로 관심이 이동하는지 봅니다.",
    setting: "산업군별로 상대강도(RS)와 거래량 비율을 비교합니다.",
    chartExample: "한 산업군의 거래량이 줄고 다른 산업군의 거래량과 상대강도(RS)가 올라오는 흐름입니다.",
    startValues: [
      "거래량 비율 >= 1.5: 관심 이동 후보.",
      "상대강도(RS) >= 55: 약한 산업군 제외.",
      "추세전환 시도: 초기 회복 후보.",
    ],
    combine: ["추세전환 시도", "거래량 증가", "상대강도(RS)"],
    avoid: ["순환매는 사후 확인이 많습니다.", "단기 급등 산업군은 이격도 확대를 같이 봅니다."],
    chartVariant: "industry",
  },
];

function formatSignedPercent(value: number) {
  return `${value > 0 ? "+" : ""}${value.toFixed(1)}%`;
}

function buildIndustryFlowMetric(label: string, baselineValue: number, industryValue: number) {
  const excessValue = Number((industryValue - baselineValue).toFixed(1));
  return {
    label,
    value: formatSignedPercent(excessValue),
    baselineValue,
    industryValue,
    excessValue,
  };
}

const industryDecisionFlowSteps: IndustryDecisionFlowStep[] = LONG_TERM_INDUSTRY_STATE_ORDER.map((label) => {
  const profile = LONG_TERM_INDUSTRY_STATE_PROFILES[label];
  const { persistenceScore, turnaroundScore, leaderRatio, leaderCount } = profile.exampleConfirmations;
  const flowMetrics =
    label === "전환 초입"
      ? [
          buildIndustryFlowMetric("12M", 21.7, 14.5),
          buildIndustryFlowMetric("6M", 5.3, 2.4),
          buildIndustryFlowMetric("3M", -6.0, -5.6),
          buildIndustryFlowMetric("1M", -11.6, -11.5),
          buildIndustryFlowMetric("5D", 5.3, 6.1),
        ]
      : [
          buildIndustryFlowMetric("12M", 0, profile.exampleReturns[2]),
          buildIndustryFlowMetric("6M", 0, profile.exampleReturns[1]),
          buildIndustryFlowMetric("3M", 0, profile.exampleReturns[0]),
          buildIndustryFlowMetric("1M", 0, profile.exampleReturns[3]),
          buildIndustryFlowMetric("5D", 0, profile.exampleReturns[4]),
        ];
  return {
    id: profile.manualId,
    label,
    question: profile.question,
    decision: profile.stateDecision,
    usage: profile.stateFocus,
    caution: profile.stateAvoid,
    visualTitle: profile.visualTitle,
    visualKind: profile.visualKind,
    metrics: flowMetrics,
    confirmations: [
      { label: "최근 지속성", value: `${persistenceScore}/3`, fill: Math.round((persistenceScore / 3) * 100) },
      { label: "산업 전환", value: turnaroundScore.toFixed(1), fill: turnaroundScore },
      { label: "선두 비율", value: `${leaderRatio.toFixed(1)}%`, fill: leaderRatio },
      { label: "선두 종목 수", value: `${leaderCount}`, fill: Math.min(100, leaderCount * 2) },
    ],
  };
});

const industryTabManualItems: FilterManualItem[] = industryDecisionFlowSteps.map((step) => ({
  id: step.id,
  group: "산업군 흐름",
  label: step.label,
  badge: "산업군 흐름",
  headline: step.question,
  setting: step.decision,
  chartExample: step.usage,
  startValues: step.metrics.map((metric) => `${metric.label}: ${metric.value}`),
  combine: ["기준", "확인", "제외"],
  avoid: [step.caution],
  chartVariant: "industry",
}));

const scorePresetItems: FilterManualItem[] = [
  {
    id: "score",
    group: "점수 기준",
    label: "기본",
    badge: "점수 기준 1/5",
    headline: "저장된 기본 점수 순서를 그대로 보는 기준입니다.",
    setting: "점수 기준에서 기본을 선택합니다.",
    chartExample: "종합 필터값 기준으로 결과 순서를 유지합니다.",
    startValues: ["RS 50%", "차트 35%", "품질 15%"],
    combine: ["종합", "차트", "RS", "품질"],
    avoid: ["기본 점수도 추천 확정값은 아닙니다.", "상위 후보는 상세 화면에서 가격 위치를 다시 확인합니다."],
    chartVariant: "score",
  },
  {
    id: "score-rs-focus",
    group: "점수 기준",
    label: "RS 우선",
    badge: "점수 기준 2/5",
    headline: "상대강도(RS) 비중을 더 크게 보는 기준입니다.",
    setting: "점수 기준에서 RS 우선을 선택합니다.",
    chartExample: "시장 대비 강한 후보를 앞쪽에 두고 비교합니다.",
    startValues: ["RS 65%", "차트 25%", "품질 10%"],
    combine: ["RS", "산업군", "종합"],
    avoid: ["상대강도가 높아도 단기 과열일 수 있습니다.", "20일선 거리와 ATR을 같이 봅니다."],
    chartVariant: "score",
  },
  {
    id: "score-chart-focus",
    group: "점수 기준",
    label: "차트 우선",
    badge: "점수 기준 3/5",
    headline: "차트 유형 점수 비중을 더 크게 보는 기준입니다.",
    setting: "점수 기준에서 차트 우선을 선택합니다.",
    chartExample: "차트 유형 근거가 뚜렷한 후보를 앞쪽에 둡니다.",
    startValues: ["RS 35%", "차트 50%", "품질 15%"],
    combine: ["차트 유형", "차트 유형 점수", "유사도"],
    avoid: ["차트 모양만으로 매수 판단을 확정하지 않습니다.", "거래량과 가격 위치를 같이 봅니다."],
    chartVariant: "score",
  },
  {
    id: "score-stability",
    group: "점수 기준",
    label: "안정형",
    badge: "점수 기준 4/5",
    headline: "품질과 과열 회피를 더 보는 기준입니다.",
    setting: "점수 기준에서 안정형을 선택합니다.",
    chartExample: "품질 비중을 높여 변동성과 과열 후보를 더 조심스럽게 봅니다.",
    startValues: ["RS 40%", "차트 30%", "품질 30%"],
    combine: ["품질", "ATR", "20일선 이격"],
    avoid: ["안정형은 수익 보장이 아닙니다.", "거래 부진 종목과 구분해서 봅니다."],
    chartVariant: "score",
  },
  {
    id: "score-custom",
    group: "점수 기준",
    label: "직접 조정",
    badge: "점수 기준 5/5",
    headline: "RS, 차트, 품질 비중을 직접 바꾸는 기준입니다.",
    setting: "점수 기준에서 직접 조정을 선택하고 슬라이더를 조정합니다.",
    chartExample: "현재 화면 안에서만 사용자 기준 점수 순서로 다시 봅니다.",
    startValues: ["RS 슬라이더", "차트 슬라이더", "품질 슬라이더", "품질 세부 기준"],
    combine: ["RS", "차트", "품질", "변동성(ATR)"],
    avoid: ["비중을 크게 바꾸면 기존 기본 점수와 같이 비교합니다.", "화면 안에서만 유지되는 기준입니다."],
    chartVariant: "score",
  },
];

const filterGroups: FilterManualGroup[] = [
  {
    id: "chart-types",
    title: "차트 유형",
    subtitle: "대표 흐름 하나를 먼저 고릅니다.",
    items: chartTypeItems,
  },
  {
    id: "conditions",
    title: "보조 조건",
    subtitle: "거래량, 변동성, 상단 근접 같은 압축 조건입니다.",
    items: conditionItems,
  },
  {
    id: "numeric",
    title: "수치 조건",
    subtitle: "점수와 거리 기준으로 후보를 직접 자릅니다.",
    items: numericItems,
  },
  {
    id: "comparison-operators",
    title: "부등호 기준",
    subtitle: "수치 조건의 부등호 의미입니다.",
    items: comparisonOperatorItems,
  },
  {
    id: "score-columns",
    title: "결과 표 정렬",
    subtitle: "표 헤더를 눌러 기준별로 다시 봅니다.",
    items: scoreColumnItems,
  },
  {
    id: "score-settings",
    title: "점수 기준",
    subtitle: "점수 기준으로 결과 순서를 다시 봅니다.",
    items: scorePresetItems,
  },
  {
    id: "industry",
    title: "산업군",
    subtitle: "같은 업종 묶음 안에서 비교합니다.",
    items: industryItems,
  },
];

const filterGuideGroups = filterGroups.filter((group) => group.id !== "industry");


type MethodologyScreenGuideView = Exclude<MethodologyView, "scanner" | "industry">;
type MethodologyScreenGuide = {
  id: string;
  label: string;
  summary: string;
};

const methodologyScreenGuides: Record<MethodologyScreenGuideView, MethodologyScreenGuide> = {
  simulation: {
    id: "simulation",
    label: "시뮬레이션",
    summary: "현재 추천 규칙을 과거 일봉에 다시 적용해 추천 유지형 성과를 확인하는 화면입니다.",
  },
  rs: {
    id: "rs",
    label: "RS",
    summary: "같은 업종 안에서 리더와 후발 후보를 비교하는 화면입니다.",
  },
  loan: {
    id: "loan",
    label: "대차잔고",
    summary: "대차잔고 상위 200종목 중 최근 5일 증가율 상위 종목을 읽는 화면입니다.",
  },
  "short-sale": {
    id: "short-sale",
    label: "공매도",
    summary: "기준일의 대차잔고와 공매도 거래 흐름을 한 화면에서 비교합니다.",
  },
};

const screenGuideStepDetails: Record<MethodologyScreenGuideView, ScreenGuideStepDetail[]> = {
  simulation: [
    {
      idSuffix: "when",
      label: "언제 보는지",
      headline: "공통 종목군 전체를 날짜별로 다시 계산한 뒤 산업군·TOP N·점수 가중치를 적용합니다.",
      setting: "산업군, TOP N, RS·차트·품질 가중치를 바꿔 같은 조건의 결과를 비교합니다.",
      chartExample: "각 날짜의 상승 조건 추천 후보를 점수로 정렬해 TOP N을 고르고 같은 비중으로 구성합니다.",
      startValues: ["산업군: 후보 비교 범위", "TOP N: 같은 날 편입 수", "RS 50 · 차트 35 · 품질 15: 기본 점수 가중치"],
      combine: ["누적 수익", "최대 낙폭", "최근 구간", "거래 목록"],
      avoid: ["시뮬레이션은 과거 일봉에 현재 규칙을 재적용한 결과입니다.", "실제 공개 추천 이력이나 실거래 성과가 아닙니다."],
    },
    {
      idSuffix: "first",
      label: "먼저 볼 것",
      headline: "추천 유지형은 종가 신호 다음 거래일 시가에 진입하고, 해제 신호 다음 거래일 시가에 청산합니다.",
      setting: "기간이 끝날 때도 보유 중이면 마지막 거래일 종가로 정리합니다.",
      chartExample: "추천이 유지되는 동안 보유하고, 추천이 풀린 다음 거래일 시가를 청산가로 사용합니다.",
      startValues: ["신호: 거래일 종가", "진입: 다음 거래일 시가", "청산: 해제 다음 거래일 시가", "기간 끝: 마지막 종가 청산"],
      combine: ["누적 수익", "최대 낙폭", "최근 구간", "거래 목록"],
      avoid: ["수수료와 슬리피지는 현재 결과에 포함되지 않습니다.", "일봉 기준 결과를 실제 체결 가능 수익으로 읽지 않습니다."],
    },
    {
      idSuffix: "action",
      label: "바로 할 일",
      headline: "요약 수치와 거래 내역을 함께 보며 어떤 기준으로 청산됐는지 확인합니다.",
      setting: "누적 수익·최대 낙폭·승률만 보지 말고 진입일, 청산일, 청산 기준과 보유일을 같이 봅니다.",
      chartExample: "일별 곡선은 진입일 시가부터, 보유일 종가와 청산일 실제 청산가까지의 수익률을 같은 비중으로 누적합니다.",
      startValues: ["신호일: 추천 확정 종가", "진입일·진입가: 다음 거래일 시가", "청산일·청산가: 해제 다음 거래일 시가", "청산 기준: 추천 해제 · 구간 종료"],
      combine: ["누적 수익", "최대 낙폭", "TOP N"],
      avoid: ["수수료와 슬리피지는 현재 결과에 포함되지 않습니다.", "일봉 기준 결과를 실제 체결 가능 수익으로 읽지 않습니다."],
    },
    {
      idSuffix: "next",
      label: "다음 화면",
      headline: "과거 비교를 끝낸 뒤에는 현재 화면의 후보와 근거를 별도로 확인합니다.",
      setting: "RS, 산업군, 종목검색에서 현재 기준일의 상대 강도와 차트 위치를 다시 봅니다.",
      chartExample: "가상 재생 결과는 현재 종목 상태를 대신하지 않으며 주문 기능도 제공하지 않습니다.",
      startValues: ["RS: 업종 안 비교 점수", "산업군: 현재 묶음의 흐름", "종목검색: 현재 후보와 차트", "상세: 가격 위치와 근거"],
      combine: ["RS", "종목검색", "상세 차트"],
      avoid: ["시뮬레이션만으로 매수·매도를 결정하지 않습니다.", "이용안내와 시뮬레이션에는 주문·자동매매 기능이 없습니다."],
    },
  ],
  rs: [
    {
      idSuffix: "when",
      label: "언제 보는지",
      headline: "같은 산업군 안에서 리더와 구성 종목의 상대 위치를 비교할 때 씁니다.",
      setting: "산업군 요약 행을 고르면 아래 상세 표에서 각 종목의 RS 비교 점수와 상태를 봅니다.",
      chartExample: "화면용 RS 비교 점수는 리더와의 RS 갭과 리더 차트 유사도를 가중 평균한 값입니다.",
      startValues: ["산업군 행: 리더와 구성 종목의 요약", "RS 비교 점수: 화면용 상대 비교 값", "갭: 리더와의 차이", "유사도: 리더 차트와의 닮음 정도"],
      combine: ["산업군", "리더", "RS 비교 점수", "갭 · 유사도"],
      avoid: ["RS 비교 점수는 저장 RS 점수와 다른 값입니다.", "산업군 밖 종목끼리의 절대 수익 비교가 아닙니다."],
    },
    {
      idSuffix: "first",
      label: "먼저 볼 것",
      headline: "점수는 RS 갭과 유사도 두 항목만으로 계산되는지 먼저 확인합니다.",
      setting: "기본 가중치는 RS 갭 70%, 리더 차트 유사도 30%이며 합계 100% 안에서 조정할 수 있습니다.",
      chartExample: "현재 화면용 RS 비교 점수에는 trendScore 같은 별도 추세 점수가 계산에 들어가지 않습니다.",
      startValues: ["RS 갭 70%", "리더 차트 유사도 30%", "점수 범위 0~100", "소수점 첫째 자리 반올림"],
      combine: ["RS 갭", "차트 유사도", "가중치", "0~100 비교 점수"],
      avoid: ["유사도가 낮으면 같은 산업군이어도 움직임이 다를 수 있습니다.", "RS 비교 점수가 높아도 매수 확정 근거가 아닙니다."],
    },
    {
      idSuffix: "action",
      label: "바로 할 일",
      headline: "리더, 약세 후발, 후발 강세, 추종 가능, 관찰 상태를 표의 우선순위로 읽습니다.",
      setting: "명시 리더가 있으면 우선하고, 없으면 저장 RS 점수가 높은 종목을 리더로 정합니다.",
      chartExample: "산업군 요약은 리더 강도, 추종 후보 RS, 그룹 구성원 수 순으로 정리합니다.",
      startValues: ["리더: 기준 종목", "약세 후발: 유사도 낮음", "후발 강세: RS·유사도 기준 충족", "추종 가능·관찰: 다음 비교 대상"],
      combine: ["리더", "후발 상태", "구성원 수", "산업군 상세"],
      avoid: ["표시 상태는 매수 우선순위나 수익 예측이 아닙니다.", "후발 후보는 뒤처진 종목일 수도 있습니다."],
    },
    {
      idSuffix: "next",
      label: "다음 화면",
      headline: "RS 비교 뒤에는 산업군 흐름과 현재 차트·거래량을 별도로 확인합니다.",
      setting: "산업군에서 묶음의 흐름을 보고, 종목검색과 상세에서 현재 가격 위치를 다시 확인합니다.",
      chartExample: "리더·유사도·저장 RS의 품질과 스냅샷 시점에 따라 비교 결과는 달라질 수 있습니다.",
      startValues: ["산업군: 묶음의 흐름", "종목검색: 현재 후보", "상세 차트: 가격 위치", "거래량: 별도 확인 항목"],
      combine: ["산업군", "종목검색", "상세 차트", "거래량"],
      avoid: ["RS만으로 수익을 기대하지 않습니다.", "RS 화면에는 주문이나 추천 확정 기능이 없습니다."],
    },
  ],
  loan: [
    {
      idSuffix: "when",
      label: "표 의미",
      headline: "대차계약 잔량이 최근 5거래일 동안 얼마나 변했는지 비교합니다.",
      setting: "대차잔고 상위 200종목 중 5일 증가율이 큰 20종목을 정렬한 표입니다.",
      chartExample: "잔고 증가와 주가 5일 변화를 나란히 두되 같은 방향으로 움직인다고 가정하지 않습니다.",
      startValues: ["대차잔고(주): 기준일 현재 잔량", "5일 변화: 최신 잔고와 5거래일 전 비교", "당일 상환(주): 기준일 상환 수량"],
      combine: ["대차잔고", "5일 변화", "당일 상환", "주가 5일"],
      avoid: ["대차잔고는 공매도 대기수량과 같은 값이 아닙니다.", "잔고 증가는 가격 하락 신호가 아닙니다."],
    },
    {
      idSuffix: "first",
      label: "먼저 볼 것",
      headline: "기준일과 대차잔고 후보 범위를 먼저 확인합니다.",
      setting: "대차잔고 상위 200종목을 후보로 조회한 결과인지 확인합니다.",
      chartExample: "전체 수집 종목 순위가 아니라 대차잔고 상위 200종목 안의 비교입니다.",
      startValues: ["기준일", "대차잔고 상위 200종목 후보", "5일 변화 상위 20종목"],
      combine: ["Kiwoom REST", "ka90012", "ka20068"],
      avoid: ["공매도 수집 종목 수를 대차잔고 후보 범위로 읽지 않습니다.", "미집계 값은 0으로 읽지 않습니다."],
    },
    {
      idSuffix: "action",
      label: "열 읽는 법",
      headline: "5일 변화로 순위를 보고 잔고·상환·가격을 같은 행에서 비교합니다.",
      setting: "5일 변화가 큰 종목을 먼저 본 뒤 대차잔고 규모와 당일 상환 수량을 확인합니다.",
      chartExample: "증가율이 커도 절대 잔고가 작을 수 있으므로 잔고 수량을 함께 봅니다.",
      startValues: ["5일 변화: 표 정렬 기준", "대차잔고(주): 현재 규모", "당일 상환(주): 기준일 상환", "주가 5일: 가격 비교"],
      combine: ["증가율", "잔고 규모", "상환 수량", "가격 변화"],
      avoid: ["증가율 하나만으로 종목을 판단하지 않습니다.", "당일 상환을 공매도 청산량으로 읽지 않습니다."],
    },
    {
      idSuffix: "next",
      label: "다음 화면",
      headline: "공매도 거래 탭에서 실제 체결 흐름을 따로 확인합니다.",
      setting: "공매도 거래비중을 확인한 뒤 종목검색과 종목상세에서 가격 위치를 비교합니다.",
      chartExample: "대차잔고가 늘어도 공매도 거래비중이 높지 않을 수 있습니다.",
      startValues: ["공매도 거래: 체결량·비중", "종목검색: 현재 지표", "종목상세: 가격 위치"],
      combine: ["공매도 거래", "종목검색", "종목상세"],
      avoid: ["대차잔고만으로 공매도 실행을 추정하지 않습니다.", "이 화면에는 주문 기능이 없습니다."],
    },
  ],
  "short-sale": [
    {
      idSuffix: "when",
      label: "표 의미",
      headline: "기준일에 실제 체결된 공매도량과 전체 거래 중 비중을 비교합니다.",
      setting: "기준일 공매도 거래비중이 큰 순서로 정렬한 상위 20종목 표입니다.",
      chartExample: "거래비중과 주가 5일 변화는 함께 표시되지만 가격 방향을 예측하는 조합은 아닙니다.",
      startValues: ["공매도량(주): 기준일 체결량", "거래비중: 전체 거래 중 공매도 비중", "전체 거래량 / 직전 5일: 시장 전체 거래량 배수", "주가 5일: 가격 비교"],
      combine: ["공매도량", "거래비중", "전체 거래량 배수", "주가 5일"],
      avoid: ["공매도 거래량은 순보유잔고가 아닙니다.", "거래비중 상승이 주가 하락을 보장하지 않습니다."],
    },
    {
      idSuffix: "first",
      label: "먼저 볼 것",
      headline: "기준일과 공매도 수집 범위를 먼저 확인합니다.",
      setting: "표 위의 기준일, 수집 시각, 수집 종목 수와 제외 종목 수를 확인합니다.",
      chartExample: "부분 수집이나 다른 기준일 자료는 같은 순위표로 비교하지 않습니다. 커버리지가 90% 미만이면 공개하지 않습니다.",
      startValues: ["기준일", "수집 시각", "공매도 수집 종목 수", "제외 종목 수"],
      combine: ["Kiwoom REST", "ka10014"],
      avoid: ["서로 다른 기준일의 거래비중을 같은 날 수치로 읽지 않습니다.", "미집계 값은 추정하지 않습니다."],
    },
    {
      idSuffix: "action",
      label: "열 읽는 법",
      headline: "거래비중으로 순위를 보고 체결량·전체 거래량·가격을 같은 행에서 비교합니다.",
      setting: "거래비중을 먼저 본 뒤 공매도량과 전체 거래량/직전 5일 값을 확인합니다.",
      chartExample: "전체 거래량 배수가 높으면 시장 관심도도 함께 커진 날인지 구분합니다.",
      startValues: ["거래비중: 표 정렬 기준", "공매도량(주): 당일 체결 규모", "전체 거래량 / 직전 5일: 시장 전체 거래량 배수", "주가 5일: 가격 비교"],
      combine: ["거래비중", "공매도량", "전체 거래량", "가격 변화"],
      avoid: ["전체 거래량 배수를 공매도량 배수로 읽지 않습니다.", "높은 비중 하나만으로 매매를 판단하지 않습니다."],
    },
    {
      idSuffix: "next",
      label: "다음 화면",
      headline: "대차잔고 탭과 종목검색에서 계약 잔량과 가격 위치를 따로 확인합니다.",
      setting: "대차잔고 5일 변화, 종목검색의 거래량·RS, 종목상세 차트를 이어서 비교합니다.",
      chartExample: "공매도 거래비중이 높아도 대차잔고와 가격 흐름은 다르게 움직일 수 있습니다.",
      startValues: ["대차잔고: 계약 잔량", "종목검색: 거래량·RS", "종목상세: 가격 위치"],
      combine: ["대차잔고", "종목검색", "종목상세"],
      avoid: ["공매도 거래와 대차잔고를 같은 값으로 합치지 않습니다.", "이 화면에는 주문 기능이 없습니다."],
    },
  ],
};

function screenGuideItem(guide: MethodologyScreenGuide, index: number, detail: ScreenGuideStepDetail): FilterManualItem {
  return {
    id: `${guide.id}-${detail.idSuffix}`,
    group: guide.label,
    label: detail.label,
    badge: `${guide.label} ${index}/4`,
    headline: detail.headline,
    setting: detail.setting,
    chartExample: detail.chartExample,
    startValues: detail.startValues,
    combine: detail.combine,
    avoid: detail.avoid,
    chartVariant: "score",
  };
}

function buildScreenGuideGroups(guideId: MethodologyScreenGuideView): FilterManualGroup[] {
  const guide = methodologyScreenGuides[guideId];
  return [
    {
      id: `${guideId}-guide`,
      title: `${guide.label} 안내`,
      subtitle: guide.summary,
      items: screenGuideStepDetails[guideId].map((detail, index) => screenGuideItem(guide, index + 1, detail)),
    },
  ];
}

const methodologyGuideGroupsByView: Record<Exclude<MethodologyView, "industry">, FilterManualGroup[]> = {
  scanner: filterGuideGroups,
  simulation: buildScreenGuideGroups("simulation"),
  rs: buildScreenGuideGroups("rs"),
  loan: buildScreenGuideGroups("loan"),
  "short-sale": buildScreenGuideGroups("short-sale"),
};

function methodologyViewFromUrl(value: string | null): MethodologyView {
  if (value === "anomaly" || value === "loan") return "short-sale";
  if (value === "industry" || value === "simulation" || value === "rs" || value === "short-sale") return value;
  return "scanner";
}

function methodologyViewTitle(view: MethodologyView) {
  if (view === "scanner") return "이용안내";
  if (view === "industry") return "산업군 분석";
  return methodologyScreenGuides[view].label;
}

function initialItemId(view: MethodologyView) {
  if (view === "industry") return "industry-uptrend";
  if (view !== "scanner") return methodologyGuideGroupsByView[view][0]?.items[0]?.id ?? "resistance";
  return "resistance";
}

function filterItemIdFromUrl(value: string | null, view: MethodologyView) {
  const availableItems = view === "industry" ? industryTabManualItems : (methodologyGuideGroupsByView[view] ?? filterGuideGroups).flatMap((group) => group.items);
  if (value && availableItems.some((item) => item.id === value)) return value;
  return initialItemId(view);
}


function MiniChart({ variant, label }: { variant: ChartVariant; label: string }) {
  const commonLine = "M10 86 L28 76 L45 68 L62 73 L80 58 L98 48 L116 40 L134 30 L150 34";
  const paths: Record<ChartVariant, string> = {
    resistance: "M10 76 L28 72 L45 68 L62 65 L80 61 L98 59 L116 57 L134 56 L150 55",
    turn: "M10 70 L28 76 L45 82 L62 79 L80 70 L98 60 L116 53 L134 48 L150 44",
    pullback: "M10 76 L28 62 L45 48 L62 38 L80 48 L98 56 L116 54 L134 47 L150 38",
    channel: commonLine,
    box: "M10 70 L28 58 L45 74 L62 56 L80 72 L98 57 L116 73 L134 58 L150 69",
    gap: "M10 78 L28 74 L45 70 L62 66 L80 50 L98 36 L116 24 L134 20 L150 18",
    volume: "M10 72 L28 70 L45 68 L62 64 L80 60 L98 58 L116 52 L134 44 L150 38",
    volatility: "M10 68 L26 82 L42 48 L58 76 L74 34 L90 78 L106 30 L122 72 L138 26 L150 66",
    score: "M10 78 L28 72 L45 68 L62 58 L80 54 L98 44 L116 40 L134 34 L150 30",
    industry: "M10 78 L28 72 L45 68 L62 58 L80 54 L98 44 L116 40 L134 34 L150 30",
  };

  return (
    <svg className="filter-mini-chart" viewBox="0 0 160 100" role="img" aria-label={`${label} 예시 그림`}>
      <rect x="0" y="0" width="160" height="100" rx="8" />
      {variant === "resistance" || variant === "box" ? <line className="chart-resistance" x1="8" y1="55" x2="152" y2="55" /> : null}
      {variant === "box" ? <line className="chart-support" x1="8" y1="76" x2="152" y2="76" /> : null}
      {variant === "channel" ? (
        <>
          <line className="chart-support" x1="8" y1="76" x2="152" y2="28" />
          <line className="chart-resistance" x1="8" y1="58" x2="152" y2="10" />
        </>
      ) : null}
      {variant === "gap" || variant === "pullback" || variant === "turn" ? <path className="chart-average" d="M8 70 C44 66 76 61 152 52" /> : null}
      {variant === "volume" ? (
        <g className="chart-volume-bars">
          <rect x="16" y="77" width="8" height="12" />
          <rect x="38" y="73" width="8" height="16" />
          <rect x="60" y="75" width="8" height="14" />
          <rect x="82" y="66" width="8" height="23" />
          <rect x="104" y="56" width="8" height="33" />
          <rect x="126" y="45" width="8" height="44" />
        </g>
      ) : null}
      <path className="chart-price-line" d={paths[variant]} />
    </svg>
  );
}

const guideMetricValues: Record<string, { value: number; display: string }> = {
  "numeric-total": { value: 72, display: "72" },
  "numeric-rs": { value: 64, display: "64" },
  "numeric-quality": { value: 78, display: "78" },
  "chart-score": { value: 68, display: "68" },
  "numeric-similarity": { value: 86, display: "86%" },
};

const guideRankingValues: Record<string, number[]> = {
  "score-total": [82.4, 74.1, 63.8],
  "score-chart": [76.8, 69.5, 58.7],
  "score-rs": [71.3, 66.8, 54.2],
  "score-quality": [78.6, 72.9, 61.4],
};

const guideWeightValues: Record<string, [number, number, number]> = {
  score: [50, 35, 15],
  "score-rs-focus": [65, 25, 10],
  "score-chart-focus": [35, 50, 15],
  "score-stability": [40, 30, 30],
};

const screenGuideGroups = new Set(["시뮬레이션", "RS", "대차잔고", "공매도 거래"]);

function splitGuideValue(value: string) {
  const separatorIndex = value.indexOf(":");
  if (separatorIndex < 0) return { label: value, detail: "" };
  return {
    label: value.slice(0, separatorIndex).trim(),
    detail: value.slice(separatorIndex + 1).trim(),
  };
}

function GuideMetricVisual({ item }: { item: FilterManualItem }) {
  const metric = guideMetricValues[item.id] ?? { value: 68, display: "68" };
  const markerX = 32 + metric.value * 2.56;

  return (
    <figure className="filter-native-visual">
      <svg className="guide-metric-visual" viewBox="0 0 320 138" role="img" aria-labelledby={"guide-metric-" + item.id}>
        <title id={"guide-metric-" + item.id}>{item.label + " 기준 범위 도식"}</title>
        <desc>{item.chartExample}</desc>
        <rect className="guide-metric-band" x="160" y="58" width="128" height="32" rx="6" />
        <line className="guide-metric-axis" x1="32" y1="74" x2="288" y2="74" />
        {[32, 96, 160, 224, 288].map((x, index) => (
          <g key={x}>
            <line className="guide-metric-tick" x1={x} y1="68" x2={x} y2="80" />
            <text className="guide-metric-tick-label" x={x} y="106" textAnchor="middle">{index * 25}</text>
          </g>
        ))}
        <line className="guide-metric-marker" x1={markerX} y1="34" x2={markerX} y2="92" />
        <circle className="guide-metric-marker-dot" cx={markerX} cy="34" r="7" />
        <text className="guide-metric-marker-label" x={markerX} y="20" textAnchor="middle">{metric.display}</text>
        <text className="guide-metric-caption" x="160" y="130" textAnchor="middle">기준 이상 후보 영역</text>
      </svg>
      <figcaption className="sr-only">{item.chartExample}</figcaption>
    </figure>
  );
}

function GuideComparisonVisual({ item }: { item: FilterManualItem }) {
  const selectsRight = item.label.startsWith(">");
  const includesBoundary = item.label.includes("=");
  const bandX = selectsRight ? 160 : 32;

  return (
    <figure className="filter-native-visual">
      <svg className="guide-comparison-visual" viewBox="0 0 320 146" role="img" aria-labelledby={"guide-comparison-" + item.id}>
        <title id={"guide-comparison-" + item.id}>{item.label + " 비교 범위 도식"}</title>
        <desc>{item.chartExample}</desc>
        <rect className="guide-comparison-band" x={bandX} y="58" width="128" height="34" rx="6" />
        <line className="guide-comparison-axis" x1="32" y1="75" x2="288" y2="75" />
        <line className="guide-comparison-threshold" x1="160" y1="38" x2="160" y2="106" />
        {[{ x: 72, value: 48 }, { x: 160, value: 60 }, { x: 248, value: 72 }].map((point) => {
          const active = selectsRight ? point.value > 60 || (includesBoundary && point.value === 60) : point.value < 60 || (includesBoundary && point.value === 60);
          return (
            <g key={point.value} className={active ? "is-active" : "is-muted"}>
              <circle cx={point.x} cy="75" r="9" />
              <text x={point.x} y="122" textAnchor="middle">{point.value}</text>
            </g>
          );
        })}
        <text className="guide-comparison-operator" x="160" y="24" textAnchor="middle">{item.label + " 60"}</text>
        <text className="guide-comparison-caption" x="160" y="142" textAnchor="middle">색칠된 값만 남김</text>
      </svg>
      <figcaption className="sr-only">{item.chartExample}</figcaption>
    </figure>
  );
}

function GuideRankingVisual({ item }: { item: FilterManualItem }) {
  const values = guideRankingValues[item.id] ?? [81.7, 73.2, 62.6];

  return (
    <figure className="filter-native-visual">
      <div className="guide-ranking-visual" role="img" aria-label={item.label + " 기준 내림차순 정렬 예시"}>
        <div className="guide-ranking-head" aria-hidden="true">
          <span>후보</span>
          <strong>{item.label + " ↓"}</strong>
        </div>
        <div className="guide-ranking-rows" aria-hidden="true">
          {values.map((value, index) => (
            <div key={value}>
              <span>{index + 1}</span>
              <strong>{"후보 " + String.fromCharCode(65 + index)}</strong>
              <i className={"is-rank-" + (index + 1)} />
              <b>{value.toFixed(1)}</b>
            </div>
          ))}
        </div>
      </div>
      <figcaption className="sr-only">{item.chartExample}</figcaption>
    </figure>
  );
}

function GuideWeightVisual({ item }: { item: FilterManualItem }) {
  const weights = guideWeightValues[item.id] ?? guideWeightValues.score;
  const [rsWeight, chartWeight, qualityWeight] = weights;
  const rsWidth = rsWeight * 2.6;
  const chartWidth = chartWeight * 2.6;
  const qualityWidth = qualityWeight * 2.6;

  return (
    <figure className="filter-native-visual">
      <svg className="guide-weight-visual" viewBox="0 0 320 150" role="img" aria-labelledby={"guide-weight-" + item.id}>
        <title id={"guide-weight-" + item.id}>{item.label + " 점수 비중 도식"}</title>
        <desc>{item.chartExample}</desc>
        <rect className="is-rs" x="30" y="48" width={rsWidth} height="38" rx="5" />
        <rect className="is-chart" x={30 + rsWidth} y="48" width={chartWidth} height="38" />
        <rect className="is-quality" x={30 + rsWidth + chartWidth} y="48" width={qualityWidth} height="38" rx="5" />
        <text x={30 + rsWidth / 2} y="72" textAnchor="middle">{rsWeight}</text>
        <text x={30 + rsWidth + chartWidth / 2} y="72" textAnchor="middle">{chartWeight}</text>
        <text x={30 + rsWidth + chartWidth + qualityWidth / 2} y="72" textAnchor="middle">{qualityWeight}</text>
        <g className="guide-weight-legend">
          <text x="48" y="118">RS</text>
          <text x="132" y="118">차트</text>
          <text x="222" y="118">품질</text>
        </g>
        <text className="guide-weight-caption" x="160" y="143" textAnchor="middle">합계 100</text>
      </svg>
      <figcaption className="sr-only">{item.chartExample}</figcaption>
    </figure>
  );
}

function GuideProcessVisual({ item }: { item: FilterManualItem }) {
  const steps = (item.startValues.length ? item.startValues : item.combine).slice(0, 3);

  return (
    <figure className="filter-native-visual">
      <div className="guide-process-visual" role="img" aria-label={item.label + " 확인 순서"}>
        <div className="guide-process-track" aria-hidden="true" />
        <div className="guide-process-steps" aria-hidden="true">
          {steps.map((value, index) => {
            const step = splitGuideValue(value);
            return (
              <div key={value}>
                <span>{index + 1}</span>
                <strong>{step.label}</strong>
                <small>{step.detail || item.combine[index] || "확인"}</small>
              </div>
            );
          })}
        </div>
      </div>
      <figcaption className="sr-only">{item.chartExample}</figcaption>
    </figure>
  );
}

function GuideLedgerVisual({ item }: { item: FilterManualItem }) {
  const rows = item.combine.slice(0, 4);

  return (
    <figure className="filter-native-visual">
      <div className="guide-ledger-visual" role="img" aria-label={item.label + " 항목 비교 도식"}>
        <div aria-hidden="true">
          {rows.map((row, index) => (
            <div key={row}>
              <span>{String(index + 1).padStart(2, "0")}</span>
              <strong>{row}</strong>
              <i />
              <b>{index === 0 ? "우선" : "함께"}</b>
            </div>
          ))}
        </div>
      </div>
      <figcaption className="sr-only">{item.chartExample}</figcaption>
    </figure>
  );
}

type GuideCallout = {
  title: string;
  description: string;
};

function GuideCalloutList({ item, callouts }: { item: FilterManualItem; callouts: GuideCallout[] }) {
  const activeIndex = Math.max(0, ["when", "first", "action", "next"].findIndex((suffix) => item.id.endsWith(`-${suffix}`)));

  return (
    <ol className="guide-workspace-callouts" aria-label={`${item.group} 가상 화면 읽는 순서`}>
      {callouts.map((callout, index) => (
        <li key={callout.title} className={index === activeIndex ? "is-active" : undefined}>
          <b aria-hidden="true">{index + 1}</b>
          <span>
            <strong>{callout.title}</strong>
            <small>{callout.description}</small>
          </span>
        </li>
      ))}
    </ol>
  );
}

function RsGuideWorkspace({ item }: { item: FilterManualItem }) {
  return (
    <figure className="guide-workspace-figure">
      <div className="guide-workspace is-rs" aria-label="RS 가상 화면">
        <div className="guide-workspace-canvas">
          <div className="guide-workspace-toolbar"><span>가상 비교 화면</span><strong>RS 비교 점수 · 업종별</strong></div>
          <div className="guide-rs-weight-row"><span>점수 산식</span><strong>리더와의 RS 갭 70% · 차트 유사도 30%</strong></div>
          <div className="guide-workspace-table guide-rs-summary" role="table" aria-label="가상 산업군 요약">
            <div className="guide-workspace-table-head" role="row"><span>산업군</span><span>리더</span><span>RS 비교 점수</span><span>갭</span><span>유사도</span></div>
            <div className="is-selected" role="row"><strong>반도체 장비</strong><span>리더 A</span><b>82.4</b><span>-1.8</span><span>0.76</span></div>
            <div role="row"><strong>전력기기</strong><span>리더 B</span><b>71.2</b><span>-3.1</span><span>0.65</span></div>
          </div>
          <div className="guide-rs-detail-title"><strong>반도체 장비</strong><span>선택한 산업군 상세</span></div>
          <div className="guide-workspace-table guide-rs-detail" role="table" aria-label="가상 산업군 RS 상세">
            <div className="guide-workspace-table-head" role="row"><span>순위</span><span>종목</span><span>RS 비교 점수</span><span>상태</span></div>
            <div role="row"><span>1</span><strong>리더 A</strong><b>100.0</b><span>리더</span></div>
            <div role="row"><span>2</span><strong>후발 C</strong><b>82.4</b><span>후발 강세</span></div>
            <div role="row"><span>3</span><strong>추종 D</strong><b>61.8</b><span>추종 가능</span></div>
          </div>
        </div>
        <GuideCalloutList
          item={item}
          callouts={[
            { title: "산업군 요약", description: "각 산업군 행에 리더 기준 RS 비교 점수와 구성 지표가 나타납니다." },
            { title: "점수 산식", description: "현재 비교 점수는 RS 갭과 리더 차트 유사도만 반영합니다." },
            { title: "산업군 상세", description: "산업군을 고르면 아래에서 종목별 점수와 상태를 이어 봅니다." },
            { title: "우선순위 · 한계", description: "리더·후발 상태는 표시 규칙이며 매수 신호나 수익 예측이 아닙니다." },
          ]}
        />
      </div>
      <figcaption>설명용 가상 화면입니다. RS 비교 점수는 저장 RS 점수와 다른 화면용 비교 값입니다.</figcaption>
    </figure>
  );
}

function ShortSaleGuideWorkspace({ item }: { item: FilterManualItem }) {
  return (
    <figure className="guide-workspace-figure">
      <div className="guide-workspace is-short-sale" aria-label="공매도 거래 가상 화면">
        <div className="guide-workspace-canvas">
          <div className="guide-workspace-toolbar"><span>가상 기준일 표</span><strong>기준일 · 수집 시각 · 제외 수 확인</strong></div>
          <div className="guide-short-sale-meta"><span>기준일 <b>가상 예시</b></span><span>수집 종목 <b>120</b></span><span>제외 <b>3</b></span><span>정렬 <b>거래비중 ↓</b></span></div>
          <div className="guide-workspace-table guide-short-sale-table" role="table" aria-label="가상 공매도 거래 표">
            <div className="guide-workspace-table-head" role="row"><span>종목</span><span>공매도 거래비중</span><span>공매도량</span><span>전체 거래량 / 직전 5일</span><span>주가 5일</span></div>
            <div role="row"><strong>가상 A</strong><b>8.4%</b><span>42,000주</span><span>2.1배</span><span className="is-negative">-2.8%</span></div>
            <div role="row"><strong>가상 B</strong><b>6.7%</b><span>31,000주</span><span>1.4배</span><span>+0.9%</span></div>
            <div role="row"><strong>가상 C</strong><b>5.2%</b><span>18,000주</span><span>0.8배</span><span>+1.7%</span></div>
          </div>
        </div>
        <GuideCalloutList
          item={item}
          callouts={[
            { title: "기준일 · 수집 범위", description: "같은 기준일과 수집 범위인지 먼저 확인합니다." },
            { title: "거래비중 순위", description: "표는 기준일 공매도 거래비중이 큰 순서로 정렬됩니다." },
            { title: "같은 행 비교", description: "공매도량·전체 거래량 배수·주가 5일을 한 행에서 봅니다." },
            { title: "해석 제한", description: "공매도 거래량은 순보유잔고가 아니며 가격 방향을 보장하지 않습니다." },
          ]}
        />
      </div>
      <figcaption>설명용 가상 화면입니다. 숫자는 실제 시황, 추천 또는 공매도 잔고를 뜻하지 않습니다.</figcaption>
    </figure>
  );
}

type MethodologyFlowStep = {
  id: number;
  label: string;
  title: string;
  description: string;
  note: string;
};

function MethodologyFlowStepNav({
  steps,
  activeStep,
  onSelect,
  ariaLabel,
}: {
  steps: readonly MethodologyFlowStep[];
  activeStep: number;
  onSelect: (step: number) => void;
  ariaLabel: string;
}) {
  return (
    <nav className="methodology-flow-step-nav" aria-label={ariaLabel} role="tablist">
      {steps.map((step) => (
        <button
          key={step.id}
          id={`methodology-flow-step-${step.id}`}
          type="button"
          role="tab"
          aria-selected={activeStep === step.id}
          aria-controls="methodology-flow-explanation"
          className={activeStep === step.id ? "is-active" : ""}
          onClick={() => onSelect(step.id)}
        >
          <b>{step.id}</b>
          <span>{step.label}</span>
        </button>
      ))}
    </nav>
  );
}

function MethodologyFlowExplanation({ step }: { step: MethodologyFlowStep }) {
  return (
    <aside
      id="methodology-flow-explanation"
      className="methodology-flow-explanation"
      role="tabpanel"
      aria-live="polite"
      aria-labelledby={`methodology-flow-step-${step.id}`}
    >
      <span>선택한 설명 · 0{step.id}</span>
      <h3>{step.title}</h3>
      <p>{step.description}</p>
      <strong>{step.note}</strong>
    </aside>
  );
}

const rsGuideSteps: readonly MethodologyFlowStep[] = [
  {
    id: 1,
    label: "검색·업종",
    title: "검색과 업종 선택",
    description: "실제 RS 화면은 업종 또는 종목명을 검색하고, 업종별 상위 RS 종목을 먼저 좁혀 봅니다.",
    note: "가상 조건: 업종 또는 종목명 검색 · 업종 6개",
  },
  {
    id: 2,
    label: "RS 산식",
    title: "RS 산식 설정",
    description: "리더와의 RS 갭과 차트 유사도 두 항목의 비중을 조정해 화면용 비교 점수를 다시 계산합니다.",
    note: "기본값: 갭 70% · 유사도 30% · 저장 RS 점수와 별도 값",
  },
  {
    id: 3,
    label: "상단 요약",
    title: "업종별 상단 요약",
    description: "업종별 대표 종목, RS 점수, 리더와의 갭, 유사도, 구성 종목 수를 한 행에서 비교합니다.",
    note: "요약 행을 고르면 아래 상세 표가 같은 업종으로 바뀝니다.",
  },
  {
    id: 4,
    label: "하단 상세",
    title: "선택 업종 상세",
    description: "선택한 업종 안에서 순위·종목·RS 점수·갭·유사도를 이어서 확인합니다.",
    note: "표시 상태는 상대 비교용이며 매수 신호나 수익 예측이 아닙니다.",
  },
];

function RsGuidePanel() {
  const [activeStep, setActiveStep] = useState(1);
  const selectedStep = rsGuideSteps[activeStep - 1];
  const sectionRefs = useRef<Record<number, HTMLElement | null>>({});

  const selectStep = (step: number) => {
    setActiveStep(step);
    requestAnimationFrame(() => {
      sectionRefs.current[step]?.scrollIntoView({ behavior: "smooth", block: "nearest" });
    });
  };

  return (
    <section className="methodology-flow-workspace" aria-label="RS 가상 화면 안내">
      <MethodologyFlowStepNav
        steps={rsGuideSteps}
        activeStep={activeStep}
        onSelect={selectStep}
        ariaLabel="RS 화면 읽는 순서"
      />

      <div className="methodology-flow-layout">
        <div className="methodology-flow-mock" aria-label="설명용 RS 화면">
          <div className="methodology-flow-mock-head">
            <span>RS 업종 리더보드</span>
            <strong>리더 대비 갭 · 유사도</strong>
          </div>

          <section ref={(element) => { sectionRefs.current[1] = element; }} className={`methodology-flow-section is-rs-search ${activeStep === 1 ? "is-active" : ""}`}>
            <div className="methodology-flow-search-row">
              <div className="methodology-flow-input"><small>검색</small><strong>업종 또는 종목명 검색</strong></div>
              <div className="methodology-flow-value"><small>현재 조건</small><strong>갭 70 / 유사도 30</strong></div>
              <span>업종 6개</span>
            </div>
          </section>

          <section ref={(element) => { sectionRefs.current[2] = element; }} className={`methodology-flow-section is-rs-settings ${activeStep === 2 ? "is-active" : ""}`}>
            <details className="methodology-flow-settings-details">
              <summary><strong>RS 산식 설정</strong><span>갭 70 / 유사도 30</span></summary>
              <div className="methodology-flow-slider-list">
                <div><span>갭</span><i><b className="is-70" /></i><strong>70%</strong></div>
                <div><span>유사도</span><i><b className="is-30" /></i><strong>30%</strong></div>
              </div>
              <p className="methodology-flow-muted">RS 점수는 갭과 유사도만 반영합니다.</p>
            </details>
          </section>

          <section ref={(element) => { sectionRefs.current[3] = element; }} className={`methodology-flow-section is-rs-summary ${activeStep === 3 ? "is-active" : ""}`}>
            <div className="methodology-flow-section-head"><strong>상단 요약</strong><span>업종별 상위 RS 종목</span></div>
            <div className="methodology-flow-table is-rs-summary" role="table" aria-label="설명용 RS 업종 요약">
              <div role="row" className="is-head"><span role="columnheader">업종</span><span role="columnheader">종목</span><span role="columnheader">RS 점수</span><span role="columnheader">갭</span><span role="columnheader">유사도</span><span role="columnheader">종목 수</span></div>
              <div role="row" className="is-selected"><strong role="cell">반도체 장비</strong><span role="cell">가상 A · 005930</span><b role="cell">82.4</b><span role="cell">-1.8p</span><span role="cell">76%</span><span role="cell">18</span></div>
              <div role="row"><strong role="cell">전력기기</strong><span role="cell">가상 B · 000660</span><b role="cell">71.2</b><span role="cell">-3.1p</span><span role="cell">65%</span><span role="cell">12</span></div>
              <div role="row"><strong role="cell">자동차 부품</strong><span role="cell">가상 C · 012330</span><b role="cell">68.9</b><span role="cell">-4.0p</span><span role="cell">61%</span><span role="cell">9</span></div>
            </div>
          </section>

          <section ref={(element) => { sectionRefs.current[4] = element; }} className={`methodology-flow-section is-rs-detail ${activeStep === 4 ? "is-active" : ""}`}>
            <div className="methodology-flow-section-head"><strong>하단 상세</strong><span>반도체 장비</span></div>
            <div className="methodology-flow-table is-rs-detail" role="table" aria-label="설명용 RS 업종 상세">
              <div role="row" className="is-head"><span role="columnheader">순위</span><span role="columnheader">종목</span><span role="columnheader">RS 점수</span><span role="columnheader">갭</span><span role="columnheader">유사도</span></div>
              <div role="row"><span role="cell">01</span><strong role="cell">가상 A · 005930</strong><b role="cell">100.0</b><span role="cell">0.0p</span><span role="cell">100%</span></div>
              <div role="row"><span role="cell">02</span><strong role="cell">가상 C · 012330</strong><b role="cell">82.4</b><span role="cell">-1.8p</span><span role="cell">76%</span></div>
              <div role="row"><span role="cell">03</span><strong role="cell">가상 D · 036570</strong><b role="cell">61.8</b><span role="cell">-5.4p</span><span role="cell">58%</span></div>
              <div role="row"><span role="cell">04</span><strong role="cell">가상 E · 035420</strong><b role="cell">58.2</b><span role="cell">-7.2p</span><span role="cell">52%</span></div>
            </div>
          </section>
        </div>

        <MethodologyFlowExplanation step={selectedStep} />
      </div>

      <p className="methodology-flow-caption">설명용 가상 화면입니다. RS 비교 점수는 저장 RS 점수와 다른 화면용 비교 값입니다.</p>
    </section>
  );
}

const shortSaleGuideSteps: readonly MethodologyFlowStep[] = [
  {
    id: 1,
    label: "기준일·범위",
    title: "기준일과 수집 범위",
    description: "공매도 화면은 두 표가 같은 기준일과 수집 범위에서 만들어졌는지 먼저 확인합니다.",
    note: "가상 기준일: 2026.07.15 · 공통 종목군 전체 · 수집 제외 별도",
  },
  {
    id: 2,
    label: "대차잔고",
    title: "대차잔고 표",
    description: "대차잔고 상위 200종목 중 5일 변화가 큰 종목을 잔고·상환·주가와 한 행에서 봅니다.",
    note: "대차잔고는 공매도 체결량이나 순보유잔고와 같은 값이 아닙니다.",
  },
  {
    id: 3,
    label: "공매도 거래",
    title: "공매도 거래 표",
    description: "당일 공매도량과 거래비중을 전체 거래량 배수·주가 5일 변화와 함께 확인합니다.",
    note: "거래비중 상승이 가격 하락이나 방향을 보장하지 않습니다.",
  },
  {
    id: 4,
    label: "같은 종목 비교",
    title: "두 지표를 함께 읽기",
    description: "대차잔고 변화와 공매도 거래비중은 서로 다른 자료이므로 같은 종목의 가격 흐름과 따로 비교합니다.",
    note: "설명용 비교: 대차잔고 5일 +36.9% · 공매도 비중 47.7% · 주가 5일 -2.8%",
  },
];

function ShortSaleGuidePanel() {
  const [activeStep, setActiveStep] = useState(1);
  const selectedStep = shortSaleGuideSteps[activeStep - 1];
  const sectionRefs = useRef<Record<number, HTMLElement | null>>({});

  const selectStep = (step: number) => {
    setActiveStep(step);
    requestAnimationFrame(() => {
      sectionRefs.current[step]?.scrollIntoView({ behavior: "smooth", block: "nearest" });
    });
  };

  return (
    <section className="methodology-flow-workspace methodology-flow-workspace--short-sale" aria-label="공매도 가상 화면 안내">
      <MethodologyFlowStepNav
        steps={shortSaleGuideSteps}
        activeStep={activeStep}
        onSelect={selectStep}
        ariaLabel="공매도 화면 읽는 순서"
      />

      <div className="methodology-flow-layout">
        <div className="methodology-flow-mock" aria-label="설명용 공매도 화면">
          <div className="methodology-flow-mock-head">
            <span>공매도 데이터</span>
            <strong>기준일 · 수집 시각</strong>
          </div>

          <section ref={(element) => { sectionRefs.current[1] = element; }} className={`methodology-flow-section is-short-meta ${activeStep === 1 ? "is-active" : ""}`}>
            <div className="methodology-flow-meta-grid">
              <div><small>기준일</small><strong>2026.07.15</strong></div>
              <div><small>수집 시각</small><strong>07/16 00:53</strong></div>
              <div><small>공매도 수집</small><strong>공통 종목군 전체 · 제외 별도</strong></div>
            </div>
          </section>

          <section ref={(element) => { sectionRefs.current[2] = element; }} className={`methodology-flow-section is-short-loan ${activeStep === 2 ? "is-active" : ""}`}>
            <div className="methodology-flow-section-head"><strong>대차잔고</strong><span>상위 200종목 중 5일 증가율 순 · 20종목</span></div>
            <div className="methodology-flow-table is-short-loan" role="table" aria-label="설명용 대차잔고 표">
              <div role="row" className="is-head"><span>순위</span><span>종목</span><span>대차잔고(주)</span><span>5일 변화</span><span>당일 상환(주)</span><span>주가 5일</span></div>
              <div role="row"><span>01</span><strong>가상 A · 000000</strong><span>5,009,819</span><b>+36.9%</b><span>68,425</span><span>+16.3%</span></div>
              <div role="row"><span>02</span><strong>가상 B · 000001</strong><span>3,398,568</span><b>+36.0%</b><span>24,683</span><span>+35.1%</span></div>
              <div role="row"><span>03</span><strong>가상 C · 000002</strong><span>2,418,223</span><b>+28.4%</b><span>18,204</span><span>+11.8%</span></div>
              <div role="row"><span>04</span><strong>가상 D · 000003</strong><span>1,882,006</span><b>+24.1%</b><span>13,992</span><span>+8.7%</span></div>
            </div>
          </section>

          <section ref={(element) => { sectionRefs.current[3] = element; }} className={`methodology-flow-section is-short-trade ${activeStep === 3 ? "is-active" : ""}`}>
            <div className="methodology-flow-section-head"><strong>공매도 거래</strong><span>당일 거래비중 순 · 20종목</span></div>
            <div className="methodology-flow-table is-short-trade" role="table" aria-label="설명용 공매도 거래 표">
              <div role="row" className="is-head"><span>순위</span><span>종목</span><span>공매도량(주)</span><span>거래비중</span><span>전체 거래량 / 직전 5일</span><span>주가 5일</span></div>
              <div role="row"><span>01</span><strong>가상 A · 000000</strong><span>3,719</span><b>47.7%</b><span>0.7배</span><span>-2.8%</span></div>
              <div role="row"><span>02</span><strong>가상 C · 000002</strong><span>142,935</span><b>45.0%</b><span>0.6배</span><span>+3.9%</span></div>
              <div role="row"><span>03</span><strong>가상 B · 000001</strong><span>98,214</span><b>41.2%</b><span>0.8배</span><span>-1.4%</span></div>
              <div role="row"><span>04</span><strong>가상 D · 000003</strong><span>74,086</span><b>38.6%</b><span>0.9배</span><span>+2.1%</span></div>
            </div>
          </section>

          <section ref={(element) => { sectionRefs.current[4] = element; }} className={`methodology-flow-section is-short-compare ${activeStep === 4 ? "is-active" : ""}`}>
            <div className="methodology-flow-section-head"><strong>같은 종목 비교</strong><span>가상 A</span></div>
            <div className="methodology-flow-compare-grid">
              <div><small>대차잔고 5일</small><strong>+36.9%</strong></div>
              <div><small>공매도 거래비중</small><strong>47.7%</strong></div>
              <div><small>주가 5일</small><strong className="is-negative">-2.8%</strong></div>
            </div>
          </section>
        </div>

        <MethodologyFlowExplanation step={selectedStep} />
      </div>

      <p className="methodology-flow-caption">설명용 가상 화면입니다. 대차잔고와 공매도 거래는 서로 다른 지표이며 주문 기능이 없습니다.</p>
    </section>
  );
}

const simulationGuideSteps = [
  {
    id: 1,
    label: "산업군·TOP N",
    title: "산업군과 TOP N",
    description: "먼저 비교할 산업군을 고르고, 같은 날 몇 종목을 담을지 TOP N으로 정합니다.",
    note: "가상 값: 반도체 장비 · TOP 5 · 기간 편집",
  },
  {
    id: 2,
    label: "가중치 3개",
    title: "점수 가중치 3개",
    description: "RS·차트·품질 비중으로 후보 순위를 다시 계산합니다. 세 값의 합은 100%입니다.",
    note: "기본값: RS 50% · 차트 35% · 품질 15%",
  },
  {
    id: 3,
    label: "요약·곡선",
    title: "요약 지표와 누적 곡선",
    description: "실제 화면은 추천 유지형의 누적 수익·최대 낙폭·승률·평균 거래 수익을 먼저 보여줍니다.",
    note: "곡선은 과거 일봉을 다시 계산한 가상 흐름입니다.",
  },
  {
    id: 4,
    label: "거래 내역",
    title: "거래 내역",
    description: "화면 아래 거래 내역에서 종목·유형·진입·청산·수익률·보유일·청산 기준을 확인합니다.",
    note: "실제 주문·체결 내역이 아닌 과거 일봉 재생 예시입니다.",
  },
] as const;

function SimulationGuidePanel() {
  const [activeStep, setActiveStep] = useState(1);
  const selectedStep = simulationGuideSteps[activeStep - 1];

  return (
    <section className="simulation-guide-workspace" aria-label="가상 시뮬레이션 화면 안내">
      <nav className="simulation-guide-step-nav" aria-label="시뮬레이션 화면 읽는 순서" role="tablist">
        {simulationGuideSteps.map((step) => (
          <button
            key={step.id}
            id={`simulation-guide-step-${step.id}`}
            type="button"
            role="tab"
            aria-selected={activeStep === step.id}
            aria-controls="simulation-guide-explanation"
            className={activeStep === step.id ? "is-active" : ""}
            onClick={() => setActiveStep(step.id)}
          >
            <b>{step.id}</b>
            <span>{step.label}</span>
          </button>
        ))}
      </nav>

      <div className="simulation-guide-layout">
        <div className="simulation-guide-mock" aria-label="설명용 시뮬레이션 화면">
          <div className="simulation-guide-mock-head">
            <span>종목검색 시뮬레이션</span>
            <strong>추천 검증 · 과거 일봉 기준</strong>
          </div>

          <section className={`simulation-guide-mock-section is-top ${activeStep === 1 ? "is-active" : ""}`}>
            <div className="simulation-guide-top-values">
              <div><small>산업군</small><strong>전체 산업군</strong></div>
              <div><small>TOP N</small><strong>5</strong></div>
              <div><small>기간</small><strong>2025.07.04–2026.07.15</strong></div>
            </div>
          </section>

          <section className={`simulation-guide-mock-section is-weights ${activeStep === 2 ? "is-active" : ""}`}>
            <div>
              <div className="simulation-guide-weight-heading"><strong>점수 가중치</strong><span>RS 50 / 차트 35 / 품질 15</span></div>
              <div className="simulation-guide-weight-list">
                <div><span>RS</span><i><b className="is-50" /></i><strong>50%</strong></div>
                <div><span>차트</span><i><b className="is-35" /></i><strong>35%</strong></div>
                <div><span>품질</span><i><b className="is-15" /></i><strong>15%</strong></div>
              </div>
            </div>
          </section>

          <section className={`simulation-guide-mock-section is-summary ${activeStep === 3 ? "is-active" : ""}`}>
            <div>
              <div className="simulation-guide-summary-head"><strong>추천 유지형 · 공통 종목군 · 완료 거래 예시</strong><span>기간 편집</span></div>
              <div className="simulation-guide-summary-grid">
                <div><small>누적 수익</small><strong>+26.64%</strong></div>
                <div><small>최대 낙폭</small><strong className="is-negative">-15.95%</strong></div>
                <div><small>승률</small><strong>48.9%</strong></div>
                <div><small>평균 거래 수익</small><strong>+0.22%</strong></div>
              </div>
              <svg className="simulation-guide-curve" viewBox="0 0 520 100" preserveAspectRatio="none" role="img" aria-label="설명용 누적 수익 곡선">
                <line x1="0" y1="76" x2="520" y2="76" className="simulation-guide-curve-baseline" />
                <path d="M8 70 L35 63 L52 72 L70 68 L88 75 L106 67 L125 71 L143 50 L160 56 L178 48 L196 57 L214 53 L232 64 L249 60 L267 46 L284 51 L301 29 L318 36 L334 24 L350 31 L365 17 L382 25 L401 13 L420 21 L438 9 L454 18 L471 5 L488 25 L506 15" className="simulation-guide-curve-line" />
              </svg>
            </div>
          </section>

          <section className={`simulation-guide-mock-section is-trades ${activeStep === 4 ? "is-active" : ""}`}>
            <div className="simulation-guide-trade-head"><strong>거래 내역</strong><span>종목·유형·진입·청산 기준</span></div>
            <div className="simulation-guide-trade-table" role="table" aria-label="설명용 거래 내역">
              <div role="row" className="is-head"><span>종목</span><span>유형</span><span>진입</span><span>청산</span><span>수익률</span><span>보유일</span><span>청산 기준</span></div>
              <div role="row"><strong>가상 A</strong><span>반등</span><span>07/16 시가</span><span>07/16 종가</span><b>+0.42%</b><span>1일</span><span>구간 종료</span></div>
              <div role="row"><strong>가상 B</strong><span>돌파</span><span>07/16 시가</span><span>07/18 시가</span><b>+0.95%</b><span>2일</span><span>추천 해제</span></div>
            </div>
          </section>
        </div>

        <aside id="simulation-guide-explanation" className="simulation-guide-explanation" role="tabpanel" aria-live="polite" aria-labelledby={`simulation-guide-step-${selectedStep.id}`}>
          <span>선택한 설명 · 0{selectedStep.id}</span>
          <h3>{selectedStep.title}</h3>
          <p>{selectedStep.description}</p>
          <strong>{selectedStep.note}</strong>
        </aside>
      </div>

      <p className="simulation-guide-caption">설명용 가상 화면입니다. 실제 추천·주문·체결 결과가 아닙니다.</p>
    </section>
  );
}

function NativeGuideVisual({ item }: { item: FilterManualItem }) {
  if (item.group === "RS") return <RsGuideWorkspace item={item} />;
  if (item.group === "공매도 거래") return <ShortSaleGuideWorkspace item={item} />;
  if (screenGuideGroups.has(item.group)) {
    if (item.id.endsWith("-first")) return <GuideProcessVisual item={item} />;
    if (item.id.endsWith("-action")) return <GuideLedgerVisual item={item} />;
    return <GuideProcessVisual item={item} />;
  }
  if (item.group === "비교 조건") return <GuideComparisonVisual item={item} />;
  if (item.group === "결과 표 정렬") return <GuideRankingVisual item={item} />;
  if (item.id === "score-custom") return <GuideProcessVisual item={item} />;
  if (item.group === "점수 기준") return <GuideWeightVisual item={item} />;
  if (item.chartVariant === "score") return <GuideMetricVisual item={item} />;

  return (
    <figure className="filter-native-visual is-chart">
      <MiniChart variant={item.chartVariant} label={item.label} />
      <figcaption className="sr-only">{item.chartExample}</figcaption>
    </figure>
  );
}

const methodologyTabs: Array<{ view: MethodologyView; label: string; to: string }> = [
  { view: "scanner", label: "종목검색", to: "/methodology" },
  { view: "simulation", label: "시뮬레이션", to: "/methodology?view=simulation" },
  { view: "rs", label: "RS", to: "/methodology?view=rs" },
  { view: "industry", label: "산업군", to: "/methodology?view=industry" },
  { view: "short-sale", label: "공매도", to: "/methodology?view=short-sale" },
];

function MethodologyTabs({ active }: { active: MethodologyView }) {
  return (
    <nav className="methodology-page-tabs" aria-label="이용안내 페이지">
      {methodologyTabs.map((tab, index) => (
        <Link key={tab.view} className={active === tab.view ? "is-active" : ""} to={tab.to} aria-current={active === tab.view ? "page" : undefined}>
          {`${index + 1}. ${tab.label}`}
        </Link>
      ))}
    </nav>
  );
}

function metricPercentValue(value: string | number) {
  const numeric = typeof value === "number" ? value : Number(value.replace("%", ""));
  return Number.isFinite(numeric) ? numeric : 0;
}

function metricTone(value: string | number) {
  const numeric = metricPercentValue(value);
  if (numeric > 0) return "positive";
  if (numeric < 0) return "negative";
  return "flat";
}

function IndustryReturnFlowChart({
  metrics,
  title,
}: {
  metrics: Array<IndustryDecisionFlowStep["metrics"][number] & { tone: string; group: string; industryY: number; baselineY: number }>;
  title: string;
}) {
  const points = buildWeightedHorizonXPositions(metrics, { left: 24, right: 228 });
  const industryPath = points.map((point, index) => `${index === 0 ? "M" : "L"}${point.x} ${point.industryY}`).join(" ");

  return (
    <div className="industry-return-flow" aria-label={`${title} 기간별 전체 후보 평균과 산업군 평균 차이`}>
      <svg className="industry-return-flow-svg" viewBox="0 0 266 132" role="img" aria-label={`${title} 전체 후보 평균 산업군 평균 차이`}>
        <line className="industry-return-zero-line" x1="20" y1="74" x2="246" y2="74" />
        <path className="industry-return-industry-line" d={industryPath} />
        {points.map((point) => (
          <g key={point.label} className={`industry-return-flow-point is-${point.tone}`}>
            <circle className="industry-return-industry-dot" cx={point.x} cy={point.industryY} r="5" />
            <text className="industry-return-horizon-label" x={point.x} y="122" textAnchor="middle">
              {point.label}
            </text>
            <text className="industry-return-gap-label" x={point.x} y={Math.min(point.baselineY, point.industryY) - 7} textAnchor="middle">
              {point.value}
            </text>
          </g>
        ))}
      </svg>
      <div className="industry-return-delta-row">
        {points.map((point) => (
          <div key={point.label} className={`is-${point.tone}`}>
            <strong>{point.label}</strong>
            <b>{point.value}</b>
          </div>
        ))}
      </div>
    </div>
  );
}

function buildIndustryGuideDescriptor(label: LongTermIndustryStateLabel) {
  const guide: Record<LongTermIndustryStateLabel, string> = {
    "상승 추세": "중장기 플러스가 이어지는 산업",
    "전환 초입": "짧은 반등이 먼저 붙는 산업",
    "회복 진행": "회복 흐름이 넓어지는 산업",
    "혼조 구간": "기간마다 강약이 엇갈리는 산업",
    "과열 후 둔화": "강세 뒤 속도가 식는 산업",
    "약세 지속": "반등보다 선별 확인이 필요한 산업",
  };
  return guide[label];
}

type IndustryGuideReading = {
  flow: string;
  read: string;
  next: string;
};

const industryGuideReadingByLabel: Record<LongTermIndustryStateLabel, IndustryGuideReading> = {
  "상승 추세": {
    flow: "12M·6M·3M이 함께 강하고 1M·5D도 크게 꺾이지 않은 흐름입니다.",
    read: "산업군 행에서 중장기 우위와 최근 지속성을 먼저 봅니다.",
    next: "상대 흐름이 유지되는 종목과 최근 약화 종목을 나눠 봅니다.",
  },
  "전환 초입": {
    flow: "12M·6M은 약하지만 3M·1M·5D부터 반등이 시작되는 흐름입니다.",
    read: "짧은 기간이 먼저 돌아섰는지, 산업 전환과 선두 종목 수가 늘었는지 봅니다.",
    next: "1M·5D가 먼저 살아난 종목을 확인합니다.",
  },
  "회복 진행": {
    flow: "3M·6M은 좋아졌지만 12M까지 회복되지는 않은 흐름입니다.",
    read: "3M·6M 개선과 최근 지속성이 함께 이어지는지 봅니다.",
    next: "회복에 함께 올라온 종목과 아직 늦은 종목을 구분합니다.",
  },
  "혼조 구간": {
    flow: "기간별 흐름이 플러스와 마이너스로 엇갈려 방향이 정리되지 않은 상태입니다.",
    read: "한 기간만 보지 말고 12M부터 5D까지 방향이 얼마나 엇갈리는지 봅니다.",
    next: "상대 흐름이 뚜렷한 종목만 비교합니다.",
  },
  "과열 후 둔화": {
    flow: "12M·6M은 강하지만 3M·1M·5D부터 힘이 줄어드는 흐름입니다.",
    read: "중장기 우위가 남아 있는지와 최근 지속성이 낮아지는지 같이 봅니다.",
    next: "최근 힘이 버티는 종목과 꺾이는 종목을 나눠 봅니다.",
  },
  "약세 지속": {
    flow: "12M·6M·3M이 함께 약하고 1M·5D에서도 회복이 뚜렷하지 않은 흐름입니다.",
    read: "장기와 단기가 함께 약한지, 선두 종목 수가 줄어드는지 봅니다.",
    next: "예외적으로 상대 흐름이 살아나는 종목만 확인합니다.",
  },
};

function buildIndustryGuideReading(label: LongTermIndustryStateLabel): IndustryGuideReading {
  return industryGuideReadingByLabel[label];
}

function buildIndustryGuideMetrics(step: IndustryDecisionFlowStep) {
  const domain = Math.max(8, ...step.metrics.flatMap((metric) => [metric.excessValue, metric.industryValue, metric.baselineValue]).map((value) => Math.abs(metricPercentValue(value))));
  return step.metrics.map((metric) => ({
    ...metric,
    tone: metricTone(metric.excessValue),
    industryY: 74 - ((metricPercentValue(metric.industryValue) / domain) * 28),
    baselineY: 74 - ((metricPercentValue(metric.baselineValue) / domain) * 28),
    group: metric.label === "1M" || metric.label === "5D" ? "최근 온도" : "중장기 체력",
  }));
}

function IndustrySelectedStateGuide({ step }: { step: IndustryDecisionFlowStep }) {
  const metrics = buildIndustryGuideMetrics(step);
  const reading = buildIndustryGuideReading(step.label);

  return (
    <>
      <section className="industry-analysis-selected" aria-label={`${step.label} 흐름 예시`}>
        <div className="industry-analysis-selected-copy">
          <small>선택한 흐름</small>
          <strong>{step.label}</strong>
          <span>{buildIndustryGuideDescriptor(step.label)}</span>
          <p>{reading.flow}</p>
        </div>
        <div className="industry-analysis-selected-chart">
          <IndustryReturnFlowChart metrics={metrics} title={step.label} />
        </div>
      </section>

      <section className="industry-analysis-next-steps" aria-label={`${step.label} 확인 순서`}>
        <div>
          <strong>먼저 확인</strong>
          <p>{reading.read}</p>
        </div>
        <div>
          <strong>다음 확인</strong>
          <p>{reading.next}</p>
        </div>
      </section>
    </>
  );
}

function IndustryMethodologyGuide({
  selectedItem,
  onSelectItem,
}: {
  selectedItem: FilterManualItem;
  onSelectItem: (itemId: string) => void;
}) {
  const selectedIndustryFlowStep = industryDecisionFlowSteps.find((step) => step.id === selectedItem.id) ?? industryDecisionFlowSteps[0];

  return (
    <Panel title="산업군 분석">
      <div className="methodology-industry-guide">
        <div className="industry-analysis-reading-strip" aria-label="산업군 화면 읽는 순서">
          <div>
            <b>1</b>
            <span>
              <strong>산업 흐름</strong>
              상태 · 12M · 6M · 3M · 1M · 5D
            </span>
          </div>
          <div>
            <b>2</b>
            <span>
              <strong>개별 종목 비교</strong>
              상대 흐름 · 안정성 · 판단 · 상세/RS
            </span>
          </div>
        </div>

        <div className="methodology-industry-shell">
          <section className="industry-guide-picker" aria-label="산업군 상태">
            <div className="industry-guide-picker-head">
              <strong>흐름 선택</strong>
              <span>상승 추세부터 약세 지속까지</span>
            </div>
            <div className="filter-manual-list" role="group" aria-label="산업군 상태">
              <section className="filter-manual-group">
                <div className="filter-manual-buttons">
                  {industryDecisionFlowSteps.map((step) => {
                    const isSelected = selectedItem.id === step.id;
                    return (
                      <button
                        key={step.id}
                        id={"industry-guide-control-" + step.id}
                        type="button"
                        className={isSelected ? "is-active" : ""}
                        aria-pressed={isSelected}
                        aria-controls="industry-guide-detail"
                        onClick={() => onSelectItem(step.id)}
                      >
                        {step.label}
                      </button>
                    );
                  })}
                </div>
              </section>
            </div>
          </section>

          <section
            id="industry-guide-detail"
            className="industry-analysis-panel"
            aria-labelledby={"industry-guide-control-" + selectedIndustryFlowStep.id}
          >
            <IndustrySelectedStateGuide step={selectedIndustryFlowStep} />
          </section>
        </div>
      </div>
    </Panel>
  );
}

const industryGuideSteps: readonly MethodologyFlowStep[] = [
  {
    id: 1,
    label: "추세·산업군 선택",
    title: "추세와 산업군 선택",
    description: "상승 추세·전환 초입 같은 흐름을 고른 뒤 산업군 표에서 비교할 행을 선택합니다.",
    note: "가상 기준일 · 산업군 6개 · 후보 종목 146개",
  },
  {
    id: 2,
    label: "요약 지표 확인",
    title: "산업군 요약 지표",
    description: "상태, 산업 전환 점수, 12M부터 5D까지의 초과수익과 선두 종목 수를 한 행에서 읽습니다.",
    note: "기간별 값은 전체 후보 평균 대비 산업군 평균의 차이입니다.",
  },
  {
    id: 3,
    label: "흐름 곡선",
    title: "산업군 흐름 확인",
    description: "전체 후보 평균과 선택 산업군 평균의 간격을 기간별로 비교해 장기 체력과 최근 온도를 나눠 봅니다.",
    note: "플러스 값은 같은 기간 전체 후보 평균보다 앞섰다는 뜻입니다.",
  },
  {
    id: 4,
    label: "종목 비교",
    title: "선택 산업 종목 비교",
    description: "선택한 산업군의 후보를 상대 흐름, 안정성, 판단 상태와 함께 확인하고 RS 화면으로 이어갑니다.",
    note: "산업군 흐름은 개별 종목의 매수·매도 확정 근거가 아닙니다.",
  },
] as const;

function IndustryGuidePanel() {
  const [activeStep, setActiveStep] = useState(1);
  const selectedStep = industryGuideSteps[activeStep - 1];
  const selectedFlow = industryDecisionFlowSteps[0];
  const sectionRefs = useRef<Record<number, HTMLElement | null>>({});

  const selectStep = (step: number) => {
    setActiveStep(step);
    requestAnimationFrame(() => {
      sectionRefs.current[step]?.scrollIntoView({ behavior: "smooth", block: "nearest" });
    });
  };

  return (
    <section className="methodology-flow-workspace methodology-flow-workspace--industry" aria-label="산업군 가상 화면 안내">
      <MethodologyFlowStepNav
        steps={industryGuideSteps}
        activeStep={activeStep}
        onSelect={selectStep}
        ariaLabel="산업군 화면 읽는 순서"
      />

      <div className="methodology-flow-layout">
        <div className="methodology-flow-mock" aria-label="설명용 산업군 화면">
          <div className="methodology-flow-mock-head">
            <span>산업군 분석</span>
            <strong>자료 기준 · 7일 갱신 · 주문 없음</strong>
          </div>

          <section ref={(element) => { sectionRefs.current[1] = element; }} className={`methodology-flow-section is-industry-filter ${activeStep === 1 ? "is-active" : ""}`}>
            <div className="industry-guide-filter-tabs" aria-label="산업군 추세 필터">
              <span className="is-active">상승 추세</span>
              <span>전환 초입</span>
              <span>회복 진행</span>
              <span>혼조 구간</span>
            </div>
            <div className="methodology-flow-meta-grid">
              <div><small>기준일</small><strong>2026.07.15</strong></div>
              <div><small>산업군</small><strong>6개</strong></div>
              <div><small>후보 종목</small><strong>146개</strong></div>
            </div>
          </section>

          <section ref={(element) => { sectionRefs.current[2] = element; }} className={`methodology-flow-section is-industry-summary ${activeStep === 2 ? "is-active" : ""}`}>
            <div className="methodology-flow-section-head"><strong>산업군 요약</strong><span>상태 · 초과수익 · 선두 지표</span></div>
            <div className="methodology-flow-table is-industry-summary" role="table" aria-label="설명용 산업군 요약">
              <div role="row" className="is-head"><span role="columnheader">산업군</span><span role="columnheader">상태</span><span role="columnheader">전환</span><span role="columnheader">12M</span><span role="columnheader">1M</span><span role="columnheader">5D</span><span role="columnheader">선두</span></div>
              <div role="row" className="is-selected"><strong role="cell">반도체 장비</strong><span role="cell">상승 추세</span><b role="cell">72.8</b><span role="cell">+14.5%</span><span role="cell">+8.2%</span><span role="cell">+3.1%</span><span role="cell">18</span></div>
              <div role="row"><strong role="cell">전력기기</strong><span role="cell">회복 진행</span><b role="cell">64.2</b><span role="cell">+8.7%</span><span role="cell">+4.6%</span><span role="cell">+1.4%</span><span role="cell">12</span></div>
              <div role="row"><strong role="cell">자동차 부품</strong><span role="cell">혼조 구간</span><b role="cell">51.9</b><span role="cell">+2.3%</span><span role="cell">-1.2%</span><span role="cell">+0.4%</span><span role="cell">9</span></div>
            </div>
          </section>

          <section ref={(element) => { sectionRefs.current[3] = element; }} className={`methodology-flow-section is-industry-flow ${activeStep === 3 ? "is-active" : ""}`}>
            <div className="methodology-flow-section-head"><strong>산업군 흐름</strong><span>{selectedFlow.label} · 전체 후보 대비</span></div>
            <div className="industry-guide-flow-chart"><IndustryReturnFlowChart metrics={buildIndustryGuideMetrics(selectedFlow)} title={selectedFlow.label} /></div>
          </section>

          <section ref={(element) => { sectionRefs.current[4] = element; }} className={`methodology-flow-section is-industry-stocks ${activeStep === 4 ? "is-active" : ""}`}>
            <div className="methodology-flow-section-head"><strong>반도체 장비 종목 비교</strong><span>18개 종목 · RS 보기</span></div>
            <div className="methodology-flow-table is-industry-stocks" role="table" aria-label="설명용 선택 산업 종목 비교">
              <div role="row" className="is-head"><span role="columnheader">종목</span><span role="columnheader">상대 흐름</span><span role="columnheader">안정성</span><span role="columnheader">판단</span><span role="columnheader">5D</span></div>
              <div role="row" className="is-selected"><strong role="cell">가상 A · 005930</strong><span role="cell">산업보다 강함</span><span role="cell">안정</span><b role="cell">후보</b><span role="cell">+4.2%</span></div>
              <div role="row"><strong role="cell">가상 B · 000660</strong><span role="cell">산업과 동행</span><span role="cell">확인</span><b role="cell">관찰</b><span role="cell">+1.8%</span></div>
              <div role="row"><strong role="cell">가상 C · 012330</strong><span role="cell">산업보다 약함</span><span role="cell">주의</span><b role="cell">보류</b><span role="cell">-0.7%</span></div>
            </div>
          </section>
        </div>

        <MethodologyFlowExplanation step={selectedStep} />
      </div>

      <p className="methodology-flow-caption">설명용 가상 화면입니다. 산업군 평균과 개별 종목 비교를 이어 보는 흐름만 재현합니다.</p>
    </section>
  );
}

function manualTabId(itemId: string) {
  return "methodology-tab-" + itemId;
}

export function MethodologyPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const detailPanelRef = useRef<HTMLElement | null>(null);
  const activeView = methodologyViewFromUrl(searchParams.get("view"));
  const isIndustryGuide = activeView === "industry";
  const selectedFilterParam = searchParams.get("filter");
  const [selectedItemId, setSelectedItemId] = useState(() => filterItemIdFromUrl(selectedFilterParam, activeView));
  const activeGuideGroups = isIndustryGuide ? [] : methodologyGuideGroupsByView[activeView];
  const activeFilterItems = isIndustryGuide ? industryTabManualItems : activeGuideGroups.flatMap((group) => group.items);
  const selectedItem = activeFilterItems.find((item) => item.id === selectedItemId) ?? activeFilterItems[0];
  const activeTitle = methodologyViewTitle(activeView);
  const isRichScreenGuide = activeView === "simulation" || activeView === "rs" || activeView === "short-sale";

  useEffect(() => {
    setSelectedItemId(filterItemIdFromUrl(selectedFilterParam, activeView));
  }, [activeView, selectedFilterParam]);

  const selectManualItem = (itemId: string, { revealDetail = false }: { revealDetail?: boolean } = {}) => {
    setSelectedItemId(itemId);
    const nextParams = new URLSearchParams();
    if (activeView === "industry") nextParams.set("view", "industry");
    else if (activeView !== "scanner") nextParams.set("view", activeView);
    nextParams.set("filter", itemId);
    setSearchParams(nextParams, { replace: true });
    if (revealDetail && window.matchMedia("(max-width: 720px)").matches) {
      window.requestAnimationFrame(() => {
        const panel = detailPanelRef.current;
        if (!panel) return;
        panel.focus({ preventScroll: true });
        panel.scrollIntoView({
          behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth",
          block: "start",
        });
      });
    }
  };
  const handleManualTabKeyDown = (event: KeyboardEvent<HTMLButtonElement>, itemId: string) => {
    const currentIndex = activeFilterItems.findIndex((item) => item.id === itemId);
    if (currentIndex < 0) return;

    let nextIndex = currentIndex;
    switch (event.key) {
      case "ArrowRight":
      case "ArrowDown":
        nextIndex = (currentIndex + 1) % activeFilterItems.length;
        break;
      case "ArrowLeft":
      case "ArrowUp":
        nextIndex = (currentIndex - 1 + activeFilterItems.length) % activeFilterItems.length;
        break;
      case "Home":
        nextIndex = 0;
        break;
      case "End":
        nextIndex = activeFilterItems.length - 1;
        break;
      default:
        return;
    }

    event.preventDefault();
    const nextItem = activeFilterItems[nextIndex];
    selectManualItem(nextItem.id);
    requestAnimationFrame(() => {
      document.getElementById(manualTabId(nextItem.id))?.focus();
    });
  };


  return (
    <div className="page-grid">
      <PageMeta
        title="이용안내 | K Stock"
        description="K Stock 종목검색, 시뮬레이션, RS, 산업군, 공매도 이용안내."
      />

      <section className="page-intro methodology-intro">
        <div>
          {activeView !== "scanner" ? <p className="eyebrow">이용안내</p> : null}
          <h2>{activeTitle}</h2>
        </div>
      </section>

      <MethodologyTabs active={activeView} />

      {isIndustryGuide ? (
        <IndustryGuidePanel />
      ) : activeView === "simulation" ? (
        <SimulationGuidePanel />
      ) : activeView === "rs" ? (
        <RsGuidePanel />
      ) : activeView === "short-sale" ? (
        <ShortSaleGuidePanel />
      ) : (
        <Panel
          title={activeView === "scanner" ? "필터 설정" : "읽는 기준"}
          actions={activeView === "scanner" ? <StatusBadge tone="info">검색 기준</StatusBadge> : undefined}
        >
          <div className={isRichScreenGuide ? "filter-manual-grid is-rich-guide" : "filter-manual-grid"}>
            <div className="filter-manual-list" role="tablist" aria-label={activeTitle + " 항목"}>
              {activeGuideGroups.map((group) => (
                <section key={group.id} className="filter-manual-group" role="presentation">
                  <strong id={"methodology-group-" + group.id}>{group.title}</strong>
                  <div className="filter-manual-buttons" role="presentation">
                    {group.items.map((item) => {
                      const isSelected = selectedItem.id === item.id;
                      return (
                        <button
                          key={item.id}
                          id={manualTabId(item.id)}
                          type="button"
                          role="tab"
                          className={isSelected ? "is-active" : ""}
                          aria-selected={isSelected}
                          aria-controls="methodology-detail-panel"
                          tabIndex={isSelected ? 0 : -1}
                          onClick={() => selectManualItem(item.id, { revealDetail: true })}
                          onKeyDown={(event) => handleManualTabKeyDown(event, item.id)}
                        >
                          {item.label}
                        </button>
                      );
                    })}
                  </div>
                </section>
              ))}
            </div>

            <aside
              ref={detailPanelRef}
              id="methodology-detail-panel"
              className="filter-detail-panel"
              role="tabpanel"
              aria-labelledby={manualTabId(selectedItem.id)}
              tabIndex={0}
            >
              <div className="filter-detail-head">
                <span>{selectedItem.badge}</span>
                <h3>{selectedItem.label}</h3>
                <p>{selectedItem.headline}</p>
              </div>
              <NativeGuideVisual item={selectedItem} />
              <div className="filter-detail-block">
                <strong>설정값</strong>
                <p>{selectedItem.setting}</p>
              </div>
              <div className="filter-detail-block">
                <strong>판단 기준</strong>
                <p>{selectedItem.chartExample}</p>
              </div>
              <div className="filter-detail-block">
                <strong>기준 수치</strong>
                <ul>
                  {selectedItem.startValues.map((item) => (
                    <li key={item}>{item}</li>
                  ))}
                </ul>
              </div>
              <div className="filter-detail-pairs">
                <div>
                  <strong>확인 항목</strong>
                  <span>{selectedItem.combine.join(" · ")}</span>
                </div>
                <div>
                  <strong>해석 제한</strong>
                  <ul>
                    {selectedItem.avoid.map((item) => (
                      <li key={item}>{item}</li>
                    ))}
                  </ul>
                </div>
              </div>
            </aside>
          </div>
        </Panel>
      )}

    </div>
  );
}
