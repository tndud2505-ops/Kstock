from __future__ import annotations

import base64
import gzip
import hashlib
import json
import shutil
import struct
import subprocess
from pathlib import Path

import pytest

from domains.recommendation.shortterm_feature_tape import write_feature_tape


ROOT = Path(__file__).resolve().parents[1]
PUBLIC_WEB = ROOT / "public-web"
CHECKED_IN_V1_TAPE = (
    PUBLIC_WEB
    / "public"
    / "data"
    / "simulation"
    / "feature-tape-sets"
    / "52b8849176938702d3a74ffaf86409599736aa4602cb0392dfe399bb01657b05"
    / "partitions"
    / "part-0000"
)


def _canonical(payload: object) -> bytes:
    return json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def _sha(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def _identity(codes: list[str]) -> dict[str, object]:
    return {
        "base_id": "a" * 64,
        "canonical_payload_sha256": "b" * 64,
        "membership_fingerprint": _sha("\n".join(codes).encode()),
        "universe_count": len(codes),
        "schema_version": 5,
        "simulation_logic_version": "shortterm-public-simulation-v3",
        "rs_scoring_version": "rs-v1",
        "universe_id": "common-tradable-core",
        "snapshot_scanned_at": "2026-01-06T16:00:00+09:00",
    }


def _simulation_meta(
    codes: list[str],
    *,
    row_count: int,
    bullish_count: int,
    anomaly_row_count: int,
) -> dict[str, object]:
    return {
        "snapshot_scanned_at": "2026-01-06T16:00:00+09:00",
        "simulation_filter_version": 1,
        "raw_row_count": row_count,
        "raw_bullish_count": bullish_count,
        "included_row_count": row_count,
        "included_bullish_count": bullish_count,
        "excluded_row_count": 0,
        "excluded_bullish_count": 0,
        "base_id": "a" * 64,
        "simulation_logic_version": "shortterm-public-simulation-v3",
        "rs_scoring_version": "rs-v1",
        "universe_id": "common-tradable-core",
        "universe_count": len(codes),
        "membership_fingerprint": _sha("\n".join(codes).encode()),
        "membership_mode": "current_core_replayed",
        "selection_mode": "date_local_full_universe",
        "signal_price_cutoff": "close",
        "execution_price_basis": "next_session_open",
        "anomaly_history_mode": (
            "derived_unverified_scored" if anomaly_row_count else "unavailable_not_scored"
        ),
        "anomaly_scoring_version": "short-value-loan-composite-risk-v3",
        "anomaly_history_row_count": anomaly_row_count,
        "replay_row_count": row_count,
        "rs_component_row_count": row_count // 2,
        "rs_component_coverage_ratio": (0.5 if row_count else 0.0),
    }


def _row(
    code: str,
    setup: str,
    side: str,
    status: str,
    rs_gap: float | None,
    *,
    session: str = "20260102",
) -> dict[str, object]:
    anomaly: dict[str, float | None] = {
        "short_trade_ratio": 0.0,
        "short_trade_ratio_5d": 0.0,
        "short_trade_ratio_20d": 0.0,
        "short_trade_value_ratio": 12.5,
        "short_trade_value_40d_multiple": 2.5,
        "loan_change_5d_pct": 0.0,
    }
    if status == "unavailable":
        anomaly = {key: None for key in anomaly}
    elif status == "derived_unverified":
        anomaly["loan_change_5d_pct"] = None
    return {
        "session": session,
        "code": code,
        "open": 100.123456789,
        "high": 102.5,
        "low": 99.5,
        "close": 101.25,
        "total_score": 65.5,
        "pattern_score": 40.25,
        "rs_score": 70.75,
        "rs_gap": rs_gap,
        "similarity": 0.0,
        "quality_score": 60.0,
        "atr": 1.25,
        "gap20": 2.5,
        "gap60": 3.75,
        "vol_ratio": 1.5,
        "stop_loss": None,
        "target_1": 110.0,
        "trade_setup": setup,
        "trade_side": side,
        "anomaly_availability_status": status,
        **anomaly,
    }


def _fixture(tmp_path: Path) -> dict[str, object]:
    codes = ["000001", "000002", "000003", "000004"]
    destination = tmp_path / "tape"
    manifest = write_feature_tape(
        destination,
        base_identity=_identity(codes),
        simulation_meta=_simulation_meta(
            codes,
            row_count=4,
            bullish_count=1,
            anomaly_row_count=2,
        ),
        codes=codes,
        symbol_meta=[
            {"code": code, "name": f"stock-{code}", "group_key": "other", "rs_score": 60}
            for code in codes
        ],
        sessions=["20260102"],
        rows=[
            _row("000001", "pullback", "long", "point_in_time_verified", None),
            _row("000002", "breakout", "short_like", "derived_unverified", 0.0),
            _row("000003", "rebound", "avoid", "unavailable", None),
            _row("000004", "breakdown_follow", "", "unavailable", 0.0),
        ],
    )
    return {
        "manifest": (destination / "manifest.json").read_text(encoding="utf-8"),
        "expected_tape_id": manifest["tape_id"],
        "expected_base_identity": _identity(codes),
        "blocks": {
            block["path"]: base64.b64encode(
                (destination / block["path"]).read_bytes()
            ).decode("ascii")
            for block in manifest["blocks"]
        },
    }


def _reseal(fixture: dict[str, object], mutation: str) -> dict[str, object]:
    manifest = json.loads(str(fixture["manifest"]))
    descriptor = manifest["blocks"][0]
    blocks = dict(fixture["blocks"])
    raw = bytearray(gzip.decompress(base64.b64decode(blocks[descriptor["path"]])))
    header_length = struct.unpack_from("<I", raw, 8)[0]
    rows = descriptor["row_count"]
    columns_start = 12 + header_length
    if mutation == "magic":
        raw[0] ^= 1
    elif mutation == "enum":
        bitmap = (rows + 7) // 8
        nullable_count = len(manifest["column_contract"]["nullable_float64"])
        trade_side_offset = (
            columns_start
            + rows * 2
            + rows * 4
            + rows * 8 * 6
            + nullable_count * (bitmap + rows * 8)
            + rows
        )
        raw[trade_side_offset] = 255
    elif mutation == "ohlc":
        open_offset = columns_start + rows * 2 + rows * 4
        struct.pack_into("<d", raw, open_offset, -1.0)
    else:  # pragma: no cover
        raise AssertionError(mutation)
    compressed = gzip.compress(bytes(raw), compresslevel=6, mtime=0)
    blocks[descriptor["path"]] = base64.b64encode(compressed).decode("ascii")
    descriptor.update(
        bytes=len(compressed),
        sha256=_sha(compressed),
        uncompressed_bytes=len(raw),
        uncompressed_sha256=_sha(raw),
    )
    body = {
        key: value
        for key, value in manifest.items()
        if key not in {"tape_id", "manifest_identity_payload"}
    }
    identity_payload = _canonical(body)
    manifest["manifest_identity_payload"] = identity_payload.decode("utf-8")
    manifest["tape_id"] = _sha(identity_payload)
    return {
        **fixture,
        "manifest": _canonical(manifest).decode() + "\n",
        "expected_tape_id": manifest["tape_id"],
        "blocks": blocks,
    }


def _bounded_manifest(fixture: dict[str, object]) -> dict[str, object]:
    manifest = json.loads(str(fixture["manifest"]))
    manifest["blocks"][0]["bytes"] = 32 * 1024 * 1024 + 1
    body = {
        key: value
        for key, value in manifest.items()
        if key not in {"tape_id", "manifest_identity_payload"}
    }
    identity_payload = _canonical(body)
    manifest["manifest_identity_payload"] = identity_payload.decode("utf-8")
    manifest["tape_id"] = _sha(identity_payload)
    return {
        **fixture,
        "manifest": _canonical(manifest).decode() + "\n",
        "expected_tape_id": manifest["tape_id"],
    }


def _multi_block_fixture(tmp_path: Path) -> dict[str, object]:
    code = "000001"
    sessions = [f"202601{day:02d}" for day in range(1, 23)]
    destination = tmp_path / "multi-tape"
    tape_rows = [
        _row(
            code,
            "pullback",
            "long",
            "unavailable",
            -0.0,
            session=session,
        )
        for session in sessions
    ]
    for row in tape_rows:
        row["pattern_score"] = 100.0
        row["quality_score"] = 100.0
        row["rs_gap"] = None
        row["similarity"] = None
    simulation_meta = _simulation_meta(
        [code],
        row_count=len(sessions),
        bullish_count=len(sessions),
        anomaly_row_count=0,
    )
    symbol_meta = [
        {"code": code, "name": "stock-000001", "group_key": "other", "rs_score": 1e-7}
    ]
    identity = _identity([code])
    identity["rs_scoring_version"] = "industry-lead-lag-daily-role-max-v1"
    simulation_meta["rs_scoring_version"] = identity["rs_scoring_version"]
    manifest = write_feature_tape(
        destination,
        base_identity=identity,
        simulation_meta=simulation_meta,
        codes=[code],
        symbol_meta=symbol_meta,
        sessions=sessions,
        rows=tape_rows,
    )
    excluded = {
        "session",
        "code",
        "short_trade_ratio",
        "short_trade_ratio_5d",
        "short_trade_ratio_20d",
        "short_trade_value_ratio",
        "short_trade_value_40d_multiple",
        "loan_change_5d_pct",
        "anomaly_availability_status",
    }
    source_base = {
        "schema_version": 5,
        "base_id": "a" * 64,
        "max_window": "1y",
        "symbol_meta": symbol_meta,
        "replays": [
            {
                "code": code,
                "name": "stock-000001",
                "rows": [
                    {
                        "date": row["session"],
                        **{key: value for key, value in row.items() if key not in excluded},
                    }
                    for row in tape_rows
                ],
            }
        ],
        "anomaly_history": [],
        "meta": simulation_meta,
    }
    return {
        "manifest": (destination / "manifest.json").read_text(encoding="utf-8"),
        "expected_tape_id": manifest["tape_id"],
        "expected_base_identity": identity,
        "source_base": source_base,
        "blocks": {
            block["path"]: base64.b64encode(
                (destination / block["path"]).read_bytes()
            ).decode("ascii")
            for block in manifest["blocks"]
        },
    }


def _checked_in_v1_fixture() -> dict[str, object]:
    manifest_path = CHECKED_IN_V1_TAPE / "manifest.json"
    if not manifest_path.exists():
        pytest.skip("generated legacy feature-tape fixture is not present in this source checkout")
    manifest_source = manifest_path.read_text(encoding="utf-8")
    manifest = json.loads(manifest_source)
    descriptor = manifest["blocks"][-1]
    return {
        "manifest": manifest_source,
        "expected_tape_id": manifest["tape_id"],
        "expected_base_identity": manifest["base_identity"],
        "block_index": descriptor["index"],
        "block": base64.b64encode(
            (CHECKED_IN_V1_TAPE / descriptor["path"]).read_bytes()
        ).decode("ascii"),
    }


def _run_decoder(tmp_path: Path, fixture: dict[str, object]) -> dict[str, object]:
    if not shutil.which("node"):
        pytest.skip("node is unavailable")
    output = tmp_path / "compiled"
    compile_result = subprocess.run(
        [
            "node",
            str(PUBLIC_WEB / "node_modules" / "typescript" / "bin" / "tsc"),
            "-p",
            str(PUBLIC_WEB / "tsconfig.json"),
            "--noEmit",
            "false",
            "--outDir",
            str(output),
        ],
        cwd=PUBLIC_WEB,
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    if compile_result.returncode:
        raise RuntimeError(compile_result.stdout + compile_result.stderr)
    decoder_path = next(output.rglob("shorttermFeatureTape.js"))
    streaming_path = next(output.rglob("shorttermSimulationStreamingEngine.js"))
    legacy_path = next(output.rglob("shorttermSimulationEngine.js"))
    script = r"""
import fs from 'node:fs';
const input = JSON.parse(fs.readFileSync(0, 'utf8'));
const decoder = await import(process.argv[1]);
const streaming = await import(process.argv[2]);
const legacy = await import(process.argv[3]);
const bytes = (encoded) => Uint8Array.from(Buffer.from(encoded, 'base64'));
const load = async (block) => bytes(input.blocks[block.path]);
const errors = {};
const capture = async (name, action) => {
  try { await action(); errors[name] = null; }
  catch (error) { errors[name] = String(error?.message ?? error); }
};
const research = await decoder.inspectDisconnectedResearchShorttermFeatureTape(input.manifest);
const pinned = await decoder.openPinnedShorttermFeatureTape({
  manifest: input.manifest,
  expectedTapeId: input.expected_tape_id,
  expectedBaseIdentity: input.expected_base_identity,
});
const bases = [];
for await (const block of decoder.decodeShorttermFeatureTapeBlocks(pinned, load)) {
  bases.push(block.simulationBase);
}
const selectivelyLoaded = [];
const selectedIndex = pinned.manifest.blocks.length - 1;
const selected = await decoder.decodeShorttermFeatureTapeBlock(
  pinned,
  selectedIndex,
  async (block) => {
    selectivelyLoaded.push(block.index);
    return bytes(input.blocks[block.path]);
  },
);
const providerLoaded = [];
const provider = decoder.createPinnedShorttermFeatureTapeStreamProvider(
  pinned,
  async (block) => {
    providerLoaded.push(block.index);
    return bytes(input.blocks[block.path]);
  },
);
await capture('unpinnedProvider', async () => {
  decoder.createPinnedShorttermFeatureTapeStreamProvider(research, load);
});
const selectedStreamBlock = await provider.readBlock(selectedIndex);
const selectiveProviderLoaded = [...providerLoaded];
providerLoaded.length = 0;
const parityQuery = { window: '1m', top_n: 1, min_total_score: 50 };
const providerSummary = input.source_base
  ? await streaming.summarizeShorttermSimulationStream(provider, parityQuery)
  : null;
const legacySummary = input.source_base
  ? legacy.summarizeShorttermSimulationBase(input.source_base, parityQuery)
  : null;
await capture('missingPins', async () => decoder.openPinnedShorttermFeatureTape({
  manifest: input.manifest,
}));
await capture('wrongTape', async () => decoder.openPinnedShorttermFeatureTape({
  manifest: input.manifest,
  expectedTapeId: 'f'.repeat(64),
  expectedBaseIdentity: input.expected_base_identity,
}));
await capture('wrongBase', async () => decoder.openPinnedShorttermFeatureTape({
  manifest: input.manifest,
  expectedTapeId: input.expected_tape_id,
  expectedBaseIdentity: {
    ...input.expected_base_identity,
    canonical_payload_sha256: 'c'.repeat(64),
  },
}));
const corrupted = { ...input.blocks };
const path = pinned.manifest.blocks[0].path;
const changed = bytes(corrupted[path]);
changed[changed.length - 1] ^= 1;
corrupted[path] = Buffer.from(changed).toString('base64');
await capture('compressed', async () => {
  for await (const _block of decoder.decodeShorttermFeatureTapeBlocks(
    pinned,
    async (block) => bytes(corrupted[block.path]),
  )) { /* consume */ }
});
let oversizeCloneCount = 0;
const originalUint8ArrayFrom = Uint8Array.from;
Uint8Array.from = function (...args) {
  oversizeCloneCount += 1;
  return originalUint8ArrayFrom.apply(this, args);
};
await capture('oversizeBlock', async () => decoder.decodeShorttermFeatureTapeBlock(
  pinned,
  0,
  async () => new ArrayBuffer(32 * 1024 * 1024 + 1),
));
Uint8Array.from = originalUint8ArrayFrom;
await capture('multibyteManifestCap', async () => {
  await decoder.inspectDisconnectedResearchShorttermFeatureTape('€'.repeat(700_000));
});
process.stdout.write(JSON.stringify({
  runtimeConnected: research.runtimeConnected,
  authority: research.manifest.authority_contract,
  bases,
  selectivelyLoaded,
  selectedPublicSessions: selected.simulationBase.replays[0]?.rows.map((row) => row.date),
  providerLoaded,
  selectiveProviderLoaded,
  providerRuntimeConnected: provider.runtimeConnected,
  providerMetadata: provider.metadata,
  selectedSessions: selectedStreamBlock.sessions,
  selectedRsGap: selectedStreamBlock.rows[0]?.row?.rs_gap,
  providerSummary,
  legacySummary,
  oversizeCloneCount,
  errors,
}));
"""
    run = subprocess.run(
        [
            "node",
            "--input-type=module",
            "-e",
            script,
            decoder_path.as_uri(),
            streaming_path.as_uri(),
            legacy_path.as_uri(),
        ],
        input=json.dumps(fixture, ensure_ascii=False),
        cwd=PUBLIC_WEB,
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    if run.returncode:
        raise RuntimeError(run.stdout + run.stderr)
    return json.loads(run.stdout)


def _run_rejection(tmp_path: Path, fixture: dict[str, object]) -> str:
    if not shutil.which("node"):
        pytest.skip("node is unavailable")
    output = tmp_path / "compiled"
    compile_result = subprocess.run(
        [
            "node",
            str(PUBLIC_WEB / "node_modules" / "typescript" / "bin" / "tsc"),
            "-p",
            str(PUBLIC_WEB / "tsconfig.json"),
            "--noEmit",
            "false",
            "--outDir",
            str(output),
        ],
        cwd=PUBLIC_WEB,
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    if compile_result.returncode:
        raise RuntimeError(compile_result.stdout + compile_result.stderr)
    decoder_path = next(output.rglob("shorttermFeatureTape.js"))
    script = r"""
import fs from 'node:fs';
const input = JSON.parse(fs.readFileSync(0, 'utf8'));
const decoder = await import(process.argv[1]);
const bytes = (encoded) => Uint8Array.from(Buffer.from(encoded, 'base64'));
try {
  const handle = await decoder.openPinnedShorttermFeatureTape({
    manifest: input.manifest,
    expectedTapeId: input.expected_tape_id,
    expectedBaseIdentity: input.expected_base_identity,
  });
  for await (const _block of decoder.decodeShorttermFeatureTapeBlocks(
    handle,
    async (block) => bytes(input.blocks[block.path]),
  )) { /* consume */ }
  process.stdout.write('NO_ERROR');
} catch (error) {
  process.stdout.write(String(error?.message ?? error));
}
"""
    run = subprocess.run(
        ["node", "--input-type=module", "-e", script, decoder_path.as_uri()],
        input=json.dumps(fixture, ensure_ascii=False),
        cwd=PUBLIC_WEB,
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    if run.returncode:
        raise RuntimeError(run.stdout + run.stderr)
    return run.stdout


def _run_single_block_probe(
    tmp_path: Path,
    fixture: dict[str, object],
) -> dict[str, object]:
    if not shutil.which("node"):
        pytest.skip("node is unavailable")
    output = tmp_path / "compiled"
    compile_result = subprocess.run(
        [
            "node",
            str(PUBLIC_WEB / "node_modules" / "typescript" / "bin" / "tsc"),
            "-p",
            str(PUBLIC_WEB / "tsconfig.json"),
            "--noEmit",
            "false",
            "--outDir",
            str(output),
        ],
        cwd=PUBLIC_WEB,
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    if compile_result.returncode:
        raise RuntimeError(compile_result.stdout + compile_result.stderr)
    decoder_path = next(output.rglob("shorttermFeatureTape.js"))
    script = r"""
import fs from 'node:fs';
const input = JSON.parse(fs.readFileSync(0, 'utf8'));
const decoder = await import(process.argv[1]);
const handle = await decoder.openPinnedShorttermFeatureTape({
  manifest: input.manifest,
  expectedTapeId: input.expected_tape_id,
  expectedBaseIdentity: input.expected_base_identity,
});
const decoded = await decoder.decodeShorttermFeatureTapeBlock(
  handle,
  input.block_index,
  async () => Uint8Array.from(Buffer.from(input.block, 'base64')),
);
const anomaly = decoded.simulationBase.anomaly_history?.[0]?.rows?.[0] ?? null;
process.stdout.write(JSON.stringify({
  schema: handle.manifest.schema_version,
  scoringVersion: decoded.simulationBase.meta.anomaly_scoring_version,
  anomaly,
}));
"""
    run = subprocess.run(
        ["node", "--input-type=module", "-e", script, decoder_path.as_uri()],
        input=json.dumps(fixture, ensure_ascii=False),
        cwd=PUBLIC_WEB,
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    if run.returncode:
        raise RuntimeError(run.stdout + run.stderr)
    return json.loads(run.stdout)


def test_typescript_decoder_matches_python_golden_block_without_float_rounding(
    tmp_path: Path,
) -> None:
    observed = _run_decoder(tmp_path, _fixture(tmp_path))

    assert observed["runtimeConnected"] is False
    assert observed["authority"] == "research_only_runtime_disconnected"
    base = observed["bases"][0]
    assert base["base_id"] == "a" * 64
    assert [item["code"] for item in base["replays"]] == [
        "000001", "000002", "000003", "000004",
    ]
    rows = [item["rows"][0] for item in base["replays"]]
    assert rows[0]["date"] == "2026-01-02"
    assert rows[0]["open"] == 100.123456789
    assert rows[0]["rs_gap"] is None
    assert rows[1]["rs_gap"] == 0.0
    assert rows[1]["trade_setup"] == "breakout"
    assert rows[1]["trade_side"] == "short_like"
    assert rows[2]["trade_side"] == "avoid"
    assert rows[3]["trade_side"] == ""
    anomaly = [item["rows"][0] for item in base["anomaly_history"]]
    assert anomaly[0]["short_trade_ratio"] == 0.0
    assert anomaly[0]["short_trade_value_ratio"] == 12.5
    assert anomaly[0]["short_trade_value_40d_multiple"] == 2.5
    assert anomaly[1]["loan_change_5d_pct"] is None
    assert anomaly[2]["availability_status"] == "unavailable"
    assert "requires expected tape and base identities" in observed["errors"]["missingPins"]
    assert "expected tape identity mismatch" in observed["errors"]["wrongTape"]
    assert "expected base identity mismatch" in observed["errors"]["wrongBase"]
    assert "compressed block mismatch" in observed["errors"]["compressed"]
    assert "compressed block mismatch" in observed["errors"]["oversizeBlock"]
    assert observed["oversizeCloneCount"] == 0
    assert "manifest exceeds the byte cap" in observed["errors"]["multibyteManifestCap"]
    assert "requires a pinned handle" in observed["errors"]["unpinnedProvider"]


def test_typescript_decoder_keeps_checked_in_v1_tape_readable(
    tmp_path: Path,
) -> None:
    observed = _run_single_block_probe(tmp_path, _checked_in_v1_fixture())

    assert observed["schema"] == "shortterm-feature-tape-v1"
    assert observed["scoringVersion"] == "short-loan-composite-risk-v2"
    assert observed["anomaly"]["short_trade_value_ratio"] is None
    assert observed["anomaly"]["short_trade_value_40d_multiple"] is None


@pytest.mark.parametrize(
    ("mutation", "message"),
    [
        ("magic", "block magic is invalid"),
        ("enum", "enum value is invalid"),
        ("ohlc", "OHLC geometry is invalid"),
    ],
)
def test_typescript_decoder_rejects_resealed_semantic_corruption(
    tmp_path: Path,
    mutation: str,
    message: str,
) -> None:
    fixture = _fixture(tmp_path)
    assert message in _run_rejection(tmp_path, _reseal(fixture, mutation))


def test_typescript_decoder_rejects_manifest_byte_bounds(tmp_path: Path) -> None:
    fixture = _fixture(tmp_path)
    assert "block bytes is invalid" in _run_rejection(
        tmp_path,
        _bounded_manifest(fixture),
    )


def test_typescript_decoder_selects_recent_block_without_loading_earlier_blocks(
    tmp_path: Path,
) -> None:
    observed = _run_decoder(tmp_path, _multi_block_fixture(tmp_path))

    assert observed["selectivelyLoaded"] == [1]
    assert observed["selectiveProviderLoaded"] == [1]
    assert observed["providerLoaded"] == [1, 1]
    assert observed["providerRuntimeConnected"] is False
    assert observed["selectedSessions"] == [
        f"202601{day:02d}" for day in range(2, 23)
    ]
    assert observed["providerMetadata"]["meta"]["replay_row_count"] == 22
    assert observed["selectedRsGap"] is None
    assert observed["providerSummary"] == observed["legacySummary"]
