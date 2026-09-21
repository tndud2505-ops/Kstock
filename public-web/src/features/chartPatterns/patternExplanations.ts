import type { PatternKind, PatternMatch } from "./patternPresentation";

export const PATTERN_EXPLANATIONS: Record<PatternKind, string> = {
  support: "가격이 비슷한 구간에서 반복해서 반등한 흔적입니다. 지지대가 있어도 아래로 깨질 수 있습니다.",
  resistance: "가격이 비슷한 구간에서 반복해서 막힌 흔적입니다. 저항대가 있어도 위로 뚫릴 수 있습니다.",
  range: "고점과 저점이 두 수평 경계 안에서 오갑니다. 경계 바깥 종가와 그 뒤 되돌림을 구분합니다.",
  uptrend: "고점도 높아지고 저점도 높아지는 구조입니다. 종가 기울기 하나만 양수인 경우와 다릅니다.",
  downtrend: "고점도 낮아지고 저점도 낮아지는 구조입니다. 이후에도 하락한다는 예측은 아닙니다.",
  double_bottom: "하락 뒤 두 번 비슷한 바닥을 만들고 반등합니다. 가운데 고점인 목선을 종가로 넘어야 돌파 확인입니다.",
  double_top: "상승 뒤 두 번 비슷한 고점을 만듭니다. 가운데 저점인 목선 아래로 종가가 내려가야 이탈 확인입니다.",
  head_shoulders: "왼쪽 어깨 → 더 높은 머리 → 오른쪽 어깨입니다. 두 중간 저점을 이은 목선 아래 종가를 확인합니다.",
  inverse_head_shoulders: "왼쪽 어깨 → 더 낮은 머리 → 오른쪽 어깨입니다. 두 중간 고점을 이은 목선 위 종가를 확인합니다.",
  ascending_triangle: "윗 경계는 거의 수평이고 저점은 높아집니다. 이름과 달리 아래로 이탈할 수도 있으므로 실제 방향을 확인합니다.",
  descending_triangle: "아랫 경계는 거의 수평이고 고점은 낮아집니다. 위로 돌파할 수도 있으므로 방향을 미리 확정하지 않습니다.",
  symmetrical_triangle: "고점은 낮아지고 저점은 높아집니다. 점점 좁아지는 두 경계 중 어느 쪽으로 종가가 나오는지 봅니다.",
  bull_flag: "강한 상승 직후 두 평행선 안에서 짧게 조정합니다. 급등이라는 앞부분이 없는 작은 채널은 깃발로 분류하지 않습니다.",
  bear_flag: "강한 하락 직후 두 평행선 안에서 짧게 반등·조정합니다. 하방 재이탈과 반대 방향 무효를 구분합니다.",
  bull_pennant: "강한 상승 직후 짧은 삼각형으로 조정합니다. 큰 움직임 앞부분, 조정 기간, 수렴을 함께 봅니다.",
  bear_pennant: "강한 하락 직후 짧은 삼각형으로 조정합니다. 작은 삼각형 모양만으로 지속형이라 판단하지 않습니다.",
};

export function patternStateExplanation(match: PatternMatch): string {
  if (match.stage === "confirmed") return match.direction === "up"
    ? "상방 돌파는 종가가 위쪽 경계선을 넘어선 상태입니다."
    : "하방 이탈은 종가가 아래쪽 경계선 밑으로 내려온 상태입니다.";
  if (match.stage === "forming") return "형성 중은 모양이 나타났지만, 종가의 경계선 돌파나 이탈이 아직 확인되지 않은 상태입니다.";
  if (match.stage === "invalidated") return "무효는 반대 방향으로 경계를 넘거나 돌파 뒤 되돌아와 기존 모양의 조건이 깨진 상태입니다.";
  return "형태 관찰은 최근 고점과 저점에서 이 구조가 확인된 상태입니다. 돌파나 이탈을 뜻하지는 않습니다.";
}
