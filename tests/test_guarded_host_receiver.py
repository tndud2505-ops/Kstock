"""Offline receiver boundary tests. No Docker daemon, broker or host calls."""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sqlite3
from types import SimpleNamespace

import pytest

from scripts import activate_guarded_host_receiver as receiver


def test_source_commit_and_restore_must_name_the_same_transaction():
    identities = dict(transaction="a" * 32, source="b" * 32, receiver="c" * 32, commit="d" * 40)
    verified = dict(identities, state="VERIFIED")
    grant = dict(identities, grant_state="handoff_pending", durable_buy_brake_original=False)
    args = (identities["transaction"], identities["receiver"], identities["source"], identities["commit"])
    with pytest.raises(RuntimeError, match="committed grant"):
        receiver.admit(grant, verified, *args)
    grant["grant_state"] = "committed"
    with pytest.raises(RuntimeError, match="binding"):
        receiver.admit(grant, dict(verified, transaction="e" * 32), *args)
    receiver.admit(grant, verified, *args)


@pytest.fixture
def host(tmp_path, monkeypatch):
    # Only directory fsync is unavailable on Windows. Files and hard links
    # exercise the real one-shot receipt and scheduler ownership code.
    if not hasattr(receiver.os, "O_DIRECTORY"):
        monkeypatch.setattr(receiver, "sync_directory", lambda path: None)
    r = object.__new__(receiver.Receiver)
    r.args = SimpleNamespace(transaction="a" * 32, grant_sha256="b" * 64, commit="c" * 40)
    r.grant = dict(receiver="d" * 32, durable_buy_brake_original=False, writer_sha256="e" * 64)
    now = datetime.now(timezone.utc)
    base = now - timedelta(minutes=2)
    r.root = tmp_path
    r.tmp = tmp_path / "tmp"
    r.tmp.mkdir()
    r.cfg, r.research = tmp_path / "host-config", tmp_path / "research"
    r.out = tmp_path / "private-receipts"
    r.opening = r.out / "opening-pause"
    r.original = dict(receiver.DYNAMIC, new_buys_paused_updated_at=base.isoformat())
    r.prefix = "kstock-guarded-source:" + r.args.transaction + ":"
    r.marker = r.tmp / "scheduler.owner"
    r.marker.write_text(r.prefix + "scheduler\n")
    r.pause = r.tmp / "linux_autotrade.paused"
    r.pause.hardlink_to(r.marker)
    r.brake = r.tmp / "live_new_buys.paused"
    r.brake.touch()
    r.compose = ["docker", "compose", "--project-name", "kstock"]
    r.harness = (Path(receiver.__file__).parent / "run_aws_deploy_harness.sh").read_text(encoding="utf-8")
    account = "f" * 64
    def financial(phase, stamp):
        return dict(schema="kstock.private-handoff.v1", phase=phase, engine_state="STOPPED",
                    observed_at=stamp.isoformat(), session_date=stamp.astimezone(timezone(timedelta(hours=9))).date().isoformat(),
                    account_fingerprint=account, holdings_count=1, holdings=[dict(code="000001", qty=2, sellable_qty=2)],
                    working_orders=[], local_pending=[], journal_count=0, journal_updated_at="")
    r.writer = financial("recovery-before", base)
    chain = [r.root / n for n in ("compose.yaml", "resource.json", "images.json")]
    contract = receiver.sync.mount_contract(r.root, r.cfg, r.research)
    images = {name: "sha256:" + format(i, "064x") for i, name in enumerate(sorted(contract), 1)}
    model = {"name": "kstock", "services": {}}
    for name, binds in contract.items():
        for path, _ in binds.values():
            path.parent.mkdir(parents=True, exist_ok=True)
            if path in (r.root / ".git", r.root / "cache", r.tmp, r.research) or "public-web" in path.parts:
                path.mkdir(exist_ok=True)
            else:
                path.touch()
        model["services"][name] = {"image": name + ":pinned", "environment": {}, "volumes": [
            dict(type="bind", target=target, source=str(path), read_only=not rw) for target, (path, rw) in binds.items()]}
    model["services"]["trading-api"]["environment"] = {
        "KIWOM_AUTOSTART_PAUSE_PATH": "/app/tmp/" + r.pause.name,
        "KIWOOM_REST_TRADING_BUY_BRAKE_FILE": "/app/tmp/" + r.brake.name}
    selectors = "COMPOSE_FILE=" + ":".join(p.name for p in chain)
    (r.root / ".env").write_text(selectors)
    (r.cfg / "runtime.env").write_text(selectors)
    for p in chain:
        p.touch()
    cache = r.root / "cache"
    for name in ("orders.json", "positions.json", "autotrade_state.json"):
        (cache / name).write_text(json.dumps(r.original if name.startswith("autotrade") else {}))
    r.ledgers = {"source": []}
    for name in receiver.sync.LEDGERS:
        p = cache / name
        p.parent.mkdir(exist_ok=True)
        db = sqlite3.connect(p)
        db.execute("CREATE TABLE sample(n INTEGER)")
        db.close()
        r.ledgers["source"].append(dict(name=name, bytes=p.stat().st_size, quick_check="ok",
                                        sha256=receiver.sync.content_hash(p)))
    files = [*chain, r.pause, r.brake, r.marker, *cache.glob("*.json"),
             *(r.root / n for n in receiver.sync.CHECKOUT_ENV), *(r.cfg / n for n in receiver.sync.CONFIG_FILES)]
    r.verified = dict(images=images, compose_files=list(map(str, chain)), compose_sha256=receiver.digest(model),
                      files={str(p): receiver.sync.content_hash(p) for p in files})
    runtime = {}
    events = []
    state = dict(r.original, mode="real", is_engine_active=False, engine_state="STOPPED", cycle_stalled=False)
    def compose(argv, **kwargs):
        if argv[0] == "git":
            return r.args.commit if argv[-1] == "HEAD" else r.harness
        if argv[-3:] == ["config", "--format", "json"]:
            return json.dumps(model)
        assert argv == [*r.compose, "up", "--no-start", "--no-deps", "--no-recreate", "--no-build",
                        "--pull", "never", "public-api", "trading-api"]
        runtime.update({n: "created" for n in receiver.APIS})
    def docker(op, *args):
        if op == "image":
            return images[args[-1].split(":")[0]] + " " + r.args.commit
        if op == "inspect":
            return "no"
        if op == "update":
            assert args == ("--restart=no", args[-1]) and runtime[args[-1]] == "created"
        else:
            assert op == "start" and args[0] in receiver.APIS and runtime[args[0]] == "created"
            runtime[args[0]] = "running"
        events.append((op, args[-1]))
    def inspect(name, expected):
        assert runtime[name] == expected
        return {"StartedAt": (base + timedelta(seconds=5)).isoformat(), "Health": {"Status": "healthy"}}
    def inside(program, timeout=360):
        if program == r.program("capture_private_handoff_control_state"):
            return dict(state)
        if program == receiver.GATEWAY:
            return dict(braked=True, ready=True, can_start=True, can_sell=True, account_fingerprint=account)
        if program == r.program("ensure_guarded_position_monitoring"):
            assert not r.pause.exists() and r.brake.exists() and runtime == {n: "running" for n in receiver.APIS}
            events.append("guarded-start")
            state.update(is_engine_active=True, engine_state="RUNNING", last_cycle_status="OK",
                         last_cycle_at=now.isoformat())
            return dict(ok=True, action="started_guarded")
        assert program.endswith(receiver.FINANCIAL) and r.pause.exists() and not state["is_engine_active"]
        phase = "recovery-before" if "\nphase='recovery-before'\n" in program else "recovery-after"
        events.append(phase)
        stamp = base + timedelta(seconds=10 if phase == "recovery-before" else 20)
        return dict(policy=dict(r.original), receipt=financial(phase, stamp))
    monkeypatch.setattr(receiver, "run", compose)
    monkeypatch.setattr(r, "owners", lambda: {n: n for n in runtime})
    monkeypatch.setattr(r, "inspect_api", inspect)
    monkeypatch.setattr(r, "docker", docker)
    monkeypatch.setattr(r, "inside", inside)
    return r, events


