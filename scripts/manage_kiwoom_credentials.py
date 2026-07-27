"""Install and verify the host-owned Kiwoom REST credential file.

The credential values are never included in command output. Production keeps
the file outside the Git checkout and passes only its absolute path to Docker
Compose through a small runtime environment file.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import stat
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Mapping, Sequence


APP_KEY_NAMES = ("KIWOOM_REST_APP_KEY", "KIWOM_REST_APP_KEY")
APP_SECRET_NAMES = ("KIWOOM_REST_APP_SECRET", "KIWOM_REST_APP_SECRET")
RUNTIME_PATH_NAME = "KSTOCK_KIWOOM_REST_ENV_FILE"
_ENV_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_PLACEHOLDER_FRAGMENTS = (
    "replace_with",
    "changeme",
    "change_me",
    "your_app",
    "example",
    "placeholder",
)


class CredentialConfigurationError(RuntimeError):
    """Raised when the external credential store is absent or unsafe."""


def _read_env(path: Path) -> tuple[list[str], dict[str, str]]:
    if path.is_symlink() or not path.is_file():
        raise CredentialConfigurationError(f"credential file is not a regular file: {path}")
    try:
        lines = path.read_text(encoding="utf-8-sig").splitlines()
    except UnicodeError as exc:
        raise CredentialConfigurationError(f"credential file must be UTF-8: {path}") from exc

    values: dict[str, str] = {}
    for raw_line in lines:
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            raise CredentialConfigurationError(f"invalid environment line in {path}")
        name, value = line.split("=", 1)
        name = name.strip()
        if not _ENV_NAME.fullmatch(name):
            raise CredentialConfigurationError(f"invalid environment variable name in {path}")
        normalized = value.strip()
        if name in values and values[name] != normalized:
            raise CredentialConfigurationError(f"conflicting duplicate variable {name} in {path}")
        values[name] = normalized
    return lines, values


def _one_credential(values: Mapping[str, str], names: Sequence[str], label: str) -> str:
    configured = {values[name].strip() for name in names if values.get(name, "").strip()}
    if len(configured) > 1:
        raise CredentialConfigurationError(f"conflicting {label} aliases")
    if not configured:
        raise CredentialConfigurationError(f"{label} is missing")
    value = next(iter(configured))
    lowered = value.lower()
    if len(value) < 20 or any(fragment in lowered for fragment in _PLACEHOLDER_FRAGMENTS):
        raise CredentialConfigurationError(f"{label} is blank, too short, or still a placeholder")
    if any(character.isspace() for character in value):
        raise CredentialConfigurationError(f"{label} contains whitespace")
    return value


def _credential_pair(values: Mapping[str, str]) -> tuple[str, str]:
    return (
        _one_credential(values, APP_KEY_NAMES, "Kiwoom REST App Key"),
        _one_credential(values, APP_SECRET_NAMES, "Kiwoom REST App Secret"),
    )


def _read_downloaded_credential(path: Path, *, label: str) -> str:
    if path.is_symlink() or not path.is_file():
        raise CredentialConfigurationError(f"{label} file is not a regular file: {path}")
    try:
        value = path.read_text(encoding="utf-8-sig").strip()
    except UnicodeError as exc:
        raise CredentialConfigurationError(f"{label} file must be UTF-8: {path}") from exc
    return _one_credential({"value": value}, ("value",), label)


def _fingerprint(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest().upper()[:12]


def _outside_project(path: Path, project_root: Path) -> bool:
    try:
        path.resolve(strict=False).relative_to(project_root.resolve(strict=False))
    except ValueError:
        return True
    return False


def _assert_owner_only(path: Path, *, directory: bool) -> None:
    if os.name == "nt":
        return
    info = path.stat()
    expected_type = stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode)
    if not expected_type:
        raise CredentialConfigurationError(f"unsafe credential path type: {path}")
    if stat.S_IMODE(info.st_mode) & 0o077:
        expected = "700" if directory else "600"
        raise CredentialConfigurationError(f"unsafe permissions for {path}; expected chmod {expected}")


def _write_atomic(path: Path, content: str, *, mode: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if os.name != "nt":
        os.chmod(path.parent, 0o700)
    descriptor, temporary_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    temporary = Path(temporary_name)
    try:
        if os.name != "nt":
            os.fchmod(descriptor, mode)
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
        if os.name != "nt":
            os.chmod(path, mode)
    finally:
        if temporary.exists():
            temporary.unlink()


def _backup_secret(source: Path, backup_dir: Path) -> Path:
    backup_dir.mkdir(parents=True, exist_ok=True)
    if os.name != "nt":
        os.chmod(backup_dir, 0o700)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    target = backup_dir / f"kiwoom.rest.env.{timestamp}"
    descriptor = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with source.open("rb") as source_handle, os.fdopen(descriptor, "wb") as target_handle:
            shutil.copyfileobj(source_handle, target_handle)
            target_handle.flush()
            os.fsync(target_handle.fileno())
    except BaseException:
        if target.exists():
            target.unlink()
        raise
    if os.name != "nt":
        os.chmod(target, 0o600)
    return target


def _normalized_content(lines: Sequence[str], app_key: str, app_secret: str) -> str:
    secret_names = set(APP_KEY_NAMES + APP_SECRET_NAMES)
    kept: list[str] = []
    for raw_line in lines:
        stripped = raw_line.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            name = stripped.split("=", 1)[0].strip()
            if name in secret_names:
                continue
        kept.append(raw_line)
    while kept and not kept[-1].strip():
        kept.pop()
    kept.extend(
        [
            "KIWOOM_REST_APP_KEY=" + app_key,
            "KIWOOM_REST_APP_SECRET=" + app_secret,
        ]
    )
    return "\n".join(kept) + "\n"


def install_credentials(
    *,
    source_env: Path,
    secret_file: Path,
    runtime_env_file: Path,
    project_root: Path,
    backup_dir: Path | None = None,
    app_key_file: Path | None = None,
    app_secret_file: Path | None = None,
) -> dict[str, object]:
    source_env = source_env.resolve(strict=True)
    secret_file = secret_file.expanduser().resolve(strict=False)
    runtime_env_file = runtime_env_file.expanduser().resolve(strict=False)
    project_root = project_root.resolve(strict=True)
    if not secret_file.is_absolute() or not runtime_env_file.is_absolute():
        raise CredentialConfigurationError("credential and runtime environment paths must be absolute")
    if not _outside_project(secret_file, project_root):
        raise CredentialConfigurationError("production credential file must stay outside the Git checkout")
    if not _outside_project(runtime_env_file, project_root):
        raise CredentialConfigurationError("runtime environment file must stay outside the Git checkout")

    lines, values = _read_env(source_env)
    if (app_key_file is None) != (app_secret_file is None):
        raise CredentialConfigurationError(
            "downloaded App Key and App Secret files must be provided together"
        )
    if app_key_file is not None and app_secret_file is not None:
        app_key = _read_downloaded_credential(
            app_key_file.expanduser().resolve(strict=True),
            label="Kiwoom REST App Key",
        )
        app_secret = _read_downloaded_credential(
            app_secret_file.expanduser().resolve(strict=True),
            label="Kiwoom REST App Secret",
        )
    else:
        app_key, app_secret = _credential_pair(values)
    normalized = _normalized_content(lines, app_key, app_secret)

    selected_backup_dir = (
        backup_dir.expanduser().resolve(strict=False)
        if backup_dir is not None
        else secret_file.parent.parent / "backups"
    )
    backup_source = secret_file if secret_file.is_file() else source_env
    backup_path = _backup_secret(backup_source, selected_backup_dir)
    _write_atomic(secret_file, normalized, mode=0o600)
    _write_atomic(runtime_env_file, f"{RUNTIME_PATH_NAME}={secret_file}\n", mode=0o600)

    report = verify_credentials(
        secret_file=secret_file,
        runtime_env_file=runtime_env_file,
        project_root=project_root,
    )
    report.update(
        {
            "action": "installed",
            "backup_file": str(backup_path),
        }
    )
    return report


def _runtime_secret_path(runtime_env_file: Path) -> Path:
    _, runtime_values = _read_env(runtime_env_file)
    configured = runtime_values.get(RUNTIME_PATH_NAME, "").strip()
    if not configured:
        raise CredentialConfigurationError(f"{RUNTIME_PATH_NAME} is missing in {runtime_env_file}")
    path = Path(configured).expanduser()
    if not path.is_absolute():
        raise CredentialConfigurationError(f"{RUNTIME_PATH_NAME} must be an absolute path")
    return path.resolve(strict=False)


def verify_credentials(
    *,
    secret_file: Path | None,
    runtime_env_file: Path,
    project_root: Path,
) -> dict[str, object]:
    runtime_env_file = runtime_env_file.expanduser().resolve(strict=False)
    project_root = project_root.resolve(strict=True)
    if runtime_env_file.is_symlink() or not runtime_env_file.is_file():
        raise CredentialConfigurationError(f"runtime environment file is missing: {runtime_env_file}")
    configured_secret = _runtime_secret_path(runtime_env_file)
    selected_secret = (
        secret_file.expanduser().resolve(strict=False) if secret_file is not None else configured_secret
    )
    if selected_secret != configured_secret:
        raise CredentialConfigurationError("runtime environment points to a different credential file")
    if not _outside_project(selected_secret, project_root):
        raise CredentialConfigurationError("production credential file must stay outside the Git checkout")
    if selected_secret.is_symlink() or not selected_secret.is_file():
        raise CredentialConfigurationError(f"external credential file is missing: {selected_secret}")

    _assert_owner_only(runtime_env_file.parent, directory=True)
    _assert_owner_only(runtime_env_file, directory=False)
    _assert_owner_only(selected_secret.parent, directory=True)
    _assert_owner_only(selected_secret, directory=False)
    if os.name != "nt":
        if selected_secret.stat().st_uid != selected_secret.parent.stat().st_uid:
            raise CredentialConfigurationError("credential file and directory owners do not match")

    _, values = _read_env(selected_secret)
    app_key, app_secret = _credential_pair(values)
    return {
        "action": "verified",
        "ready": True,
        "credential_file": str(selected_secret),
        "runtime_env_file": str(runtime_env_file),
        "credential_mode": None
        if os.name == "nt"
        else f"{stat.S_IMODE(selected_secret.stat().st_mode):04o}",
        "app_key_fingerprint": _fingerprint(app_key),
        "app_secret_fingerprint": _fingerprint(app_secret),
        "contains_credentials": False,
    }


def _parser() -> argparse.ArgumentParser:
    default_config = Path.home() / ".config" / "kstock"
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    install = subparsers.add_parser("install", help="atomically install or rotate the external credential file")
    install.add_argument("--source-env", type=Path, required=True)
    install.add_argument("--app-key-file", type=Path)
    install.add_argument("--app-secret-file", type=Path)
    install.add_argument("--secret-file", type=Path, default=default_config / "secrets" / "kiwoom.rest.env")
    install.add_argument("--runtime-env-file", type=Path, default=default_config / "runtime.env")
    install.add_argument("--backup-dir", type=Path)
    install.add_argument("--project-root", type=Path, default=Path.cwd())

    verify = subparsers.add_parser("verify", help="fail closed unless the external credential store is safe")
    verify.add_argument("--secret-file", type=Path)
    verify.add_argument("--runtime-env-file", type=Path, default=default_config / "runtime.env")
    verify.add_argument("--project-root", type=Path, default=Path.cwd())
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        if args.command == "install":
            report = install_credentials(
                source_env=args.source_env,
                secret_file=args.secret_file,
                runtime_env_file=args.runtime_env_file,
                project_root=args.project_root,
                backup_dir=args.backup_dir,
                app_key_file=args.app_key_file,
                app_secret_file=args.app_secret_file,
            )
        else:
            report = verify_credentials(
                secret_file=args.secret_file,
                runtime_env_file=args.runtime_env_file,
                project_root=args.project_root,
            )
    except (CredentialConfigurationError, FileNotFoundError, OSError) as exc:
        print(f"Kiwoom credential guard failed: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(report, ensure_ascii=True, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
