import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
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
import type { PublicQualityDetailWeights, PublicUserScoreWeights } from "../types/publicSignals";
import { rebalanceWeightMap } from "../utils/userScore";

type MainWeightKey = keyof PublicUserScoreWeights;
type QualityWeightKey = keyof PublicQualityDetailWeights;
const PARAMETER_APPLY_DEBOUNCE_MS = 500;

const MAIN_WEIGHT_CONTROLS: Array<[MainWeightKey, string, string]> = [
  ["lead_lag", "선행·후행", "업종 안에서 선행주와 후행주의 시차 관계점수 비중입니다."],
  ["chart_type", "차트 유형", "분류된 차트 유형 자체의 점수 비중입니다."],
  ["trend_structure", "추세·가격 위치", "20·60일선 기울기와 이격, 눌림·반등 위치의 점수 비중입니다."],
  ["quality", "거래 품질", "ATR과 거래량 안정성 점수의 비중입니다."],
];

const QUALITY_WEIGHT_CONTROLS: Array<[QualityWeightKey, string, string]> = [
  ["atr", "변동성(ATR)", "최근 변동성이 낮을수록 안정성 점수에 유리하게 반영합니다."],
  ["vol_ratio", "거래량 비율", "최근 거래량이 평소와 얼마나 다른지 품질 점수에 반영합니다."],
];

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

