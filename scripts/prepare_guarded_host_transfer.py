"""Source-only, pre-grant KSTOCK handoff. Run via the controller's pinned SSH pipe.

prepare is a transient source systemd service with local ExecStopPost recovery.
The SAME API stays online. After quiescence the controller must explicitly
retain a reversible prepared source (hold_withheld) or abort. EOF/timeout
restores the source without consulting dead stdin. Neither action grants
receiver authority. The target stays networkless until a separately committed
source grant. A replaced container or an uncertain grant needs other recovery.

For each stdout fence_challenge the authenticated controller must re-observe
KstockUbuntu and reply on stdin with the same transaction, phase, nonce and
receiver_machine_id, event=fence_proof, local_v4/local_v6/docker_v4/docker_v6/
held=true and authority_offered=false. For phase source_prepared only, supply
decision=abort or hold_withheld. The latter leaves the original stopped engine,
both file brakes and a durable, locally recoverable ticket. No decision here
authorizes granting the target. After the paired executor has stopped the
original API and produced the canonical private-handoff-pre.json, it calls
close-pregrant --writer-pre PATH under both source locks before any external
offer. This only disables early recovery. The guard owner retains the fence until
a separate explicit grant. A saved firewall receipt is not a challenge response.
On verified recovery the temporary scheduler brake is released back to its
original dynamic policy. The durable adapter BUY brake remains installed.
If the original API container was stopped after preparation, recover starts
only that container. Both brakes remain after the verified cycle; the seal
executor owns boot fences and eventual scheduler adoption.
"""

import argparse
import contextlib
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import secrets
import select
import sqlite3
import stat
import subprocess
import sys
import tempfile
import time

if __package__:
    from .deploy_pause_provenance import pause_is_owned, release_owned_pause
    from .recover_aws_failed_handoff import compare_handoff_identity, compare_receipts, embedded_python, require
    from .verify_host_handoff import verify_protection
else:
    from deploy_pause_provenance import pause_is_owned, release_owned_pause
    from recover_aws_failed_handoff import compare_handoff_identity, compare_receipts, embedded_python, require
    from verify_host_handoff import verify_protection


POLICY = ("new_buys_paused", "sell_only", "new_buys_paused_reason", "new_buys_paused_updated_by")
IN_FLIGHT = {"INIT_DATA_LOADING", "ACCOUNT_SYNCING", "BUILDING_SNAPSHOT", "PRICE_WARMUP", "READY"}


def verify_reply(challenge, proof):
    require(isinstance(proof, dict) and proof.get("event") == "fence_proof"
            and all(proof.get(k) == challenge[k] for k in ("transaction", "phase", "nonce", "receiver_machine_id"))
            and all(proof.get(k) is True for k in ("held", "local_v4", "local_v6", "docker_v4", "docker_v6"))
            and proof.get("authority_offered") is False, "current receiver pre-grant proof refused")


def controller_proof(tx, receiver, phase):
    challenge = dict(event="fence_challenge", transaction=tx, receiver_machine_id=receiver,
                     phase=phase, nonce=secrets.token_hex(32))
    print(json.dumps(challenge), flush=True)
    deadline = time.monotonic() + 120
    line = bytearray()
    while b"\n" not in line and len(line) <= 8192:
        require(select.select([sys.stdin], [], [], max(0, deadline - time.monotonic()))[0],
                "controller fence proof timed out")
        data = os.read(sys.stdin.fileno(), 8193 - len(line))
        if not data:
            break
        line.extend(data)
    require(line.endswith(b"\n") and len(line) <= 8192, "controller disconnected or invalid fence response")
    proof = json.loads(line)
    verify_reply(challenge, proof)
    return proof


def save(path, value):
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=".guarded-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(value, stream, sort_keys=True)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
        sync_dir(path.parent)
    finally:
        Path(name).unlink(missing_ok=True)


def sync_dir(path):
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


@contextlib.contextmanager
def dispatch_lock(directory):
    import fcntl
    fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


