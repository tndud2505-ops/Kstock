import type { PublicSignalRow, PublicSnapshotMeta } from "../types/publicSignals";
import { buildRsLeaderboardModel } from "../lib/rsLeaderboard";
import type { RsFollowerEntry, RsGroupLeaderEntry, RsLeaderboardEntry } from "../lib/rsLeaderboard";
import { formatInteger, formatNumber } from "../utils/formatters";
import { formatPublicIndustryLabel, formatPublicSignalReason } from "../utils/publicLabels";
import { EmptyState } from "./EmptyState";
import { Panel } from "./Panel";
import { StatusBadge } from "./StatusBadge";

function signalTone(state: string | null | undefined): "positive" | "warning" | "muted" | "info" {
  if (state === "BULLISH_CANDIDATE") return "positive";
  if (state === "BEARISH_WATCH" || state === "BREAKDOWN") return "warning";
  return "info";
}

function signalLabel(state: string | null | undefined) {
  if (state === "BULLISH_CANDIDATE") return "강세";
  if (state === "BEARISH_WATCH") return "약세 주의";
  if (state === "BREAKDOWN") return "이탈 주의";
  return "관망";
}

function renderReasons(reasons: string[]) {
  const normalized = reasons.map(formatPublicSignalReason).filter(Boolean);
  return normalized.slice(0, 2).join(" · ") || "상대강도 흐름을 먼저 확인할 구간";
}

function formatScannedAt(value: string | null | undefined) {
  if (!value) return "스캔 시각 없음";
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return value;
  return parsed.toLocaleString("ko-KR");
}

