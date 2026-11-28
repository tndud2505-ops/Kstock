from __future__ import annotations

import json
import hashlib
import os
import subprocess
import sys
import pytest
from pathlib import Path

import pytest

from scripts import run_aws_release_handoff as handoff


def test_reused_installed_profile_skips_session_expiry_and_refuses_changed_scoring(monkeypatch, tmp_path):
    from scripts import generate_candidate_score_deployment_profile as generator
    from shared.analysis.chart_factors import scoring_identity
    from tests.test_candidate_score_deployment_profile import _decision_scan, _proposal, GENERATED_AT
    monkeypatch.setattr(generator, "request_local_gpt_proposal", lambda context:
                        {**_proposal(), "generator_model": "gpt-test"})
    installed = generator.generate_deployment_profile(_decision_scan(), source_commit="a" * 40, now=GENERATED_AT)
    target = "b" * 40
    published = []
    monkeypatch.setattr(handoff, "_require_exact_clean_target", lambda root, commit: None)
    monkeypatch.setattr(handoff, "_public_api_reader", lambda host, key: ("a" * 12, "sha256:" + "b" * 64))
    monkeypatch.setattr(handoff, "_remote", lambda *a, **kw: subprocess.CompletedProcess([], 0, json.dumps(installed), ""))
    monkeypatch.setattr(handoff, "_publish_deployment_profile",
                        lambda sealed, **kw: published.append(sealed) or "/tmp/inbox/profile.json")
    monkeypatch.setattr(handoff, "_calculation_identity_at", lambda root, commit: scoring_identity())
    record = handoff.prepare_reused_deployment_profile(
        project_root=tmp_path, workspace=tmp_path, target_commit=target,
        ssh_host="ubuntu@example.invalid", ssh_key=tmp_path / "k", remote_project_root="/home/ubuntu/Kstock")
    assert record["reused_installed_profile"] is True
    assert record["profile_fingerprint"] == installed["profile_fingerprint"]
    assert record["reviewed_source_commit"] == "a" * 40
    assert published == [installed]
    monkeypatch.setattr(handoff, "_calculation_identity_at", lambda root, commit: "c" * 64)
    with pytest.raises(RuntimeError, match="prepare normally"):
        handoff.prepare_reused_deployment_profile(
            project_root=tmp_path, workspace=tmp_path, target_commit=target,
            ssh_host="ubuntu@example.invalid", ssh_key=tmp_path / "k", remote_project_root="/home/ubuntu/Kstock")

    # The reused record has an old reference date and no preparation session,
    # yet the prepared receipt still executes once with unchanged identity.
    key = tmp_path / "key.pem"
    key.write_text("test")
    events = []
    monkeypatch.setattr(handoff, "_resolve_target_commit", lambda *a: target)
    monkeypatch.setattr(handoff, "prepare_deployment_holdings_goal_receipt", lambda **kw: {"status": "ok"})
    def reused(**kw):
        (kw["workspace"] / "candidate-score-profile.json").write_text("sealed test profile")
        return {"remote_path": "/tmp/profile.json", "reference_trading_date": "2000-01-01",
                "reused_installed_profile": True}
    monkeypatch.setattr(handoff, "prepare_reused_deployment_profile", reused)
    monkeypatch.setattr(handoff, "prepare_local_deployment_profile",
                        lambda **kw: pytest.fail("normal GPT preparation must not run"))
    def bundle(**kw):
        path = kw["output_root"] / "code.bundle"
        path.write_bytes(b"sealed test bundle")
        return path
    monkeypatch.setattr(handoff, "prepare_git_bundle", bundle)
    monkeypatch.setattr(handoff, "upload_and_verify_git_bundle", lambda **kw: "/tmp/kstock-"+"a"*12+"-"+"b"*64+".bundle")
    monkeypatch.setattr(handoff, "prepare_source_handoff_script", lambda **kw: {"remote_path": "/tmp/script.sh", "sha256": "b"*64})
    monkeypatch.setattr(handoff, "invoke_remote_source_handoff", lambda **kw: events.append(kw))
    monkeypatch.setattr(handoff, "remove_remote_git_bundle", lambda *a, **kw: None)
    with pytest.raises(ValueError, match="exclusive"):
        handoff.run_release_handoff(project_root=tmp_path, ssh_host="ubuntu@example.invalid", ssh_key=key,
            remote_project_root="/home/ubuntu/Kstock", target_ref="refs/heads/main", mode="full",
            extra_options=[], retain_candidate_weights=True, reuse_installed_profile=True,
            prepared_dir=tmp_path / "unused")
    result = handoff.run_release_handoff(project_root=tmp_path, ssh_host="ubuntu@example.invalid", ssh_key=key,
        remote_project_root="/home/ubuntu/Kstock", target_ref="refs/heads/main", mode="full",
        extra_options=[], reuse_installed_profile=True, prepared_dir=tmp_path / "prepared")
    assert not events
    executed = handoff.execute_prepared_handoff(Path(result["prepared_receipt"]), result["prepared_sha256"])
    assert executed["source_handoff_invoked"] is True
    assert len(events) == 1


