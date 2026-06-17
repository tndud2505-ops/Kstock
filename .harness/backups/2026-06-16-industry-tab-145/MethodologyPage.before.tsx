import { useEffect, useState } from "react";
import { Link, useLocation, useSearchParams } from "react-router-dom";
import { PageMeta } from "../app/PageMeta";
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
      "차트 상태값 60 이상: 저항대 근접 후보를 넓게 봅니다.",
      "차트 상태값 70 이상: 저항대 근처라는 근거가 더 뚜렷한 후보만 봅니다.",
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
      "차트 상태값 60 이상: 박스권이라는 분류가 뚜렷한 후보를 봅니다.",
    ],
    combine: ["박스권 상단 근접", "거래량 증가"],
    avoid: ["박스권은 방향성이 약한 구간입니다.", "상단 근접만 보고 돌파로 단정하지 않습니다."],
    chartVariant: "box",
  },
];

const conditionItems: FilterManualItem[] = [
  {
    id: "gap",
    group: "동시 차트 조건",
    label: "이격도 확대",
    badge: "동시 조건",
    headline: "가격이 20일선 또는 60일선에서 많이 벌어진 보조 조건입니다.",
    setting: "동시 차트 조건에서 이격도 확대를 켜거나, 필터값 조건에서 20일선 거리/60일선 거리를 직접 넣습니다.",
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
    id: "volume",
    group: "동시 차트 조건",
    label: "거래량 증가",
    badge: "동시 조건",
    headline: "최근 거래량이 평소보다 늘어난 보조 조건입니다.",
    setting: "동시 차트 조건에서 거래량 증가를 켜거나, 필터값 조건에서 거래량 비율을 직접 넣습니다.",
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
  {
    id: "volatility",
    group: "동시 차트 조건",
    label: "변동성 확대",
    badge: "동시 조건",
    headline: "ATR 기준으로 최근 가격 흔들림이 커진 보조 조건입니다.",
    setting: "동시 차트 조건에서 변동성 확대를 켜거나, 필터값 조건에서 ATR을 직접 넣습니다.",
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
    id: "box-top",
    group: "동시 차트 조건",
    label: "박스권 상단 근접",
    badge: "동시 조건",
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
];

const numericItems: FilterManualItem[] = [
  {
    id: "score",
    group: "필터값 조건",
    label: "차트 상태값",
    badge: "숫자 조건",
    headline: "선택한 차트 유형이 얼마나 뚜렷한지 보는 사이트 내부 점수입니다.",
    setting: "필터 종류에서 필터값 조건을 고르고, 항목을 차트 상태값으로 둔 뒤 기준값을 넣습니다.",
    chartExample: "저항대 근접을 골랐는데 차트 상태값이 높으면 그 모양으로 분류한 근거가 더 뚜렷합니다.",
    startValues: [
      ">= 60: 후보를 넓게 압축합니다.",
      ">= 70: 더 뚜렷한 후보만 봅니다.",
      "< 50: 차트 유형이 애매할 수 있어 상세 화면 확인이 필요합니다.",
    ],
    combine: ["차트 유형", "거래량 증가", "20일선 거리"],
    avoid: ["점수는 매수 점수가 아닙니다.", "차트 상태값만 단독으로 쓰지 말고 가격 위치와 거래량을 같이 봅니다."],
    chartVariant: "score",
  },
  {
    id: "ma-distance",
    group: "필터값 조건",
    label: "20일선/60일선 거리",
    badge: "숫자 조건",
    headline: "현재 가격이 이동평균선에서 몇 퍼센트 떨어져 있는지 보는 값입니다.",
    setting: "필터값 조건에서 20일선 거리 또는 60일선 거리를 고르고 >=, <= 기준을 넣습니다.",
    chartExample: "20일선 거리 +5는 현재가가 20일선보다 5% 위, -3은 3% 아래라는 뜻입니다.",
    startValues: [
      "20일선 거리 -3~+3: 이동평균선 근처 후보입니다.",
      "20일선 거리 +10 이상: 단기 이격 확대 후보입니다.",
      "60일선 거리 0 이상: 중기 이동평균선 위 후보입니다.",
    ],
    combine: ["눌림목", "이격도 확대", "상승 추세 채널"],
    avoid: ["20일선은 단기, 60일선은 중기 기준으로 봅니다.", "이동평균선은 후행 지표라 단독 판단에 쓰지 않습니다."],
    chartVariant: "gap",
  },
  {
    id: "ma120",
    group: "필터값 조건",
    label: "120일선",
    badge: "숫자 조건",
    headline: "현재 가격과 장기 기준선의 위치를 함께 보려는 필터입니다.",
    setting: "필터값 조건에서 120일선을 고르고 기준 가격대를 직접 넣습니다.",
    chartExample: "120일선 9,200원은 최근 장기 평균 가격대가 그 부근에 있다는 뜻입니다.",
    startValues: [
      "120일선은 장기 추세 확인용 기준선으로 먼저 봅니다.",
      "현재가와 120일선을 함께 보면 장기 기준선 위/아래 위치를 빠르게 확인할 수 있습니다.",
      "20일선, 60일선 거리와 같이 보면 단기·중기·장기 위치를 한 번에 비교하기 쉽습니다.",
    ],
    combine: ["20일선/60일선 거리", "상승 추세 채널", "추세전환 시도"],
    avoid: ["120일선만으로 매수/매도 판단을 확정하지 않습니다.", "장기 기준선은 반응이 느리므로 단기 급등락 해석과는 분리해서 봅니다."],
    chartVariant: "gap",
  },
  {
    id: "pull-rebound",
    group: "필터값 조건",
    label: "눌림폭/반등폭",
    badge: "숫자 조건",
    headline: "최근 고점에서 얼마나 내려왔는지, 최근 저점에서 얼마나 올라왔는지 보는 값입니다.",
    setting: "눌림목은 눌림폭을, 추세전환 시도는 반등폭을 먼저 봅니다.",
    chartExample: "최근 20일 고점 대비 8% 내려오면 눌림폭 8, 최근 저점 대비 6% 오르면 반등폭 6입니다.",
    startValues: [
      "눌림폭 3-12: 눌림목 후보를 찾을 때 시작하기 좋습니다.",
      "눌림폭 15 이상: 조정이 깊어 하락 전환 가능성을 같이 봅니다.",
      "반등폭 5 이상: 저점 회복이 시작된 후보를 봅니다.",
    ],
    combine: ["눌림목", "추세전환 시도", "20일선 거리"],
    avoid: ["눌림폭이 크다고 저점이라는 뜻은 아닙니다.", "반등폭이 크면 이미 많이 오른 후보일 수 있습니다."],
    chartVariant: "pullback",
  },
  {
    id: "atr",
    group: "필터값 조건",
    label: "ATR",
    badge: "숫자 조건",
    headline: "최근 가격 변동폭을 퍼센트 기준으로 보는 변동성 지표입니다.",
    setting: "필터값 조건에서 ATR을 고르고, 안정적인 후보는 <=, 큰 흔들림 후보는 >=로 설정합니다.",
    chartExample: "ATR 3.5는 하루 단위 평균 변동폭이 커진 후보로 보며, 방향은 따로 말하지 않습니다.",
    startValues: [
      "ATR <= 3.0: 눌림목이나 안정적 후보를 볼 때 씁니다.",
      "ATR >= 3.5: 변동성 확대 후보를 따로 봅니다.",
      "ATR >= 4.0: 큰 흔들림 후보라 상세 차트를 꼭 확인합니다.",
    ],
    combine: ["변동성 확대", "거래량 증가", "하락 경고값"],
    avoid: ["ATR은 좋은 값 하나가 없습니다.", "가격대와 업종이 다른 종목끼리 단순 비교하지 않습니다."],
    chartVariant: "volatility",
  },
];

const compareItems: FilterManualItem[] = [
  {
    id: "compare-score",
    group: "비교 조건",
    label: "점수끼리 비교",
    badge: "비교 조건",
    headline: "성격이 비슷한 점수 항목끼리만 비교합니다.",
    setting: "비교 조건에서 왼쪽과 비교 항목을 모두 점수 계열로 고릅니다.",
    chartExample: "예: 상대위치값 >= 차트 상태값. 상대적으로 강한데 차트 모양도 받쳐주는지 확인합니다.",
    startValues: ["종합 필터값, 상대위치값, 품질값, 차트 상태값, 유사도를 서로 비교합니다.", "상단/하단/범위 밖 값은 서로 같은 경고 계열로 비교합니다."],
    combine: ["차트 유형", "필터값 조건"],
    avoid: ["ATR >= ATR 같은 자기비교는 화면에서 제외했습니다.", "ATR과 거래량 비율은 비교조건보다 직접 필터값 조건으로 쓰는 편이 낫습니다."],
    chartVariant: "score",
  },
  {
    id: "compare-distance",
    group: "비교 조건",
    label: "거리/흐름끼리 비교",
    badge: "비교 조건",
    headline: "이동평균 거리끼리, 가격 흐름끼리만 비교합니다.",
    setting: "20일선 거리는 60일선 거리와, 눌림폭은 반등폭과 비교합니다.",
    chartExample: "예: 20일선 거리 >= 60일선 거리. 단기 위치가 중기 위치보다 더 강한지 봅니다.",
    startValues: ["20일선 거리 vs 60일선 거리", "눌림폭 vs 반등폭"],
    combine: ["상승 추세 채널", "눌림목", "추세전환 시도"],
    avoid: ["서로 단위가 다른 값은 비교하지 않습니다.", "비교 결과는 후보 정렬용이지 매수/매도 조건이 아닙니다."],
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
    setting: "분류에서 산업군을 고르고, 정렬은 종합 필터값 또는 상대위치값을 둡니다.",
    chartExample: "반도체, 금융, 전력기기처럼 같은 분야 종목을 한 묶음으로 비교합니다.",
    startValues: [
      "종합 필터값 >= 60: 산업군 안에서 상위 후보 압축.",
      "상대위치값 >= 60: 같은 시장 대비 강한 종목 우선.",
      "업데이트순: 최근 스냅샷 우선.",
    ],
    combine: ["분류", "종합 필터값", "상대위치값"],
    avoid: ["산업군 강세는 개별 종목 확정 신호가 아닙니다.", "산업군 안에서도 대장주와 후발주는 따로 봅니다."],
    chartVariant: "industry",
  },
  {
    id: "industry-leader",
    group: "산업군",
    label: "대표 종목",
    badge: "산업군",
    headline: "산업군 안에서 점수와 거래 활동이 먼저 올라오는 종목입니다.",
    setting: "분류 선택 뒤 정렬을 종합 필터값 또는 거래량 비율로 둡니다.",
    chartExample: "같은 산업군 안에서 상대위치값, 품질값, 거래량 비율이 같이 높은 종목을 앞쪽에 둡니다.",
    startValues: [
      "종합 필터값 >= 65: 산업군 내 상단 후보.",
      "거래량 비율 >= 1.2: 관심 증가 후보.",
      "차트 상태값 >= 60: 차트 유형 근거 확인.",
    ],
    combine: ["거래량 증가", "차트 상태값", "상대위치값"],
    avoid: ["대표 종목은 매수 대상 확정이 아닙니다.", "뉴스성 거래량 급증은 상세 차트에서 분리합니다."],
    chartVariant: "industry",
  },
  {
    id: "industry-pullback",
    group: "산업군",
    label: "산업군 눌림",
    badge: "산업군",
    headline: "강한 산업군 안에서 단기 조정 구간의 종목을 분리합니다.",
    setting: "분류 선택 뒤 차트 유형 눌림목, 눌림폭, ATR 조건을 같이 둡니다.",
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
    setting: "분류별로 상대위치값, 거래량 비율, 업데이트순을 비교합니다.",
    chartExample: "한 산업군의 거래량이 줄고 다른 산업군의 거래량과 상대위치값이 올라오는 흐름입니다.",
    startValues: [
      "거래량 비율 >= 1.5: 관심 이동 후보.",
      "상대위치값 >= 55: 약한 산업군 제외.",
      "추세전환 시도: 초기 회복 후보.",
    ],
    combine: ["추세전환 시도", "거래량 증가", "상대위치값"],
    avoid: ["순환매는 사후 확인이 많습니다.", "단기 급등 산업군은 이격도 확대를 같이 봅니다."],
    chartVariant: "industry",
  },
];

const recommendedItems: FilterManualItem[] = [
  {
    id: "combo-pullback",
    group: "추천 조합",
    label: "눌림목 후보",
    badge: "추천 조합",
    headline: "상승 흐름 안에서 단기 조정을 거친 후보입니다.",
    setting: "차트 유형 눌림목 + 눌림폭 3-12 + 20일선 거리 -2~+4 + ATR <= 3.0",
    chartExample: "최근 고점에서 쉬어가며 20일선 근처에서 버티는 흐름입니다.",
    startValues: ["눌림폭 3-12", "20일선 거리 -2~+4", "ATR <= 3.0"],
    combine: ["눌림목", "20일선 거리", "ATR"],
    avoid: ["눌림목은 매수 신호가 아닙니다.", "60일선 이탈 여부를 같이 봅니다."],
    chartVariant: "pullback",
  },
  {
    id: "combo-resistance",
    group: "추천 조합",
    label: "저항대 근처 후보",
    badge: "추천 조합",
    headline: "박스 상단이나 전고점 근처에 접근한 후보입니다.",
    setting: "차트 유형 저항대 근접 + 거래량 비율 >= 1.2 + 이격도 확대 여부 확인",
    chartExample: "가격이 위쪽 저항 영역에 가까워지고 거래량이 늘어난 흐름입니다.",
    startValues: ["차트 상태값 >= 60", "거래량 비율 >= 1.2", "20일선 거리 <= 10"],
    combine: ["저항대 근접", "거래량 증가", "이격도 확대"],
    avoid: ["저항대 근접은 돌파 확정이 아닙니다.", "이격이 크면 추격 위험을 따로 봅니다."],
    chartVariant: "resistance",
  },
  {
    id: "combo-overheat",
    group: "추천 조합",
    label: "과열 후보 제외",
    badge: "추천 조합",
    headline: "단기 이격과 변동성이 큰 후보를 줄이는 조합입니다.",
    setting: "필터값 조건 20일선 거리 <= 10 + ATR <= 3.5",
    chartExample: "이동평균선에서 너무 멀리 벌어진 후보를 제외합니다.",
    startValues: ["20일선 거리 <= 10", "60일선 거리 <= 18", "ATR <= 3.5"],
    combine: ["20일선 거리", "60일선 거리", "ATR"],
    avoid: ["과열 제외는 상승 종목 전체 제외가 아닙니다.", "강한 추세 종목도 같이 줄어들 수 있습니다."],
    chartVariant: "gap",
  },
  {
    id: "combo-volatility",
    group: "추천 조합",
    label: "변동성 큰 후보",
    badge: "추천 조합",
    headline: "가격 흔들림이 큰 후보를 따로 분리합니다.",
    setting: "동시 차트 조건 변동성 확대 또는 필터값 조건 ATR >= 3.5",
    chartExample: "짧은 기간의 고저폭이 평소보다 커진 흐름입니다.",
    startValues: ["ATR >= 3.5", "거래량 비율 >= 1.2", "차트 상태값 >= 60"],
    combine: ["변동성 확대", "거래량 증가", "차트 상태값"],
    avoid: ["ATR은 방향 지표가 아닙니다.", "급등락 후보는 상세 차트 확인이 필요합니다."],
    chartVariant: "volatility",
  },
  {
    id: "combo-turn",
    group: "추천 조합",
    label: "추세전환 확인",
    badge: "추천 조합",
    headline: "약한 흐름 뒤 단기 회복을 시도하는 후보입니다.",
    setting: "차트 유형 추세전환 시도 + 반등폭 >= 5 + 거래량 비율 >= 1.2",
    chartExample: "저점에서 반등하며 단기 이동평균 회복을 시도하는 흐름입니다.",
    startValues: ["반등폭 >= 5", "20일선 거리 -3~+3", "거래량 비율 >= 1.2"],
    combine: ["추세전환 시도", "반등폭", "거래량 증가"],
    avoid: ["전환 시도는 추세 확정이 아닙니다.", "변동성 확대가 크면 급반등 후보와 구분합니다."],
    chartVariant: "turn",
  },
  {
    id: "combo-channel",
    group: "추천 조합",
    label: "상승 채널 유지",
    badge: "추천 조합",
    headline: "우상향 범위 안에서 흐름을 유지하는 후보입니다.",
    setting: "차트 유형 상승 추세 채널 + 20일선 거리 0~8 + 60일선 거리 >= 0",
    chartExample: "고점과 저점이 함께 높아지는 흐름입니다.",
    startValues: ["20일선 거리 0~8", "60일선 거리 >= 0", "ATR < 3.8"],
    combine: ["상승 추세 채널", "20일선 거리", "60일선 거리"],
    avoid: ["채널 상단은 추격 위험이 커질 수 있습니다.", "채널은 정확한 선보다 범위로 봅니다."],
    chartVariant: "channel",
  },
  {
    id: "combo-box-top",
    group: "추천 조합",
    label: "박스권 상단",
    badge: "추천 조합",
    headline: "횡보 범위의 위쪽 구간에 가까운 후보입니다.",
    setting: "차트 유형 박스권/횡보 + 동시 차트 조건 박스권 상단 근접 + 거래량 비율 >= 1.2",
    chartExample: "상단과 하단 범위 안에서 움직이다가 위쪽 구간에 가까워진 흐름입니다.",
    startValues: ["박스권 상단 근접", "거래량 비율 >= 1.2", "차트 상태값 >= 60"],
    combine: ["박스권/횡보", "박스권 상단 근접", "거래량 증가"],
    avoid: ["박스 상단은 돌파 확정이 아닙니다.", "상단 저항 여부를 같이 봅니다."],
    chartVariant: "box",
  },
  {
    id: "combo-low-atr-pullback",
    group: "추천 조합",
    label: "저변동성 눌림",
    badge: "추천 조합",
    headline: "흔들림이 크지 않은 눌림목 후보입니다.",
    setting: "차트 유형 눌림목 + ATR <= 2.0 + 20일선 거리 -2~+3",
    chartExample: "가격이 쉬어가지만 고저폭이 크게 벌어지지 않은 흐름입니다.",
    startValues: ["ATR <= 2.0", "20일선 거리 -2~+3", "눌림폭 3-12"],
    combine: ["눌림목", "ATR", "20일선 거리"],
    avoid: ["저변동성은 거래 부진과 구분합니다.", "거래량이 너무 작으면 후보 해석을 낮춥니다."],
    chartVariant: "pullback",
  },
  {
    id: "combo-midline",
    group: "추천 조합",
    label: "중기선 위 후보",
    badge: "추천 조합",
    headline: "60일선 위에서 단기 위치가 안정적인 후보입니다.",
    setting: "60일선 거리 >= 0 + 20일선 거리 -3~+8 + 차트 상태값 >= 60",
    chartExample: "중기 이동평균 위에서 단기 이동평균 근처를 유지하는 흐름입니다.",
    startValues: ["60일선 거리 >= 0", "20일선 거리 -3~+8", "차트 상태값 >= 60"],
    combine: ["60일선 거리", "20일선 거리", "차트 상태값"],
    avoid: ["이동평균 위 위치는 수익 보장이 아닙니다.", "이격이 크면 과열 여부를 같이 봅니다."],
    chartVariant: "gap",
  },
  {
    id: "combo-volume",
    group: "추천 조합",
    label: "거래량 동반",
    badge: "추천 조합",
    headline: "차트 상태와 거래 활동이 같이 커진 후보입니다.",
    setting: "동시 차트 조건 거래량 증가 + 거래량 비율 >= 1.5 + 차트 상태값 >= 60",
    chartExample: "가격 흐름과 함께 거래량 막대가 평소보다 커진 흐름입니다.",
    startValues: ["거래량 비율 >= 1.5", "차트 상태값 >= 60", "20일선 거리 <= 10"],
    combine: ["거래량 증가", "차트 상태값", "이격도 확대"],
    avoid: ["거래량 증가는 방향을 보장하지 않습니다.", "뉴스성 급증은 별도로 확인합니다."],
    chartVariant: "volume",
  },
  {
    id: "combo-industry-top",
    group: "추천 조합",
    label: "산업군 상위",
    badge: "추천 조합",
    headline: "같은 산업군 안에서 점수와 상대위치가 높은 후보입니다.",
    setting: "분류 선택 + 종합 필터값 >= 60 + 상대위치값 >= 60",
    chartExample: "산업군 안에서 상단에 위치한 종목을 먼저 분리합니다.",
    startValues: ["종합 필터값 >= 60", "상대위치값 >= 60", "업데이트순 최근"],
    combine: ["산업군", "종합 필터값", "상대위치값"],
    avoid: ["산업군 상위는 개별 종목 확정 신호가 아닙니다.", "대장주와 후발주는 따로 봅니다."],
    chartVariant: "industry",
  },
  {
    id: "combo-industry-leader",
    group: "추천 조합",
    label: "산업군 대표 종목",
    badge: "추천 조합",
    headline: "산업군 안에서 점수와 거래 활동이 앞선 후보입니다.",
    setting: "분류 선택 + 종합 필터값 >= 65 + 거래량 비율 >= 1.2",
    chartExample: "같은 산업군 안에서 상대위치값과 거래량 비율이 함께 높은 흐름입니다.",
    startValues: ["종합 필터값 >= 65", "거래량 비율 >= 1.2", "차트 상태값 >= 60"],
    combine: ["산업군", "거래량 증가", "상대위치값"],
    avoid: ["대표 종목은 매수 대상 확정이 아닙니다.", "거래량 급증은 뉴스성 움직임과 분리합니다."],
    chartVariant: "industry",
  },
  {
    id: "combo-industry-pullback",
    group: "추천 조합",
    label: "산업군 눌림",
    badge: "추천 조합",
    headline: "강한 산업군 안에서 쉬어가는 개별 종목 후보입니다.",
    setting: "분류 선택 + 차트 유형 눌림목 + 눌림폭 3-12 + ATR <= 3.0",
    chartExample: "산업군 흐름은 유지되지만 개별 종목이 20일선 근처까지 조정받은 흐름입니다.",
    startValues: ["눌림폭 3-12", "20일선 거리 -2~+4", "ATR <= 3.0"],
    combine: ["산업군", "눌림목", "ATR"],
    avoid: ["산업군 전체 약세와 구분합니다.", "60일선 이탈 종목은 중기 흐름을 다시 봅니다."],
    chartVariant: "industry",
  },
  {
    id: "combo-rotation",
    group: "추천 조합",
    label: "순환매 후보",
    badge: "추천 조합",
    headline: "관심이 다른 산업군으로 이동하는 흐름의 후보입니다.",
    setting: "분류별 비교 + 거래량 비율 >= 1.5 + 추세전환 시도",
    chartExample: "다른 산업군의 거래량과 상대위치값이 올라오는 흐름입니다.",
    startValues: ["거래량 비율 >= 1.5", "상대위치값 >= 55", "추세전환 시도"],
    combine: ["산업군", "거래량 증가", "추세전환 시도"],
    avoid: ["순환매는 사후 확인이 많습니다.", "단기 급등 산업군은 이격도 확대를 같이 봅니다."],
    chartVariant: "industry",
  },
];

const filterGroups: FilterManualGroup[] = [
  {
    id: "chart-types",
    title: "차트 유형",
    subtitle: "차트 모양은 한 번에 1개만 선택합니다.",
    items: chartTypeItems,
  },
  {
    id: "conditions",
    title: "동시 차트 조건",
    subtitle: "보조 조건은 여러 개를 같이 켤 수 있습니다.",
    items: conditionItems,
  },
  {
    id: "numeric",
    title: "필터값 조건",
    subtitle: "숫자를 직접 넣어 후보를 좁힙니다.",
    items: numericItems,
  },
  {
    id: "compare",
    title: "비교 조건",
    subtitle: "서로 비교 가능한 값끼리만 묶습니다.",
    items: compareItems,
  },
  {
    id: "recommended",
    title: "추천 조합",
    subtitle: "자주 쓰는 조건 묶음입니다.",
    items: recommendedItems,
  },
  {
    id: "industry",
    title: "산업군",
    subtitle: "같은 업종 묶음 안에서 비교합니다.",
    items: industryItems,
  },
];

const allFilterItems = filterGroups.flatMap((group) => group.items);

function initialItemId(pathname: string) {
  if (pathname.includes("/terms")) return "industry-flow";
  return "resistance";
}

function filterItemIdFromUrl(value: string | null, pathname: string) {
  if (value && allFilterItems.some((item) => item.id === value)) return value;
  return initialItemId(pathname);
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
    <svg className="filter-mini-chart" viewBox="0 0 160 100" role="img" aria-label={`${label} 미니 차트`}>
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
      {variant === "industry" ? (
        <g className="chart-volume-bars">
          <rect x="20" y="67" width="18" height="22" />
          <rect x="52" y="50" width="18" height="39" />
          <rect x="84" y="31" width="18" height="58" />
          <rect x="116" y="43" width="18" height="46" />
        </g>
      ) : (
        <path className="chart-price-line" d={paths[variant]} />
      )}
    </svg>
  );
}

function MethodologyTabs({ active }: { active: "filters" | "industry" }) {
  return (
    <nav className="methodology-page-tabs" aria-label="이용안내 페이지">
      <Link className={active === "filters" ? "is-active" : ""} to="/methodology/filters">
        1. 필터 안내
      </Link>
      <Link className={active === "industry" ? "is-active" : ""} to="/methodology/industry">
        2. 산업군 안내
      </Link>
    </nav>
  );
}

function IndustryGuideVisual() {
  const bars = [
    { label: "기술 하드웨어", value: 12.4, width: "92%" },
    { label: "디지털 플랫폼", value: 8.7, width: "72%" },
    { label: "헬스케어", value: 5.1, width: "54%" },
    { label: "소재", value: 2.8, width: "38%" },
  ];

  return (
    <div className="industry-guide-visual" aria-label="산업군 탭 사용 예시">
      <div className="industry-guide-browser">
        <div className="industry-guide-browser-top">
          <span />
          <span />
          <span />
          <strong>산업군</strong>
        </div>
        <div className="industry-guide-browser-toolbar">
          <span>검색</span>
          <b>전체 산업군 18</b>
          <b>최근 3개월 기준</b>
        </div>
        <div className="industry-guide-screen">
          <section className="industry-guide-chart">
            <div className="industry-guide-screen-title">
              <strong>최근 3개월 산업군 회복률</strong>
              <span>높은 순</span>
            </div>
            <div className="industry-guide-bars">
              {bars.map((bar) => (
                <div key={bar.label} className="industry-guide-bar-row">
                  <span>{bar.label}</span>
                  <div>
                    <i style={{ width: bar.width }} />
                  </div>
                  <b>{bar.value.toFixed(1)}%</b>
                </div>
              ))}
            </div>
          </section>

          <aside className="industry-guide-summary-card">
            <span>선택 산업군</span>
            <strong>기술 하드웨어</strong>
            <dl>
              <div>
                <dt>후보 수</dt>
                <dd>24</dd>
              </div>
              <div>
                <dt>3개월 평균</dt>
                <dd>+12.4%</dd>
              </div>
              <div>
                <dt>플러스 비율</dt>
                <dd>71%</dd>
              </div>
              <div>
                <dt>데이터 신뢰도</dt>
                <dd>양호</dd>
              </div>
            </dl>
          </aside>

          <section className="industry-guide-stock-list">
            <div className="industry-guide-screen-title">
              <strong>선택 산업군 대표 종목</strong>
              <span>흐름 확인</span>
            </div>
            <div className="industry-guide-stock-row">
              <b>반도체 장비 A</b>
              <span>3개월 +18.2%</span>
              <em>semicon_equipment</em>
            </div>
            <div className="industry-guide-stock-row">
              <b>디스플레이 소재 B</b>
              <span>3개월 +11.6%</span>
              <em>display</em>
            </div>
          </section>
        </div>
      </div>

      <ol className="industry-guide-visual-legend">
        <li>
          <strong>1. 그래프</strong>
          <span>어느 산업군이 먼저 회복되는지 비교</span>
        </li>
        <li>
          <strong>2. 요약</strong>
          <span>선택 산업군의 후보 수와 평균 흐름 확인</span>
        </li>
        <li>
          <strong>3. 대표 종목</strong>
          <span>그 흐름을 끌고 있는 종목으로 좁히기</span>
        </li>
      </ol>
    </div>
  );
}

function IndustryMethodologyGuide() {
  return (
    <>
      <Panel title="산업군 탭 구조" actions={<StatusBadge tone="info">그림 예시</StatusBadge>}>
        <IndustryGuideVisual />
      </Panel>

      <Panel title="산업군 탭에서 먼저 볼 것" actions={<StatusBadge tone="info">관찰 화면</StatusBadge>}>
        <div className="industry-guide-grid">
          <div>
            <strong>1. 어느 산업군이 최근 회복/상승 중인가</strong>
            <p>상단 그래프는 산업군별 최근 3개월 평균 변화율을 비교합니다. 막대가 길수록 최근 회복 흐름이 강한 산업군입니다.</p>
          </div>
          <div>
            <strong>2. 그 산업군 안에서 어떤 종목이 흐름을 끌고 있나</strong>
            <p>그래프나 산업군을 선택하면 선택 산업군 요약과 대표 종목 목록이 함께 바뀝니다. 종목명은 상세 화면으로 이어집니다.</p>
          </div>
          <div>
            <strong>3. 데이터 신뢰도와 확인 필요 비율을 같이 본다</strong>
            <p>데이터 신뢰도는 추천 강도가 아니라 분류, 일봉, 자료 준비 상태입니다. 확인 필요 비율이 높으면 상세 해석을 보수적으로 봅니다.</p>
          </div>
        </div>
      </Panel>

      <Panel title="화면 읽는 순서">
        <div className="industry-guide-steps">
          <div>
            <span>STEP 1</span>
            <strong>검색 없이 전체 산업군을 훑기</strong>
            <p>그래프는 최근 3개월 변화율 높은 순으로 봅니다. 산업군이 많아도 그래프 안에서 스크롤하며 전체를 탐색합니다.</p>
          </div>
          <div>
            <span>STEP 2</span>
            <strong>막대 또는 산업군을 선택하기</strong>
            <p>선택하면 후보 수, 3개월/6개월/12개월 평균, 플러스 종목 비율, 확인 필요 비율이 같은 화면에서 바뀝니다.</p>
          </div>
          <div>
            <span>STEP 3</span>
            <strong>대표 종목을 확인하기</strong>
            <p>대표 종목은 산업군 안에서 최근 3개월 흐름이 큰 종목입니다. 매수 추천이 아니라 더 볼 종목을 좁히는 출발점입니다.</p>
          </div>
          <div>
            <span>STEP 4</span>
            <strong>필요하면 검색으로 좁히기</strong>
            <p>산업군명, 종목명, 코드, 세부 분류를 검색하면 그래프와 대표 종목 영역이 함께 좁혀집니다.</p>
          </div>
        </div>
      </Panel>

      <Panel title="혼동하면 안 되는 것">
        <div className="industry-guide-rules">
          <div>
            <strong>산업군 탭은 추천 화면이 아닙니다.</strong>
            <p>단일 추천 점수보다 산업군 흐름, 후보 수, 변화율, 데이터 준비 상태를 보는 화면입니다.</p>
          </div>
          <div>
            <strong>뉴스/공시/테마 근거판이 아닙니다.</strong>
            <p>뉴스, 공시, 테마, 근거 상태는 별도 뉴스/연구 화면에서 다룹니다. 산업군 탭은 가격 흐름과 구성 종목 확인에 집중합니다.</p>
          </div>
          <div>
            <strong>분류 기준은 공개 산업군명입니다.</strong>
            <p>사용자에게 보이는 산업군은 Long-Term 산업군 기준으로 맞추고, 세부 추천 분류는 보조 정보로만 봅니다.</p>
          </div>
        </div>
      </Panel>
    </>
  );
}

export function MethodologyPage() {
  const { pathname } = useLocation();
  const isIndustryGuide = pathname.includes("/industry");
  const [searchParams, setSearchParams] = useSearchParams();
  const selectedFilterParam = searchParams.get("filter");
  const [selectedItemId, setSelectedItemId] = useState(() => filterItemIdFromUrl(selectedFilterParam, pathname));
  const selectedItem = allFilterItems.find((item) => item.id === selectedItemId) ?? allFilterItems[0];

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
          <p className="eyebrow">이용안내</p>
          <h2>{isIndustryGuide ? "산업군 안내" : "필터 안내"}</h2>
        </div>
        <div className="hero-stats" aria-label={isIndustryGuide ? "산업군 안내 구성" : "필터 구성"}>
          {isIndustryGuide ? (
            <>
              <div>
                <span>핵심 화면</span>
                <strong>그래프</strong>
              </div>
              <div>
                <span>선택 후 확인</span>
                <strong>요약</strong>
              </div>
              <div>
                <span>같이 볼 것</span>
                <strong>대표 종목</strong>
              </div>
              <div>
                <span>주문 기능</span>
                <strong>없음</strong>
              </div>
            </>
          ) : (
            <>
              <div>
                <span>차트 유형</span>
                <strong>5개</strong>
              </div>
              <div>
                <span>동시 조건</span>
                <strong>4개</strong>
              </div>
              <div>
                <span>숫자 조건</span>
                <strong>직접 입력</strong>
              </div>
              <div>
                <span>주문 기능</span>
                <strong>없음</strong>
              </div>
            </>
          )}
        </div>
      </section>

      <MethodologyTabs active={isIndustryGuide ? "industry" : "filters"} />

      {isIndustryGuide ? (
        <IndustryMethodologyGuide />
      ) : (
        <>
      <Panel title="필터 설정" actions={<StatusBadge tone="info">검색 기준</StatusBadge>}>
        <div className="filter-manual-grid">
          <div className="filter-manual-list" aria-label="필터 항목">
            {filterGroups.map((group) => (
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
            <MiniChart variant={selectedItem.chartVariant} label={selectedItem.label} />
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
