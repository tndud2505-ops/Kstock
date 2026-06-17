from __future__ import annotations
import time
from pathlib import Path
from playwright.sync_api import sync_playwright

CHATGPT_URL_DEFAULT = "https://chatgpt.com/"
INPUT_SELECTORS = [
    'input[type="file"]',
    'input[accept*=".pdf"]',
    'input[accept*="image"]',
]
PROMPT_SELECTORS = [
    'textarea',
    '[contenteditable="true"]',
]
SEND_SELECTORS = [
    'button[data-testid*="send"]',
    'button[aria-label*="Send"]',
    'button[aria-label*="전송"]',
]


class BrowserBridge:
    def __init__(self, cdp_url: str, chat_url: str, logger):
        self.cdp_url = cdp_url
        self.chat_url = chat_url
        self.logger = logger
        self.playwright = None
        self.browser = None
        self.context = None
        self.page = None

    def __enter__(self):
        self.playwright = sync_playwright().start()
        self.browser = self.playwright.chromium.connect_over_cdp(self.cdp_url)
        contexts = self.browser.contexts
        if not contexts:
            raise RuntimeError("CDP 연결은 되었지만 BrowserContext가 없습니다.")
        self.context = contexts[0]
        self.page = self._find_or_open_chatgpt_tab()
        return self

    def __exit__(self, _exc_type, _exc, _tb):
        try:
            if self.browser:
                self.browser.close()
        finally:
            if self.playwright:
                self.playwright.stop()

    def _find_or_open_chatgpt_tab(self):
        pages = self.context.pages
        for p in pages:
            try:
                if "chatgpt.com" in p.url:
                    p.bring_to_front()
                    return p
            except Exception:
                continue
        p = self.context.new_page()
        p.goto(self.chat_url, wait_until="domcontentloaded")
        p.wait_for_timeout(3000)
        return p

    def upload_files(self, files: list[Path]) -> bool:
        if not files:
            return False
        for sel in INPUT_SELECTORS:
            try:
                self.page.locator(sel).first.set_input_files([str(f) for f in files])
                self.logger.info(f"파일 input 업로드 성공: selector={sel}")
                return True
            except Exception as e:
                self.logger.info(f"파일 input 업로드 실패: selector={sel}, error={e}")
        return False

    def send_prompt(self, text: str) -> bool:
        last_error = None
        for sel in PROMPT_SELECTORS:
            try:
                loc = self.page.locator(sel).first
                loc.click(timeout=3000)
                try:
                    loc.fill(text)
                except Exception:
                    loc.press_sequentially(text)
                time.sleep(0.5)
                for bsel in SEND_SELECTORS:
                    try:
                        self.page.locator(bsel).first.click(timeout=2000)
                        self.logger.info(f"프롬프트 전송 성공: send_selector={bsel}")
                        return True
                    except Exception as e:
                        last_error = e
                loc.press("Control+Enter")
                self.logger.info("프롬프트 전송 성공: Control+Enter")
                return True
            except Exception as e:
                last_error = e
                continue
        self.logger.error(f"프롬프트 전송 실패: {last_error}")
        return False
