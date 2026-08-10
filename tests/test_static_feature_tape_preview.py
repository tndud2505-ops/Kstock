from __future__ import annotations

import base64
import hashlib
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from domains.recommendation.simulation_service import (
    validate_shortterm_simulation_base_identity,
)
from scripts.build_shortterm_feature_tape import build_shortterm_feature_tape
from scripts.public_r2_feature_tape_release import (
    _canonical_bytes,
    attach_feature_tape_preview_to_temporary_manifest,
    build_feature_tape_preview_manifest_descriptor,
    prepare_feature_tape_release,
)
from tests.test_shortterm_feature_tape_pipeline import _base, _profile


ROOT = Path(__file__).resolve().parents[1]
PUBLIC_WEB = ROOT / "public-web"
R2_ORIGIN = "https://r2.test"


def _fixture(tmp_path: Path) -> dict[str, object]:
    base = _base()
    profile = _profile()
    identity = validate_shortterm_simulation_base_identity(base)
    tape = tmp_path / "tape"
    build_receipt = build_shortterm_feature_tape(
        base_payload=base,
        expected_base_identity=identity,
        selected_profile=profile,
        destination=tape,
        profile_window_sessions=21,
        block_session_count=1,
    )
    prepared = prepare_feature_tape_release(
        tape_root=tape,
        base_payload=base,
        expected_base_identity=identity,
        expected_tape_id=build_receipt["tape_id"],
        selected_profile=profile,
        profile_window_sessions=21,
    )
    preview_descriptor = build_feature_tape_preview_manifest_descriptor(prepared.receipt)
    by_key = {item.relative_path: item.content for item in prepared.objects}
    payloads: dict[str, str] = {}
    for object_descriptor in prepared.receipt["objects"]:
        content = by_key[object_descriptor["object_key"]]
        encoded = base64.b64encode(content).decode("ascii")
        payloads[f"{R2_ORIGIN}/{object_descriptor['object_key']}"] = encoded
        payloads[f"/{object_descriptor['pages_mirror_path']}"] = encoded
    receipt_bytes = _canonical_bytes(prepared.receipt, trailing_newline=True)
    receipt_reference = preview_descriptor["receipt"]
    encoded_receipt = base64.b64encode(receipt_bytes).decode("ascii")
    payloads[f"{R2_ORIGIN}/{receipt_reference['object_key']}"] = encoded_receipt
    payloads[f"/{receipt_reference['pages_mirror_path']}"] = encoded_receipt
    public_manifest_path = tmp_path / "attached-public-manifest.json"
    public_manifest_path.write_bytes(
        _canonical_bytes(
            {"unrelated_existing_field": {"preserved": True}},
            trailing_newline=True,
        )
    )
    attached_manifest = attach_feature_tape_preview_to_temporary_manifest(
        temporary_manifest_path=public_manifest_path,
        receipt=prepared.receipt,
    )
    assert attached_manifest["simulation_feature_tape_preview"] == preview_descriptor
    return {
        "static_manifest": attached_manifest,
        "expected_receipt": prepared.receipt,
        "payloads": payloads,
        "r2_origin": R2_ORIGIN,
    }


