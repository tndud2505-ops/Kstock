"""Verify real KSTOCK public-site search, RS controls, and replay Worker behavior."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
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


def _choose_chart_fixture(data_root: Path, rows: list[dict[str, Any]]) -> tuple[dict[str, Any], dict[str, Any]]:
    for row in rows:
        code = str(row.get("code") or "").strip()
        if not code:
            continue
        path = data_root / "stocks" / f"{code}-chart.json"
        if not path.is_file():
            continue
        chart = _load_object(path)
        candles = [item for item in chart.get("candles", []) if isinstance(item, dict)]
        directions = {
            "up" if float(item.get("close") or 0) >= float(item.get("open") or item.get("close") or 0) else "down"
            for item in candles
            if _finite(item.get("close")) is not None
        }
        if len(candles) >= 3 and directions == {"up", "down"}:
            return row, chart
    raise RuntimeError("no stock chart fixture contains both rising and falling candles")


def _choose_full_chart_fixture(
    data_root: Path,
    rows: list[dict[str, Any]],
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    anomaly = _load_object(data_root / "anomaly-summary.json")
    snapshot = anomaly.get("snapshot") if isinstance(anomaly.get("snapshot"), dict) else {}
    anomaly_observations_usable = False
    try:
        collected_at = datetime.fromisoformat(str(snapshot.get("collected_at") or "").replace("Z", "+00:00"))
        as_of = datetime.fromisoformat(f"{snapshot.get('as_of_date')}T00:00:00+09:00")
        now = datetime.now(timezone.utc)
        anomaly_observations_usable = (
            snapshot.get("freshness_status") == "fresh"
            and (now - collected_at.astimezone(timezone.utc)).total_seconds() <= 96 * 3600
            and (now - as_of.astimezone(timezone.utc)).total_seconds() <= 10 * 24 * 3600
        )
    except (TypeError, ValueError, OverflowError):
        anomaly_observations_usable = False
    # The published anomaly contract keeps short and loan observations in
    # separate lists.  Normalize them here so the chart smoke fixture does
    # not depend on the retired combined `risk_pressure` shape.
    risk_by_code: dict[str, dict[str, Any]] = {}
    for field in ("short_pressure", "loan_pressure", "risk_pressure"):
        for item in anomaly.get(field, []):
            if not isinstance(item, dict):
                continue
            code = str(item.get("code") or "").strip()
            if not code:
                continue
            risk_by_code.setdefault(code, {}).update(item)
    for row in rows:
        code = str(row.get("code") or "").strip()
        risk = risk_by_code.get(code)
        detail_path = data_root / "stocks" / f"{code}.json"
        chart_path = data_root / "stocks" / f"{code}-chart.json"
        if not detail_path.is_file() or not chart_path.is_file():
            continue
        detail = _load_object(detail_path)
        risk = risk or {}
        if not anomaly_observations_usable:
            risk = {}
        required = (
            detail.get("gap20"),
            detail.get("gap60"),
        )
        if all(_finite(value) is not None for value in required):
            return detail, risk or {}, anomaly
    raise RuntimeError("no full-chart fixture has signed MA gaps and observed short/loan quantities")


def _chart_date_label(value: Any) -> str:
    text = str(value or "")
    if re.fullmatch(r"\d{8}", text):
        return f"{text[2:4]}.{text[4:6]}.{text[6:8]}"
    return text


def _chart_number(value: Any) -> str:
    number = _finite(value)
    if number is None:
        return "-"
    return f"{number:,.0f}"


def _chart_signed_pct(close_value: Any, base_value: Any) -> str:
    close = _finite(close_value)
    base = _finite(base_value)
    if close is None or base in (None, 0):
        return "-"
    value = ((close - base) / base) * 100
    prefix = "+" if value > 0 else ""
    return f"{prefix}{value:,.2f}%"


def _display_signed_pct(value: Any) -> str:
    numeric = _finite(value)
    if numeric is None:
        return "미관측"
    prefix = "+" if numeric > 0 else ""
    return f"{prefix}{numeric:,.2f}%"


def _display_quantity(value: Any) -> str:
    numeric = _finite(value)
    if numeric is None:
        return "미관측"
    return f"{numeric:,.0f}주"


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


def _set_range(locator: Any, value: float) -> None:
    numeric = float(value)
    serialized = str(int(numeric)) if numeric.is_integer() else format(numeric, "g")
    locator.fill(serialized)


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


def _open_central_anomaly_settings(page: Any) -> tuple[Any, Any]:
    page.get_by_role("button", name="기준 설정", exact=True).click()
    panel = page.locator("#public-parameter-settings-panel")
    panel.wait_for(state="visible")
    anomaly_group = panel.locator("details.public-parameter-group", has_text="KSTOCK 연구용 위험 감점")
    if anomaly_group.get_attribute("open") is None:
        anomaly_group.locator("summary").click()
    max_penalty = anomaly_group.locator('input[aria-label="최대 감점"]')
    max_penalty.wait_for(state="visible")
    return panel, max_penalty


def _verify_central_anomaly_route_propagation(
    *,
    page: Any,
    base_url: str,
    checks: dict[str, Any],
) -> None:
    page.goto(urljoin(base_url.rstrip("/") + "/", "anomaly"), wait_until="domcontentloaded")
    if page.locator(".public-control-settings").count() != 0:
        raise RuntimeError("anomaly page still renders a page-level settings slot")

    page.evaluate(
        """() => {
          window.__kstockPublicParameterEventCount = 0;
          window.addEventListener("kiwom:public-parameter-settings-change", () => {
            window.__kstockPublicParameterEventCount += 1;
          });
        }"""
    )
    panel, max_penalty = _open_central_anomaly_settings(page)
    anomaly_group = panel.locator(
        "details.public-parameter-group", has_text="KSTOCK 연구용 위험 감점"
    )
    editable_slider_count = anomaly_group.locator('input[type="range"]').count()
    if editable_slider_count < 7:
        raise RuntimeError(
            f"central short-sale settings are incomplete: {editable_slider_count}"
        )
    anomaly_group_text = anomaly_group.inner_text()
    if (
        "공개 비교·연구 화면에만 적용" not in anomaly_group_text
        or "실매매·주문에는 적용하지 않습니다." not in anomaly_group_text
    ):
        raise RuntimeError(
            "central short-sale settings do not explain the research-only boundary"
        )
    anomaly_meta_locator = page.locator(".anomaly-toolbar-meta").first
    anomaly_meta_locator.wait_for(state="visible")
    anomaly_table = page.locator(".anomaly-hub-table").first
    if anomaly_table.count() == 0 or anomaly_table.locator(".table-column-resizer").count() < 6:
        raise RuntimeError("short-sale table does not expose per-column resize handles")
    observed_penalties = page.locator(
        ".anomaly-hub-table tbody td.is-emphasis:not(.is-unavailable)"
    )
    penalty_before = observed_penalties.first.inner_text() if observed_penalties.count() else ""
    current_value = float(max_penalty.input_value())
    changed_value = 0.0 if current_value > 0.01 else 10.0
    _set_range(max_penalty, changed_value)
    event_count = _wait_for(
        lambda: (
            count
            if (count := int(page.evaluate(
                "() => window.__kstockPublicParameterEventCount || 0"
            ))) > 0
            else None
        ),
        detail="central public-parameter change event",
    )
    expected_meta = f"최대 {changed_value:.1f}점"
    anomaly_meta = _wait_for(
        lambda: (
            text
            if expected_meta in (text := anomaly_meta_locator.inner_text())
            else None
        ),
        detail="anomaly screen event-driven setting update",
    )
    penalty_after = ""
    if penalty_before:
        penalty_after = _wait_for(
            lambda: (
                text
                if (text := observed_penalties.first.inner_text()) != penalty_before
                else None
            ),
            detail="anomaly screen recalculated penalty output",
        )
    panel.get_by_role("button", name="닫기", exact=True).click()

    preserved_routes: dict[str, float] = {}
    for route in ("rs", "", "anomaly", "simulation"):
        page.goto(urljoin(base_url.rstrip("/") + "/", route), wait_until="domcontentloaded")
        panel, route_control = _open_central_anomaly_settings(page)
        route_value = float(route_control.input_value())
        if abs(route_value - changed_value) > 0.01:
            route_label = f"/{route}" if route else "/"
            raise RuntimeError(
                "central anomaly setting was not preserved across routes: "
                f"route={route_label} expected={changed_value} actual={route_value}"
            )
        preserved_routes[f"/{route}" if route else "/"] = route_value
        panel.get_by_role("button", name="닫기", exact=True).click()

    panel, reset_control = _open_central_anomaly_settings(page)
    panel.get_by_role("button", name="기본값으로 초기화", exact=True).click()
    _wait_for(
        lambda: (
            value
            if abs((value := float(reset_control.input_value())) - changed_value) > 0.01
            else None
        ),
        detail="central anomaly default reset",
    )
    panel.get_by_role("button", name="닫기", exact=True).click()
    checks["central_anomaly_settings"] = {
        "changed_max_penalty": changed_value,
        "change_event_count": event_count,
        "anomaly_meta": anomaly_meta,
        "penalty_before": penalty_before,
        "penalty_after": penalty_after,
        "preserved_routes": preserved_routes,
        "page_level_settings": 0,
    }


def _verify_rs_lead_lag_surface(
    *,
    page: Any,
    base_url: str,
    data_root: Path,
    checks: dict[str, Any],
) -> None:
    scan = _load_object(data_root / "scan-snapshot.json")
    scan_meta = scan.get("snapshot") if isinstance(scan.get("snapshot"), dict) else {}
    analysis_path = data_root / "rs-analysis.json"
    analysis = _load_object(analysis_path) if analysis_path.is_file() else None
    industries: list[dict[str, Any]] = []
    if analysis is not None:
        industries = [item for item in analysis.get("industries", []) if isinstance(item, dict)]
        if analysis.get("analysis_model_version") != "industry_lead_lag_v1":
            raise RuntimeError("RS analysis is not the canonical industry_lead_lag_v1 model")
        if analysis.get("status") != "ready" or not industries:
            raise RuntimeError("RS lead-lag manifest is not ready or has no industries")

        scanned_at = str(scan_meta.get("scanned_at") or "")
        expected_date = scanned_at[:10]
        expected_fingerprint = str(
            scan_meta.get("membership_fingerprint")
            or scan_meta.get("universe_fingerprint")
            or ""
        )
        if str(analysis.get("as_of_date") or "") != expected_date:
            raise RuntimeError("RS analysis date differs from the public scanner snapshot")
        if not scanned_at or str(analysis.get("source_snapshot_scanned_at") or "") != scanned_at:
            raise RuntimeError("RS analysis source snapshot timestamp differs from the public scanner snapshot")
        if not expected_fingerprint or str(analysis.get("universe_fingerprint") or "") != expected_fingerprint:
            raise RuntimeError("RS analysis universe fingerprint differs from the public scanner snapshot")

        first_industry_key = str(industries[0].get("industry_key") or "")
        if not re.fullmatch(r"[a-z0-9_]+", first_industry_key):
            raise RuntimeError("RS analysis contains an unsafe industry key")
        detail = _load_object(data_root / "rs-analysis" / f"{first_industry_key}.json")
        for key in (
            "analysis_model_version",
            "as_of_date",
            "source_snapshot_scanned_at",
            "universe_fingerprint",
            "formula_fingerprint",
        ):
            if detail.get(key) != analysis.get(key):
                raise RuntimeError(f"RS detail identity differs from manifest: {key}")

    page.set_viewport_size({"width": 1440, "height": 1000})
    page.goto(urljoin(base_url.rstrip("/") + "/", "rs"), wait_until="domcontentloaded")
    expected_industry_headers = (
        "업종",
        "구성종목",
        "분석 가능",
        "업종 모멘텀",
        "20일 업종수익률",
        "60일 업종수익률",
        "상승종목비율",
        "선행 종목",
        "선행 종목 수",
        "후행 관계 수",
    )
    expected_leader_headers = (
        "선행 종목",
        "선행 점수",
        "현재 강도 점수",
        "선행 관계 점수",
        "후행 관계 수",
        "추천 가산",
    )
    expected_follower_headers = (
        "후행 후보",
        "후행 점수",
        "20일 업종조정 수익률",
        "60일 업종조정 수익률",
        "상대거래량",
        "업종 내 순위",
        "최대 상관 시차",
        "후행 관계 점수",
        "관계 상태",
        "추천 가산",
        "관계 지표",
    )
    if analysis is not None:
        workspace = page.locator(".rs-lead-lag-workspace")
        workspace.wait_for(state="visible")
        table = page.locator(".rs-lead-lag-table")
        table.wait_for(state="visible")
        header_text = table.locator("thead").inner_text()
        missing_headers = [label for label in expected_industry_headers if label not in header_text]
        if missing_headers:
            raise RuntimeError(f"RS industry table headers are missing: {missing_headers}")
        if table.locator(".table-column-resizer").count() < len(expected_industry_headers):
            raise RuntimeError("RS industry table does not expose a resize handle for every column")
        industry_buttons = table.locator('tbody .rs-lead-lag-industry-choice[aria-pressed]')
        industry_button_count = industry_buttons.count()
        if industry_button_count == 0:
            raise RuntimeError("RS industry table has no selectable industry button")
        selected_industry_button = industry_buttons.first
        for index in range(industry_button_count):
            candidate = industry_buttons.nth(index)
            if candidate.get_attribute("aria-pressed") != "true":
                selected_industry_button = candidate
                break
        selected_industry_button.click()
        _wait_for(
            lambda: True if selected_industry_button.get_attribute("aria-pressed") == "true" else None,
            detail="RS industry selection state",
        )

        leader_table = page.locator(".rs-lead-lag-leader-table")
        leader_table.wait_for(state="visible")
        leader_header_text = leader_table.locator("thead").inner_text()
        missing_leader_headers = [
            label for label in expected_leader_headers if label not in leader_header_text
        ]
        if missing_leader_headers:
            raise RuntimeError(f"RS leader selector headers are missing: {missing_leader_headers}")
        if leader_table.locator(".table-column-resizer").count() < len(expected_leader_headers):
            raise RuntimeError("RS leader table does not expose a resize handle for every column")
        leader_buttons = leader_table.locator('tbody .rs-lead-lag-leader-choice[aria-pressed]')
        leader_button_count = leader_buttons.count()
        if leader_button_count == 0:
            raise RuntimeError("RS separate leader selector has no selectable leader button")
        selected_button = leader_buttons.first
        for index in range(leader_button_count):
            candidate = leader_buttons.nth(index)
            if candidate.get_attribute("aria-pressed") != "true":
                selected_button = candidate
                break
        selected_button.click()
        _wait_for(
            lambda: True if selected_button.get_attribute("aria-pressed") == "true" else None,
            detail="RS leader selection state",
        )
        follower_table = page.locator(".rs-lead-lag-follower-table").first
        follower_table.wait_for(state="visible")
        independent_lower_table = page.evaluate(
            """() => {
              const top = document.querySelector('.rs-lead-lag-table');
              const leaders = document.querySelector('.rs-lead-lag-leader-table');
              const lower = document.querySelector('.rs-lead-lag-follower-table');
              return Boolean(
                top && leaders && lower
                && !top.contains(leaders)
                && !top.contains(lower)
                && !leaders.contains(lower)
              );
            }"""
        )
        if not independent_lower_table:
            raise RuntimeError("RS industry, leader selector, and follower tables are not independent")
        if page.locator(".rs-lead-lag-detail-row").count() != 0:
            raise RuntimeError("RS industry table still contains inline follower rows")
        if page.get_by_role("button", name="펼치기", exact=True).count() != 0:
            raise RuntimeError("RS industry table still exposes the retired inline accordion")
        follower_header_text = follower_table.locator("thead").inner_text()
        missing_follower_headers = [
            label for label in expected_follower_headers if label not in follower_header_text
        ]
        if missing_follower_headers:
            raise RuntimeError(f"RS follower table headers are missing: {missing_follower_headers}")
        if follower_table.locator(".table-column-resizer").count() < len(expected_follower_headers):
            raise RuntimeError("RS follower table does not expose a resize handle for every column")
        first_follower_header = follower_table.locator("thead th").first.inner_text().strip()
        if first_follower_header != "후행 후보":
            raise RuntimeError("RS follower stock name is not the first table column")
        if "선행주→후행주" in follower_table.inner_text():
            raise RuntimeError("RS follower table returned the retired repeated arrow label")

        glossary = page.locator(".rs-lead-lag-glossary")
        if glossary.count() != 1:
            raise RuntimeError("RS route does not expose one canonical term glossary")
        glossary.locator("summary").click()
        glossary_text = glossary.inner_text()
        missing_glossary_terms = [
            label for label in (
                "시차상관",
                "상대거래량",
                "평균 3일 누적초과수익률(CAR)",
                "20일 수익률 격차 Z점수",
                "관계 확인·미반응",
                "수익률 격차 해소",
            )
            if label not in glossary_text
        ]
        if missing_glossary_terms:
            raise RuntimeError(f"RS term glossary is incomplete: {missing_glossary_terms}")
        glossary.locator("summary").click()
        info_hint_count = workspace.locator(".public-info-hint").count()
        if info_hint_count < 10 or info_hint_count > 100:
            raise RuntimeError(f"RS quick-help count is outside the usable range: {info_hint_count}")

        follower_link = follower_table.locator("tbody tr td:first-child a").first
        follower_href = follower_link.get_attribute("href") if follower_link.count() else None
        if not follower_href:
            raise RuntimeError("RS follower name does not link to stock detail")
    else:
        follower_href = None
        info_hint_count = 0
        page.get_by_text("선후행주 분석 데이터가 없습니다", exact=True).wait_for(state="visible")
    if page.locator(".public-control-settings").count() != 0:
        raise RuntimeError("RS page still renders a page-level settings slot")
    if page.locator(".rs-lead-lag-settings").count() != 0:
        raise RuntimeError("RS page duplicates the lead-lag settings inside the workspace")

    page.get_by_role("button", name="기준 설정", exact=True).click()
    settings_panel = page.locator('#public-parameter-settings-panel[aria-label="공통 기준 설정"]')
    settings_panel.wait_for(state="visible")
    lead_lag_group = settings_panel.locator("details.public-parameter-group").filter(
        has_text="선행·후행 점수"
    ).first
    if lead_lag_group.count() != 1:
        raise RuntimeError("RS route does not expose the canonical lead-lag settings group")
    if settings_panel.locator("details.public-parameter-group").filter(
        has_text="구형 비교점수(호환용)"
    ).count() != 0:
        raise RuntimeError("RS route still exposes the legacy gap/correlation settings group")
    lead_lag_group.locator("summary").first.click()
    lead_lag_settings_text = lead_lag_group.inner_text()
    missing_settings = [
        label for label in ("선행 점수", "후행 점수", "사용자 추천점수 가산", "구성 지표 비중")
        if label not in lead_lag_settings_text
    ]
    if missing_settings:
        raise RuntimeError(f"RS lead-lag settings are missing controls: {missing_settings}")
    if analysis is not None:
        selected_leader_button = leader_table.locator(
            'tbody .rs-lead-lag-leader-choice[aria-pressed="true"]'
        ).first
        selected_leader_code = selected_leader_button.locator("small").inner_text().strip()
        selected_leader_row = leader_table.locator("tbody tr").filter(
            has_text=selected_leader_code
        ).first
        leader_score_cell = selected_leader_row.locator("td").nth(1)
        leader_score_before = leader_score_cell.inner_text().strip()
        current_strength_slider = lead_lag_group.get_by_role(
            "slider", name="현재 강도 점수", exact=True
        )
        current_strength_slider.press("End")
        _wait_for(
            lambda: True
            if current_strength_slider.input_value() == "100"
            and leader_score_cell.inner_text().strip() != leader_score_before
            else None,
            detail="RS lead score immediate settings recalculation",
        )
        leader_score_after = leader_score_cell.inner_text().strip()
        settings_panel.get_by_role("button", name="기본값으로 초기화", exact=True).click()
    else:
        leader_score_before = None
        leader_score_after = None
    settings_panel.get_by_role("button", name="닫기", exact=True).click()

    rendered_text = page.locator("body").inner_text()
    if re.search(r"\bundefined\b", rendered_text, flags=re.IGNORECASE):
        raise RuntimeError("RS surface rendered an undefined value")
    forbidden_legacy_copy = (
        "리더 대비 20일 수익률 격차",
        "리더와 일간수익률 상관",
        "후발연동 점수",
    )
    leaked_copy = [label for label in forbidden_legacy_copy if label in rendered_text]
    if leaked_copy:
        raise RuntimeError(f"legacy RS UI copy returned: {leaked_copy}")

    if analysis is not None and follower_href:
        role_detail_url = urljoin(base_url.rstrip("/") + "/", follower_href.lstrip("/"))
        page.goto(role_detail_url, wait_until="domcontentloaded")
        evidence_section = page.locator(".stock-full-chart-view")
        evidence_section.wait_for(state="visible")
        page.locator('section[aria-label="선후행주 역할"]').wait_for(state="visible")
        evidence_text = evidence_section.inner_text()
        missing_evidence = [
            label
            for label in (
                "업종 상대흐름",
                "선후행주",
                "시차상관",
                "평균 3일 누적초과수익률(CAR)",
                "CAR 양수 비율",
                "분석 이벤트 수",
                "후행 종목 상대거래량",
                "20일 수익률 격차 Z점수",
            )
            if label not in evidence_text
        ]
        if missing_evidence:
            raise RuntimeError(
                f"stock detail is missing objective lead-lag evidence: {missing_evidence}"
            )
        if "매수·매도 추천이 아닙니다" not in evidence_text:
            raise RuntimeError("stock detail lead-lag evidence is missing its interpretation limit")
        if page.locator(".stock-full-chart-title-row .stock-full-chart-quote").count() != 1:
            raise RuntimeError("stock detail price is not adjacent to the stock title")

        role_chart_url = urljoin(
            base_url.rstrip("/") + "/",
            follower_href.lstrip("/"),
        )
        page.goto(role_chart_url, wait_until="domcontentloaded")
        role_section = page.locator('section[aria-label="선후행주 역할"]')
        role_section.wait_for(state="visible")
        _wait_for(
            lambda: (
                role_section.inner_text()
                if all(
                    token in role_section.inner_text()
                    for token in ("후행 점수", "연결 선행 종목", "최대 상관 시차")
                )
                else None
            ),
            detail="stock full chart lead-lag follower summary",
        )
        role_text = role_section.inner_text()
        if "후행 점수" not in role_text or "연결 선행 종목" not in role_text or "최대 상관 시차" not in role_text:
            raise RuntimeError("stock full chart is missing its lead-lag follower role summary")
        if "시차상관" not in role_text or "평균 3일 누적초과수익률(CAR)" not in role_text:
            raise RuntimeError("stock full chart is missing objective lead-lag metrics")
        full_chart_text = page.locator(".stock-full-chart-view").inner_text()
        if "현재 비교 점수" not in full_chart_text or "선후행주 점수" not in full_chart_text:
            raise RuntimeError("stock full chart does not separate stored comparison and lead-lag role scores")

    page.set_viewport_size({"width": 390, "height": 844})
    page.goto(urljoin(base_url.rstrip("/") + "/", "rs"), wait_until="domcontentloaded")
    if analysis is not None:
        page.locator(".rs-lead-lag-mobile-industries").wait_for(state="visible")
        page.locator(".rs-lead-lag-mobile-leaders").wait_for(state="visible")
        page.locator(".rs-lead-lag-mobile-followers").wait_for(state="visible")
        mobile_independent = page.evaluate(
            """() => {
              const industries = document.querySelector('.rs-lead-lag-mobile-industries');
              const leaders = document.querySelector('.rs-lead-lag-mobile-leaders');
              const followers = document.querySelector('.rs-lead-lag-mobile-followers');
              return Boolean(
                industries && leaders && followers
                && !industries.contains(leaders)
                && !industries.contains(followers)
                && !leaders.contains(followers)
              );
            }"""
        )
        if not mobile_independent:
            raise RuntimeError("RS mobile industry, leader, and follower lists are not independent")
    else:
        page.get_by_text("선후행주 분석 데이터가 없습니다", exact=True).wait_for(state="visible")
    overflow = page.evaluate("() => document.documentElement.scrollWidth > window.innerWidth")
    if overflow:
        raise RuntimeError("RS lead-lag surface creates page-level horizontal overflow at 390px")
    stock_detail_mobile_overflow = False
    if analysis is not None and follower_href:
        page.goto(role_detail_url, wait_until="domcontentloaded")
        page.locator('section[aria-label="선후행주 역할"]').wait_for(state="visible")
        stock_detail_mobile_overflow = bool(
            page.evaluate("() => document.documentElement.scrollWidth > window.innerWidth")
        )
        if stock_detail_mobile_overflow:
            raise RuntimeError("stock detail lead-lag evidence overflows at 390px")
    checks["rs_lead_lag_surface"] = {
        "model": analysis["analysis_model_version"] if analysis else "industry_lead_lag_v1",
        "status": analysis["status"] if analysis else "analysis_unavailable",
        "as_of_date": analysis["as_of_date"] if analysis else None,
        "source_snapshot_scanned_at": analysis["source_snapshot_scanned_at"] if analysis else None,
        "universe_fingerprint": analysis["universe_fingerprint"] if analysis else None,
        "industry_count": len(industries),
        "industry_headers": list(expected_industry_headers),
        "leader_headers": list(expected_leader_headers),
        "follower_headers": list(expected_follower_headers),
        "industry_selection": "aria-pressed",
        "leader_selection": "separate_table_aria-pressed",
        "independent_lower_table": bool(analysis),
        "follower_name_first": bool(analysis),
        "stock_chart_role_summary": bool(analysis),
        "stock_detail_objective_evidence": bool(analysis),
        "stock_detail_mobile_overflow": stock_detail_mobile_overflow,
        "term_glossary": bool(analysis),
        "quick_help_count": info_hint_count,
        "settings_score_before": leader_score_before,
        "settings_score_after": leader_score_after,
        "settings_contract": "shared_panel",
        "legacy_copy_absent": True,
        "mobile_overflow": False,
    }


def _verify_ui_fast_surfaces(
    *,
    page: Any,
    base_url: str,
    data_root: Path,
    rows: list[dict[str, Any]],
    checks: dict[str, Any],
) -> None:
    stock, chart = _choose_chart_fixture(data_root, rows)
    code = str(stock["code"])
    candles = [item for item in chart.get("candles", []) if isinstance(item, dict)][-120:]
    selectable: list[tuple[int, dict[str, Any], bool]] = []
    for index, candle in enumerate(candles):
        open_value = _finite(candle.get("open"))
        close_value = _finite(candle.get("close"))
        if index > 0 and open_value is not None and close_value is not None:
            selectable.append((index, candle, close_value >= open_value))
    rising = next((item for item in selectable if item[2]), None)
    falling = next((item for item in selectable if not item[2]), None)
    if rising is None or falling is None:
        raise RuntimeError("chart fixture does not expose both candle directions in the active window")

    page.goto(urljoin(base_url.rstrip("/") + "/", f"stocks/{code}"), wait_until="domcontentloaded")
    page.locator(".chart-stage.rich-chart").wait_for(state="visible")

    def candle_button(candle: dict[str, Any]) -> Any:
        return page.get_by_role("button", name=f"{_chart_date_label(candle.get('date'))} 캔들 선택")

    def assert_detail_matches(index: int, candle: dict[str, Any]) -> str:
        detail.wait_for(state="visible")
        detail_text = detail.inner_text()
        expected_tokens = [
            _chart_date_label(candle.get("date")),
            "시가",
            _chart_number(candle.get("open")),
            "종가",
            _chart_number(candle.get("close")),
            "고가",
            _chart_number(candle.get("high")),
            "저가",
            _chart_number(candle.get("low")),
            "전일 종가",
            _chart_number(candles[index - 1].get("close")),
            "전일 대비",
            _chart_signed_pct(candle.get("close"), candles[index - 1].get("close")),
            "시가 대비",
            _chart_signed_pct(candle.get("close"), candle.get("open")),
            "거래량",
            _chart_number(candle.get("volume")),
        ]
        missing = [token for token in expected_tokens if token not in detail_text]
        if missing:
            raise RuntimeError(f"selected candle detail is missing fixture values: {missing}")
        return detail_text

    rising_button = candle_button(rising[1])
    rising_button.click()
    detail = page.locator('.chart-selected-candle[aria-label="선택한 캔들 상세정보"]')
    rising_detail_text = assert_detail_matches(rising[0], rising[1])

    rising_style = page.locator(".candle-body.candle-up").first.evaluate(
        "element => ({ fill: getComputedStyle(element).fill, stroke: getComputedStyle(element).stroke })"
    )
    falling_style = page.locator(".candle-body.candle-down").first.evaluate(
        "element => ({ fill: getComputedStyle(element).fill, stroke: getComputedStyle(element).stroke })"
    )
    rising_volume_style = page.locator(".volume-bar.candle-up").first.evaluate(
        "element => ({ fill: getComputedStyle(element).fill, stroke: getComputedStyle(element).stroke })"
    )
    falling_volume_style = page.locator(".volume-bar.candle-down").first.evaluate(
        "element => ({ fill: getComputedStyle(element).fill, stroke: getComputedStyle(element).stroke })"
    )
    if rising_style["fill"] == falling_style["fill"]:
        raise RuntimeError("up/down candle directions are not visually distinguishable")
    if (
        rising_volume_style["fill"] != rising_style["fill"]
        or falling_volume_style["fill"] != falling_style["fill"]
    ):
        raise RuntimeError("volume colors do not match candle direction")
    if "217, 75, 75" not in rising_style["fill"] or "53, 111, 212" not in falling_style["fill"]:
        checks.setdefault("warnings", []).append(
            f"candle palette differs from the Korean red/blue convention: up={rising_style['fill']} down={falling_style['fill']}"
        )

    falling_button = candle_button(falling[1])
    falling_button.click()
    falling_detail_text = assert_detail_matches(falling[0], falling[1])
    if _chart_date_label(rising[1].get("date")) in falling_detail_text:
        raise RuntimeError("selecting another candle did not replace the open detail")
    detail.get_by_role("button", name="일봉 정보 닫기", exact=True).click()
    if detail.count() != 0:
        raise RuntimeError("candle detail close button did not close the detail")

    rising_button.click()
    detail.wait_for(state="visible")
    stage = page.locator(".chart-stage.rich-chart")
    stage_box = stage.bounding_box()
    if not stage_box:
        raise RuntimeError("chart stage has no rendered bounds")
    stage.click(position={"x": 4, "y": stage_box["height"] * 0.5})
    if detail.count() != 0:
        raise RuntimeError("chart background click did not close selected candle detail")

    rising_button.click()
    assert_detail_matches(rising[0], rising[1])
    rising_button.click()
    if detail.count() != 0:
        raise RuntimeError("selecting the same candle did not close its detail")
    falling_button.click()
    detail.wait_for(state="visible")
    page.keyboard.press("Escape")
    if detail.count() != 0:
        raise RuntimeError("Escape did not close selected candle detail")

    rising_button.focus()
    page.keyboard.press("Enter")
    assert_detail_matches(rising[0], rising[1])
    page.keyboard.press("Escape")
    falling_button.focus()
    page.keyboard.press("Space")
    assert_detail_matches(falling[0], falling[1])
    page.keyboard.press("Escape")

    box = stage.bounding_box()
    if not box:
        raise RuntimeError("chart stage has no rendered bounds")
    page.mouse.move(box["x"] + box["width"] * 0.7, box["y"] + box["height"] * 0.5)
    page.mouse.down()
    page.mouse.move(box["x"] + box["width"] * 0.45, box["y"] + box["height"] * 0.5, steps=4)
    page.mouse.up()
    if detail.count() != 0:
        raise RuntimeError("chart drag incorrectly selected a candle")

    page.set_viewport_size({"width": 390, "height": 844})
    page.reload(wait_until="domcontentloaded")
    mobile_rising_button = candle_button(rising[1])
    mobile_falling_button = candle_button(falling[1])
    mobile_rising_button.click()
    mobile_rising_detail = assert_detail_matches(rising[0], rising[1])
    mobile_falling_button.click()
    mobile_falling_detail = assert_detail_matches(falling[0], falling[1])
    mobile_up_fill = page.locator(".candle-body.candle-up").first.evaluate(
        "element => getComputedStyle(element).fill"
    )
    mobile_down_fill = page.locator(".candle-body.candle-down").first.evaluate(
        "element => getComputedStyle(element).fill"
    )
    if "217, 75, 75" not in mobile_up_fill or "53, 111, 212" not in mobile_down_fill:
        raise RuntimeError("mobile candle direction colors are incorrect")
    detail.get_by_role("button", name="일봉 정보 닫기", exact=True).click()
    mobile_stage = page.locator(".chart-stage.rich-chart")
    mobile_box = mobile_stage.bounding_box()
    if not mobile_box:
        raise RuntimeError("mobile chart stage has no rendered bounds")
    page.mouse.move(mobile_box["x"] + mobile_box["width"] * 0.7, mobile_box["y"] + mobile_box["height"] * 0.5)
    page.mouse.down()
    page.mouse.move(mobile_box["x"] + mobile_box["width"] * 0.45, mobile_box["y"] + mobile_box["height"] * 0.5, steps=4)
    page.mouse.up()
    if detail.count() != 0:
        raise RuntimeError("mobile chart drag incorrectly selected a candle")
    overflow = page.evaluate("() => document.documentElement.scrollWidth > window.innerWidth")
    if overflow:
        raise RuntimeError("stock chart creates page-level horizontal overflow at 390px")
    checks["stock_chart_interaction"] = {
        "code": code,
        "date": rising[1].get("date"),
        "desktop_and_mobile": True,
        "up_color": rising_style["fill"],
        "down_color": falling_style["fill"],
        "different_candle_replaced_detail": _chart_date_label(falling[1].get("date")),
        "close_button": True,
        "background_close": True,
        "fixture_detail": rising_detail_text,
        "mobile_rising_detail": mobile_rising_detail,
        "mobile_falling_detail": mobile_falling_detail,
        "keyboard_enter_space": True,
        "drag_guard": True,
    }

    page.set_viewport_size({"width": 1440, "height": 1000})
    full_detail, full_risk, anomaly = _choose_full_chart_fixture(data_root, rows)
    full_code = str(full_detail["code"])
    full_chart_url = urljoin(
        base_url.rstrip("/") + "/",
        f"stocks/{full_code}",
    )
    page.goto(full_chart_url, wait_until="domcontentloaded")
    full_chart = page.locator(".stock-full-chart-view")
    full_chart.wait_for(state="visible")
    expected_full_chart_tokens = [
        "20일선 대비",
        _display_signed_pct(full_detail.get("gap20")),
        "60일선 대비",
        _display_signed_pct(full_detail.get("gap60")),
        "당일 공매도 수량",
        "현재 대차잔고",
        "대차잔고는 공매도 대기 물량과 다릅니다.",
    ]
    if _finite(full_risk.get("short_trade_qty")) is not None:
        expected_full_chart_tokens.append(_display_quantity(full_risk.get("short_trade_qty")))
    if _finite(full_risk.get("loan_balance")) is not None:
        expected_full_chart_tokens.append(_display_quantity(full_risk.get("loan_balance")))
    for risk_value in (full_risk.get("short_trade_qty"), full_risk.get("loan_balance")):
        if _finite(risk_value) is not None:
            page.get_by_text(_display_quantity(risk_value), exact=True).wait_for(state="visible")
    full_chart_text = full_chart.inner_text()
    missing_full_chart_tokens = [
        token for token in expected_full_chart_tokens if token not in full_chart_text
    ]
    if missing_full_chart_tokens:
        raise RuntimeError(
            "full chart is missing signed units or observed quantities: "
            f"{missing_full_chart_tokens}"
        )
    page.set_viewport_size({"width": 390, "height": 844})
    page.reload(wait_until="domcontentloaded")
    page.locator(".stock-full-chart-view").wait_for(state="visible")
    if _finite(full_risk.get("loan_balance")) is not None:
        page.get_by_text(_display_quantity(full_risk.get("loan_balance")), exact=True).wait_for(state="visible")
    full_chart_mobile_overflow = page.evaluate(
        "() => document.documentElement.scrollWidth > window.innerWidth"
    )
    if full_chart_mobile_overflow:
        raise RuntimeError("full chart creates page-level horizontal overflow at 390px")
    checks["stock_full_chart_metrics"] = {
        "code": full_code,
        "as_of_date": (anomaly.get("snapshot") or {}).get("as_of_date"),
        "gap20": _display_signed_pct(full_detail.get("gap20")),
        "gap60": _display_signed_pct(full_detail.get("gap60")),
        "short_trade_qty": _display_quantity(full_risk.get("short_trade_qty")),
        "loan_balance": _display_quantity(full_risk.get("loan_balance")),
        "desktop_and_mobile": True,
        "mobile_overflow": False,
    }

    _verify_rs_lead_lag_surface(
        page=page,
        base_url=base_url,
        data_root=data_root,
        checks=checks,
    )

def verify_site(
    *,
    base_url: str,
    data_root: Path,
    timeout_ms: int,
    screenshot_path: Path,
    profile: str = "ui-fast",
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
    if not rows:
        raise RuntimeError("browser harness has no accepted stock rows")
    declared_universe_count = int(manifest.get("common_universe_count") or 0)
    universe_count = len(rows)
    warnings: list[str] = []
    if declared_universe_count != universe_count:
        warnings.append(
            f"manifest/scan count differs but accepted rows remain usable: manifest={declared_universe_count} scan={universe_count}"
        )
    replay = manifest.get("simulation_replay")
    feature_set = manifest.get("simulation_feature_tape_set")
    partitioned = isinstance(feature_set, dict)
    simulation_ready = profile == "full"
    if profile == "full":
        if partitioned:
            if feature_set.get("orders_authorized") is not False:
                raise RuntimeError("public simulation artifact must never authorize orders")
            if replay is not None or int(feature_set.get("universe_count") or 0) != universe_count:
                simulation_ready = False
                warnings.append("simulation feature-tape coverage differs; skipping optional full simulation smoke")
        elif not isinstance(replay, dict) or int(replay.get("universe_count") or 0) != universe_count:
            simulation_ready = False
            warnings.append("simulation replay coverage differs; skipping optional full simulation smoke")
    summarize_type = "summarize-preview" if partitioned else "summarize"
    summary_type = "summary-preview" if partitioned else "summary"
    initialize_type = "initialize-preview" if partitioned else "initialize"
    initialized_type = "initialized-preview" if partitioned else "initialized"

    search_row = _choose_search_row(rows)
    requests: list[str] = []
    failed_requests: list[str] = []
    console_errors: list[dict[str, str]] = []
    checks: dict[str, Any] = {"warnings": warnings}
    rs_analysis_published = (data_root / "rs-analysis.json").is_file()

    def is_ignorable_console_error(item: dict[str, str], *, allow_connection_refused: bool) -> bool:
        text = item["text"]
        url = item["url"]
        if "favicon" in text.lower() or "react devtools" in text.lower():
            return True
        if allow_connection_refused and text.startswith("Failed to load resource: net::ERR_CONNECTION_REFUSED"):
            return True
        # Static-only public builds may not contain an individual disclosure
        # object, and the compatibility simulation endpoint can reject a
        # request whose parameters do not match the sealed artifact.  Both
        # paths are expected read-only fallbacks, not UI regressions.
        if "/data/disclosures/" in url or "/api/stocks/" in url and url.endswith("/disclosures"):
            return True
        if "/api/simulation/shortterm/summary" in url:
            return True
        return not rs_analysis_published and (
            "/data/rs-analysis.json" in url or "/api/rs/analysis" in url
        )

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
            lambda message: console_errors.append({
                "text": message.text,
                "url": str(message.location.get("url") or ""),
            })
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

            _verify_ui_fast_surfaces(
                page=page,
                base_url=base_url,
                data_root=data_root,
                rows=rows,
                checks=checks,
            )
            _verify_central_anomaly_route_propagation(
                page=page,
                base_url=base_url,
                checks=checks,
            )
            if profile == "ui-fast" or not simulation_ready:
                severe_console_errors = [
                    item
                    for item in console_errors
                    if not is_ignorable_console_error(item, allow_connection_refused=True)
                ]
                if severe_console_errors:
                    raise RuntimeError(f"browser console errors: {severe_console_errors}")
                checks["expected_static_fallback_failures"] = [
                    url for url in failed_requests if "/api/scan/snapshot" in url
                ]
                return {
                    "ok": True,
                    "profile": profile,
                    "base_url": base_url.rstrip("/"),
                    "universe_count": universe_count,
                    "checks": checks,
                }

            requests.clear()
            page.goto(urljoin(base_url.rstrip("/") + "/", "simulation"), wait_until="domcontentloaded")
            title_meta = page.locator(".simulation-v2-title-meta.workspace-context-stamp")
            page.get_by_role("heading", name="시뮬레이션", exact=True).wait_for(
                state="visible"
            )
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
                timeout_seconds=120,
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

            if page.locator(".simulation-v2-inline-fields label", has_text="TOP N").count():
                raise RuntimeError("simulation screen exposes a variable TOP N control")
            initial_summary_request_count = len(
                [row for row in _trace(page) if row.get("direction") == "to" and row.get("type") == summarize_type]
            )
            selected_code = str(search_row["code"])
            page.locator(".simulation-v2-symbol-filter summary").click()
            symbol_search = page.get_by_placeholder("종목명 또는 코드 검색", exact=True)
            symbol_search.fill(selected_code)
            symbol_option = page.locator(
                ".simulation-v2-symbol-options label", has_text=selected_code
            ).first
            symbol_option.wait_for(state="visible")
            symbol_option.locator('input[type="checkbox"]').check()
            page.get_by_role("button", name="실행", exact=True).click()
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
                    and int((latest.get("query") or {}).get("top_n") or 0) == 5
                    and (latest.get("query") or {}).get("symbol_codes") == [selected_code]
                    else None
                ),
                detail="selected-symbol Worker request",
                timeout_seconds=30,
            )
            checks["simulation_worker_recompute"] = {
                "base_id": initialize.get("baseId"),
                "universe_count": universe_count,
                "initial_request_id": initial_request.get("id"),
                "changed_request_id": changed_request.get("id"),
                "initial_trade_count": initial_response.get("tradeCount"),
                "fixed_top_n": (changed_request.get("query") or {}).get("top_n"),
                "selected_symbol": selected_code,
            }

            page.get_by_role("button", name="기준 설정").click()
            anomaly_group = page.locator(
                "details.public-parameter-group", has_text="KSTOCK 연구용 위험 감점"
            )
            anomaly_group.locator("summary").click()
            anomaly_group.locator('input[aria-label*="최대 감점"]').wait_for(state="visible")
            anomaly_text = anomaly_group.inner_text()
            editable_slider_count = anomaly_group.locator('input[type="range"]').count()
            if editable_slider_count < 7:
                raise RuntimeError(f"central short-sale settings are incomplete: {editable_slider_count}")
            if "공개 비교·연구 화면에만 적용" not in anomaly_text or "실매매·주문에는 적용하지 않습니다." not in anomaly_text:
                raise RuntimeError(f"short-sale settings did not explain the research-only boundary: {anomaly_text}")
            checks["central_anomaly_settings"] = {
                "research_boundary": anomaly_text,
                "editable_slider_count": editable_slider_count,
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
                item
                for item in console_errors
                if not is_ignorable_console_error(item, allow_connection_refused=False)
            ]
            local_scan_fallback_failure = any(
                "/api/scan/snapshot" in url and ("127.0.0.1:8100" in url or "localhost:8100" in url)
                for url in failed_requests
            )
            if local_scan_fallback_failure:
                severe_console_errors = [
                    item
                    for item in severe_console_errors
                    if not item["text"].startswith("Failed to load resource: net::ERR_CONNECTION_REFUSED")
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
        "profile": profile,
        "base_url": base_url.rstrip("/"),
        "universe_count": universe_count,
        "checks": checks,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:4175")
    parser.add_argument("--data-root", type=Path, default=ROOT / "public-web" / "public" / "data")
    parser.add_argument("--timeout-ms", type=int, default=20_000)
    parser.add_argument("--profile", choices=("ui-fast", "full"), default="ui-fast")
    parser.add_argument("--output", type=Path, default=ROOT / "tmp" / "kstock_public_site_browser.json")
    parser.add_argument("--failure-screenshot", type=Path, default=ROOT / "tmp" / "kstock_public_site_browser_failure.png")
    parser.add_argument("--require-r2-primary", action="store_true")
    args = parser.parse_args()
    # Windows PowerShell commonly exposes cp949 stdout; emit the Korean
    # evidence JSON as UTF-8 so a passing harness never fails during reporting.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        result = verify_site(
            base_url=args.base_url,
            data_root=args.data_root.resolve(),
            timeout_ms=max(5_000, args.timeout_ms),
            screenshot_path=args.failure_screenshot.resolve(),
            profile=args.profile,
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
