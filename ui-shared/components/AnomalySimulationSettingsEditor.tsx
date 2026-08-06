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
  { key: "shortTodayWeight", label: "당일", min: 0, max: 100 },
  { key: "shortFiveDayWeight", label: "최근 5거래일", min: 0, max: 100 },
  { key: "shortTwentyDayWeight", label: "최근 20거래일", min: 0, max: 100 },
];

const COMPOSITE_CONTROLS: Array<{
  key: "shortFlowWeight" | "loanBalanceWeight";
  label: string;
  min: number;
  max: number;
}> = [
  { key: "shortFlowWeight", label: "공매도 반영", min: 0, max: 100 },
  { key: "loanBalanceWeight", label: "대차 반영", min: 0, max: 100 },
];

export function AnomalySimulationSettingsEditor({
  settings,
  onChange,
  disabled = false,
  idPrefix,
}: AnomalySimulationSettingsEditorProps) {
  return (
    <div className="anomaly-policy-settings anomaly-formula-editor">
      <section className="anomaly-formula-section" aria-labelledby={`${idPrefix}-short-title`}>
        <div className="anomaly-formula-section-heading">
          <span>1</span>
          <div>
            <strong id={`${idPrefix}-short-title`}>공매도 기간별 반영 비중</strong>
          </div>
        </div>
        <div className="anomaly-period-controls">
          {PERIOD_CONTROLS.map(({ key, label, min, max }) => (
            <label key={key} className="scanner-slider-row">
              <div>
                <strong>{label}</strong>
                <span>{`${settings[key]}%`}</span>
              </div>
              <input
                type="range"
                min={min}
                max={max}
                step="1"
                disabled={disabled}
                value={settings[key]}
                aria-label={`${label} 공매도 중요도`}
                onChange={(event) => onChange(updateAnomalyPeriodWeight(settings, key, Number(event.target.value || 0)))}
              />
            </label>
          ))}
        </div>
      </section>

      <section className="anomaly-formula-section" aria-labelledby={`${idPrefix}-result-title`}>
        <div className="anomaly-formula-section-heading">
          <span>2</span>
          <div>
            <strong id={`${idPrefix}-result-title`}>공매도·대차 감점 설정</strong>
          </div>
        </div>
        <div className="anomaly-composite-controls">
          <div className="anomaly-period-controls anomaly-composite-weight-controls">
            {COMPOSITE_CONTROLS.map(({ key, label, min, max }) => (
            <label key={key} className="scanner-slider-row">
              <div>
                <strong>{label}</strong>
                  <span>{`${settings[key]}%`}</span>
                </div>
                <input
                  type="range"
                  min={min}
                  max={max}
                  step="1"
                  disabled={disabled}
                  value={settings[key]}
                  aria-label={`${label} 중요도`}
                  onChange={(event) => onChange({ [key]: Number(event.target.value || 0) })}
                />
              </label>
            ))}
          </div>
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
      </section>
    </div>
  );
}
