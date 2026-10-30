"""Launch only the isolated research project, after the final production deploy receipt is verified.

This command does not deploy/restart production or activate an account. Review the
runbook first. The receipt argument records the independently verified prerequisite.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import uuid


POOL = Path('/sys/fs/cgroup/kstock.slice')
REPLAY_BYTES = 768 * 1024**2


def verify_memory_pool(root=POOL, *, require_headroom=True):
    """Use the already installed project budget; never create or resize it."""
    maximum = (root / 'memory.max').read_text().strip()
    swap = (root / 'memory.swap.max').read_text().strip()
    group_oom = (root / 'memory.oom.group').read_text().strip()
    if not maximum.isdecimal() or int(maximum) <= 0 or swap != '0' or group_oom != '0':
        raise ValueError('Kstock parent must retain an approved finite positive/no-swap budget without group OOM kill')
    current = int((root / 'memory.current').read_text())
    if require_headroom and int(maximum) - current < REPLAY_BYTES:
        raise ValueError('Insufficient Kstock pool headroom; defer research without changing production')
    return dict(path=str(root), memory_max=int(maximum), memory_current=current,
                memory_swap_max=int(swap), memory_oom_group=int(group_oom))


def verify_research_privileges(host):
    options = set(host.get('SecurityOpt') or [])
    if (host.get('CapAdd') or not options
            or not options <= {'no-new-privileges', 'no-new-privileges:true'}):
        raise ValueError('Research cannot add capabilities or relax the default security profile')


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def validate_host_paths(evidence, output):
    evidence, output = evidence.resolve(strict=True), output.resolve()
    if evidence == output or evidence in output.parents or output in evidence.parents:
        raise ValueError('Host evidence/results bind paths overlap')
    if output.exists() or output.with_name(output.name + '.container.json').exists():
        raise ValueError('Use a new output and receipt path for each run')
    if not output.parent.is_dir():
        raise ValueError('Create the dedicated results parent first')
    if shutil.disk_usage(output.parent).free < 2 * 1024**3:
        raise ValueError('Less than 2 GiB free disk for image/results')
    return evidence, output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--manifest-sha256', required=True)
    parser.add_argument('--production-receipt', type=Path, required=True)
    args = parser.parse_args()
    evidence, output = validate_host_paths(args.input, args.output)
    if sha(evidence / 'manifest.json') != args.manifest_sha256:
        raise ValueError('Manifest differs from reviewed seal')
    prerequisite_hash = sha(args.production_receipt)
    if Path('/proc/meminfo').exists():
        available = next(int(line.split()[1]) * 1024 for line in Path('/proc/meminfo').read_text().splitlines() if line.startswith('MemAvailable:'))
        if available < 1536 * 1024**2:
            raise ValueError('Less than 1536 MiB available; do not compete with production')
    root = Path(__file__).resolve().parents[1]
    compose = root / 'deploy/chart-validation/compose.yaml'
    run_id = uuid.uuid4().hex[:12]
    env = dict(os.environ, CHART_RUN_ID=run_id, CHART_EVIDENCE_DIR=str(evidence),
               CHART_RESULTS_DIR=str(output), CHART_MANIFEST_SHA256=args.manifest_sha256)
    cmd = ['docker', 'compose', '-f', str(compose), '-p', 'kstock-chart-' + run_id]
    def call(parts):
        return subprocess.check_output(parts, env=env, text=True).strip()
    if call(['docker', 'info', '--format', '{{.OSType}}']) != 'linux':
        raise ValueError('This research image requires a Linux Docker engine')
    pool_before = verify_memory_pool()
    output.mkdir(exist_ok=False)
    if os.name != 'nt':
        os.chown(output, 65532, 65532)
    call(cmd + ['build', 'replay'])
    call(cmd + ['create', '--no-build', 'replay'])
    container = call(cmd + ['ps', '-aq', 'replay'])
    if not container or '\n' in container:
        raise ValueError('Expected exactly one research container')
    inspected = json.loads(call(['docker', 'inspect', container]))[0]
    host, config = inspected['HostConfig'], inspected['Config']
    verify_research_privileges(host)
    mounts = {m['Destination']: m for m in inspected['Mounts'] if m['Type'] == 'bind'}
    extra_mounts = [m for m in inspected['Mounts'] if m['Type'] != 'bind']
    tmpfs = host.get('Tmpfs') or {}
    if (host['NetworkMode'] != 'none' or not host['ReadonlyRootfs'] or host['Privileged']
        or host.get('PortBindings') or config['User'] != '65532:65532'
        or host['NanoCpus'] != 250000000 or host['Memory'] != 768 * 1024**2
        or host['MemorySwap'] != host['Memory'] or host['PidsLimit'] != 32
        or host.get('CgroupParent') != 'kstock.slice' or host.get('OomScoreAdj') != 500
        or 'ALL' not in [c.upper() for c in host['CapDrop']]
        or not any(v.startswith('no-new-privileges') for v in host['SecurityOpt'])
        or any(m['Type'] != 'tmpfs' or m['Destination'] != '/tmp' for m in extra_mounts)
        or set(tmpfs) != {'/tmp'} or not {'rw', 'noexec', 'nosuid', 'size=16m'}.issubset(set(tmpfs['/tmp'].split(',')))
        or set(mounts) != {'/evidence', '/results'} or mounts['/evidence']['RW'] or not mounts['/results']['RW']
        or Path(mounts['/evidence']['Source']).resolve() != evidence
        or Path(mounts['/results']['Source']).resolve() != output):
        raise ValueError('Effective container isolation differs from reviewed configuration; container left stopped')
    receipt_path = output.with_name(output.name + '.container.json')
    receipt = dict(status='created_verified', project='kstock-chart-' + run_id,
                   container=container, image_id=inspected['Image'], manifest_sha256=args.manifest_sha256,
                   production_receipt_sha256=prerequisite_hash, compose_sha256=sha(compose),
                   dockerfile_sha256=sha(root / 'deploy/chart-validation/Dockerfile'),
                   memory_pool_before=pool_before,
                   binds=[{k: m[k] for k in ('Source', 'Destination', 'RW')} for m in mounts.values()])
    with receipt_path.open('x', encoding='utf-8') as stream:
        stream.write(json.dumps(receipt, indent=2))
    verify_memory_pool()
    call(['docker', 'start', container])
    try:
        running = json.loads(call(['docker', 'inspect', container]))[0]['State']
        actual_cgroup = next(line[3:] for line in Path(f"/proc/{running['Pid']}/cgroup").read_text().splitlines()
                             if line.startswith('0::'))
        if not actual_cgroup.startswith('/kstock.slice/'):
            raise ValueError('Research process is outside the approved Kstock memory pool')
    except Exception:
        # Only the newly created research container is owned by this launcher.
        subprocess.run(['docker', 'stop', '--time', '5', container], env=env, check=False)
        raise
    receipt['actual_cgroup'] = actual_cgroup
    call(['docker', 'wait', container])
    state = json.loads(call(['docker', 'inspect', container]))[0]['State']
    if state['Running'] or state['ExitCode'] != 0 or state['OOMKilled'] or not (output / 'receipt.json').is_file():
        raise RuntimeError('Replay incomplete; retain container and outputs for diagnosis')
    receipt.update(status='complete', exit_code=state['ExitCode'], replay_receipt_sha256=sha(output / 'receipt.json'),
                   memory_pool_after=verify_memory_pool(require_headroom=False))
    temporary = receipt_path.with_name(receipt_path.name + '.' + run_id + '.tmp')
    with temporary.open('x', encoding='utf-8') as stream:
        stream.write(json.dumps(receipt, indent=2))
    temporary.replace(receipt_path)
    print(json.dumps(receipt, indent=2))


if __name__ == '__main__':
    main()
