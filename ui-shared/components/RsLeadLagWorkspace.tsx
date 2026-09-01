import { useEffect, useMemo, useState } from "react";
import {
  buildRsLeadLagIndustryView,
  computeRsLeaderScore,
  computeStrongestRoleBonus,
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
  RS_LEAD_LAG_SETTINGS_EVENT,
  normalizeRsLeadLagSettings,
  readRsLeadLagSettings,
  rebalanceRsLeadLagWeightGroup,
  rsLeadLagSettingsFromWireDefaults,
  writeRsLeadLagSettings,
  type RsLeadLagSettings,
} from "../utils/rsLeadLagSettings";
import { formatNumber } from "../utils/formatters";
import {
  RS_LEAD_LAG_STATUS_HELP,
  RS_LEAD_LAG_STATUS_LABELS,
  RS_LEAD_LAG_TERMS,
  type RsLeadLagTermKey,
} from "../utils/rsLeadLagTerms";
import { EmptyState } from "./EmptyState";
import { Panel } from "./Panel";
import { PublicInfoHint } from "./PublicInfoHint";
import { ResizableTable } from "./ResizableTable";

type WeightGroupKey = Exclude<keyof RsLeadLagSettings, "panelOpen" | "leaderBonusCap" | "followerBonusCap">;

const WEIGHT_GROUPS: Array<{
  key: WeightGroupKey;
  term: RsLeadLagTermKey;
  items: Array<{ key: string; term: RsLeadLagTermKey }>;
}> = [
  {
    key: "currentStrengthWeights",
    term: "currentStrength",
    items: [
      { key: "return20Rank", term: "return20Rank" },
      { key: "return60Rank", term: "return60Rank" },
      { key: "volumeConfirmation", term: "relativeVolume" },
    ],
  },
  {
    key: "historicalLeadWeights",
    term: "historicalLead",
    items: [
      { key: "relationshipCoverage", term: "relationshipCoverage" },
      { key: "lagCorrelation", term: "lagCorrelation" },
      { key: "directionAsymmetry", term: "directionAsymmetry" },
      { key: "meanCar3d", term: "meanCar3d" },
      { key: "stability", term: "stability" },
    ],
  },
  {
    key: "leaderMixWeights",
    term: "leaderScore",
    items: [
      { key: "currentStrength", term: "currentStrength" },
      { key: "historicalLead", term: "historicalLead" },
    ],
  },
  {
    key: "historicalRelationWeights",
    term: "historicalRelation",
    items: [
      { key: "lagCorrelation", term: "lagCorrelation" },
      { key: "directionAsymmetry", term: "directionAsymmetry" },
      { key: "meanCar3d", term: "meanCar3d" },
      { key: "positiveCarRatio", term: "positiveCarRatio" },
      { key: "stability", term: "stability" },
    ],
  },
  {
    key: "currentResponseWeights",
    term: "currentResponse",
    items: [
      { key: "positiveSpreadOpportunity", term: "spreadZscore" },
      { key: "volumeConfirmation", term: "relativeVolume" },
      { key: "shortResponseTurn", term: "shortResponseTurn" },
    ],
  },
  {
    key: "followerMixWeights",
    term: "followerScore",
    items: [
      { key: "historicalRelation", term: "historicalRelation" },
      { key: "currentResponse", term: "currentResponse" },
    ],
  },
];

function RsTermHint({ term, children, focusable = true }: { term: RsLeadLagTermKey; children?: string; focusable?: boolean }) {
  const content = RS_LEAD_LAG_TERMS[term] ?? {
    label: "지표",
    detail: "이 지표의 설명을 불러오지 못했습니다.",
  };
  return (
    <PublicInfoHint label={content.label} detail={content.detail} focusable={focusable}>
      <span>{children ?? content.label}</span>
    </PublicInfoHint>
  );
}

