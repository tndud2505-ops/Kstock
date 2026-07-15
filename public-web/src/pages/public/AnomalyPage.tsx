import { useQuery } from "@tanstack/react-query";
import { PublicAnomalyWorkspace } from "@shared/components/PublicAnomalyWorkspace";
import { Link } from "react-router-dom";
import { PageMeta } from "../../app/PageMeta";
import { fetchAnomalySummary } from "../../api/anomalyApi";

const LABEL_PAGE_TITLE = "\uACF5\uB9E4\uB3C4 | K Stock";
const LABEL_PAGE_DESCRIPTION = "\uC804\uC77C \uAE30\uC900 \uACF5\uB9E4\uB3C4\u00B7\uB300\uCC28\u00B7\uB274\uC2A4 \uC774\uC0C1\uC9D5\uD6C4 \uACF5\uAC1C \uD654\uBA74";
const LABEL_DELIVERY = "\uACF5\uAC1C API \uC6B0\uC120";
const LABEL_DELIVERY_DESCRIPTION =
  "\uBC30\uD3EC \uD658\uACBD\uC5D0\uC11C\uB294 \uACF5\uAC1C API\uB97C \uBA3C\uC800 \uC870\uD68C\uD558\uACE0 \uC751\uB2F5\uC774 \uC5C6\uC73C\uBA74 \uC815\uC801 \uC694\uC57D\uC73C\uB85C \uC804\uD658\uD569\uB2C8\uB2E4.";
const LABEL_ERROR_DESCRIPTION =
  "\uACF5\uAC1C API \uC5F0\uACB0 \uC0C1\uD0DC\uB97C \uD655\uC778\uD558\uAC70\uB098 \uC7A0\uC2DC \uD6C4 \uB2E4\uC2DC \uBCF4\uC138\uC694.";

export function AnomalyPage() {
  const summaryQuery = useQuery({
    queryKey: ["public", "anomaly", "summary"],
    queryFn: fetchAnomalySummary,
  });

  return (
    <div className="page-grid">
      <PageMeta title={LABEL_PAGE_TITLE} description={LABEL_PAGE_DESCRIPTION} />
      <PublicAnomalyWorkspace
        summary={summaryQuery.data}
        isLoading={summaryQuery.isLoading}
        isError={summaryQuery.isError}
        errorDescription={LABEL_ERROR_DESCRIPTION}
        deliveryLabel={LABEL_DELIVERY}
        deliveryDescription={LABEL_DELIVERY_DESCRIPTION}
        renderStockLink={({ to, className, children }) => (
          <Link to={to} className={className}>
            {children}
          </Link>
        )}
      />
    </div>
  );
}
