import sys
import types
import unittest
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import kiwoom_client as kiwoom_client_module


class _FakeBatchApi:
    def __init__(self, rows: list[dict[str, object]]) -> None:
        self.rows = rows
        self.received = False
        self.tr_remained = False
        self.tr_data = None
        self.tr_items = None
        self.tr_record = None
        self.calls: list[dict[str, object]] = []

    def CommKwRqData(self, code_list, next_flag, code_count, type_flag, rqname, screen):
        self.calls.append(
            {
                "code_list": code_list,
                "next_flag": next_flag,
                "code_count": code_count,
                "type_flag": type_flag,
                "rqname": rqname,
                "screen": screen,
            }
        )
        self.tr_data = pd.DataFrame(self.rows)
        self.received = True
        return 0


class KiwoomClientBatchQuoteTests(unittest.TestCase):
    def test_get_current_prices_uses_single_kw_request_for_multiple_codes(self) -> None:
        client = object.__new__(kiwoom_client_module.KiwoomClient)
        api = _FakeBatchApi(
            [
                {"종목코드": "005930", "현재가": "71000"},
                {"종목코드": "000660", "현재가": "-121000"},
            ]
        )

        client.ensure_login = lambda: None
        client._throttle = lambda: None
        client._api = lambda: api
        client._normalize_code = types.MethodType(kiwoom_client_module.KiwoomClient._normalize_code, client)
        client._clean_text = types.MethodType(kiwoom_client_module.KiwoomClient._clean_text, client)
        client._coerce_numeric = types.MethodType(kiwoom_client_module.KiwoomClient._coerce_numeric, client)
        client._find_column = types.MethodType(kiwoom_client_module.KiwoomClient._find_column, client)
        client._find_column_contains = types.MethodType(kiwoom_client_module.KiwoomClient._find_column_contains, client)

        original_parser = kiwoom_client_module._pykiwoom_parser
        original_pythoncom = kiwoom_client_module._pykiwoom_pythoncom
        try:
            kiwoom_client_module._pykiwoom_parser = types.SimpleNamespace(
                read_enc=lambda _: "",
                parse_dat=lambda *_: {"output": [{"관심종목정보": ["종목코드", "현재가"]}]},
            )
            kiwoom_client_module._pykiwoom_pythoncom = types.SimpleNamespace(PumpWaitingMessages=lambda: None)

            result = kiwoom_client_module.KiwoomClient.get_current_prices(client, ["A005930", "000660", "005930"])
        finally:
            kiwoom_client_module._pykiwoom_parser = original_parser
            kiwoom_client_module._pykiwoom_pythoncom = original_pythoncom

        self.assertEqual(result, {"005930": 71000, "000660": 121000})
        self.assertEqual(len(api.calls), 1)
        self.assertEqual(api.calls[0]["code_list"], "005930;000660")
        self.assertEqual(api.calls[0]["code_count"], 2)

    def test_get_current_prices_falls_back_to_single_requests_when_kw_request_fails(self) -> None:
        client = object.__new__(kiwoom_client_module.KiwoomClient)
        fallback_calls: list[str] = []

        client._normalize_code = types.MethodType(kiwoom_client_module.KiwoomClient._normalize_code, client)
        client._request_multi_code_df = lambda codes: (_ for _ in ()).throw(RuntimeError("kw failed"))
        client.get_current_price = lambda code: fallback_calls.append(code) or (71000 if code == "005930" else 121000)

        result = kiwoom_client_module.KiwoomClient.get_current_prices(client, ["005930", "000660"])

        self.assertEqual(result, {"005930": 71000, "000660": 121000})
        self.assertEqual(fallback_calls, ["005930", "000660"])
