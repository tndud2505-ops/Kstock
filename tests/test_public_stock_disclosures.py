from __future__ import annotations

import json
import tempfile
import unittest
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse


ROOT = Path(__file__).resolve().parents[1]
PUBLIC_API_PATH = ROOT / "platform" / "api" / "public_api.py"


class PublicStockDisclosureTests(unittest.TestCase):
    def test_open_dart_fetcher_reads_every_page(self) -> None:
        from domains.events.watchlist_event_service_application import GoogleNewsRssProvider

        calls: list[int] = []

        class FakeResponse:
            def __init__(self, payload: dict) -> None:
                self.payload = payload

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb) -> None:
                return None

            def read(self) -> bytes:
                return json.dumps(self.payload).encode("utf-8")

        def fake_urlopen(request, timeout):
            page_no = int(parse_qs(urlparse(request.full_url).query)["page_no"][0])
            calls.append(page_no)
            return FakeResponse(
                {
                    "status": "000",
                    "total_page": 2,
                    "list": [{"report_nm": f"Report {page_no}"}],
                }
            )

        with patch("domains.events.watchlist_event_service_application.urlopen", fake_urlopen):
            rows = GoogleNewsRssProvider._default_open_dart_fetcher(
                api_key="demo-key",
                bgn_de="20260801",
                end_de="20260901",
                page_count=100,
                timeout_sec=1,
                max_pages=5,
                raise_on_error=True,
            )

        self.assertEqual(calls, [1, 2])
        self.assertEqual([row["report_nm"] for row in rows], ["Report 1", "Report 2"])

    def test_export_payload_keeps_only_official_rows_for_the_stock(self) -> None:
        from scripts.export_public_stock_disclosures import build_public_disclosure_payload

        payload = build_public_disclosure_payload(
            code="005930",
            name="삼성전자",
            updated_at="2026-09-01T12:00:00+00:00",
            rows=[
                {
                    "stock_code": "005930",
                    "rcept_no": "20260901000001",
                    "report_nm": "분기보고서",
                    "rcept_dt": "20260901",
                },
                {
                    "stock_code": "000660",
                    "rcept_no": "20260901000002",
                    "report_nm": "사업보고서",
                    "rcept_dt": "20260901",
                },
            ],
        )

        self.assertEqual(payload["code"], "005930")
        self.assertEqual(len(payload["disclosures"]), 1)
        self.assertEqual(payload["disclosures"][0]["category"], "정기공시")
        self.assertEqual(payload["disclosures"][0]["source"], "OpenDART")
        self.assertEqual(
            payload["disclosures"][0]["source_url"],
            "https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20260901000001",
        )

    def test_public_api_validates_static_disclosure_identity(self) -> None:
        spec = spec_from_file_location("public_api_disclosure_contract", PUBLIC_API_PATH)
        assert spec is not None and spec.loader is not None
        module = module_from_spec(spec)
        spec.loader.exec_module(module)

        with tempfile.TemporaryDirectory() as temp_dir:
            disclosure_dir = Path(temp_dir)
            module._PUBLIC_DISCLOSURE_DATA_DIR = disclosure_dir
            (disclosure_dir / "005930.json").write_text(
                json.dumps(
                    {
                        "code": "005930",
                        "name": "삼성전자",
                        "updated_at": "2026-09-01T12:00:00+00:00",
                        "disclosures": [
                            {
                                "receipt_no": "20260901000001",
                                "received_at": "2026-09-01",
                                "category": "정기공시",
                                "title": "분기보고서",
                                "source": "OpenDART",
                                "source_url": "https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20260901000001",
                            }
                        ],
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            response = module.get_stock_disclosures("005930")

        self.assertTrue(response["ok"])
        self.assertEqual(response["data"]["code"], "005930")
        self.assertEqual(response["data"]["disclosures"][0]["source"], "OpenDART")

    def test_public_ui_uses_optional_official_disclosure_payload(self) -> None:
        page = (ROOT / "public-web" / "src" / "pages" / "public" / "StockDetailPage.tsx").read_text(encoding="utf-8")
        workspace = (ROOT / "ui-shared" / "components" / "PublicStockDetailWorkspace.tsx").read_text(encoding="utf-8")
        chart = (ROOT / "ui-shared" / "components" / "StockPriceChart.tsx").read_text(encoding="utf-8")

        self.assertIn("fetchStockDisclosures", page)
        self.assertIn("최근 공시", workspace)
        self.assertIn("추천·주문 신호가 아닙니다", workspace)
        self.assertIn("disclosureDates", chart)
        self.assertIn("chart-disclosure-marker", chart)


if __name__ == "__main__":
    unittest.main()
