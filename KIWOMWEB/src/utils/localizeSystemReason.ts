const EXACT_REASON_MAP: Record<string, string> = {
  "Kiwoom primary order/API session is not connected.": "계좌 금액 조회는 완료됐지만, 실거래 주문용 주 세션이 아직 연결되지 않았습니다.",
  "No connected Kiwoom helper session is available for primary restore yet.": "계좌 조회 보조 세션은 사용했지만, 주문용 주 세션 복구는 아직 완료되지 않았습니다.",
  "Account/deposit inquiry is ready, but the primary Kiwoom session must reconnect before live autotrade.": "계좌/예수금 조회는 완료됐습니다. 실거래 자동매매 전 주문용 주 세션을 다시 연결해야 합니다.",
  "Account/deposit inquiry is available from the helper session; reconnect the primary Kiwoom session before live autotrade.": "계좌/예수금 조회값은 유지 중입니다. 실거래 자동매매 전 주문용 주 세션을 다시 연결해야 합니다.",
  "Account/deposit inquiry is available from the helper session": "계좌/예수금 조회값은 보조 세션에서 확인되었습니다.",
  "reconnect the primary Kiwoom session before live autotrade.": "실거래 자동매매 전 주문용 주 세션을 다시 연결해야 합니다.",
  "Gateway connect failed.": "외부 Gateway 로그인 연결에 실패했습니다.",
  "gateway_disconnected": "외부 Gateway 로그인이 아직 연결되지 않았습니다.",
  "gateway_snapshot_unavailable": "Gateway 계좌 조회 결과가 아직 없습니다. 로그인 후 계좌 조회 정보를 적용하세요.",
  "account_password_required": "계좌 조회 전에 4자리 계좌 비밀번호를 먼저 적용하세요.",
  "Account password must be exactly 4 digits before refreshing account balances.": "잔고/보유 조회 전에 4자리 계좌 비밀번호를 적용하세요.",
  "External Gateway client does not support login.": "현재 외부 Gateway 클라이언트가 로그인 요청을 지원하지 않습니다.",
  "Gateway login was requested. Complete the Kiwoom login window, then refresh account status.": "외부 Gateway에 키움 로그인을 요청했습니다. 로그인 창을 완료한 뒤 계좌 상태를 새로고침하세요.",
  "Gateway is connected. Refresh the account snapshot to complete account readiness.": "외부 Gateway가 연결되었습니다. 계좌 스냅샷을 새로고침해 계좌 준비를 완료하세요.",
  "External Gateway account session is ready.": "외부 Gateway 계좌 세션이 준비되었습니다.",
  "Complete the Kiwoom login window owned by the external Gateway, then run prepare again.": "외부 Gateway가 띄운 키움 로그인 창을 완료한 뒤 계좌 준비를 다시 실행하세요.",
  "Gateway is connected, but account snapshot refresh is not ready yet.": "외부 Gateway는 연결됐지만 계좌 스냅샷 새로고침이 아직 준비되지 않았습니다.",
  "External Gateway owns the Kiwoom session. Use Gateway login and account refresh; do not open a legacy helper account window from the API process.": "키움 세션은 외부 Gateway가 소유합니다. API 프로세스에서 레거시 계좌창을 열지 말고 Gateway 로그인과 계좌 새로고침을 사용하세요.",
  "Kiwoom helper session was reset. Run Kiwoom login/API connect, then open the account password window only if needed.": "계좌 조회 세션을 초기화했습니다. 로그인/API 연결을 하지 않으면 실거래는 차단 상태로 남습니다.",
  "Account login state was cleared. Run Kiwoom login/API connect again when needed.": "로그인 상태와 저장된 계좌 정보가 지워졌습니다. 필요할 때 다시 키움 로그인/API 연결부터 진행하세요.",
  "Account password was registered and AUTO was enabled.": "계좌 비밀번호와 AUTO 설정이 적용되었습니다.",
  "Account password was registered and AUTO was enabled. Refresh will continue automatically.": "계좌 비밀번호와 AUTO 설정이 적용되었습니다. 계좌 조회를 자동으로 이어서 확인합니다.",
  "Account window opened, but the automatic password/AUTO setup did not complete.": "계좌 비밀번호 창은 열렸지만 비밀번호/AUTO 자동 설정 완료를 확인하지 못했습니다.",
  "In the Kiwoom account window, register the inquiry password and enable AUTO.": "키움 계좌 비밀번호 창에서 조회 비밀번호를 등록하고 AUTO를 체크해 주세요.",
  "In the Kiwoom account window, register the inquiry password and enable AUTO before refresh.": "새로고침 전에 키움 계좌 비밀번호 창에서 조회 비밀번호를 등록하고 AUTO를 체크해 주세요.",
  "Kiwoom API login is connected. Open the account password window only if account authentication is still not ready.": "키움 API 로그인은 연결되었습니다. 계좌 인증이 계속 준비되지 않을 때만 계좌 비밀번호 창을 여세요.",
  "Account session is ready.": "계좌 세션이 준비되었습니다.",
  "Complete the Kiwoom login window and run prepare again.": "키움 로그인 창을 완료한 뒤 계좌 준비를 다시 실행하세요.",
  "Choose the live account, then run prepare again.": "사용할 실거래 계좌를 선택한 뒤 계좌 준비를 다시 실행하세요.",
  "Account/deposit refresh failed. Open the account password window only if refresh keeps failing.": "계좌/예수금 새로고침이 실패했습니다. 반복될 때만 계좌 비밀번호 창을 열어 확인하세요.",
  "Refresh the account overview first; open the account password window only after account/deposit refresh fails.": "먼저 계좌 상태를 새로고침하세요. 계좌/예수금 조회가 계속 실패할 때만 계좌 비밀번호 창을 여세요.",
  "Refresh the account overview again after the Kiwoom session finishes warming up.": "키움 세션 준비가 끝난 뒤 계좌 상태를 한 번 더 새로고침하세요.",
  "New buys stop after 15:00 KST.": "15:00 이후에는 신규매수를 중지합니다.",
  "New buys stop after 15:20 KST.": "15:20 이후에는 신규매수를 중지합니다.",
  "Kiwoom login is required.": "키움 로그인이 필요합니다.",
  "Kiwoom login was not completed.": "키움 로그인 완료를 확인하지 못했습니다.",
  "A live server session is required for real trading.": "실거래를 하려면 실서버 세션이 필요합니다.",
  "Kiwoom is connected to the simulation server. Close the current Kiwoom/OpenAPI session and log in to the live server before real trading.": "현재 모의 서버로 연결되어 실매매가 차단되었습니다. KHOpenAPI/Kiwoom 창을 종료한 뒤 실서버로 다시 로그인하세요.",
  "A resolved Kiwoom account number is required.": "확인된 키움 계좌번호가 필요합니다.",
  "A 4-digit account password must be provided first.": "4자리 주문 비밀번호를 먼저 적용해야 합니다.",
  "Account overview/authentication is not ready yet.": "계좌 개요와 인증 준비가 아직 완료되지 않았습니다.",
  "Account financial snapshot is incomplete.": "계좌 금융 스냅샷이 아직 완전하지 않습니다.",
  "Account overview unavailable. Check account password registration.": "계좌 개요를 불러오지 못했습니다. 계좌 비밀번호 등록 상태를 확인해 주세요.",
  "Engine is already active.": "엔진이 이미 실행 중입니다.",
  "Autotrade engine is already active.": "자동매매 엔진이 이미 실행 중입니다.",
  "Engine is already stopped.": "엔진이 이미 중지되어 있습니다.",
  "Already in paper mode.": "이미 모의 모드입니다.",
  "Already in real mode.": "이미 실거래 모드입니다.",
  "Stop width is too tight.": "손절 폭이 너무 좁습니다.",
  "Stop the autotrade engine before switching mode.": "모드를 바꾸기 전에 자동매매 엔진을 먼저 중지해 주세요.",
  "Stop the autotrade engine before changing mode.": "모드를 바꾸기 전에 자동매매 엔진을 먼저 중지하세요.",
  "Stop the autotrade engine before refreshing the candidate scan.": "후보 스캔 갱신은 자동매매 엔진을 중지한 뒤 실행해 주세요.",
  "scan_refresh_blocked_engine_active": "엔진 실행 중에는 후보 스캔을 별도로 갱신하지 않습니다.",
  "scan_already_fresh": "이미 최신 스캔이라 재스캔을 생략했습니다.",
  "start_scan_refresh_done": "후보 스캔 갱신이 완료되었습니다.",
  "start_scan_refresh_in_progress": "후보 스캔 갱신이 이미 진행 중입니다.",
  "start_scan_refresh_interrupted": "후보 스캔 갱신이 완료 전에 중단되었습니다.",
  "start_scan_refresh_cooldown": "최근 갱신 시도 직후라 잠시 후 다시 시도해야 합니다.",
  "start_scan_refresh_failed": "후보 스캔 갱신에 실패했습니다.",
  "start_scan_refresh_still_stale": "스캔을 다시 실행했지만 후보 스냅샷이 아직 최신 상태가 아닙니다.",
  "Previous scan refresh was interrupted before completion.": "이전 후보 스캔 갱신이 완료 전에 중단되었습니다.",
  "Scan refresh was interrupted before completion.": "후보 스캔 갱신이 완료 전에 중단되었습니다.",
  "Existing Kiwoom session is not connected. Run account prepare before scanning.": "스캔 전에 계좌 자동 준비를 먼저 완료해야 합니다.",
  "No symbols resolved for start-time scan.": "시작 전 스캔할 종목 목록을 만들지 못했습니다.",
  "Multiple Kiwoom accounts were found. Choose the live account before refreshing account balances.": "계좌가 여러 개라 자동으로 확정하지 못했습니다. 사용할 계좌를 먼저 선택해 주세요.",
  "Account overview returned no data. Register the inquiry password in Kiwoom or save the 4-digit account password first.": "예수금 조회 데이터가 비어 있습니다. 키움 계좌창에서 조회 비밀번호를 등록했는지 확인해 주세요.",
  "Account overview returned no data. Confirm the Kiwoom account password registration window and try refresh again.": "예수금 조회 데이터가 비어 있습니다. 계좌 비밀번호 창을 확인한 뒤 다시 새로고침해 주세요.",
  "Kiwoom session is not connected. Click 'Connect Kiwoom API' first.": "키움 세션이 아직 연결되지 않았습니다. 먼저 로그인/API 연결을 눌러 주세요.",
  "A successful live account sync is required before real trading.": "실거래 전에는 최근 실계좌 동기화가 한 번은 성공해야 합니다.",
  "A fresh live account sync is required before real trading.": "실거래 시작 전에 실계좌 동기화를 다시 확인합니다.",
  "External Kiwoom Gateway is not connected.": "외부 Kiwoom Gateway가 연결되어 있지 않습니다.",
  "External Kiwoom Gateway live order submission is not enabled.": "외부 Gateway 실주문 전송은 아직 활성화되지 않았습니다.",
  "External Kiwoom Gateway is not connected. Run explicit Gateway connect before real autotrade start.": "실거래 자동매매 전 외부 Gateway 로그인을 먼저 완료해야 합니다.",
  "Real autotrade start requires confirm_live=true.": "실거래 시작 확인 체크가 필요합니다.",
  "Real autotrade start is paused by tmp/auto_prepare.paused.": "자동 준비 일시중지 파일 때문에 실거래 시작이 막혔습니다.",
  "Real autotrade is paused by tmp/auto_prepare.paused.": "자동 준비 일시중지 파일 때문에 실거래가 막혔습니다.",
  "Autotrade start is blocked outside the buy window.": "현재는 신규 매수 가능 시간이 아니어서 시작이 차단되었습니다.",
  "Candidate scan is older than 180 minutes.": "스캔 결과가 오래되어 시작 전에 최신 스캔을 다시 실행합니다.",
  "Candidate scan time is unknown.": "스캔 기준 시간이 없어 시작 전에 최신 스캔이 필요합니다.",
  "Candidate snapshot is older than 180 minutes.": "후보 스냅샷이 오래되어 최신 스캔이 필요합니다.",
  "Start will refresh stale scan/live sync before trading.": "시작 전에 최신 스캔과 실계좌 동기화를 먼저 실행합니다.",
  "Early rebound setups need confirmation before sizing up.": "초기 반등 구간이라 비중을 키우기 전에 추가 확인이 필요합니다.",
  "Prefer disciplined pullback entries near support.": "지지선 부근에서만 눌림 진입을 보수적으로 확인하세요.",
  "Still below the preferred entry pocket. Wait for support confirmation.": "선호 진입 구간 아래에 있어 지지 확인 전까지는 대기하는 편이 낫습니다.",
  "Consecutive stop-loss limit tightened the engine into risk-off mode.": "연속 손절 제한 때문에 엔진이 risk-off 경계 모드로 조여진 상태입니다.",
  "Leader and breadth weakness are raising follow-through risk.": "리더와 그룹 확산 약화 때문에 후속 상승 실패 위험이 커졌습니다.",
  "Leader and breadth weakness are severe.": "리더와 그룹 확산 약화가 강하게 나타나고 있습니다.",
  "Context risk is elevated, so wait for a cleaner reset.": "컨텍스트 위험이 높아 더 깔끔한 재정렬이 나올 때까지 기다리는 편이 낫습니다.",
  "Late follow-through risk is elevated.": "늦은 추격 뒤 후속 탄력이 약해질 위험이 높습니다.",
};