def test_api_only_boot_requires_repeated_reads_before_guarded_cycle(host, monkeypatch):
    r, events = host
    r.activate()
    record = json.loads((r.out / "receiver.json").read_text())
    assert events == [("update", "public-api"), ("update", "trading-api"), ("start", "public-api"),
                      ("start", "trading-api"), "recovery-before", "recovery-after", "guarded-start"]
    assert record["original_pause"] == r.original
    assert record["receiver_buy_brake_present"] and not record["source_buy_brake_before"]
    assert not record["publisher_started"] and not record["scheduler_started"]
    assert record["restored_sha256"] == receiver.sync.content_hash(r.out / record["restored_receipt"])
    assert r.pause.read_bytes() == r.marker.read_bytes() and not r.opening.exists()
    if hasattr(receiver.os, "geteuid"):
        read_on_host = receiver.sync.private_json
        monkeypatch.setattr(receiver.sync, "private_json",
                            lambda p, seal, owners: read_on_host(p, seal, {receiver.os.geteuid()}))
    else:
        # Windows does not implement POSIX owner-only file modes.
        def read_sealed(path, expected, owners):
            assert receiver.sync.content_hash(path) == expected
            return json.loads(path.read_text())
        monkeypatch.setattr(receiver.sync, "private_json", read_sealed)
    r.verify(receiver.sync.content_hash(r.out / "receiver.json"))


def test_interrupted_guarded_start_rearms_without_granting_adoption(host, monkeypatch):
    r, _ = host
    inside = r.inside
    def interrupted(program, **kwargs):
        if program == r.program("ensure_guarded_position_monitoring"):
            assert r.brake.is_file() and not r.pause.exists() and r.opening.is_file()
            raise RuntimeError("guarded start interrupted")
        return inside(program, **kwargs)
    monkeypatch.setattr(r, "inside", interrupted)
    with pytest.raises(RuntimeError, match="guarded start interrupted"):
        r.activate()
    r.fences()
    assert not r.opening.exists() and not (r.out / "receiver.json").exists()
    failure = json.loads((r.out / "incomplete.json").read_text())
    assert failure["receiver_buy_brake_present"] and failure["scheduler_pause_present"]
    assert (r.out / "recovery-after.json").exists()
