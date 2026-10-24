"""Read-only acceptance QA for the actual sealed/deployed search UI, with independent event counts.

One headless browser, public GETs only. Real public rows/candles are never mocked.
Run from repository root: .venv/Scripts/python.exe this-file --base-url ... --output ...
"""
from __future__ import annotations

import argparse
import base64
from datetime import datetime, timezone
import gzip
import json
from pathlib import Path
import re
import sys
from urllib.parse import urlencode, urlsplit, parse_qs

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))
from playwright.sync_api import sync_playwright, expect
from scripts.verify_kstock_public_site_browser import _launch_browser, _verify_compact_scanner_filters


def reference_dates(history: dict, token: str) -> list[str]:
    """Independent Python oracle over published values; no JS evaluator import."""
    parts = token.split(":")
    kind, days = parts[1], int(parts[2])
    dates, columns = history["dates"], history["columns"]
    first = max(0, len(dates) - days)
    found: list[int] = []
    def value(field, i):
        return columns.get(field, [None] * len(dates))[i] if 0 <= i < len(dates) else None
    if kind == "numeric":
        field, operator, lower, upper, transition = parts[3:]
        lower, upper = float(lower), float(upper) if upper else None
        def predicate(v):
            if operator == "between": return lower <= v <= upper
            if operator == ">=": return v >= lower
            if operator == ">": return v > lower
            if operator == "<=": return v <= lower
            return v < lower
        for i in range(first, len(dates)):
            before, after = value(field, i-1), value(field, i)
            if before is not None and after is not None:
                p, q = predicate(before), predicate(after)
                if (not p and q) if transition == "enter" else (p and not q): found.append(i)
    elif kind in {"cross", "recross"}:
        left, right, direction = parts[3:]
        opened = False
        for i in range(first, len(dates)):
            a, b, c, d = value(left, i-1), value(right, i-1), value(left, i), value(right, i)
            if None in (a,b,c,d): opened = False; continue
            up, down = a <= b and c > d, a >= b and c < d
            forward, reverse = (up,down) if direction == "up" else (down,up)
            if forward:
                opened = True
                if kind == "cross": found.append(i)
            elif reverse and opened and kind == "recross":
                found.append(i); opened = False
    elif kind == "rebound":
        drop, rebound = map(float, parts[3:])
        high = low = None
        for i in range(first, len(dates)):
            price = value("current_price", i)
            if price is None or price <= 0: high = low = None; continue
            if high is None: high = price; continue
            if price < high and (low is None or price < low): low = price
            if low is not None:
                prior = value("current_price", i-1)
                level = low * (1 + rebound/100)
                if (high-low)/high*100 >= drop and prior is not None and prior < level <= price: found.append(i)
            if price >= high: high, low = price, None
    else:
        boundary = None
        for i in range(first, len(dates)):
            prior, price = value("current_price", i-1), value("current_price", i)
            if prior is None or price is None: boundary = None; continue
            if boundary is not None:
                if prior >= boundary > price: found.append(i); boundary = None
            else:
                upper = value(f"box{parts[3]}_upper", i-1)
                if upper is not None and upper > 0 and prior <= upper < price: boundary = upper
    return [dates[i] for i in reversed(found)]


