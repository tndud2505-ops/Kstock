from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from scripts import reconcile_public_browser as sidecar
from scripts import verify_kstock_public_site_browser as verifier

API = {"id": "a" * 64, "image": "sha256:" + "1" * 64}
PIPELINE = {"id": "b" * 64, "image": "sha256:" + "2" * 64}


def test_plan_follows_public_api_namespace_and_pipeline_image():
    current = {"running": True, "network": API["id"], "image": PIPELINE["image"], "memory": sidecar.MEMORY}
    assert sidecar.plan(API, PIPELINE, current) == "keep"
    assert sidecar.plan({**API, "id": "c" * 64}, PIPELINE, current) == "replace"  # public-api recreated
    assert sidecar.plan(API, {**PIPELINE, "image": "sha256:" + "3" * 64}, current) == "replace"  # new release
    assert sidecar.plan(API, PIPELINE, {**current, "memory": None}) == "replace"  # older ceiling
    assert sidecar.plan(API, PIPELINE, {**current, "running": False}) == "replace"
    assert sidecar.plan(API, PIPELINE, None) == "replace"
    assert sidecar.plan(None, PIPELINE, current) == "remove"
    assert sidecar.plan(API, None, None) == "idle"


def test_sidecar_runs_outside_the_pool_with_its_own_ceiling():
    args = sidecar.run_arguments(API["id"], PIPELINE["image"])
    assert "--cgroup-parent" not in args
    assert args[args.index("--network") + 1] == f"container:{API['id']}"
    assert args[args.index("--memory") + 1] == args[args.index("--memory-swap") + 1] == "1536m"
    assert f"{sidecar.LABEL}.memory=1536m" in args
    assert args[args.index("--oom-score-adj") + 1] == "1000"
    assert args[-4:] == ["--port", "3311", "--host", "127.0.0.1"]


class FakeDocker:
    def __init__(self, api_id: str, sidecar_network: str | None):
        self.api_id, self.sidecar_network, self.calls = api_id, sidecar_network, []

    def __call__(self, *args: str) -> subprocess.CompletedProcess:
        self.calls.append(args)
        ok = lambda out="": subprocess.CompletedProcess(args, 0, out, "")
        if args[0] == "ps":
            service = [a for a in args if a.startswith("label=com.docker.compose.service=")][0].split("=")[-1]
            return ok(service + "-id\n")
        if args[:2] == ("inspect", "public-api-id"):
            return ok(json.dumps([{"Id": self.api_id, "Image": API["image"], "State": {"Running": True}}]))
        if args[:2] == ("inspect", "morning-pipeline-id"):
            return ok(json.dumps([{"Id": PIPELINE["id"], "Image": PIPELINE["image"], "State": {"Running": True}}]))
        if args[:2] == ("inspect", sidecar.NAME):
            if self.sidecar_network is None:
                return subprocess.CompletedProcess(args, 1, "", "No such object")
            labels = {f"{sidecar.LABEL}.network": self.sidecar_network, f"{sidecar.LABEL}.image": PIPELINE["image"],
                      f"{sidecar.LABEL}.memory": sidecar.MEMORY}
            return ok(json.dumps([{"State": {"Running": True}, "Config": {"Labels": labels}}]))
        if args[0] == "logs":
            return ok("Listening on ws://127.0.0.1:3311/\n")
        return ok("new-id\n")


def test_reconcile_replaces_stale_namespace_and_publishes_marker(tmp_path: Path):
    marker = tmp_path / "public_browser_sidecar.json"
    docker = FakeDocker(api_id="c" * 64, sidecar_network=API["id"])  # public-api was recreated
    result = sidecar.reconcile(docker=docker, marker=marker, sleep=lambda _: None)
    assert result["action"] == "replace"
    assert ("rm", "-f", sidecar.NAME) in docker.calls
    run = [c for c in docker.calls if c[0] == "run"][0]
    assert run[run.index("--network") + 1] == "container:" + "c" * 64
    payload = json.loads(marker.read_text(encoding="utf-8"))
    assert payload["endpoint"] == "ws://127.0.0.1:3311/" and payload["public_api_id"] == "c" * 64
    # A matching sidecar is left alone.
    steady = FakeDocker(api_id="c" * 64, sidecar_network="c" * 64)
    assert sidecar.reconcile(docker=steady, marker=marker, sleep=lambda _: None)["action"] == "keep"
    assert not [c for c in steady.calls if c[0] in {"run", "rm"}]


