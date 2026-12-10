# Linux Docker · Pages · Autotrade Flow

이 페이지는 AWS Ubuntu에서 KSTOCK을 운영할 때 읽는 진입점이다. 실제 운영
스케줄은 Codex나 Windows 작업이 아니라 AWS의 Docker scheduler가 소유한다.

## Runtime flow

```text
Ubuntu boot
  -> kstock-public-pipeline.service
  -> public-api + private trading-api + morning-pipeline
  -> freshness check
  -> Kiwoom REST read-only collection
  -> public JSON -> React dist -> Cloudflare Pages
  -> Sunday 07:00 private latest-63 parameter base + exact-37 comparison
  -> trading day 08:20 current result apply or checked-in fallback
  -> 08:40 fresh-data and execution-gate check
```

정상 운영 시 기준 시각은 KST 06:20(수집), 08:40(자동매매 준비),
  16:20(장 마감 후 갱신)이다. 데이터가 없거나 오래되면 수집을 재시도하고,
수집·검증·dist 생성·배포 중 하나라도 실패하면 기존 Pages 배포본을 유지한다.

## Parameter harness: one owner

별도 서비스나 타이머는 없다. 기존
`scripts/run_linux_trading_scheduler.py`가 다음 순서를 한 번에 소유한다.

1. 로컬 `cache/daily/*.pkl`과 현재 스캔·활성 종목 identity를 검증한다.
2. 전용 `cache/trading_parameter_shortterm_simulation_base.json`을 정확히 최근
   완료 63세션으로 생성하거나 같은 identity면 재사용한다.
3. RS·패턴·품질 10단위 양수 조합 36개와 exact 45/40/15를 합친 37개를 전부
   비교한다.
4. 후보 목적값이 같은 증거의 기준 목적값보다 엄격히 높을 때만 outer
   가중치 3개를 포장한다. 양쪽 결과가 음수여도 이 상대 비교는 유효하다.
5. 동점·열세·불완전·identity 불일치·메모리 초과·생성 실패는 checked-in
   fallback으로 끝난다.

이 경로는 원격 스캔, 공개 1년 시뮬레이션 베이스, 브로커 로그인, 주문 제출을
건드리지 않는다. 내부 카나리와 last-promoted 파일은 검토용 기록이며 08:20
자동 적용 우선순위가 없다. buy-activity 27개 연구도 authority harness에서는
실행하지 않는다. 기존 주간 worker의 512MiB 가용 메모리 사전검사와 700MiB RSS
상한을 그대로 사용한다.

## Source of truth

| 목적 | 경로 |
| --- | --- |
| AWS 부팅 서비스 | `deployment/kstock-public-pipeline.service` |
| AWS 서비스 설치 | `deployment/install_kstock_service.sh` |
| 스케줄러·파라미터 하네스 | `scripts/run_linux_trading_scheduler.py` |
| REST → JSON → dist pipeline | `scripts/run_linux_morning_pipeline.py` |
| Docker stack smoke check | `scripts/verify_docker_stack.py` |
| 실제 read-only harness | `scripts/run_real_kstock_harness.ps1`, `.sh` |
| 안전한 Docker rehearsal | `scripts/run_docker_autotrade_rehearsal.ps1`, `.sh` |
| 3개 컨테이너 Mock rehearsal | `compose.mock.yaml`, `scripts/run_kstock_docker_mock.ps1`, `.sh` |
| 운영 설명 HTML | `deployment/index.html` |
| 실행·롤백 규칙 | `docs/process/kiwoom-rest-live-general-runbook.md` |

## AWS first install

```bash
bash scripts/prepare_linux_server.sh
bash deployment/install_kstock_service.sh
docker compose ps
docker compose logs -f --tail=200 public-api trading-api morning-pipeline
```

