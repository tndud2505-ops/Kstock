import type { ReactNode } from "react";
import type {
  PublicAnomalySummary,
  PublicLoanPressureRow,
  PublicShortPressureRow,
} from "../types/publicAnomaly";
import { formatDateTime, formatInteger, formatNumber } from "../utils/formatters";

const LABEL_META_AS_OF = "\uAE30\uC900\uC77C";
const LABEL_META_COLLECTED = "\uC218\uC9D1 \uC2DC\uAC01";
const LABEL_META_FRESHNESS = "\uB370\uC774\uD130 \uC0C1\uD0DC";
const LABEL_META_SCOPE = "\uC218\uC9D1 \uBC94\uC704";
const LABEL_SCOPE_FORMAT = "{collected}/{universe} \u00B7 \uC81C\uC678 {excluded}";
const LABEL_POLICY_READ_ONLY = "\uC77D\uAE30 \uC804\uC6A9";
const LABEL_LOADING_TITLE = "\uACF5\uB9E4\uB3C4 \uC694\uC57D\uC744 \uBD88\uB7EC\uC624\uB294 \uC911\uC785\uB2C8\uB2E4.";
const LABEL_LOADING_BODY = "\uB300\uCC28\uC794\uACE0\uC640 \uACF5\uB9E4\uB3C4 \uAC70\uB798 \uD750\uB984\uC744 \uC815\uB9AC\uD558\uACE0 \uC788\uC2B5\uB2C8\uB2E4.";
const LABEL_EMPTY_TITLE = "\uC774 \uAE30\uC900\uC77C\uC5D0\uB294 \uD45C\uC2DC\uD560 \uACF5\uB9E4\uB3C4 \uD56D\uBAA9\uC774 \uC5C6\uC2B5\uB2C8\uB2E4.";
const LABEL_EMPTY_BODY = "\uB300\uCC28\uC794\uACE0\uC640 \uACF5\uB9E4\uB3C4 \uAC70\uB798 \uAE30\uC900\uC744 \uCDA9\uC871\uD55C \uD56D\uBAA9\uC774 \uC5C6\uC2B5\uB2C8\uB2E4.";
const LABEL_ERROR_TITLE = "\uACF5\uB9E4\uB3C4 \uC694\uC57D\uC744 \uBD88\uB7EC\uC624\uC9C0 \uBABB\uD588\uC2B5\uB2C8\uB2E4.";
const LABEL_LOAN_TITLE = "\uB300\uCC28\uC794\uACE0";
const LABEL_LOAN_COPY = "\uC794\uACE0\uC640 5\uC77C \uBCC0\uD654, \uC0C1\uD658 \uC218\uB7C9\uC744 \uD45C\uC2DC\uD569\uB2C8\uB2E4.";
const LABEL_SHORT_TITLE = "\uACF5\uB9E4\uB3C4 \uAC70\uB798";
const LABEL_SHORT_COPY = "\uAC70\uB798\uB7C9\uACFC \uAC70\uB798\uBE44\uC911\uC744 \uD45C\uC2DC\uD569\uB2C8\uB2E4.";
const LABEL_SECTION_EMPTY = "\uD45C\uC2DC\uD560 \uD56D\uBAA9\uC774 \uC5C6\uC2B5\uB2C8\uB2E4.";
const LABEL_LOAN_BALANCE = "\uB300\uCC28\uC794\uACE0";
const LABEL_LOAN_5D = "\uC794\uACE0 5D";
const LABEL_LOAN_REPAY = "\uC0C1\uD658 \uC218\uB7C9";
const LABEL_PRICE_5D = "\uC8FC\uAC00 5D";
const LABEL_SHORT_QTY = "\uACF5\uB9E4\uB3C4 \uAC70\uB798\uB7C9";
const LABEL_SHORT_TRADE = "\uACF5\uB9E4\uB3C4 \uBE44\uC911";
const LABEL_VOLUME = "\uAC70\uB798\uBC30\uC218";
const TOKEN_PRESSURE = "\uC555\uBC15";
const TOKEN_INCREASE = "\uC99D\uAC00";
const TOKEN_BUILD = "\uC313";
const TOKEN_REPAY = "\uC0C1\uD658";
const UNSUPPORTED_SUMMARY_TOKENS = [
  "\uC20F\uCEE4\uBC84",
  "\uC794\uACE0\uC728",
  "\uACF5\uB9E4\uB3C4 \uC794\uACE0",
  "\uB274\uC2A4",
];

