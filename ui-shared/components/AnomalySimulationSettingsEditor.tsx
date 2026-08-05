import { formatNumber } from "../utils/formatters";
import {
  updateAnomalyPeriodWeight,
  type AnomalyPeriodWeightKey,
  type PublicAnomalySimulationSettings,
} from "../utils/anomalySimulationSettings";

type AnomalySimulationSettingsEditorProps = {
  settings: PublicAnomalySimulationSettings;
  onChange: (nextValue: Partial<PublicAnomalySimulationSettings>) => void;
  disabled?: boolean;
  idPrefix: string;
};

const PERIOD_CONTROLS: Array<{
  key: AnomalyPeriodWeightKey;
  label: string;
  min: number;
  max: number;
}> = [
  { key: "shortTodayWeight", label: "당일", min: 30, max: 70 },
  { key: "shortFiveDayWeight", label: "최근 5거래일", min: 20, max: 50 },
  { key: "shortTwentyDayWeight", label: "최근 20거래일", min: 10, max: 50 },
];

export function AnomalySimulationSettingsEditor({
  settings,
  onChange,
  disabled = false,
  idPrefix,
}: AnomalySimulationSettingsEditorProps) {
  const loanWeight = 100 - settings.shortFlowWeight;
  const periodTotal = settings.shortTodayWeight + settings.shortFiveDayWeight + settings.shortTwentyDayWeight;

  return (
    <div className="anomaly-policy-settings anomaly-formula-editor">
      <section className="anomaly-formula-section" aria-labelledby={`${idPrefix}-short-title`}>
        <div className="anomaly-formula-section-heading">
          <span>1</span>
          <div>
            <strong id={`${idPrefix}-short-title`}>공매도 설정</strong>
            <small>세 기간의 공매도 거래비중을 합산합니다.</small>
          </div>
        </div>
        <div className="anomaly-period-controls">
          {PERIOD_CONTROLS.map(({ key, label, min, max }) => (
            <label key={key} className="scanner-slider-row">
              <div><strong>{label}</strong><span>{`${settings[key]}%`}</span></div>
              <input
                type="range"
                min={min}
                max={max}
                step="10"
                disabled={disabled}
                value={settings[key]}
                aria-label={`${label} 공매도 중요도`}
                onChange={(event) => onChange(updateAnomalyPeriodWeight(settings, key, Number(event.target.value || 0)))}
              />
            </label>
          ))}
        </div>
        <div className="anomaly-period-total" aria-live="polite">
          <strong>{`합계 ${periodTotal}%`}</strong>
          <span>선택한 기간을 우선하고 다른 기간을 10% 단위로 맞춥니다.</span>
        </div>
      </section>

      <section className="anomaly-formula-section" aria-labelledby={`${idPrefix}-loan-title`}>
        <div className="anomaly-formula-section-heading">
          <span>2</span>
          <div>
            <strong id={`${idPrefix}-loan-title`}>대차 설정</strong>
            <small>현재 수집 계약의 확인값입니다.</small>
          </div>
        </div>
        <dl className="anomaly-fixed-settings">
          <div><dt>대차 기준</dt><dd>최근 5거래일 잔고 변화</dd></div>
          <div><dt>반영 조건</dt><dd>공매도·대차 관찰값 확인 시</dd></div>
        </dl>
        <p className="anomaly-section-note">대차만 높고 공매도 압력이 없으면 단독 감점하지 않습니다.</p>
      </section>

      <section className="anomaly-formula-section" aria-labelledby={`${idPrefix}-result-title`}>
        <div className="anomaly-formula-section-heading">
          <span>3</span>
          <div>
            <strong id={`${idPrefix}-result-title`}>수급 관찰점수·감점</strong>
            <small>두 관찰점수를 합친 뒤 감점 상한을 적용합니다.</small>
          </div>
        </div>
        <div className="anomaly-composite-controls">
          <label className="anomaly-simulation-select-row">
            <strong>공매도 / 대차 반영</strong>
            <select
              disabled={disabled}
              value={settings.shortFlowWeight}
              aria-label="공매도·대차 반영 비중"
              onChange={(event) => onChange({ shortFlowWeight: Number(event.target.value) })}
            >
              {[75, 80, 85, 90].map((value) => <option key={value} value={value}>{`${value}% / ${100 - value}%`}</option>)}
            </select>
          </label>
          <label className="anomaly-simulation-select-row">
            <strong>관찰점수 반응 속도</strong>
            <select
              disabled={disabled}
              value={settings.riskRangeScale}
              aria-label="공매도·대차 관찰점수 반응 속도"
              onChange={(event) => onChange({ riskRangeScale: Number(event.target.value) as 0.8 | 1 | 1.2 })}
            >
              <option value={0.8}>빠르게 반영 · 0.8배</option>
              <option value={1}>기본 · 1.0배</option>
              <option value={1.2}>천천히 반영 · 1.2배</option>
            </select>
          </label>
          <label className="scanner-slider-row anomaly-penalty-control">
            <div><strong>최대 감점</strong><span>{`${formatNumber(settings.maxPenalty, 1)}점`}</span></div>
            <input
              type="range"
              min="0"
              max="10"
              step="1"
              disabled={disabled}
              value={settings.maxPenalty}
              aria-label="공매도·대차 최대 감점"
              aria-valuetext={`${formatNumber(settings.maxPenalty, 1)}점`}
              onChange={(event) => onChange({ maxPenalty: Number(event.target.value || 0) })}
            />
          </label>
        </div>
        <div className="anomaly-formula-preview" aria-live="polite">
          <span>적용 구조</span>
          <strong>{`공매도 관찰 ${settings.shortFlowWeight}% + 대차 관찰 ${loanWeight}% → 수급 관찰점수 0~100 → 최대 -${formatNumber(settings.maxPenalty, 1)}점`}</strong>
        </div>
      </section>
    </div>
  );
}
