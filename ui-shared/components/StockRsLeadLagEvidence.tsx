import type { ReactNode } from "react";
import { rsLeadLagStatusLabel } from "../lib/rsLeadLag";
import type { RsLeadLagPairStatus } from "../types/rsLeadLag";
import { formatInteger, formatNumber } from "../utils/formatters";
import { RS_LEAD_LAG_STATUS_HELP, RS_LEAD_LAG_TERMS } from "../utils/rsLeadLagTerms";
import type { StockRsLeadLagRoleSummary } from "../utils/stockRsLeadLagRole";
import { PublicInfoHint } from "./PublicInfoHint";
import { StatusBadge } from "./StatusBadge";

function finite(value: unknown) {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function signedPercent(value: unknown, digits = 2) {
  const numeric = finite(value);
  if (numeric === null) return "미관측";
  return `${numeric > 0 ? "+" : ""}${formatNumber(numeric, digits)}%`;
}

function ratio(value: unknown) {
  const numeric = finite(value);
  return numeric === null ? "미관측" : `${formatNumber(numeric, 2)}배`;
}

function correlation(value: unknown) {
  const numeric = finite(value);
  return numeric === null ? "미관측" : formatNumber(numeric, 3);
}

function zscore(value: unknown) {
  const numeric = finite(value);
  if (numeric === null) return "미관측";
  return `${numeric > 0 ? "+" : ""}${formatNumber(numeric, 2)}σ`;
}

function displayDate(value: string) {
  if (/^\d{8}$/.test(value)) return `${value.slice(0, 4)}.${value.slice(4, 6)}.${value.slice(6, 8)}`;
  return value;
}

function statusTone(status: RsLeadLagPairStatus): "positive" | "warning" | "muted" | "info" {
  if (status === "reaction_start") return "positive";
  if (status === "waiting") return "info";
  if (status === "relationship_departed") return "warning";
  return "muted";
}

function EvidenceMetric({
  label,
  detail,
  value,
  muted = false,
}: {
  label: string;
  detail: string;
  value: ReactNode;
  muted?: boolean;
}) {
  return (
    <div className={`stock-detail-rs-metric${muted ? " is-muted" : ""}`}>
      <PublicInfoHint label={label} detail={detail}><span>{label}</span></PublicInfoHint>
      <strong>{value}</strong>
    </div>
  );
}

export function StockRsLeadLagEvidence({
  summary,
  rsHref = "/rs",
}: {
  summary: StockRsLeadLagRoleSummary | null | undefined;
  rsHref?: string;
}) {
  if (!summary) return null;
  const { leader, follower } = summary;
  if (!leader && !follower) return null;
  const followerPositiveCarRatio = finite(follower?.positiveCarRatio);

  return (
    <section className="stock-detail-rs-evidence" aria-label="업종 상대흐름과 선후행 관계">
      <header className="stock-detail-rs-head">
        <div>
          <span>업종 상대흐름</span>
          <strong>선후행 관계</strong>
          <p>{summary.industryLabel} · {displayDate(summary.asOfDate)} 기준</p>
        </div>
        <a href={rsHref}>업종 전체 보기</a>
      </header>

      {leader ? (
        <div className="stock-detail-rs-role">
          <div className="stock-detail-rs-role-head">
            <div>
              <StatusBadge tone="info">선행 종목</StatusBadge>
              <strong>현재 업종에서 먼저 움직인 관계가 관측됐습니다</strong>
            </div>
            {finite(leader.leaderScore) !== null ? (
              <PublicInfoHint label={RS_LEAD_LAG_TERMS.leaderScore.label} detail={RS_LEAD_LAG_TERMS.leaderScore.detail}>
                <span className="stock-detail-rs-score">KSTOCK {formatNumber(leader.leaderScore, 1)}점</span>
              </PublicInfoHint>
            ) : null}
          </div>
          <div className="stock-detail-rs-grid">
            <EvidenceMetric
              label={RS_LEAD_LAG_TERMS.adjustedReturn20.label}
              detail={RS_LEAD_LAG_TERMS.adjustedReturn20.detail}
              value={signedPercent(leader.adjustedReturn20d)}
              muted={finite(leader.adjustedReturn20d) === null}
            />
            <EvidenceMetric
              label={RS_LEAD_LAG_TERMS.adjustedReturn60.label}
              detail={RS_LEAD_LAG_TERMS.adjustedReturn60.detail}
              value={signedPercent(leader.adjustedReturn60d)}
              muted={finite(leader.adjustedReturn60d) === null}
            />
            <EvidenceMetric
              label="5일/20일 상대거래량"
              detail={RS_LEAD_LAG_TERMS.relativeVolume.detail}
              value={ratio(leader.volumeRatio5d20d)}
              muted={finite(leader.volumeRatio5d20d) === null}
            />
            <EvidenceMetric
              label={RS_LEAD_LAG_TERMS.relationshipCoverage.label}
              detail={RS_LEAD_LAG_TERMS.relationshipCoverage.detail}
              value={`${formatInteger(leader.confirmedFollowerCount)}종목${finite(leader.coveragePct) === null ? "" : ` · ${formatNumber(leader.coveragePct, 1)}%`}`}
            />
          </div>
        </div>
      ) : null}

      {follower ? (
        <div className="stock-detail-rs-role">
          <div className="stock-detail-rs-role-head">
            <div>
              <StatusBadge tone={statusTone(follower.status)}>후행 비교</StatusBadge>
              <strong>{follower.connectedLeaderName} 기준</strong>
              <PublicInfoHint label={rsLeadLagStatusLabel(follower.status)} detail={RS_LEAD_LAG_STATUS_HELP[follower.status]}>
                <span className="stock-detail-rs-status">{rsLeadLagStatusLabel(follower.status)}</span>
              </PublicInfoHint>
            </div>
            {finite(follower.followerScore) !== null ? (
              <PublicInfoHint label={RS_LEAD_LAG_TERMS.followerScore.label} detail={RS_LEAD_LAG_TERMS.followerScore.detail}>
                <span className="stock-detail-rs-score">KSTOCK {formatNumber(follower.followerScore, 1)}점</span>
              </PublicInfoHint>
            ) : null}
          </div>
          <div className="stock-detail-rs-grid is-follower">
            <EvidenceMetric
              label={RS_LEAD_LAG_TERMS.optimalLag.label}
              detail={RS_LEAD_LAG_TERMS.optimalLag.detail}
              value={finite(follower.optimalLag) === null ? "미관측" : `${formatNumber(follower.optimalLag, 0)}거래일`}
              muted={finite(follower.optimalLag) === null}
            />
            <EvidenceMetric
              label={RS_LEAD_LAG_TERMS.lagCorrelation.label}
              detail={RS_LEAD_LAG_TERMS.lagCorrelation.detail}
              value={correlation(follower.lagCorrelation)}
              muted={finite(follower.lagCorrelation) === null}
            />
            <EvidenceMetric
              label={RS_LEAD_LAG_TERMS.meanCar3d.label}
              detail={RS_LEAD_LAG_TERMS.meanCar3d.detail}
              value={signedPercent(follower.meanCar3d)}
              muted={finite(follower.meanCar3d) === null}
            />
            <EvidenceMetric
              label={RS_LEAD_LAG_TERMS.positiveCarRatio.label}
              detail={RS_LEAD_LAG_TERMS.positiveCarRatio.detail}
              value={followerPositiveCarRatio === null ? "미관측" : `${formatNumber(followerPositiveCarRatio * 100, 1)}%`}
              muted={followerPositiveCarRatio === null}
            />
            <EvidenceMetric
              label={RS_LEAD_LAG_TERMS.eventCount.label}
              detail={RS_LEAD_LAG_TERMS.eventCount.detail}
              value={`${formatInteger(follower.validEventCount)}회 · ${formatInteger(follower.sampleCount)}일`}
            />
            <EvidenceMetric
              label="후행 종목 상대거래량"
              detail={RS_LEAD_LAG_TERMS.relativeVolume.detail}
              value={ratio(follower.volumeRatio5d20d)}
              muted={finite(follower.volumeRatio5d20d) === null}
            />
            <EvidenceMetric
              label={RS_LEAD_LAG_TERMS.spreadZscore.label}
              detail={RS_LEAD_LAG_TERMS.spreadZscore.detail}
              value={zscore(follower.spreadZscore)}
              muted={finite(follower.spreadZscore) === null}
            />
            <EvidenceMetric
              label={RS_LEAD_LAG_TERMS.directionAsymmetry.label}
              detail={RS_LEAD_LAG_TERMS.directionAsymmetry.detail}
              value={correlation(follower.directionAsymmetry)}
              muted={finite(follower.directionAsymmetry) === null}
            />
          </div>
        </div>
      ) : null}

      <p className="stock-detail-rs-footnote">
        최근 일봉으로 관측한 업종 내 상대흐름입니다. 반복 관계는 상승 확률이나 매수·매도 신호가 아닙니다.
      </p>
    </section>
  );
}
