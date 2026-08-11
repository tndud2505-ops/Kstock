from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
PUBLIC_WEB = ROOT / "public-web"


def _run_preview_worker_harness(tmp_path: Path) -> dict[str, object]:
    if not shutil.which("node"):
        pytest.skip("node is unavailable")
    output = tmp_path / "compiled-preview-worker"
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
    worker_path = next(output.rglob("shorttermSimulation.worker.js"))
    worker_path.write_text(
        worker_path.read_text(encoding="utf-8")
        .replace('from "../api/staticSimulationBase"', 'from "../api/staticSimulationBase.js"')
        .replace('from "./shorttermSimulationEngine"', 'from "./shorttermSimulationEngine.js"'),
        encoding="utf-8",
    )
    script = r"""
const messages = [];
globalThis.postMessage = (message) => messages.push(message);
await import(process.argv[1]);

const sessions = Array.from(
  { length: 252 },
  (_, index) => `2025${String(index + 1).padStart(4, '0')}`,
);
const blockSessions = Array.from(
  { length: 4 },
  (_, index) => sessions.slice(index * 63, (index + 1) * 63),
);
const metadata = {
  schema_version: 5,
  max_window: '1y',
  base_id: 'a'.repeat(64),
  symbol_meta: [{ code: '000001', name: 'preview-one', group_key: 'group-a', rs_score: 80 }],
  sessions,
  blocks: blockSessions.map((items, index) => ({ index, sessions: items })),
  meta: {
    base_id: 'a'.repeat(64),
    universe_count: 1,
    membership_fingerprint: 'b'.repeat(64),
    snapshot_scanned_at: '2026-08-07T15:30:00+09:00',
    anomaly_history_mode: 'unavailable_not_scored',
    anomaly_history_row_count: 0,
    replay_row_count: 252,
    rs_component_row_count: 252,
    rs_component_coverage_ratio: 1,
  },
};

const rowFor = (session, sessionIndex) => {
  const price = 100 + sessionIndex * 0.2;
  const active = sessionIndex % 10 >= 1 && sessionIndex % 10 <= 4;
  return {
    code: '000001',
    row: {
      date: session,
      open: price,
      high: price + 1,
      low: price - 1,
      close: price + 0.4,
      trade_setup: active ? 'breakout' : 'none',
      trade_side: active ? 'long' : '',
      total_score: 0,
      pattern_score: 80,
      rs_score: 80,
      rs_gap: 80,
      similarity: 0.2,
      quality_score: 70,
      gap20: 2,
      gap60: 3,
      atr: 1,
      vol_ratio: 1.2,
      stop_loss: price - 50,
      target_1: price + 50,
    },
    anomaly: null,
  };
};
const blocks = blockSessions.map((items, index) => ({
  index,
  sessions: items,
  rows: items.map((session) => rowFor(session, sessions.indexOf(session))),
}));

const hostStats = new Map();
const connect = (label, delayMs) => {
  const channel = new MessageChannel();
  const stats = { reads: [], active: 0, maxActive: 0 };
  hostStats.set(label, stats);
  channel.port1.onmessage = (event) => {
    if (event.data?.type !== 'read-block') return;
    const { requestId, index } = event.data;
    stats.reads.push(index);
    stats.active += 1;
    stats.maxActive = Math.max(stats.maxActive, stats.active);
    setTimeout(() => {
      stats.active -= 1;
      channel.port1.postMessage({ requestId, ok: true, block: blocks[index] });
    }, delayMs);
  };
  channel.port1.start();
  return channel.port2;
};

const send = (data) => globalThis.onmessage({ data });
const waitFor = async (id) => {
  for (let attempt = 0; attempt < 1000; attempt += 1) {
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

send({
  id: 1,
  type: 'initialize-preview',
  source: { identity: 'source-a', runtimeConnected: false, metadata },
  blockPort: connect('source-a', 20),
});
await waitFor(1);
send({ id: 2, type: 'summarize-preview', query: query('1y') });
await new Promise((resolve) => setTimeout(resolve, 2));
send({ id: 3, type: 'summarize-preview', query: query('1m') });
send({ id: 4, type: 'summarize-preview', query: query('3m') });
const rapid = await Promise.all([waitFor(2), waitFor(3), waitFor(4)]);

send({ id: 5, type: 'summarize-preview', query: query('1y') });
await new Promise((resolve) => setTimeout(resolve, 2));
send({
  id: 6,
  type: 'initialize-preview',
  source: { identity: 'source-b', runtimeConnected: false, metadata },
  blockPort: connect('source-b', 1),
});
const replaced = await Promise.all([waitFor(5), waitFor(6)]);
await new Promise((resolve) => setTimeout(resolve, 0));
send({ id: 7, type: 'summarize-preview', query: query('1m') });
const final = await waitFor(7);

process.stdout.write(JSON.stringify({
  rapid: rapid.map((message) => ({
    id: message.id,
    ok: message.ok,
    type: message.type,
    superseded: message.superseded ?? false,
    hasMessage: Object.prototype.hasOwnProperty.call(message, 'message'),
    sessionCount: message.summary?.filters?.date_options?.length ?? 0,
  })),
  replaced: replaced.map((message) => ({
    id: message.id,
    ok: message.ok,
    type: message.type,
    superseded: message.superseded ?? false,
    hasMessage: Object.prototype.hasOwnProperty.call(message, 'message'),
  })),
  final: {
    ok: final.ok,
    type: final.type,
    sessionCount: final.summary?.filters?.date_options?.length ?? 0,
  },
  sourceA: hostStats.get('source-a'),
  sourceB: hostStats.get('source-b'),
}), () => process.exit(0));
"""
    completed = subprocess.run(
        [
            "node",
            "--input-type=module",
            "-e",
            script,
            worker_path.as_uri(),
        ],
        cwd=PUBLIC_WEB,
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )
    if completed.returncode != 0:
        raise RuntimeError(completed.stderr)
    return json.loads(completed.stdout)