export function RsLeaderboardWorkspace({
  rows,
  snapshotMeta,
  isLoading,
  detailHrefBuilder,
}: {
  rows: PublicSignalRow[];
  snapshotMeta?: PublicSnapshotMeta | null;
  isLoading?: boolean;
  detailHrefBuilder: (row: Pick<PublicSignalRow, "code">) => string;
}) {
  if (isLoading) {
    return (
      <Panel title="RS 리더보드" subtitle="상대강도 상위 종목과 그룹 리더 흐름">
        <div className="rs-loading-shell" role="status" aria-live="polite">
          <strong>RS 리더보드를 준비하는 중입니다.</strong>
          <p>스냅샷과 그룹 흐름을 정리하고 있습니다.</p>
        </div>
      </Panel>
    );
  }

  if (!rows.length) {
    return (
      <Panel title="RS 리더보드" subtitle="상대강도 상위 종목과 그룹 리더 흐름">
        <EmptyState
          title="RS 리더보드에 표시할 스냅샷이 없습니다"
          description="현재 스캔 결과가 없어 상대강도 리더를 만들지 못했습니다."
        />
      </Panel>
    );
  }

  const model = buildRsLeaderboardModel(rows, {
    heroLimit: 10,
    groupLimit: 8,
    followerLimit: 8,
    laggardLimit: 8,
  });

  return (
    <Panel title="RS 리더보드" subtitle="상대강도 상위 종목과 그룹 리더 흐름" className="rs-page-panel">
      <section className="rs-board-shell">
        <div className="rs-hero-shell">
          <div className="rs-hero-copy">
            <span className="eyebrow">RS Leaderboard</span>
            <h1>오늘 강한 종목과 업종 리더를 한 화면에서 봅니다.</h1>
            <p>
              기존 스캐너의 <strong>RS 점수</strong>를 리더 중심 화면으로 다시 묶었습니다. 매수 추천이 아니라
              상대강도, 그룹 리더, 후발 강세, 약세 하위권을 같이 보는 관찰 화면입니다.
            </p>
          </div>
          <div className="rs-hero-meta">
            <StatusBadge tone={snapshotMeta?.snapshot_is_stale ? "warning" : "info"}>
              {snapshotMeta?.snapshot_is_stale ? "오래된 스냅샷" : "최신 스냅샷"}
            </StatusBadge>
            <strong>{formatScannedAt(model.summary.scannedAt || snapshotMeta?.scanned_at || null)}</strong>
            <span>{`분석 대상 ${formatInteger(model.summary.scoredRows)}종목 · 그룹 ${formatInteger(model.summary.groups)}개`}</span>
          </div>
        </div>

        <div className="hero-stats rs-hero-stats">
          <article>
            <span>평균 RS</span>
            <strong>{formatNumber(model.summary.averageRsScore, 1)}</strong>
          </article>
          <article>
            <span>오늘의 리더</span>
            <strong>{formatInteger(model.heroLeaders.length)}종목</strong>
          </article>
          <article>
            <span>후발 강세 후보</span>
            <strong>{formatInteger(model.followerCandidates.length)}종목</strong>
          </article>
          <article>
            <span>약세 하위권</span>
            <strong>{formatInteger(model.laggards.length)}종목</strong>
          </article>
        </div>

        <section className="rs-section-shell">
          <div className="rs-section-head">
            <div>
              <span>Hero</span>
              <h2>오늘의 RS 리더 Top</h2>
            </div>
            <p>상대강도 점수가 높은 순서대로 지금 가장 앞에 있는 종목을 먼저 봅니다.</p>
          </div>
          <div className="rs-hero-grid">
            {model.heroLeaders.slice(0, 6).map((item: RsLeaderboardEntry, index: number) => (
              <article key={item.code} className="rs-rank-card">
                <div className="rs-rank-card-head">
                  <span className="rs-rank-badge">{String(index + 1).padStart(2, "0")}</span>
                  <StatusBadge tone={signalTone(item.signalState)}>{signalLabel(item.signalState)}</StatusBadge>
                </div>
                <div className="rs-rank-card-body">
                  <div className="rs-stock-copy">
                    <strong>{item.name}</strong>
                    <span>{item.code}</span>
                  </div>
                  <div className="rs-stock-meta">
                    <span>{formatPublicIndustryLabel(item.groupKey)}</span>
                    <strong>{`RS ${formatNumber(item.rsScore, 1)}`}</strong>
                  </div>
                  <p>{renderReasons(item.reasons)}</p>
                </div>
                <a className="rs-detail-link" href={detailHrefBuilder({ code: item.code })}>
                  종목 상세
                </a>
              </article>
            ))}
          </div>
        </section>

        <section className="rs-section-shell">
          <div className="rs-section-head">
            <div>
              <span>Groups</span>
              <h2>업종별 리더</h2>
            </div>
            <p>같은 그룹 안에서 누가 제일 강한지, 바로 아래 누가 따라붙는지 같이 봅니다.</p>
          </div>
          <div className="rs-list-shell">
            {model.groupLeaders.map((item: RsGroupLeaderEntry) => (
              <article key={item.code} className="rs-list-row">
                <div className="rs-list-primary">
                  <strong>{item.name}</strong>
                  <span>{`${formatPublicIndustryLabel(item.groupKey)} · ${item.code}`}</span>
                </div>
                <div className="rs-list-metric">
                  <span>리더 RS</span>
                  <strong>{formatNumber(item.rsScore, 1)}</strong>
                </div>
                <div className="rs-list-support">
                  <strong>{item.followerName ? `2위 ${item.followerName}` : "단독 리더"}</strong>
                  <span>
                    {item.followerName
                      ? `RS ${formatNumber(item.followerRsScore, 1)} · 격차 ${formatNumber(item.rsGapToFollower, 1)}`
                      : `구성 ${formatInteger(item.memberCount)}종목`}
                  </span>
                </div>
                <a className="rs-detail-link is-inline" href={detailHrefBuilder({ code: item.code })}>
                  상세
                </a>
              </article>
            ))}
          </div>
        </section>

        <div className="rs-dual-grid">
          <section className="rs-section-shell">
            <div className="rs-section-head">
              <div>
                <span>Followers</span>
                <h2>후발 강세 후보</h2>
              </div>
              <p>리더는 아니지만 같은 그룹 안에서 따라붙는 흐름이 보이는 종목입니다.</p>
            </div>
            <div className="rs-list-shell">
              {model.followerCandidates.length ? (
                model.followerCandidates.map((item: RsFollowerEntry) => (
                  <article key={item.code} className="rs-list-row">
                    <div className="rs-list-primary">
                      <strong>{item.name}</strong>
                      <span>{`${formatPublicIndustryLabel(item.groupKey)} · ${item.code}`}</span>
                    </div>
                    <div className="rs-list-metric">
                      <span>RS</span>
                      <strong>{formatNumber(item.rsScore, 1)}</strong>
                    </div>
                    <div className="rs-list-support">
                      <strong>{`리더 ${item.leaderName}`}</strong>
                      <span>{`격차 ${formatNumber(item.rsGapToLeader, 1)} · 총점 ${formatNumber(item.totalScore, 1)}`}</span>
                    </div>
                    <a className="rs-detail-link is-inline" href={detailHrefBuilder({ code: item.code })}>
                      상세
                    </a>
                  </article>
                ))
              ) : (
                <div className="rs-empty-block">지금은 후발 강세 후보가 선명하지 않습니다.</div>
              )}
            </div>
          </section>

          <section className="rs-section-shell">
            <div className="rs-section-head">
              <div>
                <span>Laggards</span>
                <h2>RS 약세 하위권</h2>
              </div>
              <p>같은 그룹 리더 대비 많이 뒤처진 종목입니다. 알림 후보가 아니라 약세 확인 구간입니다.</p>
            </div>
            <div className="rs-list-shell">
              {model.laggards.length ? (
                model.laggards.map((item: RsFollowerEntry) => (
                  <article key={item.code} className="rs-list-row">
                    <div className="rs-list-primary">
                      <strong>{item.name}</strong>
                      <span>{`${formatPublicIndustryLabel(item.groupKey)} · ${item.code}`}</span>
                    </div>
                    <div className="rs-list-metric">
                      <span>RS</span>
                      <strong>{formatNumber(item.rsScore, 1)}</strong>
                    </div>
                    <div className="rs-list-support">
                      <strong>{`리더 ${item.leaderName}`}</strong>
                      <span>{`격차 ${formatNumber(item.rsGapToLeader, 1)} · 총점 ${formatNumber(item.totalScore, 1)}`}</span>
                    </div>
                    <a className="rs-detail-link is-inline" href={detailHrefBuilder({ code: item.code })}>
                      상세
                    </a>
                  </article>
                ))
              ) : (
                <div className="rs-empty-block">지금은 약세 하위권으로 크게 벌어진 종목이 많지 않습니다.</div>
              )}
            </div>
          </section>
        </div>
      </section>
    </Panel>
  );
}
