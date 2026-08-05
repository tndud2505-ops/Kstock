from __future__ import annotations

import pandas as pd

from kiwoom_client import KiwoomClient


def _client() -> KiwoomClient:
    client = KiwoomClient.__new__(KiwoomClient)
    client._foreign_buy_source_cache = {}
    return client


def test_classic_openapi_foreign_average_uses_opt10059_gross_buy_rows() -> None:
    client = _client()
    calls: list[tuple[str, str, dict[str, str]]] = []

    def fake_block_request(trcode: str, output: str, **inputs: str) -> pd.DataFrame:
        calls.append((trcode, output, inputs))
        values = ["3", "4"] if inputs["금액수량구분"] == "1" else ["100", "200"]
        return pd.DataFrame({"일자": ["20260714", "20260715"], "외국인투자자": values})

    client._block_request_df = fake_block_request  # type: ignore[method-assign]
    client.get_daily = lambda *_args, **_kwargs: pd.DataFrame(  # type: ignore[method-assign]
        {"date": ["20260714", "20260715"], "close": [25_000, 25_000]}
    )

    prices = client.get_foreign_avg_prices("005930", "20260715", windows=(1, 2))
    source = client.get_foreign_avg_price_source("005930", "20260715", count=2)

    assert [call[0] for call in calls] == ["opt10059", "opt10059"]
    assert all(call[1] == "종목별투자자기관별" for call in calls)
    assert [call[2]["금액수량구분"] for call in calls] == ["1", "2"]
    assert all(call[2]["매매구분"] == "1" for call in calls)
    assert source["foreign_buy_amt"].tolist() == [3_000_000.0, 4_000_000.0]
    assert source["foreign_buy_qty"].tolist() == [100, 200]
    assert source["source_method"].unique().tolist() == ["gross_foreign_buy_vwap_v1"]
    assert prices["1"] == 20_000.0
    assert prices["2"] == 7_000_000.0 / 300.0


def test_classic_openapi_does_not_fall_back_to_opt10045_estimates() -> None:
    client = _client()
    calls: list[str] = []

    def failing_block_request(trcode: str, _output: str, **_inputs: str) -> pd.DataFrame:
        calls.append(trcode)
        raise RuntimeError("unavailable")

    client._block_request_df = failing_block_request  # type: ignore[method-assign]

    source = client.get_foreign_avg_price_source("005930", "20260715", count=40)

    assert calls == ["opt10059"]
    assert source.empty
    assert "foreign_buy_qty" in source.columns
    assert "foreign_buy_amt" in source.columns
