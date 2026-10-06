# 클래식 차트 모양: 공개 검색·차트 표시 계약

검토일: 2026-09-19 KST. 상태: 실험적 읽기 전용 형태 검출.

## 기존 구조와 연결

기존 `BREAKOUT_READY`, `EARLY_TURN`, `TIGHT_BASE`, `UP_CHANNEL` 분류는 가격
위치·기울기·변동성 등의 조건이며 W, 목선, 삼각형을 직접 검출한 결과가 아니다.
기존 대표분류의 우선순위, 차트 유형 점수, 추천 순위 및 자동매매 조건은 유지한다.
공통 `evaluate_chart_setups()`는 모든 충족 조건을 반환하고, 기존 `classify_pattern()`은
그 첫 항목을 선택하는 호환 투영이다. 같은 종목이 눌림·상승·고점 근처에 동시에 해당할 수 있다.
`setup`(수치 조합), `chart_fact`(고점·저점 추세/지지·저항), `shape`(가격 구조)를 AND로 결합한다.
종가 회귀 기울기와 이평선 일간 변화율, 40봉 분위수 박스와 접점 경계는 서로 바꾸지 않는다.

메인 `/`의 **차트로 찾기**(검색 조합 / 추세·위치 / 패턴 구조) → 일치 종목 → 기존
`/stocks/:code`가 사용자 동선이다. 탭 이동은 선택 조건을 지우지 않는다.
구형 `pattern`·`quick_pattern` URL은 원래 대표분류 조건을 유지하며 호환 선택으로 표시한다.
기존 빠른 검색은 추가 교차·정배열 조건이 있을 수 있으므로 이름만 보고 새 기본 조합과 합치지 않는다.
종목 차트에는 검증된 분석의 실제 날짜·가격으로 보조선을 그린다. 상세 선택 목록도
현재 범위와 상태 조건에 맞는 관측 결과만 표시한다. 검색·상세의 긴 설명과 학습 도움말은
제거하며, 판정 기준과 출처는 이 내부 문서에서 관리한다.
새 `/wiki`, `/manual`, `/methodology` 경로를 만들지 않는다.
내부 지식 연결은 [공개 웹 구현 정본](../process/modules/public-web-service/IMPLEMENTATION.md)
및 [자료 레지스트리](source-registry.md)를 사용한다. 기존 wiki의 docs-map에서 공개 웹
모듈로 들어오는 경로를 유지해 같은 지식을 중복 작성하지 않는다.

## 그림을 읽는 법

| 분류 | 쉬운 설명 | 표시의 의미 |
| --- | --- | --- |
| 지지·저항·박스 | 반복해서 멈춘 바닥·천장 | 지지·저항 근처는 형태 관찰, 박스는 경계 돌파 상태도 구분 |
| 상승·하락 추세 | 고점과 저점이 함께 높아지거나 낮아짐 | 기울기 한 개가 아닌 확정 고점·저점의 진행 |
| W·M | 비슷한 두 바닥·고점 | 가운데 극점인 목선의 종가 돌파·이탈과 모양 자체를 구분 |
| 머리어깨·역머리어깨 | 양 어깨보다 뚜렷한 중앙 머리 | 중간 두 극점을 연결한 목선을 검사 |
| 삼각수렴 3종 | 수평 또는 기울어진 두 경계 사이 폭이 좁아짐 | 상승삼각형도 아래로 이탈할 수 있으므로 실제 방향을 표시 |
| 상승·하락 깃발·페넌트 | 급격한 움직임 뒤 짧은 평행·수렴 조정 | 앞부분의 급변이 없으면 지속형으로 부르지 않음 |

한두 캔들의 몸통·꼬리를 읽는 캔들 패턴과 여러 봉의 가격 구조인 클래식 차트 패턴은
구분한다. 학습용 SVG는 원본 도식으로 작성했고, 종목 차트 데이터인 것처럼 사용하지 않는다.

## 검증한 외부 자료와 근거 범위

