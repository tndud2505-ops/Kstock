# KIWOM OpenAPI+ 개발가이드 상세 정리

작성일: 2026-05-02
기준 원본:

- `docs/official/kiwoom/kiwoom_openapi_plus_devguide_ver_1.7.pdf`
- `docs/official/kiwoom/kiwoom_openapi_plus_service_intro.html`

이 문서는 키움증권 공식 `OpenAPI+ 개발가이드 PDF`를 장별로 다시 풀어쓴 작업용 MD다.
목표는 원문을 대체하는 것이 아니라, `원문을 읽을 때 바로 실무에 연결되게` 정리하는 것이다.

---

## 1. 이 문서를 어떻게 쓰면 좋은가

아래처럼 나눠서 보면 된다.

1. 설치/로그인 문제
   - 1장, 2장
2. TR 조회 구현
   - 5장, 6장
3. 실시간 시세/호가 구현
   - 6장, 8장, 9.2절
4. 조건검색 구현
   - 6장, 9.1절
5. 차트 대량 수신
   - 6장 `GetCommDataEx`, 9.3절
6. 주문/체결/잔고 처리
   - 6장 `SendOrder`, `SendOrderCredit`, `GetChejanData`, `OnReceiveChejanData`

현재 `C:\DeVelop\KIWOM` 프로젝트 기준으로는
`REST API`보다 `OpenAPI+`가 우선이고,
이 문서는 특히 `collector`, `scan`, `실시간`, `조건검색`, `주문 연동` 작업에 맞춰 읽는 편이 좋다.

---

## 2. 공식 문서의 큰 결론

공식 가이드에서 먼저 확정되는 사실은 아래와 같다.

- 키움 OpenAPI+는 `Windows COM/OCX` 기반이다.
- 로그인은 단순 함수 반환값으로 끝나지 않고 `이벤트 기반`으로 완료를 확인해야 한다.
- TR 조회는 `SetInputValue -> CommRqData -> OnReceiveTrData -> GetCommData/GetRepeatCnt` 흐름이다.
- 실시간은 `SetRealReg`로 등록하고 `SetRealRemove` 또는 `DisconnectRealData`로 반드시 정리해야 한다.
- 조건검색은 HTS에 저장된 사용자 조건을 불러오는 방식이며, API 안에서 조건식을 직접 설계하는 구조가 아니다.
- 차트처럼 반복 데이터가 큰 조회는 `GetCommDataEx`로 배열 수신하는 것이 낫다.
- 서버 과부하, 화면번호 관리, 실시간 등록 해제 누락, 조건검색 중지 누락이 흔한 장애 포인트다.

---

## 3. 1장 설치 및 개발환경

### 3.1 설치

공식 가이드는 OpenAPI+ 모듈을 홈페이지에서 내려받아 설치하라고 안내한다.
설치 후 OCX가 레지스트리에 등록되며, 개발자가 따로 다시 등록하지 않아도 된다고 설명한다.

실무 해석:

- 이 API는 브라우저 네이티브 API가 아니라 `로컬 Windows 구성요소`다.
- 그래서 `32-bit Python + Windows + COM` 제약이 프로젝트 구조에 직접 영향을 준다.
- 현재 저장소의 `kiwoom_client.py`가 데스크탑 쪽 경계에 남아 있어야 하는 이유도 여기서 나온다.

### 3.2 개발환경

가이드의 핵심 표현은 다음 요지다.

- OCX 컨트롤 기반
- Windows 환경
- VB, Excel, 웹기반, MFC 등 가능
- TR 이름을 찾아 OCX 함수 호출 방식으로 데이터 요청

실무 해석:

- "웹기반 가능"은 브라우저에서 직접 OpenAPI를 쓰라는 뜻이 아니라,
  결국 `Windows OCX를 포함한 호스트 프로세스`가 필요하다는 뜻으로 이해하는 편이 안전하다.
- 현재 프로젝트에서 Web/PWA가 있어도 실제 Kiwoom 경계는 Python/Windows 쪽에 남아야 한다.

---

## 4. 2장 접속하기

### 4.1 로그인 및 버전처리

공식 가이드는 로그인 시 `버전처리`가 끼어들 수 있고,
버전처리 안내 팝업이 뜨면 API 관련 프로그램을 모두 종료한 뒤 재실행해야 한다고 설명한다.

실무 포인트:

