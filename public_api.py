"""Compatibility wrapper for the public read-only API entrypoint.

Use platform.api.public_api for new code.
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
_CONFIGURED_EXPECTED_PYTHON = os.environ.get("KIWOOM_PUBLIC_API_EXPECTED_PYTHON", "").strip()
_EXPECTED_PYTHON = (
    Path(_CONFIGURED_EXPECTED_PYTHON).expanduser()
    if _CONFIGURED_EXPECTED_PYTHON
    else _PROJECT_ROOT / ".venv" / "Scripts" / "python.exe"
)
if not _EXPECTED_PYTHON.is_absolute():
    _EXPECTED_PYTHON = _PROJECT_ROOT / _EXPECTED_PYTHON
_PLATFORM_PUBLIC_API_ENTRY = _PROJECT_ROOT / "platform" / "api" / "public_api.py"
_RUNTIME_MARKER = _PROJECT_ROOT / "tmp" / "runtime_public_api_server.json"
_SIGNATURE_OWNER = "kiwoom-workspace-public-api"
_SIGNATURE_VERSION = "2026-06-11.runtime-v1"
_WORKSPACE_SIGNATURE_PAYLOAD: dict[str, object] | None = None


def _load_platform_public_api_module():
    target = _PLATFORM_PUBLIC_API_ENTRY
    spec = importlib.util.spec_from_file_location("kiwoom_platform_public_api", target)
    if spec is None or spec.loader is None:
        raise ImportError(f"Cannot load platform public API module: {target}")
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
    platform_public_api_sha256 = _sha256_file(_PLATFORM_PUBLIC_API_ENTRY)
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
            platform_public_api_sha256,
        ]
    )
    return {
        "owner": _SIGNATURE_OWNER,
        "signature_version": _SIGNATURE_VERSION,
        "workspace_signature": _sha256_text(signature_basis),
        "project_root": project_root,
        "python_executable": python_executable,
        "api_entry": api_entry,
        "platform_api_entry": str(_PLATFORM_PUBLIC_API_ENTRY),
        "wrapper_sha256": wrapper_sha256,
        "platform_api_sha256": platform_public_api_sha256,
        "cwd": str(Path.cwd().resolve()),
        "host": host,
        "port": port,
        "pid": os.getpid() if pid is None else pid,
        "research_only": os.environ.get("KIWOM_RESEARCH_ONLY_API") == "1",
    }


def _set_workspace_signature_payload(*, host: str, port: int, pid: int | None = None) -> dict[str, object]:
    global _WORKSPACE_SIGNATURE_PAYLOAD
    _WORKSPACE_SIGNATURE_PAYLOAD = _build_workspace_signature_payload(host=host, port=port, pid=pid)
    return dict(_WORKSPACE_SIGNATURE_PAYLOAD)


def _get_workspace_signature_payload(*, host: str, port: int) -> dict[str, object]:
    if isinstance(_WORKSPACE_SIGNATURE_PAYLOAD, dict):
        return dict(_WORKSPACE_SIGNATURE_PAYLOAD)
    return _set_workspace_signature_payload(host=host, port=port)


def _workspace_signature_request_allowed(request) -> bool:
    if os.environ.get("KIWOM_PUBLIC_API_EXPOSE_WORKSPACE_SIGNATURE") == "1":
        return True
    host = (request.url.hostname or "").lower()
    client_host = (getattr(request.client, "host", "") or "").lower()
    return host in {"127.0.0.1", "localhost", "::1"} or client_host in {"127.0.0.1", "localhost", "::1"}


def _ensure_workspace_runtime() -> None:
    if Path.cwd().resolve() != _PROJECT_ROOT:
        os.chdir(_PROJECT_ROOT)

    if os.environ.get("KIWOM_ALLOW_NON_WORKSPACE_PYTHON") == "1":
        return

    if not _EXPECTED_PYTHON.exists():
        raise SystemExit(
            f"Workspace Python was not found: {_EXPECTED_PYTHON}. "
            "Create or restore C:\\DeVelop\\Stock_Trading\\.venv first."
        )

    current_python = _normalize_path(Path(sys.executable))
    expected_python = _normalize_path(_EXPECTED_PYTHON)
    if current_python != expected_python:
        raise SystemExit(
            "This public API server must be started with the workspace Python:\n"
            f"  expected: {_EXPECTED_PYTHON}\n"
            f"  current:  {Path(sys.executable).resolve()}\n"
            "Use start_public_api_server.bat or run `.venv\\Scripts\\python.exe public_api.py`."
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
        return


_ensure_workspace_runtime()
from fastapi.responses import JSONResponse
_module = _load_platform_public_api_module()
app = _module.app

if not getattr(app.state, "kiwoom_public_workspace_signature_installed", False):
    @app.middleware("http")
    async def _workspace_signature_middleware(request, call_next):
        payload = _get_workspace_signature_payload(host=request.url.hostname or "127.0.0.1", port=request.url.port or 8100)
        if request.url.path == "/__workspace_signature":
            if not _workspace_signature_request_allowed(request):
                return JSONResponse({"detail": "Not found"}, status_code=404)
            return JSONResponse(payload)

        response = await call_next(request)
        if _workspace_signature_request_allowed(request):
            response.headers["X-KIWOM-Workspace-Owner"] = str(payload["owner"])
            response.headers["X-KIWOM-Workspace-Signature"] = str(payload["workspace_signature"])
        return response

    app.state.kiwoom_public_workspace_signature_installed = True


def main() -> None:
    if os.environ.get("KIWOM_RESEARCH_ONLY_API") != "1":
        raise SystemExit("Public API startup requires KIWOM_RESEARCH_ONLY_API=1.")
    try:
        import uvicorn
    except ImportError:
        raise SystemExit("uvicorn is not installed. Run `pip install uvicorn` first.")

    host = os.environ.get("KIWOM_PUBLIC_API_HOST", "127.0.0.1")
    port_text = os.environ.get("KIWOM_PUBLIC_API_PORT", "8100")
    try:
        port = int(port_text)
    except ValueError as exc:
        raise SystemExit(f"Invalid KIWOM_PUBLIC_API_PORT value: {port_text!r}") from exc

    _write_runtime_marker(host, port)
    atexit.register(_clear_runtime_marker)
    uvicorn.run(app, host=host, port=port, reload=False)


if __name__ == "__main__":
    main()
