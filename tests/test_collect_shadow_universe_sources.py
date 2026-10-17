from __future__ import annotations

from pathlib import Path
import os

import pandas as pd

from scripts import collect_shadow_universe_sources as collector


def test_kind_parser_keeps_only_six_digit_kospi_and_kosdaq() -> None:
    raw = """
    <html><body><table>
      <tr><th>회사명</th><th>시장구분</th><th>종목코드</th></tr>
      <tr><td>보통회사</td><td>유가증권</td><td>000001</td></tr>
      <tr><td>코스닥회사</td><td>코스닥</td><td>000002</td></tr>
      <tr><td>코스닥회사</td><td>코스닥</td><td>000002</td></tr>
      <tr><td>코넥스회사</td><td>코넥스</td><td>000003</td></tr>
      <tr><td>알파코드</td><td>코스닥</td><td>0218L0</td></tr>
    </table></body></html>
    """.encode("euc-kr")

    assert collector.parse_kind_company_list(raw) == [
        {"code": "000001", "name": "보통회사", "market": "KOSPI"},
        {"code": "000002", "name": "코스닥회사", "market": "KOSDAQ"},
    ]


def test_kiwoom_normalizer_excludes_non_stock_markets() -> None:
    rows, audit = collector.normalize_kiwoom_master_rows(
        [
            {
                "code": "A000001",
                "name": "거래소회사",
                "marketName": "거래소",
                "listCount": "1,000",
                "lastPrice": "+2,000",
            },
            {"code": "000002", "name": "코스닥회사", "marketName": "코스닥"},
            {"code": "069500", "name": "ETF", "marketName": "ETF"},
            {"code": "395400", "name": "리츠", "marketName": "리츠"},
        ]
    )

    assert rows == [
        {"code": "000001", "name": "거래소회사", "market": "KOSPI"},
        {"code": "000002", "name": "코스닥회사", "market": "KOSDAQ"},
    ]
    assert audit["000001"]["list_count"] == 1_000.0
    assert audit["000001"]["last_price"] == 2_000.0


def test_kind_parser_retains_the_official_industry_by_header() -> None:
    raw = """<table>
    <tr><th>회사명</th><th>시장구분</th><th>종목코드</th><th>업종</th></tr>
    <tr><td>회사</td><td>코스닥</td><td>059100</td><td>전자부품  제조업</td></tr>
    </table>""".encode("euc-kr")
    assert collector.parse_kind_company_list(raw)[0]["industry"] == "전자부품 제조업"


def test_kiwoom_industry_metadata_survives_research_source_normalization() -> None:
    rows, _ = collector.normalize_kiwoom_master_rows([
        {"code": "000001", "name": "sample", "marketName": "거래소", "upName": "  official   industry  "},
    ])
    assert rows[0]["industry"] == "official industry"
    assert "group_key" not in rows[0]


def test_history_metrics_are_sealed_to_selection_session() -> None:
    frame = pd.DataFrame(
        [
            {"date": "20260807", "close": 100, "volume": 10},
            {"date": "20260810", "close": 110, "volume": 20},
            {"date": "20260811", "close": 999, "volume": 999},
        ]
    )

    row = collector._history_row(
        "000001",
        frame,
        selection_session="20260810",
        audit={"list_count": 1_000, "last_price": 110},
    )

    assert row == {
        "code": "000001",
        "average_trading_value_20d": 1_600.0,
        "median_trading_value_20d": 1_600.0,
        "market_cap": 110_000.0,
        "completed_session_count": 2,
        "latest_session": "20260810",
    }


def test_collection_module_has_no_order_or_activation_surface() -> None:
    source = Path(collector.__file__).read_text(encoding="utf-8")
    lowered = source.lower()
    assert "submit_order" not in lowered
    assert "cancel_order" not in lowered
    assert "live_orders_enabled\": true" not in lowered
    assert "activation_allowed\": true" not in lowered


def test_safe_root_rejects_existing_child_link(tmp_path: Path) -> None:
    fixed = tmp_path / "fixed"
    outside = tmp_path / "outside"
    fixed.mkdir()
    outside.mkdir()
    linked = fixed / "linked"
    try:
        os.symlink(outside, linked, target_is_directory=True)
    except (OSError, NotImplementedError):
        return

    try:
        collector._assert_safe_root(linked / "20260816", expected_parent=fixed)
    except ValueError as exc:
        assert "links" in str(exc) or "escaped" in str(exc)
    else:
        raise AssertionError("child link must be rejected")
