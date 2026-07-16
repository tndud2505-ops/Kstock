import { useQuery } from "@tanstack/react-query";
import { PublicAnomalyWorkspace } from "@shared/components/PublicAnomalyWorkspace";
import { Link } from "react-router-dom";
import { PageMeta } from "../../app/PageMeta";
import { fetchAnomalySummary } from "../../api/anomalyApi";
import { fetchScannerSnapshot } from "../../api/signalsApi";

const LABEL_PAGE_TITLE = "\uACF5\uB9E4\uB3C4 | K Stock";
const LABEL_PAGE_DESCRIPTION = "\uC804\uC77C \uAE30\uC900 \uB300\uCC28\uC794\uACE0\uC640 \uACF5\uB9E4\uB3C4 \uAC70\uB798 \uD750\uB984\uC744 \uC815\uB9AC\uD55C \uC77D\uAE30 \uC804\uC6A9 \uD654\uBA74";
const LABEL_DELIVERY = "Kiwoom REST";
const LABEL_DELIVERY_DESCRIPTION =
  "\uD0A4\uC6C0 REST \uC804\uC77C \uC2A4\uB0C5\uC0F7\uC785\uB2C8\uB2E4. \uC8FC\uBB38 \uAE30\uB2A5\uC740 \uC5C6\uC2B5\uB2C8\uB2E4.";
const LABEL_ERROR_DESCRIPTION =
  "REST \uC2A4\uB0C5\uC0F7 \uC0C1\uD0DC\uB97C \uD655\uC778\uD558\uAC70\uB098 \uC7A0\uC2DC \uD6C4 \uB2E4\uC2DC \uBCF4\uC138\uC694.";

export function AnomalyPage() {
  const summaryQuery = useQuery({
    queryKey: ["public", "anomaly", "summary"],
    queryFn: fetchAnomalySummary,
  });
  const scannerQuery = useQuery({
    queryKey: ["public", "scan", "snapshot"],
    queryFn: fetchScannerSnapshot,
  });
  const detailCodes = new Set((scannerQuery.data?.rows || []).map((row) => row.code));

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
        renderStockLink={({ to, className, children }) => {
          const code = to.split("/").filter(Boolean).slice(-1)[0] || "";
          return detailCodes.has(code) ? (
            <Link to={to} className={className}>
              {children}
            </Link>
          ) : (
            <div className={className}>{children}</div>
          );
        }}
      />
    </div>
  );
}