export function PublicParameterSettings({
  defaults,
  profileFingerprint,
}: PublicParameterSettingsProps) {
  const deployedDefaults = defaults ?? DEFAULT_PUBLIC_PARAMETER_SETTINGS;
  const [isOpen, setIsOpen] = useState(false);
  const [settings, setSettings] = useState<PublicParameterSettings>(() => (
    readPublicParameterSettings(deployedDefaults, profileFingerprint)
  ));
  const [savedSettings, setSavedSettings] = useState<PublicParameterSettings>(() => (
    readPublicParameterSettings(deployedDefaults, profileFingerprint)
  ));
  const rootRef = useRef<HTMLDivElement | null>(null);
  const openingSettingsRef = useRef<PublicParameterSettings | null>(null);
  const sessionChangedRef = useRef(false);

  useEffect(() => {
    const syncSettings = () => {
      const nextSettings = readPublicParameterSettings(deployedDefaults, profileFingerprint);
      setSettings(nextSettings);
      setSavedSettings(nextSettings);
    };
    syncSettings();
    window.addEventListener(PUBLIC_PARAMETER_SETTINGS_EVENT, syncSettings);
    window.addEventListener("storage", syncSettings);
    return () => {
      window.removeEventListener(PUBLIC_PARAMETER_SETTINGS_EVENT, syncSettings);
      window.removeEventListener("storage", syncSettings);
    };
  }, [deployedDefaults, profileFingerprint]);

  const discardDraft = useCallback(() => {
    const openingSettings = openingSettingsRef.current;
    if (openingSettings && sessionChangedRef.current) {
      const restored = restorePublicParameterSettings(openingSettings, profileFingerprint);
      setSettings(restored);
      setSavedSettings(restored);
    } else {
      setSettings(savedSettings);
    }
    sessionChangedRef.current = false;
    openingSettingsRef.current = null;
    setIsOpen(false);
  }, [profileFingerprint, savedSettings]);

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
    || anomalySettingsDiffer(savedSettings.anomaly, settings.anomaly)
  );
  const commitDraft = useCallback(() => {
    const patch: PublicParameterSettingsPatch = {};
    if (weightMapsDiffer(savedSettings.mainWeights, settings.mainWeights)) {
      patch.mainWeights = settings.mainWeights;
    }
    if (weightMapsDiffer(savedSettings.qualityWeights, settings.qualityWeights)) {
      patch.qualityWeights = settings.qualityWeights;
    }
    if (anomalySettingsDiffer(savedSettings.anomaly, settings.anomaly)) {
      patch.anomaly = settings.anomaly;
    }
    if (!Object.keys(patch).length) {
      return;
    }
    const nextSettings = commitPublicParameterSettings(
      patch,
      deployedDefaults,
      profileFingerprint,
    );
    setSettings(nextSettings);
    setSavedSettings(nextSettings);
  }, [deployedDefaults, profileFingerprint, savedSettings, settings]);

  const acceptAndClose = useCallback(() => {
    commitDraft();
    sessionChangedRef.current = false;
    openingSettingsRef.current = null;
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
          sessionChangedRef.current = false;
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
            <ParameterGroup title="후보 종합점수" description="종목검색 후보 순서의 구성 비중">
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
              <p className="public-parameter-note">이동평균 값은 추세·가격 위치에서만 반영합니다.</p>
            </ParameterGroup>

            <ParameterGroup title="공매도·대차 점수" description="위험점수와 연구용 추천 감점 기준">
              <section className="public-parameter-score-section" aria-labelledby="anomaly-period-weight-title">
                <header>
                  <strong id="anomaly-period-weight-title">1. 거래량 기간</strong>
                  <span>합계 100%</span>
                </header>
                <div className="public-parameter-slider-grid is-three-column">
                  <ParameterSlider
                    label="당일 가중치"
                    detail="당일 공매도 거래량 비중이 기간별 거래량 흐름에서 차지하는 비중입니다."
                    value={settings.anomaly.shortTodayWeight}
                    onChange={(value) => updateDraftAnomalyPeriodWeight("shortTodayWeight", value)}
                  />
                  <ParameterSlider
                    label="5일 평균 가중치"
                    detail="5개 관측이 모두 있을 때 계산한 최근 5거래일 평균이 기간별 거래량 흐름에서 차지하는 비중입니다."
                    value={settings.anomaly.shortFiveDayWeight}
                    onChange={(value) => updateDraftAnomalyPeriodWeight("shortFiveDayWeight", value)}
                  />
                  <ParameterSlider
                    label="20일 평균 가중치"
                    detail="20개 관측이 모두 있을 때 계산한 최근 20거래일 평균이 기간별 거래량 흐름에서 차지하는 비중입니다."
                    value={settings.anomaly.shortTwentyDayWeight}
                    onChange={(value) => updateDraftAnomalyPeriodWeight("shortTwentyDayWeight", value)}
                  />
                </div>
              </section>

              <section className="public-parameter-score-section" aria-labelledby="anomaly-evidence-weight-title">
                <header>
                  <strong id="anomaly-evidence-weight-title">2. 공매도 근거</strong>
                  <span>합계 100%</span>
                </header>
                <div className="public-parameter-slider-grid is-three-column">
                  <ParameterSlider
                    label="거래량 흐름 가중치"
                    detail="당일·5일·20일 거래량 비중을 합친 흐름이 공매도 근거 안에서 차지하는 비중입니다."
                    value={settings.anomaly.shortVolumeFlowWeight}
                    onChange={(value) => updateDraftAnomalyEvidenceWeight("shortVolumeFlowWeight", value)}
                  />
                  <ParameterSlider
                    label="거래대금 비중 가중치"
                    detail="당일 전체 거래대금 중 공매도 거래대금 비율이 공매도 근거 안에서 차지하는 비중입니다."
                    value={settings.anomaly.shortValueRatioWeight}
                    onChange={(value) => updateDraftAnomalyEvidenceWeight("shortValueRatioWeight", value)}
                  />
                  <ParameterSlider
                    label="40일 대비 가중치"
                    detail="키움 REST 관측 40일 평균 대비 내부 계산값의 비중입니다. 공식 KRX 공매도 거래대금 증가배율(공매도 가능일·KRX+NXT 합산)과 동일함을 보장하지 않습니다."
                    value={settings.anomaly.shortValueSpikeWeight}
                    onChange={(value) => updateDraftAnomalyEvidenceWeight("shortValueSpikeWeight", value)}
                  />
                </div>
              </section>

              <section className="public-parameter-score-section" aria-labelledby="anomaly-risk-weight-title">
                <header>
                  <strong id="anomaly-risk-weight-title">3. 최종 위험점수</strong>
                  <span>합계 100%</span>
                </header>
                <div className="public-parameter-slider-grid is-two-column">
                  <ParameterSlider
                    label="공매도 근거 가중치"
                    detail="거래량·거래대금으로 계산한 공매도 근거가 최종 위험점수에서 차지하는 비중입니다."
                    value={settings.anomaly.shortFlowWeight}
                    onChange={(value) => updateDraftAnomalyCompositeWeight("shortFlowWeight", value)}
                  />
                  <ParameterSlider
                    label="대차 변화 가중치"
                    detail="대차잔고 최근 5거래일 변화가 최종 위험점수에서 차지하는 비중입니다. 공매도 압력이 함께 관측될 때만 반영합니다."
                    value={settings.anomaly.loanBalanceWeight}
                    onChange={(value) => updateDraftAnomalyCompositeWeight("loanBalanceWeight", value)}
                  />
                </div>
              </section>

              <section className="public-parameter-score-section" aria-labelledby="anomaly-penalty-title">
                <header>
                  <strong id="anomaly-penalty-title">4. 추천 감점</strong>
                  <span>공개 연구 화면</span>
                </header>
                <div className="public-parameter-slider-grid is-two-column">
                  <ParameterSlider
                    label="최대 감점"
                    detail="위험점수 100일 때 공개 비교점수에서 차감할 최대치입니다. 위험점수 자체는 바꾸지 않습니다."
                    value={settings.anomaly.maxPenalty}
                    min={0}
                    max={10}
                    suffix="점"
                    onChange={(value) => updateDraftAnomalyValue({ maxPenalty: value })}
                  />
                  <ParameterChoice
                    label="위험점수 민감도"
                    detail="빠르게는 같은 관측값을 더 높은 위험점수로, 완만하게는 더 낮은 위험점수로 환산합니다."
                    value={settings.anomaly.riskRangeScale}
                    options={[
                      { label: "빠르게", value: 0.8 },
                      { label: "기본", value: 1 },
                      { label: "완만하게", value: 1.2 },
                    ]}
                    onChange={(value) => updateDraftAnomalyValue({ riskRangeScale: value as 0.8 | 1 | 1.2 })}
                  />
                </div>
              </section>

              <p className="public-parameter-note">이 설정은 이 브라우저의 공개 비교 화면에만 적용되며 실매매 프로필은 바꾸지 않습니다.</p>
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
