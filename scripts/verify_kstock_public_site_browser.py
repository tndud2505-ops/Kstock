"""Verify real KSTOCK public-site search, RS controls, and replay Worker behavior."""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
import time
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urljoin, urlsplit


ROOT = Path(__file__).resolve().parents[1]
NUMBER_PATTERN = re.compile(r"[-+]?\d+(?:\.\d+)?")
R2_PUBLIC_ORIGIN = "https://data.kstockclock.com"


def _load_object(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(payload, dict):
        raise RuntimeError(f"expected a JSON object: {path}")
    return payload


def _classify_replay_requests(
    *,
    replay: dict[str, Any],
    requests: list[str],
    require_r2_primary: bool,
) -> dict[str, Any]:
    pages_requests = [url for url in requests if "/data/simulation/shortterm-replay-" in url]
    r2_requests = [
        url
        for url in requests
        if url.startswith(f"{R2_PUBLIC_ORIGIN}/releases/")
        and "/simulation/shortterm-replay-" in url
    ]
    r2 = replay.get("r2")
    expected_r2_urls: list[str] = []
    if isinstance(r2, dict):
        shards = r2.get("shards")
        if isinstance(shards, list):
            for shard in shards:
                object_key = str(shard.get("object_key") or "") if isinstance(shard, dict) else ""
                if object_key:
                    expected_r2_urls.append(f"{R2_PUBLIC_ORIGIN}/{object_key}")

    if expected_r2_urls and r2_requests == expected_r2_urls and not pages_requests:
        return {
            "delivery": "r2-sharded-v1",
            "r2_request_count": len(r2_requests),
            "r2_requests": r2_requests,
            "pages_replay_request": None,
        }

    pages_fallback_ok = (
        len(pages_requests) == 1
        and r2_requests == expected_r2_urls[: len(r2_requests)]
    )
    if pages_fallback_ok and not require_r2_primary:
        return {
            "delivery": "pages-single-v1-fallback" if expected_r2_urls else "pages-single-v1",
            "r2_request_count": len(r2_requests),
            "r2_requests": r2_requests,
            "pages_replay_request": pages_requests[0],
        }

    if require_r2_primary:
        raise RuntimeError(
            "R2 primary delivery was required but the browser did not fetch every sealed shard "
            f"without Pages fallback: expected={expected_r2_urls} r2={r2_requests} pages={pages_requests}"
        )
    raise RuntimeError(
        "static replay network contract failed: "
        f"expected_r2={expected_r2_urls} r2={r2_requests} pages={pages_requests}"
    )


def _classify_feature_tape_set_requests(
    *,
    feature_set: dict[str, Any],
    requests: list[str],
    require_r2_primary: bool,
) -> dict[str, Any]:
    if require_r2_primary:
        raise RuntimeError("R2 primary is not yet available for the partitioned feature-tape set")
    objects = feature_set.get("objects")
    if not isinstance(objects, list) or not objects:
        raise RuntimeError("feature-tape set object inventory is missing")
    allowed = {
        "/" + str(row.get("path") or "")
        for row in objects
        if isinstance(row, dict)
    }
    observed = [
        url
        for url in requests
        if "/data/simulation/feature-tape-sets/" in url
    ]
    observed_paths = [urlsplit(url).path for url in observed]
    if any(path not in allowed for path in observed_paths):
        raise RuntimeError("feature-tape set fetched an object outside its sealed inventory")
    required_manifests = {
        path for path in allowed if path.endswith("/manifest.json")
    }
    if not required_manifests.issubset(set(observed_paths)):
        raise RuntimeError("feature-tape set did not fetch every sealed manifest")
    block_requests = [path for path in observed_paths if path.endswith(".bin.gz")]
    if len(set(block_requests)) < int(feature_set.get("partition_count") or 0):
        raise RuntimeError("feature-tape set did not fetch one block per partition")
    if any("/shortterm-replay-" in url for url in requests):
        raise RuntimeError("partitioned simulation unexpectedly fetched the legacy replay")
    return {
        "delivery": "pages-feature-tape-set-v1",
        "object_request_count": len(observed_paths),
        "unique_object_request_count": len(set(observed_paths)),
        "block_request_count": len(block_requests),
        "pages_replay_request": None,
    }


def _finite(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    numeric = float(value)
    return numeric if math.isfinite(numeric) else None


def _choose_search_row(rows: list[dict[str, Any]]) -> dict[str, Any]:
    for row in rows:
        if str(row.get("code") or "").strip() and str(row.get("name") or "").strip():
            return row
    raise RuntimeError("scan snapshot has no searchable stock row")


def _choose_rs_row(rows: list[dict[str, Any]]) -> dict[str, Any]:
    candidates: list[tuple[float, dict[str, Any]]] = []
    for row in rows:
        gap = _finite(row.get("rs_gap"))
        similarity = _finite(row.get("similarity"))
        if gap is None or similarity is None:
            continue
        gap_component = min(100.0, max(0.0, gap))
        similarity_component = min(100.0, max(0.0, similarity * 100 if abs(similarity) <= 1 else similarity))
        candidates.append((abs(gap_component - similarity_component), row))
    if not candidates:
        raise RuntimeError("scan snapshot has no row with both rs_gap and similarity")
    difference, selected = max(candidates, key=lambda item: item[0])
    if difference < 0.2:
        raise RuntimeError("RS raw components do not provide an observable weight-change candidate")
    return selected


def _score_component(row: dict[str, Any], key: str) -> float:
    value = _finite(row.get(key))
    if value is None:
        raise RuntimeError(f"RS component is missing: {key}")
    if key == "similarity" and abs(value) <= 1:
        value *= 100
    return round(min(100.0, max(0.0, value)) + 1e-9, 1)


def _wait_for(
    predicate: Callable[[], Any],
    *,
    timeout_seconds: float = 15,
    detail: str,
) -> Any:
    deadline = time.monotonic() + timeout_seconds
    last_value: Any = None
    while time.monotonic() < deadline:
        last_value = predicate()
        if last_value is not None:
            return last_value
        time.sleep(0.1)
    raise RuntimeError(f"timed out waiting for {detail}; last={last_value!r}")


def _number_from_text(value: str) -> float:
    match = NUMBER_PATTERN.search(value.replace(",", ""))
    if not match:
        raise RuntimeError(f"numeric display was not found: {value!r}")
    return float(match.group(0))


def _set_range(locator: Any, value: float) -> None:
    locator.fill(str(value))


WORKER_TRACE_SCRIPT = r"""
(() => {
  const NativeWorker = window.Worker;
  window.__kstockHarnessWorkerTrace = [];
  window.Worker = function (...args) {
    const worker = new NativeWorker(...args);
    const nativePostMessage = worker.postMessage.bind(worker);
    worker.postMessage = (message, ...rest) => {
      if (message?.type === "initialize" || message?.type === "initialize-preview") {
        const metadata = message.source?.metadata;
        const previewCount = metadata?.symbol_meta?.length ?? null;
        window.__kstockHarnessWorkerTrace.push({
          direction: "to",
          id: message.id,
          type: message.type,
          at: performance.now(),
          baseId: message.source?.base_id ?? metadata?.base_id,
          replayCount: message.source?.replay_count ?? previewCount,
          symbolCount: message.source?.universe_count ?? previewCount,
          universeCount: message.source?.universe_count ?? previewCount,
          encoding: message.source?.encoding ?? null,
          artifactEncoding: message.source?.artifact_encoding ?? null,
          transportDecoded: message.source?.transport_decoded ?? null,
          compressedBytes: message.source?.compressed_bytes ?? null,
          uncompressedBytes: message.source?.uncompressed_bytes ?? null,
        });
      } else if (message?.type === "summarize" || message?.type === "summarize-preview") {
        window.__kstockHarnessWorkerTrace.push({
          direction: "to",
          id: message.id,
          type: message.type,
          query: message.query,
        });
      }
      return nativePostMessage(message, ...rest);
    };
    worker.addEventListener("message", (event) => {
      const message = event.data;
      if (message?.type === "initialized" || message?.type === "initialized-preview") {
        window.__kstockHarnessWorkerTrace.push({
          direction: "from",
          id: message.id,
          type: message.type,
          ok: message.ok,
          at: performance.now(),
          replayCount: message.replayCount ?? message.symbolCount ?? null,
          symbolCount: message.symbolCount ?? null,
          universeCount: message.universeCount ?? message.symbolCount ?? null,
        });
      } else if (message?.type === "summary" || message?.type === "summary-preview") {
        window.__kstockHarnessWorkerTrace.push({
          direction: "from",
          id: message.id,
          type: message.type,
          ok: message.ok,
          topN: message.summary?.filters?.top_n,
          minimumScore: message.summary?.filters?.min_total_score,
          simulatedSymbols: message.summary?.coverage?.simulated_symbols,
          tradeCount: message.summary?.models?.recommendation_lifecycle?.trade_count,
        });
      }
    });
    return worker;
  };
  window.Worker.prototype = NativeWorker.prototype;
})();
"""


def _trace(page: Any) -> list[dict[str, Any]]:
    return page.evaluate("() => window.__kstockHarnessWorkerTrace || []")


def _latest_trace(page: Any, *, direction: str, message_type: str) -> dict[str, Any] | None:
    matches = [
        row
        for row in _trace(page)
        if row.get("direction") == direction and row.get("type") == message_type
    ]
    return matches[-1] if matches else None


def _launch_browser(playwright: Any) -> Any:
    errors: list[str] = []
    for kwargs in (
        {"headless": True, "channel": "msedge"},
        {"headless": True, "channel": "chrome"},
        {"headless": True},
    ):
        try:
            return playwright.chromium.launch(**kwargs)
        except Exception as exc:  # noqa: BLE001 - keep all browser fallback evidence.
            errors.append(f"{kwargs}: {type(exc).__name__}: {exc}")
    raise RuntimeError("; ".join(errors))


def verify_site(
    *,
    base_url: str,
    data_root: Path,
    timeout_ms: int,
    screenshot_path: Path,
    require_r2_primary: bool = False,
) -> dict[str, Any]:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise RuntimeError(
            r"Playwright is required: .\.venv\Scripts\python.exe -m pip install playwright"
        ) from exc

    scan = _load_object(data_root / "scan-snapshot.json")
    manifest = _load_object(data_root / "manifest.json")
    rows = [row for row in scan.get("rows", []) if isinstance(row, dict)]
    universe_count = int(manifest.get("common_universe_count") or 0)
    if universe_count <= 0 or len(rows) != universe_count:
        raise RuntimeError(
            f"browser harness universe mismatch: manifest={universe_count} scan={len(rows)}"
        )
    replay = manifest.get("simulation_replay")
    feature_set = manifest.get("simulation_feature_tape_set")
    partitioned = isinstance(feature_set, dict)
    if partitioned:
        if (
            replay is not None
            or int(feature_set.get("universe_count") or 0) != universe_count
            or feature_set.get("orders_authorized") is not False
        ):
            raise RuntimeError("manifest feature-tape set does not cover the common universe")
    elif not isinstance(replay, dict) or int(replay.get("universe_count") or 0) != universe_count:
        raise RuntimeError("manifest simulation replay does not cover the common universe")
    summarize_type = "summarize-preview" if partitioned else "summarize"
    summary_type = "summary-preview" if partitioned else "summary"
    initialize_type = "initialize-preview" if partitioned else "initialize"
    initialized_type = "initialized-preview" if partitioned else "initialized"

    search_row = _choose_search_row(rows)
    rs_row = _choose_rs_row(rows)
    requests: list[str] = []
    failed_requests: list[str] = []
    console_errors: list[str] = []
    checks: dict[str, Any] = {}

    with sync_playwright() as playwright:
        browser = _launch_browser(playwright)
        context = browser.new_context(viewport={"width": 1440, "height": 1000})
        page = context.new_page()
        page.set_default_timeout(timeout_ms)
        page.add_init_script(WORKER_TRACE_SCRIPT)
        page.on("request", lambda request: requests.append(request.url))
        page.on("requestfailed", lambda request: failed_requests.append(request.url))
        page.on(
            "console",
            lambda message: console_errors.append(message.text)
            if message.type == "error"
            else None,
        )
        try:
            page.goto(base_url.rstrip("/") + "/", wait_until="domcontentloaded")
            search = page.locator('input[aria-label="종목명 또는 코드 검색"]')
            search.wait_for(state="visible")
            page.locator(".scanner-data-table tbody tr").first.wait_for(state="visible")

            search.fill(str(search_row["code"]))
            code_row = page.locator(".scanner-data-table tbody tr", has_text=str(search_row["code"])).first
            code_row.wait_for(state="visible")
            checks["stock_code_search"] = {
                "code": search_row["code"],
                "name": search_row["name"],
                "row_text": code_row.inner_text(),
            }
            if str(search_row["name"]) not in checks["stock_code_search"]["row_text"]:
                raise RuntimeError("stock-code search returned a row without the expected name")

            search.fill(str(search_row["name"]))
            name_row = page.locator(".scanner-data-table tbody tr", has_text=str(search_row["code"])).first
            name_row.wait_for(state="visible")
            checks["stock_name_search"] = {"query": search_row["name"], "matched_code": search_row["code"]}

            search.fill(str(rs_row["code"]))
            rs_display = page.locator(".scanner-data-table tbody tr", has_text=str(rs_row["code"])).first.locator(
                'td[data-label="리더 추종"] strong'
            ).first
            rs_display.wait_for(state="visible")
            initial_rs = _number_from_text(rs_display.inner_text())

            page.get_by_role("button", name="기준 설정").click()
            page.locator("details.public-parameter-group", has_text="RS 산식").locator("summary").click()
            gap_control = page.locator('input[aria-label="20일 수익률 격차"]')
            similarity_control = page.locator('input[aria-label="일간수익률 상관"]')
            gap_control.wait_for(state="visible")
            _set_range(gap_control, 100)
            _set_range(similarity_control, 0)
            expected_gap_score = _score_component(rs_row, "rs_gap")
            gap_only_score = _wait_for(
                lambda: (
                    value
                    if abs((value := _number_from_text(rs_display.inner_text())) - expected_gap_score) <= 0.11
                    else None
                ),
                detail="gap-only RS score",
            )
            _set_range(gap_control, 0)
            _set_range(similarity_control, 100)
            expected_similarity_score = _score_component(rs_row, "similarity")
            similarity_only_score = _wait_for(
                lambda: (
                    value
                    if abs((value := _number_from_text(rs_display.inner_text())) - expected_similarity_score) <= 0.11
                    else None
                ),
                detail="similarity-only RS score",
            )
            if abs(gap_only_score - similarity_only_score) < 0.1:
                raise RuntimeError("RS controls did not produce an observable score change")
            checks["rs_parameter_recompute"] = {
                "code": rs_row["code"],
                "initial": initial_rs,
                "gap_only": gap_only_score,
                "similarity_only": similarity_only_score,
                "raw_rs_gap": rs_row["rs_gap"],
                "raw_similarity": rs_row["similarity"],
            }
            page.get_by_role("button", name="기본값으로 초기화").click()

            requests.clear()
            page.goto(urljoin(base_url.rstrip("/") + "/", "simulation"), wait_until="domcontentloaded")
            title_meta = page.locator(".simulation-v2-title-meta.workspace-context-stamp")
            title_meta.wait_for(state="visible")
            initial_request = _wait_for(
                lambda: _latest_trace(page, direction="to", message_type=summarize_type),
                detail="initial simulation Worker request",
                timeout_seconds=30,
            )
            initial_response = _wait_for(
                lambda: next(
                    (
                        row
                        for row in reversed(_trace(page))
                        if row.get("direction") == "from"
                        and row.get("type") == summary_type
                        and row.get("id") == initial_request.get("id")
                    ),
                    None,
                ),
                detail="initial simulation Worker response",
                timeout_seconds=30,
            )
            initialize = _latest_trace(page, direction="to", message_type=initialize_type)
            if not initialize:
                raise RuntimeError("simulation Worker was not initialized")
            for field in ("replayCount", "symbolCount", "universeCount"):
                if int(initialize.get(field) or 0) != universe_count:
                    raise RuntimeError(f"Worker {field} does not cover full universe")
            initialized = _wait_for(
                lambda: next(
                    (
                        row
                        for row in reversed(_trace(page))
                        if row.get("direction") == "from"
                        and row.get("type") == initialized_type
                        and row.get("id") == initialize.get("id")
                    ),
                    None,
                ),
                detail="simulation Worker replay initialization",
                timeout_seconds=30,
            )
            for field in ("replayCount", "symbolCount", "universeCount"):
                if int(initialized.get(field) or 0) != universe_count:
                    raise RuntimeError(f"initialized Worker {field} does not cover full universe")
            initialization_ms = float(initialized.get("at") or 0) - float(initialize.get("at") or 0)
            if initialization_ms <= 0 or initialization_ms > 30_000:
                raise RuntimeError(f"simulation Worker initialization time is invalid: {initialization_ms}")
            checks["simulation_replay_initialization"] = {
                "encoding": initialize.get("encoding"),
                "artifact_encoding": initialize.get("artifactEncoding"),
                "transport_decoded": initialize.get("transportDecoded"),
                "compressed_bytes": initialize.get("compressedBytes"),
                "uncompressed_bytes": initialize.get("uncompressedBytes"),
                "duration_ms": round(initialization_ms, 2),
            }
            if int(initial_response.get("simulatedSymbols") or 0) != universe_count:
                raise RuntimeError("initial Worker response does not cover full universe")
            if f"시뮬레이션 대상 {universe_count:,}종목" not in title_meta.inner_text():
                raise RuntimeError("simulation screen does not disclose the full-universe count")

            top_n_input = page.locator(".simulation-v2-inline-fields label", has_text="TOP N").locator("input")
            initial_summary_request_count = len(
                [row for row in _trace(page) if row.get("direction") == "to" and row.get("type") == summarize_type]
            )
            top_n_input.fill("1")
            top_n_input.press("Enter")
            changed_request = _wait_for(
                lambda: (
                    latest
                    if len(
                        [
                            row
                            for row in _trace(page)
                            if row.get("direction") == "to" and row.get("type") == summarize_type
                        ]
                    ) > initial_summary_request_count
                    and (latest := _latest_trace(page, direction="to", message_type=summarize_type))
                    and int((latest.get("query") or {}).get("top_n") or 0) == 1
                    else None
                ),
                detail="changed TOP N Worker request",
                timeout_seconds=30,
            )
            changed_response = _wait_for(
                lambda: next(
                    (
                        row
                        for row in reversed(_trace(page))
                        if row.get("direction") == "from"
                        and row.get("type") == summary_type
                        and row.get("id") == changed_request.get("id")
                    ),
                    None,
                ),
                detail="changed TOP N Worker response",
                timeout_seconds=30,
            )
            if int(changed_response.get("topN") or 0) != 1:
                raise RuntimeError("Worker response did not apply changed TOP N")
            if int(changed_response.get("simulatedSymbols") or 0) != universe_count:
                raise RuntimeError("changed Worker response did not retain full-universe coverage")
            checks["simulation_worker_recompute"] = {
                "base_id": initialize.get("baseId"),
                "universe_count": universe_count,
                "initial_request_id": initial_request.get("id"),
                "changed_request_id": changed_request.get("id"),
                "initial_trade_count": initial_response.get("tradeCount"),
                "top_1_trade_count": changed_response.get("tradeCount"),
                "changed_top_n": changed_response.get("topN"),
            }

            page.get_by_role("button", name="기준 설정").click()
            anomaly_group = page.locator(
                "details.public-parameter-group", has_text="공매도·대차 감점"
            )
            anomaly_group.locator("summary").click()
            info_trigger = anomaly_group.locator(".public-parameter-info-trigger")
            info_trigger.wait_for(state="visible")
            if anomaly_group.locator('input[type="range"]').count() != 0:
                raise RuntimeError("short-sale settings unexpectedly expose editable sliders")
            anomaly_hint = anomaly_group.locator(".public-info-hint")
            anomaly_hint.hover()
            tooltip = page.get_by_role("tooltip")
            tooltip.wait_for(state="visible")
            tooltip_text = tooltip.inner_text()
            if "연구용 방어적 감점" not in tooltip_text or "실매매·주문에는 적용하지 않습니다." not in tooltip_text:
                raise RuntimeError(f"short-sale tooltip did not explain the MVP boundary: {tooltip_text}")
            checks["anomaly_info_tooltip"] = {
                "tooltip": tooltip_text,
                "editable_slider_count": anomaly_group.locator('input[type="range"]').count(),
            }

            simulation_api_requests = [url for url in requests if "/api/simulation/" in url]
            if simulation_api_requests:
                raise RuntimeError(f"public simulation unexpectedly called live API: {simulation_api_requests}")
            checks["static_replay_network_contract"] = (
                _classify_feature_tape_set_requests(
                    feature_set=feature_set,
                    requests=requests,
                    require_r2_primary=require_r2_primary,
                )
                if partitioned
                else _classify_replay_requests(
                    replay=replay,
                    requests=requests,
                    require_r2_primary=require_r2_primary,
                )
            )
            checks["static_replay_network_contract"]["public_simulation_api_requests"] = (
                simulation_api_requests
            )

            severe_console_errors = [
                message
                for message in console_errors
                if "favicon" not in message.lower() and "react devtools" not in message.lower()
            ]
            local_scan_fallback_failure = any(
                "/api/scan/snapshot" in url and ("127.0.0.1:8100" in url or "localhost:8100" in url)
                for url in failed_requests
            )
            if local_scan_fallback_failure:
                severe_console_errors = [
                    message
                    for message in severe_console_errors
                    if not message.startswith("Failed to load resource: net::ERR_CONNECTION_REFUSED")
                ]
            if severe_console_errors:
                raise RuntimeError(f"browser console errors: {severe_console_errors}")
            checks["expected_static_fallback_failures"] = [
                url for url in failed_requests if "/api/scan/snapshot" in url
            ]
        except Exception:
            screenshot_path.parent.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(screenshot_path), full_page=True)
            raise
        finally:
            context.close()
            browser.close()

    return {
        "ok": True,
        "base_url": base_url.rstrip("/"),
        "universe_count": universe_count,
        "checks": checks,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:4175")
    parser.add_argument("--data-root", type=Path, default=ROOT / "public-web" / "public" / "data")
    parser.add_argument("--timeout-ms", type=int, default=20_000)
    parser.add_argument("--output", type=Path, default=ROOT / "tmp" / "kstock_public_site_browser.json")
    parser.add_argument("--failure-screenshot", type=Path, default=ROOT / "tmp" / "kstock_public_site_browser_failure.png")
    parser.add_argument("--require-r2-primary", action="store_true")
    args = parser.parse_args()
    try:
        result = verify_site(
            base_url=args.base_url,
            data_root=args.data_root.resolve(),
            timeout_ms=max(5_000, args.timeout_ms),
            screenshot_path=args.failure_screenshot.resolve(),
            require_r2_primary=args.require_r2_primary,
        )
    except Exception as exc:  # noqa: BLE001 - harness must emit one operator-readable failure.
        result = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(result, ensure_ascii=False))
        return 1
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