- `CommConnect()` 호출만으로 로그인 완료를 단정하면 안 된다.
- 로그인 성공 여부는 `OnEventConnect`에서 확인해야 한다.
- 버전처리 중에는 프로그램이 걸리거나 멈춘 것처럼 보일 수 있다.
- 자동화 환경에서 로그인 실패로 보이는 사례 중 일부는 실제로 `버전처리 미완료`일 수 있다.

### 4.2 모의투자 접속

공식 가이드는 로그인창의 `모의투자 접속` 체크를 통해 모의 환경에 들어간다고 안내한다.

실무 포인트:

- 실서버와 모의투자는 동작 차이와 제한 차이가 있다.
- 주문/체결/신용 기능은 모의투자에서 일부 제약이 걸릴 수 있다.
- 테스트 자동화와 실거래 로직을 같은 성공 기준으로 보면 안 된다.

---

## 5. 3장 KOA Studio 활용하기

KOA Studio는 공식적으로 아래를 확인하는 도구다.

- TR 목록
- 입력값/출력값
- 실시간 타입
- FID 번호
- 샘플 코드

실무적으로는 거의 `TR/FID 사전`처럼 써야 한다.

### 5.1 KOA Studio를 먼저 켜야 하는 경우

- 어떤 TR의 입력 항목명이 정확히 뭔지 모를 때
- 멀티 레코드와 싱글 레코드 구분이 헷갈릴 때
- 실시간 타입과 FID 조합이 불명확할 때
- API 응답은 오는데 현재 코드 파싱이 맞는지 의심될 때

### 5.2 프로젝트 기준 의미

이 저장소에서 TR 기반 수집 로직을 수정할 때는
아래 세 가지를 같이 보는 편이 좋다.

1. KOA Studio의 TR 정의
2. `kiwoom_client.py`
3. `domains/scan/market_data_collector_infra.py`

---

## 6. 4장 프로그램 구성 파일

공식 가이드는 설치 후 아래 계열 파일이 생긴다고 설명한다.

- 라이브러리 파일
  - `KHOpenAPI.ocx`
  - `OPCommApi.dll`
  - `OPComms.dll`
  - `OPSecurity.dll`
  - 기타 모듈

- 데이터 파일
  - `OPTxxxxx.enc`
  - `OPWxxxxx.enc`

- 시스템 파일
  - `jongacc.dat`
  - `OPComms.ini`

실무 해석:

- OpenAPI는 단일 라이브러리 호출이 아니라, 여러 통신/암호화/데이터 파일에 의존한다.
- 실행 환경이 어긋나면 단순 Python 코드 문제가 아니라 `설치/환경 문제`일 가능성도 높다.
- 조건검색 임시파일도 시스템 폴더 쪽에 생성되므로, 파일 기반 상태를 완전히 무시하면 안 된다.

---

## 7. 5장 OpenAPI 명세서

### 7.1 컨트롤 정체성

가이드는 OpenAPI 컨트롤이 `ActiveX Control (OCX)`이며,
Windows에 등록되어 있어야 사용 가능하다고 명시한다.

이 한 줄이 아키텍처를 거의 결정한다.

- 프론트엔드가 직접 붙는 구조가 아니다.
- 백엔드 중에서도 COM 가능한 호스트 프로세스가 필요하다.
- 현재 프로젝트에서 Kiwoom 경계를 웹 백엔드 일반 프로세스로 완전히 옮기기 어렵다.

### 7.2 식별자 GUID

가이드는 Control, Dispatch, Event, Module용 GUID를 제공한다.
일반적인 Python 래핑에서는 직접 쓸 일이 많지 않지만,
COM 등록 이상이나 저수준 연동 문제를 파고들 때 중요하다.

### 7.3 메소드 목록을 실무 관점으로 재분류

공식 목록은 길지만 실무상 아래 묶음으로 보는 편이 훨씬 낫다.

#### 연결/세션

- `CommConnect`
- `GetConnectState`
- `GetLoginInfo`
- `SetInfoData`

#### TR 조회

- `SetInputValue`
- `CommRqData`
- `GetRepeatCnt`
- `GetCommData`
- `GetOutputValue`
- `GetDataCount`
- `CommKwRqData`
- `GetCommDataEx`

#### 실시간

- `SetRealReg`
- `SetRealRemove`
- `DisconnectRealData`
- `GetCommRealData`

#### 조건검색

- `GetConditionLoad`
- `GetConditionNameList`
- `SendCondition`
- `SendConditionStop`

