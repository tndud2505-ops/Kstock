import { useEffect, useMemo, useState } from "react";
import {
  buildRsLeadLagIndustryView,
  computeRsLeaderScore,
  rsLeadLagStatusLabel,
  validateRsLeadLagCompatibility,
  type RsLeadLagFollowerView,
  type RsLeadLagLeaderView,
} from "../lib/rsLeadLag";
import type {
  RsLeadLagIndustryDetail,
  RsLeadLagIndustrySummary,
  RsLeadLagManifest,
} from "../types/rsLeadLag";
import {
  DEFAULT_RS_LEAD_LAG_SETTINGS,
  normalizeRsLeadLagSettings,
  readRsLeadLagSettings,
  rebalanceRsLeadLagWeightGroup,
  rsLeadLagSettingsFromWireDefaults,
  writeRsLeadLagSettings,
  type RsLeadLagSettings,
} from "../utils/rsLeadLagSettings";
import { formatNumber } from "../utils/formatters";
import { EmptyState } from "./EmptyState";
import { Panel } from "./Panel";

type WeightGroupKey = Exclude<keyof RsLeadLagSettings, "panelOpen" | "leaderBonusCap" | "followerBonusCap">;

const WEIGHT_GROUPS: Array<{
  key: WeightGroupKey;
  label: string;
  items: Array<{ key: string; label: string }>;
}> = [
  {
    key: "currentStrengthWeights",
    label: "현재 RS",
    items: [
      { key: "return20Rank", label: "20일 수익률" },
      { key: "return60Rank", label: "60일 수익률" },
      { key: "volumeConfirmation", label: "상대거래량" },
    ],
  },
  {
    key: "historicalLeadWeights",
    label: "과거 선행력",
    items: [
      { key: "relationshipCoverage", label: "관계 종목 비율" },
      { key: "lagCorrelation", label: "시차상관" },
      { key: "directionAsymmetry", label: "방향 비대칭" },
      { key: "meanCar3d", label: "평균 3일 CAR" },
      { key: "stability", label: "관계 안정성" },
    ],
  },
  {
    key: "leaderMixWeights",
    label: "선행주 종합",
    items: [
      { key: "currentStrength", label: "현재 RS" },
      { key: "historicalLead", label: "과거 선행력" },
    ],
  },
  {
    key: "historicalRelationWeights",
    label: "과거 후행 관계",
    items: [
      { key: "lagCorrelation", label: "시차상관" },
      { key: "directionAsymmetry", label: "방향 비대칭" },
      { key: "meanCar3d", label: "평균 3일 CAR" },
      { key: "positiveCarRatio", label: "CAR 양수 비율" },
      { key: "stability", label: "관계 안정성" },
    ],
  },
  {
    key: "currentResponseWeights",
    label: "현재 후행 반응",
    items: [
      { key: "positiveSpreadOpportunity", label: "스프레드 기회" },
      { key: "volumeConfirmation", label: "상대거래량" },
      { key: "shortResponseTurn", label: "단기 반응 전환" },
    ],
  },
  {
    key: "followerMixWeights",
    label: "후행주 기회",
    items: [
      { key: "historicalRelation", label: "과거 후행 관계" },
      { key: "currentResponse", label: "현재 후행 반응" },
    ],
  },
];

function searchKey(value: string) {
  return value.trim().toLocaleLowerCase("ko").replace(/\s+/g, "");
}

function scoreLabel(value: number | null | undefined) {
  return typeof value === "number" && Number.isFinite(value) ? formatNumber(value, 1) : "표본 부족";
}

function metricLabel(value: number | null | undefined, digits = 2) {
  return typeof value === "number" && Number.isFinite(value) ? formatNumber(value, digits) : "—";
}

function percentLabel(value: number | null | undefined) {
  if (typeof value !== "number" || !Number.isFinite(value)) return "—";
  const normalized = Math.abs(value) <= 1 ? value * 100 : value;
  return `${formatNumber(normalized, 0)}%`;
}

