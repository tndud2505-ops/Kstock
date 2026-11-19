"""Bounded Git snapshots for a public-only image; never advances the live checkout."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tarfile

PUBLIC_PREFIXES = ('public-web/', 'docs/', 'tests/', 'project-communication/', 'wiki/')
PUBLIC_FILES = frozenset({
    'AI_CONTEXT.md', 'AGENTS.md', 'CLAUDE.md', 'ui-shared/components/StockPriceChart.tsx',
    # Imported chart presentation styles must travel with the public UI.
    'ui-shared/components/StockPriceChart.css', 'ui-shared/styles/stockDetailV2.css',
    'ui-shared/components/ChartIndicatorPane.tsx',
    'ui-shared/components/ChartIndicatorControls.tsx',
    'ui-shared/components/chartIndicators.css',
    'ui-shared/components/chartTimeframe.ts',
    'ui-shared/components/chartIndicators.ts', 'ui-shared/components/rsiSearchHistory.ts',
    'ui-shared/components/StockIndustryPerformance.tsx',
    'scripts/run_test_suite.py', 'config/wiki_code_rag_scenarios.json',
    'scripts/export_public_pages_static_snapshots.py',
    # Export-only turnover observations; never updates shared scoring caches.
    'scripts/public_daily_trade_values.py',
    'scripts/precompute_public_chart_analysis.py', 'scripts/precompute_public_period_patterns.mjs', 'scripts/precompute_public_period_patterns.py', 'scripts/backfill_public_chart_history.py', 'scripts/precompute_public_chart_analysis.mjs',
    'scripts/public_search_history.py', 'scripts/public_search_artifact.py', 'scripts/quarantine_public_pages_dist.py',
    'scripts/run_linux_morning_pipeline.py', 'scripts/verify_chart_analysis.py',
    # The public pipeline imports only its statvfs admission; host Docker cleanup
    # is explicit and never runs during import or inside the publisher.
    'scripts/prune_kstock_docker_artifacts.py',
    'scripts/verify_kstock_public_site_browser.py', 'scripts/public_release_source.py',
    'scripts/aws_public_source_snapshot.py', 'scripts/run_aws_public_source_handoff.py',
    'domains/market_data/kiwoom_rest_client.py', 'domains/market_data/public_chart_history.py',
    # Read-only company facts collected by the existing public daily pipeline.
    'domains/market_data/public_company_fundamentals.py',
    'scripts/refresh_public_company_fundamentals.py',
    'domains/market_data/public_company_financials.py',
    'scripts/refresh_public_company_financials.py',
    'scripts/export_public_stock_disclosures.py',
    'scripts/refresh_public_stock_disclosures.py',
    'scripts/refresh_public_chart_history.py', 'scripts/run_linux_autotrade_scheduler.py',
    'scripts/public_static_release_receipt.py', 'scripts/verify_public_data_quality.py',
    'scripts/sync_kstock_public_bundle.py', 'shared/testing/suite_catalog.py',
    'scripts/run_kstock_site_harness.ps1',
    'scripts/build_public_pages_bundle.ps1', 'scripts/deploy_public_pages_bundle.ps1',
    'scripts/run_sealed_dist_browser_smoke.py', 'scripts/invoke_sealed_dist_browser_smoke.ps1',
    'scripts/resolve_public_release_validation_profile.py',
    'scripts/seal_public_pages_dist.py',
    'scripts/verify_sealed_public_preview.py',
    'scripts/run_bounded_public_upload.mjs',
    'ui-shared/styles/chartSeries.css',
    'scripts/run_public_ui_release.py',
    'ui-shared/components/DailyLeadLagWorkspace.tsx',
    'ui-shared/components/LeadLagExampleChart.tsx',
    'ui-shared/components/LeadLagComparisonDialog.tsx',
    'ui-shared/components/LeadLagCriterionDiagram.tsx',
    'ui-shared/components/LeadLagUnconfirmedExample.tsx',
    'ui-shared/components/leadLagActual.ts',
    'ui-shared/components/leadLagExample.ts',
    'ui-shared/components/leadLagActual.test.mjs',
    'ui-shared/components/leadLagExample.test.mjs',
    # Optional selected-pair observations in the read-only publisher image.
    # Promoting this image preserves the running private service images.
    'shared/models/rs.py', 'shared/models/scan.py',
    'shared/models/recommendation.py',
    'domains/rs/daily_lead_lag_score.py',
    'domains/scan/scan_service_application.py',
    'domains/recommendation/recommendation_service_application.py',
    'platform/persistence/snapshot_store.py',
    'platform/api/api_server.py', 'platform/api/public_api.py',
    'platform/api/web_shell_service.py',
    'ui-shared/components/LongTermIndustryExplorer.tsx',
    'ui-shared/components/LongTermStockWorkspace.tsx',
    'ui-shared/components/MobileResearchRow.tsx',
    'ui-shared/components/PublicAnomalyWorkspace.tsx',
    'ui-shared/components/PublicStockDetailWorkspace.tsx',
    'ui-shared/components/PublicControlShell.tsx',
    'ui-shared/components/PublicInfoHint.tsx',
    'ui-shared/components/ResizableTableHeader.tsx',
    'ui-shared/components/ScannerResultsTable.tsx',
    # Browser-only comparison controls/types; no execution consumer imports these.
    'ui-shared/components/PublicParameterSettings.tsx', 'ui-shared/components/ScannerPublicOverview.tsx',
    'ui-shared/utils/publicParameterSettings.ts',
    # Browser explanation strings/formatting, not an execution scoring authority.
    'ui-shared/utils/publicScoreExplanation.ts',
    'ui-shared/utils/publicMetricHelp.ts',
    # Optional public observation fields and their read-only browser projections.
    'ui-shared/adapters/publicReadModels.ts',
    'ui-shared/types/publicAnomaly.ts', 'ui-shared/types/publicLongterm.ts',
    'ui-shared/types/publicSignals.ts', 'ui-shared/types/publicStocks.ts',
    'ui-shared/types/chartComparison.ts', 'ui-shared/utils/publicChartScoreHelp.ts',
    'ui-shared/components/chartViewport.test.mjs', 'ui-shared/components/chartViewport.ts',
    'ui-shared/components/chartCaptionLayout.ts', 'ui-shared/components/chartCaptionLayout.test.mjs',
    # Selected-price display arithmetic; no scoring or execution consumer.
    'ui-shared/utils/chartMeasurement.ts', 'ui-shared/utils/chartMeasurement.test.mjs',
})


def run(args, *, cwd=None, data=None) -> str:
    result = subprocess.run(args, cwd=cwd, input=data, capture_output=True, text=True,
                            encoding='utf-8', errors='replace', timeout=180, check=False)
    if result.returncode:
        raise RuntimeError(f'{args[0]} failed ({result.returncode}): {result.stderr[-1500:]}')
    return result.stdout.strip()


def validate_public_paths(paths: list[str]) -> None:
    forbidden = [p for p in paths if not is_public_path(p)]
    if forbidden:
        raise RuntimeError('Not a public-only source change; ordinary approved source handoff required: ' + ', '.join(forbidden[:12]))


def is_public_path(path: str) -> bool:
    # Agent skill notes are documentation that other chats commit between
    # releases; nothing under .agents is imported or built. Executable files
    # there remain private-source changes.
    return (path in PUBLIC_FILES or path.startswith(PUBLIC_PREFIXES)
            or (path.startswith('.agents/skills/') and path.endswith('.md')))


def verify_runtime_projection(project_root: Path, revision: str, target: str) -> None:
    """Read projection objects without merging/fetching them into production main."""
    if any(not re.fullmatch(r'[0-9a-f]{40}', value) for value in (revision, target)):
        raise RuntimeError('Exact runtime and target commits are required')
    stores = [None, *sorted((project_root / 'tmp').glob('*/import.git')),
              *sorted((project_root / 'tmp').glob('*/*/import.git'))]
    for store in stores:
        git = ['git', '--no-replace-objects', '-C', str(project_root)]
        if store is not None:
            if store.is_symlink() or not store.is_dir():
                continue
            git += [f'--git-dir={store.resolve()}']
        available = subprocess.run(git + ['cat-file', '-e', f'{revision}^{{commit}}'],
                                   capture_output=True, timeout=15)
        if available.returncode:
            continue
        message = run(git + ['show', '-s', '--format=%B', revision])
        match = re.fullmatch(r'Public projection of ([0-9a-f]{40}); private runtime retained at ([0-9a-f]{40})', message)
        if not match:
            raise RuntimeError('Unknown runtime projection')
        approved, baseline = match.groups()
        for ancestor in (approved, baseline):
            if run(git + ['rev-parse', '--verify', f'{ancestor}^{{commit}}']) != ancestor:
                raise RuntimeError('Missing projection authority commit')
            run(git + ['merge-base', '--is-ancestor', ancestor, target])
        if run(git + ['show', '-s', '--format=%P', revision]) != baseline:
            raise RuntimeError('Projection parent differs from retained private source')
        # Compare all public paths, including additions, deletions and modes.
        # Check the private half as well: a message alone is never authority.
        for source, public in ((approved, True), (baseline, False)):
            result = subprocess.run(git + ['diff', '--no-ext-diff', '--no-textconv',
                '--no-renames', '--name-only', '-z', source, revision, '--'],
                capture_output=True, check=True, timeout=30)
            if any(is_public_path(os.fsdecode(path)) == public
                   for path in result.stdout.split(b'\0') if path):
                raise RuntimeError('Runtime projection source paths differ from recorded authority')
        return
    raise RuntimeError('Runtime projection commit is unavailable')


def prepare_source(project_root: Path, bundle: Path, ref: str, target: str, baseline: str, directory: Path, *, public_projection: bool = False) -> dict:
    """Read baseline objects through an isolated repo; do not fetch into live .git."""
    store = directory / 'import.git'
    source = directory / 'source'
    run(['git', 'init', '--bare', str(store)])
    live_objects = Path(run(['git', '-C', str(project_root), 'rev-parse', '--path-format=absolute', '--git-path', 'objects']))
    (store / 'objects/info/alternates').write_text(live_objects.as_posix() + '\n', encoding='utf-8', newline='\n')
    git = ['git', f'--git-dir={store}']
    run(git + ['update-ref', 'refs/heads/runtime-baseline', baseline])
    run(git + ['bundle', 'verify', str(bundle)])
    run(git + ['fetch', str(bundle), f'{ref}:refs/heads/main'])
    observed = run(git + ['rev-parse', 'refs/heads/main'])
    if observed != target:
        raise RuntimeError('Bundle ref does not identify the explicitly approved target')
    run(git + ['merge-base', '--is-ancestor', baseline, target])
    paths = run(git + ['diff', '--name-only', baseline, target]).splitlines()
    approved_main = target
    retained = []
    if public_projection:
        # Install public paths from approved main while keeping all other blobs
        # byte-for-byte at the active runtime. Never label this mixed tree as main.
        retained = [p for p in paths if not is_public_path(p)]
        paths = [p for p in paths if p not in retained]
        environment = dict(os.environ, GIT_INDEX_FILE=str(directory / 'projection.index'),
                           GIT_AUTHOR_NAME='Kstock public publisher', GIT_AUTHOR_EMAIL='publisher@localhost',
                           GIT_COMMITTER_NAME='Kstock public publisher', GIT_COMMITTER_EMAIL='publisher@localhost')
        stamp = run(git + ['show', '-s', '--format=%cI', target])
        environment.update(GIT_AUTHOR_DATE=stamp, GIT_COMMITTER_DATE=stamp)
        def indexed(args, data=None):
            result = subprocess.run(git + args, input=data.encode('utf-8') if data is not None else None,
                                    env=environment, capture_output=True, check=True, timeout=180)
            return result.stdout.decode('utf-8').strip()
        indexed(['read-tree', baseline])
        entries = []
        for path in paths:
            entry = run(git + ['ls-tree', target, '--', path])
            entries.append(entry or ('0 ' + '0' * 40 + '\t' + path))
        if entries:
            indexed(['update-index', '--index-info'], '\n'.join(entries) + '\n')
        tree = indexed(['write-tree'])
        target = indexed(['commit-tree', tree, '-p', baseline],
                         f'Public projection of {approved_main}; private runtime retained at {baseline}\n')
        run(git + ['update-ref', 'refs/heads/main', target])
    validate_public_paths(paths)
    archive = directory / 'source.tar'
    with archive.open('wb') as stream:
        subprocess.run(git + ['archive', target, '--', '.', ':(exclude)public-web/public/data'],
                       stdout=stream, check=True, timeout=180)
    source.mkdir()
    with tarfile.open(archive) as stream:
        stream.extractall(source, filter='data')
    return {'git_dir':str(store), 'source':str(source), 'changed_paths':paths,
            'effective_commit':target, 'approved_main_commit':approved_main,
            'retained_runtime_paths':retained,
            'archive_sha256':hashlib.sha256(archive.read_bytes()).hexdigest()}


def prepare_identity(git_dir: Path, source: Path, target: str, baseline: str, directory: Path, origin: str, paths: list[str]) -> Path:
    """A self-contained, shallow Git snapshot: no host alternates or credentials."""
    identity = directory / 'identity'
    snapshot = identity / 'git'
    run(['git', 'init', '--bare', str(snapshot)])
    git = ['git', f'--git-dir={git_dir}']
    objects = {target, run(git + ['rev-parse', f'{target}^{{tree}}'])}
    for line in run(git + ['ls-tree', '-r', '-t', target]).splitlines():
        mode, kind, object_id = line.split('\t', 1)[0].split()
        # Gitlinks name commits owned by another repository. Keep their tree
        # entries, but do not try to pack unavailable external commit objects.
        if mode != '160000':
            objects.add(object_id)
    run(git + ['pack-objects', str(snapshot / 'objects/pack/pack')], data='\n'.join(sorted(objects))+'\n')
    (snapshot / 'shallow').write_text(target+'\n', encoding='utf-8', newline='\n')
    dest = ['git', f'--git-dir={snapshot}', f'--work-tree={source}']
    run(dest + ['config', 'core.bare', 'false'])
    run(dest + ['config', 'core.autocrlf', 'false'])
    run(dest + ['remote', 'add', 'origin', origin])
    run(dest + ['update-ref', 'refs/heads/main', target])
    run(dest + ['update-ref', 'refs/remotes/origin/main', target])
    run(dest + ['symbolic-ref', 'HEAD', 'refs/heads/main'])
    run(dest + ['read-tree', target])
    run(dest + ['fsck', '--no-reflogs'])
    payload = {'version':1, 'public_source_commit':target, 'calculation_source_commit':baseline,
               'private_source_unchanged':True, 'changed_paths':paths}
    (identity/'public-source.json').write_text(json.dumps(payload,indent=2)+'\n',encoding='utf-8')
    return identity


if __name__ == '__main__':
    if len(sys.argv) != 4 or sys.argv[1] != '--verify-runtime-projection':
        raise SystemExit('Usage: aws_public_source_snapshot.py --verify-runtime-projection REVISION TARGET')
    try:
        verify_runtime_projection(Path.cwd(), sys.argv[2], sys.argv[3])
    except (RuntimeError, subprocess.SubprocessError, OSError) as exc:
        raise SystemExit('Runtime projection refused: ' + str(exc)) from None
