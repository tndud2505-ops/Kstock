"""Source half of the guarded handoff. Run on the enrolled source via pinned SSH.

original captures the dated active scheduler guard before prepare. capture reads
the same API after hold_withheld, while its engine is STOPPED. After the API
container exits and persistent restart fences are installed, writer invokes
the sealed financial receipt routine in the original image with networking off.
writer/admit never offer authority. Copy only original-control.json, writer.json,
ledgers.json and admission.json over the pinned private channel for the restore.

commit takes VERIFIED.json and its independent digest from the pinned receiver
verifier. For the commit_grant challenge the controller must forward a fresh
receiver fence_proof with verified_sha256 and admission_sha256. Recovery and
commit serialize on the same project locks and dispatch directory. The fsynced
active.json transition is the point of commitment. Only afterwards can grant.json
be exported. Repeat with identical inputs after interruption. Never restore an
old active.json over a committed source. No command starts or stops an owner.
"""
import argparse
import contextlib
from datetime import datetime, timezone, timedelta
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile

if __package__:
    from . import activate_guarded_host_receiver as receiver
    from . import fence_host_handoff_owners as fence
    from . import prepare_guarded_host_transfer as prepare
    from . import sync_host_handoff_state as storage
    from .recover_aws_failed_handoff import compare_handoff_identity, embedded_python, require
else:
    import activate_guarded_host_receiver as receiver
    import fence_host_handoff_owners as fence
    import prepare_guarded_host_transfer as prepare
    import sync_host_handoff_state as storage
    from recover_aws_failed_handoff import compare_handoff_identity, embedded_python, require


BASE = Path("/var/lib/kstock-guarded-grants")
KST = timezone(timedelta(hours=9))


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def encoded(value):
    return (json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":")) + "\n").encode()


def read(path, owners=(0,)):
    storage.real(path)
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as f:
        s = os.fstat(fd)
        require(stat.S_ISREG(s.st_mode) and s.st_nlink == 1 and s.st_uid in owners
                and not s.st_mode & 0o077, "unsafe private source evidence")
        return f.read()


def publish(path, raw):
    """Complete write-once file, or an exact retry. Do not replace contradictory evidence."""
    if not path.exists():
        fd, tmp = tempfile.mkstemp(dir=path.parent)
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(raw)
                f.flush()
                os.fsync(f.fileno())
            try:
                os.link(tmp, path)
            except FileExistsError:
                pass
        finally:
            Path(tmp).unlink(missing_ok=True)
    require(read(path) == raw, "existing transaction evidence differs")
    prepare.sync_dir(path.parent)
    return sha(raw)


def dated_original(control):
    policy = receiver.dated_policy(control)
    require(control.get("mode") == "real" and control.get("is_engine_active") is True,
            "original real engine observation missing")
    return dict(policy, mode="real", is_engine_active=True)


def stamp(s):
    d = datetime.fromisoformat(s.replace("Z", "+00:00"))
    require(d.utcoffset() is not None, "timestamp has no zone")
    return d


def command(argv, *, code=None, cwd=None, timeout=180):
    p = subprocess.run(argv, cwd=cwd, input=code, text=True, capture_output=True, timeout=timeout,
                       env=receiver.ENV)
    require(p.returncode == 0, f"{Path(argv[0]).name} observation or canonical routine failed")
    return p.stdout


def exact_journal(root, writer):
    p = root / "cache" / storage.LEDGERS[0]
    sig = storage.clean_database(p)
    import sqlite3
    with contextlib.closing(sqlite3.connect(p.as_uri() + "?mode=ro&immutable=1", uri=True)) as conn:
        row = conn.execute("SELECT COUNT(*),COALESCE(MAX(updated_at),''),"
                           "COUNT(CASE WHEN status='RESERVED' THEN 1 END) FROM rest_pilot_order_intents").fetchone()
    require(sig == storage.clean_database(p) and row == (writer["journal_count"], writer["journal_updated_at"], 0),
            "stopped source journal differs from writer receipt")