#### 주문/체결/잔고

- `SendOrder`
- `SendOrderCredit`
- `GetChejanData`

#### 메타/종목 사전

- `GetCodeListByMarket`
- `GetMasterCodeName`
- `GetMasterListedStockCnt`
- `GetMasterConstruction`
- `GetMasterListedStockDate`
- `GetMasterLastPrice`
- `GetMasterStockState`

### 7.4 이벤트 목록을 실무 관점으로 재분류

- 로그인 결과
  - `OnEventConnect`

- TR 응답
  - `OnReceiveTrData`
  - `OnReceiveMsg`

- 실시간 수신
  - `OnReceiveRealData`

- 주문/체결/잔고
  - `OnReceiveChejanData`

- 조건검색
  - `OnReceiveConditionVer`
  - `OnReceiveTrCondition`
  - `OnReceiveRealCondition`

핵심은 `함수 호출 중심`으로 보면 안 되고, `이벤트 수신 중심`으로 봐야 한다는 점이다.

---

## 8. 6장 제어 함수 상세명세서

이 장이 실무에서 가장 중요하다.

### 8.1 연결과 세션

#### `CommConnect()`

- 로그인창을 띄운다.
- 반환값만 보고 성공/실패를 판정하지 않는다.
- 성공 여부는 `OnEventConnect`에서 본다.

실무 메모:

- 로그인 함수 호출 후 대기/폴링/이벤트 연결 설계가 필요하다.
- 자동 로그인처럼 보여도 실제로는 UI 로그인창 흐름에 종속된다.

#### `GetConnectState()`

- `0`: 미연결
- `1`: 연결완료

실무 메모:

- TR 호출 전 사전 체크용으로 매우 중요하다.
- 복구 로직이나 주기적 상태 점검의 기준점으로 쓰기 좋다.

#### `GetLoginInfo(tag)`

주요 태그:

- `ACCOUNT_CNT`
- `ACCNO`
- `USER_ID`
- `USER_NAME`
- `KEY_BSECGB`
- `FIREW_SECGB`

실무 메모:

- 계좌 기반 기능 진입 전에 계정 컨텍스트 확인용으로 좋다.
- 계좌번호가 여러 개인 경우 분기 처리의 출발점이 된다.

### 8.2 TR 조회

#### 표준 흐름

공식 가이드를 실무 플로우로 다시 쓰면 아래와 같다.

1. `SetInputValue()`로 입력값 세팅
2. `CommRqData()`로 TR 송신
3. `OnReceiveTrData()`에서 응답 수신 시점 확인
4. `GetRepeatCnt()` 또는 `GetDataCount()`로 반복 수 확인
5. `GetCommData()` 또는 `GetOutputValue()`로 값 추출
6. `sPreNext == "2"`이면 연속조회 수행

#### `SetInputValue(id, value)`

- TR 입력항목을 요청 전에 세팅한다.
- KOA Studio에서 본 입력 항목명과 정확히 맞아야 한다.

실무 메모:

- 항목명 오타는 조용히 실패를 만들기 쉽다.
- 입력값 타입보다 `항목명 문자열 정확성`이 더 자주 문제를 일으킨다.

#### `CommRqData(sRQName, sTrCode, nPrevNext, sScreenNo)`

- `nPrevNext`
  - `0`: 일반조회
  - `2`: 연속조회
- `sScreenNo`
  - 4자리 화면번호

공식 문서가 직접 적는 대표 오류:

- `OP_ERR_SISE_OVERFLOW`
- `OP_ERR_RQ_STRUCT_FAIL`
- `OP_ERR_RQ_STRING_FAIL`

실무 메모:

- 화면번호 충돌을 관리해야 한다.
- 연속조회 가능한 TR은 `nPrevNext` 처리 루프를 따로 가져가는 편이 안전하다.
- 과도한 조회는 실제 차단 위험이 있다.

#### `OnReceiveTrData(...)`

- TR 응답이 도착하는 시점이다.
- `sRQName`, `sTrCode`는 원 요청과 매핑된다.
- `sPreNext`로 연속조회 여부를 확인한다.

실무 메모:

- 요청-응답 매핑 키로 `sRQName`을 잘 써야 한다.
- 하나의 공용 콜백에서 여러 TR을 처리할 때 분기 키가 된다.

#### `GetRepeatCnt(tr, record)`