def test_marker_endpoint_is_linux_and_loopback_only(tmp_path: Path, monkeypatch):
    marker = tmp_path / "marker.json"
    marker.write_text(json.dumps({"endpoint": "ws://127.0.0.1:3311/"}), encoding="utf-8")
    monkeypatch.setattr(verifier.sys, "platform", "linux")
    assert verifier._isolated_browser_endpoint(marker) == "ws://127.0.0.1:3311/"
    marker.write_text(json.dumps({"endpoint": "ws://10.0.0.5:3311/"}), encoding="utf-8")
    assert verifier._isolated_browser_endpoint(marker) is None
    assert verifier._isolated_browser_endpoint(tmp_path / "missing.json") is None
    monkeypatch.setattr(verifier.sys, "platform", "win32")
    marker.write_text(json.dumps({"endpoint": "ws://127.0.0.1:3311/"}), encoding="utf-8")
    assert verifier._isolated_browser_endpoint(marker) is None


class FakeChromium:
    def __init__(self, failures: int):
        self.failures, self.connects, self.launches = failures, 0, 0

    def connect(self, endpoint: str, timeout: float):
        self.connects += 1
        if self.connects <= self.failures:
            raise RuntimeError("connection refused")
        return "isolated-browser"

    def launch(self, **kwargs):
        self.launches += 1
        return "local-browser"


def test_launch_uses_isolated_browser_and_falls_back_to_local(monkeypatch):
    monkeypatch.setattr(verifier, "_isolated_browser_endpoint", lambda marker=None: "ws://127.0.0.1:3311/")
    playwright = type("P", (), {})()
    playwright.chromium = FakeChromium(failures=2)  # sidecar restarting after a deployment
    clock = iter(range(0, 1000, 5))
    monkeypatch.setattr(verifier, "_connect_isolated_browser",
                        lambda pw, endpoint: verifier.__dict__["_connect_isolated_browser_original"](
                            pw, endpoint, sleep=lambda _: None, clock=lambda: next(clock)))
    assert verifier._launch_browser(playwright) == "isolated-browser"
    assert playwright.chromium.launches == 0
    playwright.chromium = FakeChromium(failures=10**6)  # sidecar never comes back
    assert verifier._launch_browser(playwright) == "local-browser"
    assert playwright.chromium.launches == 1


verifier._connect_isolated_browser_original = verifier._connect_isolated_browser


def test_no_marker_keeps_the_existing_local_launch(monkeypatch):
    monkeypatch.setattr(verifier, "_isolated_browser_endpoint", lambda marker=None: None)
    playwright = type("P", (), {})()
    playwright.chromium = FakeChromium(failures=0)
    assert verifier._launch_browser(playwright) == "local-browser"
    assert playwright.chromium.connects == 0


