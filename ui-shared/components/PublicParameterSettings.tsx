import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { PublicInfoHint } from "./PublicInfoHint";
import {
  DEFAULT_PUBLIC_PARAMETER_SETTINGS,
  PUBLIC_PARAMETER_SETTINGS_EVENT,
  commitPublicParameterSettings,
  readPublicParameterSettings,
  resetPublicParameterSettings,
  restorePublicParameterSettings,
  type PublicParameterSettings,
  type PublicParameterSettingsPatch,
} from "../utils/publicParameterSettings";
import {
  DEFAULT_RS_LEAD_LAG_SETTINGS,
  RS_LEAD_LAG_SETTINGS_EVENT,
  normalizeRsLeadLagSettings,
  readRsLeadLagSettings,
  rebalanceRsLeadLagWeightGroup,
  writeRsLeadLagSettings,
  type RsLeadLagSettings,
} from "../utils/rsLeadLagSettings";
import type { PublicQualityDetailWeights, PublicUserScoreWeights } from "../types/publicSignals";
import { RS_LEAD_LAG_TERMS } from "../utils/rsLeadLagTerms";
import { rebalanceWeightMap } from "../utils/userScore";

type MainWeightKey = keyof PublicUserScoreWeights;
type QualityWeightKey = keyof PublicQualityDetailWeights;
type RsLeadLagWeightGroupKey = Exclude<keyof RsLeadLagSettings, "panelOpen" | "leaderBonusCap" | "followerBonusCap">;
const PARAMETER_APPLY_DEBOUNCE_MS = 500;

const MAIN_WEIGHT_CONTROLS: Array<[MainWeightKey, string, string]> = [
  ["rs", "선후행주 점수", "업종 안에서 먼저 움직인 선행주와 뒤따를 관계가 확인된 후행주의 점수가 후보 종합점수에서 차지하는 비중입니다. 관계가 없으면 관측 가능한 차트·품질 점수만으로 다시 계산합니다."],
  ["chart", "차트", "차트 유형 점수가 후보 종합점수에서 차지하는 비중입니다."],
  ["quality", "품질", "변동성·이동평균 간격·거래량으로 본 품질 점수의 비중입니다."],
];

const QUALITY_WEIGHT_CONTROLS: Array<[QualityWeightKey, string, string]> = [
  ["atr", "변동성(ATR)", "최근 변동성이 낮을수록 안정성 점수에 유리하게 반영합니다."],
  ["gap20", "20일선 간격", "현재 가격과 20일선의 간격을 품질 점수에 반영합니다."],
  ["gap60", "60일선 간격", "현재 가격과 60일선의 간격을 품질 점수에 반영합니다."],
  ["vol_ratio", "거래량 비율", "최근 거래량이 평소와 얼마나 다른지 품질 점수에 반영합니다."],
];

const RS_LEAD_LAG_WEIGHT_GROUPS: Array<{
  key: RsLeadLagWeightGroupKey;
  label: string;
  detail: string;
  items: Array<{ key: string; label: string; detail: string }>;
}> = [
  {
    key: "currentStrengthWeights",
    ...RS_LEAD_LAG_TERMS.currentStrength,
    items: [
      { key: "return20Rank", ...RS_LEAD_LAG_TERMS.return20Rank },
      { key: "return60Rank", ...RS_LEAD_LAG_TERMS.return60Rank },
      { key: "volumeConfirmation", ...RS_LEAD_LAG_TERMS.relativeVolume },
    ],
  },
  {
    key: "historicalLeadWeights",
    ...RS_LEAD_LAG_TERMS.historicalLead,
    items: [
      { key: "relationshipCoverage", ...RS_LEAD_LAG_TERMS.relationshipCoverage },
      { key: "lagCorrelation", ...RS_LEAD_LAG_TERMS.lagCorrelation },
      { key: "directionAsymmetry", ...RS_LEAD_LAG_TERMS.directionAsymmetry },
      { key: "meanCar3d", ...RS_LEAD_LAG_TERMS.meanCar3d },
      { key: "stability", ...RS_LEAD_LAG_TERMS.stability },
    ],
  },
  {
    key: "leaderMixWeights",
    ...RS_LEAD_LAG_TERMS.leaderScore,
    items: [
      { key: "currentStrength", ...RS_LEAD_LAG_TERMS.currentStrength },
      { key: "historicalLead", ...RS_LEAD_LAG_TERMS.historicalLead },
    ],
  },
  {
    key: "historicalRelationWeights",
    ...RS_LEAD_LAG_TERMS.historicalRelation,
    items: [
      { key: "lagCorrelation", ...RS_LEAD_LAG_TERMS.lagCorrelation },
      { key: "directionAsymmetry", ...RS_LEAD_LAG_TERMS.directionAsymmetry },
      { key: "meanCar3d", ...RS_LEAD_LAG_TERMS.meanCar3d },
      { key: "positiveCarRatio", ...RS_LEAD_LAG_TERMS.positiveCarRatio },
      { key: "stability", ...RS_LEAD_LAG_TERMS.stability },
    ],
  },
  {
    key: "currentResponseWeights",
    ...RS_LEAD_LAG_TERMS.currentResponse,
    items: [
      { key: "positiveSpreadOpportunity", ...RS_LEAD_LAG_TERMS.spreadZscore },
      { key: "volumeConfirmation", ...RS_LEAD_LAG_TERMS.relativeVolume },
      { key: "shortResponseTurn", ...RS_LEAD_LAG_TERMS.shortResponseTurn },
    ],
  },
  {
    key: "followerMixWeights",
    ...RS_LEAD_LAG_TERMS.followerScore,
    items: [
      { key: "historicalRelation", ...RS_LEAD_LAG_TERMS.historicalRelation },
      { key: "currentResponse", ...RS_LEAD_LAG_TERMS.currentResponse },
    ],
  },
];