- 멀티 레코드 반복 수를 반환한다.

실무 메모:

- 차트, 다건 조회, 계좌 내역에서 빠지면 안 되는 함수다.
- `GetCommData()`를 단건처럼만 쓰면 멀티 레코드를 잃는다.

#### `GetCommData(tr, record, index, itemName)`

- 수신 데이터를 항목명 기반으로 읽는다.

실무 메모:

- 현재 프로젝트의 일반적인 TR 파싱은 이 계열이 기본이다.
- 유지보수성은 좋지만, 대량 차트 데이터에는 비효율적일 수 있다.

#### `GetCommDataEx(tr, recordName)`

- 차트처럼 반복 데이터가 많은 조회를 배열로 한 번에 받는다.

실무 메모:

- 분봉/일봉 같은 대량 차트는 이 함수가 실용적이다.
- 컬럼 순서는 KOA Studio의 출력 항목 순서를 기준으로 해석해야 한다.
- 프로젝트의 대량 데이터 수집 성능을 개선하려면 가장 먼저 검토할 함수다.

#### `CommKwRqData(...)`

- 복수 종목 관심종목 조회용 TR 송신 함수다.
- 코드 리스트는 `;`로 구분한다.

실무 메모:

- 대량 종목을 한 번에 조회하는 루틴에서 고려할 가치가 있다.
- 다만 모든 수집을 이 함수 하나로 단순화할 수 있다고 보면 안 된다.

### 8.3 실시간

#### `SetRealReg(screenNo, codeList, fidList, optType)`

- 실시간 등록 함수
- `optType`
  - `"0"`: 마지막 등록만 유지
  - `"1"`: 기존 등록에 추가

공식 제약:

- 종목 개수와 FID 개수는 각각 한 번에 100개까지
- 최초 등록은 `"0"`, 이후 추가는 `"1"`이 권장 흐름

실무 메모:

- 화면별 등록 상태를 별도 자료구조로 관리하는 편이 좋다.
- `"0"`와 `"1"`을 섞어 잘못 쓰면 이전 등록이 조용히 사라질 수 있다.

#### `SetRealRemove(scrNo, delCode)`

- `SetRealReg()`로 등록한 종목만 해제 가능

실무 메모:

- 화면 종료 시 정리 누락이 생기면 실시간 구독이 꼬이기 쉽다.
- 운영형 프로그램은 해제 루틴을 명시적으로 가져가야 한다.

#### `DisconnectRealData(screenNo)`

- 특정 화면 내 전체 실시간 요청 제거

실무 메모:

- 공식 문서는 화면 종료 시 반드시 호출하라고 적는다.
- `SetRealRemove`와 함께 정리 정책을 분리해서 쓰는 것이 좋다.

#### `OnReceiveRealData(code, realType, realData)`

- 실시간 데이터를 받은 시점 이벤트

실무 메모:

- 실제 값 파싱은 `GetCommRealData(code, fid)`로 다시 읽는 구조다.
- `realType`에 따라 FID 묶음 해석이 달라진다.

### 8.4 조건검색

조건검색은 공식 문서상 `HTS 저장 조건을 불러와 API로 조회/실시간 수신`하는 구조다.

#### 표준 흐름

1. HTS에서 조건식 작성/저장
2. `GetConditionLoad()` 호출
3. `OnReceiveConditionVer()`에서 로컬 저장 성공 확인
4. `GetConditionNameList()`로 조건명 목록 파싱
5. `SendCondition()`으로 일반조회 또는 실시간조회 시작
6. `OnReceiveTrCondition()`으로 최초 목록 수신
7. `OnReceiveRealCondition()`으로 편입/이탈 실시간 수신
8. 종료 시 `SendConditionStop()` 호출

#### `GetConditionLoad()`

- 서버 조건식을 로컬 임시 파일로 저장
- 최소 한 번 호출해야 조건검색 가능

실무 메모:

- HTS에서 조건 수정 후 최신 조건을 다시 쓰려면 재호출이 필요하다.
- 임시 파일 저장 성공 확인 전 다음 단계로 가면 안 된다.

#### `GetConditionNameList()`

- `인덱스^조건명;인덱스^조건명;...` 형태 문자열 반환

실무 메모:

- 단순 리스트가 아니라 파싱 로직이 필요하다.
- UI에서 조건 선택 컴포넌트를 만들 때 이 반환 형식을 그대로 모델링하면 편하다.