1. Fidelity Investments, *Identifying Chart Patterns with Technical Analysis*.
   https://www.fidelity.com/bin-public/060_www_fidelity_com/documents/learning-center/Idenitfying-Chart-Patterns.pdf
   인쇄 쪽수 18–28: 쌍봉/쌍바닥·직사각형·삼각형·머리어깨, 39: 깃발/페넌트.
   정의·그림·돌파 확인과 실패 해석을 위한 기관 교육 자료다. PDF의 해당 그림을 확인했다.
2. TradingView 공식 한국어 도움말, *인버스 헤드 앤 숄더 차트 패턴*.
   https://kr.tradingview.com/support/solutions/43000690666/
   세 저점, 두 중간 고점, 오른쪽 어깨 이후 목선 위 종가 및 극점 확인 지연을 설명한다.
   TradingView의 5/5 극점·600봉 설정과 이 프로젝트의 설정은 같지 않다.

자료는 모양 정의와 교육 맥락을 뒷받침한다. 아래 허용오차·기간·거래량 배수의 최적성,
한국 주식의 예측력, 수익률 또는 매매 권고를 검증해 주는 근거는 아니다.
확인하지 않은 블로그, 확률 수치, CMT 영상 내용을 검증 자료로 추가하지 않았다.

## 프로젝트 자체 판정 규칙: daily-geometry-v1

### 2026-10-06 TradingView 재검토 — 제안이며 미적용

사용자는 실제 차트 모양과 돌파 전후 상태에 맞는 점수 설계를 요청했다.
추천 검색 조합 자체를 추가 가점하는 방식과는 구분해서 논의 중이며,
새 점수표·가중치·검출 규칙이나 실매매 변경은 아직 확정하지 않았다.

- 과거 참고는 위의 2026-09-19 역머리어깨 자료다. 2026-09-21의 TradingView
  차트 표시형식 및 RSI/MACD 등 지표 참고 기록은 별도 기능이며 패턴 점수의 근거가 아니다.
- 공식 W/역머리어깨 설명은 목선 위 종가로 형성을 확인하고, 목표 미도달 상태에서
  각각 두 번째 바닥/오른쪽 어깨 아래로 내려가는 것을 실패로 설명한다.
  현재 `classicPatterns.ts`의 공통 규칙은 돌파일 경계값 반대쪽 0.5% 종가 회귀를
  무효로 처리한다. 이는 TradingView와 다른 자체 규칙이며, 단순 돌파 유지 실패와
  패턴 구조 실패를 구분하는 설계가 필요하다. 이 기록은 기존 규칙을 변경하지 않는다.
- 공식 삼각형은 종가 돌파의 실제 방향을 사용하며, `Awaiting`에 돌파 전과
  돌파 후 목표 미도달이 모두 포함될 수 있다. `Awaiting=돌파 전`으로 번역하지 않는다.
- TradingView는 목표 `Reached`, 구조 `Failed`, 판단 불가 `Indefinable`을
  구분한다. 현재 검출기에는 목표 도달 상태가 없다. 목표 도달은 과거 진행 결과이지
  새로운 진입에 가장 높은 점수를 부여할 근거가 아니다.
- 공식 W/역머리어깨의 5/5 피벗·600봉, 진행 중 모드의 미확정 마지막 극점은
  우리 3/3(깃발류 2/2) 피벗·60/120/240봉과 다르다. 후행 극점 확인 시점을
  과거 신호일로 소급하지 않아야 한다. 0.5% 돌파폭과 20봉 대비 1.5배 거래량은
  확인한 공식 문서의 보편 규칙이 아니라 KSTOCK의 자체 선택이다.
- 확인한 공식 자동 패턴 문서는 모양별 0~100 매수 점수표를 제시하지 않는다.
  별도 `Technical Ratings`는 26개 이동평균/오실레이터 계열의 조건을 집계한다.
  따라서 모양 적합도·방향·진행 상태를 먼저 정의하고, 숫자 배점과 예측력은
  KSTOCK 자체 가설로 시점 정합 자료에서 검증해야 한다.

공식 자료(2026-10-06 확인):