# These programs execute inside the pinned trading-api container. Raw broker
# replies stay in that container. Only normalized receipts and controls cross
# its boundary. Recovery phases read OrderStore after the API reconciles it.
INSIDE = '''
from contextlib import redirect_stdout
from datetime import datetime, timezone
import fcntl, hashlib, io, json, os, sqlite3, sys, tempfile, urllib.error, urllib.request
from pathlib import Path

def request(path, body=None):
    req = urllib.request.Request("http://127.0.0.1:8200" + path,
        data=None if body is None else json.dumps(body).encode(), headers={"Content-Type":"application/json"})
    with urllib.request.urlopen(req, timeout=240 if body is not None else 60) as response:
        result = json.load(response)
    if result.get("ok") is not True:
        raise RuntimeError("source API refused operation")
    return result["data"]

def captured(program):
    output = io.StringIO()
    with redirect_stdout(output):
        exec(compile(program, "<sealed-harness>", "exec"), {"__name__":"__main__"})
    return json.loads(output.getvalue())

def current():
    control = captured(spec["control_program"])
    fields = ("engine_state","is_engine_active","mode","new_buys_paused","sell_only",
        "new_buys_paused_reason","new_buys_paused_updated_by","last_cycle_at","last_cycle_status",
        "cycle_stalled","live_positions_count","working_live_orders_count","pending_orders_count","generated_at")
    result = {key:control.get(key) for key in fields}
    persisted = json.loads(Path("/app/cache/autotrade_state.json").read_text(encoding="utf-8-sig"))
    result["our_stop"] = (persisted.get("stop_requested_source") == "guarded_host_transfer"
                          and persisted.get("stop_requested_reason") == spec["tx"])
    return result

if op == "control":
    output = current()
elif op == "route":
    directory = Path("/app/tmp/guarded-host-transfer")
    if (not os.access(directory/"dispatch", os.R_OK | os.W_OK)
            or os.environ.get("KIWOM_AUTOSTART_PAUSE_PATH") != "/app/tmp/linux_autotrade.paused"
            or os.environ.get("KIWOOM_REST_TRADING_BUY_BRAKE_FILE") != "/app/tmp/live_new_buys.paused"):
        raise RuntimeError("source return route is unavailable")
    output = {"ack":True}
elif op == "gateway":
    gateway = request("/api/gateway/status")
    account = str(gateway.get("resolved_account_no") or "").strip()
    caps = gateway.get("capabilities") or {}
    output = dict(ready=all(gateway.get(k) is True for k in
        ("durable_buy_brake_engaged","connected","financial_snapshot_ready")),
        can_start=bool(caps.get("buy_submit") or caps.get("order_submit")),
        can_sell=bool(caps.get("sell_submit") or caps.get("order_submit")),
        account_fingerprint=hashlib.sha256(account.encode()).hexdigest() if account.isdigit() else None)
elif op in ("admit", "recovery-before", "recovery-after"):
    report = captured(spec["account_program"])
    checks = {row["name"]:row for row in report["endpoint_checks"]}
    prepare = checks["account_prepare"]["data"]
    auth = checks["account_auth_status"]["data"]
    account = str(auth.get("resolved_account_no") or "").strip()
    if not (all(row["ok"] is True for row in checks.values()) and account.isdigit()
        and all(view.get("connected") is True and view.get("financial_snapshot_ready") is True
            and view.get("auth_status") == "ready" and view.get("server_mode") == "real" for view in (prepare,auth))
        and prepare.get("prepare_completed") is True and prepare.get("account_queries_complete") is True
        and str(prepare.get("resolved_account_no") or "").strip() == account):
        raise RuntimeError("incomplete fresh real account")
    if op == "admit":
        if (not isinstance(prepare.get("holdings"),list) or not prepare["holdings"] or prepare.get("open_orders") != []
                or not isinstance(prepare.get("order_history"),list) or prepare.get("last_error")
                or prepare.get("sync_errors") or prepare.get("reconciliation_required")):
            raise RuntimeError("guarded restart needs held exposure and zero open orders")
        with sqlite3.connect("file:/app/cache/rest_live_orders.sqlite3?mode=ro",uri=True) as db:
            if db.execute("SELECT 1 FROM rest_pilot_order_intents WHERE status='RESERVED' LIMIT 1").fetchone():
                raise RuntimeError("unresolved reservation")
        output = {"account_fingerprint":hashlib.sha256(account.encode()).hexdigest()}
    else:
        with tempfile.TemporaryDirectory(dir="/dev/shm") as tmp:
            directory = Path(tmp)
            paths = [directory/name for name in ("prepare","control","result")]
            paths[0].write_text(json.dumps(report))
            paths[1].write_text(json.dumps(current()))
            sys.argv = ["receipt",op,str(paths[0]),str(paths[1]),"/app/cache/orders.json",
                "/app/cache/rest_live_orders.sqlite3","/app/kiwoom.rest.execution.env",str(paths[2])]
            with redirect_stdout(io.StringIO()):
                exec(compile(spec["receipt_program"],"<sealed-receipt>","exec"),{"__name__":"__main__"})
            output = json.loads(paths[2].read_text())
elif op in ("stop","start"):
    directory = Path("/app/tmp/guarded-host-transfer")
    lock = os.open(directory,os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(lock,fcntl.LOCK_EX)
        ticket = json.loads((directory/"active.json").read_text())
        expected = "stop_requested" if op == "stop" else "starting"
        if ticket["transaction"] != spec["tx"] or ticket["stage"] != expected or ticket["grant_state"] != "withheld":
            raise RuntimeError("source command withdrawn")
        # The host owns this file. Preserve its UID across container writes.
        # An uncertain request can only be resolved by its actual control state.
        with (directory/"dispatch").open("r+",encoding="ascii") as sent:
            if sent.read().splitlines()[-1:] == [spec["tx"] + " " + op]:
                raise RuntimeError("source command already dispatched")
            sent.write(spec["tx"] + " " + op + chr(10))
            sent.flush()
            os.fsync(sent.fileno())
        try:
            if op == "stop":
                request("/api/autotrade/stop", {"source":"guarded_host_transfer","reason":spec["tx"]})
            else:
                request("/api/autotrade/start", {"mode":"real","confirm_live":True})
        except urllib.error.HTTPError as error:
            if error.code in (400,403,409,422):
                with (directory/"dispatch").open("a",encoding="ascii") as sent:
                    sent.write(spec["tx"] + " rejected-" + op + chr(10))
                    sent.flush()
                    os.fsync(sent.fileno())
            raise
        output = {"ack":True}
    finally:
        os.close(lock)
print(json.dumps(output))
'''


