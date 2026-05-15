const EXACT_REASON_MAP: Record<string, string> = {
  "New buys stop after 15:00 KST.": "15:00 이후에는 신규매수를 중지합니다.",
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
  "Engine is already stopped.": "엔진이 이미 중지되어 있습니다.",
  "Already in paper mode.": "이미 모의 모드입니다.",
  "Already in real mode.": "이미 실거래 모드입니다.",
  "Stop width is too tight.": "손절 폭이 너무 좁습니다.",
  "Stop the autotrade engine before switching mode.": "모드를 바꾸기 전에 자동매매 엔진을 먼저 중지해 주세요.",
  "Multiple Kiwoom accounts were found. Choose the live account before refreshing account balances.": "계좌가 여러 개라 자동으로 확정하지 못했습니다. 사용할 계좌를 먼저 선택해 주세요.",
  "Account overview returned no data. Register the inquiry password in Kiwoom or save the 4-digit account password first.": "예수금 조회 데이터가 비어 있습니다. 키움 계좌창에서 조회 비밀번호를 등록했는지 확인해 주세요.",
  "Account overview returned no data. Confirm the Kiwoom account password registration window and try refresh again.": "예수금 조회 데이터가 비어 있습니다. 계좌 비밀번호 창을 확인한 뒤 다시 새로고침해 주세요.",
  "Kiwoom session is not connected. Click 'Connect Kiwoom API' first.": "키움 세션이 아직 연결되지 않았습니다. 먼저 로그인/API 연결을 눌러 주세요.",
  "A successful live account sync is required before real trading.": "실거래 전에는 최근 실계좌 동기화가 한 번은 성공해야 합니다.",
  "A fresh live account sync is required before real trading.": "실거래 시작 전에 실계좌 동기화를 다시 확인합니다.",
  "Candidate scan is older than 180 minutes.": "스캔 결과가 오래되어 시작 전에 최신 스캔을 다시 실행합니다.",
  "Candidate scan time is unknown.": "스캔 기준 시간이 없어 시작 전에 최신 스캔이 필요합니다.",
  "Candidate snapshot is older than 180 minutes.": "후보 스냅샷이 오래되어 최신 스캔이 필요합니다.",
  "Start will refresh stale scan/live sync before trading.": "시작 전에 최신 스캔과 실계좌 동기화를 먼저 실행합니다.",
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
