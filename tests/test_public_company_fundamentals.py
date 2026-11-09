from __future__ import annotations

import json
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from domains.market_data import public_company_fundamentals as fundamentals
from domains.market_data.kiwoom_rest_client import (
    KiwoomRestApiError,
    KiwoomRestAuthenticationError,
    KiwoomRestHttpError,
)
from scripts import refresh_public_company_fundamentals as cli


NOW = datetime(2026, 11, 3, 18, 0, tzinfo=fundamentals.KST)
OLD_TIME = "2026-11-02T18:00:00+09:00"
UNIVERSE = {"005930": "삼성전자", "000660": "SK하이닉스", "035420": "NAVER", "035720": "카카오"}


def response(code="005930", **overrides):
    return {"stk_cd": code, "stk_nm": UNIVERSE.get(code, "삼성전자"),
            "mac": "24,352", "per": "+12.50", "pbr": "0", "roe": "-3.75", **overrides}


def snapshot(rows=None):
    return {"schema_version": 1, "source": fundamentals.SOURCE,
            "updated_at": NOW.isoformat(), "stocks": rows or {}}


def observed(code="005930", collected_at=OLD_TIME, **overrides):
    return {**fundamentals.normalize_company_fundamentals(code, response(code), collected_at=collected_at),
            **overrides}


def transport_with(*results):
    transport = Mock()
    transport.request.side_effect = [result if isinstance(result, Exception) else SimpleNamespace(body=result)
                                     for result in results]
    return transport


def test_units_signed_ratios_zero_missing_and_explicit_public_whitelist():
    row = fundamentals.normalize_company_fundamentals("005930", response(
        account="secret-account", token="secret-token", dividend_yield="999", private_order={"cash": 1}),
        collected_at=NOW.isoformat())
    assert row["market_cap_krw"] == 2_435_200_000_000
    assert row["per"] == 12.5
    assert row["pbr"] == 0
    assert row["roe"] == -3.75
    assert set(row) == fundamentals.STOCK_FIELDS
    missing = fundamentals.normalize_company_fundamentals("005930", response(per="", pbr=None, roe="-0"),
                                                        collected_at=NOW.isoformat())
    assert missing["per"] is None and missing["pbr"] is None and missing["roe"] == 0
    negative_per = fundamentals.normalize_company_fundamentals("005930", response(per="-5.2"),
                                                             collected_at=NOW.isoformat())
    assert negative_per["per"] == -5.2


@pytest.mark.parametrize("value", ["", None, "NaN", "Infinity", "-Infinity", "1e999", True, {}, "1,2"])
def test_nonfinite_or_missing_values_are_null_never_zero(value):
    row = fundamentals.normalize_company_fundamentals("005930", response(mac=value, per=value, roe=value),
                                                     collected_at=NOW.isoformat())
    assert row["market_cap_krw"] is None and row["per"] is None and row["roe"] is None
    assert row["pbr"] == 0


@pytest.mark.parametrize("mac,expected", [("-1", None), ("0", 0), ("+12.34", 1_234_000_000), ("1e308", None)])
def test_market_cap_nonnegative_and_scaled_result_finite(mac, expected):
    row = fundamentals.normalize_company_fundamentals("005930", response(mac=mac), collected_at=NOW.isoformat())
    assert row["market_cap_krw"] == expected


@pytest.mark.parametrize("code", ["005930_NX", "005930_AL", "005930"])
def test_only_documented_exchange_code_suffixes_are_accepted(code):
    row = fundamentals.normalize_company_fundamentals("005930", response(code), collected_at=NOW.isoformat())
    assert row["code"] == "005930"


@pytest.mark.parametrize("wrong", ["000660", "000660_NX", "A005930", "005930_BAD", "005930_X", None, ""])
def test_wrong_or_undocumented_response_identity_rejected(wrong):
    with pytest.raises(fundamentals.FundamentalsValidationError, match="identity_mismatch"):
        fundamentals.normalize_company_fundamentals("005930", response(wrong), collected_at=NOW.isoformat())


