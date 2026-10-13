import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { PublicInfoHint } from "./PublicInfoHint";
import { CHART_SCORE_HELP, TREND_SCORE_HELP, CHART_STAGE_HELP, CHART_DATA_HELP } from "../utils/publicChartScoreHelp";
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
import type {
  PublicQualityDetailWeights,
  PublicUserScoreWeights,
} from "../types/publicSignals";
import { rebalanceWeightMap } from "../utils/userScore";

type MainWeightKey = keyof PublicUserScoreWeights;
type QualityWeightKey = keyof PublicQualityDetailWeights;
const PARAMETER_APPLY_DEBOUNCE_MS = 500;

const MAIN_WEIGHT_CONTROLS: Array<[MainWeightKey, string, string]> = [
  ["chart_type", "차트", CHART_SCORE_HELP],
  ["trend_structure", "추세·가격 위치", TREND_SCORE_HELP],
  ["lead_lag", "선행·후행", "업종 안에서 선행주와 후행주의 시차 관계점수 비중입니다."],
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

function ScoreFormula({
  label,
  formula,
  status,
  detail,
}: {
  label: string;
  formula: string;
  status: string;
  detail: ReactNode;
}) {
  return (
    <div className="public-parameter-score-formula">
      <PublicInfoHint label={label} detail={detail}>
        <strong className="public-parameter-info-trigger">{label}</strong>
      </PublicInfoHint>
      <code>{formula}</code>
      <small>{status}</small>
    </div>
  );
}

function MainFactorFormula({
  factor,
  settings,
}: {
  factor: MainWeightKey;
  settings: PublicParameterSettings;
}) {
  if (factor === "lead_lag") {
    return (
      <ScoreFormula
        label="선행·후행 계산 원리"
        formula="선도(현재 강도 50 + 과거 선행 50) · 후행(과거 관계 70 + 현재 반응 30) 중 유효한 높은 점수"
        status="내부 고정"
        detail={<div className="public-parameter-info-body">
          <p>같은 업종 안에서 먼저 움직인 종목과 1~5거래일 뒤따른 종목의 관계를 비교합니다.</p>
          <p>선도점수와 확인된 후행점수 중 높은 값을 사용합니다. 관계 미확정·표본 부족은 중립 50점입니다.</p>
          <p>이 내부 산식은 과적합을 막기 위해 고정하고, 사용자는 최종 종합점수 비중만 조절합니다.</p>
        </div>}
      />
    );
  }
  if (factor === "chart_type") {
    return (
      <ScoreFormula
        label="차트 점수 계산 원리"
        formula="50 + 가장 강한 상승 기여 − 가장 강한 하락 기여"
        status="모양별 자동 계산"
        detail={<div className="public-parameter-info-body">
          <p>{CHART_STAGE_HELP}</p>
          <p>예: W 형성 후보의 적합도 80%·최근성 100%이면 50 + 0.8 × 20 = 66점입니다. 같은 모양도 확인 단계에 따라 달라집니다.</p>
          <p>{CHART_DATA_HELP}</p>
        </div>}
      />
    );
  }
  if (factor === "trend_structure") {
    return (
      <ScoreFormula
        label="추세·가격 위치 계산 원리"
        formula="50 + 추세 기여(±30) + 지지·저항 반응(±20)"
        status="내부 고정"
        detail={<div className="public-parameter-info-body">
          <p>확정 고점 3개·저점 3개가 함께 높아지거나 낮아지는지 검사합니다. 변동폭(14일 Wilder ATR) 대비 강도와 최근성을 반영합니다.</p>
          <p>지지·저항 접촉 후 다른 봉의 반등·반락을 확인해야 기여합니다. 역할 전환은 종가 돌파, 이후 재접촉, 반응 확인 순서입니다.</p>
          <p>같은 방향의 추세·반응은 각각 가장 강한 근거만 사용합니다. 기준 가격대에서 3ATR 이상 멀어진 반응의 기여는 0입니다.</p>
        </div>}
      />
    );
  }
  return (
    <ScoreFormula
      label="거래 품질 계산 원리"
      formula={`ATR ${Math.round(settings.qualityWeights.atr)}% + 거래량 ${Math.round(settings.qualityWeights.vol_ratio)}%`}
      status="구성비 조절"
      detail={<div className="public-parameter-info-body">
        <p>14일 ATR은 0%에 가까울수록 높고 3%에서 0점이 됩니다.</p>
        <p>거래량 비율은 평소의 1.2배에서 가장 높고, 0.5~3배 밖은 0점입니다.</p>
        <p>이동평균 기울기와 이격은 이 점수에 포함하지 않습니다. 차트·추세 점수는 별도의 모양과 가격대 반응으로 계산합니다.</p>
      </div>}
    />
  );
}

function ParameterGroup({
  title,
  description,
  children,
  open = false,
}: {
  title: string;
  description: string;
  children: ReactNode;
  open?: boolean;
}) {
  return (
    <details className="public-parameter-group" open={open || undefined}>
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
  return left.maxPenalty !== right.maxPenalty;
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
    savedSettings.scoreBasis !== settings.scoreBasis ||
    weightMapsDiffer(savedSettings.mainWeights, settings.mainWeights)
    || weightMapsDiffer(savedSettings.qualityWeights, settings.qualityWeights)
    || weightMapsDiffer(savedSettings.chartTypeScores, settings.chartTypeScores)
    || anomalySettingsDiffer(savedSettings.anomaly, settings.anomaly)
  );
  const commitDraft = useCallback(() => {
    const patch: PublicParameterSettingsPatch = {};
    if (savedSettings.scoreBasis !== settings.scoreBasis) patch.scoreBasis = settings.scoreBasis;
    if (weightMapsDiffer(savedSettings.mainWeights, settings.mainWeights)) {
      patch.mainWeights = settings.mainWeights;
    }
    if (weightMapsDiffer(savedSettings.qualityWeights, settings.qualityWeights)) {
      patch.qualityWeights = settings.qualityWeights;
    }
    if (weightMapsDiffer(savedSettings.chartTypeScores, settings.chartTypeScores)) {
      patch.chartTypeScores = settings.chartTypeScores;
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
              <p>이 브라우저에서 선택한 기준과 가중치로 공개 점수를 비교합니다. 서버 추천·실매매에는 적용되지 않습니다.</p>
            </div>
            <button type="button" className="public-parameter-settings-close" onClick={acceptAndClose}>
              닫기
            </button>
          </div>

          <div className="public-parameter-groups">
            <p className="public-parameter-note">차트, 추세·가격 위치, 선행·후행, 품질의 네 점수 비중은 합계 100%로 자동 조정됩니다. 공매도·대차는 별도 감점입니다.</p>
            {MAIN_WEIGHT_CONTROLS.map(([key, label, detail]) => (
              <ParameterGroup key={key} title={label} description={`종합점수 반영 비중 ${Math.round(settings.mainWeights[key])}% · 계산 기준`}>
                <section className="public-parameter-score-section">
                  <ParameterSlider
                    label={label}
                    detail={detail}
                    value={settings.mainWeights[key]}
                    onChange={(value) => updateDraftMainWeight(key, value)}
                  />
                  <MainFactorFormula factor={key} settings={settings} />
                </section>
              </ParameterGroup>
            ))}

            <ParameterGroup title="공매도·대차" description={`종합점수에서 최대 ${settings.anomaly.maxPenalty}점 감점 · 계산 기준`}>
              <ScoreFormula
                label="1. 거래량 기간"
                formula={`당일 ${Math.round(settings.anomaly.shortTodayWeight)}% + 5일 ${Math.round(settings.anomaly.shortFiveDayWeight)}% + 20일 ${Math.round(settings.anomaly.shortTwentyDayWeight)}%`}
                status="내부 고정"
                detail="각 기간의 공매도 거래량 비중은 10%까지 위험 0점, 40%에서 위험 100점으로 선형 환산합니다."
              />
              <ScoreFormula
                label="2. 공매도 근거"
                formula={`거래량 ${Math.round(settings.anomaly.shortVolumeFlowWeight)}% + 거래대금 비중 ${Math.round(settings.anomaly.shortValueRatioWeight)}% + 40일 대비 ${Math.round(settings.anomaly.shortValueSpikeWeight)}%`}
                status="내부 고정"
                detail={<div className="public-parameter-info-body">
                  <p>거래대금 비중은 10~40%, 40일 평균 대비 거래대금은 2~6배 구간을 위험 0~100점으로 바꿉니다.</p>
                  <p>공매도 체결 흐름을 비교하는 방어 지표이며 하락 확률이나 매도 신호가 아닙니다.</p>
                </div>}
              />
              <ScoreFormula
                label="3. 최종 위험점수"
                formula={`공매도 근거 ${Math.round(settings.anomaly.shortFlowWeight)}% + 대차 변화 ${Math.round(settings.anomaly.loanBalanceWeight)}%`}
                status="내부 고정"
                detail={<div className="public-parameter-info-body">
                  <p>대차잔고 5일 증가는 10%부터 위험이 커지고 50%에서 100점입니다.</p>
                  <p>대차만 증가해서 감점되지 않으며, 공매도 근거점수로 다시 확인된 만큼만 반영합니다.</p>
                </div>}
              />
              <ParameterSlider
                label="공개 비교 최대 감점"
                detail="위험점수 100일 때 공개 비교점수에서 차감할 최대치입니다. 감점은 위험점수 ÷ 100 × 최대 감점으로 계산합니다."
                value={settings.anomaly.maxPenalty}
                min={0}
                max={10}
                suffix="점"
                onChange={(value) => updateDraftAnomalyValue({ maxPenalty: value })}
              />
              <p className="public-parameter-note">실매매 공매도·대차 감점은 현재 0점으로 봉인되어 있습니다. 이 값은 브라우저 공개 비교에만 적용됩니다.</p>
            </ParameterGroup>
            <ParameterGroup title="품질" description={`종합점수 반영 비중 ${Math.round(settings.mainWeights.quality)}% · ATR·거래량 구성`}>
              <ParameterSlider
                label="거래 품질"
                detail="ATR과 거래량 안정성 점수의 종합점수 반영 비중입니다."
                value={settings.mainWeights.quality}
                onChange={(value) => updateDraftMainWeight("quality", value)}
              />
              <MainFactorFormula factor="quality" settings={settings} />
              <p className="public-parameter-note">품질 내부의 ATR·거래량 비중은 별도로 합계 100%입니다.</p>
              {QUALITY_WEIGHT_CONTROLS.map(([key, label, detail]) => (
                <ParameterSlider
                  key={key}
                  label={label}
                  detail={detail}
                  value={settings.qualityWeights[key]}
                  onChange={(value) => updateDraftQualityWeight(key, value)}
                />
              ))}
              <ScoreFormula
                label="ATR 점수 구간"
                formula="0%에 가까울수록 100점 → 3%에서 0점"
                status="구간 고정"
                detail="0보다 크고 3%보다 작은 ATR만 사용합니다. 점수는 (1 - ATR ÷ 3) × 100입니다."
              />
              <ScoreFormula
                label="거래량 점수 구간"
                formula="평소의 1.2배가 100점 · 0.5~3배 밖은 0점"
                status="구간 고정"
                detail="1.2배에서 멀어질수록 점수가 선형으로 낮아집니다. 이동평균 값은 여기에 포함하지 않습니다."
              />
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