function RepeatedTermLabel({ term }: { term: RsLeadLagTermKey }) {
  const content = RS_LEAD_LAG_TERMS[term] ?? {
    label: "지표",
    detail: "이 지표의 설명을 불러오지 못했습니다.",
  };
  return <span className="rs-lead-lag-inline-help" title={content.detail}>{content.label}</span>;
}

function StatusHint({ status }: { status: RsLeadLagFollowerView["status"] }) {
  const label = rsLeadLagStatusLabel(status);
  return (
    <span
      className={`rs-lead-lag-state is-${status}`}
      title={RS_LEAD_LAG_STATUS_HELP[status]}
      aria-label={`${label}: ${RS_LEAD_LAG_STATUS_HELP[status]}`}
    >
      {label}
    </span>
  );
}

const STATUS_GLOSSARY_ORDER: RsLeadLagFollowerView["status"][] = [
  "insufficient_sample",
  "relationship_unconfirmed",
  "relationship_departed",
  "waiting",
  "reaction_start",
  "caught_up",
];

function LeadLagGlossary() {
  return (
    <details className="rs-lead-lag-glossary">
      <summary>용어 도움말</summary>
      <div className="rs-lead-lag-glossary-body">
        <dl>
          {(Object.entries(RS_LEAD_LAG_TERMS) as Array<[RsLeadLagTermKey, { label: string; detail: string }]>).map(([key, content]) => (
            <div key={key}>
              <dt>{content.label}</dt>
              <dd>{content.detail}</dd>
            </div>
          ))}
        </dl>
        <h3>관계 상태</h3>
        <dl>
          {STATUS_GLOSSARY_ORDER.map((status) => (
            <div key={status}>
              <dt>{RS_LEAD_LAG_STATUS_LABELS[status]}</dt>
              <dd>{RS_LEAD_LAG_STATUS_HELP[status]}</dd>
            </div>
          ))}
        </dl>
      </div>
    </details>
  );
}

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

function bonusLabel(value: number) {
  return value > 0 ? `+${formatNumber(value, 1)}점` : "0.0점";
}

function leaderNamesLabel(leaders: RsLeadLagLeaderView[]) {
  if (!leaders.length) return "—";
  return leaders.map((leader) => leader.name).join(" · ");
}

function leaderBonus(leader: RsLeadLagLeaderView, settings: RsLeadLagSettings) {
  return computeStrongestRoleBonus({
    leaderScore: leader.displayScores.leaderScore,
    settings,
  }).bonus;
}

