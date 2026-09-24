"""Image-owned Git identity for an independently promoted public publisher.

Only the public release guards use this environment. Scanner/profile readers and
private services retain the shared checkout identity; no execution pin is moved.
"""
from __future__ import annotations

import os
import json
from pathlib import Path
import re
import subprocess
from typing import Mapping

PUBLIC_GIT_PATH = Path('/opt/kstock/public-source.git')
IMAGE_COMMIT_PATH = Path('/opt/kstock/source-commit')


def public_git_environment(project_root: Path, environment: Mapping[str, str]) -> dict[str, str] | None:
    configured = str(environment.get('KSTOCK_PUBLIC_SOURCE_GIT_DIR') or '').strip()
    if not configured:
        return None  # Ordinary, unified source handoff keeps its existing guards.
    if Path(configured) != PUBLIC_GIT_PATH or PUBLIC_GIT_PATH.is_symlink():
        raise RuntimeError('The public Git identity must be owned by the immutable image')
    embedded = IMAGE_COMMIT_PATH.read_text(encoding='utf-8').strip()
    if not re.fullmatch(r'[0-9a-f]{40}', embedded):
        raise RuntimeError('The image has no exact public source commit')
    env = dict(os.environ)
    env.update(GIT_DIR=str(PUBLIC_GIT_PATH), GIT_WORK_TREE=str(project_root), GIT_OPTIONAL_LOCKS='0')
    result = subprocess.run(
        ['git', 'rev-parse', '--verify', 'HEAD'], cwd=project_root, env=env,
        capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=20, check=False,
    )
    if result.returncode or result.stdout.strip() != embedded:
        raise RuntimeError('Public Git metadata does not match the image source commit')
    return env


def verify_remote_main(project_root: Path, branch: str, commit: str, *, git_environment=None) -> None:
    """Do not trust a stale, read-only origin/main ref as proof of current main."""
    result = subprocess.run(
        ['git', 'ls-remote', '--exit-code', 'origin', f'refs/heads/{branch}'],
        cwd=project_root, env=git_environment, capture_output=True, text=True,
        encoding='utf-8', errors='replace', timeout=30, check=False,
    )
    expected = f'{commit}\trefs/heads/{branch}'
    if result.returncode or result.stdout.strip() != expected:
        raise RuntimeError('Production Pages source is not the verified current remote main; promote the public source before publishing')


def public_calculation_environment(project_root: Path, environment: Mapping[str, str]) -> dict[str, str]:
    """Preserve the existing sealed calculation profile for an unchanged engine.

    Public source promotion is admitted only when every calculation/execution
    source path is unchanged. Its image-owned receipt binds that compatibility
    to the still-active shared commit. This affects read-only collector/export
    children only; public build/seal identity remains the new public commit.
    """
    result = dict(environment)
    if not environment.get('KSTOCK_PUBLIC_SOURCE_GIT_DIR'):
        return result
    public_git_environment(project_root, environment)
    proof = json.loads((PUBLIC_GIT_PATH.parent / 'public-source.json').read_text(encoding='utf-8'))
    from scripts.aws_public_source_snapshot import validate_public_paths
    validate_public_paths(proof['changed_paths'])
    baseline = proof.get('calculation_source_commit', '')
    if (proof.get('version') != 1 or proof.get('private_source_unchanged') is not True
        or not re.fullmatch(r'[0-9a-f]{40}', baseline)
        or proof.get('public_source_commit') != IMAGE_COMMIT_PATH.read_text(encoding='utf-8').strip()):
        raise RuntimeError('The public image has no verified unchanged-calculation binding')
    shared_env = dict(os.environ)
    for key in ('GIT_DIR', 'GIT_WORK_TREE', 'GIT_INDEX_FILE'):
        shared_env.pop(key, None)
    shared = subprocess.run(['git','rev-parse','--verify','HEAD'],cwd=project_root,env=shared_env,
                            capture_output=True,text=True,encoding='utf-8',check=False,timeout=20)
    if shared.returncode or shared.stdout.strip() != baseline:
        raise RuntimeError('The shared calculation source changed; promote a coherent source image before collection')
    result.update(KSTOCK_SOURCE_COMMIT=baseline,
                  KSTOCK_PUBLIC_RELEASE_COMMIT=proof['public_source_commit'],
                  KIWOM_REST_LIVE_ORDERS='0', KIWOM_GATEWAY_ENABLE_LIVE_ORDERS='0',
                  KIWOOM_REST_TRADING_LIVE_ORDERS='0', KIWOM_LINUX_AUTOTRADE_ENABLED='0')
    return result