#### `SendCondition(screen, name, index, search)`

- `0`: 일반조회
- `1`: 실시간조회
- `2`: 연속조회

실무 메모:

- 실시간조회는 화면 개수 제한이 있다.
- 응답이 많을 수 있으므로 `OnReceiveTrCondition`과 `OnReceiveRealCondition`을 분리해 처리해야 한다.

#### `SendConditionStop(screen, name, index)`

- 실시간 조건검색 중지

공식 문서 핵심:

- 실시간 조건검색은 화면당 최대 10개 제한
- 더 이상 안 쓰는 조건은 반드시 중지해야 카운트에서 빠진다

실무 메모:

- 조건을 바꾸기 전 이전 조건을 중지하지 않으면 누적 제한에 걸릴 수 있다.
- 화면 종료 시에도 전부 정리해야 한다.

#### `OnReceiveTrCondition(...)`

- 조건검색 일반조회 응답
- 종목코드 리스트는 `;` 구분 문자열
- `nNext == 2`면 연속조회 있음

#### `OnReceiveRealCondition(...)`

- 편입은 `"I"`
- 이탈은 `"D"`

실무 메모:

- 스크리너나 watchlist 알림에 매우 유용하다.
- "현재 조건 충족 종목 전체"와 "지금 막 편입/이탈한 종목"은 의미가 다르므로 데이터 모델도 분리하는 편이 좋다.

### 8.5 주문/체결/잔고

#### `SendOrder(...)`

- 현금 주문 전송
- 주문유형, 호가구분, 원주문번호 체계를 정확히 맞춰야 한다.

대표 호가구분:

- `00`: 지정가
- `03`: 시장가
- `05`: 조건부지정가
- `06`: 최유리지정가
- `07`: 최우선지정가
- `10`: 지정가IOC
- `13`: 시장가IOC
- `16`: 최유리IOC
- `20`: 지정가FOK
- `23`: 시장가FOK
- `26`: 최유리FOK
- `61`: 장전시간외종가
- `62`: 시간외단일가
- `81`: 장후시간외종가

실무 메모:

- 시장가류 주문은 가격을 넣지 않는 규칙이 있다.
- 신규/정정/취소는 `nOrderType`과 `sOrgOrderNo` 조합이 중요하다.

#### `SendOrderCredit(...)`

- 신용 주문 전용 함수
- `sCreditGb`, `sLoanDate`가 핵심

공식 값:

- `03`: 신용매수
- `33`: 융자상환
- `99`: 융자합

실무 메모:

- 대출일은 단순 옵션이 아니라 필수 의미 값이다.
- `OPW00005`, `OPW00004`로 대출일 확인 후 주문해야 한다.

#### `OnReceiveChejanData(gubun, itemCnt, fidList)`

- 주문체결/잔고 이벤트
- `sGubun`
  - `0`: 주문체결통보
  - `1`: 국내주식 잔고통보
  - `4`: 파생상품 잔고통보

실무 메모:

- 주문 요청 성공과 실제 체결/잔고 반영은 분리해 다뤄야 한다.
- UI, 상태저장, 리스크 엔진은 이 이벤트 기반으로 갱신하는 편이 맞다.

### 8.6 메타/사전 조회

아래 함수들은 종목 메타 정규화에 유용하다.

- `GetCodeListByMarket`
- `GetMasterCodeName`
- `GetMasterListedStockCnt`
- `GetMasterConstruction`
- `GetMasterListedStockDate`
- `GetMasterLastPrice`
- `GetMasterStockState`

실무 메모:

- 스캔 유니버스 구축
- 상장일/상장주식수 보강
- 거래정지/투자경고 등 상태 필터링

같은 전처리에 바로 연결할 수 있다.

---

## 9. 7장 에러코드표

공식 표는 길지만 실무상 아래처럼 묶는 게 좋다.

### 9.1 연결/인증 계열

- `-100` 사용자정보 교환실패
- `-101` 서버접속 실패
- `-102` 버전처리 실패
- `-103` 개인방화벽 실패
- `-106` 통신 연결종료

### 9.2 조회/TR 계열

- `-200` 시세조회 과부하
- `-201` 전문작성 초기화 실패
- `-202` 전문작성 입력값 오류
- `-203` 데이터 없음
- `-204` 조회 가능한 종목수 초과
- `-205` 데이터수신 실패
- `-206` 조회 가능한 FID수 초과
- `-207` 실시간 해제 오류

