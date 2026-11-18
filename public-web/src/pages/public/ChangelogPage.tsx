import { PageMeta } from "../../app/PageMeta";
import { PageTitleWithMascot } from "../../app/SignatureMascot";
const leadLagReasonsImage = new URL("../../assets/changelog/2026-11-18-lead-lag-reasons.png", import.meta.url).href;
const leadLagFollowersImage = new URL("../../assets/changelog/2026-11-18-lead-lag-followers.png", import.meta.url).href;
const houseAdsImage = new URL("../../assets/changelog/2026-11-15-house-ads.png", import.meta.url).href;
const detachableInfoImage = new URL("../../assets/changelog/2026-11-07-detachable-info.png", import.meta.url).href;
const metricHelpImage = new URL("../../assets/changelog/2026-11-07-metric-help.png", import.meta.url).href;
const chartLabelOrderImage = new URL("../../assets/changelog/2026-11-06-chart-label-order.png", import.meta.url).href;
const roundedComparisonImage = new URL("../../assets/changelog/2026-11-06-rounded-comparison.png", import.meta.url).href;
const industryGraphPreferencesImage = new URL("../../assets/changelog/2026-11-06-industry-graph-preferences.png", import.meta.url).href;
const bookmarkHelpImage = new URL("../../assets/changelog/2026-11-05-bookmark-help.png", import.meta.url).href;
const detailDisclosuresImage = new URL("../../assets/changelog/2026-11-05-detail-disclosures.jpg", import.meta.url).href;
const industryControlsImage = new URL("../../assets/changelog/2026-11-05-industry-controls.jpg", import.meta.url).href;
const compactInfoImage = new URL("../../assets/changelog/2026-11-04-compact-info.png", import.meta.url).href;
const tidyPanelsImage = new URL("../../assets/changelog/2026-11-04-tidy-panels.png", import.meta.url).href;
const readabilityImage = new URL("../../assets/changelog/2026-11-03-readability.png", import.meta.url).href;
const asOfViewImage = new URL("../../assets/changelog/2026-11-03-as-of-view.png", import.meta.url).href;
const industryComparisonImage = new URL("../../assets/changelog/2026-11-02-industry-comparison.png", import.meta.url).href;
const supportImage = new URL("../../assets/changelog/2026-11-02-support.png", import.meta.url).href;
const longExtremeImage = new URL("../../assets/changelog/2026-10-30-long-extreme.png", import.meta.url).href;
const searchFocusImage = new URL("../../assets/changelog/2026-10-31-search-focus.png", import.meta.url).href;
const mobileToolbarImage = new URL("../../assets/changelog/2026-10-31-mobile-toolbar.png", import.meta.url).href;
const chartToolbarImage = new URL("../../assets/changelog/2026-10-31-chart-toolbar.png", import.meta.url).href;
const noTradeIndicatorImage = new URL("../../assets/changelog/2026-10-29-no-trade-indicators.png", import.meta.url).href;
const patternLegendImage = new URL("../../assets/changelog/2026-10-29-pattern-legend.png", import.meta.url).href;
const adxImage = new URL("../../assets/changelog/2026-10-26-adx.png", import.meta.url).href;
const splitChartImage = new URL("../../assets/changelog/2026-10-26-split-chart.png", import.meta.url).href;
const patternNavigationImage = new URL("../../assets/changelog/2026-10-26-pattern-navigation.png", import.meta.url).href;
const measurementImage = new URL("../../assets/changelog/2026-10-25-range-measurement.png", import.meta.url).href;
const availabilityImage = new URL("../../assets/changelog/2026-10-24-search-availability.png", import.meta.url).href;
const patchImage = (image: string) => image.startsWith("/") || image.startsWith("http") ? image : `/changelog/${image}`;

