from __future__ import annotations

import importlib.util
import unittest
import subprocess
import shutil
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def load_exporter():
    path = ROOT / "scripts" / "export_public_stock_disclosures.py"
    spec = importlib.util.spec_from_file_location("public_stock_disclosures_exporter", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"unable to load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class PublicStockDisclosureTests(unittest.TestCase):
    def test_static_missing_disclosures_do_not_call_api_or_become_empty_payload(self) -> None:
        script = r'''
const assert = require('node:assert/strict');
const fs = require('node:fs');
const ts = require('./public-web/node_modules/typescript');
const compiled = ts.transpileModule(fs.readFileSync('public-web/src/api/stocksApi.ts','utf8'), {
  compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}
}).outputText;
async function check(staticOnly, staticPayload, expectedApiCalls) {
  const calls=[];
  global.fetch=async url=>{calls.push(url);return {ok:staticPayload!==null,text:async()=>JSON.stringify(staticPayload)}};
  const module={exports:{}};
  const imports=id=>id==='./client' ? {
    PUBLIC_API_IS_STATIC_ONLY:staticOnly,
    apiRequest:async path=>{calls.push(path);return {code:'069510',disclosures:[]}}
  } : id==='@shared/api/publicStocksApi' ? {createPublicStocksApi:()=>({})}
    : id==='@shared/utils/dailyLeadLagScore' ? {hasReadablePublicCandidateScoreModel:()=>true}
    : require(id);
  new Function('require','module','exports',compiled)(imports,module,module.exports);
  const result=await module.exports.fetchStockDisclosures('069510');
  assert.equal(calls.filter(path=>path.startsWith('/api/')).length,expectedApiCalls);
  if(staticOnly && staticPayload===null) assert.equal(result,null);
  else assert.deepEqual(result,{code:'069510',disclosures:[]});
}
(async()=>{
  await check(true,null,0);
  await check(true,{code:'069510',disclosures:[]},0);
  await check(false,null,1);
})().catch(error=>{console.error(error);process.exitCode=1});
'''
        node = shutil.which("node")
        self.assertIsNotNone(node, "Node runtime is required for the public reader")
        result = subprocess.run([node, "-e", script], cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_payload_keeps_only_official_rows_and_builds_dart_viewer_url(self) -> None:
        exporter = load_exporter()
        payload = exporter.build_public_disclosure_payload(
            code="005930",
            name="삼성전자",
            updated_at="2026-09-02T00:00:00+00:00",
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

    def test_public_chart_has_disclosure_rail_and_link_contract(self) -> None:
        page = (ROOT / "public-web" / "src" / "pages" / "public" / "StockDetailPage.tsx").read_text(encoding="utf-8")
        chart = (ROOT / "public-web" / "src" / "pages" / "public" / "PublicStockFullChartView.tsx").read_text(encoding="utf-8")
        info = (ROOT / "public-web" / "src" / "features" / "chartPatterns" / "StockInfoPanel.tsx").read_text(encoding="utf-8")
        price_chart = (ROOT / "ui-shared" / "components" / "StockPriceChart.tsx").read_text(encoding="utf-8")

        self.assertIn("fetchStockDisclosures", page)
        self.assertIn("<StockInfoPanel", chart)
        self.assertIn("disclosures={disclosures}", chart)
        self.assertIn("stock-full-chart-section-disclosures", info)
        self.assertIn("officialDisclosureUrl", info)
        self.assertIn("stock-full-chart-resize-handle", chart)
        self.assertIn('aria-label="정보창 너비 조절"', chart)
        self.assertIn("DART_DISCLOSURE_SEARCH_URL", info)
        self.assertIn("DART_DISCLOSURE_SEARCH_URL", (ROOT / "ui-shared" / "components" / "PublicStockDetailWorkspace.tsx").read_text(encoding="utf-8"))
        self.assertIn("disclosureDates", price_chart)
        self.assertIn("chart-disclosure-marker", price_chart)

    def test_public_api_declares_official_disclosure_validation(self) -> None:
        source = (ROOT / "platform" / "api" / "public_api.py").read_text(encoding="utf-8")

        self.assertIn("_PUBLIC_DISCLOSURE_DATA_DIR", source)
        self.assertIn("_public_stock_disclosure_payload", source)
        self.assertIn('source_url != dart_url', source)


if __name__ == "__main__":
    unittest.main()