### 9.3 조건검색 계열

- `-11` 조건번호 없음
- `-12` 조건번호와 조건식 불일치
- `-13` 조건검색 조회요청 초과

### 9.4 주문 계열

- `-300` 주문 입력값 오류
- `-301` 계좌 비밀번호 없음
- `-302` 타인계좌사용 오류
- `-307` 주문전송 실패
- `-308`, `-311` 주문전송 과부하
- `-340` 계좌정보없음
- `-500` 종목코드없음

실무 결론:

- collector 쪽은 `-200`, `-202`, `-205`를 특히 자주 보게 된다.
- 주문 쪽은 요청 성공보다 체결 이벤트 확인까지 포함해야 정상 처리라고 봐야 한다.

---

## 10. 8장 실시간 FID

공식 PDF는 매우 많은 FID를 제공한다.
실무상 현재 프로젝트에 바로 중요한 묶음만 먼저 기억하면 된다.

### 10.1 주식시세 / 주식체결

자주 쓰는 FID:

- `10`: 현재가
- `11`: 전일 대비
- `12`: 등락율
- `13`: 누적거래량
- `14`: 누적거래대금
- `16`: 시가
- `17`: 고가
- `18`: 저가
- `20`: 체결시간
- `27`: 최우선 매도호가
- `28`: 최우선 매수호가
- `30`: 전일거래량 대비 비율
- `228`: 체결강도
- `290`: 장구분
- `311`: 시가총액(억)

이 묶음은 실시간 스캐너, 상태바, 종목 상세 요약에 바로 쓰기 좋다.

### 10.2 주식호가잔량

공식 문서는 1호가부터 10호가까지의 가격, 잔량, 직전대비를 제공한다.
또 총매도잔량, 총매수잔량, 순매수잔량, 비율, 예상체결가도 준다.

실무 해석:

- 단순 현재가 모니터링이 아니라 호가 기반 진입/이탈 로직을 만들 수 있다.
- 다만 FID 수가 많아져 등록 수 제한을 금방 건드릴 수 있으니 구독 설계를 따로 해야 한다.

### 10.3 주문체결 / 잔고

체결/잔고 FID는 `OnReceiveChejanData`와 같이 봐야 한다.
이 구간은 자동매매와 포지션 관리에서 중요하지만,
현재 프로젝트에서 모든 FID를 다 쓰는 단계는 아니므로 필요 시 원문 PDF를 같이 보는 편이 낫다.

실무 권장:

- 우선 체결가, 체결수량, 주문번호, 원주문번호, 보유수량, 주문상태 중심으로 좁혀 설계한다.

---

## 11. 9장 추가 기능 가이드

### 11.1 조건검색 실시간 가이드

공식 문서를 절차로 다시 쓰면 아래와 같다.

1. HTS에서 사용자 조건식 저장
2. `GetConditionLoad()` 호출
3. `OnReceiveConditionVer()` 성공 확인
4. `GetConditionNameList()` 파싱
5. `SendCondition(..., 0)` 또는 `SendCondition(..., 1)` 호출
6. 최초 목록은 `OnReceiveTrCondition()`
7. 실시간 편입/이탈은 `OnReceiveRealCondition()`
8. 종료 시 `SendConditionStop()`

공식 제약:

- 실시간 조건검색 화면 수 제한이 있다.
- 연속조회는 `nNext == 2`일 때 이어서 해야 한다.

실무 결론:

- "조건검색 자체"보다 "조건검색 수명주기 관리"가 더 중요하다.
- 조건 변경, 화면 종료, 세션 재시작 때 정리 루틴이 있어야 한다.

### 11.2 실시간 등록/해제 가이드

공식 요약:

- `SetRealReg()`로 등록
- `SetRealRemove()`로 종목/화면 단위 해제
- `"ALL", "ALL"` 조합으로 전체 해제 가능

실무 결론:

- 실시간은 등록보다 해제가 중요하다.
- 화면번호와 종목 목록을 코드 내부에서 명시적으로 추적해야 운영 중 꼬임이 줄어든다.

### 11.3 대량 DATA(차트조회) 수신

공식 핵심:

- 반복 데이터가 큰 차트 조회는 `GetCommDataEx()`로 한꺼번에 받는다.
- 컬럼 위치는 KOA Studio 출력 항목 순서를 따른다.

실무 결론:

