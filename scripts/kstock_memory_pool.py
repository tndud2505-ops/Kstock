"""Read-only pool admission/readback and sealed rollback configuration.

No slice installation, service operation, BUY mutation or container update.
The existing private deployment harness owns every runtime transition.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

SERVICES = ("public-api", "trading-api", "morning-pipeline", "trading-scheduler")
MIB = 1024 * 1024


def host_budget(meminfo: str, requested: int | None = None) -> int:
    match = re.search(r"^MemTotal:\s+(\d+) kB", meminfo, re.M)
    if not match:
        raise RuntimeError("Host MemTotal is unavailable")
    total_kib = int(match[1])
    if requested is not None:
        if requested <= 0 or requested > total_kib * 1024 - 1024 * MIB:
            raise RuntimeError("The configured shared host budget cannot preserve the requested OS reserve")
        return requested
    budget = (total_kib // 1024 - 1024) // 2
    if budget <= 0:
        raise RuntimeError("Host cannot preserve the requested OS reserve")
    return budget * MIB


def verify_plan(config: dict, budget: int | None = None) -> bool:
    services = config.get("services", {})
    if any(services.get(name, {}).get("cgroup_parent") not in (None, "", "kstock.slice") for name in SERVICES):
        raise RuntimeError("A primary service selects an unreviewed cgroup parent")
    if not any(s.get("cgroup_parent") == "kstock.slice" for s in services.values()):
        return False
    if budget is None:
        budget = int(services.get(SERVICES[0], {}).get("mem_limit", 0))
    if budget <= 0:
        raise RuntimeError("The configured shared host budget must be positive")
    for name in SERVICES:
        settings = services.get(name, {})
        if (settings.get("cgroup_parent") != "kstock.slice"
            or int(settings.get("mem_limit", 0)) != budget
            or int(settings.get("memswap_limit", 0)) != budget):
            raise RuntimeError(f"Pool configuration differs from the shared host budget: {name}")
    scores = {name: int(services[name].get("oom_score_adj", 0)) for name in SERVICES}
    if any(scores[name] >= scores["morning-pipeline"] for name in SERVICES if name != "morning-pipeline"):
        raise RuntimeError("Analysis must have lower OOM survival preference than APIs/scheduler")
    return True


def read_parent(base: Path, budget: int) -> dict:
    if int((base / "memory.max").read_text().strip()) != budget:
        raise RuntimeError("The installed parent memory.max differs from the configured shared host budget")
    if (base / "memory.swap.max").read_text().strip() != "0":
        raise RuntimeError("The installed parent swap policy differs from the prepared pool")
    events = dict(line.split() for line in (base / "memory.events").read_text().splitlines())
    return {"path": str(base), "identity": base.stat().st_ino, "limit_bytes": budget,
            "current_bytes": int((base / "memory.current").read_text()),
            "events": {key: int(value) for key, value in events.items()}}


def runtime_env_path() -> Path:
    config_home = Path(os.environ.get("KSTOCK_CONFIG_HOME") or (Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "kstock"))
    return Path(os.environ.get("KSTOCK_RUNTIME_ENV_FILE") or config_home / "runtime.env")


def command(args: list[str], root: Path) -> str:
    environment = dict(os.environ)
    runtime = runtime_env_path()
    if runtime.is_file():
        # Reference/selection only. Never read credentials or import trading flags.
        for line in runtime.read_text().splitlines():
            if line.startswith(("KSTOCK_KIWOOM_REST_ENV_FILE=", "COMPOSE_FILE=")):
                key, value = line.split("=", 1)
                environment.setdefault(key, value.strip().strip('"\''))
    return subprocess.check_output(args, cwd=root, text=True, timeout=40, env=environment).strip()


def check(root: Path, *, runtime: bool = False, before: dict | None = None,
          require_pool: bool = False) -> dict:
    config = json.loads(command(["docker", "compose", "config", "--format", "json"], root))
    if not verify_plan(config):
        if require_pool or os.environ.get("KSTOCK_DEPLOY_REQUIRE_MEMORY_POOL") == "1":
            raise RuntimeError("This approved deployment requires the shared memory pool")
        if before and before.get("requested"):
            raise RuntimeError("The shared pool disappeared during deployment")
        ids = command(["docker", "compose", "ps", "-q"], root).splitlines()
        inspected = json.loads(command(["docker", "inspect", *ids], root)) if ids else []
        if any(item["HostConfig"].get("CgroupParent") == "kstock.slice" for item in inspected):
            raise RuntimeError("Running pool containers lost their persistent Compose selection")
        return {"requested": False, "pool_runtime_verified": False}
    # The resolved Compose chain owns the approved pool size. Keep the OS
    # reserve check independent of the historical equal-project default.
    budget = host_budget(Path("/proc/meminfo").read_text(), int(config["services"][SERVICES[0]]["mem_limit"]))
    info = json.loads(command(["docker", "info", "--format", "{{json .}}"], root))
    if info.get("CgroupDriver") != "systemd" or str(info.get("CgroupVersion")) != "2":
        raise RuntimeError("The shared pool requires the measured systemd/cgroup-v2 runtime")
    report = {"requested": True, "parent": read_parent(Path("/sys/fs/cgroup/kstock.slice"), budget)}
    if runtime:
        ids = command(["docker", "compose", "ps", "-q"], root).splitlines()
        inspected = json.loads(command(["docker", "inspect", *ids], root)) if ids else []
        members = {}
        for item in inspected:
            labels = item["Config"].get("Labels") or {}
            if str(labels.get("com.docker.compose.oneoff", "")).lower() == "true":
                continue
            name = labels.get("com.docker.compose.service")
            if name not in SERVICES:
                continue
            if name in members or labels.get("com.docker.compose.project") != config["name"]:
                raise RuntimeError("Pool container target identity is ambiguous")
            state, actual, expected = item["State"], item["HostConfig"], config["services"][name]
            if not state["Running"] or state.get("Health", {}).get("Status") != "healthy":
                raise RuntimeError(f"Pool service is not healthy: {name}")
            if (actual.get("CgroupParent") != "kstock.slice" or actual["Memory"] != budget
                # Compose omits a zero oom_score_adj from its normalized config.
                or actual["MemorySwap"] != budget
                or actual["OomScoreAdj"] != int(expected.get("oom_score_adj", 0))):
                raise RuntimeError(f"Installed pool settings differ: {name}")
            lines = Path(f'/proc/{state["Pid"]}/cgroup').read_text().splitlines()
            paths = [line[3:] for line in lines if line.startswith("0::")]
            if len(paths) != 1 or not paths[0].startswith("/kstock.slice/"):
                raise RuntimeError(f"Container is outside the shared parent: {name}")
            members[name] = {"id": item["Id"], "cgroup": paths[0], "restart_count": item["RestartCount"]}
        if set(members) != set(SERVICES):
            raise RuntimeError("All four primary containers must share the installed pool")
        report["members"] = members
        report["pool_runtime_verified"] = True
    if before and before.get("requested"):
        if before["parent"].get("identity") != report["parent"].get("identity"):
            raise RuntimeError("The parent cgroup was replaced; OOM counters are not comparable")
        previous = before["parent"]["events"]
        if any(value < previous.get(key, 0) for key, value in report["parent"]["events"].items()):
            raise RuntimeError("Parent memory counters reset during deployment")
        report["event_delta"] = {key: max(0, value - previous.get(key, 0)) for key, value in report["parent"]["events"].items()}
        if any(report["event_delta"].get(key, 0) for key in ("oom", "oom_kill", "oom_group_kill")):
            raise RuntimeError(f'A new parent memory OOM occurred during this deployment: {report["event_delta"]}')
    return report


def compose_selection(root: Path, path: Path | None = None) -> str | None:
    path = path or root / ".env"
    if path.is_symlink():
        raise RuntimeError("Compose selection must not be a symlink")
    content = path.read_bytes().decode("utf-8") if path.exists() else ""
    values = [line.split("=", 1)[1] for line in content.splitlines() if line.startswith("COMPOSE_FILE=")]
    if len(values) > 1:
        raise RuntimeError("Ambiguous persistent Compose selection")
    return values[0] if values else None


def write_compose_selection(root: Path, value: str | None, path: Path | None = None) -> None:
    path = path or root / ".env"
    if compose_selection(root, path) == value:  # Also checks target/single-field identity.
        return
    previous = path.read_bytes() if path.exists() else b""
    lines = [line for line in previous.decode("utf-8").splitlines(keepends=True) if not line.startswith("COMPOSE_FILE=")]
    content = "".join(lines)
    if value is not None:
        if "\n" in value or "\r" in value:
            raise RuntimeError("Invalid Compose selection")
        content += ("\n" if content and not content.endswith("\n") else "") + "COMPOSE_FILE=" + value + "\n"
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".compose-selection-", delete=False) as stream:
            temporary = Path(stream.name)
            os.chmod(temporary, path.stat().st_mode & 0o777 if path.exists() else 0o600)
            stream.write(content.encode("utf-8")); stream.flush(); os.fsync(stream.fileno())
        if (path.read_bytes() if path.exists() else b"") != previous or path.is_symlink():
            raise RuntimeError("Compose configuration changed during selection persistence")
        os.replace(temporary, path)
    finally:
        if temporary and temporary.exists():
            temporary.unlink()


def seal_rollback(directory: Path, root: Path | None = None) -> None:
    """Preserve the resolved file chain and captured runtime settings.

    Existing backups already store owner-only private env/inspect records. This
    owner-only resolved base also contains private env and must never be printed.
    """
    path = directory / "rollback-base.compose.json"
    config = json.loads(path.read_text())
    for name in SERVICES:
        inspected = directory / f"{name}.inspect.json"
        if not inspected.is_file():
            continue
        captured = json.loads(inspected.read_text())[0]
        actual = captured["HostConfig"]
        settings = config["services"][name]
        entries = captured["Config"]["Env"]
        environment = {}
        for entry in entries:
            key, separator, value = entry.partition("=")
            if not separator or not key or key in environment:
                raise RuntimeError("Captured rollback environment is ambiguous: " + name)
            environment[key] = value
        # Source handoff pins host env before this backup is resolved. Restore
        # the prior container's actual authority, not the target's inline pins.
        settings["environment"] = environment
        settings.pop("env_file", None)
        settings.update(mem_limit=actual["Memory"], memswap_limit=actual["MemorySwap"],
                        cgroup_parent=actual.get("CgroupParent", ""), oom_score_adj=actual["OomScoreAdj"],
                        mem_reservation=actual.get("MemoryReservation", 0))
    path.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
    os.chmod(path, 0o600)
    if root is not None:
        selection = directory / "previous-compose-selection.json"
        runtime = directory / "runtime.env"
        if not runtime.exists():
            runtime = runtime_env_path()
        previous = {"dot_env": compose_selection(root), "runtime_env": compose_selection(root, runtime)}
        selection.write_text(json.dumps(previous) + "\n", encoding="utf-8")
        os.chmod(selection, 0o600)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", type=Path, default=Path.cwd())
    parser.add_argument("--runtime", action="store_true")
    parser.add_argument("--require-pool", action="store_true")
    parser.add_argument("--before", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--seal-rollback", type=Path)
    parser.add_argument("--restore-selection", type=Path)
    parser.add_argument("--persist-selection", action="store_true")
    args = parser.parse_args()
    if args.seal_rollback:
        seal_rollback(args.seal_rollback, args.project_root.resolve())
        print('{"rollback_resource_configuration":"sealed"}')
        return 0
    if args.restore_selection:
        previous = json.loads((args.restore_selection / "previous-compose-selection.json").read_text())
        write_compose_selection(args.project_root.resolve(), previous["dot_env"])
        value = previous["runtime_env"] or previous["dot_env"]
        print(value.strip().strip('"\'') if value else "")
        return 0
    report = check(args.project_root.resolve(), runtime=args.runtime, require_pool=args.require_pool,
                   before=json.loads(args.before.read_text()) if args.before else None)
    if args.persist_selection and report.get("requested"):
        if not args.runtime:
            raise RuntimeError("Pool selection persistence requires runtime readback")
        runtime = runtime_env_path()
        selected = (os.environ.get("COMPOSE_FILE")
                    or compose_selection(args.project_root.resolve(), runtime)
                    or compose_selection(args.project_root.resolve()))
        if not selected:
            raise RuntimeError("No explicit final Compose selection to persist")
        if compose_selection(args.project_root.resolve(), runtime) is not None:
            # Preserve an already-existing boot selector, without adding a
            # second selector to the normal credential-reference-only env.
            write_compose_selection(args.project_root.resolve(), selected, runtime)
        # An existing EnvironmentFile selector outranks the checkout's .env at
        # boot. Update it first; interruption cannot silently select the old caps.
        write_compose_selection(args.project_root.resolve(), selected)
        report["compose_selection_persisted"] = True
    if args.output:
        args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        os.chmod(args.output, 0o600)
    print(json.dumps(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
