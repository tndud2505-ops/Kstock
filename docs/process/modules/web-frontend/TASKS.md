# web-frontend TASKS

## Current Direction

로컬 운영 앱을 단일 진입점으로 유지하되, 읽기 화면은 `public-web`과 같은
public-safe 코어를 재사용한다.

1. `KIWOMWEB`는 local operator shell로 유지한다.
2. `/scanner`, `/longterm`, `/stocks/:code`는 `ui-shared` 중심의
   public-safe 화면으로 유지한다.
3. `/autotrade`는 operator 전용 화면으로 유지한다.
4. 문서, 테스트, 하네스 validator가 같은 split vocabulary를 쓰게 한다.

## Next Useful Tasks

### WF-001 split 경로 고정

목표:

- `KIWOMWEB/src/pages/public-safe/*`와
  `KIWOMWEB/src/pages/operator/*`를 active page path로 고정한다.

완료 조건:

- 앱 라우터가 split 폴더를 직접 import한다.
- 문서와 validator가 split 폴더를 active path로 적는다.

### WF-002 local/public 용어 정리

목표:

- local operator / public read-only / public-safe shared UI 용어를 core doc에
  같은 의미로 남긴다.

완료 조건:

- `AI_CONTEXT.md`, `docs/PROJECT_MAP.md`, module docs, harness docs가 같은
  경계를 설명한다.
- `AI Lab`과 `desktop-runtime` 같은 옛 활성 용어가 core path에서 빠진다.

### WF-003 하네스 대칭 유지

목표:

- local/public site workbench를 대칭 구조로 유지한다.

완료 조건:

- `.workbench/sites/kiwom-local-web/`와
  `.workbench/sites/kiwom-public-web/`가 review/result/validator 역할을 같은
  방식으로 설명한다.
- `.workbench/validators/validate_web_surface_split.ps1`가 전체 split을 묶어
  검증한다.
