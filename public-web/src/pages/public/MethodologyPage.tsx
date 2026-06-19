import { useEffect, useState } from "react";
import { Link, useLocation, useSearchParams } from "react-router-dom";
import { PageMeta } from "../../app/PageMeta";
import { Panel } from "@shared/components/Panel";
import { StatusBadge } from "@shared/components/StatusBadge";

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
  label: string;
  question: string;
  decision: string;
  usage: string;
  caution: string;
  visualTitle: string;
  visualKind: "uptrend" | "turnaround" | "recovery" | "mixed" | "cooling" | "weak";
  metrics: Array<{
    label: string;
    value: string;
  }>;
};

type IndustryStockManualTab = {
  id: string;
  label: string;
  headline: string;
  decision: string;
  visualKind: "stock-score" | "stock-recovery" | "stock-industry" | "stock-liquidity";
  metrics: Array<{
    label: string;
    value: string;
  }>;
};

const industryTrendStateRows = [
  {
    label: "상승 추세",
    condition: "3M·6M·12M 동반 강세",
    focus: "종목 회복 80+ / 유동성·리스크 70+",
    risk: "변동성·낙폭 과대 제외",
  },
  {
    label: "전환 초입",
    condition: "3M 선행 회복",
    focus: "120일선 위 회복 선두",
    risk: "산업 전환 단독 강세 보류",
  },
  {
    label: "회복 진행",
    condition: "3M·6M 회복 동행",
    focus: "사용자 점수 + 종목 회복 동반 강세",
    risk: "유동성·리스크 약세 제외",
  },
  {
    label: "혼조 구간",
    condition: "업종 방향 혼재",
    focus: "종목 회복 상위 + 리스크 안정",
    risk: "산업 전환 단독 추종 제외",
  },
  {
    label: "과열 후 둔화",
    condition: "3M 둔화 / 6M·12M 강세",
    focus: "회복 점수 유지 + 낮은 리스크",
    risk: "단기 급등 뒤 낙폭·변동성 확대 제외",
  },
  {
    label: "약세 지속",
    condition: "3M·6M·12M 동반 약세",
    focus: "예외적 종목 회복 선행",
    risk: "산업 전환·종목 회복 동반 약세 보류",
  },
];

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
    combine: ["차트 유형", "시장 상대강도", "품질값"],
    avoid: ["종합 점수는 추천 확정값이 아닙니다.", "점수가 높아도 가격 위치와 거래량을 같이 봅니다."],
    chartVariant: "score",
  },
  {
    id: "numeric-rs",
    group: "수치 조건",
    label: "시장 상대강도",
    badge: "수치 조건",
    headline: "같은 시장 안에서 상대적으로 강한 흐름인지 보는 값입니다.",
    setting: "수치 조건에서 시장 상대강도를 고르고 >= 기준을 넣습니다.",
    chartExample: "시장 상대강도 70은 시장 평균보다 강한 쪽으로 분류된 후보입니다.",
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
    headline: "검색 결과 표의 시장 상대강도 열입니다.",
    setting: "결과 표에서 RS 헤더를 눌러 시장 상대강도 높은 순으로 정렬합니다.",
    chartExample: "RS가 높으면 같은 시장 안에서 상대적으로 강한 흐름으로 분류된 후보입니다.",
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
    chartExample: "시장 상대강도 >= 60은 시장 상대강도가 60 이상인 후보만 남깁니다.",
    startValues: [">= 60: 점수 필터 시작값.", ">= 1.2: 거래량 비율 시작값.", ">= 0: 이동평균선 위 후보."],
    combine: ["종합 필터값", "시장 상대강도", "거래량 비율"],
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
      "시장 상대강도 >= 60: 같은 시장 대비 강한 종목 우선.",
    ],
    combine: ["산업군", "종합 필터값", "시장 상대강도"],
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
    chartExample: "같은 산업군 안에서 시장 상대강도, 품질값, 거래량 비율이 같이 높은 종목을 앞쪽에 둡니다.",
    startValues: [
      "종합 필터값 >= 65: 산업군 내 상단 후보.",
      "거래량 비율 >= 1.2: 관심 증가 후보.",
      "차트 유형 점수 >= 60: 차트 유형 근거 확인.",
    ],
    combine: ["거래량 증가", "차트 유형 점수", "시장 상대강도"],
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
    setting: "산업군별로 시장 상대강도와 거래량 비율을 비교합니다.",
    chartExample: "한 산업군의 거래량이 줄고 다른 산업군의 거래량과 시장 상대강도가 올라오는 흐름입니다.",
    startValues: [
      "거래량 비율 >= 1.5: 관심 이동 후보.",
      "시장 상대강도 >= 55: 약한 산업군 제외.",
      "추세전환 시도: 초기 회복 후보.",
    ],
    combine: ["추세전환 시도", "거래량 증가", "시장 상대강도"],
    avoid: ["순환매는 사후 확인이 많습니다.", "단기 급등 산업군은 이격도 확대를 같이 봅니다."],
    chartVariant: "industry",
  },
];

