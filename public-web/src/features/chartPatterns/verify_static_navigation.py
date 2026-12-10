"""Read-only, real-data regression for precomputed browsing, never publishes."""
from __future__ import annotations
import argparse
import json
import re
import sys
from pathlib import Path
from urllib.parse import urlencode

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))
from playwright.sync_api import sync_playwright, expect
from scripts.verify_kstock_public_site_browser import _launch_browser


def run(base: str, data_root: Path, output: Path) -> dict:
    index = json.loads((data_root / "chart-analysis.json").read_text(encoding="utf-8"))
    example = next(code for code, row in index["rows"].items()
                   if any(m["kind"] == "double_bottom" and m["stage"] in {"forming", "confirmed"}
                          and m["barsAgo"] < 10 for m in row["windows"]["120"]["matches"]))
    output.mkdir(parents=True, exist_ok=True)
    report = {"base": base, "checks": {}, "page_errors": []}
    with sync_playwright() as pw:
        browser = _launch_browser(pw)
        context = browser.new_context(viewport={"width": 1440, "height": 1000}, locale="ko-KR")
        page = context.new_page()
        page.set_default_timeout(30000)
        requests = []
        page.on("request", lambda r: requests.append(r.url))
        page.on("pageerror", lambda e: report["page_errors"].append(str(e)))
        def ready():
            expect(page.locator(".classic-pattern-panel .pattern-progress")).to_have_attribute("data-ready", "true")
            expect(page.locator(".classic-pattern-panel .pattern-progress")).to_have_attribute("data-running", "false")
        def counts():
            return {"indexes": sum("/data/chart-analysis.json" in u for u in requests),
                    "candles": sum("-chart.json" in u for u in requests)}
        def open_panel():
            panel = page.locator(".classic-pattern-panel")
            if not panel.evaluate("n => n.open"): panel.locator(":scope > summary").click()
            return panel
        try:
            page.goto(base.rstrip("/") + "/?shape=double_bottom", wait_until="domcontentloaded")
            ready()
            assert counts() == {"indexes": 1, "candles": 0}, counts()
            panel = open_panel()
            assert panel.locator(".pattern-experimental,.pattern-help[open]").count() == 0
            assert panel.locator(".analysis-help-button").count() > 0
            assert page.locator(".scanner-public-control-shell > .pattern-progress").count() == 0
            report["checks"]["scanner_one_index_zero_candles"] = counts()
            page.locator('.scanner-data-table a[href*="shape=double_bottom"]').first.click()
            expect(page.locator(".chart-pattern-overlay")).to_be_visible()
            page.wait_for_timeout(11_000)  # Pointer refetch must not invalidate an unchanged index.
            page.evaluate("""() => {
              window.loadingFlashes=0;
              new MutationObserver(() => {
                if(document.querySelector('.classic-pattern-panel [data-running="true"]')) window.loadingFlashes++;
              }).observe(document.body,{subtree:true,childList:true,attributes:true});
            }""")
            before = counts()
            page.go_back(wait_until="domcontentloaded")
            ready()
            page.wait_for_timeout(700)
            assert counts() == before, (before, counts())
            assert page.evaluate("window.loadingFlashes") == 0
            report["checks"]["detail_back_no_index_reload_no_candle_requests_no_spinner"] = True
            before = counts()
            page.locator('a[href="/rs"]:visible').first.click()
            expect(page).to_have_url(re.compile(r"/rs(?:\?.*)?$"))
            page.go_back(wait_until="domcontentloaded")
            ready()
            assert counts() == before
            report["checks"]["other_menu_back_reuses_results"] = True
            panel = open_panel()
            before = counts()
            page.get_by_label("패턴 분석 범위", exact=True).select_option("60")
            ready()
            page.get_by_label("패턴 분석 범위", exact=True).select_option("240")
            ready()
            expect(panel.locator(".pattern-progress")).to_contain_text("봉 수 부족")
            page.get_by_label("패턴 분석 범위", exact=True).select_option("120")
            page.get_by_label("패턴 최근 확인", exact=True).select_option("20")
            ready()
            assert counts() == before
            report["checks"]["period_changes_filter_saved_results"] = True
            for width in (1440, 390, 320):
                page.set_viewport_size({"width":width,"height":1000 if width > 720 else 844})
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
                panel.screenshot(path=str(output / f"panel-{width}.png"))
            report["checks"]["responsive_inline_status"] = [1440, 390, 320]
            before = counts()
            page.reload(wait_until="domcontentloaded")
            ready()
            assert counts()["candles"] == before["candles"]
            report["checks"]["hard_reload_reads_saved_index_not_candles"] = True
            page.route("**/data/chart-analysis.json", lambda r: r.fulfill(status=200, content_type="application/json", body="{}"))
            page.reload(wait_until="domcontentloaded")
            expect(page.locator(".pattern-progress [role=alert]")).to_contain_text("무결성")
            assert page.locator('.chart-analysis-cell[data-state="ready"]').count() == 0
            assert counts()["candles"] == before["candles"]
            page.unroute("**/data/chart-analysis.json")
            panel = open_panel()
            page.get_by_role("button",name="사전 분석 다시 불러오기",exact=True).click()
            ready()
            report["checks"]["corrupt_index_blocks_without_detection_retry_recovers"] = True
            # Fault injection changes metadata only, never OHLCV or saved files.
            def stale_scanner(route):
                response = route.fetch()
                payload = response.json()
                payload["snapshot"]["scanned_at"] = "2000-01-01T00:00:00+09:00"
                route.fulfill(response=response, json=payload)
            page.route("**/data/scan-snapshot.json", stale_scanner)
            page.reload(wait_until="domcontentloaded")
            expect(page.locator(".pattern-progress [role=alert]")).to_contain_text("검색 스냅샷과 분석 기준이 다릅니다")
            page.unroute("**/data/scan-snapshot.json")
            open_panel()
            page.get_by_role("button",name="사전 분석 다시 불러오기",exact=True).click()
            ready()
            assert counts()["candles"] == before["candles"]
            report["checks"]["mixed_generation_retry_refreshes_scanner_and_index"] = True
            assert not report["page_errors"]
            assert not any(re.search(r"/api/(orders?|broker|autotrade|.*analy[sz]e)", u) for u in requests)
            report["status"] = "passed"
        except Exception as e:
            report.update(status="failed", error=str(e))
            page.screenshot(path=str(output / "failure.png"), full_page=True)
            raise
        finally:
            (output / "report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
            context.close()
            browser.close()
    return report

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--data-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.base_url, args.data_root, args.output),ensure_ascii=False))