function localizeReasonPart(part: string) {
  const trimmed = part.trim();
  if (!trimmed) return "";

  if (EXACT_REASON_MAP[trimmed]) {
    return EXACT_REASON_MAP[trimmed];
  }
  if (trimmed.startsWith("Candidate scan is older than")) {
    return "스캔 결과가 오래되어 시작 전에 최신 스캔을 다시 실행합니다.";
  }
  if (trimmed.startsWith("New buys stop after ")) {
    return trimmed.replace("New buys stop after ", "").replace(" KST.", " 이후에는 신규매수를 중지합니다.");
  }
  if (trimmed.startsWith("Candidate snapshot is older than")) {
    return "후보 스냅샷이 오래되어 최신 스캔이 필요합니다.";
  }
  if (trimmed.startsWith("Unable to refresh candidate scan before real start")) {
    return "실거래 시작 전 최신 스캔 갱신에 실패했습니다. 서버/스캔 로그를 확인해야 합니다.";
  }
  if (trimmed.startsWith("Latest live account sync failed.")) {
    return "최근 실계좌 동기화가 실패했습니다. 계좌 상태를 새로고침한 뒤 다시 확인해 주세요.";
  }
  if (trimmed.includes("account_bundle_cli returned invalid JSON")) {
    return "실계좌 동기화 응답을 해석하지 못했습니다. 계좌 상태를 새로고침하고 다시 시도해 주세요.";
  }
  if (trimmed.includes("TR timeout for opw00001")) {
    return "예수금/주문가능금 조회가 시간 안에 끝나지 않았습니다. 잠시 뒤 다시 새로고침해 주세요.";
  }
  if (trimmed.includes("Account overview returned empty financial fields")) {
    return "예수금/주문가능금 조회 결과가 비어 있습니다. 계좌 비밀번호 등록 상태를 다시 확인해 주세요.";
  }
  if (trimmed.includes("Login timeout")) {
    return "키움 로그인 확인이 시간 안에 끝나지 않았습니다.";
  }
  if (trimmed.includes("account_not_ready")) {
    return "계좌 인증 준비가 아직 끝나지 않았습니다.";
  }
  return trimmed;
}

export function localizeSystemReason(value?: string | null) {
  if (!value) return value || "";
  return value
    .split(";")
    .map((part) => localizeReasonPart(part))
    .filter(Boolean)
    .join(" / ");
}
