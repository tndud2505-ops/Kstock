from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
REVIEWS_DIR = ROOT / "docs" / "strategy_reviews"
INDEX_PATH = REVIEWS_DIR / "review-index.md"


def _extract_value(text: str, labels: tuple[str, ...]) -> str:
    for label in labels:
        match = re.search(rf"^\s*-\s*{re.escape(label)}\s*:\s*(.*)$", text, re.MULTILINE | re.IGNORECASE)
        if match:
            value = match.group(1).strip()
            return value or "-"
    return "-"


def _first_nonempty_bullet_after(text: str, heading: str) -> str:
    pattern = re.compile(rf"^###\s+{re.escape(heading)}\s*$", re.MULTILINE | re.IGNORECASE)
    match = pattern.search(text)
    if not match:
        return "-"
    rest = text[match.end() :]
    next_heading = re.search(r"^###\s+", rest, re.MULTILINE)
    block = rest[: next_heading.start()] if next_heading else rest
    for line in block.splitlines():
        stripped = line.strip()
        if stripped.startswith("-") and ":" in stripped:
            value = stripped.split(":", 1)[1].strip()
            if value:
                return value
        if stripped.startswith("-") and len(stripped) > 1:
            return stripped[1:].strip()
    return "-"


def _date_from_path(path: Path) -> str:
    match = re.match(r"(\d{4}-\d{2}-\d{2})", path.name)
    return match.group(1) if match else "-"


def _row_for_review(path: Path) -> dict[str, str]:
    text = path.read_text(encoding="utf-8", errors="replace")
    realized = _extract_value(text, ("Realized PnL", "realized_pnl", "실현손익"))
    unrealized = _extract_value(text, ("Unrealized PnL", "unrealized_pnl", "평가손익"))
    total_buys = _extract_value(text, ("Total buys", "total_buys", "총 매수"))
    total_sells = _extract_value(text, ("Total sells", "total_sells", "총 매도"))
    evidence = _extract_value(text, ("Evidence files", "Evidence paths", "Required evidence inspected"))
    return {
        "date": _date_from_path(path),
        "real_trade": "yes" if total_buys not in {"-", "0"} or total_sells not in {"-", "0"} else "unknown",
        "engine_started": "unknown",
        "deployed_ratio": "-",
        "pnl": f"realized {realized} / unrealized {unrealized}",
        "core_cause": _first_nonempty_bullet_after(text, "Blockers And Damage"),
        "confirmed_bug": "-",
        "unverified_hypothesis": _first_nonempty_bullet_after(text, "Open Hypotheses"),
        "next_live_gate": _first_nonempty_bullet_after(text, "Next Session Watch Items"),
        "evidence": evidence if evidence != "-" else str(path.relative_to(ROOT)).replace("\\", "/"),
    }


def build_index() -> str:
    REVIEWS_DIR.mkdir(parents=True, exist_ok=True)
    rows = []
    for path in sorted(REVIEWS_DIR.glob("*postmarket-review.md")):
        if path.name == "postmarket-review-template.md":
            continue
        rows.append(_row_for_review(path))

    lines = [
        "# Strategy Review Index",
        "",
        f"Generated at: {datetime.now().isoformat(timespec='seconds')}",
        "",
        "This is the fast entrypoint for post-market review. Keep raw daily detail in each review file.",
        "",
        "| date | real trade | engine started | deployed ratio | PnL | core cause | confirmed bug | unverified hypothesis | next-live gate | evidence |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in rows:
        lines.append(
            "| {date} | {real_trade} | {engine_started} | {deployed_ratio} | {pnl} | {core_cause} | "
            "{confirmed_bug} | {unverified_hypothesis} | {next_live_gate} | {evidence} |".format(
                **{key: value.replace("|", "\\|") for key, value in row.items()}
            )
        )
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    INDEX_PATH.write_text(build_index(), encoding="utf-8")
    print(str(INDEX_PATH))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