def test_prepare_and_operator_execution_preserve_identity_and_never_activate_during_prepare(monkeypatch, tmp_path):
    from scripts.market_data_lifecycle import KST, latest_completed_session_date
    from datetime import datetime
    key = tmp_path / "key.pem"
    key.write_text("test")
    target = "a" * 40
    session = latest_completed_session_date(datetime.now(KST))
    events = []
    monkeypatch.setattr(handoff, "_resolve_target_commit", lambda *a: target)
    monkeypatch.setattr(handoff, "prepare_deployment_holdings_goal_receipt", lambda **kw: {"status": "ok"})

    def profile(**kw):
        (kw["workspace"] / "candidate-score-profile.json").write_text("sealed test profile")
        return {"remote_path": "/tmp/profile.json", "reference_trading_date": "2000-01-01",
                "preparation_session": session}

    def bundle(**kw):
        path = kw["output_root"] / "code.bundle"
        path.write_bytes(b"sealed test bundle")
        return path

    monkeypatch.setattr(handoff, "prepare_local_deployment_profile", profile)
    monkeypatch.setattr(handoff, "prepare_git_bundle", bundle)
    monkeypatch.setattr(handoff, "upload_and_verify_git_bundle", lambda **kw: "/tmp/kstock-"+"a"*12+"-"+"b"*64+".bundle")
    monkeypatch.setattr(handoff, "prepare_source_handoff_script", lambda **kw: {"remote_path": "/tmp/script.sh", "sha256": "b"*64})
    monkeypatch.setattr(handoff, "invoke_remote_source_handoff", lambda **kw: events.append(kw))
    cleanups = []
    monkeypatch.setattr(handoff, "remove_remote_git_bundle", lambda *a, **kw: cleanups.append(a))
    result = handoff.run_release_handoff(project_root=tmp_path, ssh_host="ubuntu@example.invalid",
        ssh_key=key, remote_project_root="/home/ubuntu/Kstock", target_ref="refs/heads/main",
        mode="full", extra_options=[], prepared_dir=tmp_path / "prepared")
    assert not events
    assert not cleanups
    assert result["source_handoff_invoked"] is False
    receipt = Path(result["prepared_receipt"])
    original = receipt.read_bytes()
    with pytest.raises(ValueError, match="sha256"):
        handoff.execute_prepared_handoff(receipt, "0"*64)
    manifest = json.loads(original)
    manifest["deployment_profile"]["preparation_session"] = "2000-01-01"
    receipt.write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match="expired"):
        handoff.execute_prepared_handoff(receipt, handoff._sha256_file(receipt))
    receipt.write_bytes(original)
    (receipt.parent / "code.bundle").write_bytes(b"tampered")
    with pytest.raises(ValueError, match="artifact sha256"):
        handoff.execute_prepared_handoff(receipt, result["prepared_sha256"])
    (receipt.parent / "code.bundle").write_bytes(b"sealed test bundle")
    monkeypatch.setattr(handoff, "_resolve_target_commit", lambda *a: "c"*40)
    with pytest.raises(ValueError, match="source ref changed"):
        handoff.execute_prepared_handoff(receipt, result["prepared_sha256"])
    assert not events
    monkeypatch.setattr(handoff, "_resolve_target_commit", lambda *a: target)
    assert handoff.execute_prepared_handoff(receipt, result["prepared_sha256"])["source_handoff_invoked"] is True
    assert len(events) == 1
    assert events[0]["target_commit"] == target
    assert events[0]["handoff_script"]["sha256"] == "b"*64
    assert len(cleanups) == 1
    with pytest.raises(FileExistsError):
        handoff.execute_prepared_handoff(receipt, result["prepared_sha256"])
    assert len(events) == 1
    assert handoff.main(["--execute-prepared", str(receipt), "--prepared-sha256", result["prepared_sha256"],
                         "--ssh-host", "different.invalid"]) == 1