function hasNumber(value: unknown): value is number {
  return typeof value === "number" && Number.isFinite(value);
}

function formatSignedPercent(value: number) {
  const sign = value > 0 ? "+" : "";
  return `${sign}${formatNumber(value)}%`;
}

function formatPercent(value: number) {
  return `${formatNumber(value)}%`;
}

function toneClass(status: string) {
  if (status.includes(TOKEN_PRESSURE)) return "is-danger";
  if (status.includes(TOKEN_INCREASE) || status.includes(TOKEN_BUILD)) return "is-warning";
  if (status.includes(TOKEN_REPAY)) return "is-positive";
  return "is-neutral";
}

function formatAsOfDate(value?: string | null) {
  if (!value) return null;
  if (/^\d{4}-\d{2}-\d{2}$/.test(value)) {
    return value.replace(/-/g, ".");
  }
  return value;
}

function buildScopeLabel(summary?: PublicAnomalySummary | null) {
  const snapshot = summary?.snapshot;
  if (
    !snapshot ||
    !hasNumber(snapshot.collected_count) ||
    !hasNumber(snapshot.universe_count) ||
    !hasNumber(snapshot.excluded_count)
  ) {
    return null;
  }
  return LABEL_SCOPE_FORMAT
    .replace("{collected}", formatInteger(snapshot.collected_count))
    .replace("{universe}", formatInteger(snapshot.universe_count))
    .replace("{excluded}", formatInteger(snapshot.excluded_count));
}

function buildSourceLabel(summary?: PublicAnomalySummary | null) {
  const snapshot = summary?.snapshot;
  if (!snapshot) return null;
  const apiIds = Array.isArray(snapshot.source_api_ids) ? snapshot.source_api_ids.filter(Boolean) : [];
  const source = snapshot.source === "kiwoom_rest" ? "Kiwoom REST" : snapshot.source;
  return [source, ...apiIds].filter(Boolean).join(" \u00B7 ") || null;
}

function freshnessLabel(value?: string | null) {
  if (!value) return null;
  if (value === "fresh") return "\uCD5C\uC2E0";
  if (value === "partial") return "\uBD80\uBD84 \uC218\uC9D1";
  if (value === "stale") return "\uC9C0\uC5F0";
  if (value === "empty") return "\uB370\uC774\uD130 \uC5C6\uC74C";
  return value;
}

function safeSummaryLine(value?: string | null) {
  const text = value?.trim();
  if (!text || UNSUPPORTED_SUMMARY_TOKENS.some((token) => text.includes(token))) return null;
  return text;
}

function Metric({
  label,
  value,
  formatter,
}: {
  label: string;
  value?: number | null;
  formatter: (value: number) => string;
}) {
  if (!hasNumber(value)) return null;
  return (
    <div>
      <dt>{label}</dt>
      <dd>{formatter(value)}</dd>
    </div>
  );
}

function SectionEmpty() {
  return (
    <div className="anomaly-section-empty">
      <span>{LABEL_SECTION_EMPTY}</span>
    </div>
  );
}

function Feedback({
  title,
  description,
  tone,
}: {
  title: string;
  description: string;
  tone: "loading" | "error" | "empty";
}) {
  return (
    <div
      className={`anomaly-feedback is-${tone}`}
      role={tone === "error" ? "alert" : "status"}
      aria-live={tone === "error" ? "assertive" : "polite"}
    >
      <strong>{title}</strong>
      <p>{description}</p>
    </div>
  );
}

