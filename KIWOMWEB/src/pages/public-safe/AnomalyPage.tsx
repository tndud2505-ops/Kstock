import { useEffect } from "react";
import { useQuery } from "@tanstack/react-query";
import { PageGuidePanel } from "@shared/components/PageGuidePanel";
import { PublicAnomalyWorkspace } from "@shared/components/PublicAnomalyWorkspace";
import { Link } from "react-router-dom";
import { fetchAnomalySummary } from "../../api/anomalyApi";

const LABEL_PAGE_TITLE = "\uACF5\uB9E4\uB3C4 | K Stock";
const LABEL_PAGE_DESCRIPTION = "\uC804\uC77C \uAE30\uC900 \uACF5\uB9E4\uB3C4\u00B7\uB300\uCC28\u00B7\uB274\uC2A4 \uC774\uC0C1\uC9D5\uD6C4 \uC77D\uAE30 \uD654\uBA74";
const LABEL_DELIVERY = "\uB85C\uCEEC \uACF5\uAC1C API";
const LABEL_DELIVERY_DESCRIPTION =
  "\uC6B4\uC601 \uCF58\uC194\uC5D0\uC11C\uB3C4 \uAC19\uC740 read-only \uACF5\uAC1C \uC694\uC57D\uC744 \uD638\uCD9C\uD574 \uACF5\uAC1C \uC0AC\uC774\uD2B8\uC640 \uAC19\uC740 \uAD00\uCC30 \uB9AC\uB4EC\uC744 \uC720\uC9C0\uD569\uB2C8\uB2E4.";
const LABEL_ERROR_DESCRIPTION =
  "\uB85C\uCEEC \uACF5\uAC1C API \uC5F0\uACB0 \uC0C1\uD0DC\uB97C \uD655\uC778\uD55C \uB4A4 \uB2E4\uC2DC \uBCF4\uC138\uC694.";

export function AnomalyPage() {
  const summaryQuery = useQuery({
    queryKey: ["local", "anomaly", "summary"],
    queryFn: fetchAnomalySummary,
  });

  useEffect(() => {
    document.title = LABEL_PAGE_TITLE;
    let meta = document.querySelector<HTMLMetaElement>('meta[name="description"]');
    if (!meta) {
      meta = document.createElement("meta");
      meta.name = "description";
      document.head.appendChild(meta);
    }
    meta.content = LABEL_PAGE_DESCRIPTION;
  }, []);

  return (
    <div className="page-grid">
      <PageGuidePanel
        guideId="anomaly"
        renderLink={({ to, className, children }) => (
          <Link to={to} className={className}>
            {children}
          </Link>
        )}
      />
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
