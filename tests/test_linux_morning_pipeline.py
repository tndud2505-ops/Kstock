from __future__ import annotations

import argparse
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts import run_linux_morning_pipeline as pipeline


class LinuxMorningPipelineContractTest(unittest.TestCase):
    def test_runtime_validation_requires_official_rest_origin_and_deploy_token(self) -> None:
        environment = {
            "KIWOM_MARKET_DATA_PROVIDER": "rest",
            "KIWOM_REST_APP_KEY": "app-key",
            "KIWOM_REST_APP_SECRET": "app-secret",
            "KIWOM_REST_BASE_URL": "https://api.kiwoom.com",
            "KIWOM_PIPELINE_STAGE_TIMEOUT_SECONDS": "120",
        }
        self.assertEqual(
            pipeline._validate_runtime_environment(
                environment,
                public_api_base="http://127.0.0.1:8100",
                skip_deploy=True,
            ),
            120,
        )
        with self.assertRaisesRegex(RuntimeError, "official Kiwoom HTTPS"):
            pipeline._validate_runtime_environment(
                {**environment, "KIWOM_REST_BASE_URL": "http://example.invalid"},
                public_api_base="http://127.0.0.1:8100",
                skip_deploy=True,
            )
        with self.assertRaisesRegex(RuntimeError, "CLOUDFLARE_API_TOKEN"):
            pipeline._validate_runtime_environment(
                environment,
                public_api_base="http://127.0.0.1:8100",
                skip_deploy=False,
            )

    def test_non_public_stages_do_not_receive_broker_or_cloudflare_secrets(self) -> None:
        environment = {
            "KIWOM_REST_APP_KEY": "app-key",
            "KIWOM_REST_APP_SECRET": "app-secret",
            "KIWOM_REST_ACCESS_TOKEN": "access-token",
            "CLOUDFLARE_API_TOKEN": "cloudflare-token",
            "SAFE_VALUE": "kept",
        }
        sanitized = pipeline._without_secrets(environment)
        self.assertEqual(sanitized, {"SAFE_VALUE": "kept"})
        deploy_environment = pipeline._without_secrets(environment, include_cloudflare=True)
        self.assertEqual(deploy_environment, {"CLOUDFLARE_API_TOKEN": "cloudflare-token", "SAFE_VALUE": "kept"})

    def test_dry_run_includes_build_quality_and_optional_deploy_stages(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            rest_env = root / "kiwoom.rest.env"
            pipeline_env = root / "public_pipeline.env"
            rest_env.write_text("KIWOM_REST_APP_KEY=placeholder\nKIWOM_REST_APP_SECRET=placeholder\n", encoding="utf-8")
            pipeline_env.write_text("KIWOM_PIPELINE_SKIP_DEPLOY=1\n", encoding="utf-8")
            args = argparse.Namespace(
                project_root=root,
                rest_env_file=rest_env,
                pipeline_env_file=pipeline_env,
                public_api_base="",
                deployment_mode="production",
                status_path=root / "status.json",
                reuse_current_cache=False,
                skip_deploy=False,
                dry_run=True,
            )
            with mock.patch.dict(os.environ, {}, clear=True):
                self.assertEqual(pipeline.run_pipeline(args), 0)
            payload = pipeline.json.loads((root / "status.json").read_text(encoding="utf-8"))
            self.assertEqual(payload["status"], "dry_run")
            self.assertIn("public_web_build", payload["planned_stages"])
            self.assertIn("public_bundle_quality", payload["planned_stages"])
            self.assertNotIn("public_deploy", payload["planned_stages"])


if __name__ == "__main__":
    unittest.main()
