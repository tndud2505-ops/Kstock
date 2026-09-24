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
import os
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from scripts.aws_public_source_snapshot import prepare_identity, prepare_source, run

PRIVATE_FILES = ('kiwoom.rest.execution.env', 'kiwoom.rest.execution.allowlist.env',
                 'linux_autotrade.env', 'cache/candidate_score_deployment_profile.json')
LOCKS = ('aws_deploy_harness.lock','aws_runtime_recreation.lock',
         'linux_morning_pipeline.lock','partitioned_heavy_work.lock')
CANONICAL_ORIGIN = 'https://github.com/tndud2505-ops/Kstock.git'


def verify_canonical_target(target: str) -> str:
    """Verify the public target without changing the private checkout's remote.

    The installed runtime may legitimately retain an offline migration bundle
    as origin. That bundle cannot attest to current canonical main. Keep the
    canonical HTTPS probe mandatory and non-interactive; missing authentication
    must stop promotion before any image or service mutation.
    """
    environment = dict(os.environ, GIT_TERMINAL_PROMPT='0')
    result = subprocess.run(
        ['git', 'ls-remote', '--exit-code', CANONICAL_ORIGIN, 'refs/heads/main'],
        env=environment, capture_output=True, text=True, encoding='utf-8',
        errors='replace', timeout=30, check=False,
    )
    if result.returncode:
        raise RuntimeError('Canonical main verification failed; configure approved read-only GitHub access on AWS before public source promotion')
    if result.stdout.strip() != f'{target}\trefs/heads/main':
        raise RuntimeError('Target is not current approved canonical main')
    return CANONICAL_ORIGIN