const industryDecisionFlowSteps: IndustryDecisionFlowStep[] = [
  {
    id: "industry-uptrend",
    label: "상승 추세",
    question: "초과수익 동행",
    decision: "3M·6M·12M 동반 강세",
    usage: "최근 지속성 2/3 이상과 선두 비율 유지",
    caution: "단기 급등 뒤 변동성 확대",
    visualTitle: "우상향 흐름",
    visualKind: "uptrend",
    metrics: [
      { label: "3M", value: "+8.5%" },
      { label: "6M", value: "+12.4%" },
      { label: "12M", value: "+15.8%" },
    ],
  },
  {
    id: "industry-turnaround",
    label: "전환 초입",
    question: "단기 회복 시작",
    decision: "3M 양전환, 6M·12M 미확인",
    usage: "산업 전환 점수와 선두 종목 수 증가",
    caution: "3M 반등만 있는 단독 강세",
    visualTitle: "하락 후 회복 초입",
    visualKind: "turnaround",
    metrics: [
      { label: "3M", value: "+5.2%" },
      { label: "6M", value: "-1.5%" },
      { label: "12M", value: "-4.0%" },
    ],
  },
  {
    id: "industry-recovery",
    label: "회복 진행",
    question: "회복 확산",
    decision: "3M·6M 회복 동행",
    usage: "선두 비율과 선두 종목 수 확산",
    caution: "유동성·리스크 약한 종목 쏠림",
    visualTitle: "확산 흐름",
    visualKind: "recovery",
    metrics: [
      { label: "3M", value: "+6.8%" },
      { label: "6M", value: "+4.1%" },
      { label: "12M", value: "-1.2%" },
    ],
  },
  {
    id: "industry-mixed",
    label: "혼조 구간",
    question: "방향 혼재",
    decision: "기간별 초과수익 엇갈림",
    usage: "종목 회복과 리스크 안정성 중심 비교",
    caution: "산업 전환 단독 추종 제외",
    visualTitle: "엇갈린 흐름",
    visualKind: "mixed",
    metrics: [
      { label: "3M", value: "+2.6%" },
      { label: "6M", value: "-1.8%" },
      { label: "12M", value: "+3.1%" },
    ],
  },
  {
    id: "industry-cooling",
    label: "과열 후 둔화",
    question: "상승 뒤 둔화",
    decision: "3M 둔화, 6M·12M 잔존 강세",
    usage: "회복 점수 유지와 낮은 변동성",
    caution: "낙폭·변동성 확대",
    visualTitle: "고점 이후 둔화",
    visualKind: "cooling",
    metrics: [
      { label: "3M", value: "-0.9%" },
      { label: "6M", value: "+7.4%" },
      { label: "12M", value: "+12.6%" },
    ],
  },
  {
    id: "industry-weak",
    label: "약세 지속",
    question: "약한 흐름 유지",
    decision: "3M·6M·12M 동반 약세",
    usage: "예외적 회복 종목만 분리",
    caution: "산업 전환·종목 회복 동반 약세",
    visualTitle: "하락 지속",
    visualKind: "weak",
    metrics: [
      { label: "3M", value: "-2.4%" },
      { label: "6M", value: "-6.2%" },
      { label: "12M", value: "-9.1%" },
    ],
  },
];

