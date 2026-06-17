from __future__ import annotations

import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
API_SERVER_PATH = ROOT / "platform" / "api" / "api_server.py"
PRESETS_PATH = ROOT / "shared" / "config" / "presets.py"


def _slice_lines(path: Path, start: int, end: int) -> str:
    lines = path.read_text(encoding="utf-8").splitlines()
    return "\n".join(lines[start - 1 : end])


class EncodingGuardTest(unittest.TestCase):
    def test_api_server_user_facing_label_blocks_use_ascii_unicode_escapes(self) -> None:
        option_block = _slice_lines(API_SERVER_PATH, 127, 179)
        alias_block = _slice_lines(API_SERVER_PATH, 442, 449)
        sort_block = _slice_lines(API_SERVER_PATH, 7807, 7816)

        for token in (
            r'{"value": "", "label": "\uC804\uCCB4"}',
            r'{"value": "BULLISH", "label": "\uC815\uBC30\uC5F4"}',
            r'{"value": "cross_up", "label": "\uC0C1\uD5A5 \uB3CC\uD30C"}',
            r'{"value": 3, "label": "\uCD5C\uADFC 3\uC77C"}',
            r'"date": ["\uC77C\uC790", "\uB0A0\uC9DC", "date", "Date"]',
            r'"close": ["\uD604\uC7AC\uAC00", "\uC885\uAC00", "close", "Close"]',
            r'{"value": "total_score", "label": "\uC885\uD569 \uC810\uC218"}',
            r'{"value": "gap20", "label": "20\uC77C\uC120 \uC774\uACA9"}',
        ):
            self.assertIn(token, option_block + "\n" + alias_block + "\n" + sort_block)

        for bad in ("\ufffd", "??"):
            self.assertNotIn(bad, option_block)
            self.assertNotIn(bad, alias_block)
            self.assertNotIn(bad, sort_block)

    def test_presets_file_keeps_ascii_unicode_escape_keys_for_korean_labels(self) -> None:
        content = PRESETS_PATH.read_text(encoding="utf-8")
        for token in (
            r'"\uADE0\uD615\uD615": RecommendationWeights',
            r'"RS \uC6B0\uC120\uD615": RecommendationWeights',
            r'"\uCD08\uAE30\uBC18\uC804\uD615": FilterCriteria',
            r'"\uB3CC\uD30C\uB300\uAE30\uD615": FilterCriteria',
            r'recent_drop_recovery_event="\uBC15\uC2A4 \uC0C1\uB2E8 \uADFC\uC811"',
            r'recent_ma_event="\uC815\uBC30\uC5F4 \uCD5C\uADFC 10\uC77C"',
        ):
            self.assertIn(token, content)

        for bad in ("\ufffd", "??"):
            self.assertNotIn(bad, content)


if __name__ == "__main__":
    unittest.main()
