from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import Mock

import pytest

from domains.market_data.public_company_fundamentals import KST
from scripts import export_public_stock_disclosures as exporter
from scripts import refresh_public_stock_disclosures as collector
from scripts.export_public_pages_static_snapshots import _export_stock_disclosures

NOW = datetime(2026, 11, 6, 15, tzinfo=KST)
UNIVERSE = {"005930": "삼성전자", "000660": "SK하이닉스"}


@pytest.fixture(autouse=True)
def fixed_collection_and_export_clock(monkeypatch):
    from scripts import export_public_pages_static_snapshots as static_export

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return NOW.astimezone(tz) if tz else NOW

    monkeypatch.setattr(collector, "datetime", Clock)
    monkeypatch.setattr(static_export, "datetime", Clock)


def raw_row(offset=0, *, code="005930", serial=1, title="분기보고서"):
    return {"stock_code": code, "rcept_no": f"20261106{serial:06}", "report_nm": title,
            "rcept_dt": (NOW.date() - timedelta(days=offset)).strftime("%Y%m%d")}


def state(rows=None, **extra):
    return {"schema_version": 1, "source": "OpenDART", "updated_at": NOW.isoformat(), "names": UNIVERSE,
            "last_successful_collection_date": "2026-11-05", "pending": None,
            "rows": rows if rows is not None else [raw_row(1)], **extra}


