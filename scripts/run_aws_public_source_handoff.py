"""Promote only the existing morning-pipeline for a verified public-only diff.

No checkout advance, private service recreation, credential/profile edit, engine
request, new scheduler, or Cloudflare shortcut. Publication remains the existing
run_linux_morning_pipeline full export/quality/seal/browser/deploy transaction.
"""
from __future__ import annotations

import argparse
from contextlib import ExitStack
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from scripts.aws_public_source_snapshot import prepare_identity, prepare_source, run

PRIVATE_FILES = ('kiwoom.rest.execution.env', 'kiwoom.rest.execution.allowlist.env',
                 'linux_autotrade.env', 'cache/candidate_score_deployment_profile.json')
LOCKS = ('aws_deploy_harness.lock','aws_runtime_recreation.lock',
         'linux_morning_pipeline.lock','partitioned_heavy_work.lock')
CANONICAL_ORIGIN = 'https://github.com/tndud2505-ops/Kstock.git'
CANONICAL_SSH_ORIGIN = 'ssh://git@github.com/tndud2505-ops/Kstock.git'
PUBLIC_KEY_PATH = '/run/kstock-github/key'
PUBLIC_HOSTS_PATH = '/run/kstock-github/known_hosts'


def validate_public_calculation(project_root: Path, prepared: dict) -> None:
    """Admit the effective source against the installed seal without rebinding it."""
    from scripts.run_aws_release_handoff import _calculation_identity_at
    from domains.strategy_parameters.deployment_profile import _validate_deployment_score_profile

    calculation_id = _calculation_identity_at(Path(prepared['git_dir']), prepared['effective_commit'])
    installed = json.loads((project_root/'cache/candidate_score_deployment_profile.json').read_text(encoding='utf-8-sig'))
    _validate_deployment_score_profile(
        installed, expected_source_commit=prepared['effective_commit'],
        require_decision_context=True, expected_calculation_id=calculation_id,
    )


def acquire_existing_lock(handle, name: str, *, deadline: float | None = None) -> None:
    """Wait only for ordinary owners to release the same existing lock."""
    import fcntl
    while True:
        if deadline is not None and time.monotonic() >= deadline:
            raise RuntimeError(f'Idle wait expired: {name}')
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            return
        except BlockingIOError:
            remaining = 0.0 if deadline is None else deadline - time.monotonic()
            if remaining <= 0:
                raise RuntimeError(f'An existing owner is active: {name}') from None
            time.sleep(min(0.1, remaining))


def github_ssh_command(key: Path, known_hosts: Path) -> str:
    return shlex.join(['ssh', '-i', str(key), '-o', 'IdentitiesOnly=yes',
                      '-o', 'BatchMode=yes', '-o', 'StrictHostKeyChecking=yes',
                      '-o', f'UserKnownHostsFile={known_hosts}'])


def public_auth_override(key: Path, known_hosts: Path) -> dict:
    """Only the existing publisher receives the repository read-only identity."""
    return {'services': {'morning-pipeline': {'volumes': [
        {'type': 'bind', 'source': str(key), 'target': PUBLIC_KEY_PATH, 'read_only': True},
        {'type': 'bind', 'source': str(known_hosts), 'target': PUBLIC_HOSTS_PATH, 'read_only': True},
    ], 'environment': {'GIT_SSH_COMMAND': github_ssh_command(Path(PUBLIC_KEY_PATH), Path(PUBLIC_HOSTS_PATH))}}}}


