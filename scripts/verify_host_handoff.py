"""Verify the last writer's restart fences and the other host's guarded recovery.

Run on the controller over its existing pinned SSH connections. Both probes
are read-only. Financial receipts come from the existing deploy harness after
quiescence, one from the last writer and one from the restored API. This
command cannot grant ownership, stop services, or release an operator pause.
"""

import argparse
import inspect
import json
import re
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path


UNITS = ("kstock-public-pipeline.service", "kstock-public-browser.timer",
         "kstock-public-browser.service", "kstock-staged-activation.timer",
         "kstock-staged-activation.service")


def observe(role, expected_machine, checkout, control_reader, receipt_path, original_path):
    """Self-contained Linux host probe. Return only the fields needed by the controller."""
    import json
    import os
    import pwd
    import sqlite3
    import stat
    import subprocess
    from contextlib import closing
    from pathlib import Path

    def call(args, *, stdin=None, check=True):
        result = subprocess.run(args, input=stdin, capture_output=True, text=True,
                                timeout=100, env=dict(os.environ, LC_ALL="C"))
        if check and result.returncode:
            raise ValueError(f"{args[0]} read failed (exit {result.returncode})")
        return result

    if Path("/etc/machine-id").read_text().strip() != expected_machine:
        raise ValueError("Linux host identity differs")
    checkout_uid = Path(checkout).stat().st_uid

    def private_json(name):
        path = Path(name)
        if not path.is_absolute() or path != path.resolve(strict=True):
            raise ValueError("expected a real absolute receipt path")
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), encoding="utf-8") as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_uid not in {0, checkout_uid} or info.st_mode & 0o077:
                raise ValueError("expected an owner-only host receipt")
            return json.load(stream)

    stored = private_json(receipt_path)
    if stored.get("schema") != "kstock.private-handoff.v1" or stored.get("engine_state") != "STOPPED":
        raise ValueError("expected a quiesced KSTOCK financial receipt")
    receipt = {key: stored[key] for key in (
        "schema", "phase", "engine_state", "observed_at", "session_date", "account_fingerprint",
        "holdings_count", "holdings", "working_orders", "local_pending", "journal_count", "journal_updated_at")}
    docker = ["docker", "--host", "unix:///var/run/docker.sock"]
    ids = set()
    for selector in ("label=com.docker.compose.project=kstock", "name=^/kstock-public-browser$",
                     "label=kstock.public-browser=1"):
        ids.update(call(docker + ["ps", "-aq", "--no-trunc", "--filter", selector]).stdout.split())
    # Do not collect container environment, mounted secrets, or another project's inspect.
    layout = ('{{json .Name}} {{json .State.Status}} {{json .HostConfig.RestartPolicy.Name}} '
              '{{json .Config.Labels}}')
    containers = []
    for cid in sorted(ids):
        fields = call(docker + ["inspect", "--format", layout, cid]).stdout.strip().split(" ", 3)
        name, status, restart, labels = map(json.loads, fields)
        labels = labels or {}
        project = labels.get("com.docker.compose.project")
        browser = name == "/kstock-public-browser" and labels.get("kstock.public-browser") == "1"
        if (project != "kstock" and not browser) or (browser and project not in (None, "kstock")):
            raise ValueError("container project identity conflicts")
        if (name == "/kstock-public-browser") != browser:
            raise ValueError("named browser has no KSTOCK sidecar identity")
        containers.append(dict(id=cid, name=name, status=status, restart=restart, browser=browser,
                               service=labels.get("com.docker.compose.service"),
                               primary=str(labels.get("com.docker.compose.oneoff")).lower() == "false"
                               and labels.get("com.docker.compose.container-number") == "1",
                               checkout=labels.get("com.docker.compose.project.working_dir"),
                               revision=labels.get("org.opencontainers.image.revision")))
    if role == "fenced":
        units = {}
        for unit in UNITS:
            properties = call(["systemctl", "show", unit,
                               "--property=Id,LoadState,UnitFileState,ActiveState,NeedDaemonReload"]).stdout
            units[unit] = dict(line.split("=", 1) for line in properties.splitlines() if "=" in line)
        cron_owners = {"root", pwd.getpwuid(checkout_uid).pw_name}
        if checkout == "/home/ubuntu/Kstock":
            cron_owners.add("ubuntu")
        for user in cron_owners:
            result = call(["crontab", "-u", user, "-l"], check=False)
            if result.returncode == 1 and result.stderr.strip() == f"no crontab for {user}":
                continue
            if result.returncode:
                raise ValueError(f"could not read {user} crontab")
            if any("kstock" in line.lower() or "kiwom" in line.lower() for line in result.stdout.splitlines()
                   if line.strip() and not line.lstrip().startswith("#")):
                raise ValueError(f"{user} crontab still names the project")
        db = (Path(checkout) / "cache/rest_live_orders.sqlite3").resolve(strict=True)
        with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as conn:
            count, watermark, unresolved = conn.execute(
                "SELECT COUNT(*), COALESCE(MAX(updated_at), ''), "
                "COUNT(CASE WHEN status = 'RESERVED' THEN 1 END) FROM rest_pilot_order_intents"
            ).fetchone()
        original = private_json(original_path)
        return dict(units=units, containers=containers, journal=[count, watermark, unresolved],
                    receipt=receipt, original={k: original[k] for k in (
                        "new_buys_paused", "sell_only", "new_buys_paused_reason", "new_buys_paused_updated_by")})

    api, = [c for c in containers if c["service"] == "trading-api" and c["primary"] and not c["browser"]
            and c["checkout"] == checkout and c["status"] == "running"]
    embedded = call(docker + ["exec", api["id"], "cat", "/opt/kstock/source-commit"]).stdout.strip()
    if not embedded or embedded != api["revision"]:
        raise ValueError("trading API source and image revision differ")
    control = json.loads(call(docker + ["exec", "-i", api["id"], "python", "-"], stdin=control_reader).stdout)
    fields = ("mode", "is_engine_active", "cycle_stalled", "last_cycle_status", "last_cycle_at",
              "new_buys_paused", "sell_only", "new_buys_paused_reason", "new_buys_paused_updated_by")
    gateway_reader = (
        "import hashlib, json, urllib.request\n"
        "with urllib.request.urlopen('http://127.0.0.1:8200/api/gateway/status',timeout=30) as r:\n"
        "    envelope=json.load(r)\n"
        "    data=envelope.get('data',envelope)\n"
        "    account=str(data.get('resolved_account_no') or '').strip()\n"
        "    print(json.dumps({'ready':all(data.get(k) is True for k in "
        "('durable_buy_brake_engaged','connected','financial_snapshot_ready')), "
        "'account_fingerprint':hashlib.sha256(account.encode()).hexdigest() if account.isdigit() else None}))\n"
    )
    gateway = json.loads(call(docker + ["exec", "-i", api["id"], "python", "-"], stdin=gateway_reader).stdout)
    started = call(docker + ["inspect", "--format", "{{.State.StartedAt}}", api["id"]]).stdout.strip()
    return dict(revision=embedded, control={k: control.get(k) for k in fields},
                gateway=gateway, receipt=receipt, started=started)


