from __future__ import annotations

import json
import copy
import os
import shutil
import subprocess
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
GENERATOR = ROOT / "public-web" / "scripts" / "generate-route-shells.mjs"
NODE = shutil.which("node")


@unittest.skipUnless(NODE, "Node.js is required for the public route shell contract")
class PublicRouteShellContractTest(unittest.TestCase):
    def test_generator_emits_only_known_routes(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            dist = Path(temp_dir)
            data_dir = dist / "data"
            data_dir.mkdir()

            shell = (
                "<!doctype html><html><head><title>K Stock</title>"
                '<link rel="canonical" href="https://stale.example/" />'
                '<meta name="robots" content="noindex,nofollow" />'
                '</head><body><div id="root"></div></body></html>'
            )
            static_404 = "<!doctype html><title>not found</title>"
            fresh_timestamp = datetime.now(timezone.utc).astimezone().isoformat()
            (dist / "index.html").write_text(shell, encoding="utf-8")
            (dist / "404.html").write_text(static_404, encoding="utf-8")
            (data_dir / "scan-snapshot.json").write_text(
                json.dumps(
                    {
                        "rows": [
                            {
                                "code": "005930",
                                "name": "Samsung",
                                "group_key": "semiconductor",
                                "signal_state": "NEUTRAL",
                                "pattern_name": "WEAK_MIXED",
                                "primary_chart_state": "WEAK_MIXED",
                                "scanned_at": fresh_timestamp,
                                "total_score": 50,
                                "rs_score": 40,
                                "quality_score": 30,
                                "pattern_score": 20,
                                "signal_reasons": ["fixture reason"],
                            },
                            {
                                "code": "000660",
                                "name": "SK Hynix",
                                "group_key": "semiconductor",
                                "signal_state": "NEUTRAL",
                                "pattern_name": "WEAK_MIXED",
                                "primary_chart_state": "WEAK_MIXED",
                                "scanned_at": fresh_timestamp,
                                "total_score": 50,
                                "rs_score": 40,
                                "quality_score": 30,
                                "pattern_score": 20,
                                "signal_reasons": ["fixture reason"],
                            },
                        ]
                    }
                ),
                encoding="utf-8",
            )
            stock_exports = []
            for code, name in (("005930", "Samsung"), ("000660", "SK Hynix")):
                detail_path = data_dir / "stocks" / f"{code}.json"
                chart_path = data_dir / "stocks" / f"{code}-chart.json"
                detail_path.parent.mkdir(parents=True, exist_ok=True)
                detail_path.write_text(
                    json.dumps(
                        {
                            "code": code,
                            "name": name,
                            "group_key": "semiconductor",
                            "signal_state": "NEUTRAL",
                            "pattern_name": "WEAK_MIXED",
                            "primary_chart_state": "WEAK_MIXED",
                            "scanned_at": fresh_timestamp,
                            "total_score": 50,
                            "rs_score": 40,
                            "quality_score": 30,
                            "pattern_score": 20,
                            "signal_reasons": ["fixture reason"],
                        }
                    ),
                    encoding="utf-8",
                )
                chart_path.write_text(
                    json.dumps(
                        {
                            "code": code,
                            "name": name,
                            "period": 120,
                            "candles": [
                                {
                                    "date": (datetime.now(timezone.utc).date() - timedelta(days=20 - day)).isoformat(),
                                    "open": 100,
                                    "high": 102,
                                    "low": 99,
                                    "close": 101,
                                    "volume": 1000,
                                }
                                for day in range(1, 21)
                            ],
                        }
                    ),
                    encoding="utf-8",
                )
                stock_exports.append(
                    {
                        "code": code,
                        "detail": f"data/stocks/{code}.json",
                        "chart": f"data/stocks/{code}-chart.json",
                    }
                )
            (data_dir / "manifest.json").write_text(
                json.dumps(
                    {
                        "scan_rows": 2,
                        "total_stock_count": 2,
                        "successful_detail_count": 2,
                        "chart_count": 2,
                        "warning_count": 0,
                        "stock_detail_limit": 2,
                        "stock_exports": stock_exports,
                        "deployment_contract": {
                            "expected_stock_count": 2,
                            "expected_stock_count_mode": "exact",
                            "max_stock_count": 3,
                            "min_scan_rows": 2,
                            "stock_detail_limit": 2,
                            "allow_partial_stock_details": False,
                            "warning_count": 0,
                        },
                    }
                ),
                encoding="utf-8",
            )
            (data_dir / "longterm-taxonomy.json").write_text(
                json.dumps(
                    {
                        "industries": [
                            {"group_key": "steel"},
                            {"group_key": "semicon-equipment"},
                            {"group_key": "기계/장비"},
                            {"group_key": "steel"},
                            {"group_key": "../escape"},
                            {"group_key": ""},
                        ]
                    }
                ),
                encoding="utf-8",
            )
            scan_payload = json.loads((data_dir / "scan-snapshot.json").read_text(encoding="utf-8"))
            scan_payload["snapshot"] = {
                "scanned_at": fresh_timestamp,
                "total_scanned": 2,
                "snapshot_is_stale": False,
            }
            scan_payload["rows"][0]["rs_group_key"] = "industry:경비, 경호 및 탐정업"
            scan_payload["rows"][1]["rs_group_key"] = "industry:통신 및 방송 장비 제조업"
            (data_dir / "scan-snapshot.json").write_text(json.dumps(scan_payload), encoding="utf-8")
            (data_dir / "longterm-summary.json").write_text(
                json.dumps({"snapshot_scanned_at": fresh_timestamp, "freshness_status": "fresh"}),
                encoding="utf-8",
            )

            result = subprocess.run(
                [str(NODE), str(GENERATOR), "--dist-dir", str(dist), "--test-stock-count", "2"],
                cwd=ROOT / "public-web",
                env={**os.environ, "NODE_ENV": "test"},
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

            expected_html = {
                "index.html",
                "404.html",
                "anomaly.html",
                "rs.html",
                "longterm.html",
                "about.html",
                "contact.html",
                "privacy.html",
                "terms.html",
                "disclaimer.html",
                "longterm/steel.html",
                "longterm/semicon_equipment.html",
                "longterm/기계_장비.html",
                "longterm/services.html",
                "longterm/electronics.html",
                "longterm/경비,_경호_및_탐정업.html",
                "longterm/통신_및_방송_장비_제조업.html",
                "stocks/005930.html",
                "stocks/000660.html",
            }
            actual_html = {path.relative_to(dist).as_posix() for path in dist.rglob("*.html")}
            self.assertEqual(actual_html, expected_html)
            self.assertIn("기계/장비 업종 주식 분석", (dist / "longterm/기계_장비.html").read_text(encoding="utf-8"))

            root_shell = (dist / "index.html").read_text(encoding="utf-8")
            self.assertIn('<link rel="canonical" href="https://kstockclock.com/"', root_shell)
            self.assertIn('<meta name="robots" content="index,follow"', root_shell)
            self.assertEqual(root_shell.count('rel="canonical"'), 1)
            self.assertEqual(root_shell.count('name="robots"'), 1)
            self.assertIn("한국 주식 종목 검색·비교 | K Stock", root_shell)
            self.assertIn('property="og:title"', root_shell)
            self.assertNotIn("stale.example", root_shell)

            anomaly_shell = (dist / "anomaly.html").read_text(encoding="utf-8")
            self.assertIn('href="https://kstockclock.com/anomaly"', anomaly_shell)
            self.assertIn('content="index,follow"', anomaly_shell)

            industry_shell = (dist / "longterm" / "steel.html").read_text(encoding="utf-8")
            self.assertIn('href="https://kstockclock.com/longterm/steel"', industry_shell)
            self.assertIn('content="index,follow"', industry_shell)
            self.assertIn("철강 업종 주식 분석 | K Stock", industry_shell)
            self.assertIn("철강 업종의 흐름과 종목별 공개 데이터", industry_shell)

            stock_shell = (dist / "stocks" / "005930.html").read_text(encoding="utf-8")
            self.assertIn('href="https://kstockclock.com/stocks/005930"', stock_shell)
            self.assertIn('content="index,follow"', stock_shell)
            self.assertIn("Samsung (005930) 종목정보 | K Stock", stock_shell)
            self.assertIn("Samsung(005930)의 차트, 비교점수, RS, 품질, 패턴 정보", stock_shell)
            self.assertEqual(stock_shell.count("<title"), 1)
            self.assertEqual(stock_shell.count('name="description"'), 1)
            self.assertEqual(stock_shell.count('property="og:title"'), 1)
            self.assertEqual(stock_shell.count('property="og:description"'), 1)

            sitemap = (dist / "sitemap.xml").read_text(encoding="utf-8")
            self.assertIn("<loc>https://kstockclock.com/stocks/005930</loc>", sitemap)
            self.assertIn("<loc>https://kstockclock.com/stocks/000660</loc>", sitemap)
            from urllib.parse import quote
            for industry in ("경비,_경호_및_탐정업", "통신_및_방송_장비_제조업"):
                self.assertIn(quote(industry, safe=","), sitemap)
            self.assertEqual(sitemap.count("<loc>"), len(expected_html) - 1)
            self.assertEqual(sitemap.count("<lastmod>"), len(expected_html) - 1)
            self.assertFalse((dist / "longterm" / "unknown.html").exists())
            self.assertEqual((dist / "404.html").read_text(encoding="utf-8"), static_404)

            # Exercise the real release CLI with v2 missing-factor data, not just
            # a numeric-only legacy fixture. Route generation must not invent scores.
            manifest = json.loads((data_dir / "manifest.json").read_text(encoding="utf-8"))
            manifest["score_model_version"] = "candidate-four-factor-v2"
            baseline = copy.deepcopy(scan_payload)
            for row in baseline["rows"]:
                row.update(score_model_version="candidate-four-factor-v2", lead_lag_score=40,
                           chart_type_score=50, trend_structure_score=50,
                           chart_factor_evidence={"status": "ok"})
            for case in ("available", "unavailable", "missing_provenance", "array_provenance",
                         "missing_chart_field", "null_quality", "null_lead", "legacy_null"):
                with self.subTest(case=case):
                    payload = copy.deepcopy(baseline)
                    row = payload["rows"][0]
                    current_manifest = dict(manifest)
                    if case != "available":
                        row.update(total_score=None, chart_type_score=None, trend_structure_score=None,
                                   chart_factor_evidence={"status": "invalid", "reason": "zero_atr"})
                    if case == "missing_provenance":
                        row.pop("chart_factor_evidence")
                    elif case == "array_provenance":
                        row["chart_factor_evidence"] = []
                    elif case == "missing_chart_field":
                        row.pop("chart_type_score")
                    elif case == "null_quality":
                        row["quality_score"] = None
                    elif case == "null_lead":
                        row["lead_lag_score"] = None
                    elif case == "legacy_null":
                        current_manifest["score_model_version"] = "candidate-four-factor-v1"
                        row["score_model_version"] = "candidate-four-factor-v1"
                    (data_dir / "manifest.json").write_text(json.dumps(current_manifest), encoding="utf-8")
                    serialized = json.dumps(payload)
                    (data_dir / "scan-snapshot.json").write_text(serialized, encoding="utf-8")
                    result = subprocess.run(
                        [str(NODE), str(GENERATOR), "--dist-dir", str(dist), "--test-stock-count", "2"],
                        cwd=ROOT / "public-web", env={**os.environ, "NODE_ENV": "test"},
                        capture_output=True, text=True, check=False,
                    )
                    if case in {"available", "unavailable"}:
                        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                        self.assertTrue((dist / "stocks/005930.html").is_file())
                        self.assertEqual((data_dir / "scan-snapshot.json").read_text(encoding="utf-8"), serialized)
                    else:
                        self.assertNotEqual(result.returncode, 0)
                        self.assertIn("missing numeric field", result.stderr)

    def test_sitemap_includes_the_public_anomaly_route(self) -> None:
        sitemap = (ROOT / "public-web" / "public" / "sitemap.xml").read_text(encoding="utf-8")

        self.assertIn("https://kstockclock.com/anomaly", sitemap)


if __name__ == "__main__":
    unittest.main()