class Source:
    def __init__(self, args):
        self.root = args.project_root.resolve(strict=True)
        self.tmp = self.root / "tmp"
        self.tx, self.commit = args.transaction, args.source_commit
        self.machine, self.receiver = args.source_machine_id, args.receiver_machine_id
        self.directory = self.tmp / "guarded-host-transfer"
        self.pause = self.tmp / "linux_autotrade.paused"
        self.marker = self.directory / "scheduler.owner"
        self.durable = self.tmp / "live_new_buys.paused"
        self.ticket = self.directory / "active.json"
        self.prefix = f"kstock-guarded-source:{self.tx}:"
        self.harness = self.run(["git", "show", self.commit + ":scripts/run_aws_deploy_harness.sh"])
        self.programs = {key: embedded_python(self.harness, name) for key, name in (
            ("account_program","capture_private_handoff_account_prepare"),
            ("control_program","capture_private_handoff_control_state"),
            ("receipt_program","capture_private_handoff_receipt"))}

    def run(self, args, stdin=None, timeout=120):
        process = subprocess.run(args, cwd=self.root, text=True, input=stdin, capture_output=True, timeout=timeout)
        require(process.returncode == 0, f"{args[0]} source operation failed (exit {process.returncode})")
        return process.stdout.strip()

    def docker(self, *args, **kw):
        return self.run(["docker","--host","unix:///var/run/docker.sock",*args], **kw)

    def proof(self, phase):
        return controller_proof(self.tx, self.receiver, phase)

    def identity(self, *, allow_exited=False):
        require(Path("/etc/machine-id").read_text().strip() == self.machine
                and self.run(["git","rev-parse","HEAD"]) == self.commit, "wrong source host or checkout")
        result = {}
        for service in ("trading-api","trading-scheduler"):
            ids = self.docker("ps","-aq","--no-trunc","--filter","label=com.docker.compose.project=kstock",
                "--filter","label=com.docker.compose.service=" + service,
                "--filter","label=com.docker.compose.oneoff=False",
                "--filter","label=com.docker.compose.container-number=1").split()
            require(len(ids) == 1, "missing or ambiguous source primary: " + service)
            cid = ids[0]
            layout = ('{{index .Config.Labels "com.docker.compose.project.working_dir"}}\n'
                      '{{index .Config.Labels "org.opencontainers.image.revision"}}\n'
                      '{{.State.Status}}\n{{.State.StartedAt}}\n{{.Image}}')
            directory, revision, status, started, image = self.docker("inspect","--format",layout,cid).splitlines()
            require(Path(directory) == self.root and revision == self.commit, "source container lineage differs")
            result[service] = dict(id=cid,image=image,started=started,status=status)
        api = result["trading-api"]
        running = self.docker("ps","-q","--no-trunc","--filter","label=com.docker.compose.project=kstock",
                              "--filter","label=com.docker.compose.service=trading-api").split()
        if allow_exited and api["status"] == "exited":
            require(not running, "another source API is active")
        else:
            require(running == [api["id"]] and api["status"] == "running"
                    and self.docker("exec",api["id"],"cat","/opt/kstock/source-commit") == self.commit,
                    "original single trading API unavailable")
        mounts = json.loads(self.docker("inspect","--format","{{json .Mounts}}",api["id"]))
        for sub in ("tmp","cache"):
            require(any(m["Destination"] == "/app/" + sub and m["Source"] == str(self.root/sub)
                        and m["RW"] for m in mounts), "wrong source API bind mount: " + sub)
        return result

    def expected_api(self, ticket):
        old = ticket["runtime"]["trading-api"]
        return dict(old, started=ticket.get("recovered_api_started",old["started"]))

    def api(self, ticket, op):
        current = self.identity()
        require(current["trading-api"] == self.expected_api(ticket)
                and current["trading-scheduler"]["id"] == ticket["runtime"]["trading-scheduler"]["id"],
                "original source process or scheduler was replaced")
        program = f"op={op!r}\nspec={dict(self.programs, tx=self.tx)!r}\n" + INSIDE
        return json.loads(self.docker("exec","-i",current["trading-api"]["id"],"python","-",
                                      stdin=program, timeout=360))

    def scheduler(self, ticket, running):
        current = self.identity()
        scheduler = current["trading-scheduler"]
        require(current["trading-api"] == self.expected_api(ticket)
                and scheduler["id"] == ticket["runtime"]["trading-scheduler"]["id"], "source runtime replaced")
        desired = "running" if running else "exited"
        if scheduler["status"] != desired:
            require(scheduler["status"] == ("exited" if running else "running"), "scheduler transition ambiguous")
            self.docker(*(["start"] if running else ["stop","--time","30"]),scheduler["id"])
        require(self.identity()["trading-scheduler"]["status"] == desired, "scheduler state unconfirmed")

    def fences(self):
        if not os.path.lexists(self.durable):
            with os.fdopen(os.open(self.durable, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600),"w") as f:
                f.flush()
                os.fsync(f.fileno())
            sync_dir(self.tmp)
        require(stat.S_ISREG(self.durable.lstat().st_mode), "invalid durable BUY brake")
        if not self.marker.exists():
            with self.marker.open("x", encoding="ascii") as f:
                f.write(self.prefix + "scheduler\n")
                f.flush()
                os.fsync(f.fileno())
        require(self.marker.read_text(encoding="ascii") == self.prefix + "scheduler\n", "scheduler ownership changed")
        if not os.path.lexists(self.pause):
            os.link(self.marker, self.pause)
            sync_dir(self.tmp)
        require(pause_is_owned(pause_path=self.pause, marker_path=self.marker, prefix=self.prefix),
                "source scheduler pause is operator-owned")

    def release_scheduler_pause(self):
        require(os.path.samefile(self.pause,self.marker), "scheduler pause replaced")
        require(release_owned_pause(pause_path=self.pause, marker_path=self.marker, prefix=self.prefix)
                == "released", "operator scheduler pause retained")
        sync_dir(self.tmp)

    def record(self, ticket, stage):
        ticket["stage"] = stage
        save(self.ticket, ticket)

    def withdraw(self, ticket):
        # Synchronize with the docker-exec worker even if its SSH client died.
        with dispatch_lock(self.directory):
            stage = ticket["stage"]
            if stage not in {"stop_requested","starting"}:
                return
            op = "stop" if stage == "stop_requested" else "start"
            sent = (self.directory/"dispatch").read_text().splitlines()
            if not sent or sent[-1] != f"{self.tx} {op}":
                self.record(ticket, "armed" if op == "stop" else "restart_ready")

    def resume_original_api(self, ticket):
        current = self.identity(allow_exited=True)
        api, scheduler = current["trading-api"], current["trading-scheduler"]
        expected = self.expected_api(ticket)
        if api == expected and ticket["stage"] != "api_restarting":
            return
        require(ticket["stage"] in {"held","api_restarting"} and ticket.get("quiesced_source")
                and api["id"] == expected["id"] and api["image"] == expected["image"]
                and scheduler["id"] == ticket["runtime"]["trading-scheduler"]["id"]
                and scheduler["status"] == "exited", "original stopped runtime or recovery boundary differs")
        require(stat.S_ISREG(self.durable.lstat().st_mode) and os.path.samefile(self.marker,self.pause)
                and pause_is_owned(pause_path=self.pause,marker_path=self.marker,prefix=self.prefix),
                "original deployment brakes missing or replaced")
        before = ticket["quiesced_source"]
        require(before["phase"] == "recovery-before" and before["engine_state"] == "STOPPED"
                and before["account_fingerprint"] == ticket["account"], "missing original quiesced observation")
        journal = (self.root/"cache/rest_live_orders.sqlite3").resolve(strict=True)
        with contextlib.closing(sqlite3.connect(journal.as_uri()+"?mode=ro",uri=True)) as db:
            stamp = db.execute("SELECT COUNT(*), COALESCE(MAX(updated_at), ''), "
                               "COUNT(CASE WHEN status='RESERVED' THEN 1 END) FROM rest_pilot_order_intents").fetchone()
        require(stamp == (before["journal_count"],before["journal_updated_at"],0), "stopped source journal differs")
        if api["status"] == "exited":
            require(api["started"] == expected["started"], "stopped source container was restarted independently")
            self.record(ticket,"api_restarting")
            self.docker("start",api["id"])
        else:
            require(ticket["stage"] == "api_restarting", "unowned source API restart")
        observed = self.identity()["trading-api"]
        require(observed["id"] == expected["id"] and observed["image"] == expected["image"]
                and datetime.fromisoformat(observed["started"].replace("Z","+00:00"))
                > datetime.fromisoformat(expected["started"].replace("Z","+00:00")), "original API restart unconfirmed")
        ticket["recovered_api_started"] = observed["started"]
        self.record(ticket,"held")
        deadline = time.monotonic() + 180
        while True:
            try:
                self.api(ticket,"control")
                return
            except RuntimeError:
                if time.monotonic() >= deadline:
                    raise
                time.sleep(2)