// Newest release first; describe each visible change in one short sentence.
const releases = [
  {
    date: "2026-11-18",
    changes: [
      { title: "관계 미확인 기준을 그림으로 비교", image: leadLagReasonsImage, alt: "AK홀딩스와 CS홀딩스 비교 창에서 관측 R 0.1876부터 기준 R 0.20까지의 부족 구간을 색칠한 그래프", description: "시차 상관, 방향 차이, 평균 반응, 상승 반응 비율의 부족 구간을 각 그래프에서 강조합니다. 관측 R이 기준보다 낮으면 기준 주변을 확대해 차이를 표시합니다. 방향과 반응의 예시값에는 가상 예시라고 표시합니다." },
      { title: "선행주에서 후행주 골라 비교", image: leadLagFollowersImage, alt: "신세계 비교 창 위에서 현대백화점을 선택하고 관계 이탈 예시의 최근 구간을 확인하는 화면", description: "선행주를 누르면 연결된 후행주가 펼쳐집니다. 후행주를 바꾸면 같은 창에서 시차·R·두 차트가 갱신됩니다. 관계 미확인은 점선과 비교 시차로, 관계 이탈은 최근 연결이 약해진 구간을 음영으로 표시합니다." },
    ],
  },
  {
    date: "2026-11-15",
    changes: [
      { title: "기존 광고 자리에서 출시 서비스를 번갈아 보기", image: houseAdsImage, alt: "우리여정 사진 일기 UI와 Jira 이슈 연결 예시를 크게 표시한 실제 광고 화면", description: "우측·상단·상세 하단과 기존 홍보 배너에서 트레인갤러리·우리여정·USED PICK·Jira Obsidian을 약 10초마다 번갈아 소개합니다. 트레인갤러리와 우리여정은 PC·모바일 모두 Google Play로 연결되며, USED PICK은 같은 광고 자리에 다시 나올 때마다 앱과 웹 링크를 번갈아 제공합니다. Jira Obsidian은 Marketplace로 연결됩니다. 배너의 정지 버튼으로 전환과 동작을 멈출 수 있으며, 읽거나 선택하는 동안에는 전환하지 않습니다. 우리여정은 승인된 사진 일기·지도 UI를, Jira Obsidian은 이슈 연결 예시와 관계 맵을 크게 보여줍니다." },
    ],
  },
  {
    date: "2026-11-14",
    changes: [
      { title: "조건 그림과 체크 표시를 함께 전환", image: "", alt: "", description: "이 조건만 보기로 숨긴 그림은 체크도 함께 꺼집니다. 이전 표시로를 누르면 원래 상태로 돌아오며, 개별 표시를 바꿀 때 다른 그림이 함께 켜지지 않습니다." },
    ],
  },
  {
    date: "2026-11-13",
    changes: [
      { title: "종목정보 항목을 눌러 접고 펴기, 차트 설명 색 구분", image: "", alt: "", description: "종목정보 상단의 사용자 점수·산업군·차트 상태·공매도·공시를 누르면 그 항목이 바로 접히고 펴집니다. 별도 표시 항목 메뉴는 없앴습니다. 차트의 패턴·조건 설명은 가격선·이동평균선·봉 색과 겹치지 않는 차콜·분홍·올리브·회색으로 표시합니다." },
      { title: "선택한 필터를 묶어 보기", image: "", alt: "", description: "왼쪽에서 조합과 점수·조건을 묶어 펼치고 개별 조건을 수정·해제합니다. 복제 버튼은 없앴습니다. 저장한 조합의 이름 변경·삭제를 바로 표시하고 조합 검색과 항목 검색의 위치·크기를 맞췄습니다." },
      { title: "관심종목 창에서 차트를 넓게 보기", image: "", alt: "", description: "상단 제목과 종목 추가 폼을 없애고 목록은 기본으로 접었습니다. 목록을 펼치면 PC에서 경계선을 끌어 차트와 폭을 조절합니다. 새 종목은 검색 화면의 별표로 추가하며 창 제목에 관심종목을 표시합니다." },
      { title: "기본 조합과 내 조합을 한 목록으로", image: "", alt: "", description: "검색 설정의 저장된 조합에서 기본 조합과 직접 저장한 조합을 고릅니다. 선택한 필터는 왼쪽에서 접고 펼치며, 검색 결과에는 조합 이름을 표시하고 상세창에서 개별 근거를 확인합니다." },
      { title: "변화율 표시와 반등률 입력 안내 수정", image: "", alt: "", description: "이동평균선 변화율 제목도 목록·관측값과 같은 수치를 표시합니다. 하락 후 반등의 반등률이 0이면 해당 입력값의 오류를 안내합니다." },
      { title: "페이지마다 다른 봉봉이", image: "", alt: "", description: "후원·소개·패치 내역과 안내 페이지 제목에 각 페이지에 맞는 봉봉이를 더했습니다." },
    ],
  },
  {
    date: "2026-11-12",
    changes: [
      { title: "저장 목록에서 바로 찾기", image: "", alt: "", description: "저장 필터는 상단에서 이름을 정해 저장하고 검색할 수 있습니다. 관심종목 탭에는 저장한 종목과 검색창이 표시되며 별표로 해제하고 되돌릴 수 있습니다." },
      { title: "산업군과 상세창의 그래프 기준 통일", image: "", alt: "", description: "상세창의 산업 대비 그래프와 표도 종목·산업 평균·전체 후보 평균을 같은 산업 기준으로 비교합니다. 산업군 전체 보기로 이동할 때 선택한 종목을 이어서 보여 줍니다." },
      { title: "검색 설정에 필터·저장 필터·관심종목 모으기", image: "", alt: "", description: "검색창 옆 검색 설정에서 조건을 조정하고 저장한 필터를 불러오거나 관심종목만 볼 수 있습니다. 적용된 필터는 개수로 접어 두고 필요할 때 펼칩니다." },
      { title: "표와 목록에서 더 많은 종목 보기", image: "", alt: "", description: "종목검색·선행후행·공매도·산업군의 행 여백을 줄였습니다. 긴 업종명과 차트 특징은 한 줄에서 줄여 표시하고, 검색 표의 종목명 폭을 넓혔습니다." },
      { title: "낮은 가로형 홍보 배너", image: "", alt: "", description: "원본 PNG의 얼굴과 질감을 살린 모아곰이 아령을 들고 내립니다. PC에서는 실제 운동 달력·브이로그 편집 화면과 함께 보여 주며 재생·정지할 수 있습니다. 모바일은 작은 정지 이미지로 표시합니다." },
    ],
  },
  {
    date: "2026-11-11",
    changes: [
      { title: "관심종목과 검색조건을 브라우저에 저장", image: "", alt: "", description: "종목명 옆 별표로 관심종목을 모으고, 검색줄에서 관심종목만 볼 수 있습니다. 저장한 검색에서는 현재 조건과 정렬을 이름으로 저장·적용·변경·삭제합니다. 로그인 없이 같은 브라우저에 남으며, 사이트 데이터를 지우면 삭제됩니다." },
    ],
  },
  {
    date: "2026-11-07",
    changes: [
      { title: "정보창 이동과 좁은 폭의 줄바꿈 개선", image: "", alt: "", description: "떼어 놓은 정보창은 제목과 상단 빈 공간을 잡아 이동합니다. 정보창 폭에 따라 수치를 한 열 또는 두 열로 정렬하고, 다시 붙여도 같은 간격과 줄바꿈을 유지합니다. 관측값·기준 표는 긴 문장이 글자 단위로 끊기지 않도록 열 너비를 조정했습니다." },
      { title: "거래 품질 정렬과 가격 표시 수정", image: "", alt: "", description: "거래 품질이 없는 종목은 높은순·낮은순 모두 뒤에 표시합니다. 여러 지지·저항선을 함께 켜도 가격 라벨이 높은 가격부터 배치되며, 0 이하의 구조상 목표는 유효 목표 없음으로 표시합니다." },
      { title: "종목정보를 떼어 보고 다시 붙이기", image: detachableInfoImage, alt: "삼성전자 차트 위로 산업군 비교 패널을 분리하고 이동·크기 조절한 실제 화면", description: "PC에서는 묶음 제목을 두 번 누르거나 옆 버튼으로 패널을 분리합니다. 제목을 끌어 이동하고 오른쪽 아래에서 크기를 조절하며 다시 붙일 수 있습니다. 위치와 크기는 기억하고 새 방문은 원래 자리에서 시작합니다. 모바일에서는 전체 화면으로 봅니다." },
      { title: "펼친 수치와 책갈피 설명을 정리", image: metricHelpImage, alt: "모바일 종목정보의 공매도·대차 책갈피에서 정의·계산식·단위·출처·시점·해석 주의를 확인하는 화면", description: "차트 특징도 책갈피로 설명을 고정하고, 기업·재무·산업·공매도 지표의 계산법과 기준 시점을 함께 확인합니다. 긴 금액은 억·조 원으로 줄이고 잘리던 값과 반복 점수를 정리했습니다. 저장된 일봉으로 거래대금 관측값을 보완하고 기업정보의 자정 이후 지연 표시를 바로잡습니다." },
    ],
  },
  {
    date: "2026-11-06",
    changes: [
      { title: "좁은 차트에서도 지지·저항 라벨을 가격 순서대로", image: chartLabelOrderImage, alt: "GST 월봉 대칭삼각형에서 저항선 라벨이 지지선 라벨 위에 놓인 차트", description: "두 선의 가격이 가까워져도 위쪽 선의 라벨을 위에 두고, 라벨을 잇는 선이 서로 엇갈리지 않게 배치합니다. 가격 계산은 그대로입니다." },
      { title: "검색 판정값과 반올림 기준을 함께 표시", image: roundedComparisonImage, alt: "박스 상단 거리 0% 이상 조건에서 반올림 저장값 0%와 차트 재계산값 -0.0041%를 함께 보여 주는 검색 결과", description: "검색은 공개 자료에 반올림해 저장한 값으로 판정합니다. 차트로 다시 계산한 값만 보면 기준을 벗어나 보일 때, 판정에 쓴 값을 먼저 보여 주고 반올림 전 값을 함께 적습니다." },
      { title: "산업군 그래프 보기를 그대로 유지", image: industryGraphPreferencesImage, alt: "전체 후보 평균만 켠 산업군 수익률 그래프와 종목표", description: "다른 기업·산업군을 고르거나 새로고침해도 비교선과 등락률·대비 보기를 같은 브라우저에 유지합니다." },
    ],
  },
  {
    date: "2026-11-05",
    changes: [
      { title: "핵심 근거는 펼치고, 상세 설명은 책갈피로", image: bookmarkHelpImage, alt: "차트 모양 제목 옆 책갈피를 눌러 간결한 정의와 개념도를 고정한 상세 화면", description: "화살표에는 관측값·기준·핵심 근거를, 옆 책갈피에는 용어·계산법·개념도를 모았습니다. 설명창은 다른 곳을 눌러도 유지되며 같은 책갈피·닫기·Esc로 닫습니다. 추천 조합과 차트 설명의 반복 문장을 줄이고, 종목정보의 산업군 그래프와 표를 함께 표시합니다." },
      { title: "상세 정보는 제목 옆에서 펼치고, 차트 표시는 가볍게", image: detailDisclosuresImage, alt: "제목 옆 화살표와 두 칸 핵심 수치, 기본 표시 산업군 비교표가 있는 종목정보 패널", description: "차트 모양과 현재 상태를 한 줄에 모으고 제목 옆 화살표로 근거를 펼칩니다. 종목정보의 두 칸 배치와 전체 계산 설명은 유지하고, 표시 항목 라벨과 별도 자세히 줄을 없앴습니다. 산업명은 산업군(교육)처럼 구분하고 합산값은 사용자 점수로 통일했습니다. 세부 근거도 같은 좌우 열에 맞추고 제목 굵기와 얇은 구분선으로 단계를 구분합니다. 지표는 기존 상단 메뉴에서 관리하며 차트 범례는 얇은 선과 글자로 표시합니다. 거래 품질이 미산출이면 펼친 설명도 미산출 사유와 원자료를 보여줍니다." },
      { title: "산업군 표와 차트를 같은 기준으로 비교", image: industryControlsImage, alt: "검색창과 왼쪽 산업 목록의 폭을 맞추고 두 줄 조작부 아래 수익률 차트와 표를 나란히 정렬한 산업군 화면", description: "산업군 비교표를 기본 화면에 표시하고 등락률(%)·산업 대비(%p) 전환에 따라 차트와 표를 함께 바꿉니다. 대비 차트에서 선택 기업을 끄면 전체 후보 평균이 0 기준선이 되어, 산업 평균 선이 전환 초입·약세 지속 같은 산업 상태와 같은 방향으로 보입니다. 검색창은 왼쪽 목록과 폭을 맞췄고 오른쪽은 왼쪽 전체 높이를 씁니다. 비교 대상과 수치를 한 줄에 모아 차트 조작부를 줄이고 선택 안내 문구를 뺐습니다." },
    ],
  },
  {
    date: "2026-11-04",
    changes: [
      { title: "종목정보를 한 줄 두 칸으로 촘촘하게", image: compactInfoImage, alt: "삼성전자 종목정보에서 선행·후행 50.0, 차트 점수 50.0처럼 한 줄에 항목 두 개씩 이름과 숫자가 나란히 놓인 패널", description: "종목정보의 숫자를 한 줄에 두 개씩 이름 옆에 붙여 같은 화면에 더 많이 보이게 했습니다. 묶음 제목은 옅은 바탕으로 구분하고, 오르고 내린 값은 빨강·파랑으로 표시합니다. 나머지 숫자는 그대로 각 묶음의 자세히 안에 있습니다." },
      { title: "종목정보·산업군·차트 표시를 한 가지 규칙으로 정리", image: tidyPanelsImage, alt: "종목정보 탭 아래 점수·산업·차트 상태·공매도·공시 표시 버튼과 핵심 숫자만 남긴 패널", description: "차트 위 목록에는 오른쪽에서 체크한 항목만 나오고, 누르면 차트에서 보였다 숨습니다. 종목정보는 표시 버튼으로 묶음을 켜고 끄며 핵심 숫자만 보이고 나머지는 자세히에 있습니다. 산업군은 수익률·종목 정보 두 탭으로 줄였고 고른 종목이 탭을 바꿔도 유지됩니다." },
    ],
  },
  {
    date: "2026-11-03",
    changes: [
      { title: "지난 날짜부터 차트 재생", image: asOfViewImage, alt: "삼성전자 차트 가격 옆 재생 블록에 속도 0.5×·1×·2×와 1봉·5봉·20봉 선택이 한 줄로 펼쳐진 화면", description: "차트에서 날짜를 누르고 여기서 재생을 고르면 그 뒤 봉을 숨기고 자동으로 넘겨 보여 줍니다. 가격 옆 재생 블록에서 멈추거나 다시 재생하고, 설정을 누르면 속도와 한 번에 넘길 봉 수가 한 줄로 펼쳐집니다. 가격·지표·차트 모양과 비교 차트도 같은 날짜를 따릅니다." },
      { title: "차트·검색 화면의 읽기 어려운 부분 정리", image: readabilityImage, alt: "NICE평가정보 차트에 250일 최고 종가 18,200원 기준선과 날짜가 함께 표시된 화면", description: "250일 고점 조건에 기준 최고 종가와 날짜, 기준선을 함께 보여 줍니다. 거래량 숫자와 패턴 가격 라벨, 산업 비교 그래프 글자가 겹치지 않게 했고, 선행·후행의 현재 단계 정렬과 모바일 설정창, 같은 점수가 화면마다 0.1 다르게 보이던 반올림, 미만·이하 조건 설명을 바로잡았습니다." },
    ],
  },
  {
    date: "2026-11-02",
    changes: [
      { title: "산업과 종목 수익률을 한 화면에서 비교", image: industryComparisonImage, alt: "왼쪽 산업 목록에서 운송·물류를 고르고 롯데렌탈의 수익률 선과 판단 근거가 표시된 화면", description: "왼쪽에서 산업을 고르면 그래프와 종목 표가 함께 바뀝니다. 종목을 누르면 비교선과 판단 근거가 위에 나오고, 이름 옆 →로 상세 차트를 엽니다. 위 검색창에서 종목이나 산업을 찾습니다." },
      { title: "후원 안내 추가와 소개·문의 문구 정리", image: supportImage, alt: "후원 페이지의 운영 안내와 IBK기업은행 후원 계좌", description: "하단 메뉴와 모바일 더보기에서 후원 계좌를 확인할 수 있습니다. 소개와 개인정보 페이지의 긴 설명을 덜어내고, 문의에 기능 추가 요청을 환영한다는 안내를 넣었습니다." },
    ],
  },
  {
    date: "2026-10-31",
    changes: [
      { title: "차트 도구줄 모양을 한 가지로 정리", image: chartToolbarImage, alt: "봉 선택·비교·캔들·지표·그리기가 같은 크기와 화살표로 정리되고 주봉 기간 옆에 도움말이 있는 차트 도구줄", description: "봉 선택과 비교 버튼을 캔들·지표·그리기와 같은 크기와 화살표로 맞췄습니다. 분할은 비교로 이름을 바꿨고, 도움말은 주·월봉 기간 표시와 비교 화면 안에서 열 수 있습니다." },
      { title: "가격 조건을 범위로 묶고 원하는 그림만 보기", image: searchFocusImage, alt: "현재가 상하한이 한 범위로 표시되고 20일 박스 그림만 켜진 상세 차트", description: "같은 날짜의 현재가 상·하한은 한 범위로 표시합니다. 조건을 펼쳐 이 조건만 보기를 누르면 해당 그림만 남고, 이전 표시로를 누르면 원래 선택으로 돌아옵니다. 박스 선에는 계산 기간을 함께 표시합니다." },
      { title: "모바일 차트의 정보 버튼과 도구를 두 줄로 정리", image: mobileToolbarImage, alt: "좁은 모바일 화면에서 검색결과·차트분석·종목정보 버튼 아래에 봉 선택과 차트 도구가 배치된 모습", description: "위쪽에서 검색결과·차트분석·종목정보를 열고, 아래쪽에서 봉과 차트 도구를 고릅니다. 좁은 화면에서도 필요한 정보 버튼을 바로 누를 수 있습니다." },
      { title: "250거래일 고점·저점 기준으로 종목 찾기", image: longExtremeImage, alt: "고점·저점 대비 현재 위치에서 250거래일을 선택하고 최고 종가 대비 하락률 5% 이하로 설정한 검색 필터", description: "검색 필터의 고점·저점 대비 현재 위치에서 250거래일(약 1년)을 고르세요. 최고 종가에서 얼마나 내렸는지, 최저 종가에서 얼마나 올랐는지로 종목을 찾고 결과값을 눌러 해당 날짜의 차트를 볼 수 있습니다." },
    ],
  },
  {
    date: "2026-10-29",
    changes: [
      { title: "거래가 없는 날은 보조지표 값을 비워 표시", image: noTradeIndicatorImage, alt: "거래정지 종목 현대사료 차트의 RSI·MACD 칸에 거래가 없는 기간이라 표시하지 않는다는 안내가 나온 화면", description: "거래정지처럼 거래량이 0이고 가격이 그대로인 날은 RSI·MACD·밴드 폭·ADX 값을 표시하지 않고, 지표 검색 결과에서도 제외합니다. 차트 칸에는 값을 비운 이유를 함께 보여 줍니다." },
      { title: "같은 패턴은 차트 범례 하나로 표시", image: patternLegendImage, alt: "NHN벅스 차트에서 검색한 역헤드앤숄더가 범례 하나로 표시되고 차트분석 목록에도 같은 항목이 켜진 화면", description: "검색결과와 차트분석이 같은 패턴을 가리키면 범례가 하나로 합쳐집니다. 어느 쪽에서 끄거나 켜도 차트의 그림과 범례가 함께 바뀝니다." },
    ],
  },
  {
    date: "2026-10-26",
    preview: false,
    changes: [
      { title: "ADX·DMI로 추세 강도와 방향 확인", image: adxImage, alt: "가격 차트 아래 ADX와 +DI·-DI 세 값이 같은 날짜를 따라 한 줄에 표시된 화면", description: "지표에서 ADX/DMI를 켜면 세 선과 값이 함께 나타나고 마우스나 선택한 날짜를 따라 바뀝니다. 설명·설정에서 DI 기간과 ADX 평균 기간을 따로 바꾸고 계산 방식은 펼쳐 볼 수 있습니다." },
      { title: "두 종목·다른 봉을 분할 차트로 나란히 보기", image: splitChartImage, alt: "삼성전자 일봉과 주봉을 좌우로 배치한 분할 차트", description: "차트 위 분할을 누르고 비교 화면에서 종목과 봉을 고르세요. 각 차트의 지표와 확대를 따로 조절하며 모바일에서는 위아래로 봅니다. ×를 누르면 원래 차트만 남습니다." },
      { title: "주·월봉 패턴을 그림으로 고르고 해당 봉에서 확인", image: patternNavigationImage, alt: "주봉을 선택하고 쌍바닥 그림으로 검색하는 필터 화면", description: "봉 간격은 한 메뉴에서 선택합니다. 검색한 패턴은 해당 봉과 그림으로 열리고, 여러 봉의 패턴 조건은 결과 탭으로 구분합니다. 빈 검색결과와 반복 안내·전체 표시 버튼을 없애고 지표값을 눌러 해당 날짜로 이동하도록 정리했습니다." },
      { title: "두 지점의 가격차·등락률·기간 측정", image: measurementImage, alt: "차트에서 두 지점을 선택해 가격차, 등락률, 봉 간격과 날짜 차이를 표시한 화면", description: "그리기에서 구간 측정을 선택하고 두 지점을 누르거나 드래그하세요. 일·주·월봉에서 사용할 수 있고, ×로 지웁니다. 봉 간격은 두 봉 사이의 칸 수이며 기간은 주말·휴일을 포함합니다." },
    ],
  },
  {
    date: "2026-10-24",
    changes: [
      { title: "자료가 오래된 종목은 검색에서 제외", image: availabilityImage, alt: "검색 결과 상단에 지연 종목 수 없이 일봉 10.23만 표시한 화면", description: "현재 공개자료의 최신 일봉이 없는 종목은 검색에서 제외하고, 자료가 갱신되면 다시 포함합니다. 상단에는 검색 기준일만 표시합니다." },
      { title: "주·월봉 패턴으로 종목 찾기", image: "2026-10-24-period-search.png", alt: "주봉 쌍바닥 돌파 조건으로 찾은 종목과 주봉 패턴 링크가 표시된 검색 결과", description: "검색 필터의 차트 모양에서 주·월봉과 패턴·상태를 선택합니다. 결과의 패턴을 누르면 같은 봉과 모양이 열리며, 차트 점수는 일봉 기준으로 유지됩니다." },
      { title: "일·주·월봉과 해당 봉의 패턴 보기", image: "2026-10-24-timeframes.png", alt: "월봉으로 전환한 NAVER 차트에 월봉 상승삼각형과 상태·분석 기준을 표시한 화면", description: "봉 간격을 바꾸면 가격·거래량·지표가 함께 바뀌며, 차트분석에서 해당 봉의 모양을 선택할 수 있습니다. 진행 중인 봉은 패턴 분석에서 제외하고 일봉 검색·점수·매매 기준은 유지합니다." },
      { title: "MACD·밴드 폭으로 종목 찾기", image: "2026-10-24-search.png", alt: "MACD 조건으로 검색하고 결과표에서 MACD 값을 확인하는 화면", description: "MACD·MACD 막대·밴드 폭으로 검색하고, 결과값을 정렬하거나 조건을 충족한 날짜의 차트로 이동할 수 있습니다. 반복 날짜와 소수점은 줄이고 설명은 물음표에 모았습니다." },
      { title: "검색한 지표만 차트에 자동 표시", image: "2026-10-24-chart.png", alt: "MACD와 밴드 폭 검색 조건에 맞춰 두 보조지표가 열린 상세 차트", description: "검색 조건에 맞는 지표를 자동으로 열고, 조건을 지우면 자동 표시도 사라집니다. 직접 선택한 지표 설정은 유지됩니다." },
      { title: "패치 내역을 이미지로 확인", image: "2026-10-24-changelog.png", alt: "패치 항목을 펼쳐 실제 화면과 짧은 설명을 확인하는 페이지", description: "한 줄 항목을 누르면 실제 화면과 설명이 열리고, 이미지를 누르면 크게 볼 수 있습니다." },
    ],
  },
  {
    date: "2026-10-23",
    changes: [
      { title: "이평선 가격·종가 차이 함께 보기", image: "2026-10-23-ma-labels.png", alt: "20일선과 60일선 끝에 가격과 종가 대비 비율을 함께 표시한 차트", description: "선 끝의 가격과 비율을 함께 읽을 수 있도록 표시 위치를 정리했습니다." },
      { title: "검색 지표값·충족일 확인과 정렬", image: "2026-10-23-search-values.png", alt: "RSI 조건으로 찾은 종목을 RSI 값이 낮은 순서로 정렬한 결과표", description: "검색한 지표 열에서 값과 충족일을 확인할 수 있으며, 이전 형식의 RSI 검색 링크도 다시 열 수 있습니다." },
    ],
  },
  {
    date: "2026-10-22",
    changes: [{ title: "보조지표 개별 표시와 여러 창 보기", image: "2026-10-22-indicators.png", alt: "가격 차트 아래 RSI, MACD, BBW를 나란한 보조창으로 표시한 화면", description: "차트 위의 지표 이름을 눌러 표시를 바꾸고, RSI·MACD·밴드 폭을 각각의 보조창에서 확인합니다." }],
  },
  {
    date: "2026-10-21",
    changes: [
      { title: "산업군·세부 업종 함께 선택", image: "2026-10-21-industries.png", alt: "장기 산업군 분류 아래 두 세부 업종을 동시에 선택한 검색 필터", description: "장기 화면과 같은 산업군 분류를 사용하고, 세부 업종은 필요한 그룹만 펼쳐 선택합니다." },
      { title: "RSI 검색과 날짜별 값 확인", image: "2026-10-21-rsi.png", alt: "RSI 선과 오른쪽 축에 선택한 날짜의 RSI 42.72를 표시한 화면", description: "RSI(14)로 검색한 뒤 충족일의 차트로 이동하며, 오른쪽 값은 마우스나 클릭한 날짜를 따릅니다. 조건 설명은 설정 옆 도움말에서 확인합니다." },
      { title: "차트 모양의 상태·가격·점수 확인", image: "2026-10-21-patterns.png", alt: "쌍바닥 후보의 돌파·실패 가격과 현재 점수 제외 이유를 표시한 차트", description: "후보·확인·종료 상태, 판단 기준 가격과 실제 점수 반영 여부를 함께 표시합니다." },
    ],
  },
];

