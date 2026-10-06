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
