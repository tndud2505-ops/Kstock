"""Fence already-quiesced KSTOCK restart owners on this Linux host.

inspect (default) and admit are read-only. Run admit as the intended root
operator before stopping owners. Pass its --runtime-lock-id to install/release
for a shared tmp, or inherit the controller's already-open runtime lock.
restore-lock-mode recovers a permission window interrupted by process/power
loss. All operations other than inspect require the explicit host and checkout.
The controller owns financial quiescence, activation and cross-host exclusion.
"""

import argparse
import contextlib
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys

if __name__ == "__main__":
    sys.dont_write_bytecode = True  # Admission must also leave the checkout alone.

if __package__:
    from .verify_host_handoff import UNITS
else:
    from verify_host_handoff import UNITS


SYSTEM = Path("/etc/systemd/system")
ADMIN_UID = 0
BROWSER_LOCK = Path("/run/kstock-public-browser.lock")
BROWSER = "kstock-public-browser"
SERVICES = ("public-api", "trading-api", "morning-pipeline", "trading-scheduler")
NAMES = {f"kstock-{service}-1": service for service in SERVICES}
DOCKER = ("/usr/bin/docker", "--host", "unix:///var/run/docker.sock")
SYSTEMCTL = "/usr/bin/systemctl"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def command(*args):
    result = subprocess.run(args, capture_output=True, text=True, timeout=30,
                            env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C"})
    missing_unit = (args[:2] == (SYSTEMCTL, "show") and result.returncode == 4
                    and "LoadState=not-found" in result.stdout.splitlines())
    if result.returncode and not missing_unit:
        raise ValueError(f"{Path(args[0]).name} request failed (exit {result.returncode})")
    return result.stdout.strip()


def policy(name, retries):
    require(name in ("no", "always", "unless-stopped", "on-failure")
            and type(retries) is int and retries >= 0 and (name == "on-failure" or not retries),
            "unsupported Docker restart policy")
    return f"on-failure:{retries}" if retries else name


def containers(root):
    selectors = ("label=com.docker.compose.project=kstock", "label=kstock.public-browser",
                 "name=^/(" + "|".join((*NAMES, BROWSER)) + ")$")
    ids = set()
    for selector in selectors:
        ids.update(command(*DOCKER, "ps", "-aq", "--no-trunc", "--filter", selector).split())
    require(len(ids) <= len(NAMES) + 1, "unexpected additional KSTOCK container")
    result = {}
    # Query only ownership, state and restart settings. Never inspect environment.
    fields = [".Id", ".Name", ".State.Status", ".HostConfig.RestartPolicy", ".HostConfig.NetworkMode"]
    labels = ["com.docker.compose." + s for s in
              ("project", "service", "project.working_dir", "oneoff", "container-number")]
    fields += [f'(index .Config.Labels "{label}")' for label in (*labels, "kstock.public-browser")]
    fmt = "\t".join("{{json " + field + "}}" for field in fields)
    for cid in sorted(ids):
        require(re.fullmatch("[0-9a-f]{64}", cid), "invalid Docker identity")
        values = command(*DOCKER, "container", "inspect", "--format", fmt, cid)
        actual, raw_name, status, restart, network, project, service, checkout, oneoff, number, browser = (
            json.loads(v) for v in values.split("\t"))
        name = raw_name.removeprefix("/")
        require(cid == actual and name not in result, "ambiguous container identity")
        if name == BROWSER:
            require(browser == "1" and project in ("", None, "kstock")
                    and checkout in ("", None, str(root)), "foreign standalone browser")
        else:
            require(name in NAMES and NAMES[name] == service and project == "kstock"
                    and checkout == str(root) and str(oneoff).lower() == "false"
                    and number == "1" and not browser, f"unexpected Compose owner: {name}")
        result[name] = dict(id=cid, status=status, network=network,
                            policy=policy(restart["Name"], restart["MaximumRetryCount"]))
    require(NAMES.keys() <= result.keys(), "cannot bind the four Compose owners to this checkout")
    if BROWSER in result:
        require(result[BROWSER]["network"] == "container:" + result["kstock-public-api-1"]["id"],
                "browser network belongs to a different public API")
    return result


def unit_states():
    props = "Id,ActiveState,LoadState,UnitFileState,FragmentPath,WorkingDirectory,NeedDaemonReload,Job"
    result = {}
    for unit in UNITS:
        lines = command(SYSTEMCTL, "show", "--all", "--property=" + props, unit)
        state = dict(line.split("=", 1) for line in lines.splitlines())
        require(state["Id"] == unit, f"aliased systemd identity: {unit}")
        result[unit] = state
    return result


def trusted_dir(path, *, private=False):
    info = path.lstat()
    require(path.resolve(strict=True) == path and stat.S_ISDIR(info.st_mode) and info.st_uid == ADMIN_UID
            and not info.st_mode & (0o077 if private else 0o022), f"unsafe directory: {path}")


def sync_dir(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def file_identity(path):
    """Absolute local mask, absent entry, or the exact administrator-owned file."""
    if path.is_symlink():
        require(os.readlink(path) == "/dev/null", f"unexpected unit symlink: {path.name}")
        return "masked"
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return "absent"
    with os.fdopen(fd, "rb") as stream:
        st = os.fstat(fd)
        require(stat.S_ISREG(st.st_mode) and st.st_uid == ADMIN_UID and not st.st_mode & 0o022
                and st.st_size <= 1024 * 1024, f"unsafe unit file: {path.name}")
        return {"dev": st.st_dev, "ino": st.st_ino, "mode": st.st_mode, "gid": st.st_gid,
                "sha256": hashlib.sha256(stream.read()).hexdigest()}


def enablement_links(system, unit):
    # Leave install links in place throughout masking. This preserves custom
    # wants/requires links as well as static, disabled and pre-masked units.
    links = {}
    for folder in system.iterdir():
        if folder.suffix not in {".wants", ".requires", ".upholds"}:
            continue
        path = folder / unit
        if os.path.lexists(path):
            trusted_dir(folder)
            require(folder.suffix != ".upholds", f"independent restart owner for {unit}")
            require(path.is_symlink(), f"unexpected enablement entry for {unit}")
            links[folder.name] = os.readlink(path)
    return links


def original_units(system, states, root):
    original = {}
    for unit, state in states.items():
        path = system / unit
        local = file_identity(path)
        load, enabled, fragment = (state[k] for k in ("LoadState", "UnitFileState", "FragmentPath"))
        if local == "masked":
            require(load == enabled == "masked", f"ineffective original mask: {unit}")
        elif local == "absent" and load == "not-found":
            require(not fragment and not enabled, f"ambiguous missing unit: {unit}")
        else:
            origins = {str(path)} if isinstance(local, dict) else {
                f"/usr/lib/systemd/system/{unit}", f"/lib/systemd/system/{unit}"}
            require(load == "loaded" and fragment in origins and enabled in ("static", "enabled", "disabled"),
                    f"unsupported unit origin or enablement: {unit}")
            if unit in ("kstock-public-pipeline.service", "kstock-staged-activation.service"):
                require(state["WorkingDirectory"] == str(root), f"unit belongs to a different checkout: {unit}")
        vendor = file_identity(Path(fragment)) if local == "absent" and load == "loaded" else None
        if vendor is not None:
            require(isinstance(vendor, dict), f"unsafe vendor fragment: {unit}")
        original[unit] = dict(local=local, load=load, enabled=enabled, fragment=fragment,
                              vendor=vendor, links=enablement_links(system, unit))
    return original


def save(state, manifest, name="manifest"):
    tmp = state / (name + ".next")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as stream:
        st = os.fstat(fd)
        require(stat.S_ISREG(st.st_mode) and st.st_uid == ADMIN_UID and st.st_nlink == 1
                and not st.st_mode & 0o077, "unsafe manifest staging entry")
        stream.truncate(0)
        json.dump(manifest, stream, sort_keys=True)
        stream.flush()
        os.fsync(fd)
    os.replace(tmp, state / (name + ".json"))
    sync_dir(state)


def read_record(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd) as stream:
        st = os.fstat(fd)
        require(stat.S_ISREG(st.st_mode) and st.st_uid == ADMIN_UID and not st.st_mode & 0o077
                and st.st_nlink == 1, "unsafe restart manifest")
        return json.load(stream)


def load(state):
    if not os.path.lexists(state):
        return None
    trusted_dir(state, private=True)
    path = state / "manifest.json"
    if not os.path.lexists(path):
        allowed = {"manifest.next", "tmp-mode.next", "tmp-mode.json"}
        require(all(p.name in allowed for p in state.iterdir()), "missing recovery manifest")
        return None
    manifest = read_record(path)
    require(isinstance(manifest, dict) and {"identity", "phase", "units", "owners"} <= manifest.keys(),
            "invalid restart manifest")
    return manifest


def check_unit_files(system, state, originals, *, allow_mask):
    require(file_identity(state / "mask.swap") in ("absent", "masked"), "foreign mask staging entry")
    search = []
    if any(record["local"] == "absent" for record in originals.values()):
        search = [Path(p) for p in command(SYSTEMCTL, "show", "--property=UnitPath", "--value").split()]
        require(system in search and all(p.is_absolute() for p in search), "unknown systemd unit search path")
    for unit, saved in originals.items():
        source = saved["local"]
        if source == "absent":
            # While masked, FragmentPath cannot tell us what unmask would expose.
            for directory in search:
                other = directory / unit
                if directory != system and os.path.lexists(other):
                    require(saved["load"] == "loaded" and directory.resolve() == Path(saved["fragment"]).parent.resolve(),
                            f"unexpected underlying fragment: {unit}")
        if isinstance(source, dict):
            require(saved["fragment"] == str(system / unit) and saved["load"] == "loaded"
                    and saved["enabled"] in ("static", "disabled", "enabled")
                    and re.fullmatch("[0-9a-f]{64}", source["sha256"]), f"invalid local unit record: {unit}")
        elif saved["load"] == "loaded" and source == "absent":
            require(saved["fragment"] in (f"/usr/lib/systemd/system/{unit}", f"/lib/systemd/system/{unit}")
                    and isinstance(saved["vendor"], dict) and file_identity(Path(saved["fragment"])) == saved["vendor"],
                    f"vendor fragment changed: {unit}")
        else:
            require((source, saved["load"], saved["enabled"]) in (
                ("masked", "masked", "masked"), ("absent", "not-found", "")), f"invalid unit record: {unit}")
        local = file_identity(system / unit)
        backup = file_identity(state / (unit + ".original"))
        require(enablement_links(system, unit) == saved["links"], f"enablement changed: {unit}")
        require(local == saved["local"] or (allow_mask and local == "masked"), f"unit changed: {unit}")
        require(backup == "absent" or (isinstance(saved["local"], dict) and backup == saved["local"]),
                f"foreign recovery file: {unit}")
        if local == "masked" and isinstance(saved["local"], dict):
            require(backup == saved["local"], f"missing original unit: {unit}")


def set_unit(system, state, unit, original, install):
    path = system / unit
    local = file_identity(path)
    backup = state / (unit + ".original")
    if install and local != "masked":
        if isinstance(local, dict):
            if not backup.exists():
                os.link(path, backup, follow_symlinks=False)
                sync_dir(state)
            # Replace the local file atomically. systemctl mask refuses local
            # fragments; unlink-then-mask would leave a crash window.
            mask = state / "mask.swap"
            if not os.path.lexists(mask):
                mask.symlink_to("/dev/null")
            require(file_identity(mask) == "masked", "foreign mask staging entry")
            os.replace(mask, path)
        else:
            path.symlink_to("/dev/null")
    elif not install and original != "masked":
        if local == "masked" and original == "absent":
            path.unlink()
        elif isinstance(original, dict) and backup.exists():
            if local == "masked":
                os.replace(backup, path)
            else:
                backup.unlink()  # Interrupted after backing up, before masking.
    sync_dir(system)
    sync_dir(state)


def unlocked_sample(fd, inherited):
    """Read kernel state without contending with a live deploy/browser owner."""
    st = os.fstat(fd)
    identity = (os.major(st.st_dev), os.minor(st.st_dev), st.st_ino)
    held = Path(f"/proc/self/fdinfo/{fd}").read_text().splitlines()
    if inherited and any(line.startswith("lock:") and "FLOCK" in line and "WRITE" in line for line in held):
        return
    for line in Path("/proc/locks").read_text().splitlines():
        fields = line.split()
        if len(fields) >= 6 and fields[1] == "FLOCK":
            major, minor, ino = fields[5].split(":")
            require((int(major, 16), int(minor, 16), int(ino)) != identity, "owner lock is busy")


def filesystem_writable(fd):
    import array
    import fcntl

    require(not os.fstatvfs(fd).f_flag & os.ST_RDONLY, "read-only fence filesystem")
    # FS_IOC_GETFLAGS uses a native long in its ioctl encoding.
    flags = array.array("l", [0])
    fcntl.ioctl(fd, 0x80006601 | (flags.itemsize << 16), flags, True)
    require(not flags[0] & 0x30, "immutable or append-only fence path")


def mount_id(fd):
    return next(line for line in Path(f"/proc/self/fdinfo/{fd}").read_text().splitlines()
                if line.startswith("mnt_id:"))


def check_install_storage(system, state):
    # link/rename of a local unit needs a single writable mount, including
    # when an individual unit file or the recovery directory is a bind mount.
    with contextlib.ExitStack() as stack:
        def opened(path):
            fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
            stack.callback(os.close, fd)
            return fd

        mount = mount_id(opened(system))
        for target in (system, state, state / "manifest.json", state / "manifest.next",
                       state / "tmp-mode.next", *(system / unit for unit in UNITS),
                       *(state / (unit + ".original") for unit in UNITS)):
            if not os.path.lexists(target):
                continue
            if target.parent == system and target.name in UNITS and target.is_symlink():
                require(os.readlink(target) == "/dev/null", f"unexpected unit symlink: {target.name}")
                continue
            fd = opened(target)
            require(mount_id(fd) == mount, f"separate mount prevents atomic fence: {target.name}")
            filesystem_writable(fd)
            if target.suffix == ".next":
                st = os.fstat(fd)
                require(stat.S_ISREG(st.st_mode) and st.st_uid == ADMIN_UID and st.st_nlink == 1
                        and not st.st_mode & 0o077, "unsafe manifest staging entry")
            if target in (system, state) or target.suffix == ".next":
                require(os.access(target, os.W_OK, effective_ids=True), "fence storage not writable")


def lock_ancestry(path, checkout_uid):
    """Untrusted accounts must not be able to rename an ancestor of the lock."""
    import grp
    import pwd

    trusted = {ADMIN_UID, checkout_uid}
    child = path
    for parent in path.parents:
        info = parent.lstat()
        require(stat.S_ISDIR(info.st_mode) and info.st_uid in trusted, "untrusted lock ancestor")
        if not (info.st_mode & stat.S_ISVTX and child.lstat().st_uid in trusted):
            require(not info.st_mode & 0o002, "world-writable lock ancestor")
            if info.st_mode & 0o020:
                require("system.posix_acl_access" not in os.listxattr(parent), "unverified lock ancestor ACL")
                group = grp.getgrgid(info.st_gid)
                members = {p.pw_uid for p in pwd.getpwall() if p.pw_gid == info.st_gid}
                members.update(pwd.getpwnam(n).pw_uid for n in group.gr_mem)
                require(members <= trusted, "lock ancestor writable by an untrusted group")
        child = parent


def restore_tmp_mode(state, record, directory, identity):
    """Only undo chmod on the recorded directory, even if the lock name was lost."""
    st = os.fstat(directory)
    parent = Path(identity["project_root"]) / "tmp"
    require(isinstance(record, dict) and record.get("identity") == identity
            and record.get("directory") == [st.st_dev, st.st_ino]
            and os.path.samestat(st, parent.lstat()) and record.get("uid") == st.st_uid
            and record.get("gid") == st.st_gid and record.get("mode") == 0o777
            and stat.S_IMODE(st.st_mode) in (0o777, 0o555)
            and "system.posix_acl_access" not in os.listxattr(directory),
            "tmp-mode recovery identity or metadata differs")
    if stat.S_IMODE(st.st_mode) != record["mode"]:
        os.fchmod(directory, record["mode"])
    os.fsync(directory)
    require(stat.S_IMODE(os.fstat(directory).st_mode) == record["mode"], "tmp mode restore failed")
    (state / "tmp-mode.json").unlink()
    sync_dir(state)


@contextlib.contextmanager
def owner_locks(root, *, operation, machine, expected=None, system=SYSTEM):
    """admit opens read-only. Mutations hold both project flocks throughout."""
    import fcntl

    require(operation in ("admit", "install", "release", "restore-lock-mode"), "unknown lock operation")
    dry = operation == "admit"
    state = system / ".kstock-host-handoff"
    guard = state / "tmp-mode.json"
    identity = {"machine_id": machine, "project_root": str(root)}
    uid = root.stat().st_uid
    trusted_dir(system)
    if os.path.lexists(state):
        trusted_dir(state, private=True)
    with contextlib.ExitStack() as stack:
        # The trusted browser lock also serializes permission recovery.
        for runtime, path in ((False, BROWSER_LOCK), (True, root / "tmp/aws_runtime_recreation.lock")):
            parent = path.parent
            require(parent.resolve(strict=True) == parent, "unsafe lock directory")
            lock_ancestry(parent, uid)
            directory = os.open(parent, os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY)
            stack.callback(os.close, directory)
            info = os.fstat(directory)
            shared = runtime and stat.S_IMODE(info.st_mode) == 0o777 and info.st_uid == uid
            require(info.st_uid in ({ADMIN_UID, uid} if runtime else {ADMIN_UID})
                    and (shared or not info.st_mode & 0o022), "untrusted lock directory")
            if runtime and operation == "restore-lock-mode":
                require(os.path.lexists(guard), "no interrupted tmp mode window")
                restore_tmp_mode(state, read_record(guard), directory, identity)
                yield {}
                return
            if runtime:
                require(not os.path.lexists(guard), "interrupted tmp mode window: run restore-lock-mode")
            inherited = os.environ.get("KSTOCK_RUNTIME_RECREATION_LOCK_FD") if runtime else None
            if inherited is not None:
                require(inherited.isascii() and inherited.isdigit(), "invalid inherited runtime lock")
                fd = os.dup(int(inherited))
            else:
                # Never synthesize a lock identity during admission or in shared tmp.
                flags = os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW
                try:
                    fd = os.open(path.name, flags, dir_fd=directory)
                except FileNotFoundError:
                    require(not shared and operation != "restore-lock-mode", "missing authenticated owner lock")
                    filesystem_writable(directory)
                    require(os.access(parent, os.W_OK, effective_ids=True), "lock directory not writable")
                    if dry:
                        if runtime:
                            require(expected is None, "admitted runtime lock is missing")
                            yield dict(runtime_lock_id=None, shared_tmp=False)
                            return
                        continue
                    containers(root)
                    fd = os.open(path.name, flags | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=directory)
                    if runtime:
                        os.fchown(fd, uid, -1)
            stack.callback(os.close, fd)
            lock = os.fstat(fd)
            require(os.path.samestat(lock, path.lstat()) and stat.S_ISREG(lock.st_mode) and lock.st_nlink == 1
                    and (lock.st_uid == uid if shared else lock.st_uid in ({ADMIN_UID, uid} if runtime else {ADMIN_UID}))
                    and not lock.st_mode & 0o002, "unsafe owner lock")
            if dry:
                unlocked_sample(fd, inherited is not None)
            else:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            require(os.path.samestat(lock, path.lstat()) and os.path.samestat(info, parent.lstat()),
                    "owner lock path changed")

        lock_id = f"{info.st_dev}:{info.st_ino}:{lock.st_dev}:{lock.st_ino}"
        require(expected in (None, lock_id), "admitted runtime lock identity changed")
        if shared:
            filesystem_writable(directory)
            require("system.posix_acl_access" not in os.listxattr(directory), "shared tmp has an extended access ACL")
            caps = int(next(v.split()[1] for v in Path("/proc/self/status").read_text().splitlines()
                            if v.startswith("CapEff:")), 16)
            require(os.geteuid() == info.st_uid or caps & (1 << 3), "missing CAP_FOWNER for shared tmp")
        report = dict(runtime_lock_id=lock_id, shared_tmp=shared)
        if dry or not shared:
            yield report
            return
        require(expected == lock_id or inherited is not None, "supply --runtime-lock-id from admit")
        require(operation in ("install", "release") and quiescent(unit_states(), containers(root)),
                "shared tmp requires already-quiescent owners")
        if not state.exists():
            state.mkdir(mode=0o700)
            sync_dir(system)
        record = dict(identity=identity, directory=[info.st_dev, info.st_ino],
                      uid=info.st_uid, gid=info.st_gid, mode=0o777)
        current = os.fstat(directory)
        require((current.st_mode, current.st_uid, current.st_gid) == (info.st_mode, info.st_uid, info.st_gid)
                and os.path.samestat(info, parent.lstat()) and os.path.samestat(lock, path.lstat())
                and "system.posix_acl_access" not in os.listxattr(directory), "shared tmp changed before protection")
        save(state, record, "tmp-mode")  # fsynced before changing the directory inode
        try:
            os.fchmod(directory, 0o555)
            os.fsync(directory)
            require(stat.S_IMODE(os.fstat(directory).st_mode) == 0o555
                    and os.path.samestat(info, parent.lstat()) and os.path.samestat(lock, path.lstat())
                    and os.fstat(fd).st_nlink == 1, "shared tmp or lock changed before protection")
            yield report
        finally:
            restore_tmp_mode(state, record, directory, identity)


def quiescent(units, owners):
    return (all(s["ActiveState"] == "inactive" and s["Job"] in ("", "0") for s in units.values())
            and all(c["status"] in ("created", "exited") for c in owners.values()))


def transition(action, machine, root, system=SYSTEM):
    trusted_dir(system)
    state = system / ".kstock-host-handoff"
    manifest = load(state)
    units, owners = unit_states(), containers(root)
    identity = {"machine_id": machine, "project_root": str(root)}
    if manifest is not None:
        require(manifest["identity"] == identity and set(manifest["units"]) == set(UNITS)
                and manifest["phase"] in ("installing", "installed", "releasing", "released"),
                "restart manifest identity or phase differs")
    if action == "inspect":
        return dict(**identity, recorded_phase=manifest["phase"] if manifest else None,
                    quiescent=quiescent(units, owners), units=units, containers=owners)
    admission = action == "admit"
    require(admission or (action in ("install", "release") and quiescent(units, owners)),
            "all owned units, queued jobs and containers must already be quiescent")
    install = action in ("admit", "install")
    # All static install constraints use the same code before and after stop.
    if install:
        check_install_storage(system, state)
    if install and (not manifest or manifest["phase"] == "released"):
        require(all(s["NeedDaemonReload"] == "no" for s in units.values()), "pending unit changes")
        originals = original_units(system, units, root)
        check_unit_files(system, state, originals, allow_mask=False)
        manifest = dict(identity=identity, phase="installing", units=originals,
                        owners={name: {"id": c["id"], "policy": c["policy"]} for name, c in owners.items()})
        if not admission:
            if not state.exists():
                state.mkdir(mode=0o700)
                sync_dir(system)
            save(state, manifest)  # All original settings durable before the first unit mutation.
    require(manifest is not None, "release requires an existing restart manifest")
    require(not (install and manifest["phase"] == "releasing"), "finish the interrupted release first")
    saved = manifest["owners"]
    require(owners.keys() == saved.keys(), "container membership changed since capture")
    for name, owner in owners.items():
        require(re.fullmatch(r"no|always|unless-stopped|on-failure(?::[1-9][0-9]*)?", saved[name]["policy"]),
                f"invalid captured restart policy: {name}")
        require(owner["id"] == saved[name]["id"] and owner["policy"] in ("no", saved[name]["policy"]),
                f"container replaced or restart policy changed: {name}")
    check_unit_files(system, state, manifest["units"], allow_mask=True)
    final_phase = "installed" if install else "released"
    finished = manifest["phase"] == final_phase
    if admission:
        if finished:
            require(quiescent(units, owners)
                    and all(s["LoadState"] == s["UnitFileState"] == "masked"
                            for s in units.values())
                    and all(c["policy"] == "no" for c in owners.values()), "installed fence has drifted")
        return dict(**identity, install_prerequisites="checked", quiescent=quiescent(units, owners))
    if not install and manifest["phase"] == "installed":
        require(all(units[u]["LoadState"] == units[u]["UnitFileState"] == "masked"
                    and file_identity(system / u) == "masked" for u in UNITS)
                and all(c["policy"] == "no" for c in owners.values()), "installed fence has drifted")
    if not install and not finished:
        manifest["phase"] = "releasing"
        save(state, manifest)
    if not finished:
        for unit in UNITS:
            set_unit(system, state, unit, manifest["units"][unit]["local"], install)
        command(SYSTEMCTL, "daemon-reload")
        for name, owner in owners.items():
            desired = "no" if install else saved[name]["policy"]
            if desired != owner["policy"]:
                command(*DOCKER, "container", "update", "--restart=" + desired, owner["id"])

    units, owners = unit_states(), containers(root)
    require(quiescent(units, owners) and owners.keys() == saved.keys(), "owner inventory changed")
    for name, owner in owners.items():
        require(owner["id"] == saved[name]["id"] and owner["policy"] == ("no" if install else saved[name]["policy"]),
                f"restart policy readback failed: {name}")
    for unit, current in units.items():
        old = manifest["units"][unit]
        expected = ("masked", "masked") if install else (old["load"], old["enabled"])
        # systemd may retain NeedDaemonReload=yes for an ignored drop-in beneath
        # an effective mask. The loaded mask and exact /dev/null link below are
        # authoritative for install; an unmasked release still requires reload.
        require((current["LoadState"], current["UnitFileState"]) == expected
                and (install or current["NeedDaemonReload"] == "no")
                and (install or current["FragmentPath"] == old["fragment"]), f"unit readback failed: {unit}")
        require(file_identity(system / unit) == ("masked" if install else old["local"]), f"file readback failed: {unit}")
    check_unit_files(system, state, manifest["units"], allow_mask=install)
    if not finished:
        manifest["phase"] = final_phase
        save(state, manifest)
    return dict(**identity, phase=manifest["phase"], manifest=str(state / "manifest.json"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", nargs="?", choices=("inspect", "admit", "install", "release", "restore-lock-mode"),
                        default="inspect")
    parser.add_argument("--runtime-lock-id", help="directory and lock identity reported by admit")
    parser.add_argument("--machine-id", help="expected /etc/machine-id (required for changes)")
    parser.add_argument("--project-root", type=Path, help="absolute Linux Compose checkout (required for changes)")
    args = parser.parse_args()
    require(sys.platform == "linux", "requires a local Linux systemd/Docker host")
    machine = Path("/etc/machine-id").read_text().strip()
    require(re.fullmatch("[0-9a-f]{32}", machine) and args.machine_id in (None, machine), "machine ID mismatch")
    root = args.project_root or Path(__file__).resolve().parents[1]
    compose = root / "compose.yaml"
    require(root.is_absolute() and root.resolve(strict=True) == root and not root.stat().st_mode & 0o002
            and not compose.is_symlink() and compose.is_file(),
            "expected a real absolute project checkout")
    if args.action == "inspect":
        result = transition("inspect", machine, root)
    else:
        require(os.geteuid() == 0 and args.machine_id and args.project_root, "supply root and both identities")
        with owner_locks(root, operation=args.action, machine=machine, expected=args.runtime_lock_id) as layout:
            if args.action == "restore-lock-mode":
                result = dict(machine_id=machine, project_root=str(root), tmp_mode="restored")
            else:
                result = transition(args.action, machine, root)
            if args.action == "admit":
                result.update(layout)
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    try:
        main()
    except (OSError, KeyError, TypeError, ValueError, subprocess.TimeoutExpired) as exc:
        raise SystemExit(str(exc))