def cache_only_auth_override(managed: dict, project_root: Path) -> tuple[dict, Path, Path]:
    """Project only the already approved repository reader into the one-off."""
    publisher = managed['services']['morning-pipeline']
    mounts = publisher.get('volumes', [])
    selected = {}
    for destination in (PUBLIC_KEY_PATH, PUBLIC_HOSTS_PATH):
        matches = [m for m in mounts if isinstance(m, dict) and m.get('target') == destination]
        if len(matches) != 1 or matches[0].get('type') != 'bind' or matches[0].get('read_only') is not True:
            raise RuntimeError('The approved GitHub reader requires exact read-only mounts')
        source = Path(matches[0]['source'])
        if not source.is_absolute() or source.is_symlink() or source.resolve().is_relative_to(project_root.resolve()):
            raise RuntimeError('GitHub reader files must remain outside the checkout')
        selected[destination] = source.resolve()
    expected = github_ssh_command(Path(PUBLIC_KEY_PATH), Path(PUBLIC_HOSTS_PATH))
    if shlex.split(publisher.get('environment', {}).get('GIT_SSH_COMMAND', '')) != shlex.split(expected):
        raise RuntimeError('The GitHub reader must retain strict host and identity checks')
    key, hosts = selected[PUBLIC_KEY_PATH], selected[PUBLIC_HOSTS_PATH]
    projection = public_auth_override(key, hosts)['services']['morning-pipeline']
    return {'services': {'public-release': projection}}, key, hosts


def verify_canonical_target(target: str, *, key: Path | None = None, known_hosts: Path | None = None) -> str:
    """Verify the public target without changing the private checkout's remote.

    The installed runtime may legitimately retain an offline migration bundle
    as origin. That bundle cannot attest to current canonical main. Keep the
    canonical HTTPS probe mandatory and non-interactive; missing authentication
    must stop promotion before any image or service mutation.
    """
    environment = dict(os.environ, GIT_TERMINAL_PROMPT='0')
    origin = CANONICAL_ORIGIN
    if key is not None:
        if known_hosts is None or not key.is_file() or not known_hosts.is_file():
            raise RuntimeError('Repository read-only key and verified known-hosts file are required')
        if key.stat().st_mode & 0o077:
            raise RuntimeError('Repository read-only key must be owner-only')
        environment['GIT_SSH_COMMAND'] = github_ssh_command(key, known_hosts)
        origin = CANONICAL_SSH_ORIGIN
    result = subprocess.run(
        ['git', 'ls-remote', '--exit-code', origin, 'refs/heads/main'],
        env=environment, capture_output=True, text=True, encoding='utf-8',
        errors='replace', timeout=30, check=False,
    )
    if result.returncode:
        raise RuntimeError('Canonical main verification failed; configure approved read-only GitHub access on AWS before public source promotion')
    if result.stdout.strip() != f'{target}\trefs/heads/main':
        raise RuntimeError('Target is not current approved canonical main')
    return origin


