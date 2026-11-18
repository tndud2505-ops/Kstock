export type LeadLagCriterion = "correlation" | "direction" | "mean_reaction" | "positive_ratio";

// Display reference: industry_lead_lag_v1 / RsLeadLagConfig.minimum_lag_correlation.
// This component never classifies a relationship or contributes to a score.
export const LEAD_LAG_MINIMUM_R = 0.20;

const slate = "#56677e";
const rose = "#ed3157";
const muted = "#647184";
const rule = "#bdc9d8";
const pale = "#edf1f5";

// Illustrative industry-adjusted cumulative returns over the three sessions
// after each qualified lead event; five positives, three larger negatives.
const meanReactions = [0.4, 0.8, -1.8, 0.6, -2.4, 0.2, -1.8, 0.4];
const meanReaction = meanReactions.reduce((sum, value) => sum + value, 0) / meanReactions.length;
const forwardR = 0.32;
const reverseR = 0.30;
const directionGap = forwardR - reverseR;
const positiveReactions = [true, true, true, true, false, false, false, false];
const positiveCount = positiveReactions.filter(Boolean).length;
const positiveRatio = positiveCount / positiveReactions.length * 100;

function correlationLabel(value: number): string {
  // Public R is serialized to six decimals. Preserve a below-reference value
  // when a two-decimal label would otherwise make it look equal to 0.20.
  return value < LEAD_LAG_MINIMUM_R && value.toFixed(2) === LEAD_LAG_MINIMUM_R.toFixed(2)
    ? value.toFixed(6).replace(/0+$/, "")
    : value.toFixed(2);
}

