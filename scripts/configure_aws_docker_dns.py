#!/usr/bin/env python3
"""Safely add AWS-aware resolvers to Docker's daemon configuration."""

from __future__ import annotations

import argparse
import copy
import ipaddress
import json
import os
import stat
import subprocess
import tempfile
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path


AWS_VPC_RESOLVER = "169.254.169.253"


class DockerDnsConfigurationError(RuntimeError):
    """Raised when daemon configuration cannot be changed safely."""


@dataclass(frozen=True)
class ConfigurationResult:
    changed: bool
    backup_path: Path | None
    resolvers: tuple[str, ...]


def _validated_resolvers(values: Sequence[str]) -> tuple[str, ...]:
    result: list[str] = []
    for raw_value in values:
        if not isinstance(raw_value, str):
            raise DockerDnsConfigurationError(
                "Docker DNS resolvers must be IP address strings."
            )
        value = raw_value.strip()
        try:
            ipaddress.ip_address(value)
        except ValueError as exc:
            raise DockerDnsConfigurationError(
                f"Docker DNS resolver is not a valid IP address: {value!r}"
            ) from exc
        if value not in result:
            result.append(value)
    if not result:
        raise DockerDnsConfigurationError("At least one Docker DNS resolver is required.")
    return tuple(result)


def _validated_existing_config(raw: object) -> dict[str, object]:
    if not isinstance(raw, dict):
        raise DockerDnsConfigurationError(
            "Docker daemon configuration must be a JSON object."
        )
    config = copy.deepcopy(raw)
    existing_dns = config.get("dns", [])
    if not isinstance(existing_dns, list):
        raise DockerDnsConfigurationError(
            "Docker daemon 'dns' must be a JSON array of IP address strings."
        )
    _validated_resolvers(existing_dns) if existing_dns else ()
    return config


def merge_daemon_config(
    existing: Mapping[str, object], resolvers: Sequence[str]
) -> dict[str, object]:
    """Return a new daemon config with requested resolvers first.

    Existing valid DNS entries remain as lower-priority fallbacks, and all
    unrelated daemon settings are preserved.
    """

    config = _validated_existing_config(dict(existing))
    requested = _validated_resolvers(resolvers)
    existing_dns = tuple(str(value).strip() for value in config.get("dns", []))
    config["dns"] = list(dict.fromkeys((*requested, *existing_dns)))
    return config


def _read_existing_config(config_path: Path) -> tuple[dict[str, object], bytes | None]:
    if config_path.is_symlink():
        raise DockerDnsConfigurationError(
            f"Refusing to replace symlinked Docker daemon config: {config_path}"
        )
    if not config_path.exists():
        return {}, None
    if not config_path.is_file():
        raise DockerDnsConfigurationError(
            f"Docker daemon config is not a regular file: {config_path}"
        )
    original = config_path.read_bytes()
    try:
        decoded = original.decode("utf-8")
        parsed = json.loads(decoded)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise DockerDnsConfigurationError(
            f"Existing Docker daemon config is not valid JSON: {config_path}"
        ) from exc
    return _validated_existing_config(parsed), original


def _encoded_config(config: Mapping[str, object]) -> bytes:
    return (json.dumps(config, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def _atomic_write(path: Path, content: bytes, *, mode: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb", prefix=f".{path.name}.", dir=path.parent, delete=False
        ) as handle:
            temporary_path = Path(handle.name)
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temporary_path, mode)
        os.replace(temporary_path, path)
        temporary_path = None
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)


def _create_backup(
    *, config_path: Path, original: bytes | None, backup_dir: Path | None
) -> Path | None:
    if original is None:
        return None
    destination_dir = backup_dir or config_path.parent / "kstock-backups"
    destination_dir.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(destination_dir, 0o700)
    except OSError:
        pass
    timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    backup_path = destination_dir / f"{config_path.name}.{timestamp}.bak"
    _atomic_write(backup_path, original, mode=0o600)
    return backup_path


def configure_docker_dns(
    *,
    config_path: Path,
    resolvers: Sequence[str],
    backup_dir: Path | None = None,
    validator: Callable[[Path], None] | None = None,
) -> ConfigurationResult:
    """Merge, atomically write, validate, and roll back on validation failure."""

    config_path = Path(config_path)
    requested = _validated_resolvers(resolvers)
    existing, original = _read_existing_config(config_path)
    merged = merge_daemon_config(existing, requested)
    desired = _encoded_config(merged)
    changed = merged != existing
    backup_path: Path | None = None

    if changed:
        backup_path = _create_backup(
            config_path=config_path, original=original, backup_dir=backup_dir
        )
        existing_mode = (
            stat.S_IMODE(config_path.stat().st_mode)
            if original is not None
            else 0o644
        )
        _atomic_write(config_path, desired, mode=existing_mode)

    if validator is not None:
        try:
            validator(config_path)
        except Exception as exc:
            if changed:
                if original is None:
                    config_path.unlink(missing_ok=True)
                else:
                    _atomic_write(config_path, original, mode=existing_mode)
            raise DockerDnsConfigurationError(
                f"Docker daemon configuration validation failed: {exc}"
            ) from exc

    return ConfigurationResult(
        changed=changed,
        backup_path=backup_path,
        resolvers=requested,
    )