현재 `compose.yaml`에는 profile 제한이 없으므로 일반
`docker compose up -d`도 `public-api`, `trading-api`,
`morning-pipeline` 전체를 시작한다. systemd 등록은 Ubuntu 재부팅 뒤에도
같은 stack을 복구하기 위한 1회 설정이다. 실주문이 켜진 실제 env에서는
운영 명령을 실행하기 전에 로그와 live-order 플래그를 확인한다.

## Safety boundary

- Cloudflare에는 HTML·JavaScript·CSS·공개 JSON만 올라간다.
- App Key/Secret, 계좌·주문·포지션·원본 캐시는 private 컨테이너와 서버에만 있다.
- `KIWOM_LINUX_AUTOTRADE_ENABLED=0`과
  `KIWOM_LINUX_AUTOTRADE_CONFIRM_LIVE=0`이 기본값이다.
- 실주문을 켜려면 REST 실행 환경의 계좌·호스트·커밋·종목범위·저널·리스크
  게이트를 별도로 검증해야 한다.

## Current verification meaning

로컬 Docker healthy는 AWS 배포 완료를 뜻하지 않는다. AWS 실제 배포 여부는
서버의 systemd 상태, Docker 로그, pipeline status JSON, Cloudflare Pages
배포 결과로 확인한다. 원격 서버에서 직접 확인하지 않은 상태는 완료로
기록하지 않는다.

## Unified AWS audit harness

AWS 서버에서 아래 명령으로 현재 운영 상태를 한 번에 점검한다.

```bash
./scripts/run_real_kstock_harness.sh audit
./scripts/run_real_kstock_harness.sh audit --require-live-orders
```

첫 번째 명령은 systemd, 세 컨테이너, scheduler, 최근 pipeline, 자동매매 상태,
배포된 `scan-snapshot.json` 최신성을 읽기 전용으로 검사한다. 두 번째 명령은
실주문 승인까지 필수 조건으로 판정한다. 결과는
`/app/tmp/real_kstock_harness.audit.last.json`에 저장되며 비밀키, 계좌번호,
주문·포지션 내용은 포함하지 않는다.

판정 의미는 다음과 같다.

- `ok`: 공개 데이터·서비스·scheduler·요청한 주문 승인 조건이 모두 충족됨
- `degraded`: 사이트와 서비스는 동작하지만 실주문 미승인 또는 경고가 있음
- `failed`: scheduler, API, pipeline, 자동매매 상태 또는 공개 사이트 확인 실패

누락 종목은 공개 스캔의 최소 행 수를 유지하는 범위에서 후보와 사이트에서
제외한다. Cloudflare 배포 실패 시 기존 사이트는 유지되지만, 현재 scheduler는
pipeline 전체 성공을 자동매매 시작 게이트로 사용하므로 배포 실패도 자동매매를
막을 수 있다.

스캐너와 장기 연구의 종목 범위는 기준일, 상장·제외 정책, 수집 범위에 따라
달라질 수 있다. 이 차이는 공통/실제/일치/누락/추가 건수와 예시 종목을
`UNIVERSE_ALIGNMENT_WARNING`으로 남기되 배포 실패로 보지 않는다. 빈 데이터,
중복·종목코드 누락, 최소 규모 미달, 스캐너/상세/차트 manifest 내부 불일치는
계속 실패 처리한다.

## Daily-cache lifecycle

Docker 재기동이 동적 활성 종목 전체의 원격 재수집으로 바뀌지 않도록 `cache/`, `tmp/`,
`public-web/public/data/`의 공유 마운트를 유지한다. 정상 캐시는 직전 완료 장
기준으로 재사용하고, 누락·오래됨·손상 종목만 append/repair 한다. 손상 캐시는
삭제하지 않고 quarantine으로 옮기며, 새 공개 배포는 실패 시 이전 정상본을
유지한다. 상태 정의와 휴장일·강제 bootstrap 규칙은
`docs/process/modules/public-web-service/IMPLEMENTATION.md`의
`Market-data lifecycle policy`만 기준으로 한다.
