from __future__ import annotations

import io
import json
import tarfile
from pathlib import Path

from scripts import run_aws_release_handoff as handoff


def test_local_precompute_uses_network_none_and_no_credentials(tmp_path: Path) -> None:
    command = handoff.docker_precompute_command(
        image="kstock-precompute:" + "a" * 12,
        project_root=tmp_path,
        input_root=tmp_path / "input",
        output_root=tmp_path / "output",
        target_commit="a" * 40,
    )

    assert command[:3] == ["docker", "run", "--rm"]
    assert command[command.index("--network") + 1] == "none"
    rendered = " ".join(command)
    assert "KIWOM_REST_APP_KEY" not in rendered
    assert "KIWOM_REST_APP_SECRET" not in rendered
    assert "CLOUDFLARE_API_TOKEN" not in rendered
    assert "KIWOM_REST_LIVE_ORDERS=0" in rendered
    assert "KIWOM_GATEWAY_ENABLE_LIVE_ORDERS=0" in rendered
    assert "KIWOM_REST_TRADING_LIVE_ORDERS=0" in rendered


def test_remote_publish_is_partial_hash_verified_and_receipt_last() -> None:
    commands = handoff.remote_publish_commands(
        remote_project_root="/home/ubuntu/Kstock",
        target_commit="a" * 40,
        package_id="b" * 64,
        archive_sha256="c" * 64,
        receipt_sha256="d" * 64,
    )
    rendered = "\n".join(" ".join(row) for row in commands)

    assert ".partial" in rendered
    assert "hashlib" in rendered
    assert rendered.index("feature-tape.tar") < rendered.rindex("transfer-receipt.json")
    assert "os.link" in rendered


def test_source_handoff_command_preserves_existing_server_contract() -> None:
    command = handoff.remote_source_handoff_command(
        remote_project_root="/home/ubuntu/Kstock",
        bundle_path="/tmp/kstock-aaaaaaaa.bundle",
        target_ref="refs/heads/codex/example",
        mode="stage-only",
        target_commit="a" * 40,
        extra_options=["--allow-degraded-public-scheduler"],
    )

    assert command == [
        "/home/ubuntu/Kstock/scripts/run_aws_source_handoff.sh",
        "/tmp/kstock-aaaaaaaa.bundle",
        "refs/heads/codex/example",
        "stage-only",
        "--expected-target-commit=" + "a" * 40,
        "--allow-degraded-public-scheduler",
    ]


def test_windows_openssh_fallback_supports_32bit_python(
    monkeypatch,
    tmp_path: Path,
) -> None:
    openssh = tmp_path / "Sysnative" / "OpenSSH"
    openssh.mkdir(parents=True)
    ssh = openssh / "ssh.exe"
    scp = openssh / "scp.exe"
    ssh.write_text("", encoding="utf-8")
    scp.write_text("", encoding="utf-8")

    monkeypatch.setattr(handoff.shutil, "which", lambda _name: None)
    monkeypatch.setattr(handoff.os, "name", "nt")
    monkeypatch.setenv("SystemRoot", str(tmp_path))

    assert handoff._openssh_tool("ssh") == str(ssh)
    assert handoff._openssh_tool("scp") == str(scp)


def test_remote_preflight_command_is_read_only() -> None:
    command = handoff.remote_preflight_command("/home/ubuntu/Kstock")
    rendered = " ".join(command)

    assert command[:2] == ["bash", "-lc"]
    assert "test -f scripts/run_aws_source_handoff.sh" in rendered
    assert "test -f scripts/run_aws_deploy_harness.sh" in rendered
    assert "test -f deployment/install_kstock_service.sh" in rendered
    assert "test -f kiwoom.rest.execution.allowlist.env" in rendered
    assert "runtime.env" in rendered
    assert "command -v flock" in rendered
    assert "docker compose version" in rendered
    assert "docker compose up" not in rendered
    assert "docker compose run" not in rendered
    assert "scp" not in rendered


def test_remote_input_seal_runs_inside_dependency_complete_container() -> None:
    command = handoff.remote_input_seal_command(
        remote_project_root="/home/ubuntu/Kstock",
        remote_output_name="kstock-feature-input-abcdef123456",
    )
    rendered = " ".join(command)

    assert command[:2] == ["sh", "-lc"]
    assert "docker exec" in rendered
    assert "com.docker.compose.service=morning-pipeline" in rendered
    assert "verify_public_scan_snapshot_release" in rendered
    assert "/app/scripts/public_feature_tape_handoff.py seal-input" in rendered
    assert '--scan-snapshot "$scan_snapshot"' in rendered
    assert "/app/tmp/kstock-feature-input-abcdef123456" in rendered
    assert "python3 /home/ubuntu/Kstock/scripts/public_feature_tape_handoff.py" not in rendered


