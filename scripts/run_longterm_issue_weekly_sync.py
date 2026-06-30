from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import TYPE_CHECKING


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

if TYPE_CHECKING:
    from domains.events.watchlist_event_service_application import GoogleNewsRssProvider
    from domains.longterm.issue_classification_application import LongTermIssueClassifier
    from domains.longterm.issue_collection_application import LongTermIssueCollector
    from domains.longterm.issue_weekly_sync_application import run_weekly_issue_sync
    from domains.longterm.research_service_application import LongTermResearchService
    from domains.longterm.research_store_infra import LongTermIssueQueueStore, LongTermResearchStore


DEFAULT_STATE_PATH = ROOT / "cache" / "longterm_issue_weekly_sync_state.json"
DEFAULT_QUEUE_PATH = ROOT / "cache" / "longterm_issue_queue.json"
DEFAULT_OUTPUT_PATH = ROOT / "output" / "longterm_issue_weekly_sync_latest.json"
DEFAULT_DAILY_CACHE_DIR = ROOT / "cache" / "daily"
DEFAULT_BOARD_PATH = ROOT / "cache" / "longterm_research.json"
DEFAULT_TAXONOMY_PATH = ROOT / "config" / "longterm_industry_taxonomy.json"
DEFAULT_THEME_TAXONOMY_PATH = ROOT / "config" / "longterm_theme_taxonomy.json"
DEFAULT_ISSUE_POLICY_PATH = ROOT / "config" / "longterm_issue_classification_policy.json"
DEFAULT_UNIVERSE_PATH = ROOT / "cache" / "universe_today.json"
DEFAULT_WATCHLIST_PATH = ROOT / "cache" / "watchlist.json"
DEFAULT_POSITIONS_PATH = ROOT / "cache" / "positions.json"
DEFAULT_WATCHLIST_USER = "default"


def _load_longterm_dependencies():
    from domains.events.watchlist_event_service_application import GoogleNewsRssProvider
    from domains.longterm.issue_classification_application import LongTermIssueClassifier
    from domains.longterm.issue_collection_application import LongTermIssueCollector
    from domains.longterm.issue_weekly_sync_application import run_weekly_issue_sync
    from domains.longterm.research_service_application import LongTermResearchService
    from domains.longterm.research_store_infra import LongTermIssueQueueStore, LongTermResearchStore

    return {
        "GoogleNewsRssProvider": GoogleNewsRssProvider,
        "LongTermIssueClassifier": LongTermIssueClassifier,
        "LongTermIssueCollector": LongTermIssueCollector,
        "LongTermIssueQueueStore": LongTermIssueQueueStore,
        "LongTermResearchService": LongTermResearchService,
        "LongTermResearchStore": LongTermResearchStore,
        "run_weekly_issue_sync": run_weekly_issue_sync,
    }


def _universe_by_code(universe_path: Path) -> dict[str, dict]:
    if not universe_path.is_file():
        payload = {"items": []}
    else:
        try:
            payload = json.loads(universe_path.read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError, TypeError, ValueError):
            payload = {"items": []}
    items = payload.get("items") if isinstance(payload, dict) else []
    result: dict[str, dict] = {}
    for item in items or []:
        if not isinstance(item, dict):
            continue
        code = str(item.get("code") or "").strip()
        if code:
            result[code] = item
    return result


def _normalize_codes(values: list[str] | tuple[str, ...] | None) -> list[str]:
    normalized: list[str] = []
    seen: set[str] = set()
    for raw in values or []:
        code = str(raw).strip().upper()
        if not code or code in seen:
            continue
        seen.add(code)
        normalized.append(code)
    return normalized


def _load_watchlist_codes(path: Path, *, user_id: str = DEFAULT_WATCHLIST_USER) -> list[str]:
    if not path.is_file():
        return []
    try:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return []
    users = payload.get("users") if isinstance(payload, dict) else None
    items = users.get(user_id) if isinstance(users, dict) else None
    if not isinstance(items, list):
        return []
    return _normalize_codes([str(item.get("code") or "") for item in items if isinstance(item, dict)])


def _load_position_codes(path: Path) -> list[str]:
    if not path.is_file():
        return []
    try:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return []
    positions = payload.get("positions") if isinstance(payload, dict) else None
    if isinstance(positions, dict):
        return _normalize_codes(list(positions.keys()))
    if isinstance(positions, list):
        return _normalize_codes([str(item.get("code") or "") for item in positions if isinstance(item, dict)])
    return []