def test_partial_failure_preserves_values_original_timestamp_and_nonselected_members():
    old = observed()
    nonselected = observed("035420", collected_at=NOW.isoformat())
    transport = transport_with(RuntimeError("secret-key bearer-token account-private"), response("000660"))
    payload, receipt = fundamentals.collect_public_company_fundamentals(transport, UNIVERSE,
        previous=snapshot({"005930": old, "035420": nonselected}), codes=["005930", "000660"], now=NOW)
    assert payload["stocks"]["005930"] == {**old, "status": "stale"}
    assert payload["stocks"]["035420"] == nonselected
    assert payload["stocks"]["000660"]["status"] == "observed"
    assert payload["stocks"]["035720"] == fundamentals.project_public_company_fundamentals(None, ["035720"], NOW)["stocks"]["035720"] | {"name": "카카오"}
    assert receipt["failed_count"] == 1 and receipt["refreshed_count"] == 1 and receipt["ok"]
    assert "secret" not in json.dumps(receipt)
    assert set(payload) == fundamentals.PAYLOAD_FIELDS
    transport.request.assert_any_call("ka10001", "/api/dostk/stkinfo", {"stk_cd": "005930"},
                                      max_retries=0, timeout_seconds=5.0)


def test_identity_failure_is_explicit_quarantine_and_never_publishes_other_stock():
    transport = transport_with(response("000660"))
    payload, receipt = fundamentals.collect_public_company_fundamentals(transport, {"005930": "삼성전자"}, now=NOW)
    assert payload["stocks"]["005930"]["status"] == "unavailable"
    assert payload["stocks"]["005930"]["market_cap_krw"] is None
    assert receipt["quarantined_count"] == 1
    assert receipt["warnings"] == [{"code": "005930", "reason": "identity_mismatch"}]
    assert "000660" not in json.dumps(payload)


def test_empty_success_retains_old_observation_or_stays_unavailable_and_is_retried():
    empty = {"mac": "", "per": None, "pbr": "", "roe": "NaN"}
    old = observed()
    transport = transport_with(response(**empty), response("000660", **empty))
    payload, receipt = fundamentals.collect_public_company_fundamentals(transport,
        dict(list(UNIVERSE.items())[:2]), previous=snapshot({"005930": old}), now=NOW)
    assert payload["stocks"]["005930"] == {**old, "status": "stale"}
    assert payload["stocks"]["000660"]["status"] == "unavailable"
    assert payload["stocks"]["000660"]["collected_at"] is None
    assert [item["reason"] for item in receipt["warnings"]] == ["empty_metrics", "empty_metrics"]
    retry = transport_with(response(), response("000660"))
    repaired, receipt = fundamentals.collect_public_company_fundamentals(retry,
        dict(list(UNIVERSE.items())[:2]), previous=payload, now=NOW)
    assert retry.request.call_count == 2
    assert all(row["status"] == "observed" for row in repaired["stocks"].values())


def test_complete_same_kst_day_reused_force_honored_partial_not_reused():
    # UTC midnight belongs to the same KST collection day.
    complete = observed(collected_at="2026-11-03T00:00:00+00:00")
    transport = Mock()
    _, receipt = fundamentals.collect_public_company_fundamentals(transport, {"005930": "삼성전자"},
        previous=snapshot({"005930": complete}), now=NOW)
    transport.request.assert_not_called()
    assert receipt["reused_count"] == 1
    forced = transport_with(response(per=""))
    partial, receipt = fundamentals.collect_public_company_fundamentals(forced, {"005930": "삼성전자"},
        previous=snapshot({"005930": complete}), force=True, now=NOW)
    assert forced.request.call_count == 1 and partial["stocks"]["005930"]["per"] is None
    assert receipt["warnings"] == [{"code": "005930", "reason": "partial_metrics", "fields": ["per"]}]
    retry = transport_with(response())
    fundamentals.collect_public_company_fundamentals(retry, {"005930": "삼성전자"}, previous=partial, now=NOW)
    assert retry.request.call_count == 1


@pytest.mark.parametrize("error", [KiwoomRestAuthenticationError("secret"),
    KiwoomRestApiError(8005, "secret"),
    KiwoomRestHttpError("Kiwoom REST HTTP request failed (status=403, api_id=ka10001): secret")])
def test_systemic_auth_failure_stops_calls_preserves_old_and_reports_remaining(error):
    transport = transport_with(error)
    old = observed()
    payload, receipt = fundamentals.collect_public_company_fundamentals(transport, UNIVERSE,
        previous=snapshot({"005930": old}), now=NOW)
    assert transport.request.call_count == 1
    assert receipt["stop_reason"] == "authentication_failed" and receipt["skipped_count"] == 3
    assert payload["stocks"]["005930"]["collected_at"] == OLD_TIME
    assert payload["stocks"]["000660"]["status"] == "unavailable"
    assert len(receipt["warnings"]) == 4 and "secret" not in json.dumps(receipt)