const industryManualStockTabs: IndustryStockManualTab[] = [
  {
    id: "stock-score",
    label: "사용자 점수",
    headline: "종목 회복, 산업 전환, 유동성·리스크 합성",
    decision: "45/35/20 기본 가중치",
    visualKind: "stock-score",
    metrics: [
      { label: "사용자 점수", value: "88.6" },
      { label: "종목 회복", value: "82.1" },
      { label: "리스크", value: "74.4" },
    ],
  },
  {
    id: "stock-recovery",
    label: "종목 회복",
    headline: "120일선과 장기 회복 강도",
    decision: "종목 회복 80+",
    visualKind: "stock-recovery",
    metrics: [
      { label: "종목 회복", value: "80+" },
      { label: "120일선", value: "위" },
      { label: "상태", value: "회복" },
    ],
  },
  {
    id: "stock-industry",
    label: "산업 전환",
    headline: "소속 산업 흐름과 종목 회복 동행",
    decision: "산업 전환 단독 강세 제외",
    visualKind: "stock-industry",
    metrics: [
      { label: "산업 전환", value: "57.2" },
      { label: "최근 지속성", value: "2/3" },
      { label: "선두 비율", value: "27.6%" },
    ],
  },
  {
    id: "stock-liquidity",
    label: "유동성·리스크",
    headline: "변동성과 낙폭 안정성",
    decision: "낙폭·변동성 확대 제외",
    visualKind: "stock-liquidity",
    metrics: [
      { label: "변동성", value: "낮음" },
      { label: "6M 낙폭", value: "관리" },
      { label: "유동성", value: "확인" },
    ],
  },
];

const industryManualModes = [
  { id: "industry", label: "산업군" },
  { id: "stocks", label: "개별종목" },
] as const;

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
    setting: "점수 탭에서 기본을 선택합니다.",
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
    headline: "시장 상대강도 비중을 더 크게 보는 기준입니다.",
    setting: "점수 탭에서 RS 우선을 선택합니다.",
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
    setting: "점수 탭에서 차트 우선을 선택합니다.",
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
    setting: "점수 탭에서 안정형을 선택합니다.",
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
    setting: "점수 탭에서 직접 조정을 선택하고 슬라이더를 조정합니다.",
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
    subtitle: "점수 탭에서 결과 순서를 다시 봅니다.",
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
const filterGuideItems = filterGuideGroups.flatMap((group) => group.items);

function initialItemId(pathname: string) {
  if (pathname.includes("/industry")) return "industry-uptrend";
  if (pathname.includes("/terms")) return "industry-uptrend";
  return "resistance";
}

