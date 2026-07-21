from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from shared.testing.strategy_fixture_utils import load_fixture_config
from shared.testing.strategy_report import build_replay_report, replay_report_to_dict
from shared.testing.strategy_report_compare import compare_report_sets, comparison_to_dict
from shared.testing.strategy_replay import replay_strategy_fixture


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run strategy replay reports over fixed fixture files.")
    parser.add_argument("--config", default="tests/fixtures/strategy/fixture_config.json")
    parser.add_argument("--fixture-dir", default="tests/fixtures/strategy/daily")
    parser.add_argument("--max-holding-bars", type=int, default=20)
    parser.add_argument("--min-total-score", type=float, default=0.0)
    parser.add_argument("--include-trades", action="store_true")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--baseline", default="")
    parser.add_argument("--fail-on-regression", action="store_true")
    return parser.parse_args()


def _format_line(report_dict: dict) -> str:
    return (
        f"{report_dict['code']} "
        f"signals={report_dict['total_signals']} "
        f"trades={report_dict['total_trades']} "
        f"win_rate={report_dict['win_rate_pct']:.2f}% "
        f"avg_r={report_dict['average_r']:.4f} "
        f"max_loss_r={report_dict['max_loss_r']:.4f} "
        f"setups={','.join(sorted(report_dict['setup_breakdown'].keys())) or '-'}"
    )


def main() -> int:
    args = _parse_args()
    fixture_dir = Path(args.fixture_dir)
    reports = []

    for spec in load_fixture_config(args.config):
        fixture_path = fixture_dir / f"{spec.code}.pkl"
        replay = replay_strategy_fixture(
            fixture_path=fixture_path,
            code=spec.code,
            name=spec.name,
            group_key=spec.group_key,
            rs_score=spec.rs_score,
        )
        report = build_replay_report(
            replay,
            max_holding_bars=args.max_holding_bars,
            min_total_score=args.min_total_score,
        )
        reports.append(replay_report_to_dict(report, include_trades=args.include_trades))

    comparison = None
    if args.baseline:
        baseline_payload = json.loads(Path(args.baseline).read_text(encoding="utf-8"))
        comparison = compare_report_sets(
            current_reports=reports,
            baseline_reports=list(baseline_payload.get("reports") or []),
        )

    if args.json:
        payload = {"reports": reports}
        if comparison is not None:
            payload["comparison"] = comparison_to_dict(comparison)
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 1 if comparison is not None and args.fail_on_regression and not comparison.ok else 0

    for report in reports:
        print(_format_line(report))
    if comparison is not None:
        if comparison.ok:
            print("baseline comparison: OK")
        else:
            print("baseline comparison: REGRESSION")
            for item in comparison.regressions:
                print(f"- {item.reason}")
    return 1 if comparison is not None and args.fail_on_regression and not comparison.ok else 0


if __name__ == "__main__":
    raise SystemExit(main())
