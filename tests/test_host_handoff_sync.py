"""Offline regressions for handoff observations. All ledger content is synthetic."""
import hashlib
import json
import sqlite3
from pathlib import Path

import pytest

from scripts import sync_host_handoff_state as sync


@pytest.fixture
def pair(tmp_path):
    rows = []
    for name in sync.LEDGERS:
        p = tmp_path / name
        p.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(p)
        try:
            connection.execute("CREATE TABLE sample(n INTEGER)")
            connection.execute("INSERT INTO sample VALUES (1)")
            connection.commit()
        finally:
            connection.close()
        rows.append({"name": name, "bytes": p.stat().st_size,
                     "sha256": hashlib.sha256(p.read_bytes()).hexdigest(), "quick_check": "ok"})
    return tmp_path, {"source": rows}


def test_pair_identity_includes_content(pair):
    cache, receipt = pair
    assert sync.check_pair(cache, receipt) == receipt["source"]
    p = cache / sync.LEDGERS[1]
    db = sqlite3.connect(p)
    try:
        db.execute("UPDATE sample SET n=2")
        db.commit()
    finally:
        db.close()
    assert p.stat().st_size == receipt["source"][1]["bytes"]
    with pytest.raises(sync.Refused, match="differs from source"):
        sync.check_pair(cache, receipt)


def test_standalone_receipt_cannot_validate_wal_state(pair):
    cache, receipt = pair
    Path(str(cache / sync.LEDGERS[0]) + "-wal").write_bytes(b"synthetic sidecar")
    with pytest.raises(sync.Refused, match="standalone"):
        sync.check_pair(cache, receipt)


def test_unrecognized_writable_source_mount_blocks_observation(monkeypatch, tmp_path):
    co, cfg, research = (tmp_path / n for n in ("checkout", "config", "research"))
    (co / "tmp").mkdir(parents=True)
    for name in ("linux_autotrade.paused", "live_new_buys.paused"):
        (co / "tmp" / name).write_text("synthetic fence")
    mounts = [{"Type": "bind", "Source": str(path), "Destination": name, "RW": rw}
              for name, (path, rw) in sync.mount_contract(co, cfg, research)["public-api"].items()]
    next(m for m in mounts if m["Destination"] == "/app/tmp")["Source"] = str(co / "wrong")
    labels = {"com.docker.compose.project": "kstock", "com.docker.compose.service": "public-api",
              "com.docker.compose.project.working_dir": str(co)}

    def observe(*args, **kwargs):
        if args[0] == "systemctl":
            return f"Id={args[2]}\nLoadState=masked\nUnitFileState=masked\nActiveState=inactive\nNeedDaemonReload=no"
        if "inspect" in args:
            return "\n".join(map(json.dumps, ["/kstock-public-api-1", "exited", "no", labels, mounts, "", ""]))
        return "synthetic-container"

    monkeypatch.setattr(sync, "command", observe)
    with pytest.raises(sync.Refused, match="source mount coverage differs"):
        sync.inspect_owners(co, cfg, research, "a" * 40, True)

