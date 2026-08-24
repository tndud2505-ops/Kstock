import os
import shlex
import shutil
import subprocess
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]


def _write_stub(path: Path, body: str) -> None:
    path.write_bytes(("#!/usr/bin/env bash\nset -u\n" + body).encode("utf-8"))
    path.chmod(0o755)


def _bash_path(path: Path) -> str:
    resolved = path.resolve()
    if os.name == "nt":
        drive = resolved.drive.rstrip(":").lower()
        remainder = resolved.as_posix()[2:]
        return f"/mnt/{drive}{remainder}"
    return str(resolved)


def _stubbed_installer_run(
    tmp_path: Path,
    *,
    dns_status: str = "unchanged",
    flock_exit: int = 0,
    fail_first_docker_restart: bool = False,
    inherited_fd: str | None = None,
) -> tuple[subprocess.CompletedProcess[str], list[str]]:
    bash = (
        str(Path(os.environ.get("SystemRoot", r"C:\Windows")) / "Sysnative" / "bash.exe")
        if os.name == "nt"
        else shutil.which("bash")
    )
    if not bash:
        pytest.skip("bash is unavailable")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log_path = tmp_path / "events.log"
    restart_count_path = tmp_path / "restart-count"
    _write_stub(bin_dir / "docker", "exit 0\n")
    _write_stub(bin_dir / "dockerd", "exit 0\n")
    _write_stub(
        bin_dir / "python3",
        'echo "python:$*" >> "$KSTOCK_TEST_LOG"\n'
        'if [[ "$*" == *"configure_aws_docker_dns.py"* '
        '&& "$*" != *"--restore-"* ]]; then\n'
        '  printf "%b\\n" "$KSTOCK_TEST_DNS_STATUS"\n'
        "fi\n",
    )
    _write_stub(
        bin_dir / "flock",
        'echo "flock:$*" >> "$KSTOCK_TEST_LOG"\n'
        'exit "${KSTOCK_TEST_FLOCK_EXIT:-0}"\n',
    )
    _write_stub(
        bin_dir / "sudo",
        'echo "sudo:$*" >> "$KSTOCK_TEST_LOG"\n'
        'if [[ "${1:-}" == "install" ]]; then exit 0; fi\n'
        'exec "$@"\n',
    )
    _write_stub(
        bin_dir / "systemctl",
        'echo "systemctl:$*" >> "$KSTOCK_TEST_LOG"\n'
        'if [[ "${1:-}" == "enable" ]]; then echo "systemctl:$*"; fi\n'
        'if [[ "${1:-}" == "restart" && "${2:-}" == "docker" ]]; then\n'
        '  count=0; [[ -f "$KSTOCK_TEST_RESTART_COUNT" ]] '
        '&& count="$(<"$KSTOCK_TEST_RESTART_COUNT")"\n'
        '  count=$((count + 1)); echo "$count" > "$KSTOCK_TEST_RESTART_COUNT"\n'
        '  if [[ "${KSTOCK_TEST_FAIL_FIRST_RESTART:-0}" == "1" '
        '&& "$count" == "1" ]]; then exit 1; fi\n'
        "fi\n"
        'if [[ "${1:-}" == "is-active" ]]; then echo active; fi\n'
        'if [[ "${1:-}" == "is-enabled" ]]; then echo enabled; fi\n'
        "exit 0\n",
    )
    shell_env = {
        "PATH": (
            f"{_bash_path(bin_dir)}:/usr/local/sbin:/usr/local/bin:"
            "/usr/sbin:/usr/bin:/sbin:/bin"
        ),
        "KSTOCK_TEST_LOG": _bash_path(log_path),
        "KSTOCK_TEST_DNS_STATUS": dns_status,
        "KSTOCK_TEST_FLOCK_EXIT": str(flock_exit),
        "KSTOCK_TEST_RESTART_COUNT": _bash_path(restart_count_path),
        "KSTOCK_TEST_FAIL_FIRST_RESTART": (
            "1" if fail_first_docker_restart else "0"
        ),
        "KSTOCK_RUNTIME_ENV_FILE": _bash_path(tmp_path / "runtime.env"),
    }
    if inherited_fd is not None:
        shell_env["KSTOCK_RUNTIME_RECREATION_LOCK_FD"] = inherited_fd
    exports = "; ".join(
        f"export {key}={shlex.quote(value)}" for key, value in shell_env.items()
    )
    command = (
        f"{exports}; exec "
        f"{shlex.quote(_bash_path(ROOT / 'deployment' / 'install_kstock_service.sh'))}"
    )
    completed = subprocess.run(
        [bash, "-c", command],
        cwd=ROOT,
        env=os.environ.copy(),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=20,
        check=False,
    )
    events = log_path.read_text(encoding="utf-8").splitlines() if log_path.exists() else []
    return completed, events


def test_service_activation_reuses_verified_images_without_rebuilding() -> None:
    unit = (ROOT / "deployment" / "kstock-public-pipeline.service").read_text(
        encoding="utf-8"
    )
    installer = (ROOT / "deployment" / "install_kstock_service.sh").read_text(
        encoding="utf-8"
    )

    assert "docker compose up -d --no-build --wait" in unit
    assert "ExecStart=/usr/bin/flock -n " in unit
    assert "aws_runtime_recreation.lock" in unit
    assert "prebuild_image_tag_restore.required" in unit
    assert "aws_runtime_recreation.lock" in installer
    assert "compose up -d --no-build --wait" in installer
    assert 's|^ExecStartPre=.*|' not in installer
    assert "^ExecStartPre=.*manage_kiwoom_credentials.py.*" in installer
    assert "ExecStop=" not in unit
    assert "^ExecStop=.*" not in installer
    assert '--render-only' in installer
    assert "KSTOCK_RUNTIME_RECREATION_LOCK_FD" in installer
    assert "sudo systemctl enable kstock-public-pipeline" in installer
    assert "sudo systemctl reset-failed kstock-public-pipeline" in installer
    assert "sudo systemctl enable --now kstock-public-pipeline" in installer
    assert "activation=deferred_by_deploy_lock" in installer
    assert "compose up -d --build --wait" not in unit
    assert "compose up -d --build --wait" not in installer


