import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { PageMeta } from "../../app/PageMeta";
import { Panel } from "@shared/components/Panel";
import { StatusBadge } from "@shared/components/StatusBadge";
import { SCREEN_GUIDES, type ManualScreenGuide } from "@shared/components/ManualOverview";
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

type MethodologyView = "scanner" | "simulation" | "rs" | "anomaly" | "industry";

type MethodologyWalkthroughView = Exclude<MethodologyView, "industry">;

type MethodologyWalkthrough = {
  title: string;
  previewSrc: string;
  previewAlt: string;
  flowSteps: string[];
  rows: Array<{
    label: string;
    signal: string;
    read: string;
  }>;
  caution: string;
};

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

const screenGuideById = new Map(SCREEN_GUIDES.map((guide) => [guide.id, guide]));

const screenWalkthroughByView: Record<MethodologyWalkthroughView, MethodologyWalkthrough> = {
  scanner: {
    title: "종목검색 사용 흐름",
    previewSrc: "/manual-previews/scanner.png",
    previewAlt: "종목검색 화면 예시",
    flowSteps: ["검색/산업군 선택", "정렬 기준 확인", "상세/RS 확인"],
    rows: [
      { label: "종합 72 · RS 64", signal: "우선 확인 후보", read: "상세 차트와 산업군 흐름을 같이 봅니다." },
      { label: "거래량 1.8배", signal: "관심 증가", read: "뉴스성 급등인지 한 번 더 확인합니다." },
      { label: "20일선 거리 +12%", signal: "과열 가능", read: "매수 확정 근거가 아닙니다." },
    ],
    caution: "종목검색은 후보를 줄이는 화면입니다. 점수와 필터는 매수 확정 근거가 아닙니다.",
  },
  simulation: {
    title: "시뮬레이션 사용 흐름",
    previewSrc: "/manual-previews/simulation.png",
    previewAlt: "시뮬레이션 화면 예시",
    flowSteps: ["조건 변경", "수익/낙폭 비교", "최근 구간 확인", "현재 근거 재확인"],
    rows: [
      { label: "누적 수익", signal: "전체 기간 결과", read: "좋아도 단독 확정 근거는 아닙니다." },
      { label: "최대 낙폭", signal: "가장 깊은 흔들림", read: "감당하기 어려우면 기준을 낮춥니다." },
      { label: "최근 구간", signal: "요즘도 유지되는지", read: "약하면 과거 결과는 참고값으로 낮춥니다." },
    ],
    caution: "과거 결과가 좋아도 현재 종목검색, RS, 차트 근거를 다시 확인합니다.",
  },
  rs: {
    title: "RS 사용 흐름",
    previewSrc: "/manual-previews/rs.png",
    previewAlt: "RS 화면 예시",
    flowSteps: ["업종 선택", "리더 확인", "리더 대비 갭 확인", "후발 후보 비교"],
    rows: [
      { label: "리더", signal: "업종의 기준선", read: "리더만 강하면 후발 후보는 주의합니다." },
      { label: "후발 후보", signal: "따라붙는 종목", read: "격차 축소와 유사도를 같이 봅니다." },
      { label: "유사도", signal: "움직임 방향", read: "같은 방향인지 먼저 확인합니다." },
    ],
    caution: "RS는 같은 업종 안의 상대 비교입니다. 추천이나 수익 보장이 아닙니다.",
  },
  anomaly: {
    title: "공매도 사용 흐름",
    previewSrc: "/manual-previews/anomaly.png",
    previewAlt: "공매도 화면 예시",
    flowSteps: ["기준일 확인", "대차잔고 5D 비교", "공매도 거래비중 확인", "차트 재확인"],
    rows: [
      { label: "A종목", signal: "대차잔고 5D 증가 · 공매도 비중 상승", read: "두 데이터 흐름을 함께 표시합니다." },
      { label: "B종목", signal: "대차잔고 증가 · 공매도 비중 보통", read: "대차 지표만 별도로 확인합니다." },
      { label: "C종목", signal: "공매도 거래량 증가 · 대차잔고 보통", read: "거래량 증가를 별도로 확인합니다." },
    ],
    caution: "대차잔고와 공매도 거래는 방향 예측이나 종목 추천이 아닙니다.",
  },
};

