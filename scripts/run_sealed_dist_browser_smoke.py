"""Run an isolated browser smoke against one sealed public dist, then clean up."""

from __future__ import annotations

import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import subprocess
import sys
from threading import Thread
from typing import Any, Callable, Mapping
from urllib.parse import unquote, urlsplit, urlunsplit
import uuid

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.verify_sealed_public_preview import verify_preview
from scripts.seal_public_pages_dist import verify_receipt as verify_release_receipt


SECRET_ENV_NAMES = {
    "KIWOOM_REST_APP_KEY",
    "KIWOOM_REST_APP_SECRET",
    "KIWOOM_REST_ACCESS_TOKEN",
    "KIWOOM_REST_ENV_FILE",
    "KIWOM_REST_APP_KEY",
    "KIWOM_REST_APP_SECRET",
    "KIWOM_REST_ACCESS_TOKEN",
    "CLOUDFLARE_API_TOKEN",
}


class _QuietStaticHandler(SimpleHTTPRequestHandler):
    def send_head(self):  # type: ignore[no-untyped-def]
        """Serve generated ``route.html`` shells at their public ``/route`` URLs."""
        parsed = urlsplit(self.path)
        requested_path = parsed.path
        if (
            requested_path != "/"
            and not requested_path.endswith("/")
            and not Path(unquote(requested_path)).suffix
        ):
            route_shell_path = f"{requested_path}.html"
            if Path(self.translate_path(route_shell_path)).is_file():
                original_path = self.path
                self.path = urlunsplit(("", "", route_shell_path, parsed.query, ""))
                try:
                    return super().send_head()
                finally:
                    self.path = original_path
        return super().send_head()

    def end_headers(self) -> None:
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def log_message(self, _format: str, *_args: object) -> None:
        return


BrowserRunner = Callable[..., Mapping[str, Any]]
SealVerifier = Callable[[Path, Path], Mapping[str, Any]]


def _browser_environment(environment: Mapping[str, str]) -> dict[str, str]:
    return {key: value for key, value in environment.items() if key not in SECRET_ENV_NAMES}


def _default_seal_verifier(dist_root: Path, receipt_path: Path) -> Mapping[str, Any]:
    return verify_release_receipt(
        argparse.Namespace(
            dist_root=dist_root,
            data_root=dist_root / "data",
            receipt=receipt_path,
            git_commit="",
        )
    )


def _default_browser_runner(
    *,
    base_url: str,
    data_root: Path,
    profile: str,
    environment: Mapping[str, str],
) -> Mapping[str, Any]:
    completed = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts" / "verify_kstock_public_site_browser.py"),
            "--base-url",
            base_url,
            "--data-root",
            str(data_root),
            "--profile",
            profile,
        ],
        cwd=ROOT,
        env=dict(environment),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if completed.returncode:
        detail = (completed.stderr or completed.stdout).strip()[-2000:]
        raise RuntimeError(
            f"sealed-dist browser behavior verification failed: {detail}"
        )
    lines = [line for line in completed.stdout.splitlines() if line.strip()]
    if not lines:
        raise RuntimeError("sealed-dist browser behavior verification returned no receipt")
    payload = json.loads(lines[-1])
    if not isinstance(payload, dict):
        raise RuntimeError("sealed-dist browser behavior verification receipt is invalid")
    return payload


def _atomic_write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        with temporary.open("x", encoding="utf-8", newline="\n") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def run_smoke(
    *,
    dist_root: Path,
    release_receipt_path: Path,
    smoke_receipt_path: Path,
    browser_profile: str,
    browser_runner: BrowserRunner = _default_browser_runner,
    seal_verifier: SealVerifier = _default_seal_verifier,
    base_environment: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    dist_root = Path(dist_root).resolve()
    release_receipt_path = Path(release_receipt_path).resolve()
    smoke_receipt_path = Path(smoke_receipt_path).resolve()
    if browser_profile not in {"ui-fast", "full"}:
        raise RuntimeError("sealed-dist browser profile must be ui-fast or full")
    # A failed new attempt must never leave an earlier successful receipt usable.
    smoke_receipt_path.unlink(missing_ok=True)
    receipt = dict(seal_verifier(dist_root, release_receipt_path))
    if not isinstance(receipt, dict):
        raise RuntimeError("sealed release receipt must be an object")
    if receipt.get("validation_profile") not in {"ui-fast", "full"}:
        raise RuntimeError("sealed release validation profile is missing or unsupported")
    handler = partial(_QuietStaticHandler, directory=str(dist_root))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    server.daemon_threads = True
    thread = Thread(target=server.serve_forever, name="kstock-sealed-preview", daemon=True)
    thread.start()
    base_url = f"http://127.0.0.1:{server.server_port}"
    try:
        preview_binding = verify_preview(base_url=base_url, receipt=receipt)
        browser_verification = dict(
            browser_runner(
                base_url=base_url,
                data_root=dist_root / "data",
                profile=browser_profile,
                environment=_browser_environment(
                    os.environ if base_environment is None else base_environment
                ),
            )
        )
        if browser_verification.get("ok") is not True or browser_verification.get("profile") != browser_profile:
            raise RuntimeError("sealed-dist browser verification did not succeed for the requested profile")
        verified_after = dict(seal_verifier(dist_root, release_receipt_path))
        for field in ("git_commit", "dist_sha256", "data_sha256", "asset_sha256", "validation_profile"):
            if verified_after.get(field) != receipt.get(field):
                raise RuntimeError(f"sealed release changed during browser verification: {field}")
        result = {
            "harness": "KSTOCK_SEALED_DIST_BROWSER_SMOKE",
            "used_sealed_dist": True,
            "browser_profile": browser_profile,
            "browser_verification": browser_verification,
            "preview_binding": preview_binding,
            "release_git_commit": str(receipt.get("git_commit") or ""),
            "release_dist_sha256": str(receipt.get("dist_sha256") or ""),
            "release_data_sha256": str(receipt.get("data_sha256") or ""),
        }
        _atomic_write_json(smoke_receipt_path, result)
        return result
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dist-root", type=Path, required=True)
    parser.add_argument("--release-receipt", type=Path, required=True)
    parser.add_argument("--smoke-receipt", type=Path, required=True)
    parser.add_argument("--browser-profile", choices=("ui-fast", "full"), required=True)
    args = parser.parse_args()
    try:
        result = run_smoke(
            dist_root=args.dist_root,
            release_receipt_path=args.release_receipt,
            smoke_receipt_path=args.smoke_receipt,
            browser_profile=args.browser_profile,
        )
    except Exception as exc:  # noqa: BLE001 - concise release-gate error.
        print(f"{type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
