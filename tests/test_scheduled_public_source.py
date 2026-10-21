"""Installed data publication must not activate unrelated main changes."""
import os
import json
import copy
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from scripts import aws_public_source_snapshot as snapshot
from scripts import public_release_source as identity
from scripts import run_linux_morning_pipeline as pipeline
from scripts import run_aws_public_source_handoff as handoff


class ScheduledPublicSourceTest(unittest.TestCase):
    def test_public_promotion_retains_private_process_even_when_health_recovers(self):
        services = {name: {'id': name, 'health': 'unhealthy', 'running': True,
                          'restart_count': 0, 'oom_killed': False, 'host_config_sha256': 'same'}
                    for name in ('public-api', 'trading-api', 'trading-scheduler', 'morning-pipeline')}
        before = {'commit': 'same', 'private_files': {}, 'services': services}
        after = copy.deepcopy(before)
        after['services']['trading-scheduler']['health'] = 'healthy'
        handoff.assert_preserved(before, after)
        for field, value in (('id', 'replacement'), ('restart_count', 1),
                             ('oom_killed', True), ('host_config_sha256', 'changed')):
            changed = copy.deepcopy(after)
            changed['services']['trading-scheduler'][field] = value
            with self.subTest(field=field), self.assertRaisesRegex(RuntimeError, 'Unrelated runtime changed'):
                handoff.assert_preserved(before, changed)

    def test_public_promotion_admits_prior_private_health_failure_but_not_oom(self):
        names = ('public-api', 'trading-api', 'trading-scheduler', 'morning-pipeline')
        items = {name: {'Id': name, 'Image': 'image', 'RestartCount': 0,
                       'Config': {'Image': 'tag', 'Labels': {'com.docker.compose.service': name}},
                       'State': {'StartedAt': 'same', 'Running': True, 'OOMKilled': False,
                                 'Health': {'Status': 'unhealthy' if name == 'trading-scheduler' else 'healthy'}},
                       'HostConfig': {'Memory': 100, 'MemorySwap': 100, 'OomScoreAdj': 0}}
                 for name in names}
        def run(command, **kwargs):
            if command[:2] == ['docker', 'compose']:
                return '\n'.join(names)
            if command[:2] == ['docker', 'inspect']:
                return json.dumps([items[command[-1]]])
            return 'commit'
        with tempfile.TemporaryDirectory() as temporary, mock.patch.object(handoff, 'run', side_effect=run):
            root = Path(temporary)
            for path in handoff.PRIVATE_FILES:
                target = root/path
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text('unchanged')
            result = handoff.runtime_snapshot(root)
            self.assertEqual(result['services']['trading-scheduler']['health'], 'unhealthy')
            items['trading-scheduler']['State']['OOMKilled'] = True
            with self.assertRaisesRegex(RuntimeError, 'OOM'):
                handoff.runtime_snapshot(root)
            items['trading-scheduler']['State']['OOMKilled'] = False
            items['morning-pipeline']['State']['Health']['Status'] = 'unhealthy'
            with self.assertRaisesRegex(RuntimeError, 'healthy public'):
                handoff.runtime_snapshot(root)

    def test_memory_overlays_validate_final_compose_order(self):
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary).resolve()
            root = base/'repo'
            root.mkdir()
            override = base/'public.json'
            recovery = base/'recovery.json'
            pool = base/'pool.json'
            recovery.write_text(json.dumps({'services': {'morning-pipeline': {
                'mem_limit': 100, 'memswap_limit': 200}}}))
            pool.write_text(json.dumps({'services': {'morning-pipeline': {
                'mem_limit': 300, 'memswap_limit': 300, 'cgroup_parent': 'kstock.slice'}}}))
            services = {'morning-pipeline': {'memory': 300, 'memory_swap': 300,
                                             'cgroup_parent': 'kstock.slice'}}
            files = [root/'compose.yaml', override, recovery, pool]
            config = lambda paths: 'COMPOSE_FILE='+os.pathsep.join(map(str, paths))
            self.assertEqual(handoff.reviewed_compose_files(root, override, config(files), services), files)
            with self.assertRaisesRegex(RuntimeError, 'actual installed memory'):
                handoff.reviewed_compose_files(root, override, config(files[:2]+[pool,recovery]), services)
            recovery.write_text(json.dumps({'services': {'morning-pipeline': {
                'mem_limit': 100, 'memswap_limit': 200, 'privileged': True}}}))
            with self.assertRaisesRegex(RuntimeError, 'more than installed memory'):
                handoff.reviewed_compose_files(root, override, config(files), services)

    def test_projection_preserves_private_blobs_and_attests_effective_tree(self):
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            repo = base / 'repo'
            repo.mkdir()
            git = lambda *args: snapshot.run(['git', '-C', str(repo), *args])
            git('init', '-b', 'main')
            git('config', 'user.name', 'test')
            git('config', 'user.email', 'test@localhost')
            git('config', 'core.autocrlf', 'false')
            (repo/'public-web').mkdir()
            (repo/'domains').mkdir()
            public = repo/'public-web/page.txt'
            private = repo/'domains/engine.py'
            public.write_text('old public\n')
            private.write_text('old private\n')
            git('add', '.')
            git('commit', '-m', 'baseline')
            baseline = git('rev-parse', 'HEAD')
            public.write_text('new public\n')
            private.write_text('new private\n')
            chart_parts = ('ChartIndicatorPane.tsx', 'chartIndicators.ts', 'chartIndicators.css', 'rsiSearchHistory.ts')
            (repo/'ui-shared/components').mkdir(parents=True)
            for name in chart_parts:
                (repo/'ui-shared/components'/name).write_text('public RSI delivery\n')
            git('add', '.')
            git('commit', '-m', 'main updates')
            target = git('rev-parse', 'HEAD')
            bundle = base/'source.bundle'
            git('bundle', 'create', str(bundle), 'main', '^'+baseline)
            git('checkout', '--detach', baseline)
            work = base/'work'
            work.mkdir()
            prepared = snapshot.prepare_source(repo, bundle, 'refs/heads/main', target, baseline, work,
                                               public_projection=True)
            effective = prepared['effective_commit']
            self.assertNotIn(effective, (baseline, target))
            self.assertEqual(prepared['retained_runtime_paths'], ['domains/engine.py'])
            source = Path(prepared['source'])
            self.assertEqual((source/'domains/engine.py').read_bytes(), private.read_bytes())
            self.assertEqual((source/'public-web/page.txt').read_text(), 'new public\n')
            for name in chart_parts:
                self.assertEqual((source/'ui-shared/components'/name).read_text(), 'public RSI delivery\n')
            owned = snapshot.prepare_identity(Path(prepared['git_dir']), source, effective, baseline,
                                               work, str(repo), prepared['changed_paths'])
            embedded = owned/'source-commit'
            embedded.write_text(effective+'\n')
            env = {'KSTOCK_PUBLIC_SOURCE_GIT_DIR':str(owned/'git')}
            with mock.patch.object(identity, 'PUBLIC_GIT_PATH', owned/'git'), mock.patch.object(
                identity, 'IMAGE_COMMIT_PATH', embedded), mock.patch.object(pipeline, 'IMAGE_COMMIT_PATH', embedded):
                pipeline._assert_scheduled_public_source_ready(source, env)
                with self.assertRaisesRegex(RuntimeError, 'current remote main'):
                    pipeline._assert_production_source_ready(source, env)
                self.assertEqual(identity.public_calculation_environment(repo, env)['KSTOCK_SOURCE_COMMIT'], baseline)
                (source/'public-web/page.txt').write_text('unreviewed')
                with self.assertRaisesRegex(RuntimeError, 'source changes'):
                    pipeline._assert_scheduled_public_source_ready(source, env)
                embedded.write_text('b'*40+'\n')
                with self.assertRaises(RuntimeError):
                    pipeline._assert_scheduled_public_source_ready(source, env)
            self.assertEqual(git('rev-parse', 'HEAD'), baseline)

    def test_installed_guard_rejects_missing_image_seal(self):
        with tempfile.TemporaryDirectory() as temporary, mock.patch.object(
            pipeline, 'IMAGE_COMMIT_PATH', Path(temporary)/'missing'):
            with self.assertRaises(FileNotFoundError):
                pipeline._assert_scheduled_public_source_ready(Path(temporary), {})
