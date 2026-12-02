import contextlib
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from scripts import fence_host_handoff_owners as fence
from scripts.verify_host_handoff import verify_fences


class Host:
    """Only the Docker metadata and systemd commands used by the helper."""

    def __init__(self, root, units):
        self.root = root
        self.units = units
        self.rows = {}
        self.mutations = []
        self.fail_update = None
        self.masked_reload_warning = False
        policies = ["always", "on-failure", "unless-stopped", "no", "always"]
        for i, (name, service) in enumerate([*fence.NAMES.items(), (fence.BROWSER, "morning-pipeline")]):
            cid = f"{i + 1:064x}"
            sidecar = name == fence.BROWSER
            restart = {"Name": policies[i], "MaximumRetryCount": 3 if policies[i] == "on-failure" else 0}
            self.rows[cid] = [cid, "/" + name, "exited", restart,
                              "container:" + next(iter(self.rows)) if sidecar else "kstock_default",
                              "kstock", service, "" if sidecar else str(root),
                              "" if sidecar else "False", "" if sidecar else "1", "1" if sidecar else ""]

    def command(self, *cmd):
        if cmd[:4] == (*fence.DOCKER, "ps"):
            return "\n".join(self.rows)
        if cmd[:5] == (*fence.DOCKER, "container", "inspect"):
            return "\t".join(json.dumps(value) for value in self.rows[cmd[-1]])
        if cmd == (fence.SYSTEMCTL, "show", "--property=UnitPath", "--value"):
            return f"{self.units} {self.root / 'vendor'}"
        if cmd[:2] == (fence.SYSTEMCTL, "show"):
            unit = cmd[-1]
            path = self.units / unit
            if path.is_symlink():
                load, enabled, fragment = "masked", "masked", "/dev/null"
            elif path.exists():
                enabled = "enabled" if (self.units / "timers.target.wants" / unit).exists() else "static"
                load, fragment = "loaded", str(path)
            else:
                load, enabled, fragment = "not-found", "", ""
            return "\n".join(f"{k}={v}" for k, v in dict(
                Id=unit, ActiveState="inactive", LoadState=load, UnitFileState=enabled,
                FragmentPath=fragment, WorkingDirectory=self.root,
                NeedDaemonReload="yes" if load == "masked" and self.masked_reload_warning else "no", Job="").items())
        if cmd == (fence.SYSTEMCTL, "daemon-reload"):
            self.mutations.append(cmd)
            return ""
        if cmd[:5] == (*fence.DOCKER, "container", "update"):
            self.mutations.append(cmd)
            if self.fail_update == cmd[-1]:
                self.fail_update = None
                raise ValueError("interrupted update")
            name, _, retries = cmd[-2].removeprefix("--restart=").partition(":")
            self.rows[cmd[-1]][3] = dict(Name=name, MaximumRetryCount=int(retries or 0))
            return ""
        raise AssertionError(f"unexpected command {cmd}")