function summaryLeaders(industry: RsLeadLagIndustrySummary, settings: RsLeadLagSettings): RsLeadLagLeaderView[] {
  return industry.leaders
    .filter((leader) => leader.is_valid)
    .map((leader) => ({ ...leader, displayScores: computeRsLeaderScore(leader, settings) }))
    .sort((left, right) => (
      (right.displayScores.leaderScore ?? -1) - (left.displayScores.leaderScore ?? -1)
      || left.code.localeCompare(right.code)
    ))
    .slice(0, 3);
}

function LeaderValueStack({ leaders, field }: {
  leaders: RsLeadLagLeaderView[];
  field: "leaderScore" | "currentStrengthScore" | "historicalLeadScore";
}) {
  if (!leaders.length) return <span className="rs-lead-lag-muted">표본 부족</span>;
  return (
    <span className="rs-lead-lag-value-stack">
      {leaders.map((leader) => <span key={leader.code}>{scoreLabel(leader.displayScores[field])}</span>)}
    </span>
  );
}

function LeaderChoices({
  leaders,
  selectedLeaderCode,
  showScore = false,
  onSelect,
}: {
  leaders: RsLeadLagLeaderView[];
  selectedLeaderCode: string | null;
  showScore?: boolean;
  onSelect: (leaderCode: string) => void;
}) {
  if (!leaders.length) return <span className="rs-lead-lag-muted">표본 부족</span>;
  return (
    <span className="rs-lead-lag-leader-choices">
      {leaders.map((leader) => {
        const selected = leader.code === selectedLeaderCode;
        return (
          <button
            key={leader.code}
            type="button"
            className={`rs-lead-lag-leader-choice${selected ? " is-selected" : ""}`}
            aria-pressed={selected}
            aria-controls="rs-lead-lag-selected-followers"
            onClick={() => onSelect(leader.code)}
          >
            <span>{leader.name}</span>
            {showScore ? <small>{scoreLabel(leader.displayScores.leaderScore)}</small> : null}
          </button>
        );
      })}
    </span>
  );
}

function FollowerRawDetail({ follower }: { follower: RsLeadLagFollowerView }) {
  const pair = follower.primaryPair;
  if (!pair) return null;
  return (
    <details className="rs-lead-lag-raw">
      <summary>원자료</summary>
      <dl>
        <div><dt>시차상관</dt><dd>{metricLabel(pair.lag_correlation)}</dd></div>
        <div><dt>역방향 상관</dt><dd>{metricLabel(pair.reverse_lag_correlation)}</dd></div>
        <div><dt>동시 상관</dt><dd>{metricLabel(pair.same_day_correlation)}</dd></div>
        <div><dt>방향 비대칭</dt><dd>{metricLabel(pair.direction_asymmetry)}</dd></div>
        <div><dt>평균 3일 CAR</dt><dd>{`${metricLabel(pair.mean_car_3d)}%`}</dd></div>
        <div><dt>CAR 양수 비율</dt><dd>{percentLabel(pair.positive_car_ratio)}</dd></div>
        <div><dt>유효 이벤트</dt><dd>{pair.valid_event_count}</dd></div>
        <div><dt>스프레드 Z</dt><dd>{metricLabel(pair.spread_zscore)}</dd></div>
      </dl>
    </details>
  );
}

function AlternativeRelations({ follower }: { follower: RsLeadLagFollowerView }) {
  if (!follower.alternativePairs.length) return null;
  return (
    <details className="rs-lead-lag-alternatives">
      <summary>{`다른 선행주 관계 ${follower.alternativePairs.length}개`}</summary>
      <ul>
        {follower.alternativePairs.map((pair) => (
          <li key={`${pair.leader_code}-${pair.follower_code}`}>
            <strong>{pair.leader_name}</strong>
            <span>{`점수 ${scoreLabel(pair.displayScores.followerScore)}`}</span>
            <span>{rsLeadLagStatusLabel(pair.status)}</span>
          </li>
        ))}
      </ul>
    </details>
  );
}