def write(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def descriptor(path, public_path):
    raw = path.read_bytes()
    return {"path": public_path, "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}


def public_payload(code="005930"):
    return exporter.build_public_disclosure_payload(code=code, name=UNIVERSE.get(code, "test"),
        rows=[raw_row(code=code)], updated_at=NOW.isoformat())


@pytest.mark.parametrize("previous,expected_start", [
    (None, (NOW.date() - timedelta(days=90)).strftime("%Y%m%d")),
    (state(), "20261104"),
    (state(last_successful_collection_date="2026-01-01"), (NOW.date() - timedelta(days=90)).strftime("%Y%m%d")),
])
def test_incremental_window_and_normal_no_data(previous, expected_start):
    fetch = Mock(return_value={"status": "013"})
    result, receipt = collector.collect_disclosures(UNIVERSE, api_key="fake", previous=previous, now=NOW, fetch_page=fetch)
    assert fetch.call_count == 3
    assert fetch.call_args_list[0].kwargs["params"]["bgn_de"] == expected_start
    assert fetch.call_args_list[0].kwargs["params"]["end_de"] == "20261106"
    assert result["last_successful_collection_date"] == "2026-11-06" and result["pending"] is None
    assert receipt["status"] == "complete" and not receipt["warnings"]


def test_merge_receipt_dedupe_membership_90_day_pruning_and_twenty_per_stock():
    old = [raw_row(i, serial=i + 1) for i in range(30)] + [raw_row(91, serial=50), raw_row(-1, serial=51)]
    incoming = [raw_row(serial=1, title="정정 보고서"), raw_row(code="123456", serial=60), raw_row(code="000660", serial=61)]
    result = exporter.merge_disclosure_rows(old, incoming, codes=set(UNIVERSE), today=NOW.date())
    assert len(result) == 21 and len({row["rcept_no"] for row in result}) == 21
    assert sum(row["stock_code"] == "005930" for row in result) == 20
    assert next(row for row in result if row["rcept_no"] == raw_row()["rcept_no"])["report_nm"] == "정정 보고서"
    assert not {raw_row(91, serial=50)["rcept_no"], raw_row(-1, serial=51)["rcept_no"]} & {row["rcept_no"] for row in result}
    boundary = exporter.merge_disclosure_rows([raw_row(90), raw_row(91, serial=2)], [], codes=set(UNIVERSE), today=NOW.date())
    assert len(boundary) == 1


def test_large_page_count_budget_checkpoints_and_resumes_without_advancing_watermark():
    fetch = Mock(return_value={"status": "000", "total_page": 700, "list": [raw_row(serial=2)]})
    result, receipt = collector.collect_disclosures(UNIVERSE, api_key="fake", previous=state(), now=NOW,
                                                  max_calls=2, fetch_page=fetch)
    assert fetch.call_count == 2 and receipt["stop_reason"] == "call_budget_exhausted"
    assert len(result["rows"]) == 2 and result["last_successful_collection_date"] == "2026-11-05"
    assert result["pending"]["page_no"] == 3
    fetch = Mock(return_value={"status": "013"})
    resumed, receipt = collector.collect_disclosures(UNIVERSE, api_key="fake", previous=result, now=NOW, fetch_page=fetch)
    assert fetch.call_args_list[0].kwargs["params"]["page_no"] == 3
    assert receipt["status"] == "complete" and resumed["last_successful_collection_date"] == "2026-11-06"


def test_duration_budget_bounds_timeout_and_stops_before_next_call():
    fetch = Mock(return_value={"status": "013"})
    result, receipt = collector.collect_disclosures(UNIVERSE, api_key="fake", previous=state(), now=NOW,
        max_duration_seconds=2, monotonic=Mock(side_effect=[0, 0.5, 2.1]), fetch_page=fetch)
    assert fetch.call_count == 1 and fetch.call_args.kwargs["timeout_sec"] == 1.5
    assert receipt["stop_reason"] == "duration_budget_exhausted"
    assert result["last_successful_collection_date"] == "2026-11-05" and result["rows"] == state()["rows"]


def test_backfill_cursor_survives_midnight_and_rolls_window_forward_after_completion():
    fetch = Mock(return_value={"status": "000", "total_page": 700, "list": [raw_row()]})
    first, _ = collector.collect_disclosures(UNIVERSE, api_key="fake", now=NOW, max_calls=1, fetch_page=fetch)
    assert first["last_successful_collection_date"] is None
    fetch = Mock(return_value={"status": "013"})
    second, _ = collector.collect_disclosures(UNIVERSE, api_key="fake", previous=first, now=NOW + timedelta(days=1), fetch_page=fetch)
    params = fetch.call_args_list[0].kwargs["params"]
    assert params["page_no"] == 2 and params["bgn_de"] == (NOW.date() - timedelta(days=89)).strftime("%Y%m%d")
    assert second["last_successful_collection_date"] == "2026-11-06" and second["pending"] is None
    fetch = Mock(return_value={"status": "013"})
    collector.collect_disclosures(UNIVERSE, api_key="fake", previous=second, now=NOW + timedelta(days=2), fetch_page=fetch)
    params = fetch.call_args_list[0].kwargs["params"]
    assert params["bgn_de"] == "20261105" and params["end_de"] == "20261108"


@pytest.mark.parametrize("response,reason", [({"status": "020"}, "rate_limited"),
    ({"status": "010", "message": "crtfc_key=SECRET"}, "disclosure_request_failed"),
    (RuntimeError("https://example?crtfc_key=SECRET"), "disclosure_request_failed")])
def test_rate_limit_and_errors_stop_retain_observations_and_sanitize(response, reason):
    fetch = Mock(side_effect=response) if isinstance(response, Exception) else Mock(return_value=response)
    result, receipt = collector.collect_disclosures(UNIVERSE, api_key="SECRET", previous=state(), now=NOW, fetch_page=fetch)
    assert fetch.call_count == 1 and receipt["stop_reason"] == reason
    assert result["rows"] == state()["rows"] and result["last_successful_collection_date"] == "2026-11-05"
    assert "SECRET" not in json.dumps([result, receipt])


def test_cli_missing_key_api_failure_and_invalid_cache_exit_zero_retain_exact_cache(tmp_path, monkeypatch, capsys):
    universe = tmp_path / "universe.json"
    cache = tmp_path / "cache"
    write(universe, [{"code": code, "name": name} for code, name in UNIVERSE.items()])
    write(cache / "raw-window.json", state())
    original = (cache / "raw-window.json").read_bytes()
    args = ["--universe-path", str(universe), "--cache-dir", str(cache)]
    monkeypatch.delenv("OPENDART_API_KEY", raising=False)
    opener = Mock(side_effect=OSError("https://example?crtfc_key=SECRET"))
    monkeypatch.setattr(exporter, "urlopen", opener)
    assert collector.main(args) == 0
    assert json.loads((cache / "receipt.json").read_text(encoding="utf-8"))["stop_reason"] == "missing_api_key"
    opener.assert_not_called()
    monkeypatch.setenv("OPENDART_API_KEY", "SECRET")
    assert collector.main(args) == 0 and (cache / "raw-window.json").read_bytes() == original
    assert opener.call_count == 1 and "SECRET" not in capsys.readouterr().out + (cache / "receipt.json").read_text(encoding="utf-8")
    (cache / "raw-window.json").write_text("broken", encoding="utf-8")
    assert collector.main(args) == 0 and (cache / "raw-window.json").read_text(encoding="utf-8") == "broken"


def test_cli_checkpoints_partial_pages_and_keeps_previous_on_next_failed_run(tmp_path, monkeypatch):
    universe, cache = tmp_path / "universe.json", tmp_path / "cache"
    write(universe, [{"code": code, "name": name} for code, name in UNIVERSE.items()])
    write(cache / "raw-window.json", state())
    args = ["--universe-path", str(universe), "--cache-dir", str(cache), "--max-calls", "1"]
    monkeypatch.setenv("OPENDART_API_KEY", "fake")
    response = Mock()
    response.__enter__ = Mock(return_value=response)
    response.__exit__ = Mock(return_value=False)
    response.read.return_value = json.dumps({"status": "000", "list": [raw_row(serial=2)], "total_page": 700}).encode()
    monkeypatch.setattr(exporter, "urlopen", Mock(return_value=response))
    assert collector.main(args) == 0
    saved = json.loads((cache / "raw-window.json").read_text(encoding="utf-8"))
    assert saved["pending"]["page_no"] == 2 and len(saved["rows"]) == 2
    original = (cache / "raw-window.json").read_bytes()
    monkeypatch.setattr(exporter, "urlopen", Mock(side_effect=OSError("failed")))
    assert collector.main(args) == 0 and (cache / "raw-window.json").read_bytes() == original


def test_transport_suppresses_credential_exception_and_legacy_fetch_still_works(monkeypatch):
    opener = Mock(side_effect=OSError("https://example?crtfc_key=SECRET"))
    monkeypatch.setattr(exporter, "urlopen", opener)
    with pytest.raises(RuntimeError, match="^disclosure_request_failed$") as error:
        exporter._fetch_open_dart_page(api_key="SECRET", params={}, timeout_sec=1)
    assert error.value.__suppress_context__ is True
    fetch = Mock(return_value={"status": "013"})
    monkeypatch.setattr(exporter, "_fetch_open_dart_page", fetch)
    assert exporter._fetch_open_dart_rows(api_key="fake", start_date="20261101", end_date="20261106", timeout_sec=2, max_pages=2) == []
    assert fetch.call_count == 3


def test_export_projects_accepted_codes_omits_empty_and_prunes_without_collection(tmp_path):
    write(tmp_path / "cache/public_stock_disclosures/raw-window.json", state([
        {**raw_row(), "account_no": "private", "crtfc_key": "SECRET"}, raw_row(code="000660", serial=2), raw_row(91, serial=3)]))
    staging = tmp_path / "staging"
    result = _export_stock_disclosures(tmp_path, staging, tmp_path / "previous", ["005930", "123456"])
    assert set(result["descriptors"]) == {exporter.DISCLOSURE_INDEX_PATH}
    payload = json.loads((staging / "disclosures/005930.json").read_text(encoding="utf-8"))
    exporter.validate_public_disclosure_payload(payload, "005930")
    assert len(payload["disclosures"]) == 1 and "SECRET" not in json.dumps(payload) and "account_no" not in json.dumps(payload)
    index = json.loads((staging / "disclosures/index.json").read_text(encoding="utf-8"))
    assert exporter.disclosure_index_descriptors(index) == {"data/disclosures/005930.json": descriptor(staging / "disclosures/005930.json", "data/disclosures/005930.json")}
    assert result["descriptors"][exporter.DISCLOSURE_INDEX_PATH] == descriptor(staging / "disclosures/index.json", exporter.DISCLOSURE_INDEX_PATH)


def test_export_retains_previous_public_files_and_isolates_single_malformed_file(tmp_path):
    previous, staging = tmp_path / "previous", tmp_path / "staging"
    write(previous / "disclosures/005930.json", public_payload())
    write(previous / "disclosures/000660.json", {**public_payload("000660"), "code": "005930"})
    result = _export_stock_disclosures(tmp_path, staging, previous, list(UNIVERSE))
    assert set(result["descriptors"]) == {exporter.DISCLOSURE_INDEX_PATH}
    assert set(json.loads((staging / "disclosures/index.json").read_text(encoding="utf-8"))["files"]) == {"005930.json"}
    assert result["warnings"] == [{"artifact": "data/disclosures/000660.json", "reason": "invalid_optional_disclosure_artifact"}]


def test_source_snapshot_and_manifest_downloader_use_disclosure_inventory(tmp_path):
    from scripts.aws_public_source_snapshot import PUBLIC_FILES
    from scripts.sync_kstock_public_bundle import ROOT_FILES, _manifest_descriptors
    assert {"scripts/refresh_public_stock_disclosures.py", "scripts/export_public_stock_disclosures.py"} <= PUBLIC_FILES
    hashes = {f"data/{name}": {"path": f"data/{name}", "bytes": 1, "sha256": "a" * 64} for name in ROOT_FILES if name != "manifest.json"}
    path = exporter.DISCLOSURE_INDEX_PATH
    hashes[path] = {"path": path, "bytes": 1, "sha256": "b" * 64}
    manifest = {"artifact_hashes": hashes, "stock_exports": [{"detail": "data/stocks/005930.json", "detail_bytes": 1,
        "detail_sha256": "c" * 64, "chart": "data/stocks/005930-chart.json", "chart_bytes": 1, "chart_sha256": "d" * 64}]}
    assert _manifest_descriptors(manifest)[path] == hashes[path]


@pytest.mark.parametrize("codes", [[], ["005930", "000660"]])
def test_export_keeps_manifest_inventory_constant_and_index_files_sorted(tmp_path, codes):
    write(tmp_path / "cache/public_stock_disclosures/raw-window.json", state([raw_row(), raw_row(code="000660", serial=2)]))
    staging = tmp_path / "staging"
    result = _export_stock_disclosures(tmp_path, staging, tmp_path / "previous", codes)
    assert list(result["descriptors"]) == [exporter.DISCLOSURE_INDEX_PATH]
    index = json.loads((staging / "disclosures/index.json").read_text(encoding="utf-8"))
    assert set(index) == {"schema_version", "source", "generated_at", "files"}
    assert index["schema_version"] == 1 and index["source"] == "OpenDART"
    assert list(index["files"]) == sorted(f"{code}.json" for code in codes)
    for row in index["files"].values():
        assert set(row) == {"bytes", "sha256"}


@pytest.mark.parametrize("mutation", [
    lambda p: p.update(source="wrong"),
    lambda p: p.update(generated_at="invalid"),
    lambda p: p["files"].update({"../outside.json": {"bytes": 1, "sha256": "a" * 64}}),
    lambda p: p["files"].update({"005930.json": {"bytes": True, "sha256": "a" * 64}}),
    lambda p: p["files"].update({"005930.json": {"bytes": 1, "sha256": "bad"}}),
])
def test_disclosure_index_rejects_invalid_metadata_paths_and_descriptors(mutation):
    index = {"schema_version": 1, "source": "OpenDART", "generated_at": NOW.isoformat(), "files": {}}
    mutation(index)
    with pytest.raises(ValueError):
        exporter.disclosure_index_descriptors(index)


def test_unlisted_legacy_index_is_quarantined_but_path_traversal_is_blocked(tmp_path):
    write(tmp_path / "disclosures/manifest.json", {"source": "OpenDART"})
    result = exporter.inspect_disclosure_artifacts(tmp_path, {}, list(UNIVERSE))
    assert result == {"accepted": [], "quarantined": [{"artifact": "data/disclosures/manifest.json", "reason": "invalid_optional_disclosure_artifact"}]}
    with pytest.raises(ValueError, match="unsafe_disclosure_artifact_path"):
        exporter.inspect_disclosure_artifacts(tmp_path, {"artifact_hashes": {"data/disclosures/../outside.json": {}}}, list(UNIVERSE))
