"""Retire one exact Compose service inside the existing deployment transaction.

The owner-only deployment backup is the rollback record. No broad orphan removal
or container restart against an obsolete public-api network namespace is used.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import uuid

SERVICE = "public-research-scheduler"
RECEIPT = "retired-public-research.json"
OVERRIDE = "retired-public-research.compose.json"


def run(*args: str) -> str:
    return subprocess.run(args, check=True, capture_output=True, text=True,
                          timeout=180).stdout.strip()


def inspect(container: str) -> dict:
    rows = json.loads(run("docker", "inspect", container))
    if len(rows) != 1:
        raise ValueError("ambiguous container identity")
    return rows[0]


def labels_match(info: dict, project: str, service: str) -> bool:
    labels = info["Config"].get("Labels") or {}
    return (labels.get("com.docker.compose.project") == project
            and labels.get("com.docker.compose.service") == service
            and str(labels.get("com.docker.compose.oneoff", "")).lower() == "false"
            and labels.get("com.docker.compose.container-number") == "1")


def find_service(project: str, service: str) -> str | None:
    ids = run("docker", "ps", "-aq", "--no-trunc", "--filter",
              f"label=com.docker.compose.project={project}", "--filter",
              f"label=com.docker.compose.service={service}").splitlines()
    primary = []
    for container in ids:
        info = inspect(container)
        labels = info["Config"].get("Labels") or {}
        if str(labels.get("com.docker.compose.oneoff", "")).lower() == "true":
            continue
        if not labels_match(info, project, service):
            raise ValueError("unexpected Compose container identity")
        primary.append(container)
    if len(primary) > 1:
        raise ValueError("multiple containers for the retiring service")
    return primary[0] if primary else None


def write_json(path: Path, value: dict) -> None:
    # The deployment owns this directory; exclusive creation rejects retries
    # against somebody else's existing record.
    with path.open("x", encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2)
    path.chmod(0o600)


def validate_backup(path: Path) -> Path:
    info = path.lstat()
    if (not stat.S_ISDIR(info.st_mode) or stat.S_ISLNK(info.st_mode)
            or (hasattr(os, "getuid") and info.st_uid != os.getuid())
            or (os.name != "nt" and info.st_mode & 0o077)):
        raise ValueError("deployment backup must be an owner-only directory")
    return path.resolve()


def service_definition(info: dict, image: str) -> dict:
    config, host = info["Config"], info["HostConfig"]
    volumes = []
    for mount in info.get("Mounts", []):
        if mount["Type"] not in {"bind", "volume"}:
            raise ValueError("unsupported retiring service mount")
        volumes.append({"type": mount["Type"],
                        "source": mount.get("Name") if mount["Type"] == "volume" else mount["Source"],
                        "target": mount["Destination"], "read_only": not mount["RW"]})
    # This historical service uses host binds, not unnamed/external volumes.
    if any(v["type"] != "bind" for v in volumes):
        raise ValueError("retired service volume needs an explicit rollback definition")
    result = {"image": image, "pull_policy": "never", "network_mode": "service:public-api",
              "environment": config.get("Env", []), "volumes": volumes,
              "restart": host.get("RestartPolicy", {}).get("Name") or "no"}
    for source, target in (("Cmd", "command"), ("Entrypoint", "entrypoint"),
                           ("WorkingDir", "working_dir"), ("User", "user"),
                           ("StopSignal", "stop_signal")):
        if config.get(source) is not None and config[source] != "":
            result[target] = config[source]
    health = config.get("Healthcheck")
    if health:
        result["healthcheck"] = {"test": health["Test"]}
        for source, target in (("Interval", "interval"), ("Timeout", "timeout"),
                               ("StartPeriod", "start_period"), ("StartInterval", "start_interval")):
            if health.get(source):
                result["healthcheck"][target] = f"{health[source]}ns"
        if health.get("Retries"):
            result["healthcheck"]["retries"] = health["Retries"]
    return result


def capture(root: Path, backup: Path, public_container: str) -> None:
    public = inspect(public_container)
    project = public["Config"]["Labels"]["com.docker.compose.project"]
    if not labels_match(public, project, "public-api"):
        raise ValueError("public-api identity mismatch")
    container = find_service(project, SERVICE)
    receipt = {"project": project, "container": container, "present": bool(container)}
    if container:
        info = inspect(container)
        commit = (info["Config"].get("Labels") or {}).get("org.opencontainers.image.revision", "")
        if not re.fullmatch(r"[0-9a-f]{40}", commit):
            raise ValueError("retired service source identity missing")
        run("git", "-C", str(root), "merge-base", "--is-ancestor", commit, "HEAD")
        image = info["Image"]
        image_info = json.loads(run("docker", "image", "inspect", image))[0]
        if image_info["Config"]["Labels"].get("org.opencontainers.image.revision") != commit:
            raise ValueError("retired service image source identity mismatch")
        if info["HostConfig"].get("NetworkMode") != f"container:{public['Id']}":
            raise ValueError("retired service public network identity mismatch")
        rollback_image = f"kstock-rollback-public-research:{backup.name}"
        definition = service_definition(info, rollback_image)
        receipt["rollback_token"] = uuid.uuid4().hex
        definition["labels"] = {"io.kstock.retired-service-rollback": receipt["rollback_token"]}
        run("docker", "image", "tag", image, rollback_image)
        write_json(backup / f"{SERVICE}.inspect.json", info)
        write_json(backup / OVERRIDE, {"services": {SERVICE: definition}})
        receipt.update(image=image, source_commit=commit, running=bool(info["State"]["Running"]))
    write_json(backup / RECEIPT, receipt)


def exact_original(receipt: dict) -> dict | None:
    found = find_service(receipt["project"], SERVICE)
    if not found:
        return None
    if found != receipt["container"]:
        raise ValueError("retiring container was replaced outside deployment")
    info = inspect(found)
    if info["Image"] != receipt["image"]:
        raise ValueError("retiring container image changed")
    return info


def transition(action: str, root: Path, backup: Path) -> None:
    receipt = json.loads((backup / RECEIPT).read_text(encoding="utf-8"))
    project = receipt["project"]
    if not receipt["present"]:
        if find_service(project, SERVICE):
            raise ValueError("an unexpected retired service appeared")
        return
    if action in {"stop", "finalize"}:
        info = exact_original(receipt)
        if info is None:
            if action == "stop":
                raise ValueError("retiring service disappeared before cutover")
            return
        if action == "stop":
            run("docker", "stop", "--time", "30", info["Id"])
        else:
            if info["State"]["Running"]:
                raise ValueError("refusing to remove a running retired service")
            run("docker", "rm", info["Id"])
        return
    public_id = find_service(project, "public-api")
    existing_id = find_service(project, SERVICE)
    if existing_id:
        existing = inspect(existing_id)
        if existing["Image"] != receipt["image"] or (
            existing_id != receipt["container"] and
            existing["Config"].get("Labels", {}).get("io.kstock.retired-service-rollback")
                != receipt["rollback_token"]
        ):
            raise ValueError("rollback target was replaced outside deployment")
    if not public_id or inspect(public_id)["State"].get("Health", {}).get("Status") != "healthy":
        raise ValueError("rollback public-api is not healthy")
    expected_public_image = (backup / "public-api.image-id").read_text().strip()
    if inspect(public_id)["Image"] != expected_public_image:
        raise ValueError("rollback public-api image mismatch")
    command = ["docker", "compose", "--project-directory", str(root), "-p", project,
               "-f", str(root / "compose.yaml"), "-f", str(backup / "rollback.compose.yaml"),
               "-f", str(backup / OVERRIDE)]
    # Re-create so service:public-api attaches to the restored API namespace.
    if receipt["running"]:
        run(*command, "up", "-d", "--no-build", "--no-deps", "--force-recreate", "--wait", SERVICE)
    else:
        run(*command, "up", "--no-start", "--no-build", "--no-deps", "--force-recreate", SERVICE)
    restored_id = find_service(project, SERVICE)
    restored = inspect(restored_id or "")
    if (restored["Image"] != receipt["image"]
            or restored["HostConfig"]["NetworkMode"] != f"container:{public_id}"
            or bool(restored["State"]["Running"]) != receipt["running"]):
        raise ValueError("retired service rollback identity/state mismatch")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("capture", "stop", "rollback", "finalize"))
    parser.add_argument("--project-root", required=True, type=Path)
    parser.add_argument("--backup", required=True, type=Path)
    parser.add_argument("--public-container")
    args = parser.parse_args()
    backup = validate_backup(args.backup)
    if args.action == "capture":
        capture(args.project_root.resolve(), backup, args.public_container or "")
    else:
        transition(args.action, args.project_root.resolve(), backup)
    print(f"retired_public_research={args.action}:ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
