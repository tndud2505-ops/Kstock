from datetime import date, timedelta
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from domains.market_data import public_chart_history as history


def bars(count=1700, start=date(2019, 1, 1)):
    rows = []
    day = start
    while len(rows) < count:
        if day.weekday() < 5:
            rows.append(dict(date=day.strftime('%Y%m%d'), open=100, high=110, low=90, close=105, volume=1000))
        day += timedelta(days=1)
    return rows


def test_rollover_retains_calendar_window_and_only_300_warmup(tmp_path):
    rows = bars()
    payload = history.write_history(tmp_path, '005930', rows, exhausted=False)
    cutoff = history.five_year_start(rows[-1]['date'])
    assert len([r for r in payload['rows'] if r['date'] < cutoff]) == 300
    assert history.five_year_start('20240229') == '20190228'
    before = (tmp_path / '005930.json.gz').read_bytes()
    history.write_history(tmp_path, '005930', rows, exhausted=False)
    assert (tmp_path / '005930.json.gz').read_bytes() == before
    assert history.read_history(tmp_path, '005930') == payload


def test_merge_repairs_duplicates_provisional_close_and_rejects_adjustment():
    rows = bars(20)
    latest = {**rows[-1], 'close': 106}
    merged = history.merge_history(rows, [*rows[-5:-1], latest, latest])
    assert len(merged) == 20 and merged[-1]['close'] == 106
    with pytest.raises(ValueError, match='repair'):
        history.merge_history(rows, [{**rows[-3], 'close': 106}, *rows[-2:]])
    with pytest.raises(ValueError, match='overlap'):
        history.merge_history(rows, bars(5, date(2025, 1, 1)))
    with pytest.raises(ValueError, match='duplicate'):
        history.normalize([rows[0], {**rows[0], 'close': 106}])


def test_failed_replace_preserves_last_good_file(tmp_path, monkeypatch):
    history.write_history(tmp_path, '005930', bars(20), exhausted=True)
    original = (tmp_path / '005930.json.gz').read_bytes()
    def interrupted(*_):
        raise OSError('interrupted')
    monkeypatch.setattr(Path, 'replace', interrupted)
    with pytest.raises(OSError):
        history.write_history(tmp_path, '005930', bars(21), exhausted=True)
    assert (tmp_path / '005930.json.gz').read_bytes() == original
    assert not list(tmp_path.glob('*.tmp'))


def test_optional_export_preserves_recent_bytes_and_quarantines_mismatch(tmp_path):
    rows = bars()
    archive, data = tmp_path / 'archive', tmp_path / 'data'
    (data / 'stocks').mkdir(parents=True)
    history.write_history(archive, '005930', rows, exhausted=False)
    recent = {'code': '005930', 'candles': rows[-240:], 'indicator_history': rows[-540:-240]}
    chart = data / 'stocks/005930-chart.json'
    chart.write_text(json.dumps(recent))
    original = chart.read_bytes()
    manifest = {'stock_exports': [{'code': '005930'}], 'chart_history': history.export_histories(data, archive, ['005930', '000001'])}
    paths = history.validate_exported_histories(data, manifest)
    assert len(paths) == 1 and chart.read_bytes() == original
    assert manifest['chart_history']['warnings'] == [{'code': '000001', 'reason': 'history_pending'}]
    published = json.loads((data / next(iter(paths))).read_text())
    assert published['candles'][0]['ma120'] == 105
    recent['candles'][0]['close'] = 106
    chart.write_text(json.dumps(recent))
    quarantined = history.export_histories(data, archive, ['005930'])
    assert quarantined['stocks'] == {} and quarantined['warnings'][0]['reason'] == 'history_quarantined'
    chart.write_bytes(original)
    (data / next(iter(paths))).write_text('{}')
    with pytest.raises(ValueError, match='integrity'):
        history.validate_exported_histories(data, manifest)


def test_provider_incomplete_pagination_never_claims_complete_or_writes_cache():
    from domains.market_data.kiwoom_rest_client import KiwoomRestMarketDataClient
    client = object.__new__(KiwoomRestMarketDataClient)
    client.transport = Mock()
    client.transport.iter_pages.return_value = [SimpleNamespace(body={'stk_dt_pole_chart_qry': []}, has_next=True)]
    with pytest.raises(ValueError, match='advance'):
        client.get_public_chart_history('005930', '20261002', '20211002')
    client.transport.iter_pages.return_value = []
    with pytest.raises(ValueError, match='coverage'):
        client.get_public_chart_history('005930', '20261002', '20211002')


