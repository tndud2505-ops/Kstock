import { useEffect, useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import type { RsLeadLagIndustryDetail, RsLeadLagManifest } from "@shared/types/rsLeadLag";
import {
  DEFAULT_RS_LEAD_LAG_SETTINGS,
  RS_LEAD_LAG_SETTINGS_EVENT,
  readRsLeadLagSettings,
  rsLeadLagSettingsFromWireDefaults,
} from "@shared/utils/rsLeadLagSettings";
import {
  buildStockRsLeadLagRoleSummary,
  isStockRsLeadLagSourceCompatible,
  selectStockRsLeadLagRoleCandidate,
} from "@shared/utils/stockRsLeadLagRole";

export function useStockRsLeadLagRole({
  code,
  stockScannedAt,
  fetchManifest,
  fetchIndustry,
  enabled = true,
  queryScope = "shared",
}: {
  code: string;
  stockScannedAt: string | null | undefined;
  fetchManifest: () => Promise<RsLeadLagManifest>;
  fetchIndustry: (industryKey: string) => Promise<RsLeadLagIndustryDetail>;
  enabled?: boolean;
  queryScope?: string;
}) {
  const queryEnabled = enabled && Boolean(code);
  const manifestQuery = useQuery({
    queryKey: [queryScope, "rs", "lead-lag", "manifest"],
    queryFn: fetchManifest,
    enabled: queryEnabled,
    retry: false,
    staleTime: Infinity,
  });
  const wireDefaults = useMemo(
    () => manifestQuery.data
      ? rsLeadLagSettingsFromWireDefaults(manifestQuery.data.default_weights)
      : DEFAULT_RS_LEAD_LAG_SETTINGS,
    [manifestQuery.data],
  );
  const [settings, setSettings] = useState(
    () => readRsLeadLagSettings(DEFAULT_RS_LEAD_LAG_SETTINGS),
  );

  useEffect(() => {
    setSettings(readRsLeadLagSettings(wireDefaults));
  }, [wireDefaults]);
  useEffect(() => {
    const refreshSettings = () => setSettings(readRsLeadLagSettings(wireDefaults));
    window.addEventListener(RS_LEAD_LAG_SETTINGS_EVENT, refreshSettings);
    return () => window.removeEventListener(RS_LEAD_LAG_SETTINGS_EVENT, refreshSettings);
  }, [wireDefaults]);

  const sourceCompatible = isStockRsLeadLagSourceCompatible(manifestQuery.data, stockScannedAt);
  const candidate = useMemo(
    () => selectStockRsLeadLagRoleCandidate(manifestQuery.data, code, settings, stockScannedAt),
    [code, manifestQuery.data, settings, stockScannedAt],
  );
  const industryKey = candidate?.industryKey ?? "";
  const industryQuery = useQuery({
    queryKey: [queryScope, "rs", "lead-lag", "industry", industryKey],
    queryFn: () => fetchIndustry(industryKey),
    enabled: queryEnabled && sourceCompatible && Boolean(industryKey),
    retry: false,
    staleTime: Infinity,
  });
  const summary = useMemo(
    () => buildStockRsLeadLagRoleSummary({
      manifest: manifestQuery.data,
      detail: industryQuery.data,
      code,
      candidate,
      settings,
    }),
    [candidate, code, industryQuery.data, manifestQuery.data, settings],
  );

  return {
    summary,
    settings,
    isLoading: queryEnabled && (manifestQuery.isLoading || (Boolean(industryKey) && industryQuery.isLoading)),
    isCompatible: sourceCompatible,
  };
}