def policy(control):
    require(control.get("mode") == "real" and control.get("new_buys_paused") is True
            and control.get("sell_only") is True and all(isinstance(control.get(k),str) and control[k].strip()
            for k in POLICY[2:]), "original operator sell-only policy is unavailable")
    return {k:control[k] for k in POLICY}


def stopped(source, ticket):
    deadline = time.monotonic() + 180
    while True:
        control = source.api(ticket, "control")
        require(policy(control) == ticket["original"], "operator policy changed while stopping")
        if (control["is_engine_active"] is False and control["engine_state"] == "STOPPED"
                and control["our_stop"] and control["cycle_stalled"] is False):
            if not ticket["in_flight"] or (control["last_cycle_status"] in ("OK","STOPPED")
                    and datetime.fromisoformat(control["last_cycle_at"]) > datetime.fromisoformat(ticket["last_cycle"])):
                return
        require(time.monotonic() < deadline, "source stop/cycle drain unconfirmed")
        time.sleep(2)


def guarded_cycle(source, ticket, after):
    deadline = time.monotonic() + 420
    while True:
        state = source.api(ticket, "control")
        require(policy(state) == ticket["original"], "original operator policy changed")
        if state["is_engine_active"] and state["last_cycle_status"] == "OK" and state["last_cycle_at"]:
            if datetime.fromisoformat(state["last_cycle_at"]) > datetime.fromisoformat(after["observed_at"]):
                gateway = source.api(ticket,"gateway")
                require(gateway["can_sell"], "original sell route unavailable")
                verify_protection(dict(control=state, gateway=gateway, revision=source.commit,
                    started=source.expected_api(ticket)["started"]),ticket["original"],after,source.commit)
                return state["last_cycle_at"]
        require(time.monotonic() < deadline, "source did not complete a fresh guarded cycle")
        time.sleep(2)


