from __future__ import annotations

import json
import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
TYPE_PATH = ROOT / "KIWOMWEB" / "src" / "types" / "longterm.ts"
API_PATH = ROOT / "KIWOMWEB" / "src" / "api" / "longtermApi.ts"
UNIVERSE_AUDIT_TAB_PATH = ROOT / "KIWOMWEB" / "src" / "pages" / "longterm" / "UniverseAuditTab.tsx"


class LongTermUiContractTest(unittest.TestCase):
    def read(self, path: Path) -> str:
        return path.read_text(encoding="utf-8")

    def test_universe_audit_tab_is_manual_universe_integrity_focused(self) -> None:
        content = self.read(UNIVERSE_AUDIT_TAB_PATH)
        for token in (
            "Manual universe integrity audit",
            "manual-universe integrity",
            "daily-cache readiness",
            "Duplicate codes",
            "Missing required fields",
            "invalid group_key",
        ):
            self.assertIn(token, content)
        for token in (
            "phase_target_1500",
            "mapping_expansion_linkage",
            "taxonomy_review_batch",
            "logLongTermExpansionBatchExport",
            "remaining_unresolved_taxonomy_count",
        ):
            self.assertNotIn(token, content)

    def test_longterm_universe_audit_type_exposes_manual_only_fields(self) -> None:
        content = self.read(TYPE_PATH)
        for token in (
            "manual_universe_count?: number;",
            "last_manual_universe_sync_at?: string | null;",
            "duplicate_codes?: string[];",
            "invalid_group_keys?: Record<string, number>;",
            "missing_required_fields?: Array<{",
            "integrity?: {",
        ):
            self.assertIn(token, content)

    def test_longterm_api_helper_no_longer_exports_legacy_batch_logger(self) -> None:
        content = self.read(API_PATH)
        self.assertIn("fetchLongTermUniverseAudit", content)
        self.assertNotIn("logLongTermExpansionBatchExport", content)
        self.assertNotIn('"/api/longterm/universe-audit/log-batch-export"', content)

    def test_longterm_label_map_covers_manual_universe_group_keys(self) -> None:
        content = self.read(ROOT / "KIWOMWEB" / "src" / "pages" / "longterm" / "longtermLabels.ts")
        manual_rows = json.loads((ROOT / "data" / "manual_universe_kr.json").read_text(encoding="utf-8"))
        label_keys = set(re.findall(r'^\s*(?:"([^"]+)"|([a-z0-9_]+)):\s*"[^"]+"', content, re.M))
        flattened_label_keys = {quoted or bare for quoted, bare in label_keys if (quoted or bare)}
        manual_group_keys = {str(row.get("group_key", "")).strip() for row in manual_rows if str(row.get("group_key", "")).strip()}
        missing = sorted(key for key in manual_group_keys if key not in flattened_label_keys)
        self.assertEqual([], missing, f"missing label mappings for manual group keys: {missing}")


if __name__ == "__main__":
    unittest.main()