def test_three_consecutive_request_failures_stop_optional_work():
    transport = transport_with(*[TimeoutError("secret") for _ in range(3)])
    payload, receipt = fundamentals.collect_public_company_fundamentals(transport, UNIVERSE, now=NOW)
    assert transport.request.call_count == 3
    assert receipt["stop_reason"] == "consecutive_request_failures" and receipt["skipped_count"] == 1
    assert all(row["status"] == "unavailable" for row in payload["stocks"].values())


def test_budget_stops_new_requests_without_replacing_original_timestamps():
    monotonic = Mock(side_effect=[0, 0, 11, 12, 13])
    transport = transport_with(response())
    old = observed("000660")
    payload, receipt = fundamentals.collect_public_company_fundamentals(transport, UNIVERSE,
        previous=snapshot({"000660": old}), now=NOW, max_duration_seconds=10, monotonic=monotonic)
    assert transport.request.call_count == 1
    assert receipt["stop_reason"] == "collection_budget_exhausted" and receipt["skipped_count"] == 3
    assert payload["stocks"]["000660"] == {**old, "status": "stale"}


def test_projection_is_sparse_public_only_and_ages_individual_observation():
    raw = snapshot({"005930": observed(account="private", dividend_yield=99),
                    "000660": observed("000660", collected_at=NOW.isoformat()),
                    "035420": observed("035420", market_cap_krw=float("inf"), per=float("nan"))})
    raw["token"] = "private"
    raw["stocks"]["035720"] = observed("005930")  # Wrong cache identity.
    payload = fundamentals.project_public_company_fundamentals(raw, ["005930", "035420", "035720", "123456"], NOW)
    assert set(payload) == fundamentals.PAYLOAD_FIELDS
    assert payload["stocks"]["005930"]["status"] == "stale"
    assert payload["stocks"]["005930"]["collected_at"] == OLD_TIME
    assert payload["stocks"]["035420"]["market_cap_krw"] is None
    assert payload["stocks"]["035420"]["per"] is None
    assert payload["stocks"]["035720"]["status"] == "unavailable"
    assert payload["stocks"]["123456"] == fundamentals._unavailable("123456")
    assert "000660" not in payload["stocks"] and "private" not in json.dumps(payload)
    assert "dividend" not in json.dumps(payload)
    fundamentals.validate_public_company_fundamentals(payload, ["005930", "035420", "035720", "123456"])


@pytest.mark.parametrize("collected_at,export_at,original_status,expected", [
    # Both inputs are normalized to KST, independently of the export host's UTC day.
    ("2026-11-06T12:30:00Z", "2026-11-06T13:30:00+00:00", "observed", "observed"),
    ("2026-11-03T12:30:00Z", "2026-11-03T15:10:00+00:00", "observed", "observed"),
    ("2026-11-06T22:00:00+09:00", "2026-11-08T18:00:00+09:00", "observed", "observed"),
    ("2026-11-05T22:00:00+09:00", "2026-11-07T00:51:00+09:00", "observed", "stale"),
    ("2026-11-06T22:00:00+09:00", "2026-11-09T15:29:59+09:00", "observed", "observed"),
    ("2026-11-06T22:00:00+09:00", "2026-11-09T15:30:00+09:00", "observed", "stale"),
    ("2026-11-06T22:01:00+09:00", "2026-11-06T22:00:00+09:00", "observed", "stale"),
    ("2026-11-06T22:00:00+09:00", "2026-11-07T00:51:00+09:00", "stale", "stale"),
])
def test_projection_freshness_tracks_completed_kst_sessions(collected_at, export_at, original_status, expected):
    row = observed(collected_at=collected_at, status=original_status)
    raw = snapshot({"005930": row})  # Top-level export metadata cannot refresh an observation.
    raw["updated_at"] = export_at
    projected = fundamentals.project_public_company_fundamentals(raw, ["005930"], datetime.fromisoformat(export_at))
    assert projected["stocks"]["005930"] == {**row, "status": expected}