def write_report(path: Path, payload: dict) -> None:
    temporary=path.with_suffix('.tmp')
    temporary.write_text(json.dumps(payload,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    os.replace(temporary,path)


def atomic_private_bytes(path: Path, payload: bytes) -> None:
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=path.name+'.', delete=False) as stream:
        temporary=Path(stream.name)
        os.chmod(temporary,0o600)
        stream.write(payload);stream.flush();os.fsync(stream.fileno())
    os.replace(temporary,path)


def runtime_snapshot(root: Path) -> dict:
    ids=run(['docker','compose','ps','-q'],cwd=root).splitlines()
    containers={}
    for cid in ids:
        item=json.loads(run(['docker','inspect',cid]))[0]
        labels=item['Config'].get('Labels') or {}
        if labels.get('com.docker.compose.oneoff','').lower()=='true': continue
        service=labels.get('com.docker.compose.service')
        if service in containers: raise RuntimeError('Ambiguous primary Compose service')
        containers[service]={'id':item['Id'],'image':item['Image'],'image_ref':item['Config']['Image'],
            'started_at':item['State']['StartedAt'],'revision':labels.get('org.opencontainers.image.revision'),
            'health':item['State'].get('Health',{}).get('Status'),'running':item['State']['Running'],
            'restart_count':item['RestartCount'],'oom_killed':item['State'].get('OOMKilled',False),
            'host_config_sha256':hashlib.sha256(json.dumps(item['HostConfig'],sort_keys=True).encode()).hexdigest(),
            'memory':item['HostConfig']['Memory'],'memory_swap':item['HostConfig']['MemorySwap'],
            'cgroup_parent':item['HostConfig'].get('CgroupParent',''),
            'oom_score_adj':item['HostConfig']['OomScoreAdj']}
    if set(containers)!={'public-api','trading-api','trading-scheduler','morning-pipeline'}:
        raise RuntimeError('Expected exactly the four existing primary services')
    # The publisher is the intended OOM victim (+500) and is recreated by this
    # handoff, which clears its sticky OOMKilled flag; only private OOM blocks.
    if any(not c['running'] for c in containers.values()) or any(
            containers[name]['oom_killed'] for name in ('public-api','trading-api','trading-scheduler')):
        raise RuntimeError('Public source promotion requires running services without private OOM failure')
    # The replaced publisher's health is re-proven by `up --wait`; an unhealthy
    # publisher must stay replaceable so its own fix can be delivered.
    if containers['public-api']['health']!='healthy':
        raise RuntimeError('Public source promotion requires a healthy public API')
    return {'commit':run(['git','-C',str(root),'rev-parse','HEAD']), 'services':containers,
            'private_files':{p:hashlib.sha256((root/p).read_bytes()).hexdigest() for p in PRIVATE_FILES}}


def assert_preserved(before: dict, after: dict) -> None:
    if before['commit']!=after['commit'] or before['private_files']!=after['private_files']:
        raise RuntimeError('Shared source or protected private configuration changed')
    for name in ('public-api','trading-api','trading-scheduler'):
        # Private health can recover or retain a prior task failure independently
        # of this public-only recreation. Keep it in the receipt, but compare the
        # actual process/image/configuration and restart/OOM evidence exactly.
        prior={k:v for k,v in before['services'][name].items() if k!='health'}
        current={k:v for k,v in after['services'][name].items() if k!='health'}
        if prior!=current:
            raise RuntimeError(f'Unrelated runtime changed during public promotion: {name}')
    for field in ('memory','memory_swap','cgroup_parent','oom_score_adj'):
        if before['services']['morning-pipeline'].get(field)!=after['services']['morning-pipeline'].get(field):
            raise RuntimeError('Publisher memory limits changed during public promotion')


def validate_public_switches(cid: str) -> None:
    item=json.loads(run(['docker','inspect',cid]))[0]
    env=dict(v.split('=',1) for v in item['Config'].get('Env',[]) if '=' in v)
    for key in ('KIWOM_LINUX_EMBEDDED_TRADING_EVENTS_ENABLED','KIWOM_LINUX_PIPELINE_RUN_ON_START',
                'KIWOM_LINUX_PIPELINE_RECOVER_ON_START','KIWOM_LINUX_AUTOTRADE_RUN_ON_START'):
        if env.get(key)!='0': raise RuntimeError(f'Public-only promotion requires the existing {key}=0')
    if env.get('KIWOM_RESEARCH_ONLY_API')!='1': raise RuntimeError('Publisher is not read-only')


def configure_compose_credential_path() -> None:
    # Read the path only, not the credential or execution-env contents.
    key='KSTOCK_KIWOOM_REST_ENV_FILE'
    if not os.environ.get(key):
        config=Path(os.environ.get('KSTOCK_RUNTIME_ENV_FILE',str(Path.home()/'.config/kstock/runtime.env')))
        for line in config.read_text(encoding='utf-8').splitlines():
            if line.startswith(key+'='): os.environ[key]=line.split('=',1)[1].strip(); break
    if not os.environ.get(key): raise RuntimeError('The installed external credential path is missing')


def reviewed_compose_files(root: Path, override: Path, existing: str, services: dict) -> list[Path]:
    """Retain an installed memory-only overlay without changing live limits."""
    entries=[line.split('=',1)[1].strip().strip('"\'') for line in existing.splitlines() if line.startswith('COMPOSE_FILE=')]
    if len(entries)>1: raise RuntimeError('Ambiguous Compose configuration')
    expected=[root/'compose.yaml',override]
    files=[Path(value) for value in entries[0].split(os.pathsep)] if entries else expected
    if files[:2]!=expected: raise RuntimeError('An existing Compose override must be reviewed before public promotion')
    effective_settings={}
    for path in files[2:]:
        if not path.is_absolute() or path.is_symlink() or path.resolve().is_relative_to(root.resolve()):
            raise RuntimeError('Memory preservation overlay must remain an external regular file')
        if not path.is_file() or path.stat().st_size>65536 or (os.name=='posix' and path.stat().st_mode & 0o022):
            raise RuntimeError('Unsafe memory preservation overlay')
        payload=json.loads(path.read_text(encoding='utf-8'))
        if set(payload)!={'services'} or not payload['services']:
            raise RuntimeError('Only installed service memory limits may be preserved')
        for name, settings in payload['services'].items():
            if name not in services or not {'mem_limit','memswap_limit'}.issubset(settings) \
                or set(settings)-{'mem_limit','memswap_limit','cgroup_parent','oom_score_adj'}:
                raise RuntimeError('Overlay changes more than installed memory limits')
            effective_settings.setdefault(name,{}).update(settings)
    # Compose applies scalar settings in file order. Older recovery overlays
    # may be superseded by the installed shared memory pool configuration.
    for name,settings in effective_settings.items():
        installed={'mem_limit':services[name]['memory'],'memswap_limit':services[name]['memory_swap'],
                   'cgroup_parent':services[name].get('cgroup_parent',''),
                   'oom_score_adj':services[name].get('oom_score_adj',0)}
        if any(value!=installed[key] for key,value in settings.items()):
            raise RuntimeError('Overlay differs from actual installed memory limits')
    return files


def execute(args: argparse.Namespace) -> int:
    if os.name!='posix': raise RuntimeError('This bounded source handoff runs on the AWS Linux host')
    wait_seconds = float(getattr(args, 'wait_for_idle_seconds', 0))
    if not math.isfinite(wait_seconds) or wait_seconds < 0:
        raise RuntimeError('Idle wait must be a finite nonnegative duration')
    root=args.project_root.resolve(); bundle=args.bundle.resolve()
    key=args.github_key.resolve() if args.github_key else None
    hosts=args.github_known_hosts.resolve() if args.github_known_hosts else None
    if (key is None) != (hosts is None):
        raise RuntimeError('Specify both repository read-only key and verified known hosts')
    if key and key.is_relative_to(root):
        raise RuntimeError('Repository read-only key must remain outside the checkout')
    compose=['docker','compose']
    override=Path.home()/'.config/kstock/public-source.compose.json'
    if override.is_symlink() or (root/'.env').is_symlink():
        raise RuntimeError('Managed Compose configuration must not be a symlink')
    previous_override=override.read_bytes() if override.exists() else None
    override_written=False
    compose_env=root/'.env'
    previous_compose_env=compose_env.read_bytes() if compose_env.exists() else None
    compose_env_written=False
    compose_files=f'{root / "compose.yaml"}:{override}'
    if key:
        # Docker Compose reads this ignored operational file on every ordinary
        # recreation, not only when this handoff passes explicit -f arguments.
        existing=(previous_compose_env or b'').decode('utf-8')
        for line in existing.splitlines():
            if line.startswith('COMPOSE_FILE=') and previous_override is None:
                raise RuntimeError('The configured prior public Compose override is missing; restore it before promotion')
        if subprocess.run(['git','-C',str(root),'check-ignore','-q','.env']).returncode:
            raise RuntimeError('Operational Compose .env must be ignored by Git')
    for commit in (args.target_commit,args.expected_runtime_commit):
        if not re.fullmatch(r'[0-9a-f]{40}',commit): raise RuntimeError('Exact source commits are required')
    if hashlib.sha256(bundle.read_bytes()).hexdigest()!=args.bundle_sha256:
        raise RuntimeError('Source bundle hash mismatch')
    if not args.ref.startswith('refs/heads/') or any(c.isspace() for c in args.ref):
        raise RuntimeError('An exact branch ref in the verified bundle is required')
    configure_compose_credential_path()
    directory=args.output.resolve(); directory.mkdir(parents=True,exist_ok=False)
    report={'started_at':datetime.now(timezone.utc).isoformat(),'status':'preflight','apply':args.apply,
            'target_commit':args.target_commit,'bundle_sha256':args.bundle_sha256,'private_actions':[]}
    receipt=directory/'receipt.json';write_report(receipt,report)
    marker=root/'tmp/prebuild_image_tag_restore.required'
    mutated=False; before=None; marker_owned=False
    deadline = time.monotonic() + wait_seconds if wait_seconds > 0 else None
    with ExitStack() as stack:
        lock_descriptors = {}
        for name in LOCKS:
            handle=stack.enter_context((root/'tmp'/name).open('a+'))
            acquire_existing_lock(handle, name, deadline=deadline)
            lock_descriptors[name] = handle.fileno()
        try:
            if marker.exists(): raise RuntimeError('An existing runtime image/source transition is unresolved')
            before=runtime_snapshot(root);report['before']=before
            if key:
                files=reviewed_compose_files(root,override,existing,before['services'])
                compose_files=':'.join(str(path) for path in files)
                for path in files: compose+=['-f',str(path)]
                report['preserved_compose_files']=[str(path) for path in files]
            if before['commit']!=args.expected_runtime_commit: raise RuntimeError('Shared runtime source changed since review')
            publisher=before['services']['morning-pipeline'];validate_public_switches(publisher['id'])
            mutable=publisher['image_ref']
            if '@' in mutable: raise RuntimeError('Existing publisher does not use the expected Compose-managed image tag')
            if json.loads(run(['docker','image','inspect',mutable]))[0]['Id']!=publisher['image']:
                raise RuntimeError('Publisher mutable image tag and running image disagree')
            prepared=prepare_source(root,bundle,args.ref,args.target_commit,args.expected_runtime_commit,directory,
                                    public_projection=getattr(args,'public_projection',False))
            report['source']=prepared
            # Use the reviewed projected helper, including bootstrap from older
            # installed source; carry the exact locks already owned by this parent.
            storage_environment = dict(os.environ)
            storage_fds = (lock_descriptors['aws_deploy_harness.lock'],
                           lock_descriptors['aws_runtime_recreation.lock'])
            storage_environment.update(KSTOCK_DEPLOY_LOCK_FD=str(storage_fds[0]),
                                       KSTOCK_RUNTIME_RECREATION_LOCK_FD=str(storage_fds[1]))
            storage_script = Path(prepared['source'])/'scripts/prune_kstock_docker_artifacts.py'
            storage = subprocess.run(
                [sys.executable, str(storage_script), '--project-root', str(root),
                 '--mode', 'storage', '--execute'],
                capture_output=True, text=True, check=False,
                env=storage_environment, pass_fds=storage_fds, timeout=600,
            )
            report['storage_admission'] = {'exit_code': storage.returncode,
                'receipt': storage.stdout.strip()[-4000:], 'error': storage.stderr.strip()[-1000:]}
            write_report(receipt,report)
            if storage.returncode:
                raise RuntimeError('Public source build refused: host storage admission failed')
            origin=verify_canonical_target(args.target_commit,key=key,known_hosts=hosts)
            effective=prepared['effective_commit']
            validate_public_calculation(root,prepared)
            identity=prepare_identity(Path(prepared['git_dir']),Path(prepared['source']),effective,
                                      args.expected_runtime_commit,directory,origin,prepared['changed_paths'])
            proof_path=identity/'public-source.json'
            proof=json.loads(proof_path.read_text(encoding='utf-8'))
            proof.update(approved_main_commit=args.target_commit, retained_runtime_paths=prepared['retained_runtime_paths'])
            write_report(proof_path,proof)
            report['status']='verified_plan';write_report(receipt,report)
            if not args.apply: return 0
            base_image=f'kstock-public-source:build-{effective}'
            image=f'kstock-public-source:{effective}'
            with (directory/'build.log').open('w',encoding='utf-8') as log:
                # Cold base-image builds on the shared host were still progressing
                # at the former 20-minute deadline. Keep one bounded
                # build budget without making success depend on a warm cache.
                subprocess.run(['docker','build','--build-arg',f'KSTOCK_SOURCE_COMMIT={effective}',
                                '-t',base_image,str(prepared['source'])],stdout=log,stderr=subprocess.STDOUT,check=True,timeout=1800)
                ssh_install='RUN apt-get update && apt-get install -y --no-install-recommends openssh-client && rm -rf /var/lib/apt/lists/*\n' if key else ''
                dockerfile=f'FROM {base_image}\n{ssh_install}COPY git/ /opt/kstock/public-source.git/\nCOPY public-source.json /opt/kstock/public-source.json\nENV KSTOCK_PUBLIC_SOURCE_GIT_DIR=/opt/kstock/public-source.git\n'
                subprocess.run(['docker','build','-t',image,'-f','-',str(identity)],input=dockerfile,text=True,
                                stdout=log,stderr=subprocess.STDOUT,check=True,timeout=300)
            report['built_image']=json.loads(run(['docker','image','inspect',image]))[0]['Id']
            verification="import os,json; from pathlib import Path; from scripts.run_linux_morning_pipeline import _release_source_identity; print(json.dumps({'public_identity':_release_source_identity(Path('/app'),os.environ)}))"
            report['image_verification']=json.loads(run(['docker','run','--rm','--network','none',image,'python','-c',verification]))
            if report['image_verification']['public_identity']!=[effective,'main']:
                raise RuntimeError('Built image source verification failed')
            # Compile the projected public tree, whose retained runtime blobs can
            # differ from the locally typechecked main checkout.
            typecheck_log=directory/'public-ui-typecheck.log'
            report['public_ui_typecheck']={'status':'running','log':str(typecheck_log)}
            with typecheck_log.open('w',encoding='utf-8') as log:
                subprocess.run(['docker','run','--rm','--network','none','--workdir','/app/public-web',
                                image,'node','./node_modules/typescript/bin/tsc','--noEmit'],
                               stdout=log,stderr=subprocess.STDOUT,check=True,timeout=300)
            report['public_ui_typecheck']['status']='passed'
            assert_preserved(before,runtime_snapshot(root))
            rollback=f'kstock-public-source:rollback-{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}'
            run(['docker','tag',publisher['image'],rollback]);report['rollback_image']=rollback
            report['previous_compose_configuration']={}
            for label,path,content in [('override',override,previous_override),('dotenv',compose_env,previous_compose_env)]:
                backup=directory/f'previous-{label}.backup'
                if content is not None: atomic_private_bytes(backup,content)
                report['previous_compose_configuration'][label]={'path':str(path),'existed':content is not None,'backup':str(backup) if content is not None else None}
            write_report(receipt,report)
            with marker.open('x',encoding='utf-8') as stream:
                stream.write(f'status=public_source_transition\ntarget_commit={args.target_commit}\nprevious_image={publisher["image"]}\nreceipt={receipt}\n')
            marker_owned=True
            if key:
                override.parent.mkdir(parents=True,exist_ok=True)
                write_report(override,public_auth_override(key,hosts))
                override_written=True
                retained=[line for line in existing.splitlines() if not line.startswith('COMPOSE_FILE=')]
                atomic_private_bytes(compose_env,('\n'.join([*retained,f'COMPOSE_FILE={compose_files}'])+'\n').encode('utf-8'))
                compose_env_written=True
                report['public_auth']={'kind':'repository_read_only_deploy_key','compose_override':str(override)}
            run(['docker','tag',image,mutable]);mutated=True
            report['status']='recreating_existing_publisher';write_report(receipt,report)
            run(compose+['up','-d','--no-build','--no-deps','--force-recreate','--wait','morning-pipeline'],cwd=root)
            after=runtime_snapshot(root);assert_preserved(before,after)
            actual=after['services']['morning-pipeline']
            if actual['image']!=report['built_image'] or actual['revision']!=effective:
                raise RuntimeError('Existing publisher did not activate the target image')
            validate_public_switches(actual['id'])
            report['runtime_verification']=json.loads(run(['docker','exec',actual['id'],'python','-c',verification]))
            if report['runtime_verification']['public_identity']!=[effective,'main']:
                raise RuntimeError('Running public source identity mismatch')
            remote_check="import os; from pathlib import Path; from scripts.run_linux_morning_pipeline import _assert_scheduled_public_source_ready; _assert_scheduled_public_source_ready(Path('/app'),dict(os.environ)); print('installed_source_verified')"
            verify_canonical_target(args.target_commit,key=key,known_hosts=hosts)
            report['runtime_remote_main']=run(['docker','exec',actual['id'],'python','-c',remote_check])
            report.update(status='source_promoted',after=after,finished_at=datetime.now(timezone.utc).isoformat(),
                          publication='not_executed_by_source_handoff',scheduler='existing morning-pipeline; schedule unchanged')
            marker.unlink();marker_owned=False
            cleanup_script=Path(prepared['source'])/'scripts/prune_kstock_docker_artifacts.py'
            cleanup=subprocess.run(
                [sys.executable,str(cleanup_script),'--project-root',str(root),
                 '--rollback-keep','1','--public-source-rollback-keep','1','--mode','all','--execute'],
                capture_output=True,text=True,encoding='utf-8',errors='replace',check=False,
                env=storage_environment, pass_fds=storage_fds,
            )
            report['docker_artifact_cleanup']={
                'status':'ok' if cleanup.returncode==0 else 'warning',
                'exit_code':cleanup.returncode,
                'receipt':cleanup.stdout.strip()[-4000:],
                'error':cleanup.stderr.strip()[-1000:],
            }
            write_report(receipt,report)
            return 0
        except Exception as exc:
            report.update(status='failed',error=f'{type(exc).__name__}: {exc}')
            if mutated and before:
                try:
                    if override_written:
                        if previous_override is None: override.unlink()
                        else: override.write_bytes(previous_override)
                    if compose_env_written:
                        if previous_compose_env is None: compose_env.unlink()
                        else: compose_env.write_bytes(previous_compose_env)
                    prior=before['services']['morning-pipeline']
                    run(['docker','tag',prior['image'],prior['image_ref']])
                    rollback_compose=compose if previous_override is not None else ['docker','compose']
                    run(rollback_compose+['up','-d','--no-build','--no-deps','--force-recreate','--wait','morning-pipeline'],cwd=root)
                    after=runtime_snapshot(root);assert_preserved(before,after)
                    if after['services']['morning-pipeline']['image']!=prior['image']: raise RuntimeError('Rollback image mismatch')
                    report['rollback']='verified';marker.unlink();marker_owned=False
                except Exception as rollback_error: report['rollback_error']=str(rollback_error)
            elif marker_owned:
                if override_written:
                    if previous_override is None: override.unlink()
                    else: override.write_bytes(previous_override)
                if compose_env_written:
                    if previous_compose_env is None: compose_env.unlink()
                    else: compose_env.write_bytes(previous_compose_env)
                marker.unlink();marker_owned=False
            write_report(receipt,report)
            raise


def main() -> int:
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project-root',type=Path,required=True)
    parser.add_argument('--bundle',type=Path,required=True)
    parser.add_argument('--bundle-sha256',required=True)
    parser.add_argument('--ref',required=True)
    parser.add_argument('--target-commit',required=True)
    parser.add_argument('--expected-runtime-commit',required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--apply',action='store_true')
    parser.add_argument('--public-projection',action='store_true',
                        help='Project only allowlisted public paths from main; retain every other runtime blob and record the derived identity')
    parser.add_argument('--wait-for-idle-seconds', type=float, default=0,
                        help='Bounded admission wait for existing locks; does not interrupt their owners')
    parser.add_argument('--github-key',type=Path,help='Existing repository read-only deploy key; never copied into the image')
    parser.add_argument('--github-known-hosts',type=Path,help='GitHub host keys verified against the official fingerprints')
    args=parser.parse_args()
    try: return execute(args)
    except Exception as exc: print(f'{type(exc).__name__}: {exc}',file=sys.stderr);return 1


if __name__=='__main__':
    raise SystemExit(main())
