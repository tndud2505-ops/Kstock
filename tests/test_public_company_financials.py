from __future__ import annotations

import io
import json
import zipfile
from datetime import datetime, timedelta
from unittest.mock import Mock

import pytest

from domains.market_data import public_company_financials as financials
from scripts import refresh_public_company_financials as cli

NOW = datetime(2026, 11, 6, 9, tzinfo=financials.KST)
UNIVERSE = {"005930": "삼성전자", "000660": "SK하이닉스"}
CORPS = {"005930": "00126380", "000660": "00164779"}


def account(code="005930", account_nm="매출액", amount="1,000", **overrides):
    return {"stock_code": code, "corp_code": CORPS[code], "account_nm": account_nm,
            "thstrm_amount": amount, "thstrm_dt": "2026.01.01 ~ 2026.09.30", "fs_div": "CFS", "sj_div": "IS",
            "bsns_year": "2026", "reprt_code": "11014", "rcept_no": "20261106000001", **overrides}


def observed(**overrides):
    return financials.normalize_company_financials("005930", CORPS["005930"], [account(**overrides)],
        bsns_year=2026, reprt_code="11014", name=UNIVERSE["005930"])


def snapshot(rows=None):
    return {"schema_version": 1, "source": financials.SOURCE, "updated_at": NOW.isoformat(), "stocks": rows or {}}


def corp_zip(xml=None):
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as archive:
        archive.writestr("CORPCODE.xml", xml or '<result><list><corp_code>00126380</corp_code><stock_code>005930</stock_code></list><list><corp_code>00164779</corp_code><stock_code>000660</stock_code></list><list><stock_code> </stock_code></list></result>')
    return output.getvalue()


def corp_cache(tmp_path, age=0):
    path = tmp_path / "opendart_corp_codes.json"
    financials.write_json_atomic(path, {"updated_at": (NOW - timedelta(days=age)).isoformat(), "stocks": CORPS})
    return path


def collect(tmp_path, *responses, universe=UNIVERSE, **kwargs):
    transport = Mock()
    transport.request.side_effect = list(responses)
    payload, receipt = financials.collect_public_company_financials(transport, universe,
        corp_cache_path=corp_cache(tmp_path), now=NOW, **kwargs)
    return payload, receipt, transport


def test_corp_zip_ignores_unlisted_and_rejects_ambiguous_identities():
    assert financials.parse_corp_codes(corp_zip()) == CORPS
    with pytest.raises(financials.FinancialsValidationError, match="invalid_corp_map"):
        financials.parse_corp_codes(b"not a zip")
    xml = '<result><list><stock_code>005930</stock_code><corp_code>00126380</corp_code></list><list><stock_code>005930</stock_code><corp_code>00164779</corp_code></list></result>'
    with pytest.raises(financials.FinancialsValidationError, match="ambiguous"):
        financials.parse_corp_codes(corp_zip(xml))


def test_account_variants_cumulative_income_missing_signed_and_balance_sheet():
    rows = [account(account_nm="수익(매출액)", amount="10", thstrm_add_amount="3,000"),
            account(account_nm="영업이익(손실)", amount="-30", thstrm_add_amount="-90"),
            account(account_nm="당기 순이익(손실)", amount="-", thstrm_add_amount=""),
            account(account_nm="자산총계", amount="10,000", sj_div="BS", thstrm_add_amount="999"),
            account(account_nm="부채총계", amount="0", sj_div="BS"),
            account(account_nm="자본총계", amount="-5", sj_div="BS"),
            account(account_nm="지배기업소유주지분순이익", amount="999999")]
    row = financials.normalize_company_financials("005930", CORPS["005930"], rows, bsns_year=2026, reprt_code="11014", name="삼성전자")
    assert row["revenue_krw"] == 3000 and row["operating_income_krw"] == -90
    assert row["net_income_krw"] is None and row["total_assets_krw"] == 10000
    assert row["total_liabilities_krw"] == 0 and row["total_equity_krw"] == -5
    assert row["cumulative_income"] is True and row["period_end"] == "2026-09-30"
    assert set(row) == financials.STOCK_FIELDS
    assert observed(thstrm_add_amount="-")["cumulative_income"] is False


@pytest.mark.parametrize("value", ["-", "", "NaN", "1,2", None, True, "Infinity", "9007199254740992"])
def test_missing_or_invalid_amount_never_becomes_zero(value):
    assert financials._amount(value) is None


def test_cfs_preferred_without_mixing_ofs_and_correction_receipts():
    rows = [account(fs_div="OFS", amount="9000"), account(amount="100"),
            account(account_nm="영업이익", amount="77", fs_div="OFS"),
            account(account_nm="순이익", amount="999", rcept_no="20261105000001")]
    row = financials.normalize_company_financials("005930", CORPS["005930"], rows, bsns_year=2026, reprt_code="11014", name="삼성전자")
    assert row["fs_div"] == "CFS" and row["revenue_krw"] == 100
    assert row["operating_income_krw"] is None
    assert observed(fs_div="OFS")["fs_div"] == "OFS"