const screenGuideStepDetails: Record<"simulation" | "rs" | "anomaly", ScreenGuideStepDetail[]> = {
  simulation: [
    {
      idSuffix: "when",
      label: "언제 보는지",
      headline: "점수 기준이나 TOP N을 바꾸기 전에 과거 결과의 흔들림을 봅니다.",
      setting: "기간, TOP N, 목표손절형 같은 조건을 바꿀 때 먼저 엽니다.",
      chartExample: "조건을 바꾼 뒤 누적 수익만 보지 말고 최대 낙폭과 최근 구간을 함께 봅니다.",
      startValues: ["TOP 5와 TOP 10 비교", "기본형과 목표손절형 비교", "전체 기간과 최근 구간 비교"],
      combine: ["누적 수익", "최대 낙폭", "최근 구간", "거래 목록"],
      avoid: ["수익률이 높아도 최대 낙폭이 크면 실전 후보로 보지 않습니다.", "시뮬레이션은 과거 비교 화면입니다."],
    },
    {
      idSuffix: "first",
      label: "먼저 볼 것",
      headline: "수익보다 낙폭과 최근 유지 여부를 먼저 확인합니다.",
      setting: "상단 요약에서 누적 수익, 최대 낙폭, 최근 구간을 순서대로 봅니다.",
      chartExample: "누적 수익이 좋아도 최근 구간이 약하면 과거 결과의 비중을 낮춰 봅니다.",
      startValues: ["최대 낙폭: 감당 가능한 흔들림인지 확인", "최근 구간: 최근에도 유지되는지 확인", "거래 목록: 손실이 몰린 구간 확인"],
      combine: ["수익/낙폭 비교", "최근 구간", "손실 거래"],
      avoid: ["좋았던 거래만 골라 보지 않습니다.", "한 번의 좋은 결과를 검증 완료로 읽지 않습니다."],
    },
    {
      idSuffix: "action",
      label: "바로 할 일",
      headline: "좋은 조건을 찾기보다 나쁜 흔들림을 먼저 걸러냅니다.",
      setting: "조건 변경 뒤 결과가 개선되어도 최대 낙폭과 손실 거래를 같이 확인합니다.",
      chartExample: "TOP 10이 수익은 높지만 낙폭이 크면 TOP 5와 같이 비교합니다.",
      startValues: ["조건 변경", "수익/낙폭 비교", "최근 구간 확인", "현재 근거 재확인"],
      combine: ["기본형", "목표손절형", "TOP N"],
      avoid: ["결과가 좋다는 이유만으로 현재 후보를 확정하지 않습니다.", "현재 시장과 종목 상태는 종목검색에서 다시 봅니다."],
    },
    {
      idSuffix: "next",
      label: "다음 화면",
      headline: "시뮬레이션 뒤에는 현재 후보의 근거를 다시 확인합니다.",
      setting: "RS와 종목검색으로 이동해 현재 강도, 산업군, 차트 위치를 봅니다.",
      chartExample: "과거 조건이 괜찮아도 현재 RS가 약하거나 차트 위치가 과열이면 낮게 봅니다.",
      startValues: ["RS: 업종 안 상대 비교", "종목검색: 현재 후보 압축", "상세 차트: 가격 위치 확인"],
      combine: ["RS", "종목검색", "상세 차트"],
      avoid: ["시뮬레이션만으로 매수/매도를 결정하지 않습니다.", "과거 결과는 현재 근거 확인 전 참고값입니다."],
    },
  ],
  rs: [
    {
      idSuffix: "when",
      label: "언제 보는지",
      headline: "같은 업종에서 리더와 따라붙는 후발 후보를 나눠 볼 때 씁니다.",
      setting: "업종을 고르고 리더, 2등, 후발 후보의 차이를 봅니다.",
      chartExample: "리더 대비 갭이 줄고 유사도가 높으면 같은 방향으로 따라붙는 후보인지 확인합니다.",
      startValues: ["리더", "2등", "후발 후보", "리더 대비 갭"],
      combine: ["리더 대비 갭", "유사도", "추세 상태"],
      avoid: ["리더만 강하면 후발 후보는 약할 수 있습니다.", "RS는 같은 업종 안 상대 비교입니다."],
    },
    {
      idSuffix: "first",
      label: "먼저 볼 것",
      headline: "리더를 기준으로 후발 후보가 같은 방향인지 봅니다.",
      setting: "리더, 리더 대비 갭, 유사도, 추세 상태를 먼저 확인합니다.",
      chartExample: "후발 후보가 리더와 비슷하게 움직이고 격차가 줄 때만 이어서 봅니다.",
      startValues: ["갭 축소: 따라붙는지 확인", "유사도 높음: 방향이 비슷한지 확인", "추세 상태: 약화 여부 확인"],
      combine: ["업종 평균선", "리더", "후발 후보"],
      avoid: ["유사도가 낮으면 같은 업종이어도 움직임이 다를 수 있습니다.", "높은 RS가 매수 확정 근거가 아닙니다."],
    },
    {
      idSuffix: "action",
      label: "바로 할 일",
      headline: "리더와 후발 후보를 한 줄 표로 비교합니다.",
      setting: "리더, 2등, 후발 후보의 RS와 갭을 같이 봅니다.",
      chartExample: "후발 후보가 리더보다 약하지만 격차가 줄고 있으면 종목검색에서 차트 위치를 확인합니다.",
      startValues: ["리더: 업종 기준", "2등: 바로 뒤 후보", "후발 후보: 따라붙는지 확인"],
      combine: ["RS", "리더 대비 갭", "유사도", "추세 상태"],
      avoid: ["후발 후보는 뒤처진 종목일 수도 있습니다.", "격차 축소와 차트 근거가 함께 있어야 합니다."],
    },
    {
      idSuffix: "next",
      label: "다음 화면",
      headline: "RS 뒤에는 산업군 배경과 종목검색 기준을 이어서 봅니다.",
      setting: "산업군에서 업종 자체가 강한지 보고, 종목검색에서 현재 차트와 거래량을 확인합니다.",
      chartExample: "업종은 약한데 한 종목만 강하면 리더 단독 움직임인지 구분합니다.",
      startValues: ["산업군: 업종 흐름", "종목검색: 현재 후보", "상세 차트: 가격 위치"],
      combine: ["산업군", "종목검색", "상세 차트"],
      avoid: ["RS만으로 수익을 기대하지 않습니다.", "업종 배경이 약하면 더 보수적으로 봅니다."],
    },
  ],
  anomaly: [
    {
      idSuffix: "when",
      label: "언제 보는지",
      headline: "대차잔고와 공매도 거래 흐름을 같은 기준일로 비교합니다.",
      setting: "대차잔고 5일 변화와 공매도 거래량·비중을 함께 표시합니다.",
      chartExample: "주가 5일 변화는 수급 지표와 가격 흐름을 나란히 확인하는 보조값입니다.",
      startValues: ["대차잔고", "잔고 5D", "공매도 거래량", "공매도 비중"],
      combine: ["대차잔고", "공매도 거래", "주가 5D"],
      avoid: ["공매도 데이터는 방향 예측이 아닙니다.", "이 화면은 종목 추천이나 주문 기능을 제공하지 않습니다."],
    },
    {
      idSuffix: "first",
      label: "먼저 볼 것",
      headline: "기준일, 수집 상태, 수집 범위를 먼저 확인합니다.",
      setting: "전일 데이터인지, 전체 종목 중 몇 종목이 수집·제외됐는지 확인합니다.",
      chartExample: "부분 수집이나 지연 상태에서는 순위와 상태 문구의 신뢰 범위를 낮춥니다.",
      startValues: ["기준일", "수집 시각", "데이터 상태", "수집/제외 종목 수"],
      combine: ["Kiwoom REST", "ka90012", "ka10014", "계산 버전"],
      avoid: ["서로 다른 기준일의 수치를 직접 비교하지 않습니다.", "누락 지표는 추정값으로 채우지 않습니다."],
    },
    {
      idSuffix: "action",
      label: "바로 할 일",
      headline: "대차잔고 5일 변화와 공매도 거래비중을 나란히 비교합니다.",
      setting: "거래량, 거래비중, 거래배수, 주가 5일 변화 중 제공된 지표만 사용합니다.",
      chartExample: "대차잔고 증가와 공매도 비중 상승이 함께 보여도 가격 방향을 단정하지 않습니다.",
      startValues: ["대차잔고 5D", "공매도 거래량", "공매도 비중", "주가 5D"],
      combine: ["대차잔고 변화", "공매도 거래", "가격 변화"],
      avoid: ["상태 문구는 내부 계산 요약입니다.", "공매도 잔고비율은 키움 REST 응답에 없어 표시하지 않습니다."],
    },
    {
      idSuffix: "next",
      label: "다음 화면",
      headline: "공매도 뒤에는 종목검색에서 차트 위치와 RS를 확인합니다.",
      setting: "종목검색과 종목상세에서 거래량, RS, 가격 위치를 별도로 확인합니다.",
      chartExample: "수급 지표와 차트 흐름이 다르면 각 지표를 독립적으로 해석합니다.",
      startValues: ["종목검색: 현재 지표", "RS: 업종 안 상대 비교", "종목상세: 가격 위치"],
      combine: ["종목검색", "RS", "종목상세"],
      avoid: ["공매도 탭만 보고 방향을 단정하지 않습니다.", "공매도는 위험 확인 화면으로 봅니다."],
    },
  ],
};

