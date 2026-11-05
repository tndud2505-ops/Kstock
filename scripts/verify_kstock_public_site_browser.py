"""Verify bounded publication availability, or explicit full feature acceptance."""

from __future__ import annotations

import argparse
import json
import os
import math
import re
import sys
import time
import traceback
from pathlib import Path
from typing import Any, Callable
from urllib.parse import parse_qs, urlencode, urljoin, urlsplit


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
NUMBER_PATTERN = re.compile(r"[-+]?\d+(?:\.\d+)?")


def _load_object(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(payload, dict):
        raise RuntimeError(f"expected a JSON object: {path}")
    return payload






def _finite(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    numeric = float(value)
    return numeric if math.isfinite(numeric) else None


def _choose_search_row(rows: list[dict[str, Any]]) -> dict[str, Any]:
    for row in rows:
        if str(row.get("code") or "").strip() and str(row.get("name") or "").strip():
            return row
    raise RuntimeError("scan snapshot has no searchable stock row")


def _choose_rs_row(rows: list[dict[str, Any]]) -> dict[str, Any]:
    if not rows or any(row.get("rs_scoring_version") != "industry-lead-lag-daily-role-max-v1" for row in rows):
        raise RuntimeError("daily lead-lag data must be rebuilt before UI verification")
    return max(rows, key=lambda row: float(row.get("rs_score") or 0.0))


def _choose_chart_fixture(data_root: Path, rows: list[dict[str, Any]]) -> tuple[dict[str, Any], dict[str, Any]]:
    for row in rows:
        code = str(row.get("code") or "").strip()
        if not code:
            continue
        path = data_root / "stocks" / f"{code}-chart.json"
        if not path.is_file():
            continue
        chart = _load_object(path)
        candles = [item for item in chart.get("candles", []) if isinstance(item, dict)]
        directions = {
            "up" if float(item.get("close") or 0) >= float(item.get("open") or item.get("close") or 0) else "down"
            for item in candles
            if _finite(item.get("close")) is not None
        }
        if len(candles) >= 3 and directions == {"up", "down"}:
            return row, chart
    raise RuntimeError("no stock chart fixture contains both rising and falling candles")


def _chart_date_label(value: Any) -> str:
    text = str(value or "")
    if re.fullmatch(r"\d{8}", text):
        return f"{text[2:4]}.{text[4:6]}.{text[6:8]}"
    return text


def _chart_number(value: Any) -> str:
    number = _finite(value)
    if number is None:
        return "-"
    return f"{number:,.0f}"


def _chart_signed_pct(close_value: Any, base_value: Any) -> str:
    close = _finite(close_value)
    base = _finite(base_value)
    if close is None or base in (None, 0):
        return "-"
    value = ((close - base) / base) * 100
    prefix = "+" if value > 0 else ""
    return f"{prefix}{value:,.2f}%"




def _wait_for(
    predicate: Callable[[], Any],
    *,
    timeout_seconds: float = 15,
    detail: str,
) -> Any:
    deadline = time.monotonic() + timeout_seconds
    last_value: Any = None
    while time.monotonic() < deadline:
        last_value = predicate()
        if last_value is not None and last_value is not False:
            return last_value
        time.sleep(0.1)
    raise RuntimeError(f"timed out waiting for {detail}; last={last_value!r}")


def _number_from_text(value: str) -> float:
    match = NUMBER_PATTERN.search(value.replace(",", ""))
    if not match:
        raise RuntimeError(f"numeric display was not found: {value!r}")
    return float(match.group(0))


def _set_range(locator: Any, value: float) -> None:
    numeric = float(value)
    serialized = str(int(numeric)) if numeric.is_integer() else format(numeric, "g")
    locator.fill(serialized)








def _browser_launch_args() -> list[str]:
    # V8 otherwise sizes its heap from the host, beyond a smaller publisher
    # cgroup. Leave most of the existing limit for Chromium's native processes.
    if not sys.platform.startswith("linux"):
        return []
    try:
        limit = int(Path("/sys/fs/cgroup/memory.max").read_text().strip())
    except (OSError, ValueError):
        return []
    heap_mb = max(64, min(512, limit // (4 * 1024 * 1024)))
    return [f"--js-flags=--max-old-space-size={heap_mb}"]


def _launch_browser(playwright: Any) -> Any:
    global LAST_BROWSER_LOCATION
    endpoint = _isolated_browser_endpoint()
    if endpoint:
        try:
            browser = _connect_isolated_browser(playwright, endpoint)
            print("kstock_browser=isolated", file=sys.stderr)
            LAST_BROWSER_LOCATION = "isolated"
            return browser
        except Exception as exc:  # noqa: BLE001 - the local browser remains the fallback.
            print(f"kstock_browser=local-fallback reason={type(exc).__name__}: {str(exc)[:200]}", file=sys.stderr)
    LAST_BROWSER_LOCATION = "local-fallback" if endpoint else "local"
    errors: list[str] = []
    for kwargs in (
        {"headless": True, "channel": "msedge"},
        {"headless": True, "channel": "chrome"},
        {"headless": True},
    ):
        try:
            return playwright.chromium.launch(**kwargs, args=_browser_launch_args())
        except Exception as exc:  # noqa: BLE001 - keep all browser fallback evidence.
            errors.append(f"{kwargs}: {type(exc).__name__}: {exc}")
    raise RuntimeError("; ".join(errors))


ISOLATED_BROWSER_MARKER = ROOT / "tmp" / "public_browser_sidecar.json"
LAST_BROWSER_LOCATION = "not-launched"


def _isolated_browser_endpoint(marker: Path | None = None) -> str | None:
    """Return the host-managed browser endpoint when the server provides one.

    The host reconciler (scripts/reconcile_public_browser.py) runs Chromium in
    its own container and memory ceiling, sharing the public-api network
    namespace so the sealed preview stays on 127.0.0.1. Other machines have no
    marker and keep launching a local browser.
    """
    if not sys.platform.startswith("linux"):
        return None
    try:
        payload = json.loads((marker or ISOLATED_BROWSER_MARKER).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    endpoint = str(payload.get("endpoint") or "") if isinstance(payload, dict) else ""
    return endpoint if re.fullmatch(r"ws://127\.0\.0\.1:\d{2,5}/", endpoint) else None


def _connect_isolated_browser(playwright: Any, endpoint: str, *, wait_seconds: float = 90.0,
                              sleep: Callable[[float], None] = time.sleep,
                              clock: Callable[[], float] = time.monotonic) -> Any:
    # A deployment recreates public-api; the reconciler then needs up to one
    # timer interval to rejoin the new network namespace.
    deadline = clock() + wait_seconds
    while True:
        try:
            return playwright.chromium.connect(endpoint, timeout=15000)
        except Exception:
            if clock() >= deadline:
                raise
        sleep(5)


def _public_industry_keys(rows: list[dict[str, Any]]) -> set[str]:
    keys = set()
    for row in rows:
        official = str(row.get("rs_group_key") or "").strip()
        key = official if official.startswith("industry:") and official[9:].strip() else str(row.get("group_key") or "").strip()
        if key:
            keys.add(key)
    return keys


def _verify_compact_scanner_filters(page: Any, base_url: str, rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Exercise the real filter UI without changing score parameters or data."""
    origin = base_url.rstrip("/") + "/"

    def current_url() -> str:
        # Sync Playwright only dispatches pending history events during API calls.
        # Poll the live browser, not page.url's cached value inside time.sleep.
        return str(page.evaluate("window.location.href"))

    def route_state() -> dict[str, list[str]]:
        return parse_qs(urlsplit(current_url()).query)

    def no_overflow() -> bool:
        return bool(page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"))

    page.goto(origin, wait_until="domcontentloaded")
    shell = page.locator(".scanner-public-control-shell")
    shell.get_by_role("button", name="검색 필터", exact=True).wait_for(state="visible")
    if shell.locator(".scanner-advanced-panel[open]").count():
        raise RuntimeError("scanner option lists must start collapsed")
    if shell.locator('button', has_text=re.compile("프리셋 저장|이 조건으로 검색하기")).count():
        raise RuntimeError("scanner gained an unrequested save or submit action")
    if shell.locator(".scanner-category-help, .pattern-help, .pattern-experimental").count():
        raise RuntimeError("scanner repeated instructional copy or experiment badge returned")
    def open_dialog(tab="조건"):
        dialog = page.get_by_role("dialog", name="검색 필터", exact=True)
        if not dialog.count():
            # This button only changes local dialog state. Observe that result
            # instead of waiting for unrelated scheduled frame navigation.
            shell.get_by_role("button", name="검색 필터", exact=True).click(no_wait_after=True)
        dialog.wait_for(state="visible")
        selected_tab = dialog.get_by_role("tab", name=tab, exact=True)
        if selected_tab.get_attribute("aria-selected") != "true":
            selected_tab.click(no_wait_after=True)
        _wait_for(lambda: selected_tab.get_attribute("aria-selected") == "true", detail="filter dialog tab selected")
        return dialog

    dialog = open_dialog("차트 모양")
    pattern_panel = dialog.locator(".classic-pattern-panel")
    pattern_panel.get_by_role("tab", name="패턴 구조", exact=True).click()
    assert pattern_panel.locator(".pattern-family-grid button svg").count() >= 5
    pattern_panel.get_by_role("tab", name="추세·위치", exact=True).click()
    assert pattern_panel.locator(".pattern-family-grid button svg").count() >= 4
    dialog.get_by_role("button", name="취소", exact=True).click()

    search = shell.locator("#scanner-search-input")
    assert not shell.locator(".scanner-category-filter-panel").count()
    dialog = open_dialog("테마·산업군")
    themes = dialog.get_by_role("region", name="테마 선택", exact=True)
    industry = dialog.get_by_role("region", name="산업군 선택", exact=True)
    dialog.get_by_role("button", name="테마", exact=True).click()
    themes.get_by_role("checkbox", name="반도체", exact=True).check()
    assert not route_state().get("q"), "category draft changed the URL before apply"
    dialog.get_by_role("button", name="검색에 적용", exact=True).click()
    _wait_for(lambda: route_state().get("q") == ["반도체"], detail="theme uses existing search")
    assert search.input_value() == "반도체"
    search.fill("005930")
    _wait_for(lambda: route_state().get("q") == ["005930"], detail="stock search replaces theme query")
    dialog = open_dialog("테마·산업군")
    dialog.get_by_role("button", name="테마", exact=True).click()
    assert themes.get_by_role("checkbox", name="반도체", exact=True).is_checked() is False
    dialog.get_by_role("button", name="취소", exact=True).click()
    search.fill("")
    _wait_for(lambda: "q" not in route_state(), detail="clear stock/theme query")
    dialog = open_dialog("테마·산업군")
    dialog.get_by_role("button", name="산업군", exact=True).click()
    # Bind this check to the release's stored identity, not a legacy category.
    industry_keys = _public_industry_keys(rows)
    official_key = next((key for key in sorted(industry_keys) if key.startswith("industry:")), None)
    if industry_keys:
        if official_key:
            dialog.get_by_role("searchbox", name="테마·산업군 찾기", exact=True).fill(official_key[9:].strip())
        choice = industry.get_by_role("checkbox", name=re.compile(r"^" + re.escape(official_key[9:].strip()) + r"\s*\d")) if official_key else industry.get_by_role("checkbox").first
        choice.check()
    dialog.get_by_role("button", name="검색에 적용", exact=True).click()
    if industry_keys:
        _wait_for(lambda: bool(route_state().get("industry")), detail="industry filter URL")
    selected_industry = route_state().get("industry", [])
    assert (len(selected_industry) == 1 and (selected_industry[0] in industry_keys or selected_industry[0] == "sector:other")) if industry_keys else not selected_industry
    if official_key:
        assert selected_industry == [official_key], "official industry choice lost its stored identity"

    second_official = next((key for key in sorted(industry_keys) if key.startswith("industry:") and key != official_key), None)
    if official_key and second_official:
        dialog = open_dialog("테마·산업군")
        dialog.get_by_role("button", name="산업군", exact=True).click()
        dialog.get_by_role("searchbox", name="테마·산업군 찾기", exact=True).fill(second_official[9:])
        industry.get_by_role("checkbox", name=re.compile(r"^" + re.escape(second_official[9:]) + r"\s*\d")).check()
        assert route_state().get("industry") == selected_industry, "industry draft applied early"
        dialog.get_by_role("button", name="검색에 적용", exact=True).click()
        _wait_for(lambda: set(route_state().get("industry", [])) == {official_key, second_official}, detail="multiple industries use OR selection")
        selected_industry = route_state()["industry"]

    before = current_url()
    dialog = open_dialog("조건")
    assert not dialog.locator(".condition-active-editor").count()
    dialog.get_by_role("button", name="현재가와 이평선 거리 설정", exact=True).click()
    editor = dialog.locator(".condition-active-editor")
    editor.get_by_role("spinbutton", name="기준값", exact=True).fill("99")
    assert current_url() == before, "staging changed the search URL"
    dialog.get_by_role("button", name="취소", exact=True).click()
    assert current_url() == before
    dialog = open_dialog("조건")
    assert not dialog.get_by_role("checkbox", name="현재가와 이평선 거리 선택", exact=True).is_checked()
    dialog.get_by_role("button", name="현재가와 이평선 거리 설정", exact=True).click()
    assert editor.get_by_role("spinbutton", name="기준값", exact=True).input_value() == "99"
    editor.get_by_role("combobox", name="수치 비교 조건", exact=True).select_option("between")
    editor.get_by_role("spinbutton", name="상한", exact=True).fill("98")
    assert not dialog.get_by_role("button", name="검색에 적용", exact=True).is_enabled()
    editor.get_by_role("spinbutton", name="상한", exact=True).fill("100")
    dialog.get_by_role("button", name="검색에 적용", exact=True).click()
    _wait_for(lambda: len(route_state().get("rule", [])) == 1, detail="apply staged range")
    manual_rules = set(route_state()["rule"])

    dialog = open_dialog("추천 조합")
    dialog.locator(".condition-choice-grid").get_by_role("button", name=re.compile("^상승 추세 눌림")).click()
    dialog.get_by_role("button", name="검색에 적용", exact=True).click()
    _wait_for(lambda: len(route_state().get("rule", [])) == 7, detail="preset preserves manual rule")
    preset_url = current_url()
    dialog = open_dialog("추천 조합")
    dialog.locator(".condition-choice-grid").get_by_role("button", name=re.compile("^정배열 상승")).click()
    dialog.get_by_role("button", name="검색에 적용", exact=True).click()
    _wait_for(lambda: "bullish_alignment" in current_url(), detail="add another quick preset")
    assert manual_rules.issubset(set(route_state()["rule"]))
    assert "trend_pullback" in current_url()
    assert len([rule for rule in route_state()["rule"] if rule.startswith("slope20:>:0:")]) == 1, "shared predicate was duplicated"
    dialog = open_dialog("추천 조합")
    dialog.locator(".condition-choice-grid").get_by_role("button", name=re.compile(r"^5일·20일 평균 거래량 비율 ≥ 1\.5배")).click()
    dialog.get_by_role("button", name="검색에 적용", exact=True).click()
    _wait_for(lambda: route_state().get("condition") == ["VOLUME_EXPANSION"], detail="quick trade choice")
    assert manual_rules.issubset(set(route_state()["rule"])) and "bullish_alignment" in current_url() and "trend_pullback" in current_url()
    dialog = open_dialog("추천 조합")
    assert dialog.locator(".condition-choice-grid").get_by_role("button", name=re.compile("^정배열 상승")).get_attribute("aria-pressed") == "true"
    dialog.locator(".condition-choice-grid").get_by_role("button", name=re.compile("^상승 추세 눌림")).click()
    dialog.get_by_role("button", name="검색에 적용", exact=True).click()
    _wait_for(lambda: "trend_pullback" not in current_url(), detail="remove only one recommendation")
    assert "bullish_alignment" in current_url() and route_state().get("condition") == ["VOLUME_EXPANSION"]
    assert any(rule.startswith("slope20:>:0:") for rule in route_state()["rule"]), "removing a preset removed a shared predicate"
    dialog = open_dialog("추천 조합")
    dialog.locator(".condition-choice-grid").get_by_role("button", name=re.compile("^정배열 상승")).click()
    dialog.get_by_role("button", name="검색에 적용", exact=True).click()
    _wait_for(lambda: "bullish_alignment" not in current_url(), detail="toggle recommendation off")
    assert route_state().get("condition") == ["VOLUME_EXPANSION"] and manual_rules.issubset(set(route_state()["rule"]))
    dialog = open_dialog("추천 조합")
    dialog.locator(".condition-choice-grid").get_by_role("button", name=re.compile("^정배열 상승")).click()
    dialog.get_by_role("button", name="검색에 적용", exact=True).click()
    _wait_for(lambda: "bullish_alignment" in current_url(), detail="toggle recommendation on again")

    dialog = open_dialog("테마·산업군")
    dialog.get_by_role("button", name="테마", exact=True).click()
    themes.get_by_role("checkbox", name="반도체", exact=True).check()
    dialog.get_by_role("button", name="검색에 적용", exact=True).click()
    _wait_for(lambda: route_state().get("q") == ["반도체"], detail="theme combined with independent filters")
    assert route_state().get("industry", []) == selected_industry and manual_rules.issubset(set(route_state().get("rule", [])))
    before_tab_switch = route_state()
    dialog = open_dialog("테마·산업군")
    dialog.get_by_role("tab", name="테마·산업군", exact=True).focus()
    page.keyboard.press("Home")
    assert dialog.get_by_role("tab", name="추천 조합", exact=True).get_attribute("aria-selected") == "true"
    page.keyboard.press("End")
    assert dialog.get_by_role("tab", name="테마·산업군", exact=True).get_attribute("aria-selected") == "true"
    dialog.get_by_role("button", name="전체 해제", exact=True).click()
    dialog.get_by_role("button", name="취소", exact=True).click()
    assert route_state() == before_tab_switch, "cancel changed applied conditions"

    saved_state = route_state()
    if route_state() != saved_state or not shell.locator(".scanner-selection-summary").is_visible():
        raise RuntimeError("closing filters hid or changed the applied selection")
    page.reload(wait_until="domcontentloaded")
    shell.get_by_role("button", name="검색 필터", exact=True).wait_for(state="visible")
    if page.get_by_role("dialog").count() or route_state() != saved_state:
        raise RuntimeError(f"restored URL reopened filters or lost rules: before={saved_state}, after={route_state()}, open={shell.locator('details[open]').count()}, themes={themes.is_visible()}")
    shell.locator(".scanner-chip-row").get_by_role("button", name=re.compile("추천 조합.*정배열 상승.*해제")).click()
    _wait_for(lambda: "bullish_alignment" not in current_url(), detail="remove quick selection chip")
    if not manual_rules.issubset(set(route_state().get("rule", []))):
        raise RuntimeError("removing a preset removed an independent condition")
    shell.locator(".scanner-chip-row").get_by_role("button", name=re.compile("테마: 반도체.*해제")).click()
    _wait_for(lambda: "q" not in route_state(), detail="remove combined stock/theme chip")
    if search.input_value():
        raise RuntimeError("removing the query chip left a stale theme selection")
    shell.get_by_role("button", name="초기화", exact=True).click()
    _wait_for(lambda: not route_state(), detail="reset scanner filters")

    # A manually selected chart condition survives removal of the bundle that also owns it.
    dialog = open_dialog("추천 조합")
    choices = dialog.locator(".condition-choice-grid")
    choices.get_by_role("button", name=re.compile(r"^20일 최고 종가·40일 상단 동시 근접\.")).click()
    choices.get_by_role("button", name=re.compile(r"^40일 상단 근접 또는 좁은 가격대\.")).click()
    dialog.get_by_role("button", name="검색에 적용", exact=True).click()
    page.reload(wait_until="domcontentloaded")
    dialog = open_dialog("추천 조합")
    assert choices.get_by_role("button", name=re.compile(r"^40일 상단 근접 또는 좁은 가격대\.")).get_attribute("aria-pressed") == "true"
    choices.get_by_role("button", name=re.compile(r"^20일 최고 종가·40일 상단 동시 근접\.")).click()
    dialog.get_by_role("button", name="검색에 적용", exact=True).click()
    _wait_for(lambda: "breakout_watch" not in current_url(), detail="remove preset while retaining manual box condition")
    assert route_state().get("condition") == ["BOX_TOP_NEAR"]
    # The detail link must retain the selected recommendation, not merely its label
    # in history state. Data-dependent empty results remain a valid scanner state.
    detail_links = page.locator('a[href*="/stocks/"]')
    if detail_links.count():
        detail_query = parse_qs(urlsplit(detail_links.first.get_attribute("href") or "").query)
        assert detail_query.get("condition") == ["BOX_TOP_NEAR"], "detail navigation lost the selected recommendation"
    shell.get_by_role("button", name="초기화", exact=True).click()
    _wait_for(lambda: not route_state(), detail="reset shared chart condition")

    dialog = open_dialog("추천 조합")
    choices.get_by_role("button", name=re.compile(r"^상승 추세 눌림\.")).click()
    composition = dialog.locator(".condition-composition").filter(has_text="상승 추세 눌림")
    composition.locator("summary").click()
    composition.get_by_role("button", name="현재가와 20일선 거리 +3% 이하", exact=True).click()
    dialog.locator(".condition-active-editor").get_by_role("spinbutton", name="기준값", exact=True).fill("4")
    dialog.get_by_role("button", name="검색에 적용", exact=True).click()
    _wait_for(lambda: any(rule.startswith("gap20:<=:4:") for rule in route_state().get("rule", [])), detail="edit a preset constituent")
    page.reload(wait_until="domcontentloaded")
    dialog = open_dialog("추천 조합")
    assert choices.get_by_role("button", name=re.compile(r"^상승 추세 눌림\.")).get_attribute("aria-pressed") == "true"
    assert any(rule.startswith("gap20:<=:4:") for rule in route_state()["rule"]), "reload rebuilt the original preset"
    dialog.get_by_role("button", name="취소", exact=True).click()
    shell.get_by_role("button", name="초기화", exact=True).click()
    _wait_for(lambda: not route_state(), detail="reset edited preset")

    # Every family shares the same staged editor and existing help presentation.
    editor_items = []
    dialog = open_dialog("조건")
    for tab in ("조건", "이벤트", "점수"):
        dialog.get_by_role("tab", name=tab, exact=True).click()
        labels = dialog.locator('.condition-item > button').all_text_contents()
        assert labels, tab
        for label in labels:
            item_button = dialog.get_by_role("button", name=label + " 설정", exact=True)
            assert item_button.get_attribute("aria-describedby"), "item help is not associated with its control"
            item_button.click()
            editor = dialog.locator(".condition-active-editor")
            editor.wait_for(state="visible")
            assert editor.locator("select,input").count(), (tab, label)
            help_button = editor.get_by_role("button", name="조건 설명", exact=True)
            assert help_button.is_visible(), "explicit condition help is missing"
            if editor.get_by_role("combobox", name="수치 비교 조건", exact=True).count():
                editor.get_by_role("combobox", name="수치 비교 조건", exact=True).select_option(">=")
            for control in editor.get_by_role("spinbutton").all():
                control.fill("10" if control.get_attribute("aria-label") == "선행 하락률" else "5")
            assert dialog.get_by_role("button", name="검색에 적용", exact=True).is_enabled(), (tab, label)
            assert not dialog.get_by_role("tooltip").filter(visible=True).count(), "editing a field opened unsolicited help"
            help_button.click()
            tooltip = dialog.get_by_role("tooltip")
            tooltip.wait_for(state="visible")
            assert len(tooltip.inner_text()) > 15
            editor_items.append({"tab": tab, "item": label})
            page.keyboard.press("Escape")
            dialog.get_by_role("checkbox", name=label + " 선택", exact=True).uncheck()
    assert not route_state(), "choosing/editing families applied before Apply"
    dialog.get_by_role("tab", name="조건", exact=True).click()
    dialog.get_by_role("button", name="현재가와 이평선 거리 설정", exact=True).click()
    dialog.get_by_role("button", name=re.compile("복제$")).click()
    editor.get_by_role("combobox", name="이평선", exact=True).select_option("60")
    dialog.get_by_role("button", name="검색에 적용", exact=True).click()
    _wait_for(lambda: len(route_state().get("rule", [])) == 2, detail="same family independent criteria")
    assert any(value.startswith("gap60:") for value in route_state()["rule"])
    assert any(value.startswith("gap20:") for value in route_state()["rule"])
    shell.get_by_role("button", name="초기화", exact=True).click()
    try:
        _wait_for(lambda: not route_state(), detail="reset staged criteria")
    except RuntimeError as exc:
        raise RuntimeError(f"{exc}; url={current_url()}; remaining={route_state()}") from exc

    checked_widths = []
    for width in (1440, 880, 390, 320):
        page.set_viewport_size({"width": width, "height": 1000 if width > 720 else 844})
        page.goto(preset_url, wait_until="domcontentloaded")
        shell.get_by_role("button", name="검색 필터", exact=True).wait_for(state="visible")
        if shell.locator(".scanner-advanced-panel[open]").count() or not no_overflow():
            raise RuntimeError(f"compact scanner overflow/auto-expansion at {width}px")
        dialog = open_dialog("테마·산업군")
        if not no_overflow() or not dialog.evaluate("el => el.scrollWidth <= el.clientWidth + 1"):
            raise RuntimeError(f"category dialog overflow at {width}px")
        dialog = open_dialog("조건")
        for tab, item in (("조건", "이평선 간격"), ("이벤트", "하락 후 반등"), ("점수", "거래 품질 점수")):
            dialog.get_by_role("tab", name=tab, exact=True).click()
            dialog.get_by_role("button", name=item + " 설정", exact=True).click()
            if not no_overflow() or not dialog.evaluate("el => el.scrollWidth <= el.clientWidth + 1"):
                raise RuntimeError(f"condition dialog overflow: {tab} at {width}px")
        dialog.get_by_role("button", name="취소", exact=True).click()
        checked_widths.append(width)

    page.set_viewport_size({"width": 1440, "height": 1000})
    page.goto(origin + "?pattern=EARLY_TURN", wait_until="domcontentloaded")
    dialog = open_dialog("추천 조합")
    dialog.locator(".condition-choice-grid").get_by_role("button", name=re.compile(r"^14일 변동폭\(ATR\) 3\.5% 이상")).click()
    assert dialog.locator(".condition-conflict").count(), "incompatible choices need a warning"
    dialog.get_by_role("button", name="검색에 적용", exact=True).click()
    _wait_for(lambda: route_state().get("condition") == ["VOLATILITY_EXPANSION"], detail="conflicting selection remains applied")
    assert route_state().get("pattern") == ["EARLY_TURN"]
    page.reload(wait_until="domcontentloaded")
    dialog = open_dialog("추천 조합")
    assert dialog.locator(".condition-choice-grid").get_by_role("button", name=re.compile(r"^14일 변동폭\(ATR\) 3\.5% 이상")).get_attribute("aria-pressed") == "true"
    dialog.get_by_role("button", name="취소", exact=True).click()
    page.goto(origin, wait_until="domcontentloaded")
    page.locator(".scanner-data-table tbody tr").first.wait_for(state="visible")
    return {"default_collapsed": True, "industry_selection_retained": True,
            "selected_industry": selected_industry[0] if selected_industry else None,
            "unified_quick_area": True, "stock_theme_shared_query": True, "category_escape_focus": True,
            "unified_category_panel": True, "category_tabs_preserve_filters": True,
            "category_keyboard_tabs": True, "closed_category_retains_both_values": True,
            "five_condition_tabs": True, "staged_apply_cancel": True, "invalid_range_blocked": True,
            "quick_multiselect_shared_rule_ownership": True, "conflicts_preserve_selection": True, "chip_removal_and_reset": True,
            "url_restore": True, "keyboard_tabs": True, "no_overflow_widths": checked_widths,
            "instruction_copy_removed": True, "pattern_drawings_retained": True,
            "compact_category_gap": True, "editor_items": editor_items,
            "same_family_independent_criteria": True, "help_inside_dialog": True}


def _open_central_anomaly_settings(page: Any) -> tuple[Any, Any]:
    page.get_by_role("button", name="기준 설정", exact=True).click()
    panel = page.locator("#public-parameter-settings-panel")
    panel.wait_for(state="visible")
    anomaly_group = panel.locator("details.public-parameter-group").filter(
        has=page.locator('input[aria-label="최대 감점"]'))
    if anomaly_group.get_attribute("open") is None:
        anomaly_group.locator(":scope > summary").click()
    max_penalty = anomaly_group.get_by_role("slider", name="최대 감점", exact=True)
    max_penalty.wait_for(state="visible")
    return panel, max_penalty


def _verify_central_anomaly_route_propagation(
    *,
    page: Any,
    base_url: str,
    checks: dict[str, Any],
) -> None:
    page.set_viewport_size({"width": 1440, "height": 1000})
    page.goto(urljoin(base_url.rstrip("/") + "/", "anomaly"), wait_until="domcontentloaded")
    if page.locator(".public-control-settings").count() != 0:
        raise RuntimeError("anomaly page still renders a page-level settings slot")

    table = page.locator(".anomaly-hub-table")
    table.wait_for(state="visible")
    labels = {"name": "종목", "riskScore": "위험점수·감점", "shortRatio": "당일 거래량 비중",
              "shortRatio5d": "5일 평균 비중", "shortRatio20d": "20일 평균 비중",
              "shortValue": "당일 거래대금", "shortValueRatio": "거래대금 비중",
              "shortValueMultiple": "40일 평균 대비", "loanChange": "대차잔고 5일 변화"}
    checked_sorts = []
    for key, label in labels.items():
        button = table.get_by_role("button", name=f"{label} 정렬", exact=True)
        for _ in range(2):
            button.click()
            page.wait_for_function("key => (new URLSearchParams(location.search).get('anomaly_sort') || 'riskScore') === key", arg=key)
            direction = page.evaluate("new URLSearchParams(location.search).get('anomaly_dir') || 'desc'")
            checked_sorts.append(f"{key}:{direction}")
    query = page.url.split("?", 1)[-1]
    page.reload(wait_until="domcontentloaded")
    table.wait_for(state="visible")
    if page.url.split("?", 1)[-1] != query:
        raise RuntimeError("anomaly sort did not survive reload")
    shell = page.locator(".anomaly-hub-table-shell")
    shell.evaluate("element => { element.scrollLeft = element.scrollWidth; }")
    fixed_cells = table.locator("tbody tr").first.locator(".is-sticky-stock, .is-sticky-score")
    if any(fixed_cells.nth(i).evaluate("element => getComputedStyle(element).position") != "sticky"
           for i in range(fixed_cells.count())):
        raise RuntimeError("anomaly stock/score columns are not pinned")
    shell.evaluate("element => { element.scrollLeft = 0; }")
    page.set_viewport_size({"width": 390, "height": 844})
    mobile_select = page.get_by_role("combobox", name="공매도 정렬 기준")
    for key in labels:
        mobile_select.select_option(key)
        page.wait_for_function("key => (new URLSearchParams(location.search).get('anomaly_sort') || 'riskScore') === key", arg=key)
    if page.evaluate("document.documentElement.scrollWidth > window.innerWidth + 1"):
        raise RuntimeError("anomaly table creates mobile page-level overflow")
    page.set_viewport_size({"width": 1440, "height": 1000})
    checks["anomaly_metric_labels"] = {
        "separate_columns": list(labels.values()),
        "desktop_sorts": checked_sorts,
        "mobile_sort_options": list(labels),
        "url_reload_preserved": True,
    }
    # A zero-risk row correctly remains zero when the cap changes. Use the
    # positive-risk end of the same verified table for this consumer check.
    table.get_by_role("button", name="위험점수·감점 정렬", exact=True).click()

    page.evaluate(
        """() => {
          window.__kstockPublicParameterEventCount = 0;
          window.addEventListener("kiwom:public-parameter-settings-change", () => {
            window.__kstockPublicParameterEventCount += 1;
          });
        }"""
    )
    panel, max_penalty = _open_central_anomaly_settings(page)
    anomaly_group = panel.locator("details.public-parameter-group").filter(
        has=page.locator('input[aria-label="최대 감점"]'))
    editable_slider_count = anomaly_group.locator('input[type="range"]').count()
    if editable_slider_count != 1:
        raise RuntimeError(
            f"central short-sale settings must expose only max penalty: {editable_slider_count}"
        )
    if ("이 브라우저의 사용자 점수에만 적용됩니다" not in panel.inner_text()
        or "서버 추천·실매매는 바뀌지 않습니다" not in panel.inner_text()):
        raise RuntimeError(
            "central short-sale settings do not explain the research-only boundary"
        )
    observed_penalties = page.locator(
        ".anomaly-hub-table tbody td.is-emphasis:not(.is-unavailable)"
    )
    positive_penalty_cell = next((observed_penalties.nth(index)
        for index in range(observed_penalties.count())
        if _number_from_text(observed_penalties.nth(index).locator("strong").inner_text()) > 0), None)
    penalty_before = positive_penalty_cell.inner_text() if positive_penalty_cell is not None else ""
    current_value = float(max_penalty.input_value())
    changed_value = 0.0 if current_value > 0.01 else 10.0
    _set_range(max_penalty, changed_value)
    if page.evaluate("() => window.__kstockPublicParameterEventCount || 0") != 0:
        raise RuntimeError("draft penalty change was applied before Apply")
    panel.get_by_role("button", name="적용", exact=True).click()
    event_count = _wait_for(
        lambda: (
            count
            if (count := int(page.evaluate(
                "() => window.__kstockPublicParameterEventCount || 0"
            ))) > 0
            else None
        ),
        detail="central public-parameter change event",
    )
    penalty_after = ""
    if penalty_before:
        penalty_after = _wait_for(
            lambda: (
                text
                if (text := positive_penalty_cell.inner_text()) != penalty_before
                else None
            ),
            detail="anomaly screen recalculated penalty output",
        )
    preserved_routes: dict[str, float] = {}
    for route in ("rs", "", "anomaly"):
        page.goto(urljoin(base_url.rstrip("/") + "/", route), wait_until="domcontentloaded")
        panel, route_control = _open_central_anomaly_settings(page)
        route_value = float(route_control.input_value())
        if abs(route_value - changed_value) > 0.01:
            route_label = f"/{route}" if route else "/"
            raise RuntimeError(
                "central anomaly setting was not preserved across routes: "
                f"route={route_label} expected={changed_value} actual={route_value}"
            )
        preserved_routes[f"/{route}" if route else "/"] = route_value
        panel.get_by_role("button", name="닫기", exact=True).click()

    panel, reset_control = _open_central_anomaly_settings(page)
    panel.get_by_role("button", name="기본값 복원", exact=True).click()
    _wait_for(
        lambda: abs(float(reset_control.input_value()) - changed_value) > 0.01,
        detail="central anomaly default reset",
    )
    panel.get_by_role("button", name="적용", exact=True).click()
    checks["central_anomaly_settings"] = {
        "changed_max_penalty": changed_value,
        "change_event_count": event_count,
        "penalty_before": penalty_before,
        "penalty_after": penalty_after,
        "preserved_routes": preserved_routes,
        "page_level_settings": 0,
    }


def _verify_ui_fast_surfaces(
    *,
    page: Any,
    base_url: str,
    data_root: Path,
    rows: list[dict[str, Any]],
    checks: dict[str, Any],
) -> None:
    stock, chart = _choose_chart_fixture(data_root, rows)
    code = str(stock["code"])
    candles = [item for item in chart.get("candles", []) if isinstance(item, dict)][-120:]
    selectable: list[tuple[int, dict[str, Any], bool]] = []
    for index, candle in enumerate(candles):
        open_value = _finite(candle.get("open"))
        close_value = _finite(candle.get("close"))
        if index > 0 and open_value is not None and close_value is not None:
            selectable.append((index, candle, close_value >= open_value))
    rising = next((item for item in selectable if item[2]), None)
    falling = next((item for item in selectable if not item[2]), None)
    if rising is None or falling is None:
        raise RuntimeError("chart fixture does not expose both candle directions in the active window")

    page.goto(urljoin(base_url.rstrip("/") + "/", f"stocks/{code}"), wait_until="domcontentloaded")
    page.locator(".chart-stage.rich-chart").wait_for(state="visible")

    def candle_button(candle: dict[str, Any]) -> Any:
        return page.get_by_role("button", name=f"{_chart_date_label(candle.get('date'))} 가격 선택")

    def assert_detail_matches(index: int, candle: dict[str, Any]) -> str:
        detail.wait_for(state="visible")
        detail_text = detail.inner_text()
        expected_tokens = [
            _chart_date_label(candle.get("date")),
            "시가",
            _chart_number(candle.get("open")),
            "종가",
            _chart_number(candle.get("close")),
            "고가",
            _chart_number(candle.get("high")),
            "저가",
            _chart_number(candle.get("low")),
            "전일 종가",
            _chart_number(candles[index - 1].get("close")),
            "전일 대비",
            _chart_signed_pct(candle.get("close"), candles[index - 1].get("close")),
            "시가 대비",
            _chart_signed_pct(candle.get("close"), candle.get("open")),
            "거래량",
            _chart_number(candle.get("volume")),
        ]
        missing = [token for token in expected_tokens if token not in detail_text]
        if missing:
            raise RuntimeError(f"selected candle detail is missing fixture values: {missing}")
        return detail_text

    rising_button = candle_button(rising[1])
    rising_button.click()
    detail = page.locator('.chart-selected-candle[aria-label="선택한 캔들 상세정보"]')
    rising_detail_text = assert_detail_matches(rising[0], rising[1])

    rising_style = page.locator(".candle-body.candle-up").first.evaluate(
        "element => ({ fill: getComputedStyle(element).fill, stroke: getComputedStyle(element).stroke })"
    )
    falling_style = page.locator(".candle-body.candle-down").first.evaluate(
        "element => ({ fill: getComputedStyle(element).fill, stroke: getComputedStyle(element).stroke })"
    )
    rising_volume_style = page.locator(".volume-bar.candle-up").first.evaluate(
        "element => ({ fill: getComputedStyle(element).fill, stroke: getComputedStyle(element).stroke })"
    )
    falling_volume_style = page.locator(".volume-bar.candle-down").first.evaluate(
        "element => ({ fill: getComputedStyle(element).fill, stroke: getComputedStyle(element).stroke })"
    )
    if "217, 75, 75" not in rising_style["fill"] or "53, 111, 212" not in falling_style["fill"]:
        raise RuntimeError(f"Korean candle colors are incorrect: up={rising_style} down={falling_style}")
    if "217, 75, 75" not in rising_volume_style["fill"] or "53, 111, 212" not in falling_volume_style["fill"]:
        raise RuntimeError("volume colors do not match candle direction")

    falling_button = candle_button(falling[1])
    falling_button.click()
    falling_detail_text = assert_detail_matches(falling[0], falling[1])
    if _chart_date_label(rising[1].get("date")) in falling_detail_text:
        raise RuntimeError("selecting another candle did not replace the open detail")
    detail.get_by_role("button", name="일봉 정보 닫기", exact=True).click()
    if detail.count() != 0:
        raise RuntimeError("candle detail close button did not close the detail")

    rising_button.click()
    detail.wait_for(state="visible")
    stage = page.locator(".chart-stage.rich-chart")
    stage_box = stage.bounding_box()
    if not stage_box:
        raise RuntimeError("chart stage has no rendered bounds")
    stage.click(position={"x": 4, "y": stage_box["height"] * 0.5})
    if detail.count() != 0:
        raise RuntimeError("chart background click did not close selected candle detail")

    rising_button.click()
    assert_detail_matches(rising[0], rising[1])
    rising_button.click()
    if detail.count() != 0:
        raise RuntimeError("selecting the same candle did not close its detail")
    falling_button.click()
    detail.wait_for(state="visible")
    page.keyboard.press("Escape")
    if detail.count() != 0:
        raise RuntimeError("Escape did not close selected candle detail")

    rising_button.focus()
    page.keyboard.press("Enter")
    assert_detail_matches(rising[0], rising[1])
    page.keyboard.press("Escape")
    falling_button.focus()
    page.keyboard.press("Space")
    assert_detail_matches(falling[0], falling[1])
    page.keyboard.press("Escape")

    box = stage.bounding_box()
    if not box:
        raise RuntimeError("chart stage has no rendered bounds")
    page.mouse.move(box["x"] + box["width"] * 0.7, box["y"] + box["height"] * 0.5)
    page.mouse.down()
    page.mouse.move(box["x"] + box["width"] * 0.45, box["y"] + box["height"] * 0.5, steps=4)
    page.mouse.up()
    if detail.count() != 0:
        raise RuntimeError("chart drag incorrectly selected a candle")

    page.set_viewport_size({"width": 390, "height": 844})
    page.reload(wait_until="domcontentloaded")
    page.locator(".candle-selectable").first.wait_for(state="visible")
    visible_labels = set(page.locator(".candle-selectable").evaluate_all(
        "nodes => nodes.map(node => node.getAttribute('aria-label'))"))
    mobile_selectable = [item for item in selectable
                         if f"{_chart_date_label(item[1].get('date'))} 가격 선택" in visible_labels]
    mobile_rising = next(item for item in mobile_selectable if item[2])
    mobile_falling = next(item for item in mobile_selectable if not item[2])
    mobile_rising_button = candle_button(mobile_rising[1])
    mobile_falling_button = candle_button(mobile_falling[1])
    mobile_rising_button.click()
    mobile_rising_detail = assert_detail_matches(mobile_rising[0], mobile_rising[1])
    mobile_falling_button.click()
    mobile_falling_detail = assert_detail_matches(mobile_falling[0], mobile_falling[1])
    mobile_up_fill = page.locator(".candle-body.candle-up").first.evaluate(
        "element => getComputedStyle(element).fill"
    )
    mobile_down_fill = page.locator(".candle-body.candle-down").first.evaluate(
        "element => getComputedStyle(element).fill"
    )
    if "217, 75, 75" not in mobile_up_fill or "53, 111, 212" not in mobile_down_fill:
        raise RuntimeError("mobile candle direction colors are incorrect")
    detail.get_by_role("button", name="일봉 정보 닫기", exact=True).click()
    mobile_stage = page.locator(".chart-stage.rich-chart")
    mobile_box = mobile_stage.bounding_box()
    if not mobile_box:
        raise RuntimeError("mobile chart stage has no rendered bounds")
    page.mouse.move(mobile_box["x"] + mobile_box["width"] * 0.7, mobile_box["y"] + mobile_box["height"] * 0.5)
    page.mouse.down()
    page.mouse.move(mobile_box["x"] + mobile_box["width"] * 0.45, mobile_box["y"] + mobile_box["height"] * 0.5, steps=4)
    page.mouse.up()
    if detail.count() != 0:
        raise RuntimeError("mobile chart drag incorrectly selected a candle")
    overflow = page.evaluate("() => document.documentElement.scrollWidth > window.innerWidth")
    if overflow:
        raise RuntimeError("stock chart creates page-level horizontal overflow at 390px")
    _verify_mobile_score_visibility(page, checks)
    checks["stock_chart_interaction"] = {
        "code": code,
        "date": rising[1].get("date"),
        "desktop_and_mobile": True,
        "up_color": rising_style["fill"],
        "down_color": falling_style["fill"],
        "different_candle_replaced_detail": _chart_date_label(falling[1].get("date")),
        "close_button": True,
        "background_close": True,
        "fixture_detail": rising_detail_text,
        "mobile_rising_detail": mobile_rising_detail,
        "mobile_falling_detail": mobile_falling_detail,
        "keyboard_enter_space": True,
        "drag_guard": True,
    }

    page.set_viewport_size({"width": 1440, "height": 1000})
    page.goto(urljoin(base_url.rstrip("/") + "/", "rs"), wait_until="domcontentloaded")
    rs_table = page.locator(".rs-table").first
    rs_table.wait_for(state="visible")
    rs_text = rs_table.locator("thead").inner_text()
    labels = {"name": "종목", "industry": "업종", "leader": "선행주",
              "lag": "시차", "status": "현재 단계", "score": "관계점수"}
    for label in labels.values():
        if label not in rs_text:
            raise RuntimeError(f"RS table is missing explicit leader-relative label: {label}")
    checked_sorts = []
    for key, label in labels.items():
        header = rs_table.get_by_role("button", name=f"{label} 정렬", exact=True)
        for _ in range(2):
            header.click()
            page.wait_for_function("key => new URLSearchParams(location.search).get('sort') === key", arg=key)
            direction = page.evaluate("new URLSearchParams(location.search).get('dir')")
            # Validate the rendered values, not just the query-string change.
            ordered = rs_table.evaluate("""(table, spec) => {
              const {index, key, direction} = spec;
              const values = [...table.tBodies[0].rows].map(row => {
                const cell = row.cells[index];
                const text = (key === 'name' ? cell.querySelector('a')?.textContent : cell.textContent)?.trim() || '';
                if (key === 'score') return text === '—' ? null : Number(text);
                if (key === 'lag') return text === '기준주' ? -1 : text === '—' ? null : Number(text.replace(/[^0-9]/g, ''));
                if (key === 'status') return ['선행주', '후행 대기', '후행 반응 시작', '후행 반응 완료', '관계 이탈', '관계 미확인', '표본 부족'].indexOf(text);
                return text;
              });
              return values.every((value, i) => {
                if (!i) return true;
                const prior = values[i-1];
                if (value === null) return true;
                if (prior === null) return false;
                const delta = typeof value === 'number' ? prior-value : prior.localeCompare(value, 'ko');
                return direction === 'asc' ? delta <= 0 : delta >= 0;
              });
            }""", {"index": header.evaluate("button => button.closest('th').cellIndex"),
                    "key": key, "direction": direction})
            if not ordered:
                raise RuntimeError(f"relationship table rendered order mismatch: {key}/{direction}")
            checked_sorts.append(f"{key}:{direction}")
    expected_query = page.url.split("?", 1)[-1]
    page.reload(wait_until="domcontentloaded")
    rs_table.wait_for(state="visible")
    if page.url.split("?", 1)[-1] != expected_query:
        raise RuntimeError("relationship table sort did not survive reload")
    page.set_viewport_size({"width": 390, "height": 844})
    mobile = page.locator('[data-screen="lead-lag-mobile"]')
    mobile.wait_for(state="visible")
    sort_control = page.get_by_role("combobox", name="선행·후행 정렬 기준")
    for key in labels:
        sort_control.select_option(key)
        page.wait_for_function("key => new URLSearchParams(location.search).get('sort') === key", arg=key)
    page.get_by_role("button", name="내림차순", exact=True).click()
    if page.evaluate("document.documentElement.scrollWidth > window.innerWidth + 1"):
        raise RuntimeError("relationship table creates mobile page-level overflow")
    if page.locator(".public-control-settings").count() != 0:
        raise RuntimeError("RS page still renders a page-level settings slot")
    checks["rs_leader_copy"] = {
        "headers": rs_text.splitlines(),
        "desktop_sorts": checked_sorts,
        "mobile_sort_options": list(labels),
        "url_reload_preserved": True,
        "model": "industry-lead-lag-daily-role-max-v1",
    }


def _verify_component_sort(page: Any, field: str, label: str, order: str) -> None:
    # Rows appear before the saved comparison index. Wait within the existing
    # page timeout for both the requested direction and its numeric cells; a
    # second click must not accidentally inspect the preceding direction.
    snapshot = page.wait_for_function(
        r"""({field, label, order}) => {
            const params = new URL(location.href).searchParams;
            if (params.get('sort') !== field || (params.get('order') || 'desc') !== order) return false;
            const texts = Array.from(document.querySelectorAll('.scanner-data-table td[data-label]'))
                .filter(cell => cell.dataset.label === label)
                .map(cell => cell.querySelector('strong')?.textContent || '');
            return texts.some(text => /[-+]?\d+(?:\.\d+)?/.test(text)) ? texts : false;
        }""",
        arg={"field": field, "label": label, "order": order},
    )
    try:
        texts = snapshot.json_value()
    finally:
        snapshot.dispose()
    values = [_number_from_text(text) for text in texts if NUMBER_PATTERN.search(text)]
    if any(NUMBER_PATTERN.search(text) for text in texts[len(values):]):
        raise RuntimeError(f"unavailable {label} scores mixed into numeric sort")
    if values != sorted(values, reverse=order == "desc"):
        raise RuntimeError(f"visible {label} scores disagree with header sort ({order})")


def _verify_four_factor_parity(page: Any, base_url: str, rows: list[dict[str, Any]], checks: dict[str, Any], data_root: Path) -> None:
    comparisons = _load_object(data_root / "chart-analysis.json")["rows"]
    eligible = [row for row in rows if row.get("atr_definition") == "wilder_true_range_14_v1"
                and row.get("score_model_version") in {"candidate-four-factor-v1", "candidate-four-factor-v2"}
                and comparisons.get(row["code"], {}).get("comparison", {}).get("status") == "ok"
                and all(_finite(comparisons[row["code"]]["comparison"].get(key)) is not None for key in ("chartScore", "trendScore"))
                and all(_finite(row.get(key)) is not None for key in (
                    "lead_lag_score", "chart_type_score", "trend_structure_score", "quality_score", "vol_ratio"))]
    if not eligible:
        raise RuntimeError("four-factor parity check needs a fresh versioned-ATR public fixture")
    fixture = max(eligible, key=lambda row: float(row["lead_lag_score"]))
    code = str(fixture["code"])
    comparison = comparisons[code]["comparison"]
    page.goto(base_url.rstrip("/") + "/?" + urlencode({"q": code}), wait_until="domcontentloaded")
    table_row = page.locator(".scanner-data-table tbody tr", has_text=code).first
    table_row.wait_for(state="visible")
    quality = table_row.locator('td[data-label="거래 품질"] strong').first
    trend = table_row.locator('td[data-label="추세·가격 위치"] strong').first
    trend.filter(has_text=NUMBER_PATTERN).wait_for(state="visible")
    chart = table_row.locator('td[data-label="차트 점수"] strong').first
    if abs(_number_from_text(chart.inner_text()) - float(comparison["chartScore"])) > 0.11:
        raise RuntimeError("scanner chart column differs from saved comparison score")
    initial_quality = _number_from_text(quality.inner_text())
    initial_total = _number_from_text(table_row.locator(".table-emphasis").inner_text())
    if abs(_number_from_text(trend.inner_text()) - float(comparison["trendScore"])) > 0.11:
        raise RuntimeError("scanner trend column does not show its independent component")
    page.get_by_role("button", name="기준 설정", exact=True).click()
    if page.get_by_text("차트 유형 점수표", exact=True).count() or page.get_by_role("combobox", name="차트·추세 계산 기준").count():
        raise RuntimeError("retired chart score controls remain in the public settings")
    panel = page.locator("#public-parameter-settings-panel")
    for label in ("차트 점수", "추세·가격 위치", "선행·후행", "거래 품질"):
        panel.get_by_role("slider", name=label, exact=True).wait_for(state="visible")
    weights = panel.locator(".public-parameter-main-weights input[type=range]")
    if abs(sum(float(value) for value in weights.evaluate_all("els => els.map(el => el.value)")) - 100) > 0.2:
        raise RuntimeError("outer weights do not sum to 100")
    fixed = panel.locator("details.public-parameter-group").filter(has=page.get_by_text("점수를 계산하는 기준", exact=True))
    if fixed.locator("input, select").count() or fixed.get_attribute("open") is not None:
        raise RuntimeError("fixed calculation criteria must start folded and read-only")
    _set_range(page.locator('input[aria-label="선행·후행"]'), 100)
    if abs(_number_from_text(table_row.locator(".table-emphasis").inner_text()) - initial_total) > 0.11:
        raise RuntimeError("draft outer weights changed the score before Apply")
    panel.get_by_role("button", name="적용", exact=True).click()
    page.locator(".scanner-data-table thead").filter(has_text="사용자 점수").wait_for(state="visible")
    custom_total = _number_from_text(table_row.locator(".table-emphasis").inner_text())
    if abs(_number_from_text(quality.inner_text()) - initial_quality) > 0.11:
        raise RuntimeError("changing only outer weight changed the quality component")
    table_row.get_by_role("link", name="상세", exact=True).click()
    page.get_by_role("tab", name="종목정보", exact=True).click()
    rail = page.locator(".stock-full-chart-section-score")
    rail.wait_for(state="visible")
    rail.filter(has_text="사용자 점수").wait_for(state="visible")
    rail.locator(".stock-full-chart-score-value").filter(has_text=NUMBER_PATTERN).wait_for(state="visible")
    detail_total = _number_from_text(rail.locator(".stock-full-chart-score-value").inner_text())
    if abs(detail_total - custom_total) > 0.11:
        raise RuntimeError("detail and scanner use different effective totals")
    for label, expected in (("차트 점수", comparison["chartScore"]),
                            ("추세·가격 위치", comparison["trendScore"]),
                            ("거래 품질", initial_quality)):
        item = rail.locator("dl > div").filter(has=page.locator("dt", has_text=label)).first
        actual = _number_from_text(item.locator("dd").inner_text())
        if abs(actual - float(expected)) > 0.11:
            raise RuntimeError(f"detail component differs: {label}")
    if abs(custom_total - initial_total) > 0.2:
        threshold = (custom_total + initial_total) / 2
        operator = ">=" if custom_total > initial_total else "<="
        page.goto(base_url.rstrip("/") + "/?" + urlencode({
            "q": code, "rule": f"total_score:{operator}:{threshold}",
        }), wait_until="domcontentloaded")
        page.locator(".scanner-data-table tbody tr", has_text=code).first.wait_for(state="visible")
    page.goto(base_url.rstrip("/") + "/", wait_until="domcontentloaded")
    page.locator(".scanner-data-table tbody tr").first.wait_for(state="visible")
    component_sorts = {}
    for field, label in (("chart_type_score", "차트 점수"), ("trend_structure_score", "추세·가격 위치")):
        header = page.locator(".scanner-data-table thead button", has_text=label)
        component_sorts[field] = []
        for order in ("desc", "asc"):
            header.click()
            _verify_component_sort(page, field, label, order)
            component_sorts[field].append(order)
        page.reload(wait_until="domcontentloaded")
        _verify_component_sort(page, field, label, "asc")
    page.get_by_role("button", name="기준 설정", exact=True).click()
    page.get_by_role("button", name="기본값 복원", exact=True).click()
    page.locator("#public-parameter-settings-panel").get_by_role("button", name="적용", exact=True).click()
    checks["four_factor_surface_parity"] = {
        "code": code, "quality_unchanged": initial_quality,
        "scanner_custom_total": custom_total, "detail_custom_total": detail_total,
        "detail_separate_type_trend": True, "effective_total_filter": True,
        "component_sorts": component_sorts, "component_url_reload": True, "chart_column_matches_saved": True,
    }


def _verify_mobile_score_visibility(page: Any, checks: dict[str, Any]) -> None:
    # Mobile starts with the chart unobstructed; panel tabs are inside the
    # closed drawer. Open it using the same visible action as the user.
    info_button = page.get_by_role("button", name="종목정보", exact=True)
    info_button.click()
    drawer = page.get_by_role("dialog", name="종목정보와 차트분석 및 검색결과", exact=True)
    drawer.wait_for(state="visible")
    page.get_by_role("tab", name="종목정보", exact=True).click()
    score = page.locator(".stock-full-chart-section-score")
    score.wait_for(state="visible")
    layout = page.evaluate("""() => {
        const body = document.querySelector('.stock-full-chart-rail-body').getBoundingClientRect();
        const score = document.querySelector('.stock-full-chart-section-score').getBoundingClientRect();
        const ad = document.querySelector('.chart-rail-ad')?.getBoundingClientRect();
        return {bodyHeight: body.height, scoreHeight: score.height,
            adOverlapsBody: Boolean(ad && ad.height > 0 && ad.bottom > body.top + 1 && ad.top < body.bottom - 1)};
    }""")
    # A bounded mobile drawer scrolls. Require readable, unobscured factors
    # instead of forcing the entire score section into one viewport.
    if layout["bodyHeight"] <= 0 or layout["adOverlapsBody"]:
        raise RuntimeError(f"mobile detail score is compressed or covered by the ad: {layout}")
    labels = ("선행·후행", "차트 점수", "추세·가격 위치", "거래 품질")
    for label in labels:
        item = score.locator("dt", has_text=label).first
        item.evaluate("element => element.scrollIntoView({block: 'center', behavior: 'instant'})")
        _wait_for(lambda: item.evaluate("""element => {
            const r = element.getBoundingClientRect();
            const hit = document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2);
            return Boolean(hit && (element.contains(hit) || hit.contains(element)));
        }"""), detail=f"mobile detail factor exposed after scroll: {label}")
    page.keyboard.press("Escape")
    drawer.wait_for(state="hidden")
    if not info_button.evaluate("element => element === document.activeElement"):
        raise RuntimeError("mobile detail drawer did not return focus to its trigger")
    checks["mobile_four_factor_visibility"] = {
        "labels": list(labels), "ad_overlap": False,
        "drawer_open_close": True, "trigger_focus_restored": True,
    }


def _observe_ad_layout(page: Any, expected: list) -> dict[str, Any]:
    # Read the parent DOM once. Locator.bounding_box() can wait on an iframe's
    # execution context even when its outer element is already visible.
    observed = page.evaluate("""() => {
        const boxes = selector => [...document.querySelectorAll(selector)].map(el => {
            const r = el.getBoundingClientRect();
            return {x: r.x, width: r.width, height: r.height};
        });
        return {
            usable: document.documentElement.clientWidth,
            units: [...document.querySelectorAll('ins.kakao_ad_area')].map(el =>
                ['data-ad-unit', 'data-ad-width', 'data-ad-height'].map(key => el.getAttribute(key))),
            frame: boxes('.public-chart-ad-frame')
        };
    }""")
    warnings = []
    if observed["units"] != expected:
        warnings.append("ad unit selection differs from expected device layout")
    for kind, dimensions in (
        ("frame", (int(expected[0][1]), int(expected[0][2])) if expected else None),
    ):
        boxes = observed[kind]
        if len(boxes) != int(dimensions is not None):
            warnings.append(f"{kind}: optional ad count differs")
        if dimensions:
            for box in boxes:
                if (abs(box["width"] - dimensions[0]) > 4
                        or abs(box["height"] - dimensions[1]) > 4
                        or box["x"] < -4
                        or box["x"] + box["width"] > observed["usable"] + 4):
                    warnings.append(f"{kind}: optional ad geometry differs")
    return {"observed": observed, "warnings": warnings}


def _ad_probe_step(page: Any, deadline: float, action: Callable, *args: Any, **kwargs: Any) -> Any:
    from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise PlaywrightTimeoutError("optional ad matrix exhausted the shared browser-check time budget")
    page.set_default_timeout(max(1, min(20_000, int(remaining * 1000))))
    if "timeout" in kwargs:
        kwargs["timeout"] = max(1, min(kwargs["timeout"], int(remaining * 1000)))
    return action(*args, **kwargs)


def _verify_adfit_devices(browser: Any, base_url: str, code: str, *, timeout_ms: int = 20_000) -> dict[str, Any]:
    """Exercise real React selection without requesting paid ad impressions."""
    desktop = ["DAN-Uv3alcRAev4IbHur", "728", "90"]
    rail = ["DAN-nAlLQwAbcgXEhRnk", "160", "600"]
    mobile = ["DAN-BSqyibr7MQgFxk0p", "320", "50"]
    profiles = [
        ("pc", "Mozilla/5.0 (Windows NT 10.0; Win64; x64)", "Win32", 0, False),
        ("touch-pc", "Mozilla/5.0 (Windows NT 10.0; Win64; x64)", "Win32", 10, False),
        ("android-tablet", "Mozilla/5.0 (Linux; Android 14; Tablet) AppleWebKit/537.36", "Linux armv8l", 5, True),
        ("ipad-desktop-ua", "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15) AppleWebKit/605.1.15", "MacIntel", 5, True),
        ("iphone", "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X)", "iPhone", 5, True),
    ]
    results = {}
    deadline = time.monotonic() + timeout_ms / 1000
    for name, ua, platform, touch, is_mobile in profiles:
        context = browser.new_context(viewport={"width": 1440, "height": 1000}, user_agent=ua)
        context.add_init_script("""Object.defineProperties(navigator, {
            platform: {value: %s}, maxTouchPoints: {value: %s},
            userAgentData: {value: {mobile: false}}
        });""" % (json.dumps(platform), touch))
        context.route("**/kas/static/ba.min.js", lambda route: route.fulfill(
            status=200, content_type="application/javascript", body="/* AdFit QA: no network ads */"))
        page = context.new_page()
        page.set_default_timeout(20_000)
        def step(action: Callable, *args: Any, **kwargs: Any) -> Any:
            return _ad_probe_step(page, deadline, action, *args, **kwargs)
        records = []
        try:
            for path in ("/", f"/stocks/{code}"):
                step(page.goto, base_url.rstrip("/") + path, wait_until="domcontentloaded")
                step(page.locator(".chart-stock-legend" if path != "/" else "#scanner-search-input").wait_for, state="attached")
                for width in (1280, 1024, 1023, 390, 320, 319, 1280):
                    entering_sheet = page.viewport_size["width"] > 900 and width <= 900
                    step(page.set_viewport_size, {"width": width, "height": 1000})
                    if path != "/":
                        if entering_sheet:
                            # React closes the rail when the responsive sheet activates.
                            # Wait for that transition before deciding whether to reopen it.
                            step(page.wait_for_function, "() => document.querySelector('.stock-full-chart-rail')?.classList.contains('is-collapsed')")
                        trigger = page.get_by_role("button", name="종목정보" if width <= 900 else "정보 패널 열기", exact=True)
                        if step(trigger.get_attribute, "aria-expanded") != "true":
                            step(trigger.click)
                    expected = ([mobile] if width >= 320 else []) if is_mobile else (
                        [rail] if path == "/" and width >= 1024 else [desktop] if width >= 728 else [])
                    # ResizeObserver and React commit the selection asynchronously.
                    step(page.wait_for_function, """expected => {
                        const units = [...document.querySelectorAll('ins.kakao_ad_area')].map(el =>
                            ['data-ad-unit', 'data-ad-width', 'data-ad-height'].map(key => el.getAttribute(key)));
                        return JSON.stringify(units) === JSON.stringify(expected);
                    }""", arg=expected)
                    records.append({"path": path, "width": width, "units": expected,
                                    **step(_observe_ad_layout, page, expected)})
                # No-fill reclaims the actual layout space for either device bucket.
                if step(page.locator("ins.kakao_ad_area").count):
                    step(page.evaluate, """() => { const el = document.querySelector('ins.kakao_ad_area');
                        window.__qaAdContainer = el.closest('aside');
                        window[el.getAttribute('data-ad-onfail')](el); }""")
                    from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
                    try:
                        step(page.wait_for_function, "() => window.__qaAdContainer.getBoundingClientRect().height <= 4", timeout=2000)
                    except PlaywrightTimeoutError:
                        records[-1]["warnings"].append("optional no-fill ad space was not reclaimed within its bounded observation")
            results[name] = records
        finally:
            context.close()
    return results


def verify_readability_changelog(page: Any, base_url: str, evidence_dir: Path | None = None) -> list[dict[str, Any]]:
    from playwright.sync_api import expect
    results = []
    for width in (1440, 390):
        page.set_viewport_size({"width": width, "height": 1000 if width > 900 else 844})
        page.goto(base_url.rstrip("/") + "/?" + urlencode({"rule": "macd:>:0:metric:::::2"}))
        reading = page.locator(".scanner-metric-value" if width > 900 else ".scanner-metric-summary").first
        reading.wait_for()
        assert not reading.locator(".cell-subtle" if width > 900 else "small").count(), "Repeated latest date"
        expect(page.locator(".scanner-chip-label")).to_contain_text(["MACD 0원 초과"])
        page.get_by_role("button", name="MACD (원) 도움말", exact=True).first.click()
        expect(page.get_by_role("tooltip")).to_contain_text("반올림")
        expect(page.get_by_role("tooltip")).to_contain_text("12일 EMA")
        if evidence_dir:
            page.screenshot(path=str(evidence_dir / f"readability-help-{width}.png"))
        page.keyboard.press("Escape")
        expect(page.get_by_role("tooltip")).to_have_count(0)
        page.locator(".scanner-selection-count").click()
        if evidence_dir:
            page.screenshot(path=str(evidence_dir / f"readability-results-{width}.png"))
        # Historical conditions must still show the matching date.
        page.goto(base_url.rstrip("/") + "/?" + urlencode({"q": "100090", "rule": "rsi14:>=:0:metric:::20::2"}))
        dated = page.locator(".scanner-metric-value" if width > 900 else ".scanner-metric-summary").first
        expect(dated).to_contain_text("충족")
        page.goto(base_url.rstrip("/") + "/changelog")
        entries = page.locator(".changelog-entry")
        entries.first.wait_for()
        assert entries.count() > 0
        assert page.locator(".changelog-entry[open]").count() == 0
        for i in range(entries.count()):
            entry = entries.nth(i)
            entry.locator("summary").focus()
            page.keyboard.press("Enter")
            img = entry.locator("img")
            expect(img).to_be_visible()
            expect(img).to_have_js_property("complete", True)
            assert img.evaluate("image => image.naturalWidth > 0"), "Broken changelog image"
            assert img.get_attribute("alt")
            assert entry.locator("figcaption").inner_text().strip()
            if i == 0:
                entry.scroll_into_view_if_needed()
                page.get_by_role("heading", name="패치 내역", exact=True).click()
                if evidence_dir:
                    page.screenshot(path=str(evidence_dir / f"changelog-expanded-{width}.png"))
                with page.expect_popup() as opened:
                    entry.get_by_role("link").click()
                popup = opened.value
                popup.wait_for_load_state("domcontentloaded")
                assert popup.url.endswith(img.get_attribute("src"))
                popup.close()
            entry.locator("summary").click()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"), "Changelog overflows viewport"
        page.get_by_role("heading", name="패치 내역", exact=True).click()
        if evidence_dir:
            page.screenshot(path=str(evidence_dir / f"changelog-list-{width}.png"))
        results.append({"width": width, "compact_labels_help": True, "historical_dates_retained": True, "patch_images": entries.count(), "keyboard_expand_and_full_image": True})
    return results


def verify_search_driven_displays(page: Any, base_url: str, code: str, evidence_dir: Path | None = None) -> list[dict[str, Any]]:
    """Search additions disappear; explicit manual choices survive navigation/reload."""
    from playwright.sync_api import expect
    results = []
    for width in (1440, 390):
        context = page.context.browser.new_context(viewport={"width": width, "height": 1000 if width > 900 else 844})
        check = context.new_page()
        check.set_default_timeout(30000)
        errors = []
        check.on("pageerror", lambda error: errors.append(str(error)))
        plain = base_url.rstrip("/") + f"/stocks/{code}"
        panes = check.locator(".chart-indicator-pane")
        try:
            check.goto(plain)
            check.locator(".chart-price-surface > .chart-svg").wait_for()
            expect(check.get_by_text("분석 자료 불러오는 중", exact=True)).to_have_count(0, timeout=30000)
            expect(panes).to_have_count(0)
            if evidence_dir:
                check.screenshot(path=str(evidence_dir / f"conditional-{width}-plain.png"))
            query = urlencode([("rule", "macd:<=:0:metric:::20::2"), ("rule", "bbw20:>=:0:metric:::20::2")])
            check.goto(plain + "?" + query)
            expect(panes).to_have_count(2)
            expect(check.get_by_text("분석 자료 불러오는 중", exact=True)).to_have_count(0, timeout=30000)
            expect(check.get_by_role("img", name="MACD 보조 차트. 좌우 방향키로 날짜 선택", exact=True)).to_be_visible()
            expect(check.get_by_role("img", name="밴드 폭(BBW) 보조 차트. 좌우 방향키로 날짜 선택", exact=True)).to_be_visible()
            if evidence_dir:
                check.screenshot(path=str(evidence_dir / f"conditional-{width}-search.png"))
            menu = check.locator(".chart-indicators-menu")
            menu.locator(":scope > summary").click()
            menu.get_by_role("button", name="RSI", exact=True).click()
            menu.locator(":scope > summary").click()
            expect(panes).to_have_count(3)
            # Leaving the query is the same remount used by clearing the search.
            check.goto(plain)
            expect(panes).to_have_count(1)
            expect(check.get_by_role("img", name="RSI 보조 차트. 좌우 방향키로 날짜 선택", exact=True)).to_be_visible()
            check.reload()
            expect(panes).to_have_count(1)
            expect(check.get_by_text("분석 자료 불러오는 중", exact=True)).to_have_count(0, timeout=30000)
            expect(check.get_by_role("img", name="RSI 보조 차트. 좌우 방향키로 날짜 선택", exact=True)).to_be_visible()
            if evidence_dir:
                check.screenshot(path=str(evidence_dir / f"conditional-{width}-manual-only.png"))
            assert not errors, errors
            results.append({"width": width, "plain_panes": 0, "search_panes": ["macd", "bbw"], "after_search_removed": ["manually_added_rsi"], "reload_preserved": True, "page_errors": errors})
        finally:
            context.close()
    return results


def verify_search_availability(page: Any, base_url: str, data_root: Path, evidence_dir: Path | None = None) -> list[dict[str, Any]]:
    from playwright.sync_api import expect
    index = _load_object(data_root / "chart-analysis.json")
    dated = {code: row["windows"]["120"].get("asOf") for code, row in index["rows"].items()
             if row.get("detail") and row.get("windows", {}).get("120", {}).get("status") != "invalid"
             and row.get("windows", {}).get("120", {}).get("asOf")}
    newest = max(dated.values())
    fresh = next(code for code, date in dated.items() if date == newest)
    older = [code for code, date in dated.items() if date < newest]
    checks = []
    if evidence_dir:
        evidence_dir.mkdir(parents=True, exist_ok=True)
    for width in (1440, 390):
        page.set_viewport_size({"width": width, "height": 920 if width > 900 else 844})
        if older:
            page.goto(base_url.rstrip("/") + "/?q=" + older[0], wait_until="domcontentloaded")
            expect(page.locator('.pattern-progress:visible').first).to_have_attribute("data-ready", "true")
            expect(page.locator(f'a[href^="/stocks/{older[0]}"]')).to_have_count(0)
        page.goto(base_url.rstrip("/") + "/?q=" + fresh, wait_until="domcontentloaded")
        expect(page.locator('.pattern-progress:visible').first).to_have_attribute("data-ready", "true")
        visible_result = page.locator(f'a[href^="/stocks/{fresh}"]:visible').first if width > 900 else page.locator('.mobile-research-row:visible').filter(has_text=fresh).first
        expect(visible_result).to_be_visible()
        expect(page.locator('.pattern-progress:visible').first).not_to_contain_text("종목 자료 지연")
        expect(page.locator('.pattern-date-help:visible').first).to_contain_text(newest[4:6] + "." + newest[6:8])
        page.get_by_role("button", name="일봉 기준일과 자료 상태 자세히 보기", exact=True).click()
        expect(page.locator('.public-info-tooltip')).to_contain_text("자료가 갱신되면 다시 포함")
        page.keyboard.press("Escape")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
        if evidence_dir:
            page.screenshot(path=str(evidence_dir / f"search-availability-{width}.png"))
        checks.append({"width": width, "as_of": newest, "fresh_code": fresh, "older_code_checked": older[0] if older else None,
                       "older_data_excluded": bool(older), "delay_banner_removed": True, "help_verified": True})
    return checks


def _expand_search_evidence(row: Any) -> Any:
    """Open row evidence without changing its separate chart-visibility control."""
    from playwright.sync_api import expect

    toggle = row.locator(".detail-evidence-toggle")
    content = row.locator(":scope > .detail-evidence-content")
    expect(toggle).to_be_visible()
    if toggle.get_attribute("aria-expanded") != "true":
        toggle.click()
    expect(toggle).to_have_attribute("aria-expanded", "true")
    expect(content).to_be_visible()
    return content


def verify_period_pattern_search(page: Any, base_url: str, data_root: Path, evidence_dir: Path | None = None) -> list[dict[str, Any]]:
    """Real filter -> conditional column -> identical period/detail, with daily scores preserved."""
    from playwright.sync_api import expect
    index = _load_object(data_root / "chart-analysis.json")
    if not index.get("period_pattern_version"):
        return [{"status": "not_in_this_release"}]
    results = []
    if evidence_dir:
        evidence_dir.mkdir(parents=True, exist_ok=True)
    for width, interval in ((1440, "week"), (390, "month")):
        candidates = [(code, m) for code, row in index["rows"].items()
                      if row.get("comparison", {}).get("status") == "ok"
                      for m in row.get("period_patterns", {}).get(interval, {}).get("matches", [])
                      if m["stage"] in ("forming", "confirmed", "invalidated")]
        if not candidates:
            results.append({"width": width, "interval": interval, "status": "no_observed_pattern", "reason": "No manufactured match"})
            continue
        code, match = min(candidates, key=lambda pair: (pair[1]["kind"] != "double_bottom", pair[1]["stage"] != "confirmed", pair[0]))
        page.set_viewport_size({"width": width, "height": 920 if width > 900 else 844})
        page.goto(base_url.rstrip("/") + "/?q=" + code, wait_until="domcontentloaded")
        page.get_by_role("button", name="검색 필터", exact=True).click()
        dialog = page.get_by_role("dialog", name="검색 필터")
        dialog.get_by_role("tab", name="차트 모양", exact=True).click()
        group = dialog.locator(".period-pattern-controls")
        dialog.get_by_role("combobox", name="패턴 봉 기준", exact=True).select_option(interval)
        group.get_by_role("tab", name="패턴 구조", exact=True).click()
        group.locator(f'button[value="{match["kind"]}"]').click()
        dialog.get_by_role("combobox", name="주·월봉 패턴 상태", exact=True).select_option(match["stage"])
        group.locator('[aria-label="패턴 봉 기준 도움말"]').click()
        expect(page.locator('.public-info-tooltip')).to_contain_text("일봉")
        page.keyboard.press("Escape")
        if evidence_dir:
            page.screenshot(path=str(evidence_dir / f"period-filter-{width}.png"))
        dialog.get_by_role("button", name="검색에 적용", exact=True).click()
        links = page.locator(f'a[data-period-pattern="{interval}"]:visible')
        expect(links.first).to_be_visible()
        href = links.first.get_attribute("href") or ""
        assert f"/stocks/{code}" in href and "period_source=" in href and "period_match=" in href
        if width > 900:
            row = page.locator('.scanner-data-table tbody tr').filter(has=links.first)
            expected = index["rows"][code]["comparison"]["chartScore"]
            actual = _number_from_text(row.locator('td[data-label="차트 점수"] strong').inner_text())
            assert abs(actual - expected) <= .11, "Period search changed daily chart score"
        if evidence_dir:
            links.first.scroll_into_view_if_needed()
            page.screenshot(path=str(evidence_dir / f"period-search-{width}.png"))
        search_url = page.url
        page.reload(wait_until="domcontentloaded")
        expect(links.first).to_be_visible()
        links.first.click()
        expect(page.get_by_role("combobox", name="봉 간격", exact=True)).to_have_value(interval)
        if width < 900:
            page.get_by_role("button", name="검색결과", exact=True).click()
        expect(page.locator('[data-period-search-status]')).to_have_attribute("data-period-search-status", "matched")
        pattern = page.locator('#stock-full-chart-results-panel .search-result-row').filter(has=page.locator('input:checked')).first
        expect(pattern).to_be_visible()
        _expand_search_evidence(pattern)
        expect(pattern).to_contain_text("점수·매매 반영")
        expect(pattern.locator(".pattern-schematic").first).to_be_visible()
        expect(page.get_by_role("button", name="전체 보기", exact=True)).to_have_count(0)
        expect(page.get_by_role("button", name="전체 숨김", exact=True)).to_have_count(0)
        expect(page.get_by_text("일봉 검색 결과입니다.", exact=False)).to_have_count(0)
        if evidence_dir:
            page.screenshot(path=str(evidence_dir / f"period-search-detail-{width}.png"))
        if width < 900:
            page.get_by_role("button", name="정보 패널 접기", exact=True).click()
        expect(page.locator(f'.chart-pattern-overlay[data-pattern-id="{interval}:{match["id"]}"]').first).to_be_visible()
        # A period result remains actionable after manually viewing daily candles.
        page.get_by_role("combobox", name="봉 간격", exact=True).select_option("day")
        if width < 900:
            page.get_by_role("button", name="검색결과", exact=True).click()
        # Disclosure only reveals evidence; selection activates its own timeframe.
        # Bind identity before unchecking: the original locator filters checked rows.
        pattern_id = pattern.get_attribute("data-condition-id")
        assert pattern_id
        pattern_toggle = page.locator('#stock-full-chart-results-panel').locator(
            f'[data-condition-id={json.dumps(pattern_id)}] input[type="checkbox"]')
        pattern_toggle.uncheck()
        pattern_toggle.check()
        expect(page.get_by_role("combobox", name="봉 간격", exact=True)).to_have_value(interval)
        if width < 900:
            page.get_by_role("button", name="정보 패널 접기", exact=True).click()
        expect(page.locator(f'.chart-pattern-overlay[data-pattern-id="{interval}:{match["id"]}"]').first).to_be_visible()
        original_detail_url = page.url
        mixed_url = original_detail_url + "&shape=double_bottom&rule=rsi14:>:0:metric:::::2"
        page.goto(mixed_url, wait_until="domcontentloaded")
        if width < 900:
            page.get_by_role("button", name="검색결과", exact=True).click()
        results_panel = page.locator("#stock-full-chart-results-panel")
        results_panel.get_by_role("tab", name="일봉 결과", exact=True).click()
        expect(page.get_by_role("combobox", name="봉 간격", exact=True)).to_have_value("day")
        results_panel.get_by_role("tab", name="주봉 결과" if interval == "week" else "월봉 결과", exact=True).click()
        expect(page.get_by_role("combobox", name="봉 간격", exact=True)).to_have_value(interval)
        metric_row = results_panel.locator('[data-condition-id="metric:rsi14:>:0:metric:::::2"]')
        _expand_search_evidence(metric_row)
        metric_row.locator(".search-result-value-link").click()
        expect(page.get_by_role("combobox", name="봉 간격", exact=True)).to_have_value("day")
        if evidence_dir:
            page.screenshot(path=str(evidence_dir / f"mixed-result-tabs-{width}.png"))
        page.goto(original_detail_url, wait_until="domcontentloaded")
        if width > 900:
            from urllib.parse import urlsplit, parse_qsl, urlunsplit
            parsed = urlsplit(page.url)
            mismatched = dict(parse_qsl(parsed.query)); mismatched["period_source"] = "0" * 64
            page.goto(urlunsplit((parsed.scheme, parsed.netloc, parsed.path, urlencode(mismatched), "")), wait_until="domcontentloaded")
            expect(page.locator('[data-period-search-status]')).to_have_attribute("data-period-search-status", "unavailable")
            expect(page.locator('.chart-pattern-overlay')).to_have_count(0)
        # Clear only this filter: automatic column disappears, query remains.
        page.goto(search_url, wait_until="domcontentloaded")
        chip = page.locator('.scanner-chip-row button').filter(has_text="주봉" if interval == "week" else "월봉")
        chip.click()
        expect(page.locator('[data-period-pattern]')).to_have_count(0)
        assert "period_shape=" not in page.url
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
        results.append({"width": width, "interval": interval, "code": code, "kind": match["kind"], "stage": match["stage"], "daily_score_preserved": True,
                        "reload_and_clear": True, "source_and_pattern_linked": True})
    return results


def verify_adx_split_chart(page: Any, base_url: str, data_root: Path, evidence_dir: Path | None = None) -> list[dict[str, Any]]:
    """Independent Wilder values and real two-pane navigation at desktop/mobile."""
    from playwright.sync_api import expect
    manifest = _load_object(data_root / "manifest.json")
    stocks = manifest["chart_history"]["stocks"]
    code = "005930" if "005930" in stocks else next(iter(stocks))
    other = "000660" if "000660" in stocks and code != "000660" else next(key for key in stocks if key != code)
    source = _load_object(data_root.parent / stocks[code]["path"])["candles"]
    def dmi(period: int, smooth: int) -> dict[str, dict[str, float | None]]:
        sums = [0.0, 0.0, 0.0]; count = 0; dxs = []; prior = None; average = None; output = {}
        for bar in source:
            values = {"ADX": None, "+DI": None, "-DI": None}
            if prior:
                up, down = bar["high"] - prior["high"], prior["low"] - bar["low"]
                sample = [max(bar["high"] - bar["low"], abs(bar["high"] - prior["close"]), abs(bar["low"] - prior["close"])), up if up > down and up > 0 else 0, down if down > up and down > 0 else 0]
                count += 1
                sums = [old + value if count <= period else old - old / period + value for old, value in zip(sums, sample)]
                if count >= period:
                    positive = 100 * sums[1] / sums[0] if sums[0] else 0
                    negative = 100 * sums[2] / sums[0] if sums[0] else 0
                    dx = 100 * abs(positive - negative) / (positive + negative) if positive + negative else 0
                    dxs.append(dx)
                    if average is None and len(dxs) == smooth: average = sum(dxs) / smooth
                    elif average is not None: average = (average * (smooth - 1) + dx) / smooth
                    values = {"ADX": average, "+DI": positive, "-DI": negative}
            output[str(bar["date"])] = values; prior = bar
        return output
    results = []
    if evidence_dir: evidence_dir.mkdir(parents=True, exist_ok=True)
    for width in (1440, 390):
        page.set_viewport_size({"width": width, "height": 950 if width > 900 else 844})
        page.goto(base_url.rstrip("/") + "/stocks/" + code)
        page.evaluate("localStorage.removeItem('kstock.chart.indicators.v1')")
        page.reload()
        page.wait_for_function("document.querySelector('.chart-svg') && !document.querySelector('.chart-history-status')")
        close = page.get_by_role("button", name="정보 패널 접기", exact=True)
        if close.count() and close.is_visible(): close.click()
        primary = page.get_by_role("region", name="가격 차트", exact=True)
        primary.locator(".chart-indicators-menu > summary").click()
        primary.get_by_role("searchbox", name="지표 검색", exact=True).fill("ADX")
        primary.get_by_role("button", name="ADX/DMI 설명·설정", exact=True).click()
        expect(primary.locator(".chart-indicator-detail")).to_contain_text("ADX는 추세 강도")
        expect(primary.get_by_role("spinbutton", name="DI 기간 (봉)", exact=True)).to_have_value("14")
        expect(primary.get_by_role("spinbutton", name="ADX 평균 기간 (봉)", exact=True)).to_have_value("14")
        calculation = primary.locator(".chart-indicator-calculation")
        assert calculation.get_attribute("open") is None
        calculation.locator("summary").click()
        expect(calculation.locator("p")).to_be_visible()
        expect(calculation).to_contain_text("Wilder")
        calculation.locator("summary").press("Enter")
        assert calculation.get_attribute("open") is None
        if evidence_dir: page.screenshot(path=str(evidence_dir / f"adx-help-{width}.png"))
        primary.get_by_role("button", name="ADX/DMI", exact=True).click()
        primary.locator(".chart-indicators-menu > summary").click()
        pane = primary.locator(".chart-indicator-pane").filter(has=page.get_by_role("group", name="ADX 표시값"))
        expect(pane.locator(".chart-indicator-line")).to_have_count(3)
        def check_readouts(expected: dict) -> str:
            row = pane.get_by_role("group", name="ADX 표시값")
            date = row.get_attribute("title")
            boxes = []
            for field in ("ADX", "+DI", "-DI"):
                value = row.get_by_label(f"{field} 값", exact=True)
                expect(value).to_be_visible()
                wanted = expected[date][field]
                if wanted is None:
                    expect(value).to_have_text("—")
                else:
                    actual = _number_from_text(value.text_content())
                    assert abs(actual - wanted) <= .051, (field, date, actual, wanted)
                boxes.append(value.bounding_box())
            assert all(boxes) and max(b["y"] for b in boxes) - min(b["y"] for b in boxes) < 3
            return date
        def check_value(field: str, expected: dict) -> str:
            pane.get_by_role("button", name=f"{field} 오른쪽 축에 표시", exact=True).click()
            title = pane.locator(".chart-indicator-current title").text_content()
            date = title.split(" · ")[0]
            actual = _number_from_text(pane.locator(".chart-indicator-current text").text_content())
            assert abs(actual - expected[date][field]) <= .011, (field, date, actual, expected[date])
            return date
        expected = dmi(14, 14)
        check_readouts(expected)
        # Actual pointer motion updates all three values together, without picking a series.
        pane.locator(".chart-indicator-hit").nth(-3).hover()
        hovered = check_readouts(expected)
        assert hovered != source[-1]["date"]
        for field in ("ADX", "+DI", "-DI"): check_value(field, expected)
        pane.locator("svg").focus(); page.keyboard.press("ArrowLeft")
        date = check_value("ADX", expected)
        assert check_readouts(expected) == date
        assert date != source[-1]["date"]
        primary.get_by_role("button", name="일봉 정보 닫기", exact=True).click()
        if evidence_dir: page.screenshot(path=str(evidence_dir / f"adx-{width}.png"))
        primary.locator(".chart-indicators-menu > summary").click()
        primary.locator('input[name="period"]').fill("10")
        primary.get_by_role("button", name="설정 적용", exact=True).click()
        primary.locator(".chart-indicators-menu > summary").click()
        check_value("ADX", dmi(10, 14))
        check_readouts(dmi(10, 14))
        primary.get_by_role("button", name="비교", exact=True).click()
        secondary = page.get_by_role("region", name="비교 차트", exact=True)
        expect(secondary.get_by_role("combobox", name="비교 봉 간격")).to_have_value("week")
        expect(primary.get_by_role("combobox", name="봉 간격", exact=True)).to_have_value("day")
        secondary.get_by_role("combobox", name="비교 봉 간격").select_option("month")
        expect(secondary.locator(".chart-stock-heading")).to_contain_text("월봉")
        expect(primary.get_by_role("combobox", name="봉 간격", exact=True)).to_have_value("day")
        secondary.get_by_role("combobox", name="비교 봉 간격").select_option("week")
        if width < 900:
            scroller = page.locator(".stock-chart-panes")
            scroller.evaluate("e => e.scrollTop = 0")
            box = primary.locator(".chart-svg").bounding_box()
            assert box
            cdp = page.context.new_cdp_session(page)
            x, y = box["x"] + box["width"] / 2, min(400, box["y"] + box["height"] * .7)
            cdp.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": x, "y": y}]})
            for delta in (30, 80, 130, 190, 230):
                cdp.send("Input.dispatchTouchEvent", {"type": "touchMove", "touchPoints": [{"x": x, "y": max(80, y - delta)}]})
            cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
            page.wait_for_function("document.querySelector('.stock-chart-panes').scrollTop > 40")
            cdp.detach()
            scroller.evaluate("e => e.scrollTop = 0")
        if evidence_dir: page.screenshot(path=str(evidence_dir / f"split-same-stock-{width}.png"))
        secondary.get_by_label("비교 종목 선택", exact=True).click()
        secondary.get_by_role("searchbox", name="비교 종목 검색").fill(other)
        secondary.locator(".chart-comparison-options button").filter(has_text=other).last.click()
        expect(secondary.locator(".chart-stock-heading")).to_contain_text(other)
        expect(primary.locator(".chart-stock-heading")).to_contain_text(code)
        secondary.get_by_role("combobox", name="비교 봉 간격").select_option("day")
        expect(secondary.locator(".chart-stock-heading")).to_contain_text("일봉")
        page.wait_for_function("!document.querySelector('.chart-comparison-pane .chart-history-status')")
        saved = page.evaluate("localStorage.getItem('kstock.chart.indicators.v1')")
        secondary.locator(".chart-indicators-menu > summary").click()
        secondary.get_by_role("searchbox", name="지표 검색", exact=True).fill("ADX")
        secondary.get_by_role("button", name="ADX/DMI", exact=True).click()
        secondary.locator(".chart-indicators-menu > summary").click()
        assert page.evaluate("localStorage.getItem('kstock.chart.indicators.v1')") == saved
        expect(primary.locator(".chart-dmi-readout")).to_be_visible()
        one, two = primary.bounding_box(), secondary.bounding_box()
        assert one and two
        if width > 900: assert two["x"] >= one["x"] + one["width"] - 2
        else: assert two["y"] >= one["y"] + one["height"] - 2
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 2")
        if evidence_dir: page.screenshot(path=str(evidence_dir / f"split-two-stocks-{width}.png"))
        secondary.get_by_role("button", name="비교 닫기").click()
        expect(secondary).to_have_count(0)
        expect(primary.locator(".chart-dmi-readout")).to_be_visible()
        expect(primary.get_by_role("combobox", name="봉 간격", exact=True)).to_have_value("day")
        results.append({"width": width, "code": code, "comparison": other, "independent_values": True, "simultaneous_readouts": True, "pointer_date": True, "collapsed_help": True, "period_change": True, "pane_isolation": True})
    page.evaluate("localStorage.removeItem('kstock.chart.indicators.v1')")
    return results


def verify_range_measurement(page: Any, base_url: str, data_root: Path, evidence_dir: Path | None = None) -> list[dict[str, Any]]:
    """Price math from source closes; actual keyboard, pointer and touch interactions."""
    from datetime import datetime
    from playwright.sync_api import expect
    manifest = _load_object(data_root / "manifest.json")
    available = manifest.get("chart_history", {}).get("stocks", {})
    code = "005930" if "005930" in available else next(iter(available))
    history = _load_object(data_root.parent / available[code]["path"])
    prices = {str(bar["date"]).replace("-", "")[:8]: float(bar["close"]) for bar in history["candles"] if bar.get("close")}
    results = []
    if evidence_dir:
        evidence_dir.mkdir(parents=True, exist_ok=True)
    def choose_tool() -> None:
        page.locator(".chart-drawing-menu > summary").click()
        page.get_by_role("button", name="차트 구간 측정", exact=True).click()
    def date_at(node: Any) -> str:
        digits = re.sub(r"\D", "", node.get_attribute("aria-label"))
        return "20" + digits if len(digits) == 6 else digits[:8]
    def verify_value(first: Any, last: Any, interval_count: int) -> str:
        start, end = date_at(first), date_at(last)
        first.focus(); page.keyboard.press("Enter")
        last.focus(); page.keyboard.press("Enter")
        label = page.locator(".chart-measure-label")
        expect(label).to_be_visible()
        delta = prices[end] - prices[start]
        expected_pct = delta / prices[start] * 100
        numeric = [_number_from_text(part) for part in re.findall(r"[-+]?\d[\d,]*(?:\.\d+)?", label.locator(".chart-measure-value").text_content())]
        assert abs(numeric[0] - delta) <= 1, (numeric, delta)
        assert abs(numeric[1] - expected_pct) <= .011, (numeric, expected_pct)
        days = abs((datetime.strptime(end, "%Y%m%d") - datetime.strptime(start, "%Y%m%d")).days)
        expect(label).to_contain_text(f"{interval_count}봉 간격 · {days}일")
        return label.text_content()
    for width in (1440, 390):
        page.set_viewport_size({"width": width, "height": 950 if width > 900 else 844})
        page.goto(base_url.rstrip("/") + "/stocks/" + code)
        page.wait_for_function("!document.querySelector('.chart-history-status')")
        expect(page.get_by_role("button", name="검색결과", exact=True)).to_have_count(0)
        expect(page.get_by_role("tab", name="검색결과", exact=True)).to_have_count(0)
        expect(page.get_by_role("button", name="RSI(14) 차트 보기", exact=True)).to_have_count(0)
        for interval in ("일봉", "주봉", "월봉"):
            page.get_by_role("combobox", name="봉 간격", exact=True).select_option(label=interval)
            nodes = page.locator(".candle-selectable")
            expect(nodes.first).to_be_visible()
            n = nodes.count()
            start_index, end_index = max(0, n - 30), max(0, n - 4)
            first, last = nodes.nth(start_index), nodes.nth(end_index)
            choose_tool()
            reading = verify_value(first, last, end_index - start_index)
            box = page.locator(".chart-measure-label").bounding_box()
            assert box and box["x"] >= -1 and box["x"] + box["width"] <= width + 1, box
            page.locator(".chart-drawing-menu > summary").focus()
            if evidence_dir:
                page.screenshot(path=str(evidence_dir / f"measurement-{interval}-{width}.png"))
            page.get_by_role("button", name="측정 지우기", exact=True).click()
            expect(page.locator(".chart-range-measure")).to_have_count(0)
            if interval != "일봉":
                choose_tool()
                verify_value(first, nodes.last, n - 1 - start_index)
                if "마감 전" in page.locator(".chart-period-status").inner_text():
                    expect(page.locator(".chart-measure-label")).to_contain_text("진행 중인 봉 포함")
                page.get_by_role("button", name="측정 지우기", exact=True).click()
            choose_tool()
            verify_value(last, first, end_index - start_index)
            choose_tool()
            verify_value(first, first, 0)
            page.get_by_role("button", name="측정 지우기", exact=True).click()
            choose_tool()
            first.focus(); page.keyboard.press("Enter"); page.keyboard.press("Escape")
            expect(page.locator(".chart-range-measure")).to_have_count(0)
            results.append({"width": width, "interval": interval, "reading": reading, "reverse_same_bar_cancel": True})
        page.get_by_role("combobox", name="봉 간격", exact=True).select_option("day")
        nodes = page.locator(".candle-selectable")
        first, last = nodes.nth(max(0, nodes.count() - 35)), nodes.nth(max(0, nodes.count() - 8))
        a, b = first.bounding_box(), last.bounding_box()
        assert a and b
        ax, ay = a["x"] + a["width"] / 2, a["y"] + a["height"] * .55
        bx, by = b["x"] + b["width"] / 2, b["y"] + b["height"] * .30
        choose_tool()
        if width > 900:
            page.mouse.move(ax, ay); page.mouse.down(); page.mouse.move(bx, by, steps=8); page.mouse.up()
        else:
            # Real touch events in the same browser context (no synthetic React events).
            cdp = page.context.new_cdp_session(page)
            first_touch = {"x": ax, "y": ay, "id": 0}
            cdp.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [first_touch]})
            cdp.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [first_touch, {"x": bx, "y": by, "id": 1}]})
            cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": [first_touch]})
            expect(page.get_by_role("button", name="측정 지우기", exact=True)).to_have_count(0)
            cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
            cdp.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": bx, "y": by, "id": 0}]})
            cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
            cdp.detach()
        expect(page.get_by_role("button", name="측정 지우기", exact=True)).to_be_visible()
        if evidence_dir:
            page.screenshot(path=str(evidence_dir / f"measurement-pointer-{width}.png"))
        page.locator(".chart-drawing-menu > summary").click()
        page.locator('.chart-drawing-menu [aria-label="구간 측정 도움말"]').click()
        expect(page.get_by_role("tooltip")).to_contain_text("주말·휴일")
        if evidence_dir:
            page.screenshot(path=str(evidence_dir / f"measurement-help-{width}.png"))
        page.keyboard.press("Escape")
        page.reload()
        expect(page.locator(".chart-range-measure")).to_have_count(0)
        results.append({"width": width, "pointer_drag_or_touch_pair": True, "help": True, "transient_after_reload": True})
    page.set_viewport_size({"width": 1440, "height": 1000})
    return results


def verify_chart_timeframes(page: Any, base_url: str, data_root: Path, evidence_dir: Path | None = None) -> list[dict[str, Any]]:
    """Real daily -> weekly/monthly OHLCV, pattern geometry and daily search separation."""
    from playwright.sync_api import expect
    results = []
    manifest = _load_object(data_root / "manifest.json")
    available = manifest.get("chart_history", {}).get("stocks", {})
    if not available:
        return [{"status": "unavailable", "reason": "No published period history; do not claim timeframe UI verification"}]
    calendar = _load_object(data_root / "chart-analysis.json").get("market_calendar") or {}
    for width in (1440, 390):
        page.set_viewport_size({"width": width, "height": 1000 if width > 900 else 844})
        for interval, label, preferred in (("week", "주봉", "005930"), ("month", "월봉", "035420")):
            code = preferred if preferred in available else next(iter(available))
            page.goto(base_url.rstrip("/") + "/stocks/" + code)
            page.get_by_role("combobox", name="봉 간격", exact=True).wait_for()
            page.wait_for_function("!document.querySelector('.chart-history-status')")
            page.get_by_role("combobox", name="봉 간격", exact=True).select_option(label=label)
            expect(page.get_by_role("combobox", name="봉 간격", exact=True)).to_have_value(interval)
            # The heading now identifies the stock; the selector owns timeframe.
            expect(page.locator('.chart-stock-heading [aria-label="종목 코드"]')).to_have_text(code)
            expect(page.locator(".chart-period-status")).to_be_visible()
            if width < 900:
                page.get_by_role("button", name="차트분석", exact=True).click()
            panel = page.locator("#stock-full-chart-analysis-panel")
            expect(panel.locator("[data-timeframe-analysis]")).to_contain_text("점수 미반영")
            pattern = panel.locator(".search-result-row").first
            has_pattern = pattern.count() > 0
            if has_pattern:
                pattern.locator("input[type=checkbox]").check()
                _expand_search_evidence(pattern)
                expect(pattern).to_contain_text("점수·매매 반영")
                expect(pattern).to_contain_text("반영하지 않음")
            else:
                expect(panel.locator(".search-results-status").last).to_be_visible()
            if evidence_dir:
                page.screenshot(path=str(evidence_dir / f"{interval}-pattern-{width}.png"))
            if width < 900:
                page.get_by_role("button", name="정보 패널 접기", exact=True).click()
            if has_pattern:
                expect(page.locator(".chart-pattern-overlay").first).to_have_attribute("data-pattern-id", re.compile("^" + interval + ":"))
            # Same-period OHLCV from the published daily source, independently grouped here.
            manifest = _load_object(data_root / "manifest.json")
            history = _load_object(data_root.parent / manifest["chart_history"]["stocks"][code]["path"])
            daily = history["candles"]
            from datetime import datetime, timedelta
            last = datetime.strptime(daily[-1]["date"].replace("-", "")[:8], "%Y%m%d")
            start = last - timedelta(days=last.weekday()) if interval == "week" else last.replace(day=1)
            bucket = [bar for bar in daily if start.strftime("%Y%m%d") <= bar["date"].replace("-", "")[:8] <= last.strftime("%Y%m%d")]
            # The pattern may fit an older range. Switching intervals resets to the newest bars.
            page.get_by_role("combobox", name="봉 간격", exact=True).select_option("day")
            page.get_by_role("combobox", name="봉 간격", exact=True).select_option(label=label)
            page.locator(".candle-selectable").last.click(force=True)
            selected = page.locator(".chart-selected-candle")
            expect(selected).to_be_visible()
            expected = {"시가": bucket[0]["open"], "고가": max(b["high"] for b in bucket), "저가": min(b["low"] for b in bucket), "종가": bucket[-1]["close"], "거래량": sum(b["volume"] for b in bucket)}
            for name, value in expected.items():
                cell = selected.locator(".chart-selected-candle-grid > div").filter(has=page.get_by_text(name, exact=True)).locator("strong")
                expect(cell).to_have_text(f"{value:,.0f}")
            import calendar as month_calendar
            end = start + timedelta(days=6) if interval == "week" else start.replace(day=month_calendar.monthrange(start.year, start.month)[1])
            final_session = end
            while final_session.weekday() >= 5 or final_session.strftime("%Y%m%d") in calendar.get("closed_dates", []):
                final_session -= timedelta(days=1)
            covered = calendar.get("valid_from", "99999999") <= start.strftime("%Y%m%d") and calendar.get("valid_to", "") >= end.strftime("%Y%m%d")
            completed = end < last or (covered and final_session <= last)
            expect(page.locator(".chart-period-status")).to_contain_text("마감" if completed else "마감 전")
            expect(selected).to_contain_text("마감" if completed else "마감 전")
            if evidence_dir:
                page.screenshot(path=str(evidence_dir / f"{interval}-values-{width}.png"))
            page.get_by_role("button", name=label + " 정보 닫기").click()
            page.locator(".chart-indicators-menu > summary").click()
            rsi_button = page.locator(".chart-indicator-toggle").filter(has=page.get_by_text("RSI", exact=True))
            if rsi_button.get_attribute("aria-pressed") != "true":
                rsi_button.click()
            page.locator(".chart-indicators-menu > summary").click()
            # Independent Wilder RSI from aggregate closes, including the published warmup.
            inputs = {b["date"].replace("-", "")[:8]: b for b in history.get("indicator_history", []) + daily}
            grouped = {}
            for day, bar in sorted(inputs.items()):
                dt = datetime.strptime(day, "%Y%m%d")
                first = dt - timedelta(days=dt.weekday()) if interval == "week" else dt.replace(day=1)
                grouped.setdefault(first.strftime("%Y%m%d"), []).append((day, bar["close"]))
            groups = list(grouped.items())
            if groups and groups[0][1][0][0] > groups[0][0]:
                groups = groups[1:]
            closes = [bars[-1][1] for _, bars in groups]
            gains = [max(0, right-left) for left, right in zip(closes, closes[1:])]
            losses = [max(0, left-right) for left, right in zip(closes, closes[1:])]
            gain, loss = sum(gains[:14])/14, sum(losses[:14])/14
            for g, l in zip(gains[14:], losses[14:]):
                gain, loss = (gain*13+g)/14, (loss*13+l)/14
            expected_rsi = 50 if gain == loss == 0 else 100 if loss == 0 else 100-100/(1+gain/loss)
            # Clear the hover left by the preceding candle click; latest reading is the comparison target.
            page.mouse.move(0, 0)
            readout = page.locator(".chart-indicator-current text").first
            readout.wait_for()
            assert abs(float(readout.text_content()) - expected_rsi) <= .011, (interval, readout.text_content(), expected_rsi)
            if evidence_dir:
                page.screenshot(path=str(evidence_dir / f"{interval}-rsi-{width}.png"))

            hint = page.locator('.chart-period-help [aria-label="봉 간격 도움말"]')
            hint.focus()
            page.keyboard.press("Enter")
            expect(page.get_by_role("tooltip")).to_contain_text("검색·점수·매매 판단은 일봉 기준")
            if evidence_dir:
                page.screenshot(path=str(evidence_dir / f"{interval}-help-{width}.png"))
            page.keyboard.press("Escape")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"), "Interval controls overflow"
            page.get_by_role("combobox", name="봉 간격", exact=True).select_option("day")
            expect(page.locator('.chart-pattern-overlay[data-pattern-id^="week:"], .chart-pattern-overlay[data-pattern-id^="month:"]')).to_have_count(0)
            results.append({"width": width, "interval": interval, "code": code, "ohlcv": expected, "rsi": expected_rsi, "pattern_selected": has_pattern, "period_completed": completed, "help": True, "daily_isolation": True})
    return results


def verify_long_term_extreme_search(page: Any, base_url: str, data_root: Path, evidence_dir: Path | None = None) -> list[dict[str, Any]]:
    """Real 250-close filters and dated detail evidence, independently checked against prices."""
    import hashlib
    from playwright.sync_api import expect
    from scripts.public_search_artifact import read_search_histories

    index = _load_object(data_root / "chart-analysis.json")
    histories = read_search_histories(data_root, index) or {}
    fields = ("pullback250", "rebound250")
    if not any(any(field in history.get("columns", {}) for field in fields) for history in histories.values()):
        return [{"status": "not_in_this_release"}]
    if evidence_dir:
        evidence_dir.mkdir(parents=True, exist_ok=True)
    results = []
    for width, field in ((1440, "pullback250"), (390, "rebound250")):
        candidates = [(code, history) for code, history in histories.items()
                      if history.get("dates") and history.get("columns", {}).get(field)
                      and _finite(history["columns"][field][-1]) is not None
                      and 0 <= history["columns"][field][-1] <= 5]
        if not candidates:
            results.append({"width": width, "field": field, "status": "no_observed_match", "reason": "No fabricated <=5% match"})
            continue
        # Prefer a real stock with another qualifying date for the historical selector.
        code, history = min(candidates, key=lambda pair: (
            not any(_finite(value) is not None and 0 <= value <= 5 for value in pair[1]["columns"][field][-20:-1]), pair[0]))
        raw_chart = (data_root / "stocks" / f"{code}-chart.json").read_bytes()
        assert hashlib.sha256(raw_chart).hexdigest() == index["rows"][code]["chart_sha256"], "Chart source identity mismatch"
        chart = json.loads(raw_chart.decode("utf-8-sig"))
        bars = [*chart.get("indicator_history", []), *chart.get("candles", [])]
        dated = [(str(bar.get("date", "")).replace("-", "")[:8], _finite(bar.get("close"))) for bar in bars]
        assert all(re.fullmatch(r"\d{8}", day) and (not i or dated[i - 1][0] < day) for i, (day, _) in enumerate(dated))
        independent = {}
        for offset, day in enumerate(history["dates"]):
            sample = [close for observed_day, close in dated if observed_day <= day][-250:]
            valid = len(sample) == 250 and all(value is not None and value > 0 for value in sample)
            for metric in fields:
                expected = ((max(sample) - sample[-1]) / max(sample) if metric == "pullback250"
                            else (sample[-1] - min(sample)) / min(sample)) * 100 if valid else None
                observed = history["columns"].get(metric, [None] * len(history["dates"]))[offset]
                assert (observed is None if expected is None else _finite(observed) is not None and abs(observed - expected) <= .011), (
                    code, metric, day, observed, expected)
                independent[(metric, day)] = expected
        latest_day = history["dates"][-1]
        expected_value = history["columns"][field][-1]
        page.set_viewport_size({"width": width, "height": 1000 if width > 900 else 844})
        page.goto(base_url.rstrip("/") + "/?" + urlencode({"q": code}), wait_until="domcontentloaded")
        expect(page.locator(".scanner-metric-value, .scanner-metric-summary")).to_have_count(0)
        page.get_by_role("button", name="검색 필터", exact=True).click()
        dialog = page.get_by_role("dialog", name="검색 필터")
        dialog.get_by_role("tab", name="조건", exact=True).click()
        dialog.get_by_role("button", name="고점·저점 대비 현재 위치 설정", exact=True).click()
        dialog.get_by_role("combobox", name="고점·저점 기준", exact=True).select_option("pullback" if field == "pullback250" else "rebound")
        dialog.get_by_role("combobox", name="계산 기간", exact=True).select_option("250")
        dialog.get_by_role("spinbutton", name="기준값", exact=True).fill("5")
        dialog.get_by_role("combobox", name="수치 비교 조건", exact=True).select_option("<=")
        help_trigger = dialog.get_by_role("button", name="조건 설명", exact=True)
        if width > 900:
            help_trigger.focus()
            page.keyboard.press("Enter")
        else:
            help_trigger.click()
        tooltip = page.locator(".public-info-tooltip")
        for word in ("250", "52주", "종가", "0%", "장중"):
            expect(tooltip).to_contain_text(word)
        if evidence_dir:
            page.screenshot(path=str(evidence_dir / f"extreme-{field}-{width}-filter.png"))
        page.keyboard.press("Escape")
        dialog.get_by_role("button", name="검색에 적용", exact=True).click()
        page.wait_for_function("field => new URLSearchParams(location.search).getAll('rule').some(raw => raw.startsWith(field+':<=:5:'))", arg=field)
        token = next(raw for raw in parse_qs(urlsplit(page.url).query).get("rule", []) if raw.startswith(field + ":"))
        assert token.split(":")[8] == "2", "New general condition lost completed-session history semantics"
        reading = page.locator(".scanner-metric-value" if width > 900 else ".scanner-metric-summary").first
        expect(reading).to_be_visible()
        assert abs(_number_from_text(reading.locator("strong").first.inner_text()) - expected_value) <= .011
        sort_key = "metric:" + token
        if width > 900:
            page.get_by_role("button", name=re.compile(r".*250.*정렬$")).click()
        else:
            page.get_by_label("종목검색 정렬 기준", exact=True).select_option(sort_key)
        page.wait_for_function("key => new URLSearchParams(location.search).get('sort') === key", arg=sort_key)
        search_url = page.url
        page.reload(wait_until="domcontentloaded")
        assert parse_qs(urlsplit(page.url).query).get("sort") == [sort_key]
        if width < 900:
            mobile_row = page.locator(".mobile-research-row").filter(has_text=code).first
            expect(mobile_row).to_be_visible()
            mobile_row.locator(":scope > summary").click()
        detail_link = page.locator(f'a[href*="/stocks/{code}"]:visible').first
        expect(detail_link).to_be_visible()
        assert token in parse_qs(urlsplit(detail_link.get_attribute("href") or "").query).get("rule", [])
        if evidence_dir:
            detail_link.scroll_into_view_if_needed()
            page.screenshot(path=str(evidence_dir / f"extreme-{field}-{width}-search.png"))
        detail_link.click()
        expect(page.get_by_role("combobox", name="봉 간격", exact=True)).to_have_value("day")
        if width < 900:
            page.get_by_role("button", name="검색결과", exact=True).click()
        page.get_by_role("tab", name="검색결과", exact=True).click()
        result_row = page.locator(f'[data-condition-id="metric:{token}"]')
        expect(result_row).to_have_attribute("data-selected-date", latest_day)
        _expand_search_evidence(result_row)
        current = result_row.locator(".detail-evidence-proof > .detail-panel-comparisons tbody tr").first.locator("td").first
        assert abs(_number_from_text(current.inner_text()) - expected_value) <= .011
        expect(result_row.locator(".detail-evidence-proof")).to_contain_text("52주")
        if evidence_dir:
            page.screenshot(path=str(evidence_dir / f"extreme-{field}-{width}-detail.png"))
        # Legacy dated URLs remain distinct from the latest-only general editor.
        parts = token.split(":")
        parts[6] = "20"
        historical_token = ":".join(parts)
        past_days = [day for day, value in zip(history["dates"][-20:-1], history["columns"][field][-20:-1])
                     if _finite(value) is not None and 0 <= value <= 5]
        historical_day = None
        if past_days:
            page.goto(base_url.rstrip("/") + "/stocks/" + code + "?" + urlencode({"rule": historical_token}), wait_until="domcontentloaded")
            if width < 900:
                page.get_by_role("button", name="검색결과", exact=True).click()
            page.get_by_role("tab", name="검색결과", exact=True).click()
            historical_row = page.locator(f'[data-condition-id="metric:{historical_token}"]')
            _expand_search_evidence(historical_row)
            historical_day = past_days[0]
            historical_row.locator(".search-result-date select").select_option(historical_day)
            expect(historical_row).to_have_attribute("data-selected-date", historical_day)
            current = historical_row.locator(".detail-evidence-proof > .detail-panel-comparisons tbody tr").first.locator("td").first
            actual = _number_from_text(current.inner_text())
            assert abs(actual - independent[(field, historical_day)]) <= .02, "Historical value used another date's extrema"
            if evidence_dir:
                page.screenshot(path=str(evidence_dir / f"extreme-{field}-{width}-historical.png"))
        page.goto(search_url, wait_until="domcontentloaded")
        chip = page.locator(".scanner-chip-row button").filter(has_text="250거래일")
        expect(chip.first).to_be_visible()
        chip.first.click()
        expect(page.locator(".scanner-metric-value, .scanner-metric-summary")).to_have_count(0)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 2")
        results.append({"status": "verified", "width": width, "field": field, "code": code,
                        "latest_date": latest_day, "value": expected_value, "historical_date": historical_day,
                        "calculation_bars": 250, "source_bars": len(dated), "history_dates": len(history["dates"]),
                        "independent_formula": True, "filter_sort_reload_clear": True})
    page.set_viewport_size({"width": 1440, "height": 1000})
    return results


def verify_search_overlay_focus(page: Any, base_url: str, data_root: Path, evidence_dir: Path | None = None) -> list[dict[str, Any]]:
    """Preserve search intent and manual visibility while temporarily isolating a drawing."""
    from playwright.sync_api import expect
    chart = _load_object(data_root / "stocks" / "005930-chart.json")
    close = float(chart["candles"][-1]["close"])
    lower, upper = math.floor(close * .9), math.ceil(close * 1.1)
    rules = [f"current_price:>=:{lower}", f"current_price:<=:{upper}",
             "box20_width:>=:0:metric:::::2", "box_width_pct:>=:0:metric:::::2",
             "box60_width:>=:0:metric:::::2", "rsi14:>=:0:metric:::::2"]
    url = base_url.rstrip("/") + "/stocks/005930?" + urlencode([("rule", rule) for rule in rules])
    records = []
    for width in (1440, 390, 320):
        page.set_viewport_size({"width": width, "height": 1000 if width > 900 else 844})
        page.goto(url, wait_until="domcontentloaded")
        expect(page.locator(".chart-svg").first).to_be_visible(timeout=60000)
        if width <= 900:
            page.locator(".chart-workspace-actions").get_by_role("button", name="검색결과", exact=True).click()
        panel = page.locator("#stock-full-chart-results-panel")
        grouped = panel.locator('.search-result-row[data-condition-id^="price-range:"]')
        expect(grouped).to_have_count(1, timeout=60000)
        _expand_search_evidence(grouped)
        criterion = grouped.locator(".detail-evidence-proof > .detail-panel-comparisons tbody tr").first.locator("td").nth(1)
        expect(criterion).to_contain_text(f"{lower:,}원")
        expect(criterion).to_contain_text(f"{upper:,}원")
        expect(criterion).to_contain_text("양끝 포함")
        assert len(parse_qs(urlsplit(page.url).query).get("rule", [])) == len(rules)
        boxes = panel.locator('.search-result-row[data-condition-id^="metric:box"]')
        expect(boxes).to_have_count(3)
        boxes.last.locator('input[type="checkbox"]').uncheck()
        toggles = panel.locator('.search-result-toggle')
        original = toggles.evaluate_all("nodes => nodes.map(n => n.checked)")
        storage = page.evaluate("JSON.stringify({...localStorage})")
        before_url = page.url
        indicator_count = page.locator(".chart-indicator-pane").count()
        first = boxes.first
        # Focus is an inline row action; verify preservation through its behavior.
        _expand_search_evidence(first)
        focus = first.get_by_role("button", name="이 조건만 보기", exact=True)
        expect(focus).to_be_visible()
        focus.click()
        restore = first.get_by_role("button", name="이전 표시로", exact=True)
        expect(restore).to_have_attribute("aria-pressed", "true")
        assert toggles.evaluate_all("nodes => nodes.map(n => n.checked)") == original, "Temporary focus changed checked selections"
        expect(page.locator(".chart-indicator-pane")).to_have_count(indicator_count)
        if evidence_dir:
            page.screenshot(path=str(evidence_dir / f"search-focus-{width}.png"))
        restore.click()
        assert toggles.evaluate_all("nodes => nodes.map(n => n.checked)") == original, "Focus changed manual visibility"
        assert page.url == before_url and page.evaluate("JSON.stringify({...localStorage})") == storage, "Focus persisted a search or indicator change"
        expect(panel.get_by_role("button", name="전체 보기", exact=True)).to_have_count(0)
        expect(panel.get_by_role("button", name="전체 숨김", exact=True)).to_have_count(0)
        if width <= 900:
            page.keyboard.press("Escape")
            for label in ("검색결과", "차트분석", "종목정보"):
                button = page.locator(".chart-workspace-actions").get_by_role("button", name=label, exact=True)
                expect(button).to_be_visible()
                bounds = button.bounding_box()
                assert bounds and bounds["x"] >= -1 and bounds["x"] + bounds["width"] <= width + 2
            if evidence_dir:
                page.screenshot(path=str(evidence_dir / f"chart-toolbar-{width}.png"))
        for period in (20, 40):
            expect(page.locator(".chart-svg").first).to_contain_text(f"{period}일 박스")
        page.get_by_label("봉 간격", exact=True).first.select_option("week")
        expect(page.get_by_label("봉 간격", exact=True).first).to_have_value("week")
        page.get_by_label("봉 간격", exact=True).first.select_option("day")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 2"), "Chart page overflows"
        records.append({"width": width, "code": "005930", "range": [lower, upper], "focus_restore": True, "search_and_settings_preserved": True})
    return records


def verify_detail_panel_selection(page: Any, base_url: str, evidence_dir: Path | None = None) -> list[dict[str, Any]]:
    """Selected items own legend membership; legend labels only control display."""
    from playwright.sync_api import expect
    results = []
    if evidence_dir:
        evidence_dir.mkdir(parents=True, exist_ok=True)
    saved = page.evaluate("localStorage.getItem('kstock.panel-display.info')")
    try:
        for width in (1440, 390):
            page.set_viewport_size({"width": width, "height": 1000 if width > 900 else 1140})
            page.evaluate("localStorage.removeItem('kstock.panel-display.info')")
            rules = [('rule', 'macd_histogram:>:0:metric:::20::2'), ('rule', 'box20_width:>=:0:metric:::::2')]
            page.goto(base_url.rstrip('/') + '/stocks/005930?' + urlencode(rules), wait_until='domcontentloaded')
            expect(page.locator('.chart-svg').first).to_be_visible()
            # Search evidence now lives only in Search Results. Use a drawable
            # numeric condition for the checkbox/legend membership contract.
            if width <= 900:
                page.get_by_role('button', name='검색결과', exact=True).click()
            else:
                page.get_by_role('tab', name='검색결과', exact=True).click()
            search_panel = page.locator('#stock-full-chart-results-panel')
            condition = search_panel.locator('[data-condition-id^="metric:box20_width:"]').first
            expect(condition.locator('input[type=checkbox]')).to_be_checked()
            label = condition.locator('input').get_attribute('aria-label')
            legend = page.locator('.chart-indicator-active-legend')
            chip = legend.get_by_role('button', name=label, exact=True)
            expect(chip).to_have_count(1)
            # Hiding a selected drawing must not remove its checked membership.
            chip.click()
            expect(chip).to_have_attribute('aria-pressed', 'false')
            expect(condition.locator('input')).to_be_checked()
            condition.locator('input').uncheck()
            expect(chip).to_have_count(0)
            condition.locator('input').check()
            expect(chip).to_have_attribute('aria-pressed', 'true')
            # Indicators are managed in the existing toolbar menu, not Analysis.
            if width <= 900:
                page.get_by_role('button', name='차트분석', exact=True).click()
            else:
                page.get_by_role('tab', name='차트분석', exact=True).click()
            analysis = page.locator('#stock-full-chart-analysis-panel')
            expect(analysis.locator('[data-condition-id^="metric:box20_width:"]')).to_have_count(0)
            expect(analysis.get_by_role('heading', name='지표', exact=True)).to_have_count(0)
            indicator_menu = page.locator('.chart-indicators-menu')
            indicator_menu.locator(':scope > summary').click()
            ma60 = indicator_menu.get_by_role('button', name='MA60', exact=True)
            if ma60.get_attribute('aria-pressed') != 'true':
                ma60.click()
            indicator_menu.locator(':scope > summary').click()
            ma_chip = legend.get_by_role('button', name='MA60 차트 표시', exact=True)
            ma_chip.click()
            expect(ma_chip).to_have_attribute('aria-pressed', 'false')
            indicator_menu.locator(':scope > summary').click()
            expect(ma60).to_have_attribute('aria-pressed', 'true')
            ma60.click()
            expect(ma_chip).to_have_count(0)
            indicator_menu.locator(':scope > summary').click()
            # Recommendations are independent evidence rows with their own labels.
            combo = analysis.locator('[data-condition-id^="analysis:recommendation:"]').first
            if combo.count():
                combo_toggle = combo.locator('input[type="checkbox"]')
                if combo_toggle.count():
                    combo_toggle.check()
                    expect(combo_toggle).to_have_count(1)
                    expect(legend.get_by_role('button', name=combo_toggle.get_attribute('aria-label'), exact=True)).to_have_count(1)
                disclosure = _expand_search_evidence(combo)
                expect(disclosure.locator('.detail-evidence-component').first).to_be_visible()
                expect(disclosure.locator('.detail-evidence-component h4').first).not_to_be_empty()
                combo.locator('.detail-evidence-toggle').click()
                expect(combo.locator('.detail-evidence-toggle')).to_have_attribute('aria-expanded', 'false')
                expect(disclosure).to_be_hidden()
            shape = analysis.locator('[data-condition-id^="analysis:pattern:"] input').first
            if shape.count():
                shape.check()
                shape_chip = legend.get_by_role('button', name=shape.get_attribute('aria-label'), exact=True)
                shape_chip.click()
                expect(shape).to_be_checked()
                expect(shape_chip).to_have_attribute('aria-pressed', 'false')
            close_card = page.get_by_role('button', name='일봉 정보 닫기', exact=True)
            if close_card.is_visible():
                close_card.click()
            page.mouse.move(2, 2)
            if evidence_dir:
                if width <= 900:
                    page.locator('.stock-full-chart-view').evaluate('(el) => el.scrollTop = 0')
                page.screenshot(path=str(evidence_dir / f'A-{width}.png'), full_page=True)
            if width > 900:
                page.set_viewport_size({'width': width, 'height': 1140})
            page.goto(base_url.rstrip('/') + '/stocks/005930', wait_until='domcontentloaded')
            expect(page.locator('.chart-svg').first).to_be_visible()
            if width <= 900:
                page.get_by_role('button', name='종목정보', exact=True).click()
            info_tab = page.get_by_role('tab', name='종목정보', exact=True)
            info_tab.click()
            panel = page.locator('.stock-info-panel')
            toggles = panel.get_by_role('group', name='정보 항목 표시', exact=True)
            expect(toggles.get_by_role('button')).to_have_count(5)
            expect(panel.locator('section[hidden]')).to_have_count(0)
            expect(panel.locator('.stock-info-details[open]')).to_have_count(0)
            expect(panel.locator('.stock-info-pairs dt').filter(has_text='시가총액')).to_have_count(1)
            industry_table = panel.get_by_role('table', name='기간별 산업군 수익률 비교')
            expect(industry_table).to_be_visible()
            expect(industry_table.get_by_role('columnheader', name='산업 평균', exact=True)).to_be_visible()
            industry_mode = panel.get_by_role('group', name='산업군 표 표시 방식')
            industry_mode.get_by_role('button', name='산업 대비 (%p)', exact=True).click()
            expect(industry_mode.get_by_role('button', name='산업 대비 (%p)', exact=True)).to_have_attribute('aria-pressed', 'true')
            assert '%p' in industry_table.inner_text()
            industry_mode.get_by_role('button', name='등락률 (%)', exact=True).click()
            assert '%p' not in industry_table.inner_text()
            def capture(state):
                if evidence_dir:
                    if width > 900:
                        page.locator('.stock-full-chart-rail-body').evaluate('(el) => el.scrollTop = 0')
                        page.screenshot(path=str(evidence_dir / f'C2-{state}-{width}.png'))
                    else:
                        # Expand the capture canvas only; preserve the rendered panel width and content.
                        # A fixed, scrolling ancestor clips a tall element screenshot into blank bands.
                        page.locator('.stock-full-chart-view').evaluate('(el) => el.scrollTop = 0')
                        page.locator('.stock-full-chart-rail').screenshot(path=str(evidence_dir / f'C2-{state}-{width}.png'), style="body { overflow:visible!important; } .stock-full-chart-view { position:absolute!important; height:auto!important; overflow:visible!important; } .stock-full-chart-rail-header { position:static!important; }")
            capture('all')
            chart = toggles.get_by_role('button', name='차트 상태', exact=True)
            chart.focus(); page.keyboard.press('Space')
            expect(chart).to_have_attribute('aria-pressed', 'false')
            expect(panel.locator('#c2-section-chart')).to_be_hidden()
            assert chart.evaluate('(el) => el === document.activeElement')
            for name in ('공매도', '공시'):
                button = toggles.get_by_role('button', name=name, exact=True)
                button.click()
            capture('score-industry')
            # Local storage and native disclosures survive tab navigation and reload.
            page.reload(wait_until='domcontentloaded')
            if width <= 900:
                page.get_by_role('button', name='종목정보', exact=True).click()
            else:
                page.get_by_role('tab', name='종목정보', exact=True).click()
            panel = page.locator('.stock-info-panel');toggles = panel.get_by_role('group', name='정보 항목 표시', exact=True)
            expect(toggles.get_by_role('button', name='차트 상태', exact=True)).to_have_attribute('aria-pressed', 'false')
            for name in ('차트 상태', '공매도', '공시'):
                toggles.get_by_role('button', name=name, exact=True).click()
            for name in ('차트 상태 자세히', '공매도 자세히'):
                panel.get_by_label(name, exact=True).click()
            capture('detail-open')
            for name in ('사용자 점수', '산업군', '차트 상태', '공시'):
                toggles.get_by_role('button', name=name, exact=True).click()
            # Collapsing one section does not reset its own disclosure state.
            toggles.get_by_role('button', name='차트 상태', exact=True).click()
            expect(panel.locator('#c2-section-chart details')).to_have_attribute('open', '')
            toggles.get_by_role('button', name='차트 상태', exact=True).click()
            panel.get_by_label('공매도 자세히', exact=True).click()
            capture('one')
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 2')
            results.append({'width': width, 'status': 'verified', 'legend_membership': True, 'hidden_stays_checked': True, 'persisted_toggles': True, 'disclosure_preserved': True, 'touch_enabled': page.evaluate('navigator.maxTouchPoints > 0')})
    finally:
        page.evaluate("value => value === null ? localStorage.removeItem('kstock.panel-display.info') : localStorage.setItem('kstock.panel-display.info', value)", saved)
    return results


def verify_feature_explanations(page: Any, base_url: str, data_root: Path, field: str = "rsi14", evidence_dir: Path | None = None) -> dict[str, Any]:
    """Exercise saved search value → detail pane → contextual help at both widths."""
    import base64
    import gzip
    index = _load_object(data_root / "chart-analysis.json")
    from scripts.public_search_artifact import read_search_histories
    histories = read_search_histories(data_root, index) or {}
    sample = next(((code, history) for code, history in histories.items()
                   if history.get("dates") and _finite(history.get("columns", {}).get(field, [None])[-1]) is not None), None)
    if sample is None:
        return {"status": "unavailable", "reason": "No observed RSI in this data generation; do not claim RSI search validation."}
    code, history = sample
    value = history["columns"][field][-1]
    token = f"{field}:>=:{0 if field in ('rsi14', 'bbw20') else -1000000000}:metric:::20::2"
    url = base_url.rstrip("/") + "/?" + urlencode({"q": code, "rule": token})
    results = []
    for width in (1440, 390):
        page.set_viewport_size({"width": width, "height": 1000 if width > 900 else 844})
        page.goto(url, wait_until="domcontentloaded")
        reading = page.locator(".scanner-metric-value" if width > 900 else ".scanner-metric-summary").first
        reading.wait_for(state="visible")
        rounded = float(reading.locator("strong").first.inner_text().replace(",", "").replace("%", ""))
        tolerance = .51 if field in ("macd", "macd_histogram") else .051
        if abs(rounded - value) > tolerance:
            raise RuntimeError("Compact result value no longer represents its raw indicator value")
        if "충족" not in reading.inner_text():
            raise RuntimeError("Historical match date was removed from the result row")
        sort_key = "metric:" + token
        if width > 900:
            page.get_by_role("button", name=re.compile(r"^" + ("RSI" if field == "rsi14" else "BBW" if field == "bbw20" else "MACD 막대" if field == "macd_histogram" else "MACD") + r".*정렬$")).click()
        else:
            page.get_by_label("종목검색 정렬 기준", exact=True).select_option(sort_key)
        page.wait_for_function("key => new URLSearchParams(location.search).get('sort') === key", arg=sort_key)
        page.reload(wait_until="domcontentloaded")
        reading.wait_for(state="visible")
        if parse_qs(urlsplit(page.url).query).get("sort") != [sort_key]:
            raise RuntimeError("Selected indicator sort was lost on reload")
        if width <= 900:
            page.locator(".mobile-research-row").filter(has_text=code).first.locator(":scope > summary").click()
        detail_link = page.locator(f'a[href*="/stocks/{code}"]:visible').first
        detail_link.wait_for(state="visible")
        if token not in parse_qs(urlsplit(detail_link.get_attribute("href") or "").query).get("rule", []):
            raise RuntimeError("RSI scanner-to-detail navigation lost its search condition")
        if evidence_dir:
            evidence_dir.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(evidence_dir / f"{field}-{width}-search.png"))
        detail_link.click()
        pane = page.locator(".chart-indicator-pane")
        pane.wait_for(state="visible")
        badge = pane.locator(".chart-indicator-current")
        badge.wait_for(state="visible")
        text = badge.locator("title").text_content() or ""
        numeric = float((badge.locator("text").text_content() or "nan").replace(",", "").replace("%", ""))
        if abs(numeric - value) > 0.02:
            raise RuntimeError(f"Indicator search/chart mismatch for {code}: exported={value}, chart={text}")
        assert not pane.locator('.chart-indicator-reading, input[type="date"]').count()
        assert not pane.get_by_text("읽는 방법 ⓘ", exact=True).count()
        page.get_by_role("combobox", name="봉 간격", exact=True).select_option("week")
        if width <= 900:
            page.get_by_role("button", name="검색결과", exact=True).click()
        page.get_by_role("tab", name="검색결과", exact=True).click()
        result_row = page.locator(f'[data-condition-id="metric:{token}"]')
        _expand_search_evidence(result_row)
        select = result_row.locator(".search-result-date select")
        choices = select.locator("option").evaluate_all("(nodes) => nodes.map(n => n.value)")
        if len(choices) > 1:
            past = choices[-1]
            select.select_option(past)
            from playwright.sync_api import expect
            expect(page.get_by_role("combobox", name="봉 간격", exact=True)).to_have_value("day")
            if width <= 900:
                page.get_by_role("button", name="정보 패널 접기", exact=True).click()
            expected = history["columns"][field][history["dates"].index(past)]
            page.wait_for_function("""({day,value}) => {
              const badge=document.querySelector('.chart-indicator-current');
              return badge?.querySelector('title')?.textContent.replaceAll('-','').includes(day)
                && Math.abs(Number(badge?.querySelector('text')?.textContent.replaceAll(',','').replace('%',''))-value)<.02;
            }""", arg={"day": past, "value": expected})
        if evidence_dir:
            page.screenshot(path=str(evidence_dir / f"{field}-{width}-detail.png"))
        # Both chart surfaces share hover, click pinning and keyboard selection.
        hits = pane.locator('.chart-indicator-hit')
        target = hits.nth(max(0, hits.count() - 3))
        box = target.bounding_box()
        assert box
        px, py = box['x'] + box['width'] / 2, box['y'] + box['height'] / 2
        page.mouse.move(px, py)
        hovered = badge.locator('title').text_content()
        page.mouse.click(px, py)
        page.mouse.move(1, 1)
        assert badge.locator('title').text_content() == hovered, "click did not pin the indicator date/value"
        price = page.locator('.chart-price-surface > .chart-svg').bounding_box()
        assert price
        page.mouse.move(px, price['y'] + price['height'] * .35)
        assert badge.locator('title').text_content() == hovered, "price and indicator hover disagree"
        svg = pane.locator('.chart-indicator-svg')
        svg.focus()
        page.keyboard.press('ArrowRight')
        after_one = badge.locator('title').text_content()
        page.keyboard.press('ArrowRight')
        after_two = badge.locator('title').text_content()
        assert hovered != after_one and after_one != after_two, "keyboard is masked by stale hover"
        results.append({"width": width, "reading": text, "historical_date_selected": choices[-1] if len(choices) > 1 else None,
                        "axis_hover_click_keyboard": True, "redundant_controls_removed": True})
    page.set_viewport_size({"width": 1440, "height": 1000})
    result = {"status": "verified", "code": code, "date": history["dates"][-1], field: value, "viewports": results}
    if field == "rsi14":
        result["additional_indicators"] = {key: verify_feature_explanations(page, base_url, data_root, key, evidence_dir)
                                            for key in ("macd", "macd_histogram", "bbw20")}
        result["conditional_displays"] = verify_search_driven_displays(page, base_url, code, evidence_dir)
        result["readability_changelog"] = verify_readability_changelog(page, base_url, evidence_dir)
        result["timeframes"] = verify_chart_timeframes(page, base_url, data_root, evidence_dir)
        result["period_pattern_search"] = verify_period_pattern_search(page, base_url, data_root, evidence_dir)
        result["search_availability"] = verify_search_availability(page, base_url, data_root, evidence_dir)
        result["range_measurement"] = verify_range_measurement(page, base_url, data_root, evidence_dir)
        result["adx_split"] = verify_adx_split_chart(page, base_url, data_root, evidence_dir)
        result["long_term_extreme_search"] = verify_long_term_extreme_search(page, base_url, data_root, evidence_dir)
        result["search_overlay_focus"] = verify_search_overlay_focus(page, base_url, data_root, evidence_dir)
        result["as_of_view"] = verify_as_of_view(page, base_url, data_root, evidence_dir)
        result["detail_panel_selection"] = verify_detail_panel_selection(page, base_url, evidence_dir)
    return result


def verify_as_of_view(page: Any, base_url: str, data_root: Path, evidence_dir: Path | None = None) -> list[dict[str, Any]]:
    """Chart replay: later closes disappear, quote follows the source, play advances by the chosen bars, exit returns to latest."""
    from playwright.sync_api import expect
    manifest = _load_object(data_root / "manifest.json")
    available = manifest.get("chart_history", {}).get("stocks", {})
    code = "005930" if "005930" in available else next(iter(available))
    history = _load_object(data_root.parent / available[code]["path"])
    closes = {str(bar["date"]).replace("-", "")[:8]: float(bar["close"]) for bar in history["candles"] if bar.get("close")}
    sessions = sorted(closes)
    results = []
    def rendered_last() -> str:
        labels = page.locator(".candle-selectable").evaluate_all("nodes => nodes.map(n => n.getAttribute('aria-label') || '')")
        return max("20" + digits[:6] for digits in (re.sub(r"\D", "", label) for label in labels) if len(digits) >= 6)
    def quote_close() -> float:
        return _number_from_text(page.locator(".stock-full-chart-quote strong").first.inner_text())
    for width in (1440, 390):
        page.set_viewport_size({"width": width, "height": 950 if width > 900 else 844})
        page.goto(base_url.rstrip("/") + "/stocks/" + code)
        page.wait_for_function("!document.querySelector('.chart-history-status')")
        nodes = page.locator(".candle-selectable")
        expect(nodes.first).to_be_visible()
        target = nodes.nth(nodes.count() - 40)
        target.focus(); page.keyboard.press("Enter")
        card = page.locator(".chart-selected-candle")
        expect(card).to_be_visible()
        card.get_by_role("button", name="여기서 재생").click()
        controls = page.locator(".chart-replay")
        controls.get_by_role("button", name="일시정지", exact=True).click()
        start = rendered_last()
        assert start < sessions[-1] and abs(quote_close() - closes[start]) <= 1, (start, quote_close())
        settings = controls.get_by_role("button", name=re.compile("^재생 설정"))
        settings.click()
        controls.get_by_role("radio", name="5봉씩 이동", exact=True).click()
        controls.get_by_role("radio", name="속도 2배", exact=True).click()
        box = controls.bounding_box()
        assert box and box["x"] + box["width"] <= width + 1 and box["height"] <= 40, box
        if evidence_dir:
            evidence_dir.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(evidence_dir / f"replay-menu-{width}.png"))
        page.keyboard.press("Escape")
        expect(settings).to_contain_text("2× · 5봉")
        assert rendered_last() == start
        controls.get_by_role("button", name="재생", exact=True).click()
        page.wait_for_timeout(800)
        controls.get_by_role("button", name="일시정지", exact=True).click()
        played = rendered_last()
        moved = sessions.index(played) - sessions.index(start)
        assert moved >= 5 and (moved % 5 == 0 or played == sessions[-2]), (start, played, moved)
        assert abs(quote_close() - closes[played]) <= 1
        page.get_by_role("combobox", name="봉 간격", exact=True).select_option(label="주봉")
        expect(controls).to_be_visible()
        assert rendered_last() <= played
        if evidence_dir:
            page.screenshot(path=str(evidence_dir / f"replay-{width}.png"))
        page.get_by_role("combobox", name="봉 간격", exact=True).select_option(label="일봉")
        controls.get_by_role("button", name="재생 끝내기", exact=True).click()
        expect(controls).to_have_count(0)
        assert rendered_last() == sessions[-1], (rendered_last(), sessions[-1])
        overflow = page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
        assert overflow <= 1, overflow
        results.append({"width": width, "start": start, "played_to": played, "bars_moved": moved, "close": closes[played], "latest": sessions[-1]})
    page.set_viewport_size({"width": 1440, "height": 1000})
    return results


def _industry_comparison_fixture(data_root: Path) -> dict[str, Any]:
    """Independent mean/return evidence from the accepted published cohort."""
    board = _load_object(data_root / "longterm-summary.json")
    scan = _load_object(data_root / "scan-snapshot.json")
    manifest = _load_object(data_root / "manifest.json")
    accepted = {str(row.get("code") or "") for row in manifest.get("stock_exports", [])}
    groups = json.loads((ROOT / "config/industry_groups.json").read_text(encoding="utf-8"))
    official_parent = {label: group["key"] for group in groups for label in group["industries"]}
    identities = {}
    for row in scan.get("rows", []):
        code = str(row.get("code") or "")
        if code not in accepted:
            continue
        identity = str(row.get("rs_group_key") or "").strip()
        if not identity.startswith("industry:") or not identity[9:].strip():
            identity = str(row.get("group_key") or "").strip()
        official = identity[9:].strip() if identity.startswith("industry:") else ""
        identities[code] = (official_parent.get(official, official) if official else "other", official)
    members = {}
    for row in board.get("candidates", []):
        code = str(row.get("code") or "").strip().upper()
        if re.fullmatch(r"A[0-9]{6}", code):
            code = code[1:]
        if code in identities:
            group, official = identities[code]
            members[code] = {**row, "group": group, "official": official}
    periods = ("12m", "6m", "3m", "1m", "5d")
    def mean(cohort: list[dict[str, Any]], period: str) -> float | None:
        values = [_finite(row.get(f"return_{period}_pct")) for row in cohort]
        finite = [value for value in values if value is not None]
        return sum(finite) / len(finite) if finite else None
    cohorts = {}
    for row in members.values():
        cohorts.setdefault(row["group"], []).append(row)
    return {"members": members, "cohorts": cohorts,
            "baseline": {period: mean(list(members.values()), period) for period in periods},
            "means": {group: {period: mean(rows, period) for period in periods}
                      for group, rows in cohorts.items() if group != "other"}}


def verify_industry_workspace(page: Any, base_url: str, data_root: Path, evidence_dir: Path | None = None) -> dict[str, Any]:
    """Select a lower-table company, inspect upper tabs and verify published return readings."""
    from playwright.sync_api import expect
    fixture = _industry_comparison_fixture(data_root)
    eligible = [key for key, rows in fixture["cohorts"].items()
                if key != "other" and len(rows) > 1 and key in fixture["means"]]
    if not eligible:
        return {"status": "unavailable", "reason": "No classified cohort with two accepted stocks"}
    group = "logistics" if "logistics" in eligible else eligible[0]
    group_config = json.loads((ROOT / "config/industry_groups.json").read_text(encoding="utf-8"))
    labels = {item["key"]: item["label"] for item in group_config}
    label = labels.get(group, group)
    by_name = {}
    for code, row in fixture["members"].items():
        by_name.setdefault((row["group"], str(row.get("name") or code)), code)
    periods = ("12m", "6m", "3m", "1m", "5d")
    records = []
    if evidence_dir:
        evidence_dir.mkdir(parents=True, exist_ok=True)

    def assert_reading(text: str, value: float | None, context: str, tolerance: float = .065) -> None:
        if value is None:
            assert text.strip() in {"미관측", "–", "-"}, f"Missing history became a number: {context}: {text}"
        elif "<" in text:
            assert abs(value) < .1, f"Small-number display hides a larger value: {context}"
            assert ("−" in text or "-" in text) == (value < 0), context
        else:
            actual = _number_from_text(text.replace("−", "-"))
            assert abs(actual - value) <= tolerance, f"{context}: rendered {actual}, published {value}"

    def row_code(row: Any, cohort: str) -> str:
        name = row.locator(".public-industry-stock-name").inner_text().strip()
        assert not re.search(r"\b\d{6}\b", row.locator("th").inner_text()), "Stock code is shown in the row"
        return by_name[(cohort, name)]

    for width in (1440, 390):
        page.set_viewport_size({"width": width, "height": 1000 if width > 900 else 844})
        page.goto(base_url.rstrip("/") + "/longterm/" + group, wait_until="domcontentloaded")
        sidebar = page.locator('aside[aria-label="산업 선택"]')
        region = lambda name: page.get_by_role("region", name=f"{name} 종목 비교", exact=True)
        expect(region(label)).to_be_visible()
        if width > 900:
            expect(sidebar.locator(".public-industry-state-group.is-open")).to_have_count(1)
            expect(sidebar.locator('li button[aria-current="true"]')).to_have_text(label)
        assert urlsplit(page.url).path.endswith("/" + group), "Industry route lost identity"
        chart = page.get_by_role("region", name="기간별 수익률 비교", exact=True)
        stock_rows = page.locator(".public-industry-stock-row")
        expect(stock_rows.first).to_be_visible()
        expect(page.locator(".public-industry-row-control")).to_have_count(0)
        expect(page.locator(".public-industry-judgment, .public-industry-reason")).to_have_count(0)
        first_code = row_code(stock_rows.first, group)
        second_code = row_code(stock_rows.nth(1), group)
        first, second = fixture["members"][first_code], fixture["members"][second_code]
        first_button = page.get_by_role("button", name=f"{first['name']} 기업 선택", exact=True)
        second_button = page.get_by_role("button", name=f"{second['name']} 기업 선택", exact=True)
        tabs = page.get_by_role("tablist", name="선택 기업 정보", exact=True)
        returns_tab = tabs.get_by_role("tab", name="수익률", exact=True)
        table = page.get_by_role("region", name="종목 비교표", exact=True)
        row_count = stock_rows.count()
        expect(first_button).to_have_attribute("aria-pressed", "true")
        expect(stock_rows.filter(has=page.locator('button[aria-pressed="true"]'))).to_have_count(1)
        expect(chart.locator(".public-industry-plot-series.is-stock")).to_have_count(1)
        expect(chart.locator(".public-industry-plot-series")).to_have_count(2)
        expect(chart.get_by_role("checkbox", name="산업 평균", exact=True)).to_be_checked()
        expect(chart.get_by_role("checkbox", name="전체 후보 평균", exact=True)).not_to_be_checked()
        # Extended interaction QA belongs to an explicit local evidence run,
        # not another daily-publication blocker.
        if evidence_dir:
            for tab_name in ("종목 정보",):
                tabs.get_by_role("tab", name=tab_name, exact=True).click()
                expect(first_button).to_have_attribute("aria-pressed", "true")
                expect(page.locator(".public-industry-facts > .company-fact")).to_have_count(8)
                expect(page.locator(".public-industry-facts dt")).to_have_text(["시가총액", "PER", "PBR", "ROE", "14일 ATR", "거래량 배율", "공매도 거래량 비중", "대차잔고 5일 변화"])
                expect(tabs.get_by_role("tab")).to_have_count(2)
                more = page.locator(".public-industry-more > summary")
                more.focus()
                page.keyboard.press("Enter")
                expect(page.locator(".public-industry-more")).to_have_attribute("open", "")
                expect(page.locator(".public-industry-more-facts > .company-fact")).to_have_count(8)
                page.keyboard.press("Enter")
                expect(table).to_be_visible()
                expect(stock_rows).to_have_count(row_count)
            tabs.get_by_role("tab", name="종목 정보", exact=True).focus()
            page.keyboard.press("ArrowRight")
            expect(returns_tab).to_be_focused()
            expect(returns_tab).to_have_attribute("aria-selected", "true")
        stock_rows.first.locator("td").first.click()
        expect(first_button).to_have_attribute("aria-pressed", "true")
        expect(page.locator(".public-industry-stock-row.is-selected")).to_have_count(1)
        expect(region(label).locator(".public-industry-stock-link strong")).to_have_text(first["name"])
        detail = page.get_by_role("link", name=f"{first['name']} 자세히 보기", exact=True)
        assert urlsplit(detail.get_attribute("href") or "").path == f"/stocks/{first_code}"
        company_series = chart.get_by_role("checkbox", name="선택 기업", exact=True)
        industry_series = chart.get_by_role("checkbox", name="산업 평균", exact=True)
        baseline_series = chart.get_by_role("checkbox", name="전체 후보 평균", exact=True)
        expect(company_series).to_be_checked()
        expect(industry_series).to_be_checked()
        expect(baseline_series).not_to_be_checked()
        if evidence_dir:
            company_series.uncheck()
            expect(chart.locator(".public-industry-plot-series.is-stock")).to_have_count(0)
            company_series.check()
        baseline_series.check()
        readings = []
        for index, period in enumerate(periods):
            chart.locator(".public-industry-period-target").nth(index).click()
            expected = {"stock": _finite(first.get(f"return_{period}_pct")),
                        "industry": fixture["means"][group][period],
                        "baseline": fixture["baseline"][period]}
            for series, value in expected.items():
                text = chart.locator(f".public-industry-chart-legend .is-{series} strong").inner_text()
                assert_reading(text, value, f"{width}/{first_code}/{period}/{series}")
            relative = None if expected["stock"] is None or expected["industry"] is None else expected["stock"] - expected["industry"]
            assert_reading(stock_rows.first.locator(".public-industry-return-value").nth(index).inner_text(), expected["stock"], f"{period}/absolute return")
            readings.append({"period": period, **expected, "relative": relative})
        finite_count = sum(_finite(first.get(f"return_{period}_pct")) is not None for period in periods)
        expect(chart.locator(".public-industry-plot-series.is-stock circle")).to_have_count(finite_count)
        chart.get_by_role("button", name="산업 대비 (%p)", exact=True).click()
        for index, reading in enumerate(readings):
            assert_reading(table.locator(".public-industry-stock-row.is-selected .public-industry-return-value").nth(index).inner_text(), reading["relative"], f"{reading['period']}/percentage-point difference")
            chart.locator(".public-industry-period-target").nth(index).click()
            industry_value, baseline_value = reading["industry"], reading["baseline"]
            expected = {"stock": reading["relative"], "industry": None if industry_value is None else 0,
                        "baseline": None if industry_value is None or baseline_value is None else baseline_value - industry_value}
            for series, value in expected.items():
                text = chart.locator(f".public-industry-chart-legend .is-{series} strong").inner_text()
                # This line subtracts two means rounded to two decimals by the
                # projection, then one decimal by the shared industry reader.
                # Each operand can differ by .055; stock differences keep .065.
                tolerance = .115 if series == "baseline" else .065
                assert_reading(text, value, f"{width}/{first_code}/{reading['period']}/{series}/relative", tolerance)
                if value is not None:
                    assert text.endswith("%p"), text
        if evidence_dir:
            industry_series.uncheck()
            expect(chart.locator(".public-industry-plot-series.is-industry")).to_have_count(0)
            for tab_name in ("종목 정보",):
                tabs.get_by_role("tab", name=tab_name, exact=True).click()
                expect(first_button).to_have_attribute("aria-pressed", "true")
                expect(page.locator(".public-industry-stock-row.is-selected")).to_have_count(1)
                expect(table).to_be_visible()
                expect(stock_rows).to_have_count(row_count)
            page.get_by_role("button", name="상단 접기", exact=True).click()
            expand = page.get_by_role("button", name="상단 펼치기", exact=True)
            expect(expand).to_have_attribute("aria-expanded", "false")
            expect(tabs).to_be_hidden()
            expect(table).to_be_visible()
            expand.click()
            expect(tabs.get_by_role("tab", name="종목 정보", exact=True)).to_have_attribute("aria-selected", "true")
            returns_tab.click()
            expect(first_button).to_have_attribute("aria-pressed", "true")
            expect(chart.get_by_role("button", name="산업 대비 (%p)", exact=True)).to_have_attribute("aria-pressed", "true")
            expect(company_series).to_be_checked()
            expect(industry_series).not_to_be_checked()
            expect(baseline_series).to_be_checked()
            industry_series.check()
        baseline_series.uncheck()
        chart.get_by_role("button", name="등락률 (%)", exact=True).click()
        chart.locator(".public-industry-period-target").nth(2).focus()
        page.keyboard.press("ArrowRight")
        expect(chart.locator(".public-industry-period-target").nth(3)).to_have_attribute("aria-pressed", "true")
        page.get_by_label("수익률 그래프 도움말", exact=True).click()
        expect(page.get_by_role("tooltip")).to_contain_text("시장지수가 아닙니다")
        page.keyboard.press("Escape")
        expect(page.get_by_role("tooltip")).to_have_count(0)
        second_button.focus()
        page.keyboard.press("Enter")
        expect(second_button).to_have_attribute("aria-pressed", "true")
        expect(first_button).to_have_attribute("aria-pressed", "false")
        expect(chart.locator(".public-industry-plot-series.is-stock")).to_have_count(1)
        expect(page.get_by_role("link", name=f"{second['name']} 자세히 보기", exact=True)).to_be_visible()
        if evidence_dir:
            page.screenshot(path=str(evidence_dir / f"industry-returns-{width}.png"), full_page=True)
            tabs.get_by_role("tab", name="종목 정보", exact=True).click()
            expect(second_button).to_have_attribute("aria-pressed", "true")
            expect(page.locator(".public-industry-facts > .company-fact")).to_have_count(8)
            page.screenshot(path=str(evidence_dir / f"industry-info-{width}.png"), full_page=True)
            returns_tab.click()
            expect(second_button).to_have_attribute("aria-pressed", "true")
        page.get_by_role("button", name=f"{second['name']} 선택 해제", exact=True).click()
        expect(chart.locator(".public-industry-plot-series")).to_have_count(2)
        expect(page.get_by_role("link", name=re.compile("자세히 보기$"))).to_have_count(0)
        stock_rows.first.locator("td").first.click()
        expect(first_button).to_have_attribute("aria-pressed", "true")
        search = page.get_by_role("searchbox", name="종목 검색", exact=True)
        search.fill(second["name"])
        expect(stock_rows).to_have_count(1)
        expect(second_button).to_have_attribute("aria-pressed", "true")
        expect(chart.locator(".public-industry-plot-series.is-stock")).to_have_count(1)
        second_button.click()
        expect(region(label).locator(".public-industry-stock-link strong")).to_have_text(second["name"])
        if width > 900:
            expect(sidebar.locator('li button[aria-current="true"]')).to_have_text(label)
        page.reload(wait_until="domcontentloaded")
        expect(search).to_have_value(second["name"])
        expect(stock_rows).to_have_count(1)
        expect(second_button).to_have_attribute("aria-pressed", "true")
        search.fill("")
        month_header = table.locator("thead th").filter(has=page.get_by_role("button", name=re.compile("^1개월")))
        expect(month_header).to_have_attribute("aria-sort", "descending")
        expect(table.get_by_role("button", name=re.compile("^판단"))).to_have_count(0)
        # A legacy judgment bookmark maps to the existing numeric 1-month column.
        page.goto(base_url.rstrip("/") + "/longterm/" + group + "?stock_sort=judgment&stock_dir=asc", wait_until="domcontentloaded")
        expect(month_header).to_have_attribute("aria-sort", "ascending")
        six_month_sort = table.get_by_role("button", name=re.compile("^6개월"))
        # `has` resolves inside each header; a table-rooted locator would
        # incorrectly look for another table region nested inside that header.
        six_month_header = table.locator("thead th").filter(
            has=page.get_by_role("button", name=re.compile("^6개월"))
        )
        six_month_sort.click()
        assert parse_qs(urlsplit(page.url).query).get("stock_sort") == ["industry_excess_return_6m_pct"]
        page.reload(wait_until="domcontentloaded")
        expect(six_month_header).to_have_attribute("aria-sort", "descending")
        selected_before_sort = page.locator(".public-industry-stock-link strong").inner_text()
        six_month_sort.click()
        expect(six_month_header).to_have_attribute("aria-sort", "ascending")
        expect(page.locator(".public-industry-stock-link strong")).to_have_text(selected_before_sort)
        six_month_sort.click()
        top_code = row_code(stock_rows.first, group)
        top = fixture["members"][top_code]
        page.get_by_role("button", name=f"{top['name']} 기업 선택", exact=True).click()
        chart.locator(".public-industry-period-target").nth(3).click()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 2"), "Industry page overflows horizontally"
        if evidence_dir:
            page.screenshot(path=str(evidence_dir / f"industry-comparison-{width}.png"))
            if width > 900:
                page.locator(".public-industry-workspace").screenshot(path=str(evidence_dir / "industry-comparison-patch.png"))
        page.get_by_role("link", name=f"{top['name']} 자세히 보기", exact=True).click()
        expect(page.locator(".chart-svg").first).to_be_visible(timeout=60_000)
        assert urlsplit(page.url).path == f"/stocks/{top_code}"
        page.go_back(wait_until="domcontentloaded")
        expect(region(label)).to_be_visible()
        if width <= 900:
            page.get_by_role("button", name="산업 목록으로 돌아가기", exact=True).click()
            expect(sidebar).to_be_visible()
            if evidence_dir:
                page.screenshot(path=str(evidence_dir / f"industry-list-{width}.png"))
        if True:
            closed = sidebar.locator(".public-industry-state-group:not(.is-open) h2 button").first
            closed.click()
            expect(sidebar.locator(".public-industry-state-group.is-open")).to_have_count(1)
            target = sidebar.locator(".public-industry-state-group.is-open li button").first
            other_label = target.inner_text().strip()
            other_key = {v: k for k, v in labels.items()}.get(other_label, other_label)
            target.click()
            expect(region(other_label)).to_be_visible()
            other_code = row_code(stock_rows.first, other_key)
            assert fixture["members"][other_code]["group"] == other_key
            other_button = page.get_by_role("button", name=f"{fixture['members'][other_code]['name']} 기업 선택", exact=True)
            expect(other_button).to_have_attribute("aria-pressed", "true")
            expect(chart.locator(".public-industry-plot-series.is-stock")).to_have_count(1)
            other_button.click()
            expect(other_button).to_have_attribute("aria-pressed", "true")
        records.append({"width": width, "industry": group, "stock": first_code, "replacement": second_code,
                        "readings": readings, "lower_selection_tabs_series_sort_search_detail_link": True})
    page.set_viewport_size({"width": 1440, "height": 1000})
    return {"status": "verified", "viewports": records}


def _verify_publication_surfaces(
    page: Any, base_url: str, code: str, *, timeout_ms: int,
) -> list[dict[str, Any]]:
    """One shared loading budget; no data-dependent interaction/feature matrix."""
    deadline = time.monotonic() + min(180_000, max(60_000, 3 * timeout_ms)) / 1000

    def remaining() -> int:
        budget = int((deadline - time.monotonic()) * 1000)
        if budget <= 0:
            raise RuntimeError("publication page checks exceeded their shared loading budget")
        return min(timeout_ms, budget)

    surfaces = [
        ("/", "#scanner-search-input"),
        ("/rs", ".rs-workspace"),
        ("/longterm", ".public-industry-workspace"),
        ("/anomaly", ".anomaly-hub-table-shell"),
        (f"/stocks/{code}", ".chart-svg"),
    ]
    results = []
    # Mobile needs the same critical content, not a second feature test matrix.
    for width in (1440, 390):
        page.set_viewport_size({"width": width, "height": 1000 if width > 900 else 844})
        for route, selector in surfaces:
            if width <= 900 and route == "/anomaly":
                selector = ".anomaly-hub"
            response = page.goto(urljoin(base_url.rstrip("/") + "/", route.lstrip("/")),
                                 wait_until="domcontentloaded", timeout=remaining())
            if response is None or response.status != 200:
                raise RuntimeError(f"critical public route unavailable: {route} status={None if response is None else response.status}")
            page.locator(selector).first.wait_for(state="visible", timeout=remaining())
            # Wait for actual loaded content, not just a route shell/loading label.
            ready = {
                "/": "!!document.querySelector('.scanner-data-table tbody tr, .mobile-research-row')",
                "/rs": "!!document.querySelector('[data-screen=lead-lag-desktop], [data-screen=lead-lag-mobile]') || [...document.querySelectorAll('.rs-workspace [role=status]')].some(el => el.innerText.trim() && !/불러오는|불러오지 못/.test(el.innerText))",
                "/anomaly": "!!document.querySelector('.anomaly-hub-table tbody tr')",
            }.get(route, "true")
            page.wait_for_function(
                f"() => ({ready}) && !!document.querySelector('#root')?.innerText.trim()",
                timeout=remaining(),
            )
            results.append({"route": route, "width": width, "status": response.status, "rendered": True})
    return results


def verify_site(
    *,
    base_url: str,
    data_root: Path,
    timeout_ms: int,
    screenshot_path: Path,
    profile: str = "ui-fast",
) -> dict[str, Any]:
    try:
        from playwright.sync_api import expect, sync_playwright, TimeoutError as PlaywrightTimeoutError
    except ImportError as exc:
        raise RuntimeError(
            r"Playwright is required: .\.venv\Scripts\python.exe -m pip install playwright"
        ) from exc

    if profile not in {"ui-fast", "full"}:
        raise ValueError("browser profile must be ui-fast or full")
    # Assertion waits have their own default; share the configured bounded
    # loading budget with page operations, including cold sealed-data reads.
    expect.set_options(timeout=timeout_ms)
    scan = _load_object(data_root / "scan-snapshot.json")
    manifest = _load_object(data_root / "manifest.json")
    rows = [row for row in scan.get("rows", []) if isinstance(row, dict)]
    if not rows:
        raise RuntimeError("browser harness has no accepted stock rows")
    declared_universe_count = int(manifest.get("common_universe_count") or 0)
    universe_count = len(rows)
    warnings: list[str] = []
    if declared_universe_count != universe_count:
        warnings.append(
            f"manifest/scan count differs but accepted rows remain usable: manifest={declared_universe_count} scan={universe_count}"
        )
    if any(
        key in manifest
        for key in ("simulation_replay", "simulation_feature_tape_set", "candidate_weight_policy")
    ):
        raise RuntimeError("public manifest still exposes removed simulation artifacts")

    accepted_codes = {str(item.get("code")) for item in manifest.get("stock_exports", []) if isinstance(item, dict)}
    accepted_rows = [row for row in rows if str(row.get("code")) in accepted_codes]
    search_row = _choose_search_row(accepted_rows)
    requests: list[str] = []
    failed_requests: list[str] = []
    console_errors: list[str] = []
    optional_disclosure_warnings: list[dict[str, str]] = []
    runtime_writes: list[str] = []
    private_requests: list[str] = []
    asset_errors: list[str] = []
    page_errors: list[str] = []
    checks: dict[str, Any] = {"warnings": warnings}

    with sync_playwright() as playwright:
        browser = _launch_browser(playwright)
        checks["browser_location"] = LAST_BROWSER_LOCATION
        context = browser.new_context(viewport={"width": 1440, "height": 1000}, has_touch=False)

        def public_request_only(route: Any) -> None:
            request = route.request
            path = urlsplit(request.url).path
            if re.search(r"/api/(?:autotrade|account|orders|execution|broker)(?:/|$)", path):
                private_requests.append(request.url)
                route.abort()
            elif "/api/" in path and request.method not in {"GET", "HEAD", "OPTIONS"}:
                runtime_writes.append(request.url)
                route.abort()
            elif path.endswith("/kas/static/ba.min.js"):
                route.fulfill(status=200, content_type="application/javascript", body="/* AdFit QA: no network ads */")
            else:
                route.fallback()

        context.route("**/*", public_request_only)
        context.on("request", lambda request: requests.append(request.url))
        base_origin = (urlsplit(base_url).scheme, urlsplit(base_url).netloc)

        def own_origin(url: str) -> bool:
            parsed = urlsplit(url)
            return (parsed.scheme, parsed.netloc) == base_origin

        def observe_asset_failure(url: str, detail: str) -> None:
            if own_origin(url):
                asset_errors.append(f"{detail} {url}")
            else:
                warnings.append(f"optional external asset unavailable: {detail} {url}")

        context.on("response", lambda response: observe_asset_failure(response.url, str(response.status))
                   if response.request.resource_type in {"script", "stylesheet"} and response.status >= 400 else None)
        context.on("requestfailed", lambda request: observe_asset_failure(request.url, str(request.failure))
                   if request.resource_type in {"script", "stylesheet"} and request.failure != "net::ERR_ABORTED" else None)
        page = context.new_page()
        page.set_default_timeout(timeout_ms)
        page.on("pageerror", lambda error: page_errors.append(str(error)))
        page.on("requestfailed", lambda request: failed_requests.append(request.url))
        removed_route_404_verified = False
        def observe_console(message: Any) -> None:
            if message.type != "error":
                return
            url = str(message.location.get("url", ""))
            if urlsplit(url).scheme in {"http", "https"} and not own_origin(url) and message.text.startswith("Failed to load resource:"):
                warnings.append(f"optional external resource unavailable: {url}")
                return
            if "404" in message.text and url.rstrip("/") == base_url.rstrip("/") + "/simulation":
                return
            # Chromium reports an empty-body404 navigation from its internal error
            # document. Admit it only after the removed route's HTTP404 is proven.
            if removed_route_404_verified and "404" in message.text and url == "chrome-error://chromewebdata/":
                return
            path = urlsplit(url).path
            if (path == "/data/company-fundamentals.json" and "404" in message.text
                    and urlsplit(url).netloc == urlsplit(base_url).netloc):
                # Older coherent data bundles predate this optional snapshot;
                # the reader explicitly renders unavailable facts for HTTP404.
                checks.setdefault("optional_company_fundamentals_warnings", []).append(
                    {"url": url, "message": message.text})
                return
            optional_static = re.fullmatch(r"/data/disclosures/[0-9]{6}\.json", path) and "404" in message.text
            optional_api = re.fullmatch(r"/api/stocks/[0-9]{6}/disclosures", path) and any(
                f"status of {code}" in message.text for code in (404, 500))
            if optional_static or optional_api:
                optional_disclosure_warnings.append({"url": url, "message": message.text})
                return
            console_errors.append(message.text)
        page.on("console", observe_console)
        try:
            checks["publication_pages"] = _verify_publication_surfaces(
                page, base_url, str(search_row["code"]), timeout_ms=timeout_ms)
            if profile == "full":
                page.set_viewport_size({"width": 1440, "height": 1000})
                rs_row = _choose_rs_row(rows)
                print("Browser smoke: optional ad device matrix", file=sys.stderr, flush=True)
                try:
                    checks["adfit_device_separation"] = _verify_adfit_devices(browser, base_url, str(search_row["code"]), timeout_ms=timeout_ms)
                except PlaywrightTimeoutError as exc:
                    # This optional device/resize matrix must not block daily data.
                    # Primary navigation, mobile drawer/overlap and API boundaries
                    # below still run and still fail closed on unusable content.
                    checks["adfit_device_separation"] = {"completed": False, "error": str(exc),
                                                          "traceback": traceback.format_exc()}
                    warnings.append("optional ad device matrix timed out; core page checks still required")
                else:
                    ad_warning_count = sum(len(record["warnings"])
                                           for records in checks["adfit_device_separation"].values() for record in records)
                    if ad_warning_count:
                        warnings.append(f"optional ad layout observations: {ad_warning_count}; see adfit_device_separation")
                print("Browser smoke: core page/search/filter checks", file=sys.stderr, flush=True)
                page.goto(base_url.rstrip("/") + "/", wait_until="domcontentloaded")
                search = page.locator("#scanner-search-input")
                search.wait_for(state="visible")
                page.locator(".scanner-data-table tbody tr").first.wait_for(state="visible")

                checks["compact_scanner_filters"] = _verify_compact_scanner_filters(page, base_url, rows)

                search.fill(str(search_row["code"]))
                code_row = page.locator(".scanner-data-table tbody tr", has_text=str(search_row["code"])).first
                code_row.wait_for(state="visible")
                checks["stock_code_search"] = {
                    "code": search_row["code"],
                    "name": search_row["name"],
                    "row_text": code_row.inner_text(),
                }
                if str(search_row["name"]) not in checks["stock_code_search"]["row_text"]:
                    raise RuntimeError("stock-code search returned a row without the expected name")

                search.fill(str(search_row["name"]))
                name_row = page.locator(".scanner-data-table tbody tr", has_text=str(search_row["code"])).first
                name_row.wait_for(state="visible")
                checks["stock_name_search"] = {"query": search_row["name"], "matched_code": search_row["code"]}

                search.fill(str(rs_row["code"]))
                # Bind to the component, not a column number that moves with new factors.
                rs_display = page.locator(".scanner-data-table tbody tr", has_text=str(rs_row["code"])).first.locator(
                    'td[data-label="선행·후행"] strong'
                ).first
                rs_display.wait_for(state="visible")
                initial_rs = _number_from_text(rs_display.inner_text())
                total_display = page.locator(".scanner-data-table tbody tr", has_text=str(rs_row["code"])).first.locator("td:nth-child(3)")
                initial_total_text = total_display.inner_text()

                page.get_by_role("button", name="기준 설정").click()
                control = page.locator('input[aria-label="선행·후행"]')
                control.wait_for(state="visible")
                _set_range(control, 100)
                _wait_for(lambda: float(control.input_value()) >= 99.9, detail="daily lead-lag outer weight")
                panel = page.locator("#public-parameter-settings-panel")
                panel.get_by_role("button", name="취소", exact=True).click()
                if total_display.inner_text() != initial_total_text:
                    raise RuntimeError("cancelled draft changed the scanner score")
                page.get_by_role("button", name="기준 설정", exact=True).click()
                _set_range(page.locator('input[aria-label="선행·후행"]'), 100)
                panel.get_by_role("button", name="적용", exact=True).click()
                _wait_for(lambda: "사용자 점수" in page.locator(".scanner-data-table thead").inner_text(), detail="daily lead-lag outer weight consumer application")
                if abs(_number_from_text(rs_display.inner_text()) - initial_rs) > 0.1:
                    raise RuntimeError("outer weight must not mutate the daily lead-lag component")
                checks["rs_parameter_recompute"] = {
                    "code": rs_row["code"], "daily_score": initial_rs,
                    "outer_weight_applied": True, "legacy_inner_controls": False,
                    "total_before": initial_total_text, "total_after": total_display.inner_text(),
                }
                page.get_by_role("button", name="기준 설정", exact=True).click()
                page.get_by_role("button", name="기본값 복원", exact=True).click()
                panel.get_by_role("button", name="적용", exact=True).click()
                print("Browser smoke: four-factor parity and mobile surfaces", file=sys.stderr, flush=True)
                _verify_four_factor_parity(page, base_url, rows, checks, data_root)

                _verify_ui_fast_surfaces(
                    page=page,
                    base_url=base_url,
                    data_root=data_root,
                    rows=rows,
                    checks=checks,
                )
                checks["feature_explanations"] = verify_feature_explanations(page, base_url, data_root)
                checks["industry_workspace"] = verify_industry_workspace(page, base_url, data_root)
                _verify_central_anomaly_route_propagation(
                    page=page,
                    base_url=base_url,
                    checks=checks,
                )
            print("Browser smoke: removed-route and private-boundary checks", file=sys.stderr, flush=True)
            removed_url = urljoin(base_url.rstrip("/") + "/", "simulation")
            response = context.request.get(removed_url)
            if response is None or response.status != 404:
                raise RuntimeError(
                    "removed /simulation route must return HTTP 404: "
                    f"status={None if response is None else response.status}"
                )
            removed_route_404_verified = True
            try:
                page.goto(removed_url, wait_until="domcontentloaded")
            except Exception as exc:
                # Chromium may reject navigation to Vite's empty-body404 even
                # though the HTTP response is correctly404. Do not accept any
                # other navigation failure, or a200/redirect as removal.
                if "net::ERR_HTTP_RESPONSE_CODE_FAILURE" not in str(exc):
                    raise
            if page.get_by_role("heading", name="시뮬레이션", exact=True).count():
                raise RuntimeError("removed simulation UI is still rendered")
            simulation_requests = [
                url
                for url in requests
                if "/api/simulation/" in url or "/data/simulation/" in url
            ]
            if simulation_requests:
                raise RuntimeError(
                    f"removed simulation artifacts were requested: {simulation_requests}"
                )
            checks["simulation_removed"] = {
                "status": response.status,
                "artifact_requests": simulation_requests,
            }
            severe_console_errors = [
                message
                for message in console_errors
                if "favicon" not in message.lower()
                and "react devtools" not in message.lower()
                and not message.startswith("Failed to load resource: net::ERR_CONNECTION_REFUSED")
            ]
            if private_requests or runtime_writes:
                raise RuntimeError("public browser attempted a private runtime or API write path")
            if asset_errors or page_errors:
                raise RuntimeError(f"critical public assets/runtime failed: {asset_errors + page_errors}")
            if severe_console_errors:
                raise RuntimeError(f"browser console errors: {severe_console_errors}")
            checks["browser_runtime_writes"] = runtime_writes
            checks["optional_disclosure_warnings"] = optional_disclosure_warnings
            checks["expected_static_fallback_failures"] = [
                url for url in failed_requests if "/api/scan/snapshot" in url
            ]
        except Exception:
            screenshot_path.parent.mkdir(parents=True, exist_ok=True)
            try:
                page.screenshot(path=str(screenshot_path), full_page=False, timeout=10_000)
            except Exception as capture_error:
                print(f"Diagnostic screenshot unavailable: {capture_error}", file=sys.stderr)
            raise
        finally:
            context.close()
            browser.close()

    return {
        "ok": True,
        "profile": profile,
        "base_url": base_url.rstrip("/"),
        "universe_count": universe_count,
        "checks": checks,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:4275")
    parser.add_argument("--data-root", type=Path, default=ROOT / "public-web" / "public" / "data")
    # The shared Linux publisher can yield CPU to trading; keep usability
    # assertions bounded without treating a short scheduling delay as failure.
    parser.add_argument("--timeout-ms", type=int, default=60_000 if sys.platform.startswith("linux") else 20_000)
    parser.add_argument("--profile", choices=("ui-fast", "full"), default="ui-fast")
    parser.add_argument("--output", type=Path, default=ROOT / "tmp" / "kstock_public_site_browser.json")
    parser.add_argument("--failure-screenshot", type=Path, default=ROOT / "tmp" / "kstock_public_site_browser_failure.png")
    args = parser.parse_args()
    try:
        result = verify_site(
            base_url=args.base_url,
            data_root=args.data_root.resolve(),
            timeout_ms=max(5_000, args.timeout_ms),
            screenshot_path=args.failure_screenshot.resolve(),
            profile=args.profile,
        )
    except Exception as exc:  # noqa: BLE001 - harness must emit one operator-readable failure.
        traceback.print_exc(file=sys.stderr)
        result = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(result, ensure_ascii=True))
        return 1
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    # PowerShell may decode native stdout with a legacy console code page.
    # JSON escapes preserve Korean exactly without depending on that encoding.
    print(json.dumps(result, ensure_ascii=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