def test_completed_session_export_grace_does_not_skip_next_day_collection_or_hide_failure():
    current = datetime(2026, 11, 9, 9, tzinfo=fundamentals.KST)
    old = observed(collected_at="2026-11-06T22:00:00+09:00")
    previous = snapshot({"005930": old})
    refreshed = transport_with(response())
    payload, receipt = fundamentals.collect_public_company_fundamentals(refreshed, {"005930": "삼성전자"},
        previous=previous, now=current)
    assert refreshed.request.call_count == 1 and receipt["reused_count"] == 0
    assert payload["stocks"]["005930"]["collected_at"] == current.isoformat()
    assert payload["stocks"]["005930"]["status"] == "observed"

    failed = transport_with(TimeoutError())
    payload, receipt = fundamentals.collect_public_company_fundamentals(failed, {"005930": "삼성전자"},
        previous=previous, now=current)
    assert failed.request.call_count == 1 and receipt["failed_count"] == 1
    assert payload["stocks"]["005930"] == {**old, "status": "stale"}
    projected = fundamentals.project_public_company_fundamentals(payload, ["005930"], current)
    assert projected["stocks"]["005930"] == {**old, "status": "stale"}


def test_unavailable_source_and_no_name_do_not_fabricate_observations():
    raw = snapshot({"005930": observed(name="")})
    projected = fundamentals.project_public_company_fundamentals(raw, ["005930"], NOW)
    assert projected["stocks"]["005930"] == fundamentals._unavailable("005930")
    with pytest.raises(fundamentals.FundamentalsValidationError, match="missing_name"):
        fundamentals.normalize_company_fundamentals("005930", response(stk_nm=""), collected_at=NOW.isoformat())


@pytest.mark.parametrize("mutation", [
    lambda p: p.update({"account": "private"}),
    lambda p: p["stocks"]["005930"].update({"dividend_yield": 1}),
    lambda p: p["stocks"]["005930"].update({"code": "000660"}),
    lambda p: p["stocks"]["005930"].update({"per": float("nan")}),
    lambda p: p["stocks"]["005930"].update({"pbr": True}),
    lambda p: p["stocks"]["005930"].update({"roe": "5"}),
    lambda p: p["stocks"]["005930"].update({"market_cap_krw": -1}),
    lambda p: p["stocks"]["005930"].update({"collected_at": "yesterday"}),
    lambda p: p["stocks"]["005930"].update({"collected_at": None}),
    lambda p: p["stocks"]["005930"].update({"status": "unavailable"}),
    lambda p: p.update({"updated_at": "2026-11-03"}),
    lambda p: p.update({"source": "unverified"}),
])
def test_public_validator_rejects_leakage_identity_bad_values_and_provenance(mutation):
    payload = snapshot({"005930": observed()})
    mutation(payload)
    with pytest.raises(fundamentals.FundamentalsValidationError):
        fundamentals.validate_public_company_fundamentals(payload, ["005930"])


def test_validator_allows_sparse_stale_data_but_rejects_outside_membership():
    payload = snapshot({"005930": observed(status="stale")})
    fundamentals.validate_public_company_fundamentals(payload, UNIVERSE)
    fundamentals.validate_public_company_fundamentals(snapshot(), UNIVERSE)
    with pytest.raises(fundamentals.FundamentalsValidationError, match="outside_allowed_membership"):
        fundamentals.validate_public_company_fundamentals(payload, ["000660"])


@pytest.mark.parametrize("wrapped", [False, True])
def test_universe_uses_supplied_rows_only_and_rejects_bad_membership(tmp_path, wrapped):
    path = tmp_path / "universe.json"
    rows = [{"code": code, "name": name} for code, name in UNIVERSE.items()]
    path.write_text(json.dumps({"rows": rows} if wrapped else rows), encoding="utf-8")
    assert fundamentals.load_company_fundamentals_universe(path) == UNIVERSE
    path.write_text(json.dumps(rows + [rows[0]]), encoding="utf-8")
    with pytest.raises(fundamentals.FundamentalsValidationError, match="duplicate_stock_code"):
        fundamentals.load_company_fundamentals_universe(path)
    transport = Mock()
    with pytest.raises(fundamentals.FundamentalsValidationError, match="invalid_selected_membership"):
        fundamentals.collect_public_company_fundamentals(transport, UNIVERSE, codes=["123456"], now=NOW)
    transport.request.assert_not_called()