def test_report_candidates_use_kst_and_latest_completed_period():
    assert financials.report_candidates(NOW) == [(2026, "11014"), (2026, "11012"), (2026, "11013"), (2025, "11011"), (2025, "11014")]
    assert financials.report_candidates(datetime.fromisoformat("2026-03-31T15:00:00+00:00"))[0] == (2026, "11013")
    assert financials.report_candidates(datetime(2026, 1, 1, tzinfo=financials.KST))[0] == (2025, "11011")


def test_newest_report_and_only_unresolved_companies_are_queried(tmp_path):
    older = account("000660", bsns_year="2026", reprt_code="11012", thstrm_dt="2026.01.01 ~ 2026.06.30")
    payload, receipt, transport = collect(tmp_path, {"status": "000", "list": [account()]}, {"status": "000", "list": [older]})
    assert payload["stocks"]["005930"]["reprt_code"] == "11014"
    assert payload["stocks"]["000660"]["reprt_code"] == "11012"
    assert receipt["refreshed_count"] == 2 and transport.request.call_count == 2
    assert transport.request.call_args.args[1]["corp_code"] == CORPS["000660"]
    assert transport.request.call_args.kwargs["timeout_seconds"] <= 10


def test_no_data_falls_back_and_batches_never_exceed_100(tmp_path):
    universe = {f"{i:06}": f"company {i}" for i in range(1, 202)}
    mapping = {code: f"{i:08}" for i, code in enumerate(universe, 1)}
    path = tmp_path / "corp.json"
    financials.write_json_atomic(path, {"updated_at": NOW.isoformat(), "stocks": mapping})
    transport = Mock()
    transport.request.return_value = {"status": "013"}
    _, receipt = financials.collect_public_company_financials(transport, universe, corp_cache_path=path, now=NOW)
    assert transport.request.call_count == 15
    assert all(len(call.args[1]["corp_code"].split(",")) <= 100 for call in transport.request.call_args_list)
    assert receipt["unavailable_count"] == 201


@pytest.mark.parametrize("responses,kwargs,reason,calls", [
    ([{"status": "020", "message": "NEVER_PRINT_KEY"}], {}, "rate_limited", 1),
    ([{"status": "013"}], {"max_calls": 1}, "call_budget_exhausted", 1),
    ([], {"max_duration_seconds": 1, "monotonic": Mock(side_effect=[0, 2])}, "duration_budget_exhausted", 0),
])
def test_budget_and_rate_limit_stop_retaining_previous_reports(tmp_path, responses, kwargs, reason, calls):
    old = observed()
    payload, receipt, transport = collect(tmp_path, *responses, previous=snapshot({"005930": old}), **kwargs)
    assert transport.request.call_count == calls and receipt["stop_reason"] == reason
    assert payload["stocks"]["005930"] == old
    assert "NEVER_PRINT_KEY" not in json.dumps(receipt)


def test_api_failure_and_identity_mismatch_keep_previous_observation(tmp_path):
    old = observed()
    payload, receipt, transport = collect(tmp_path, *[RuntimeError("https://fake?crtfc_key=SECRET") for _ in range(5)], previous=snapshot({"005930": old}))
    assert payload["stocks"]["005930"] == old and transport.request.call_count == 5
    assert "SECRET" not in json.dumps(receipt)
    payload, receipt, _ = collect(tmp_path, {"status": "000", "list": [account(stock_code="000660")]},
        *[{"status": "013"}] * 4, previous=snapshot({"005930": old}))
    assert receipt["quarantined_count"] == 2
    assert payload["stocks"]["005930"] == old and payload["stocks"]["000660"]["status"] == "unavailable"


def test_older_report_never_downgrades_cached_period_and_no_data_falls_back(tmp_path):
    old = observed()
    older = account(reprt_code="11012", thstrm_dt="2026.01.01 ~ 2026.06.30")
    payload, receipt, transport = collect(tmp_path, {"status": "013"}, {"status": "000", "list": [older]},
        previous=snapshot({"005930": old}), universe={"005930": "삼성전자"})
    assert payload["stocks"]["005930"] == old
    assert transport.request.call_count == 2 and receipt["retained_count"] == 1


def test_corp_request_failure_retains_reports_and_sanitizes_receipt(tmp_path):
    path = tmp_path / "missing-corp.json"
    transport = Mock()
    transport.request.side_effect = RuntimeError("https://fake?crtfc_key=SECRET")
    payload, receipt = financials.collect_public_company_financials(transport, UNIVERSE,
        corp_cache_path=path, previous=snapshot({"005930": observed()}), now=NOW)
    assert payload["stocks"]["005930"] == observed()
    assert receipt["stop_reason"] == "corp_map_request_failed"
    assert transport.request.call_count == 1 and "SECRET" not in json.dumps(receipt)