def recover(source, ticket):
    # Only this single serialized controller may offer authority. The receiver
    # holds its independent networkless fence across disconnect/reboot until
    # a committed grant. Neither a missing record nor a pending grant is safe.
    require(ticket.get("grant_state") == "withheld", "receiver grant uncertain or no longer withheld")
    proof = ticket.get("receiver_fence", {})
    require(isinstance(proof,dict) and re.fullmatch(r"[0-9a-f]{64}",str(proof.get("nonce",""))),
            "missing original receiver fence challenge")
    verify_reply(dict(transaction=source.tx, receiver_machine_id=source.receiver, phase="arm",
                      nonce=proof["nonce"]), proof)
    if ticket["stage"] in {"recovered","recovered_api_only"}:
        return ticket["stage"] + "_previously_verified"
    source.withdraw(ticket)
    source.resume_original_api(ticket)
    state = source.api(ticket,"control")
    require(policy(state) == ticket["original"], "source operator pause identity changed")
    if ticket["stage"] == "stop_requested" and state["is_engine_active"]:
        stopped(source, ticket)  # a posted STOP can finish after a lost reply
        state = source.api(ticket,"control")
    source.fences()
    source.scheduler(ticket, False)
    if state["is_engine_active"] is False:
        require(ticket["stage"] in {"stop_requested","prepared","held","restart_ready","starting"},
                "source stopped outside its guarded transition")
        stopped(source, ticket)
        before = source.api(ticket,"recovery-before")
        after = source.api(ticket,"recovery-after")
        compare_receipts(before, after, baseline_state="STOPPED", harness=source.harness)
        if ticket.get("quiesced_source"):
            compare_handoff_identity(ticket["quiesced_source"],before,source.harness)
        require(after["account_fingerprint"] == ticket["account"] and after["holdings_count"] > 0
                and after["working_orders"] == []
                and after["local_pending"] == [], "unreconciled source account")
        ticket["recovery_before"], ticket["recovery_after"] = before, after
        source.record(ticket,"restart_ready")
    else:
        require(ticket["stage"] in {"armed","starting","monitoring"}, "engine active after an ambiguous stop")
        # If prepare aborted before its stop, keep the running engine. A current
        # account read is an observation only, never a fabricated STOPPED receipt.
        if "recovery_after" not in ticket:
            current = source.api(ticket,"admit")
            require(current["account_fingerprint"] == ticket["account"], "source account changed")
            ticket["active_observation"] = dict(current, observed_at=datetime.now(timezone.utc).isoformat())

    gateway = source.api(ticket,"gateway")  # a failed first account read may have invalidated readiness
    require(gateway["ready"] and gateway["account_fingerprint"] == ticket["account"], "source BUY brake/account differs")
    require(policy(source.api(ticket,"control")) == ticket["original"], "operator pause changed before restart")
    if state["is_engine_active"] is False:
        require(gateway["can_start"] and gateway["can_sell"], "source guarded restart route unavailable")
        source.release_scheduler_pause()  # API start requires this path absent
        source.record(ticket,"starting")
        source.api(ticket,"start")
    source.record(ticket,"monitoring")
    after = ticket.get("recovery_after") or ticket["active_observation"]
    source.fences()  # the scheduler may release its own API guard once public data becomes ready
    if not ticket.get("recovered_api_started"):
        source.scheduler(ticket, True)
    ticket["verified_cycle_at"] = guarded_cycle(source, ticket, after)
    if ticket.get("recovered_api_started"):
        source.record(ticket,"recovered_api_only")
        return "source_protection_restored_scheduler_held"
    source.release_scheduler_pause()  # return scheduling to its original dynamic policy only after verification
    source.record(ticket,"recovered")
    return "source_recovered_guarded"