def run(base: str, output: Path, *, include_editor_options: bool = True) -> dict:
    output.mkdir(parents=True, exist_ok=True)
    base = base.rstrip("/")
    report = {"base": base, "started": datetime.now(timezone.utc).isoformat(), "checks": [], "counts": [], "page_errors": [], "private_requests": [], "snapshots": []}
    with sync_playwright() as pw:
        browser = _launch_browser(pw)
        context = browser.new_context(viewport={"width": 1440, "height": 1000}, locale="ko-KR", has_touch=True)
        page = context.new_page()
        page.set_default_timeout(25000)
        context.on("page", lambda p: p.on("pageerror", lambda e: report["page_errors"].append(str(e))))
        page.on("pageerror", lambda e: report["page_errors"].append(str(e)))
        context.on("request", lambda r: report["private_requests"].append(r.url)
                   if re.search(r"/api/(orders?|autotrade|account|broker|execution)(/|\?|$)", r.url) or "/api/" in r.url and r.method not in {"GET","HEAD","OPTIONS"} else None)
        def fetch(path):
            response = context.request.get(base + path)
            assert response.ok, (path, response.status)
            return response.json()
        def capture(name, full=False):
            filename = f"{name}.png"
            page.screenshot(path=str(output / filename), full_page=full)
            report["snapshots"].append(filename)
        def go(path):
            page.goto(base + path, wait_until="domcontentloaded")
        def result_count(expected):
            expect(page.get_by_role("region", name="검색 및 목록 도구", exact=True)).to_contain_text(re.compile(rf"검색 결과\s*{expected:,}종목"), timeout=45000)
        def no_overflow():
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"), page.evaluate("({width:innerWidth,scroll:document.documentElement.scrollWidth})")
        try:
            marker = fetch("/release-marker.json")
            report["release"] = {k: marker[k] for k in ["git_commit","asset_sha256","data_sha256","deployment_mode"]}
            index, scan = fetch("/data/chart-analysis.json"), fetch("/data/scan-snapshot.json")
            history_source = fetch("/" + index["search_history_artifact"]["path"]) if index.get("search_history_artifact") else index
            histories = json.loads(gzip.decompress(base64.b64decode(history_source["search_history_payload"])))
            codes = {str(row["code"]) for row in scan["rows"]}
            histories = {code: h for code,h in histories.items() if code in codes}
            report["universe"] = len(codes)
            atr_pairs = sum(any(a is not None and b is not None for a, b in zip(
                h.get('columns', {}).get('atr', []), h.get('columns', {}).get('atr', [])[1:]
            )) for h in histories.values())
            report['atr_history_coverage'] = {'histories': len(histories), 'with_observed_adjacent_pair': atr_pairs}
            report['insufficient_data'] = []
            if histories and not atr_pairs:
                report['insufficient_data'].append('No published ATR history has an observed adjacent pair; a zero event count is not proof of usable ATR events')
            tokens = [
                "3:numeric:5:gap20:between:-2:2:enter", "3:numeric:5:gap20:between:-2:2:exit",
                "3:numeric:3:atr:>=:4::enter", "3:numeric:10:gap20:>:0::enter",
                "3:numeric:20:gap60:<=:0::enter", "3:numeric:5:gap20:<:0::enter",
                "3:cross:5:current_price:ma20:up", "3:cross:5:current_price:ma20:down",
                "3:cross:20:ma5:ma20:up", "3:recross:20:current_price:ma20:up",
                "3:recross:20:ma5:ma20:down", "3:rebound:20:10:5", "3:breakout:20:40",
            ]
            maps = {}
            for token in tokens:
                matches = {code: dates for code,h in histories.items() if (dates := reference_dates(h,token))}
                maps[token] = matches
                go("/?"+urlencode({"event":token}))
                result_count(len(matches))
                rendered = page.locator('.scanner-data-table tbody tr td[data-label="코드"] a').all_text_contents()
                assert bool(rendered) == bool(matches) and all(code in matches for code in rendered), (token,rendered)
                for row in page.locator(".scanner-data-table tbody tr").filter(has=page.locator('td[data-label="코드"] a')).all():
                    code = row.locator('td[data-label="코드"] a').inner_text()
                    expected = datetime.strptime(matches[code][0],"%Y%m%d").strftime("%Y.%m.%d")
                    assert expected[5:] in row.locator(".scanner-event-summary").inner_text()
                if rendered:
                    page.locator(".scanner-data-table .scanner-event-summary").first.click()
                    evidence = page.get_by_role("tooltip").locator(".search-event-evidence")
                    full_date = datetime.strptime(matches[rendered[0]][0],"%Y%m%d").strftime("%Y.%m.%d")
                    assert full_date in evidence.inner_text()
                    page.keyboard.press("Escape")
                report["counts"].append({"token":token,"expected":len(matches),"rendered_total":len(matches),"first_page_dates_checked":len(rendered)})
            report["checks"].append("13 independent Python event-count oracles and all first-page event dates match the actual UI")

            first_token = tokens[0]
            code = next(code for code, dates in maps[first_token].items() if len(dates)>1 and abs(histories[code]["columns"]["gap20"][-1]) > 2)
            go("/?"+urlencode({"q":code,"event":first_token}))
            result_count(1)
            page.locator(".scanner-data-table .scanner-event-summary").first.click()
            assert "현재 범위 밖" in page.get_by_role("tooltip").locator(".search-event-evidence").inner_text()
            page.keyboard.press("Escape")
            latest_rule = "gap20:between:-2:metric::2:::2"
            go("/?"+urlencode([("q",code),("event",first_token),("rule",latest_rule)]))
            result_count(0)
            report["checks"].append("past event includes currently-outside stock; separate latest general range excludes it")
            combined = set(maps[tokens[0]]) & set(maps[tokens[6]])
            go("/?"+urlencode([("event",tokens[0]),("event",tokens[6])]))
            result_count(len(combined))
            report["checks"].append("independent event AND matches the intersection, without requiring identical occurrence dates")

            if include_editor_options:
                report["modal_checks"] = _verify_compact_scanner_filters(page, base)
                report["checks"].append("All condition/event/score families, staged apply/cancel, help, duplicate criteria, presets, keyboard and responsive controls verified")
            go("/")
            page.get_by_role("button", name="조건 검색", exact=True).click()
            dialog = page.get_by_role("dialog", name="조건 검색", exact=True)
            for tab, item, image in (("조건", "이평선 간격", "01-general"), ("이벤트", "현재가·이평선 교차", "02-events"), ("점수", "거래 품질 점수", "03-scores")):
                dialog.get_by_role("tab", name=tab, exact=True).click()
                dialog.get_by_role("button", name=item + " 설정", exact=True).click()
                dialog.get_by_role("heading", name="조건 검색", exact=True).click()
                capture(image)
            dialog.get_by_role("button", name="취소", exact=True).click()

            selected_rules = ["atr:>=:1:metric:::::2", "vol_ratio:>=:0:metric:::::2", "quality_score:>=:0:score:::::"]
            search_url = "/?"+urlencode([("q",code),("event",first_token),*(("rule",r) for r in selected_rules)])
            go(search_url)
            result_count(1)
            page.locator(f'.scanner-data-table a[href^="/stocks/{code}"]').first.click()
            result_panel = page.locator("#stock-full-chart-results-panel")
            expect(result_panel).to_be_visible()
            event_card = page.locator('.search-result-card[data-condition-id^="event:"]')
            expect(event_card.locator("select")).to_be_visible()
            expect(page.locator(".search-results-basis")).to_contain_text("검색 당시")
            expect(result_panel.locator('[data-result-group="scores"]')).to_contain_text("검색 당시")
            expect(result_panel.locator(".search-result-bars")).to_have_count(2)
            assert page.locator(".chart-evidence-readings").count() == 0
            assert page.locator(".chart-search-menu,.chart-analysis-menu").count() == 0
            initial_date = maps[first_token][code][0]
            older_date = maps[first_token][code][-1]
            assert event_card.get_attribute("data-selected-date") == initial_date
            event_card.locator("select").select_option(older_date)
            expect(event_card).to_have_attribute("data-selected-date",older_date)
            formatted = datetime.strptime(older_date,"%Y%m%d").strftime("%Y.%m.%d")
            assert formatted in event_card.locator(".search-result-observations").inner_text()
            assert formatted in page.locator('.chart-pattern-overlay').all_text_contents()[-1]
            before_hide = event_card.inner_text()
            result_panel.get_by_role("button",name="전체 숨김",exact=True).click()
            expect(page.locator(".chart-pattern-overlay")).to_have_count(0)
            assert event_card.inner_text() == before_hide
            result_panel.get_by_role("button",name="전체 표시",exact=True).click()
            expect(page.locator(".chart-search-range-band")).to_have_count(1)
            event_card.get_by_role("button",name=re.compile("만 표시$")).click()
            expect(page.locator(".chart-pattern-overlay")).to_have_count(1)
            capture("04-stock-detail-search-results")
            report["detail_fixture"] = {"code":code,"event_dates":maps[first_token][code],"selected_date":older_date,"text":result_panel.inner_text()}
            report["checks"].append("same rail groups all conditions; ATR/TR and volume bars appear only in rail; score stays search-time; date selection and isolated/all visibility update actual chart")

            page.get_by_role("tab",name="종목정보",exact=True).click()
            info = page.locator("#stock-full-chart-info-panel")
            expect(info).to_be_visible()
            for heading in ["현재 비교 점수","차트 상태","객관 지표","차트 패턴","공매도·대차 관측","최근 공시"]:
                expect(info.get_by_role("heading",name=heading,exact=True)).to_be_visible()
            expect(info.locator(".chart-pattern-inline")).to_be_visible()
            page.locator(".chart-indicators-menu > summary").click()
            expect(page.locator(".chart-indicators-menu")).to_have_attribute("open","")
            page.locator(".chart-search-results-trigger").click()
            expect(page.locator(".chart-indicators-menu")).not_to_have_attribute("open","")
            expect(result_panel).to_be_visible()
            stage = page.locator(".chart-stage.rich-chart")
            count_before = page.locator(".chart-view-status").inner_text()
            stage.focus(); page.keyboard.press("+")
            expect(page.locator(".chart-view-status")).not_to_have_text(count_before)
            page.locator(".chart-type-menu > summary").click()
            page.locator(".chart-type-option").filter(has_text=re.compile("^라인$")).click()
            expect(page.locator(".chart-type-menu > summary")).to_contain_text("라인")
            capture("05-detail-line-and-zoom")
            report["checks"].append("existing info sections and patterns retained; opening results closes indicator menu; chart type and zoom remain interactive")

            detail_url = page.url
            page.reload(wait_until="domcontentloaded")
            expect(page.locator(".search-results-basis")).to_contain_text("검색 당시")
            newtab = context.new_page()
            try:
                newtab.goto(detail_url,wait_until="domcontentloaded")
                expect(newtab.locator(".search-results-basis")).to_contain_text("검색 당시")
            finally: newtab.close()
            page.get_by_role("button",name="종목검색으로 돌아가기",exact=True).click()
            expect(page.locator("#scanner-search-input")).to_have_value(code)
            assert parse_qs(urlsplit(page.url).query) == parse_qs(urlsplit(base+search_url).query)
            report["checks"].append("result selection survives reload/new tab; return link restores exact query and all filters")

            for width in (880,390,320):
                page.set_viewport_size({"width":width,"height":844})
                go("/")
                page.get_by_role("button", name="조건 검색", exact=True).click()
                dialog = page.get_by_role("dialog", name="조건 검색", exact=True)
                for tab in ("조건", "이벤트", "점수"):
                    dialog.get_by_role("tab", name=tab, exact=True).click()
                    no_overflow()
                if width == 390: capture("06-mobile-search",full=True)
                dialog.get_by_role("button", name="취소", exact=True).click()
                go(urlsplit(detail_url).path+"?"+urlsplit(detail_url).query)
                expect(page.locator(".search-results-panel")).to_be_visible()
                page.locator(".chart-search-results-trigger").click()
                no_overflow()
                if width == 390:
                    mobile_event = page.locator('.search-result-card[data-condition-id^="event:"]')
                    mobile_event.scroll_into_view_if_needed()
                    mobile_event.locator("select").select_option(older_date)
                    expect(mobile_event).to_have_attribute("data-selected-date",older_date)
                    mobile_event.get_by_role("checkbox").uncheck()
                    expect(mobile_event.get_by_role("checkbox")).not_to_be_checked()
                    mobile_event.get_by_role("checkbox").check()
                    capture("07-mobile-search-results")
                    page.locator(".stock-full-chart-canvas").scroll_into_view_if_needed()
                    capture("08-mobile-chart")
            report["checks"].append("general/event/score/search-result surfaces have no document overflow at 880,390,320px")

            # A private/incognito visitor cannot inherit this browser's saved observations.
            fresh = browser.new_context(viewport={"width":1440,"height":1000})
            try:
                direct = fresh.new_page()
                direct.goto(detail_url,wait_until="domcontentloaded")
                expect(direct.locator(".search-results-basis")).to_contain_text("검색 당시 기록 없음")
                direct.goto(base+f"/stocks/{code}",wait_until="domcontentloaded")
                expect(direct.locator("#stock-full-chart-info-panel")).to_be_visible()
            finally: fresh.close()
            report["checks"].append("direct links without a captured selection disclose current-public basis; no-filter direct visit defaults to stock info")
            page.set_viewport_size({'width': 1440, 'height': 1000})
            if not include_editor_options:
                report['editor_interactions_status'] = 'not_run_in_this_major-flow-only_check'
            assert not report["page_errors"], report["page_errors"]
            assert not report["private_requests"], report["private_requests"]
            final_marker = fetch('/release-marker.json')
            assert all(final_marker[k] == marker[k] for k in ('git_commit', 'asset_sha256', 'data_sha256')), 'release changed during test'
            report["status"] = "partial" if report['insufficient_data'] else "passed"
        except Exception as exc:
            report.update(status="failed",error=f"{type(exc).__name__}: {exc}",url_at_failure=page.url)
            capture("failure",full=True)
            raise
        finally:
            report["finished"] = datetime.now(timezone.utc).isoformat()
            (output/"report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
            context.close(); browser.close()
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url",default="http://127.0.0.1:4276")
    parser.add_argument("--output",type=Path,default=ROOT/"tmp/search-remake-browser")
    parser.add_argument('--major-flows-only', action='store_true', help='Run independent event counts and detail/mobile/navigation flows without repeating every editor option')
    args = parser.parse_args()
    try:
        result = run(args.base_url,args.output,include_editor_options=not args.major_flows_only)
        print(json.dumps(result,ensure_ascii=False))
        if result['status'] != 'passed':
            raise SystemExit(2)
    except Exception as exc:
        print(f"FAILED {type(exc).__name__}: {str(exc)[:1500]}")
        raise SystemExit(1)
