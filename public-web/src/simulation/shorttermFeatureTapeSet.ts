import type { PublicSimulationSymbolMeta } from "@shared/types/publicSimulation";

import type {
  CanonicalSimulationRowBlock,
  CanonicalSimulationStreamMetadata,
  ShorttermSimulationBlockProvider,
} from "./shorttermSimulationStreamingEngine";

export const SHORTTERM_FEATURE_TAPE_SET_AUTHORITY = "runtime_disconnected" as const;

const MAX_PARTITION_COUNT = 4;
const MAX_PARTITION_UNIVERSE = 1_000;
const MAX_GLOBAL_UNIVERSE = 2_500;
const PUBLIC_UNCLASSIFIED_GROUP_PATTERN = /^unclassified_[0-9]{6}$/;

const SHARED_META_FIELDS = [
  "simulation_logic_version",
  "rs_scoring_version",
  "universe_id",
  "snapshot_scanned_at",
  "membership_mode",
  "selection_mode",
  "signal_price_cutoff",
  "execution_price_basis",
  "anomaly_history_mode",
  "anomaly_scoring_version",
  "simulation_filter_version",
] as const;

export type PartitionedShorttermSimulationProvider = ShorttermSimulationBlockProvider & {
  readonly runtimeConnected: false;
  readonly partitionCount: number;
};

function sameStrings(left: readonly string[], right: readonly string[]) {
  return left.length === right.length && left.every((value, index) => value === right[index]);
}

function sameBlocks(
  left: CanonicalSimulationStreamMetadata["blocks"],
  right: CanonicalSimulationStreamMetadata["blocks"],
) {
  return left.length === right.length && left.every((block, index) => (
    block.index === right[index]?.index && sameStrings(block.sessions, right[index]?.sessions ?? [])
  ));
}

function symbolIdentity(row: PublicSimulationSymbolMeta) {
  return `${row.code}\u0000${row.name}\u0000${row.group_key}\u0000${row.rs_score}`;
}

function normalizePublicGroupKey(groupKey: string) {
  return PUBLIC_UNCLASSIFIED_GROUP_PATTERN.test(groupKey) ? "other" : groupKey;
}

function validatePartitionMetadata(
  combined: CanonicalSimulationStreamMetadata,
  providers: readonly ShorttermSimulationBlockProvider[],
) {
  if (providers.length < 1 || providers.length > MAX_PARTITION_COUNT) {
    throw new Error("Feature tape set partition count is invalid");
  }
  if (
    combined.symbol_meta.length < 1
    || combined.symbol_meta.length > MAX_GLOBAL_UNIVERSE
    || Number(combined.meta.universe_count) !== combined.symbol_meta.length
  ) {
    throw new Error("Feature tape set global universe is invalid");
  }

  const observed = new Map<string, PublicSimulationSymbolMeta>();
  for (const provider of providers) {
    const metadata = provider.metadata;
    if (
      metadata.symbol_meta.length < 1
      || metadata.symbol_meta.length > MAX_PARTITION_UNIVERSE
      || Number(metadata.meta.universe_count) !== metadata.symbol_meta.length
    ) {
      throw new Error("Feature tape set child universe is invalid");
    }
    if (
      metadata.schema_version !== combined.schema_version
      || metadata.max_window !== combined.max_window
      || !sameStrings(metadata.sessions, combined.sessions)
      || !sameBlocks(metadata.blocks, combined.blocks)
    ) {
      throw new Error("Feature tape set child calendar contract mismatch");
    }
    for (const field of SHARED_META_FIELDS) {
      if (metadata.meta[field] !== combined.meta[field]) {
        throw new Error("Feature tape set child simulation contract mismatch");
      }
    }
    for (const symbol of metadata.symbol_meta) {
      if (observed.has(symbol.code)) {
        throw new Error("Feature tape set child membership overlaps");
      }
      observed.set(symbol.code, symbol);
    }
  }

  const combinedSymbols = [...combined.symbol_meta].sort((left, right) => left.code.localeCompare(right.code));
  const observedSymbols = [...observed.values()].sort((left, right) => left.code.localeCompare(right.code));
  if (
    combinedSymbols.length !== observedSymbols.length
    || combinedSymbols.some((symbol, index) => symbolIdentity(symbol) !== symbolIdentity(observedSymbols[index]))
  ) {
    throw new Error("Feature tape set global membership mismatch");
  }
}

function validateChildBlock(
  block: CanonicalSimulationRowBlock,
  provider: ShorttermSimulationBlockProvider,
  expectedIndex: number,
) {
  const descriptor = provider.metadata.blocks.find((item) => item.index === expectedIndex);
  if (
    !descriptor
    || block.index !== descriptor.index
    || !sameStrings(block.sessions, descriptor.sessions)
    || !Array.isArray(block.rows)
  ) {
    throw new Error("Feature tape set child block identity mismatch");
  }
  const codes = new Set(provider.metadata.symbol_meta.map((row) => row.code));
  const sessions = new Set(descriptor.sessions);
  let previous = "";
  for (const item of block.rows) {
    const key = `${item.row?.date ?? ""}:${item.code ?? ""}`;
    if (
      !codes.has(item.code)
      || !item.row
      || !sessions.has(item.row.date)
      || key <= previous
      || (item.anomaly?.date && item.anomaly.date !== item.row.date)
    ) {
      throw new Error("Feature tape set child block rows are invalid");
    }
    previous = key;
  }
  return block;
}

export function createPartitionedShorttermSimulationProvider(
  combinedMetadata: CanonicalSimulationStreamMetadata,
  providers: readonly ShorttermSimulationBlockProvider[],
): PartitionedShorttermSimulationProvider {
  validatePartitionMetadata(combinedMetadata, providers);
  const metadata = structuredClone(combinedMetadata);
  metadata.symbol_meta = metadata.symbol_meta.map((row) => ({
    ...row,
    group_key: normalizePublicGroupKey(row.group_key),
  }));
  const pinnedProviders = providers.map((provider) => ({
    metadata: structuredClone(provider.metadata),
    readBlock: (index: number) => provider.readBlock(index),
  }));
  let readTail: Promise<void> = Promise.resolve();
  const readMergedBlock = async (index: number) => {
    const descriptor = metadata.blocks.find((item) => item.index === index);
    if (!descriptor) throw new Error("Feature tape set global block is missing");
    const rows: CanonicalSimulationRowBlock["rows"] = [];
    for (const provider of pinnedProviders) {
      const block = validateChildBlock(await provider.readBlock(index), provider, index);
      rows.push(...block.rows);
    }
    rows.sort((left, right) => (
      left.row.date.localeCompare(right.row.date) || left.code.localeCompare(right.code)
    ));
    let previous = "";
    for (const item of rows) {
      const key = `${item.row.date}:${item.code}`;
      if (key <= previous) throw new Error("Feature tape set global block rows overlap");
      previous = key;
    }
    return { index, sessions: [...descriptor.sessions], rows };
  };
  return {
    metadata,
    runtimeConnected: false,
    partitionCount: pinnedProviders.length,
    readBlock: (index: number) => {
      const task = readTail.then(() => readMergedBlock(index));
      readTail = task.then(() => undefined, () => undefined);
      return task;
    },
  };
}
