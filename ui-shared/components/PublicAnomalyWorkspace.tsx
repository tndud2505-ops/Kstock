import type { ReactNode } from "react";
import type {
  PublicAnomalyNewsRow,
  PublicAnomalySummary,
  PublicLoanPressureRow,
  PublicShortPressureRow,
} from "../types/publicAnomaly";
import { formatDateTime, formatInteger, formatNumber } from "../utils/formatters";

const LABEL_META_AS_OF = "\uAE30\uC900\uC77C";
const LABEL_META_COLLECTED = "\uC218\uC9D1 \uC2DC\uAC01";
const LABEL_META_SOURCE = "\uC9D1\uACC4 \uAE30\uC900";
const LABEL_META_SCOPE = "\uAD00\uCC30 \uBC94\uC704";
const LABEL_PREV_DAY = "\uC804\uC77C \uAE30\uC900";
const LABEL_SCOPE_FORMAT = "\uB300\uCC28 {loan} \u00B7 \uACF5\uB9E4\uB3C4 {short} \u00B7 \uB274\uC2A4 {news}";
const LABEL_POLICY_RESEARCH = "research-only";
const LABEL_LOADING_TITLE = "\uC218\uAE09 \uC774\uC0C1\uC9D5\uD6C4 \uC694\uC57D\uC744 \uBD88\uB7EC\uC624\uB294 \uC911\uC785\uB2C8\uB2E4.";
const LABEL_LOADING_BODY = "\uACF5\uB9E4\uB3C4\u00B7\uB300\uCC28\u00B7\uB274\uC2A4 \uBB36\uC74C\uC744 \uAC19\uC740 \uB9AC\uB4EC\uC73C\uB85C \uC815\uB9AC\uD558\uACE0 \uC788\uC2B5\uB2C8\uB2E4.";
const LABEL_EMPTY_TITLE = "\uC774 \uAE30\uC900\uC77C\uC5D0\uB294 \uD45C\uC2DC\uD560 \uC218\uAE09 \uC774\uC0C1\uC9D5\uD6C4\uAC00 \uC5C6\uC2B5\uB2C8\uB2E4.";
const LABEL_EMPTY_BODY = "\uB300\uCC28\u00B7\uACF5\uB9E4\uB3C4\u00B7\uB274\uC2A4 \uC694\uC57D\uC5D0 \uC62C\uB77C\uC628 \uD56D\uBAA9\uC774 \uC5C6\uC5C8\uC2B5\uB2C8\uB2E4.";
const LABEL_ERROR_TITLE = "\uC218\uAE09 \uC694\uC57D\uC744 \uBD88\uB7EC\uC624\uC9C0 \uBABB\uD588\uC2B5\uB2C8\uB2E4.";
const LABEL_LOAN_TITLE = "\uB300\uCC28 \uC555\uB825";
const LABEL_LOAN_COPY = "\uC794\uACE0 \uBCC0\uD654\uC640 \uC0C1\uD658 \uD750\uB984\uC744 \uAC19\uC774 \uBCF4\uB294 \uAD6C\uAC04\uC785\uB2C8\uB2E4.";
const LABEL_SHORT_TITLE = "\uACF5\uB9E4\uB3C4 \uC555\uB825";
const LABEL_SHORT_COPY = "\uC794\uACE0\uC728\u00B7\uAC70\uB798 \uBE44\uC911\u00B7\uAC70\uB798 \uD655\uC0B0\uC744 \uD568\uAED8 \uBD05\uB2C8\uB2E4.";
const LABEL_NEWS_TITLE = "\uB274\uC2A4 \uCD09\uB9E4";
const LABEL_NEWS_COPY = "\uAC00\uACA9 \uD0C4\uB825\uACFC \uD568\uAED8 \uB098\uC628 \uB274\uC2A4\u00B7\uACF5\uC2DC \uD754\uC801\uB9CC \uBB36\uC2B5\uB2C8\uB2E4.";
const LABEL_SECTION_EMPTY = "\uD45C\uC2DC\uD560 \uD56D\uBAA9\uC774 \uC5C6\uC2B5\uB2C8\uB2E4.";
const LABEL_ORIGINAL = "\uC6D0\uBB38";
const LABEL_LOAN_BALANCE = "\uC794\uACE0";
const LABEL_LOAN_5D = "5D";
const LABEL_LOAN_REPAY = "\uC0C1\uD658 \uBCC0\uD654";
const LABEL_PRICE_5D = "\uC8FC\uAC00 5D";
const LABEL_SHORT_BALANCE = "\uC794\uACE0\uC728";
const LABEL_SHORT_TRADE = "\uAC70\uB798 \uBE44\uC911";
const LABEL_VOLUME = "\uAC70\uB798\uBC30\uC218";
const TOKEN_PRESSURE = "\uC555\uBC15";
const TOKEN_INCREASE = "\uC99D\uAC00";
const TOKEN_BUILD = "\uC313";
const TOKEN_REPAY = "\uC0C1\uD658";