def test_next_session_export_merges_recent_without_mutating_either_input(tmp_path):
    from copy import deepcopy
    rows = bars()
    archive = history.write_history(tmp_path, '005930', rows[:-1], exhausted=False)
    recent = {'code': '005930', 'candles': rows[-240:], 'indicator_history': rows[-540:-240]}
    before_archive, before_recent = deepcopy(archive), deepcopy(recent)
    file_before = (tmp_path / '005930.json.gz').read_bytes()
    published = history.chart_payload('005930', archive, recent)
    assert published['history_end'] == rows[-1]['date']
    assert len(published['candles']) > len(recent['candles'])
    assert {key: published['candles'][-1][key] for key in rows[-1]} == rows[-1]
    assert archive == before_archive and recent == before_recent
    assert (tmp_path / '005930.json.gz').read_bytes() == file_before


def test_daily_archive_refresh_preserves_trading_features_and_scan_bytes(tmp_path, monkeypatch):
    import pandas as pd
    from domains.market_data import provider_factory
    from scripts import refresh_public_chart_history as worker
    from shared.analysis.price_features import compute_feature_bundle

    rows = bars()
    daily_root = tmp_path / 'cache' / 'daily'
    daily_root.mkdir(parents=True)
    daily = daily_root / '005930.pkl'
    pd.DataFrame(rows[-240:]).to_pickle(daily)
    scan = tmp_path / 'cache' / 'latest_scan.json'
    scan.write_text(json.dumps({'items': [{'code': '005930', 'score': 73}]}))
    archive = tmp_path / 'cache' / 'public-chart-history'
    history.write_history(archive, '005930', rows[:-1], exhausted=False)
    original_daily, original_scan = daily.read_bytes(), scan.read_bytes()
    before_features = compute_feature_bundle(pd.read_pickle(daily))
    monkeypatch.setattr(worker, 'available_mib', lambda: 4096)
    monkeypatch.setattr(worker.signal, 'signal', lambda *_: None)
    monkeypatch.setattr(worker.shutil, 'disk_usage', lambda _: SimpleNamespace(free=20 * 1024**3))
    client = Mock(side_effect=AssertionError('local overlap must not call provider'))
    monkeypatch.setattr(provider_factory, 'create_market_data_client', client)
    result = worker.run_worker(SimpleNamespace(project_root=tmp_path, codes='005930',
        env_file=tmp_path / 'unused.env', max_seconds=30, max_network_symbols=0))
    assert result['status'] == 'complete' and result['updated'] == 1
    assert result['api_pages'] == 0 and result['warnings'] == []
    assert history.read_history(archive, '005930')['as_of'] == rows[-1]['date']
    assert daily.read_bytes() == original_daily and scan.read_bytes() == original_scan
    assert compute_feature_bundle(pd.read_pickle(daily)) == before_features
    client.assert_not_called()


@pytest.mark.parametrize('proof', ['sealed', 'wrong_hash', 'different_daily', 'stale_close', 'wrong_code', 'missing_row', 'duplicate_row', 'malformed'])
def test_bootstrap_uses_only_proven_public_window_without_rewriting_older_trading_cache(tmp_path, monkeypatch, proof):
    import hashlib
    import pandas as pd
    from domains.market_data import provider_factory
    from scripts import refresh_public_chart_history as worker

    rows = bars()
    daily_rows = [dict(row) for row in rows[-650:]]
    # A cache-only prefix is older than the entire public chart + indicator input.
    for field in history.FIELDS:
        daily_rows[0][field] *= 2
    daily_root = tmp_path / 'cache/daily'
    daily_root.mkdir(parents=True)
    daily = daily_root / '005930.pkl'
    pd.DataFrame(daily_rows).to_pickle(daily)
    before = daily.read_bytes()
    (tmp_path / 'cache/latest_scan.json').write_text(json.dumps({'items': [{'code': '005930'}]}))
    public_root = tmp_path / 'public-web/public/data'
    (public_root / 'stocks').mkdir(parents=True)
    chart = {'code': '005930', 'candles': [dict(row) for row in rows[-120:]], 'indicator_history': rows[-420:-120]}
    if proof == 'different_daily':
        chart['candles'][0]['close'] += 1
    elif proof == 'stale_close':
        chart['candles'].pop()
    elif proof == 'wrong_code':
        chart['code'] = '000660'
    elif proof == 'missing_row':
        chart['indicator_history'] = chart['indicator_history'][1:100] + chart['indicator_history'][101:]
    elif proof == 'duplicate_row':
        chart['candles'].append(chart['candles'][-1])
    elif proof == 'malformed':
        chart = []
    content = json.dumps(chart).encode()
    (public_root / 'stocks/005930-chart.json').write_bytes(content)
    digest = '0' * 64 if proof == 'wrong_hash' else hashlib.sha256(content).hexdigest()
    (public_root / 'manifest.json').write_text(json.dumps({'stock_exports': [{'code': '005930', 'chart_sha256': digest}]}))
    provider = Mock()
    provider.get_public_chart_history.return_value = (rows, False, 3)
    monkeypatch.setattr(provider_factory, 'create_market_data_client', lambda *_, **__: provider)
    monkeypatch.setattr(worker, 'available_mib', lambda: 4096)
    monkeypatch.setattr(worker.signal, 'signal', lambda *_: None)
    monkeypatch.setattr(worker.shutil, 'disk_usage', lambda _: SimpleNamespace(free=20 * 1024**3))
    result = worker.run_worker(SimpleNamespace(project_root=tmp_path, codes='005930',
        env_file=tmp_path / 'unused.env', max_seconds=30, max_network_symbols=1))
    assert daily.read_bytes() == before
    if proof == 'sealed':
        assert result['updated'] == 1 and result['warnings'] == []
        archive = history.read_history(tmp_path / 'cache/public-chart-history', '005930')
        history.chart_payload('005930', archive, chart)
        assert next(row for row in archive['rows'] if row['date'] == daily_rows[0]['date'])['close'] == rows[-650]['close']
    else:
        assert result['updated'] == 0 and result['warnings'] == [{'code': '005930', 'reason': 'ValueError'}]
        assert not (tmp_path / 'cache/public-chart-history/005930.json.gz').exists()


