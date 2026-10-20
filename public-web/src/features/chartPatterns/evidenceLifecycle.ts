import type { ComparisonEvidence } from "@shared/types/chartComparison";
import { EVIDENCE_REGISTRY } from "./evidenceRegistry";
import { displayPatternDate } from "./classicPatterns";
import { oppositeBreakoutFailure } from "./comparisonPresentation";

/** Explain saved scored evidence. No detection, lifecycle updates, or score changes. */
export function evidenceLifecycle(e: ComparisonEvidence, asOf: string) {
  const rows: { label: string; value: string }[] = [];
  const price = (n: number) => `${n.toLocaleString("ko-KR", { maximumFractionDigits: 2 })}원`;
  const date = (value: string) => displayPatternDate(value);
  const spec = EVIDENCE_REGISTRY[e.kind as keyof typeof EVIDENCE_REGISTRY];
  const ended = ["failed", "reached", "expired"].includes(e.phase);
  const reversal = spec?.evaluator === "double" || spec?.evaluator === "shoulders";
  const expected = spec?.expected ?? e.direction;
  const opposite = oppositeBreakoutFailure(e);
  rows.push({ label: e.bucket === "pattern" ? "후보 인식" : "구조 인식", value: date(e.knownAt) });
  if (e.breakoutDate) rows.push({ label: opposite ? "반대 방향 경계 통과"
    : e.breakoutDate < e.knownAt ? "인식 전 경계 통과" : "종가 돌파 확인", value: date(e.breakoutDate) });
  if (opposite) rows.push({ label: "종료 사유", value: opposite });
  if (e.breakoutDate && e.breakoutDate < e.knownAt) rows.push({ label: "인식 시점 주의",
    value: "경계를 넘은 뒤 모양이 인식됐습니다. 경계 통과일에 이 모양을 미리 알 수 있었다는 뜻은 아닙니다." });
  if (typeof e.raw.terminalAt === "string") rows.push({ label: "종료 관측", value: date(e.raw.terminalAt) });
  if (e.bucket === "pattern") {
    if (!e.breakoutDate && !ended) {
      const boundary = (up: boolean) => {
        const guide = e.geometry?.guides.find(g => g.label === (up ? "저항선" : "지지선"));
        // Sloped boundaries are dated. Never present an old endpoint as today's threshold.
        return guide && (guide.from.price === guide.to.price || guide.to.date === asOf)
          ? price(guide.to.price) : up ? "해당 거래일의 위 경계" : "해당 거래일의 아래 경계";
      };
      rows.push({ label: "돌파 확인 조건", value: expected > 0 ? `종가 ${boundary(true)} 초과`
        : expected < 0 ? `종가 ${boundary(false)} 미만` : `종가 ${boundary(true)} 초과 또는 ${boundary(false)} 미만` });
    } else if (e.breakoutLevel !== null) rows.push({ label: "돌파 당시 기준선", value: price(e.breakoutLevel) });
    // Reversal candidates already carry the exact pivot used by the scorer, even
    // though failureLevel is populated only after breakout in the saved schema.
    const last = e.geometry?.points.slice(-1)[0];
    const failure = e.failureLevel ?? (reversal ? last?.price : null);
    if (failure != null && !opposite) rows.push({ label: e.breakoutDate ? "구조 실패 조건" : "후보 실패 조건",
      value: `종가 ${price(failure)} ${(e.breakoutDate ? e.direction : expected) > 0 ? "미만" : "초과"}${reversal ? ` · ${spec?.evaluator === "double" ? "두 번째 극점" : "오른쪽 어깨"} 기준` : ""}` });
    if (spec?.evaluator === "flag") rows.push({ label: "깃발 추가 실패 조건",
      value: "조정 구간의 반대 극점 이탈 또는 깃대의 50% 초과 되돌림. 돌파 후에는 돌파 당시 반대 경계 이탈도 포함합니다." });
    if (!e.breakoutDate && !reversal && spec?.evaluator !== "flag") rows.push({ label: "돌파 전 종료 조건",
      value: spec?.evaluator === "pennant" ? "수렴 끝 도달·20거래일 경과 또는 깃대 반대 방향의 최초 돌파"
        : spec?.evaluator === "triangle" ? "수렴 끝 도달 또는 인식 후 20거래일 경과"
        : "인식 후 20거래일 경과" });
    if (e.target !== null && !(expected && e.direction !== expected)) rows.push({ label: "구조상 목표", value: `${price(e.target)} · 도달 보장 아님` });
    if (e.phase === "returned") rows.push({ label: "현재 의미", value: "종가가 돌파선으로 돌아왔지만 구조 실패 조건에는 아직 닿지 않았습니다." });
    if (e.phase === "forming") rows.push({ label: "현재 의미", value: "모양 후보만 인식했습니다. 종가 돌파는 아직 확인되지 않았습니다." });
    if (e.phase === "expired") rows.push({ label: "만료 기준", value:
      `${!e.breakoutDate && ["triangle", "pennant"].includes(spec?.evaluator ?? "") ? "수렴 끝 도달 또는 " : ""}인식일·돌파일 중 늦은 날부터 20거래일 경과. 저장된 종료일 이후에는 같은 사건의 기여가 되살아나지 않습니다.` });
  } else if (e.bucket === "direction" && e.failureLevel !== null) {
    rows.push({ label: "추세 실패 조건", value: `종가 ${price(e.failureLevel)} ${e.direction > 0 ? "미만 · 마지막 저점" : "초과 · 마지막 고점"}` });
  } else if (e.bucket === "reaction") {
    for (const [key, label] of [["touchDate", "가격대 접촉"], ["reactionDate", "반응 확인"]] as const) {
      if (typeof e.raw[key] === "string") rows.push({ label, value: date(e.raw[key] as string) });
    }
    if (e.phase === "near") rows.push({ label: "반응 확인 조건", value: "접촉 이후 다른 일봉의 종가로 반등·반락을 확인합니다. 선 근처에 있다는 것만으로 확인하지 않습니다." });
  }
  rows.push({ label: "현재 점수 반영", value: e.selected && e.contribution
    ? `${e.contribution > 0 ? "+" : ""}${e.contribution.toFixed(1)}점`
    : ended ? "없음 · 종료된 근거"
    : e.contribution ? `제외 · 같은 방향의 더 강한 ${e.bucket === "pattern" ? "모양" : e.bucket === "direction" ? "추세" : "가격대 반응"} 근거 반영 중`
    : "없음 · 현재 유효한 가감점 없음" });
  return rows;
}
