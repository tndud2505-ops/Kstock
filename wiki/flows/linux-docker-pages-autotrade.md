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
  -> 08:40 fresh-data and execution-gate check
```

정상 운영 시 기준 시각은 KST 06:20(수집), 08:40(자동매매 준비),
16:20(장 마감 후 갱신)이다. 데이터가 없거나 오래되면 수집을 재시도하고,
수집·검증·dist 생성·배포 중 하나라도 실패하면 기존 Pages 배포본을 유지한다.

## Source of truth

| 목적 | 경로 |
| --- | --- |
| AWS 부팅 서비스 | `deployment/kstock-public-pipeline.service` |
| AWS 서비스 설치 | `deployment/install_kstock_service.sh` |
| 스케줄러 | `scripts/run_linux_autotrade_scheduler.py` |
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
