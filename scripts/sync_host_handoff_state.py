"""Read-only evidence for a KSTOCK state transfer managed by restic.

guard runs on one enrolled Linux endpoint. It observes restart fences and, on
the last writer, checks its stopped containers' mount contract, pre-receipt and
order watermark. It does not hold the window open. Keep the external owner
fences held until verification and guarded recovery finish.

verify-pair reads an already detached, standalone SQLite pair and the existing
private capture receipt. Pin the receipt SHA-256 independently. Passing proves
byte identity to THAT capture; its cross-file consistency and currency depend
on when the source was frozen. Neither command selects or activates a checkout.
"""
import argparse
import contextlib
import hashlib
import json
import os
import re
import sqlite3
import stat
import subprocess
import sys
from datetime import datetime
from pathlib import Path

if __package__:
    from .verify_host_handoff import UNITS
else:
    from verify_host_handoff import UNITS

LEDGERS = ("rest_live_orders.sqlite3", "strategy_parameter_research_journal/entry_evidence.sqlite3")
SERVICES = {"trading-api", "trading-scheduler", "morning-pipeline", "public-api"}
TREES = ("cache", "tmp", "public-web/public/data", "public-web/dist")
CHECKOUT_ENV = (".env", "linux_autotrade.env", "public_pipeline.env", "kiwoom.rest.execution.env",
                "kiwoom.rest.execution.allowlist.env")
CONFIG_FILES = ("runtime.env", "secrets/kiwoom.rest.env", "github-readonly/known_hosts",
                "github-readonly/kstock-public-ed25519")


class Refused(Exception):
    """Messages are static so failures cannot expose private data."""


def require(condition, reason):
    if not condition:
        raise Refused(reason)


def command(*args, absent_unit=False):
    p = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                       timeout=90, env=dict(os.environ, LC_ALL="C"))
    require(p.returncode == 0 or (absent_unit and p.returncode == 4), "host observation unavailable")
    return p.stdout.decode().strip()


def real(path):
    require(path.is_absolute() and path == path.resolve(strict=True), "missing or redirected input path")
    return path


def content_hash(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def identity(s):
    return s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns


def private_json(path, expected, owners):
    info = real(path).stat()
    require(stat.S_ISREG(info.st_mode) and info.st_uid in owners and not info.st_mode & 0o077,
            "receipt must be owner-only")
    require(info.st_size <= 16 * 1024 * 1024, "unexpected receipt size")
    raw = path.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == expected, "receipt identity differs")
    return json.loads(raw)


def clean_database(path):
    real(path)
    require(path.is_file() and not any(os.path.lexists(str(path) + suffix)
                for suffix in ("-wal", "-shm", "-journal")), "standalone database required")
    return identity(path.stat())