def _run_preview(tmp_path: Path, fixture: dict[str, object]) -> dict[str, object]:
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
    loader_path = next(output.rglob("staticFeatureTapePreview.js"))
    script = r"""
import fs from 'node:fs';
import crypto from 'node:crypto';
const input = JSON.parse(fs.readFileSync(0, 'utf8'));
const api = await import(process.argv[1]);
const decode = (encoded) => Uint8Array.from(Buffer.from(encoded, 'base64'));
const hash = (bytes) => crypto.createHash('sha256').update(bytes).digest('hex');
const canonical = (value) => {
  if (value === null || typeof value !== 'object') return JSON.stringify(value);
  if (Array.isArray(value)) return `[${value.map(canonical).join(',')}]`;
  return `{${Object.keys(value).sort().map(
    (key) => `${JSON.stringify(key)}:${canonical(value[key])}`,
  ).join(',')}}`;
};
const previewDescriptor = input.static_manifest.simulation_feature_tape_preview;
const manifestReceipt = input.expected_receipt;
const manifestObject = manifestReceipt.objects[0];
const blockObjects = manifestReceipt.objects.filter((row) => row.kind === 'feature-tape-block');
const r2Url = (object) => `${input.r2_origin}/${object.object_key}`;
const pagesUrl = (object) => `/${object.pages_mirror_path}`;
const calls = [];
const attempts = new Map();
const response = (bytes, declaredLength = bytes.byteLength) => new Response(bytes, {
  status: 200,
  headers: { 'content-length': String(declaredLength) },
});
const fetchFor = (mode) => async (rawUrl) => {
  const url = String(rawUrl);
  calls.push(`${mode}:${url}`);
  const attemptKey = `${mode}:${url}`;
  attempts.set(attemptKey, (attempts.get(attemptKey) ?? 0) + 1);
  const original = decode(input.payloads[url]);
  const isR2 = url.startsWith(input.r2_origin);
  const isManifest = url.endsWith('/manifest.json');
  const isReceipt = url.endsWith('/release-receipt.json');
  if (mode === 'receipt-network' && isR2 && isReceipt) throw new TypeError('network down');
  if (mode === 'receipt-http' && isR2 && isReceipt) return new Response('', { status: 503 });
  if (mode === 'receipt-length' && isR2 && isReceipt) return response(original, original.byteLength + 1);
  if (mode === 'receipt-hash' && isR2 && isReceipt) {
    const corrupt = Uint8Array.from(original); corrupt[corrupt.length - 2] ^= 1; return response(corrupt);
  }
  if (mode === 'manifest-network' && isR2 && isManifest) throw new TypeError('network down');
  if (mode === 'block-http' && isR2 && !isManifest && !isReceipt) return new Response('', { status: 503 });
  if (mode === 'block-length' && isR2 && !isManifest && !isReceipt) return response(original, original.byteLength + 1);
  if (mode === 'block-hash' && isR2 && !isManifest && !isReceipt) {
    const corrupt = Uint8Array.from(original); corrupt[corrupt.length - 1] ^= 1; return response(corrupt);
  }
  if (mode === 'bad-pages' && !isR2 && !isManifest && !isReceipt) {
    const corrupt = Uint8Array.from(original); corrupt[0] ^= 1; return response(corrupt);
  }
  if (mode === 'bad-pages' && isR2 && !isManifest && !isReceipt) return new Response('', { status: 503 });
  if (mode === 'bad-receipt-pages' && isR2 && isReceipt) return new Response('', { status: 503 });
  if (mode === 'bad-receipt-pages' && !isR2 && isReceipt) {
    const corrupt = Uint8Array.from(original); corrupt[0] ^= 1; return response(corrupt);
  }
  if (mode === 'abort-r2' && isR2) throw new DOMException('cancelled', 'AbortError');
  if (mode === 'abort-block-once' && isR2 && !isManifest && !isReceipt
    && (attempts.get(attemptKey) ?? 0) === 1) {
    throw new DOMException('cancelled block', 'AbortError');
  }
  if (mode === 'fail-once' && !isManifest && !isReceipt
    && (attempts.get(attemptKey) ?? 0) === 1) {
    return new Response('', { status: 503 });
  }
  return response(original);
};
const errors = {};
const capture = async (name, action) => {
  try { await action(); errors[name] = null; }
  catch (error) { errors[name] = `${error?.name ?? 'Error'}:${error?.message ?? error}`; }
};

const happy = await api.openStaticFeatureTapePreview(input.static_manifest, {
  fetchImpl: fetchFor('happy'), r2Origin: input.r2_origin,
});
const lastIndex = happy.handle.manifest.blocks.length - 1;
const beforeLast = calls.length;
const last = await happy.provider.readBlock(lastIndex);
const lastCalls = calls.slice(beforeLast);
await happy.provider.readBlock(lastIndex);
const lastCallsAfterCache = calls.slice(beforeLast);

const fallbackResults = {};
for (const mode of [
  'receipt-network', 'receipt-http', 'receipt-length', 'receipt-hash',
  'manifest-network', 'block-http', 'block-length', 'block-hash',
]) {
  const before = calls.length;
  const opened = await api.openStaticFeatureTapePreview(input.static_manifest, {
    fetchImpl: fetchFor(mode), r2Origin: input.r2_origin,
  });
  await opened.provider.readBlock(lastIndex);
  fallbackResults[mode] = calls.slice(before).filter((call) => call.startsWith(`${mode}:`));
}

await capture('badPages', async () => {
  const opened = await api.openStaticFeatureTapePreview(input.static_manifest, {
    fetchImpl: fetchFor('bad-pages'), r2Origin: input.r2_origin,
  });
  await opened.provider.readBlock(lastIndex);
});
await capture('badReceiptPages', async () => api.openStaticFeatureTapePreview(
  input.static_manifest,
  { fetchImpl: fetchFor('bad-receipt-pages'), r2Origin: input.r2_origin },
));
const beforeAbort = calls.length;
await capture('abort', async () => api.openStaticFeatureTapePreview(input.static_manifest, {
  fetchImpl: fetchFor('abort-r2'), r2Origin: input.r2_origin,
}));
const abortCalls = calls.slice(beforeAbort);

const semanticManifest = JSON.parse(Buffer.from(input.payloads[r2Url(manifestObject)], 'base64').toString('utf8'));
semanticManifest.authority_contract = 'invalid-even-though-transport-hash-is-valid';
const semanticBytes = Buffer.from(JSON.stringify(semanticManifest));
const semanticRoot = structuredClone(input.static_manifest);
const semanticReceipt = structuredClone(input.expected_receipt);
for (const collection of ['source_objects', 'objects']) {
  const receiptObject = semanticReceipt[collection][0];
  receiptObject.bytes = semanticBytes.byteLength;
  receiptObject.sha256 = hash(semanticBytes);
  receiptObject.uncompressed_bytes = semanticBytes.byteLength;
  receiptObject.uncompressed_sha256 = hash(semanticBytes);
}
const semanticPayloads = { ...input.payloads };
delete semanticReceipt.receipt_id;
semanticReceipt.receipt_id = hash(Buffer.from(canonical(semanticReceipt)));
const semanticReceiptBytes = Buffer.from(`${canonical(semanticReceipt)}\n`);
semanticRoot.simulation_feature_tape_preview.objects = semanticReceipt.objects;
semanticRoot.simulation_feature_tape_preview.receipt_id = semanticReceipt.receipt_id;
semanticRoot.simulation_feature_tape_preview.receipt.bytes = semanticReceiptBytes.byteLength;
semanticRoot.simulation_feature_tape_preview.receipt.sha256 = hash(semanticReceiptBytes);
semanticPayloads[`${input.r2_origin}/${previewDescriptor.receipt.object_key}`] = semanticReceiptBytes.toString('base64');
semanticPayloads[`/${previewDescriptor.receipt.pages_mirror_path}`] = semanticReceiptBytes.toString('base64');
semanticPayloads[`${input.r2_origin}/${semanticReceipt.objects[0].object_key}`] = semanticBytes.toString('base64');
semanticPayloads[`/${semanticReceipt.objects[0].pages_mirror_path}`] = semanticBytes.toString('base64');
const beforeSemantic = calls.length;
await capture('semantic', async () => api.openStaticFeatureTapePreview(semanticRoot, {
  r2Origin: input.r2_origin,
  fetchImpl: async (url) => {
    calls.push(`semantic:${url}`);
    return response(decode(semanticPayloads[String(url)]));
  },
}));
const semanticCalls = calls.slice(beforeSemantic);

const invalidReceipt = structuredClone(input.expected_receipt);
invalidReceipt.unexpected = true;
const invalidReceiptBytes = Buffer.from(`${canonical(invalidReceipt)}\n`);
const invalidReceiptRoot = structuredClone(input.static_manifest);
invalidReceiptRoot.simulation_feature_tape_preview.receipt.bytes = invalidReceiptBytes.byteLength;
invalidReceiptRoot.simulation_feature_tape_preview.receipt.sha256 = hash(invalidReceiptBytes);
const beforeInvalidReceipt = calls.length;
await capture('semanticReceipt', async () => api.openStaticFeatureTapePreview(
  invalidReceiptRoot,
  {
    r2Origin: input.r2_origin,
    fetchImpl: async (url) => {
      calls.push(`semantic-receipt:${url}`);
      return response(invalidReceiptBytes);
    },
  },
));
const semanticReceiptCalls = calls.slice(beforeInvalidReceipt);

const wrongPinRoot = structuredClone(input.static_manifest);
wrongPinRoot.simulation_feature_tape_preview.tape_id = 'f'.repeat(64);
const beforeWrongPin = calls.length;
await capture('wrongDescriptorPin', async () => api.openStaticFeatureTapePreview(
  wrongPinRoot,
  { fetchImpl: fetchFor('wrong-pin'), r2Origin: input.r2_origin },
));
const wrongPinCalls = calls.slice(beforeWrongPin);

const lru = await api.openStaticFeatureTapePreview(input.static_manifest, {
  fetchImpl: fetchFor('lru'), r2Origin: input.r2_origin,
});
const beforeLru = calls.length;
for (let index = 0; index < 4; index += 1) await lru.provider.readBlock(index);
await lru.provider.readBlock(0);
const lruCalls = calls.slice(beforeLru).filter((call) => call.startsWith('lru:'));

const isolatedA = await api.openStaticFeatureTapePreview(input.static_manifest, {
  fetchImpl: fetchFor('isolated'), r2Origin: input.r2_origin,
});
const isolatedB = await api.openStaticFeatureTapePreview(input.static_manifest, {
  fetchImpl: fetchFor('isolated'), r2Origin: input.r2_origin,
});
const beforeIsolation = calls.length;
await isolatedA.provider.readBlock(lastIndex);
await isolatedB.provider.readBlock(lastIndex);
const isolationCalls = calls.slice(beforeIsolation).filter((call) => call.startsWith('isolated:'));

let failOnceFetch = fetchFor('fail-once');
const failed = await api.openStaticFeatureTapePreview(input.static_manifest, {
  fetchImpl: failOnceFetch, r2Origin: input.r2_origin,
});
const beforeFailure = calls.length;
await capture('firstFailure', () => failed.provider.readBlock(lastIndex));
await failed.provider.readBlock(lastIndex);
const failureCalls = calls.slice(beforeFailure).filter((call) => call.startsWith('fail-once:'));

const cancelled = await api.openStaticFeatureTapePreview(input.static_manifest, {
  fetchImpl: fetchFor('abort-block-once'), r2Origin: input.r2_origin,
});
const beforeCancellation = calls.length;
await capture('firstCancellation', () => cancelled.provider.readBlock(lastIndex));
await cancelled.provider.readBlock(lastIndex);
const cancellationCalls = calls.slice(beforeCancellation)
  .filter((call) => call.startsWith('abort-block-once:'));

const clonedWorkerSource = structuredClone(happy.workerSource);
const reopened = await api.openStaticFeatureTapePreviewWorkerSource(clonedWorkerSource, {
  fetchImpl: fetchFor('worker'),
});
const beforeWorker = calls.length;
await reopened.provider.readBlock(lastIndex);
const workerCalls = calls.slice(beforeWorker).filter((call) => call.startsWith('worker:'));

const missing = await api.openStaticFeatureTapePreview({ unrelated: true }, {
  fetchImpl: fetchFor('missing'), r2Origin: input.r2_origin,
});
await capture('unknownReceiptField', async () => {
  const changed = structuredClone(input.static_manifest);
  changed.simulation_feature_tape_preview.extra = true;
  await api.openStaticFeatureTapePreview(changed, {
    fetchImpl: fetchFor('unknown'), r2Origin: input.r2_origin,
  });
});

process.stdout.write(JSON.stringify({
  identity: happy.identity,
  expectedIdentity: [manifestReceipt.release_id, manifestReceipt.tape_id,
    manifestObject.sha256, manifestReceipt.build_receipt_id].join(':'),
  runtimeConnected: happy.runtimeConnected,
  providerRuntimeConnected: happy.provider.runtimeConnected,
  lastIndex,
  lastSessions: last.sessions,
  lastCalls,
  lastCallsAfterCache,
  fallbackResults,
  errors,
  abortCalls,
  semanticCalls,
  semanticReceiptCalls,
  wrongPinCalls,
  lruCalls,
  firstBlockR2Count: lruCalls.filter((call) => call.endsWith(blockObjects[0].object_key)).length,
  isolationCalls,
  failureCalls,
  cancellationCalls,
  workerCalls,
  workerIdentity: reopened.identity,
  missing,
}));
"""
    run = subprocess.run(
        [
            "node",
            "--experimental-specifier-resolution=node",
            "--input-type=module",
            "-e",
            script,
            loader_path.as_uri(),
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


def test_static_feature_tape_preview_transport_cache_and_pins(tmp_path: Path) -> None:
    observed = _run_preview(tmp_path, _fixture(tmp_path))

    assert observed["identity"] == observed["expectedIdentity"]
    assert observed["workerIdentity"] == observed["identity"]
    assert observed["runtimeConnected"] is False
    assert observed["providerRuntimeConnected"] is False
    assert observed["lastIndex"] == 3
    assert observed["lastSessions"] == ["20260107"]
    assert len(observed["lastCalls"]) == 1
    assert "block-0003.bin.gz" in observed["lastCalls"][0]
    assert observed["lastCallsAfterCache"] == observed["lastCalls"]

    fallback = observed["fallbackResults"]
    for mode in ("receipt-network", "receipt-http", "receipt-length", "receipt-hash"):
        assert len(fallback[mode]) == 4
        assert fallback[mode][1].startswith(
            f"{mode}:/data/preview/feature-tape/"
        )
        assert fallback[mode][1].endswith("/release-receipt.json")
    assert len(fallback["manifest-network"]) == 4
    assert "/data/preview/feature-tape/" in fallback["manifest-network"][2]
    for mode in ("block-http", "block-length", "block-hash"):
        assert len(fallback[mode]) == 4
        assert fallback[mode][-1].startswith(f"{mode}:/data/preview/feature-tape/")

    assert "SHA-256 mismatch" in observed["errors"]["badPages"]
    assert "SHA-256 mismatch" in observed["errors"]["badReceiptPages"]
    assert observed["errors"]["abort"].startswith("AbortError:")
    assert len(observed["abortCalls"]) == 1
    assert "manifest identity payload" in observed["errors"]["semantic"]
    assert len(observed["semanticCalls"]) == 2
    assert all("/data/preview/" not in call for call in observed["semanticCalls"])
    assert "receipt fields are not exact" in observed["errors"]["semanticReceipt"]
    assert len(observed["semanticReceiptCalls"]) == 1
    assert "descriptor/receipt pin mismatch" in observed["errors"]["wrongDescriptorPin"]
    assert len(observed["wrongPinCalls"]) == 1

    assert len(observed["lruCalls"]) == 5
    assert observed["firstBlockR2Count"] == 2
    assert len(observed["isolationCalls"]) == 2
    assert "HTTP 503" in observed["errors"]["firstFailure"]
    assert len(observed["failureCalls"]) == 3
    assert observed["errors"]["firstCancellation"].startswith("AbortError:")
    assert len(observed["cancellationCalls"]) == 2
    assert len(observed["workerCalls"]) == 1
    assert observed["missing"] is None
    assert "fields are not exact" in observed["errors"]["unknownReceiptField"]


def test_static_feature_tape_preview_stays_out_of_legacy_runtime() -> None:
    source = (PUBLIC_WEB / "src" / "api" / "staticFeatureTapePreview.ts").read_text(
        encoding="utf-8"
    )
    assert "staticSimulationBase" not in source
    assert "shorttermSimulation.worker" not in source
    assert "SimulationPage" not in source
    assert "shortterm-replay" not in source
    assert "simulation_replay" not in source
    assert "runtimeConnected: false" in source