function followerBonus(follower: RsLeadLagFollowerView, settings: RsLeadLagSettings) {
  return computeStrongestRoleBonus({
    followerScore: follower.followerScore,
    followerStatus: follower.status,
    relationConfirmed: follower.primaryPair?.relation_confirmed,
    settings,
  }).bonus;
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

function LeaderSelector({
  industryLabel,
  leaders,
  selectedLeaderCode,
  settings,
  onSelect,
}: {
  industryLabel: string;
  leaders: RsLeadLagLeaderView[];
  selectedLeaderCode: string | null;
  settings: RsLeadLagSettings;
  onSelect: (leaderCode: string) => void;
}) {
  return (
    <section
      id="rs-lead-lag-leader-selector"
      className="rs-lead-lag-leader-selector"
      aria-labelledby="rs-lead-lag-leader-selector-title"
    >
      <header className="rs-lead-lag-section-header">
        <div>
          <small>{`${industryLabel} · 선후행주 분석`}</small>
          <h2 id="rs-lead-lag-leader-selector-title">선행 종목 선택</h2>
        </div>
        <span>{`${leaders.length}종목`}</span>
      </header>

      {!leaders.length ? <p className="rs-lead-lag-detail-status">선행 관계가 확인된 종목이 없습니다.</p> : null}
      {leaders.length ? (
        <>
          <div className="rs-lead-lag-leader-table-shell" role="region" aria-label="선행 종목 선택 표">
            <ResizableTable className="rs-lead-lag-leader-table">
              <thead>
                <tr>
                  <th><RsTermHint term="leader" /></th>
                  <th><RsTermHint term="leaderScore" /></th>
                  <th><RsTermHint term="currentStrength" /></th>
                  <th><RsTermHint term="historicalLead" /></th>
                  <th><RsTermHint term="confirmedFollowerCount" /></th>
                  <th><RsTermHint term="roleBonus" /></th>
                </tr>
              </thead>
              <tbody>
                {leaders.map((leader) => {
                  const selected = leader.code === selectedLeaderCode;
                  return (
                    <tr key={leader.code} className={selected ? "is-selected" : undefined}>
                      <td>
                        <button
                          type="button"
                          className="rs-lead-lag-leader-choice"
                          aria-pressed={selected}
                          aria-controls="rs-lead-lag-selected-followers"
                          onClick={() => onSelect(leader.code)}
                        >
                          <strong>{leader.name}</strong>
                          <small>{leader.code}</small>
                        </button>
                      </td>
                      <td>{scoreLabel(leader.displayScores.leaderScore)}</td>
                      <td>{scoreLabel(leader.displayScores.currentStrengthScore)}</td>
                      <td>{scoreLabel(leader.displayScores.historicalLeadScore)}</td>
                      <td>{leader.confirmed_follower_count}</td>
                      <td>{bonusLabel(leaderBonus(leader, settings))}</td>
                    </tr>
                  );
                })}
              </tbody>
            </ResizableTable>
          </div>

          <div className="rs-lead-lag-mobile-leaders">
            {leaders.map((leader) => {
              const selected = leader.code === selectedLeaderCode;
              return (
                <button
                  key={leader.code}
                  type="button"
                  className={`rs-lead-lag-mobile-leader${selected ? " is-selected" : ""}`}
                  aria-pressed={selected}
                  aria-controls="rs-lead-lag-selected-followers"
                  onClick={() => onSelect(leader.code)}
                >
                  <span className="rs-lead-lag-mobile-leader-identity">
                    <strong>{leader.name}</strong>
                    <small>{leader.code}</small>
                  </span>
                  <span className="rs-lead-lag-mobile-leader-scores">
                    <span><small><RepeatedTermLabel term="leaderScore" /></small><strong>{scoreLabel(leader.displayScores.leaderScore)}</strong></span>
                    <span><small><RepeatedTermLabel term="currentStrength" /></small><strong>{scoreLabel(leader.displayScores.currentStrengthScore)}</strong></span>
                    <span><small><RepeatedTermLabel term="historicalLead" /></small><strong>{scoreLabel(leader.displayScores.historicalLeadScore)}</strong></span>
                    <span><small><RepeatedTermLabel term="roleBonus" /></small><strong>{bonusLabel(leaderBonus(leader, settings))}</strong></span>
                  </span>
                </button>
              );
            })}
          </div>
        </>
      ) : null}
    </section>
  );
}

function FollowerRawDetail({ follower }: { follower: RsLeadLagFollowerView }) {
  const pair = follower.primaryPair;
  if (!pair) return null;
  return (
    <details className="rs-lead-lag-raw">
      <summary><RepeatedTermLabel term="relationshipMetrics" /></summary>
      <dl>
        <div><dt><RepeatedTermLabel term="lagCorrelation" /></dt><dd>{metricLabel(pair.lag_correlation)}</dd></div>
        <div><dt><RepeatedTermLabel term="reverseLagCorrelation" /></dt><dd>{metricLabel(pair.reverse_lag_correlation)}</dd></div>
        <div><dt><RepeatedTermLabel term="sameDayCorrelation" /></dt><dd>{metricLabel(pair.same_day_correlation)}</dd></div>
        <div><dt><RepeatedTermLabel term="directionAsymmetry" /></dt><dd>{metricLabel(pair.direction_asymmetry)}</dd></div>
        <div><dt><RepeatedTermLabel term="meanCar3d" /></dt><dd>{`${metricLabel(pair.mean_car_3d)}%`}</dd></div>
        <div><dt><RepeatedTermLabel term="positiveCarRatio" /></dt><dd>{percentLabel(pair.positive_car_ratio)}</dd></div>
        <div><dt><RepeatedTermLabel term="eventCount" /></dt><dd>{pair.valid_event_count}</dd></div>
        <div><dt><RepeatedTermLabel term="spreadZscore" /></dt><dd>{metricLabel(pair.spread_zscore)}</dd></div>
        <div><dt><RepeatedTermLabel term="relativeVolume" /></dt><dd>{pair.follower_volume_ratio_5_20 == null ? "—" : `${metricLabel(pair.follower_volume_ratio_5_20)}배`}</dd></div>
        <div><dt><RepeatedTermLabel term="stability" /></dt><dd>{scoreLabel(pair.stability_score)}</dd></div>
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
            <span>{`후행 점수 ${scoreLabel(pair.displayScores.followerScore)}`}</span>
            <StatusHint status={pair.status} />
          </li>
        ))}
      </ul>
    </details>
  );
}