function formatSignedPercent(value?: number | null) {
  if (value === null || value === undefined || Number.isNaN(value)) return "--";
  const sign = value > 0 ? "+" : "";
  return `${sign}${formatNumber(value)}%`;
}

function formatPercent(value?: number | null) {
  if (value === null || value === undefined || Number.isNaN(value)) return "--";
  return `${formatNumber(value)}%`;
}

function toneClass(status: string) {
  if (status.includes(TOKEN_PRESSURE)) return "is-danger";
  if (status.includes(TOKEN_INCREASE) || status.includes(TOKEN_BUILD)) return "is-warning";
  if (status.includes(TOKEN_REPAY)) return "is-positive";
  return "is-neutral";
}

function formatAsOfDate(value?: string | null) {
  if (!value) return "--";
  if (/^\d{4}-\d{2}-\d{2}$/.test(value)) {
    return value.replace(/-/g, ".");
  }
  return value;
}

function buildScopeLabel(summary?: PublicAnomalySummary | null) {
  if (!summary) return "--";
  return LABEL_SCOPE_FORMAT
    .replace("{loan}", String(summary.loan_pressure?.length || 0))
    .replace("{short}", String(summary.short_pressure?.length || 0))
    .replace("{news}", String(summary.news?.length || 0));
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
      {Array.from({ length: 3 }).map((_, index) => (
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
  return (
    <StockLink className="anomaly-hub-row" to={`/stocks/${row.code}`} renderLink={renderLink}>
      <div className="anomaly-hub-main">
        <div className="anomaly-hub-title">
          <strong>{row.name}</strong>
          <span>{row.code}</span>
        </div>
        <p>{row.summary_line}</p>
      </div>
      <div className="anomaly-hub-side">
        <span className={`anomaly-hub-status ${toneClass(row.status)}`}>{row.status}</span>
        <dl className="anomaly-hub-metrics">
          <div>
            <dt>{LABEL_LOAN_BALANCE}</dt>
            <dd>{formatInteger(row.loan_balance)}</dd>
          </div>
          <div>
            <dt>{LABEL_LOAN_5D}</dt>
            <dd>{formatSignedPercent(row.loan_change_5d_pct)}</dd>
          </div>
          <div>
            <dt>{LABEL_LOAN_REPAY}</dt>
            <dd>{formatSignedPercent(row.loan_repay_change_5d_pct)}</dd>
          </div>
          <div>
            <dt>{LABEL_PRICE_5D}</dt>
            <dd>{formatSignedPercent(row.price_change_5d_pct)}</dd>
          </div>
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
  return (
    <StockLink className="anomaly-hub-row" to={`/stocks/${row.code}`} renderLink={renderLink}>
      <div className="anomaly-hub-main">
        <div className="anomaly-hub-title">
          <strong>{row.name}</strong>
          <span>{row.code}</span>
        </div>
        <p>{row.summary_line}</p>
      </div>
      <div className="anomaly-hub-side">
        <span className={`anomaly-hub-status ${toneClass(row.status)}`}>{row.status}</span>
        <dl className="anomaly-hub-metrics">
          <div>
            <dt>{LABEL_SHORT_BALANCE}</dt>
            <dd>{formatPercent(row.short_balance_ratio)}</dd>
          </div>
          <div>
            <dt>{LABEL_SHORT_TRADE}</dt>
            <dd>{formatPercent(row.short_trade_ratio)}</dd>
          </div>
          <div>
            <dt>{LABEL_VOLUME}</dt>
            <dd>{formatNumber(row.volume_ratio)}</dd>
          </div>
          <div>
            <dt>{LABEL_PRICE_5D}</dt>
            <dd>{formatSignedPercent(row.price_change_5d_pct)}</dd>
          </div>
        </dl>
      </div>
    </StockLink>
  );
}

function NewsRow({
  row,
  renderLink,
}: {
  row: PublicAnomalyNewsRow;
  renderLink: (props: { to: string; className: string; children: ReactNode }) => ReactNode;
}) {
  return (
    <article className="anomaly-news-row-v2">
      <div className="anomaly-hub-main">
        <StockLink
          className="anomaly-hub-title anomaly-hub-title-link"
          to={`/stocks/${row.code}`}
          renderLink={renderLink}
        >
          <strong>{row.name}</strong>
          <span>{row.code}</span>
        </StockLink>
        <p>{row.headline}</p>
      </div>
      <div className="anomaly-news-meta-v2">
        {row.catalyst_tag ? <span className="anomaly-news-tag-v2">{row.catalyst_tag}</span> : null}
        {row.published_at ? <time dateTime={row.published_at}>{formatDateTime(row.published_at)}</time> : null}
        {row.source_url ? (
          <a href={row.source_url} rel="noreferrer" target="_blank">
            {row.source || LABEL_ORIGINAL}
          </a>
        ) : row.source ? (
          <span>{row.source}</span>
        ) : null}
      </div>
    </article>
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
  const newsRows = summary?.news || [];
  const hasRows = loanRows.length > 0 || shortRows.length > 0 || newsRows.length > 0;

  return (
    <section className="anomaly-hub">
      <div className="anomaly-hub-meta-stack">
        <dl className="anomaly-hub-meta-grid">
          <div>
            <dt>{LABEL_META_AS_OF}</dt>
            <dd>{formatAsOfDate(snapshot?.as_of_date)}</dd>
          </div>
          <div>
            <dt>{LABEL_META_COLLECTED}</dt>
            <dd>{snapshot?.collected_at ? formatDateTime(snapshot.collected_at) : "--"}</dd>
          </div>
          <div>
            <dt>{LABEL_META_SOURCE}</dt>
            <dd>{snapshot?.source_note || LABEL_PREV_DAY}</dd>
          </div>
          <div>
            <dt>{LABEL_META_SCOPE}</dt>
            <dd>{buildScopeLabel(summary)}</dd>
          </div>
        </dl>

        <div className="anomaly-hub-policy-strip">
          <span className="anomaly-hub-policy-badge">{deliveryLabel}</span>
          <span className="anomaly-hub-policy-badge is-muted">{LABEL_POLICY_RESEARCH}</span>
          <p>{deliveryDescription}</p>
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
        <>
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

          <SectionBlock title={LABEL_NEWS_TITLE} description={LABEL_NEWS_COPY} count={newsRows.length}>
            {newsRows.length ? (
              <div className="anomaly-news-list-v2">
                {newsRows.map((row) => (
                  <NewsRow key={`${row.code}-${row.headline}`} row={row} renderLink={renderStockLink} />
                ))}
              </div>
            ) : (
              <SectionEmpty />
            )}
          </SectionBlock>
        </>
      ) : null}
    </section>
  );
}
