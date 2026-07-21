export type ScannerFilterHelpTopicId = "pattern" | "condition" | "metric" | "score";

export type ScannerFilterHelpTopic = {
  id: ScannerFilterHelpTopicId;
  title: string;
  summary: string;
  quickTips: string[];
  watchouts: string[];
  methodologyFilter: string;
};

export const SCANNER_FILTER_HELP_MENU_LABEL = "사용방법 보기";

export const SCANNER_FILTER_HELP_CONTRACT_TOKENS = [
  'const [activeWorkbenchTab, setActiveWorkbenchTab] = useState<"filters" | "score">("filters");',
  "scanner-workbench-tabs",
  "scanner-help-context-menu",
  "scanner-help-dialog",
  "이용안내에서 이어보기",
];

export const SCANNER_FILTER_HELP_TOPICS: Record<ScannerFilterHelpTopicId, ScannerFilterHelpTopic> = {
  pattern: {
    id: "pattern",
    title: "차트 유형",
    summary: "지금 보고 싶은 대표 차트 흐름을 하나 고르는 자리입니다.",
    quickTips: [
      "먼저 차트 유형 1개만 고르고 결과 숫자를 줄입니다.",
      "눌림목, 추세전환 시도, 상승 추세 채널처럼 흐름이 다른 항목은 섞지 않는 편이 해석이 쉽습니다.",
      "차트 유형을 고른 뒤에는 거래량 증가나 ATR 같은 보조 조건을 덧붙여 압축합니다.",
    ],
    watchouts: [
      "차트 유형은 매수 신호가 아니라 분류 기준입니다.",
      "차트 유형 점수가 낮으면 분류 근거가 약할 수 있으니 상세 차트를 같이 봅니다.",
    ],
    methodologyFilter: "resistance",
  },
  condition: {
    id: "condition",
    title: "보조 조건",
    summary: "차트 유형만으로 부족할 때 거래량, 변동성, 상단 근접 같은 보조 신호를 겹쳐 보는 자리입니다.",
    quickTips: [
      "거래량 증가로 관심 유입을 확인합니다.",
      "변동성 확대는 흔들림이 큰 후보를 따로 볼 때 씁니다.",
      "박스권 상단 근접은 횡보 상단 후보를 더 좁힐 때 유용합니다.",
    ],
    watchouts: [
      "보조 조건은 방향 확정이 아니라 압축 도구입니다.",
      "보조 조건이 많아질수록 결과가 급격히 줄 수 있으니 1~2개부터 시작합니다.",
    ],
    methodologyFilter: "volume",
  },
  metric: {
    id: "metric",
    title: "수치 조건",
    summary: "점수나 거리, ATR 같은 숫자 기준으로 후보를 직접 잘라내는 자리입니다.",
    quickTips: [
      "처음에는 조건 1개만 추가하고 결과 수 변화를 먼저 봅니다.",
      "20일선 거리, 60일선 거리, ATR, 거래량 비율이 시작점으로 쓰기 쉽습니다.",
      "조건을 여러 개 쌓을 때는 같은 의미의 숫자를 중복해서 조이지 않는 편이 좋습니다.",
    ],
    watchouts: [
      "숫자 조건은 좋고 나쁨의 정답값이 아니라 현재 보고 싶은 구간을 자르는 기준입니다.",
      "ATR이나 이격은 종목 가격대와 업종에 따라 해석이 달라집니다.",
    ],
    methodologyFilter: "numeric-total",
  },
  score: {
    id: "score",
    title: "점수 기준",
    summary: "결과를 어떤 기준으로 다시 정렬할지 고르는 자리입니다.",
    quickTips: [
      "기본 점수는 저장된 기본 가중치 순서를 그대로 씁니다.",
      "RS, 차트, 품질 비중을 바꾸면 같은 후보도 순서가 달라질 수 있습니다.",
      "점수 기준을 바꾼 뒤에는 상위 10개 정도만 먼저 비교해도 차이가 잘 보입니다.",
    ],
    watchouts: [
      "점수 기준은 정렬 방식이지 종목 품질을 절대값으로 판정하는 도구는 아닙니다.",
      "비중을 크게 바꿨다면 기존 기본 점수와 같이 비교해서 해석합니다.",
    ],
    methodologyFilter: "score",
  },
};
