from __future__ import annotations

import unittest
from unittest import mock

import universe_kr_template as template
from shared.models.market import SymbolMeta


class ShortTermUniverseTemplateTest(unittest.TestCase):
    def test_build_default_universe_extends_manual_universe_up_to_2500_target(self) -> None:
        manual = [
            SymbolMeta(code=f"{index:06d}", name=f"Manual {index}", group_key="other")
            for index in range(100)
        ]
        auto = [
            SymbolMeta(code=f"{100000 + index:06d}", name=f"Auto {index}", group_key="other")
            for index in range(2600)
        ]

        with (
            mock.patch.object(template, "_load_manual_universe", return_value=manual),
            mock.patch.object(template, "_load_auto_universe", return_value=auto),
        ):
            universe = template.build_default_universe()

        self.assertEqual(len(universe), 2500)
        self.assertEqual(universe[0].name, "Manual 0")
        self.assertEqual(universe[99].name, "Manual 99")
        self.assertEqual(universe[100].name, "Auto 0")

    def test_build_default_universe_expands_to_2500_target(self) -> None:
        curated = [
            SymbolMeta(code=f"{index:06d}", name=f"Curated {index}", group_key="other")
            for index in range(100)
        ]
        auto = [
            SymbolMeta(code=f"{100000 + index:06d}", name=f"Auto {index}", group_key="other")
            for index in range(2600)
        ]

        with (
            mock.patch.object(template, "UNIVERSE_KR", curated),
            mock.patch.object(template, "_load_manual_universe", return_value=[]),
            mock.patch.object(template, "_load_auto_universe", return_value=auto),
        ):
            universe = template.build_default_universe()

        self.assertEqual(template.AUTO_UNIVERSE_TARGET, 2500)
        self.assertEqual(len(universe), 2500)
        self.assertEqual(len({meta.code for meta in universe}), 2500)


if __name__ == "__main__":
    unittest.main()
