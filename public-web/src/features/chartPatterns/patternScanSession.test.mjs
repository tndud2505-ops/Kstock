import test from "node:test";
import assert from "node:assert/strict";
import { buildSync } from "esbuild";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
async function compile(name) {
  const output = buildSync({ entryPoints: [resolve(here, name)], bundle: true, write: false, platform: "node", format: "esm" });
  return import(`data:text/javascript;base64,${Buffer.from(output.outputFiles[0].text).toString("base64")}`);
}
const { createPatternScanStore } = await compile("patternScanSession.ts");
const { createPatternScanSource, patternScanSource } = await compile("patternScanSource.ts");
const sleep = (ms = 0) => new Promise((resolve) => setTimeout(resolve, ms));
async function waitFor(condition) {
  const deadline = Date.now() + 2500;
  while (!condition()) { assert.ok(Date.now() < deadline, "job timed out"); await sleep(5); }
}
function fixtures(load) {
  const requests = [], analyses = [];
  const store = createPatternScanStore({ concurrency: 1,
    load: async (code, signal) => { requests.push(code); return load ? load(code, signal) : [{ date: code }]; },
    // Synthetic transport/session evidence; never written into market-data files.
    analyze: (candles, window) => {
      analyses.push([candles[0].date, window]);
      return { status: "ok", asOf: "20260918", bars: window, reason: "", matches: [] };
    },
  });
  return { store, requests, analyses };
}
async function finish(job) {
  const unsubscribe = job.subscribe(() => {});
  await waitFor(() => job.getSnapshot().done === job.getSnapshot().total && !job.getSnapshot().running);
  unsubscribe();
}

test("completed inspection survives detail/back with zero new requests or detection", async () => {
  const { store, requests, analyses } = fixtures();
  const first = store.get("source", ["000001", "000002"], 120);
  await finish(first);
  const restored = store.get("source", ["000002", "000001", "000001"], 120);
  assert.equal(restored, first);
  assert.equal(restored.getSnapshot().done, 2); // Available BEFORE subscription.
  await finish(restored);
  assert.equal(requests.length, 2);
  assert.equal(analyses.length, 2);
});

test("navigation interrupts only outstanding work; return resumes missing codes", async () => {
  let release;
  const { store, requests } = fixtures(async (code) => {
    if (code === "000002" && !release) return new Promise((resolve) => { release = () => resolve([{ date: code }]); });
    return [{ date: code }];
  });
  const job = store.get("source", ["000001", "000002", "000003"], 120);
  const unsubscribe = job.subscribe(() => {});
  await waitFor(() => Boolean(release));
  unsubscribe();
  assert.equal(job.getSnapshot().done, 1);
  assert.equal(job.getSnapshot().errors, 0);
  assert.equal(job.getSnapshot().paused, false);
  release(); // Simulate a transport ignoring AbortSignal: stale work must be ignored.
  await sleep();
  assert.equal(job.getSnapshot().done, 1);
  await finish(job);
  assert.deepEqual(requests, ["000001", "000002", "000002", "000003"]);
});

test("trailing progress is published while the last request is still pending", async () => {
  let release;
  const { store } = fixtures((code) => code === "000002"
    ? new Promise((resolve) => { release = () => resolve([{ date: code }]); })
    : Promise.resolve([{ date: code }]));
  const job = store.get("source", ["000001", "000002"], 120);
  const off = job.subscribe(() => {});
  await waitFor(() => job.getSnapshot().done === 1);
  assert.equal(job.getSnapshot().running, true);
  release();
  await waitFor(() => job.getSnapshot().done === 2);
  off();
});

test("manual stop remains stopped across unmount; resume keeps successful results", async () => {
  let held = false;
  const { store, requests } = fixtures(async (code, signal) => {
    if (code === "000002" && !held) {
      held = true;
      return new Promise((_, reject) => signal.addEventListener("abort", () => reject(new Error("aborted")), { once: true }));
    }
    return [{ date: code }];
  });
  const job = store.get("source", ["000001", "000002", "000003"], 120);
  const off = job.subscribe(() => {});
  await waitFor(() => held);
  job.stop(); off();
  const back = job.subscribe(() => {});
  await sleep(10);
  assert.equal(job.getSnapshot().done, 1);
  assert.equal(job.getSnapshot().paused, true);
  assert.equal(requests.length, 2);
  job.resume();
  await waitFor(() => job.getSnapshot().done === 3);
  assert.equal(requests.filter((code) => code === "000001").length, 1);
  assert.equal(job.getSnapshot().errors, 0);
  back();
});

test("retry requests only failed codes and never rechecks successes", async () => {
  let fail = true;
  const { store, requests, analyses } = fixtures(async (code) => {
    if (code === "000002" && fail) throw new Error("network");
    return [{ date: code }];
  });
  const job = store.get("source", ["000001", "000002"], 120);
  await finish(job);
  assert.equal(job.getSnapshot().errors, 1);
  await finish(job); // Back alone is not an error-retry loop.
  assert.equal(requests.length, 2);
  fail = false; job.resume(); await finish(job);
  assert.deepEqual(requests, ["000001", "000002", "000002"]);
  assert.equal(analyses.length, 2);
});

test("subset and period changes reuse candles; recent/stage/kind do not own jobs", async () => {
  const { store, requests, analyses } = fixtures();
  await finish(store.get("source", ["000001", "000002"], 120));
  await finish(store.get("source", ["000002"], 120));
  await finish(store.get("source", ["000002"], 60));
  await finish(store.get("source", ["000002"], 120));
  assert.equal(requests.length, 2);
  assert.equal(analyses.length, 3);
});

test("changed publication identity invalidates results even with identical symbols", async () => {
  const { store, requests } = fixtures();
  await finish(store.get("old", ["000001"], 120));
  const next = store.get("repaired", ["000001"], 120);
  assert.equal(next.getSnapshot().done, 0);
  await finish(next);
  assert.equal(requests.length, 2);
});

test("StrictMode subscription probe does not start duplicate downloads", async () => {
  const { store, requests } = fixtures();
  const job = store.get("source", ["000001"], 120);
  job.subscribe(() => {})();
  await finish(job);
  assert.equal(requests.length, 1);
});

test("source identity ignores row order and download time, catches same-date chart repair", () => {
  const snapshot = { snapshot: { scanned_at: "2026-09-18" }, rows: [{ code: "000001", current_price: 100 }, { code: "000002", current_price: 200 }] };
  const manifest = { stock_exports: [{ code: "000001", chart_sha256: "original" }, { code: "000002", chart_sha256: "second" }] };
  const first = createPatternScanSource(snapshot, manifest);
  assert.equal(first, createPatternScanSource({ ...snapshot, rows: [...snapshot.rows].reverse(), dataUpdatedAt: 99 }, { stock_exports: [...manifest.stock_exports].reverse() }));
  assert.notEqual(first, createPatternScanSource(snapshot, { stock_exports: [{ code: "000001", chart_sha256: "repaired" }, manifest.stock_exports[1]] }));
  assert.equal(patternScanSource({ ...snapshot, pattern_scan_source: first }), first);
  assert.equal(patternScanSource(undefined), "");
});

test("empty universe completes without requests", async () => {
  const { store, requests } = fixtures();
  await finish(store.get("source", [], 120));
  assert.equal(requests.length, 0);
});