def same_finances(ticket, writer, harness):
    old = ticket["quiesced_source"]
    require(old["phase"] == "recovery-before" and writer["phase"] == "pre" and
            writer["schema"] == "kstock.private-handoff.v1" and writer["engine_state"] == "STOPPED"
            and writer["account_fingerprint"] == ticket["account"] and writer["holdings"]
            and writer["local_pending"] == writer["working_orders"] == [], "missing canonical pre identity")
    compare_handoff_identity(old, writer, harness)


def bindings(args):
    return dict(transaction=args.transaction, source=args.source_machine_id,
                receiver=args.receiver_machine_id, commit=args.source_commit)


def immutable_ticket(raw, expected, bind):
    require(sha(raw) == expected, "prepared ticket bytes differ from pinned source")
    t = json.loads(raw)
    require(all(t[k] == v for k, v in bind.items()) and t["stage"] == "held"
            and t["grant_state"] == "withheld" and type(t["durable_buy_brake_original"]) is bool,
            "wrong held transaction or grant state")
    proof = t["receiver_fence"]
    require(re.fullmatch("[0-9a-f]{64}", proof["nonce"]), "invalid original fence nonce")
    prepare.verify_reply(dict(transaction=t["transaction"], receiver_machine_id=t["receiver"],
                              phase="arm", nonce=proof["nonce"]), proof)
    return t


def close_withheld(path, raw_prepared, grant, expected_ticket):
    """Persist the original + exact grant identity in early recovery's authoritative file."""
    owner = path.stat()
    current = read(path, {0, owner.st_uid})
    held = json.loads(raw_prepared)
    require(sha(raw_prepared) == expected_ticket and held["grant_state"] == "withheld" and held["stage"] == "held",
            "original held ticket required")
    committed = dict(held, grant_state="committed", stage="committed",
                     prepared_ticket_sha256=expected_ticket, committed_grant_sha256=sha(encoded(grant)))
    if current == raw_prepared:
        fd, tmp = tempfile.mkstemp(dir=path.parent)
        try:
            with os.fdopen(fd, "wb") as f:
                os.fchown(f.fileno(), owner.st_uid, owner.st_gid)
                f.write(encoded(committed))
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, path)
        finally:
            Path(tmp).unlink(missing_ok=True)
    require(read(path, {0, owner.st_uid}) == encoded(committed), "source decision conflicts")
    prepare.sync_dir(path.parent)