def _resolve_default_weekly_codes(
    universe_by_code: dict[str, dict],
    *,
    explicit_codes: list[str] | None,
    preferred_codes: list[str] | None = None,
    max_codes: int,
) -> list[str]:
    selected = _normalize_codes(explicit_codes)
    if selected:
        return selected[: max(1, int(max_codes))]
    fallback_codes = _normalize_codes(list(universe_by_code.keys()))
    if not fallback_codes:
        return _normalize_codes(preferred_codes)[: max(1, int(max_codes))]
    allowed_codes = set(fallback_codes)
    prioritized_codes = [code for code in _normalize_codes(preferred_codes) if code in allowed_codes]
    return _normalize_codes(prioritized_codes + fallback_codes)[: max(1, int(max_codes))]


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the long-term weekly issue queue collector/classifier sync.")
    parser.add_argument("--queue", default=str(DEFAULT_QUEUE_PATH))
    parser.add_argument("--state", default=str(DEFAULT_STATE_PATH))
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT_PATH))
    parser.add_argument("--board", default=str(DEFAULT_BOARD_PATH))
    parser.add_argument("--daily-cache-dir", default=str(DEFAULT_DAILY_CACHE_DIR))
    parser.add_argument("--taxonomy", default=str(DEFAULT_TAXONOMY_PATH))
    parser.add_argument("--theme-taxonomy", default=str(DEFAULT_THEME_TAXONOMY_PATH))
    parser.add_argument("--issue-policy", default=str(DEFAULT_ISSUE_POLICY_PATH))
    parser.add_argument("--universe", default=str(DEFAULT_UNIVERSE_PATH))
    parser.add_argument("--watchlist", default=str(DEFAULT_WATCHLIST_PATH))
    parser.add_argument("--positions", default=str(DEFAULT_POSITIONS_PATH))
    parser.add_argument("--watchlist-user", default=DEFAULT_WATCHLIST_USER)
    parser.add_argument("--theme-id", action="append", dest="theme_ids", default=[])
    parser.add_argument("--code", action="append", dest="codes", default=[])
    parser.add_argument("--include-stock-events", action="store_true", default=None)
    parser.add_argument("--max-themes", type=int, default=5)
    parser.add_argument("--max-codes", type=int, default=20)
    parser.add_argument("--expected-weekday", type=int, default=2, help="Python weekday, Wednesday=2")
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()

    deps = _load_longterm_dependencies()
    service = deps["LongTermResearchService"](
        daily_cache_dir=Path(args.daily_cache_dir),
        store=deps["LongTermResearchStore"](Path(args.board)),
        taxonomy_path=Path(args.taxonomy),
        theme_taxonomy_path=Path(args.theme_taxonomy),
        issue_policy_path=Path(args.issue_policy),
    )
    universe_by_code = _universe_by_code(Path(args.universe))
    collector = deps["LongTermIssueCollector"](
        theme_taxonomy=service.theme_taxonomy,
        universe_by_code=universe_by_code,
        provider=deps["GoogleNewsRssProvider"](),
    )
    classifier = deps["LongTermIssueClassifier"](
        theme_taxonomy=service.theme_taxonomy,
        issue_policy=service.issue_policy,
    )
    preferred_codes = _load_position_codes(Path(args.positions)) + _load_watchlist_codes(
        Path(args.watchlist),
        user_id=str(args.watchlist_user or DEFAULT_WATCHLIST_USER).strip() or DEFAULT_WATCHLIST_USER,
    )
    resolved_codes = _resolve_default_weekly_codes(
        universe_by_code,
        explicit_codes=list(args.codes or []),
        preferred_codes=preferred_codes,
        max_codes=max(1, int(args.max_codes)),
    )
    effective_include_stock_events = bool(args.include_stock_events) if args.include_stock_events is not None else bool(resolved_codes)
    effective_include_theme_news = True if args.theme_ids or not list(args.codes or []) else False

    result = deps["run_weekly_issue_sync"](
        collector=collector,
        classifier=classifier,
        queue_store=deps["LongTermIssueQueueStore"](Path(args.queue)),
        state_path=Path(args.state),
        expected_weekday=max(0, min(6, int(args.expected_weekday))),
        force=bool(args.force),
        save_results=True,
        theme_ids=list(args.theme_ids or []),
        codes=resolved_codes,
        include_theme_news=effective_include_theme_news,
        include_stock_events=effective_include_stock_events,
        max_themes=max(1, int(args.max_themes)),
        max_codes=max(1, int(args.max_codes)),
    )
    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": result.get("status"), "output": str(output_path)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
