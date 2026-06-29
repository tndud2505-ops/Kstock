import { useMemo } from "react";
import { Link } from "react-router-dom";
import type { LongTermCandidate, LongTermSector, LongTermTaxonomy, LongTermTheme, LongTermThemeMap } from "../../types/longterm";
import { cyclePhaseLabel, displayIndustryLabel, displayThemeStatusLabel, displayThemeTypeLabel } from "./longtermLabels";
import { formatDateTime, formatInteger, formatPct } from "./longtermFormatters";
import { FreshnessHint, ScoreBar } from "./LongTermSharedUi";

const OFFICIAL_BRIDGE_TOPIC_META: Record<
  string,
  {
    scope: string;
    nextAction: string;
  }
> = {
  market_breadth_official: {
    scope: "확장 맥락",
    nextAction: "발행사 연결 근거가 더 나오기 전까지는 시장 전체 맥락으로만 유지합니다.",
  },
  issuer_notice_official: {
    scope: "초기 90% 범위",
    nextAction: "발행사 코드 연결을 먼저 붙인 뒤 공시 브리지 검토로 올립니다.",
  },
  issuer_filing_official: {
    scope: "초기 90% 범위",
    nextAction: "공시 제출 법인의 발행사 코드를 먼저 연결한 뒤 브리지 검토로 올립니다.",
  },
};