def test_installer_allows_only_enabled_inactive_state_while_deploy_owns_runtime() -> None:
    installer = (ROOT / "deployment" / "install_kstock_service.sh").read_text(
        encoding="utf-8"
    )

    assert 'SYSTEMD_STATE="$(sudo systemctl is-active kstock-public-pipeline || true)"' in installer
    assert 'SYSTEMD_ENABLED="$(sudo systemctl is-enabled kstock-public-pipeline || true)"' in installer
    assert '[[ "$SYSTEMD_ENABLED" != "enabled" ]]' in installer
    assert '"$SYSTEMD_STATE" != "active" && "$SYSTEMD_STATE" != "inactive"' in installer
    assert "activation=deferred_by_deploy_lock" in installer


def test_installer_still_requires_active_systemd_outside_deploy_lock() -> None:
    installer = (ROOT / "deployment" / "install_kstock_service.sh").read_text(
        encoding="utf-8"
    )

    assert 'if [[ "$SYSTEMD_STATE" != "active" ]]; then' in installer
    assert 'echo "systemd=$SYSTEMD_STATE" >&2' in installer
    assert "exit 1" in installer


def test_installer_configures_and_validates_docker_dns_before_activation() -> None:
    installer = (ROOT / "deployment" / "install_kstock_service.sh").read_text(
        encoding="utf-8"
    )

    assert "scripts/configure_aws_docker_dns.py" in installer
    assert 'KSTOCK_DOCKER_DNS_PRIMARY:-169.254.169.253' in installer
    assert 'KSTOCK_DOCKER_DNS_SECONDARY:-' in installer
    assert '--config-path /etc/docker/daemon.json' in installer
    assert '--validator "$DOCKERD_BIN"' in installer
    assert 'case "$DOCKER_DNS_STATUS" in' in installer
    assert "sudo systemctl restart docker" in installer
    assert 'changed-with-backup)' in installer
    assert 'changed-new)' in installer
    assert 'unchanged)' in installer


def test_installer_acquires_lock_before_dns_and_hands_off_after_unit_install(
    tmp_path: Path,
) -> None:
    completed, events = _stubbed_installer_run(
        tmp_path,
        dns_status="changed-with-backup\t/tmp/daemon.json.original.bak",
    )

    assert completed.returncode == 0, completed.stderr
    lock_index = next(i for i, value in enumerate(events) if value.startswith("flock:"))
    dns_index = next(
        i
        for i, value in enumerate(events)
        if "configure_aws_docker_dns.py" in value and "--restore-" not in value
    )
    restart_index = events.index("systemctl:restart docker")
    install_index = next(i for i, value in enumerate(events) if value.startswith("sudo:install "))
    assert lock_index < dns_index < restart_index < install_index
    assert "runtime_lock=handoff_to_systemd" in completed.stdout
    assert completed.stdout.index("runtime_lock=handoff_to_systemd") < completed.stdout.index(
        "systemctl:enable --now kstock-public-pipeline"
    )


def test_lock_collision_blocks_dns_mutation_and_restart(tmp_path: Path) -> None:
    completed, events = _stubbed_installer_run(tmp_path, flock_exit=1)

    assert completed.returncode != 0
    assert any(value.startswith("flock:") for value in events), completed.stderr
    assert not any("configure_aws_docker_dns.py" in value for value in events)
    assert "systemctl:restart docker" not in events


def test_restart_failure_restores_backup_restarts_old_daemon_then_fails(
    tmp_path: Path,
) -> None:
    completed, events = _stubbed_installer_run(
        tmp_path,
        dns_status="changed-with-backup\t/tmp/daemon.json.original.bak",
        fail_first_docker_restart=True,
    )

    assert completed.returncode != 0
    restart_indexes = [
        i for i, value in enumerate(events) if value == "systemctl:restart docker"
    ]
    restore_index = next(
        i for i, value in enumerate(events) if "--restore-backup" in value
    )
    assert len(restart_indexes) == 2
    assert restart_indexes[0] < restore_index < restart_indexes[1]
    assert not any(value.startswith("sudo:install ") for value in events)


def test_restart_failure_after_new_config_deletes_it_before_old_daemon_restart(
    tmp_path: Path,
) -> None:
    completed, events = _stubbed_installer_run(
        tmp_path,
        dns_status="changed-new",
        fail_first_docker_restart=True,
    )

    assert completed.returncode != 0
    restart_indexes = [
        i for i, value in enumerate(events) if value == "systemctl:restart docker"
    ]
    restore_index = next(
        i for i, value in enumerate(events) if "--restore-created" in value
    )
    assert len(restart_indexes) == 2
    assert restart_indexes[0] < restore_index < restart_indexes[1]


def test_invalid_inherited_lock_is_rejected_before_dns_mutation(tmp_path: Path) -> None:
    completed, events = _stubbed_installer_run(tmp_path, inherited_fd="99999")

    assert completed.returncode != 0
    assert "inherited runtime recreation lock is invalid" in completed.stderr
    assert not any("configure_aws_docker_dns.py" in value for value in events)
