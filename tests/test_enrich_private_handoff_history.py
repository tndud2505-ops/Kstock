from types import SimpleNamespace

import pytest

from scripts.enrich_private_handoff_history import target_account_checks


def test_target_handoff_never_turns_unresolved_journal_into_ready_account():
    target = SimpleNamespace(config=SimpleNamespace(live_orders_enabled=False),
        preflight_account=lambda: {"ok": False, "reconciliation_required": True})
    def forbidden(**kwargs):
        raise AssertionError("must not prepare before journal proof")
    with pytest.raises(ValueError, match="reconciliation remains incomplete"):
        target_account_checks(target, forbidden)
    target.preflight_account = lambda: {"ok": True, "reconciliation_required": False, "account_match": False,
                                        "server_mode": "real", "financial_snapshot_ready": True}
    with pytest.raises(ValueError, match="reconciliation remains incomplete"):
        target_account_checks(target, forbidden)
    target.config.live_orders_enabled = True
    with pytest.raises(ValueError, match="disabled order submission"):
        target_account_checks(target, forbidden)


def test_target_handoff_preserves_actual_account_prepare_failure():
    target = SimpleNamespace(config=SimpleNamespace(live_orders_enabled=False),
        intended_account_no="1234567890",
        preflight_account=lambda: {"ok": True, "reconciliation_required": False, "account_match": True,
                                  "server_mode": "real", "financial_snapshot_ready": True})
    class Service:
        def __init__(self, *, client):
            assert client is target
        def prepare_account_session(self):
            return {"prepare_completed": False, "last_error": "broker query failed", "resolved_account_no": "1234567890"}
        def get_account_auth_status(self):
            return {"auth_status": "error", "resolved_account_no": "1234567890"}
    checks = target_account_checks(target, Service)
    assert checks[0]["ok"] is False
    assert checks[0]["data"]["last_error"] == "broker query failed"
    assert checks[1]["ok"] is False


def test_target_preflight_failure_logs_only_readiness_flags():
    target = SimpleNamespace(config=SimpleNamespace(live_orders_enabled=False),
        preflight_account=lambda: {"ok": False, "reconciliation_required": True,
                                  "error": "sensitive broker response", "account_no": "1234567890"})
    with pytest.raises(ValueError) as failure:
        target_account_checks(target, lambda **kwargs: pytest.fail("must not prepare"))
    message = str(failure.value)
    assert '"reconciliation_required": true' in message
    assert '"financial_snapshot_ready": null' in message
    assert "sensitive" not in message
    assert "1234567890" not in message


def test_handoff_report_stdout_remains_json_despite_optional_import_warning(monkeypatch, capsys):
    import json
    import scripts.enrich_private_handoff_history as helper
    class Lock:
        def __init__(self, path):
            pass
        def release(self):
            pass
    def prepare():
        print("[WARN] optional OpenAPI dependency is unavailable")
        return {"endpoint_checks": []}
    monkeypatch.setattr(helper, "_ProcessFileLock", Lock)
    monkeypatch.setattr(helper, "_prepare_main", prepare)
    helper.main()
    captured = capsys.readouterr()
    assert json.loads(captured.out) == {"endpoint_checks": []}
    assert "[WARN]" in captured.err


@pytest.mark.parametrize('failure', [TimeoutError(), 'network', 429, 503, 'rate-limit'])
@pytest.mark.parametrize('recovers', [True, False])
def test_handoff_broker_read_retries_are_bounded(monkeypatch, failure, recovers):
    import scripts.enrich_private_handoff_history as helper

    clock, sleeps, calls = [100.0], [], []
    def sleep(seconds):
        sleeps.append(seconds)
        clock[0] += seconds
    monkeypatch.setattr(helper.time, 'monotonic', lambda: clock[0])
    monkeypatch.setattr(helper.time, 'sleep', sleep)
    good = SimpleNamespace(status_code=200, json=lambda: {'return_code': 0})
    failed = (helper.KiwoomRestNetworkError('transport unavailable') if failure == 'network'
              else failure if isinstance(failure, Exception)
              else SimpleNamespace(status_code=200 if failure == 'rate-limit' else failure,
                                   json=lambda: {'return_code': 1700 if failure == 'rate-limit' else 0}))
    def post(url, **kwargs):
        calls.append(kwargs['timeout'])
        clock[0] += kwargs['timeout']  # Worst-case request duration.
        if recovers and len(calls) == 2:
            return good
        if isinstance(failed, Exception):
            raise failed
        return failed
    session = helper.HandoffReadSession(delegate=SimpleNamespace(post=post), requests_per_second=1,
        monotonic=lambda: clock[0], sleeper=sleep)
    def read():
        return session.post('https://api.kiwoom.com/api/dostk/acnt',
            headers={'api-id': 'kt00018'}, json={}, timeout=90)
    if not recovers and isinstance(failed, Exception):
        with pytest.raises(type(failed)):
            read()
    else:
        assert read() is (good if recovers else failed)
    assert len(calls) == (2 if recovers else 3)
    assert all(timeout <= 15 for timeout in calls)
    assert sleeps == ([2] if recovers else [2, 4])
    assert clock[0] - 100 < 60


