from __future__ import annotations

import base64
import gzip
import hashlib
import json
import shutil
import subprocess
from copy import deepcopy
from pathlib import Path

import pytest

from domains.recommendation.simulation_service import summarize_shortterm_simulation_base
from scripts import public_r2_release


ROOT = Path(__file__).resolve().parents[1]
PUBLIC_WEB = ROOT / "public-web"


def _base_fixture(schema_version: int = 5) -> dict[str, object]:
    codes = ("000001", "000002")
    membership_fingerprint = hashlib.sha256("\n".join(sorted(codes)).encode("ascii")).hexdigest()
    symbol_meta = [
        {"code": "000001", "name": "RS 종목", "group_key": "테스트", "rs_score": 80.0},
        {"code": "000002", "name": "차트 종목", "group_key": "테스트", "rs_score": 50.0},
    ]
    replays = []
    anomaly_history = []
    for code_index, code in enumerate(codes):
        rows = []
        anomaly_rows = []
        for index in range(1, 26):
            date = f"202601{index:02d}"
            base_price = 100.0 + code_index * 20.0 + index
            active = index in {5, 6, 7, 11, 12, 13, 18, 19, 20}
            rows.append(
                {
                    "date": date,
                    "open": base_price,
                    "high": base_price + 3.0,
                    "low": base_price - 2.0,
                    "close": base_price + (1.0 if code_index == 0 else -0.5),
                    "trade_setup": "breakout" if active else "none",
                    "trade_side": "long" if active else "",
                    "total_score": 0.0,
                    "pattern_score": 40.0 if code_index == 0 else 90.0,
                    "rs_score": 85.0 if code_index == 0 else 45.0,
                    "rs_gap": 80.0 if code_index == 0 else 20.0,
                    "similarity": 0.1 if code_index == 0 else 0.9,
                    "quality_score": 60.0,
                    "gap20": 1.5,
                    "gap60": 2.0,
                    "atr": 1.0,
                    "vol_ratio": 1.2,
                    "stop_loss": base_price - 5.0,
                    "target_1": base_price + 8.0,
                }
            )
            anomaly_rows.append(
                {
                    "date": date,
                    "short_trade_ratio": 38.0 if code_index == 0 else 5.0,
                    "short_trade_ratio_5d": 35.0 if code_index == 0 else 5.0,
                    "short_trade_ratio_20d": 30.0 if code_index == 0 else 5.0,
                    "short_trade_value_ratio": 80.0 if code_index == 0 else 0.0,
                    "short_trade_value_40d_multiple": 10.0 if code_index == 0 else 1.0,
                    "loan_change_5d_pct": 40.0 if code_index == 0 else 0.0,
                    "availability_status": "derived_unverified",
                }
            )
        replays.append({"code": code, "name": symbol_meta[code_index]["name"], "rows": rows})
        anomaly_history.append({"code": code, "rows": anomaly_rows})
    return {
        "schema_version": schema_version,
        "base_id": "a" * 64,
        "max_window": "1y",
        "symbol_meta": symbol_meta,
        "replays": replays,
        "anomaly_history": anomaly_history,
        "meta": {
            "base_id": "a" * 64,
            "simulation_logic_version": "shortterm-pit-next-open-v2",
            "rs_scoring_version": "official-industry-laggard-follow-pit-v2",
            "universe_id": "public_scan_common_equity_v1",
            "universe_count": 2,
            "membership_fingerprint": membership_fingerprint,
            "membership_mode": "current_core_replayed",
            "selection_mode": "date_local_full_universe",
            "signal_price_cutoff": "close",
            "execution_price_basis": "next_session_open",
            "anomaly_history_mode": "derived_unverified_scored",
            "anomaly_scoring_version": "short-loan-composite-risk-v2",
            "anomaly_history_row_count": 50,
            "replay_row_count": 50,
            "rs_component_row_count": 50,
            "rs_component_coverage_ratio": 1.0,
            "snapshot_scanned_at": "2026-01-25T06:00:00+09:00",
            "simulation_filter_version": 1,
        },
    }