class RestartFenceTests(unittest.TestCase):
    def setUp(self):
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        self.root = Path(stack.enter_context(tempfile.TemporaryDirectory())).resolve()
        self.system = self.root / "units"
        self.system.mkdir()
        self.host = Host(self.root, self.system)
        stack.enter_context(patch.object(fence, "command", self.host.command))
        stack.enter_context(patch.object(fence, "ADMIN_UID", getattr(os, "getuid", lambda: 0)()))

    def apply(self, action):
        return fence.transition(action, "1" * 32, self.root, self.system)

    @unittest.skipUnless(os.name == "posix", "requires POSIX unit files and advisory locks")
    def test_interrupted_install_and_release_restore_originals_without_activation(self):
        units = fence.UNITS
        for unit in units[:3]:
            (self.system / unit).write_text("[Unit]\nDescription=" + unit)
        links = self.system / "timers.target.wants"
        links.mkdir()
        (links / units[1]).symlink_to(self.system / units[1])
        (self.system / units[4]).symlink_to("/dev/null")
        original_files = {u: fence.file_identity(self.system / u) for u in units}
        original_owners = fence.containers(self.root)
        self.assertTrue(self.apply("inspect")["quiescent"])
        self.assertFalse((self.system / ".kstock-host-handoff").exists())
        cid = original_owners["kstock-trading-api-1"]["id"]
        self.host.fail_update = cid
        with self.assertRaisesRegex(ValueError, "interrupted"):
            self.apply("install")
        receipt = self.apply("install")
        stored = json.loads(Path(receipt["manifest"]).read_text())
        self.assertEqual(stored["units"][units[1]]["enabled"], "enabled")
        inspected = self.apply("inspect")
        fenced = dict(units=inspected["units"], containers=[
            dict(status=c["status"], restart=c["policy"]) for c in inspected["containers"].values()],
            journal=[0, "", 0])
        verify_fences(fenced, dict(journal_count=0, journal_updated_at=""))
        count = len(self.host.mutations)
        self.apply("install")
        self.assertEqual(len(self.host.mutations), count)
        self.host.fail_update = cid
        with self.assertRaisesRegex(ValueError, "interrupted"):
            self.apply("release")
        with self.assertRaisesRegex(ValueError, "interrupted release"):
            self.apply("install")
        self.assertEqual(self.apply("release")["phase"], "released")
        self.assertEqual(fence.containers(self.root), original_owners)
        self.assertEqual({u: fence.file_identity(self.system / u) for u in units}, original_files)
        self.assertEqual((links / units[1]).readlink(), self.system / units[1])
        count = len(self.host.mutations)
        self.apply("release")
        self.assertEqual(len(self.host.mutations), count)

    @unittest.skipUnless(os.name == "posix", "requires POSIX unit masks")
    def test_masked_dropin_reload_warning_does_not_remove_restart_fence(self):
        unit = fence.UNITS[0]
        (self.system / unit).write_text("[Unit]\nDescription=boot owner\n")
        self.host.masked_reload_warning = True
        self.assertEqual(self.apply("install")["phase"], "installed")
        self.assertEqual(self.apply("admit")["install_prerequisites"], "checked")
        self.assertTrue(all((self.system / u).readlink() == Path("/dev/null") for u in fence.UNITS))
        self.assertTrue(all(x["policy"] == "no" for x in fence.containers(self.root).values()))
        self.assertEqual(self.apply("release")["phase"], "released")

    def test_foreign_or_running_owners_prevent_mutation(self):
        cid = next(iter(self.host.rows))
        self.host.rows[cid][7] = "/different/checkout"
        with self.assertRaisesRegex(ValueError, "unexpected Compose owner"):
            fence.containers(self.root)
        self.host.rows[cid][7] = str(self.root)
        browser = list(self.host.rows.values())[-1]
        browser[4] = "container:" + "9" * 64
        with self.assertRaisesRegex(ValueError, "different public API"):
            fence.containers(self.root)
        browser[4] = "container:" + cid
        self.host.rows[cid][2] = "restarting"
        # No system access on non-POSIX workstations.
        with patch.object(fence, "trusted_dir"):
            with self.assertRaisesRegex(ValueError, "already be quiescent"):
                self.apply("install")
        self.assertFalse(self.host.mutations)
        self.assertEqual(list(self.system.iterdir()), [])

    @unittest.skipUnless(os.name == "posix", "requires POSIX unit files and advisory locks")
    def test_lock_contention_and_damaged_recovery_file_fail_closed(self):
        import fcntl

        runtime = self.root / "tmp/aws_runtime_recreation.lock"
        runtime.parent.mkdir()
        runtime.touch(mode=0o600)
        (self.root / "browser.lock").touch(mode=0o644)
        with runtime.open() as held, patch.object(fence, "BROWSER_LOCK", self.root / "browser.lock"):
            fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with patch.dict(os.environ, KSTOCK_RUNTIME_RECREATION_LOCK_FD=str(held.fileno())):
                with fence.owner_locks(self.root, operation="install", machine="1"*32, system=self.system):
                    with self.assertRaises(BlockingIOError), runtime.open() as other:
                        fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with patch.dict(os.environ, {}, clear=True), self.assertRaises(BlockingIOError):
                with fence.owner_locks(self.root, operation="install", machine="1"*32, system=self.system):
                    self.fail("contended runtime lock admitted")
        unit = fence.UNITS[0]
        (self.system / unit).write_text("local administrator fragment")
        manifest = Path(self.apply("install")["manifest"])
        count = len(self.host.mutations)
        with self.assertRaisesRegex(ValueError, "identity"):
            fence.transition("release", "2" * 32, self.root, self.system)
        vendor = self.root / "vendor" / fence.UNITS[1]
        vendor.parent.mkdir()
        vendor.write_text("new unit would become visible on release")
        with self.assertRaisesRegex(ValueError, "unexpected underlying fragment"):
            self.apply("release")
        vendor.unlink()
        backup = manifest.parent / (unit + ".original")
        backup.unlink()
        backup.symlink_to(self.root / "foreign")
        with self.assertRaisesRegex(ValueError, "unexpected unit symlink"):
            self.apply("release")
        self.assertEqual(self.apply("inspect")["recorded_phase"], "installed")
        self.assertTrue(all((self.system / u).readlink() == Path("/dev/null") for u in fence.UNITS))
        self.assertEqual(count, len(self.host.mutations))

    @unittest.skipUnless(sys.platform == "linux" and os.geteuid() == 0, "needs isolated Linux mounts and UIDs")
    def test_shared_tmp_admission_inode_exclusion_and_process_death(self):
        import fcntl

        ns = os.readlink("/proc/self/ns/mnt")
        if "FENCE_FIXTURE_PARENT_NS" not in os.environ:
            child = subprocess.run([
                "unshare", "--mount", "--propagation", "private", "--", sys.executable, "-B",
                "-m", "unittest", "discover", "-s", "tests", "-p", Path(__file__).name,
                "-k", "test_shared_tmp_admission_inode_exclusion_and_process_death",
            ], capture_output=True, text=True, timeout=45, env=dict(os.environ, FENCE_FIXTURE_PARENT_NS=ns))
            self.assertEqual(child.returncode, 0, child.stderr)
            return
        self.assertNotEqual(ns, os.environ["FENCE_FIXTURE_PARENT_NS"])
        self.root.chmod(0o755)
        checkout = self.root / "checkout"
        checkout.mkdir()
        subprocess.run(["mount", "-t", "tmpfs", "-o", "size=4m", "tmpfs", checkout], check=True)
        self.addCleanup(subprocess.run, ["umount", checkout], check=True)
        os.chown(checkout, 1000, 1000)
        checkout.chmod(0o755)
        tmp = checkout / "tmp"
        tmp.mkdir()
        os.chown(tmp, 1000, 1000)
        tmp.chmod(0o777)
        lock = tmp / "aws_runtime_recreation.lock"
        lock.touch()
        os.chown(lock, 1000, 1000)
        lock.chmod(0o664)
        alias = self.root / "docker-tmp"
        alias.mkdir()
        subprocess.run(["mount", "--bind", tmp, alias], check=True)
        self.addCleanup(subprocess.run, ["umount", alias], check=True)
        run = self.root / "run"
        run.mkdir(mode=0o755)
        browser = run / "kstock-public-browser.lock"
        browser.touch(mode=0o644)
        self.host = Host(checkout, self.system)
        self.addCleanup(patch.stopall)
        patch.object(fence, "BROWSER_LOCK", browser).start()
        patch.object(fence, "command", self.host.command).start()
        machine = "1" * 32

        def locks(action, expected=None):
            return fence.owner_locks(checkout, operation=action, machine=machine,
                                     system=self.system, expected=expected)

        def as_unprivileged(path, permission_denied):
            code = ("import os,sys; os.setgroups([]); os.setgid(65534); os.setuid(65534)\n"
                    "try: os.unlink(sys.argv[1])\nexcept PermissionError: sys.exit(13)")
            child = subprocess.run([sys.executable, "-B", "-c", code, path], timeout=5)
            self.assertEqual(child.returncode, 13 if permission_denied else 0)

        # The bind alias really is writable by another UID before the guard.
        (tmp / "probe").touch()
        as_unprivileged(alias / "probe", False)
        before = tmp.stat()
        original_lock = lock.stat()
        api = next(iter(self.host.rows.values()))
        api[2] = "running"
        with locks("admit") as admission:
            key = admission["runtime_lock_id"]
            result = fence.transition("admit", machine, checkout, self.system)
            self.assertFalse(result["quiescent"])
            bad_unit = self.system / fence.UNITS[0]
            bad_unit.symlink_to(self.root / "foreign-unit")
            with self.assertRaisesRegex(ValueError, "unexpected unit symlink"):
                fence.transition("admit", machine, checkout, self.system)
            bad_unit.unlink()
        self.assertEqual(before.st_ctime_ns, tmp.stat().st_ctime_ns)
        self.assertFalse((self.system / ".kstock-host-handoff").exists())
        with lock.open() as contender:
            fcntl.flock(contender, fcntl.LOCK_EX)
            with self.assertRaisesRegex(ValueError, "busy"), locks("admit"):
                self.fail("busy flock admitted")
        with self.assertRaisesRegex(ValueError, "quiescent"), locks("install", key):
            self.fail("restricted a live tmp")
        api[2] = "exited"
        with self.assertRaisesRegex(ValueError, "identity"), locks("install", "stale"):
            self.fail("admitted a different inode")
        with locks("install", key):
            self.assertEqual(stat.S_IMODE(tmp.stat().st_mode), 0o555)
            as_unprivileged(alias / lock.name, True)
            with (alias / lock.name).open() as other, self.assertRaises(BlockingIOError):
                fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.assertEqual(fence.transition("install", machine, checkout, self.system)["phase"], "installed")
        self.assertEqual(tmp.stat().st_mode, before.st_mode)
        self.assertTrue(os.path.samestat(original_lock, lock.stat()))

        pid = os.fork()
        if pid == 0:
            try:
                with locks("release", key):
                    os._exit(73)  # No Python cleanup; kernel closes both flocks.
            except BaseException:
                os._exit(74)
        self.assertEqual(os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]), 73)
        self.assertEqual(stat.S_IMODE(tmp.stat().st_mode), 0o555)
        with self.assertRaisesRegex(ValueError, "restore-lock-mode"), locks("admit"):
            self.fail("abandoned permission window admitted")
        with locks("restore-lock-mode"):
            pass
        after = tmp.stat()
        self.assertEqual((after.st_uid, after.st_gid, after.st_mode), (before.st_uid, before.st_gid, before.st_mode))
        self.assertTrue(os.path.samestat(before, after))
        self.assertTrue(os.path.samestat(original_lock, lock.stat()))
        self.assertFalse((self.system / ".kstock-host-handoff/tmp-mode.json").exists())
