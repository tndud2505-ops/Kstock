from __future__ import annotations

import json
import os
import stat
from pathlib import Path

import pytest

from scripts.configure_aws_docker_dns import (
    AWS_VPC_RESOLVER,
    DockerDnsConfigurationError,
    configure_docker_dns,
    merge_daemon_config,
    restore_docker_dns,
)


def test_merge_adds_aws_resolver_and_preserves_unrelated_keys() -> None:
    original = {
        "log-driver": "json-file",
        "live-restore": True,
        "dns": ["127.0.0.53", "8.8.8.8"],
    }

    merged = merge_daemon_config(original, [AWS_VPC_RESOLVER])

    assert merged == {
        "log-driver": "json-file",
        "live-restore": True,
        "dns": [AWS_VPC_RESOLVER, "127.0.0.53", "8.8.8.8"],
    }
    assert original["dns"] == ["127.0.0.53", "8.8.8.8"]


def test_optional_secondary_resolver_is_ordered_after_aws_default() -> None:
    merged = merge_daemon_config(
        {"dns": ["127.0.0.53", AWS_VPC_RESOLVER]},
        [AWS_VPC_RESOLVER, "172.26.0.2"],
    )

    assert merged["dns"] == [AWS_VPC_RESOLVER, "172.26.0.2", "127.0.0.53"]


def test_configure_is_idempotent_and_only_backs_up_a_real_change(tmp_path: Path) -> None:
    config_path = tmp_path / "etc" / "docker" / "daemon.json"
    config_path.parent.mkdir(parents=True)
    original = b'{"log-driver":"local","dns":["127.0.0.53"]}\n'
    config_path.write_bytes(original)
    backup_dir = tmp_path / "backups"
    validated: list[Path] = []

    first = configure_docker_dns(
        config_path=config_path,
        resolvers=[AWS_VPC_RESOLVER],
        backup_dir=backup_dir,
        validator=validated.append,
    )
    first_bytes = config_path.read_bytes()
    second = configure_docker_dns(
        config_path=config_path,
        resolvers=[AWS_VPC_RESOLVER],
        backup_dir=backup_dir,
        validator=validated.append,
    )

    assert first.changed is True
    assert first.backup_path is not None
    assert first.backup_path.read_bytes() == original
    assert second.changed is False
    assert second.backup_path is None
    assert config_path.read_bytes() == first_bytes
    assert len(list(backup_dir.iterdir())) == 1
    assert validated == [config_path, config_path]


def test_semantically_current_config_keeps_exact_bytes_and_does_not_restart_work(
    tmp_path: Path,
) -> None:
    config_path = tmp_path / "daemon.json"
    original = b'{"dns":["169.254.169.253"],"live-restore":true}\n'
    config_path.write_bytes(original)

    result = configure_docker_dns(
        config_path=config_path,
        resolvers=[AWS_VPC_RESOLVER],
        backup_dir=tmp_path / "backups",
    )

    assert result.changed is False
    assert result.backup_path is None
    assert config_path.read_bytes() == original
    assert not (tmp_path / "backups").exists()


def test_malformed_existing_config_fails_closed_without_write_or_backup(
    tmp_path: Path,
) -> None:
    config_path = tmp_path / "daemon.json"
    malformed = b'{"dns": ["127.0.0.53"}'
    config_path.write_bytes(malformed)
    backup_dir = tmp_path / "backups"

    with pytest.raises(DockerDnsConfigurationError, match="valid JSON"):
        configure_docker_dns(
            config_path=config_path,
            resolvers=[AWS_VPC_RESOLVER],
            backup_dir=backup_dir,
        )

    assert config_path.read_bytes() == malformed
    assert not backup_dir.exists()


def test_validator_failure_restores_exact_original_and_keeps_backup(
    tmp_path: Path,
) -> None:
    config_path = tmp_path / "daemon.json"
    original = b'{"log-level":"warn","dns":["127.0.0.53"]}\n'
    config_path.write_bytes(original)
    backup_dir = tmp_path / "backups"

    def reject(_: Path) -> None:
        raise RuntimeError("dockerd rejected config")

    with pytest.raises(DockerDnsConfigurationError, match="validation failed"):
        configure_docker_dns(
            config_path=config_path,
            resolvers=[AWS_VPC_RESOLVER],
            backup_dir=backup_dir,
            validator=reject,
        )

    assert config_path.read_bytes() == original
    backups = list(backup_dir.iterdir())
    assert len(backups) == 1
    assert backups[0].read_bytes() == original


