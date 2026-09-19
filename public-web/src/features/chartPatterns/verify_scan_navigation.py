"""Read-only rendered QA for retained scan progress using actual published candles."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys
from urllib.parse import urlencode

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))
from playwright.sync_api import sync_playwright, expect
from scripts.verify_kstock_public_site_browser import _launch_browser


def run(base: str, data_root: Path, audit: Path, output: Path) -> dict:
    output.mkdir(parents=True, exist_ok=True)
    inventory = json.loads(audit.read_text(encoding="utf-8"))
    example = inventory["examples"]["double_bottom"]["code"]
    scan = json.loads((data_root / "scan-snapshot.json").read_text(encoding="utf-8-sig"))
    manifest = json.loads((data_root / "manifest.json").read_text(encoding="utf-8-sig"))
    accepted = {row["code"] for row in manifest["stock_exports"]}
    group = next(row["group_key"] for row in scan["rows"] if row["code"] == example)
    group_codes = sorted(row["code"] for row in scan["rows"] if row.get("group_key") == group and row["code"] in accepted)
    blocked_code = next(code for code in reversed(group_codes) if code != example)
    report = {"base": base, "checks": {}, "page_errors": []}
    with sync_playwright() as pw:
        browser = _launch_browser(pw)
        context = browser.new_context(viewport={"width": 1440, "height": 1000}, locale="ko-KR")
        page = context.new_page()
        page.set_default_timeout(30000)
        page.on("pageerror", lambda error: report["page_errors"].append(str(error)))
        requests = []
        held = []
        page.on("request", lambda request: requests.append(request.url))

        def chart_requests(start=0):
            return [url for url in requests[start:] if re.search(r"/data/stocks/\d{6}-chart\.json", url)]

        def progress():
            return page.locator(".classic-pattern-panel .pattern-progress")

        def done():
            expect(progress()).to_have_attribute("data-running", "false")
            expect(progress()).to_have_attribute("data-paused", "false")
            assert progress().get_attribute("data-done") == progress().get_attribute("data-total")

        try:
            page.goto(base.rstrip("/") + "/?" + urlencode({"q": example, "shape": "double_bottom"}), wait_until="domcontentloaded")
            expect(page.locator(".pattern-result:visible").first).to_be_visible()
            done()
            expect(page.locator(".scanner-public-control-shell > .pattern-progress")).to_have_count(0)
            expect(progress()).to_be_visible()
            first_summary = progress().inner_text()
            page.locator('.scanner-data-table a[href*="shape=double_bottom"]').first.click()
            expect(page.locator(".chart-pattern-overlay")).to_be_visible()
            # Reproduce the original bug: the snapshot is stale by React Query's
            # 10-second timer and refetches after returning, with identical bytes.
            page.wait_for_timeout(11000)
            before_back = len(requests)
            with page.expect_response(lambda response: "/data/scan-snapshot.json" in response.url) as refreshed:
                page.go_back(wait_until="domcontentloaded")
            refreshed.value.finished()
            expect(progress()).to_be_visible()
            done()
            page.wait_for_timeout(1500)
            assert not chart_requests(before_back), chart_requests(before_back)
            assert any("/data/scan-snapshot.json" in url for url in requests[before_back:]), "The stale snapshot refetch was not exercised"
            assert progress().inner_text() == first_summary
            report["checks"]["completed_back_after_snapshot_refetch"] = {"extra_chart_requests": 0, "progress_unchanged": True}

            summary = page.locator(".classic-pattern-panel > summary")
            summary.click()
            expect(progress()).not_to_be_visible()
            expect(summary.locator(".pattern-summary-progress")).to_contain_text("완료")
            summary.click()
            report["checks"]["progress_inside_panel_and_visible_when_collapsed"] = True

            # Hold ONE actual chart request, never replace market candles with
            # synthetic data. Completed items must survive both navigation/pause.
            route_pattern = f"**/data/stocks/{blocked_code}-chart.json"
            page.route(route_pattern, lambda route: held.append(route))
            page.goto(base.rstrip("/") + "/?" + urlencode({"industry": group, "shape": "double_bottom"}), wait_until="domcontentloaded")
            expect(progress()).to_have_attribute("data-total", str(len(group_codes)))
            expect(progress()).to_have_attribute("data-done", str(len(group_codes) - 1), timeout=12000)
            expect(page.locator(".pattern-result:visible").first).to_be_visible()
            finished_count = progress().get_attribute("data-done")
            page.locator('.scanner-data-table a[href*="shape=double_bottom"]').first.click()
            expect(page.locator(".chart-pattern-overlay")).to_be_visible()
            before_back = len(requests)
            page.go_back(wait_until="domcontentloaded")
            expect(progress()).to_have_attribute("data-done", finished_count)
            expect(progress()).to_have_attribute("data-running", "true")
            page.wait_for_timeout(500)
            assert all(f"/{blocked_code}-chart.json" in url for url in chart_requests(before_back))
            report["checks"]["incomplete_back_resumes_only_unfinished"] = {"preserved": int(finished_count), "unfinished_code": blocked_code}

            page.get_by_role("button", name="검사 중지", exact=True).click()
            expect(progress()).to_have_attribute("data-paused", "true")
            page.locator('.scanner-data-table a[href*="shape=double_bottom"]').first.click()
            expect(page.locator(".chart-pattern-overlay")).to_be_visible()
            before_back = len(requests)
            page.go_back(wait_until="domcontentloaded")
            expect(progress()).to_have_attribute("data-paused", "true")
            expect(progress()).to_have_attribute("data-done", finished_count)
            page.wait_for_timeout(500)
            assert not chart_requests(before_back)
            page.unroute(route_pattern)
            before_resume = len(requests)
            page.get_by_role("button", name="남은 자료 다시 검사", exact=True).click()
            expect(progress()).to_have_attribute("data-done", str(len(group_codes)))
            done()
            assert len(chart_requests(before_resume)) == 1
            report["checks"]["manual_pause_back_and_resume"] = {"extra_back_requests": 0, "resume_requests": 1}

            before_options = len(requests)
            page.get_by_label("패턴 최근 확인", exact=True).select_option("20")
            page.get_by_label("패턴 분석 범위", exact=True).select_option("60")
            done()
            page.get_by_label("패턴 분석 범위", exact=True).select_option("120")
            done()
            assert not chart_requests(before_options)
            report["checks"]["period_and_recent_reuse_candles"] = True

            for width in (1440, 390, 320):
                page.set_viewport_size({"width": width, "height": 1000 if width > 720 else 844})
                panel = page.locator(".classic-pattern-panel")
                panel.scroll_into_view_if_needed()
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
                bounds, status = panel.bounding_box(), progress().bounding_box()
                assert status["x"] >= bounds["x"] and status["x"] + status["width"] <= bounds["x"] + bounds["width"] + 1
                assert status["y"] >= bounds["y"] and status["y"] + status["height"] <= bounds["y"] + bounds["height"] + 1
                panel.screenshot(path=str(output / f"panel-{width}.png"))
                report["checks"][f"width_{width}"] = {"no_overflow": True, "progress_within_panel": True}
            assert not report["page_errors"]
            report["status"] = "passed"
        except Exception as error:
            report["status"] = "failed"
            report["error"] = str(error)
            page.screenshot(path=str(output / "failure.png"), full_page=True)
            raise
        finally:
            (output / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
            for route in held:
                try:
                    route.abort()
                except Exception:
                    pass  # Navigation may already have cancelled that request.
            context.close()
            browser.close()
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--data-root", type=Path, default=ROOT / "public-web/dist/data")
    parser.add_argument("--audit", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=ROOT / "tmp/pattern-scan-navigation")
    args = parser.parse_args()
    print(json.dumps(run(args.base_url, args.data_root, args.audit, args.output), ensure_ascii=False))
