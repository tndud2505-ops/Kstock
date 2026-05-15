# KIWOM OpenAPI Collector Reference

작성일: 2026-05-02
대상: `KIWOM` 프로젝트의 수집기(collector), 스캔, 메타 수집, 실시간 수신 개선 작업

---

## 0. 공식 원본 로컬 저장본

이 문서의 원본으로 받은 공식 파일은 아래 경로에 있다.

- `docs/official/kiwoom/kiwoom_openapi_plus_service_intro.html`
- `docs/official/kiwoom/kiwoom_openapi_plus_devguide_ver_1.7.pdf`
- `docs/official/kiwoom/kiwoom_rest_service_info.html`
- `docs/official/kiwoom/kiwoom_rest_api_guide.html`

원본 파일 위치만 빠르게 보고 싶으면 아래 문서를 먼저 보면 된다.

- `docs/reference/kiwoom/KIWOOM_OFFICIAL_API_SOURCE_INDEX.md`

---

## 1. 이 문서의 목적

이 문서는 키움 공식 API 문서 중에서 `수집기 작업에 직접 필요한 내용만` 다시 정리한 작업용 MD다.

특히 아래를 빠르게 판단할 수 있도록 구성했다.

- 현재 프로젝트가 어떤 키움 API 계열을 쓰는지
- 로그인, TR 조회, 연속조회, 실시간 등록, 조건검색의 공식 규칙이 무엇인지
- 현재 코드에서 어디를 고쳐야 collector 품질이 올라가는지
- 작업 전에 어떤 문서를 먼저 읽어야 하는지

---

## 2. 공식 문서 원본

수집기 작업 시 아래 공식 문서를 기준으로 판단한다.

### 2.1 OpenAPI+ 서비스 소개

- 키움 Open API+ 안내:
  - https://www.kiwoom.com/m/customer/download/VOpenApiInfoView

핵심 포인트:

- Open API+는 키움이 제공하는 Windows COM/OCX 기반 API다.
- 개발가이드와 KOA Studio를 함께 제공한다.
- 테스트를 위해 모의투자 접속을 지원한다.
- 과도한 조회로 서버 부하가 발생하면 접속이 차단될 수 있다.

### 2.2 OpenAPI+ 개발가이드

- 키움 OpenAPI+ 개발가이드 PDF:
  - https://download.kiwoom.com/web/openapi/kiwoom_openapi_plus_devguide_ver_1.7.pdf

이 문서가 현재 collector 작업의 핵심 기준이다.

### 2.3 REST API 포털

- 키움 REST API 이용안내:
  - https://openapi.kiwoom.com/intro/serviceInfo
- 키움 REST API 가이드:
  - https://openapi.kiwoom.com/guide/apiguide

REST API는 별도 App Key/App Secret, IP 등록, OAuth 2.0 토큰 기반이다.
현재 이 프로젝트의 주 수집 경로는 REST가 아니라 `OpenAPI+`다.

---

## 3. 현재 프로젝트가 실제로 쓰는 방식

현재 `KIWOM` 프로젝트의 collector는 `키움 OpenAPI+`를 `pykiwoom`으로 감싼 구조다.

주요 코드:

- `kiwoom_client.py`
  - 로그인, TR 요청, 일봉 캐시, 계좌 조회, 원천 API 래퍼
- `domains/scan/market_data_collector_infra.py`
  - raw 데이터를 DataFrame으로 정규화하고 검증
- `domains/scan/scan_service_application.py`
  - 수집기를 호출해 스캔 파이프라인에 연결
- `shared/models/market.py`
  - `SymbolMeta`, `CollectedSymbolData` 모델 정의

중요:

- 현재 코드는 `32-bit Python + Windows + COM` 전제를 가진다.
- `kiwoom_client.py`에서 `pykiwoom.kiwoom.Kiwoom`을 직접 사용한다.
- 따라서 collector 개선의 1순위 문서는 REST가 아니라 `OpenAPI+ 개발가이드`다.

---

## 4. Collector 관점 핵심 API 요약

## 4.1 연결과 사용자 정보

### `CommConnect()`

- 역할: 로그인 창 실행
- 성공/실패 결과는 반환값만으로 끝나지 않고 `OnEventConnect` 이벤트에서 확인

collector 시사점:

- 단순 호출 후 끝내지 말고 연결 상태 폴링 또는 이벤트 확인이 필요하다.
- 현재 `kiwoom_client.py`는 `CommConnect(block=True)` 호출 뒤 `GetConnectState()`를 폴링한다.

### `GetConnectState()`

- `0`: 미연결
- `1`: 연결완료

collector 시사점:

- 모든 TR 전에 연결 확인이 필요하다.
- 재로그인 복구 로직의 기준점으로 사용 가능하다.

### `GetLoginInfo()`

주요 태그:

- `ACCOUNT_CNT`
- `ACCNO`
- `USER_ID`
- `USER_NAME`

collector 시사점:

- 계좌 기반 수집/주문 기능 분기 전에 로그인 컨텍스트 점검용으로 유용하다.

## 4.2 TR 조회 기본 흐름

### `SetInputValue()`

- TR 요청 전에 입력 항목을 세팅한다.

### `CommRqData(sRQName, sTrCode, nPrevNext, sScreenNo)`

- TR을 서버로 송신한다.
- `nPrevNext`: `0=조회`, `2=연속조회`
- `sScreenNo`: `4자리 화면번호`

반환 오류 예:

- `OP_ERR_SISE_OVERFLOW`
- `OP_ERR_RQ_STRUCT_FAIL`
- `OP_ERR_RQ_STRING_FAIL`

collector 시사점:

- 연속조회가 필요한 TR은 `nPrevNext=2`를 고려한 공통 루프가 필요하다.
- 화면번호를 재사용할 때 충돌 관리가 필요하다.
- 단발성 TR만 전제하면 대량 수집 시 누락이 생긴다.

### `OnReceiveTrData`

- TR 수신 이벤트

collector 시사점:

- OpenAPI+는 요청-응답식처럼 보여도 실제 수신은 이벤트 기반이다.
- `pykiwoom block_request()`가 내부적으로 이 과정을 감싸지만, 고급 수집기로 갈수록 이벤트 흐름을 이해해야 한다.

### `GetRepeatCnt()`

- 멀티레코드 반복 수를 반환한다.

collector 시사점:

- 반복 레코드가 있는 TR은 단일 row 전제로 처리하면 안 된다.
- 현재 collector는 일봉 정규화는 하지만, 일반화된 반복 TR 파서 계층은 아직 없다.

### `GetCommDataEx()`

- 차트처럼 반복 데이터가 많은 TR을 배열 형태로 한 번에 받을 수 있다.

collector 시사점:

- 대량 차트 수집은 `GetCommData()` 반복 파싱보다 `GetCommDataEx()` 기반이 효율적일 수 있다.
- 분봉/일봉 대량 수집기 최적화 포인트다.

## 4.3 종목 마스터 정보

### `GetCodeListByMarket()`

시장 코드 예:

- `0`: 장내
- `10`: 코스닥
- `8`: ETF
- `50`: 코넥스

collector 시사점:

- 유니버스 자동 구성 시 시장 코드 필터를 공식 기준으로 관리해야 한다.

### `GetMasterCodeName()`

- 종목코드의 한글명을 반환한다.

collector 시사점:

- 이름 보정, UI 표기, 로그 기록에는 유용하다.
- 하지만 업종/세부업종까지 채워주지는 않으므로 메타 수집은 별도 설계가 필요하다.

## 4.4 실시간 수신

### `SetRealReg(strScreenNo, strCodeList, strFidList, strRealType)`

- 실시간 등록 함수
- `strRealType`
  - `0`: 같은 화면에서 마지막 등록분만 유지
  - `1`: 기존 등록에 추가

공식 주의점:

- 최초 등록은 `0`, 이후 추가는 `1`
- 종목, FID는 각각 한 번에 `100개`까지 등록 가능

collector 시사점:

- 실시간 collector를 만들 때 화면번호 allocator와 배치 분할이 필요하다.
- 현재 프로젝트는 이 계층이 없다.

### `SetRealRemove(strScrNo, strDelCode)`

- 종목별 실시간 해제
- `SetRealReg()`로 등록한 것만 해제 가능
- `("ALL", "ALL")` 전체 해제 가능

collector 시사점:

- 종료 시 정리 로직이 반드시 있어야 한다.
- 메모리 누수보다도, 등록 잔존으로 인한 예기치 않은 수신이 더 큰 문제다.

