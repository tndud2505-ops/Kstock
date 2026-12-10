"""Read-only real-data chart UX QA: one browser, no detector and no publishing."""
from __future__ import annotations
import argparse
import json
import re
import sys
from pathlib import Path
from urllib.parse import urlencode, urlsplit, parse_qs

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))
from playwright.sync_api import sync_playwright, expect
from scripts.verify_kstock_public_site_browser import _launch_browser

FACTS = {"support", "resistance", "uptrend", "downtrend"}
LABELS = {"support": "지지대 근처", "resistance": "저항대 근처", "range": "박스권", "uptrend": "고점·저점 상승", "downtrend": "고점·저점 하락",
    "double_bottom": "쌍바닥 W", "double_top": "쌍봉 M", "head_shoulders": "헤드앤숄더", "inverse_head_shoulders": "역헤드앤숄더",
    "ascending_triangle": "상승삼각형", "descending_triangle": "하락삼각형", "symmetrical_triangle": "대칭삼각형",
    "bull_flag": "상승 후 깃발", "bear_flag": "하락 후 깃발", "bull_pennant": "상승 후 페넌트", "bear_pennant": "하락 후 페넌트"}
SETUPS = {"TIGHT_BASE": "눌림목 기본 조건", "BREAKOUT_READY": "20일 고점 근처 조건", "EARLY_TURN": "단기 흐름 회복 조건", "UP_CHANNEL": "종가 상승 추세 조건"}


def expected_keys(row, lookback=120):
    window = row["windows"][str(lookback)]
    kinds = {m["kind"] for m in window["matches"] if m["barsAgo"] < 10 and (m["kind"] in FACTS or m["stage"] != "invalidated")} if window["status"] == "ok" else set()
    setups = set(row["facts"]["setups"]) & SETUPS.keys() if row["facts"]["status"] == "ok" else set()
    return {f"kind:{kind}" for kind in kinds} | {f"setup:{setup}" for setup in setups}


