import { useEffect } from "react";
import { useQuery } from "@tanstack/react-query";
import { PageGuidePanel } from "@shared/components/PageGuidePanel";
import { PublicAnomalyWorkspace } from "@shared/components/PublicAnomalyWorkspace";
import { Link } from "react-router-dom";
import { fetchAnomalySummary } from "../../api/anomalyApi";
import { fetchAllSignals } from "../../api/scanApi";

const LABEL_PAGE_TITLE = "\uACF5\uB9E4\uB3C4 | K Stock";
const LABEL_PAGE_DESCRIPTION = "\uC804\uC77C \uAE30\uC900 \uB300\uCC28\uC794\uACE0\uC640 \uACF5\uB9E4\uB3C4 \uAC70\uB798 \uD750\uB984\uC744 \uC815\uB9AC\uD55C \uC77D\uAE30 \uC804\uC6A9 \uD654\uBA74";
const LABEL_ERROR_DESCRIPTION =
  "\uACF5\uB9E4\uB3C4 \uC790\uB8CC\uB97C \uBD88\uB7EC\uC624\uC9C0 \uBABB\uD588\uC2B5\uB2C8\uB2E4. \uC7A0\uC2DC \uD6C4 \uB2E4\uC2DC \uBCF4\uC138\uC694.";

export function AnomalyPage() {
  const summaryQuery = useQuery({
    queryKey: ["local", "anomaly", "summary"],
    queryFn: fetchAnomalySummary,
  });
  const scannerQuery = useQuery({
    queryKey: ["local", "scan", "results"],
    queryFn: fetchAllSignals,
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
        universeRows={scannerQuery.data || []}
        isLoading={summaryQuery.isLoading}
        isError={summaryQuery.isError}
        errorDescription={LABEL_ERROR_DESCRIPTION}
        renderStockLink={({ to, className, children }) => (
          <Link to={to} className={className}>
            {children}
          </Link>
        )}
      />
    </div>
  );
}
