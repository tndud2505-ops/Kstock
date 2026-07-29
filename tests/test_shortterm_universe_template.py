from __future__ import annotations

import unittest
from unittest import mock

import universe_kr_template as template
from shared.models.market import SymbolMeta


class ShortTermUniverseTemplateTest(unittest.TestCase):
    def test_build_default_universe_returns_tradable_core_only(self) -> None:
        manual = [
            SymbolMeta(code="000001", name="Manual 1", market="KOSPI", industry="테스트", group_key="other"),
            SymbolMeta(code="000002", name="Manual 2", market="KOSDAQ", industry="테스트", group_key="other"),
        ]

        with mock.patch.object(template, "load_tradable_core_universe", return_value=manual):
            universe = template.build_default_universe()

        self.assertEqual([meta.code for meta in universe], ["000001", "000002"])

    def test_build_default_universe_propagates_tradable_core_failure(self) -> None:
        with mock.patch.object(
            template,
            "load_tradable_core_universe",
            side_effect=RuntimeError("tradable core missing"),
        ):
            with self.assertRaisesRegex(RuntimeError, "tradable core missing"):
                template.build_default_universe()

    def test_build_master_universe_keeps_reference_master_available(self) -> None:
        manual = [SymbolMeta(code="000001", name="Master", group_key="other")]
        with mock.patch.object(template, "_load_manual_universe", return_value=manual):
            universe = template.build_master_universe()
        self.assertEqual([meta.code for meta in universe], ["000001"])


if __name__ == "__main__":
    unittest.main()