export function LeadLagCriterionDiagram({ criterion, observedR }: {
  criterion: LeadLagCriterion;
  observedR: number | null;
}) {
  const r = observedR ?? 0.12;
  const rLabel = correlationLabel(r);
  const rSource = observedR === null ? "예시" : "관측";
  const rX = (value: number) => 54 + (Math.max(-1, Math.min(1, value)) + 1) / 2 * 542;
  const directionX = (value: number) => 228 + value / 0.4 * 208;
  const zeroY = 80;
  const reactionY = (value: number) => zeroY - value * 18;
  const labels: Record<LeadLagCriterion, string> = {
    correlation: `${rSource} R ${rLabel}, 기준 R ${LEAD_LAG_MINIMUM_R.toFixed(2)}. −1부터 1까지의 눈금에서 비교.`,
    direction: `가상 예시. 선행 후보에서 후행 후보 방향 R ${forwardR.toFixed(2)}, 역방향 최대 R ${reverseR.toFixed(2)}. 차이 ${directionGap.toFixed(2)}, 최소 기준 0.05.`,
    mean_reaction: `가상 예시. 선행 사건 8회 이후 각 3거래일 업종 보정 누적수익률: ${meanReactions.map(value => `${value > 0 ? "+" : ""}${value.toFixed(1)}%`).join(", ")}. 평균 ${meanReaction.toFixed(2)}%, 기준은 0% 초과.`,
    positive_ratio: `가상 예시. 선행 사건 이후 3거래일 업종 보정 누적수익률이 양수인 사건 ${positiveCount}회, 음수인 사건 4회, 총 ${positiveReactions.length}회. 양수 비율 ${positiveRatio.toFixed(0)}%, 최소 기준 55%.`,
  };

  return <svg
    className={`lead-lag-criterion-plot is-${criterion}`}
    viewBox="0 0 650 160"
    width="100%"
    style={{ display: "block", height: "auto" }}
    role="img"
    aria-label={labels[criterion]}
    fontFamily="inherit"
    fontSize="20"
    fill={muted}
  >
    {criterion === "correlation" && <g>
      <text x="20" y="28" fill={slate} fontWeight="600" className="lead-lag-criterion-value">
        {rSource} R {rLabel}
      </text>
      <text x="630" y="28" textAnchor="end">기준 R ≥ {LEAD_LAG_MINIMUM_R.toFixed(2)}</text>
      <line x1="54" x2="596" y1="86" y2="86" stroke={pale} strokeWidth="8" />
      {[-1, 0, 1].map(tick => <g key={tick}>
        <line x1={rX(tick)} x2={rX(tick)} y1="77" y2="96" stroke={rule} strokeWidth="1.5" />
        <text x={rX(tick)} y="137" textAnchor="middle">{tick === -1 ? "−1" : tick}</text>
      </g>)}
      <line
        x1={rX(LEAD_LAG_MINIMUM_R)} x2={rX(LEAD_LAG_MINIMUM_R)}
        y1="52" y2="110" stroke={rose} strokeWidth="2" strokeDasharray="4 4"
      />
      <text x={rX(LEAD_LAG_MINIMUM_R)} y="137" textAnchor="middle" fill={rose}>
        {LEAD_LAG_MINIMUM_R.toFixed(2)}
      </text>
      <line x1={rX(r)} x2={rX(r)} y1="59" y2="86" stroke={slate} strokeWidth="2" />
      <circle cx={rX(r)} cy="86" r="7" fill="white" stroke={slate} strokeWidth="3" />
    </g>}

    {criterion === "direction" && <g>
      <text x="18" y="44" fill={slate}>
        선행 후보<tspan x="18" dy="24">→ 후행 후보</tspan>
      </text>
      <text x="18" y="108" fill={rose}>
        후행 후보<tspan x="18" dy="24">→ 선행 후보</tspan>
      </text>
      <line x1="228" x2="228" y1="30" y2="134" stroke={rule} />
      <rect x="228" y="43" width={directionX(forwardR) - 228} height="20" fill={slate} />
      <rect x="228" y="107" width={directionX(reverseR) - 228} height="20" fill={rose} />
      <text x={directionX(forwardR) + 12} y="60" fill={slate} fontWeight="600">{forwardR.toFixed(2)}</text>
      <text x={directionX(reverseR) + 12} y="124" fill={rose} fontWeight="600">{reverseR.toFixed(2)}</text>
      <path
        d={`M${directionX(forwardR)},68 V86 H${directionX(reverseR)} V102`}
        fill="none" stroke={rule} strokeWidth="1.5"
      />
      <text x="228" y="154" fontSize="17">0</text>
      <text x="436" y="154" textAnchor="end" fontSize="17">R</text>
      <line x1="484" x2="484" y1="28" y2="139" stroke={rule} />
      <text x="510" y="44">방향 차이</text>
      <text x="510" y="87" fontSize="30" fill={slate} fontWeight="600" className="lead-lag-criterion-value">
        {directionGap.toFixed(2)}
      </text>
      <text x="510" y="125" fontSize="18">기준 ≥ 0.05</text>
    </g>}

    {criterion === "mean_reaction" && <g>
      <text x="20" y="25" fontSize="18">사건별 3거래일 업종 보정 누적수익률(%)</text>
      <line x1="48" x2="452" y1={zeroY} y2={zeroY} stroke={rule} strokeDasharray="4 4" />
      <text x="28" y={zeroY + 6} textAnchor="middle" fontSize="18">0</text>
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
            x={x + 15} y={positive ? reactionY(value) - 9 : reactionY(value) + 20}
            textAnchor="middle" fontSize="18" fill={positive ? rose : slate}
          >{positive ? "+" : "−"}{Math.abs(value).toFixed(1)}</text>
        </g>;
      })}
      <line x1="484" x2="484" y1="41" y2="144" stroke={rule} />
      <text x="510" y="57">평균</text>
      <text x="510" y="97" fontSize="29" fill={slate} fontWeight="600" className="lead-lag-criterion-value">
        {meanReaction.toFixed(2).replace("-", "−")}%
      </text>
      <text x="510" y="133" fontSize="18">기준 &gt; 0%</text>
    </g>}

    {criterion === "positive_ratio" && <g>
      <text x="20" y="67">양수</text>
      <text x="20" y="122">음수</text>
      {positiveReactions.map((positive, index) => {
        const x = 126 + index % 4 * 87;
        const y = index < 4 ? 60 : 115;
        return <g key={index}>
          <circle cx={x} cy={y} r="18" fill={positive ? rose : "white"} stroke={positive ? rose : slate} strokeWidth="2" />
          <path
            d={`M${x - 7},${y} H${x + 7}${positive ? ` M${x},${y - 7} V${y + 7}` : ""}`}
            fill="none" stroke={positive ? "white" : slate} strokeWidth="2.5"
          />
        </g>;
      })}
      <line x1="484" x2="484" y1="28" y2="139" stroke={rule} />
      <text x="510" y="44" fontSize="18">양수 {positiveCount} / {positiveReactions.length}회</text>
      <text x="510" y="91" fontSize="32" fill={rose} fontWeight="600" className="lead-lag-criterion-value">
        {positiveRatio.toFixed(0)}%
      </text>
      <text x="510" y="129" fontSize="18">기준 ≥ 55%</text>
    </g>}
  </svg>;
}
