from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
REFRESH_SCRIPT = ROOT / "scripts" / "refresh_public_scan_via_gateway.py"
PROVIDER_FACTORY = ROOT / "domains" / "market_data" / "provider_factory.py"
LONGTERM_REFRESH_SCRIPT = ROOT / "scripts" / "refresh_public_longterm_daily_via_gateway.py"
LONGTERM_RESEARCH_SCRIPT = ROOT / "scripts" / "refresh_public_longterm_research.py"
PUBLIC_API_ENSURE = ROOT / "scripts" / "ensure_public_api_server.ps1"
PUBLIC_API_RUNNER = ROOT / "scripts" / "run_public_api_server.ps1"
PUBLIC_API_WRAPPER = ROOT / "public_api.py"
OPERATOR_API = ROOT / "platform" / "api" / "api_server.py"


def test_public_gateway_refresh_exposes_only_market_data_methods() -> None:
    content = REFRESH_SCRIPT.read_text(encoding="utf-8")
    factory_content = PROVIDER_FACTORY.read_text(encoding="utf-8")

    assert "class PublicMarketDataGateway" not in content
    assert "KiwoomGatewayClient" not in content
    assert "class ReadOnlyMarketDataAdapter" in factory_content
    assert "return ReadOnlyMarketDataAdapter(" in factory_content
    assert '"live_orders_enabled": False' in factory_content
    assert '"order_submit": False' in factory_content
    assert '"order_cancel": False' in factory_content
    assert "--output-path" in content
    assert "os.replace(temporary_snapshot, output_path)" in content
    assert "submit_stock_order" not in factory_content
    assert "get_account_numbers" not in factory_content
    assert "account_snapshot" not in factory_content


def test_public_longterm_refresh_uses_only_gateway_daily_bars() -> None:
    content = LONGTERM_REFRESH_SCRIPT.read_text(encoding="utf-8")

    assert "class PublicLongTermDailyGateway" in content
    assert "KiwoomGatewayClient" in content
    assert "def get_daily(" in content
    assert 'default=tradable_core_count()' in content
    assert 'default=10' in content
    assert "cache_is_current" in content
    assert '"insufficient_history"' in content
    assert "submit_stock_order" not in content
    assert "get_account_numbers" not in content
    assert "account_snapshot" not in content


def test_public_longterm_research_refresh_stays_research_only() -> None:
    content = LONGTERM_RESEARCH_SCRIPT.read_text(encoding="utf-8")

    assert 'os.environ["KIWOM_RESEARCH_ONLY_API"] = "1"' in content
    assert "_longterm_rows_from_latest_snapshot(force_refresh=True)" in content
    assert "service.refresh_board(" in content
    assert 'help="Exact universe count; defaults to --universe-path length."' in content
    assert "args.expected_count = len(source_items)" in content
    assert "args.min_return_coverage = max(1, expected_count - 10)" in content
    assert 'board.get("research_only") is not True' in content
    assert 'board.get("autotrade_eligible") is not False' in content
    assert "run_next_session_orders" not in content
    assert "submit_stock_order" not in content


def test_public_api_runs_research_only_and_disables_direct_cache_refresh() -> None:
    ensure_content = PUBLIC_API_ENSURE.read_text(encoding="utf-8")
    runner_content = PUBLIC_API_RUNNER.read_text(encoding="utf-8")
    wrapper_content = PUBLIC_API_WRAPPER.read_text(encoding="utf-8")
    api_content = OPERATOR_API.read_text(encoding="utf-8")

    assert "set KIWOM_RESEARCH_ONLY_API=1" in ensure_content
    assert "$signature.research_only -ne $true" in ensure_content
    assert '$env:KIWOM_RESEARCH_ONLY_API = "1"' in runner_content
    assert '"research_only": os.environ.get("KIWOM_RESEARCH_ONLY_API") == "1"' in wrapper_content
    assert 'os.environ.get("KIWOM_RESEARCH_ONLY_API") != "1"' in wrapper_content
    refresh_function = api_content[api_content.index("def _refresh_live_daily_cache"):]
    refresh_function = refresh_function[: refresh_function.index("\n\ndef ", 1)]
    assert "if _research_only_api_mode():" in refresh_function
    assert refresh_function.index("if _research_only_api_mode():") < refresh_function.index("subprocess.run(")
