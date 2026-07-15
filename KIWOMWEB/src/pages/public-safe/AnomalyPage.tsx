import { useEffect } from "react";
import { useQuery } from "@tanstack/react-query";
import { PageGuidePanel } from "@shared/components/PageGuidePanel";
import { PublicAnomalyWorkspace } from "@shared/components/PublicAnomalyWorkspace";
import { Link } from "react-router-dom";
import { fetchAnomalySummary } from "../../api/anomalyApi";

const LABEL_PAGE_TITLE = "\uACF5\uB9E4\uB3C4 | K Stock";
const LABEL_PAGE_DESCRIPTION = "\uC804\uC77C \uAE30\uC900 \uB300\uCC28\uC794\uACE0\uC640 \uACF5\uB9E4\uB3C4 \uAC70\uB798 \uD750\uB984\uC744 \uC815\uB9AC\uD55C \uC77D\uAE30 \uC804\uC6A9 \uD654\uBA74";
const LABEL_DELIVERY = "Kiwoom REST";
const LABEL_DELIVERY_DESCRIPTION =
  "\uACF5\uAC1C \uC0AC\uC774\uD2B8\uC640 \uAC19\uC740 REST \uC218\uC9D1 \uC2A4\uB0C5\uC0F7\uC744 \uD45C\uC2DC\uD569\uB2C8\uB2E4. \uC8FC\uBB38 \uAE30\uB2A5\uC740 \uC5C6\uC2B5\uB2C8\uB2E4.";
const LABEL_ERROR_DESCRIPTION =
  "REST \uC2A4\uB0C5\uC0F7 \uC0C1\uD0DC\uB97C \uD655\uC778\uD55C \uB4A4 \uB2E4\uC2DC \uBCF4\uC138\uC694.";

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
