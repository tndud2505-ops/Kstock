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
    assert "compose up -d --no-build --wait" in installer
    assert "compose up -d --build --wait" not in unit
    assert "compose up -d --build --wait" not in installer


def test_installer_fails_when_systemd_does_not_become_active() -> None:
    installer = (ROOT / "deployment" / "install_kstock_service.sh").read_text(
        encoding="utf-8"
    )

    assert 'SYSTEMD_STATE="$(sudo systemctl is-active kstock-public-pipeline)"' in installer
    assert 'if [[ "$SYSTEMD_STATE" != "active" ]]; then' in installer
    assert 'echo "systemd=$SYSTEMD_STATE" >&2' in installer
    assert "exit 1" in installer
