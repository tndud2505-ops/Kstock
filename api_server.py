"""Compatibility wrapper for legacy API entrypoint.

Use platform.api.api_server for new code.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path


def _load_platform_api_module():
    target = Path(__file__).resolve().parent / "platform" / "api" / "api_server.py"
    spec = importlib.util.spec_from_file_location("kiwoom_platform_api_server", target)
    if spec is None or spec.loader is None:
        raise ImportError(f"Cannot load platform API module: {target}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_module = _load_platform_api_module()
app = _module.app

if __name__ == "__main__":
    try:
        import uvicorn
    except ImportError:
        raise SystemExit("uvicorn 이 설치되어 있지 않습니다. pip install uvicorn")
    uvicorn.run("api_server:app", host="0.0.0.0", port=8000, reload=True)
