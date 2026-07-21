import type { ReactNode } from "react";
import type {
  PublicAnomalySummary,
  PublicLoanPressureRow,
  PublicShortPressureRow,
} from "../types/publicAnomaly";
import { formatDateTime, formatInteger, formatNumber } from "../utils/formatters";

const LABEL_META_AS_OF = "\uAE30\uC900\uC77C";
const LABEL_META_COLLECTED = "\uC218\uC9D1 \uC2DC\uAC01";
const LABEL_META_SCOPE = "\uACF5\uB9E4\uB3C4 \uC218\uC9D1";
const LABEL_SCOPE_FORMAT = "{collected}/{universe} \u00B7 \uC81C\uC678 {excluded}";
const LABEL_LOADING_TITLE = "\uACF5\uB9E4\uB3C4 \uB370\uC774\uD130\uB97C \uBD88\uB7EC\uC624\uB294 \uC911\uC785\uB2C8\uB2E4.";
const LABEL_LOADING_BODY = "\uC218\uC9D1 \uC790\uB8CC\uB97C \uC900\uBE44\uD558\uACE0 \uC788\uC2B5\uB2C8\uB2E4.";
const LABEL_EMPTY_TITLE = "\uC774 \uAE30\uC900\uC77C\uC5D0\uB294 \uD45C\uC2DC\uD560 \uACF5\uB9E4\uB3C4 \uD56D\uBAA9\uC774 \uC5C6\uC2B5\uB2C8\uB2E4.";
const LABEL_EMPTY_BODY = "\uB300\uCC28\uC794\uACE0\uC640 \uACF5\uB9E4\uB3C4 \uAC70\uB798 \uAE30\uC900\uC744 \uCDA9\uC871\uD55C \uD56D\uBAA9\uC774 \uC5C6\uC2B5\uB2C8\uB2E4.";
const LABEL_ERROR_TITLE = "\uACF5\uB9E4\uB3C4 \uB370\uC774\uD130\uB97C \uBD88\uB7EC\uC624\uC9C0 \uBABB\uD588\uC2B5\uB2C8\uB2E4.";
const LABEL_LOAN_TITLE = "\uB300\uCC28\uC794\uACE0";
const LABEL_LOAN_COPY = "\uB300\uCC28\uC794\uACE0 \uC0C1\uC704 200\uC885\uBAA9 \uC911 5\uC77C \uC99D\uAC00\uC728 \uC21C";
const LABEL_SHORT_TITLE = "\uACF5\uB9E4\uB3C4 \uAC70\uB798";
const LABEL_SHORT_COPY = "\uB2F9\uC77C \uACF5\uB9E4\uB3C4 \uAC70\uB798\uBE44\uC911 \uC21C";
const LABEL_SECTION_EMPTY = "\uD45C\uC2DC\uD560 \uD56D\uBAA9\uC774 \uC5C6\uC2B5\uB2C8\uB2E4.";
const LABEL_RANK = "\uC21C\uC704";
const LABEL_STOCK = "\uC885\uBAA9";
const LABEL_LOAN_BALANCE = "\uB300\uCC28\uC794\uACE0(\uC8FC)";
const LABEL_LOAN_5D = "5\uC77C \uBCC0\uD654";
const LABEL_LOAN_REPAY = "\uB2F9\uC77C \uC0C1\uD658(\uC8FC)";
const LABEL_PRICE_5D = "\uC8FC\uAC00 5\uC77C";
const LABEL_SHORT_QTY = "\uACF5\uB9E4\uB3C4\uB7C9(\uC8FC)";
const LABEL_SHORT_TRADE = "\uAC70\uB798\uBE44\uC911";
const LABEL_VOLUME = "\uC804\uCCB4 \uAC70\uB798\uB7C9 / \uC9C1\uC804 5\uC77C";
const LABEL_NOT_COLLECTED = "\uBBF8\uC9D1\uACC4";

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

