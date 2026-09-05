const EXACT_REASON_MAP: Record<string, string> = {
  "Premarket start can use the previous close snapshot. New buys stay blocked until today's first refresh.": "장전 기준 스냅샷 시작",
  "Kiwoom primary order/API session is not connected.": "실주문 세션 미연결",
  "No connected Kiwoom helper session is available for primary restore yet.": "세션",
  "Account/deposit inquiry is ready, but the primary Kiwoom session must reconnect before live autotrade.": "조회 복구",
  "Account/deposit inquiry is available from the helper session; reconnect the primary Kiwoom session before live autotrade.": "유지 복구",
  "Account/deposit inquiry is available from the helper session": "유지",
  "reconnect the primary Kiwoom session before live autotrade.": "실거래 전 세션",
  "Gateway connect failed.": "Gateway 연결 실패",
  "gateway_disconnected": "Gateway 연결 끊김",
  "gateway_snapshot_unavailable": "세션값 없음",
  "account_password_required": "비번 4자리",
  "Account password must be exactly 4 digits before refreshing account balances.": "잔고 전 비밀번호 4자리",
  "External Gateway client does not support login.": "Gateway 연결 미지원",
  "Gateway login was requested. Complete the Kiwoom login window, then refresh account status.": "Gateway 연결 확인",
  "Gateway is connected. Refresh the account snapshot to complete account readiness.": "Gateway 갱신",
  "External Gateway account session is ready.": "Gateway 연결",
  "Complete the Kiwoom login window owned by the external Gateway, then run prepare again.": "Gateway 연결 확인",
  "Gateway is connected, but account snapshot refresh is not ready yet.": "Gateway 대기",
  "External Gateway owns the Kiwoom session. Use Gateway login and account refresh; do not open a legacy helper account window from the API process.": "Gateway 상태 확인",
  "Kiwoom helper session was reset. Run Kiwoom login/API connect, then open the account password window only if needed.": "세션 리셋",
  "Account login state was cleared. Run Kiwoom login/API connect again when needed.": "로그인 리셋",
  "Account password was registered and AUTO was enabled.": "비번 적용",
  "Account password was registered and AUTO was enabled. Refresh will continue automatically.": "비번 적용",
  "Account window opened, but the automatic password/AUTO setup did not complete.": "비번 미완",
  "In the Kiwoom account window, register the inquiry password and enable AUTO.": "창 비번",
  "In the Kiwoom account window, register the inquiry password and enable AUTO before refresh.": "조회 전 창",
  "Kiwoom API login is connected. Open the account password window only if account authentication is still not ready.": "로그인됨",
  "Account session is ready.": "계좌",
  "Complete the Kiwoom login window and run prepare again.": "로그인 후",
  "Choose the live account, then run prepare again.": "실계좌",
  "Account/deposit refresh failed. Open the account password window only if refresh keeps failing.": "조회 실패",
  "Refresh the account overview first; open the account password window only after account/deposit refresh fails.": "반복 시 비번",
  "Refresh the account overview again after the Kiwoom session finishes warming up.": "복구",
  "New buys stop after 15:00 KST.": "15:00 이후에는 신규매수를 중지합니다.",
  "New buys stop after 15:20 KST.": "15:20 이후에는 신규매수를 중지합니다.",
  "Kiwoom login is required.": "키움 로그인",
  "Kiwoom login was not completed.": "로그인 실패",
  "A live server session is required for real trading.": "실서버 필요",
  "Kiwoom is connected to the simulation server. Close the current Kiwoom/OpenAPI session and log in to the live server before real trading.": "모의 서버·실서버",
  "A resolved Kiwoom account number is required.": "계좌번호",
  "A 4-digit account password must be provided first.": "주문 비번 4자리",
  "Account overview/authentication is not ready yet.": "인증 미완",
  "Account financial snapshot is incomplete.": "스냅샷 미완",
  "Account overview unavailable. Check account password registration.": "계좌값 없음",
  "Engine is already active.": "엔진 이미 실행 중",
  "Autotrade engine is already active.": "엔진 이미 실행 중",
  "Engine is already stopped.": "엔진 이미 중지",
  "Autotrade engine is not active.": "엔진 미실행",
  "Autotrade engine is stopped in real mode.": "엔진 중지",
  "Candidate scan is stale before real trading.": "시작 전 스캔",
  "Live account sync is stale before real trading.": "계좌 재동기화",
  "Already in paper mode.": "이미 모의 모드입니다.",
  "Already in real mode.": "이미 실거래",
  "Stop width is too tight.": "손절폭 과소",
  "Stop the autotrade engine before switching mode.": "모드 전환 전 엔진 중지",
  "Stop the autotrade engine before changing mode.": "모드 전환 전 엔진 중지",
  "Stop the autotrade engine before refreshing the candidate scan.": "스캔 갱신 전 엔진 중지",
  "scan_refresh_blocked_engine_active": "엔진 중지 후 스캔",
  "scan_already_fresh": "최신 스캔",
  "current_session": "현재 세션",
  "start_scan_refresh_done": "스캔 완료",
  "start_scan_refresh_in_progress": "스캔 진행 중",
  "start_scan_refresh_interrupted": "스캔 중단",
  "start_scan_refresh_cooldown": "방금 갱신 시도됨 · 잠시 후 재시도",
  "start_scan_refresh_failed": "스캔 실패",
  "start_scan_refresh_still_stale": "재스캔 뒤 후보 오래됨",
  "Previous scan refresh was interrupted before completion.": "이전 스캔 중단",
  "Scan refresh was interrupted before completion.": "스캔 중단",
  "Existing Kiwoom session is not connected. Run account prepare before scanning.": "스캔 준비",
  "No symbols resolved for start-time scan.": "시작 전 종목 없음",
  "Multiple Kiwoom accounts were found. Choose the live account before refreshing account balances.": "계좌 선택",
  "Account overview returned no data. Register the inquiry password in Kiwoom or save the 4-digit account password first.": "예수금 없음",
  "Account overview returned no data. Confirm the Kiwoom account password registration window and try refresh again.": "예수금 없음",
  "현금/평가 요약 조회 결과가 비어 있습니다.": "현금 없음",
  "Kiwoom session is not connected. Click 'Connect Kiwoom API' first.": "세션 미연결",
  "A successful live account sync is required before real trading.": "계좌 동기화 필요",
  "A fresh live account sync is required before real trading.": "계좌 재동기화 필요",
  "Live quote is required for real trading.": "실시간가 필요",
  "Minimum order notional is below 300000 KRW.": "최소 주문금액 미달",
  "Minimum order notional requires more spendable cash than available.": "주문가능금액 부족",
  "Minimum order notional would exceed the per-trade risk budget.": "최소 매수 리스크 초과",
  "Minimum position top-up requires more spendable cash than available.": "보유금액 보정 현금 부족",
  "Minimum position top-up would exceed the per-trade risk budget.": "보유금액 보정 리스크 초과",
  "Under-minimum partial fill cleanup is required before adding.": "부분체결 추가",
  "Position already exists for this symbol.": "이미 보유 중",
  "Daily buy limit already reached for this symbol.": "당일 매수 한도 도달",
  "Per-symbol daily buy limit reached.": "당일 매수 한도 도달",
  "Daily new-buy limit reached.": "당일 신규매수 한도 도달",
  "Daily new-buy limit reached": "당일 신규매수 한도 도달",
  "Current price is unavailable.": "현재가 없음",
  "Available cash is too low for one share.": "주문가능금액 부족",
  "Risk/reward is below the minimum threshold.": "손익비 미달",
  "External Kiwoom Gateway is not connected.": "Gateway 미연결",
  "External Kiwoom Gateway live order submission is not enabled.": "실주문 미개방",
  "External Kiwoom Gateway is not connected. Run explicit Gateway connect before real autotrade start.": "Gateway 연결 확인",
  "Real autotrade start requires confirm_live=true.": "시작 전 체크",
  "Real autotrade start is paused by tmp/auto_prepare.paused.": "자동 준비 중지",
  "Real autotrade is paused by tmp/auto_prepare.paused.": "자동 준비 중지",
  "Autotrade start is blocked outside the buy window.": "매수 시간 아님",
  "Candidate scan is older than 180 minutes.": "스캔 오래됨",
  "Candidate scan time is unknown.": "스캔 시각 없음",
  "Candidate snapshot is older than 180 minutes.": "후보 오래됨",
  "Start will refresh stale scan/live sync before trading.": "시작 전 스캔·계좌",
  "Group exposure limit reached.": "그룹 한도",
  "score below threshold": "점수 기준 미달",
  "Early rebound setups need confirmation before sizing up.": "초기 반등",
  "Prefer disciplined pullback entries near support.": "지지 진입",
  "Still below the preferred entry pocket. Wait for support confirmation.": "진입 아래",
  "Gap versus MA20 is too extended for a disciplined entry.": "20일선 이격 과대",
  "Overheated names stay watch-only until they reset.": "과열·감시",
  "Rebound setup is too volatile or extended for a fresh entry.": "반등 과열 · 보류",
  "Treat this as rebound watch-only until volatility cools or price resets.": "반등 감시",
  "Rebound setups need a cleaner reset when group context is already weakening.": "그룹 약화",
  "Keep rebound setups on a short leash until breadth stabilizes.": "안정",
  "Consecutive stop-loss limit tightened the engine into risk-off mode.": "연속 손절 제한 · 경계",
  "Leader and breadth weakness are raising follow-through risk.": "리더·그룹 약화",
  "Leader and breadth weakness are severe.": "리더·그룹 약화",
  "Avoid chasing while the group leader and breadth are fading.": "리더·그룹 약화·추격 금지",
  "Context risk is elevated, so wait for a cleaner reset.": "컨텍스트 위험",
  "Group momentum is fading. Favor smaller size and review partial profits.": "그룹 약화·축소",
  "Broad market risk-off conditions reduce late follow-through.": "시장 위험",
  "Late follow-through risk is elevated.": "늦은 추격 약화",
  "A live partial fill is below the configured minimum order notional and needs cleanup.": "부분체결",
  "Current-session automatic premarket allocation is applied.": "장전 자동 배분 적용",
  "Automatic premarket allocation is blocked by readiness.": "운용 준비 미완 · 신규매수 한도 0원",
  "No applied current-session policy; defensive budget is shown.": "현재 세션 미적용 · 방어 한도 표시",
  "Market strength and account equity set gradual BUY caps automatically. Targets never force a BUY or SELL.": "장세 강도·계좌자산 기준 자동 한도 · 목표치는 매수·매도를 강제하지 않음",
  "strategy_capital_policy_invalid": "전략자금 상태 확인 필요",
  "strategy_remaining_capital_at_or_below_stop_floor": "전략 잔여자금 하한 도달",
  "broker_orderable_cash_exhausted": "브로커 주문가능금액 소진",
};