def test_target_build_context_comes_only_from_exact_commit_archive(
    monkeypatch,
    tmp_path: Path,
) -> None:
    project = tmp_path / "project"
    project.mkdir()
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    commands: list[list[str]] = []

    def fake_run(command, **kwargs):
        commands.append(list(command))
        archive = Path(command[command.index("--output") + 1])
        with tarfile.open(archive, mode="w") as handle:
            for name, content in (
                ("Dockerfile", b"FROM python:3.13-slim\n"),
                ("scripts/exact.py", b"VALUE = 'sealed'\n"),
            ):
                member = tarfile.TarInfo(name)
                member.size = len(content)
                member.mode = 0o755 if name.endswith(".py") else 0o644
                handle.addfile(member, io.BytesIO(content))
        return type("Result", (), {"stdout": "", "stderr": "", "returncode": 0})()

    monkeypatch.setattr(handoff, "_run", fake_run)
    context = handoff.materialize_target_build_context(
        project_root=project,
        target_commit="a" * 40,
        output_root=workspace,
    )

    assert commands == [[
        "git",
        "archive",
        "--format=tar",
        "--output",
        str(workspace / "target-source.tar"),
        "a" * 40,
    ]]
    assert (context / "Dockerfile").read_text(encoding="utf-8").startswith("FROM")
    assert (context / "scripts" / "exact.py").read_text(encoding="utf-8") == "VALUE = 'sealed'\n"
    assert not (workspace / "target-source.tar").exists()


def test_preflight_only_does_not_prepare_bundle_or_invoke_handoff(
    monkeypatch,
    tmp_path: Path,
) -> None:
    events: list[tuple[list[str], int | None]] = []
    key = tmp_path / "key.pem"
    key.write_text("test", encoding="utf-8")

    def fail_if_called(**_kwargs):
        raise AssertionError("preflight-only must not upload or invoke handoff")

    def fake_remote(tokens, **kwargs):
        events.append((list(tokens), kwargs.get("connect_timeout_seconds")))
        return type(
            "Result",
            (),
            {"stdout": "remote_head=" + "b" * 40 + "\n", "stderr": "", "returncode": 0},
        )()

    monkeypatch.setattr(handoff, "_resolve_target_commit", lambda *args, **kwargs: "a" * 40)
    monkeypatch.setattr(handoff, "_remote", fake_remote)
    monkeypatch.setattr(handoff, "prepare_precomputed_transfer", fail_if_called)
    monkeypatch.setattr(handoff, "prepare_git_bundle", fail_if_called)
    monkeypatch.setattr(handoff, "upload_and_verify_git_bundle", fail_if_called)
    monkeypatch.setattr(handoff, "invoke_remote_source_handoff", fail_if_called)

    result = handoff.run_release_handoff_preflight(
        project_root=tmp_path,
        ssh_host="ubuntu@example.invalid",
        ssh_key=key,
        remote_project_root="/home/ubuntu/Kstock",
        target_ref="refs/heads/main",
        mode="stage-only",
        ssh_connect_timeout_seconds=7,
    )

    assert result["ok"] is True
    assert result["target_commit"] == "a" * 40
    assert result["source_handoff_invoked"] is False
    assert result["remote_preflight"] == "ok"
    assert events == [(handoff.remote_preflight_command("/home/ubuntu/Kstock"), 7)]


def test_precompute_failure_still_invokes_source_handoff(monkeypatch, tmp_path: Path) -> None:
    events: list[str] = []
    key = tmp_path / "key.pem"
    key.write_text("test", encoding="utf-8")

    monkeypatch.setattr(
        handoff,
        "prepare_precomputed_transfer",
        lambda **kwargs: (_ for _ in ()).throw(RuntimeError("precompute unavailable")),
    )
    monkeypatch.setattr(handoff, "prepare_git_bundle", lambda **kwargs: tmp_path / "code.bundle")
    monkeypatch.setattr(handoff, "_resolve_target_commit", lambda *args, **kwargs: "a" * 40)
    monkeypatch.setattr(handoff, "upload_and_verify_git_bundle", lambda **kwargs: events.append("bundle"))
    monkeypatch.setattr(handoff, "invoke_remote_source_handoff", lambda **kwargs: events.append("handoff"))

    result = handoff.run_release_handoff(
        project_root=tmp_path,
        ssh_host="ubuntu@example.invalid",
        ssh_key=key,
        remote_project_root="/home/ubuntu/Kstock",
        target_ref="refs/heads/codex/example",
        mode="stage-only",
        extra_options=[],
    )

    assert events == ["bundle", "handoff"]
    assert result["precompute_status"] == "server_compute_fallback"
    assert result["source_handoff_invoked"] is True


def test_preflight_cli_failure_is_bounded_json(
    monkeypatch,
    tmp_path: Path,
    capsys,
) -> None:
    key = tmp_path / "key.pem"
    key.write_text("test", encoding="utf-8")

    def fail_preflight(**_kwargs):
        raise RuntimeError("ssh timeout")

    monkeypatch.setattr(handoff, "run_release_handoff_preflight", fail_preflight)

    exit_code = handoff.main(
        [
            "--ssh-host",
            "ubuntu@example.invalid",
            "--ssh-key",
            str(key),
            "--target-ref",
            "refs/heads/main",
            "--mode",
            "stage-only",
            "--preflight-only",
        ]
    )

    payload = json.loads(capsys.readouterr().out)
    assert exit_code == 1
    assert payload == {
        "ok": False,
        "error": "ssh timeout",
        "preflight_only": True,
        "source_handoff_invoked": False,
    }