@pytest.fixture
def publication_site(tmp_path, monkeypatch):
    """Real touchless Chromium, local route fixtures, no external services."""
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    from threading import Thread

    state = {"fault": "", "requests": []}
    bodies = {
        "/": '<input id="scanner-search-input"><table class="scanner-data-table"><tbody><tr><td>Stock</td></tr></tbody></table>',
        "/rs": '<section class="rs-workspace"><div data-screen="lead-lag-desktop">Relationships</div></section>',
        "/longterm": '<div class="public-industry-workspace">Industries</div>',
        "/anomaly": '<section class="anomaly-hub"><div class="anomaly-hub-table-shell"><table class="anomaly-hub-table"><tbody><tr><td>Stock</td></tr></tbody></table></div></section>',
        "/stocks/000001": '<svg class="chart-svg" width="100" height="100"><text y="20">Chart</text></svg><span>Stock</span>',
    }

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            state["requests"].append(self.path)
            fault = state["fault"]
            status = 503 if fault == "unavailable" and self.path == "/anomaly" else (200 if self.path in bodies else 404)
            body = bodies.get(self.path, "")
            if fault == "blank" and self.path == "/stocks/000001":
                body = ""
            injection = {
                "asset": '<script src="/assets/missing.js"></script>',
                "private": '<script>fetch("/api/account/state").catch(()=>{})</script>',
                "write": '<script>fetch("/api/public/settings",{method:"POST"}).catch(()=>{})</script>',
                "runtime": '<script>throw new Error("broken runtime")</script>',
                "external": '<script src="https://optional.invalid/ad.js"></script><link rel="stylesheet" href="https://optional.invalid/ad.css">',
            }.get(fault, "") if self.path == "/" else ""
            payload = f'<html><body><div id="root">{body}</div>{injection}</body></html>'.encode()
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *_args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    (tmp_path / "scan-snapshot.json").write_text(json.dumps({"rows": [{"code": "000001", "name": "Stock", "rs_scoring_version": "industry-lead-lag-daily-role-max-v1"}]}))
    (tmp_path / "manifest.json").write_text(json.dumps({"common_universe_count": 1, "stock_exports": [{"code": "000001"}]}))
    def launch(pw):
        browser = pw.chromium.launch(headless=True)
        original = browser.new_context
        def new_context(**kwargs):
            assert kwargs.get("has_touch") is False
            context = original(**kwargs)
            context.route("https://optional.invalid/**", lambda route: route.abort() if route.request.url.endswith('.css') else route.fulfill(status=503, body="optional unavailable"))
            return context
        browser.new_context = new_context
        return browser
    monkeypatch.setattr(verifier, "_launch_browser", launch)

    def verify(profile="ui-fast"):
        return verifier.verify_site(base_url=f"http://127.0.0.1:{server.server_port}", data_root=tmp_path,
                                    screenshot_path=tmp_path / "failure.png", timeout_ms=500, profile=profile)
    try:
        yield state, verify
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_publication_lane_skips_features_but_full_enters_them(publication_site, monkeypatch):
    state, verify = publication_site
    def unexpected(*args, **kwargs):
        # Full QA begins with its desktop configuration after mobile availability.
        assert args[0].contexts[0].pages[0].viewport_size == {"width": 1440, "height": 1000}
        raise RuntimeError("full feature QA entered")
    for name in ("_verify_adfit_devices", "_verify_compact_scanner_filters", "_verify_four_factor_parity",
                 "_verify_ui_fast_surfaces", "verify_feature_explanations", "verify_industry_workspace",
                 "_verify_central_anomaly_route_propagation"):
        monkeypatch.setattr(verifier, name, unexpected)
    result = verify()
    assert result["ok"] is True
    assert {r["width"] for r in result["checks"]["publication_pages"]} == {1440, 390}
    assert {r["route"] for r in result["checks"]["publication_pages"]} == {"/", "/rs", "/longterm", "/anomaly", "/stocks/000001"}
    assert result["checks"]["simulation_removed"]["status"] == 404
    with pytest.raises(RuntimeError, match="full feature QA entered"):
        verify("full")


def test_publication_lane_warns_on_optional_external_asset_failures(publication_site):
    state, verify = publication_site
    state["fault"] = "external"
    result = verify()
    assert result["ok"] is True
    assert any("optional external asset unavailable" in warning for warning in result["checks"]["warnings"])


@pytest.mark.parametrize("fault,reason", [
    ("unavailable", "critical public route unavailable"),
    ("blank", "Timeout"),
    ("asset", "critical public assets/runtime failed"),
    ("runtime", "critical public assets/runtime failed"),
    ("private", "private runtime or API write path"),
    ("write", "private runtime or API write path"),
])
def test_publication_lane_blocks_critical_failures(publication_site, fault, reason):
    state, verify = publication_site
    state["fault"] = fault
    with pytest.raises(Exception, match=reason):
        verify()
    # The boundary guard stops requests before they can reach a runtime.
    assert not any(path.startswith("/api/") for path in state["requests"])


def test_publication_lane_has_one_deadline(monkeypatch):
    from unittest.mock import MagicMock
    page = MagicMock()
    page.goto.return_value.status = 200
    ticks = iter([0, 0, 0, 0, 61])
    monkeypatch.setattr(verifier.time, "monotonic", lambda: next(ticks))
    with pytest.raises(RuntimeError, match="shared loading budget"):
        verifier._verify_publication_surfaces(page, "http://localhost", "000001", timeout_ms=500)
    assert page.goto.call_count == 1
