from __future__ import annotations

import argparse
import json
from math import ceil
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_INPUT_PATH = ROOT / "data" / "manual_universe_kr_2000_candidates.json"
DEFAULT_OUTPUT_DIR = ROOT / "output" / "manual_universe_2000_batches"
DEFAULT_BATCH_SIZE = 50


def _load_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def split_batches(*, input_path: Path, output_dir: Path, batch_size: int = DEFAULT_BATCH_SIZE) -> list[Path]:
    payload = _load_json(input_path)
    items = [item for item in payload.get("items", []) if isinstance(item, dict)]
    total_batches = ceil(len(items) / max(1, int(batch_size)))
    created: list[Path] = []

    for batch_index in range(total_batches):
        start = batch_index * batch_size
        end = start + batch_size
        batch_items = items[start:end]
        batch_payload = {
            "schema_version": 1,
            "batch_id": f"manual-universe-2000-{batch_index + 1:02d}",
            "batch_index": batch_index + 1,
            "batch_size": len(batch_items),
            "total_batches": total_batches,
            "selection_policy": payload.get("selection_policy"),
            "selection_priority": payload.get("selection_priority") or [],
            "items": [
                {
                    **item,
                    "classification_status": "pending",
                    "proposed_group_key": "",
                    "proposed_industry": "",
                    "proposed_market": "",
                    "evidence_summary": "",
                    "evidence_urls": [],
                }
                for item in batch_items
            ],
        }
        output_path = output_dir / f"manual_universe_2000_batch_{batch_index + 1:02d}.json"
        _write_json(output_path, batch_payload)
        created.append(output_path)
    return created


def main() -> int:
    parser = argparse.ArgumentParser(description="Split frozen 858 manual-universe candidates into classification batches.")
    parser.add_argument("--input", default=str(DEFAULT_INPUT_PATH))
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT_DIR))
    parser.add_argument("--batch-size", type=int, default=DEFAULT_BATCH_SIZE)
    args = parser.parse_args()

    created = split_batches(
        input_path=Path(args.input),
        output_dir=Path(args.output_dir),
        batch_size=max(1, int(args.batch_size)),
    )
    print(
        json.dumps(
            {
                "output_dir": str(Path(args.output_dir)),
                "batch_count": len(created),
                "first_batch": str(created[0]) if created else None,
                "last_batch": str(created[-1]) if created else None,
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
