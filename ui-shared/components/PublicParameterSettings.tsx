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
import type {
  PublicChartTypeScores,
  PublicQualityDetailWeights,
  PublicUserScoreWeights,
} from "../types/publicSignals";
import { normalizeChartTypeScores, rebalanceWeightMap } from "../utils/userScore";

type MainWeightKey = keyof PublicUserScoreWeights;
type QualityWeightKey = keyof PublicQualityDetailWeights;
type ChartTypeKey = keyof PublicChartTypeScores;
const PARAMETER_APPLY_DEBOUNCE_MS = 500;

const MAIN_WEIGHT_CONTROLS: Array<[MainWeightKey, string, string]> = [
  ["lead_lag", "선행·후행", "업종 안에서 선행주와 후행주의 시차 관계점수 비중입니다."],
  ["chart_type", "차트 유형", "분류된 차트 유형 자체의 점수 비중입니다."],
  ["trend_structure", "추세·가격 위치", "20·60일선 전일 대비 변화율과 이격, 눌림·반등 위치의 점수 비중입니다."],
  ["quality", "거래 품질", "ATR과 거래량 안정성 점수의 비중입니다."],
];

const QUALITY_WEIGHT_CONTROLS: Array<[QualityWeightKey, string, string]> = [
  ["atr", "변동성(ATR)", "최근 변동성이 낮을수록 안정성 점수에 유리하게 반영합니다."],
  ["vol_ratio", "거래량 비율", "최근 거래량이 평소와 얼마나 다른지 품질 점수에 반영합니다."],
];

const CHART_TYPE_CONTROLS: Array<[
  Exclude<ChartTypeKey, "NONE">,
  string,
  string,
  number,
  number,
]> = [
  ["TIGHT_BASE", "박스권 수렴", "가격 범위가 좁아지며 에너지가 모이는 유형입니다.", 60, 100],
  ["BREAKOUT_READY", "돌파 준비", "주요 저항선 가까이에서 돌파를 준비하는 유형입니다.", 60, 100],
  ["EARLY_TURN", "초기 반전", "약세 이후 이동평균과 가격이 회복되기 시작한 유형입니다.", 60, 100],
  ["UP_CHANNEL", "상승 채널", "상승 추세 안에서 고점과 저점이 함께 높아지는 유형입니다.", 60, 100],
  ["WEAK_MIXED", "혼조·약세", "방향성이 약하거나 약세 신호가 섞인 유형입니다. 기본값은 가점 없음입니다.", 0, 40],
  ["EXTENDED", "과열·이격", "가격이 이동평균에서 지나치게 멀어진 유형입니다. 기본값은 가점 없음입니다.", 0, 20],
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
        label="차트 유형 계산 원리"
        formula="분류된 유형 1개 × 아래 유형별 설정 점수"
        status="점수표 조절"
        detail={<div className="public-parameter-info-body">
          <p>차트 분류가 완료된 뒤 해당 유형에 매긴 점수를 그대로 사용합니다.</p>
          <p>예: 박스권 수렴 90점이면 차트 유형점수는 90점입니다. 여러 유형을 더하지 않습니다.</p>
          <p>혼조·약세, 과열·이격, 해당 없음은 기본 가점 0점입니다.</p>
        </div>}
      />
    );
  }
  if (factor === "trend_structure") {
    return (
      <ScoreFormula
        label="추세·가격 위치 계산 원리"
        formula="추세 방향 47% + 가격 위치 27% + 눌림·반등 26%"
        status="내부 고정"
        detail={<div className="public-parameter-info-body">
          <p>추세 방향은 20일선 기울기 22와 60일선 기울기 13으로 계산합니다. 일간 기울기 +0.20%, +0.12%에서 각각 최고점입니다.</p>
          <p>가격 위치는 20일선 이격 12와 60일선 이격 8입니다. 20일선은 +1.5% 부근이 가장 유리합니다.</p>
          <p>눌림은 20일 고점 대비 3~15%, 반등은 20일 저점 대비 5~15% 구간을 사용합니다. 전체는 관측된 요소 가중합을 100점으로 환산합니다.</p>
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
        <p>이동평균 기울기와 이격은 거래 품질이 아니라 추세·가격 위치에서만 반영합니다.</p>
      </div>}
    />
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

  const updateDraftChartTypeScore = (key: ChartTypeKey, value: number) => {
    markSessionChanged();
    setSettings((current) => ({
      ...current,
      chartTypeScores: normalizeChartTypeScores({
        ...current.chartTypeScores,
        [key]: value,
      }),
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
    || weightMapsDiffer(savedSettings.chartTypeScores, settings.chartTypeScores)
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
              <p>실제 추천과 같은 계산 원리를 보여줍니다. 이 브라우저에서 바꾼 값은 공개 비교점수에만 적용됩니다.</p>
            </div>
            <button type="button" className="public-parameter-settings-close" onClick={acceptAndClose}>
              닫기
            </button>
          </div>

          <div className="public-parameter-groups">
            <ParameterGroup title="후보 종합점수" description="네 항목 합계는 100%로 자동 조정">
              {MAIN_WEIGHT_CONTROLS.map(([key, label, detail]) => (
                <section key={key} className="public-parameter-score-section">
                  <ParameterSlider
                    label={label}
                    detail={detail}
                    value={settings.mainWeights[key]}
                    onChange={(value) => updateDraftMainWeight(key, value)}
                  />
                  <MainFactorFormula factor={key} settings={settings} />
                </section>
              ))}
            </ParameterGroup>

            <ParameterGroup title="차트 유형 점수표" description="분류된 유형별 독립 점수">
              <p className="public-parameter-score-status">각 점수는 서로 더해 100이 되는 가중치가 아닙니다. 종목에 붙은 유형 하나의 점수입니다.</p>
              <div className="public-parameter-slider-grid is-two-column">
                {CHART_TYPE_CONTROLS.map(([key, label, detail, min, max]) => (
                  <ParameterSlider
                    key={key}
                    label={`${label} (${key})`}
                    detail={detail}
                    value={settings.chartTypeScores[key]}
                    min={min}
                    max={max}
                    suffix="점"
                    onChange={(value) => updateDraftChartTypeScore(key, value)}
                  />
                ))}
              </div>
              <ScoreFormula
                label="해당 없음 (NONE)"
                formula="분류할 수 없는 차트는 0점"
                status="0점 고정"
                detail="분류 근거가 없는 종목에 임의의 차트 가점을 주지 않습니다."
              />
            </ParameterGroup>

            <ParameterGroup title="품질 세부 기준" description="ATR·거래량 합계는 100%로 자동 조정">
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

            <ParameterGroup title="공매도·대차 감점" description="고정 위험산식과 공개 비교 최대 감점">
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
