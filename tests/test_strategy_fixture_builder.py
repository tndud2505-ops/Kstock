import pickle
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from shared.testing.strategy_fixture_utils import build_fixture_set, load_fixture_config


class StrategyFixtureBuilderTests(unittest.TestCase):
    def test_build_fixture_set_normalizes_and_trims_daily_cache(self) -> None:
        config_path = ROOT / "tests" / "fixtures" / "strategy" / "fixture_config.json"
        source_dir = ROOT / "tests" / "fixtures" / "strategy" / "raw_daily_cache"

        config = load_fixture_config(config_path)

        with tempfile.TemporaryDirectory() as temp_dir:
            output_dir = Path(temp_dir)
            manifest = build_fixture_set(config=config, source_dir=source_dir, output_dir=output_dir)

            self.assertEqual(len(manifest["fixtures"]), 3)

            first = manifest["fixtures"][0]
            fixture_path = output_dir / first["filename"]
            self.assertTrue(fixture_path.exists())

            with fixture_path.open("rb") as fh:
                df = pickle.load(fh)

            self.assertEqual(list(df.columns), ["date", "open", "high", "low", "close", "volume"])
            self.assertGreater(len(df), 100)
            self.assertGreaterEqual(df["date"].iloc[0], first["start_date"])
            self.assertLessEqual(df["date"].iloc[-1], first["end_date"])


if __name__ == "__main__":
    unittest.main()