export function ChangelogPage() {
  return (
    <article className="document-page changelog-page">
      <PageMeta title="패치 내역 | K Stock" description="K Stock에 추가되거나 개선된 기능을 날짜별로 확인하세요." />
      <PageTitleWithMascot title="패치 내역" pose="changelog" />
      <p className="changelog-intro">항목을 누르면 화면과 설명을 볼 수 있습니다.</p>
      {releases.map((release) => (
        <section key={release.date} aria-labelledby={`release-${release.date}`}>
          <h2 id={`release-${release.date}`}>
            <time dateTime={release.date}>{release.date.replace(/-/g, ".")}</time>
            {release.preview && <small> · 미리보기</small>}
          </h2>
          {release.changes.map((change) => <details className="changelog-entry" key={change.title}>
            <summary>{change.title}</summary>
            <figure>
              {change.image && <a href={patchImage(change.image)} target="_blank" rel="noreferrer" aria-label={`${change.title} 이미지 크게 보기`}>
                <img src={patchImage(change.image)} alt={change.alt} loading="lazy" decoding="async" />
              </a>}
              <figcaption>{change.description}</figcaption>
            </figure>
          </details>)}
        </section>
      ))}
      <p className="changelog-footnote">이미지는 기능 설명용 당시 화면이며, 표시된 가격과 수치는 현재 값이 아닙니다.</p>
    </article>
  );
}