def check_pair(cache, receipt):
    rows = receipt["source"]
    require(isinstance(rows, list) and len(rows) == len(LEDGERS) and
            {r["name"] for r in rows} == set(LEDGERS), "receipt lacks the exact ledger pair")
    before = {n: clean_database(cache / n) for n in LEDGERS}
    result = []
    for row in rows:
        name = row["name"]
        path = cache / name
        require(row["quick_check"] == "ok" and path.stat().st_size == row["bytes"] and
                content_hash(path) == row["sha256"], "ledger differs from source capture")
        with contextlib.closing(sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
            require(db.execute("PRAGMA quick_check").fetchall() == [("ok",)], "SQLite quick_check failed")
        result.append({k: row[k] for k in ("name", "bytes", "sha256", "quick_check")})
    require(all(clean_database(cache / n) == before[n] for n in LEDGERS), "pair changed during verification")
    return result


def mount_contract(checkout, config, research):
    common = {"/app/cache": (checkout / "cache", True), "/app/tmp": (checkout / "tmp", True)}
    public = checkout / "public-web/public/data"
    env = {"/app/linux_autotrade.env": (checkout / "linux_autotrade.env", False)}
    shared = {**common, **env, "/app/.git": (checkout / ".git", False),
              "/app/.gitignore": (checkout / ".gitignore", False),
              "/app/kiwoom.rest.env": (config / "secrets/kiwoom.rest.env", False)}
    return {
        "public-api": {**common, "/app/public-web/public/data": (public, False)},
        "trading-scheduler": {**common, **env},
        "trading-api": {**shared, "/app/public-web/public/data": (public, False),
                        **{"/app/" + n: (checkout / n, False) for n in CHECKOUT_ENV[-2:]}},
        "morning-pipeline": {**shared, "/app/public-web/public/data": (public, True),
                             "/app/public-web/dist": (checkout / "public-web/dist", True),
                             "/research": (research, True),
                             "/app/public_pipeline.env": (checkout / "public_pipeline.env", False),
                             "/run/kstock-github/key": (config / CONFIG_FILES[-1], False),
                             "/run/kstock-github/known_hosts": (config / CONFIG_FILES[-2], False)}}


def inspect_owners(checkout, config, research, revision, writer):
    for name in ("live_new_buys.paused", "linux_autotrade.paused"):
        p = real(checkout / "tmp" / name)
        require(p.is_file() and p.stat().st_size > 0, "durable trading or scheduler fence missing")
    for unit in UNITS:
        props = dict(line.split("=", 1) for line in command("systemctl", "show", unit,
            "--property=Id,LoadState,UnitFileState,ActiveState,NeedDaemonReload", absent_unit=True).splitlines())
        masked = props["LoadState"] == props["UnitFileState"] == "masked"
        require(props["Id"] == unit and props["ActiveState"] == "inactive" and props["NeedDaemonReload"] == "no"
                and (masked or (not writer and props["LoadState"] == "not-found")), "restart fence incomplete")
    contract = mount_contract(checkout, config, research)
    docker = ["docker", "--host", "unix:///var/run/docker.sock"]
    services = {}
    fmt = ('{{json .Name}}\n{{json .State.Status}}\n{{json .HostConfig.RestartPolicy.Name}}\n'
           '{{json .Config.Labels}}\n{{json .Mounts}}\n{{json .State.StartedAt}}\n{{json .State.FinishedAt}}')
    for cid in command(*docker, "ps", "-aq", "--no-trunc").split():
        name, status, restart, labels, mounts, start, finish = map(
            json.loads, command(*docker, "inspect", "--format", fmt, cid).splitlines())
        labels = labels or {}
        if labels.get("kstock.public-browser") == "1":
            require(name == "/kstock-public-browser", "unexpected browser sidecar")
        if labels.get("com.docker.compose.project") != "kstock" and not name.startswith("/kstock-"):
            for m in mounts:
                if m["Type"] == "bind" and m["RW"] and (status not in {"created", "exited"} or restart != "no"):
                    p = Path(m["Source"])
                    require(all(p != r and p not in r.parents and r not in p.parents
                                for r in (checkout, config, research)), "another container can write state")
            continue
        require(status in {"exited", "created"} and restart == "no", "project container can run or restart")
        if name == "/kstock-public-browser":
            require(labels.get("kstock.public-browser") == "1" and not mounts, "browser identity differs")
            continue
        service = labels.get("com.docker.compose.service")
        require(service in SERVICES and service not in services and labels.get("com.docker.compose.project") == "kstock"
                and labels.get("com.docker.compose.project.working_dir") == str(checkout), "Compose topology differs")
        if writer:
            if service == "trading-api":
                require(labels.get("org.opencontainers.image.revision") == revision, "stopped API revision differs")
            observed = {m["Destination"]: (Path(m["Source"]), m["RW"]) for m in mounts if m["Type"] == "bind"}
            require(len(observed) == len(mounts) and observed == contract[service], "source mount coverage differs")
        services[service] = (start, finish)
    if writer:
        require(set(services) == SERVICES, "source needs stopped containers for mount evidence")
    return services


def verify_writer(checkout, receipt, interval):
    def stamp(s):
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    require(receipt["schema"] == "kstock.private-handoff.v1" and receipt["phase"] == "pre"
            and receipt["engine_state"] == "STOPPED" and receipt["working_orders"] == receipt["local_pending"] == []
            and isinstance(receipt["holdings"], list) and len(receipt["holdings"]) == receipt["holdings_count"]
            and re.fullmatch("[0-9a-f]{64}", receipt["account_fingerprint"])
            and stamp(interval[0]) <= stamp(receipt["observed_at"]) <= stamp(interval[1]),
            "need a reconciled pre-receipt from the last API lifetime")
    path = checkout / "cache" / LEDGERS[0]
    before = clean_database(path)
    with contextlib.closing(sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        journal = db.execute("SELECT COUNT(*), COALESCE(MAX(updated_at),''), "
                             "COUNT(CASE WHEN status='RESERVED' THEN 1 END) FROM rest_pilot_order_intents").fetchone()
    require(clean_database(path) == before and journal == (receipt["journal_count"], receipt["journal_updated_at"], 0),
            "financial watermark differs from last writer")


def guard(args):
    co = real(args.checkout)
    cfg, research = args.config_root, args.research_root
    for p in (cfg, research):
        require(p.is_absolute() and p == p.resolve(), "storage root is relative or redirected")
    require(command("git", "-c", "safe.directory=" + str(co), "-C", str(co), "rev-parse", "HEAD") == args.revision,
            "unexpected checkout revision")
    writer = args.role == "writer"
    owners = inspect_owners(co, cfg, research, args.revision, writer)
    if writer:
        require(args.receipt and args.receipt_sha256, "writer needs pinned pre-receipt")
        verify_writer(co, private_json(args.receipt, args.receipt_sha256, {0, co.stat().st_uid}), owners["trading-api"])
    paths = [*(co / n for n in TREES + CHECKOUT_ENV), research, *(cfg / n for n in CONFIG_FILES)]
    if writer:
        for p in paths:
            real(p)
    return {"role": args.role, "observed": "container, systemd and durable file fences",
            "source_mounts_checked": writer, "state_paths": [str(p) for p in paths]}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="action", required=True)
    g = sub.add_parser("guard", help="one endpoint's point-in-time fence evidence")
    g.add_argument("--role", choices=("writer", "receiver"), required=True)
    for key in ("checkout", "config-root", "research-root"):
        g.add_argument("--" + key, type=Path, required=True)
    g.add_argument("--revision", required=True)
    v = sub.add_parser("verify-pair", help="verify a previously restored, root-private SQLite pair")
    v.add_argument("--cache", type=Path, required=True, help="detached restore's ledger directory")
    for cmd in (g, v):
        cmd.add_argument("--machine-id", required=True, help="independently enrolled Linux machine ID")
        cmd.add_argument("--receipt", type=Path, required=cmd is v)
        cmd.add_argument("--receipt-sha256", required=cmd is v)
    args = parser.parse_args()
    require(sys.platform == "linux" and os.geteuid() == 0, "run on the enrolled Linux endpoint")
    require(re.fullmatch("[0-9a-f]{32}", args.machine_id) and
            Path("/etc/machine-id").read_text().strip() == args.machine_id, "unexpected Linux machine identity")
    if args.action == "guard":
        require(re.fullmatch("[0-9a-f]{40}", args.revision), "exact checkout revision required")
        result = guard(args)
    else:
        cache = real(args.cache)
        require(command("findmnt", "-T", str(cache), "-n", "-o", "FSTYPE") == "ext4", "ext4 restore required")
        ledger_paths = [cache / name for name in LEDGERS]
        for p in {cache, *ledger_paths, *(db.parent for db in ledger_paths)}:
            info = real(p).stat()
            require(info.st_uid == 0 and not info.st_mode & 0o077, "root-private restore required")
        result = {"files": check_pair(cache, private_json(args.receipt, args.receipt_sha256, {0}))}
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    try:
        main()
    except Refused as exc:
        raise SystemExit(str(exc))
    except (OSError, ValueError, KeyError, TypeError, sqlite3.Error, subprocess.TimeoutExpired) as exc:
        raise SystemExit("observation incomplete (" + type(exc).__name__ + ")") from None