def test_cache_read_wrapper_and_atomic_replace_preserve_last_good_on_write_failure(tmp_path, monkeypatch):
    path = tmp_path / "cache.json"
    original = snapshot({"005930": observed()})
    fundamentals.write_json_atomic(path, original)
    rows = fundamentals.load_public_company_fundamentals(path, ["005930", "000660"], now=NOW)
    assert rows["005930"]["collected_at"] == OLD_TIME
    assert rows["000660"]["status"] == "unavailable"
    monkeypatch.setattr(fundamentals.os, "replace", Mock(side_effect=OSError("write failed")))
    with pytest.raises(OSError):
        fundamentals.write_json_atomic(path, snapshot())
    assert json.loads(path.read_text(encoding="utf-8")) == original
    assert not list(tmp_path.glob("*.tmp"))
    path.write_text("broken", encoding="utf-8")
    with pytest.raises(fundamentals.FundamentalsValidationError, match="unreadable_existing_cache"):
        fundamentals.read_company_fundamentals_cache(path)
    assert fundamentals.load_public_company_fundamentals(path, ["005930"], now=NOW)["005930"]["status"] == "unavailable"


def test_cli_optional_auth_failure_exits_zero_receipt_separate_and_no_secret_output(tmp_path, monkeypatch, capsys):
    universe_path, env_path, output = tmp_path / "universe.json", tmp_path / "env", tmp_path / "output.json"
    universe_path.write_text(json.dumps([{"code": code, "name": name} for code, name in UNIVERSE.items()]), encoding="utf-8")
    env_path.write_text("# fake, never read by real transport\n", encoding="utf-8")
    create = Mock(return_value=transport_with(KiwoomRestAuthenticationError("NEVER_PRINT_THIS_TOKEN")))
    monkeypatch.setattr(cli, "create_transport", create)
    assert cli.main(["--universe-path", str(universe_path), "--env-file", str(env_path), "--output", str(output)]) == 0
    payload = json.loads(output.read_text(encoding="utf-8"))
    receipt = json.loads(output.with_name("output.receipt.json").read_text(encoding="utf-8"))
    assert set(payload) == fundamentals.PAYLOAD_FIELDS
    assert receipt["stop_reason"] == "authentication_failed" and receipt["attempted_count"] == 1
    assert "NEVER_PRINT_THIS_TOKEN" not in capsys.readouterr().out
    create.assert_called_once_with(env_path.resolve())


def test_cli_selected_update_preserves_nonselected_and_reuse_never_loads_credentials(tmp_path, monkeypatch):
    universe_path, env_path, output = tmp_path / "universe.json", tmp_path / "env", tmp_path / "output.json"
    universe_path.write_text(json.dumps([{"code": code, "name": name} for code, name in UNIVERSE.items()]), encoding="utf-8")
    env_path.write_text("# fake\n", encoding="utf-8")
    current = datetime.now(fundamentals.KST)
    preserved = observed("000660", collected_at=current.isoformat())
    fundamentals.write_json_atomic(output, snapshot({"005930": observed(collected_at=current.isoformat()), "000660": preserved}))
    create = Mock(side_effect=AssertionError("must not load credentials for reusable data"))
    monkeypatch.setattr(cli, "create_transport", create)
    args = ["--universe-path", str(universe_path), "--env-file", str(env_path), "--output", str(output), "--codes", "005930"]
    assert cli.main(args) == 0
    create.assert_not_called()
    assert json.loads(output.read_text(encoding="utf-8"))["stocks"]["000660"] == preserved
    parsed = cli.parse_args(["--codes", "005930,000660", "035420"])
    assert parsed.codes == ["005930", "000660", "035420"]


def test_cli_invalid_membership_or_path_fails_without_requests_or_cache_replacement(tmp_path, monkeypatch):
    universe_path, env_path, output = tmp_path / "universe.json", tmp_path / "env", tmp_path / "output.json"
    universe_path.write_text(json.dumps([{"code": "bad-code"}]), encoding="utf-8")
    env_path.write_text("# fake\n", encoding="utf-8")
    output.write_text("preserve me", encoding="utf-8")
    create = Mock()
    monkeypatch.setattr(cli, "create_transport", create)
    assert cli.main(["--universe-path", str(universe_path), "--env-file", str(env_path), "--output", str(output)]) == 1
    assert output.read_text(encoding="utf-8") == "preserve me"
    assert cli.main(["--universe-path", str(universe_path), "--env-file", str(env_path), "--output", str(universe_path)]) == 1
    create.assert_not_called()
