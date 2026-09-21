"""Read-only rendered QA against the canonical preview or deployed public site.

Run from repo root with .venv\Scripts\python.exe; uses one browser, closes it,
and records screenshots/observations outside source. It never submits orders.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sys
from urllib.parse import urlencode, urlparse, parse_qs

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))
from playwright.sync_api import sync_playwright, expect
from scripts.verify_kstock_public_site_browser import _launch_browser


def run(base: str, output: Path, audit: Path) -> dict:
    output.mkdir(parents=True, exist_ok=True)
    inventory = json.loads(audit.read_text(encoding="utf-8"))
    examples = inventory["examples"]
    report = {"base": base, "at": datetime.now(timezone.utc).isoformat(), "checks": [], "observations": [], "page_errors": []}
    with sync_playwright() as pw:
        browser = _launch_browser(pw)
        context = browser.new_context(viewport={"width": 1440, "height": 1000}, locale="ko-KR", has_touch=True)
        page = context.new_page()
        page.set_default_timeout(20000)
        page.on("pageerror", lambda exc: report["page_errors"].append(str(exc)))
        requests = []
        page.on("request", lambda req: requests.append((req.method, req.url)))

        def go(path: str):
            response = page.goto(base.rstrip("/") + path, wait_until="domcontentloaded", timeout=60000)
            assert response and response.status == 200, f"HTTP failure: {path}"

        def wait_scan():
            expect(page.locator(".pattern-progress [role=status] strong")).to_have_text("저장된 분석 적용", timeout=30000)

        def capture(name: str):
            page.screenshot(path=str(output / f"{name}.png"), full_page=True)

        def open_analysis():
            menu = page.locator(".chart-analysis-menu")
            if menu.get_attribute("open") is None:
                menu.locator(":scope > summary").click()

        def validate_overlay(code: str, kind: str):
            open_analysis()
            overlay = page.locator(".chart-pattern-overlay")
            expect(overlay).to_be_visible()
            assert kind in overlay.get_attribute("data-pattern-id")
            fits = page.locator(".chart-svg").evaluate("n => {const r=n.getBoundingClientRect(),c=n.closest('.stock-full-chart-canvas').getBoundingClientRect(); return r.left>=c.left && r.right<=c.right+1;}")
            assert fits, "Chart right edge is clipped behind the information panel"
            paths = overlay.locator("path").evaluate_all("nodes => nodes.map(n => ({d:n.getAttribute('d'), width:n.getBBox().width}))")
            assert len(paths) >= 2 and all(item["d"] and "NaN" not in item["d"] and item["width"] > 0 for item in paths)
            data = context.request.get(base.rstrip("/") + f"/data/stocks/{code}-chart.json").json()
            candles = {str(bar["date"]).replace("-", ""): bar for bar in data["candles"]}
            anchors = overlay.locator("g[data-date]").evaluate_all("nodes => nodes.map(n => ({date:n.dataset.date,price:Number(n.dataset.price)}))")
            assert anchors, "No observed anchors"
            for point in anchors:
                bar = candles[point["date"].replace("-", "")]
                assert any(abs(point["price"] - float(bar[key])) < 1e-6 for key in ("high", "low", "close")), point
            report["observations"].append({"code":code,"kind":kind,"actual_anchor_count":len(anchors),"as_of":data["candles"][-1]["date"]})

        try:
            go("/")
            panel = page.locator(".classic-pattern-panel")
            expect(panel).to_be_visible()
            panel.locator(":scope > summary").click()
            page.get_by_role("tab", name="패턴 구조", exact=True).click()
            assert panel.locator(".pattern-family-grid svg").count() == 5
            assert not any("-chart.json" in url for _, url in requests), "Inactive filter loaded daily charts"
            capture("01-pattern-picker")
            page.get_by_role("button", name="쌍바닥·쌍봉", exact=True).click()
            wait_scan()
            assert "shape=double_bottom" in page.url
            assert not any("-chart.json" in url for _, url in requests), "Scanner re-downloaded per-stock candles"
            assert sum("/data/chart-analysis.json" in url for _, url in requests) == 1, "Scanner did not use one shared index"
            assert page.locator(".pattern-result").count() > 0
            page.get_by_role("tab", name="검색 조합", exact=True).click()
            assert "shape=double_bottom" in page.url
            page.get_by_role("tab", name="추세·위치", exact=True).click()
            assert "shape=double_bottom" in page.url
            page.get_by_role("tab", name="패턴 구조", exact=True).click()
            report["checks"].append("one saved summary, zero per-stock scanner downloads, tab changes preserve selection")
            capture("02-w-results")
            link = page.locator('.scanner-data-table a[href*="shape=double_bottom"]').first
            href = link.get_attribute("href")
            code = re.search(r"/stocks/(\d{6})", href).group(1)
            link.click()
            open_analysis()
            expect(page.locator(".pattern-menu-option[aria-pressed=true]")).to_contain_text("쌍바닥")
            validate_overlay(code, "double_bottom")
            capture("03-observed-w-desktop")

            page.get_by_role("button", name="표시 안 함", exact=True).click()
            expect(page.locator(".chart-pattern-overlay")).to_have_count(0)
            open_analysis()
            page.locator(".pattern-menu-option").filter(has_text="쌍바닥").click()
            expect(page.locator(".chart-pattern-overlay")).to_have_count(1)
            before = page.locator(".pattern-observed-path").get_attribute("d")
            shown_before = page.locator(".chart-view-status").inner_text()
            chart_box = page.locator(".chart-stage").bounding_box()
            page.mouse.move(chart_box["x"] + chart_box["width"] / 2, chart_box["y"] + chart_box["height"] / 2)
            page.mouse.wheel(0, -240)
            expect(page.locator(".chart-view-status")).not_to_have_text(shown_before)
            expect(page.locator(".pattern-observed-path")).not_to_have_attribute("d", before)
            assert parse_qs(urlparse(page.url).query)["shape_window"] == ["120"]
            assert page.get_by_label("상세 패턴 분석 범위", exact=True).count() == 0
            assert page.get_by_role("tablist", name="차트 구간", exact=True).count() == 0
            page.locator(".chart-stage").press("-")
            page.locator(".candle-selectable").last.press("Enter")
            expect(page.locator(".candle-selectable.is-selected")).to_have_count(1)
            page.get_by_role("button",name="일봉 정보 닫기",exact=True).click()
            report["checks"].append("actual OHLC anchors, unified pattern selection/hide, wheel zoom independent of analysis and keyboard candle selection")

            page.set_viewport_size({"width":390,"height":844})
            page.locator(".stock-full-chart-view").evaluate("n => {n.scrollTop=0}")
            shown_before = page.locator(".chart-view-status").inner_text()
            chart_box = page.locator(".chart-stage").bounding_box()
            center_x, center_y = chart_box["x"] + chart_box["width"] / 2, chart_box["y"] + chart_box["height"] / 2
            touch = context.new_cdp_session(page)
            touch.send("Input.dispatchTouchEvent", {"type":"touchStart", "touchPoints":[{"x":center_x-35,"y":center_y,"id":1},{"x":center_x+35,"y":center_y,"id":2}]})
            touch.send("Input.dispatchTouchEvent", {"type":"touchMove", "touchPoints":[{"x":center_x-65,"y":center_y,"id":1},{"x":center_x+65,"y":center_y,"id":2}]})
            touch.send("Input.dispatchTouchEvent", {"type":"touchEnd", "touchPoints":[]})
            expect(page.locator(".chart-view-status")).not_to_have_text(shown_before)
            assert page.locator(".chart-selected-candle").count() == 0
            touch.detach()
            report["checks"].append("two-finger mobile pinch changes visible bars without selecting a candle")
            validate_overlay(code,"double_bottom")
            capture("04-observed-w-mobile-chart")
            page.locator(".pattern-inspector").scroll_into_view_if_needed()
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 2"), "Mobile horizontal overflow"
            capture("04-observed-w-mobile")
            page.reload(wait_until="domcontentloaded")
            open_analysis()
            expect(page.locator(".pattern-menu-option[aria-pressed=true]")).to_contain_text("쌍바닥")
            validate_overlay(code,"double_bottom")
            report["checks"].append("mobile 390px overflow check and refresh-persistent detail selection")
            page.set_viewport_size({"width":1440,"height":1000})

            # Each positive comes from an ACTUAL local/production candle audit,
            # not synthetic browser responses. Missing families stay unverified.
            for kind in ["support","uptrend","head_shoulders","ascending_triangle","symmetrical_triangle","bear_flag","bear_pennant"]:
                example = examples.get(kind)
                if not example:
                    report["observations"].append({"kind":kind,"status":"no actual audited example"})
                    continue
                go(f"/stocks/{example['code']}?" + urlencode({"shape":kind,"shape_window":120,"shape_recent":10}))
                validate_overlay(example["code"],kind)
                capture(f"05-{kind}")
            report["checks"].append("observed support/trend/H&S/triangle/flag/pennant overlays against actual OHLC")

            example = examples["double_bottom"]
            query = {"q":example["code"],"shape":"double_bottom","shape_window":120,"shape_recent":10,"rule":"current_price:>:0:metric:"}
            go("/?" + urlencode(query))
            wait_scan()
            assert page.locator(".pattern-result").count() > 0
            assert "rule=" in page.url and "q=" in page.url
            scanner_url = page.url
            page.locator('.scanner-data-table a[href*="shape=double_bottom"]').first.click()
            validate_overlay(example["code"], "double_bottom")
            page.go_back(wait_until="domcontentloaded")
            wait_scan()
            restored = parse_qs(urlparse(page.url).query)
            assert restored["shape"] == ["double_bottom"] and restored["q"] == [example["code"]]
            assert restored["rule"] == [query["rule"]]
            report["checks"].append("existing numeric AND filter preserved through detail/back navigation")
            panel = page.locator(".classic-pattern-panel")
            if not panel.evaluate("n => n.open"):
                panel.locator(":scope > summary").click()
            page.get_by_label("패턴 분석 범위", exact=True).select_option("240")
            wait_scan()
            expect(page.get_by_label("패턴 분석 범위", exact=True)).to_have_value("240")
            assert page.locator(".pattern-result").count() == 0
            assert "봉 수 부족 1" in page.locator(".pattern-progress").inner_text()
            capture("06-insufficient-240")
            report["checks"].append("240-bar history shortage reported, not reduced or fabricated")

            page.route("**/data/chart-analysis.json", lambda route: route.abort())
            go("/?" + urlencode({"q":example["code"],"shape":"double_bottom"}))
            expect(page.locator(".pattern-progress [role=status] strong")).to_have_text("사전 분석 자료 확인 필요")
            expect(page.locator(".pattern-progress [role=alert]")).to_contain_text("불러오지 못했습니다")
            assert page.locator(".pattern-result").count() == 0
            page.unroute("**/data/chart-analysis.json")
            panel = page.locator(".classic-pattern-panel")
            if not panel.evaluate("n => n.open"):
                panel.locator(":scope > summary").click()
            page.get_by_role("button",name="사전 분석 다시 불러오기",exact=True).click()
            wait_scan()
            expect(page.locator(".pattern-result:visible").first).to_be_visible()
            report["checks"].append("blocked-network error separated from no-match and retry succeeds")

            page.set_viewport_size({"width":390,"height":844})
            panel = page.locator(".classic-pattern-panel")
            if not panel.evaluate("n => n.open"):
                panel.locator(":scope > summary").click()
            assert page.locator(".classic-pattern-panel .pattern-help").count() == 0
            go(f"/stocks/{example['code']}?shape=double_bottom")
            validate_overlay(example["code"], "double_bottom")
            assert page.locator(".pattern-inspector .pattern-help").count() == 0
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 2")
            capture("07-mobile-observed-analysis")
            report["checks"].append("mobile detail shows observed analysis without tutorial boilerplate")

            # New condition families intersect, rather than changing the legacy
            # one-label score contract or clearing each other through tabs.
            page.set_viewport_size({"width":1440,"height":1000})
            request_start = len(requests)
            go("/?setup=UP_CHANNEL&shape=ascending_triangle")
            wait_scan()
            assert sum("/data/chart-analysis.json" in url for _,url in requests[request_start:]) == 1, {
                "index_requests": [url for _,url in requests[request_start:] if "/data/chart-analysis.json" in url],
                "document": page.url,
            }
            assert not any("-chart.json" in url for _,url in requests[request_start:])
            assert page.locator(".pattern-result:visible").count() > 0
            panel = page.locator(".classic-pattern-panel")
            panel.locator(":scope > summary").click()
            page.get_by_role("tab",name="검색 조합",exact=True).click()
            expect(page.get_by_role("button",name=re.compile("^종가 상승 추세 조건"))).to_have_attribute("aria-pressed","true")
            page.get_by_role("tab",name="추세·위치",exact=True).click()
            panel.locator(".pattern-family-grid button").filter(has_text="고점·저점 상승").click()
            wait_scan()
            params = parse_qs(urlparse(page.url).query)
            assert params["setup"] == ["UP_CHANNEL"] and params["shape"] == ["ascending_triangle"] and params["chart_fact"] == ["uptrend"]
            assert sum("/data/chart-analysis.json" in url for _,url in requests[request_start:]) == 1
            assert not any("-chart.json" in url for _,url in requests[request_start:])
            capture("08-combined-chart-conditions")
            page.reload(wait_until="domcontentloaded")
            wait_scan()
            assert parse_qs(urlparse(page.url).query) == params
            go("/?pattern=EARLY_TURN")
            expect(page.get_by_role("button",name=re.compile("^호환 · 이전 대표분류:"))).to_be_visible()
            expect(page.locator('.scanner-data-table a[href*="/stocks/"]').first).to_be_visible()
            report["checks"].append("restored URL loads one summary; numeric setup, pivot trend and geometric pattern combine; legacy URL remains separate")

            # Corrupt only the immutable analysis response in this isolated test.
            # Actual market candles remain unchanged and are never replaced.
            example = examples["double_bottom"]
            page.route("**/data/chart-analysis/*.json", lambda route: route.fulfill(status=200,content_type="application/json",body="{}"))
            go(f"/stocks/{example['code']}?shape=double_bottom")
            open_analysis()
            expect(page.locator(".pattern-inspector [role=status]")).to_contain_text("분석 자료를 확인할 수 없습니다")
            assert page.locator(".chart-pattern-overlay").count() == 0
            page.unroute("**/data/chart-analysis/*.json")
            page.get_by_role("button",name="다시 불러오기",exact=True).click()
            validate_overlay(example["code"],"double_bottom")
            report["checks"].append("detail integrity mismatch hides overlay; retry recovers without browser detection")
            assert not any(re.search(r"/api/(?:orders?|autotrade|broker)(?:/|\?|$)", url) for _,url in requests)
            assert not report["page_errors"], report["page_errors"]
            report["status"] = "passed"
        except Exception as exc:
            report["status"] = "failed"
            report["error"] = f"{type(exc).__name__}: {exc}"
            report["url_at_failure"] = page.url
            capture("failure")
            raise
        finally:
            (output / "report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
            context.close()
            browser.close()
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url",default="http://127.0.0.1:4275")
    parser.add_argument("--output",type=Path,default=ROOT / "tmp/classic-patterns-browser")
    parser.add_argument("--audit",type=Path,default=ROOT / "tmp/classic-pattern-audit.json")
    args = parser.parse_args()
    print(json.dumps(run(args.base_url,args.output,args.audit),ensure_ascii=False))
