export function toneForEventSignalLevel(level: string | null | undefined): "warning" | "info" | "muted" {
  if (level === "actionable") return "warning";
  if (level === "context") return "info";
  return "muted";
}

export function labelForEventSignalLevel(level: string | null | undefined) {
  if (level === "actionable") return "매매 신호";
  if (level === "context") return "문맥 참고";
  if (level === "noise") return "약한 공지";
  return "분류 대기";
}
