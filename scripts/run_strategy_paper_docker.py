"""Deploy and verify an isolated synthetic-only three-container rehearsal."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import uuid


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", required=True)
    parser.add_argument("--source-commit", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    root = args.output.resolve()
    if root.exists():
        raise ValueError("output already exists; inspect existing receipt instead of duplicating a run")
    repo = Path(__file__).resolve().parents[1]
    env = dict(os.environ, STRATEGY_PAPER_ROOT=root.as_posix(), STRATEGY_PAPER_IMAGE=args.image)
    project = "kstock-paper-" + uuid.uuid4().hex[:12]
    compose = ["docker", "compose", "-f", str(repo / "deploy/strategy-paper/compose.yaml"), "-p", project]

    def run(command, timeout=180):
        return subprocess.check_output(command, env=env, cwd=repo, text=True, timeout=timeout).strip()

    image = json.loads(run(["docker", "image", "inspect", args.image]))[0]
    if image["Config"].get("Labels", {}).get("org.opencontainers.image.revision") != args.source_commit:
        raise ValueError("image source revision mismatch")
    # Freeze the exact image for every container, even if a local tag later moves.
    env["STRATEGY_PAPER_IMAGE"] = image["Id"]
    root.mkdir(parents=True)
    for name in ("input", "legacy", "chart", "executor"):
        (root / name).mkdir()
        (root / name).chmod(0o777 if name != "input" else 0o755)
    run([sys.executable, "scripts/run_strategy_engine_rehearsal.py", "fixture", "--input", str(root / "input/fixture.json")])
    receipt = {"project": project, "source_commit": args.source_commit, "image_id": image["Id"],
               "orders_authorized": False, "status": "preparing", "containers": {}}

    def save():
        (root / "receipt.json").write_text(json.dumps(receipt, indent=2), encoding="utf-8")

    save()
    try:
        run(compose + ["create"])
        expected = {
            "legacy-decision": {"/input": ("input", False), "/output": ("legacy", True)},
            "chart-decision": {"/input": ("input", False), "/output": ("chart", True)},
            "paper-executor": {"/input": ("input", False), "/output": ("executor", True),
                               "/legacy": ("legacy", False), "/chart": ("chart", False)},
        }
        for service, mounts in expected.items():
            cid = run(compose + ["ps", "-a", "-q", service])
            info = json.loads(run(["docker", "inspect", cid]))[0]
            host, config = info["HostConfig"], info["Config"]
            actual = {m["Destination"]: (m["Source"], m["RW"]) for m in info["Mounts"] if m["Type"] != "tmpfs"}
            wanted = {target: (str(root / name), writable) for target, (name, writable) in mounts.items()}
            if (actual != wanted or info["Image"] != image["Id"] or config["User"] != "65532:65532"
                    or host["NetworkMode"] != "none" or not host["ReadonlyRootfs"]
                    or host["Privileged"] or host.get("PortBindings") or host.get("CapAdd")
                    or host["Memory"] != 512*1024*1024 or host["NanoCpus"] != 500_000_000
                    or host["PidsLimit"] != 64 or "ALL" not in host["CapDrop"]
                    or "no-new-privileges:true" not in host["SecurityOpt"]):
                raise ValueError("container isolation mismatch: " + service)
            # Inherited image ENV is allowed; newly injected credentials are not.
            inherited = set(image["Config"].get("Env") or [])
            allowed = {"KIWOOM_REST_TRADING_LIVE_ORDERS=0", "KIWOM_LINUX_AUTOTRADE_ENABLED=0", "KIWOM_LINUX_AUTOTRADE_CONFIRM_LIVE=0"}
            if set(config.get("Env") or []) - inherited - allowed:
                raise ValueError("unexpected injected environment")
            receipt["containers"][service] = {"id": cid, "before": info}
        save()
        for names in (("legacy-decision", "chart-decision"), ("paper-executor",)):
            run(compose + ["start", *names])
            for name in names:
                cid = receipt["containers"][name]["id"]
                code = run(["docker", "wait", cid])
                (root / (name + ".log")).write_text(run(["docker", "logs", cid]), encoding="utf-8")
                info = json.loads(run(["docker", "inspect", cid]))[0]
                receipt["containers"][name]["after"] = info
                if code != "0" or info["State"]["OOMKilled"] or info["RestartCount"]:
                    raise ValueError("container failed: " + name)
        report_path = root / "executor/report.json"
        report = json.loads(report_path.read_text(encoding="utf-8"))
        if report.get("status") != "passed" or report.get("orders_authorized") is not False:
            raise ValueError("missing successful synthetic report")
        receipt.update(status="passed", report_sha256=hashlib.sha256(report_path.read_bytes()).hexdigest())
    except Exception as exc:
        receipt.update(status="failed", error=str(exc))
        raise
    finally:
        save()
        # Leave exited containers and their exact IDs available for inspection.
    print(json.dumps({k: receipt[k] for k in ("status", "project", "source_commit", "image_id")}))


if __name__ == "__main__":
    main()