function LoadingSkeleton() {
  return (
    <div className="anomaly-loading-grid" aria-hidden="true">
      {Array.from({ length: 2 }).map((_, index) => (
        <div key={index} className="anomaly-loading-section">
          <div className="anomaly-loading-head" />
          <div className="anomaly-loading-row" />
          <div className="anomaly-loading-row is-short" />
          <div className="anomaly-loading-row" />
        </div>
      ))}
    </div>
  );
}

function StockLink({
  to,
  className,
  renderLink,
  children,
}: {
  to: string;
  className: string;
  renderLink: (props: { to: string; className: string; children: ReactNode }) => ReactNode;
  children: ReactNode;
}) {
  return <>{renderLink({ to, className, children })}</>;
}

function LoanRow({
  row,
  renderLink,
}: {
  row: PublicLoanPressureRow;
  renderLink: (props: { to: string; className: string; children: ReactNode }) => ReactNode;
}) {
  const summaryLine = safeSummaryLine(row.summary_line);
  return (
    <StockLink className="anomaly-hub-row" to={`/stocks/${row.code}`} renderLink={renderLink}>
      <div className="anomaly-hub-main">
        <div className="anomaly-hub-title">
          <strong>{row.name}</strong>
          <span>{row.code}</span>
        </div>
        {summaryLine ? <p>{summaryLine}</p> : null}
      </div>
      <div className="anomaly-hub-side">
        <span className={`anomaly-hub-status ${toneClass(row.status)}`}>{row.status}</span>
        <dl className="anomaly-hub-metrics">
          <Metric label={LABEL_LOAN_BALANCE} value={row.loan_balance} formatter={formatInteger} />
          <Metric label={LABEL_LOAN_5D} value={row.loan_change_5d_pct} formatter={formatSignedPercent} />
          <Metric label={LABEL_LOAN_REPAY} value={row.loan_repayment_qty} formatter={formatInteger} />
          <Metric label={LABEL_PRICE_5D} value={row.price_change_5d_pct} formatter={formatSignedPercent} />
        </dl>
      </div>
    </StockLink>
  );
}

function ShortRow({
  row,
  renderLink,
}: {
  row: PublicShortPressureRow;
  renderLink: (props: { to: string; className: string; children: ReactNode }) => ReactNode;
}) {
  const summaryLine = safeSummaryLine(row.summary_line);
  return (
    <StockLink className="anomaly-hub-row" to={`/stocks/${row.code}`} renderLink={renderLink}>
      <div className="anomaly-hub-main">
        <div className="anomaly-hub-title">
          <strong>{row.name}</strong>
          <span>{row.code}</span>
        </div>
        {summaryLine ? <p>{summaryLine}</p> : null}
      </div>
      <div className="anomaly-hub-side">
        <span className={`anomaly-hub-status ${toneClass(row.status)}`}>{row.status}</span>
        <dl className="anomaly-hub-metrics">
          <Metric label={LABEL_SHORT_QTY} value={row.short_trade_qty} formatter={formatInteger} />
          <Metric label={LABEL_SHORT_TRADE} value={row.short_trade_ratio} formatter={formatPercent} />
          <Metric label={LABEL_VOLUME} value={row.volume_ratio} formatter={(value) => `${formatNumber(value)}x`} />
          <Metric label={LABEL_PRICE_5D} value={row.price_change_5d_pct} formatter={formatSignedPercent} />
        </dl>
      </div>
    </StockLink>
  );
}

function SectionBlock({
  title,
  description,
  count,
  children,
}: {
  title: string;
  description: string;
  count: number;
  children: ReactNode;
}) {
  return (
    <section className="anomaly-hub-section">
      <div className="anomaly-hub-section-head">
        <div>
          <h2>{title}</h2>
          <p>{description}</p>
        </div>
        <span>{count}</span>
      </div>
      {children}
    </section>
  );
}