function filterItemIdFromUrl(value: string | null, pathname: string) {
  const availableItems = pathname.includes("/industry") ? industryTabManualItems : filterGuideItems;
  if (value && availableItems.some((item) => item.id === value)) return value;
  return initialItemId(pathname);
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

function MethodologyTabs({ active }: { active: "filters" | "industry" }) {
  return (
    <nav className="methodology-page-tabs" aria-label="이용안내 페이지">
      <Link className={active === "filters" ? "is-active" : ""} to="/methodology/filters">
        1. 검색 필터
      </Link>
      <Link className={active === "industry" ? "is-active" : ""} to="/methodology/industry">
        2. 산업군 탭
      </Link>
    </nav>
  );
}

function metricPercentValue(value: string) {
  const numeric = Number(value.replace("%", ""));
  return Number.isFinite(numeric) ? numeric : 0;
}

function IndustryDecisionFlowVisual({ step }: { step: IndustryDecisionFlowStep }) {
  const points = step.metrics.map((metric, index) => {
    const numericValue = metricPercentValue(metric.value);
    return {
      ...metric,
      x: 54 + index * 86,
      y: Math.max(24, Math.min(96, 70 - numericValue * 3)),
    };
  });
  const linePath = points.map((point, index) => `${index === 0 ? "M" : "L"}${point.x} ${point.y}`).join(" ");

  return (
    <div className={`industry-flow-visual industry-state-visual is-${step.visualKind}`} aria-label={`${step.label} 기준 그림`}>
      <div className="industry-flow-visual-head">
        <strong>{step.visualTitle}</strong>
        <span>{step.label}</span>
      </div>
      <svg viewBox="0 0 280 132" role="img" aria-label={`${step.label} 3M 6M 12M 흐름`}>
        <line className="industry-state-axis" x1="28" y1="70" x2="252" y2="70" />
        <path className="industry-state-guide-line" d="M54 100 L54 24 M140 100 L140 24 M226 100 L226 24" />
        <path className="industry-state-main-line" d={linePath} />
        {points.map((point) => (
          <g key={point.label}>
            <circle cx={point.x} cy={point.y} r="7" />
            <text x={point.x} y="116" textAnchor="middle">{point.label}</text>
            <text x={point.x} y={point.y - 12} textAnchor="middle">{point.value}</text>
          </g>
        ))}
      </svg>
    </div>
  );
}

function IndustryStockManualVisual({ tab }: { tab: IndustryStockManualTab }) {
  return (
    <div className={`industry-flow-visual industry-stock-axis-visual is-${tab.visualKind}`} aria-label={`${tab.label} 기준 그림`}>
      <div className="industry-flow-visual-head">
        <strong>{tab.label}</strong>
        <span>{tab.headline}</span>
      </div>
      <div className="industry-flow-stock-table">
        {tab.metrics.map((metric) => (
          <div key={metric.label}>
            <strong>{metric.label}</strong>
            <b>{metric.value}</b>
            <span>{tab.decision}</span>
          </div>
        ))}
      </div>
    </div>
  );
}

function IndustryStockLinkedManualVisual() {
  return (
    <div className="industry-stock-linked-panel" aria-label="산업군과 개별종목 연결 설명">
      <IndustryDecisionFlowVisual step={industryDecisionFlowSteps[1]} />
      <div className="industry-stock-linked-copy">
        <strong>산업군 상태를 먼저 고르고, 종목은 같은 산업 안에서 비교합니다.</strong>
        <p>
          산업군 탭은 흐름의 배경을 정하고, 개별종목은 그 산업 안에서 회복 강도와 리스크가 같이 맞는지 확인하는 단계입니다.
        </p>
      </div>
      <div className="industry-flow-stock-table">
        {industryManualStockTabs.map((tab) => (
          <div key={tab.id}>
            <strong>{tab.label}</strong>
            <b>{tab.metrics[0]?.value}</b>
            <span>{tab.headline}</span>
          </div>
        ))}
      </div>
    </div>
  );
}

function IndustryTrendStateSummary() {
  return (
    <div className="industry-ux-reading-guide" aria-label="산업 흐름 구간">
      <section>
        <div className="industry-ux-reading-head">
          <strong>산업 흐름 구간</strong>
          <span>초과수익 · 최근 흐름 · 상대순위</span>
        </div>
        <div className="industry-ux-flow-table">
          {industryTrendStateRows.map((row) => (
            <div key={row.label} className="industry-ux-flow-row">
              <strong>{row.label}</strong>
              <span>{row.condition}</span>
              <p>{row.focus}</p>
              <em>{row.risk}</em>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}

function IndustryMethodologyGuide({
  selectedItem,
  onSelectItem,
}: {
  selectedItem: FilterManualItem;
  onSelectItem: (itemId: string) => void;
}) {
  const [selectedIndustryManualMode, setSelectedIndustryManualMode] = useState<(typeof industryManualModes)[number]["id"]>("industry");
  const selectedIndustryFlowStep = industryDecisionFlowSteps.find((step) => step.id === selectedItem.id) ?? industryDecisionFlowSteps[0];
  const selectedIndustryFlowIndex = Math.max(0, industryDecisionFlowSteps.findIndex((step) => step.id === selectedIndustryFlowStep.id));

  return (
      <Panel title="산업군 흐름" actions={<StatusBadge tone="info">6구간</StatusBadge>}>
        <div className="methodology-industry-shell">
          <nav className="methodology-industry-mode-rail" aria-label="산업군 안내 모드">
            {industryManualModes.map((mode) => (
              <button
                key={mode.id}
                type="button"
                className={selectedIndustryManualMode === mode.id ? "is-active" : ""}
                onClick={() => setSelectedIndustryManualMode(mode.id)}
              >
                {mode.label}
              </button>
            ))}
          </nav>

          <div className="filter-manual-grid industry-tab-guide">
            <div className="filter-manual-list" aria-label={selectedIndustryManualMode === "industry" ? "산업군 흐름 단계" : "개별종목 기준"}>
            <section className="filter-manual-group">
              <div className="filter-manual-buttons">
                {selectedIndustryManualMode === "industry"
                  ? industryDecisionFlowSteps.map((step) => (
                      <button key={step.id} type="button" className={selectedItem.id === step.id ? "is-active" : ""} onClick={() => onSelectItem(step.id)}>
                        {step.label}
                      </button>
                    ))
                  : (
                      <div className="industry-stock-link-note">
                        <strong>산업군 선택 후 종목 비교</strong>
                        <span>네 축을 한 번에 보고, 산업 흐름과 맞는 종목만 분리합니다.</span>
                      </div>
                    )}
              </div>
            </section>
          </div>

          <aside className="filter-detail-panel industry-tab-detail" aria-live="polite">
            <div className="filter-detail-head">
              <span>{selectedIndustryManualMode === "industry" ? "산업군 흐름" : "개별종목"}</span>
              <h3>{selectedIndustryManualMode === "industry" ? selectedIndustryFlowStep.label : "산업군과 연결해서 보기"}</h3>
              <p>
                {selectedIndustryManualMode === "industry"
                  ? selectedIndustryFlowStep.decision
                  : "개별종목은 별도 탭으로 나누기보다, 선택한 산업군 안에서 네 축을 같이 비교합니다."}
              </p>
            </div>

            {selectedIndustryManualMode === "industry" ? (
              <>
                <div className="industry-flow-steps">
                  <section className="industry-flow-step industry-flow-step-selected is-active">
                    <div className="industry-flow-step-copy">
                      <span>{selectedIndustryFlowIndex + 1}</span>
                      <h4>{selectedIndustryFlowStep.label}</h4>
                      <strong>{selectedIndustryFlowStep.question}</strong>
                      <div className="industry-flow-usage-grid">
                        <div>
                          <b>기준</b>
                          <p>{selectedIndustryFlowStep.decision}</p>
                        </div>
                        <div>
                          <b>확인</b>
                          <p>{selectedIndustryFlowStep.usage}</p>
                        </div>
                        <div>
                          <b>제외</b>
                          <p>{selectedIndustryFlowStep.caution}</p>
                        </div>
                      </div>
                    </div>
                    <IndustryDecisionFlowVisual step={selectedIndustryFlowStep} />
                  </section>
                </div>
              </>
            ) : (
              <div className="industry-stock-manual-panel">
                <IndustryStockLinkedManualVisual />
                <div className="industry-flow-usage-grid">
                  <div>
                    <b>1. 산업군</b>
                    <p>상승 추세, 전환 초입, 회복 진행처럼 먼저 산업 흐름 구간을 고릅니다.</p>
                  </div>
                  <div>
                    <b>2. 종목</b>
                    <p>같은 산업 안에서 사용자 점수, 종목 회복, 산업 전환, 유동성·리스크를 같이 봅니다.</p>
                  </div>
                  <div>
                    <b>3. 제외</b>
                    <p>산업만 강하거나 종목만 강한 단독 신호는 분리해서 봅니다.</p>
                  </div>
                </div>
              </div>
            )}
          </aside>
          </div>
        </div>
      </Panel>
  );
}

export function MethodologyPage() {
  const { pathname } = useLocation();
  const isIndustryGuide = pathname.includes("/industry");
  const [searchParams, setSearchParams] = useSearchParams();
  const selectedFilterParam = searchParams.get("filter");
  const [selectedItemId, setSelectedItemId] = useState(() => filterItemIdFromUrl(selectedFilterParam, pathname));
  const activeFilterItems = isIndustryGuide ? industryTabManualItems : filterGuideItems;
  const selectedItem = activeFilterItems.find((item) => item.id === selectedItemId) ?? activeFilterItems[0];

  useEffect(() => {
    setSelectedItemId(filterItemIdFromUrl(selectedFilterParam, pathname));
  }, [pathname, selectedFilterParam]);

  const selectManualItem = (itemId: string) => {
    setSelectedItemId(itemId);
    setSearchParams({ filter: itemId }, { replace: false });
  };

  return (
    <div className="page-grid">
      <PageMeta
        title="이용안내 | K Stock"
        description="K Stock 필터 안내, 산업군 안내, 비교 기준."
      />

      <section className="page-intro methodology-intro">
        <div>
          {isIndustryGuide ? <p className="eyebrow">이용안내</p> : null}
          <h2>{isIndustryGuide ? "산업군 안내" : "이용안내"}</h2>
        </div>
      </section>

      <MethodologyTabs active={isIndustryGuide ? "industry" : "filters"} />

      {isIndustryGuide ? (
        <IndustryMethodologyGuide selectedItem={selectedItem} onSelectItem={selectManualItem} />
      ) : (
        <>
      <Panel title="필터 설정" actions={<StatusBadge tone="info">검색 기준</StatusBadge>}>
        <div className="filter-manual-grid">
          <div className="filter-manual-list" aria-label="필터 항목">
            {filterGuideGroups.map((group) => (
              <section key={group.id} className="filter-manual-group">
                <div>
                  <strong>{group.title}</strong>
                  <span>{group.subtitle}</span>
                </div>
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
