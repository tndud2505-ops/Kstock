import { useEffect, useRef, useState, type ReactNode } from "react";
import { PublicInfoHint } from "./PublicInfoHint";
import {
  DEFAULT_PUBLIC_PARAMETER_SETTINGS,
  PUBLIC_PARAMETER_SETTINGS_EVENT,
  readPublicParameterSettings,
  resetPublicParameterSettings,
  updatePublicParameterSettings,
  type PublicParameterSettings,
} from "../utils/publicParameterSettings";
import type { PublicQualityDetailWeights, PublicUserScoreWeights } from "../types/publicSignals";
import type { PublicAnomalySimulationSettings } from "../utils/anomalySimulationSettings";

type MainWeightKey = keyof PublicUserScoreWeights;
type QualityWeightKey = keyof PublicQualityDetailWeights;

type ParameterScope = {
  short: string;
  label: string;
};

const PARAMETER_SCOPES = {
  scannerSimulation: [
    { short: "S", label: "종목검색" },
    { short: "Y", label: "시뮬레이션" },
  ],
  scannerRsSimulation: [
    { short: "S", label: "종목검색" },
    { short: "R", label: "RS" },
    { short: "Y", label: "시뮬레이션" },
  ],
  scannerAnomalySimulation: [
    { short: "S", label: "종목검색" },
    { short: "A", label: "공매도" },
    { short: "Y", label: "시뮬레이션" },
  ],
} as const satisfies Record<string, readonly ParameterScope[]>;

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

const ANOMALY_PERIOD_CONTROLS: Array<[
  keyof Pick<PublicAnomalySimulationSettings, "shortTodayWeight" | "shortFiveDayWeight" | "shortTwentyDayWeight">,
  string,
  string,
]> = [
  ["shortTodayWeight", "당일", "당일 공매도 관측값을 감점 산식에 반영하는 비중입니다."],
  ["shortFiveDayWeight", "최근 5거래일", "최근 5거래일 공매도 관측값을 감점 산식에 반영하는 비중입니다."],
  ["shortTwentyDayWeight", "최근 20거래일", "최근 20거래일 공매도 관측값을 감점 산식에 반영하는 비중입니다."],
];

const ANOMALY_COMPOSITE_CONTROLS: Array<[
  keyof Pick<PublicAnomalySimulationSettings, "shortFlowWeight" | "loanBalanceWeight">,
  string,
  string,
]> = [
  ["shortFlowWeight", "공매도 흐름", "공매도 흐름과 대차잔고 중 공매도 흐름을 반영하는 비중입니다."],
  ["loanBalanceWeight", "대차잔고", "공매도 흐름과 대차잔고 중 대차잔고를 반영하는 비중입니다."],
];

function ParameterSlider({
  label,
  value,
  detail,
  min = 0,
  max = 100,
  suffix = "%",
  onChange,
}: {
  label: string;
  value: number;
  detail: string;
  min?: number;
  max?: number;
  suffix?: string;
  onChange: (value: number) => void;
}) {
  return (
    <label className="public-parameter-slider">
      <span className="public-parameter-slider-label">
        <PublicInfoHint label={label} detail={detail}>
          <strong>{label}</strong>
        </PublicInfoHint>
        <span>{`${Math.round(value)}${suffix}`}</span>
      </span>
      <input
        type="range"
        min={min}
        max={max}
        step="1"
        value={value}
        aria-label={label}
        onChange={(event) => onChange(Number(event.target.value || 0))}
      />
    </label>
  );
}