export function PublicAnomalyWorkspace({
  summary,
  isLoading = false,
  isError = false,
  errorDescription,
  deliveryLabel,
  deliveryDescription,
  renderStockLink,
}: {
  summary?: PublicAnomalySummary | null;
  isLoading?: boolean;
  isError?: boolean;
  errorDescription: string;
  deliveryLabel: string;
  deliveryDescription: string;
  renderStockLink: (props: { to: string; className: string; children: ReactNode }) => ReactNode;
}) {
  const snapshot = summary?.snapshot;
  const loanRows = summary?.loan_pressure || [];
  const shortRows = summary?.short_pressure || [];
  const hasRows = loanRows.length > 0 || shortRows.length > 0;
  const sourceLabel = buildSourceLabel(summary) || deliveryLabel;
  const calculationLabel = snapshot?.calculation_version
    ? `\uACC4\uC0B0 ${snapshot.calculation_version}`
    : LABEL_POLICY_READ_ONLY;

  return (
    <section className="anomaly-hub">
      <div className="anomaly-hub-meta-stack">
        <dl className="anomaly-hub-meta-grid">
          {formatAsOfDate(snapshot?.as_of_date) ? (
            <div>
              <dt>{LABEL_META_AS_OF}</dt>
              <dd>{formatAsOfDate(snapshot?.as_of_date)}</dd>
            </div>
          ) : null}
          {snapshot?.collected_at ? (
            <div>
              <dt>{LABEL_META_COLLECTED}</dt>
              <dd>{formatDateTime(snapshot.collected_at)}</dd>
            </div>
          ) : null}
          {freshnessLabel(snapshot?.freshness_status) ? (
            <div>
              <dt>{LABEL_META_FRESHNESS}</dt>
              <dd>{freshnessLabel(snapshot?.freshness_status)}</dd>
            </div>
          ) : null}
          {buildScopeLabel(summary) ? (
            <div>
              <dt>{LABEL_META_SCOPE}</dt>
              <dd>{buildScopeLabel(summary)}</dd>
            </div>
          ) : null}
        </dl>

        <div className="anomaly-hub-policy-strip">
          <span className="anomaly-hub-policy-badge">{sourceLabel}</span>
          <span className="anomaly-hub-policy-badge is-muted">{calculationLabel}</span>
          <p>{snapshot?.source_note || `${LABEL_POLICY_READ_ONLY} \u00B7 ${deliveryDescription}`}</p>
        </div>
      </div>

      {isLoading ? (
        <>
          <Feedback title={LABEL_LOADING_TITLE} description={LABEL_LOADING_BODY} tone="loading" />
          <LoadingSkeleton />
        </>
      ) : null}

      {isError ? <Feedback title={LABEL_ERROR_TITLE} description={errorDescription} tone="error" /> : null}

      {!isLoading && !isError && !hasRows ? (
        <Feedback title={LABEL_EMPTY_TITLE} description={LABEL_EMPTY_BODY} tone="empty" />
      ) : null}

      {!isLoading && !isError && hasRows ? (
        <div className="anomaly-hub-grid">
          <SectionBlock title={LABEL_LOAN_TITLE} description={LABEL_LOAN_COPY} count={loanRows.length}>
            {loanRows.length ? (
              <div className="anomaly-hub-list">
                {loanRows.map((row) => (
                  <LoanRow key={row.code} row={row} renderLink={renderStockLink} />
                ))}
              </div>
            ) : (
              <SectionEmpty />
            )}
          </SectionBlock>

          <SectionBlock title={LABEL_SHORT_TITLE} description={LABEL_SHORT_COPY} count={shortRows.length}>
            {shortRows.length ? (
              <div className="anomaly-hub-list">
                {shortRows.map((row) => (
                  <ShortRow key={row.code} row={row} renderLink={renderStockLink} />
                ))}
              </div>
            ) : (
              <SectionEmpty />
            )}
          </SectionBlock>
        </div>
      ) : null}
    </section>
  );
}