### `OnReceiveRealData`

- 실시간 시세 수신 이벤트

collector 시사점:

- 스캔 주기를 줄이는 가장 큰 개선 포인트다.
- 현재 프로젝트는 실시간 기반 collector가 아니라 `TR + 캐시` 기반이다.

## 4.5 조건검색

### `GetConditionLoad()`

- 사용자 조건식을 서버에서 내려받아 임시 파일로 저장
- 조건검색 사용 전 최소 1회 호출 필요

### `GetConditionNameList()`

- 조건 인덱스/이름 목록 반환

### `SendCondition()`

- 조건검색 종목 조회
- `nSearch`
  - `0`: 일반조회
  - `1`: 실시간조회
  - `2`: 연속조회

### `OnReceiveTrCondition`

- 조건검색 조회 응답
- `nNext`
  - `0`: 추가 없음
  - `2`: 연속조회 있음

### `OnReceiveRealCondition`

- 실시간 편입/이탈 종목 이벤트
- `I`: 편입
- `D`: 이탈

### `SendConditionStop()`

- 실시간 조건검색 중지

공식 제한:

- 화면당 실시간 조건검색은 최대 `10개`

collector 시사점:

- 조건검색 기반 유니버스 collector를 붙이려면
  - 조건식 동기화
  - 화면별 조건식 개수 관리
  - 편입/이탈 상태 스토어
가 필요하다.

---

## 5. 공식 에러/제한 중 collector에 중요한 것

개발가이드 기준 주요 오류:

- `-100 OP_ERR_LOGIN`: 사용자정보 교환 실패
- `-101 OP_ERR_CONNECT`: 서버접속 실패
- `-102 OP_ERR_VERSION`: 버전처리 실패
- `-106 OP_ERR_SOCKET_CLOSED`: 통신 연결 종료
- `-200 OP_ERR_SISE_OVERFLOW`: 시세조회 과부하
- `-204 OP_ERR_OVER_MAX_DATA`: 조회 가능한 종목수 초과
- `-13 OP_ERR_COND_OVERFLOW`: 조건검색 조회요청 초과

collector 시사점:

- `-200`은 재시도, 간격 증가, 배치 축소 전략이 필요하다.
- `-204`는 종목 배치 수를 줄여야 한다.
- 조건검색은 독립된 제한이 있으므로 일반 TR 제한과 같이 다루면 안 된다.

주의:

- OpenAPI+ 개발가이드에는 실무에서 자주 말하는 `초당 n회` 형태의 상세 수치가 본문에 명확히 정리되어 있지 않다.
- 따라서 현재 코드의 `0.30초 throttle`은 프로젝트 내부 정책이지, 공식 수치 그 자체로 단정하면 안 된다.

---

## 6. 현재 collector 코드와 공식 문서의 매핑

## 6.1 `kiwoom_client.py`

현재 반영된 것:

- 32비트 전제 확인
- 로그인/연결 상태 확인
- TR 간 최소 간격 throttle
- 일봉 캐시
- 일부 계좌 조회

부족한 점:

- `get_meta_map()`이 실제 업종/세부업종을 채우지 않음
- 화면번호 관리 계층이 없음
- TR별 연속조회 공통 루프가 없음
- 실시간 등록/해제 래퍼가 없음
- 조건검색 래퍼가 없음
- `OnReceiveRealData` 기반 수집이 없음

## 6.2 `domains/scan/market_data_collector_infra.py`

현재 반영된 것:

- `get_daily()` 호출
- 컬럼 정규화
- 결측/음수/OHLC 범위 검증

부족한 점:

- 일봉 외 다른 TR에 대한 일반화가 없음
- 메타 수집과 가격 수집이 분리되어 있지 않음
- 실패 유형별 재시도 정책이 없음
- 원천 응답 preview 저장은 있으나 TR별 파서 레이어는 없음

## 6.3 `domains/scan/scan_service_application.py`

현재 반영된 것:

- collector 호출과 스캔 파이프라인 연결
- 진행률/중지/로그 처리

부족한 점:

- 실시간 수신 기반 incremental update가 없음
- 연속조회가 필요한 대량 TR 파이프라인이 없음
- 수집 우선순위와 배치 스케줄러가 없음

---

## 7. Collector 개선 우선순위

## 7.1 1순위