- [Double Bottom](https://www.tradingview.com/support/solutions/43000690659-chart-pattern-double-bottom/)
- [Inverse Head and Shoulders](https://kr.tradingview.com/support/solutions/43000690666/)
- [Triangle](https://www.tradingview.com/support/solutions/43000653217-chart-pattern-triangle/)
- [All Chart Patterns](https://www.tradingview.com/support/solutions/43000706927-all-chart-patterns/)
- [Technical Ratings](https://www.tradingview.com/support/solutions/43000614331-technical-ratings/)

### 화면 분류와 전체 항목별 근거 — 2026-10-06 추가 검토

사용자가 지적한 화면 그룹과 내부 종류 수를 구분한다. 현재 체크아웃의
`PatternControls.tsx`에서 추세·위치는 고점·저점 상승/하락, 지지대/저항대 근처의
4개 선택이다. 패턴 구조는 박스권, 쌍바닥·쌍봉, 머리어깨, 삼각수렴, 깃발·페넌트의
5개 그룹이며, 박스권을 제외한 주요 모양 그룹은 4개다. 세부 방향까지 풀면
추세·위치 4종 + 패턴 구조 12종 = 내부 16종이다. 이는 현재 코드 분류이며,
사용자가 본 배포 화면을 이번에 직접 확인한 것은 아니다. TradingView의
`All Chart Patterns` 목록 역시 16개지만 구성은 다르므로 동일 목록으로 간주하지 않는다.

다음 표는 외부 근거와 점수 설계를 위한 해석이다. 현재 검출 로직의 변경 명세나
확정 배점표가 아니다. 목표 도달은 예상 목표에 도달한 관측 결과이며 매수 점수의
최댓값이나 수익 보장을 뜻하지 않는다. 실패는 각 패턴의 목표 미도달 상황을 전제로 한다.

| 항목 | 이론/공식 설명에서 보는 구조와 확인 | 평가 시 구분할 의미 | 근거 |
| --- | --- | --- | --- |
| 고점·저점 상승 | 연속 고점과 저점이 함께 높아지는 상승 추세 | 추세 유지와 훼손; 최근 저점 이탈만으로 하락 추세 확정을 선언하지 않음 | [Fidelity 추세](https://www.fidelity.com/learning-center/trading-investing/technical-analysis/basic-concepts-trend) |
| 고점·저점 하락 | 고점과 저점이 함께 낮아지는 하락 추세 | 하락 구조와 회복 시도; 하락형을 매수 가점으로 쓰지 않음 | [Fidelity 추세](https://www.fidelity.com/learning-center/trading-investing/technical-analysis/basic-concepts-trend) |
| 지지대 근처 | 하락을 멈추게 했던 수요 가격대 | 근접·반등 확인·이탈은 별도 관측; 근접만으로 반등을 확정하지 않음 | [Fidelity 지지·저항](https://www.fidelity.com/learning-center/trading-investing/technical-analysis/support-and-resistance?print=true) |
| 저항대 근처 | 상승을 막았던 공급 가격대 | 근접·종가 돌파·이후 지지 전환을 구분; 근접만으로 돌파 가점 금지 | [Fidelity 지지·저항](https://www.fidelity.com/learning-center/trading-investing/technical-analysis/support-and-resistance?print=true) |
| 박스권 | 두 수평 경계 사이 횡보; 실제 종가 돌파 방향을 사용 | 목표는 박스 높이 참고; 목표 전 반대쪽 마지막 극점 이탈을 실패로 설명 | [TV Rectangle](https://www.tradingview.com/support/solutions/43000653216-chart-pattern-rectangle/) |
| 쌍바닥 W | 선행 하락과 유사한 두 바닥, 가운데 목선 위 종가 확인 | 목표 전 두 번째 바닥 아래 하락이 실패; 목표 폭은 목선-바닥 높이 참고 | [TV Double Bottom](https://www.tradingview.com/support/solutions/43000690659-chart-pattern-double-bottom/) |
| 쌍봉 M | 선행 상승과 유사한 두 고점, 가운데 목선 아래 종가 확인 | 목표 전 두 번째 고점 위 상승이 실패; 매수 관점의 하방 경고 | [TV Double Top](https://www.tradingview.com/support/solutions/43000653211-chart-pattern-double-top/) |
| 머리어깨 | 선행 상승, 더 높은 머리와 양 어깨, 목선 아래 종가 확인 | 목표 전 오른쪽 어깨 위 상승이 실패; 목선-머리 높이 목표 참고 | [TV H&S](https://www.tradingview.com/support/solutions/43000653213-chart-pattern-head-and-shoulders/) |
| 역머리어깨 | 선행 하락, 더 낮은 머리와 양 어깨, 목선 위 종가 확인 | 목표 전 오른쪽 어깨 아래 하락이 실패; 목선-머리 높이 목표 참고 | [TV Inverse H&S](https://kr.tradingview.com/support/solutions/43000690666/) |
| 상승삼각형 | 우리 세부분류는 수평 상단·높아지는 하단 | 이름으로 방향 확정 금지; 실제 종가 돌파 방향과 반대쪽 마지막 극점으로 결과 확인 | [TV Triangle 공통](https://www.tradingview.com/support/solutions/43000653217-chart-pattern-triangle/) |
| 하락삼각형 | 우리 세부분류는 낮아지는 상단·수평 하단 | 상방으로 돌파할 가능성을 배제하지 않음; 공통 돌파/실패 의미 적용 | [TV Triangle 공통](https://www.tradingview.com/support/solutions/43000653217-chart-pattern-triangle/) |
| 대칭삼각형 | 낮아지는 상단·높아지는 하단 사이 수렴 | 돌파 전 방향 미확정; 밑변 높이 목표 참고, 반대쪽 마지막 극점이 실패 기준 | [TV Triangle 공통](https://www.tradingview.com/support/solutions/43000653217-chart-pattern-triangle/) |
| 상승 후 깃발 | 상승 깃대 뒤 평행 채널 조정, 상단 종가 돌파 | 목표 전 채널 최저점 재이탈/반대 경계 이탈/설정 되돌림 한도 초과를 구분 | [TV Bullish Flag](https://www.tradingview.com/support/solutions/43000653209-chart-pattern-bullish-flag/) |
| 하락 후 깃발 | 하락 깃대 뒤 평행 채널 조정, 하단 종가 이탈 | 목표 전 채널 최고점 재돌파/반대 경계 돌파/설정 되돌림 한도 초과를 구분 | [TV Bearish Flag](https://www.tradingview.com/support/solutions/43000697936-chart-pattern-bearish-flag/) |
| 상승 후 페넌트 | 상승 깃대 뒤 짧은 삼각수렴, 상단 종가 돌파 | 목표 전 공식 도형 point 5 아래 이탈 또는 상방 돌파 전 하단 이탈이 실패 | [TV Bullish Pennant](https://www.tradingview.com/support/solutions/43000653215-chart-pattern-bullish-pennant/) |
| 하락 후 페넌트 | 하락 깃대 뒤 짧은 삼각수렴, 하단 종가 이탈 | 목표 전 공식 도형 point 5 위 돌파 또는 하방 이탈 전 상단 돌파가 실패 | [TV Bearish Pennant](https://www.tradingview.com/support/solutions/43000697937-chart-pattern-bearish-pennant/) |

깃발/페넌트의 목표는 깃대 높이를 참고하지만 목표 투영 기준점과 기본 허용값의
정확한 구현은 위 도움말만으로 모두 확정할 수 없다. 공식 point 5를 우리 검출기의
가변 길이 관측점 다섯 번째 원소와 단순 대응시키지 않는다. 삼각형 공식 자료는
공통 Triangle 계약이며 우리 3개 세부분류의 모든 허용값을 인증하는 자료가 아니다.

[TV 일반 패턴 교육](https://www.tradingview.com/support/solutions/43000759289-how-to-read-chart-patterns/)은
선행 추세, 종가, 거래량, 재시험과 보조지표 확인을 설명한다. 개별 자동 검출기의
상태 정의와 교육용 확인 권고는 구분한다. 재시험을 모든 종목의 필수 조건으로 만들거나
RSI/MACD 항목을 가점에 추가하는 것은 별도의 설계 결정이며 이번 검토로 승인되지 않았다.

설계 권고: 추세·위치 4개는 기존 추세·위치 요인의 역할을 재정의할 후보이며,
패턴 구조 12개는 기존 차트 유형 조회 점수를 대체할 후보다. 기존 MA 점수 위에
고점·저점/지지·저항 가점을 누적하는 결정은 하지 않았다. 형상 적합도와 매수 방향의
유효성, 미확정 후보와 돌파 확인, 목표 도달과 구조 실패를 분리하고, 겹치는 기간/모양은
같은 움직임을 중복 가점하지 않는다. 상세 배점과 통합 순위는 미확정이다.

### 현재 구현 수치 — 변경 없음

분석 범위는 일봉 60/120/240개의 실제 관측값이며 기본 120봉이다. 기존 상세 차트의
60/120/240 표시 구간과 맞추되 분석 범위와 화면 확대·이동은 분리한다. 240봉을 요청해
120봉만 있으면 **자료 부족**으로 처리한다. 120봉은 달력 6개월이나 수익 예측 기간이 아니다.

기본 최근 조건은 마지막 공개 일봉을 포함한 10봉이다. 5/10/20봉으로 선택할 수 있다.
모양 마지막 극점의 인식 가능일 또는 돌파·무효 상태변화가 이 범위 안에 있어야 한다.
지지·저항·추세의 형태 관찰은 마지막 일봉의 상태이므로 최근·돌파·거래량 선택을 적용하지 않는다.

- 일반 극점: 좌우 3봉. 깃발·페넌트: 좌우 2봉. 오른쪽 관측값이 존재해야 사용한다.
  같은 방향의 극점은 더 뚜렷한 점을 유지하고, 한 봉이 고점·저점 양쪽인 모호한 경우는 제외한다.
- W/M: 두 극점 사이 10–90봉, 각 구간 최소 3봉, 좌우 기간비 최대 3.
  깊이 최소 3%, 두 바닥/고점 차이는 가격 3%와 높이 30% 중 작은 값 이내.
  첫 극점 이전 8봉 구간의 방향도 확인한다.
- 머리어깨: 16–100봉, 머리 높이 최소 4%, 어깨 유사도·머리 돌출·목선 기울기·좌우 기간비를 검사.
- 삼각형·박스: 12–70봉, 각 경계 접촉 최소 2회, 초기 폭 최소 가격 3%.
  삼각형 끝 폭은 초기 폭의 20–80%. 모든 중간 봉이 허용오차 내에서 두 경계를 따르는지 검사한다.
  수평 허용오차는 가격 1.5%와 초기 폭 20% 중 작은 값이다.
- 깃발·페넌트: 직전 5–15봉에서 종가 순변화 8% 이상, 순변화/절대변화 합 최소 0.6,
  조정 6–20봉, 되돌림 최대 깃대 높이 50%. 깃발은 평행·역방향/수평, 페넌트는 수렴 조건을 추가한다.
- 지지·저항: 5봉 이상 떨어진 접점 둘의 차이 1.5% 이내, 최근 종가가 가격대 안쪽 2% 이내.
  마지막 접점 확인은 20봉 이내이며 그 이후 명백한 종가 이탈이 없어야 한다.
- 추세: 확정 고점 3개와 저점 3개가 각각 최소 0.5%씩 같은 방향으로 이동하고 최근 저점/고점을
  종가가 깨지 않은 상태. 이는 회귀 채널이나 향후 방향의 보장이 아니다.

**상태:** `structure` 형태 관찰, `forming` 돌파 전 후보, `confirmed` 종가 돌파·이탈 확인,
`invalidated` 반대 경계 이탈 또는 돌파 뒤 되돌림. 후보+확인 검색은 무효를 제외한다.
형태만 보인 상태를 확정 돌파로 바꾸지 않는다. 반전·지속형은 기대 방향의 반대 경계를
먼저 넘으면 무효, 삼각형·박스는 어느 방향이든 실제 통과 방향을 기록한다.

**돌파와 무효:** 종가가 해당 날짜 경계를 0.5% 초과해야 확인한다. 꼬리만 넘어서는 경우는
해당하지 않는다. 확인 후에는 돌파 당일 경계값을 고정하여 반대로 0.5% 돌아오면 무효다.
삼각형 꼭짓점 이후 두 선을 계속 연장해 성공/실패를 꾸미지 않는다. 돌파 전 수렴이 끝난
삼각형은 만료로 제외한다. 무효 뒤 재돌파가 과거 실패를 지우지는 않는다.

**거래량:** 선택 시 돌파일 거래량 / 바로 앞 20봉 평균 ≥ 1.5. 당일은 분모에서 제외하며
결측 또는 0 평균이면 확인 불가다. 기존 `vol_ratio`나 기간 평균 비율과 혼용하지 않는다.

**인식 가능일:** 오른쪽 극점 확인 전에 목선을 통과했으면 실제 통과일과 패턴 인식 가능일을
둘 다 기록하고 최근 조건에는 둘 중 늦은 날짜를 사용한다. 재생용 `asOf`는 이후 봉을 먼저
잘라낸다. 이 검사는 백테스트 수익률, 실시간 알림 또는 비재도색 보장을 제공하지 않는다.
굴러가는 분석 창이나 새 극점으로 관찰되는 후보가 달라질 수 있다.

## 데이터·성능·상태 계약

- 검색과 상세는 manifest의 요약 SHA-256을 query key로 공유한다. 마운트·다운로드 시각이나
  같은 날짜 문자열만으로 재시작하지 않는다. 최신 manifest를 읽어도 같은 해시면 결과를 유지한다.
  새로고침도 저장된 결과를 다시 읽을 뿐 브라우저 검출기를 실행하지 않는다.
- computed/reused 실행 통계는 별도 영수증이며 요약 해시에서 제외한다. 같은 원본·같은 규칙의
  재실행은 동일한 공개 요약을 만든다. 좌표·요약 무결성 실패는 갱신 필요로 표시한다.
- `_routes.json`은 `/data/*`와 `/assets/*`를 Functions에서 제외한다. D1은 이 경로에서
  사용하지 않는다. 계정 전체 사용량이 0이라는 주장은 별도 측정 없이 하지 않는다.
  공식 근거: https://developers.cloudflare.com/pages/functions/routing/
  캐시 근거: https://tanstack.com/query/latest/docs/framework/react/guides/important-defaults
- 정식 release 빌드는 분석 자료의 존재·해시·스캔 원본 일치를 검사한다. 자료가 없으면
  이전 성공 배포를 유지하고 방문자에게 전 종목 검사를 떠넘기는 fallback은 금지한다.

- 기존 데이터 내보내기 트랜잭션에서 공개 일봉과 원래 스캔 지표를 사용한다. 비공개 계좌·주문 호출 없음.
- `precompute_public_chart_analysis.py`가 공통 조건을 투영하고 Node의 동일 순수 검출기를 배치 실행한다.
  별도 수집기·스케줄러 없이 기존 export → 품질 검사 → 봉인 → 게시 순서를 따른다.
- `/data/chart-analysis.json`은 세 분석 기간의 검색용 관측 요약이다. 브라우저는 이를 한 번 읽고,
  기존 산업·숫자 조건과 함께 페이지 분할 전에 필터링한다. 전 종목 일봉 다운로드·브라우저 재검출은 없다.
- 상세 좌표는 `data/chart-analysis/{code}-{sha256}.json`에 저장한다. 원본 일봉 해시·계산 코드 해시·
  스캔 기준일·실제 인식 가능일을 보존한다. manifest는 요약과 모든 상세 파일을 포함한다.
  종목 화면은 파일 해시와 표시 일봉의 OHLCV 해시가 일치할 때만 보조선을 그린다.
- 일봉 또는 계산 정체성이 바뀌면 재계산하고, 같은 입력은 이전 검증 결과를 재사용한다.
  다른 분석 기간에서 같은 종목·종류·실제 극점이 재관측되면 동일 eventId를 사용한다.
  삼각형/페넌트의 기간·극점 정의는 그대로이므로 서로 다른 검출을 임의의 부모·자식으로 삭제하지 않는다.
- 요약 로드 실패·자료 부족·일봉 오류·미검출을 구분한다. 부족한 240봉을 120봉으로 축소하지 않는다.
  검색 조합의 기존 20·60일 지표는 패턴 분석 범위와 독립적이며 추가 가점은 없다.
- 최초 도입은 검증된 운영 데이터의 별도 staging 복사본에서 같은 exporter 구성요소의
  `--attach-manifest` 모드로 생성할 수 있다. 원래 데이터 날짜·가격·점수는 바꾸지 않고 full 품질 검사,
  sealed build, 브라우저 검증을 거친다. UI-only 게시 경로에는 해당하지 않는다.
- 날짜 형식·정렬·중복, 양수 OHLC, 고저 관계를 검증한다. 주식분할·배당 등 조정의 적절성이나
  공급자 오류까지 인증하는 것은 아니다. 비정상 급변은 실제 패턴처럼 보일 수 있다.
- 종목별 마지막 일봉 날짜를 표시하고 10일 넘은 자료는 과거 자료라고 경고한다.
  서로 다른 기준일을 오늘의 동일 시점 스크리닝처럼 설명하지 않는다.
- 상세의 보조선은 실제 날짜와 가격 좌표에 붙이며 확대/이동 때 다시 투영하고 가격 영역에
  클리핑한다. 사용자가 그린 선, 이동평균, 캔들 선택과 충돌하지 않는 선택적 표시다.

## 소스·검사·복구

- `public-web/src/features/chartPatterns/classicPatterns.ts`: 프레임워크 독립 순수 검출기·계약의 단일 구현.
  서버 배치가 직접 사용하며 브라우저 진입점 `patternPresentation.ts`에는 검출기를 노출하지 않는다.
- 같은 폴더 `usePatternScan.ts`, `publishedAnalysis.ts`, `usePublishedPatternDetail.ts`: 저장된 요약·좌표 읽기와 입력 일치 검사.
- `shared/analysis/chart_setups.py`: 기존 수치 조합의 공통 정의 및 대표분류 호환 우선순위.
- `scripts/precompute_public_chart_analysis.py/.mjs`, `verify_chart_analysis.py`: 생성·재사용·요약/상세/일봉 정합성 검증.
- `PatternControls.tsx`, `PatternInspector.tsx`, `patterns.css`: 설명·필터·관측 근거.
- `ui-shared/components/StockPriceChart.tsx`: 선택적 범용 날짜/가격 오버레이. 검출·점수 계산 없음.
- `classicPatterns.test.mjs`: 합성 양성/음성·시간순서·결측·URL 회귀검사.
- `verify_browser.py`: 실제 공개 데이터와 화면 앵커·확대·기간·모바일·뒤로가기·오류/재시도 검사.

실행: `node --test public-web/src/features/chartPatterns/classicPatterns.test.mjs` 및
`.venv\Scripts\python.exe public-web/src/features/chartPatterns/verify_browser.py --base-url <검증주소>`.
실제 종목 검출은 합성 테스트와 별도이며 정답 라벨/적중률 연구가 아니다.
배포·브라우저 영수증과 실제 데이터 관찰은 일일 이력에서 구분해 기록한다.
이 단계는 수익률 검증이나 날짜별 연구용 신호 테이프 구축이 아니다. 실매매 소비·패턴 배점 변경은 별도 검증 이후의 작업이다.
복구는 코드의 명시적 revert 또는 직전 검증된 코드·데이터 정적 배포 쌍으로 수행하며 시장 데이터·계좌 상태를
되돌리지 않는다. 화면에서는 모양 필터 해제만으로 기존 검색을 그대로 사용할 수 있다.
