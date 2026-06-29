import type { ReactNode } from "react";
import { normalizePublicLongTermBoard, normalizePublicLongTermTaxonomy } from "../adapters/publicReadModels";
import type { PublicLongTermBoard, PublicLongTermCandidate, PublicLongTermTaxonomy } from "../types/publicLongterm";
import { formatInteger, formatNumber } from "../utils/formatters";
import { formatPublicIndustryLabel } from "../utils/publicLabels";
import { EmptyState } from "./EmptyState";
import {
  buildIndustryRows,
  normalizeIndustryGroupKey,
} from "./LongTermIndustryExplorer";
import { LongTermStockWorkspace } from "./LongTermStockWorkspace";
import { StatusBadge } from "./StatusBadge";

function numberValue(value: number | null | undefined) {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function formatPercent(value: number | null | undefined) {
  const numeric = numberValue(value);
  if (numeric === null) return "--";
  return `${numeric > 0 ? "+" : ""}${formatNumber(numeric, 1)}%`;
}

function buildIndustryNarrative(row: ReturnType<typeof buildIndustryRows>[number]) {
  if (row.trendLabel === "상승 추세") {
    return "중장기 상대 흐름이 유지되고 있어, 이 산업 안에서 최근 약화 종목과 선도 종목을 구분해 읽는 구간입니다.";
  }
  if (row.trendLabel === "전환 초입") {
    return "산업 전환이 막 시작된 구간입니다. 먼저 반응한 종목과 아직 확인이 필요한 종목을 나눠서 보는 화면입니다.";
  }
  if (row.trendLabel === "회복 진행") {
    return "회복 흐름이 이어지는 구간입니다. follow-through가 붙는 종목과 아직 약한 종목을 함께 확인합니다.";
  }
  if (row.trendLabel === "과열 후 둔화") {
    return "강세 이후 둔화가 나타나는 구간입니다. 추격보다 방어 가능한 종목과 최근 약화 종목 분리가 중요합니다.";
  }
  if (row.trendLabel === "약세 지속") {
    return "기본은 방어적으로 읽는 구간입니다. 덜 약한 종목과 제외 우선 종목을 구분하는 데 집중합니다.";
  }
  return "산업 내부 흐름이 엇갈리는 구간입니다. 산업 대비 강약과 단기 반등 여부를 함께 확인합니다.";
}

function renderMetaItem(label: string, value: string) {
  return (
    <span className="longterm-industry-inline-meta-item" key={label}>
      <strong>{label}</strong>
      <b>{value}</b>
    </span>
  );
}

export function LongTermIndustryDetailPage({
  board,
  taxonomy,
  industry,
  backHref,
  backLabel = "산업군 목록으로",
  candidateHrefBuilder,
  scannerSnapshotAt,
  isLoading = false,
  breadcrumbPrefix,
}: {
  board: Partial<PublicLongTermBoard> | null | undefined;
  taxonomy?: Partial<PublicLongTermTaxonomy> | null | undefined;
  industry: string;
  backHref: string;
  backLabel?: string;
  candidateHrefBuilder?: (candidate: PublicLongTermCandidate) => string;
  scannerSnapshotAt?: string | null;
  isLoading?: boolean;
  breadcrumbPrefix?: ReactNode;
}) {
  const normalizedBoard = normalizePublicLongTermBoard(board);
  const normalizedTaxonomy = normalizePublicLongTermTaxonomy(taxonomy);
  const groupKey = normalizeIndustryGroupKey(industry);
  const rows = buildIndustryRows(normalizedBoard, normalizedTaxonomy);
  const row = rows.find((item) => item.groupKey === groupKey);

  if (!row) {
    return (
      <EmptyState
        title={isLoading ? "산업군 데이터를 불러오는 중입니다" : "선택한 산업군을 찾지 못했습니다"}
        description={isLoading ? "롱텀 산업군 데이터와 연결 종목을 준비하고 있습니다." : "산업군 목록으로 돌아가 다시 선택해 주세요."}
      />
    );
  }

  return (
    <section className="longterm-industry-detail-page">
      <div className="longterm-industry-detail-header">
        <div className="longterm-industry-breadcrumb">
          {breadcrumbPrefix}
          <a href={backHref}>{backLabel}</a>
          <span>/</span>
          <strong>{formatPublicIndustryLabel(row.groupKey || row.industry)}</strong>
        </div>
        <div className="longterm-industry-title-row">
          <div>
            <h1>{row.industry}</h1>
            <p>{buildIndustryNarrative(row)}</p>
          </div>
          <StatusBadge tone={row.trendTone === "positive" ? "positive" : row.trendTone === "watch" ? "warning" : row.trendTone === "weak" ? "danger" : "muted"}>
            {row.trendLabel}
          </StatusBadge>
        </div>
        <div className="longterm-industry-inline-meta">
          {renderMetaItem("선두 비율", formatPercent(row.leaderRatio))}
          {renderMetaItem("선두 종목", `${formatInteger(row.leaderCount)}개`)}
          {renderMetaItem("최근 지속성", row.persistenceLabel)}
          {renderMetaItem("연결 종목", `${formatInteger(row.candidateCount)}개`)}
        </div>
      </div>

      <LongTermStockWorkspace
        board={normalizedBoard}
        taxonomy={normalizedTaxonomy}
        scannerSnapshotAt={scannerSnapshotAt}
        candidateHrefBuilder={candidateHrefBuilder}
        isLoading={isLoading}
        selectedIndustry={groupKey}
        showIndustryExplorer={false}
      />
    </section>
  );
}