def prepare(source):
    runtime = source.identity()
    require(runtime["trading-scheduler"]["status"] == "running" and not os.path.lexists(source.pause)
            and not os.path.lexists(source.marker), "scheduler or existing pause has no safe rollback")
    ticket = dict(transaction=source.tx, source=source.machine, receiver=source.receiver,
                  commit=source.commit, runtime=runtime, invocation=os.environ.get("INVOCATION_ID"),
                  durable_buy_brake_original=os.path.lexists(source.durable))
    ticket["receiver_fence"] = source.proof("arm")
    ticket["grant_state"] = "withheld"
    state = source.api(ticket,"control")
    ticket["original"] = policy(state)
    require(state["is_engine_active"] is True and state["cycle_stalled"] is False and state["last_cycle_at"]
            and state["live_positions_count"] > 0 and state["working_live_orders_count"] == state["pending_orders_count"] == 0,
            "no verified active protected source to restore")
    ticket["account"] = source.api(ticket,"admit")["account_fingerprint"]
    gateway = source.api(ticket,"gateway")
    require(gateway["can_start"] and gateway["can_sell"] and gateway["account_fingerprint"] == ticket["account"],
            "same-source guarded restart is unavailable")
    with (source.directory/"dispatch").open("w",encoding="ascii") as dispatched:
        dispatched.flush()
        os.fsync(dispatched.fileno())
    source.api(ticket,"route")     # actual in-container dispatch/return path
    source.record(ticket,"armed")  # fsynced before the first runtime change
    try:
        source.fences()
        source.scheduler(ticket,False)
        source.proof("before_stop")
        control = source.api(ticket,"control")
        gateway = source.api(ticket,"gateway")
        require(policy(control) == ticket["original"] and control["is_engine_active"] is True
                and control["working_live_orders_count"] == control["pending_orders_count"] == 0
                and control["live_positions_count"] > 0 and gateway["ready"] and gateway["can_start"]
                and gateway["can_sell"] and gateway["account_fingerprint"] == ticket["account"],
                "source lost guarded control")
        ticket["in_flight"] = control["engine_state"] in IN_FLIGHT
        ticket["last_cycle"] = control["last_cycle_at"]
        source.record(ticket,"stop_requested")
        source.api(ticket,"stop")
        stopped(source,ticket)
        receipt = source.api(ticket,"recovery-before")
        require(receipt["account_fingerprint"] == ticket["account"] and not receipt["working_orders"]
                and not receipt["local_pending"], "quiesced source differs")
        ticket["quiesced_source"] = receipt
        source.record(ticket,"prepared")
        decision = source.proof("source_prepared").get("decision")
        if decision == "hold_withheld":
            # The peer can run recover from disk until the sole grant owner
            # closes withheld under the same locks. Never offer credentials here.
            source.record(ticket,"held")
            return "source_prepared_grant_withheld"
        require(decision == "abort", "no explicit controller handoff decision")
    except Exception:
        recover(source,ticket)
        return "prepare_aborted_source_recovered"
    return recover(source,ticket)


