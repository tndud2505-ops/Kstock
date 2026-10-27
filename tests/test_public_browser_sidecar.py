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
    assert args[args.index("--memory") + 1] == args[args.index("--memory-swap") + 1] == "2g"
    assert f"{sidecar.LABEL}.memory=2g" in args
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
