from __future__ import annotations

import importlib
import unittest
from unittest import mock


class ApiServerRuntimeSignatureTest(unittest.TestCase):
    def test_runtime_signature_payload_is_cached_after_startup_snapshot(self) -> None:
        module = importlib.import_module("api_server")
        original_payload = dict(module._WORKSPACE_SIGNATURE_PAYLOAD) if isinstance(module._WORKSPACE_SIGNATURE_PAYLOAD, dict) else None
        try:
            with mock.patch.object(module, "_sha256_file", side_effect=["wrapper-start", "platform-start", "web-shell-start"]):
                startup_payload = module._set_workspace_signature_payload(host="127.0.0.1", port=8000, pid=321)

            with mock.patch.object(module, "_sha256_file", side_effect=["wrapper-new", "platform-new", "web-shell-new"]):
                cached_payload = module._get_workspace_signature_payload(host="127.0.0.1", port=8000)

            self.assertEqual(startup_payload["signature_version"], module._SIGNATURE_VERSION)
            self.assertEqual(cached_payload["wrapper_sha256"], "wrapper-start")
            self.assertEqual(cached_payload["platform_api_sha256"], "platform-start")
            self.assertEqual(cached_payload["web_shell_service_sha256"], "web-shell-start")
            self.assertEqual(cached_payload["pid"], 321)
        finally:
            module._WORKSPACE_SIGNATURE_PAYLOAD = original_payload
