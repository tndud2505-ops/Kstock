import { useMemo } from "react";
import { useQuery } from "@tanstack/react-query";
import { PublicAnomalyWorkspace } from "@shared/components/PublicAnomalyWorkspace";
import {
  anomalySettingsFromScoreParameters,
  anomalySettingsProfileFingerprint,
} from "@shared/utils/anomalySimulationSettings";
import { Link } from "react-router-dom";
import { PageMeta } from "../../app/PageMeta";
import { fetchAnomalySummary } from "../../api/anomalyApi";
import { fetchScannerSnapshot, PUBLIC_SCAN_SNAPSHOT_QUERY_KEY } from "../../api/signalsApi";
import { loadStaticParameterDefaults } from "../../api/staticFallback";

const LABEL_PAGE_TITLE = "\uACF5\uB9E4\uB3C4 | K Stock";
const LABEL_PAGE_DESCRIPTION = "\uC804\uC77C \uAE30\uC900 \uB300\uCC28\uC794\uACE0\uC640 \uACF5\uB9E4\uB3C4 \uAC70\uB798 \uD750\uB984\uC744 \uC815\uB9AC\uD55C \uC77D\uAE30 \uC804\uC6A9 \uD654\uBA74";
const LABEL_ERROR_DESCRIPTION =
  "\uACF5\uB9E4\uB3C4 \uC790\uB8CC\uB97C \uBD88\uB7EC\uC624\uC9C0 \uBABB\uD588\uC2B5\uB2C8\uB2E4. \uC7A0\uC2DC \uD6C4 \uB2E4\uC2DC \uBCF4\uC138\uC694.";

export function AnomalyPage() {
  const summaryQuery = useQuery({
    queryKey: ["public", "anomaly", "summary"],
    queryFn: fetchAnomalySummary,
  });
  const scannerQuery = useQuery({
    queryKey: PUBLIC_SCAN_SNAPSHOT_QUERY_KEY,
    queryFn: fetchScannerSnapshot,
  });
  const parameterDefaultsQuery = useQuery({
    queryKey: ["public", "parameter-defaults"],
    queryFn: loadStaticParameterDefaults,
    staleTime: Infinity,
    retry: false,
  });
  const parameterDefaults = parameterDefaultsQuery.data;
  const anomalyProfileFingerprint = anomalySettingsProfileFingerprint(
    parameterDefaults?.selection.effective_profile_id ?? parameterDefaults?.profile_id,
    parameterDefaults?.config_fingerprint,
  );
  const defaultAnomalySettings = useMemo(
    () => anomalySettingsFromScoreParameters(
      parameterDefaults?.anomaly.score_parameters,
      parameterDefaults?.anomaly.max_penalty ?? 0,
      parameterDefaults?.anomaly.risk_scoring_version,
    ),
    [parameterDefaults?.anomaly.max_penalty, parameterDefaults?.anomaly.risk_scoring_version, parameterDefaults?.anomaly.score_parameters],
  );
  const detailCodes = new Set((scannerQuery.data?.rows || []).map((row) => row.code));

  return (
    <div className="page-grid">
      <PageMeta title={LABEL_PAGE_TITLE} description={LABEL_PAGE_DESCRIPTION} />
      <PublicAnomalyWorkspace
        summary={summaryQuery.data}
        universeRows={scannerQuery.data?.rows || []}
        maxPenalty={parameterDefaults?.anomaly.max_penalty ?? 0}
        defaultSettings={defaultAnomalySettings}
        profileFingerprint={anomalyProfileFingerprint}
        isLoading={summaryQuery.isLoading}
        isError={summaryQuery.isError}
        errorDescription={LABEL_ERROR_DESCRIPTION}
        publicControls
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