function FollowerIdentity({ follower, selectedLeaderName, detailHrefBuilder }: {
  follower: RsLeadLagFollowerView;
  selectedLeaderName: string;
  detailHrefBuilder?: (code: string) => string;
}) {
  const label = `${follower.primaryPair?.leader_name ?? selectedLeaderName} → ${follower.name}`;
  return detailHrefBuilder
    ? <a href={detailHrefBuilder(follower.code)}>{label}</a>
    : <strong>{label}</strong>;
}

const FOLLOWER_STATUS_ORDER = {
  reaction_start: 0,
  waiting: 1,
  caught_up: 2,
  relationship_departed: 3,
  relationship_unconfirmed: 4,
  insufficient_sample: 5,
} as const;

function SelectedLeaderFollowers({
  detail,
  industryLabel,
  selectedLeader,
  statusMessage,
  settings,
  detailHrefBuilder,
}: {
  detail: RsLeadLagIndustryDetail | null;
  industryLabel: string;
  selectedLeader: RsLeadLagLeaderView;
  statusMessage: string;
  settings: RsLeadLagSettings;
  detailHrefBuilder?: (code: string) => string;
}) {
  const view = useMemo(() => {
    if (!detail) return null;
    const next = buildRsLeadLagIndustryView(detail, settings, selectedLeader.code);
    return {
      ...next,
      followers: [...next.followers].sort((left, right) => (
        FOLLOWER_STATUS_ORDER[left.status] - FOLLOWER_STATUS_ORDER[right.status]
        || (right.followerScore ?? -1) - (left.followerScore ?? -1)
        || left.name.localeCompare(right.name, "ko")
        || left.code.localeCompare(right.code)
      )),
    };
  }, [detail, selectedLeader.code, settings]);
  const confirmedCount = view?.followers.filter((follower) => follower.primaryPair?.relation_confirmed).length ?? 0;
  return (
    <section id="rs-lead-lag-selected-followers" className="rs-lead-lag-selected-followers" aria-labelledby="rs-lead-lag-selected-title">
      <header className="rs-lead-lag-selected-header">
        <div>
          <small>{industryLabel}</small>
          <h2 id="rs-lead-lag-selected-title" aria-live="polite">{`${selectedLeader.name} → 후행주`}</h2>
        </div>
        {view ? <span>{`관계 확인 ${confirmedCount}/${view.followers.length}종목`}</span> : null}
      </header>

      {!view ? <p className="rs-lead-lag-detail-status" role="status">{statusMessage}</p> : null}
      {view && !view.followers.length ? <p className="rs-lead-lag-detail-status">표시할 비선행 종목이 없습니다.</p> : null}
      {view?.followers.length ? (
        <>
          <div className="rs-lead-lag-follower-shell">
            <table className="rs-lead-lag-follower-table">
              <thead>
                <tr>
                  <th>선행주→후행주</th>
                  <th>후행주 기회</th>
                  <th>최적 시차</th>
                  <th>과거 관계</th>
                  <th>현재 상태</th>
                  <th>상세</th>
                </tr>
              </thead>
              <tbody>
                {view.followers.map((follower) => (
                  <tr key={follower.code}>
                    <td><FollowerIdentity follower={follower} selectedLeaderName={selectedLeader.name} detailHrefBuilder={detailHrefBuilder} /></td>
                    <td>{scoreLabel(follower.followerScore)}</td>
                    <td>{follower.primaryPair?.optimal_lag ? `${follower.primaryPair.optimal_lag}일` : "—"}</td>
                    <td>{scoreLabel(follower.primaryPair?.displayScores.historicalRelationScore)}</td>
                    <td><span className={`rs-lead-lag-state is-${follower.status}`}>{rsLeadLagStatusLabel(follower.status)}</span></td>
                    <td>
                      <AlternativeRelations follower={follower} />
                      <FollowerRawDetail follower={follower} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="rs-lead-lag-mobile-followers">
            {view.followers.map((follower) => (
              <article key={follower.code} className="rs-lead-lag-mobile-follower">
                <div>
                  <FollowerIdentity follower={follower} selectedLeaderName={selectedLeader.name} detailHrefBuilder={detailHrefBuilder} />
                  <span className={`rs-lead-lag-state is-${follower.status}`}>{rsLeadLagStatusLabel(follower.status)}</span>
                </div>
                <dl>
                  <div><dt>기회</dt><dd>{scoreLabel(follower.followerScore)}</dd></div>
                  <div><dt>시차</dt><dd>{follower.primaryPair?.optimal_lag ? `${follower.primaryPair.optimal_lag}일` : "—"}</dd></div>
                  <div><dt>과거 관계</dt><dd>{scoreLabel(follower.primaryPair?.displayScores.historicalRelationScore)}</dd></div>
                </dl>
                <AlternativeRelations follower={follower} />
                <FollowerRawDetail follower={follower} />
              </article>
            ))}
          </div>
        </>
      ) : null}
    </section>
  );
}

function WeightSettings({
  settings,
  defaults,
  onChange,
}: {
  settings: RsLeadLagSettings;
  defaults: RsLeadLagSettings;
  onChange: (settings: RsLeadLagSettings) => void;
}) {
  function changeWeight(groupKey: WeightGroupKey, itemKey: string, rawValue: number) {
    const group = settings[groupKey] as Record<string, number>;
    onChange(normalizeRsLeadLagSettings({
      ...settings,
      [groupKey]: rebalanceRsLeadLagWeightGroup(group, itemKey, rawValue),
    }));
  }

  return (
    <details
      className="rs-lead-lag-settings"
      open={settings.panelOpen}
      onToggle={(event) => onChange({ ...settings, panelOpen: event.currentTarget.open })}
    >
      <summary>점수 비중</summary>
      <div className="rs-lead-lag-settings-body">
        {WEIGHT_GROUPS.map((group) => (
          <fieldset key={group.key}>
            <legend>{group.label}</legend>
            {group.items.map((item) => (
              <label key={item.key}>
                <span>{item.label}</span>
                <input
                  type="number"
                  min="0"
                  max="100"
                  step="1"
                  value={(settings[group.key] as Record<string, number>)[item.key]}
                  onChange={(event) => changeWeight(group.key, item.key, Number(event.target.value))}
                />
                <span>%</span>
              </label>
            ))}
          </fieldset>
        ))}
        <fieldset>
          <legend>추천 가산 한도</legend>
          <label>
            <span>선행주</span>
            <input type="number" min="0" max="5" step="0.5" value={settings.leaderBonusCap} onChange={(event) => onChange(normalizeRsLeadLagSettings({ ...settings, leaderBonusCap: Number(event.target.value) }))} />
            <span>점</span>
          </label>
          <label>
            <span>후행주</span>
            <input type="number" min="0" max="5" step="0.5" value={settings.followerBonusCap} onChange={(event) => onChange(normalizeRsLeadLagSettings({ ...settings, followerBonusCap: Number(event.target.value) }))} />
            <span>점</span>
          </label>
        </fieldset>
        <button type="button" className="rs-lead-lag-reset" onClick={() => onChange(defaults)}>기본값 복원</button>
      </div>
    </details>
  );
}

export function RsLeadLagWorkspace({
  manifest,
  industryDetails = {},
  isLoading = false,
  loadingIndustryKey = null,
  expectedIdentity,
  detailHrefBuilder,
  onRequestIndustryDetail,
  onSettingsChange,
}: {
  manifest: RsLeadLagManifest | null | undefined;
  industryDetails?: Record<string, RsLeadLagIndustryDetail | null | undefined>;
  isLoading?: boolean;
  loadingIndustryKey?: string | null;
  expectedIdentity?: { asOfDate?: string; universeFingerprint?: string; formulaFingerprint?: string };
  detailHrefBuilder?: (code: string) => string;
  onRequestIndustryDetail?: (industryKey: string) => void;
  onSettingsChange?: (settings: RsLeadLagSettings) => void;
}) {
  const wireDefaults = useMemo(
    () => manifest ? rsLeadLagSettingsFromWireDefaults(manifest.default_weights) : DEFAULT_RS_LEAD_LAG_SETTINGS,
    [manifest],
  );
  const [settings, setSettings] = useState<RsLeadLagSettings>(() => readRsLeadLagSettings(wireDefaults));
  const [search, setSearch] = useState("");
  const [selectedIndustryKey, setSelectedIndustryKey] = useState<string | null>(null);
  const [selectedLeaderCode, setSelectedLeaderCode] = useState<string | null>(null);
  const compatibility = validateRsLeadLagCompatibility(manifest, [], expectedIdentity);

  useEffect(() => {
    setSettings(readRsLeadLagSettings(wireDefaults));
  }, [manifest?.formula_fingerprint, wireDefaults]);

  function commitSettings(next: RsLeadLagSettings) {
    const saved = writeRsLeadLagSettings(next);
    setSettings(saved);
    onSettingsChange?.(saved);
  }

  function selectLeader(industryKey: string, leaderCode: string) {
    setSelectedIndustryKey(industryKey);
    setSelectedLeaderCode(leaderCode);
    if (!industryDetails[industryKey] && loadingIndustryKey !== industryKey) {
      onRequestIndustryDetail?.(industryKey);
    }
  }

  function compatibleIndustryDetail(industryKey: string) {
    const detail = industryDetails[industryKey];
    return detail && validateRsLeadLagCompatibility(manifest, [detail]).compatible ? detail : null;
  }

  const normalizedSearch = searchKey(search);
  const industries = useMemo(() => {
    if (!manifest) return [];
    return manifest.industries
      .map((industry) => ({ industry, leaders: summaryLeaders(industry, settings) }))
      .filter(({ industry, leaders }) => {
        if (!normalizedSearch) return true;
        return searchKey(industry.industry_label).includes(normalizedSearch)
          || searchKey(industry.industry_key).includes(normalizedSearch)
          || leaders.some((leader) => searchKey(`${leader.name}${leader.code}`).includes(normalizedSearch));
      })
      .sort((left, right) => (
        (right.leaders[0]?.displayScores.leaderScore ?? -1) - (left.leaders[0]?.displayScores.leaderScore ?? -1)
        || left.industry.industry_label.localeCompare(right.industry.industry_label, "ko")
      ));
  }, [manifest, normalizedSearch, settings]);

  useEffect(() => {
    const selectedIndustry = industries.find(({ industry }) => industry.industry_key === selectedIndustryKey);
    if (selectedIndustry?.leaders.some((leader) => leader.code === selectedLeaderCode)) return;
    const nextIndustry = industries.find(({ leaders }) => leaders.length > 0);
    setSelectedIndustryKey(nextIndustry?.industry.industry_key ?? null);
    setSelectedLeaderCode(nextIndustry?.leaders[0]?.code ?? null);
    const nextIndustryKey = nextIndustry?.industry.industry_key;
    if (nextIndustryKey && !industryDetails[nextIndustryKey] && loadingIndustryKey !== nextIndustryKey) {
      onRequestIndustryDetail?.(nextIndustryKey);
    }
  }, [industries, industryDetails, loadingIndustryKey, onRequestIndustryDetail, selectedIndustryKey, selectedLeaderCode]);

  const selectedIndustry = industries.find(({ industry }) => industry.industry_key === selectedIndustryKey) ?? null;
  const selectedLeader = selectedIndustry?.leaders.find((leader) => leader.code === selectedLeaderCode) ?? null;
  const selectedRawDetail = selectedIndustryKey ? industryDetails[selectedIndustryKey] : null;
  const selectedDetail = selectedIndustryKey ? compatibleIndustryDetail(selectedIndustryKey) : null;
  const selectedStatusMessage = selectedRawDetail
    ? "상세 분석 지문이 맞지 않습니다."
    : selectedIndustryKey && loadingIndustryKey === selectedIndustryKey
      ? "상세 데이터를 불러오는 중입니다."
      : "상세 데이터가 없습니다.";

  if (isLoading) {
    return <Panel title="" hideHeader className="rs-page-panel"><p className="rs-lead-lag-status" role="status">분석 데이터를 불러오는 중입니다.</p></Panel>;
  }
  if (!manifest) {
    return <Panel title="" hideHeader className="rs-page-panel"><EmptyState title="선행주·후행주 분석 데이터가 없습니다" description="기존 추천 순위는 그대로 유지됩니다." /></Panel>;
  }
  if (!compatibility.compatible) {
    return <Panel title="" hideHeader className="rs-page-panel"><EmptyState title="선행주·후행주 분석을 표시할 수 없습니다" description="기준일 또는 분석 지문이 맞지 않아 역할 가산을 적용하지 않습니다." /></Panel>;
  }

  return (
    <Panel title="" hideHeader className="rs-page-panel rs-lead-lag-workspace">
      <div className="rs-lead-lag-toolbar">
        <label>
          <span>검색</span>
          <input type="search" value={search} placeholder="업종 또는 선행주" onChange={(event) => setSearch(event.target.value)} />
        </label>
        <span>{`기준일 ${manifest.as_of_date}`}</span>
        <span>{`업종 ${industries.length}개`}</span>
        <span>{`분류 ${manifest.analysis_universe_count}/${manifest.universe_count}종목`}</span>
        <WeightSettings settings={settings} defaults={wireDefaults} onChange={commitSettings} />
      </div>

      {!industries.length ? <p className="rs-lead-lag-status">검색 결과가 없습니다.</p> : null}

      <div className="rs-lead-lag-table-shell">
        <table className="rs-lead-lag-table">
          <thead>
            <tr>
              <th>업종</th>
              <th>선행주 최대 3개</th>
              <th>선행주 종합</th>
              <th>현재 RS</th>
              <th>과거 선행력</th>
              <th>확인 후행주</th>
            </tr>
          </thead>
          <tbody>
            {industries.map(({ industry, leaders }) => {
              const selected = selectedIndustryKey === industry.industry_key;
              return (
                <tr key={industry.industry_key} className={selected ? "is-selected" : undefined}>
                  <td><strong>{industry.industry_label}</strong><small>{`${industry.member_count}종목`}</small></td>
                  <td>
                    <LeaderChoices
                      leaders={leaders}
                      selectedLeaderCode={selected ? selectedLeaderCode : null}
                      onSelect={(leaderCode) => selectLeader(industry.industry_key, leaderCode)}
                    />
                  </td>
                  <td><LeaderValueStack leaders={leaders} field="leaderScore" /></td>
                  <td><LeaderValueStack leaders={leaders} field="currentStrengthScore" /></td>
                  <td><LeaderValueStack leaders={leaders} field="historicalLeadScore" /></td>
                  <td>{industry.confirmed_follower_count}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      <div className="rs-lead-lag-mobile-industries">
        {industries.map(({ industry, leaders }) => {
          const selected = selectedIndustryKey === industry.industry_key;
          return (
            <section key={industry.industry_key} className={`rs-lead-lag-mobile-industry${selected ? " is-selected" : ""}`}>
              <div className="rs-lead-lag-mobile-summary">
                <div><strong>{industry.industry_label}</strong><small>{`${industry.member_count}종목 · 확인 후행주 ${industry.confirmed_follower_count}`}</small></div>
                <LeaderChoices
                  leaders={leaders}
                  selectedLeaderCode={selected ? selectedLeaderCode : null}
                  showScore
                  onSelect={(leaderCode) => selectLeader(industry.industry_key, leaderCode)}
                />
              </div>
            </section>
          );
        })}
      </div>

      {selectedIndustry && selectedLeader ? (
        <SelectedLeaderFollowers
          detail={selectedDetail}
          industryLabel={selectedIndustry.industry.industry_label}
          selectedLeader={selectedLeader}
          statusMessage={selectedStatusMessage}
          settings={settings}
          detailHrefBuilder={detailHrefBuilder}
        />
      ) : industries.length ? <p className="rs-lead-lag-detail-status">선행주 표본이 없습니다.</p> : null}
    </Panel>
  );
}
