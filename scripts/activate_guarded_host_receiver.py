"""One-shot destination worker for a controller-authenticated, committed host transfer.

Invoke on the enrolled Linux receiver through the controller's pinned management
channel, from a separately staged trusted tool directory outside the candidate.
--grant-sha256 must come directly from the current source commit/grant
operation. A digest calculated from a restored file is not authorization. The
controller owns source fencing, network release, and reversal. This worker has
no source connection, publisher start, scheduler start, or BUY-release action.

The root-private evidence directory contains grant.json, VERIFIED.json,
original-control.json, writer.json and ledgers.json. The committed grant binds
the prepared source ticket (transaction/source/receiver/commit, runtime,
original, account, quiesced_source), grant_state=committed, verified_sha256,
original_control_sha256, writer_sha256 and durable_buy_brake_original (boolean).
VERIFIED binds the same four identities and state=VERIFIED, checkout,
config_root, research_root, compose_files (ordered absolute paths), images
(service -> Docker image ID), compose_sha256 (canonical sorted compact UTF-8
JSON from native compose config), files (absolute path -> SHA-256 of restored
config, Compose chain, autotrade_state/orders/positions JSON and both pause files/owner marker), and
ledgers_sha256 (the existing sync_host_handoff_state.check_pair capture).
These are controller inputs; the receiver cannot mint either upstream receipt.

Run once on a fresh candidate. A partial attempt preserves its private evidence
and exact containers for diagnosis. Their restart policy is set to no before
first start. Protection uses the sealed harness's live account and engine
routines. Only a completed receiver.json authorizes higher-level *inspection*
for adoption. Use verify --receipt-sha256 with that receipt's returned digest
immediately before adopting a later owner. The extra BUY brake remains engaged;
the scheduler's original dated public-data guard remains its own responsibility.
"""
import argparse
from contextlib import ExitStack
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
import time

if __package__:
    from . import sync_host_handoff_state as sync
    from .deploy_pause_provenance import pause_is_owned, release_owned_pause
    from .recover_aws_failed_handoff import compare_handoff_identity, embedded_python, require
    from .verify_host_handoff import UNITS, verify_protection
else:
    import sync_host_handoff_state as sync
    from deploy_pause_provenance import pause_is_owned, release_owned_pause
    from recover_aws_failed_handoff import compare_handoff_identity, embedded_python, require
    from verify_host_handoff import UNITS, verify_protection


APIS = ("public-api", "trading-api")
BINDING = ("transaction", "source", "receiver", "commit")
DYNAMIC = {"new_buys_paused": True, "sell_only": True,
           "new_buys_paused_updated_by": "linux_autotrade_scheduler",
           "new_buys_paused_reason": "public_trading_data_not_ready"}
STAMP = "new_buys_paused_updated_at"
DOCKER = ("/usr/bin/docker", "--host", "unix:///var/run/docker.sock")
ENV = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "HOME": "/root", "LC_ALL": "C",
       "GIT_NO_REPLACE_OBJECTS": "1"}


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                                     ensure_ascii=False).encode()).hexdigest()


def dated_policy(state):
    require(all(type(state.get(k)) is type(v) and state[k] == v for k, v in DYNAMIC.items()),
            "source scheduler BUY pause identity differs")
    updated = datetime.fromisoformat(state[STAMP])
    require(updated.utcoffset() is not None, "missing dated scheduler pause provenance")
    return {k: state[k] for k in (*DYNAMIC, STAMP)}


def admit(grant, verified, tx, machine, source, commit):
    expected = (tx, source, machine, commit)
    require(source != machine and all(re.fullmatch("[0-9a-f]{32}", x) for x in expected[:3])
            and re.fullmatch("[0-9a-f]{40}", commit), "invalid transaction, host or code identity")
    require(grant.get("grant_state") == "committed" and verified.get("state") == "VERIFIED"
            and all(tuple(r.get(k) for k in BINDING) == expected for r in (grant, verified))
            and type(grant.get("durable_buy_brake_original")) is bool,
            "source committed grant or verified restore binding differs")