function localizeReasonPart(part: string) {
  const trimmed = part.trim();
  if (!trimmed) return "";
  const normalized = trimmed
    .replace(/키움 로그인\s*\/\s*API 연결/g, "키움 로그인 / 연결")
    .replace(/키움 로그인\/API 연결/g, "키움 로그인 / 연결")
    .replace(/키움 API 세션/g, "키움 연결")
    .replace(/API 연결/g, "연결")
    .replace(/로그인\/API 연결/g, "로그인 / 연결")
    .replace(/로그인\/연결/g, "로그인 / 연결");

  if (normalized === "Kiwoom primary order/API session is not connected.") {
    return "실주문 세션 미연결";
  }
  if (normalized === "Gateway connect failed.") {
    return "Gateway 연결 실패";
  }
  if (normalized === "gateway_disconnected") {
    return "Gateway 연결 끊김";
  }
  if (normalized === "Gateway login was requested. Complete the Kiwoom login window, then refresh account status.") {
    return "Gateway 연결 확인";
  }
  if (normalized === "Gateway is connected. Refresh the account snapshot to complete account readiness.") {
    return "외부 갱신";
  }
  if (normalized === "External Gateway owns the Kiwoom session. Use Gateway login and account refresh; do not open a legacy helper account window from the API process.") {
    return "Gateway 상태 확인";
  }
  if (normalized === "A successful live account sync is required before real trading.") {
    return "계좌 동기화 필요";
  }
  if (normalized === "A fresh live account sync is required before real trading.") {
    return "계좌 재동기화 필요";
  }
  if (normalized === "External Kiwoom Gateway is not connected. Run explicit Gateway connect before real autotrade start.") {
    return "Gateway 연결 확인";
  }
  if (normalized === "Candidate scan is older than 180 minutes.") {
    return "스캔 갱신";
  }
  if (normalized === "Candidate scan time is unknown.") {
    return "스캔 시각 확인";
  }
  if (normalized === "Candidate snapshot is older than 180 minutes.") {
    return "후보 오래됨";
  }
  if (normalized === "Start will refresh stale scan/live sync before trading.") {
    return "시작 전 스캔·계좌";
  }
  if (normalized === "Group exposure limit reached.") {
    return "그룹 한도";
  }
  if (normalized === "score below threshold") {
    return "점수 기준 미달";
  }
  if (normalized === "A live partial fill is below the configured minimum order notional and needs cleanup.") {
    return "부분체결";
  }

  if (EXACT_REASON_MAP[normalized]) {
    return EXACT_REASON_MAP[normalized];
  }
  if (normalized.startsWith("Candidate scan is older than")) {
    return "스캔 오래됨 · 재스캔";
  }
  if (normalized.startsWith("score below threshold")) {
    return normalized.replace("score below threshold", "점수 기준 미달");
  }
  if (normalized.startsWith("New buys stop after ")) {
    return normalized.replace("New buys stop after ", "").replace(" KST.", " 이후에는 신규매수를 중지합니다.");
  }
  if (normalized.startsWith("Candidate snapshot is older than")) {
    return "후보 오래됨";
  }
  if (normalized.startsWith("Unable to refresh candidate scan before real start")) {
    return "시작 전 재스캔 실패 · 서버/로그 확인";
  }
  if (normalized.startsWith("Candidate scan cannot refresh now: market data window is closed and no fresh daily cache exists.")) {
    return "장 데이터 닫힘 · 장중 재시도";
  }
  if (normalized.startsWith("Latest live account sync failed.")) {
    return "동기화 실패";
  }
  if (normalized.includes("No live working orders to cancel.")) {
    return "취소할 실주문 없음";
  }
  if (normalized.includes("active gateway order intent already exists")) {
    return "같은 종목 주문 대기 중";
  }
  if (normalized.includes("account_bundle_cli returned invalid JSON")) {
    return "동기화 해석 실패";
  }
  if (normalized.includes("TR timeout for opw00001")) {
    return "예수금 시간초과";
  }
  if (normalized.includes("Account overview returned empty financial fields")) {
    return "예수금 없음";
  }
  if (normalized.includes("Login timeout")) {
    return "키움 로그인 시간초과";
  }
  if (normalized.includes("account_not_ready")) {
    return "인증 대기";
  }
  return normalized;
}

export function localizeSystemReason(value?: string | null) {
  if (!value) return value || "";
  return value
    .split(";")
    .map((part) => localizeReasonPart(part))
    .filter(Boolean)
    .join(" / ");
}