def _browser_summaries(
    tmp_path: Path,
    base: dict[str, object],
    queries: list[dict[str, object]],
) -> list[dict[str, object]]:
    if not shutil.which("node"):
        pytest.skip("node is unavailable")
    output = tmp_path / "compiled"
    subprocess.run(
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
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    engine_path = next(output.rglob("shorttermSimulationEngine.js"))
    script = """
import fs from 'node:fs';
const input = JSON.parse(fs.readFileSync(0, 'utf8'));
const engine = await import(process.argv[1]);
process.stdout.write(JSON.stringify(input.queries.map(
  (query) => engine.summarizeShorttermSimulationBase(input.base, query),
)));
"""
    completed = subprocess.run(
        ["node", "--input-type=module", "-e", script, engine_path.as_uri()],
        input=json.dumps({"base": base, "queries": queries}, ensure_ascii=False),
        cwd=PUBLIC_WEB,
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    return json.loads(completed.stdout)


def _browser_summary(tmp_path: Path, base: dict[str, object], query: dict[str, object]) -> dict[str, object]:
    return _browser_summaries(tmp_path, base, [query])[0]


def _assert_browser_python_core_equal(
    browser: dict[str, object],
    python: dict[str, object],
) -> None:
    browser_filters = browser["filters"]
    python_filters = python["filters"]
    assert isinstance(browser_filters, dict)
    assert isinstance(python_filters, dict)
    assert {
        key: browser_filters[key]
        for key in python_filters
    } == python_filters
    for field in ("coverage", "models", "trade_rows", "methodology"):
        assert browser[field] == python[field]


def _r2_worker_fixture(tmp_path: Path, schema_version: int = 5) -> dict[str, object]:
    base = _base_fixture(schema_version)
    data_root = tmp_path / "data"
    replay_relative = "simulation/shortterm-replay-aaaaaaaaaaaaaaaa.json.gz"
    replay_path = data_root / replay_relative
    replay_path.parent.mkdir(parents=True)
    raw = json.dumps(base, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    compressed = gzip.compress(raw, compresslevel=6, mtime=0)
    replay_path.write_bytes(compressed)
    descriptor = {
        "path": f"data/{replay_relative}",
        "bytes": len(compressed),
        "sha256": hashlib.sha256(compressed).hexdigest(),
        "schema_version": schema_version,
        "base_id": base["base_id"],
        "membership_fingerprint": base["meta"]["membership_fingerprint"],  # type: ignore[index]
        "universe_count": 2,
        "snapshot_scanned_at": base["meta"]["snapshot_scanned_at"],  # type: ignore[index]
        "replay_count": 2,
        "encoding": "gzip",
        "uncompressed_bytes": len(raw),
    }
    prepared = public_r2_release.prepare_release(
        data_root=data_root,
        descriptor=descriptor,
        shard_symbol_count=1,
        expected_universe_count=2,
        expected_membership_fingerprint=descriptor["membership_fingerprint"],
    )
    manifest = {"simulation_replay": {**descriptor, "r2": prepared.receipt}}
    return {
        "base": base,
        "manifest": manifest,
        "pages_path": f"/{descriptor['path']}",
        "pages_bytes": base64.b64encode(compressed).decode("ascii"),
        "shards": {
            item.relative_path: base64.b64encode(item.content).decode("ascii")
            for item in prepared.objects
        },
    }


def _r2_session_worker_fixture(
    tmp_path: Path,
    schema_version: int = 5,
) -> dict[str, object]:
    base = _base_fixture(schema_version)
    data_root = tmp_path / "data"
    replay_relative = "simulation/shortterm-replay-aaaaaaaaaaaaaaaa.json.gz"
    replay_path = data_root / replay_relative
    replay_path.parent.mkdir(parents=True)
    raw = json.dumps(base, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    compressed = gzip.compress(raw, compresslevel=6, mtime=0)
    replay_path.write_bytes(compressed)
    descriptor = {
        "path": f"data/{replay_relative}",
        "bytes": len(compressed),
        "sha256": hashlib.sha256(compressed).hexdigest(),
        "schema_version": schema_version,
        "base_id": base["base_id"],
        "membership_fingerprint": base["meta"]["membership_fingerprint"],  # type: ignore[index]
        "universe_count": 2,
        "snapshot_scanned_at": base["meta"]["snapshot_scanned_at"],  # type: ignore[index]
        "replay_count": 2,
        "encoding": "gzip",
        "uncompressed_bytes": len(raw),
    }
    prepared = public_r2_release.prepare_session_block_release(
        data_root=data_root,
        descriptor=descriptor,
        session_block_size=21,
        expected_universe_count=2,
        expected_membership_fingerprint=descriptor["membership_fingerprint"],
    )
    return {
        "manifest": {"simulation_replay": {**descriptor, "r2": prepared.receipt}},
        "pages_path": f"/{descriptor['path']}",
        "pages_bytes": base64.b64encode(compressed).decode("ascii"),
        "objects": {
            item.relative_path: base64.b64encode(item.content).decode("ascii")
            for item in prepared.objects
        },
    }


def _browser_r2_worker_runs(tmp_path: Path, schema_version: int = 5) -> dict[str, object]:
    if not shutil.which("node"):
        pytest.skip("node is unavailable")
    fixture = _r2_worker_fixture(tmp_path, schema_version)
    output = tmp_path / "compiled-r2"
    subprocess.run(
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
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    static_path = next(output.rglob("staticSimulationBase.js"))
    worker_path = next(output.rglob("shorttermSimulation.worker.js"))
    worker_path.write_text(
        worker_path.read_text(encoding="utf-8")
        .replace('from "../api/staticSimulationBase"', 'from "../api/staticSimulationBase.js"')
        .replace('from "./shorttermSimulationEngine"', 'from "./shorttermSimulationEngine.js"'),
        encoding="utf-8",
    )
    script = r"""
import fs from 'node:fs';
const input = JSON.parse(fs.readFileSync(0, 'utf8'));
const staticReplay = await import(process.argv[1]);
const replayWorker = await import(process.argv[2]);
let mode = 'valid';
let activeR2 = 0;
let maxActiveR2 = 0;
let r2Fetches = 0;
let pagesFetches = 0;

globalThis.fetch = async (rawUrl) => {
  const url = String(rawUrl);
  if (url === '/data/manifest.json') {
    const manifest = structuredClone(input.manifest);
    if (mode === 'invalid-descriptor') manifest.simulation_replay.r2.release_id = '0'.repeat(64);
    if (mode === 'mutated-meta') manifest.simulation_replay.r2.base.meta.simulation_logic_version = 'tampered';
    if (mode === 'unsupported-schema') manifest.simulation_replay.schema_version = 7;
    return new Response(JSON.stringify(manifest), { status: 200, headers: { 'content-type': 'application/json' } });
  }
  if (url === input.pages_path) {
    pagesFetches += 1;
    return new Response(Buffer.from(input.pages_bytes, 'base64'), { status: 200 });
  }
  const prefix = `${staticReplay.STATIC_R2_REPLAY_ORIGIN}/`;
  if (url.startsWith(prefix)) {
    r2Fetches += 1;
    activeR2 += 1;
    maxActiveR2 = Math.max(maxActiveR2, activeR2);
    await new Promise((resolve) => setTimeout(resolve, 2));
    const key = url.slice(prefix.length);
    const encoded = input.shards[key];
    activeR2 -= 1;
    if (!encoded) return new Response('', { status: 404 });
    const bytes = Buffer.from(encoded, 'base64');
    if (mode === 'corrupt-r2' && r2Fetches === 2) bytes[0] ^= 0xff;
    return new Response(bytes, { status: 200 });
  }
  return new Response('', { status: 404 });
};

async function run(nextMode) {
  mode = nextMode;
  activeR2 = 0;
  maxActiveR2 = 0;
  r2Fetches = 0;
  pagesFetches = 0;
  const source = await staticReplay.fetchStaticShorttermSimulationBase();
  const base = source ? await replayWorker.decodeReplaySource(source) : null;
  return {
    delivery: source?.delivery ?? null,
    schema: base?.schema_version ?? null,
    codes: base?.symbol_meta?.map((row) => row.code) ?? [],
    r2Fetches,
    pagesFetches,
    maxActiveR2,
  };
}

async function workerRejectsSchema7() {
  const payload = structuredClone(input.base);
  payload.schema_version = 7;
  const bytes = new TextEncoder().encode(JSON.stringify(payload));
  try {
    await replayWorker.decodeReplaySource({
      delivery: 'pages-single-v1',
      schema_version: 7,
      base_id: payload.base_id,
      membership_fingerprint: payload.meta.membership_fingerprint,
      universe_count: payload.meta.universe_count,
      replay_count: payload.replays.length,
      snapshot_scanned_at: payload.meta.snapshot_scanned_at,
      encoding: 'identity',
      artifact_encoding: 'identity',
      transport_decoded: false,
      bytes: bytes.buffer,
      compressed_bytes: bytes.byteLength,
      uncompressed_bytes: bytes.byteLength,
    });
    return false;
  } catch {
    return true;
  }
}

process.stdout.write(JSON.stringify({
  valid: await run('valid'),
  corruptR2: await run('corrupt-r2'),
  invalidDescriptor: await run('invalid-descriptor'),
  mutatedMeta: await run('mutated-meta'),
  unsupportedSchema: await run('unsupported-schema'),
  workerRejectsSchema7: await workerRejectsSchema7(),
}));
"""
    completed = subprocess.run(
        [
            "node",
            "--experimental-specifier-resolution=node",
            "--input-type=module",
            "-e",
            script,
            static_path.as_uri(),
            worker_path.as_uri(),
        ],
        input=json.dumps(fixture, ensure_ascii=False),
        cwd=PUBLIC_WEB,
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    if completed.returncode != 0:
        raise RuntimeError(completed.stderr)
    return json.loads(completed.stdout)


def _browser_r2_session_worker_runs(
    tmp_path: Path,
    schema_version: int,
) -> dict[str, object]:
    if not shutil.which("node"):
        pytest.skip("node is unavailable")
    fixture = _r2_session_worker_fixture(tmp_path, schema_version)
    output = tmp_path / "compiled-r2-session"
    subprocess.run(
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
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    static_path = next(output.rglob("staticSimulationBase.js"))
    worker_path = next(output.rglob("shorttermSimulation.worker.js"))
    worker_path.write_text(
        worker_path.read_text(encoding="utf-8")
        .replace('from "../api/staticSimulationBase"', 'from "../api/staticSimulationBase.js"')
        .replace('from "./shorttermSimulationEngine"', 'from "./shorttermSimulationEngine.js"'),
        encoding="utf-8",
    )
    script = r"""
import fs from 'node:fs';
const input = JSON.parse(fs.readFileSync(0, 'utf8'));
if (input.mode === 'unsupported') {
  input.manifest.simulation_replay.schema_version = 7;
}
const staticReplay = await import(process.argv[1]);
const replayWorker = await import(process.argv[2]);
let r2Fetches = 0;
let pagesFetches = 0;

globalThis.fetch = async (rawUrl) => {
  const url = String(rawUrl);
  if (url === '/data/manifest.json') {
    return new Response(JSON.stringify(input.manifest), {
      status: 200,
      headers: { 'content-type': 'application/json' },
    });
  }
  if (url === input.pages_path) {
    pagesFetches += 1;
    return new Response(Buffer.from(input.pages_bytes, 'base64'), { status: 200 });
  }
  const prefix = `${staticReplay.STATIC_R2_REPLAY_ORIGIN}/`;
  if (url.startsWith(prefix)) {
    r2Fetches += 1;
    const encoded = input.objects[url.slice(prefix.length)];
    if (!encoded) return new Response('', { status: 404 });
    const bytes = Buffer.from(encoded, 'base64');
    if (input.mode === 'corrupt' && r2Fetches === 2) bytes[0] ^= 0xff;
    return new Response(bytes, { status: 200 });
  }
  return new Response('', { status: 404 });
};

const source = await staticReplay.fetchStaticShorttermSimulationBase();
const oneMonth = source ? await replayWorker.decodeReplaySource(source, '1m') : null;
const afterOneMonthFetches = r2Fetches;
const full = source ? await replayWorker.decodeReplaySource(source, '1y') : null;
const rowCount = (base) => base?.replays?.reduce((sum, replay) => sum + replay.rows.length, 0) ?? 0;

process.stdout.write(JSON.stringify({
  delivery: source?.delivery ?? null,
  schema: full?.schema_version ?? null,
  oneMonthRows: rowCount(oneMonth),
  fullRows: rowCount(full),
  afterOneMonthFetches,
  finalFetches: r2Fetches,
  pagesFetches,
}));
"""
    observed: dict[str, object] = {}
    for mode in ("valid", "corrupt", "unsupported"):
        completed = subprocess.run(
            [
                "node",
                "--experimental-specifier-resolution=node",
                "--input-type=module",
                "-e",
                script,
                static_path.as_uri(),
                worker_path.as_uri(),
            ],
            input=json.dumps({**fixture, "mode": mode}, ensure_ascii=False),
            cwd=PUBLIC_WEB,
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        if completed.returncode != 0:
            raise RuntimeError(completed.stderr)
        observed[mode] = json.loads(completed.stdout)
    return observed


def _browser_r2_session_concurrent_failure_run(tmp_path: Path) -> dict[str, object]:
    if not shutil.which("node"):
        pytest.skip("node is unavailable")
    fixture = _r2_session_worker_fixture(tmp_path)
    output = tmp_path / "compiled-r2-session-race"
    subprocess.run(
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
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    static_path = next(output.rglob("staticSimulationBase.js"))
    worker_path = next(output.rglob("shorttermSimulation.worker.js"))
    worker_path.write_text(
        worker_path.read_text(encoding="utf-8")
        .replace('from "../api/staticSimulationBase"', 'from "../api/staticSimulationBase.js"')
        .replace('from "./shorttermSimulationEngine"', 'from "./shorttermSimulationEngine.js"'),
        encoding="utf-8",
    )
    script = r"""
import fs from 'node:fs';
const input = JSON.parse(fs.readFileSync(0, 'utf8'));
const staticReplay = await import(process.argv[1]);
const replayWorker = await import(process.argv[2]);
const messages = [];
let pagesFetches = 0;
let r2Fetches = 0;
globalThis.postMessage = (message) => messages.push(message);

const oldestBlockKey = input.manifest.simulation_replay.r2.blocks[0].object_key;
globalThis.fetch = async (rawUrl) => {
  const url = String(rawUrl);
  if (url === '/data/manifest.json') {
    return new Response(JSON.stringify(input.manifest), {
      status: 200,
      headers: { 'content-type': 'application/json' },
    });
  }
  if (url === input.pages_path) {
    pagesFetches += 1;
    return new Response(Buffer.from(input.pages_bytes, 'base64'), { status: 200 });
  }
  const prefix = `${staticReplay.STATIC_R2_REPLAY_ORIGIN}/`;
  if (url.startsWith(prefix)) {
    r2Fetches += 1;
    const key = url.slice(prefix.length);
    const encoded = input.objects[key];
    if (!encoded) return new Response('', { status: 404 });
    await new Promise((resolve) => setTimeout(resolve, key === oldestBlockKey ? 5 : 15));
    const bytes = Buffer.from(encoded, 'base64');
    if (key === oldestBlockKey) bytes[0] ^= 0xff;
    return new Response(bytes, { status: 200 });
  }
  return new Response('', { status: 404 });
};

const waitFor = async (id) => {
  for (let attempt = 0; attempt < 200; attempt += 1) {
    const message = messages.find((candidate) => candidate.id === id);
    if (message) return message;
    await new Promise((resolve) => setTimeout(resolve, 2));
  }
  throw new Error(`worker response ${id} timed out`);
};
const query = (window) => ({
  window,
  industry: 'all',
  top_n: 1,
  min_total_score: 0,
  score_preset: 'default',
});
const source = await staticReplay.fetchStaticShorttermSimulationBase();
globalThis.onmessage({ data: { id: 1, type: 'initialize', source } });
globalThis.onmessage({ data: { id: 2, type: 'summarize', query: query('1y') } });
globalThis.onmessage({ data: { id: 3, type: 'summarize', query: query('1m') } });
await Promise.all([waitFor(1), waitFor(3)]);
globalThis.onmessage({ data: { id: 4, type: 'summarize', query: query('1y') } });
const finalMessage = await waitFor(4);

process.stdout.write(JSON.stringify({
  finalOk: finalMessage.ok,
  finalSessionCount: finalMessage.summary?.filters?.date_options?.length ?? 0,
  pagesFetches,
  r2Fetches,
}));
"""
    completed = subprocess.run(
        [
            "node",
            "--experimental-specifier-resolution=node",
            "--input-type=module",
            "-e",
            script,
            static_path.as_uri(),
            worker_path.as_uri(),
        ],
        input=json.dumps(fixture, ensure_ascii=False),
        cwd=PUBLIC_WEB,
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    if completed.returncode != 0:
        raise RuntimeError(completed.stderr)
    return json.loads(completed.stdout)


def test_browser_worker_matches_canonical_python_simulation(tmp_path: Path) -> None:
    base = _base_fixture()
    query = {
        "window": "1m",
        "industry": "all",
        "top_n": 1,
        "min_total_score": 50.0,
        "score_preset": "custom",
        "score_weights": {"rs": 70.0, "chart": 20.0, "quality": 10.0},
        "quality_weights": {"atr": 20.0, "gap20": 30.0, "gap60": 30.0, "vol_ratio": 20.0},
        "rs_score_parameters": {"gap_weight": 65.0, "similarity_weight": 35.0, "score_max": 100.0},
        "anomaly_risk_weights": {"max_penalty": 8.0},
    }
    expected = summarize_shortterm_simulation_base(
        base,
        window="1m",
        industry="all",
        top_n=1,
        min_total_score=50.0,
        score_preset="custom",
        score_weights=query["score_weights"],
        quality_weights=query["quality_weights"],
        rs_score_parameters=query["rs_score_parameters"],
        anomaly_risk_weights=query["anomaly_risk_weights"],
    )
    observed = _browser_summary(tmp_path, base, query)
    _assert_browser_python_core_equal(observed, expected)
    assert observed["filters"]["symbol_codes"] == []
    assert {
        option["key"] for option in observed["filters"]["symbol_options"]
    } == {"000001", "000002"}
    assert observed["coverage"]["excluded_symbols"] == 0


def test_browser_v3_keeps_missing_value_evidence_weight_unallocated(
    tmp_path: Path,
) -> None:
    base = _base_fixture()
    base["meta"]["anomaly_scoring_version"] = (  # type: ignore[index]
        "short-value-loan-composite-risk-v3"
    )
    for row in base["replays"][0]["rows"]:  # type: ignore[index]
        row["pattern_score"] = 100.0
    for row in base["anomaly_history"][0]["rows"]:  # type: ignore[index]
        row["short_trade_value_ratio"] = None
        row["short_trade_value_40d_multiple"] = None
    query = {
        "window": "1m",
        "top_n": 2,
        "min_total_score": 50.0,
        "score_preset": "custom",
        "score_weights": {"rs": 0.0, "chart": 100.0, "quality": 0.0},
        "anomaly_risk_weights": {"max_penalty": 10.0},
        "anomaly_score_parameters": {
            "short_window_weights": {
                "short_today": 50.0,
                "short_5d": 30.0,
                "short_20d": 20.0,
            },
            "composite_weights": {"short_flow": 85.0, "loan_balance": 15.0},
            "short_evidence_weights": {
                "volume_ratio_flow": 70.0,
                "trade_value_ratio": 15.0,
                "trade_value_spike": 15.0,
            },
            "short_ratio_risk_start_pct": 10.0,
            "short_ratio_risk_full_pct": 40.0,
            "short_value_ratio_risk_start_pct": 10.0,
            "short_value_ratio_risk_full_pct": 40.0,
            "short_value_multiple_risk_start": 2.0,
            "short_value_multiple_risk_full": 6.0,
            "loan_change_risk_start_pct": 10.0,
            "loan_change_risk_full_pct": 50.0,
            "loan_requires_short_confirmation": True,
            "net_short_balance_enabled": False,
        },
    }
    expected = summarize_shortterm_simulation_base(
        base,
        window="1m",
        top_n=2,
        min_total_score=50.0,
        score_preset="custom",
        score_weights=query["score_weights"],
        anomaly_risk_weights=query["anomaly_risk_weights"],
        anomaly_score_parameters=query["anomaly_score_parameters"],
    )
    legacy = deepcopy(base)
    legacy["meta"]["anomaly_scoring_version"] = "short-loan-composite-risk-v2"
    legacy_expected = summarize_shortterm_simulation_base(
        legacy,
        window="1m",
        top_n=2,
        min_total_score=50.0,
        score_preset="custom",
        score_weights=query["score_weights"],
        anomaly_risk_weights=query["anomaly_risk_weights"],
        anomaly_score_parameters=query["anomaly_score_parameters"],
    )
    observed = _browser_summary(tmp_path, base, query)

    assert (
        observed["filters"]["anomaly_score_parameters"]
        == expected["filters"]["anomaly_score_parameters"]
    )
    for field in ("coverage", "models", "trade_rows", "methodology"):
        assert observed[field] == expected[field]
    v3_entry = next(row for row in expected["trade_rows"] if row["code"] == "000001")
    legacy_entry = next(
        row for row in legacy_expected["trade_rows"] if row["code"] == "000001"
    )
    assert v3_entry["entry_score"] > legacy_entry["entry_score"]
    blank = deepcopy(base)
    blank["meta"]["anomaly_scoring_version"] = ""
    blank_expected = summarize_shortterm_simulation_base(
        blank,
        window="1m",
        top_n=2,
        min_total_score=50.0,
        score_preset="custom",
        score_weights=query["score_weights"],
        anomaly_risk_weights=query["anomaly_risk_weights"],
        anomaly_score_parameters=query["anomaly_score_parameters"],
    )
    blank_observed = _browser_summary(tmp_path / "blank", blank, query)
    assert blank_observed["trade_rows"] == blank_expected["trade_rows"]
    assert blank_observed["trade_rows"] == legacy_expected["trade_rows"]


def test_browser_worker_recomputes_when_rs_weight_changes(tmp_path: Path) -> None:
    base = _base_fixture()
    rs_query = {
        "window": "1m",
        "top_n": 1,
        "min_total_score": 50.0,
        "score_preset": "custom",
        "score_weights": {"rs": 80.0, "chart": 10.0, "quality": 10.0},
    }
    chart_query = {
        **rs_query,
        "score_weights": {"rs": 10.0, "chart": 80.0, "quality": 10.0},
    }
    rs_summary = _browser_summary(tmp_path / "rs", base, rs_query)
    chart_summary = _browser_summary(tmp_path / "chart", base, chart_query)
    assert rs_summary["trade_rows"] != chart_summary["trade_rows"]

def test_browser_worker_recomputes_when_rs_formula_weights_change(tmp_path: Path) -> None:
    base = _base_fixture()
    gap_query = {
        "window": "1m",
        "top_n": 1,
        "min_total_score": 50.0,
        "score_preset": "custom",
        "score_weights": {"rs": 100.0, "chart": 0.0, "quality": 0.0},
        "rs_score_parameters": {"gap_weight": 90.0, "similarity_weight": 10.0, "score_max": 100.0},
    }
    similarity_query = {
        **gap_query,
        "rs_score_parameters": {"gap_weight": 10.0, "similarity_weight": 90.0, "score_max": 100.0},
    }
    gap_summary = _browser_summary(tmp_path / "gap", base, gap_query)
    similarity_summary = _browser_summary(tmp_path / "similarity", base, similarity_query)
    assert gap_summary["trade_rows"]
    assert similarity_summary["trade_rows"]
    assert gap_summary["trade_rows"][0]["code"] == "000001"
    assert similarity_summary["trade_rows"][0]["code"] == "000002"


def test_browser_and_python_match_each_quality_component_axis(tmp_path: Path) -> None:
    base = _base_fixture()
    for row in base["replays"][0]["rows"]:  # type: ignore[index]
        row.update(atr=0.5, gap20=1.5, gap60=9.0, vol_ratio=2.8)
    for row in base["replays"][1]["rows"]:  # type: ignore[index]
        row.update(atr=2.8, gap20=7.0, gap60=2.0, vol_ratio=1.2)
    axes = ("atr", "gap20", "gap60", "vol_ratio")
    queries = [
        {
            "window": "1m",
            "top_n": 1,
            "min_total_score": 0.0,
            "score_preset": "custom",
            "score_weights": {"rs": 0.0, "chart": 0.0, "quality": 100.0},
            "quality_weights": {
                key: 100.0 if key == axis else 0.0 for key in axes
            },
            "anomaly_risk_weights": {"max_penalty": 0.0},
        }
        for axis in axes
    ]
    expected = [
        summarize_shortterm_simulation_base(
            base,
            window="1m",
            top_n=1,
            min_total_score=0.0,
            score_preset="custom",
            score_weights=query["score_weights"],
            quality_weights=query["quality_weights"],
            anomaly_risk_weights=query["anomaly_risk_weights"],
        )
        for query in queries
    ]
    observed = _browser_summaries(tmp_path, base, queries)

    for browser, python in zip(observed, expected):
        _assert_browser_python_core_equal(browser, python)
    assert [summary["trade_rows"][0]["code"] for summary in observed] == [
        "000001",
        "000001",
        "000002",
        "000002",
    ]


def test_browser_and_python_match_all_anomaly_internal_axes(tmp_path: Path) -> None:
    base = _base_fixture()
    common = {
        "window": "1m",
        "top_n": 2,
        "min_total_score": 0.0,
        "score_preset": "custom",
        "score_weights": {"rs": 50.0, "chart": 35.0, "quality": 15.0},
    }
    cases = [
        ({"short_today": 100.0, "short_5d": 0.0, "short_20d": 0.0}, {"short_flow": 100.0, "loan_balance": 0.0}, 40.0, 50.0, 10.0),
        ({"short_today": 0.0, "short_5d": 0.0, "short_20d": 100.0}, {"short_flow": 100.0, "loan_balance": 0.0}, 40.0, 50.0, 10.0),
        ({"short_today": 100.0, "short_5d": 0.0, "short_20d": 0.0}, {"short_flow": 0.0, "loan_balance": 100.0}, 40.0, 50.0, 10.0),
        ({"short_today": 100.0, "short_5d": 0.0, "short_20d": 0.0}, {"short_flow": 100.0, "loan_balance": 0.0}, 100.0, 100.0, 10.0),
        ({"short_today": 100.0, "short_5d": 0.0, "short_20d": 0.0}, {"short_flow": 100.0, "loan_balance": 0.0}, 40.0, 50.0, 2.0),
    ]
    queries: list[dict[str, object]] = []
    for windows, composite, short_full, loan_full, max_penalty in cases:
        queries.append(
            {
                **common,
                "anomaly_risk_weights": {"max_penalty": max_penalty},
                "anomaly_score_parameters": {
                    "short_window_weights": windows,
                    "composite_weights": composite,
                    "short_ratio_risk_start_pct": 10.0,
                    "short_ratio_risk_full_pct": short_full,
                    "loan_change_risk_start_pct": 10.0,
                    "loan_change_risk_full_pct": loan_full,
                    "loan_requires_short_confirmation": True,
                    "net_short_balance_enabled": False,
                },
            }
        )
    expected = [
        summarize_shortterm_simulation_base(
            base,
            window="1m",
            top_n=2,
            min_total_score=0.0,
            score_preset="custom",
            score_weights=query["score_weights"],
            anomaly_risk_weights=query["anomaly_risk_weights"],
            anomaly_score_parameters=query["anomaly_score_parameters"],
        )
        for query in queries
    ]
    observed = _browser_summaries(tmp_path, base, queries)

    for browser, python in zip(observed, expected):
        _assert_browser_python_core_equal(browser, python)
    assert len({json.dumps(summary["trade_rows"], sort_keys=True) for summary in observed}) == 5


@pytest.mark.parametrize("schema_version", (5, 6))
def test_browser_worker_loads_r2_shards_sequentially_and_falls_back_to_pages(
    tmp_path: Path,
    schema_version: int,
) -> None:
    observed = _browser_r2_worker_runs(tmp_path, schema_version)

    assert observed["valid"] == {
        "delivery": "r2-sharded-v1",
        "schema": schema_version,
        "codes": ["000001", "000002"],
        "r2Fetches": 2,
        "pagesFetches": 0,
        "maxActiveR2": 1,
    }
    assert observed["corruptR2"] == {
        "delivery": "r2-sharded-v1",
        "schema": schema_version,
        "codes": ["000001", "000002"],
        "r2Fetches": 2,
        "pagesFetches": 1,
        "maxActiveR2": 1,
    }
    assert observed["invalidDescriptor"] == {
        "delivery": "pages-single-v1",
        "schema": schema_version,
        "codes": ["000001", "000002"],
        "r2Fetches": 0,
        "pagesFetches": 1,
        "maxActiveR2": 0,
    }
    assert observed["mutatedMeta"] == {
        "delivery": "pages-single-v1",
        "schema": schema_version,
        "codes": ["000001", "000002"],
        "r2Fetches": 0,
        "pagesFetches": 1,
        "maxActiveR2": 0,
    }
    assert observed["unsupportedSchema"] == {
        "delivery": None,
        "schema": None,
        "codes": [],
        "r2Fetches": 0,
        "pagesFetches": 0,
        "maxActiveR2": 0,
    }
    assert observed["workerRejectsSchema7"] is True


@pytest.mark.parametrize("schema_version", (5, 6))
def test_browser_worker_loads_only_requested_session_blocks_and_reuses_cache(
    tmp_path: Path,
    schema_version: int,
) -> None:
    observed = _browser_r2_session_worker_runs(tmp_path, schema_version)

    assert observed["valid"] == {
        "delivery": "r2-session-blocks-v2",
        "schema": schema_version,
        "oneMonthRows": 42,
        "fullRows": 50,
        "afterOneMonthFetches": 2,
        "finalFetches": 3,
        "pagesFetches": 0,
    }
    assert observed["corrupt"] == {
        "delivery": "r2-session-blocks-v2",
        "schema": schema_version,
        "oneMonthRows": 50,
        "fullRows": 50,
        "afterOneMonthFetches": 2,
        "finalFetches": 2,
        "pagesFetches": 1,
    }
    assert observed["unsupported"] == {
        "delivery": None,
        "schema": None,
        "oneMonthRows": 0,
        "fullRows": 0,
        "afterOneMonthFetches": 0,
        "finalFetches": 0,
        "pagesFetches": 0,
    }


def test_browser_worker_concurrent_r2_failure_cannot_leave_partial_active_base(
    tmp_path: Path,
) -> None:
    observed = _browser_r2_session_concurrent_failure_run(tmp_path)

    assert observed == {
        "finalOk": True,
        "finalSessionCount": 25,
        "pagesFetches": 1,
        "r2Fetches": 3,
    }


def test_simulation_page_enables_summary_after_worker_replay_failure() -> None:
    source = (PUBLIC_WEB / "src" / "pages" / "public" / "SimulationPage.tsx").read_text(
        encoding="utf-8",
    )

    assert "(replayBase === null || staticReplayQuery.isError)" in source
    assert "(featureTapeSet === null || partitionedReplayQuery.isError)" in source


def test_browser_worker_filters_to_selected_symbols_without_server_work(tmp_path: Path) -> None:
    summary = _browser_summary(
        tmp_path,
        _base_fixture(),
        {
            "window": "1m",
            "top_n": 5,
            "min_total_score": 50.0,
            "symbol_codes": ["000002"],
        },
    )

    assert summary["filters"]["symbol_codes"] == ["000002"]
    assert summary["coverage"]["source_symbols"] == 2
    assert summary["coverage"]["simulated_symbols"] == 1
    assert {row["code"] for row in summary["trade_rows"]} <= {"000002"}
