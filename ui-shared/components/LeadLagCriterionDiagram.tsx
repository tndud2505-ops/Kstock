export type LeadLagCriterion = "correlation" | "direction" | "mean_reaction" | "positive_ratio";

// Display reference: industry_lead_lag_v1 / RsLeadLagConfig.minimum_lag_correlation.
// This component never classifies a relationship or contributes to a score.
export const LEAD_LAG_MINIMUM_R = 0.20;

const slate = "#56677e";
const rose = "#ed3157";
const muted = "#647184";
const rule = "#bdc9d8";
const pale = "#edf1f5";
const shortfallFill = "#fbd9e0";
const metFill = "#dcece4";

// Illustrative industry-adjusted cumulative returns over the three sessions
// after each qualified lead event; five positives, three larger negatives.
const meanReactions = [0.4, 0.8, -1.8, 0.6, -2.4, 0.2, -1.8, 0.4];
const meanReaction = meanReactions.reduce((sum, value) => sum + value, 0) / meanReactions.length;
const forwardR = 0.32;
const reverseR = 0.30;
const minimumDirectionGap = 0.05;
const requiredForwardR = reverseR + minimumDirectionGap;
const directionGap = forwardR - reverseR;
const sampleCount = 8;
const positiveCount = 4;
const minimumPositiveRatio = 0.55;
const requiredPositiveCount = Math.ceil(sampleCount * minimumPositiveRatio);
const positiveRatio = positiveCount / sampleCount * 100;
const minimumPositiveLabel = (minimumPositiveRatio * 100).toFixed(0);
const formatR = new Intl.NumberFormat("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 6 });

function CorrelationGap({ value, observed }: { value: number; observed: boolean }) {
  const gap = LEAD_LAG_MINIMUM_R - value;
  // Use a local, labeled linear scale. Public R has up to six decimals.
  const step = 10 ** Math.floor(Math.log10(Math.max(1e-6, gap)));
  const lower = Math.max(-1, Math.floor(value / step) * step - step);
  const upper = Math.min(1, LEAD_LAG_MINIMUM_R + 2 * step);
  const left = 56, right = 594;
  const x = (r: number) => left + ((r - lower) / (upper - lower)) * (right - left);
  const observedX = x(value), thresholdX = x(LEAD_LAG_MINIMUM_R);
  return <g>
    <text x={Math.max(100, observedX)} y="30" textAnchor="middle" fill={slate} fontWeight="650">
      {observed ? "관측" : "예시"} R {formatR.format(value)}
    </text>
    <text x={Math.min(565, thresholdX)} y="30" textAnchor="middle" fill={slate} fontWeight="650">
      최소 R {formatR.format(LEAD_LAG_MINIMUM_R)}
    </text>
    <rect x={left} y="60" width={right - left} height="25" fill={pale} />
    <rect x={thresholdX} y="60" width={right - thresholdX} height="25" fill={metFill} />
    <rect x={observedX} y="60" width={thresholdX - observedX} height="25" fill={shortfallFill} />
    <text x={(thresholdX + right) / 2} y="78" textAnchor="middle" fill="#3e5d50" fontSize="17">기준 충족</text>
    <line x1={observedX} x2={observedX} y1="40" y2="85" stroke={slate} strokeWidth="2" />
    <circle cx={observedX} cy="72.5" r="5.5" fill={slate} />
    <line x1={thresholdX} x2={thresholdX} y1="40" y2="89" stroke={slate} strokeWidth="2" strokeDasharray="5 3" />
    <path d={`M${observedX},91 V100 H${thresholdX} V91`} fill="none" stroke={rose} strokeWidth="2" />
    <text x={(observedX + thresholdX) / 2} y="126" textAnchor="middle" fill="#bc2947" fontWeight="650">
      {formatR.format(gap)} 부족
    </text>
    <text x={left} y="106" fontSize="17">{formatR.format(lower)}</text>
    <text x={right} y="106" textAnchor="end" fontSize="17">{formatR.format(upper)}</text>
    <text x="325" y="153" textAnchor="middle" fontSize="17">기준 주변 확대</text>
  </g>;
}

export function LeadLagCriterionDiagram({ criterion, observedR }: {
  criterion: LeadLagCriterion;
  observedR: number | null;
}) {
  const r = observedR ?? 0.12;
  const rSource = observedR === null ? "예시" : "관측";
  const directionLeft = 172;
  const directionX = (value: number) => directionLeft + value / 0.4 * 436;
  const zeroY = 77;
  const reactionY = (value: number) => zeroY - value * 22;
  const meanY = reactionY(meanReaction);
  const averageLabel = meanReaction.toFixed(2).replace("-", "−");
  const responseX = (index: number) => 70 + index * 72;
  const missingX = responseX(positiveCount);
  const labels: Record<LeadLagCriterion, string> = {
    correlation: `${rSource} R ${formatR.format(r)}에서 최소 기준 ${formatR.format(LEAD_LAG_MINIMUM_R)}까지 ${formatR.format(LEAD_LAG_MINIMUM_R - r)} 부족. 기준 주변 확대.`,
    direction: `가상 예시. 역방향 최대 R ${reverseR.toFixed(2)}보다 ${minimumDirectionGap.toFixed(2)} 높은 ${requiredForwardR.toFixed(2)}가 필요합니다. 정방향 R은 ${forwardR.toFixed(2)}여서 ${(requiredForwardR - forwardR).toFixed(2)} 부족합니다.`,
    mean_reaction: `가상 예시. 선행 사건 8회 이후 각 3거래일 업종 보정 누적수익률: ${meanReactions.map(value => `${value > 0 ? "+" : ""}${value.toFixed(1)}%`).join(", ")}. 평균 ${meanReaction.toFixed(2)}%, 기준은 0% 초과.`,
    positive_ratio: `가상 예시. 전체 ${sampleCount}회 중 양수 반응 ${positiveCount}회, ${positiveRatio.toFixed(0)}%. 최소 ${minimumPositiveLabel}%를 채우려면 ${requiredPositiveCount}회가 필요해 ${requiredPositiveCount - positiveCount}회 부족합니다.`,
  };

  return <svg
    className={`lead-lag-criterion-plot is-${criterion}`}
    viewBox="0 0 650 166"
    width="100%"
    style={{ display: "block", height: "auto" }}
    role="img"
    aria-label={labels[criterion]}
    fontFamily="inherit"
    fontSize="20"
    fill={muted}
  >
    {criterion === "correlation" && <CorrelationGap value={r} observed={observedR !== null} />}

    {criterion === "direction" && <g>
      <text x="18" y="63" fill={slate}>선행 → 후행</text>
      <text x="18" y="114">후행 → 선행</text>
      <rect x={directionLeft} y="43" width="436" height="28" fill={pale} />
      <rect x={directionLeft} y="94" width="436" height="28" fill={pale} />
      <rect x={directionLeft} y="43" width={directionX(forwardR) - directionLeft} height="28" fill={slate} />
      <rect x={directionLeft} y="94" width={directionX(reverseR) - directionLeft} height="28" fill="#8290a0" />
      <rect x={directionX(forwardR)} y="43" width={directionX(requiredForwardR) - directionX(forwardR)} height="28" fill={shortfallFill} />
      <line x1={directionX(requiredForwardR)} x2={directionX(requiredForwardR)} y1="31" y2="78" stroke={rose} strokeWidth="2" strokeDasharray="5 3" />
      <text x={directionX(forwardR) - 9} y="63" textAnchor="end" fill="white" fontWeight="650">{forwardR.toFixed(2)}</text>
      <text x={directionX(reverseR) - 9} y="114" textAnchor="end" fill="white" fontWeight="650">{reverseR.toFixed(2)}</text>
      <text x={directionX(requiredForwardR)} y="23" textAnchor="middle" fill="#bc2947" fontWeight="650">필요 R {requiredForwardR.toFixed(2)}</text>
      <text x={directionLeft} y="153" fontSize="18">역방향과 차이 {directionGap.toFixed(2)} · 최소 {minimumDirectionGap.toFixed(2)}</text>
    </g>}

    {criterion === "mean_reaction" && <g>
      <text x="20" y="25" fontSize="18">급등 사례별 3거래일 반응 (%)</text>
      <rect x="47" y={zeroY} width="463" height={meanY - zeroY} fill={shortfallFill} />
      {meanReactions.map((value, index) => {
        const x = 66 + index * 48;
        const positive = value > 0;
        return <g key={index}>
          <rect
            x={x} y={Math.min(zeroY, reactionY(value))}
            width="30" height={Math.abs(reactionY(value) - zeroY)}
            fill={positive ? rose : slate}
          />
          <text
            x={x + 15} y={positive ? reactionY(value) - 9 : reactionY(value) + 18}
            textAnchor="middle" fontSize="18" fill={positive ? rose : slate}
          >{positive ? "+" : "−"}{Math.abs(value).toFixed(1)}</text>
        </g>;
      })}
      <line x1="47" x2="513" y1={zeroY} y2={zeroY} stroke={rule} strokeWidth="1.5" />
      <line x1="47" x2="509" y1={meanY} y2={meanY} stroke={rose} strokeWidth="2" strokeDasharray="5 3" />
      <path d={`M509,${meanY} L523,109`} fill="none" stroke={rose} strokeWidth="1.5" />
      <text x="520" y={zeroY + 5} fontSize="17">기준 0%</text>
      <text x="528" y="116" fontSize="19" fill="#bc2947" fontWeight="650">평균 {averageLabel}%</text>
    </g>}

    {criterion === "positive_ratio" && <g>
      <text x={missingX} y="25" textAnchor="middle" fill="#bc2947" fontWeight="650">{requiredPositiveCount - positiveCount}건 부족</text>
      <line x1={missingX} x2={missingX} y1="32" y2="53" stroke={rose} strokeWidth="2" />
      <line x1="70" x2="574" y1="75" y2="75" stroke={pale} strokeWidth="8" />
      {Array.from({ length: sampleCount }, (_, index) => {
        const x = responseX(index);
        const positive = index < positiveCount;
        const missing = index >= positiveCount && index < requiredPositiveCount;
        return <g key={index}>
          <circle cx={x} cy="75" r="19" fill={positive ? slate : missing ? shortfallFill : "white"} stroke={missing ? rose : positive ? slate : rule} strokeWidth="2" strokeDasharray={missing ? "4 3" : undefined} />
          <path d={`M${x - 7},75 H${x + 7}${positive ? ` M${x},68 V82` : ""}`} fill="none" stroke={positive ? "white" : missing ? rose : muted} strokeWidth="2.5" />
        </g>;
      })}
      <text x="48" y="137" fill={slate} fontWeight="650">양수 {positiveCount}/{sampleCount}건 · {positiveRatio.toFixed(0)}%</text>
      <text x="602" y="137" textAnchor="end">최소 {minimumPositiveLabel}% · {requiredPositiveCount}건 필요</text>
    </g>}
  </svg>;
}
