import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { PublicInfoHint } from "./PublicInfoHint";
import { CHART_SCORE_HELP, TREND_SCORE_HELP, CHART_STAGE_HELP, CHART_DATA_HELP, LEAD_LAG_SCORE_HELP, QUALITY_SCORE_HELP } from "../utils/publicChartScoreHelp";
import {
  DEFAULT_PUBLIC_PARAMETER_SETTINGS,
  PUBLIC_PARAMETER_SETTINGS_EVENT,
  commitPublicParameterSettings,
  readPublicParameterSettings,
  resetPublicParameterSettings,
  type PublicParameterSettings,
  type PublicParameterSettingsPatch,
} from "../utils/publicParameterSettings";
import type {
  PublicQualityDetailWeights,
  PublicUserScoreWeights,
} from "../types/publicSignals";
import { normalizeWeightMap, rebalanceWeightMap } from "../utils/userScore";

type MainWeightKey = keyof PublicUserScoreWeights;
type QualityWeightKey = keyof PublicQualityDetailWeights;

const MAIN_WEIGHT_CONTROLS: Array<[MainWeightKey, string, string]> = [
  ["chart_type", "차트 점수", CHART_SCORE_HELP],
  ["trend_structure", "추세·가격 위치", TREND_SCORE_HELP],
  ["lead_lag", "선행·후행", LEAD_LAG_SCORE_HELP],
  ["quality", "거래 품질", QUALITY_SCORE_HELP],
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
    <details className="public-parameter-fixed-rule">
      <summary>{label} <small>{status}</small></summary>
      <p>{formula}</p>
      <div>{detail}</div>
    </details>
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
        formula="선행(현재 강도 50% + 과거 선행 50%) · 후행(과거 관계 70% + 현재 반응 30%) 중 유효한 높은 점수"
        status="내부 고정"
        detail={<div className="public-parameter-info-body">
          <p>같은 업종 안에서 먼저 움직인 종목과 1~5거래일 뒤따른 종목의 관계를 비교합니다.</p>
          <p>선행점수와 확인된 후행점수 중 높은 값을 사용합니다. 관계 미확정·표본 부족은 중립 50점입니다.</p>
          <p>이 내부 산식은 과적합을 막기 위해 고정하고, 사용자는 사용자 점수 비중만 조절합니다.</p>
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

function normalizedSettings(value: PublicParameterSettings): PublicParameterSettings {
  return { ...value, mainWeights: normalizeWeightMap(value.mainWeights), qualityWeights: normalizeWeightMap(value.qualityWeights) };
}

export function PublicParameterSettings({ defaults, profileFingerprint }: PublicParameterSettingsProps) {
  const deployedDefaults = defaults ?? DEFAULT_PUBLIC_PARAMETER_SETTINGS;
  const [isOpen, setIsOpen] = useState(false);
  const [settings, setSettings] = useState(() => normalizedSettings(readPublicParameterSettings(deployedDefaults, profileFingerprint)));
  const [savedSettings, setSavedSettings] = useState(settings);
  const [resetPending, setResetPending] = useState(false);
  const rootRef = useRef<HTMLDivElement | null>(null);
  const triggerRef = useRef<HTMLButtonElement | null>(null);
  const draftOpenRef = useRef(false);
  const dirtyRef = useRef(false);
  const hasDraftChanges = resetPending || JSON.stringify(settings) !== JSON.stringify(savedSettings);
  dirtyRef.current = hasDraftChanges;

  useEffect(() => {
    const syncSettings = () => {
      // An external update must not erase an in-progress draft.
      if (draftOpenRef.current && dirtyRef.current) return;
      const next = normalizedSettings(readPublicParameterSettings(deployedDefaults, profileFingerprint));
      setSettings(next); setSavedSettings(next);
    };
    syncSettings();
    window.addEventListener(PUBLIC_PARAMETER_SETTINGS_EVENT, syncSettings);
    window.addEventListener("storage", syncSettings);
    return () => {
      window.removeEventListener(PUBLIC_PARAMETER_SETTINGS_EVENT, syncSettings);
      window.removeEventListener("storage", syncSettings);
    };
  }, [deployedDefaults, profileFingerprint]);

  const close = useCallback(() => {
    draftOpenRef.current = false;
    setIsOpen(false); setResetPending(false);
    triggerRef.current?.focus();
  }, []);
  const discardDraft = useCallback(() => { setSettings(savedSettings); close(); }, [savedSettings, close]);
  const acceptAndClose = () => {
    if (resetPending) resetPublicParameterSettings(deployedDefaults, profileFingerprint);
    const baseline = resetPending ? normalizedSettings(deployedDefaults) : savedSettings;
    const patch: PublicParameterSettingsPatch = {};
    if (JSON.stringify(settings.mainWeights) !== JSON.stringify(baseline.mainWeights)) patch.mainWeights = settings.mainWeights;
    if (JSON.stringify(settings.qualityWeights) !== JSON.stringify(baseline.qualityWeights)) patch.qualityWeights = settings.qualityWeights;
    if (settings.anomaly.maxPenalty !== baseline.anomaly.maxPenalty) patch.anomaly = { maxPenalty: settings.anomaly.maxPenalty };
    if (Object.keys(patch).length) commitPublicParameterSettings(patch, deployedDefaults, profileFingerprint);
    close();
  };
  useEffect(() => {
    if (!isOpen) return;
    const pointer = (event: PointerEvent) => {
      if (!rootRef.current?.contains(event.target as Node) && !(event.target as Element).closest?.(".public-info-tooltip")) discardDraft();
    };
    const key = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !event.defaultPrevented) { event.preventDefault(); discardDraft(); }
    };
    document.addEventListener("pointerdown", pointer);
    document.addEventListener("keydown", key);
    return () => { document.removeEventListener("pointerdown", pointer); document.removeEventListener("keydown", key); };
  }, [isOpen, discardDraft]);

  return <div ref={rootRef} className="public-parameter-settings">
    <button ref={triggerRef} type="button" className="public-parameter-settings-trigger" aria-expanded={isOpen}
      aria-controls="public-parameter-settings-panel" onClick={() => {
        if (isOpen) { discardDraft(); return; }
        const next = normalizedSettings(readPublicParameterSettings(deployedDefaults, profileFingerprint));
        setSettings(next); setSavedSettings(next); setResetPending(false);
        draftOpenRef.current = true; setIsOpen(true);
      }}>기준 설정</button>
    {isOpen && <section id="public-parameter-settings-panel" className="public-parameter-settings-panel" aria-label="공통 기준 설정">
      <div className="public-parameter-settings-heading">
        <div><strong>사용자 점수 설정</strong><p>이 브라우저의 사용자 점수에만 적용됩니다. 서버 추천·실매매는 바뀌지 않습니다.</p></div>
        <button type="button" className="public-parameter-settings-close" onClick={discardDraft}>닫기</button>
      </div>
      <div className="public-parameter-groups">
        <section className="public-parameter-main-weights">
          <h3>사용자 점수 비중 <small>조절 가능 · 합계 100%</small></h3>
          {MAIN_WEIGHT_CONTROLS.map(([key, label, detail]) => <ParameterSlider key={key} label={label} detail={detail}
            value={settings.mainWeights[key]} digits={1} onChange={value => setSettings(current => ({ ...current, mainWeights: rebalanceWeightMap(current.mainWeights, key, value) }))} />)}
          <p className="public-parameter-note">하나를 바꾸면 나머지 비중이 함께 조정됩니다.</p>
        </section>
        <ParameterGroup title="거래 품질 안의 비중" description={`ATR ${settings.qualityWeights.atr.toFixed(1)}% · 거래량 ${settings.qualityWeights.vol_ratio.toFixed(1)}%`}>
          <p className="public-parameter-note">거래 품질 점수를 만드는 두 항목입니다. 이 안에서 합계 100%입니다.</p>
          {QUALITY_WEIGHT_CONTROLS.map(([key, label, detail]) => <ParameterSlider key={key} label={label} detail={detail}
            value={settings.qualityWeights[key]} digits={1} onChange={value => setSettings(current => ({ ...current, qualityWeights: rebalanceWeightMap(current.qualityWeights, key, value) }))} />)}
        </ParameterGroup>
        <ParameterGroup title="공매도·대차 최대 감점" description={`조절 가능 · 최대 ${settings.anomaly.maxPenalty}점`}>
          <ParameterSlider label="최대 감점" detail="위험점수 ÷ 100 × 최대 감점을 사용자 점수에서 뺍니다. 0점이면 감점하지 않습니다."
            value={settings.anomaly.maxPenalty} max={10} suffix="점" onChange={value => setSettings(current => ({ ...current, anomaly: { ...current.anomaly, maxPenalty: value } }))} />
        </ParameterGroup>
        <ParameterGroup title="점수를 계산하는 기준" description="고정 기준 · 확인만 가능">
          {MAIN_WEIGHT_CONTROLS.map(([key]) => <MainFactorFormula key={key} factor={key} settings={settings} />)}
          <ScoreFormula label="공매도 위험 구성" status="비중 고정"
            formula={`거래량 ${settings.anomaly.shortVolumeFlowWeight}% · 거래대금 비중 ${settings.anomaly.shortValueRatioWeight}% · 40일 대비 ${settings.anomaly.shortValueSpikeWeight}%`}
            detail={<><p>{`거래량 흐름: 당일 ${settings.anomaly.shortTodayWeight}% · 5일 ${settings.anomaly.shortFiveDayWeight}% · 20일 ${settings.anomaly.shortTwentyDayWeight}%`}</p>
              <p>{`최종 위험: 공매도 근거 ${settings.anomaly.shortFlowWeight}% · 대차 변화 ${settings.anomaly.loanBalanceWeight}%`}</p>
              <p>자료의 산식 버전에 따라 거래량 흐름만 사용하는 경우가 있습니다. 미관측 항목의 위험 기여는 0이며 자료 충족도를 함께 표시합니다.</p></>} />
          <ScoreFormula label="공매도·대차 감점" formula="위험점수 ÷ 100 × 최대 감점" status="위험 산식 고정"
            detail={<><p>공매도 거래량·거래대금과 대차잔고 변화로 위험점수를 계산합니다. 관측된 항목만 반영합니다.</p>
              <p>대차 증가는 공매도 근거로 확인된 만큼만 반영합니다. 하락확률이나 매도 신호는 아닙니다.</p></>} />
        </ParameterGroup>
      </div>
      <div className="public-parameter-settings-footer">
        <span role="status">{hasDraftChanges ? "설정값 미리보기 · 적용 전" : "현재 적용된 설정"}</span>
        <div className="public-parameter-settings-actions">
          <button type="button" className="public-parameter-settings-reset" onClick={() => { setSettings(normalizedSettings(deployedDefaults)); setResetPending(true); }}>기본값 복원</button>
          <button type="button" className="public-parameter-settings-close" onClick={discardDraft}>취소</button>
          <button type="button" className="public-parameter-settings-apply" disabled={!hasDraftChanges} onClick={acceptAndClose}>적용</button>
        </div>
      </div>
    </section>}
  </div>;
}