def write_report(path: Path, payload: dict) -> None:
    temporary=path.with_suffix('.tmp')
    temporary.write_text(json.dumps(payload,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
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
            'health':item['State'].get('Health',{}).get('Status'),'running':item['State']['Running']}
    if set(containers)!={'public-api','trading-api','trading-scheduler','morning-pipeline'}:
        raise RuntimeError('Expected exactly the four existing primary services')
    if any(not c['running'] or c['health']!='healthy' for c in containers.values()):
        raise RuntimeError('Public source promotion requires healthy existing services')
    return {'commit':run(['git','-C',str(root),'rev-parse','HEAD']), 'services':containers,
            'private_files':{p:hashlib.sha256((root/p).read_bytes()).hexdigest() for p in PRIVATE_FILES}}


def assert_preserved(before: dict, after: dict) -> None:
    if before['commit']!=after['commit'] or before['private_files']!=after['private_files']:
        raise RuntimeError('Shared source or protected private configuration changed')
    for name in ('public-api','trading-api','trading-scheduler'):
        if before['services'][name]!=after['services'][name]:
            raise RuntimeError(f'Unrelated runtime changed during public promotion: {name}')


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


def execute(args: argparse.Namespace) -> int:
    if os.name!='posix': raise RuntimeError('This bounded source handoff runs on the AWS Linux host')
    import fcntl
    root=args.project_root.resolve(); bundle=args.bundle.resolve()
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
    with ExitStack() as stack:
        for name in LOCKS:
            handle=stack.enter_context((root/'tmp'/name).open('a+'))
            try: fcntl.flock(handle.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError: raise RuntimeError(f'An existing owner is active: {name}')
        try:
            if marker.exists(): raise RuntimeError('An existing runtime image/source transition is unresolved')
            before=runtime_snapshot(root);report['before']=before
            if before['commit']!=args.expected_runtime_commit: raise RuntimeError('Shared runtime source changed since review')
            publisher=before['services']['morning-pipeline'];validate_public_switches(publisher['id'])
            mutable=publisher['image_ref']
            if '@' in mutable: raise RuntimeError('Existing publisher does not use the expected Compose-managed image tag')
            if json.loads(run(['docker','image','inspect',mutable]))[0]['Id']!=publisher['image']:
                raise RuntimeError('Publisher mutable image tag and running image disagree')
            prepared=prepare_source(root,bundle,args.ref,args.target_commit,args.expected_runtime_commit,directory)
            report['source']=prepared
            origin=verify_canonical_target(args.target_commit)
            identity=prepare_identity(Path(prepared['git_dir']),Path(prepared['source']),args.target_commit,
                                      args.expected_runtime_commit,directory,origin,prepared['changed_paths'])
            report['status']='verified_plan';write_report(receipt,report)
            if not args.apply: return 0
            base_image=f'kstock-public-source:build-{args.target_commit}'
            image=f'kstock-public-source:{args.target_commit}'
            with (directory/'build.log').open('w',encoding='utf-8') as log:
                subprocess.run(['docker','build','--build-arg',f'KSTOCK_SOURCE_COMMIT={args.target_commit}',
                                '-t',base_image,str(prepared['source'])],stdout=log,stderr=subprocess.STDOUT,check=True,timeout=1200)
                dockerfile=f'FROM {base_image}\nCOPY git/ /opt/kstock/public-source.git/\nCOPY public-source.json /opt/kstock/public-source.json\nENV KSTOCK_PUBLIC_SOURCE_GIT_DIR=/opt/kstock/public-source.git\n'
                subprocess.run(['docker','build','-t',image,'-f','-',str(identity)],input=dockerfile,text=True,
                                stdout=log,stderr=subprocess.STDOUT,check=True,timeout=300)
            report['built_image']=json.loads(run(['docker','image','inspect',image]))[0]['Id']
            verification="import os,json; from pathlib import Path; from scripts.run_linux_morning_pipeline import _release_source_identity; print(json.dumps({'public_identity':_release_source_identity(Path('/app'),os.environ)}))"
            report['image_verification']=json.loads(run(['docker','run','--rm','--network','none',image,'python','-c',verification]))
            if report['image_verification']['public_identity']!=[args.target_commit,'main']:
                raise RuntimeError('Built image source verification failed')
            assert_preserved(before,runtime_snapshot(root))
            rollback=f'kstock-public-source:rollback-{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}'
            run(['docker','tag',publisher['image'],rollback]);report['rollback_image']=rollback
            with marker.open('x',encoding='utf-8') as stream:
                stream.write(f'status=public_source_transition\ntarget_commit={args.target_commit}\nprevious_image={publisher["image"]}\nreceipt={receipt}\n')
            marker_owned=True
            run(['docker','tag',image,mutable]);mutated=True
            report['status']='recreating_existing_publisher';write_report(receipt,report)
            run(['docker','compose','up','-d','--no-build','--no-deps','--force-recreate','--wait','morning-pipeline'],cwd=root)
            after=runtime_snapshot(root);assert_preserved(before,after)
            actual=after['services']['morning-pipeline']
            if actual['image']!=report['built_image'] or actual['revision']!=args.target_commit:
                raise RuntimeError('Existing publisher did not activate the target image')
            validate_public_switches(actual['id'])
            report['runtime_verification']=json.loads(run(['docker','exec',actual['id'],'python','-c',verification]))
            if report['runtime_verification']['public_identity']!=[args.target_commit,'main']:
                raise RuntimeError('Running public source identity mismatch')
            report.update(status='source_promoted',after=after,finished_at=datetime.now(timezone.utc).isoformat(),
                          publication='not_executed_by_source_handoff',scheduler='existing morning-pipeline; schedule unchanged')
            marker.unlink();marker_owned=False;write_report(receipt,report)
            return 0
        except Exception as exc:
            report.update(status='failed',error=f'{type(exc).__name__}: {exc}')
            if mutated and before:
                try:
                    prior=before['services']['morning-pipeline']
                    run(['docker','tag',prior['image'],prior['image_ref']])
                    run(['docker','compose','up','-d','--no-build','--no-deps','--force-recreate','--wait','morning-pipeline'],cwd=root)
                    after=runtime_snapshot(root);assert_preserved(before,after)
                    if after['services']['morning-pipeline']['image']!=prior['image']: raise RuntimeError('Rollback image mismatch')
                    report['rollback']='verified';marker.unlink();marker_owned=False
                except Exception as rollback_error: report['rollback_error']=str(rollback_error)
            elif marker_owned:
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
    args=parser.parse_args()
    try: return execute(args)
    except Exception as exc: print(f'{type(exc).__name__}: {exc}',file=sys.stderr);return 1


if __name__=='__main__':
    raise SystemExit(main())