def test_memory_pressure_does_not_start_optional_worker(tmp_path, monkeypatch):
    from scripts import refresh_public_chart_history as worker
    monkeypatch.setattr(worker, 'available_mib', lambda: 1500)
    spawn = Mock(side_effect=AssertionError('must not launch'))
    monkeypatch.setattr(worker.subprocess, 'Popen', spawn)
    assert worker.run_bounded(tmp_path, tmp_path / 'unused.env')['status'] == 'memory_deferred'
    spawn.assert_not_called()


def test_history_is_queued_after_publish_and_never_runs_with_embedded_trading(tmp_path, monkeypatch):
    from scripts.run_linux_autotrade_scheduler import LinuxAutotradeScheduler
    scheduler = object.__new__(LinuxAutotradeScheduler)
    scheduler.args = SimpleNamespace(deployment_mode='production', skip_deploy=False, rest_env_file=tmp_path / 'rest.env')
    scheduler.runtime_status = {}
    scheduler._refresh_optional_chart_history('post_close', {'stages': {'public_deploy': {'exit_code': 1}}})
    assert not getattr(scheduler, '_pending_chart_history', False)
    scheduler._refresh_optional_chart_history('post_close', {'stages': {'public_deploy': {'exit_code': 0}}})
    assert scheduler._pending_chart_history
    monkeypatch.setenv('KIWOM_LINUX_EMBEDDED_TRADING_EVENTS_ENABLED', '1')
    scheduler._run_pending_chart_history()
    assert scheduler.runtime_status['chart_history']['status'] == 'embedded_trading_deferred'


def test_corrupt_optional_archive_is_quarantined(tmp_path):
    import gzip
    (tmp_path / 'stocks').mkdir()
    (tmp_path / '005930.json.gz').write_bytes(gzip.compress(b'null'))
    result = history.export_histories(tmp_path, tmp_path, ['005930'])
    assert result['stocks'] == {}
    assert result['warnings'][0]['reason'] == 'history_quarantined'
    broken = bytearray(gzip.compress(b'{"schema_version":1}'))
    broken[12] = 255
    (tmp_path / '005930.json.gz').write_bytes(broken)
    result = history.export_histories(tmp_path, tmp_path, ['005930'])
    assert result['stocks'] == {}
    assert result['warnings'][0]['reason'] == 'history_quarantined'


def test_dist_quarantine_removes_matching_optional_history(tmp_path):
    from scripts.quarantine_public_pages_dist import quarantine_dist
    root = tmp_path / 'data'
    (root / 'chart-history').mkdir(parents=True)
    digest = 'a' * 64
    relative = f'data/chart-history/000001-{digest}.json'
    (tmp_path / relative).write_text('{}')
    (root / 'manifest.json').write_text(json.dumps({'stock_exports': [{'code': '000001'}, {'code': '000002'}], 'chart_history': {'stocks': {'000001': {'path': relative, 'sha256': digest}}}}))
    report = tmp_path / 'quality.json'
    report.write_text(json.dumps({'ok': True, 'partial_release': {'accepted_count': 1, 'accepted_codes': ['000002']}}))
    result = quarantine_dist(tmp_path, report)
    assert relative in result['removed_files'] and not (tmp_path / relative).exists()
    assert not json.loads((root / 'manifest.json').read_text())['chart_history']['stocks']