function formatOptional(value: number | null | undefined, formatter: (value: number) => string) {
  return hasNumber(value) ? formatter(value) : LABEL_NOT_COLLECTED;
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

function StockIdentity({
  code,
  name,
  renderLink,
}: {
  code: string;
  name: string;
  renderLink: (props: { to: string; className: string; children: ReactNode }) => ReactNode;
}) {
  return (
    <StockLink className="anomaly-hub-stock-link" to={`/stocks/${code}`} renderLink={renderLink}>
      <strong>{name}</strong>
      <span>{code}</span>
    </StockLink>
  );
}

function LoanTable({
  rows,
  renderLink,
}: {
  rows: PublicLoanPressureRow[];
  renderLink: (props: { to: string; className: string; children: ReactNode }) => ReactNode;
}) {
  return (
    <div className="anomaly-hub-table-shell" tabIndex={0} role="region" aria-label={LABEL_LOAN_TITLE}>
      <table className="anomaly-hub-table">
        <thead>
          <tr>
            <th scope="col" className="is-rank">{LABEL_RANK}</th>
            <th scope="col">{LABEL_STOCK}</th>
            <th scope="col" className="is-numeric">{LABEL_LOAN_BALANCE}</th>
            <th scope="col" className="is-numeric">{LABEL_LOAN_5D}</th>
            <th scope="col" className="is-numeric is-secondary">{LABEL_LOAN_REPAY}</th>
            <th scope="col" className="is-numeric">{LABEL_PRICE_5D}</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row, index) => (
            <tr key={row.code}>
              <td className="is-rank">{index + 1}</td>
              <td>
                <StockIdentity code={row.code} name={row.name} renderLink={renderLink} />
              </td>
              <td className="is-numeric">{formatOptional(row.loan_balance, formatInteger)}</td>
              <td className="is-numeric is-emphasis">{formatOptional(row.loan_change_5d_pct, formatSignedPercent)}</td>
              <td className="is-numeric is-secondary">{formatOptional(row.loan_repayment_qty, formatInteger)}</td>
              <td className="is-numeric">{formatOptional(row.price_change_5d_pct, formatSignedPercent)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function ShortTable({
  rows,
  renderLink,
}: {
  rows: PublicShortPressureRow[];
  renderLink: (props: { to: string; className: string; children: ReactNode }) => ReactNode;
}) {
  return (
    <div className="anomaly-hub-table-shell" tabIndex={0} role="region" aria-label={LABEL_SHORT_TITLE}>
      <table className="anomaly-hub-table">
        <thead>
          <tr>
            <th scope="col" className="is-rank">{LABEL_RANK}</th>
            <th scope="col">{LABEL_STOCK}</th>
            <th scope="col" className="is-numeric">{LABEL_SHORT_QTY}</th>
            <th scope="col" className="is-numeric">{LABEL_SHORT_TRADE}</th>
            <th scope="col" className="is-numeric is-secondary">{LABEL_VOLUME}</th>
            <th scope="col" className="is-numeric">{LABEL_PRICE_5D}</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row, index) => (
            <tr key={row.code}>
              <td className="is-rank">{index + 1}</td>
              <td>
                <StockIdentity code={row.code} name={row.name} renderLink={renderLink} />
              </td>
              <td className="is-numeric">{formatOptional(row.short_trade_qty, formatInteger)}</td>
              <td className="is-numeric is-emphasis">{formatOptional(row.short_trade_ratio, formatPercent)}</td>
              <td className="is-numeric is-secondary">
                {formatOptional(row.volume_ratio, (value) => `${formatNumber(value)}\uBC30`)}
              </td>
              <td className="is-numeric">{formatOptional(row.price_change_5d_pct, formatSignedPercent)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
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
        <span>{`${formatInteger(count)}\uC885\uBAA9`}</span>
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
  renderStockLink,
}: {
  summary?: PublicAnomalySummary | null;
  isLoading?: boolean;
  isError?: boolean;
  errorDescription: string;
  renderStockLink: (props: { to: string; className: string; children: ReactNode }) => ReactNode;
}) {
  const snapshot = summary?.snapshot;
  const loanRows = summary?.loan_pressure || [];
  const shortRows = summary?.short_pressure || [];
  const hasRows = loanRows.length > 0 || shortRows.length > 0;

  return (
    <section className="anomaly-hub">
      <dl className="anomaly-hub-meta-rail">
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
        {buildScopeLabel(summary) ? (
          <div>
            <dt>{LABEL_META_SCOPE}</dt>
            <dd>{buildScopeLabel(summary)}</dd>
          </div>
        ) : null}
      </dl>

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
            {loanRows.length ? <LoanTable rows={loanRows} renderLink={renderStockLink} /> : <SectionEmpty />}
          </SectionBlock>

          <SectionBlock title={LABEL_SHORT_TITLE} description={LABEL_SHORT_COPY} count={shortRows.length}>
            {shortRows.length ? <ShortTable rows={shortRows} renderLink={renderStockLink} /> : <SectionEmpty />}
          </SectionBlock>
        </div>
      ) : null}
    </section>
  );
}