def verify_fences(report, writer):
    for unit in UNITS:
        state = report["units"][unit]
        if not (state["Id"] == unit and state["ActiveState"] == "inactive" and
                state["LoadState"] == state["UnitFileState"] == "masked" and state["NeedDaemonReload"] == "no"):
            raise ValueError(f"{unit} lacks an effective persistent stop/start fence")
    for container in report["containers"]:
        if container["status"] not in {"created", "exited"} or container["restart"] != "no":
            raise ValueError(f"{container['name']} can still run or restart")
    if report["journal"] != [writer["journal_count"], writer["journal_updated_at"], 0]:
        raise ValueError("last writer's journal has advanced or contains an unresolved reservation")


def verify_protection(report, original, restored, commit):
    control = report["control"]
    gateway = report["gateway"]
    if (report["revision"] != commit or gateway["ready"] is not True
            or gateway["account_fingerprint"] != restored["account_fingerprint"]):
        raise ValueError("guarded trading API revision, broker readiness or durable BUY brake differs")
    for key in ("new_buys_paused", "sell_only"):
        if original[key] is not True or control[key] is not True:
            raise ValueError("original operator sell-only and BUY pause must both hold")
    for key in ("new_buys_paused_reason", "new_buys_paused_updated_by"):
        if not isinstance(original[key], str) or not original[key].strip() or control[key] != original[key]:
            raise ValueError(f"operator pause identity differs: {key}")
    if (control["is_engine_active"] is not True or control["mode"] != "real"
            or control["cycle_stalled"] is not False or control["last_cycle_status"] != "OK"):
        raise ValueError("guarded real engine has not completed a healthy protection cycle")
    cycle = datetime.fromisoformat(control["last_cycle_at"])
    reconciled = datetime.fromisoformat(restored["observed_at"])
    if reconciled < datetime.fromisoformat(report["started"].replace("Z", "+00:00")):
        raise ValueError("restored-account receipt predates this API process")
    now = datetime.now(timezone.utc)
    kst = now.astimezone(timezone(timedelta(hours=9)))
    market = kst.weekday() < 5 and (9, 0) <= (kst.hour, kst.minute) < (15, 40)
    if not reconciled < cycle <= now or (now - cycle).total_seconds() > (300 if market else 1800):
        raise ValueError("no completed protection cycle after the restored-account receipt")