- 일봉/분봉 대량 수집은 이 방식을 우선 검토해야 한다.
- 단건 `GetCommData()` 반복보다 성능과 구현 단순성이 나아질 수 있다.

---

## 12. 10장 신용주문 가이드

공식 문서가 강조하는 핵심은 `대출일`이다.

### 12.1 공식 규칙

- 신용주문 대상은 자기융자 중심
- 함수는 `SendOrderCredit()`
- 신용매수
  - 구분값 `03`
  - 대출일 공백
- 융자상환
  - 구분값 `33`
  - 종목별 대출일 필요
- 융자합
  - 구분값 `99`
  - 대출일 `99991231`
  - 신용잔고 5개 이하에서만 가능

### 12.2 실무 결론

- 신용주문은 `주문 함수 호출`보다 `사전 계좌 상태 조회`가 먼저다.
- `OPW00005`, `OPW00004`를 묶어서 설계해야 한다.
- 모의투자 기준으로 충분히 재현되지 않을 수 있으므로 실거래 검증 계획이 따로 필요하다.

---

## 13. 현재 프로젝트에 바로 연결되는 해석

### 13.1 collector

가장 직접적으로 연결되는 공식 포인트:

- `CommRqData`
- `SetInputValue`
- `OnReceiveTrData`
- `GetRepeatCnt`
- `GetCommDataEx`
- 과부하/연속조회 규칙

연결 코드:

- `kiwoom_client.py`
- `domains/scan/market_data_collector_infra.py`
- `domains/scan/scan_service_application.py`

### 13.2 실시간 스캐너/모니터

가장 직접적으로 연결되는 공식 포인트:

- `SetRealReg`
- `SetRealRemove`
- `DisconnectRealData`
- `OnReceiveRealData`
- 주식시세/주식체결/호가잔량 FID

### 13.3 조건검색

가장 직접적으로 연결되는 공식 포인트:

- `GetConditionLoad`
- `GetConditionNameList`
- `SendCondition`
- `SendConditionStop`
- `OnReceiveTrCondition`
- `OnReceiveRealCondition`

### 13.4 자동매매

가장 직접적으로 연결되는 공식 포인트:

- `SendOrder`
- `SendOrderCredit`
- `GetChejanData`
- `OnReceiveChejanData`
- 주문/잔고 관련 에러코드

---

## 14. 공식 문서 기준으로 꼭 지켜야 할 운영 규칙

1. 로그인 성공은 `OnEventConnect`로 확인한다.
2. TR은 `CommRqData`만 호출하고 끝내지 말고 `OnReceiveTrData`까지 묶어 처리한다.
3. 연속조회 가능한 TR은 `sPreNext`를 확인한다.
4. 실시간 등록 후에는 반드시 해제 루틴을 둔다.
5. 조건검색 실시간은 반드시 `SendConditionStop`으로 정리한다.
6. 과도한 조회는 실제 차단 사유가 될 수 있다.
7. 차트 대량 조회는 `GetCommDataEx`를 우선 검토한다.
8. 주문 성공 여부는 반환값만이 아니라 체결/잔고 이벤트까지 확인한다.

---

## 15. 같이 보면 좋은 로컬 문서

- `docs/reference/kiwoom/KIWOOM_OPENAPI_COLLECTOR_REFERENCE.md`
  - 현재 프로젝트 맞춤형 collector 요약

- `docs/KIWOOM_OFFICIAL_API_SOURCE_INDEX.md`
  - 공식 원본 파일 위치 인덱스

- `docs/architecture/project_structure_and_dataflow.md`
  - 이 규칙을 현재 코드 어디에 반영할지 판단하는 구조 문서

---

## 16. 요약

공식 OpenAPI+ 개발가이드는 단순 함수 목록 문서가 아니다.
실제로는 아래 네 가지를 규정하는 문서에 가깝다.

- 실행 환경 제약: Windows COM/OCX
- 통신 모델: 요청 후 이벤트 수신
- 운영 제약: 조회 과부하, 화면번호, 실시간 해제, 조건검색 제한
- 구현 기준: TR/실시간/조건검색/주문 각각의 표준 흐름

현재 `KIWOM` 프로젝트에서 가장 중요한 해석은 이거다.

- `데이터를 가져오는 코드`보다
- `이벤트, 화면번호, 연속조회, 실시간 해제, 조건검색 수명주기`를
- 더 엄격하게 관리해야 안정성이 올라간다.