const RS_LEAD_LAG_PRIMARY_WEIGHT_GROUP_KEYS = new Set<RsLeadLagWeightGroupKey>([
  "leaderMixWeights",
  "followerMixWeights",
]);

function ParameterSlider({
  label,
  value,
  detail,
  min = 0,
  max = 100,
  step = 1,
  digits = 0,
  suffix = "%",
  onChange,
}: {
  label: string;
  value: number;
  detail: string;
  min?: number;
  max?: number;
  step?: number;
  digits?: number;
  suffix?: string;
  onChange: (value: number) => void;
}) {
  return (
    <label className="public-parameter-slider">
      <span className="public-parameter-slider-label">
        <PublicInfoHint label={label} detail={detail}>
          <strong>{label}</strong>
        </PublicInfoHint>
        <span>{`${value.toFixed(digits)}${suffix}`}</span>
      </span>
      <input
        type="range"
        min={min}
        max={max}
        step={step}
        value={value}
        aria-label={label}
        onChange={(event) => onChange(Number(event.target.value || 0))}
      />
    </label>
  );
}

function ParameterChoice({
  label,
  detail,
  value,
  options,
  onChange,
}: {
  label: string;
  detail: string;
  value: number;
  options: Array<{ label: string; value: number }>;
  onChange: (value: number) => void;
}) {
  return (
    <fieldset className="public-parameter-choice">
      <legend><PublicInfoHint label={label} detail={detail}><strong>{label}</strong></PublicInfoHint></legend>
      <div>
        {options.map((option) => (
          <button
            key={option.value}
            type="button"
            className={value === option.value ? "is-active" : undefined}
            aria-pressed={value === option.value}
            onClick={() => onChange(option.value)}
          >
            {option.label}
          </button>
        ))}
      </div>
    </fieldset>
  );
}

function ParameterGroup({
  title,
  description,
  children,
}: {
  title: string;
  description: string;
  children: ReactNode;
}) {
  return (
    <details className="public-parameter-group">
      <summary>
        <span>
          <strong>{title}</strong>
          <small>{description}</small>
        </span>
      </summary>
      <div className="public-parameter-group-body">{children}</div>
    </details>
  );
}

type PublicParameterSettingsProps = {
  defaults?: PublicParameterSettings | null;
  profileFingerprint?: string;
  showLegacyRsFormula?: boolean;
  rsLeadLagDefaults?: RsLeadLagSettings | null;
};

function weightMapsDiffer<T extends Record<string, number>>(left: T, right: T) {
  return Object.keys(left).some((key) => left[key] !== right[key]);
}