def restore_docker_dns(
    *,
    config_path: Path,
    backup_path: Path | None,
    validator: Callable[[Path], None] | None = None,
) -> None:
    """Restore the pre-change daemon config and validate the restored state.

    ``backup_path=None`` means the configuration did not exist before the
    transaction. In that case Docker's equivalent empty configuration is
    validated through a temporary file after removing the newly-created file.
    """

    config_path = Path(config_path)
    if backup_path is not None:
        backup_path = Path(backup_path)
        if backup_path.is_symlink() or not backup_path.is_file():
            raise DockerDnsConfigurationError(
                f"Docker daemon backup is not a regular file: {backup_path}"
            )
        backup_content = backup_path.read_bytes()
        try:
            parsed = json.loads(backup_content.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise DockerDnsConfigurationError(
                f"Docker daemon backup is not valid JSON: {backup_path}"
            ) from exc
        _validated_existing_config(parsed)
        mode = (
            stat.S_IMODE(config_path.stat().st_mode)
            if config_path.exists()
            else 0o644
        )
        _atomic_write(config_path, backup_content, mode=mode)
        validation_path = config_path
        temporary_validation_path: Path | None = None
    else:
        config_path.unlink(missing_ok=True)
        config_path.parent.mkdir(parents=True, exist_ok=True)
        handle = tempfile.NamedTemporaryFile(
            mode="wb",
            prefix=".kstock-empty-daemon.",
            dir=config_path.parent,
            delete=False,
        )
        temporary_validation_path = Path(handle.name)
        try:
            handle.write(b"{}\n")
            handle.flush()
            os.fsync(handle.fileno())
        finally:
            handle.close()
        validation_path = temporary_validation_path

    try:
        if validator is not None:
            validator(validation_path)
    except Exception as exc:
        raise DockerDnsConfigurationError(
            f"Restored Docker daemon configuration validation failed: {exc}"
        ) from exc
    finally:
        if temporary_validation_path is not None:
            temporary_validation_path.unlink(missing_ok=True)


def _dockerd_validator(executable: Path) -> Callable[[Path], None]:
    def validate(config_path: Path) -> None:
        completed = subprocess.run(
            [str(executable), "--validate", "--config-file", str(config_path)],
            check=False,
            capture_output=True,
            text=True,
            timeout=30,
        )
        if completed.returncode != 0:
            detail = (completed.stderr or completed.stdout).strip()
            raise RuntimeError(detail or f"dockerd exited {completed.returncode}")

    return validate


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--config-path", type=Path, default=Path("/etc/docker/daemon.json")
    )
    parser.add_argument(
        "--backup-dir", type=Path, default=Path("/var/backups/kstock/docker")
    )
    parser.add_argument("--primary-resolver", default=AWS_VPC_RESOLVER)
    parser.add_argument("--secondary-resolver")
    parser.add_argument(
        "--validator",
        type=Path,
        help="dockerd executable used for full daemon-config validation",
    )
    parser.add_argument("--status-only", action="store_true")
    restore_group = parser.add_mutually_exclusive_group()
    restore_group.add_argument("--restore-backup", type=Path)
    restore_group.add_argument("--restore-created", action="store_true")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    validator = _dockerd_validator(args.validator) if args.validator else None
    if args.restore_backup is not None or args.restore_created:
        try:
            restore_docker_dns(
                config_path=args.config_path,
                backup_path=args.restore_backup,
                validator=validator,
            )
        except DockerDnsConfigurationError as exc:
            raise SystemExit(str(exc)) from exc
        print("restored")
        return 0

    resolvers = [args.primary_resolver]
    if args.secondary_resolver:
        resolvers.append(args.secondary_resolver)
    try:
        result = configure_docker_dns(
            config_path=args.config_path,
            resolvers=resolvers,
            backup_dir=args.backup_dir,
            validator=validator,
        )
    except DockerDnsConfigurationError as exc:
        raise SystemExit(str(exc)) from exc

    status = "changed" if result.changed else "unchanged"
    if args.status_only:
        if not result.changed:
            print("unchanged")
        elif result.backup_path is None:
            print("changed-new")
        else:
            print(f"changed-with-backup\t{result.backup_path}")
    else:
        print(
            json.dumps(
                {
                    "status": status,
                    "config_path": str(args.config_path),
                    "backup_path": (
                        str(result.backup_path) if result.backup_path else None
                    ),
                    "resolvers": list(result.resolvers),
                },
                ensure_ascii=False,
                sort_keys=True,
            )
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
