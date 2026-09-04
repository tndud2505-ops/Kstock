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
  ["rs", "RS", "RS 비교점수가 후보 종합점수에서 차지하는 비중입니다."],
  ["chart", "차트", "차트 유형 점수가 후보 종합점수에서 차지하는 비중입니다."],
  ["quality", "품질", "변동성·이동평균 간격·거래량으로 본 품질 점수의 비중입니다."],
];

const QUALITY_WEIGHT_CONTROLS: Array<[QualityWeightKey, string, string]> = [
  ["atr", "변동성(ATR)", "최근 변동성이 낮을수록 안정성 점수에 유리하게 반영합니다."],
  ["gap20", "20일선 간격", "현재 가격과 20일선의 간격을 품질 점수에 반영합니다."],
  ["gap60", "60일선 간격", "현재 가격과 60일선의 간격을 품질 점수에 반영합니다."],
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
  );
  const usesCustomAnomalySettings = anomalySettingsDiffer(
    deployedDefaults.anomaly,
    settings.anomaly,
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

            <ParameterGroup title="RS 산식" description="RS 비교점수의 구성 비중">
              <ParameterSlider
                label="20일 수익률 격차"
                detail="리더 대비 20일 수익률 격차를 RS 비교점수로 환산하는 비중입니다."
                value={settings.rs.gapWeight}
                onChange={(value) => updateDraftRsWeight("gapWeight", value)}
              />
              <ParameterSlider
                label="일간수익률 상관"
                detail="리더와 종목의 일간 수익률 흐름이 함께 움직이는 정도를 반영하는 비중입니다."
                value={settings.rs.similarityWeight}
                onChange={(value) => updateDraftRsWeight("similarityWeight", value)}
              />
              <p className="public-parameter-note">RS 원자료가 있으면 재계산하고, 없으면 저장된 추종점수를 유지합니다.</p>
            </ParameterGroup>

            <ParameterGroup title="공매도·대차 점수" description="위험점수와 연구용 추천 감점 기준">
              <div className="public-parameter-score-flow" aria-label="공매도·대차 점수 반영 순서">
                <span>관측값</span><i aria-hidden="true">→</i>
                <span>위험점수 0~100</span><i aria-hidden="true">→</i>
                <span>{`추천 감점 0~${settings.anomaly.maxPenalty.toFixed(0)}점`}</span>
              </div>
              <div className="public-parameter-score-formula">
                <strong>설정 반영</strong>
                <p>비중과 민감도는 위험점수를 바꾸고, 최대 감점은 그 점수를 추천 감점으로 환산합니다.</p>
                <code>{`위험점수 × ${settings.anomaly.maxPenalty.toFixed(0)} ÷ 100 = 추천 감점`}</code>
                <small>{`예: 위험점수 50.0이면 -${(settings.anomaly.maxPenalty / 2).toFixed(1)}점`}</small>
              </div>
              <p className="public-parameter-score-status">{`현재: ${usesCustomAnomalySettings ? "내 설정" : "배포 기본값"} · 이 브라우저에 저장 · 공매도 표·종목검색·상세차트·지원 시뮬레이션에 반영`}</p>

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

              <p className="public-parameter-boundaries">{`민감도 기준 · 거래량·거래대금 비중 10%→${(10 + 30 * settings.anomaly.riskRangeScale).toFixed(0)}% · 40일 대비 2배→${(2 + 4 * settings.anomaly.riskRangeScale).toFixed(1)}배 · 대차 +10%→+${(10 + 40 * settings.anomaly.riskRangeScale).toFixed(0)}% 구간에서 위험점수 0→100으로 반영`}</p>
              <p className="public-parameter-note">공개 비교·연구 화면에만 적용합니다. 실매매·주문에는 적용하지 않습니다.</p>
              <p className="public-parameter-note">미관측 값은 0으로 보지 않고 산출 가능한 점수 범위를 줄입니다. 순보유잔고 비중·과열종목 지정은 현재 미수집이며 점수에 반영하지 않습니다.</p>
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
