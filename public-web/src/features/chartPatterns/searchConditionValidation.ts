import { EVENT_WINDOWS, eventRuleToken, parseEventRule, type SearchEventRule } from "./searchEvents";

/** Explain a rejected draft; the applied-token parser remains the validity authority. */
export function eventRuleValidationMessage(rule: SearchEventRule): string | null {
  if (parseEventRule(eventRuleToken(rule))) return null;
  if (!EVENT_WINDOWS.includes(rule.window)) return "발생 기간을 선택하세요.";
  if (rule.kind === "rebound") {
    if (!Number.isFinite(rule.drop)) return "선행 하락률을 입력하세요.";
    if (rule.drop <= 0 || rule.drop >= 100) return "선행 하락률은 0보다 크고 100보다 작아야 합니다.";
    if (!Number.isFinite(rule.rebound)) return "후속 반등률을 입력하세요.";
    if (rule.rebound <= 0) return "후속 반등률은 0보다 커야 합니다.";
  }
  if (rule.kind === "numeric") {
    if (!Number.isFinite(rule.value)) return rule.operator === "between" ? "하한을 입력하세요." : "기준값을 입력하세요.";
    if (rule.operator === "between") {
      if (!Number.isFinite(rule.upper)) return "상한을 입력하세요.";
      if (rule.value > rule.upper!) return "하한은 상한 이하여야 합니다.";
    }
  }
  if ((rule.kind === "cross" || rule.kind === "recross") && rule.left === rule.right) return "서로 다른 비교 대상을 선택하세요.";
  return "유효한 이벤트 조건을 선택하세요.";
}