def test_failed_operator_invocation_records_uncertainty_and_prevents_retry(monkeypatch, tmp_path):
    receipt = tmp_path / "prepared-handoff.json"
    prepared = {"target_commit": "a" * 40, "ssh_host": "ubuntu@example.invalid",
                "ssh_key": "test.pem", "remote_project_root": "/home/ubuntu/Kstock",
                "remote_bundle": "/tmp/test.bundle", "target_ref": "refs/heads/main",
                "mode": "full", "extra_options": [], "handoff_script": {},
                "deployment_profile": {"remote_path": "/tmp/profile.json"}}
    monkeypatch.setattr(handoff, "validate_prepared_handoff", lambda *a: prepared)
    attempts = []

    def disconnected(**kwargs):
        attempts.append(kwargs)
        raise TimeoutError("transport disconnected; remote outcome unknown")

    monkeypatch.setattr(handoff, "invoke_remote_source_handoff", disconnected)
    with pytest.raises(TimeoutError):
        handoff.execute_prepared_handoff(receipt, "b" * 64)
    state = json.loads((tmp_path / "handoff-execution.json").read_text())
    assert state["status"] == "invocation_failed"
    assert state["remote_outcome"] == "requires_reconciliation"
    assert state["target_commit"] == prepared["target_commit"]
    assert state["prepared_sha256"] == "b" * 64
    assert state["error_type"] == "TimeoutError"
    with pytest.raises(FileExistsError):
        handoff.execute_prepared_handoff(receipt, "b" * 64)
    assert len(attempts) == 1


def test_source_upload_fixes_permissions_before_publication(tmp_path):
    partial, final = tmp_path / "upload.partial", tmp_path / "target.sh"
    partial.write_bytes(b"#!/bin/sh\nexit 0\n")
    digest = hashlib.sha256(partial.read_bytes()).hexdigest()
    if os.name == "nt":
        # Linux owns the permission contract; retain a bounded source assertion
        # here and exercise fchmod/mode semantics in the Linux deployment test.
        assert 'os.chmod(partial, 0o600' in handoff._REMOTE_PUBLISH_SCRIPT
        assert handoff._REMOTE_PUBLISH_SCRIPT.index('os.chmod(partial') < handoff._REMOTE_PUBLISH_SCRIPT.index('os.link(partial')
        return
    partial.chmod(0o666)
    subprocess.run([sys.executable, "-c", handoff._REMOTE_PUBLISH_SCRIPT,
                    str(partial), str(final), digest], check=True)
    assert final.stat().st_mode & 0o777 == 0o600
    assert final.read_bytes() == b"#!/bin/sh\nexit 0\n"
    assert not partial.exists()






def test_bundle_retries_use_content_addressed_immutable_uploads(monkeypatch, tmp_path):
    published = []
    pruned = []
    monkeypatch.setattr(handoff, "_publish_one_remote_file", lambda **kw: published.append(kw))
    monkeypatch.setattr(
        handoff,
        "prune_remote_stale_git_bundles",
        lambda **kw: pruned.append(kw),
    )
    bundle = tmp_path / "source.bundle"
    paths = []
    for content in (b"pack-one", b"pack-two", b"pack-one"):
        bundle.write_bytes(content)
        paths.append(handoff.upload_and_verify_git_bundle(
            bundle_path=bundle, target_commit="a" * 40,
            ssh_host="ubuntu@example.invalid", ssh_key=tmp_path / "key"))
        assert hashlib.sha256(content).hexdigest() in paths[-1]
        assert published[-1]["expected_sha256"] == hashlib.sha256(content).hexdigest()
    assert paths[0] != paths[1]
    assert paths[0] == paths[2]
    assert len(pruned) == 3


