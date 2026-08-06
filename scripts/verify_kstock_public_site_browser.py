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
from urllib.parse import urljoin


ROOT = Path(__file__).resolve().parents[1]
NUMBER_PATTERN = re.compile(r"[-+]?\d+(?:\.\d+)?")


def _load_object(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(payload, dict):
        raise RuntimeError(f"expected a JSON object: {path}")
    return payload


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
      if (message?.type === "initialize") {
        window.__kstockHarnessWorkerTrace.push({
          direction: "to",
          id: message.id,
          type: message.type,
          at: performance.now(),
          baseId: message.source?.base_id,
          replayCount: message.source?.replay_count ?? null,
          symbolCount: message.source?.universe_count ?? null,
          universeCount: message.source?.universe_count ?? null,
          encoding: message.source?.encoding ?? null,
          artifactEncoding: message.source?.artifact_encoding ?? null,
          transportDecoded: message.source?.transport_decoded ?? null,
          compressedBytes: message.source?.compressed_bytes ?? null,
          uncompressedBytes: message.source?.uncompressed_bytes ?? null,
        });
      } else if (message?.type === "summarize") {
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
      if (message?.type === "initialized") {
        window.__kstockHarnessWorkerTrace.push({
          direction: "from",
          id: message.id,
          type: message.type,
          ok: message.ok,
          at: performance.now(),
          replayCount: message.replayCount ?? null,
          symbolCount: message.symbolCount ?? null,
          universeCount: message.universeCount ?? null,
        });
      } else if (message?.type === "summary") {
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


def verify_site(*, base_url: str, data_root: Path, timeout_ms: int, screenshot_path: Path) -> dict[str, Any]:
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
    if not isinstance(replay, dict) or int(replay.get("universe_count") or 0) != universe_count:
        raise RuntimeError("manifest simulation replay does not cover the common universe")

    search_row = _choose_search_row(rows)
    rs_row = _choose_rs_row(rows)
    requests: list[str] = []
    console_errors: list[str] = []
    checks: dict[str, Any] = {}

    with sync_playwright() as playwright:
        browser = _launch_browser(playwright)
        context = browser.new_context(viewport={"width": 1440, "height": 1000})
        page = context.new_page()
        page.set_default_timeout(timeout_ms)
        page.add_init_script(WORKER_TRACE_SCRIPT)
        page.on("request", lambda request: requests.append(request.url))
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
                lambda: _latest_trace(page, direction="to", message_type="summarize"),
                detail="initial simulation Worker request",
                timeout_seconds=30,
            )
            initial_response = _wait_for(
                lambda: next(
                    (
                        row
                        for row in reversed(_trace(page))
                        if row.get("direction") == "from"
                        and row.get("type") == "summary"
                        and row.get("id") == initial_request.get("id")
                    ),
                    None,
                ),
                detail="initial simulation Worker response",
                timeout_seconds=30,
            )
            initialize = _latest_trace(page, direction="to", message_type="initialize")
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
                        and row.get("type") == "initialized"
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
                [row for row in _trace(page) if row.get("direction") == "to" and row.get("type") == "summarize"]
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
                            if row.get("direction") == "to" and row.get("type") == "summarize"
                        ]
                    ) > initial_summary_request_count
                    and (latest := _latest_trace(page, direction="to", message_type="summarize"))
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
                        and row.get("type") == "summary"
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
            page.locator("details.public-parameter-group", has_text="공매도·대차 감점").locator("summary").click()
            maximum_penalty = page.locator('input[aria-label="최대 감점"]')
            maximum_penalty.wait_for(state="visible")
            old_penalty = float(maximum_penalty.input_value())
            new_penalty = 9 if old_penalty >= 10 else old_penalty + 1
            before_anomaly_count = len(
                [row for row in _trace(page) if row.get("direction") == "to" and row.get("type") == "summarize"]
            )
            _set_range(maximum_penalty, new_penalty)
            anomaly_request = _wait_for(
                lambda: (
                    latest
                    if len(
                        [
                            row
                            for row in _trace(page)
                            if row.get("direction") == "to" and row.get("type") == "summarize"
                        ]
                    ) > before_anomaly_count
                    and (latest := _latest_trace(page, direction="to", message_type="summarize"))
                    and abs(
                        float(((latest.get("query") or {}).get("anomaly_risk_weights") or {}).get("max_penalty") or -1)
                        - new_penalty
                    )
                    < 0.01
                    else None
                ),
                detail="changed anomaly Worker request",
                timeout_seconds=30,
            )
            _wait_for(
                lambda: next(
                    (
                        row
                        for row in reversed(_trace(page))
                        if row.get("direction") == "from"
                        and row.get("type") == "summary"
                        and row.get("id") == anomaly_request.get("id")
                    ),
                    None,
                ),
                detail="changed anomaly Worker response",
                timeout_seconds=30,
            )
            checks["anomaly_parameter_recompute"] = {
                "old_max_penalty": old_penalty,
                "new_max_penalty": new_penalty,
                "request_id": anomaly_request.get("id"),
            }

            replay_requests = [url for url in requests if "/data/simulation/shortterm-replay-" in url]
            simulation_api_requests = [url for url in requests if "/api/simulation/" in url]
            if len(replay_requests) != 1:
                raise RuntimeError(f"expected one static replay request, got {replay_requests}")
            if simulation_api_requests:
                raise RuntimeError(f"public simulation unexpectedly called live API: {simulation_api_requests}")
            checks["static_replay_network_contract"] = {
                "replay_request": replay_requests[0],
                "public_simulation_api_requests": simulation_api_requests,
            }

            severe_console_errors = [
                message
                for message in console_errors
                if "favicon" not in message.lower() and "react devtools" not in message.lower()
            ]
            if severe_console_errors:
                raise RuntimeError(f"browser console errors: {severe_console_errors}")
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
    args = parser.parse_args()
    try:
        result = verify_site(
            base_url=args.base_url,
            data_root=args.data_root.resolve(),
            timeout_ms=max(5_000, args.timeout_ms),
            screenshot_path=args.failure_screenshot.resolve(),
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
