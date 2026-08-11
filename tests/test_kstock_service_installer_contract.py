from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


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