def probe(target, machine, checkout, role, control_reader, windows, receipt_path, original_path=None):
    if not re.fullmatch(r"[\w.-]+(?:@[\w.-]+)?", target) or target.startswith("-"):
        raise ValueError("invalid SSH destination")
    if not re.fullmatch(r"[0-9a-f]{32}", machine):
        raise ValueError("invalid Linux machine identity")
    arguments = (role, machine, checkout, control_reader, receipt_path, original_path)
    program = (f"UNITS = {UNITS!r}\n" + inspect.getsource(observe) +
               f"\nimport json\nprint(json.dumps(observe(*{arguments!r})))\n")
    remote = ("wsl.exe -d KstockUbuntu --user root --exec python3 -"
              if windows else "sudo -n python3 -")
    result = subprocess.run(["ssh", "-T", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
                             "-o", "UpdateHostKeys=no", "-o", "ForwardAgent=no", "-o", "ClearAllForwardings=yes",
                             target, remote], input=program, capture_output=True, text=True, timeout=180)
    if result.returncode:
        raise ValueError(f"{role} host observation unavailable (SSH exit {result.returncode})")
    return json.loads(result.stdout)


def main():
    if __package__:
        from .recover_aws_failed_handoff import compare_handoff_identity, embedded_python
    else:
        from recover_aws_failed_handoff import compare_handoff_identity, embedded_python

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--last-writer", choices=("aws", "n95"), required=True)
    for name in ("aws", "n95"):
        parser.add_argument(f"--{name}-ssh", required=True, help="existing pinned SSH host")
        parser.add_argument(f"--{name}-machine-id", required=True)
        parser.add_argument(f"--{name}-checkout", required=True, help="absolute project path inside Linux")
    parser.add_argument("--source-commit", required=True)
    parser.add_argument("--original-control", required=True, help="pre-fence operator control on the last writer (absolute Linux path)")
    parser.add_argument("--writer-receipt", required=True, help="quiesced account pre-receipt on the last writer (absolute Linux path)")
    parser.add_argument("--restored-receipt", required=True, help="post/rollback account receipt on the restored host (absolute Linux path)")
    args = parser.parse_args()
    if args.aws_machine_id == args.n95_machine_id or not re.fullmatch(r"[0-9a-f]{40}", args.source_commit):
        parser.error("two distinct host identities and the exact restored source commit are required")
    harness = Path(__file__).with_name("run_aws_deploy_harness.sh").read_text(encoding="utf-8")
    linux = (args.aws_ssh, args.aws_machine_id, args.aws_checkout)
    wsl = (args.n95_ssh, args.n95_machine_id, args.n95_checkout)
    aws_writer = args.last_writer == "aws"
    writer = probe(*(linux if aws_writer else wsl), "fenced", "", not aws_writer,
                   args.writer_receipt, args.original_control)
    before = writer["receipt"]
    verify_fences(writer, before)
    reader = embedded_python(harness, "capture_private_handoff_control_state")
    report = probe(*(wsl if aws_writer else linux), "protected", reader, aws_writer, args.restored_receipt)
    after = report["receipt"]
    if before["phase"] != "pre" or after["phase"] not in {"post", "rollback"}:
        raise ValueError("expected the last writer pre-receipt and restored post/rollback receipt")
    compare_handoff_identity(before, after, harness)
    verify_protection(report, writer["original"], after, args.source_commit)
    print("last_writer_restart_fences=verified guarded_protection=verified")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, subprocess.TimeoutExpired) as exc:
        raise SystemExit(str(exc))