def test_remote_bundle_cleanup_is_exact_and_owned(monkeypatch, tmp_path):
    calls = []
    bundle = "/tmp/kstock-" + "a" * 12 + "-" + "b" * 64 + ".bundle"
    monkeypatch.setattr(
        handoff,
        "_remote",
        lambda tokens, **kwargs: calls.append((tokens, kwargs)),
    )
    handoff.remove_remote_git_bundle(
        bundle,
        ssh_host="ubuntu@example.invalid",
        ssh_key=tmp_path / "key",
    )
    assert calls[0][0][-1] == bundle
    with pytest.raises(ValueError, match="invalid"):
        handoff.remove_remote_git_bundle(
            "/tmp/unrelated.bundle",
            ssh_host="ubuntu@example.invalid",
            ssh_key=tmp_path / "key",
        )


def test_source_handoff_command_preserves_existing_server_contract(monkeypatch, tmp_path) -> None:
    calls = []
    monkeypatch.setattr(handoff, "_remote", lambda command, **kwargs: calls.append((command, kwargs["timeout"])))
    target = dict(
        ssh_host="ubuntu@example.invalid",
        ssh_key=tmp_path / "key",
        remote_project_root="/home/ubuntu/Kstock",
        bundle_path="/tmp/kstock-aaaaaaaa.bundle",
        target_ref="refs/heads/codex/example",
        target_commit="a" * 40,
    )
    handoff.invoke_remote_source_handoff(**target, mode="stage-only", extra_options=["--allow-degraded-public-scheduler"])
    command, timeout = calls[-1]
    assert timeout is not None and timeout > 0
    assert command == [
        "/home/ubuntu/Kstock/scripts/run_aws_source_handoff.sh",
        "/tmp/kstock-aaaaaaaa.bundle",
        "refs/heads/codex/example",
        "stage-only",
        "--expected-target-commit=" + "a" * 40,
        "--allow-degraded-public-scheduler",
    ]
    handoff.invoke_remote_source_handoff(**target, mode="full", extra_options=["--refresh-public-data"])
    command, timeout = calls[-1]
    assert command[-1] == "--refresh-public-data"
    assert timeout is None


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
    monkeypatch.setattr(handoff, "prepare_local_deployment_profile", fail_if_called)
    monkeypatch.setattr(
        handoff, "prepare_deployment_holdings_goal_receipt", fail_if_called
    )
    monkeypatch.setattr(handoff, "prepare_source_handoff_script", fail_if_called)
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


def test_removed_public_precompute_still_invokes_source_handoff(monkeypatch, tmp_path: Path) -> None:
    events: list[str] = []
    key = tmp_path / "key.pem"
    key.write_text("test", encoding="utf-8")

    monkeypatch.setattr(handoff, "prepare_git_bundle", lambda **kwargs: tmp_path / "code.bundle")
    monkeypatch.setattr(handoff, "_resolve_target_commit", lambda *args, **kwargs: "a" * 40)
    monkeypatch.setattr(
        handoff,
        "prepare_deployment_holdings_goal_receipt",
        lambda **kwargs: (
            events.append("holdings-goal-check")
            or {
                "status": "ok",
                "deployment_admission": "pass",
            }
        ),
    )
    monkeypatch.setattr(handoff, "prepare_local_deployment_profile", lambda **kwargs: (
        events.append("local-gpt-seal") or {"remote_path": "/tmp/sealed-profile.json"}
    ))
    monkeypatch.setattr(
        handoff,
        "upload_and_verify_git_bundle",
        lambda **kwargs: events.append("bundle")
        or ("/tmp/kstock-" + "a" * 12 + "-" + "b" * 64 + ".bundle"),
    )
    monkeypatch.setattr(handoff, "prepare_source_handoff_script", lambda **kwargs: (
        events.append("target-parent") or {"remote_path": "/tmp/parent.sh", "sha256": "b" * 64}
    ))
    monkeypatch.setattr(handoff, "invoke_remote_source_handoff", lambda **kwargs: events.append("handoff"))
    monkeypatch.setattr(handoff, "remove_remote_git_bundle", lambda *args, **kwargs: events.append("cleanup"))

    result = handoff.run_release_handoff(
        project_root=tmp_path,
        ssh_host="ubuntu@example.invalid",
        ssh_key=key,
        remote_project_root="/home/ubuntu/Kstock",
        target_ref="refs/heads/codex/example",
        mode="stage-only",
        extra_options=[],
    )

    assert events == [
        "holdings-goal-check",
        "local-gpt-seal",
        "bundle",
        "target-parent",
        "handoff",
        "cleanup",
    ]
    assert result["precompute_status"] == "public_simulation_removed"
    assert result["precompute"] is None
    assert result["source_handoff_invoked"] is True
    assert result["holdings_goal_check"]["deployment_admission"] == "pass"