def _run_preview_client_harness(tmp_path: Path) -> dict[str, object]:
    if not shutil.which("node"):
        pytest.skip("node is unavailable")
    output = tmp_path / "compiled-preview-client"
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
    client_path = next(output.rglob("shorttermSimulationWorkerClient.js"))
    script = r"""
const initIdentities = [];
class FakeWorker {
  onmessage = null;
  onerror = null;

  postMessage(message) {
    if (message.type === 'initialize-preview') {
      initIdentities.push(message.source.identity);
      message.blockPort.close();
      const delay = message.source.identity === 'source-a' ? 20 : 1;
      setTimeout(() => this.onmessage?.({
        data: { id: message.id, ok: true, type: 'initialized-preview' },
      }), delay);
      return;
    }
    if (message.type === 'summarize-preview') {
      const superseded = message.query.window === '6m';
      setTimeout(() => this.onmessage?.({
        data: superseded
          ? { id: message.id, ok: false, type: 'superseded', superseded: true }
          : {
              id: message.id,
              ok: true,
              type: 'summary-preview',
              summary: { marker: message.query.window },
            },
      }), 1);
    }
  }

  terminate() {}
}
globalThis.Worker = FakeWorker;
const client = await import(process.argv[1]);
const metadata = {
  schema_version: 5,
  max_window: '1y',
  base_id: 'a'.repeat(64),
  symbol_meta: [{ code: '000001', name: 'one', group_key: 'g', rs_score: 1 }],
  sessions: ['20250101'],
  blocks: [{ index: 0, sessions: ['20250101'] }],
  meta: { universe_count: 1 },
};
const source = (identity) => ({
  identity,
  runtimeConnected: false,
  provider: {
    runtimeConnected: false,
    metadata,
    readBlock: async () => ({ index: 0, sessions: ['20250101'], rows: [] }),
  },
});
const settle = (promise) => promise.then(
  (value) => ({ ok: true, marker: value.marker }),
  (error) => ({ ok: false, name: error.name }),
);
const first = settle(client.summarizePreviewShorttermSimulation(
  source('source-a'),
  { window: '1m' },
));
const latestSource = source('source-b');
const latest = settle(client.summarizePreviewShorttermSimulation(
  latestSource,
  { window: '3m' },
));
const raced = await Promise.all([first, latest]);
const cancelled = await settle(client.summarizePreviewShorttermSimulation(
  latestSource,
  { window: '6m' },
));
process.stdout.write(JSON.stringify({ raced, cancelled, initIdentities }), () => process.exit(0));
"""
    completed = subprocess.run(
        ["node", "--input-type=module", "-e", script, client_path.as_uri()],
        cwd=PUBLIC_WEB,
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )
    if completed.returncode != 0:
        raise RuntimeError(completed.stderr)
    return json.loads(completed.stdout)


