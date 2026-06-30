"""Compatibility wrapper for legacy API entrypoint.

Use platform.api.api_server for new code.
"""

from __future__ import annotations

import atexit
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys


_PROJECT_ROOT = Path(__file__).resolve().parent
_EXPECTED_PYTHON = _PROJECT_ROOT / ".venv" / "Scripts" / "python.exe"
_PLATFORM_API_ENTRY = _PROJECT_ROOT / "platform" / "api" / "api_server.py"
_WEB_SHELL_SERVICE_ENTRY = _PROJECT_ROOT / "platform" / "api" / "web_shell_service.py"
_RUNTIME_MARKER = _PROJECT_ROOT / "tmp" / "runtime_api_server.json"
_SIGNATURE_OWNER = "kiwoom-workspace-api"
_SIGNATURE_VERSION = "2026-06-29.runtime-v4"
_WORKSPACE_SIGNATURE_PAYLOAD: dict[str, object] | None = None


def _load_platform_api_module():
    target = _PLATFORM_API_ENTRY
    spec = importlib.util.spec_from_file_location("kiwoom_platform_api_server", target)
    if spec is None or spec.loader is None:
        raise ImportError(f"Cannot load platform API module: {target}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _normalize_path(path: Path) -> Path:
    return Path(os.path.normcase(str(path.resolve())))


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _build_workspace_signature_payload(*, host: str, port: int, pid: int | None = None) -> dict[str, object]:
    wrapper_sha256 = _sha256_file(Path(__file__).resolve())
    platform_api_sha256 = _sha256_file(_PLATFORM_API_ENTRY)
    web_shell_service_sha256 = _sha256_file(_WEB_SHELL_SERVICE_ENTRY)
    python_executable = str(Path(sys.executable).resolve())
    api_entry = str(Path(__file__).resolve())
    project_root = str(_PROJECT_ROOT)
    signature_basis = "\n".join(
        [
            _SIGNATURE_VERSION,
            project_root,
            python_executable,
            api_entry,
            wrapper_sha256,
            platform_api_sha256,
            web_shell_service_sha256,
        ]
    )
    payload = {
        "owner": _SIGNATURE_OWNER,
        "signature_version": _SIGNATURE_VERSION,
        "workspace_signature": _sha256_text(signature_basis),
        "project_root": project_root,
        "python_executable": python_executable,
        "api_entry": api_entry,
        "platform_api_entry": str(_PLATFORM_API_ENTRY),
        "web_shell_service_entry": str(_WEB_SHELL_SERVICE_ENTRY),
        "wrapper_sha256": wrapper_sha256,
        "platform_api_sha256": platform_api_sha256,
        "web_shell_service_sha256": web_shell_service_sha256,
        "cwd": str(Path.cwd().resolve()),
        "host": host,
        "port": port,
        "pid": os.getpid() if pid is None else pid,
    }
    return payload


def _set_workspace_signature_payload(*, host: str, port: int, pid: int | None = None) -> dict[str, object]:
    global _WORKSPACE_SIGNATURE_PAYLOAD
    _WORKSPACE_SIGNATURE_PAYLOAD = _build_workspace_signature_payload(host=host, port=port, pid=pid)
    return dict(_WORKSPACE_SIGNATURE_PAYLOAD)


def _get_workspace_signature_payload(*, host: str, port: int) -> dict[str, object]:
    if isinstance(_WORKSPACE_SIGNATURE_PAYLOAD, dict):
        return dict(_WORKSPACE_SIGNATURE_PAYLOAD)
    return _set_workspace_signature_payload(host=host, port=port)


def _ensure_workspace_runtime() -> None:
    if Path.cwd().resolve() != _PROJECT_ROOT:
        os.chdir(_PROJECT_ROOT)

    if os.environ.get("KIWOM_ALLOW_NON_WORKSPACE_PYTHON") == "1":
        return

    if not _EXPECTED_PYTHON.exists():
        raise SystemExit(
            f"Workspace Python was not found: {_EXPECTED_PYTHON}. "
            "Create or restore C:\\DeVelop\\KIWOM\\.venv first."
        )

    current_python = _normalize_path(Path(sys.executable))
    expected_python = _normalize_path(_EXPECTED_PYTHON)
    if current_python != expected_python:
        raise SystemExit(
            "This API server must be started with the workspace Python:\n"
            f"  expected: {_EXPECTED_PYTHON}\n"
            f"  current:  {Path(sys.executable).resolve()}\n"
            "Use start_kiwoom_web_app.bat or run `.venv\\Scripts\\python.exe api_server.py`."
        )


def _write_runtime_marker(host: str, port: int) -> None:
    _RUNTIME_MARKER.parent.mkdir(parents=True, exist_ok=True)
    payload = _set_workspace_signature_payload(host=host, port=port)
    payload_text = json.dumps(payload, ensure_ascii=True, indent=2)
    temp_path = _RUNTIME_MARKER.with_suffix(".tmp")
    temp_path.write_text(payload_text, encoding="utf-8")
    try:
        temp_path.replace(_RUNTIME_MARKER)
    except PermissionError:
        # Some Windows environments keep a stale handle on the destination file
        # and deny os.replace even though direct overwrite is still allowed.
        _RUNTIME_MARKER.write_text(payload_text, encoding="utf-8")
        try:
            temp_path.unlink(missing_ok=True)
        except Exception:
            return


def _clear_runtime_marker() -> None:
    try:
        if not _RUNTIME_MARKER.exists():
            return
        payload = json.loads(_RUNTIME_MARKER.read_text(encoding="utf-8"))
        if payload.get("pid") == os.getpid():
            _RUNTIME_MARKER.unlink()
    except Exception:
        # Keep shutdown resilient even if the marker is already stale or unreadable.
        return


_ensure_workspace_runtime()
from fastapi.responses import JSONResponse
_module = _load_platform_api_module()
app = _module.app

if not getattr(app.state, "kiwoom_workspace_signature_installed", False):
    @app.middleware("http")
    async def _workspace_signature_middleware(request, call_next):
        payload = _get_workspace_signature_payload(host=request.url.hostname or "127.0.0.1", port=request.url.port or 8000)
        if request.url.path == "/__workspace_signature":
            return JSONResponse(payload)

        response = await call_next(request)
        response.headers["X-KIWOM-Workspace-Owner"] = str(payload["owner"])
        response.headers["X-KIWOM-Workspace-Signature"] = str(payload["workspace_signature"])
        response.headers["X-KIWOM-Workspace-Root"] = str(payload["project_root"])
        response.headers["X-KIWOM-Workspace-Pid"] = str(payload["pid"])
        return response

    app.state.kiwoom_workspace_signature_installed = True


def main() -> None:
    try:
        import uvicorn
    except ImportError:
        raise SystemExit("uvicorn is not installed. Run `pip install uvicorn` first.")

    host = os.environ.get("KIWOM_API_HOST", "127.0.0.1")
    port_text = os.environ.get("KIWOM_API_PORT", "8000")
    try:
        port = int(port_text)
    except ValueError as exc:
        raise SystemExit(f"Invalid KIWOM_API_PORT value: {port_text!r}") from exc

    _write_runtime_marker(host, port)
    atexit.register(_clear_runtime_marker)
    uvicorn.run(app, host=host, port=port, reload=False)


if __name__ == "__main__":
    main()
