from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCRIPT_PATH = ROOT / "scripts" / "run_longterm_issue_weekly_sync.py"


def _load_module(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise AssertionError(f"Unable to load module from: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class LongTermIssueWeeklySyncScriptTest(unittest.TestCase):
    def test_resolve_default_weekly_codes_prefers_explicit_codes(self) -> None:
        module = _load_module(SCRIPT_PATH, "run_longterm_issue_weekly_sync_test")

        resolved = module._resolve_default_weekly_codes(  # type: ignore[attr-defined]
            {"005930": {"code": "005930"}, "000660": {"code": "000660"}},
            explicit_codes=["015760", "005930"],
            max_codes=1,
        )

        self.assertEqual(resolved, ["015760"])

    def test_resolve_default_weekly_codes_falls_back_to_universe_when_no_explicit_codes(self) -> None:
        module = _load_module(SCRIPT_PATH, "run_longterm_issue_weekly_sync_test_fallback")

        resolved = module._resolve_default_weekly_codes(  # type: ignore[attr-defined]
            {
                "005930": {"code": "005930", "name": "삼성전자"},
                "000660": {"code": "000660", "name": "SK하이닉스"},
                "015760": {"code": "015760", "name": "한국전력"},
            },
            explicit_codes=[],
            max_codes=2,
        )

        self.assertEqual(resolved, ["005930", "000660"])

    def test_resolve_default_weekly_codes_prioritizes_positions_and_default_watchlist_within_universe(self) -> None:
        module = _load_module(SCRIPT_PATH, "run_longterm_issue_weekly_sync_test_priority")

        resolved = module._resolve_default_weekly_codes(  # type: ignore[attr-defined]
            {
                "005930": {"code": "005930", "name": "Samsung Electronics"},
                "000660": {"code": "000660", "name": "SK hynix"},
                "015760": {"code": "015760", "name": "KEPCO"},
                "058650": {"code": "058650", "name": "Seya Holdings"},
            },
            explicit_codes=[],
            preferred_codes=["015760", "058650", "999999", "005930"],
            max_codes=3,
        )

        self.assertEqual(resolved, ["015760", "058650", "005930"])

    def test_load_watchlist_codes_reads_default_user_only(self) -> None:
        module = _load_module(SCRIPT_PATH, "run_longterm_issue_weekly_sync_test_watchlist")

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "watchlist.json"
            path.write_text(
                json.dumps(
                    {
                        "schema_version": 1,
                        "users": {
                            "default": [
                                {"code": "005930", "name": "Samsung Electronics"},
                                {"code": "000660", "name": "SK hynix"},
                            ],
                            "test_user": [
                                {"code": "035420", "name": "NAVER"},
                            ],
                        },
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            resolved = module._load_watchlist_codes(path)  # type: ignore[attr-defined]

        self.assertEqual(resolved, ["005930", "000660"])

    def test_load_position_codes_reads_position_map_keys(self) -> None:
        module = _load_module(SCRIPT_PATH, "run_longterm_issue_weekly_sync_test_positions")

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "positions.json"
            path.write_text(
                json.dumps(
                    {
                        "positions": {
                            "015760": {"qty": 2},
                            "005930": {"qty": 1},
                        }
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            resolved = module._load_position_codes(path)  # type: ignore[attr-defined]

        self.assertEqual(resolved, ["015760", "005930"])


if __name__ == "__main__":
    unittest.main()