@pytest.mark.parametrize('failure', [400, 401, 403, ValueError('positions/pending orders differ')])
def test_handoff_reads_never_retry_auth_or_reconciliation_failure(failure):
    from scripts.enrich_private_handoff_history import HandoffReadSession

    calls = []
    def post(url, **kwargs):
        calls.append(url)
        if isinstance(failure, Exception):
            raise failure
        # Even an inconsistent rate-limit body cannot override an auth failure.
        return SimpleNamespace(status_code=failure, json=lambda: {'return_code': 1700})
    session = HandoffReadSession(delegate=SimpleNamespace(post=post))
    def read():
        return session.post('https://api.kiwoom.com/api/dostk/acnt',
            headers={'api-id': 'kt00018'}, json={}, timeout=15)
    if isinstance(failure, Exception):
        with pytest.raises(ValueError, match='positions/pending orders differ'):
            read()
    else:
        assert read().status_code == failure
    assert len(calls) == 1
    with pytest.raises(ValueError, match='allowlisted broker read'):
        session.post('https://api.kiwoom.com/api/dostk/ordr',
            headers={'api-id': 'kt10000'}, json={}, timeout=15)
    assert len(calls) == 1


def test_read_only_preflight_skips_runtime_lock_and_canonical_writers(monkeypatch, tmp_path, capsys):
    import json
    from pathlib import Path
    import scripts.enrich_private_handoff_history as helper

    expected, account = 'a' * 40, '1' * 10
    (tmp_path / 'cache').mkdir()
    (tmp_path / 'cache/rest_live_orders.sqlite3').touch()
    monkeypatch.setattr(helper, 'ROOT', tmp_path)
    monkeypatch.setattr(helper.sys, 'argv', ['helper', expected, '--read-only-preflight'])
    original_read = Path.read_text
    monkeypatch.setattr(Path, 'read_text', lambda path, **kwargs:
        expected if path.as_posix() == '/opt/kstock/source-commit' else original_read(path, **kwargs))
    monkeypatch.setenv('KIWOOM_REST_TRADING_ACCOUNT_NO', account)
    monkeypatch.setenv('KIWOOM_REST_TRADING_COMMIT_HASH', expected)
    monkeypatch.setenv('KIWOOM_REST_TRADING_HOST_ID', helper.socket.gethostname())
    monkeypatch.setenv('KIWOOM_REST_TRADING_ORDER_JOURNAL_PATH', 'cache/rest_live_orders.sqlite3')
    monkeypatch.setattr(helper, 'load_key_value_env', lambda *args, **kwargs: None)
    config = SimpleNamespace(execution_mode='general', live_orders_enabled=False)
    monkeypatch.setattr(helper.KiwoomRestExecutionConfig, 'from_env', lambda env: config)
    monkeypatch.setattr(helper, 'replace', lambda value, **kwargs: value)
    reads = []
    class Reader:
        def __init__(self, config, *, session):
            assert config.live_orders_enabled is False
            assert isinstance(session, helper.HandoffReadSession)
        def get_account_numbers(self):
            reads.append('identity')
            return [account]
        def get_account_overview(self, **kwargs):
            reads.append('overview')
            return {'orderable_cash': 0}
        def __getattr__(self, name):
            def read(**kwargs):
                reads.append(name)
                return []
            return read
    monkeypatch.setattr(helper, 'KiwoomRestExecutionAdapter', Reader)
    def forbidden(*args, **kwargs):
        pytest.fail('read-only preflight must not acquire ownership or mutate stores')
    for name in ('OrderStore', 'build_kiwoom_rest_execution_client', '_ProcessFileLock'):
        monkeypatch.setattr(helper, name, forbidden)
    helper.main()
    assert json.loads(capsys.readouterr().out) == {'ok': True, 'read_only': True, 'orders_submitted': 0}
    assert reads == ['identity', 'overview', 'get_account_holdings', 'get_open_orders',
                     'get_recent_order_history', 'get_order_history_details']
