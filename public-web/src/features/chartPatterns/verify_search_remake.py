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
from scripts.verify_kstock_public_site_browser import _launch_browser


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


PICKER_LABELS = {"general": "일반", "events": "이벤트", "score": "점수"}


def open_item_picker(page, tab):
    page.get_by_role("button", name=re.compile("^" + PICKER_LABELS[tab] + " 항목 선택:")).click()
    dialog = page.get_by_role("dialog", name=PICKER_LABELS[tab] + " 항목 선택", exact=True)
    expect(dialog).to_be_visible()
    return dialog


def picker_options(page, tab):
    dialog = open_item_picker(page, tab)
    options = dialog.locator('.search-item-groups button').evaluate_all(
        '(items) => items.map(item => ({label:item.querySelector("span").textContent}))'
    )
    dialog.get_by_role("button", name="항목 선택 닫기", exact=True).click()
    return options


def choose_item(page, tab, label):
    dialog = open_item_picker(page, tab)
    dialog.get_by_role("searchbox", name="항목 검색", exact=True).fill(label)
    dialog.get_by_role("button", name=label, exact=True).click()
    expect(dialog).to_have_count(0)


def exercise_builder_options(page, open_builder, report):
    """Choose every real editor option and apply/remove/reset through the UI.

    This is interaction coverage, not an independent numerical oracle. Keep
    those two types of evidence separate in the report.
    """
    report['editor_interactions'] = []
    for tab, label, expected_count in (
        ('general', '일반 항목', 12), ('events', '이벤트 항목', 15),
        ('score', '점수 항목', 8),
    ):
        page.goto(report['base'] + '/', wait_until='domcontentloaded')
        builder = open_builder(tab)
        options = picker_options(page, tab)
        assert len(options) == expected_count, (tab, options)

        def prepare_numbers():
            for control in builder.get_by_role('spinbutton').all():
                name = control.get_attribute('aria-label')
                control.fill({'상한': '2', '선행 하락률': '10', '후속 반등률': '5'}.get(name, '1'))

        def apply_remove_reset(item, changed=None):
            prepare_numbers()
            inputs = builder.locator('select,input[type="number"]').evaluate_all(
                '(items) => items.map(item => ({label:item.getAttribute("aria-label"),value:item.value}))'
            )
            button = builder.get_by_role('button', name='조건 추가', exact=True)
            expect(button).to_be_enabled()
            button.click()
            chips = page.locator('.scanner-chip-row > button')
            expect(chips).to_have_count(1)
            applied = page.evaluate('location.href')
            assert any(k in parse_qs(urlsplit(applied).query) for k in ('rule', 'compare', 'event')), applied
            chip = chips.first.inner_text()
            chips.first.click()
            expect(chips).to_have_count(0)
            button.click()
            expect(chips).to_have_count(1)
            page.get_by_role('button', name='초기화', exact=True).click()
            expect(chips).to_have_count(0)
            assert not any(k in parse_qs(urlsplit(page.evaluate('location.href')).query) for k in ('rule', 'compare', 'event'))
            open_builder(tab)
            report['editor_interactions'].append({
                'tab': tab, 'item': item, 'changed': changed, 'inputs': inputs,
                'applied_url': applied, 'chip': chip, 'status': 'passed',
            })

        for item in options:
            choose_item(page, tab, item['label'])
            apply_remove_reset(item)
            # Re-resolve the controls after each update: line choices can remove
            # an equal line from the other select, and range changes add inputs.
            names = builder.get_by_role('combobox').evaluate_all(
                '(items) => items.map(item => item.getAttribute("aria-label"))'
            )
            for name in names:
                if name == label:
                    continue
                control = builder.get_by_role('combobox', name=name, exact=True)
                values = control.locator('option:not([disabled])').evaluate_all('(items) => items.map(item => item.value)')
                for value in values:
                    control.select_option(value)
                    expect(control).to_have_value(value)
                    apply_remove_reset(item, {'control': name, 'value': value})
            before_help = page.evaluate('location.href')
            builder.get_by_role('button', name='이벤트 계산 방법 도움말' if tab == 'events' else '계산 방법 도움말', exact=True).click()
            expect(page.get_by_role('tooltip')).to_be_visible()
            assert page.get_by_role('tooltip').inner_text().strip()
            page.keyboard.press('Escape')
            assert page.evaluate('location.href') == before_help
    report['checks'].append('Every general/event/score item and every available parameter/operator option was selected, applied, removed and reset; help did not apply filters')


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
        def open_builder(tab):
            panel = page.locator(".scanner-condition-filter-panel")
            expect(panel).to_be_visible()
            if panel.get_attribute("open") is None: panel.locator(":scope > summary").click()
            panel.locator(f"#scanner-tab-{tab}").click()
            return panel.locator(f"#scanner-{tab}-builder")
        def result_count(expected):
            expect(page.get_by_role("region", name="검색 및 목록 도구", exact=True)).to_contain_text(re.compile(rf"검색 결과\s*{expected:,}종목"), timeout=45000)
        def no_overflow():
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"), page.evaluate("({width:innerWidth,scroll:document.documentElement.scrollWidth})")
        try:
            marker = fetch("/release-marker.json")
            report["release"] = {k: marker[k] for k in ["git_commit","asset_sha256","data_sha256","deployment_mode"]}
            index, scan = fetch("/data/chart-analysis.json"), fetch("/data/scan-snapshot.json")
            histories = json.loads(gzip.decompress(base64.b64decode(index["search_history_payload"])))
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
                    assert expected in row.locator(".search-event-evidence").inner_text()
                report["counts"].append({"token":token,"expected":len(matches),"rendered_total":len(matches),"first_page_dates_checked":len(rendered)})
            report["checks"].append("13 independent Python event-count oracles and all first-page event dates match the actual UI")

            first_token = tokens[0]
            code = next(code for code, dates in maps[first_token].items() if len(dates)>1 and abs(histories[code]["columns"]["gap20"][-1]) > 2)
            go("/?"+urlencode({"q":code,"event":first_token}))
            result_count(1)
            assert "현재 범위 밖" in page.locator(".scanner-data-table .search-event-evidence").inner_text()
            latest_rule = "gap20:between:-2:metric::2:::2"
            go("/?"+urlencode([("q",code),("event",first_token),("rule",latest_rule)]))
            result_count(0)
            report["checks"].append("past event includes currently-outside stock; separate latest general range excludes it")
            combined = set(maps[tokens[0]]) & set(maps[tokens[6]])
            go("/?"+urlencode([("event",tokens[0]),("event",tokens[6])]))
            result_count(len(combined))
            report["checks"].append("independent event AND matches the intersection, without requiring identical occurrence dates")

            go("/")
            general = open_builder("general")
            assert len(picker_options(page, "general")) == 12
            assert general.get_by_role("checkbox").count() == 0
            general.get_by_role("combobox",name="수치 비교 조건",exact=True).select_option("between")
            general.get_by_role("spinbutton",name="기준값",exact=True).fill("-2")
            general.get_by_role("spinbutton",name="상한",exact=True).fill("2")
            general.get_by_role("button",name="조건 추가",exact=True).click()
            expected_general = sum(h["columns"]["gap20"][-1] is not None and -2 <= h["columns"]["gap20"][-1] <= 2 for h in histories.values())
            result_count(expected_general)
            capture("01-general")
            general.get_by_role("spinbutton",name="상한",exact=True).fill("")
            expect(general.get_by_role("button",name="조건 추가",exact=True)).to_be_disabled()
            general.get_by_role("spinbutton",name="상한",exact=True).fill("-3")
            expect(general.get_by_role("button",name="조건 추가",exact=True)).to_be_disabled()
            general.get_by_role("spinbutton",name="상한",exact=True).fill("2")
            choose_item(page, "general", "현재가·이평선 위·아래")
            general.get_by_role("combobox",name="왼쪽 비교 기준",exact=True).select_option("ma5")
            assert general.get_by_role("combobox",name="오른쪽 비교 기준",exact=True).locator('option[value="ma5"]').count() == 0
            assert general.get_by_role("combobox",name="비교 관계",exact=True).locator("option").count() == 2
            events = open_builder("events")
            events.get_by_role("combobox",name="이벤트 변화",exact=True).select_option("exit")
            events.get_by_role("combobox",name="이벤트 발생 기간",exact=True).select_option("20")
            before_draft_url = page.url
            score = open_builder("score")
            assert len(picker_options(page, "score")) == 8
            choose_item(page, "score", "거래 품질 점수")
            score.get_by_role("spinbutton",name="기준값",exact=True).fill("40")
            page.reload(wait_until="domcontentloaded")
            score = open_builder("score")
            expect(score.get_by_role("spinbutton",name="기준값",exact=True)).to_have_value("40")
            assert page.url == before_draft_url
            events = open_builder("events")
            expect(events.get_by_role("combobox",name="이벤트 변화",exact=True)).to_have_value("exit")
            expect(events.get_by_role("combobox",name="이벤트 발생 기간",exact=True)).to_have_value("20")
            general = open_builder("general")
            expect(page.get_by_role("button",name="일반 항목 선택: 현재가·이평선 위·아래",exact=True)).to_be_visible()
            expect(general.get_by_role("combobox",name="왼쪽 비교 기준",exact=True)).to_have_value("ma5")
            report["checks"].append("all three draft editors restore through reload, never auto-apply; invalid ranges disabled; 12 general choices and 8 unchanged scores")

            go("/?"+urlencode({"event":first_token}))
            result_count(len(maps[first_token]))
            events = open_builder("events")
            events.get_by_role("combobox",name="이벤트 변화",exact=True).select_option("enter")
            events.get_by_role("combobox",name="이벤트 발생 기간",exact=True).select_option("5")
            capture("02-events")
            events.get_by_role("button",name="이벤트 계산 방법 도움말",exact=True).click()
            expect(page.get_by_role("tooltip")).to_contain_text("직전")
            page.keyboard.press("Escape")
            go("/?"+urlencode({"rule":"quality_score:>=:40:score:::::"}))
            score = open_builder("score")
            expected_score = sum(isinstance(row.get('quality_score'), (int, float)) and
                                 row['quality_score'] >= 40 for row in scan['rows'])
            result_count(expected_score)
            capture("03-scores")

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
                for tab in ("general","events","score"):
                    open_builder(tab); no_overflow()
                    picker = open_item_picker(page, tab)
                    no_overflow()
                    picker.get_by_role("searchbox", name="항목 검색").press("Escape")
                    expect(picker).to_have_count(0)
                if width == 390: capture("06-mobile-search",full=True)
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
            if include_editor_options:
                exercise_builder_options(page, open_builder, report)
            else:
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