def test_failed_ai_selection_stops_before_source_upload_or_handoff(monkeypatch, tmp_path):
    key = tmp_path / "key.pem"
    key.write_text("test", encoding="utf-8")
    monkeypatch.setattr(handoff, "_resolve_target_commit", lambda *args: "a" * 40)
    monkeypatch.setattr(handoff, "prepare_deployment_holdings_goal_receipt", lambda **kw: {})

    def failed_selection(**kwargs):
        raise RuntimeError("source release requires successful AI weight selection")

    def forbidden(**kwargs):
        pytest.fail("failed AI selection must not reach source publication")

    monkeypatch.setattr(handoff, "prepare_local_deployment_profile", failed_selection)
    for name in ("prepare_git_bundle", "upload_and_verify_git_bundle",
                 "prepare_source_handoff_script", "invoke_remote_source_handoff"):
        monkeypatch.setattr(handoff, name, forbidden)
    with pytest.raises(RuntimeError, match="successful AI weight selection"):
        handoff.run_release_handoff(
            project_root=tmp_path, ssh_host="ubuntu@example.invalid", ssh_key=key,
            remote_project_root="/home/ubuntu/Kstock", target_ref="refs/heads/main",
            mode="full", extra_options=[])


def test_deployment_handoff_publishes_advisory_holdings_goal_receipt(
    monkeypatch,
    tmp_path: Path,
) -> None:
    target = "a" * 40
    key = tmp_path / "key.pem"
    key.write_text("test", encoding="utf-8")
    published = []

    monkeypatch.setattr(
        handoff,
        "_run",
        lambda *args, **kwargs: type("Result", (), {"stdout": target + "\n"})(),
    )

    def fake_remote(tokens, **_kwargs):
        return type("Result", (), {"stdout": "", "stderr": "", "returncode": 0})()

    monkeypatch.setattr(handoff, "_remote", fake_remote)
    monkeypatch.setattr(
        handoff,
        "_publish_one_remote_file",
        lambda **kwargs: published.append(kwargs),
    )

    result = handoff.prepare_deployment_holdings_goal_receipt(
        project_root=tmp_path,
        workspace=tmp_path,
        target_commit=target,
        ssh_host="ubuntu@example.invalid",
        ssh_key=key,
        remote_project_root="/home/ubuntu/Kstock",
    )

    assert result["deployment_admission"] == "pass"
    assert result["status"] == "ok"
    assert result["strong_combined_goal_status"] == "within_goal"
    assert result["goal_outcome_blocks_deployment"] is False
    assert "historical_replay_status" not in result
    assert "warnings" not in result
    assert len(published) == 1
    assert result["receipt_fingerprint"] in published[0]["remote_final"]


def test_input_reader_is_isolated_bounded_and_read_only():
    container = "a" * 64
    image = "sha256:" + "b" * 64
    command = handoff.deployment_input_reader_command(container, image, "print('input')")
    assert command[:5] == ["sudo", "-n", "docker", "run", "--rm"]
    for flag, value in (("--network", "none"), ("--memory", "700m"), ("--memory-swap", "700m"),
                        ("--cpus", "0.5"), ("--pids-limit", "128"), ("--volumes-from", container + ":ro")):
        assert command[command.index(flag) + 1] == value
    assert "--read-only" in command
    assert "--env" not in command and "--env-file" not in command
    assert command[-4:] == [image, "-c", "print('input')", "/app"]


def test_input_reader_rejects_mutable_or_wrong_identity():
    for container, image in (("foreign", "sha256:" + "b" * 64), ("a" * 64, "kstock-public-api:latest")):
        with pytest.raises(ValueError, match="exact container and immutable image"):
            handoff.deployment_input_reader_command(container, image, "print('input')")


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