def test_corp_map_cache_seven_day_reuse_and_budget_counts_map_request(tmp_path):
    transport = Mock()
    transport.request.side_effect = [corp_zip(), {"status": "020"}]
    path = corp_cache(tmp_path, age=7)
    _, receipt = financials.collect_public_company_financials(transport, UNIVERSE, corp_cache_path=path, now=NOW)
    assert transport.request.call_args_list[0].args[0] == "corpCode.xml"
    assert receipt["attempted_count"] == 2
    assert json.loads(path.read_text())["updated_at"] == NOW.isoformat()
    transport = Mock()
    transport.request.return_value = {"status": "020"}
    financials.collect_public_company_financials(transport, UNIVERSE, corp_cache_path=corp_cache(tmp_path, age=6), now=NOW)
    assert transport.request.call_args.args[0] == "fnlttMultiAcnt.json"


def test_projection_whitelist_accepted_membership_and_no_daily_staleness():
    row = {**observed(), "account_no": "private"}
    raw = snapshot({"005930": row, "000660": {**row, "code": "005930"}})
    projected = financials.project_public_company_financials(raw, ["005930", "000660", "123456"], NOW + timedelta(days=90))
    assert projected["stocks"]["005930"]["status"] == "observed"
    assert projected["stocks"]["000660"] == financials._unavailable("000660")
    assert "private" not in json.dumps(projected)
    financials.validate_public_company_financials(projected, projected["stocks"])
    assert set(financials.project_public_company_financials(raw, ["005930"])["stocks"]) == {"005930"}


@pytest.mark.parametrize("mutation", [
    lambda p: p.update(secret="private"),
    lambda p: p["stocks"]["005930"].update(code="000660"),
    lambda p: p["stocks"]["005930"].update(revenue_krw=float("nan")),
    lambda p: p["stocks"]["005930"].update(revenue_krw=True),
    lambda p: p["stocks"]["005930"].update(status="unavailable"),
    lambda p: p["stocks"]["005930"].update(rcept_no="invalid"),
    lambda p: p["stocks"]["005930"].update(period_label="wrong"),
])
def test_public_validation_rejects_private_fields_identity_and_invalid_observations(mutation):
    payload = snapshot({"005930": observed()})
    mutation(payload)
    with pytest.raises(financials.FinancialsValidationError):
        financials.validate_public_company_financials(payload, UNIVERSE)


def test_cli_missing_key_skip_and_api_failure_exit_zero_keep_exact_previous_bytes(tmp_path, monkeypatch, capsys):
    universe, output = tmp_path / "universe.json", tmp_path / "financials.json"
    universe.write_text(json.dumps([{"code": code, "name": name} for code, name in UNIVERSE.items()]), encoding="utf-8")
    financials.write_json_atomic(output, snapshot({"005930": observed()}))
    original = output.read_bytes()
    args = ["--universe-path", str(universe), "--output", str(output), "--corp-cache", str(corp_cache(tmp_path))]
    monkeypatch.delenv("OPENDART_API_KEY", raising=False)
    create = Mock()
    monkeypatch.setattr(cli, "OpenDartTransport", create)
    assert cli.main(args) == 0
    create.assert_not_called()
    assert output.read_bytes() == original
    report = output.with_name("financials.receipt.json")
    assert json.loads(report.read_text())["stop_reason"] == "missing_api_key"
    monkeypatch.setenv("OPENDART_API_KEY", "SECRET")
    create.return_value.request.side_effect = RuntimeError("https://fake?crtfc_key=SECRET")
    assert cli.main(args) == 0
    assert output.read_bytes() == original
    assert "SECRET" not in capsys.readouterr().out + report.read_text()


def test_transport_hides_url_exception_chain_and_does_not_retry(monkeypatch):
    opener = Mock(side_effect=OSError("https://opendart?crtfc_key=SECRET"))
    monkeypatch.setattr(financials, "urlopen", opener)
    with pytest.raises(financials.FinancialsValidationError, match="^request_failed$") as error:
        financials.OpenDartTransport("SECRET").request("fnlttMultiAcnt.json", {}, timeout_seconds=2)
    assert error.value.__suppress_context__ is True and opener.call_count == 1


def test_cli_budget_exhaustion_keeps_cache_and_exits_zero(tmp_path, monkeypatch):
    universe, output = tmp_path / "universe.json", tmp_path / "financials.json"
    universe.write_text(json.dumps([{"code": code, "name": name} for code, name in UNIVERSE.items()]), encoding="utf-8")
    financials.write_json_atomic(output, snapshot({"005930": observed()}))
    original = output.read_bytes()
    monkeypatch.setenv("OPENDART_API_KEY", "fake-key")
    transport = Mock()
    transport.request.return_value = {"status": "013"}
    monkeypatch.setattr(cli, "OpenDartTransport", Mock(return_value=transport))
    assert cli.main(["--universe-path", str(universe), "--output", str(output),
                     "--corp-cache", str(corp_cache(tmp_path)), "--max-calls", "1"]) == 0
    receipt = json.loads(output.with_name("financials.receipt.json").read_text(encoding="utf-8"))
    assert receipt["stop_reason"] == "call_budget_exhausted" and output.read_bytes() == original


def test_source_snapshot_allowlists_new_lane_only():
    from scripts.aws_public_source_snapshot import PUBLIC_FILES
    assert "domains/market_data/public_company_financials.py" in PUBLIC_FILES
    assert "scripts/refresh_public_company_financials.py" in PUBLIC_FILES