class Grant:
    def __init__(self, args):
        self.args = args
        self.root = storage.real(args.project_root)
        self.tx = args.transaction
        self.bind = bindings(args)
        require(Path("/etc/machine-id").read_text().strip() == self.bind["source"], "wrong enrolled source")
        git = ["git", "-c", "safe.directory=" + str(self.root), "-C", str(self.root)]
        require(command([*git, "rev-parse", "HEAD"]).strip() == args.source_commit, "source revision differs")
        self.harness = command([*git, "show", args.source_commit + ":scripts/run_aws_deploy_harness.sh"])
        self.tmp = storage.real(self.root / "tmp")
        self.directory = self.tmp / "guarded-host-transfer"
        self.active = self.directory / "active.json"
        self.uid = self.root.stat().st_uid
        self.evidence = BASE / self.tx

    def put(self, name, value):
        return publish(self.evidence / name, encoded(value))

    def get(self, name):
        return json.loads(read(self.evidence / name))

    @contextlib.contextmanager
    def locks(self):
        import fcntl
        with contextlib.ExitStack() as stack:
            for n in ("aws_deploy_harness.lock", "aws_runtime_recreation.lock"):
                path = self.tmp / n
                fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
                stack.callback(os.close, fd)
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                s = os.fstat(fd)
                require(stat.S_ISREG(s.st_mode) and s.st_uid in {0, self.uid} and s.st_nlink == 1
                        and os.path.samestat(s, path.lstat()), "source project lock replaced")
                self.lock_ids.append((fd, path))
            for n in ("prebuild_image_tag_restore.required", "private_runtime_rollback.required",
                      "staged_activation.in-progress.json"):
                require(not os.path.lexists(self.tmp / n), "other source recovery required")
            if self.args.action != "original":
                s = storage.real(self.directory).stat()
                require(s.st_uid == self.uid and not s.st_mode & 0o077, "unsafe early recovery directory")
                self.dir_id = s
                stack.enter_context(prepare.dispatch_lock(self.directory))
            self.check_locks()
            yield
            self.check_locks()

    def check_locks(self):
        require(all(os.path.samestat(os.fstat(fd), p.lstat()) for fd, p in self.lock_ids)
                and (not hasattr(self, "dir_id") or os.path.samestat(self.dir_id, self.directory.lstat())),
                "original handoff locks no longer bound")

    def runtime(self, api_id):
        require(re.fullmatch("[0-9a-f]{64}", api_id), "bad source container identity")
        fmt = ('{{.Id}}\n{{.Image}}\n{{.State.Status}}\n{{.State.StartedAt}}\n{{.State.FinishedAt}}\n'
               '{{index .Config.Labels "com.docker.compose.project.working_dir"}}\n'
               '{{index .Config.Labels "org.opencontainers.image.revision"}}')
        cid, image, status, start, finish, root, commit = command(
            [*fence.DOCKER, "inspect", "--format", fmt, api_id]).splitlines()
        require(cid == api_id and root == str(self.root) and commit == self.bind["commit"]
                and re.fullmatch("sha256:[0-9a-f]{64}", image), "source API lineage differs")
        return dict(id=cid, image=image, status=status, started=start), finish

    def capture_control(self, cid):
        code = embedded_python(self.harness, "capture_private_handoff_control_state")
        return json.loads(command([*fence.DOCKER, "exec", "-i", cid, "python", "-"], code=code))

    def original(self):
        source = prepare.Source(self.args)
        runtime = source.identity()
        api = runtime["trading-api"]
        before = self.capture_control(api["id"])
        require(source.identity() == runtime and runtime["trading-scheduler"]["status"] == "running"
                and before.get("cycle_stalled") is False, "original control not stable")
        evidence = dict(self.bind, api=api, captured_at=datetime.now(timezone.utc).isoformat(),
                        control=dated_original(before))
        # Retry reads the existing original; never replace historical policy/timestamp.
        self.put("original-observation.json", evidence)

    def file_brakes(self):
        pause = self.tmp / "linux_autotrade.paused"
        marker = self.directory / "scheduler.owner"
        require(storage.real(self.tmp / "live_new_buys.paused").is_file() and storage.real(pause).is_file()
                and storage.real(marker).is_file() and os.path.samefile(pause, marker)
                and prepare.pause_is_owned(pause_path=pause, marker_path=marker,
                                           prefix=f"kstock-guarded-source:{self.tx}:"), "source brakes differ")

    def stopped_fences(self, ticket):
        # admit is read-only. Require an installed persistent manifest as well as its
        # live four-container, local mask, current systemd and Docker policy readback.
        view = fence.transition("inspect", self.bind["source"], self.root)
        require(view["recorded_phase"] == "installed" and view["quiescent"], "restart fences not installed")
        fence.transition("admit", self.bind["source"], self.root)
        for u in fence.UNITS:
            require(fence.file_identity(fence.SYSTEM / u) == "masked", "restart mask no longer persistent")
        for service in ("trading-api", "trading-scheduler"):
            require(view["containers"]["kstock-"+service+"-1"]["id"] == ticket["runtime"][service]["id"],
                    "stopped source owner replaced")
        self.file_brakes()
        api, finish = self.runtime(ticket["runtime"]["trading-api"]["id"])
        require(api["status"] == "exited" and all(api[k] == ticket["runtime"]["trading-api"][k]
                for k in ("id","image","started")), "original API process not stopped")
        self.check_locks()
        return finish

    def capture(self, ticket):
        self.file_brakes()
        source = prepare.Source(self.args)
        api = ticket["runtime"]["trading-api"]
        current = source.identity()
        require(current["trading-api"] == api and current["trading-scheduler"]["status"] == "exited"
                and current["trading-scheduler"]["id"] == ticket["runtime"]["trading-scheduler"]["id"],
                "quiesced original runtime required")
        original = self.get("original-observation.json")
        require(all(original[k] == v for k,v in self.bind.items()) and original["api"] == api
                and stamp(original["captured_at"]) <= stamp(ticket["quiesced_source"]["observed_at"]),
                "missing original active process observation")
        policy = receiver.dated_policy(original["control"])
        require(all(ticket["original"][k] == v for k,v in receiver.DYNAMIC.items()), "prepared policy differs")
        def control():
            state = self.capture_control(api["id"])
            require(receiver.dated_policy(state) == policy and state.get("mode") == "real"
                    and state.get("engine_state") == "STOPPED" and state.get("is_engine_active") is False
                    and state.get("cycle_stalled") is False, "source control no longer quiesced")
            keys = ("mode","engine_state","is_engine_active","cycle_stalled","working_live_orders_count",
                    "pending_orders_count","live_positions_count")
            return dict(policy, **{k:state[k] for k in keys})
        control()
        report = json.loads(command([*fence.DOCKER, "exec", "-i", api["id"], "python", "-"],
                  code=embedded_python(self.harness,"capture_private_handoff_account_prepare"),timeout=420))
        stopped = control()
        require(source.identity() == current, "source changed during fresh account capture")
        self.file_brakes()
        self.put("inputs.json", dict(ticket_sha256=self.args.ticket_sha256, report=report, control=stopped,
                                     captured_at=datetime.now(timezone.utc).isoformat()))

    def build_writer(self, ticket, finish):
        evidence = self.get("inputs.json")
        captured = stamp(evidence["captured_at"])
        require(evidence["ticket_sha256"] == self.args.ticket_sha256
                and stamp(ticket["quiesced_source"]["observed_at"]) <= captured <= stamp(finish)
                and captured.astimezone(KST).date() == datetime.now(KST).date(),
                "financial input is not from this held session")
        original = dated_original(self.get("original-observation.json")["control"])
        require(receiver.dated_policy(evidence["control"]) == receiver.dated_policy(original),
                "financial input lost the original guard")
        cache = storage.real(self.root / "cache")
        for n in ("orders.json", storage.LEDGERS[0]):
            storage.real(cache / n)
        execution = storage.real(self.root / "kiwoom.rest.execution.env")
        # Use the pinned immutable API image for OrderStore imports. No entrypoint,
        # external network, Docker socket, broker token store, or source service.
        program = embedded_python(self.harness, "capture_private_handoff_receipt")
        code = """import contextlib,io,json,os,sys
from pathlib import Path
os.umask(0o077)
v=json.loads(Path('/inputs/inputs.json').read_bytes())
for name in ('report','control'):
    Path('/tmp/'+name).write_text(json.dumps(v[name]))
sys.argv=['receipt','pre','/tmp/report','/tmp/control','/state/orders.json',
          '/state/rest_live_orders.sqlite3','/execution.env','/tmp/pre']
with contextlib.redirect_stdout(io.StringIO()):
    exec(compile(PROGRAM,'<sealed-source-receipt>','exec'),{'__name__':'__main__'})
print(Path('/tmp/pre').read_text())
"""
        argv = [*fence.DOCKER, "run", "--rm", "--pull=never", "--network=none", "--read-only",
                "--security-opt=no-new-privileges", "--tmpfs", "/tmp:mode=1777", "--workdir", "/app",
                "--mount", f"type=bind,src={cache},dst=/state",
                "--mount", f"type=bind,src={execution},dst=/execution.env,readonly",
                "--mount", f"type=bind,src={self.evidence/'inputs.json'},dst=/inputs/inputs.json,readonly",
                "--entrypoint", "python", "-i", ticket["runtime"]["trading-api"]["image"], "-B", "-"]
        writer = json.loads(command(argv, code="PROGRAM="+repr(program)+"\n"+code, timeout=420))
        same_finances(ticket, writer, self.harness)
        exact_journal(self.root, writer)
        self.put("writer.json", writer)
        self.put("original-control.json", original)