function anomalySettingsDiffer(
  left: PublicParameterSettings["anomaly"],
  right: PublicParameterSettings["anomaly"],
) {
  return (
    left.shortTodayWeight !== right.shortTodayWeight
    || left.shortFiveDayWeight !== right.shortFiveDayWeight
    || left.shortTwentyDayWeight !== right.shortTwentyDayWeight
    || left.shortFlowWeight !== right.shortFlowWeight
    || left.loanBalanceWeight !== right.loanBalanceWeight
    || left.shortVolumeFlowWeight !== right.shortVolumeFlowWeight
    || left.shortValueRatioWeight !== right.shortValueRatioWeight
    || left.shortValueSpikeWeight !== right.shortValueSpikeWeight
    || left.maxPenalty !== right.maxPenalty
    || left.riskRangeScale !== right.riskRangeScale
  );
}

function rsLeadLagSettingsDiffer(left: RsLeadLagSettings, right: RsLeadLagSettings) {
  return JSON.stringify(normalizeRsLeadLagSettings(left)) !== JSON.stringify(normalizeRsLeadLagSettings(right));
}

export function PublicParameterSettings({
  defaults,
  profileFingerprint,
  showLegacyRsFormula = true,
  rsLeadLagDefaults = null,
}: PublicParameterSettingsProps) {
  const deployedDefaults = defaults ?? DEFAULT_PUBLIC_PARAMETER_SETTINGS;
  const leadLagSettingsEnabled = rsLeadLagDefaults !== null;
  const deployedRsLeadLagDefaults = useMemo(
    () => normalizeRsLeadLagSettings(rsLeadLagDefaults ?? DEFAULT_RS_LEAD_LAG_SETTINGS),
    [rsLeadLagDefaults],
  );
  const [isOpen, setIsOpen] = useState(false);
  const [settings, setSettings] = useState<PublicParameterSettings>(() => (
    readPublicParameterSettings(deployedDefaults, profileFingerprint)
  ));
  const [savedSettings, setSavedSettings] = useState<PublicParameterSettings>(() => (
    readPublicParameterSettings(deployedDefaults, profileFingerprint)
  ));
  const [leadLagSettings, setLeadLagSettings] = useState<RsLeadLagSettings>(() => (
    readRsLeadLagSettings(deployedRsLeadLagDefaults)
  ));
  const [savedLeadLagSettings, setSavedLeadLagSettings] = useState<RsLeadLagSettings>(() => (
    readRsLeadLagSettings(deployedRsLeadLagDefaults)
  ));
  const rootRef = useRef<HTMLDivElement | null>(null);
  const openingSettingsRef = useRef<PublicParameterSettings | null>(null);
  const openingLeadLagSettingsRef = useRef<RsLeadLagSettings | null>(null);
  const sessionChangedRef = useRef(false);
  const leadLagSessionChangedRef = useRef(false);

  useEffect(() => {
    const syncSettings = () => {
      const nextSettings = readPublicParameterSettings(deployedDefaults, profileFingerprint);
      setSettings(nextSettings);
      setSavedSettings(nextSettings);
      if (leadLagSettingsEnabled) {
        const nextLeadLagSettings = readRsLeadLagSettings(deployedRsLeadLagDefaults);
        setLeadLagSettings(nextLeadLagSettings);
        setSavedLeadLagSettings(nextLeadLagSettings);
      }
    };
    syncSettings();
    window.addEventListener(PUBLIC_PARAMETER_SETTINGS_EVENT, syncSettings);
    window.addEventListener(RS_LEAD_LAG_SETTINGS_EVENT, syncSettings);
    window.addEventListener("storage", syncSettings);
    return () => {
      window.removeEventListener(PUBLIC_PARAMETER_SETTINGS_EVENT, syncSettings);
      window.removeEventListener(RS_LEAD_LAG_SETTINGS_EVENT, syncSettings);
      window.removeEventListener("storage", syncSettings);
    };
  }, [deployedDefaults, deployedRsLeadLagDefaults, leadLagSettingsEnabled, profileFingerprint]);

  const discardDraft = useCallback(() => {
    const openingSettings = openingSettingsRef.current;
    if (openingSettings && sessionChangedRef.current) {
      const restored = restorePublicParameterSettings(openingSettings, profileFingerprint);
      setSettings(restored);
      setSavedSettings(restored);
    } else {
      setSettings(savedSettings);
    }
    const openingLeadLagSettings = openingLeadLagSettingsRef.current;
    if (openingLeadLagSettings && leadLagSessionChangedRef.current) {
      const restored = writeRsLeadLagSettings(openingLeadLagSettings);
      setLeadLagSettings(restored);
      setSavedLeadLagSettings(restored);
    } else {
      setLeadLagSettings(savedLeadLagSettings);
    }
    sessionChangedRef.current = false;
    leadLagSessionChangedRef.current = false;
    openingSettingsRef.current = null;
    openingLeadLagSettingsRef.current = null;
    setIsOpen(false);
  }, [profileFingerprint, savedLeadLagSettings, savedSettings]);

  const markSessionChanged = () => {
    sessionChangedRef.current = true;
  };

  const updateDraftMainWeight = (key: MainWeightKey, value: number) => {
    markSessionChanged();
    setSettings((current) => ({
      ...current,
      mainWeights: rebalanceWeightMap(current.mainWeights, key, value),
    }));
  };

  const updateDraftQualityWeight = (key: QualityWeightKey, value: number) => {
    markSessionChanged();
    setSettings((current) => ({
      ...current,
      qualityWeights: rebalanceWeightMap(current.qualityWeights, key, value),
    }));
  };

  const updateDraftRsWeight = (
    key: "gapWeight" | "similarityWeight",
    value: number,
  ) => {
    markSessionChanged();
    setSettings((current) => ({
      ...current,
      rs: {
        ...current.rs,
        ...rebalanceWeightMap(
          {
            gapWeight: current.rs.gapWeight,
            similarityWeight: current.rs.similarityWeight,
          },
          key,
          value,
        ),
      },
    }));
  };

  const updateDraftLeadLagWeight = (
    groupKey: RsLeadLagWeightGroupKey,
    itemKey: string,
    value: number,
  ) => {
    leadLagSessionChangedRef.current = true;
    const group = leadLagSettings[groupKey] as Record<string, number>;
    const next = writeRsLeadLagSettings({
      ...leadLagSettings,
      [groupKey]: rebalanceRsLeadLagWeightGroup(group, itemKey, value),
    });
    setLeadLagSettings(next);
    setSavedLeadLagSettings(next);
  };

  const updateDraftLeadLagBonus = (
    key: "leaderBonusCap" | "followerBonusCap",
    value: number,
  ) => {
    leadLagSessionChangedRef.current = true;
    const next = writeRsLeadLagSettings({ ...leadLagSettings, [key]: value });
    setLeadLagSettings(next);
    setSavedLeadLagSettings(next);
  };

  const updateDraftAnomalyPeriodWeight = (
    key: "shortTodayWeight" | "shortFiveDayWeight" | "shortTwentyDayWeight",
    value: number,
  ) => {
    markSessionChanged();
    setSettings((current) => ({
      ...current,
      anomaly: {
        ...current.anomaly,
        ...rebalanceWeightMap(
          {
            shortTodayWeight: current.anomaly.shortTodayWeight,
            shortFiveDayWeight: current.anomaly.shortFiveDayWeight,
            shortTwentyDayWeight: current.anomaly.shortTwentyDayWeight,
          },
          key,
          value,
        ),
      },
    }));
  };

  const updateDraftAnomalyCompositeWeight = (
    key: "shortFlowWeight" | "loanBalanceWeight",
    value: number,
  ) => {
    markSessionChanged();
    setSettings((current) => ({
      ...current,
      anomaly: {
        ...current.anomaly,
        ...rebalanceWeightMap(
          {
            shortFlowWeight: current.anomaly.shortFlowWeight,
            loanBalanceWeight: current.anomaly.loanBalanceWeight,
          },
          key,
          value,
        ),
      },
    }));
  };

  const updateDraftAnomalyEvidenceWeight = (
    key: "shortVolumeFlowWeight" | "shortValueRatioWeight" | "shortValueSpikeWeight",
    value: number,
  ) => {
    markSessionChanged();
    setSettings((current) => ({
      ...current,
      anomaly: {
        ...current.anomaly,
        ...rebalanceWeightMap(
          {
            shortVolumeFlowWeight: current.anomaly.shortVolumeFlowWeight,
            shortValueRatioWeight: current.anomaly.shortValueRatioWeight,
            shortValueSpikeWeight: current.anomaly.shortValueSpikeWeight,
          },
          key,
          value,
        ),
      },
    }));
  };

  const updateDraftAnomalyValue = (
    patch: Partial<PublicParameterSettings["anomaly"]>,
  ) => {
    markSessionChanged();
    setSettings((current) => ({
      ...current,
      anomaly: { ...current.anomaly, ...patch },
    }));
  };

  const hasDraftChanges = (
    weightMapsDiffer(savedSettings.mainWeights, settings.mainWeights)
    || weightMapsDiffer(savedSettings.qualityWeights, settings.qualityWeights)
    || savedSettings.rs.gapWeight !== settings.rs.gapWeight
    || savedSettings.rs.similarityWeight !== settings.rs.similarityWeight
    || anomalySettingsDiffer(savedSettings.anomaly, settings.anomaly)
    || (leadLagSettingsEnabled && rsLeadLagSettingsDiffer(savedLeadLagSettings, leadLagSettings))
  );

  const commitDraft = useCallback(() => {
    const patch: PublicParameterSettingsPatch = {};
    if (weightMapsDiffer(savedSettings.mainWeights, settings.mainWeights)) {
      patch.mainWeights = settings.mainWeights;
    }
    if (weightMapsDiffer(savedSettings.qualityWeights, settings.qualityWeights)) {
      patch.qualityWeights = settings.qualityWeights;
    }
    if (
      savedSettings.rs.gapWeight !== settings.rs.gapWeight
      || savedSettings.rs.similarityWeight !== settings.rs.similarityWeight
    ) {
      patch.rs = {
        gapWeight: settings.rs.gapWeight,
        similarityWeight: settings.rs.similarityWeight,
      };
    }
    if (anomalySettingsDiffer(savedSettings.anomaly, settings.anomaly)) {
      patch.anomaly = settings.anomaly;
    }
    if (Object.keys(patch).length) {
      const nextSettings = commitPublicParameterSettings(
        patch,
        deployedDefaults,
        profileFingerprint,
      );
      setSettings(nextSettings);
      setSavedSettings(nextSettings);
    }
    if (leadLagSettingsEnabled && rsLeadLagSettingsDiffer(savedLeadLagSettings, leadLagSettings)) {
      const nextLeadLagSettings = writeRsLeadLagSettings(leadLagSettings);
      setLeadLagSettings(nextLeadLagSettings);
      setSavedLeadLagSettings(nextLeadLagSettings);
    }
  }, [deployedDefaults, leadLagSettings, leadLagSettingsEnabled, profileFingerprint, savedLeadLagSettings, savedSettings, settings]);

  const acceptAndClose = useCallback(() => {
    commitDraft();
    sessionChangedRef.current = false;
    leadLagSessionChangedRef.current = false;
    openingSettingsRef.current = null;
    openingLeadLagSettingsRef.current = null;
    setIsOpen(false);
  }, [commitDraft]);

  useEffect(() => {
    if (!isOpen) return undefined;
    const handlePointerDown = (event: PointerEvent) => {
      if (!rootRef.current?.contains(event.target as Node)) acceptAndClose();
    };
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") discardDraft();
    };
    document.addEventListener("pointerdown", handlePointerDown);
    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("pointerdown", handlePointerDown);
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, [acceptAndClose, discardDraft, isOpen]);

  useEffect(() => {
    if (!isOpen || !hasDraftChanges) return undefined;
    const timeoutId = window.setTimeout(commitDraft, PARAMETER_APPLY_DEBOUNCE_MS);
    return () => window.clearTimeout(timeoutId);
  }, [commitDraft, hasDraftChanges, isOpen]);

  return (
    <div ref={rootRef} className="public-parameter-settings">
      <button
        type="button"
        className="public-parameter-settings-trigger"
        aria-expanded={isOpen}
        aria-controls="public-parameter-settings-panel"
        onClick={() => {
          if (isOpen) {
            acceptAndClose();
            return;
          }
          const nextSettings = readPublicParameterSettings(deployedDefaults, profileFingerprint);
          setSettings(nextSettings);
          setSavedSettings(nextSettings);
          openingSettingsRef.current = nextSettings;
          const nextLeadLagSettings = readRsLeadLagSettings(deployedRsLeadLagDefaults);
          setLeadLagSettings(nextLeadLagSettings);
          setSavedLeadLagSettings(nextLeadLagSettings);
          openingLeadLagSettingsRef.current = nextLeadLagSettings;
          sessionChangedRef.current = false;
          leadLagSessionChangedRef.current = false;
          setIsOpen(true);
        }}
      >
        <svg aria-hidden="true" viewBox="0 0 24 24" focusable="false">
          <path d="m9.6 3.2.5-1h3.8l.5 1 .8.4 1.1-.3 2.7 2.7-.3 1.1.4.8 1 .5v3.8l-1 .5-.4.8.3 1.1-2.7 2.7-1.1-.3-.8.4-.5 1h-3.8l-.5-1-.8-.4-1.1.3-2.7-2.7.3-1.1-.4-.8-1-.5V8.4l1-.5.4-.8-.3-1.1 2.7-2.7 1.1.3.8-.4Z" />
          <circle cx="12" cy="10.3" r="2.7" />
        </svg>
        <span>기준 설정</span>
      </button>

      {isOpen ? (
        <section id="public-parameter-settings-panel" className="public-parameter-settings-panel" aria-label="공통 기준 설정">
          <div className="public-parameter-settings-heading">
            <div>
              <strong>공통 기준</strong>
              <p>관련 화면에 함께 전달됩니다. 각 그룹 합계는 100%로 자동 조정됩니다.</p>
            </div>
            <button type="button" className="public-parameter-settings-close" onClick={acceptAndClose}>
              닫기
            </button>
          </div>

          <div className="public-parameter-groups">
            <ParameterGroup title="후보 종합점수" description="검색·시뮬레이션 후보 순서의 구성 비중">
              {MAIN_WEIGHT_CONTROLS.map(([key, label, detail]) => (
                <ParameterSlider
                  key={key}
                  label={label}
                  detail={detail}
                  value={settings.mainWeights[key]}
                  onChange={(value) => updateDraftMainWeight(key, value)}
                />
              ))}
            </ParameterGroup>

            <ParameterGroup title="품질 세부 기준" description="품질 점수 안에서의 보조 지표 비중">
              {QUALITY_WEIGHT_CONTROLS.map(([key, label, detail]) => (
                <ParameterSlider
                  key={key}
                  label={label}
                  detail={detail}
                  value={settings.qualityWeights[key]}
                  onChange={(value) => updateDraftQualityWeight(key, value)}
                />
              ))}
              <p className="public-parameter-note">품질 원자료가 있으면 재계산하고, 없으면 저장된 품질 점수를 유지합니다.</p>
            </ParameterGroup>

            {showLegacyRsFormula ? (
              <ParameterGroup title="구형 비교점수(호환용)" description="검색·시뮬레이션 저장값과의 호환을 위한 KSTOCK 구형 산식">
                <ParameterSlider
                  label="20일 상대수익률 차이"
                  detail="기준 종목과 비교 종목의 20일 수익률 차이를 구형 KSTOCK 비교점수에 반영하는 비중입니다."
                  value={settings.rs.gapWeight}
                  onChange={(value) => updateDraftRsWeight("gapWeight", value)}
                />
                <ParameterSlider
                  label="동시상관(같은 날)"
                  detail="두 종목의 같은 날 일간수익률 피어슨 상관을 구형 KSTOCK 비교점수에 반영하는 비중입니다. 선행·후행 관계를 뜻하지 않습니다."
                  value={settings.rs.similarityWeight}
                  onChange={(value) => updateDraftRsWeight("similarityWeight", value)}
                />
                <p className="public-parameter-note">표준 상대강도(RS)가 아니며 선후행주 분석과도 별도입니다. 원자료가 있으면 검색·시뮬레이션에서 재계산하고, 없으면 저장된 구형 점수를 유지합니다.</p>
              </ParameterGroup>
            ) : null}

            {leadLagSettingsEnabled ? (
              <ParameterGroup title="선행·후행 점수" description="표 점수를 즉시 다시 계산하는 구성 비중">
                {RS_LEAD_LAG_WEIGHT_GROUPS.filter((group) => (
                  RS_LEAD_LAG_PRIMARY_WEIGHT_GROUP_KEYS.has(group.key)
                )).map((group) => (
                  <div key={group.key} className="public-parameter-info-body">
                    <div className="public-parameter-subheading">
                      <PublicInfoHint label={group.label} detail={group.detail}><span>{group.label}</span></PublicInfoHint>
                    </div>
                    {group.items.map((item) => (
                      <ParameterSlider
                        key={item.key}
                        label={item.label}
                        detail={item.detail}
                        value={(leadLagSettings[group.key] as Record<string, number>)[item.key]}
                        onChange={(value) => updateDraftLeadLagWeight(group.key, item.key, value)}
                      />
                    ))}
                  </div>
                ))}
                <div className="public-parameter-info-body">
                  <div className="public-parameter-subheading">
                    <PublicInfoHint label={RS_LEAD_LAG_TERMS.roleBonus.label} detail={RS_LEAD_LAG_TERMS.roleBonus.detail}>
                      <span>사용자 추천점수 가산</span>
                    </PublicInfoHint>
                  </div>
                  <ParameterSlider
                    label="선행 가산 한도"
                    detail={RS_LEAD_LAG_TERMS.roleBonus.detail}
                    value={leadLagSettings.leaderBonusCap}
                    min={0}
                    max={5}
                    step={0.5}
                    digits={1}
                    suffix="점"
                    onChange={(value) => updateDraftLeadLagBonus("leaderBonusCap", value)}
                  />
                  <ParameterSlider
                    label="후행 가산 한도"
                    detail={`${RS_LEAD_LAG_TERMS.roleBonus.detail} 관계 확인·미반응 또는 최근 반응 확인 상태에만 적용합니다.`}
                    value={leadLagSettings.followerBonusCap}
                    min={0}
                    max={5}
                    step={0.5}
                    digits={1}
                    suffix="점"
                    onChange={(value) => updateDraftLeadLagBonus("followerBonusCap", value)}
                  />
                </div>
                <ParameterGroup title="구성 지표 비중" description="선행·후행 점수 안의 세부 지표 비중">
                  {RS_LEAD_LAG_WEIGHT_GROUPS.filter((group) => (
                    !RS_LEAD_LAG_PRIMARY_WEIGHT_GROUP_KEYS.has(group.key)
                  )).map((group) => (
                    <div key={group.key} className="public-parameter-info-body">
                      <div className="public-parameter-subheading">
                        <PublicInfoHint label={group.label} detail={group.detail}><span>{group.label}</span></PublicInfoHint>
                      </div>
                      {group.items.map((item) => (
                        <ParameterSlider
                          key={item.key}
                          label={item.label}
                          detail={item.detail}
                          value={(leadLagSettings[group.key] as Record<string, number>)[item.key]}
                          onChange={(value) => updateDraftLeadLagWeight(group.key, item.key, value)}
                        />
                      ))}
                    </div>
                  ))}
                </ParameterGroup>
                <p className="public-parameter-note">선행·후행 점수는 즉시 재계산됩니다. 가산 한도는 표 점수가 아니라 사용자 추천점수에만 적용됩니다. 저장점수·자동매매·주문은 바뀌지 않습니다.</p>
              </ParameterGroup>
            ) : null}

            <ParameterGroup title="KSTOCK 연구용 위험 감점" description="공개 비교·시뮬레이션의 방어적 감점 기준">
              <strong className="public-parameter-subheading">거래량 기간 비중</strong>
              <ParameterSlider
                label="당일 거래량 비중"
                detail="당일 공매도 거래량 비중이 기간별 거래량 흐름에서 차지하는 비중입니다."
                value={settings.anomaly.shortTodayWeight}
                onChange={(value) => updateDraftAnomalyPeriodWeight("shortTodayWeight", value)}
              />
              <ParameterSlider
                label="5일 평균 거래량 비중"
                detail="5개 관측이 모두 있을 때 계산한 최근 5거래일 평균이 기간별 거래량 흐름에서 차지하는 비중입니다."
                value={settings.anomaly.shortFiveDayWeight}
                onChange={(value) => updateDraftAnomalyPeriodWeight("shortFiveDayWeight", value)}
              />
              <ParameterSlider
                label="20일 평균 거래량 비중"
                detail="20개 관측이 모두 있을 때 계산한 최근 20거래일 평균이 기간별 거래량 흐름에서 차지하는 비중입니다."
                value={settings.anomaly.shortTwentyDayWeight}
                onChange={(value) => updateDraftAnomalyPeriodWeight("shortTwentyDayWeight", value)}
              />
              <strong className="public-parameter-subheading">최종 감점 비중</strong>
              <ParameterSlider
                label="공매도 거래량 흐름"
                detail="당일·5일·20일 거래량 비중을 합친 흐름이 공매도 근거 안에서 차지하는 비중입니다."
                value={settings.anomaly.shortVolumeFlowWeight}
                onChange={(value) => updateDraftAnomalyEvidenceWeight("shortVolumeFlowWeight", value)}
              />
              <ParameterSlider
                label="공매도 거래대금 비중"
                detail="당일 전체 거래대금 중 공매도 거래대금 비율이 공매도 근거 안에서 차지하는 비중입니다."
                value={settings.anomaly.shortValueRatioWeight}
                onChange={(value) => updateDraftAnomalyEvidenceWeight("shortValueRatioWeight", value)}
              />
              <ParameterSlider
                label="거래대금 40일 대비"
                detail="키움 KRX 관측 40일 평균 대비 내부 계산값의 비중입니다. 공식 KRX 공매도 거래대금 증가배율(공매도 가능일·KRX+NXT 합산)과 동일함을 보장하지 않습니다."
                value={settings.anomaly.shortValueSpikeWeight}
                onChange={(value) => updateDraftAnomalyEvidenceWeight("shortValueSpikeWeight", value)}
              />
              <strong className="public-parameter-subheading">공매도·대차 합성 비중</strong>
              <ParameterSlider
                label="공매도 근거"
                detail="거래량·거래대금으로 계산한 공매도 근거가 최종 연구 감점에서 차지하는 비중입니다."
                value={settings.anomaly.shortFlowWeight}
                onChange={(value) => updateDraftAnomalyCompositeWeight("shortFlowWeight", value)}
              />
              <ParameterSlider
                label="대차잔고 변화"
                detail="대차잔고 최근 5거래일 변화가 최종 방어 감점에서 차지하는 비중입니다. 공매도 압력이 함께 관측될 때만 반영합니다."
                value={settings.anomaly.loanBalanceWeight}
                onChange={(value) => updateDraftAnomalyCompositeWeight("loanBalanceWeight", value)}
              />
              <strong className="public-parameter-subheading">점수 범위</strong>
              <ParameterSlider
                label="최대 감점"
                detail="공매도·대차 관측값으로 공개 비교점수에서 차감할 수 있는 최대치입니다."
                value={settings.anomaly.maxPenalty}
                min={0}
                max={10}
                suffix="점"
                onChange={(value) => updateDraftAnomalyValue({ maxPenalty: value })}
              />
              <ParameterChoice
                label="감점 민감도"
                detail="빠르게는 관측 압력을 더 이른 구간에서, 완만하게는 더 넓은 구간에서 최대 감점까지 반영합니다."
                value={settings.anomaly.riskRangeScale}
                options={[
                  { label: "빠르게", value: 0.8 },
                  { label: "기본", value: 1 },
                  { label: "완만하게", value: 1.2 },
                ]}
                onChange={(value) => updateDraftAnomalyValue({ riskRangeScale: value as 0.8 | 1 | 1.2 })}
              />
              <p className="public-parameter-boundaries">{`현재 기준 · 거래량·거래대금 비중 10%→${(10 + 30 * settings.anomaly.riskRangeScale).toFixed(0)}% · 40일 대비 2배→${(2 + 4 * settings.anomaly.riskRangeScale).toFixed(1)}배 · 대차 +10%→+${(10 + 40 * settings.anomaly.riskRangeScale).toFixed(0)}%`}</p>
              <p className="public-parameter-note">미관측 값은 0으로 보지 않고 감점 범위를 줄입니다. 순보유잔고 비중·과열종목 지정은 현재 미수집이며 감점에 반영하지 않습니다. 공개 비교·연구 화면에만 적용하며 실매매·주문에는 적용하지 않습니다.</p>
            </ParameterGroup>
          </div>

          <div className="public-parameter-settings-footer">
            <span>마지막 변경 후 잠시 멈추면 자동 적용됩니다.</span>
            <div className="public-parameter-settings-actions">
              <button type="button" className="public-parameter-settings-close" onClick={discardDraft}>
                취소
              </button>
              <button
                type="button"
                className="public-parameter-settings-reset"
                onClick={() => {
                  markSessionChanged();
                  const nextSettings = resetPublicParameterSettings(deployedDefaults, profileFingerprint);
                  setSettings(nextSettings);
                  setSavedSettings(nextSettings);
                  if (leadLagSettingsEnabled) {
                    leadLagSessionChangedRef.current = true;
                    const nextLeadLagSettings = writeRsLeadLagSettings(deployedRsLeadLagDefaults);
                    setLeadLagSettings(nextLeadLagSettings);
                    setSavedLeadLagSettings(nextLeadLagSettings);
                  }
                }}
              >
                기본값으로 초기화
              </button>
            </div>
          </div>
        </section>
      ) : null}
    </div>
  );
}