def run(base: str, data_root: Path, output: Path) -> dict:
    output.mkdir(parents=True, exist_ok=True)
    rows = json.loads((data_root / "chart-analysis.json").read_text(encoding="utf-8"))["rows"]
    example = next(code for code, row in rows.items() if any(k.startswith("setup:") for k in expected_keys(row))
        and any(k.startswith("kind:") and k[5:] in FACTS for k in expected_keys(row))
        and any(k.startswith("kind:") and k[5:] not in FACTS for k in expected_keys(row)))
    keys = expected_keys(rows[example])
    fact = next(k[5:] for k in sorted(keys) if k.startswith("kind:") and k[5:] in FACTS)
    setup = next(k[6:] for k in sorted(keys) if k.startswith("setup:"))
    none_code = next(code for code, row in rows.items() if row["windows"]["120"]["status"] == row["facts"]["status"] == "ok" and not expected_keys(row))
    report = {"base": base, "example": example, "none_example": none_code, "checks": {}, "page_errors": []}
    with sync_playwright() as pw:
        browser = _launch_browser(pw)
        context = browser.new_context(viewport={"width": 1440, "height": 1000}, locale="ko-KR")
        page = context.new_page(); page.set_default_timeout(30000)
        requests = []
        page.on("request", lambda request: requests.append((request.method, request.url)))
        page.on("pageerror", lambda error: report["page_errors"].append(str(error)))
        def go(path):
            response = page.goto(base.rstrip("/") + path, wait_until="domcontentloaded")
            assert response and response.ok
        def ready():
            expect(page.locator(".pattern-progress")).to_have_attribute("data-ready", "true")
            expect(page.locator(".pattern-progress")).to_have_attribute("data-running", "false")
        def counts():
            return {"indexes": sum("/data/chart-analysis.json" in u for _, u in requests), "candles": sum("-chart.json" in u for _, u in requests), "details": sum("/data/chart-analysis/" in u for _, u in requests)}
        def params():
            return parse_qs(urlsplit(page.evaluate("location.href")).query)
        def panel():
            element = page.locator(".classic-pattern-panel")
            if not element.evaluate("node => node.open"): element.locator(":scope > summary").click()
            return element
        def cell():
            return page.locator(".scanner-data-table tbody tr", has_text=example).first.locator(".chart-analysis-cell")
        def capture(name):
            page.screenshot(path=str(output / f"{name}.png"), full_page=False)
        def choose(category):
            p = panel(); p.get_by_role("tab", name=category, exact=True).click()
            if category == "패턴 구조":
                for family in p.locator(".pattern-family-grid > button").all():
                    family.click()
                    button = p.locator(".pattern-subtypes").get_by_role("button", name=LABELS[kind], exact=True)
                    if button.count(): button.click(); return
                raise AssertionError(f"missing pattern control {kind}")
            p.get_by_role("button", name=LABELS[fact] if category == "추세·위치" else SETUPS[setup], exact=True).click()
        def check_overlay(code, selected_kind):
            overlay = page.locator(".chart-pattern-overlay"); expect(overlay).to_be_visible()
            identity = overlay.get_attribute("data-pattern-id")
            assert any(m["id"] == identity and m["kind"] == selected_kind for m in rows[code]["windows"]["120"]["matches"]), identity
            candles = json.loads((data_root / "stocks" / f"{code}-chart.json").read_text(encoding="utf-8"))["candles"]
            lookup = {str(bar["date"]).replace("-", ""): bar for bar in candles}
            anchors = overlay.locator("g[data-date]").evaluate_all("nodes => nodes.map(n => ({date:n.dataset.date, price:Number(n.dataset.price)}))")
            assert anchors
            for anchor in anchors:
                bar = lookup[anchor["date"].replace("-", "")]
                assert any(abs(anchor["price"] - float(bar[k])) < 1e-6 for k in ("high", "low", "close")), anchor
            assert overlay.locator("path").evaluate_all("nodes => nodes.every(n => n.getAttribute('d') && !n.getAttribute('d').includes('NaN'))")
            assert page.locator(".chart-svg").evaluate("n => {const a=n.getBoundingClientRect(),b=n.closest('.stock-full-chart-canvas').getBoundingClientRect(); return a.left>=b.left-1 && a.right<=b.right+1}")
        try:
            go("/?" + urlencode({"q": example, "rule": "current_price:>:0:metric:"})); ready()
            expect(cell()).to_have_attribute("data-state", "ready")
            representative = cell().get_attribute("data-representative")
            kinds = sorted(k[5:] for k in keys if k.startswith("kind:") and k[5:] not in FACTS)
            kind = next((k for k in kinds if f"kind:{k}" != representative), kinds[0])
            baseline_text = cell().inner_text(); p = panel(); original_params = params()
            assert p.get_by_role("tab").all_text_contents() == ["패턴 구조", "추세·위치", "검색 조합"]
            help_button = p.get_by_role("button", name="패턴 구조 도움말", exact=True)
            help_button.focus(); page.keyboard.press("Enter")
            help_dialog = page.get_by_role("dialog", name="패턴 구조 도움말", exact=True)
            expect(help_dialog).to_be_focused(); page.keyboard.press("Escape")
            expect(help_dialog).to_have_count(0); expect(help_button).to_be_focused()
            p.get_by_role("tab", name="검색 조합", exact=True).click()
            for setup_key, label in SETUPS.items():
                p.get_by_role("button", name=f"{label} 도움말", exact=True).click()
                help_dialog = page.get_by_role("dialog", name=f"{label} 도움말", exact=True)
                expect(help_dialog).to_be_visible()
                assert help_dialog.locator(".setup-criteria > div").count() == (7 if setup_key == "EARLY_TURN" else 4 if setup_key == "UP_CHANNEL" else 5)
                assert help_dialog.locator(".setup-relationship-diagram").count() == (1 if setup_key in {"TIGHT_BASE", "BREAKOUT_READY"} else 0)
                help_dialog.get_by_role("button", name=f"{label} 도움말 닫기", exact=True).click()
            assert params() == original_params
            p.get_by_role("tab", name="패턴 구조", exact=True).click(); capture("01-help-before-selection")
            for category in ("패턴 구조", "추세·위치", "검색 조합"):
                choose(category); ready(); expect(cell()).to_have_attribute("data-representative", representative)
                assert cell().inner_text() == baseline_text
                p.get_by_role("button", name="차트 조건 제한 없음", exact=True).click(); ready()
            for category in ("패턴 구조", "추세·위치", "검색 조합"): choose(category); ready()
            expected_params = params()
            assert expected_params["shape"] == [kind] and expected_params["chart_fact"] == [fact] and expected_params["setup"] == [setup]
            expect(cell()).to_have_attribute("data-representative", representative); assert cell().inner_text() == baseline_text
            trigger = cell().get_by_role("button"); trigger.click()
            dialog = page.locator(".analysis-results-dialog"); expect(dialog).to_be_visible()
            assert set(dialog.locator("[data-finding-key]").evaluate_all("nodes => nodes.map(n => n.dataset.findingKey)")) == keys
            assert dialog.locator(".analysis-search-tag").count() == 3
            assert dialog.locator(".analysis-result-group h3").all_text_contents() == ["패턴 구조", "추세·위치", "검색 조합"]
            dialog.locator(".analysis-finding > summary").first.click(); capture("02-full-findings")
            page.keyboard.press("Escape"); expect(trigger).to_be_focused()
            assert counts() == {"indexes": 1, "candles": 0, "details": 0}, counts()
            report["checks"]["search_help_single_compound_stable_rep_full_findings"] = {"representative": representative, "items": sorted(keys), "requests": counts()}
            page.locator(".scanner-data-table").scroll_into_view_if_needed()
            old_table_top = page.locator(".scanner-data-table-shell").evaluate("node => node.getBoundingClientRect().top")
            capture("03-compact-results")
            page.locator(".scanner-data-table tbody tr", has_text=example).first.get_by_role("link", name="상세", exact=True).click()
            select = page.get_by_label("상세 차트 분석 항목", exact=True); expect(select).to_be_enabled()
            assert set(select.locator("optgroup option").evaluate_all("nodes => nodes.map(n => n.value)")) == keys
            original_detail_params = params()
            expect(page.locator(".analysis-current-item")).to_have_attribute("data-current-finding", representative)
            check_overlay(example, representative[5:]); before = counts()
            for key in sorted(keys):
                select.select_option(key); expect(page.locator(".analysis-current-item")).to_have_attribute("data-current-finding", key)
                if key.startswith("kind:"): check_overlay(example, key[5:])
                else:
                    expect(page.locator(".chart-pattern-overlay")).to_have_count(0)
                    expect(page.locator(".analysis-current-item .setup-criteria")).to_be_visible()
                for name, value in original_detail_params.items(): assert params()[name] == value
            select.select_option(representative); check_overlay(example, representative[5:]); capture("04-detail-desktop")
            page.get_by_label("분석 보조선 표시", exact=True).uncheck()
            expect(page.locator(".chart-pattern-overlay")).to_have_count(0); expect(page.locator('[data-overlay-state="off"]')).to_be_visible()
            assert counts() == before, (before, counts())
            saved_display_url = page.url
            page.get_by_role("button", name="차트 분석 패널 닫기", exact=True).click()
            expect(page.locator(".stock-chart-tool-list").get_by_role("button", name=re.compile("^차트 분석"))).to_be_focused()
            expect(page.locator(".stock-full-chart-section-score")).to_be_visible()
            page.locator(".stock-chart-tool-list").get_by_role("button", name=re.compile("^차트 분석")).click()
            expect(page.locator(".pattern-inspector")).to_be_focused()
            page.go_back(wait_until="domcontentloaded"); ready(); assert params() == expected_params
            page.wait_for_function("top => Math.abs(document.querySelector('.scanner-data-table-shell').getBoundingClientRect().top - top) <= 4", arg=old_table_top, timeout=5000)
            assert panel().get_by_role("tab", name="검색 조합", exact=True).get_attribute("aria-selected") == "true"
            assert counts() == before
            report["checks"]["detail_related_items_actual_anchors_state_back_position_no_redownload"] = counts()
            go(urlsplit(saved_display_url).path + "?" + urlsplit(saved_display_url).query)
            expect(page.get_by_label("상세 차트 분석 항목", exact=True)).to_have_value(representative)
            expect(page.get_by_label("분석 보조선 표시", exact=True)).not_to_be_checked()
            page.reload(wait_until="domcontentloaded")
            expect(page.get_by_label("상세 차트 분석 항목", exact=True)).to_have_value(representative)
            expect(page.get_by_label("분석 보조선 표시", exact=True)).not_to_be_checked()
            expect(page.locator(".chart-pattern-overlay")).to_have_count(0)
            page.get_by_label("분석 보조선 표시", exact=True).check(); check_overlay(example, representative[5:])
            for width in (1440, 880, 390, 320):
                page.set_viewport_size({"width": width, "height": 1000 if width > 720 else 844})
                page.locator(".stock-full-chart-view").evaluate("node => {node.scrollTop=0}")
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"); check_overlay(example, representative[5:])
                if width in (390, 320):
                    capture(f"05-detail-chart-{width}"); page.locator(".pattern-inspector").scroll_into_view_if_needed(); capture(f"06-detail-panel-{width}")
                    body = page.locator(".stock-full-chart-rail-body").bounding_box()
                    ad = page.locator(".stock-full-chart-rail-ad:visible")
                    if ad.count():
                        banner = ad.bounding_box()
                        assert banner["y"] >= body["y"] + body["height"] - 1, {"body": body, "ad": banner}
                    for evidence in page.locator(".pattern-evidence > div").all():
                        evidence.scroll_into_view_if_needed()
                        expect(evidence).to_be_in_viewport()
                    page.locator(".analysis-current-item h3").scroll_into_view_if_needed()
                    capture(f"06-detail-evidence-{width}")
            report["checks"]["direct_reload_display_state_responsive_detail"] = [1440, 880, 390, 320]
            page.set_viewport_size({"width": 1440, "height": 1000})
            go("/?" + urlencode({"q": none_code})); ready()
            expect(page.locator('.scanner-data-table .chart-analysis-cell')).to_have_attribute("data-state", "none")
            go(f"/stocks/{none_code}"); expect(page.locator(".analysis-category-states")).to_contain_text("해당 없음")
            assert page.locator(".analysis-current-item,.chart-pattern-overlay").count() == 0
            go(f"/stocks/{example}?view_window=240&view_item=" + representative)
            expect(page.locator(".analysis-category-states")).to_contain_text("자료 부족")
            assert page.locator(".chart-pattern-overlay").count() == 0; capture("07-insufficient")
            report["checks"]["real_none_and_history_shortage_no_fabrication"] = True
            page.route("**/data/chart-analysis/*.json", lambda route: route.fulfill(status=200, content_type="application/json", body="{}"))
            go(f"/stocks/{example}")
            expect(page.locator('.pattern-inspector [data-overlay-state="error"]')).to_contain_text("무결성")
            expect(page.locator(".chart-pattern-overlay")).to_have_count(0)
            page.unroute("**/data/chart-analysis/*.json"); page.get_by_role("button", name="분석 자료 다시 불러오기", exact=True).click()
            check_overlay(example, representative[5:])
            page.route("**/data/chart-analysis.json", lambda route: route.fulfill(status=200, content_type="application/json", body="{}"))
            go("/?" + urlencode({"q": example})); expect(cell()).to_have_attribute("data-state", "error")
            page.unroute("**/data/chart-analysis.json"); panel().get_by_role("button", name="사전 분석 다시 불러오기", exact=True).click(); ready()
            expect(cell()).to_have_attribute("data-state", "ready")
            report["checks"]["index_and_coordinates_integrity_errors_retry"] = True
            pending = []; page.route("**/data/chart-analysis.json", lambda route: pending.append(route))
            go("/?" + urlencode({"q": example})); expect(cell()).to_have_attribute("data-state", "loading"); assert pending
            pending.pop().continue_(); page.unroute("**/data/chart-analysis.json"); ready()
            report["checks"]["loading_is_not_none"] = True
            mobile = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True, locale="ko-KR")
            try:
                phone = mobile.new_page(); phone.goto(base.rstrip("/") + "/?" + urlencode({"q": example}), wait_until="domcontentloaded")
                phone.locator(".classic-pattern-panel > summary").tap()
                phone.get_by_role("button", name="패턴 구조 도움말", exact=True).tap()
                expect(phone.get_by_role("dialog", name="패턴 구조 도움말", exact=True)).to_be_visible()
                phone.get_by_role("button", name="패턴 구조 도움말 닫기", exact=True).tap()
                for width in (390, 320):
                    phone.set_viewport_size({"width": width, "height": 844})
                    expect(phone.locator(".chart-analysis-cell:visible").first).to_have_attribute("data-state", "ready")
                    phone.locator(".chart-analysis-cell:visible").first.get_by_role("button").tap()
                    expect(phone.locator(".analysis-results-dialog")).to_be_visible()
                    assert phone.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
                    phone.screenshot(path=str(output / f"08-mobile-findings-{width}.png"), full_page=False)
                    phone.get_by_role("button", name="전체 분석 닫기", exact=True).tap()
                report["checks"]["touch_help_and_full_findings"] = [390, 320]
            finally: mobile.close()
            assert not report["page_errors"], report["page_errors"]
            assert not any(re.search(r"/api/(orders?|broker|autotrade|.*analy[sz]e)", url) for _, url in requests)
            report["status"] = "passed"
        except Exception as error:
            report.update(status="failed", error=f"{type(error).__name__}: {error}", url=page.url)
            report["failure_state"] = page.evaluate("""() => ({
                scrollY, tableTop: document.querySelector('.scanner-data-table-shell')?.getBoundingClientRect().top,
                returnPosition: sessionStorage.getItem('kstock:scanner-return-position:v1'),
                panels: [...document.querySelectorAll('details.scanner-advanced-panel')].map(n=>n.open)
            })""")
            capture("failure"); raise
        finally:
            (output / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
            context.close(); browser.close()
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:4275")
    parser.add_argument("--data-root", type=Path, default=ROOT / "public-web/public/data")
    parser.add_argument("--output", type=Path, default=ROOT / "tmp/chart-analysis-ux-browser")
    args = parser.parse_args()
    print(json.dumps(run(args.base_url, args.data_root, args.output), ensure_ascii=False))