function FollowerIdentity({ follower, detailHrefBuilder }: {
  follower: RsLeadLagFollowerView;
  detailHrefBuilder?: (code: string) => string;
}) {
  return (
    <span className="rs-lead-lag-follower-identity">
      {detailHrefBuilder
        ? <a href={detailHrefBuilder(follower.code)}>{follower.name}</a>
        : <strong>{follower.name}</strong>}
      <small>{follower.code}</small>
    </span>
  );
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
          <small aria-live="polite">{`${industryLabel} · 선행 종목 ${selectedLeader.name}`}</small>
          <h2 id="rs-lead-lag-selected-title">후행 후보 분석</h2>
        </div>
        {view ? <span>{`관계 확인 ${confirmedCount}/${view.followers.length}종목`}</span> : null}
      </header>

      {!view ? <p className="rs-lead-lag-detail-status" role="status">{statusMessage}</p> : null}
      {view && !view.followers.length ? <p className="rs-lead-lag-detail-status">표시할 후행 종목이 없습니다.</p> : null}
      {view?.followers.length ? (
        <>
          <div className="rs-lead-lag-follower-shell" role="region" aria-label="후행 후보 분석 표">
            <ResizableTable className="rs-lead-lag-follower-table">
              <thead>
                <tr>
                  <th><RsTermHint term="follower" /></th>
                  <th><RsTermHint term="followerScore" /></th>
                  <th><RsTermHint term="adjustedReturn20" /></th>
                  <th><RsTermHint term="adjustedReturn60" /></th>
                  <th><RsTermHint term="relativeVolume" /></th>
                  <th><RsTermHint term="industryRank" /></th>
                  <th><RsTermHint term="optimalLag" /></th>
                  <th><RsTermHint term="historicalRelation" /></th>
                  <th><RsTermHint term="relationshipStatus" /></th>
                  <th><RsTermHint term="roleBonus" /></th>
                  <th><RsTermHint term="relationshipMetrics" /></th>
                </tr>
              </thead>
              <tbody>
                {view.followers.map((follower) => (
                  <tr key={follower.code}>
                    <td><FollowerIdentity follower={follower} detailHrefBuilder={detailHrefBuilder} /></td>
                    <td>{scoreLabel(follower.followerScore)}</td>
                    <td>{percentLabel(follower.adjustedReturn20d)}</td>
                    <td>{percentLabel(follower.adjustedReturn60d)}</td>
                    <td>{follower.volumeRatio5d20d === null ? "—" : `${metricLabel(follower.volumeRatio5d20d)}배`}</td>
                    <td>{typeof follower.industryRank20d === "number" && Number.isFinite(follower.industryRank20d) ? `${follower.industryRank20d}위` : "—"}</td>
                    <td>{follower.primaryPair?.optimal_lag ? `${follower.primaryPair.optimal_lag}일` : "—"}</td>
                    <td>{scoreLabel(follower.primaryPair?.displayScores.historicalRelationScore)}</td>
                    <td><StatusHint status={follower.status} /></td>
                    <td>{bonusLabel(followerBonus(follower, settings))}</td>
                    <td>
                      <AlternativeRelations follower={follower} />
                      <FollowerRawDetail follower={follower} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </ResizableTable>
          </div>
          <div className="rs-lead-lag-mobile-followers">
            {view.followers.map((follower) => (
              <article key={follower.code} className="rs-lead-lag-mobile-follower">
                <div>
                  <FollowerIdentity follower={follower} detailHrefBuilder={detailHrefBuilder} />
                  <StatusHint status={follower.status} />
                </div>
                <dl>
                  <div><dt><RepeatedTermLabel term="followerScore" /></dt><dd>{scoreLabel(follower.followerScore)}</dd></div>
                  <div><dt><RepeatedTermLabel term="adjustedReturn20" /></dt><dd>{percentLabel(follower.adjustedReturn20d)}</dd></div>
                  <div><dt><RepeatedTermLabel term="adjustedReturn60" /></dt><dd>{percentLabel(follower.adjustedReturn60d)}</dd></div>
                  <div><dt><RepeatedTermLabel term="relativeVolume" /></dt><dd>{follower.volumeRatio5d20d === null ? "—" : `${metricLabel(follower.volumeRatio5d20d)}배`}</dd></div>
                  <div><dt><RepeatedTermLabel term="industryRank" /></dt><dd>{typeof follower.industryRank20d === "number" && Number.isFinite(follower.industryRank20d) ? `${follower.industryRank20d}위` : "—"}</dd></div>
                  <div><dt><RepeatedTermLabel term="optimalLag" /></dt><dd>{follower.primaryPair?.optimal_lag ? `${follower.primaryPair.optimal_lag}일` : "—"}</dd></div>
                  <div><dt><RepeatedTermLabel term="historicalRelation" /></dt><dd>{scoreLabel(follower.primaryPair?.displayScores.historicalRelationScore)}</dd></div>
                  <div><dt><RepeatedTermLabel term="roleBonus" /></dt><dd>{bonusLabel(followerBonus(follower, settings))}</dd></div>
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
            <legend><RsTermHint term={group.term} /></legend>
            {group.items.map((item) => (
              <label key={item.key}>
                <RsTermHint term={item.term} />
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
          <legend><RsTermHint term="roleBonus">사용자 추천점수 가산</RsTermHint></legend>
          <label>
            <RsTermHint term="roleBonus">선행 가산 한도</RsTermHint>
            <input type="number" min="0" max="5" step="0.5" value={settings.leaderBonusCap} onChange={(event) => onChange(normalizeRsLeadLagSettings({ ...settings, leaderBonusCap: Number(event.target.value) }))} />
            <span>점</span>
          </label>
          <label>
            <RsTermHint term="roleBonus">후행 가산 한도</RsTermHint>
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
  showSettings = true,
  expectedIdentity,
  detailHrefBuilder,
  onRequestIndustryDetail,
  onSettingsChange,
}: {
  manifest: RsLeadLagManifest | null | undefined;
  industryDetails?: Record<string, RsLeadLagIndustryDetail | null | undefined>;
  isLoading?: boolean;
  loadingIndustryKey?: string | null;
  showSettings?: boolean;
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

  useEffect(() => {
    if (typeof window === "undefined") return undefined;
    const syncSettings = () => setSettings(readRsLeadLagSettings(wireDefaults));
    window.addEventListener(RS_LEAD_LAG_SETTINGS_EVENT, syncSettings);
    return () => window.removeEventListener(RS_LEAD_LAG_SETTINGS_EVENT, syncSettings);
  }, [wireDefaults]);

  function commitSettings(next: RsLeadLagSettings) {
    const saved = writeRsLeadLagSettings(next);
    setSettings(saved);
    onSettingsChange?.(saved);
  }

  function requestIndustryDetail(industryKey: string) {
    if (!industryDetails[industryKey] && loadingIndustryKey !== industryKey) {
      onRequestIndustryDetail?.(industryKey);
    }
  }

  function selectIndustry(industryKey: string, leaders: RsLeadLagLeaderView[]) {
    const keepCurrentLeader = industryKey === selectedIndustryKey
      && leaders.some((leader) => leader.code === selectedLeaderCode);
    setSelectedIndustryKey(industryKey);
    setSelectedLeaderCode(keepCurrentLeader ? selectedLeaderCode : leaders[0]?.code ?? null);
    requestIndustryDetail(industryKey);
  }

  function selectLeader(industryKey: string, leaderCode: string) {
    setSelectedLeaderCode(leaderCode);
    requestIndustryDetail(industryKey);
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
        (right.industry.industry_momentum_score ?? -1) - (left.industry.industry_momentum_score ?? -1)
        || (right.leaders[0]?.displayScores.leaderScore ?? -1) - (left.leaders[0]?.displayScores.leaderScore ?? -1)
        || left.industry.industry_label.localeCompare(right.industry.industry_label, "ko")
      ));
  }, [manifest, normalizedSearch, settings]);

  useEffect(() => {
    const selectedIndustry = industries.find(({ industry }) => industry.industry_key === selectedIndustryKey);
    if (selectedIndustry) {
      if (selectedIndustry.leaders.some((leader) => leader.code === selectedLeaderCode)) return;
      const nextLeaderCode = selectedIndustry.leaders[0]?.code ?? null;
      if (nextLeaderCode === selectedLeaderCode) return;
      setSelectedLeaderCode(nextLeaderCode);
      if (!industryDetails[selectedIndustry.industry.industry_key]
        && loadingIndustryKey !== selectedIndustry.industry.industry_key) {
        onRequestIndustryDetail?.(selectedIndustry.industry.industry_key);
      }
      return;
    }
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
    return <Panel title="" hideHeader className="rs-page-panel"><p className="rs-lead-lag-status" role="status">선후행주 분석 데이터를 불러오는 중입니다.</p></Panel>;
  }
  if (!manifest) {
    return <Panel title="" hideHeader className="rs-page-panel"><EmptyState title="선후행주 분석 데이터가 없습니다" description="기존 추천 순위는 그대로 유지됩니다." /></Panel>;
  }
  if (!compatibility.compatible) {
    return <Panel title="" hideHeader className="rs-page-panel"><EmptyState title="선후행주 분석을 표시할 수 없습니다" description="기준일 또는 분석 지문이 맞지 않아 역할 가산을 적용하지 않습니다." /></Panel>;
  }

  return (
    <Panel title="" hideHeader className="rs-page-panel rs-lead-lag-workspace">
      <div className="rs-lead-lag-toolbar">
        <label>
          <span>검색</span>
          <input type="search" value={search} placeholder="업종 또는 선행 종목" onChange={(event) => setSearch(event.target.value)} />
        </label>
        <span>{`기준일 ${manifest.as_of_date}`}</span>
        <span>{`업종 ${industries.length}개`}</span>
        <span>{`분류 ${manifest.analysis_universe_count}/${manifest.universe_count}종목`}</span>
        {showSettings ? <WeightSettings settings={settings} defaults={wireDefaults} onChange={commitSettings} /> : null}
      </div>
      <LeadLagGlossary />

      {!industries.length ? <p className="rs-lead-lag-status">검색 결과가 없습니다.</p> : null}

      <div className="rs-lead-lag-table-shell" role="region" aria-label="업종별 선후행주 표">
        <ResizableTable className="rs-lead-lag-table">
          <thead>
            <tr>
              <th><RsTermHint term="industry" /></th>
              <th><RsTermHint term="memberCount" /></th>
              <th><RsTermHint term="eligibleCount" /></th>
              <th><RsTermHint term="industryMomentum" /></th>
              <th><RsTermHint term="industryReturn20" /></th>
              <th><RsTermHint term="industryReturn60" /></th>
              <th><RsTermHint term="positiveBreadth" /></th>
              <th><RsTermHint term="leader" /></th>
              <th><RsTermHint term="leaderScore" /></th>
              <th><RsTermHint term="currentStrength" /></th>
              <th><RsTermHint term="historicalLead" /></th>
              <th><RsTermHint term="leaderCount" /></th>
              <th><RsTermHint term="confirmedFollowerCount" /></th>
            </tr>
          </thead>
          <tbody>
            {industries.map(({ industry, leaders }) => {
              const selected = selectedIndustryKey === industry.industry_key;
              return (
                <tr key={industry.industry_key} className={selected ? "is-selected" : undefined}>
                  <td>
                    <button
                      type="button"
                      className="rs-lead-lag-industry-choice"
                      aria-pressed={selected}
                      aria-controls="rs-lead-lag-leader-selector"
                      onClick={() => selectIndustry(industry.industry_key, leaders)}
                    >
                      <strong>{industry.industry_label}</strong>
                    </button>
                  </td>
                  <td>{industry.member_count}</td>
                  <td>{industry.eligible_member_count}</td>
                  <td>{scoreLabel(industry.industry_momentum_score)}</td>
                  <td>{percentLabel(industry.industry_return_20d_pct)}</td>
                  <td>{percentLabel(industry.industry_return_60d_pct)}</td>
                  <td>{percentLabel(industry.breadth_positive_20d_pct)}</td>
                  <td className="rs-lead-lag-industry-leaders" title={leaderNamesLabel(leaders)}>{leaderNamesLabel(leaders)}</td>
                  <td>{scoreLabel(leaders[0]?.displayScores.leaderScore)}</td>
                  <td>{scoreLabel(leaders[0]?.displayScores.currentStrengthScore)}</td>
                  <td>{scoreLabel(leaders[0]?.displayScores.historicalLeadScore)}</td>
                  <td>{leaders.length || "—"}</td>
                  <td>{industry.confirmed_follower_count}</td>
                </tr>
              );
            })}
          </tbody>
        </ResizableTable>
      </div>

      <div className="rs-lead-lag-mobile-industries">
        {industries.map(({ industry, leaders }) => {
          const selected = selectedIndustryKey === industry.industry_key;
          return (
            <button
              key={industry.industry_key}
              type="button"
              className={`rs-lead-lag-mobile-industry${selected ? " is-selected" : ""}`}
              aria-pressed={selected}
              aria-controls="rs-lead-lag-leader-selector"
              onClick={() => selectIndustry(industry.industry_key, leaders)}
            >
              <span>
                <strong>{industry.industry_label}</strong>
                <small>{`모멘텀 ${scoreLabel(industry.industry_momentum_score)} · 선행주 ${scoreLabel(leaders[0]?.displayScores.leaderScore)}`}</small>
              </span>
              <small>{`20일 ${percentLabel(industry.industry_return_20d_pct)} · 60일 ${percentLabel(industry.industry_return_60d_pct)} · 상승 ${percentLabel(industry.breadth_positive_20d_pct)}`}</small>
            </button>
          );
        })}
      </div>

      {selectedIndustry ? (
        <LeaderSelector
          industryLabel={selectedIndustry.industry.industry_label}
          leaders={selectedIndustry.leaders}
          selectedLeaderCode={selectedLeaderCode}
          settings={settings}
          onSelect={(leaderCode) => selectLeader(selectedIndustry.industry.industry_key, leaderCode)}
        />
      ) : null}

      {selectedIndustry && selectedLeader ? (
        <SelectedLeaderFollowers
          detail={selectedDetail}
          industryLabel={selectedIndustry.industry.industry_label}
          selectedLeader={selectedLeader}
          statusMessage={selectedStatusMessage}
          settings={settings}
          detailHrefBuilder={detailHrefBuilder}
        />
      ) : industries.length && !selectedIndustry ? <p className="rs-lead-lag-detail-status">업종을 선택해 주세요.</p> : null}
    </Panel>
  );
}