def test_new_file_validator_failure_removes_created_config(tmp_path: Path) -> None:
    config_path = tmp_path / "etc" / "docker" / "daemon.json"

    def reject(_: Path) -> None:
        raise RuntimeError("dockerd rejected config")

    with pytest.raises(DockerDnsConfigurationError, match="validation failed"):
        configure_docker_dns(
            config_path=config_path,
            resolvers=[AWS_VPC_RESOLVER],
            backup_dir=tmp_path / "backups",
            validator=reject,
        )

    assert not config_path.exists()
    assert not (tmp_path / "backups").exists()


def test_restore_replaces_mutated_config_with_exact_backup_and_validates(
    tmp_path: Path,
) -> None:
    config_path = tmp_path / "daemon.json"
    backup_path = tmp_path / "daemon.json.original.bak"
    original = b'{"dns":["127.0.0.53"],"log-driver":"local"}\n'
    config_path.write_text('{"dns":["169.254.169.253"]}\n', encoding="utf-8")
    backup_path.write_bytes(original)
    validated: list[Path] = []

    restore_docker_dns(
        config_path=config_path,
        backup_path=backup_path,
        validator=validated.append,
    )

    assert config_path.read_bytes() == original
    assert validated == [config_path]


def test_restore_newly_created_config_deletes_it_and_validates_empty_equivalent(
    tmp_path: Path,
) -> None:
    config_path = tmp_path / "daemon.json"
    config_path.write_text('{"dns":["169.254.169.253"]}\n', encoding="utf-8")
    validated_content: list[dict[str, object]] = []

    def validate(path: Path) -> None:
        validated_content.append(json.loads(path.read_text(encoding="utf-8")))

    restore_docker_dns(
        config_path=config_path,
        backup_path=None,
        validator=validate,
    )

    assert not config_path.exists()
    assert validated_content == [{}]


def test_symlinked_config_is_refused_without_touching_target(tmp_path: Path) -> None:
    target = tmp_path / "real-daemon.json"
    target.write_text('{"dns":["127.0.0.53"]}\n', encoding="utf-8")
    link = tmp_path / "daemon.json"
    try:
        link.symlink_to(target)
    except OSError as exc:
        pytest.skip(f"symlink creation is unavailable: {exc}")

    with pytest.raises(DockerDnsConfigurationError, match="symlinked"):
        configure_docker_dns(
            config_path=link,
            resolvers=[AWS_VPC_RESOLVER],
            backup_dir=tmp_path / "backups",
        )

    assert json.loads(target.read_text(encoding="utf-8")) == {
        "dns": ["127.0.0.53"]
    }


@pytest.mark.skipif(os.name == "nt", reason="POSIX mode contract")
def test_existing_config_mode_is_preserved(tmp_path: Path) -> None:
    config_path = tmp_path / "daemon.json"
    config_path.write_text('{"dns":["127.0.0.53"]}\n', encoding="utf-8")
    config_path.chmod(0o640)

    configure_docker_dns(
        config_path=config_path,
        resolvers=[AWS_VPC_RESOLVER],
        backup_dir=tmp_path / "backups",
    )

    assert stat.S_IMODE(config_path.stat().st_mode) == 0o640


def test_missing_config_is_created_without_fake_backup(tmp_path: Path) -> None:
    config_path = tmp_path / "etc" / "docker" / "daemon.json"
    backup_dir = tmp_path / "backups"

    result = configure_docker_dns(
        config_path=config_path,
        resolvers=[AWS_VPC_RESOLVER],
        backup_dir=backup_dir,
    )

    assert result.changed is True
    assert result.backup_path is None
    assert json.loads(config_path.read_text(encoding="utf-8")) == {
        "dns": [AWS_VPC_RESOLVER]
    }
    assert not backup_dir.exists()


@pytest.mark.parametrize(
    "existing",
    [[], {"dns": "127.0.0.53"}, {"dns": ["not-an-ip"]}],
)
def test_invalid_existing_shape_or_dns_fails_closed(
    tmp_path: Path, existing: object
) -> None:
    config_path = tmp_path / "daemon.json"
    config_path.write_text(json.dumps(existing), encoding="utf-8")
    before = config_path.read_bytes()

    with pytest.raises(DockerDnsConfigurationError):
        configure_docker_dns(
            config_path=config_path,
            resolvers=[AWS_VPC_RESOLVER],
            backup_dir=tmp_path / "backups",
        )

    assert config_path.read_bytes() == before