def test_preview_worker_is_latest_wins_bounded_and_source_pinned(tmp_path: Path) -> None:
    observed = _run_preview_worker_harness(tmp_path)

    assert observed["rapid"] == [
        {
            "id": 2,
            "ok": False,
            "type": "superseded",
            "superseded": True,
            "hasMessage": False,
            "sessionCount": 0,
        },
        {
            "id": 3,
            "ok": False,
            "type": "superseded",
            "superseded": True,
            "hasMessage": False,
            "sessionCount": 0,
        },
        {
            "id": 4,
            "ok": True,
            "type": "summary-preview",
            "superseded": False,
            "hasMessage": False,
            "sessionCount": 63,
        },
    ]
    assert observed["replaced"] == [
        {
            "id": 5,
            "ok": False,
            "type": "superseded",
            "superseded": True,
            "hasMessage": False,
        },
        {
            "id": 6,
            "ok": True,
            "type": "initialized-preview",
            "superseded": False,
            "hasMessage": False,
        },
    ]
    assert observed["final"] == {
        "ok": True,
        "type": "summary-preview",
        "sessionCount": 21,
    }
    # One engine owns the provider at a time; the replaced 1m request never reads.
    assert observed["sourceA"]["maxActive"] == 1
    assert observed["sourceA"]["reads"][:3] == [0, 3, 3]
    # A 1m request touches the final block only (twice for the exact two-pass replay).
    assert observed["sourceB"]["maxActive"] == 1
    assert observed["sourceB"]["reads"] == [3, 3]


def test_preview_client_settles_initialization_race_and_supersession(tmp_path: Path) -> None:
    observed = _run_preview_client_harness(tmp_path)

    assert observed == {
        "raced": [
            {"ok": False, "name": "ShorttermSimulationSupersededError"},
            {"ok": True, "marker": "3m"},
        ],
        "cancelled": {
            "ok": False,
            "name": "ShorttermSimulationSupersededError",
        },
        "initIdentities": ["source-a", "source-b"],
    }


def test_partitioned_public_simulation_uses_preview_worker_without_order_authority() -> None:
    worker_source = (
        PUBLIC_WEB / "src" / "simulation" / "shorttermSimulation.worker.ts"
    ).read_text(encoding="utf-8")
    client_source = (
        PUBLIC_WEB / "src" / "simulation" / "shorttermSimulationWorkerClient.ts"
    ).read_text(encoding="utf-8")
    page_source = (
        PUBLIC_WEB / "src" / "pages" / "public" / "SimulationPage.tsx"
    ).read_text(encoding="utf-8")

    assert 'type: "initialize-preview"' in worker_source
    assert 'type: "summarize-preview"' in worker_source
    assert "queuedPreviewRequest" in worker_source
    assert "summarizeStaticShorttermSimulation" in client_source
    assert "summarizePreviewShorttermSimulation" in client_source
    assert "summarizePreviewShorttermSimulation" in page_source
    assert "fetchStaticShorttermFeatureTapeSet" in page_source
    assert "staticFeatureTapePreview" not in page_source