- `get_meta_map()` 실제 메타 채우기
  - 업종
  - 세부업종
  - ETF 여부
  - 시장 구분
- 공식 API/공식 종목표 기준으로 메타 저장 캐시 구축

이유:

- 지금은 가격은 받아도 메타가 비어 있어서 필터, 그룹, 유니버스 품질이 같이 낮아진다.

## 7.2 2순위

- TR 공통 요청기 분리
  - 입력값 설정
  - 요청
  - 재시도
  - 연속조회
  - 결과 정규화

이유:

- 현재는 `get_daily()` 중심이라 다른 collector를 붙일 때 중복 구현 위험이 크다.

## 7.3 3순위

- 실시간 수집 레이어 추가
  - `SetRealReg`
  - `SetRealRemove`
  - `OnReceiveRealData`
  - FID 매핑

이유:

- 스캔 성능 향상은 결국 `매번 전체 TR 재조회`를 줄이는 방향에서 가장 크게 나온다.

## 7.4 4순위

- 조건검색 기반 유니버스 collector
  - `GetConditionLoad`
  - `GetConditionNameList`
  - `SendCondition`
  - `OnReceiveRealCondition`

이유:

- 키움 조건검색을 그대로 유니버스 입력으로 쓰면 사용자 정의 전략 반영이 쉬워진다.

---

## 8. OpenAPI+와 REST API를 어떻게 나눠 볼지

## 8.1 지금 프로젝트에 맞는 주력

현재 프로젝트는 아래 이유로 `OpenAPI+` 중심이 맞다.

- 기존 코드가 `pykiwoom` 기반
- PyQt 앱과 결합되어 있음
- 조건검색/실시간 시세/HTS 친화적 기능이 중요함
- 이미 Windows 32비트 COM 환경을 전제로 함

## 8.2 REST API를 고려할 시점

아래 경우에는 REST API 별도 collector를 검토할 가치가 있다.

- PyQt/COM 없이 백엔드 서버에서 헤드리스 수집을 하고 싶을 때
- 외부 서비스와 토큰 기반으로 분리하고 싶을 때
- App Key/App Secret, IP 등록 기반 운영이 더 쉬운 구조일 때

단, REST는 현재 코드와 인증/운영 모델이 다르므로
`기존 collector 개선`과 `REST 전환`은 같은 작업으로 보면 안 된다.

---

## 9. Collector 작업 전 체크리스트

작업 시작 전에 아래를 확인한다.

- 32비트 Python인지
- OpenAPI+ 모듈 설치가 정상인지
- KOA Studio로 대상 TR 입력/출력이 먼저 검증됐는지
- 모의투자/실거래 환경 차이가 있는지
- 대상 기능이 TR인지 실시간인지 조건검색인지 구분했는지
- 화면번호 관리 방식을 정했는지
- 연속조회가 필요한 TR인지 확인했는지
- 실패 코드 `-200/-204/-106` 대응을 넣었는지
- 종료 시 실시간 해제와 캐시 정리가 되는지

---

## 10. 지금 문서만으로 충분한가

결론: `기존 프로젝트 문서만으로는 collector 작업에 충분하지 않다.`

이유:

- 기존 문서는 구조와 기능 설명이 중심이다.
- 공식 API의 이벤트 모델, 화면번호 규칙, 연속조회, 실시간 등록 제한, 조건검색 제한이 빠져 있다.
- OpenAPI+와 REST API의 차이를 구분하지 않으면 잘못된 방향으로 설계하기 쉽다.

그래서 collector 작업은 아래 순서로 읽는 것을 권장한다.

1. 이 문서
2. `docs/architecture/project_structure_and_dataflow.md`
3. `docs/product/KIWOM_기능정리.md`
4. 필요 시 `KIWOMWEB/src/pages/ScanPage.tsx`, `KIWOMWEB/src/pages/StockDetailPage.tsx`, `KIWOMWEB/src/pages/AutoTradePage.tsx`

---

## 11. 다음 작업 후보

바로 이어서 가치가 큰 작업:

1. `kiwoom_client.py`에 화면번호 allocator 추가
2. `kiwoom_client.py`에 TR 공통 요청기 추가
3. `get_meta_map()` 실제 메타 채우기
4. 조건검색 collector 초안 추가
5. 실시간 등록 래퍼와 FID 매핑 테이블 추가