def sync_directory(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def run(args, *, cwd, script=None, timeout=180, allowed=(0,)):
    proc = subprocess.run(args, cwd=cwd, input=script, capture_output=True, text=True,
                          env=ENV, timeout=timeout)
    require(proc.returncode in allowed, f"{Path(args[0]).name} operation failed ({proc.returncode})")
    return proc.stdout.strip()


def persist(path, value):
    fd, name = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as out:
            json.dump(value, out, sort_keys=True)
            out.flush()
            os.fsync(out.fileno())
        os.replace(name, path)
        sync_directory(path.parent)
    finally:
        Path(name).unlink(missing_ok=True)


# Keep raw broker replies inside the pinned API's tmpfs. account/prepare owns
# OrderStore reconciliation; the two recovery receipt modes are read-only.
FINANCIAL = """
import contextlib, io, json, sys, tempfile
from pathlib import Path
def captured(code):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        exec(compile(code, '<source-harness>', 'exec'), {'__name__':'__main__'})
    return json.loads(buf.getvalue())
with tempfile.TemporaryDirectory(dir='/dev/shm') as temp:
    directory = Path(temp)
    report = directory/'prepare'
    control = directory/'control'
    receipt = directory/'result'
    report.write_text(json.dumps(captured(account_program)))
    state = captured(control_program)
    control.write_text(json.dumps(state))
    sys.argv = ['receipt',phase,str(report),str(control),'/app/cache/orders.json',
                '/app/cache/rest_live_orders.sqlite3','/app/kiwoom.rest.execution.env',str(receipt)]
    with contextlib.redirect_stdout(io.StringIO()):
        exec(compile(receipt_program, '<source-receipt>', 'exec'), {'__name__':'__main__'})
    print(json.dumps(dict(receipt=json.loads(receipt.read_text()),
                          policy={k:state.get(k) for k in policy_keys})))
"""

GATEWAY = """
import hashlib,json,urllib.request
with urllib.request.urlopen('http://127.0.0.1:8200/api/gateway/status',timeout=60) as r:
    envelope=json.load(r)
    g=envelope['data']
    account=str(g.get('resolved_account_no') or '').strip()
    caps=g.get('capabilities') or {}
    print(json.dumps(dict(braked=envelope.get('ok') is True and g.get('durable_buy_brake_engaged') is True,
        ready=envelope.get('ok') is True and all(g.get(k) is True for k in
        ('durable_buy_brake_engaged','connected','financial_snapshot_ready')),
        can_start=bool(caps.get('buy_submit') or caps.get('order_submit')),
        can_sell=bool(caps.get('sell_submit') or caps.get('order_submit')),
        account_fingerprint=hashlib.sha256(account.encode()).hexdigest() if account.isdigit() else None)))
"""


class Receiver:
    def __init__(self, args):
        self.args = args
        self.evidence = sync.real(args.evidence)
        require(self.evidence.is_dir() and self.evidence.stat().st_uid == 0
                and not self.evidence.stat().st_mode & 0o077, "expected root-private grant directory")
        def read(name, seal):
            return sync.private_json(self.evidence / name, seal, {0})
        g = self.grant = read("grant.json", args.grant_sha256)
        v = self.verified = read("VERIFIED.json", g["verified_sha256"])
        admit(g, v, args.transaction, Path("/etc/machine-id").read_text().strip(),
              args.source_machine_id, args.commit)
        self.root = sync.real(args.checkout)
        require(str(self.root) == v["checkout"] and not self.evidence.is_relative_to(self.root),
                "verified checkout or private evidence location differs")
        self.cfg = sync.real(Path(v["config_root"]))
        self.research = sync.real(Path(v["research_root"]))
        original = read("original-control.json", g["original_control_sha256"])
        self.original = dated_policy(original)
        self.writer = read("writer.json", g["writer_sha256"])
        require(original.get("mode") == "real" and original.get("is_engine_active") is True
                and all(g["original"].get(k) == v for k, v in DYNAMIC.items())
                and g["original"].get(STAMP, self.original[STAMP]) == self.original[STAMP]
                and g["quiesced_source"] == self.writer and g["account"] == self.writer["account_fingerprint"]
                and datetime.fromisoformat(g["runtime"]["trading-api"]["started"].replace("Z", "+00:00"))
                <= datetime.fromisoformat(self.writer["observed_at"]) <= datetime.now(timezone.utc),
                "writer receipt or original control differs from the source transaction")
        self.ledgers = read("ledgers.json", v["ledgers_sha256"])
        self.tmp = sync.real(self.root / "tmp")
        self.brake = self.tmp / "live_new_buys.paused"
        self.pause = self.tmp / "linux_autotrade.paused"
        self.marker = self.tmp / "guarded-host-transfer/scheduler.owner"
        self.prefix = "kstock-guarded-source:" + args.transaction + ":"
        self.out = self.evidence / ("receiver-" + args.transaction)
        self.opening = self.out / "opening-pause"
        self.ids = {}
        self.compose = [*DOCKER, "compose", "--project-directory", str(self.root), "--project-name", "kstock"]

    def docker(self, *args, **kw):
        return run([*DOCKER, *args], cwd=self.root, **kw)

    def fences(self):
        require(sync.real(self.brake).is_file() and pause_is_owned(
            pause_path=self.pause, marker_path=self.marker, prefix=self.prefix),
            "durable BUY brake or transaction-owned scheduler pause missing")

    def owners(self):
        for unit in UNITS:
            raw = run(["systemctl", "show", "--all", "--property=Id,LoadState,UnitFileState,ActiveState,Job,NeedDaemonReload",
                       unit], cwd=self.root, allowed=(0, 4))
            s = dict(line.split("=", 1) for line in raw.splitlines())
            require(s["Id"] == unit and s["ActiveState"] == "inactive" and s["Job"] in {"", "0"}
                    and s["NeedDaemonReload"] == "no" and (s["LoadState"] == "not-found"
                    or s["LoadState"] == s["UnitFileState"] == "masked"), f"receiver restart owner: {unit}")
        found = {}
        for cid in self.docker("ps", "-aq", "--no-trunc").split():
            layout = "{{json .Name}}\n{{json .Config.Labels}}\n{{json .Mounts}}"
            name, labels, mounts = map(json.loads, self.docker("inspect", "--format", layout, cid).splitlines())
            labels = labels or {}
            if name.startswith("/kstock-") or labels.get("com.docker.compose.project") == "kstock" or "kstock.public-browser" in labels:
                service = labels.get("com.docker.compose.service")
                require(service in APIS and service not in found and name == f"/kstock-{service}-1"
                        and labels.get("com.docker.compose.project") == "kstock"
                        and labels.get("com.docker.compose.project.working_dir") == str(self.root)
                        and labels.get("com.docker.compose.oneoff", "").lower() == "false"
                        and labels.get("com.docker.compose.container-number") == "1",
                        "existing private or public owner collides with receiver")
                found[service] = cid
            else:
                for mount in mounts:
                    if mount["Type"] == "bind":
                        path = Path(mount["Source"])
                        require(all(not (p.is_relative_to(path) or path.is_relative_to(p))
                                    for p in (self.root, self.cfg, self.research)), "shared receiver mount in foreign container")
        return found

    def load_sealed_model(self):
        git = ["git", "-c", "safe.directory=" + str(self.root), "-C", str(self.root)]
        require(run([*git, "rev-parse", "HEAD"], cwd=self.root) == self.args.commit, "candidate HEAD differs")
        self.harness = run([*git, "show", self.args.commit + ":scripts/run_aws_deploy_harness.sh"], cwd=self.root) + "\n"
        v = self.verified
        chain = [sync.real(Path(p)) for p in v["compose_files"]]
        require(chain and chain[0] == self.root / "compose.yaml" and len(chain) == len(set(chain)),
                "missing verified Compose selection")
        needed = {*(self.root / n for n in sync.CHECKOUT_ENV), *(self.cfg / n for n in sync.CONFIG_FILES),
                  *chain, self.brake, self.pause, self.marker}
        for path in sorted(needed):
            require(path.is_file(), "missing restored input: " + path.name)
            require(sync.real(path).is_file() and sync.content_hash(path) == v["files"][str(path)],
                    "restored input seal differs: " + path.name)
        for selector in (self.root / ".env", self.cfg / "runtime.env"):
            values = [l.partition("=")[2].strip().strip("\"'") for l in selector.read_text().splitlines()
                      if l.startswith("COMPOSE_FILE=")]
            require(len(values) == 1 and [sync.real(self.root / p) for p in values[0].split(":")] == chain,
                    "restored Compose selector differs from the sealed chain")
        model = json.loads(run([*self.compose, "config", "--format", "json"], cwd=self.root))
        require(model["name"] == "kstock" and set(model["services"]) == set(sync.SERVICES)
                and digest(model) == v["compose_sha256"], "resolved native Compose configuration differs")
        self.contract = sync.mount_contract(self.root, self.cfg, self.research)
        self.model = model["services"]
        for name, svc in self.model.items():
            mounts = svc["volumes"]
            expect = self.contract[name]
            require(len(mounts) == len(expect) and all(m["type"] == "bind"
                    and expect.get(m["target"]) == (sync.real(Path(m["source"])), not m.get("read_only", False))
                    for m in mounts) and set(m["target"] for m in mounts) == set(expect),
                    "resolved bind mount differs: " + name)
            image = v["images"][name]
            require(re.fullmatch(r"sha256:[0-9a-f]{64}", image) and self.docker("image", "inspect",
                    "--format", '{{.Id}} {{index .Config.Labels "org.opencontainers.image.revision"}}',
                    svc["image"]) == image + " " + self.args.commit, "pinned image differs: " + name)
        env = self.model["trading-api"]["environment"]
        require(env["KIWOM_AUTOSTART_PAUSE_PATH"] == "/app/tmp/" + self.pause.name and
                env["KIWOOM_REST_TRADING_BUY_BRAKE_FILE"] == "/app/tmp/" + self.brake.name, "wrong API fence paths")

    def preflight(self):
        self.fences()
        require(not self.owners(), "fresh receiver already has API containers")
        for name in ("prebuild_image_tag_restore.required", "private_runtime_rollback.required",
                     "staged_activation.in-progress.json"):
            require(not os.path.lexists(self.tmp / name), "another runtime transition requires recovery")
        self.load_sealed_model()
        w = self.writer
        require(w["phase"] in {"pre", "recovery-before"} and w["engine_state"] == "STOPPED"
                and w["holdings"] and w["working_orders"] == w["local_pending"] == [], "not a quiesced held-position source")
        compare_handoff_identity(w, w, self.harness)
        cache = self.root / "cache"
        for name in ("orders.json", "positions.json", "autotrade_state.json"):
            path = sync.real(cache / name)
            require(sync.content_hash(path) == self.verified["files"][str(path)], "restored state differs: " + name)
        require(dated_policy(json.loads((cache / "autotrade_state.json").read_text(encoding="utf-8-sig"))) == self.original,
                "restored pause differs from dated source control")
        sync.check_pair(self.root / "cache", self.ledgers)

    def inspect_api(self, name, status):
        cid = self.ids[name]
        raw = json.loads(self.docker("inspect", cid))[0]
        s = raw["State"]
        env = dict(e.split("=", 1) for e in raw["Config"]["Env"])
        mounts = {m["Destination"]: (Path(m["Source"]), m["RW"]) for m in raw["Mounts"] if m["Type"] == "bind"}
        labels = raw["Config"]["Labels"]
        require(labels["com.docker.compose.project.config_files"].split(",") == self.verified["compose_files"]
                and raw["Id"] == cid and raw["Image"] == self.verified["images"][name] and s["Status"] == status
                and len(mounts) == len(raw["Mounts"]) and mounts == self.contract[name]
                and all(env.get(k) == v for k, v in self.model[name]["environment"].items()),
                "created API identity, environment or mounts differ: " + name)
        if status == "running":
            require(raw["HostConfig"]["RestartPolicy"]["Name"] == "no" and not s["Restarting"]
                    and self.docker("exec", cid, "cat", "/opt/kstock/source-commit") == self.args.commit,
                    "receiver process restart or embedded revision differs")
        return s

    def boot(self):
        # Validate before the first process executes, even if a tag changed
        # between config resolution and creation. No implicit dependencies.
        run([*self.compose, "up", "--no-start", "--no-deps", "--no-recreate", "--no-build",
             "--pull", "never", *APIS], cwd=self.root)
        self.ids = self.owners()
        require(set(self.ids) == set(APIS), "expected exactly the two created APIs")
        for name in APIS:
            self.inspect_api(name, "created")
            self.docker("update", "--restart=no", self.ids[name])
        for name in APIS:
            self.fences()
            require(self.owners() == self.ids, "another receiver owner appeared before API start")
            cid = self.ids[name]
            require(self.docker("inspect", "--format", "{{.HostConfig.RestartPolicy.Name}}", cid) == "no",
                    "API can restart unattended")
            self.docker("start", cid)
            deadline = time.monotonic() + 240
            while self.inspect_api(name, "running").get("Health", {}).get("Status") != "healthy":
                require(time.monotonic() < deadline, "API did not become healthy: " + name)
                time.sleep(2)
        self.started = self.inspect_api("trading-api", "running")["StartedAt"]

    def program(self, name):
        return embedded_python(self.harness, name)

    def inside(self, program, timeout=360):
        return json.loads(self.docker("exec", "-i", self.ids["trading-api"], "python", "-",
                                      script=program, timeout=timeout))

    def current(self, *, active, prepared=True):
        require(self.owners() == self.ids and self.inspect_api("public-api", "running").get("Health", {}).get("Status") == "healthy"
                and self.inspect_api("trading-api", "running")["StartedAt"] == self.started,
                "receiver ownership or API lifetime changed")
        self.fences()
        state = self.inside(self.program("capture_private_handoff_control_state"))
        gateway = self.inside(GATEWAY)
        require(dated_policy(state) == self.original and state["is_engine_active"] is active and state["mode"] == "real"
                and (active or state["engine_state"] == "STOPPED") and gateway["braked"]
                and (not prepared or (gateway["ready"] and gateway["can_sell"] and gateway["can_start"]
                     and gateway["account_fingerprint"] == self.writer["account_fingerprint"])),
                "dated dynamic pause, broker, sell capability or engine state differs")
        return dict(control=state, gateway=gateway, revision=self.args.commit, started=self.started)

    def reconcile(self, phase):
        self.current(active=False, prepared=phase != "recovery-before")
        inputs = dict(account_program=self.program("capture_private_handoff_account_prepare"),
                      control_program=self.program("capture_private_handoff_control_state"),
                      receipt_program=self.program("capture_private_handoff_receipt"),
                      phase=phase, policy_keys=list(self.original))
        result = self.inside("\n".join(f"{k}={v!r}" for k, v in inputs.items()) + "\n" + FINANCIAL)
        receipt = result["receipt"]
        require(receipt["phase"] == phase and receipt["engine_state"] == "STOPPED"
                and result["policy"] == self.original and datetime.fromisoformat(receipt["observed_at"])
                >= datetime.fromisoformat(self.started.replace("Z", "+00:00")), "not a fresh inactive receiver receipt")
        compare_handoff_identity(self.writer, receipt, self.harness)
        persist(self.out / (phase + ".json"), receipt)
        return receipt

    def protect(self):
        self.current(active=False)
        shadow = self.marker.with_name("receiver-release-" + self.args.transaction)
        os.link(self.marker, shadow)
        persist(self.opening, {"transaction": self.args.transaction, "grant_sha256": self.args.grant_sha256})
        try:
            require(release_owned_pause(pause_path=self.pause, marker_path=shadow, prefix=self.prefix) == "released",
                    "receiver cannot release an unowned scheduler pause")
            cycle = self.inside(self.program("ensure_guarded_position_monitoring"), timeout=800)
            require(cycle["ok"] is True and cycle["action"] == "started_guarded", "guarded start result differs")
        finally:
            self.rearm()
        return self.current(active=True)

    def rearm(self):
        if self.opening.exists():
            require(json.loads(self.opening.read_text()) == {"transaction": self.args.transaction,
                    "grant_sha256": self.args.grant_sha256}, "interrupted pause token differs")
            restore_pause(self.marker, self.pause, self.prefix)
            self.opening.unlink()

    def record_incomplete(self):
        persist(self.out / "incomplete.json", dict(stage="incomplete", transaction=self.args.transaction,
                grant_sha256=self.args.grant_sha256, source_buy_brake_before=self.grant["durable_buy_brake_original"],
                receiver_buy_brake_present=self.brake.is_file(), scheduler_pause_present=self.pause.is_file()))

    def activate(self):
        self.preflight()
        self.out.mkdir(mode=0o700)  # exclusive, retain ambiguous/partial results
        sync_directory(self.out.parent)
        try:
            self.boot()
            first = self.reconcile("recovery-before")
            second = self.reconcile("recovery-after")
            compare_handoff_identity(first, second, self.harness)
            require(datetime.fromisoformat(first["observed_at"]) < datetime.fromisoformat(second["observed_at"]),
                    "repeated account read did not advance")
            report = self.protect()
            verify_protection(report, self.original, second, self.args.commit)
            self.fences()
            terminal = dict(stage="guarded_sell_only_cycle_verified", transaction=self.args.transaction,
                            grant_sha256=self.args.grant_sha256, commit=self.args.commit, receiver=self.grant["receiver"],
                            containers=self.ids, api_started=self.started, observed_at=datetime.now(timezone.utc).isoformat(),
                            last_cycle_at=report["control"]["last_cycle_at"], original_pause=self.original,
                            writer_sha256=self.grant["writer_sha256"],
                            restored_receipt="recovery-after.json",
                            restored_sha256=sync.content_hash(self.out / "recovery-after.json"),
                            source_buy_brake_before=self.grant["durable_buy_brake_original"],
                            receiver_buy_brake_present=True, scheduler_pause_owned=True,
                            scheduler_started=False, publisher_started=False)
            persist(self.out / "receiver.json", terminal)
        except BaseException:
            self.record_incomplete()
            raise
        print(json.dumps({"stage": terminal["stage"], "receipt": str(self.out / "receiver.json"),
                          "sha256": sync.content_hash(self.out / "receiver.json")}))

    def verify(self, seal):
        terminal = sync.private_json(self.out / "receiver.json", seal, {0})
        require(terminal["stage"] == "guarded_sell_only_cycle_verified" and
                terminal["transaction"] == self.args.transaction and terminal["grant_sha256"] == self.args.grant_sha256
                and set(terminal["containers"]) == set(APIS), "different guarded terminal receipt")
        self.ids, self.started = terminal["containers"], terminal["api_started"]
        self.load_sealed_model()
        receipt = sync.private_json(self.out / "recovery-after.json", terminal["restored_sha256"], {0})
        compare_handoff_identity(self.writer, receipt, self.harness)
        report = self.current(active=True)
        verify_protection(report, self.original, receipt, self.args.commit)
        require(datetime.fromisoformat(report["control"]["last_cycle_at"]) >= datetime.fromisoformat(terminal["last_cycle_at"]),
                "verified protection cycle regressed")
        print(json.dumps({"stage": terminal["stage"], "sha256": seal,
                          "scheduler_started": False, "publisher_started": False, "receiver_buy_brake_present": True}))


def restore_pause(marker, pause, prefix):
    require(marker.is_file() and not marker.is_symlink() and marker.read_text().strip().startswith(prefix),
            "scheduler owner marker changed")
    try:
        os.link(marker, pause, follow_symlinks=False)
    except FileExistsError:
        pass  # Never replace an operator's intervening pause.
    require(pause_is_owned(pause_path=pause, marker_path=marker, prefix=prefix), "different scheduler pause retained")
    sync_directory(pause.parent)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", choices=("activate", "verify", "worker", "rearm"))
    parser.add_argument("--receipt-sha256", help="controller-pinned terminal receipt for verify")
    parser.add_argument("--evidence", required=True, type=Path)
    parser.add_argument("--checkout", required=True, type=Path)
    for key in ("transaction", "grant-sha256", "source-machine-id", "commit"):
        parser.add_argument("--" + key, required=True)
    args = parser.parse_args()
    require(sys.platform == "linux" and os.geteuid() == 0, "requires the enrolled Linux destination as root")
    os.umask(0o077)
    receiver = Receiver(args)
    unit = "kstock-receiver-" + args.transaction
    if args.action == "activate":
        # The service survives controller disconnect. ExecStopPost closes a
        # killed worker's pause window; after power loss both APIs have no
        # restart policy and rearm is safe before any recovery owner proceeds.
        entry = [sys.executable, str(Path(__file__).resolve())]
        params = sys.argv[2:]
        def quote(s):
            return '"' + s.replace("\\", "\\\\").replace('"', '\\"').replace("$", "$$").replace("%", "%%") + '"'
        finalizer = " ".join(quote(s) for s in entry + ["rearm", *params])
        return subprocess.run(["systemd-run", "--quiet", "--pipe", "--wait", "--collect", "--service-type=exec",
            "--unit", unit, "--property=ExecStopPost=" + finalizer, *entry, "worker", *params], env=ENV).returncode
    import fcntl
    with ExitStack() as locks:
        guard = os.open(receiver.evidence, os.O_DIRECTORY)
        locks.callback(os.close, guard)
        fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if args.action == "rearm":
            if receiver.out.is_dir() and not (receiver.out / "receiver.json").exists():
                receiver.rearm()
                receiver.record_incomplete()
            return 0
        if args.action == "worker":
            require(any(line.rstrip().endswith("/" + unit + ".service")
                        for line in Path("/proc/self/cgroup").read_text().splitlines()),
                    "use the supervised activation entrypoint")
        for name in ("aws_deploy_harness.lock", "aws_runtime_recreation.lock"):
            # Restored owner locks are opened without replacing their inode.
            fd = os.open(sync.real(receiver.tmp / name), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            locks.callback(os.close, fd)
            st = os.fstat(fd)
            require(stat.S_ISREG(st.st_mode) and st.st_nlink == 1 and st.st_uid in {0, receiver.root.stat().st_uid}
                    and not st.st_mode & 0o002, "invalid receiver owner lock")
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if args.action == "verify":
            require(args.receipt_sha256, "verify requires the terminal receipt digest")
            receiver.verify(args.receipt_sha256)
        else:
            receiver.activate()
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, sync.Refused, subprocess.TimeoutExpired) as exc:
        sys.exit("receiver incomplete: " + (str(exc) if isinstance(exc, (RuntimeError, sync.Refused)) else type(exc).__name__))