export function SectorTab({ sectors }: { sectors: LongTermSector[] }) {
  return (
    <section className="longterm-tab-panel">
      <div className="table-shell longterm-table-shell">
        <table className="longterm-table">
          <thead>
            <tr>
              <th>산업</th>
              <th>종목 수</th>
              <th>산업 전환 / 흐름 구간</th>
              <th>3M / 6M / 12M</th>
            </tr>
          </thead>
          <tbody>
            {sectors.map((sector) => (
              <tr key={sector.sector}>
                <td>{displayIndustryLabel(sector.sector)}</td>
                <td>{formatInteger(sector.member_count)}</td>
                <td>
                  <ScoreBar value={sector.sector_rotation_score} tone={sector.sector_rotation_score >= 70 ? "good" : "default"} />
                  <span>{cyclePhaseLabel[sector.cycle_phase || ""] || sector.cycle_phase || "--"}</span>
                </td>
                <td>{`${formatPct(sector.return_3m_pct)} / ${formatPct(sector.return_6m_pct)} / ${formatPct(sector.return_12m_pct)}`}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

export function TaxonomyTab({ candidates, taxonomy, themes }: { candidates: LongTermCandidate[]; taxonomy?: LongTermTaxonomy; themes?: LongTermTheme[] }) {
  const candidateExampleLimit = 12;
  const topicExampleLimit = 12;
  const grouped = useMemo(() => {
    const items: Array<{ key: string; industry: string; sub: string; chain: string; themeNames: string[]; stockLabels: string[] }> = [];
    candidates.slice(0, candidateExampleLimit).forEach((candidate) => {
      items.push({
        key: `${candidate.code}-${candidate.industry}-${candidate.sub_industry}-${candidate.value_chain}`,
        industry: candidate.industry,
        sub: candidate.sub_industry,
        chain: candidate.value_chain,
        themeNames: (candidate.linked_themes || []).slice(0, 3),
        stockLabels: [candidate.name, candidate.code].slice(0, 3),
      });
    });
    return items;
  }, [candidateExampleLimit, candidates]);
  const newsTopics = taxonomy?.news_topics || [];
  const officialBridgeTopics = useMemo(
    () => newsTopics.filter((topic) => Object.prototype.hasOwnProperty.call(OFFICIAL_BRIDGE_TOPIC_META, topic.news_topic_id)),
    [newsTopics],
  );
  const initialScopeBridgeTopics = officialBridgeTopics.filter((topic) => OFFICIAL_BRIDGE_TOPIC_META[topic.news_topic_id]?.scope === "초기 90% 범위");
  const broaderBridgeTopics = officialBridgeTopics.filter((topic) => OFFICIAL_BRIDGE_TOPIC_META[topic.news_topic_id]?.scope === "확장 맥락");

  return (
    <section className="longterm-tab-panel">
      <div className="longterm-policy-line">
        <FreshnessHint
          freshnessStatus={taxonomy?.freshness_status}
          requiresRefreshBeforeInterpretation={taxonomy?.requires_refresh_before_interpretation}
        />
        <span>{`산업 ${formatInteger(taxonomy?.industries.length || 0)}`}</span>
        <span>{`테마 ${formatInteger(themes?.length || 0)}`}</span>
        <span>{`뉴스 주제 ${formatInteger(newsTopics.length)}`}</span>
      </div>
      <div className="table-shell longterm-table-shell">
        <div className="longterm-policy-line">
          <strong>공식 주제 브리지 점검</strong>
          <span>{`등록된 공식 주제 ${formatInteger(officialBridgeTopics.length)}`}</span>
          <span>{`초기 90% 범위 ${formatInteger(initialScopeBridgeTopics.length)}`}</span>
          <span>{`확장 맥락 ${formatInteger(broaderBridgeTopics.length)}`}</span>
          <Link className="soft-button" to="/longterm?tab=taxonomy">
            매핑 점검 열기
          </Link>
          <Link className="soft-button" to="/longterm?diag=1&diag_section=universe-audit">
            수동 유니버스 점검
          </Link>
        </div>
        <table className="longterm-table">
          <thead>
            <tr>
              <th>공식 주제</th>
              <th>범위</th>
              <th>내부 연결 대상</th>
              <th>브리지 경로</th>
              <th>다음 확인</th>
            </tr>
          </thead>
          <tbody>
            {officialBridgeTopics.map((topic) => {
              const meta = OFFICIAL_BRIDGE_TOPIC_META[topic.news_topic_id];
              const internalTargets = [
                ...(topic.mapped_industries || []),
                ...(topic.mapped_sub_industries || []),
                ...(topic.mapped_value_chains || []),
              ]
                .slice(0, 4)
                .join(", ");
              return (
                <tr key={`official-bridge-${topic.news_topic_id}`}>
                  <td>
                    <strong>{topic.news_topic_name}</strong>
                    <span>{topic.news_topic_id}</span>
                  </td>
                  <td>{meta?.scope || "--"}</td>
                  <td>{internalTargets || "--"}</td>
                  <td>{(topic.bridge_path || []).join(" -> ") || "--"}</td>
                  <td>{meta?.nextAction || "--"}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <div className="table-shell longterm-table-shell">
        <div className="longterm-policy-line">
          <span>{`뉴스 주제 예시 ${formatInteger(Math.min(newsTopics.length, topicExampleLimit))} / ${formatInteger(newsTopics.length)}`}</span>
        </div>
        <table className="longterm-table">
          <thead>
            <tr>
              <th>뉴스 주제</th>
              <th>브리지 경로</th>
              <th>테마 연결</th>
              <th>내부 연결 대상</th>
              <th>예시 종목</th>
            </tr>
          </thead>
          <tbody>
            {newsTopics.slice(0, topicExampleLimit).map((topic) => (
              <tr key={topic.news_topic_id}>
                <td>
                  <strong>{topic.news_topic_name}</strong>
                  <span>{(topic.aliases_ko || []).slice(0, 2).join(", ") || topic.news_topic_id}</span>
                </td>
                <td>{(topic.bridge_path || []).join(" -> ") || "--"}</td>
                <td>{(topic.mapped_theme_names || topic.mapped_theme_ids || []).slice(0, 2).join(", ") || "--"}</td>
                <td>{[...(topic.mapped_industries || []), ...(topic.mapped_sub_industries || []), ...(topic.mapped_value_chains || [])].slice(0, 3).join(", ") || "--"}</td>
                <td>{(topic.sample_codes || []).slice(0, 3).join(", ") || "--"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="table-shell longterm-table-shell">
        <div className="longterm-policy-line">
          <span>{`분류 예시 ${formatInteger(Math.min(candidates.length, candidateExampleLimit))} / ${formatInteger(candidates.length)}`}</span>
        </div>
        <table className="longterm-table">
          <thead>
            <tr>
              <th>산업</th>
              <th>세부 산업</th>
              <th>밸류체인</th>
              <th>테마</th>
              <th>종목</th>
            </tr>
          </thead>
          <tbody>
            {grouped.map((item) => (
              <tr key={item.key}>
                <td>{item.industry}</td>
                <td>{item.sub}</td>
                <td>{item.chain}</td>
                <td>{item.themeNames.slice(0, 3).join(", ") || "--"}</td>
                <td>{item.stockLabels.slice(0, 3).join(", ") || "--"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

export function ThemeMapTab({ themeMap }: { themeMap?: LongTermThemeMap }) {
  const themeExampleLimit = 20;
  return (
    <section className="longterm-tab-panel">
      <div className="longterm-policy-line">
        <FreshnessHint
          freshnessStatus={themeMap?.freshness_status}
          requiresRefreshBeforeInterpretation={themeMap?.requires_refresh_before_interpretation}
        />
        <span>{`테마 ${formatInteger(themeMap?.themes.length || 0)}`}</span>
        <span>{`표시 ${formatInteger(Math.min(themeMap?.themes.length || 0, themeExampleLimit))}`}</span>
      </div>
      <div className="table-shell longterm-table-shell">
        <table className="longterm-table">
          <thead>
            <tr>
              <th>테마</th>
              <th>산업 연결</th>
              <th>세부 산업 연결</th>
              <th>밸류체인 연결</th>
              <th>후보 / 참조 코드</th>
            </tr>
          </thead>
          <tbody>
            {(themeMap?.themes || []).slice(0, themeExampleLimit).map((theme) => (
              <tr key={theme.theme_id}>
                <td>
                  <strong>{theme.theme_name}</strong>
                  <span>{formatDateTime(theme.last_updated_at)}</span>
                </td>
                <td>{formatInteger(theme.linked_industries.length)}</td>
                <td>{formatInteger(theme.linked_sub_industries.length)}</td>
                <td>{formatInteger(theme.linked_value_chains?.length || 0)}</td>
                <td>{`${formatInteger(theme.candidate_count || theme.candidate_codes?.length || 0)} / ${formatInteger(theme.reference_codes?.length || 0)}`}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

export function ThemesTab({
  themes,
  freshnessStatus,
  requiresRefreshBeforeInterpretation,
}: {
  themes: LongTermTheme[];
  freshnessStatus?: string;
  requiresRefreshBeforeInterpretation?: boolean;
}) {
  const themeExampleLimit = 20;
  return (
    <section className="longterm-tab-panel">
      <div className="longterm-policy-line">
        <FreshnessHint
          freshnessStatus={freshnessStatus}
          requiresRefreshBeforeInterpretation={requiresRefreshBeforeInterpretation}
        />
        <span>{`활성 테마 ${formatInteger(themes.length)}`}</span>
        <span>{`표시 ${formatInteger(Math.min(themes.length, themeExampleLimit))}`}</span>
      </div>
      <div className="table-shell longterm-table-shell">
        <table className="longterm-table">
          <thead>
            <tr>
              <th>테마</th>
              <th>상태</th>
              <th>유형</th>
              <th>연결 수</th>
            </tr>
          </thead>
          <tbody>
            {themes.slice(0, themeExampleLimit).map((theme) => (
              <tr key={theme.theme_id}>
                <td>
                  <strong>{theme.theme_name}</strong>
                  <span>{formatDateTime(theme.last_updated_at)}</span>
                </td>
                <td>{displayThemeStatusLabel(theme.status)}</td>
                <td>{displayThemeTypeLabel(theme.theme_type)}</td>
                <td>{`${formatInteger(theme.linked_industries.length)} / ${formatInteger(theme.linked_codes.length)}`}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