function ParameterGroup({
  title,
  description,
  scopes,
  children,
}: {
  title: string;
  description: string;
  scopes: readonly ParameterScope[];
  children: ReactNode;
}) {
  return (
    <details className="public-parameter-group" open>
      <summary>
        <span>
          <strong>{title}</strong>
          <small>{description}</small>
        </span>
        <span className="public-parameter-scope-marks" aria-label={`적용 화면: ${scopes.map((scope) => scope.label).join(", ")}`}>
          {scopes.map((scope) => (
            <span key={scope.short} className="public-parameter-scope-mark" title={scope.label} aria-hidden="true">
              {scope.short}
            </span>
          ))}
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

export function PublicParameterSettings({
  defaults,
  profileFingerprint,
}: PublicParameterSettingsProps) {
  const deployedDefaults = defaults ?? DEFAULT_PUBLIC_PARAMETER_SETTINGS;
  const [isOpen, setIsOpen] = useState(false);
  const [settings, setSettings] = useState<PublicParameterSettings>(() => (
    readPublicParameterSettings(deployedDefaults, profileFingerprint)
  ));
  const rootRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const syncSettings = () => setSettings(
      readPublicParameterSettings(deployedDefaults, profileFingerprint),
    );
    syncSettings();
    window.addEventListener(PUBLIC_PARAMETER_SETTINGS_EVENT, syncSettings);
    window.addEventListener("storage", syncSettings);
    return () => {
      window.removeEventListener(PUBLIC_PARAMETER_SETTINGS_EVENT, syncSettings);
      window.removeEventListener("storage", syncSettings);
    };
  }, [deployedDefaults, profileFingerprint]);

  useEffect(() => {
    if (!isOpen) return undefined;
    const handlePointerDown = (event: PointerEvent) => {
      if (!rootRef.current?.contains(event.target as Node)) setIsOpen(false);
    };
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") setIsOpen(false);
    };
    document.addEventListener("pointerdown", handlePointerDown);
    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("pointerdown", handlePointerDown);
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, [isOpen]);

  const apply = (nextSettings: PublicParameterSettings) => setSettings(nextSettings);

  return (
    <div ref={rootRef} className="public-parameter-settings">
      <button
        type="button"
        className="public-parameter-settings-trigger"
        aria-expanded={isOpen}
        aria-controls="public-parameter-settings-panel"
        onClick={() => setIsOpen((current) => !current)}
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
              <p>관련 화면에 함께 전달됩니다. 원자료가 없으면 현재 표시값을 유지합니다.</p>
            </div>
            <button type="button" className="public-parameter-settings-close" onClick={() => setIsOpen(false)}>
              닫기
            </button>
          </div>

          <div className="public-parameter-groups">
            <ParameterGroup title="후보 종합점수" description="검색·시뮬레이션 후보 순서의 구성 비중" scopes={PARAMETER_SCOPES.scannerSimulation}>
              {MAIN_WEIGHT_CONTROLS.map(([key, label, detail]) => (
                <ParameterSlider
                  key={key}
                  label={label}
                  detail={detail}
                  value={settings.mainWeights[key]}
                  onChange={(value) => apply(updatePublicParameterSettings({ mainWeights: { [key]: value } }, deployedDefaults, profileFingerprint))}
                />
              ))}
            </ParameterGroup>

            <ParameterGroup title="품질 세부 기준" description="품질 점수 안에서의 보조 지표 비중" scopes={PARAMETER_SCOPES.scannerSimulation}>
              {QUALITY_WEIGHT_CONTROLS.map(([key, label, detail]) => (
                <ParameterSlider
                  key={key}
                  label={label}
                  detail={detail}
                  value={settings.qualityWeights[key]}
                  onChange={(value) => apply(updatePublicParameterSettings({ qualityWeights: { [key]: value } }, deployedDefaults, profileFingerprint))}
                />
              ))}
              <p className="public-parameter-note">품질 원자료가 있으면 재계산하고, 없으면 저장된 품질 점수를 유지합니다.</p>
            </ParameterGroup>

            <ParameterGroup title="RS 산식" description="RS 비교점수의 구성 비중" scopes={PARAMETER_SCOPES.scannerRsSimulation}>
              <ParameterSlider
                label="20일 수익률 격차"
                detail="리더 대비 20일 수익률 격차를 RS 비교점수로 환산하는 비중입니다."
                value={settings.rs.gapWeight}
                onChange={(value) => apply(updatePublicParameterSettings({ rs: { gapWeight: value } }, deployedDefaults, profileFingerprint))}
              />
              <ParameterSlider
                label="일간수익률 상관"
                detail="리더와 종목의 일간 수익률 흐름이 함께 움직이는 정도를 반영하는 비중입니다."
                value={settings.rs.similarityWeight}
                onChange={(value) => apply(updatePublicParameterSettings({ rs: { similarityWeight: value } }, deployedDefaults, profileFingerprint))}
              />
              <p className="public-parameter-note">RS 원자료가 있으면 재계산하고, 없으면 저장된 추종점수를 유지합니다.</p>
            </ParameterGroup>

            <ParameterGroup title="공매도·대차 감점" description="연구용 방어적 감점의 구성 비중" scopes={PARAMETER_SCOPES.scannerAnomalySimulation}>
              <div className="public-parameter-subheading">공매도 기간별 반영</div>
              {ANOMALY_PERIOD_CONTROLS.map(([key, label, detail]) => (
                <ParameterSlider
                  key={key}
                  label={label}
                  detail={detail}
                  value={settings.anomaly[key]}
                  onChange={(value) => apply(updatePublicParameterSettings({ anomaly: { [key]: value } }, deployedDefaults, profileFingerprint))}
                />
              ))}
              <div className="public-parameter-subheading">공매도·대차 반영</div>
              {ANOMALY_COMPOSITE_CONTROLS.map(([key, label, detail]) => (
                <ParameterSlider
                  key={key}
                  label={label}
                  detail={detail}
                  value={settings.anomaly[key]}
                  onChange={(value) => apply(updatePublicParameterSettings({ anomaly: { [key]: value } }, deployedDefaults, profileFingerprint))}
                />
              ))}
              <ParameterSlider
                label="최대 감점"
                detail="관측된 공매도·대차 부담을 종합점수에서 차감할 수 있는 최대 범위입니다. 매도 신호나 하락확률이 아닙니다."
                value={settings.anomaly.maxPenalty}
                max={10}
                suffix="점"
                onChange={(value) => apply(updatePublicParameterSettings({ anomaly: { maxPenalty: value } }, deployedDefaults, profileFingerprint))}
              />
              <p className="public-parameter-note">공매도·대차 관측값이 있으면 감점을 적용하고, 없으면 감점하지 않습니다.</p>
            </ParameterGroup>
          </div>

          <div className="public-parameter-settings-footer">
            <span>변경값은 이 브라우저에만 저장됩니다.</span>
            <button type="button" className="public-parameter-settings-reset" onClick={() => apply(resetPublicParameterSettings(deployedDefaults, profileFingerprint))}>
              기본값으로 초기화
            </button>
          </div>
        </section>
      ) : null}
    </div>
  );
}