function screenGuideItem(guide: ManualScreenGuide, index: number, detail: ScreenGuideStepDetail): FilterManualItem {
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

function buildScreenGuideGroups(guideId: "simulation" | "rs" | "anomaly"): FilterManualGroup[] {
  const guide = screenGuideById.get(guideId);
  if (!guide) return [];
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
  anomaly: buildScreenGuideGroups("anomaly"),
};

function methodologyViewFromUrl(value: string | null): MethodologyView {
  if (value === "industry" || value === "simulation" || value === "rs" || value === "anomaly") return value;
  return "scanner";
}

function methodologyViewTitle(view: MethodologyView) {
  if (view === "scanner") return "이용안내";
  if (view === "industry") return "산업군 분석";
  const guide = screenGuideById.get(view);
  return guide?.label ?? "이용안내";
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

function shouldShowFilterVisual(item: FilterManualItem) {
  if (item.group === "차트 유형" || item.group === "보조 조건") return true;
  return ["numeric-gap20", "numeric-gap60", "ma120", "numeric-pullback", "numeric-rebound", "numeric-volume-ratio", "atr"].includes(item.id);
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

const methodologyTabs: Array<{ view: MethodologyView; label: string; to: string }> = [
  { view: "scanner", label: "종목검색", to: "/methodology" },
  { view: "simulation", label: "시뮬레이션", to: "/methodology?view=simulation" },
  { view: "rs", label: "RS", to: "/methodology?view=rs" },
  { view: "industry", label: "산업군", to: "/methodology?view=industry" },
  { view: "anomaly", label: "공매도", to: "/methodology?view=anomaly" },
];

function MethodologyTabs({ active }: { active: MethodologyView }) {
  return (
    <nav className="methodology-page-tabs" aria-label="이용안내 페이지">
      {methodologyTabs.map((tab, index) => (
        <Link key={tab.view} className={active === tab.view ? "is-active" : ""} to={tab.to}>
          {`${index + 1}. ${tab.label}`}
        </Link>
      ))}
    </nav>
  );
}

function MethodologyScreenWalkthrough({ guide }: { guide: MethodologyWalkthrough }) {
  return (
    <section className="methodology-screen-walkthrough" aria-label={guide.title}>
      <figure className="methodology-screen-preview">
        <img src={guide.previewSrc} alt={guide.previewAlt} loading="lazy" />
        <figcaption>{guide.title}</figcaption>
      </figure>
      <div className="methodology-screen-guide">
        <div className="methodology-screen-flow" aria-label={`${guide.title} 단계`}>
          {guide.flowSteps.map((step, index) => (
            <div key={step}>
              <span>{index + 1}</span>
              <strong>{step}</strong>
            </div>
          ))}
        </div>
        <div className="methodology-screen-table-shell">
          <table className="methodology-screen-table">
            <thead>
              <tr>
                <th>예시</th>
                <th>신호</th>
                <th>읽는 법</th>
              </tr>
            </thead>
            <tbody>
              {guide.rows.map((row) => (
                <tr key={`${row.label}-${row.signal}`}>
                  <td>{row.label}</td>
                  <td>{row.signal}</td>
                  <td>{row.read}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p>{guide.caution}</p>
      </div>
    </section>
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

function buildIndustryGuideSummary(label: LongTermIndustryStateLabel) {
  const summaries: Record<LongTermIndustryStateLabel, string> = {
    "상승 추세": "선도 유지와 최근 둔화를 같이 봅니다.",
    "전환 초입": "먼저 움직이는 종목과 아직 미약한 종목을 가릅니다.",
    "회복 진행": "회복 동참과 확인 단계 종목을 나눠 봅니다.",
    "혼조 구간": "뚜렷한 결론보다 상대 강약을 먼저 봅니다.",
    "과열 후 둔화": "추격보다 버티는 종목과 꺾이는 종목을 나눕니다.",
    "약세 지속": "회복 신호만 선별하고 약한 종목은 뒤로 둡니다.",
  };
  return summaries[label];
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

type IndustryGuideStockTypeRow = {
  type: string;
  relativeFlow: string;
  stability: string;
  judgment: string;
  note: string;
};

function buildIndustryGuideStockTypes(label: LongTermIndustryStateLabel): IndustryGuideStockTypeRow[] {
  const guide: Record<LongTermIndustryStateLabel, IndustryGuideStockTypeRow[]> = {
    "상승 추세": [
      {
        type: "선도 유지형",
        relativeFlow: "12M·6M·3M 우위, 1M·5D 둔화 없음",
        stability: "ATR 양호 · 거래대금 유지",
        judgment: "강한 흐름 유지",
        note: "산업이 강할 때 먼저 보는 유형",
      },
      {
        type: "상대 강함형",
        relativeFlow: "중장기 우위, 단기 과열은 크지 않음",
        stability: "안정성 보통 이상",
        judgment: "산업보다 강함",
        note: "선두는 아니어도 계속 앞서는 유형",
      },
      {
        type: "최근 약화형",
        relativeFlow: "중장기 우위, 1M 또는 5D 둔화",
        stability: "ATR · 거래량 재확인",
        judgment: "최근 힘 약화",
        note: "앞서 강했어도 최근 꺾임 확인",
      },
    ],
    "전환 초입": [
      {
        type: "전환 선행형",
        relativeFlow: "3M·1M 개선, 5D 반응 지속",
        stability: "거래량 확인 필요",
        judgment: "먼저 돌아서는 중",
        note: "산업 전환 초입에서 먼저 붙는 유형",
      },
      {
        type: "상대 방어형",
        relativeFlow: "열세 폭 축소, 단기 덜 약함",
        stability: "안정성 보통",
        judgment: "덜 약한 편",
        note: "아직 강하지 않아도 덜 무너지는 유형",
      },
      {
        type: "전환 미약형",
        relativeFlow: "장기 열세 유지, 단기 반응 약함",
        stability: "거래대금 확인 필요",
        judgment: "확인 더 필요",
        note: "전환 수혜가 아직 약한 유형",
      },
    ],
    "회복 진행": [
      {
        type: "회복 동참형",
        relativeFlow: "6M·3M 개선, 1M 플러스 유지",
        stability: "거래량 회복",
        judgment: "회복 흐름에 올라탐",
        note: "산업 회복과 함께 따라붙는 유형",
      },
      {
        type: "회복 확인형",
        relativeFlow: "단기 개선, 장기 미확인",
        stability: "안정성 보통",
        judgment: "회복 신호 초기",
        note: "조금 더 붙는지 봐야 하는 유형",
      },
      {
        type: "아직 약함형",
        relativeFlow: "산업 대비 개선 폭이 작음",
        stability: "거래대금 약함",
        judgment: "아직 반응 약함",
        note: "회복 산업 안에서도 뒤처지는 유형",
      },
    ],
    "혼조 구간": [
      {
        type: "상대 우위형",
        relativeFlow: "기간 엇갈림 속 3M 또는 1M 우위",
        stability: "안정성 보통 이상",
        judgment: "엇갈려도 강한 편",
        note: "애매한 산업 안에서 먼저 보는 유형",
      },
      {
        type: "단기 반등형",
        relativeFlow: "1M·5D만 개선",
        stability: "ATR 보통",
        judgment: "짧게 반등 중",
        note: "방향 확정보다 지속성 확인",
      },
      {
        type: "방향 약함형",
        relativeFlow: "기간별 신호가 섞여 있음",
        stability: "거래량 약함",
        judgment: "방향 아직 약함",
        note: "결론보다 관찰이 먼저인 유형",
      },
    ],
    "과열 후 둔화": [
      {
        type: "둔화 방어형",
        relativeFlow: "장기 우위 유지, 1M·5D 둔화",
        stability: "안정성 양호",
        judgment: "식어도 버티는 편",
        note: "열기 이후에도 비교적 견디는 유형",
      },
      {
        type: "추격 주의형",
        relativeFlow: "장기 우위 크지만 변동성 확대",
        stability: "ATR 높음",
        judgment: "지금 추격은 부담",
        note: "강하지만 낙폭 부담이 큰 유형",
      },
      {
        type: "최근 약화형",
        relativeFlow: "3M 이후 둔화 확대",
        stability: "거래량 · 거래대금 둔화",
        judgment: "최근 꺾이는 중",
        note: "둔화가 실제 약화로 넘어가는 유형",
      },
    ],
    "약세 지속": [
      {
        type: "회복 감시형",
        relativeFlow: "장기 열세, 1M·5D만 개선",
        stability: "거래량 보통",
        judgment: "회복 시도 감시",
        note: "약세 산업 안 예외적 반응 유형",
      },
      {
        type: "약세 지속형",
        relativeFlow: "전 기간 약함",
        stability: "안정성 보통",
        judgment: "약한 흐름 지속",
        note: "기본적으로 뒤로 보는 유형",
      },
      {
        type: "제외 우선형",
        relativeFlow: "장기·단기 모두 약함",
        stability: "거래대금 약함",
        judgment: "우선 제외",
        note: "굳이 볼 이유가 적은 유형",
      },
    ],
  };
  return guide[label];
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

function IndustryStateSummaryTable({
  selectedItemId,
  onSelectItem,
}: {
  selectedItemId: string;
  onSelectItem: (itemId: string) => void;
}) {
  return (
    <div className="industry-analysis-table-shell">
      <table className="industry-analysis-table">
        <thead>
          <tr>
            <th>상태</th>
            <th>12M</th>
            <th>6M</th>
            <th>3M</th>
            <th>1M</th>
            <th>5D</th>
            <th>판독</th>
          </tr>
        </thead>
        <tbody>
          {industryDecisionFlowSteps.map((step) => (
            <tr
              key={step.id}
              className={selectedItemId === step.id ? "is-active" : ""}
              onClick={() => onSelectItem(step.id)}
            >
              <td>
                <button type="button" className="industry-analysis-row-button">
                  {step.label}
                </button>
              </td>
              {step.metrics.map((metric) => (
                <td key={metric.label} className={metricTone(metric.excessValue) === "positive" ? "is-positive" : metricTone(metric.excessValue) === "negative" ? "is-negative" : ""}>
                  {metric.value}
                </td>
              ))}
              <td>{step.decision}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function IndustrySelectedStateGuide({ step }: { step: IndustryDecisionFlowStep }) {
  const metrics = buildIndustryGuideMetrics(step);
  const stockTypes = buildIndustryGuideStockTypes(step.label);

  return (
    <>
      <section className="industry-analysis-selected" aria-label={`${step.label} 흐름 예시`}>
        <div className="industry-analysis-selected-copy">
          <small>선택 상태</small>
          <strong>{step.label}</strong>
          <span>{buildIndustryGuideDescriptor(step.label)}</span>
          <p>{buildIndustryGuideSummary(step.label)}</p>
        </div>
        <div className="industry-analysis-selected-chart">
          <IndustryReturnFlowChart metrics={metrics} title={step.label} />
        </div>
      </section>

      <div className="industry-analysis-reading-strip">
        <div>
          <strong>산업 흐름</strong>
          <span>12M · 6M · 3M · 1M · 5D %p를 먼저 읽습니다.</span>
        </div>
        <div>
          <strong>개별 종목 비교</strong>
          <span>아래 표에서 상대 흐름 · 안정성 · 판단 · 보기를 이어서 봅니다.</span>
        </div>
      </div>

      <section className="industry-stock-preview-panel" aria-label="산업군 선택 후 개별 종목 유형">
        <div className="industry-stock-preview-head">
          <strong>개별 종목 유형</strong>
          <span>상대 흐름 · 안정성 · 판단을 이런 유형으로 읽습니다.</span>
        </div>
        <table className="industry-stock-type-table">
          <thead>
            <tr>
              <th>유형</th>
              <th>상대 흐름</th>
              <th>안정성</th>
              <th>판단</th>
              <th>읽는 법</th>
            </tr>
          </thead>
          <tbody>
            {stockTypes.map((item) => (
              <tr key={item.type}>
                <td data-label="유형">
                  <strong>{item.type}</strong>
                  <small>{step.label} 안에서 보이는 종목 성격</small>
                </td>
                <td data-label="상대 흐름">
                  <strong>{item.relativeFlow}</strong>
                  <small>산업 대비 기간별 차이</small>
                </td>
                <td data-label="안정성">
                  <strong>{item.stability}</strong>
                  <small>ATR · 거래량 · 거래대금</small>
                </td>
                <td data-label="판단">
                  <strong>{item.judgment}</strong>
                  <small>{buildIndustryGuideSummary(step.label)}</small>
                </td>
                <td data-label="읽는 법">
                  <strong>{item.note}</strong>
                  <small>실제 표에서는 상세로 이어서 확인합니다.</small>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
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
      <div className="methodology-industry-shell">
        <section className="industry-guide-picker" aria-label="산업군 상태">
          <div className="industry-guide-picker-head">
            <strong>산업 상태</strong>
            <span>상태를 고른 뒤 같은 흐름 안에서 종목을 이어서 비교합니다.</span>
          </div>
          <div className="filter-manual-list" aria-label="산업군 상태">
            <section className="filter-manual-group">
              <div className="filter-manual-buttons">
                {industryDecisionFlowSteps.map((step) => (
                  <button key={step.id} type="button" className={selectedItem.id === step.id ? "is-active" : ""} onClick={() => onSelectItem(step.id)}>
                    {step.label}
                  </button>
                ))}
              </div>
            </section>
          </div>
        </section>

        <section className="industry-analysis-panel" aria-live="polite">
          <IndustryStateSummaryTable selectedItemId={selectedItem.id} onSelectItem={onSelectItem} />
          <IndustrySelectedStateGuide step={selectedIndustryFlowStep} />
        </section>
      </div>
    </Panel>
  );
}

export function MethodologyPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const activeView = methodologyViewFromUrl(searchParams.get("view"));
  const isIndustryGuide = activeView === "industry";
  const selectedFilterParam = searchParams.get("filter");
  const [selectedItemId, setSelectedItemId] = useState(() => filterItemIdFromUrl(selectedFilterParam, activeView));
  const activeGuideGroups = isIndustryGuide ? [] : methodologyGuideGroupsByView[activeView];
  const activeFilterItems = isIndustryGuide ? industryTabManualItems : activeGuideGroups.flatMap((group) => group.items);
  const selectedItem = activeFilterItems.find((item) => item.id === selectedItemId) ?? activeFilterItems[0];
  const selectedFilterGroup = activeGuideGroups.find((group) => group.items.some((item) => item.id === selectedItem.id)) ?? null;
  const activeTitle = methodologyViewTitle(activeView);
  const activeWalkthrough = isIndustryGuide ? null : screenWalkthroughByView[activeView as MethodologyWalkthroughView];

  useEffect(() => {
    setSelectedItemId(filterItemIdFromUrl(selectedFilterParam, activeView));
  }, [activeView, selectedFilterParam]);

  const selectManualItem = (itemId: string) => {
    setSelectedItemId(itemId);
    const nextParams = new URLSearchParams();
    if (activeView === "industry") nextParams.set("view", "industry");
    else if (activeView !== "scanner") nextParams.set("view", activeView);
    nextParams.set("filter", itemId);
    setSearchParams(nextParams, { replace: false });
  };

  return (
    <div className="page-grid">
      <PageMeta
        title="이용안내 | K Stock"
        description="K Stock 종목검색, 시뮬레이션, RS, 산업군 이용안내."
      />

      <section className="page-intro methodology-intro">
        <div>
          {activeView !== "scanner" ? <p className="eyebrow">이용안내</p> : null}
          <h2>{activeTitle}</h2>
        </div>
      </section>

      <section className="shared-summary-strip" aria-label="공개 데이터 기준">
        <div className="shared-summary-line">
          <strong>데이터 범위</strong>
          <span>공개 스캔 스냅샷의 한국 주식과 공개 장기 리서치 자료</span>
        </div>
        <div className="shared-summary-line">
          <strong>갱신</strong>
          <span>종목검색 72시간 · 장기 리서치 7일 경과 시 지연 표시</span>
        </div>
        <div className="shared-summary-line">
          <strong>결측 처리</strong>
          <span>없는 값은 추정·0 대체 없이 항목 숨김</span>
        </div>
        <div className="shared-summary-line">
          <strong>점수 해석</strong>
          <span>스냅샷 내 비교·정렬값이며 매수·매도 판단이나 수익 확률이 아님</span>
        </div>
      </section>

      <MethodologyTabs active={activeView} />

      {isIndustryGuide ? (
        <IndustryMethodologyGuide selectedItem={selectedItem} onSelectItem={selectManualItem} />
      ) : (
        <>
      <Panel title={activeView === "scanner" ? "필터 설정" : `${activeTitle} 안내`} actions={<StatusBadge tone="info">{activeView === "scanner" ? "검색 기준" : "안내 기준"}</StatusBadge>}>
        {activeWalkthrough ? <MethodologyScreenWalkthrough guide={activeWalkthrough} /> : null}
        <div className="filter-manual-grid">
          <div className="filter-manual-list" aria-label="필터 항목">
            {activeGuideGroups.map((group) => (
              <section key={group.id} className="filter-manual-group">
                <strong>{group.title}</strong>
                <div className="filter-manual-buttons">
                  {group.items.map((item) => (
                    <button key={item.id} type="button" className={selectedItem.id === item.id ? "is-active" : ""} onClick={() => selectManualItem(item.id)}>
                      {item.label}
                    </button>
                  ))}
                </div>
              </section>
            ))}
          </div>

          <aside className="filter-detail-panel" aria-live="polite">
            <div className="filter-detail-head">
              <span>{selectedItem.badge}</span>
              <h3>{selectedItem.label}</h3>
              <p>{selectedItem.headline}</p>
            </div>
            {selectedFilterGroup?.subtitle ? (
              <div className="filter-detail-block">
                <strong>{selectedFilterGroup.title}</strong>
                <p>{selectedFilterGroup.subtitle}</p>
              </div>
            ) : null}
            {shouldShowFilterVisual(selectedItem) ? <MiniChart variant={selectedItem.chartVariant} label={selectedItem.label} /> : null}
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
        </>
      )}

    </div>
  );
}