def read_writer_pre(writer_pre):
    require(writer_pre.name == "private-handoff-pre.json" and writer_pre == writer_pre.resolve(strict=True),
            "expected the canonical absolute writer pre-receipt")
    with os.fdopen(os.open(writer_pre, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
        info = os.fstat(stream.fileno())
        require(stat.S_ISREG(info.st_mode) and info.st_uid in {0, os.geteuid()} and not info.st_mode & 0o077,
                "expected a private source pre-receipt")
        return json.load(stream)


def close_pregrant(source, ticket, writer_pre):
    """Retire the same-process rollback after the paired executor has taken it offline."""
    require(ticket["stage"] == "held" and ticket.get("grant_state") == "withheld",
            "expected a prepared source with grant withheld")
    before = read_writer_pre(writer_pre)
    require(before["phase"] == "pre" and before["engine_state"] == "STOPPED", "real source pre-receipt required")
    compare_handoff_identity(ticket["quiesced_source"], before, source.harness)
    for previous in ticket["runtime"].values():
        require(source.docker("inspect","--format","{{.State.Status}}",previous["id"]) == "exited",
                "original source owner has not exited")
    ticket["grant_state"] = "handoff_pending"
    source.record(ticket, "closed_pregrant")
    return "early_recovery_closed_no_grant"


def service(args):
    """Keep the mutation owner and its last-chance recovery outside the SSH login scope."""
    unit = "kstock-source-" + args.action + "-" + args.transaction
    entry = [sys.executable, str(Path(__file__).resolve())]
    params = ["--project-root",str(args.project_root),"--transaction",args.transaction,
              "--source-machine-id",args.source_machine_id,"--receiver-machine-id",args.receiver_machine_id,
              "--source-commit",args.source_commit]
    def systemd_word(word):
        return '"' + word.replace("\\","\\\\").replace('"','\\"').replace("%","%%").replace("$","$$") + '"'
    cleanup = " ".join(map(systemd_word, entry + ["finalize", "--unit",unit] + params))
    cmd = ([] if os.geteuid() == 0 else ["sudo","-n"]) + [
        "systemd-run","--quiet","--pipe","--wait","--collect","--service-type=exec",
        "--unit",unit,"--uid",str(os.geteuid()),"--gid",str(os.getegid()),
        "--property=TimeoutStopSec=30min","--property=ExecStopPost=" + cleanup,
        *entry, args.action + "-worker", "--unit",unit, *params]
    # Supplementary groups are initialized by systemd for User=.
    return subprocess.run(cmd).returncode


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare","recover","close-pregrant","prepare-worker","recover-worker","finalize"))
    parser.add_argument("--writer-pre", type=Path, help="canonical exclusive-writer pre receipt for close-pregrant")
    parser.add_argument("--unit", help=argparse.SUPPRESS)
    parser.add_argument("--project-root", type=Path, required=True)
    for field in ("transaction","source-machine-id","receiver-machine-id","source-commit"):
        parser.add_argument("--" + field, required=True)
    args = parser.parse_args()
    require(bool(args.writer_pre) == (args.action == "close-pregrant"), "--writer-pre is required only for close-pregrant")
    import fcntl
    require(all(re.fullmatch(r"[0-9a-f]{32}", v) for v in
                (args.transaction,args.source_machine_id,args.receiver_machine_id))
            and args.receiver_machine_id != args.source_machine_id and re.fullmatch(r"[0-9a-f]{40}",args.source_commit),
            "invalid controller transaction/host/source identity")
    os.umask(0o077)
    if args.action in {"prepare","recover"}:
        return service(args)
    units = {"kstock-source-" + mode + "-" + args.transaction for mode in ("prepare","recover")}
    require(args.action == "close-pregrant" or (args.unit in units and any(line.rstrip().endswith("/" + args.unit + ".service")
            for line in Path("/proc/self/cgroup").read_text().splitlines())
            and re.fullmatch(r"[0-9a-f]{32}",os.environ.get("INVOCATION_ID",""))),
            "source worker needs its supervised service")
    source = Source(args)
    require(source.root.stat().st_uid == os.geteuid() and source.tmp.resolve(strict=True) == source.tmp
            and Path("/etc/machine-id").read_text().strip() == source.machine, "wrong source lock owner or host")
    with contextlib.ExitStack() as locks:
        for name in ("aws_deploy_harness.lock","aws_runtime_recreation.lock"):
            path = source.tmp/name
            fd = os.open(path,os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            locks.callback(os.close,fd)
            fcntl.flock(fd,fcntl.LOCK_EX | fcntl.LOCK_NB)
            info = os.fstat(fd)
            require(stat.S_ISREG(info.st_mode) and info.st_uid in {0,os.geteuid()} and info.st_nlink == 1
                    and os.path.samestat(info,path.lstat()), "wrong source lock identity")
        if args.action == "finalize" and not source.directory.exists():
            return 0
        source.directory.mkdir(mode=0o700,exist_ok=True)
        info = source.directory.lstat()
        require(stat.S_ISDIR(info.st_mode) and info.st_uid == os.geteuid() and not info.st_mode & 0o077,
                "unsafe source recovery directory")
        sync_dir(source.tmp)
        old = json.loads(source.ticket.read_text()) if source.ticket.exists() else None
        if args.action == "finalize" and (not old or old.get("transaction") != source.tx
                or old.get("invocation") != os.environ["INVOCATION_ID"] or old.get("stage") in {"recovered","recovered_api_only"}
                or old.get("grant_state") != "withheld"
                or (old.get("stage") == "held" and os.environ.get("SERVICE_RESULT") == "success")):
            return 0
        for name in ("prebuild_image_tag_restore.required","private_runtime_rollback.required","staged_activation.in-progress.json"):
            require(not os.path.lexists(source.tmp/name), "another runtime transition requires recovery")
        if old:
            require(old.get("grant_state") == "withheld", "receiver grant uncertain or no longer withheld")
        if old and (old["stage"] != "recovered" or old["transaction"] == source.tx):
            require((old["transaction"],old["source"],old["receiver"],old["commit"])
                    == (source.tx,source.machine,source.receiver,source.commit), "other source transaction owns recovery")
            require(args.action in {"recover-worker","finalize","close-pregrant"}, "transaction already armed; use recover")
            if args.action == "recover-worker":
                old["invocation"] = os.environ["INVOCATION_ID"]
                save(source.ticket,old)
            result = (close_pregrant(source,old,args.writer_pre)
                      if args.action == "close-pregrant" else recover(source,old))
        else:
            require(args.action == "prepare-worker", "missing original source transaction")
            result = prepare(source)
        if args.action != "finalize":
            print(json.dumps(dict(event="source_result",transaction=source.tx,result=result,authority_offered=False,
                                  durable_buy_brake=os.path.lexists(source.durable))),flush=True)
        return 1 if result == "prepare_aborted_source_recovered" else 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, KeyError, RuntimeError, subprocess.TimeoutExpired) as exc:
        raise SystemExit("source operation incomplete: " + type(exc).__name__
                         + (" " + str(exc) if isinstance(exc,RuntimeError) else ""))
