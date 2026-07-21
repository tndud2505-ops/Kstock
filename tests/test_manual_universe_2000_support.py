from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import build_manual_universe_2000_candidates as candidate_builder
from scripts import apply_manual_universe_2000_batch_reviews as batch_apply
from scripts import build_manual_universe_2000_working as working_builder
from scripts import validate_manual_universe_2000 as validator


class ManualUniverse2000SupportTest(unittest.TestCase):
    def test_candidate_builder_excludes_products_and_preferred(self) -> None:
        with TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            manual_path = tmp_path / "manual.json"
            all_stocks_path = tmp_path / "all_stocks.json"
            public_scan_path = tmp_path / "public_scan.json"
            daily_dir = tmp_path / "daily"
            daily_dir.mkdir()

            manual_path.write_text(
                json.dumps([{"code": "000020", "name": "동화약품", "group_key": "pharma", "industry": "의약품 제조업", "market": "유가", "is_etf": False}], ensure_ascii=False),
                encoding="utf-8",
            )
            all_stocks_path.write_text(
                json.dumps(
                    [
                        {"code": "000020", "name": "동화약품"},
                        {"code": "005930", "name": "삼성전자"},
                        {"code": "152870", "name": "파워 200"},
                        {"code": "000880", "name": "한화우"},
                        {"code": "093320", "name": "케이아이엔엑스"},
                    ],
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            public_scan_path.write_text(
                json.dumps(
                    {
                        "scanned_at": "2026-06-24T10:00:00+09:00",
                        "items": [
                            {"code": "005930", "name": "삼성전자", "total_score": 80.0, "rs_score": 70.0},
                            {"code": "152870", "name": "파워 200", "total_score": 95.0, "rs_score": 80.0},
                            {"code": "093320", "name": "케이아이엔엑스", "total_score": 75.0, "rs_score": 65.0},
                        ],
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            with mock.patch.object(candidate_builder, "TARGET_TOTAL_COUNT", 3):
                payload = candidate_builder.build_candidates(
                    manual_path=manual_path,
                    all_stocks_path=all_stocks_path,
                    public_scan_path=public_scan_path,
                    daily_cache_dir=daily_dir,
                    reserve_count=5,
                )

        selected_codes = [item["code"] for item in payload["items"]]
        self.assertEqual(payload["manual_core_count"], 1)
        self.assertEqual(payload["target_additional_count"], 2)
        self.assertEqual(selected_codes, ["005930", "093320"])
        self.assertNotIn("152870", selected_codes)
        self.assertNotIn("000880", selected_codes)

    def test_validator_flags_invalid_contract_rows(self) -> None:
        rows = [
            {
                "code": "005930",
                "name": "삼성전자",
                "group_key": "semiconductor",
                "industry": "반도체",
                "market": "유가",
                "is_etf": False,
            },
            {
                "code": "152870",
                "name": "파워 200",
                "group_key": "other",
                "industry": "기타",
                "market": "ETF",
                "is_etf": False,
            },
            {
                "code": "005930",
                "name": "삼성전자2",
                "group_key": "bad_group",
                "industry": "",
                "market": "유가",
                "is_etf": False,
            },
        ]

        with mock.patch.object(validator, "EXPECTED_TOTAL_COUNT", 3):
            report = validator.validate_rows(rows)

        self.assertFalse(report["ok"])
        self.assertIn("005930", report["duplicate_codes"])
        self.assertEqual(report["invalid_group_keys"][0]["group_key"], "bad_group")
        self.assertEqual(report["excluded_listing_type_rows"][0]["code"], "152870")
        self.assertEqual(report["missing_required_fields"][0]["code"], "005930")

    def test_validator_does_not_treat_plain_u_character_names_as_preferred(self) -> None:
        rows = [
            {
                "code": "006980",
                "name": "우성",
                "group_key": "consumer",
                "industry": "식품 제조업",
                "market": "유가",
                "is_etf": False,
            }
        ]

        with mock.patch.object(validator, "EXPECTED_TOTAL_COUNT", 1):
            report = validator.validate_rows(rows)

        self.assertTrue(report["ok"])
        self.assertEqual(report["excluded_listing_type_rows"], [])
        self.assertEqual(report["non_common_equity_rows"], [])

    def test_common_equity_candidate_does_not_reject_plain_u_character_names(self) -> None:
        self.assertTrue(candidate_builder._is_common_equity_candidate("006980", "\uC6B0\uC131"))
        self.assertTrue(candidate_builder._is_common_equity_candidate("047810", "\uD55C\uAD6D\uD56D\uACF5\uC6B0\uC8FC"))
        self.assertFalse(candidate_builder._is_common_equity_candidate("152870", "\uD30C\uC6CC 200"))
        self.assertFalse(candidate_builder._is_common_equity_candidate("069660", "KIWOOM 200"))
        self.assertEqual(
            candidate_builder._classify_candidate_listing_type(
                "005935",
                "\uC0BC\uC131\uC804\uC790\uC6B0",
                {"\uC0BC\uC131\uC804\uC790"},
            ),
            "preferred_stock",
        )

    def test_working_builder_uses_reserve_when_selected_kind_row_is_missing(self) -> None:
        with TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            manual_path = tmp_path / "manual.json"
            candidate_path = tmp_path / "candidates.json"
            kind_path = tmp_path / "kind.json"

            manual_path.write_text(
                json.dumps(
                    [
                        {"code": "000020", "name": "동화약품", "group_key": "pharma", "industry": "의약품 제조업", "market": "유가", "is_etf": False}
                    ],
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            candidate_path.write_text(
                json.dumps(
                    {
                        "selection_policy": "manual_1142_plus_858_common_equity_only",
                        "items": [
                            {"code": "111111", "name": "missing selected"},
                            {"code": "005930", "name": "삼성전자"},
                        ],
                        "reserve_items": [
                            {"code": "093320", "name": "케이아이엔엑스"},
                        ],
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            kind_path.write_text(
                json.dumps(
                    [
                        {"code": "005930", "name": "삼성전자", "market": "유가", "industry": "통신 및 방송 장비 제조업", "products": "반도체 외"},
                        {"code": "093320", "name": "케이아이엔엑스", "market": "코스닥", "industry": "전기 통신업", "products": "인터넷 인프라"},
                    ],
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            with mock.patch.object(working_builder, "TARGET_TOTAL_COUNT", 3):
                payload, report = working_builder.build_working_universe(
                    manual_path=manual_path,
                    candidate_path=candidate_path,
                    kind_path=kind_path,
                )

        self.assertTrue(report["ok"])
        self.assertEqual(report["actual_total_count"], 3)
        self.assertEqual(report["selected_added_count"], 1)
        self.assertEqual(report["reserve_added_count"], 1)
        self.assertEqual(report["missing_kind_count"], 1)
        codes = [item["code"] for item in payload["items"]]
        self.assertEqual(codes, ["000020", "005930", "093320"])

    def test_batch_review_apply_updates_working_rows(self) -> None:
        with TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            working_path = tmp_path / "working.json"
            batch_dir = tmp_path / "batches"
            batch_dir.mkdir()

            working_path.write_text(
                json.dumps(
                    {
                        "items": [
                            {
                                "code": "066620",
                                "name": "국보디자인",
                                "group_key": "other",
                                "industry": "실내건축 및 건축마무리 공사업",
                                "market": "코스닥",
                                "is_etf": False,
                            }
                        ]
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            (batch_dir / "manual_universe_2000_batch_01.json").write_text(
                json.dumps(
                    {
                        "items": [
                            {
                                "code": "066620",
                                "name": "국보디자인",
                                "classification_status": "reviewed",
                                "proposed_group_key": "construction",
                                "proposed_industry": "실내건축 및 건축마무리 공사업",
                                "proposed_market": "코스닥",
                                "evidence_summary": "인테리어 디자인/시공 중심",
                            }
                        ]
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            payload, report = batch_apply.apply_reviews(
                working_path=working_path,
                batch_dir=batch_dir,
            )

        self.assertEqual(report["updated_count"], 1)
        self.assertEqual(report["skipped_count"], 0)
        self.assertEqual(payload["items"][0]["group_key"], "construction")


if __name__ == "__main__":
    unittest.main()
